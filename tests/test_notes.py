# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The notes of a MIDI clip (docs/decisions.md, 2026-12-24): <clip>/notes,
a JSON string {"notes": [...]} with the fields of Max's get_notes_extended,
read only by a GET of that address, never with the tree; written whole, all
or nothing, in one undo step of Live; a document refused changes nothing and
is said in the log. <clip>/add_note adds one note, for tools without JSON.

On tools/fake_set.py's set (tests/device.py): the first track's first clip
holds three notes.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from device import Device  # noqa: E402

from prism_oscquery.osc import encode_bundle, encode_message  # noqa: E402

from app import notes  # noqa: E402

CLIP = "/live/tracks/0/clip_slots/0/clip"
NOTES = CLIP + "/notes"


def strip(doc):
    return [{k: v for k, v in n.items() if k != "note_id"} for n in json.loads(doc)["notes"]]


class Read(unittest.TestCase):
    def setUp(self):
        self.d = Device()
        self.clip = self.d.song.tracks[0].clip_slots[0].clip

    def test_the_fields_of_max_in_their_order(self):
        doc = json.loads(self.d.value(NOTES))
        self.assertEqual(list(doc), ["notes"])
        self.assertEqual(doc["notes"][1], {"note_id": 2, "pitch": 38, "start_time": 1.0, "duration": 0.25,
                                           "velocity": 90.0, "mute": 0, "probability": 0.5,
                                           "velocity_deviation": 0.0, "release_velocity": 64.0})
        self.assertEqual(doc["notes"][2]["mute"], 1)

    def test_never_read_with_the_tree(self):
        for path in (CLIP, "/live/tracks/0", "/"):
            with self.subTest(path):
                self.assertNotIn(NOTES, self.d.server._not_fresh(path))
        self.d.value(NOTES)                          # read once by its address: held by the server now
        tree = self.d.get(CLIP)
        self.assertEqual(tree["CONTENTS"]["notes"]["TYPE"], "s")
        self.assertNotIn("VALUE", tree["CONTENTS"]["notes"], "a value held is not written in the tree either")
        self.assertEqual(tree["CONTENTS"]["notes"]["ACCESS"], 3)

    def test_only_midi_clips_have_them(self):
        slot = self.d.song.tracks[2].clip_slots[0]           # the audio track
        slot.create_clip(4.0)
        self.d.settle()
        audio = "/live/tracks/2/clip_slots/0/clip"
        self.assertIn(audio + "/name", self.d.server.core.leaves)
        self.assertNotIn(audio + "/notes", self.d.server.core.leaves)
        self.assertNotIn(audio + "/add_note", self.d.server.core.leaves)
        self.assertIn(CLIP + "/add_note", self.d.server.core.leaves)

    def test_a_client_that_listens_follows_them(self):
        self.d.connect("c")
        self.d.listen("c", NOTES)
        self.assertEqual(self.clip.listeners("notes"), 1)
        self.d.take("c")
        self.clip.add_new_notes([__import__("fake_set").spec(60, 3.0, 0.5)])
        self.d.settle()
        got = [v[0] for a, v in self.d.take("c") if a == NOTES]
        self.assertEqual(len(json.loads(got[-1])["notes"]), 4)
        self.d.listen("c", NOTES, command="IGNORE")
        self.assertEqual(self.clip.listeners("notes"), 0)


class Write(unittest.TestCase):
    def setUp(self):
        self.d = Device()
        self.d.connect("w")
        self.clip = self.d.song.tracks[0].clip_slots[0].clip
        self.before = self.d.value(NOTES)

    def test_read_written_back_and_read_again_the_same_but_their_ids(self):
        self.d.send("w", NOTES, self.before)
        after = self.d.value(NOTES)
        self.assertEqual(strip(after), strip(self.before))
        self.assertNotEqual(json.loads(after)["notes"][0]["note_id"], json.loads(self.before)["notes"][0]["note_id"])
        self.assertEqual(self.d.song.undo_steps, 1)

    def test_a_write_replaces_every_note_in_one_undo_step(self):
        doc = {"notes": [{"pitch": 60, "start_time": 0.0, "duration": 1.0},
                         {"pitch": 64, "start_time": 1.0, "duration": 1.0, "velocity": 80, "mute": 1}]}
        self.d.send("w", NOTES, json.dumps(doc))
        got = json.loads(self.d.value(NOTES))["notes"]
        self.assertEqual([(n["pitch"], n["velocity"], n["mute"]) for n in got], [(60, 100.0, 0), (64, 80.0, 1)])
        self.assertEqual(self.d.song.undo_steps, 1)
        self.assertEqual(self.d.song._undo_open, 0)

    def test_an_empty_list_removes_every_note(self):
        self.d.send("w", NOTES, '{"notes": []}')
        self.assertEqual(json.loads(self.d.value(NOTES)), {"notes": []})

    def test_the_writer_gets_the_notes_with_their_new_ids(self):
        self.d.take("w")
        self.d.send("w", NOTES, self.before)
        got = [v[0] for a, v in self.d.take("w") if a == NOTES]
        self.assertEqual(len(got), 1, "what Live holds differs from what it wrote: the ids")
        self.assertEqual(strip(got[0]), strip(self.before))

    def refused(self, text, why):
        self.d.send("w", NOTES, text)
        self.assertEqual(self.d.value(NOTES), self.before, "nothing changed")
        self.assertEqual(self.d.song.undo_steps, 0, "Live was not touched")
        lines = self.d.said(f"write {NOTES}")
        self.assertTrue(lines, self.d.lines)
        self.assertIn(why, lines[-1])
        self.assertLess(len(lines[-1]), 400, "a long document is cut in the log")

    def test_text_that_is_not_json(self):
        self.refused('{"notes": [' + "x" * 2000, "not JSON")

    def test_a_document_of_another_shape(self):
        self.refused('[1, 2]', '{"notes": [...]} is expected')
        self.refused('{"notes": [], "extra": 1}', "unknown member 'extra'")

    def test_one_bad_note_refuses_them_all(self):
        good = {"pitch": 60, "start_time": 0.0, "duration": 1.0}
        for bad, why in (({"pitch": 128, "start_time": 0, "duration": 1}, "pitch is 0 to 127"),
                         ({"pitch": 60.5, "start_time": 0, "duration": 1}, "pitch is a whole number"),
                         ({"pitch": 60, "start_time": 0, "duration": 0}, "duration is above 0"),
                         ({"pitch": 60, "start_time": 0}, "duration is missing"),
                         ({"pitch": 60, "start_time": "0", "duration": 1}, "start_time is a number"),
                         ({"pitch": 60, "start_time": 0, "duration": 1, "mute": 2}, "mute is 0 or 1"),
                         ({"pitch": 60, "start_time": 0, "duration": 1, "probability": 2}, "probability is 0.0"),
                         ({"pitch": 60, "start_time": 0, "duration": 1, "colour": 1}, "unknown field 'colour'")):
            with self.subTest(why):
                self.refused(json.dumps({"notes": [good, bad]}), why)

    def test_live_refusing_the_new_notes_puts_the_old_ones_back(self):
        clip = self.clip
        add = clip.add_new_notes
        calls = []

        def failing(specs):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("Live refuses")
            return add(specs)
        object.__setattr__(clip, "add_new_notes", failing)
        self.d.send("w", NOTES, json.dumps({"notes": [{"pitch": 1, "start_time": 0, "duration": 1}]}))
        self.assertEqual(strip(self.d.value(NOTES)), strip(self.before))
        self.assertEqual(self.d.song.undo_steps, 1, "one undo step, which undoes nothing")
        self.assertIn("Live refuses", self.d.said(f"write {NOTES}")[-1])

    def test_live_refusing_every_note_leaves_the_clip_as_it_was(self):
        """Neither the new notes nor the old ones can be added: the step is undone."""
        clip, song = self.clip, self.d.song
        kept = list(clip._notes)

        def failing(specs):
            raise RuntimeError("Live refuses")

        def undo():
            self.assertEqual(song._undo_open, 0, "the step is closed before it is undone")
            object.__setattr__(clip, "_notes", list(kept))
        object.__setattr__(clip, "add_new_notes", failing)
        object.__setattr__(song, "undo", undo)
        self.d.send("w", NOTES, json.dumps({"notes": [{"pitch": 1, "start_time": 0, "duration": 1}]}))
        self.assertEqual(strip(self.d.value(NOTES)), strip(self.before))

    def test_live_refusing_to_remove_the_old_notes_undoes_nothing(self):
        """Nothing was removed: an undo there would take back the user's last action."""
        clip, song, undone = self.clip, self.d.song, []

        def failing(ids):
            raise RuntimeError("Live refuses")
        object.__setattr__(clip, "remove_notes_by_id", failing)
        object.__setattr__(song, "undo", lambda: undone.append(1))
        self.d.send("w", NOTES, json.dumps({"notes": [{"pitch": 1, "start_time": 0, "duration": 1}]}))
        self.assertEqual(self.d.value(NOTES), self.before)
        self.assertEqual(undone, [])
        self.assertEqual(song._undo_open, 0)
        self.assertIn("Live refuses", self.d.said(f"write {NOTES}")[-1])

    def test_a_note_that_cannot_be_built_leaves_live_untouched(self):
        def failing(fields):
            raise TypeError("no such class")
        with unittest.mock.patch.object(notes, "spec", failing):
            self.d.send("w", NOTES, json.dumps({"notes": [{"pitch": 1, "start_time": 0, "duration": 1}]}))
        self.assertEqual(strip(self.d.value(NOTES)), strip(self.before))
        self.assertEqual(self.d.song.undo_steps, 0, "Live was not touched")


class AddNote(unittest.TestCase):
    def setUp(self):
        self.d = Device()
        self.d.connect("w")

    def test_one_note_added_the_others_kept(self):
        self.d.send("w", CLIP + "/add_note", 72, 3.0, 0.5, 110, 0, typetags="iffii")
        got = json.loads(self.d.value(NOTES))["notes"]
        self.assertEqual(len(got), 4)
        self.assertEqual({k: got[-1][k] for k in ("pitch", "start_time", "duration", "velocity", "mute")},
                         {"pitch": 72, "start_time": 3.0, "duration": 0.5, "velocity": 110.0, "mute": 0})

    def test_every_call_of_a_frame_counts(self):
        """The core keeps the last value of an address in a frame: a call is
        taken before it, so that four notes sent at once are four notes."""
        data = encode_bundle([encode_message(CLIP + "/add_note", [60 + i, float(i), 0.5, 100.0, 0.0], "fffff")
                              for i in range(4)])
        self.d.send_udp(data)
        self.assertEqual(len(json.loads(self.d.value(NOTES))["notes"]), 7)

    def test_a_note_refused_is_said(self):
        self.d.send("w", CLIP + "/add_note", 200, 0.0, 1.0, 100.0, 0.0, typetags="fffff")
        self.assertEqual(len(json.loads(self.d.value(NOTES))["notes"]), 3)
        self.assertIn("pitch is 0 to 127", self.d.said(f"call {CLIP}/add_note")[-1])


class Parse(unittest.TestCase):
    def test_defaults_are_lives(self):
        self.assertEqual(notes.parse('{"notes": [{"pitch": 60, "start_time": 0, "duration": 1}]}'),
                         [{"velocity": 100.0, "mute": False, "probability": 1.0, "velocity_deviation": 0.0,
                           "release_velocity": 64.0, "pitch": 60, "start_time": 0.0, "duration": 1.0}])

    def test_note_id_is_ignored(self):
        self.assertNotIn("note_id", notes.parse('{"notes": [{"note_id": 9, "pitch": 1, "start_time": 0, '
                                                '"duration": 1}]}')[0])


if __name__ == "__main__":
    unittest.main()
