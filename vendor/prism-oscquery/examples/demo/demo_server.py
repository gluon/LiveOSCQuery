# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The device of the demo, prism-demo: a tone and a colour that clients play
with, and a value that moves by itself. Its values are shown live below.

The device starts silent: --sound starts it with the tone on, and a client
turns it on and off with /tone/on. The tone sounds if numpy and sounddevice
are installed; --window opens a window that takes the colour, with tkinter.
Without them it runs all the same.

    python demo_server.py
    python demo_server.py --sound --window
    python demo_server.py --http-port 7120 --osc-port 7121 --no-audio
"""

import argparse
import collections
import colorsys
import importlib.util
import logging
import math
import os
import signal
import sys
import threading
import time
from dataclasses import dataclass

from prism_oscquery.net import OscQueryServer

# -- the panel in the terminal: one line per parameter, updated in place ------

BAR = 24


@dataclass(frozen=True)
class Row:
    """A line of the panel: a number between `lo` and `hi` drawn with a bar,
    a toggle drawn on or off, or any other value as it is."""
    address: str
    kind: str = "other"         # "number", "toggle" or "other"
    lo: float = 0.0
    hi: float = 1.0


def bar(value, lo, hi, width=BAR):
    x = 0.0 if hi <= lo else min(max((value - lo) / (hi - lo), 0.0), 1.0)
    filled = round(x * width)
    return "[" + "#" * filled + "." * (width - filled) + "]"


def line(row, values):
    """`values` as `get()` gives them: a tuple, or None before the first value."""
    if not values:
        shown = "-"
    elif row.kind == "number":
        shown = f"{values[0]:9.2f}  {bar(values[0], row.lo, row.hi)}"
    elif row.kind == "toggle":
        shown = "      on" if values[0] else "     off"
    else:
        shown = " ".join(str(v) for v in values)
    return f"{row.address:<18}{shown}"


class Panel:
    """Draws a list of lines on a terminal, from the top of the screen, in the
    terminal's alternate screen, as `top` does: a frame never depends on how
    the one before it wrapped, so a narrow or resized terminal stays clean.
    close() leaves the alternate screen and prints the last frame, which stays
    in the scrollback. When the output is not a terminal (a file, a pipe), it
    prints the whole panel once every `every` seconds instead."""

    def __init__(self, stream, every=1.0):
        self.stream = stream
        self.tty = stream.isatty()
        self.every = every
        self.lines = []
        self.printed = 0.0

    def width(self):
        try:
            return os.get_terminal_size(self.stream.fileno()).columns - 1
        except OSError:
            return 79

    def draw(self, lines):
        if self.tty:
            width = self.width()
            start = "\x1b[H" if self.lines else "\x1b[?1049h\x1b[?25l\x1b[H"
            self.stream.write(start + "".join("\x1b[2K" + text[:width] + "\n" for text in lines) + "\x1b[J")
        elif time.monotonic() - self.printed >= self.every:
            self.printed = time.monotonic()
            self.stream.write("\n".join(lines) + "\n\n")
        self.lines = lines
        self.stream.flush()

    def close(self):
        if self.tty and self.lines:
            self.stream.write("\x1b[?25h\x1b[?1049l" + "\n".join(self.lines) + "\n")
            self.stream.flush()


class LastLog(logging.Handler):
    """Keeps the last message of the logger prism_oscquery, for a line of the
    panel, instead of letting it print over the panel."""

    def __init__(self):
        super().__init__()
        self.message = ""

    def emit(self, record):
        self.message = record.getMessage()

    @classmethod
    def install(cls):
        handler = cls()
        log = logging.getLogger("prism_oscquery")
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False
        return handler


NAME = "prism-demo"
ROWS = (                # in the order of the client's panel, by address
    Row("/color/hue", "number", 0.0, 1.0),
    Row("/lfo/value", "number", -1.0, 1.0),
    Row("/tone/frequency", "number", 55.0, 1760.0),
    Row("/tone/gain", "number", 0.0, 1.0),
    Row("/tone/on", "toggle"),
)
LFO_PERIOD = 8.0        # seconds
FRAME = 1 / 30          # seconds between two updates of the panel, the tone and the window


def make_server(name=NAME, http_port=7110, osc_port=7111, listen="", announce=True, sound=False):
    """The device and its five parameters, not started; the tone on at the start if `sound`."""
    server = OscQueryServer(name, http_port=http_port, osc_port=osc_port, listen=listen, announce=announce)
    server.add_float("/tone/frequency", 440.0, min=55.0, max=1760.0, clip="both",
                     description="Frequency of the tone, in Hz")
    server.add_float("/tone/gain", 0.2, min=0.0, max=1.0, clip="both", description="Level of the tone")
    server.add_bool("/tone/on", sound, description="The tone sounds")
    server.add_float("/color/hue", 0.6, min=0.0, max=1.0, clip="both",
                     description="Hue of the window, once around the colour wheel from 0 to 1")
    server.add_float("/lfo/value", 0.0, min=-1.0, max=1.0, readonly=True,
                     description="A slow sine, moves by itself")
    return server


def move(server, t):
    """What moves by itself, `t` seconds after the start: /lfo/value, a sine of LFO_PERIOD seconds."""
    server.set("/lfo/value", math.sin(2 * math.pi * t / LFO_PERIOD))


def value(server, address, default):
    values = server.get(address)
    return values[0] if values else default


class Tone:
    """A sine wave on the default audio output, with numpy and sounddevice.
    Frequency and gain glide from one block to the next, without clicks."""

    def __init__(self):
        import numpy
        import sounddevice
        self.np = numpy
        self.frequency, self.gain = 440.0, 0.0      # where to go, set by follow()
        self._frequency, self._gain, self._phase = 440.0, 0.0, 0.0
        self.stream = sounddevice.OutputStream(channels=1, dtype="float32", callback=self._fill)
        self.rate = self.stream.samplerate
        self.blocks = 0
        self.stream.start()

    def follow(self, frequency, gain, on):
        self.frequency, self.gain = frequency, gain if on else 0.0

    def _fill(self, out, frames, time_info, status):
        np = self.np
        frequency = np.linspace(self._frequency, self.frequency, frames, endpoint=False)
        phase = self._phase + np.cumsum(2 * np.pi * frequency / self.rate)
        gain = np.linspace(self._gain, self.gain, frames, endpoint=False)
        out[:, 0] = 0.5 * gain * np.sin(phase)
        self._frequency, self._gain, self._phase = self.frequency, self.gain, float(phase[-1] % (2 * np.pi))
        self.blocks += 1

    def close(self):
        self.stream.stop()
        self.stream.close()


class Window:
    """A tkinter window filled with the colour of /color/hue, dimmed when the
    tone is off, with a disc that breathes with /lfo/value."""

    def __init__(self, title):
        import tkinter
        self.root = tkinter.Tk()
        self.root.title(title)
        self.root.geometry("360x240")
        self.canvas = tkinter.Canvas(self.root, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.closed = False
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def show(self, hue, lfo, frequency, on):
        r, g, b = colorsys.hsv_to_rgb(hue % 1.0, 0.75, 0.95 if on else 0.35)
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        radius = min(w, h) * (0.15 + 0.1 * (lfo + 1.0))
        self.canvas.configure(bg=f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}")
        self.canvas.delete("all")
        self.canvas.create_oval(w / 2 - radius, h / 2 - radius, w / 2 + radius, h / 2 + radius,
                                fill="#ffffff", outline="")
        self.canvas.create_text(w / 2, h / 2, text=f"{frequency:.0f} Hz", fill="#000000")

    def close(self):
        self.closed = True


def shown(values):
    return ", ".join(f"{v:.2f}" if isinstance(v, float) else str(v) for v in values)


def engine_line(tone, tone_why, window, window_why):
    audio = "audio: on" if tone else f"audio: off ({tone_why})"
    shown = "window: on" if window else f"window: off ({window_why})"
    return f"{audio}   {shown}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default=NAME, help=f"the device's name (default {NAME})")
    parser.add_argument("--http-port", type=int, default=7110, help="HTTP and WebSocket; 0 takes a free port")
    parser.add_argument("--osc-port", type=int, default=7111, help="OSC over UDP; 0 takes a free port")
    parser.add_argument("--listen", default="", help="empty for every interface, localhost, an interface "
                        "or one of its addresses")
    parser.add_argument("--no-announce", action="store_true", help="do not announce the device over mDNS")
    parser.add_argument("--sound", action="store_true", help="start with the tone on (/tone/on); off by default")
    parser.add_argument("--no-audio", action="store_true", help="no audio output, even with numpy and sounddevice")
    parser.add_argument("--window", action="store_true", help="open a window that takes the colour (tkinter)")
    parser.add_argument("--seconds", type=float, default=0.0, help="stop after this time; 0 runs until Ctrl-C")
    args = parser.parse_args()

    log = LastLog.install()
    tone, tone_why = None, "--no-audio"
    if not args.no_audio:
        try:
            tone = Tone()
        except ImportError:
            tone_why = "pip install numpy sounddevice to hear the tone"
        except Exception as error:      # no output device, or one that refuses the stream
            tone_why = f"no audio output: {error}"
    window, window_why = None, "--window opens one"
    if args.window:
        try:
            window = Window(args.name)
        except ImportError:
            window_why = "this Python has no tkinter"
        except Exception as error:      # no display
            window_why = f"no window: {error}"
    if args.no_announce:
        announcing = "not announced (--no-announce)"
    elif importlib.util.find_spec("zeroconf") is None:
        announcing = "not announced: pip install prism-oscquery[mdns], or clients use --host and --port"
    else:
        announcing = None

    server = make_server(args.name, args.http_port, args.osc_port, args.listen, not args.no_announce, args.sound)
    written = collections.deque(maxlen=1)      # the last write, from the server's thread
    server.on_change(lambda address, values: written.append(f"{address} {shown(values)}"))
    panel = Panel(sys.stdout)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    with server:
        start = time.monotonic()

        def frame():
            t = time.monotonic() - start
            move(server, t)
            frequency, gain = value(server, "/tone/frequency", 440.0), value(server, "/tone/gain", 0.0)
            on, hue = value(server, "/tone/on", False), value(server, "/color/hue", 0.0)
            if tone:
                tone.follow(frequency, gain, on)
            if window:
                window.show(hue, value(server, "/lfo/value", 0.0), frequency, on)
            announced = announcing or (f"announced as {server.announced}" if server.announced
                                       else "announcing over mDNS...")
            panel.draw([
                f"{args.name}: HTTP and WebSocket on port {server.http_port}, OSC on {server.osc_port}, {announced}",
                engine_line(tone, tone_why, window, window_why),
                "",
                *(line(row, server.get(row.address)) for row in ROWS),
                "",
                f"last write from a client: {written[-1] if written else '-'}",
                f"log: {log.message or '-'}",
                "Ctrl-C stops",
            ])
            if args.seconds and t >= args.seconds:
                stop.set()

        try:
            if window:
                def tick():
                    if stop.is_set() or window.closed:
                        window.root.destroy()
                        return
                    frame()
                    window.root.after(round(FRAME * 1000), tick)
                window.root.after(0, tick)
                window.root.mainloop()
            else:
                while not stop.is_set():
                    frame()
                    time.sleep(FRAME)
        finally:
            panel.close()
            if tone:
                tone.close()


if __name__ == "__main__":
    main()
