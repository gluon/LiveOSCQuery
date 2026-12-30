# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A fake Live set for tools/fake_live.py and the tests: objects named as
Live's classes (Song.Song, Track.Track, Clip.Clip...), so that
app/lom_table.json applies to them, with listeners called at once when a
property changes.

Only what this project reads or writes exists: two MIDI tracks and an audio
track, each with a mixer, a device with a quantized and a continuous
parameter, clip slots; a MIDI clip with notes in the first slot of the first
track; the song's view and each track's view, for the selection. What Live
refuses, this set refuses: a tempo outside 20 to 999, value_items on a
parameter that is not quantized, a clip duplicated into a slot of another
kind of track, a note outside 0 to 127.

    from fake_set import song
    s = song()
"""

from __future__ import annotations

import os
import types

_PTR = [0]


class Obj:
    """A Live object: a pointer, a parent, listeners per property."""

    def __init__(self, parent=None, **values):
        _PTR[0] += 1
        object.__setattr__(self, "_live_ptr", _PTR[0])
        object.__setattr__(self, "_heard", {})
        object.__setattr__(self, "canonical_parent", parent)
        for k, v in values.items():
            object.__setattr__(self, k, v)

    def __getattr__(self, name):
        if name.startswith("add_") and name.endswith("_listener"):
            prop = name[4:-9]

            def add(callback):
                heard = self._heard.setdefault(prop, [])
                if callback in heard:
                    raise RuntimeError("Listener already connected")
                heard.append(callback)
            return add
        if name.startswith("remove_") and name.endswith("_listener"):
            return lambda callback: self._heard[name[7:-9]].remove(callback)
        if name.endswith("_has_listener"):
            return lambda callback: callback in self._heard.get(name[:-13], ())
        raise AttributeError(name)

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)
        self.fire(name)

    def fire(self, name):
        for callback in list(self._heard.get(name, ())):
            callback()

    def listeners(self, name):
        """How many listeners Live holds on `name`: for the tests."""
        return len(self._heard.get(name, ()))


class Song(Obj):
    def __init__(self):
        super().__init__(None, _tempo=120.0, is_playing=False, undo_steps=0, _undo_open=0, journal=[],
                         scale_intervals=(0, 2, 4, 5, 7, 9, 11), data={})
        object.__setattr__(self, "view", SongView(self))

    @property
    def tempo(self):
        return self._tempo

    @tempo.setter
    def tempo(self, value):
        value = float(value)
        if not 20.0 <= value <= 999.0:
            raise RuntimeError("Tempo out of range")
        if value != self._tempo:
            object.__setattr__(self, "_tempo", value)
            self.fire("tempo")

    def begin_undo_step(self):
        self.journal.append("begin_undo_step")
        object.__setattr__(self, "_undo_open", self._undo_open + 1)

    def end_undo_step(self):
        self.journal.append("end_undo_step")
        object.__setattr__(self, "_undo_open", self._undo_open - 1)
        if not self._undo_open:
            object.__setattr__(self, "undo_steps", self.undo_steps + 1)

    def undo(self):
        self.journal.append("undo")

    def set_or_delete_cue(self):
        here = [cue for cue in self.cue_points if cue.time == self.current_song_time]
        self.cue_points = [cue for cue in self.cue_points if cue not in here] + ([] if here else [CuePoint(self, "", self.current_song_time)])

    def get_data(self, key, default):
        return self.data.get(key, default)

    def set_data(self, key, value):
        self.data[key] = value


class ArrangedSong(Song):
    """Its position, once written, is there at Live's next tick: turn(). A clip put in the arrangement takes it along."""

    @property
    def current_song_time(self):
        return self._position

    @current_song_time.setter
    def current_song_time(self, beats):
        object.__setattr__(self, "_position_next", float(beats))

    def turn(self):
        if self._position != self._position_next:
            object.__setattr__(self, "_position", self._position_next)
            self.fire("current_song_time")


class SongView(Obj):
    def __init__(self, song):
        super().__init__(song, selected_track=None, selected_scene=None, detail_clip=None,
                         highlighted_clip_slot=None, selected_chain=None, selected_parameter=None)
        object.__setattr__(self, "selected", [])       # (device, should_appoint_device) of each select_device

    def select_device(self, device, should_appoint_device=True):
        if not isinstance(device, Device):
            raise TypeError("Python argument types in View.select_device(View, ...) did not match C++ signature")
        track = device.canonical_parent
        track.view.selected_device = device
        self.selected.append((device, bool(should_appoint_device)))


class Track(Obj):
    def __init__(self, song, name, midi=True):
        super().__init__(song, name=name, mute=False, solo=False, arm=False, has_midi_input=midi,
                         has_audio_input=not midi)
        mixer = MixerDevice(self)
        device = Device(self, "Operator" if midi else "EQ Eight")
        object.__setattr__(self, "mixer_device", mixer)
        object.__setattr__(self, "devices", [device])
        object.__setattr__(self, "clip_slots", [ClipSlot(self) for _ in range(2)])
        object.__setattr__(self, "view", TrackView(self))


    def duplicate_clip_to_arrangement(self, clip, time):
        if not isinstance(clip, Clip):
            raise TypeError("Python argument types in Track.duplicate_clip_to_arrangement(Track, ...) did not match C++ signature")
        if clip.is_midi_clip != self.has_midi_input:
            raise RuntimeError("Clip and track have different types")
        made = arrangement_clip(self, clip.name, time, time + clip.length)
        if clip.is_audio_clip and not clip.warping:         # as Live 12.4.16: cut
            for key, value in dict(warping=False, looping=False, loop_start=0.0, loop_end=4.0, end_time=time + 8.0).items():
                object.__setattr__(made, key, value)
        made._notes.extend(MidiNote(n.note_id, n) for n in clip._notes)
        return self._place(made)

    def create_audio_clip(self, path, time):
        if self.has_midi_input:
            raise RuntimeError("Not an audio track")
        return self._place(arrangement_clip(self, os.path.basename(path), time, time + 8))

    def _place(self, made):                 # Live cuts what the new clip falls on
        kept = []
        for clip in self.arrangement_clips:
            if made.start_time <= clip.start_time and clip.end_time <= made.end_time:
                continue
            if clip.start_time < made.start_time < clip.end_time:
                object.__setattr__(clip, "end_time", made.start_time)
            elif clip.start_time < made.end_time < clip.end_time:
                object.__setattr__(clip, "start_time", made.end_time)
            kept.append(clip)
        self.arrangement_clips = sorted(kept + [made], key=lambda c: c.start_time)
        self.canonical_parent.current_song_time = made.start_time
        return made


class TrackView(Obj):
    def __init__(self, track):
        super().__init__(track, selected_device=None, is_collapsed=False)


class MixerDevice(Obj):
    def __init__(self, track):
        super().__init__(track)
        object.__setattr__(self, "volume", DeviceParameter(self, "Track Volume", 0.0, 1.0, 0.85))
        object.__setattr__(self, "panning", DeviceParameter(self, "Track Panning", -1.0, 1.0, 0.0))


class Device(Obj):
    def __init__(self, track, name):
        super().__init__(track, name=name)
        object.__setattr__(self, "parameters", [
            DeviceParameter(self, "Device On", 0.0, 1.0, 1.0, items=("Off", "On")),
            DeviceParameter(self, "Frequency", 10.0, 22000.0, 1000.0),
            DeviceParameter(self, "Filter Type", 0.0, 3.0, 1.0, items=("Low", "High", "Band", "Notch")),
        ])


class DeviceParameter(Obj):
    def __init__(self, parent, name, lo, hi, value, items=None):
        super().__init__(parent, name=name, min=float(lo), max=float(hi), _value=float(value),
                         is_quantized=items is not None, _items=items, gestures=[])

    def begin_gesture(self):
        self.gestures.append("begin")

    def end_gesture(self):
        self.gestures.append("end")

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, v):
        v = float(v)
        if not self.min <= v <= self.max:
            raise RuntimeError("Invalid value. Check min and max properties")
        if v != self._value:
            object.__setattr__(self, "_value", v)
            self.fire("value")

    @property
    def value_items(self):
        if not self.is_quantized:
            raise RuntimeError("Parameter is not quantized")
        return tuple(self._items)

    def str_for_value(self, value):
        if self.is_quantized:
            return self._items[int(round(value))]
        if self.name == "Frequency":
            return f"{value / 1000:.2f} kHz" if value >= 1000 else f"{value:.0f} Hz"
        return f"{value:.2f}"


class ClipSlot(Obj):
    def __init__(self, track):
        super().__init__(track, clip=None)

    @property
    def has_clip(self):
        return self.clip is not None

    def create_clip(self, length):
        clip = Clip(self, "Clip", float(length), midi=self.canonical_parent.has_midi_input)
        self.clip = clip
        self.fire("has_clip")
        return clip

    def delete_clip(self):
        self.clip = None
        self.fire("has_clip")

    def duplicate_clip_to(self, target):
        if not isinstance(target, ClipSlot):
            raise TypeError("Python argument types in ClipSlot.duplicate_clip_to(ClipSlot, ...) did not match "
                            "C++ signature")
        if self.clip is None:
            raise RuntimeError("No clip in the source slot")
        if self.canonical_parent.has_midi_input != target.canonical_parent.has_midi_input:
            raise RuntimeError("Source and target have different track types")
        clip = Clip(target, self.clip.name, self.clip.length, midi=self.clip.is_midi_clip)
        clip._notes = [MidiNote(n.note_id + 1000, n) for n in self.clip._notes]
        target.clip = clip
        target.fire("has_clip")

    def fire(self, *args):
        if args and isinstance(args[0], str):
            return Obj.fire(self, args[0])
        self.__dict__.setdefault("fired", []).append(args)     # the arguments of each call of fire()


class MidiNote:
    """Live.Clip.MidiNote: a note read from a clip, with its id."""

    FIELDS = ("pitch", "start_time", "duration", "velocity", "mute", "probability", "velocity_deviation",
              "release_velocity")

    def __init__(self, note_id, spec):
        self.note_id = note_id
        for f in self.FIELDS:
            setattr(self, f, getattr(spec, f))


def spec(pitch, start_time, duration, velocity=100.0, mute=False, probability=1.0, velocity_deviation=0.0,
         release_velocity=64.0):
    """Live.Clip.MidiNoteSpecification."""
    return types.SimpleNamespace(pitch=pitch, start_time=start_time, duration=duration, velocity=velocity,
                                 mute=mute, probability=probability, velocity_deviation=velocity_deviation,
                                 release_velocity=release_velocity)


class Clip(Obj):
    def __init__(self, slot, name, length, midi=True):
        super().__init__(slot, name=name, length=float(length), is_midi_clip=midi, is_audio_clip=not midi,
                         looping=True, warping=True, _notes=[], _next_id=1, scale_intervals=(0, 2, 4, 5, 7, 9, 11))

    def get_all_notes_extended(self):
        if not self.is_midi_clip:
            raise RuntimeError("Not a MIDI clip")
        return tuple(self._notes)

    def remove_notes_extended(self, from_pitch, pitch_span, from_time, time_span):
        kept = [n for n in self._notes if not (from_pitch <= n.pitch < from_pitch + pitch_span
                                               and from_time <= n.start_time < from_time + time_span)]
        object.__setattr__(self, "_notes", kept)
        self.fire("notes")

    def remove_notes_by_id(self, ids):
        ids = set(int(i) for i in ids)
        object.__setattr__(self, "_notes", [n for n in self._notes if n.note_id not in ids])
        self.fire("notes")

    def add_new_notes(self, specs):
        specs = list(specs)
        for s in specs:
            if not 0 <= int(s.pitch) <= 127 or s.duration <= 0:
                raise RuntimeError("Invalid note specification")
        ids = []
        for s in specs:
            self._notes.append(MidiNote(self._next_id, s))
            ids.append(self._next_id)
            object.__setattr__(self, "_next_id", self._next_id + 1)
        self._notes.sort(key=lambda n: (n.start_time, n.pitch))
        self.fire("notes")
        return tuple(ids)


class CuePoint(Obj):
    """A locator of the arrangement."""

    def __init__(self, song, name, time):
        super().__init__(song, name=name, time=float(time))

    def jump(self):
        self.canonical_parent.current_song_time = self.time


for _cls, _module, _name in ((Song, "Song", "Song"), (ArrangedSong, "Song", "Song"), (SongView, "Song", "Song.View"), (Track, "Track", "Track"),
                             (TrackView, "Track", "Track.View"), (MixerDevice, "MixerDevice", "MixerDevice"),
                             (Device, "Device", "Device"), (DeviceParameter, "DeviceParameter", "DeviceParameter"),
                             (ClipSlot, "ClipSlot", "ClipSlot"), (Clip, "Clip", "Clip"), (CuePoint, "Song", "CuePoint")):
    _cls.__module__, _cls.__qualname__ = _module, _name


def song():
    """Two MIDI tracks and an audio track; a MIDI clip of 4 beats with three
    notes in the first slot of the first track; the first track selected."""
    s = Song()
    tracks = [Track(s, "Bass"), Track(s, "Lead"), Track(s, "Drums", midi=False)]
    object.__setattr__(s, "tracks", tracks)
    clip = tracks[0].clip_slots[0].create_clip(4.0)
    clip.add_new_notes([spec(36, 0.0, 0.5, 100.0), spec(38, 1.0, 0.25, 90.0, probability=0.5),
                        spec(43, 2.5, 1.0, 64.0, mute=True, velocity_deviation=10.0, release_velocity=30.0)])
    object.__setattr__(s.view, "selected_track", tracks[0])
    object.__setattr__(s.view, "detail_clip", clip)
    object.__setattr__(s.view, "highlighted_clip_slot", tracks[0].clip_slots[0])
    object.__setattr__(tracks[0].view, "selected_device", tracks[0].devices[0])
    return s


def arranged(sections=(("Intro", 32), ("Verse", 64), ("Break", 32), ("Drop", 64), ("Outro", 32)), plays=("10111", "01110", "01011")):
    """song(), with an arrangement: a locator at the start of each section,
    and a clip of each track in the sections where `plays` has a 1. A fourth
    track refuses the question as Live's groups do."""
    s = song()
    s.__class__ = ArrangedSong
    starts = [sum(length for _, length in sections[:i]) for i in range(len(sections) + 1)]
    for name, value in dict(_position=0.0, _position_next=0.0, last_event_time=float(starts[-1]), loop=False, loop_start=32.0, loop_length=64.0,
                            back_to_arranger=False, signature_numerator=4, signature_denominator=4).items():
        object.__setattr__(s, name, value)
    object.__setattr__(s, "cue_points", [CuePoint(s, name, at) for (name, _), at in zip(sections, starts)])
    for track, row, color in zip(s.tracks, plays, (0x3AB5C9, 0xF2A33A, 0x6B8CFF)):
        object.__setattr__(track, "color", color)
        object.__setattr__(track, "arrangement_clips", [arrangement_clip(track, sections[i][0], starts[i], starts[i + 1])
                                                        for i, on in enumerate(row) if on == "1"])
    # the Session: two scenes and an empty one, clips of 4, 8 and 16 beats
    for track, lengths in zip(s.tracks, ((4, 8, 0), (16, 0, 0), (0, 8, 0))):
        object.__setattr__(track, "clip_slots", [ClipSlot(track) for _ in lengths])
        for slot, length, name in zip(track.clip_slots, lengths, "AB "):
            if length:
                object.__setattr__(slot.create_clip(length), "name", f"{track.name} {name}")
    object.__setattr__(s, "scenes", [Scene(s, name=name, is_empty=empty) for name, empty in (("Verse", False), ("", False), ("Empty", True))])
    group = GroupTrack(s, "Group")
    object.__setattr__(group, "clip_slots", [ClipSlot(group) for _ in s.scenes])
    object.__setattr__(s, "tracks", s.tracks + [group])
    return s


def arrangement_clip(track, name, start, end):
    clip = ArrangedClip(track, name, end - start, midi=track.has_midi_input)
    for key, value in dict(start_time=float(start), end_time=float(end), color=track.color, muted=False).items():
        object.__setattr__(clip, key, value)
    return clip


class ArrangedClip(Clip):
    def __setattr__(self, name, value):
        if name == "loop_end" and not self.warping:         # in seconds, at 120 bpm
            object.__setattr__(self, "end_time", self.start_time + (value - self.loop_start) * 2)
        super().__setattr__(name, value)


ArrangedClip.__module__, ArrangedClip.__qualname__ = "Clip", "Clip"


class GroupTrack(Track):
    is_foldable = True

    @property
    def arrangement_clips(self):
        raise RuntimeError("Main, Group and Return Tracks have no arrangement clips")


GroupTrack.__module__, GroupTrack.__qualname__ = "Track", "Track"


class Scene(Obj):
    pass


Scene.__module__, Scene.__qualname__ = "Scene", "Scene"


def _fill(obj, table):
    """Every property of the object's class that Live reads as a bool, an
    int, a float or a string, given a value: a fake object then has as many
    leaves as Live's."""
    entry = table.get(f"{type(obj).__module__}.{type(obj).__qualname__}", {})
    for prop, types in entry.get("read", {}).items():
        try:
            getattr(obj, prop)
            continue                # the fake has it, or refuses it as Live does
        except RuntimeError:
            continue
        except AttributeError:
            pass
        for t in types:
            if t in ("bool", "int", "float", "str"):
                object.__setattr__(obj, prop, {"bool": False, "int": 0, "float": 0.0, "str": ""}[t])
                break


def large(tracks=64, devices=4, parameters=32, slots=16, clips=8, scenes=16, quantized=0.4):
    """A large set, for the measures of tools/measure_tree.py: `tracks` MIDI
    tracks, each with `devices` devices of `parameters` parameters (a share
    `quantized` of them quantized), `slots` clip slots of which the first
    `clips` hold a MIDI clip of 16 notes, and `scenes` scenes. Every object
    carries all the scalar properties its class has in app/lom_table.json."""
    import json
    import os
    table = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app",
                                        "lom_table.json"), encoding="utf-8"))["classes"]
    s = Song()
    every = [s, s.view]
    track_list = []
    for t in range(tracks):
        track = Track(s, f"Track {t + 1}")
        params = []
        for d in range(devices):
            device = Device(track, f"Device {d + 1}")
            plist = []
            for p in range(parameters):
                if p < parameters * quantized:
                    plist.append(DeviceParameter(device, f"Switch {p}", 0.0, 3.0, 1.0,
                                                 items=("Low", "High", "Band", "Notch")))
                else:
                    plist.append(DeviceParameter(device, f"Knob {p}", 0.0, 1.0, 0.5))
            object.__setattr__(device, "parameters", plist)
            params.append(device)
        object.__setattr__(track, "devices", params)
        object.__setattr__(track, "clip_slots", [ClipSlot(track) for _ in range(slots)])
        for slot in track.clip_slots[:clips]:
            clip = slot.create_clip(16.0)
            clip.add_new_notes([spec(36 + n % 24, n * 1.0, 0.5, 100.0) for n in range(16)])
        track_list.append(track)
        every += [track, track.view, track.mixer_device, track.mixer_device.volume, track.mixer_device.panning]
        for device in track.devices:
            every += [device] + device.parameters
        for slot in track.clip_slots:
            every.append(slot)
            if slot.clip is not None:
                every.append(slot.clip)
    object.__setattr__(s, "tracks", track_list)
    object.__setattr__(s, "scenes", [Scene(s, name=f"Scene {i + 1}") for i in range(scenes)])
    every += s.scenes
    for obj in every:
        _fill(obj, table)
    return s
