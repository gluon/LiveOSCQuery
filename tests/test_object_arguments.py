# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A function that takes a Live object takes its address (docs/decisions.md,
2026-12-24): /live/view/select_device "/live/tracks/0/devices/0",
<slot>/duplicate_clip_to "/live/tracks/1/clip_slots/1". A function's
optional arguments are taken if sent, else Live's defaults apply.

On tools/fake_set.py's set (tests/device.py).

    .venv/bin/python -m unittest discover tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from device import Device  # noqa: E402

from app import lom  # noqa: E402


class ByAddress(unittest.TestCase):
    def setUp(self):
        self.d = Device()
        self.d.connect("w")
        self.song = self.d.song

    def test_select_device(self):
        device = self.song.tracks[1].devices[0]
        self.d.send("w", "/live/view/select_device", "/live/tracks/1/devices/0")
        self.assertEqual(self.song.view.selected, [(device, True)])
        self.assertEqual(self.d.get("/live/view")["CONTENTS"]["select_device"]["TYPE"], "s")

    def test_select_device_with_its_optional_argument(self):
        self.d.send("w", "/live/view/select_device", "/live/tracks/2/devices/0", False, typetags="sF")
        self.assertEqual(self.song.view.selected, [(self.song.tracks[2].devices[0], False)])

    def test_duplicate_clip_to(self):
        self.d.send("w", "/live/tracks/0/clip_slots/0/duplicate_clip_to", "/live/tracks/1/clip_slots/1")
        target = self.song.tracks[1].clip_slots[1]
        self.assertTrue(target.has_clip)
        self.assertEqual(len(target.clip.get_all_notes_extended()), 3)

    def test_two_calls_in_a_frame_are_two(self):
        from prism_oscquery.osc import encode_bundle, encode_message
        self.d.send_udp(encode_bundle([
            encode_message("/live/tracks/0/clip_slots/0/duplicate_clip_to", ["/live/tracks/1/clip_slots/0"], "s"),
            encode_message("/live/tracks/0/clip_slots/0/duplicate_clip_to", ["/live/tracks/1/clip_slots/1"], "s")]))
        self.assertTrue(self.song.tracks[1].clip_slots[0].has_clip)
        self.assertTrue(self.song.tracks[1].clip_slots[1].has_clip)

    def refused(self, address, values, typetags, why):
        self.d.send("w", address, *values, typetags=typetags)
        lines = self.d.said(f"call {address}")
        self.assertTrue(lines, self.d.lines)
        self.assertIn(why, lines[-1])

    def test_an_address_that_names_no_object(self):
        self.refused("/live/view/select_device", ["/live/tracks/9/devices/0"], "s", "is no object of the tree")
        self.assertEqual(self.song.view.selected, [])

    def test_an_object_live_refuses(self):
        """A device where Live wants a clip slot: Live's own error is logged."""
        self.refused("/live/tracks/0/clip_slots/0/duplicate_clip_to", ["/live/tracks/1/devices/0"], "s",
                     "failed")
        self.assertFalse(self.song.tracks[1].clip_slots[0].has_clip)

    def test_a_number_where_an_address_is_expected(self):
        self.refused("/live/view/select_device", [1], "i", "a Live object is given by its address")

    def test_too_many_or_too_few(self):
        self.refused("/live/view/select_device", ["/live/tracks/1/devices/0", True, 1], "sTi",
                     "takes 1 to 2 argument(s), 3 sent")
        self.refused("/live/tracks/0/clip_slots/0/duplicate_clip_to", [], "", "takes 1 argument(s), 0 sent")
        self.assertEqual(self.song.view.selected, [])


class Optional(unittest.TestCase):
    def setUp(self):
        self.d = Device()
        self.d.connect("w")
        self.slot = self.d.song.tracks[0].clip_slots[0]

    def test_fire_without_arguments_takes_live_s_defaults(self):
        self.d.send("w", "/live/tracks/0/clip_slots/0/fire", typetags="")
        self.assertEqual(self.slot.fired, [()])

    def test_fire_with_the_arguments_of_its_overload(self):
        self.d.send("w", "/live/tracks/0/clip_slots/0/fire", 4.0, 2, True, typetags="fiT")
        self.assertEqual(self.slot.fired, [(4.0, 2, True)])
        self.d.send("w", "/live/tracks/0/clip_slots/0/fire", 8.0, typetags="f")
        self.assertEqual(self.slot.fired[-1], (8.0,))

    def test_the_shape_read_from_the_table(self):
        info = lom.load()["classes"]["ClipSlot.ClipSlot"]["functions"]["fire"]
        self.assertEqual(lom.function_shape(info), ("Pulse", 0, (float, int, bool)))
        info = lom.load()["classes"]["Song.Song.View"]["functions"]["select_device"]
        self.assertEqual(lom.function_shape(info), ("Str", 1, (lom.OBJECT, bool)))


if __name__ == "__main__":
    unittest.main()
