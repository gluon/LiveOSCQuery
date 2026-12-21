# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The model and Live's side against a few fake Live objects: what is
listened stays with the object when it moves, and goes with it.

    .venv/bin/python -m unittest discover tests
"""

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
from app.live import LiveSide  # noqa: E402
from app.lom import Model  # noqa: E402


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

    def change(self, name, value):
        """As Live does: the value, then the listeners."""
        setattr(self, name, value)
        for callback in list(self.heard.get(name, ())):
            callback()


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


class Server:
    """What Live's side gives the server."""

    def __init__(self):
        self.values, self.fresh, self.batches, self.applied = [], {}, [], []

    def from_live(self, address, values, number=0):
        self.values.append((address, values, number))

    def applied_write(self, write, values):
        """The answer to a client's write: the core decides who hears it."""
        self.applied.append((write.address, values, write.number, write.client))

    def set_fresh(self, address, fresh):
        self.fresh[address] = fresh

    def apply_tree(self, batch):
        self.batches.append(batch)


class ModelAndLive(unittest.TestCase):
    def setUp(self):
        self.song = Song(tempo=120.0)
        self.a = Track(self.song, mute=False, name="A", color=1)
        self.b = Track(self.song, mute=False, name="B", color=2)
        self.song.tracks = [self.a, self.b]
        self.logged = []
        self.model = Model(lambda: self.song, self.logged.append, table=TABLE)
        self.server = Server()
        self.inbox = queue.SimpleQueue()
        self.live = LiveSide(self.model, self.server, self.logged.append, self.inbox)
        self.first = self.model.build()

    def ask(self, *item):
        self.inbox.put(item + (self.model.generation,))
        self.live.tick()

    def test_the_first_batch_holds_every_leaf_with_its_value(self):
        leaves = {leaf[0]: leaf for leaf in self.first["leaves"]}
        self.assertEqual(sorted(leaves), ["/live/tempo", "/live/tracks/0/color", "/live/tracks/0/mute", "/live/tracks/0/name",
                                          "/live/tracks/1/color", "/live/tracks/1/mute", "/live/tracks/1/name",
                                          "/transport/tempo"])       # the schema's alias of /live/tempo
        # kind, read-only, function, size, and no range: this Song is not Live's Song.Song
        self.assertEqual(leaves["/live/tempo"][1:7], ("Float", False, False, 1, None, None))
        self.assertEqual(leaves["/live/tracks/1/name"][8], "B")
        self.assertEqual(self.first["descriptions"]["/live/tracks/1"], "B")
        self.assertEqual(self.model.counts()["properties"], 7)
        self.assertEqual(len(self.model.layouts), 2)       # the two tracks share theirs

    def test_a_listened_property_reports_and_stops(self):
        self.ask("listen", "/live/tracks/1/mute", True, 1, "LISTEN")
        self.assertEqual(self.live.listening, 1)
        self.assertEqual(self.server.values[-1], ("/live/tracks/1/mute", (False,), 0))
        self.b.change("mute", True)
        self.assertEqual(self.server.values[-1], ("/live/tracks/1/mute", (True,), 0))
        self.ask("listen", "/live/tracks/1/mute", False, 0, "IGNORE")
        self.assertEqual((self.live.listening, self.b.heard["mute"]), (0, []))
        self.assertIs(self.model.nodes["/live/tracks/1"].listening, None)

    def test_what_is_listened_follows_a_track_that_moves_and_leaves_with_it(self):
        self.ask("listen", "/live/tracks/1/mute", True, 1, "LISTEN")
        new = Track(self.song, mute=False, name="N", color=3)
        self.song.change("tracks", [self.a, new, self.b])
        self.live.tick()
        batch = self.server.batches[-1]
        self.assertEqual(batch["renamed"], [("/live/tracks/1", "/live/tracks/2"), ("/tracks/2", "/tracks/3")])
        self.assertEqual(batch["added"], ["/live/tracks/1", "/tracks/2"])
        self.assertEqual(batch["changed"], ["/live/tracks", "/tracks"])
        self.assertEqual(sorted(leaf[0] for leaf in batch["leaves"]),
                         ["/live/tracks/1/color", "/live/tracks/1/mute", "/live/tracks/1/name"])
        self.b.change("mute", True)
        self.assertEqual(self.server.values[-1], ("/live/tracks/2/mute", (True,), 0))
        self.assertEqual(self.model.translate("/live/tracks/1/mute", batch["generation"] - 1), "/live/tracks/2/mute")
        self.song.change("tracks", [self.a, new])
        self.live.tick()
        self.assertEqual(self.server.batches[-1]["removed"], ["/live/tracks/2", "/tracks/3"])
        self.assertEqual((self.live.listening, self.b.heard["mute"]), (0, []))
        self.assertEqual(self.model.counts()["properties"], 7)
        self.assertIs(self.model.translate("/live/tracks/2/mute", batch["generation"]), None)

    def test_a_property_live_cannot_observe_is_polled_while_listened(self):
        self.ask("listen", "/live/tracks/0/color", True, 1, "LISTEN")
        self.assertEqual((self.live.listening, self.live.polling), (0, 1))
        before = len(self.server.values)
        self.live.tick()
        self.assertEqual(len(self.server.values), before)      # unchanged: nothing reported
        self.a.color = 9
        self.live.tick()
        self.assertEqual(self.server.values[-1], ("/live/tracks/0/color", (9,), 0))
        self.ask("listen", "/live/tracks/0/color", False, 0, "IGNORE")
        self.assertEqual((self.live.polling, self.live.polled_nodes), (0, set()))

    def test_a_write_is_applied_numbered_and_answered_to_its_writer(self):
        # a write arrives as the core's Write, handed over by on_write(defer=True)
        from prism_oscquery.net.server import Write
        self.ask("write", Write("/live/tempo", (128.0,), "client", None, 7), 0.0)
        self.assertEqual(self.song.tempo, 128.0)
        self.assertEqual(self.server.applied[-1], ("/live/tempo", (128.0,), 7, "client"))

    def test_a_structure_listener_live_refuses_is_named(self):
        """A relation nobody watches is a relation whose later contents never
        reach the address space: which one it was has to be readable."""
        song = Song(tempo=120.0)
        song.tracks = [Track(song, mute=False, name="A", color=1)]

        def refuse(callback):
            raise RuntimeError("Main track has no send amounts!")

        song.add_tracks_listener = refuse       # Live refuses to be watched on this relation
        model = Model(lambda: song, self.logged.append, table=TABLE)
        model.build()
        self.assertEqual(model.unpublished["structure listener refused by Live"], 1)
        named = list(model.refused)
        self.assertEqual(len(named), 1)
        self.assertIn("tracks", named[0])
        self.assertIn("Main track has no send amounts!", named[0])
        self.assertEqual(model.counts()["refused"], dict(model.refused))

    def test_disconnecting_removes_every_listener(self):
        self.ask("listen", "/live/tracks/1/mute", True, 1, "LISTEN")
        self.ask("listen", "/live/tempo", True, 1, "LISTEN")
        self.live.disconnect()
        self.assertEqual((self.live.listening, self.b.heard["mute"], self.song.heard["tempo"],
                          self.song.heard["tracks"]), (0, [], [], []))
        self.assertEqual(self.model.nodes, {})


if __name__ == "__main__":
    unittest.main()
