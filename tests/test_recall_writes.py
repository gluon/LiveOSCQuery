# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A preset recall in Live, 2026-12-23: every write handed to Live's side is
applied or refused with its line in the log, and a recall of the values just
read changes nothing.

Two findings of that run, against fake Live objects:
- 36, then 51 writes reached Live's side and were neither applied nor
  refused: a write queued for an object Live replaced under the same address
  (a Simpler's sample) was dropped without a word, and so was a write whose
  address had left the tree.
- Live reads a track's automatic name with its number (`1-707 Core Kit`,
  `A-Reverb`); writing that same name back made it the track's own name.
  A second recall the same day showed it again for the tracks, through the
  schema's `/tracks/N/name`, a second address of the same name.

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

from prism_oscquery.net.server import Write  # noqa: E402

from app.introspect import class_name  # noqa: E402
from app.live import LiveSide  # noqa: E402
from app.lom import Model  # noqa: E402


class Obj:
    """A Live object: a pointer, a parent, and listeners per property."""

    count = 0

    def __init__(self, parent=None, **values):
        Obj.count += 1
        self.__dict__["_live_ptr"] = Obj.count
        self.__dict__["canonical_parent"] = parent
        self.__dict__["heard"] = {}
        self.__dict__["sets"] = []
        self.__dict__.update(values)

    def __setattr__(self, name, value):
        """Every set the device makes, as Live sees it."""
        self.sets.append((name, value))
        self.__dict__[name] = value

    def __getattr__(self, name):
        if name.startswith("add_") and name.endswith("_listener"):
            return lambda callback: self.heard.setdefault(name[4:-9], []).append(callback)
        if name.startswith("remove_") and name.endswith("_listener"):
            return lambda callback: self.heard[name[7:-9]].remove(callback)
        raise AttributeError(name)

    def change(self, name, value):
        """As Live does: the value, then the listeners."""
        self.__dict__[name] = value
        for callback in list(self.heard.get(name, ())):
            callback()


class Song(Obj):
    pass


class Track(Obj):
    pass


class Sample(Obj):
    pass


for cls in (Song, Track, Sample):
    cls.__module__ = cls.__qualname__ = cls.__name__      # Live's class names: Track.Track has the schema's aliases


def prop(settable=True, observe=True):
    return {"set": settable, "observe": observe, "doc": ""}


TABLE = {"classes": {
    class_name(Song): {"properties": {"tempo": prop(), "tracks": prop(False)}, "functions": {}},
    class_name(Track): {"properties": {"mute": prop(), "name": prop(), "sample": prop(False)}, "functions": {}},
    class_name(Sample): {"properties": {"gain": prop()}, "functions": {}},
}}


class Server:
    def __init__(self):
        self.applied, self.batches = [], []

    def from_live(self, address, values, number=0):
        pass

    def applied_write(self, write, values):
        self.applied.append((write.address, values, write.number))

    def set_fresh(self, address, fresh):
        pass

    def apply_tree(self, batch):
        self.batches.append(batch)


class RecallWrites(unittest.TestCase):
    def setUp(self):
        self.song = Song(tempo=120.0)
        self.a = Track(self.song, mute=False, name="1-707 Core Kit")
        self.a.__dict__["sample"] = Sample(self.a, gain=0.4)
        self.b = Track(self.song, mute=False, name="2-Audio")
        self.b.__dict__["sample"] = Sample(self.b, gain=0.4)
        self.song.__dict__["tracks"] = [self.a, self.b]
        self.logged = []
        self.model = Model(lambda: self.song, self.logged.append, table=TABLE)
        self.server = Server()
        self.inbox = queue.SimpleQueue()
        self.live = LiveSide(self.model, self.server, self.logged.append, self.inbox)
        self.model.build()
        self.number = 0

    def write(self, address, value, generation=None):
        """A client's write, as the server hands it over: stamped with the
        tree's generation the server knew when it forwarded it."""
        self.number += 1
        generation = self.model.generation if generation is None else generation
        self.inbox.put(("write", Write(address, (value,), "client", 0.0, self.number), 0.0, generation))

    def test_a_write_queued_before_live_replaced_the_object_reaches_the_new_one(self):
        before = self.model.generation
        self.a.change("sample", Sample(self.a, gain=0.4))     # Live gives the Simpler a new sample
        self.live.tick()
        self.assertGreater(self.model.generation, before)
        self.write("/live/tracks/0/sample/gain", 0.9, generation=before)
        self.live.tick()
        self.assertEqual(self.a.sample.gain, 0.9)
        self.assertEqual(self.live.counts["writes"], 1)
        self.assertEqual(self.live.counts["failed"], 0)
        self.assertEqual(self.server.applied[-1], ("/live/tracks/0/sample/gain", (0.9,), 1))

    def test_a_write_to_an_address_that_left_the_tree_is_refused_and_logged(self):
        before = self.model.generation
        self.song.change("tracks", [self.a])                   # track 2 deleted in Live
        self.live.tick()
        self.write("/live/tracks/1/mute", True, generation=before)
        self.live.tick()
        self.assertEqual((self.live.counts["writes"], self.live.counts["failed"]), (1, 1))
        lines = [line for line in self.logged if "/live/tracks/1/mute" in line]
        self.assertEqual(len(lines), 1, self.logged)
        self.assertIn(" failed: ", lines[0])

    def test_every_write_handed_over_is_applied_or_refused_with_a_line(self):
        before = self.model.generation
        self.a.change("sample", Sample(self.a, gain=0.4))
        self.song.change("tracks", [self.a])
        self.live.tick()
        self.write("/live/tracks/0/sample/gain", 0.7, generation=before)
        self.write("/live/tracks/1/sample/gain", 0.7, generation=before)
        self.write("/live/tracks/0/mute", True)
        self.write("/live/tempo", 130.0)
        self.live.tick()
        counts = self.live.counts
        self.assertEqual(counts["writes"] + counts["coalesced"], self.number)
        self.assertEqual(counts["failed"], sum(" failed: " in line for line in self.logged))
        self.assertEqual(counts["failed"], 1)

    def test_writing_back_the_name_just_read_changes_nothing_in_live(self):
        self.a.sets.clear()
        self.write("/live/tracks/0/name", "1-707 Core Kit")
        self.live.tick()
        self.assertEqual(self.a.sets, [])
        self.assertEqual((self.live.counts["writes"], self.live.counts["failed"]), (1, 0))
        self.assertEqual(self.server.applied[-1], ("/live/tracks/0/name", ("1-707 Core Kit",), 1))

    def test_writing_back_the_name_at_the_schema_s_address_changes_nothing_in_live(self):
        self.a.sets.clear()
        self.write("/tracks/1/name", "1-707 Core Kit")
        self.live.tick()
        self.assertEqual(self.a.sets, [])
        self.assertEqual((self.live.counts["writes"], self.live.counts["failed"]), (1, 0))
        self.assertEqual(self.server.applied[-1], ("/tracks/1/name", ("1-707 Core Kit",), 1))

    def test_a_new_name_at_the_schema_s_address_is_still_written(self):
        self.a.sets.clear()
        self.write("/tracks/1/name", "Kick")
        self.live.tick()
        self.assertEqual(self.a.sets, [("name", "Kick")])

    def test_a_new_name_is_still_written(self):
        self.a.sets.clear()
        self.write("/live/tracks/0/name", "Kick")
        self.live.tick()
        self.assertEqual(self.a.sets, [("name", "Kick")])
        self.assertEqual(self.a.name, "Kick")

    def test_another_value_equal_to_live_s_is_still_written(self):
        """Only the name: writing a parameter its own value is what a client
        asks, and Live takes it without a change of the set."""
        self.a.sets.clear()
        self.write("/live/tracks/0/mute", False)
        self.live.tick()
        self.assertEqual(self.a.sets, [("mute", False)])


if __name__ == "__main__":
    unittest.main()
