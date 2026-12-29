# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The clips of a track in the arrangement, as one JSON string, read only.

{"clips": [...]}, in Live's order: the clip at place n is the object
<track>/arrangement_clips/<n>. Each has the names Live gives its properties:
name, start_time and end_time in beats from the start of the arrangement,
color (an integer, 0xRRGGBB), muted (0 or 1), is_midi_clip (0 or 1).

A page that draws an arrangement needs these six values of every clip, and
nothing else: read one by one they are thousands of questions, and the
clips' containers hold dozens of leaves each.

Runs on Live's thread.
"""

from __future__ import annotations

import json


def has(track):
    """Whether Live gives this track clips in the arrangement: it raises for
    the main track, the returns and the groups."""
    try:
        track.arrangement_clips
    except (AttributeError, RuntimeError):
        return False
    return True


def read(track):
    """The clips of the track in the arrangement, as a JSON string."""
    clips = [{"name": str(c.name), "start_time": round(float(c.start_time), 6), "end_time": round(float(c.end_time), 6),
              "color": int(c.color), "muted": int(bool(c.muted)), "is_midi_clip": int(bool(c.is_midi_clip))}
             for c in track.arrangement_clips]
    return json.dumps({"clips": clips}, separators=(",", ":"), ensure_ascii=False)
