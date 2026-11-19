# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The other side of the demo: finds prism-demo, shows its values as they
move, and plays with them from the keyboard, or by itself with --sweep.

    python demo_client.py                           (by name, needs prism-oscquery[mdns])
    python demo_client.py --host 127.0.0.1 --port 7110
    python demo_client.py --sweep

Keys: f F frequency down, up a semitone; g G gain; h H hue; space tone on or
off; s sweep on or off; q quit.
"""

import argparse
import logging
import math
import os
import select
import signal
import sys
import threading
import time
from dataclasses import dataclass

from prism_oscquery.net import OscQueryClient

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


DEVICE = "prism-demo"
SEMITONE = 2 ** (1 / 12)
SWEEP_PERIOD = 10.0     # seconds
FRAME = 1 / 30          # seconds between two updates of the panel and of the sweep
KEYS = "f F frequency   g G gain   h H hue   space on/off   s sweep   q quit"


def make_client(host=None, port=None, device=None, name="demo-client"):
    """The client, not started: by host and port, or by the device's name."""
    return OscQueryClient(host=host, port=port, device=device, name=name)


def press(client, key, written=None):
    """What a key does to the device. Returns False for a key that does nothing.
    `written`: what the keys before it in the same frame wrote, which `get()`
    shows only from the client's next tick; press() adds what it writes."""
    written = {} if written is None else written

    def current(address, default):
        if address in written:
            return written[address]
        values = client.get(address)
        return values[0] if values else default

    def write(address, value):
        written[address] = value
        client.set(address, value)

    if key in ("f", "F"):
        frequency = current("/tone/frequency", 440.0)
        write("/tone/frequency", frequency * SEMITONE if key == "F" else frequency / SEMITONE)
    elif key in ("g", "G"):
        write("/tone/gain", min(max(current("/tone/gain", 0.0) + (0.05 if key == "G" else -0.05), 0.0), 1.0))
    elif key in ("h", "H"):
        write("/color/hue", (current("/color/hue", 0.0) + (0.05 if key == "H" else -0.05)) % 1.0)
    elif key == " ":
        write("/tone/on", not current("/tone/on", False))
    else:
        return False
    return True


def sweep(t):
    """The frequency and the hue of the sweep, `t` seconds after it started:
    the frequency goes up two octaves from 220 Hz and comes back down, the hue
    goes once around the colour wheel, both in SWEEP_PERIOD seconds."""
    x = 0.5 - 0.5 * math.cos(2 * math.pi * t / SWEEP_PERIOD)
    return 220.0 * 4.0 ** x, (t / SWEEP_PERIOD) % 1.0


def step_sweep(client, t):
    frequency, hue = sweep(t)
    client.set("/tone/frequency", frequency)
    client.set("/color/hue", hue)


def row(spec):
    """How the panel draws a parameter of the device, from what the device publishes of it."""
    if spec.style in ("Float", "Int") and spec.size == 1 and spec.bounded:
        return Row(spec.address, "number", spec.mins[0], spec.maxs[0])
    return Row(spec.address, "toggle" if spec.style == "Toggle" else "other")


class Keys:
    """Single key presses, without Enter, when the input is a terminal."""

    def __enter__(self):
        self.fd = self.msvcrt = None
        if sys.stdin.isatty():
            try:
                import termios
                import tty
            except ImportError:
                import msvcrt
                self.msvcrt = msvcrt
            else:
                self.fd = sys.stdin.fileno()
                self.saved = termios.tcgetattr(self.fd)
                tty.setcbreak(self.fd)
        return self

    def read(self):
        keys = []
        if self.fd is not None:
            while select.select([self.fd], [], [], 0)[0]:
                keys.append(os.read(self.fd, 1).decode(errors="ignore"))
        elif self.msvcrt:
            while self.msvcrt.kbhit():
                keys.append(self.msvcrt.getwch())
        return keys

    def __exit__(self, *exc):
        if self.fd is not None:
            import termios
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--device", default=DEVICE, help=f"the device's name, found over mDNS (default {DEVICE})")
    parser.add_argument("--host", help="the device's address, instead of its name")
    parser.add_argument("--port", type=int, help="the device's HTTP port, with --host")
    parser.add_argument("--name", default="demo-client", help="the name the device shows for this client")
    parser.add_argument("--sweep", action="store_true", help="sweep the frequency and the hue from the start")
    parser.add_argument("--seconds", type=float, default=0.0, help="stop after this time; 0 runs until q or Ctrl-C")
    args = parser.parse_args()
    if (args.host is None) != (args.port is None):
        parser.error("give --host and --port together")

    log = LastLog.install()
    by_name = args.host is None
    client = make_client(args.host, args.port, args.device if by_name else None, args.name)
    where = f"{args.device}, by its name over mDNS" if by_name else f"{args.host}:{args.port}"
    status = ["starting"]
    client.on_status(lambda state, message: status.__setitem__(0, f"{state}: {message}"))
    try:
        client.start()
    except RuntimeError as error:
        print(f"{error}\nor give the device's address: --host 127.0.0.1 --port 7110", file=sys.stderr)
        sys.exit(1)

    panel = Panel(sys.stdout)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    sweeping = args.sweep
    start = swept = time.monotonic()
    try:
        with Keys() as keys:
            while not stop.is_set():
                written = {}
                for key in keys.read():
                    if key in ("q", "Q"):
                        stop.set()
                    elif key in ("s", "S"):
                        sweeping, swept = not sweeping, time.monotonic()
                    elif client.state == "connected":
                        press(client, key, written)
                if sweeping and client.state == "connected":
                    step_sweep(client, time.monotonic() - swept)
                rows = [row(spec) for _, spec in sorted(client.parameters.items())]
                panel.draw([
                    f"{where}: {status[0]}",
                    f"sweep: {'on' if sweeping else 'off'}   keys: {KEYS}",
                    "",
                    *(line(r, client.get(r.address)) for r in rows),
                    *([] if rows else ["waiting for the device's parameters..."]),
                    "",
                    f"log: {log.message or '-'}",
                ])
                if args.seconds and time.monotonic() - start >= args.seconds:
                    stop.set()
                time.sleep(FRAME)
    finally:
        panel.close()
        client.close()


if __name__ == "__main__":
    main()
