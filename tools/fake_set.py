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
        super().__init__(None, _tempo=120.0, is_playing=False, undo_steps=0, _undo_open=0)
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
        object.__setattr__(self, "_undo_open", self._undo_open + 1)

    def end_undo_step(self):
        object.__setattr__(self, "_undo_open", self._undo_open - 1)
        if not self._undo_open:
            object.__setattr__(self, "undo_steps", self.undo_steps + 1)


class SongView(Obj):
    def __init__(self, song):
        super().__init__(song, selected_track=None, selected_scene=None, detail_clip=None,
                         highlighted_clip_slot=None, selected_chain=None, selected_parameter=None)

    def select_device(self, device, should_appoint_device=True):
        track = device.canonical_parent
        track.view.selected_device = device
        object.__setattr__(self, "appointed", bool(should_appoint_device))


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
                         is_quantized=items is not None, _items=items)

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
        object.__setattr__(self, "fired", args)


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
                         _notes=[], _next_id=1)

    def get_all_notes_extended(self):
        if not self.is_midi_clip:
            raise RuntimeError("Not a MIDI clip")
        return tuple(self._notes)

    def remove_notes_extended(self, from_pitch, pitch_span, from_time, time_span):
        kept = [n for n in self._notes if not (from_pitch <= n.pitch < from_pitch + pitch_span
                                               and from_time <= n.start_time < from_time + time_span)]
        object.__setattr__(self, "_notes", kept)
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


for _cls, _module, _name in ((Song, "Song", "Song"), (SongView, "Song", "Song.View"), (Track, "Track", "Track"),
                             (TrackView, "Track", "Track.View"), (MixerDevice, "MixerDevice", "MixerDevice"),
                             (Device, "Device", "Device"), (DeviceParameter, "DeviceParameter", "DeviceParameter"),
                             (ClipSlot, "ClipSlot", "ClipSlot"), (Clip, "Clip", "Clip")):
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
