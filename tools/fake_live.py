#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Run app/ outside Live, against a fake song, for development and the bench.

    python3 tools/fake_live.py --name LiveOSCQuery-fake --http-port 7130 --osc-port 7131 \
        --dir /tmp/fake --log /tmp/fake/Log.txt

The fake song has a tempo, refused outside 20..999 as Live's does, with
listeners called at once when it changes. The host ticks every 100 ms as Live does,
writes the app's log to --log with Live's line format, and runs .command
from --dir as Live does (tools/live.py exec --dir). Ctrl-C disconnects.
"""

from __future__ import annotations

import argparse
import datetime
import os
import signal
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FakeSong:
    """Named as Live's Song.Song, so that the object model table applies: of
    its properties, only the tempo exists here."""

    _live_ptr = 1
    canonical_parent = None

    def __init__(self, tempo=120.0):
        self._tempo = float(tempo)
        self._listeners = []

    @property
    def tempo(self):
        return self._tempo

    @tempo.setter
    def tempo(self, value):
        value = float(value)
        if not 20.0 <= value <= 999.0:
            raise RuntimeError("Tempo out of range")
        if value != self._tempo:
            self._tempo = value
            for callback in list(self._listeners):
                callback()

    def add_tempo_listener(self, callback):
        if callback in self._listeners:
            raise RuntimeError("Listener already connected")
        self._listeners.append(callback)

    def remove_tempo_listener(self, callback):
        self._listeners.remove(callback)

    def tempo_has_listener(self, callback):
        return callback in self._listeners


FakeSong.__module__, FakeSong.__qualname__ = "Song", "Song"


class Host:
    def __init__(self, log_path):
        self.log_path = log_path
        self._song = FakeSong()

    def log(self, message):
        line = f"{datetime.datetime.now().isoformat()}: info: RemoteScriptMessage: LiveOSCQuery: {message}"
        print(line, flush=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def song(self):
        return self._song


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default="LiveOSCQuery-fake")
    parser.add_argument("--http-port", type=int, default=7130)
    parser.add_argument("--osc-port", type=int, default=7131)
    parser.add_argument("--listen", default="")
    parser.add_argument("--dir", required=True, help="where .command is looked for")
    parser.add_argument("--log", required=True)
    parser.add_argument("--seconds", type=float, default=0, help="stop after this long (0: Ctrl-C)")
    a = parser.parse_args()
    os.makedirs(a.dir, exist_ok=True)
    open(a.log, "a").close()
    sys.path.insert(0, ROOT)
    import app as app_package
    host = Host(a.log)
    app = app_package.create(host, name=a.name, http_port=a.http_port, osc_port=a.osc_port, listen=a.listen,
                             folder=a.dir)
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    end = time.monotonic() + a.seconds if a.seconds else None
    try:
        next_at = time.monotonic()
        while not stop and (end is None or time.monotonic() < end):
            app.tick()
            next_at += 0.1
            time.sleep(max(0.0, next_at - time.monotonic()))
    except KeyboardInterrupt:
        pass
    app.disconnect()
    host.log("disconnected")


if __name__ == "__main__":
    main()
