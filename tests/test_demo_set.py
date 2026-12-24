# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""What tools/demo_set.py builds, checked without Live.

    .venv/bin/python -m unittest discover tests
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import demo_set  # noqa: E402


class DemoSet(unittest.TestCase):
    def test_eight_tracks_at_most_each_with_live_devices(self):
        self.assertLessEqual(len(demo_set.TRACKS), 8)
        self.assertEqual(len({t.name for t in demo_set.TRACKS}), len(demo_set.TRACKS))
        for t in demo_set.TRACKS:
            self.assertTrue(t.devices, t.name)
            self.assertIn(t.kind, ("midi", "audio"))

    def test_midi_tracks_come_first_so_the_order_holds_on_a_new_set(self):
        kinds = [t.kind for t in demo_set.TRACKS]
        self.assertEqual(kinds, sorted(kinds, key=lambda k: k != "midi"))

    def test_four_named_scenes_and_clips_only_where_live_can_make_them(self):
        self.assertEqual(len(demo_set.SCENES), 4)
        for t in demo_set.TRACKS:
            if t.clips:
                self.assertEqual(t.kind, "midi", t.name)        # an audio clip needs a file
            for s, (name, length) in t.clips.items():
                self.assertIn(s, range(len(demo_set.SCENES)))
                self.assertGreater(length, 0)

    def test_three_hues_for_the_tracks_and_grey_for_the_returns(self):
        hues = {t.color for t in demo_set.TRACKS}
        self.assertEqual(hues, {demo_set.RHYTHM, demo_set.SYNTHS, demo_set.VOICE})
        self.assertNotIn(demo_set.NEUTRAL, hues)
        for t in demo_set.TRACKS:                                # one hue per family, together
            same = [u.name for u in demo_set.TRACKS if u.color == t.color]
            names = [u.name for u in demo_set.TRACKS]
            self.assertEqual(same, names[names.index(same[0]):names.index(same[0]) + len(same)])

    def test_pads_are_on_drum_racks_with_distinct_notes(self):
        for t in demo_set.TRACKS:
            if t.pads:
                self.assertEqual(t.devices[0], "Drum Rack", t.name)
                notes = [p.note for p in t.pads]
                self.assertEqual(len(set(notes)), len(notes))
                self.assertTrue(all(0 <= n <= 127 for n in notes))

    def test_the_sends_match_the_returns(self):
        for t in demo_set.TRACKS:
            self.assertEqual(len(t.sends), len(demo_set.RETURNS), t.name)
            self.assertTrue(all(0.0 <= a <= 1.0 for a in t.sends))
            self.assertTrue(0.0 <= t.volume <= 1.0 and -1.0 <= t.pan <= 1.0)

    def test_tracks_in_live_take_the_parts_of_their_kind_in_order(self):
        kinds = [t.kind for t in demo_set.TRACKS]
        self.assertEqual([t for _, t in demo_set.assign(kinds)], demo_set.TRACKS)
        audio_first = sorted(kinds, key=lambda k: k != "audio")
        got = demo_set.assign(audio_first)
        self.assertEqual([t.kind for _, t in got], audio_first)
        self.assertEqual([t.name for _, t in got if t.kind == "midi"],
                         [t.name for t in demo_set.TRACKS if t.kind == "midi"])
        with self.assertRaises(SystemExit):
            demo_set.assign(kinds + ["midi"])

    def test_drums_at_minus_6_db_through_the_schema(self):
        drums = demo_set.TRACKS[0]
        self.assertEqual((drums.name, drums.volume_db), ("Drums", -6.0))
        self.assertIn("track 1 Drums (midi, colour 48, -6 dB)", "\n".join(demo_set.plan()))

    def test_the_plan_prints(self):
        lines = demo_set.plan()
        self.assertTrue(lines[0].startswith("tempo"))
        self.assertTrue(lines[-1].startswith("scenes:"))


if __name__ == "__main__":
    unittest.main()
