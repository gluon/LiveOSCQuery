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

# A scene to copy, for Copies: the address that was called, the scene's place, a time (below 0: after
# the last clip) and a length (0: its longest clip, in whole bars), in beats.
Section = collections.namedtuple("Section", "address index time length")


def duplicate_scene(song, index, time=-1.0, length=0.0):
    """The Section to copy, for Copies; raises where there is nothing to copy."""
    if not _clips(song, index):
        raise ValueError("the scene has no clip")
    if not (math.isfinite(time) and math.isfinite(length)):
        raise ValueError("a time and a length are finite numbers of beats")
    return Section("", index, float(time), float(length))


def _clips(song, index):
    """(track, clip) for each clip of the scene."""
    return [(track, track.clip_slots[index].clip) for track in song.tracks
            if index < len(track.clip_slots) and track.clip_slots[index].has_clip]


def _copy_clips(song, section, start):
    """The clips of the scene copied from `start` to the end of the section. A
    clip that loops is repeated, and its last copy can go past the end; one
    that does not is there once. What the copies fall on is replaced, as Live
    does; the rest stays. Returns what Live refused to copy, a text for each:
    the others are copied."""
    found, refused = _clips(song, section.index), []
    stop = start + (section.length if section.length > 0 else _bars(song, max(_beats(song, clip) for _, clip in found)))
    for track, clip in found:
        at = start
        try:
            for _ in range(COPIES if clip.looping else 1):
                copy = track.duplicate_clip_to_arrangement(clip, at)
                if clip.is_audio_clip and not clip.warping and not _same(copy.loop_end, clip.loop_end):
                    copy.loop_end = clip.loop_end       # Live 12.4.16 cuts it: 4 s of 5
                after = float(copy.end_time)
                if after <= at + 1e-3 or after >= stop - 1e-3:
                    break
                at = after
        except RuntimeError as e:
            refused.append(f"{track.name}: {e}")
    return refused


class Copies:
    """The scenes to copy, one after the other, each with a locator of its name
    at its start; then the position back where it was.

    Live makes a locator at the playing position only, and has a position that
    was written at its next tick, not before. So the position is written
    first, and once it is there the locator and the clips are made in the same
    tick: one undo step, that nothing can come in the middle of. While Live
    plays its position is left alone, and there is no locator; there is none
    either where one is already, set_or_delete_cue() would take it away."""

    PATIENCE = 2.0          # seconds for Live to have a position, or to show a locator

    def __init__(self, log, clock):
        self.log, self.clock = log, clock
        self.left = collections.deque()
        self.home = None        # the position to go back to
        self._since = None      # when the first section left was begun; None: at the next go()
        self._unnamed = None    # (time, name) of a locator made, that Live does not show yet
        self._step = False      # an undo step is open

    @property
    def busy(self):
        return self.home is not None

    def add(self, section, position):
        if self.home is None:
            self.home = position
        self.left.append(section)

    def go(self, song, own):
        """One tick; `own`: each copy has an undo step of its own. True when nothing is left to do."""
        while self.left:
            if self._unnamed is None and not self._begin(song, self.left[0], own):
                return False
            if self._unnamed is not None and not self._name(song):
                return False
            self._end(song)
            self.left.popleft()
            self._since = None
        there = self._since is not None and _same(song.current_song_time, self.home)
        if song.is_playing or there or self._late():
            self.stop(song)
            return True
        song.current_song_time = self.home      # Live takes it to the clips it copies
        return False

    def _begin(self, song, section, own):
        """The locator and the clips, or False: the position is not there yet."""
        start = end(song) if section.time < 0 else section.time
        locate = not song.is_playing and _locator(song, start) is None
        if locate and not (self._since is not None and _same(song.current_song_time, start)):
            if not self._late():
                song.current_song_time = start
                return False
            self.log(f"{section.address}: no locator at {start:g}, Live did not go there")
            locate = False
        if own:
            song.begin_undo_step()
            self._step = True
        if locate:
            song.set_or_delete_cue()
            self._unnamed = start, str(song.scenes[section.index].name) or f"Scene {section.index + 1}"
        refused = _copy_clips(song, section, start)
        if refused:
            self.log(f"call {section.address}: not copied, {'; '.join(refused)}")
        return True

    def _name(self, song):
        time, name = self._unnamed
        cue = _locator(song, time)
        if cue is None and not self._late():
            return False
        if cue is None:
            self.log(f"no locator {name!r} at {time:g}: Live did not make it")
        else:
            cue.name = name
        self._unnamed = None
        return True

    def _late(self):
        now = self.clock()
        if self._since is None:
            self._since = now
        return now - self._since > self.PATIENCE

    def _end(self, song):
        if self._step:
            self._step = False
            song.end_undo_step()

    def stop(self, song):
        """Nothing more to do, or something failed."""
        self.left.clear()
        self.home, self._since, self._unnamed = None, None, None
        self._end(song)


def _locator(song, time):
    return next((cue for cue in song.cue_points if _same(cue.time, time)), None)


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
