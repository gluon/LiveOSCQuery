# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The scale of the set and of a clip, scale_intervals: a list of whole
numbers in Live (vector:int in app/lom_table.json), which no leaf of one
type holds. Up to 0.2.0 it was not published, and /live/scale_intervals
answered 404. Since 0.3.0 it is a JSON array in a string, as value_items,
read with the tree and followed by Live's own listener.

On tools/fake_set.py's set, whose song and clips are in C major.

    .venv/bin/python -m unittest tests.test_scale
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from device import Device  # noqa: E402

SONG = "/live/scale_intervals"
CLIP = "/live/tracks/0/clip_slots/0/clip/scale_intervals"
MINOR = (0, 2, 3, 5, 7, 8, 10)


class Scale(unittest.TestCase):
    def setUp(self):
        self.d = Device()

    def test_the_song_s_scale(self):
        self.assertEqual(json.loads(self.d.value(SONG)), [0, 2, 4, 5, 7, 9, 11])
        self.d.song.scale_intervals = MINOR
        self.assertEqual(json.loads(self.d.value(SONG)), list(MINOR))

    def test_in_the_tree_read_only(self):
        leaf = self.d.get("/live")["CONTENTS"]["scale_intervals"]
        self.assertEqual((leaf["TYPE"], leaf["ACCESS"]), ("s", 1))
        self.assertEqual(json.loads(leaf["VALUE"][0]), [0, 2, 4, 5, 7, 9, 11])
        self.d.connect("w")
        self.d.send("w", SONG, "[0, 1]")
        self.assertEqual(self.d.song.scale_intervals, (0, 2, 4, 5, 7, 9, 11))

    def test_followed(self):
        self.d.connect("c")
        self.d.listen("c", SONG)
        self.assertEqual(self.d.song.listeners("scale_intervals"), 1)
        self.d.take("c")
        self.d.song.scale_intervals = (0, 2, 4, 7, 9)
        self.d.settle()
        self.assertEqual([v for a, v in self.d.take("c") if a == SONG], [("[0, 2, 4, 7, 9]",)])
        self.d.listen("c", SONG, command="IGNORE")
        self.assertEqual(self.d.song.listeners("scale_intervals"), 0)

    def test_a_clip_s_scale(self):
        clip = self.d.song.tracks[0].clip_slots[0].clip
        self.assertEqual(json.loads(self.d.value(CLIP)), [0, 2, 4, 5, 7, 9, 11])
        clip.scale_intervals = MINOR
        self.assertEqual(json.loads(self.d.value(CLIP)), list(MINOR))

    def test_not_published_where_live_has_none(self):
        """Live before 12 has no scale: nothing to publish, and nothing breaks."""
        song = self.d.song
        del song.scale_intervals
        d = Device(song)
        self.assertNotIn("scale_intervals", d.get("/live")["CONTENTS"])
        self.assertIn("tempo", d.get("/live")["CONTENTS"])


if __name__ == "__main__":
    unittest.main()
