# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The app: the OSCQuery server and Live's side, run by the entry point.

The host is the control surface of ../__init__.py, or tools/fake_live.py
outside Live. It gives log(message) and song, and calls tick() on Live's
thread about every 100 ms.

Inside Live, Python's other threads run only while Live's thread runs Python:
Live keeps the GIL between its calls into Python. Measured in Live 12.4.6, the
server's thread, which ticks every 16.7 ms on its own, ticked every 100 ms
(p50), up to 500 ms. The pump, a Live.Base.Timer on Live's thread, releases the
GIL for PUMP_NAP seconds about 100 times a second, and drains what the server
asks of Live, so that writes reach Live without waiting for the 100 ms tick.
While clients write (the server handed a write in the last PUMP_WRITING
seconds), it releases it for PUMP_NAP_WRITING: the server's thread then reads the writes,
and sends every value Live holds to the clients that listen, at the pace a
fader moves (measured in Live 12.4.16: 37 to 41 values a second of 60 written
at PUMP_NAP, 53 at 0.6 ms).

The address space is Live's object model from the song (app/lom.py). A file
.step at the root, holding a number of lom.STEPS, limits it to a step of
phase 2, for development.
"""

from __future__ import annotations

import collections
import os
import platform
import queue
import sys
import threading
import time
import traceback

from . import logs, paths, schema, shortname, webapp
from .commands import Commands
from .introspect import live_version
from .live import LiveSide
from .lom import Model
from .paths import ROOT
from .server import LiveServer, host_allowed
from .settings import DEFAULTS, VERSION

NAME = DEFAULTS["name"]
HTTP_PORT, OSC_PORT = DEFAULTS["http_port"], DEFAULTS["osc_port"]
RETRY = 2.0                 # seconds between two attempts to open the ports
TELL = 3.0          # seconds after the server started before the status bar gives the app's address: Live writes there while it opens a set
SHORT_WAIT = 6.0    # seconds more it waits for the short address, if the network has not answered yet
SAMPLES = 4096
PUMP_MS = 5                 # interval of the pump's Live.Base.Timer; it fires at most about 100 times a second
PUMP_NAP = 0.0002           # seconds the pump lets the other threads have the GIL
PUMP_NAP_WRITING = 0.0006   # the same while clients write
PUMP_WRITING = 0.1          # seconds after the last write handed to Live during which clients count as writing


def _summary(samples):
    """min, mean, percentiles and max of a list of seconds, in ms."""
    if not samples:
        return None
    s = sorted(samples)
    pick = lambda q: s[min(len(s) - 1, int(q * len(s)))] * 1000  # noqa: E731
    return {"n": len(s), "min": s[0] * 1000, "mean": sum(s) / len(s) * 1000, "p50": pick(0.5),
            "p95": pick(0.95), "p99": pick(0.99), "max": s[-1] * 1000}


def song_of(host):
    """The song, read at each call. Live 12.4.6's ControlSurface has `song` as a
    property, as introspection in Live shows; tools/fake_live.py as a method."""
    return lambda: host.song() if callable(host.song) else host.song


class App:
    def __init__(self, host, name=NAME, http_port=HTTP_PORT, osc_port=OSC_PORT, listen="", folder=ROOT,
                 track_guid=True, allowed_origins=(), app=True, short_name=""):
        self.host = host
        self.log = host.log
        self.log(f"LiveOSCQuery {VERSION}")
        self._log_ifaddr(http_port)
        self.song = song_of(host)
        self.logs = logs.Bridge(host.log).install()
        self.inbox = queue.SimpleQueue()
        files = webapp.Files(ROOT, log=self.log) if app else None
        if files is None:
            self.log("app: turned off in settings.json, /app/ not served")
        self.server = LiveServer(name, self.inbox, http_port=http_port, osc_port=osc_port, listen=listen,
                                 allowed_origins=allowed_origins, app=files)
        self.model = Model(self.song, self.log, step=self._step_of(folder), live=live_version(),
                           guids=schema.Guids(write=track_guid))
        self.live = LiveSide(self.model, self.server, self.log, self.inbox)
        try:
            batch = self.model.build()
        except Exception:
            self.model.disconnect()         # the structure listeners already added
            self.logs.uninstall()
            raise
        counts = self.model.counts()
        self.log(f"tree: {counts['containers']} containers, {counts['properties']} properties, "
                 f"{counts['functions']} functions, built in {counts['build_ms']:.0f} ms (step {self.model.step})")
        self.commands = Commands(self, folder)
        self.started = time.perf_counter()
        self._retry_at = 0.0
        self._start_failures = 0
        self._tell_at = None        # when to say the app's address in Live's status bar
        self._last_tick = None
        self.tick_periods = collections.deque(maxlen=SAMPLES)
        self.tick_durations = collections.deque(maxlen=SAMPLES)
        self.pump_durations = collections.deque(maxlen=SAMPLES)
        self.pump_drains = True
        self._pump_failed = False
        self._handed = 0            # the server's count of writes handed to Live, at the last pump
        self._writing_until = 0.0   # until when clients count as writing (perf_counter)
        # the short address (app/shortname.py): for a browser of the network, so with the app and the network only
        self._short_name = short_name if files is not None and not listen else ""
        self._short = self._door = None
        self._short_inbox = queue.SimpleQueue()
        self._short_pending = False     # asked for on the network, not answered yet
        self.diagnose()
        self._start()
        self.server.apply_tree(batch)       # after start(): on the server's thread, Live's not waiting
        self._timer = self._start_pump()

    def _log_ifaddr(self, port):
        """How the addresses to announce on are read, when it is not as usual."""
        if paths.IFADDR_ERROR:
            self.log(f"announcement missing: ifaddr could not be imported ({paths.IFADDR_ERROR}); "
                     f"the device is not found by its name, and HTTP, WebSocket and OSC still "
                     f"answer at this machine's address, port {port}")
        elif paths.without_ctypes():
            self.log("ifaddr: this Python has no ctypes; the addresses to announce on are read "
                     "through socket, one per address, without the interface's name")

    # -- the host's calls ------------------------------------------------------

    def tick(self):
        start = time.perf_counter()
        if self._last_tick is not None:
            self.tick_periods.append(start - self._last_tick)
        self._last_tick = start
        self.logs.drain()
        if self.server.owner is None and start >= self._retry_at:
            self._start()
        self._short_events()
        if self._tell_at is not None and start >= self._tell_at + (SHORT_WAIT if self._short_pending else 0):
            self._tell_at = None
            where = self.server.short_url or f"http://localhost:{self.server.http_port}{webapp.PREFIX}/"
            self.host.show(f"{self.server.name}: open {where} in a browser")
        self.live.tick()
        self.commands.poll()
        self.logs.drain()
        self.tick_durations.append(time.perf_counter() - start)

    def disconnect(self):
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self.live.disconnect()
        if self._short is not None:
            self._short.close()             # its thread says goodbye on the network, not waited for
        if self._door is not None:
            self._door.close()
        self._short = self._door = None
        start = time.perf_counter()
        self.server.close()
        self.log(f"server closed in {(time.perf_counter() - start) * 1000:.0f} ms")
        self.logs.drain()
        self.logs.uninstall()
        self.server = self.live = self.model = self.commands = None

    @staticmethod
    def _step_of(folder):
        try:
            with open(os.path.join(folder, ".step"), encoding="utf-8") as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            return 6

    # -- the pump --------------------------------------------------------------

    def _start_pump(self):
        try:
            import Live
        except ImportError:
            return None             # outside Live the threads run by themselves
        timer = Live.Base.Timer(callback=self._pump, interval=PUMP_MS, repeat=True)
        timer.start()
        self.log(f"pump: Live.Base.Timer every {PUMP_MS} ms, GIL released {PUMP_NAP * 1000:g} ms each time, "
                 f"{PUMP_NAP_WRITING * 1000:g} ms while clients write")
        return timer

    def _pump(self):
        start = time.perf_counter()
        try:
            time.sleep(self._nap())
            if self.pump_drains:
                self.live.tick(poll=False)
        except Exception:
            if not self._pump_failed:       # an exception would stop Live's timer: logged once, swallowed
                self._pump_failed = True
                self.log("pump failed\n" + traceback.format_exc())
        self.pump_durations.append(time.perf_counter() - start)

    def _nap(self, now=None):
        """PUMP_NAP_WRITING if the server handed a write to Live in the last
        PUMP_WRITING seconds, PUMP_NAP otherwise. The server's thread ticks
        about 50 times a second and the pump about 100: a call with no new
        write is still inside a gesture."""
        now = time.perf_counter() if now is None else now
        handed = self.server.stats["forwarded"]
        if handed != self._handed:
            self._handed, self._writing_until = handed, now + PUMP_WRITING
        return PUMP_NAP_WRITING if now < self._writing_until else PUMP_NAP

    # -- serving ---------------------------------------------------------------

    def _start(self):
        start = time.perf_counter()
        try:
            self.server.start()
        except Exception as e:
            self._retry_at = time.perf_counter() + RETRY
            self._start_failures += 1
            if self._start_failures in (1, 10, 100, 1000):
                detail = repr(e) if isinstance(e, OSError) else traceback.format_exc()
                self.log(f"server not started (attempt {self._start_failures}), retrying every {RETRY:g} s: {detail}")
            return
        self._start_failures = 0
        self.log(f"serving {self.server.name}: HTTP and WebSocket on port {self.server.http_port}, "
                 f"OSC over UDP on port {self.server.osc_port}, started in "
                 f"{(time.perf_counter() - start) * 1000:.0f} ms")
        if self.server.app is not None:
            self.log(f"app: http://localhost:{self.server.http_port}{webapp.PREFIX}/")
            self._tell_at = time.perf_counter() + TELL
            self._start_short()

    def _start_short(self):
        """The short address, once: port 80 if it is free, and the name on the network."""
        if not self._short_name or self._short is not None:
            return
        try:
            self._door = shortname.Door(self.server.http_port, lambda host: host_allowed([host]))
        except OSError as e:
            self.log(f"short address: port {shortname.PORT} not to be had ({e.strerror or e}); the port is typed too")
        try:
            self._short = shortname.ShortName(self._short_inbox)
            self._short_pending = True
            self._short.announce(self._short_name, self._door.port if self._door else self.server.http_port)
        except Exception as e:
            self.log(f"short address: none ({e!r})")

    def _short_events(self):
        while not self._short_inbox.empty():
            kind, detail = self._short_inbox.get_nowait()
            self._short_pending = False
            if kind == "announced":
                rest = "" if self._door else f":{self.server.http_port}{webapp.PREFIX}/"
                self.server.short_url = f"http://{detail}.local{rest}"
                self.log(f"short address: {self.server.short_url}")
            elif kind == "error":
                self.server.short_url = None
                self.log(f"short address: none ({detail})")

    # -- measurements ----------------------------------------------------------

    def diagnose(self):
        """Log where the packages come from and what this Python has."""
        lines = [f"Python {sys.version.split()[0]} on {platform.platform()}",
                 f"switch interval {sys.getswitchinterval() * 1000:g} ms, "
                 f"thread {threading.current_thread().name}, main {threading.current_thread() is threading.main_thread()}"]
        for module in ("prism_oscquery", "websockets", "ctypes", "ifaddr", "zeroconf"):
            lines.append(f"{module}: {self._origin(module)}")
        self.log("diagnosis: " + "; ".join(lines))

    @staticmethod
    def _origin(name):
        if name in ("ifaddr", "zeroconf"):
            # imported by the server's announcer thread, as the core does: only located here
            import importlib.util
            try:
                spec = importlib.util.find_spec(name)
            except Exception as e:          # a module in sys.modules without __spec__: ValueError
                return f"not located ({e!r})"
            return "not found" if spec is None or not spec.origin else os.path.dirname(spec.origin)
        try:
            module = __import__(name)
        except Exception as e:
            return f"not importable ({e!r})"
        version = getattr(module, "__version__", "")
        return f"{version} {os.path.dirname(getattr(module, '__file__', '') or '')}".strip()

    def stats(self):
        """What the server and Live's side measured, for tools/live.py stats."""
        lat = list(self.live.latencies)
        arrived = [a for a, f, d, p in lat if a is not None]
        stages = {
            "reception_to_applied": _summary([p - a for a, f, d, p in lat if a is not None]),
            "reception_to_forwarded": _summary([f - a for a, f, d, p in lat if a is not None]),
            "forwarded_to_dequeued": _summary([d - f for a, f, d, p in lat]),
            "dequeued_to_applied": _summary([p - d for a, f, d, p in lat]),
        }
        return {
            "version": VERSION,
            "uptime_s": time.perf_counter() - self.started,
            "serving": self.server.owner is not None,
            "announced": self.server.announced,
            "ports": [self.server.http_port, self.server.osc_port],
            "live_tick_period": _summary(list(self.tick_periods)),
            "live_tick_duration": _summary(list(self.tick_durations)),
            "server_tick_interval": _summary(list(self.server.intervals)),
            "pump_duration": _summary(list(self.pump_durations)),
            "pump_drains": self.pump_drains,
            "write_latency": stages,
            "writes_measured": len(arrived),
            "reads": [{"addresses": n, "ms": s * 1000, "ticks": t} for n, s, t in list(self.live.read_times)[-20:]],
            "listener_add": _summary(list(self.live.listen_times)),
            "poll_cycle": _summary(list(self.live.poll_cycles)),
            "tree": self.model.counts(),
            "guids_written": self.model.guids.written if self.model.guids else 0,
            "server_tree_batches": [{"leaves": n, "ms": s * 1000} for n, s in list(self.server.tree_times)[-10:]],
            "server_leaves": len(self.server.leaves),
            "server": dict(self.server.stats),
            "live": dict(self.live.counts),
            "listened_addresses": len(self.server.core.listeners),
            "http_answering": self.server.answering,
            "live_listeners": self.live.listening,
            "polled": self.live.polling,
            "threads": sorted(t.name for t in threading.enumerate()),
        }

    def reset_stats(self):
        for d in (self.tick_periods, self.tick_durations, self.server.intervals, self.live.latencies,
                  self.live.read_times, self.pump_durations, self.live.listen_times, self.live.poll_cycles):
            d.clear()
