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

import collections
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
    """The length of a clip in beats. An audio clip that is not warped has its
    loop in seconds, and a `length` that is not its own (measured in Live
    12.4.16: 8.0 for 5 s, at 120 bpm as at 60)."""
    if clip.is_audio_clip and not clip.warping:
        return (float(clip.loop_end) - float(clip.loop_start)) * float(song.tempo) / 60.0
    return float(clip.length)


COPIES = 512                # of one clip in one section, at most

# What duplicate_scene() leaves to do: a locator called `name` at `time`, then the position back to
# `home`. `refused`: what Live refused to copy, a text.
Section = collections.namedtuple("Section", "time name home refused")


def duplicate_scene(song, index, time=-1.0, length=0.0):
    """The clips of scene `index` copied into the arrangement at `time` (below
    0: after the last clip there), for `length` beats (0: its longest clip, in
    whole bars). A clip that loops is repeated to the end of the section, and
    its last copy can go past it; one that does not is there once. What the
    copies fall on is replaced, as Live does; the rest stays. A clip that Live
    refuses to copy is left out, and the others are copied. Returns a Section,
    for Locators."""
    found = [(track, slot.clip) for track, slot in
             ((track, track.clip_slots[index]) for track in song.tracks if index < len(track.clip_slots)) if slot.has_clip]
    if not found:
        raise ValueError("the scene has no clip")
    if not (math.isfinite(time) and math.isfinite(length)):
        raise ValueError("a time and a length are finite numbers of beats")
    home = song.current_song_time           # Live takes the position to a clip it copies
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
    return Section(start, str(song.scenes[index].name) or f"Scene {index + 1}", home, "; ".join(refused))


class Locators:
    """The locators of the sections that were copied, made one after the other.

    Live makes a locator at the playing position only, and has a position that
    was written at its next tick, not before: each takes a tick or two. go()
    is called at each tick, and says when all is done. While Live plays, its
    position is left alone: no locator."""

    PATIENCE = 2.0          # seconds for Live to have a position, or to show a locator

    def __init__(self, log, clock):
        self.log, self.clock = log, clock
        self.left = collections.deque()
        self.home = None    # where the position was before the first copy
        self._made = False  # the first locator left was asked of Live
        self._since = None  # when it was begun; None: at the next tick

    @property
    def busy(self):
        return self.home is not None

    def add(self, section):
        if self.home is None:
            self.home = section.home
        self.left.append(section)

    def _next(self):
        self.left.popleft()
        self._made, self._since = False, None

    def go(self, song):
        """One tick. True when nothing is left to do."""
        if song.is_playing:
            self.stop()
            return True
        begun = self._since is not None
        while self.left:
            time, name = self.left[0][:2]
            cue = next((c for c in song.cue_points if _same(c.time, time)), None)
            if cue is not None:             # the one just made, or one that was there and stays as it is
                if self._made:
                    cue.name = name
                self._next()
                begun = False
                continue
            if begun and not self._made and _same(song.current_song_time, time):
                song.set_or_delete_cue()
                self._made = True
                continue
            if not self._made:
                song.current_song_time = time
            if self._late():
                self.log(f"no locator {name!r} at {time:g}: Live did not make it")
                self._next()
                begun = False
                continue
            return False
        if _same(song.current_song_time, self.home) and begun or self._late():
            self.stop()
            return True
        song.current_song_time = self.home
        return False

    def _late(self):
        now = self.clock()
        if self._since is None:
            self._since = now
        return now - self._since > self.PATIENCE

    def stop(self):
        self.left.clear()
        self.home, self._made, self._since = None, False, None


def _same(a, b):
    return abs(a - b) < 1e-3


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
