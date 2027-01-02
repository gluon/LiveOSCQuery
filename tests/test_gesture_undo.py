# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A gesture holds an undo step of Live (app/live.py, docs/checks/undo.md):
a parameter's begin_gesture opens it, the last end_gesture closes it, and
writes without a gesture are applied as before. The script ends a gesture
with no write for 5 s, and closes the step before any other function, before
a clip's notes are written, when it disconnects, and when the parameter of
the last gesture open leaves the tree.

On tools/fake_set.py's set (tests/device.py), whose Song keeps a journal of
begin_undo_step, end_undo_step and undo, and whose parameters keep their
begin_gesture and end_gesture calls.

    .venv/bin/python -m unittest tests.test_gesture_undo
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from device import Device  # noqa: E402

from prism_oscquery.osc import encode_bundle, encode_message  # noqa: E402

VOL1 = "/live/tracks/0/mixer_device/volume"
VOL2 = "/live/tracks/1/mixer_device/volume"
VOL3 = "/live/tracks/2/mixer_device/volume"
NOTES = "/live/tracks/0/clip_slots/0/clip/notes"


class Gesture(unittest.TestCase):
    def setUp(self):
        self.d = Device()
        self.d.connect("w")
        self.d.live.clock = lambda: self.d.now
        self.song = self.d.song
        self.vol1 = self.song.tracks[0].mixer_device.volume
        self.vol2 = self.song.tracks[1].mixer_device.volume

    def stream(self, n=50, address=VOL1 + "/value", who="w"):
        for i in range(n):
            self.d.send(who, address, 0.85 - 0.4 * (i + 1) / n)

    def open(self):
        return self.song._undo_open

    # 0. a function that changes the content of the set has a step of its own

    def test_a_clip_created_or_deleted_is_one_undo_step(self):
        slots = self.song.tracks[0].clip_slots
        empty = next(i for i, slot in enumerate(slots) if not slot.has_clip)
        for function, values, there in (("create_clip", (4.0,), True), ("delete_clip", (), False)):
            self.song.journal.clear()
            self.d.send("w", f"/live/tracks/0/clip_slots/{empty}/{function}", *values)
            self.assertEqual(slots[empty].has_clip, there)
            self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"], function)

    def test_the_step_is_closed_when_live_refuses(self):
        self.d.send("w", "/live/delete_track", 99)
        self.assertEqual((self.open(), self.song.journal), (0, ["begin_undo_step", "end_undo_step"]))

    def test_the_transport_has_none(self):
        for address in ("/live/start_playing", "/live/stop_playing", "/live/undo"):
            self.d.send("w", address)
        self.assertNotIn("begin_undo_step", self.song.journal)

    def test_a_step_held_by_the_client_is_left_to_it(self):
        self.d.send("w", "/live/begin_undo_step")
        self.d.send("w", "/live/create_midi_track", 0)
        self.d.send("w", "/live/create_midi_track", 0)
        self.d.send("w", "/live/end_undo_step")
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"])
        self.d.send("w", "/live/begin_undo_step")       # and the client goes away
        self.d.now += 61
        self.song.journal.clear()
        self.d.send("w", "/live/create_midi_track", 0)
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"])

    def test_the_functions_that_edit(self):
        from app.live import EDITS
        for name in ("create_clip", "delete_track", "duplicate_clip_to", "insert_device", "capture_midi", "crop", "remove_notes",
                     "clear_all_envelopes", "clear", "export_to_clip_slot", "add_new_notes", "store_variation", "move_device", "set_or_delete_cue"):
            self.assertTrue(EDITS.match(name), name)
        for name in ("fire", "stop", "start_playing", "undo", "redo", "tap_tempo", "jump_by", "scrub", "move_playing_pos",
                     "select_device", "begin_undo_step", "store_chosen_bank", "set_fire_button_state", "cropped"):
            self.assertFalse(EDITS.match(name), name)

    # 1. the step opens at begin_gesture only

    def test_fifty_writes_in_a_gesture_are_one_undo_step(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.assertEqual(self.open(), 1)
        self.stream()
        self.assertEqual(self.open(), 1, "still open while the gesture lasts")
        self.d.send("w", VOL1 + "/end_gesture")
        self.assertEqual(self.open(), 0)
        self.assertEqual(self.song.undo_steps, 1)
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"])

    def test_writes_without_a_gesture_open_no_step(self):
        self.stream()
        self.d.now += 10
        self.d.settle()
        self.assertEqual(self.song.journal, [])
        self.assertAlmostEqual(self.d.value(VOL1 + "/value"), 0.45, places=5)

    def test_a_write_in_the_same_frame_as_begin_gesture_is_in_the_step(self):
        seen = []
        self.vol1.add_value_listener(lambda: seen.append(self.song._undo_open))
        self.d.send_udp(encode_bundle([encode_message(VOL1 + "/begin_gesture", [], ""),
                                       encode_message(VOL1 + "/value", [0.5], "f")]))
        self.assertTrue(seen)
        self.assertEqual(set(seen), {1}, "applied with the step open")

    def test_a_begin_gesture_refused_opens_no_step(self):
        self.d.send("w", VOL1 + "/begin_gesture", 1.0)
        self.assertTrue(self.d.said(f"call {VOL1}/begin_gesture"))
        self.assertEqual(self.song.journal, [])

    # 2. gestures at once share one step

    def test_two_parameters_share_one_step_closed_at_the_last_end(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.d.send("w", VOL2 + "/begin_gesture")
        self.stream(10)
        self.stream(10, VOL2 + "/value")
        self.d.send("w", VOL1 + "/end_gesture")
        self.assertEqual(self.open(), 1, "the second gesture holds it")
        self.d.send("w", VOL2 + "/end_gesture")
        self.assertEqual(self.open(), 0)
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"])

    def test_two_clients_on_one_parameter(self):
        self.d.connect("x")
        self.d.send("w", VOL1 + "/begin_gesture")
        self.d.send("x", VOL1 + "/begin_gesture")
        self.d.send("w", VOL1 + "/end_gesture")
        self.assertEqual(self.open(), 1, "the other client's gesture holds it")
        self.d.send("x", VOL1 + "/end_gesture")
        self.assertEqual(self.open(), 0)
        self.assertEqual(self.song.undo_steps, 1)

    # 3. a gesture with no write for 5 s is ended by the script

    def test_a_still_finger_keeps_the_step(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.stream(10)
        self.d.now += 4.5
        self.d.settle()
        self.assertEqual(self.open(), 1, "4.5 s with no write")
        self.stream(10)
        self.d.now += 4.5
        self.d.settle()
        self.assertEqual(self.open(), 1, "the count starts again at each write")

    def test_a_gesture_left_open_is_ended_after_5_s(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.stream(10)
        self.d.now += 5
        self.d.settle()
        self.assertEqual(self.open(), 0)
        self.assertEqual(self.vol1.gestures, ["begin", "end"], "end_gesture called in Live")
        self.assertTrue(self.d.said(f"gesture on {VOL1} ended by the script: no write in 5 s"))
        self.d.send("w", VOL1 + "/end_gesture")          # late: forwarded, nothing else
        self.assertEqual(self.vol1.gestures, ["begin", "end", "end"])
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"])

    def test_the_gesture_left_open_ends_and_the_other_goes_on(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.d.send("w", VOL2 + "/begin_gesture")
        for _ in range(3):
            self.d.now += 2
            self.stream(2, VOL2 + "/value")
        self.assertEqual(self.vol1.gestures, ["begin", "end"])
        self.assertEqual(self.open(), 1, "the second gesture still writes")
        self.d.send("w", VOL2 + "/end_gesture")
        self.assertEqual(self.open(), 0)

    # 4. the step closes before another function, before notes, at unload, when the parameter goes

    def test_another_function_closes_the_step_first(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.stream(10)
        self.d.send("w", "/live/undo")
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step", "undo"])
        self.d.send("w", VOL1 + "/end_gesture")
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step", "undo"])

    def test_a_new_gesture_after_another_function_opens_a_new_step(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.d.send("w", "/live/undo")
        self.d.send("w", VOL2 + "/begin_gesture")
        self.assertEqual(self.open(), 1)
        self.d.send("w", VOL1 + "/end_gesture")
        self.d.send("w", VOL2 + "/end_gesture")
        self.assertEqual(self.open(), 0)
        self.assertEqual(self.song.undo_steps, 2)

    def steps_seen(self, n=10):
        """The undo steps open in Live at each write of a stream to VOL1."""
        seen = []
        self.vol1.add_value_listener(lambda: seen.append(self.song._undo_open))
        self.stream(n)
        self.vol1.remove_value_listener(self.vol1._heard["value"][-1])
        return seen

    def test_a_function_in_a_gesture_and_the_rest_of_the_gesture_in_a_step(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.stream(10)
        self.d.send("w", "/live/tracks/0/clip_slots/0/fire")
        self.assertEqual(self.open(), 0, "closed before the function")
        seen = self.steps_seen()
        self.assertTrue(seen)
        self.assertEqual(set(seen), {1}, "each write after it in a step")
        self.d.send("w", VOL1 + "/end_gesture")
        self.assertEqual(self.open(), 0)
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step", "begin_undo_step", "end_undo_step"])
        self.assertEqual(self.song.undo_steps, 2)

    def test_notes_in_a_gesture_and_the_rest_of_the_gesture_in_a_step(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.stream(10)
        doc = {"notes": [{"pitch": 60, "start_time": 0.0, "duration": 1.0}]}
        self.d.send("w", NOTES, json.dumps(doc))
        seen = self.steps_seen()
        self.assertTrue(seen)
        self.assertEqual(set(seen), {1})
        self.d.send("w", VOL1 + "/end_gesture")
        self.assertEqual(self.open(), 0)
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"] * 3,
                         "the gesture's, the notes', the rest of the gesture's")

    def test_a_write_without_a_gesture_opens_no_step_again(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.d.send("w", "/live/undo")
        self.stream(10, VOL2 + "/value")
        self.assertEqual(self.open(), 0)
        self.d.send("w", VOL1 + "/end_gesture")
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step", "undo"])

    def test_a_gesture_ended_by_the_script_opens_no_step_again(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.d.now += 5
        self.d.settle()
        self.stream(10)
        self.assertEqual(self.open(), 0)
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"])

    def test_notes_written_close_the_step_first(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        doc = {"notes": [{"pitch": 60, "start_time": 0.0, "duration": 1.0}]}
        self.d.send("w", NOTES, json.dumps(doc))
        self.assertEqual(self.song.journal,
                         ["begin_undo_step", "end_undo_step", "begin_undo_step", "end_undo_step"])
        self.assertEqual(self.open(), 0)
        self.assertEqual(len(json.loads(self.d.value(NOTES))["notes"]), 1)

    def test_the_script_unloaded_closes_the_step(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.d.live.disconnect()
        self.assertEqual(self.open(), 0)
        self.assertEqual(self.vol1.gestures, ["begin", "end"])

    def test_a_parameter_removed_during_its_gesture_closes_the_step(self):
        self.d.send("w", VOL3 + "/begin_gesture")
        self.assertEqual(self.open(), 1)
        self.song.tracks = self.song.tracks[:2]
        self.d.settle()
        self.assertNotIn(VOL3 + "/value", self.d.server.core.leaves)
        self.assertEqual(self.open(), 0)
        self.d.now += 10
        self.d.settle()
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"])

    # 5. begin_gesture and end_gesture reach Live; begin_undo_step and end_undo_step unchanged

    def test_the_gestures_reach_live(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.d.send("w", VOL1 + "/end_gesture")
        self.assertEqual(self.vol1.gestures, ["begin", "end"])

    def test_a_clients_own_undo_step_is_as_before(self):
        self.d.send("w", "/live/begin_undo_step")
        self.stream(10)
        self.d.send("w", "/live/end_undo_step")
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step"])
        self.assertEqual(self.song.undo_steps, 1)

    def test_a_clients_own_undo_step_during_a_gesture_closes_the_gestures_first(self):
        self.d.send("w", VOL1 + "/begin_gesture")
        self.d.send("w", "/live/begin_undo_step")
        self.assertEqual(self.song.journal, ["begin_undo_step", "end_undo_step", "begin_undo_step"])
        self.d.send("w", VOL1 + "/end_gesture")
        self.assertEqual(self.open(), 1, "the client's own step is the client's to close")


if __name__ == "__main__":
    unittest.main()
