# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The arrangement: the clips of a track there as one JSON string, read only,
and a scene of the Session copied into it.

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
import math
import os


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


def end(song):
    """Where the last clip of the arrangement ends, at the next bar, in beats."""
    last = 0.0
    for track in song.tracks:
        if has(track):
            for clip in track.arrangement_clips:
                last = max(last, float(clip.end_time))
    return _bars(song, last)


def _bars(song, beats):
    """`beats`, made whole bars of the time signature of now."""
    bar = 4.0 * song.signature_numerator / song.signature_denominator
    return math.ceil(beats / bar - 1e-6) * bar


def _beats(song, clip):
    """The length of a clip in beats: an audio clip that is not warped has it in seconds."""
    seconds = bool(clip.is_audio_clip) and not clip.warping
    return float(clip.length) * (float(song.tempo) / 60.0 if seconds else 1.0)


COPIES = 512                # of one clip in one section, at most


def duplicate_scene(song, index, time=-1.0, length=0.0):
    """The clips of scene `index` copied into the arrangement at `time` (below
    0: after the last clip there), for `length` beats (0: its longest clip, in
    whole bars). A clip that loops is repeated to the end of the section, and
    its last copy can go past it; one that does not is there once. What the
    copies fall on is replaced, as Live does; the rest stays.

    A locator with the scene's name is made at the start of the section, but
    where there is one already, or while Live plays: Live makes one at the
    playing position only.

    A clip Live refuses (a frozen track) is left out, and the others are
    copied; RuntimeError then says which."""
    found = [(track, slot.clip) for track, slot in
             ((track, track.clip_slots[index]) for track in song.tracks if index < len(track.clip_slots)) if slot.has_clip]
    if not found:
        raise ValueError("the scene has no clip")
    if not (math.isfinite(time) and math.isfinite(length)):
        raise ValueError("a time and a length are finite numbers of beats")
    start = end(song) if time < 0 else float(time)
    stop = start + (float(length) if length > 0 else _bars(song, max(_beats(song, clip) for _, clip in found)))
    refused = []
    for track, clip in found:
        at = start
        try:
            for _ in range(COPIES if clip.looping else 1):
                after = float(track.duplicate_clip_to_arrangement(clip, at).end_time)
                if after <= at + 1e-3 or after >= stop - 1e-3:
                    break
                at = after
        except RuntimeError as e:
            refused.append(f"{track.name}: {e}")
    _locate(song, start, str(song.scenes[index].name) or f"Scene {index + 1}")
    if refused:
        raise RuntimeError("; ".join(refused))


def _locate(song, time, name):
    """A locator at `time`, if Live can make it there."""
    def there():
        return next((cue for cue in song.cue_points if abs(cue.time - time) < 1e-3), None)
    if song.is_playing or there() is not None:      # set_or_delete_cue() would take away the one that is there
        return
    before = song.current_song_time
    song.current_song_time = time
    if abs(song.current_song_time - time) < 1e-3:
        song.set_or_delete_cue()
        cue = there()
        if cue is not None:
            cue.name = name
    song.current_song_time = before


def audio_file(path):
    """The path of an audio file of this computer, as Live's create_audio_clip
    takes it. Not one on a server: on Windows, opening \\\\server\\file gives that
    server this computer's credentials, and any client can call this."""
    if not isinstance(path, str) or not path:
        raise TypeError("the audio file is given by its absolute path, a string")
    if path.replace("\\", "/").startswith("//"):
        raise ValueError("a file of this computer only, not \\\\server\\file")
    if not os.path.isabs(path):
        raise ValueError(f"{path!r} is no absolute path")
    return path
