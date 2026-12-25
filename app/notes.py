# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The notes of a MIDI clip as one JSON string, read and written whole.

Read: {"notes": [...]}, each note with the fields Max's get_notes_extended
gives, in that order: note_id, pitch, start_time, duration, velocity, mute,
probability, velocity_deviation, release_velocity; pitch and note_id as
integers, mute as 0 or 1, the others as numbers; sorted by start time, then
pitch. Live's Clip.get_all_notes_extended() is the source: every note of the
clip, wherever it lies.

Written: the same document replaces every note of the clip, all or nothing,
in one undo step of Live. The document is checked whole before Live is
touched: a field missing or out of its range, a field unknown, a text that
is not JSON, and nothing changes. note_id is ignored: Live gives the new
notes their own. Only pitch, start_time and duration are required; the
others take Live's defaults (velocity 100, mute 0, probability 1,
velocity_deviation 0, release_velocity 64).

Everything here runs on Live's thread.
"""

from __future__ import annotations

import json
import math
import types

FIELDS = ("note_id", "pitch", "start_time", "duration", "velocity", "mute", "probability", "velocity_deviation",
          "release_velocity")
DEFAULTS = {"velocity": 100.0, "mute": False, "probability": 1.0, "velocity_deviation": 0.0,
            "release_velocity": 64.0}
REQUIRED = ("pitch", "start_time", "duration")
# field -> (lowest, highest); a duration must also be above 0
BOUNDS = {"pitch": (0, 127), "velocity": (0.0, 127.0), "probability": (0.0, 1.0),
          "velocity_deviation": (-127.0, 127.0), "release_velocity": (0.0, 127.0)}


class NotesError(ValueError):
    """Why a document of notes is refused; nothing was changed in Live."""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def as_dict(note):
    """A note read from Live, Live.Clip.MidiNote or a dict, as the JSON gives it."""
    get = note.get if isinstance(note, dict) else lambda f, d=None: getattr(note, f, d)
    out = {}
    for f in FIELDS:
        v = get(f, None)
        if f in ("note_id", "pitch"):
            out[f] = int(v) if v is not None else None
        elif f == "mute":
            out[f] = 1 if v else 0
        else:
            out[f] = float(v) if v is not None else None
    return out


def read(clip):
    """The clip's notes as a JSON string."""
    notes = sorted((as_dict(n) for n in clip.get_all_notes_extended()),
                   key=lambda n: (n["start_time"], n["pitch"], n["note_id"] or 0))
    return json.dumps({"notes": notes}, separators=(",", ":"))


def parse(text):
    """The note specifications of a document, as keyword arguments, or
    NotesError with the first thing refused."""
    if not isinstance(text, str):
        raise NotesError("a JSON string is expected")
    try:
        doc = json.loads(text)
    except ValueError as e:
        raise NotesError(f"not JSON: {e}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("notes"), list):
        raise NotesError('{"notes": [...]} is expected')
    if set(doc) - {"notes"}:
        raise NotesError(f"unknown member {sorted(set(doc) - {'notes'})[0]!r}")
    specs = []
    for i, note in enumerate(doc["notes"]):
        if not isinstance(note, dict):
            raise NotesError(f"note {i}: an object is expected")
        unknown = set(note) - set(FIELDS)
        if unknown:
            raise NotesError(f"note {i}: unknown field {sorted(unknown)[0]!r}")
        fields = dict(DEFAULTS)
        for f in REQUIRED:
            if f not in note:
                raise NotesError(f"note {i}: {f} is missing")
        for f, v in note.items():
            if f == "note_id":
                continue
            if f == "mute":
                if v not in (0, 1, True, False) or (isinstance(v, float) and not v.is_integer()):
                    raise NotesError(f"note {i}: mute is 0 or 1, got {v!r}")
                fields[f] = bool(v)
                continue
            if not _number(v):
                raise NotesError(f"note {i}: {f} is a number, got {v!r}")
            if f == "pitch":
                if not float(v).is_integer():
                    raise NotesError(f"note {i}: pitch is a whole number, got {v!r}")
                v = int(v)
            lo_hi = BOUNDS.get(f)
            if lo_hi and not lo_hi[0] <= v <= lo_hi[1]:
                raise NotesError(f"note {i}: {f} is {lo_hi[0]} to {lo_hi[1]}, got {v!r}")
            if f == "duration" and v <= 0:
                raise NotesError(f"note {i}: duration is above 0, got {v!r}")
            fields[f] = v if f == "pitch" else float(v)
        specs.append(fields)
    return specs


def spec(fields):
    """Live.Clip.MidiNoteSpecification of a note's fields; outside Live, an
    object with the same attributes (tools/fake_set.py takes it)."""
    try:
        import Live
    except ImportError:
        return types.SimpleNamespace(**fields)
    return Live.Clip.MidiNoteSpecification(**fields)


def write(song, clip, text):
    """Replace every note of `clip` with the document `text`, in one undo
    step of `song`. NotesError, and nothing changed, if the document is
    refused; if Live refuses the new notes, the old ones are put back, and if
    it refuses those too, the step is undone: a clip is never left empty by a
    write that failed."""
    new = tuple(spec(f) for f in parse(text))
    old = list(clip.get_all_notes_extended())
    old_ids = [int(n.note_id) for n in old]
    # what could fail in building the notes fails here, before Live is touched
    back = tuple(spec({k: v for k, v in as_dict(n).items() if k != "note_id"}) for n in old)
    whole = True                    # the clip holds the old notes, or the new ones
    song.begin_undo_step()
    try:
        if old_ids:
            clip.remove_notes_by_id(old_ids)
            whole = False           # not before: refused, there is nothing to undo
        try:
            if new:
                clip.add_new_notes(new)
        except Exception:
            # all or nothing: what was added goes, what was there comes back
            now = [int(n.note_id) for n in clip.get_all_notes_extended()]
            if now:
                clip.remove_notes_by_id(now)
            if back:
                clip.add_new_notes(back)
            whole = True
            raise
        whole = True
    finally:
        song.end_undo_step()
        if not whole:
            song.undo()


def add_note(clip, values):
    """add_note: pitch, start time, duration, velocity, mute (0 or 1); one
    note added to the clip, the others kept."""
    pitch, start_time, duration, velocity, mute = values
    text = json.dumps({"notes": [{"pitch": pitch, "start_time": start_time, "duration": duration,
                                  "velocity": velocity, "mute": mute}]})
    fields = parse(text)[0]
    clip.add_new_notes((spec(fields),))
