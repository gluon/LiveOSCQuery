# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A reading of Live that a change of the set crosses.

Live answers a reading in the order of the addresses it was asked for, and a
reading of a whole set takes it several ticks. Seen in Live 12.4.16 on
2026-12-30: a client connects while a track is inserted and the last one
deleted, and `/live/tracks/2/name` keeps the name of the deleted track, for
every client, as long as somebody listens to it. The values were written at
the addresses asked for, which name other objects once the tracks moved, and
over what a listener added meanwhile had said.

The same day, a device deleted while the tree was read: Live refuses its dead
parameter even its name, with an error that is no AttributeError. The turn of
Live's side stopped there, and the next ones too, until nobody waited for the
reading any more: the tree did not follow Live meanwhile.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import queue
import sys
import threading
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live  # noqa: E402

live.vendor_paths()

from app.server import LiveServer  # noqa: E402
from test_schema import DeviceParameter, Set  # noqa: E402


def name(n, value):
    return f"/tracks/{n}/name", "Str", False, False, 1, None, None, "", value, None


class Readings(unittest.TestCase):

    def setUp(self):
        self.live = queue.SimpleQueue()
        self.device = LiveServer("test", self.live, http_port=0, osc_port=0, listen="localhost", announce=False)
        self.batch(added=["/"], leaves=[name(n, f"old {n}") for n in range(3)], descriptions={"/": "Song"})
        self.addCleanup(self.device.start().close)

    def batch(self, **what):
        """A change of the tree, as Live's side sends it."""
        self.device.apply_tree({"generation": self.device.generation + 1, "removed": [], "renamed": [], "added": [], "leaves": [],
                                "descriptions": {}, "changed": "/", **what})

    def read_while(self, change, values):
        """The whole tree read by a client; `change()` once Live was asked, then Live's answer, `values` by address asked."""
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        got = []
        client = threading.Thread(target=lambda: got.append(json.load(
            opener.open(f"http://127.0.0.1:{self.device.http_port}/", timeout=10))))
        client.start()
        kind, addresses, ticket, _ = self.live.get(timeout=5)
        self.assertEqual(kind, "read")
        change()
        self.device._ask(lambda: None)                  # the change is applied
        ticket.answer([values[a] for a in addresses], {})
        client.join(10)
        tracks = got[0]["CONTENTS"]["tracks"]["CONTENTS"]
        told = {f"/tracks/{n}/name": node["CONTENTS"]["name"]["VALUE"][0] for n, node in tracks.items()}
        held = self.device._ask(lambda: {a: v[0] for a, v in self.device.core.values.items()})
        self.assertEqual(told, held)
        return held

    ANSWER = {"/tracks/0/name": "kick", "/tracks/1/name": "bass", "/tracks/2/name": "keys"}

    def test_a_track_inserted_meanwhile(self):
        held = self.read_while(lambda: self.batch(renamed=[("/tracks/2", "/tracks/3"), ("/tracks/1", "/tracks/2")],
                                                  leaves=[name(1, "new")]), self.ANSWER)
        self.assertEqual(held, {"/tracks/0/name": "kick", "/tracks/1/name": "new", "/tracks/2/name": "bass", "/tracks/3/name": "keys"})

    def test_a_track_deleted_meanwhile(self):
        held = self.read_while(lambda: self.batch(removed=["/tracks/1"], renamed=[("/tracks/2", "/tracks/1")]), self.ANSWER)
        self.assertEqual(held, {"/tracks/0/name": "kick", "/tracks/1/name": "keys"})

    def test_one_inserted_then_the_last_one_deleted_meanwhile(self):
        """The case seen in Live: as many tracks after as before."""
        def change():
            self.batch(renamed=[("/tracks/2", "/tracks/3"), ("/tracks/1", "/tracks/2")], leaves=[name(1, "new")])
            self.device._ask(lambda: None)
            self.batch(removed=["/tracks/3"])
        self.assertEqual(self.read_while(change, self.ANSWER),
                         {"/tracks/0/name": "kick", "/tracks/1/name": "new", "/tracks/2/name": "bass"})

    def test_what_a_listener_said_meanwhile_is_newer(self):
        def change():
            self.device.from_live("/tracks/1/name", ("said by the listener",))
            self.device.set_fresh("/tracks/1/name", True)
        self.assertEqual(self.read_while(change, self.ANSWER)["/tracks/1/name"], "said by the listener")

    def test_nothing_meanwhile(self):
        self.assertEqual(self.read_while(lambda: None, self.ANSWER), self.ANSWER)


class ADeviceThatLeft(unittest.TestCase):

    def test_the_reading_goes_on_without_it(self):
        s = Set()
        answers = []

        class Dead(DeviceParameter):
            @property
            def name(self):
                raise RuntimeError("Python argument types in None.None(DeviceParameter) did not match C++ signature")

        class Ticket:
            abandoned = False

            def answer(_self, values, numbers):
                answers.append(values)

        addresses = ("/live/tempo", "/tracks/1/fx/1/enabled", "/live/tracks/1/name", "/tracks/2/name")
        s.song.tracks[0].devices[0].parameters[0].__class__ = Dead      # deleted in Live, which has not said so yet
        s.wire.put(("read", addresses, Ticket(), s.model.generation))
        s.live.tick()
        self.assertEqual(answers, [[120.0, None, "Drums", "Drums"]])


if __name__ == "__main__":
    unittest.main()
