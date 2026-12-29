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


class Written(unittest.TestCase):
    """Clips of the Session and files put in the arrangement, whose last clip ends at beat 224."""

    def setUp(self):
        self.d = Device(device.fake_set.arranged())
        self.song = self.d.song
        self.d.connect("w")

    def send(self, address, *values, typetags=None):
        self.d.send("w", address, *values, **({"typetags": typetags} if typetags else {}))
        self.settled()

    def settled(self):
        for _ in range(4):
            self.d.settle()
        self.assertFalse(self.d.live._copies.busy)
        self.assertEqual(self.song._undo_open, 0)

    def clips(self, track, start=224):
        return [(c.name, c.start_time, c.end_time) for c in self.song.tracks[track].arrangement_clips if c.start_time >= start]

    def test_a_clip_at_a_time(self):
        address = f"{T}/duplicate_clip_to_arrangement"
        self.assertEqual(self.d.get(T)["CONTENTS"]["duplicate_clip_to_arrangement"]["TYPE"], "sf")
        self.send(address, f"{T}/clip_slots/0/clip", 240.0, typetags="sf")
        self.assertEqual(self.clips(0), [("Bass A", 240, 244)])
        self.assertEqual(self.song.undo_steps, 1)
        self.send(address, f"{T}/clip_slots/1/clip", 248, typetags="si")       # a client that sends whole numbers as such
        self.assertEqual(self.clips(0)[1:], [("Bass B", 248, 256)])

    def test_the_wrong_clip_changes_nothing_and_is_logged(self):
        self.send("/live/tracks/2/duplicate_clip_to_arrangement", f"{T}/clip_slots/0/clip", 240.0, typetags="sf")
        self.assertEqual(self.clips(2), [])
        self.assertIn("different types", self.d.said("call /live/tracks/2/duplicate_clip_to_arrangement")[-1])

    def test_an_audio_file(self):
        address = "/live/tracks/2/create_audio_clip"
        self.send(address, os.path.abspath("/sounds/kick.wav"), 232.0, typetags="sf")
        self.assertEqual(self.clips(2), [("kick.wav", 232, 240)])
        for path in ("kick.wav", "\\\\server\\share\\kick.wav", "//server/share/kick.wav", "/\\server/kick.wav", ""):
            self.send(address, path, 300.0, typetags="sf")
            self.assertEqual(len(self.clips(2)), 1, path)

    def test_a_scene_after_the_last_clip(self):
        """As long as its longest clip, 16 beats; the clip of 4 is there four times."""
        self.send("/live/scenes/0/duplicate_to_arrangement")
        self.assertEqual(self.clips(0), [("Bass A", 224 + n * 4, 228 + n * 4) for n in range(4)])
        self.assertEqual(self.clips(1), [("Lead A", 224, 240)])
        self.assertEqual(self.clips(2), [])
        self.assertEqual([(c.name, c.time) for c in self.song.cue_points][-1], ("Verse", 224))
        self.assertEqual(self.song.current_song_time, 0.0, "the position is where it was")
        self.assertEqual(self.song.undo_steps, 1)

    def test_the_position_goes_back_where_it_was(self):
        self.song.current_song_time = 2.0
        self.d.settle()
        for address in ("/live/scenes/0/duplicate_to_arrangement", "/live/scenes/1/duplicate_to_arrangement"):
            self.d.send("w", address)
        self.settled()
        self.assertEqual(self.song.current_song_time, 2.0)

    def test_two_scenes_without_a_step_are_two_undos(self):
        """In the same tick: the second waits for the locator of the first, in the first one's step."""
        from prism_oscquery.osc import encode_bundle, encode_message
        self.d.send_udp(encode_bundle([encode_message(f"/live/scenes/{n}/duplicate_to_arrangement", [], "") for n in (0, 1)]))
        self.settled()
        self.assertEqual([(c.name, c.time) for c in self.song.cue_points][-2:], [("Verse", 224), ("Scene 2", 240)])
        self.assertEqual(self.song.undo_steps, 2)

    def test_undo_waits_for_the_locator(self):
        from prism_oscquery.osc import encode_bundle, encode_message
        self.d.send_udp(encode_bundle([encode_message("/live/scenes/0/duplicate_to_arrangement", [], ""),
                                       encode_message("/live/undo", [], ""), encode_message("/live/delete_track", [2], "i")]))
        self.settled()
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step", "undo", "begin_undo_step", "end_undo_step"])

    def test_live_started_on_the_way(self):
        """In Live itself, before the position is there: the clips are copied, with no locator, and the position is left alone."""
        turn = self.song.turn

        def play():
            turn()
            if self.song._position == 224:
                object.__setattr__(self.song, "is_playing", True)
        object.__setattr__(self.song, "turn", play)
        self.send("/live/scenes/0/duplicate_to_arrangement")
        self.assertEqual((len(self.song.cue_points), len(self.clips(0))), (5, 4))
        self.assertEqual(self.song.undo_steps, 1)

    def test_play_waits_for_the_position(self):
        """Sent with the copy, or as a write: Live plays from where it was."""
        from prism_oscquery.osc import encode_message
        write = encode_message("/transport/play", [True], "T")
        for n, (play, later) in enumerate(((encode_message("/live/start_playing", [], ""), False), (write, False), (write, True))):
            object.__setattr__(self.song, "is_playing", False)
            self.song.current_song_time = 2.0
            self.d.settle()
            started = []
            heard = lambda: started.append(self.song._position)
            object.__setattr__(self.song, "start_playing", lambda: setattr(self.song, "is_playing", True))
            self.song.add_is_playing_listener(heard)
            self.d.server._datagram(encode_message("/live/scenes/0/duplicate_to_arrangement", [], ""), ("198.51.100.9", 5000))
            if later:                       # else in the tick of the copy
                self.d.server._step(self.d.now)
                self.d.live.tick()
                self.assertTrue(self.d.live._copies.busy)
            self.d.server._datagram(play, ("198.51.100.9", 5000))
            self.settled()
            self.song.remove_is_playing_listener(heard)
            self.assertEqual(started, [2.0])
            self.assertEqual(len(self.song.cue_points), 6 + n)

    def test_a_position_a_client_writes_meanwhile(self):
        self.d.server._do(self.d.server.core.ws_binary("w", self.message("/live/scenes/0/duplicate_to_arrangement"), self.d.now))
        self.d.server._do(self.d.server.core.ws_binary("w", self.message("/live/current_song_time", 64.0), self.d.now))
        self.settled()
        self.assertEqual(self.song.current_song_time, 64.0)
        self.assertEqual(self.song.cue_points[-1].time, 224)

    def message(self, address, *values):
        from prism_oscquery.osc import encode_message
        return encode_message(address, list(values), None)

    def test_the_locator_and_the_clips_in_one_tick(self):
        """Nothing Live does between two ticks can part them."""
        seen, turn = set(), self.song.turn

        def look():
            seen.add((len(self.song.cue_points), len(self.clips(0)), self.song._undo_open))
            turn()
        object.__setattr__(self.song, "turn", look)
        self.send("/live/scenes/0/duplicate_to_arrangement")
        self.assertEqual(seen, {(5, 0, 0), (6, 4, 0)})

    def test_a_locator_live_does_not_make(self):
        now = [0.0]
        self.d.live.clock = lambda: now.__setitem__(0, now[0] + 0.1) or now[0]
        object.__setattr__(self.song, "set_or_delete_cue", lambda: None)
        self.d.send("w", "/live/scenes/0/duplicate_to_arrangement")
        for _ in range(10):
            self.d.settle()
        self.settled()
        self.assertIn("Live did not make it", self.d.said("no locator 'Verse'")[-1])

    def test_an_audio_clip_that_is_not_warped(self):
        """Its loop is in seconds, and its length is not its own: 5 s at 120 bpm are 10 beats, 12 in whole bars."""
        slot = self.song.tracks[2].clip_slots[1]
        for key, value in dict(warping=False, looping=False, loop_start=0.0, loop_end=5.0, length=8.0).items():
            object.__setattr__(slot.clip, key, value)
        object.__setattr__(self.song.tracks[0].clip_slots[1].clip, "length", 4.0)
        self.send("/live/scenes/1/duplicate_to_arrangement")
        self.assertEqual(self.clips(0), [("Bass B", 224 + n * 4, 228 + n * 4) for n in range(3)])
        self.assertEqual(self.clips(2), [("Drums B", 224, 234)], "whole, though Live cuts the copy at 4 s")

    def test_scenes_one_after_the_other_are_one_undo(self):
        for address in ("/live/begin_undo_step", "/live/scenes/0/duplicate_to_arrangement",
                        "/live/scenes/1/duplicate_to_arrangement", "/live/end_undo_step"):
            self.d.send("w", address)
        self.settled()
        self.assertEqual([(c.name, c.time) for c in self.song.cue_points][-2:], [("Verse", 224), ("Scene 2", 240)])
        self.assertEqual(self.clips(0)[-1], ("Bass B", 240, 248))
        self.assertEqual(self.song.undo_steps, 1)

    def test_a_time_and_a_length(self):
        self.send("/live/scenes/1/duplicate_to_arrangement", 256.0, 32.0)
        self.assertEqual(self.clips(2), [("Drums B", at, at + 8) for at in (256, 264, 272, 280)])
        self.assertEqual(self.song.cue_points[-1].time, 256)

    def test_a_clip_that_does_not_loop_is_there_once(self):
        object.__setattr__(self.song.tracks[0].clip_slots[0].clip, "looping", False)
        self.send("/live/scenes/0/duplicate_to_arrangement")
        self.assertEqual(len(self.clips(0)), 1)

    def test_a_locator_that_is_there_stays(self):
        cues = list(self.song.cue_points)
        self.send("/live/scenes/0/duplicate_to_arrangement", 128.0)
        self.assertEqual(self.song.cue_points, cues)
        self.assertEqual([c.name for c in self.song.tracks[1].arrangement_clips if c.start_time == 128], ["Lead A"])

    def test_no_locator_while_live_plays(self):
        object.__setattr__(self.song, "is_playing", True)
        self.send("/live/scenes/0/duplicate_to_arrangement")
        self.assertEqual(len(self.song.cue_points), 5)
        self.assertEqual(len(self.clips(0)), 4)

    def test_refused(self):
        for address, values, why in (("/live/scenes/2/duplicate_to_arrangement", (), "no clip"),
                                     ("/live/scenes/0/duplicate_to_arrangement", (float("nan"),), "finite")):
            self.send(address, *values)
            self.assertIn(why, self.d.said(f"call {address}")[-1])
        self.assertEqual(self.clips(0), [])

    def test_a_track_live_refuses_does_not_keep_the_others_out(self):
        def refuse(clip, time):
            raise RuntimeError("No, says Live")
        object.__setattr__(self.song.tracks[0], "duplicate_clip_to_arrangement", refuse)
        self.send("/live/scenes/0/duplicate_to_arrangement")
        self.assertEqual(self.clips(1), [("Lead A", 224, 240)])
        self.assertIn("Bass: No, says Live", self.d.said("call /live/scenes/0/duplicate_to_arrangement")[-1])


if __name__ == "__main__":
    unittest.main()
