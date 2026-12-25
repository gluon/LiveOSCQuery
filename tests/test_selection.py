# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""References to objects, the selection first (docs/decisions.md,
2026-12-24): a property that holds another object of the tree is a string
leaf holding that object's address, "/live/tracks/3", empty when it holds
nothing; read, followed with Live's listener, written with an address where
Live lets it be set; an object that moves is told at its new address.

On tools/fake_set.py's set (tests/device.py): the first track is selected,
its first device too, and its first clip is the detail clip.

    .venv/bin/python -m unittest discover tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from device import Device  # noqa: E402

import fake_set  # noqa: E402

TRACK = "/live/view/selected_track"


def values_of(got, address):
    return [v[0] for a, v in got if a == address]


class Read(unittest.TestCase):
    def setUp(self):
        self.d = Device()

    def test_each_reference_is_the_address_of_its_object(self):
        self.assertEqual(self.d.value(TRACK), "/live/tracks/0")
        self.assertEqual(self.d.value("/live/view/detail_clip"), "/live/tracks/0/clip_slots/0/clip")
        self.assertEqual(self.d.value("/live/view/highlighted_clip_slot"), "/live/tracks/0/clip_slots/0")
        self.assertEqual(self.d.value("/live/tracks/0/view/selected_device"), "/live/tracks/0/devices/0")

    def test_nothing_is_an_empty_string(self):
        self.assertEqual(self.d.value("/live/view/selected_scene"), "")
        self.assertEqual(self.d.value("/live/tracks/1/view/selected_device"), "")

    def test_in_the_tree_with_their_value(self):
        tree = self.d.get("/live/view")
        self.assertEqual(tree["CONTENTS"]["selected_track"]["VALUE"], ["/live/tracks/0"])
        self.assertEqual(tree["CONTENTS"]["selected_track"]["TYPE"], "s")
        self.assertEqual(tree["CONTENTS"]["selected_track"]["ACCESS"], 3)
        self.assertEqual(tree["CONTENTS"]["selected_parameter"]["ACCESS"], 1, "Live does not set it")
        self.assertEqual(self.d.get("/live/tracks/0/view")["CONTENTS"]["selected_device"]["ACCESS"], 1)


class Follow(unittest.TestCase):
    def setUp(self):
        self.d = Device()
        self.d.connect("c")
        self.d.listen("c", TRACK)
        self.d.take("c")

    def test_a_selection_made_in_live_is_sent(self):
        self.assertEqual(self.d.song.view.listeners("selected_track"), 1)
        self.d.song.view.selected_track = self.d.song.tracks[2]
        self.d.settle()
        self.assertEqual(values_of(self.d.take("c"), TRACK), ["/live/tracks/2"])

    def test_the_selected_object_moves_and_its_new_address_is_sent(self):
        """Live tells no listener of it: the selection did not change, its address did."""
        song = self.d.song
        song.tracks = [fake_set.Track(song, "New")] + song.tracks
        self.d.settle()
        self.assertEqual(values_of(self.d.take("c"), TRACK), ["/live/tracks/1"])
        self.assertEqual(self.d.value("/live/view/detail_clip"), "/live/tracks/1/clip_slots/0/clip")

    def test_the_selected_object_leaves_the_tree(self):
        song = self.d.song
        song.tracks = song.tracks[1:]
        self.d.settle()
        self.assertEqual(values_of(self.d.take("c"), TRACK), [""])


class Write(unittest.TestCase):
    def setUp(self):
        self.d = Device()
        self.d.connect("w")

    def test_an_address_selects_its_object(self):
        self.d.send("w", TRACK, "/live/tracks/1")
        self.assertIs(self.d.song.view.selected_track, self.d.song.tracks[1])
        self.assertEqual(self.d.value(TRACK), "/live/tracks/1")
        self.d.send("w", "/live/view/detail_clip", "")
        self.assertIsNone(self.d.song.view.detail_clip)

    def test_an_address_that_names_no_object_changes_nothing(self):
        self.d.take("w")
        self.d.send("w", TRACK, "/live/tracks/9")
        self.assertIs(self.d.song.view.selected_track, self.d.song.tracks[0])
        self.assertIn("'/live/tracks/9' is no object of the tree", self.d.said(f"write {TRACK}")[-1])
        self.assertEqual(values_of(self.d.take("w"), TRACK), ["/live/tracks/0"], "the writer gets what Live holds")


if __name__ == "__main__":
    unittest.main()
