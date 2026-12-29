# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The arrangement: the clips of a track there, one by one and as one JSON
string (app/arrangement.py), and the locators.

On tools/fake_set.py's arranged(): five sections, a locator at the start of
each, three tracks with clips and a group, which has none.

    .venv/bin/python -m unittest tests.test_arrangement
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import device  # noqa: E402
from device import Device  # noqa: E402

T = "/live/tracks/0"
CLIPS = f"{T}/arrangement"


class Arrangement(unittest.TestCase):
    def setUp(self):
        self.d = Device(device.fake_set.arranged())
        self.track = self.d.song.tracks[0]
        self.d.connect("c")

    def clips(self, address=CLIPS):
        return json.loads(self.d.value(address))["clips"]

    def test_the_clips_of_a_track_in_one_value(self):
        self.assertEqual([(c["name"], c["start_time"], c["end_time"]) for c in self.clips()],
                         [("Intro", 0, 32), ("Break", 96, 128), ("Drop", 128, 192), ("Outro", 192, 224)])
        self.assertEqual(self.clips()[0], {"name": "Intro", "start_time": 0.0, "end_time": 32.0, "color": 0x3AB5C9,
                                           "muted": 0, "is_midi_clip": 1})
        self.assertEqual(self.clips("/live/tracks/2/arrangement")[0]["is_midi_clip"], 0)

    def test_the_place_in_the_list_is_the_address_of_the_clip(self):
        for n, clip in enumerate(self.clips()):
            self.assertEqual(self.d.value(f"{T}/arrangement_clips/{n}/name"), clip["name"])
            self.assertEqual(self.d.value(f"{T}/arrangement_clips/{n}/start_time"), clip["start_time"])

    def test_read_only_and_never_read_with_the_tree(self):
        leaf = self.d.get(T)["CONTENTS"]["arrangement"]
        self.assertEqual((leaf["TYPE"], leaf["ACCESS"]), ("s", 1))
        self.assertNotIn("VALUE", leaf)

    def test_a_track_that_has_none(self):
        """A group: Live raises where the property is read."""
        self.assertNotIn("arrangement", self.d.get("/live/tracks/3")["CONTENTS"])
        self.assertIn("name", self.d.get("/live/tracks/3")["CONTENTS"])

    def test_a_clip_moved_or_renamed_is_told_and_nothing_else(self):
        self.d.listen("c", CLIPS)
        self.d.take("c")
        clip = self.track.arrangement_clips[0]
        object.__setattr__(clip, "start_time", 8.0)         # nothing says so in Live's list of clips
        self.poll()
        heard = [json.loads(v[0])["clips"] for a, v in self.d.take("c") if a == CLIPS]
        self.assertEqual([clips[0]["start_time"] for clips in heard], [8.0])
        self.poll()
        self.assertEqual([a for a, _ in self.d.take("c") if a == CLIPS], [])

    def poll(self):
        self.d.live._read_at.clear()                        # half a second later
        self.d.settle()

    def test_polled_twice_a_second_at_most(self):
        """Live ticks ten times a second: a long arrangement is not read each time."""
        self.d.listen("c", CLIPS)
        reads, clips = [], self.track.arrangement_clips

        class Counted(list):
            def __iter__(self):
                reads.append(1)
                return super().__iter__()
        object.__setattr__(self.track, "arrangement_clips", Counted(clips))
        for _ in range(20):
            self.d.live._poll()
        self.assertLessEqual(len(reads), 1)
        self.d.listen("c", CLIPS, command="IGNORE")
        self.assertEqual(self.d.live._read_at, {})

    def test_the_locators(self):
        self.assertEqual([self.d.value(f"/live/cue_points/{n}/name") for n in range(5)], ["Intro", "Verse", "Break", "Drop", "Outro"])
        self.assertEqual(self.d.value("/live/cue_points/3/time"), 128.0)
        self.d.send("c", "/live/cue_points/3/jump")
        self.d.settle()
        self.assertEqual(self.d.song.current_song_time, 128.0)

    def test_a_locator_added_or_taken_away(self):
        cues = self.d.song.cue_points
        self.d.song.cue_points = cues[:1] + [device.fake_set.CuePoint(self.d.song, "Bridge", 48)] + cues[2:]
        self.d.settle()
        self.assertEqual(self.d.value("/live/cue_points/1/name"), "Bridge")
        self.d.song.cue_points = cues[:1]
        self.d.settle()
        self.assertEqual(self.d.get("/live/cue_points")["CONTENTS"].keys(), {"0"})


if __name__ == "__main__":
    unittest.main()
