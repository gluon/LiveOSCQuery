# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""LiveOSCQuery: Ableton Live's object model as an OSCQuery server.

This is the entry point Live loads: a control surface that runs the package
app/ and reloads it on command. Live imports this folder once, when
LiveOSCQuery is selected in Preferences, Link / Tempo / MIDI, Control Surface,
and keeps it until it quits; a change to this file needs a restart of Live.
Everything else is in app/, reloaded without restarting Live: writing the
file .reload at the root of this folder (python3 tools/live.py reload)
disconnects the running app, imports app/ again and starts it.

What happens is written to Live's Log.txt, each line starting with
"LiveOSCQuery: ". A load or a reload that fails is logged with its traceback
and leaves no app running; the next reload tries again.

app/ needs Python 3.11, the Python of Live 12.1 and later; Live 12.0.5 has
Python 3.7. On an older Python this file writes one line, in the log and in
Live's status bar, and does not import app/. It is kept readable by
Python 3.7 for that.
"""

import importlib
import os
import sys
import time
import traceback

from ableton.v2.control_surface.control_surface import ControlSurface

HERE = os.path.dirname(os.path.abspath(__file__))
RELOAD = os.path.join(HERE, ".reload")
APP = __name__ + ".app"
PREFIX = "LiveOSCQuery: "
MAX_TICK_ERRORS = 20        # different tracebacks logged from tick(); past it, silence
PYTHON = (3, 11)            # what app/ needs: Live 12.1 and later


def create_instance(c_instance):
    return LiveOSCQuery(c_instance)


def _stamp(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


class LiveOSCQuery(ControlSurface):
    """Runs app/ on Live's thread: create(host) once, tick() at every
    update_display(), about every 100 ms, and disconnect() at the end."""

    def __init__(self, c_instance):
        super().__init__(c_instance)
        self._live = c_instance
        self.app = None
        self._reload_stamp = _stamp(RELOAD)
        self._tick_errors = set()
        self._start("load")

    # -- what the app uses -----------------------------------------------------

    def log(self, message):
        """One entry of Log.txt; call it from Live's thread only."""
        self._live.log_message(PREFIX + str(message))

    def show(self, message):
        """Live's status bar."""
        self._live.show_message(str(message))

    # -- Live's calls ----------------------------------------------------------

    def update_display(self):
        super().update_display()
        stamp = _stamp(RELOAD)
        if stamp != self._reload_stamp:
            self._reload_stamp = stamp
            self._reload()
        if self.app is not None:
            try:
                self.app.tick()
            except Exception:
                text = traceback.format_exc()
                if text not in self._tick_errors and len(self._tick_errors) < MAX_TICK_ERRORS:
                    self._tick_errors.add(text)
                    self.log("tick failed\n" + text)

    def disconnect(self):
        self._stop()
        self.log("disconnected")
        super().disconnect()

    # -- loading ---------------------------------------------------------------

    def _start(self, why):
        if tuple(sys.version_info[:2]) < PYTHON:
            message = "needs Live 12.1 or later, this Live has Python {}.{}".format(*sys.version_info[:2])
            self.log(message)
            self.show(PREFIX + message)
            return
        start = time.perf_counter()
        try:
            module = importlib.import_module(APP)
            self.app = module.create(self)
        except Exception:
            self.app = None
            self.log(f"{why}: failed\n{traceback.format_exc()}")
            return
        self.log(f"{why}: started in {(time.perf_counter() - start) * 1000:.0f} ms")

    def _stop(self):
        app, self.app = self.app, None
        if app is None:
            return
        try:
            app.disconnect()
        except Exception:
            self.log("app disconnect failed\n" + traceback.format_exc())

    def _reload(self):
        try:
            with open(RELOAD, encoding="utf-8") as f:
                token = f.read().strip()[:64]
        except OSError:
            token = ""
        self._stop()
        for name in [n for n in sys.modules if n == APP or n.startswith(APP + ".")]:
            del sys.modules[name]
        importlib.invalidate_caches()
        self._tick_errors = set()
        self._start(f"reload {token}".strip())
