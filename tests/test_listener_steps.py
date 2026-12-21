# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Step 6 of bench/phase1.py, outside Live: the Live listener of /tempo
follows the count of the clients that listen to it, and Log.txt names it at
each step, however Live's ticks cut what the core hands over at once.

The device is app/server.py's LiveServer with the core; Live's side is
app/live.py's LiveSide on a fake song of more properties than LOG_LINES, as
any set in Live has. A and B listen to every leaf at connection, as the
core's client does; any other client of the steps listens to nothing until
a step says so.

    .venv/bin/python -m unittest discover tests
"""

import importlib.util
import json
import os
import queue
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live as livectl  # noqa: E402

livectl.vendor_paths()

from app.introspect import class_name  # noqa: E402
from app.live import LOG_LINES, LiveSide  # noqa: E402
from app.lom import Model  # noqa: E402
from app.server import LiveServer  # noqa: E402

_spec = importlib.util.spec_from_file_location("phase1", os.path.join(ROOT, "bench", "phase1.py"))
phase1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(phase1)

TRACKS = 40
# Live's ticks: each takes everything the server handed over, or this many items at a time.
# 418 and 813 at a time is how Live cut a disconnection on 2026-11-19; 50 is fewer than LOG_LINES.
PARTS = (None, 50, 100)


class Obj:
    """A Live object: a pointer, a parent, and listeners per property."""

    count = 0

    def __init__(self, parent=None, **values):
        Obj.count += 1
        self._live_ptr = Obj.count
        self.canonical_parent = parent
        self.heard = {}
        self.__dict__.update(values)

    def __getattr__(self, name):
        if name.startswith("add_") and name.endswith("_listener"):
            return lambda callback: self.heard.setdefault(name[4:-9], []).append(callback)
        if name.startswith("remove_") and name.endswith("_listener"):
            return lambda callback: self.heard[name[7:-9]].remove(callback)
        raise AttributeError(name)


class Song(Obj):
    pass


class Track(Obj):
    pass


def prop(settable=True, observe=True):
    return {"set": settable, "observe": observe, "doc": ""}


TABLE = {"classes": {
    class_name(Song): {"properties": {"tempo": prop(), "tracks": prop(False)}, "functions": {}},
    class_name(Track): {"properties": {"mute": prop(), "name": prop(), "color": prop(observe=False)},
                        "functions": {}},
}}


class Device:
    """The server and Live's side, joined by a queue that Live's ticks drain
    `part` items at a time."""

    def __init__(self, part):
        self.part = part
        self.song = Song(tempo=120.0)
        self.song.tracks = [Track(self.song, mute=False, name=f"T{i}", color=i) for i in range(TRACKS)]
        self.lines = []
        self.model = Model(lambda: self.song, self.lines.append, table=TABLE)
        self.wire = queue.SimpleQueue()         # what the server hands to Live's thread
        self.inbox = queue.SimpleQueue()        # what one tick of Live drains
        self.server = LiveServer("test", self.wire, announce=False)
        self.server._apply_tree(self.model.build())
        self.live = LiveSide(self.model, self.server, self.lines.append, self.inbox)
        self.ports = 1000

    def connect(self, who, every_leaf):
        self.ports += 1
        self.server._do(self.server.core.ws_open(who, 0.0, "198.51.100.1", self.ports))
        if every_leaf:
            for address in sorted(self.server.core.leaves):
                self.do(who, "LISTEN", address)

    def do(self, who, command, address=None):
        if command == "close":
            self.server._do(self.server.core.ws_close(who))
            return
        for address in [address] if address else phase1.STEP_ADDRESSES[who]:
            text = json.dumps({"COMMAND": command, "DATA": address})
            self.server._do(self.server.core.ws_text(who, text, 0.0))

    def ticks(self):
        """Live's ticks until Live's side has done everything it was handed."""
        while not self.wire.empty() or self.live._listens:
            n = 0
            while not self.wire.empty() and (self.part is None or n < self.part):
                self.inbox.put(self.wire.get())
                n += 1
            self.live.tick()


class ListenerSteps(unittest.TestCase):
    def test_log_txt_names_the_tempo_listener_at_each_step_however_live_s_ticks_cut_a_burst(self):
        for part in PARTS:
            with self.subTest(part=part or "everything at once"):
                d = Device(part)
                self.assertGreater(d.model.counts()["properties"], LOG_LINES)
                for who in dict.fromkeys(who for _, who, *_ in phase1.LISTENER_STEPS):
                    d.connect(who, every_leaf=who in ("A", "B"))
                d.ticks()
                for what, who, command, expect, held in phase1.LISTENER_STEPS:
                    before = len(d.lines)
                    d.do(who, command)
                    d.ticks()
                    lines = phase1.tempo_listener_lines(d.lines[before:])
                    self.assertTrue(phase1.as_expected(expect, lines),
                                    f"{what}: {lines or 'no listener line'}; Log.txt: {d.lines[before:][:3]}")
                    if held is not None:
                        self.assertEqual(sorted(d.live.listeners) + sorted(d.live.polled), held, what)
                self.assertEqual((d.live.listeners, d.live.polled), ([], []))


if __name__ == "__main__":
    unittest.main()
