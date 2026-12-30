# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""What this project says about Live's functions: which are not published,
and the DESCRIPTION of those that take arguments.

Live names most arguments arg2, arg3. A function published with required
arguments carries a DESCRIPTION written here, which names them in order, with
their units; a Live object is given by its address in the tree. Optional
arguments are taken if sent, else Live's defaults apply: DEFAULTS says what
the default does. A function with
required arguments and no description here is not published
(tests/test_functions.py fails on it).

Functions that only return a value are not published: OSCQuery has no return
value. The list is explicit, since actions such as undo, create_scene or
duplicate_clip_slot also return a value. Keys are classes of
app/lom_table.json.
"""

RETURN_ONLY = {
    "Clip.Clip": {"automation_envelope", "get_all_notes_extended", "get_selected_notes", "get_selected_notes_extended",
                  "beat_to_sample_time", "sample_to_beat_time", "seconds_to_sample_time", "note_number_to_name"},
    "Sample.Sample": {"beat_to_sample_time", "sample_to_beat_time", "gain_display_string"},
    "DeviceParameter.DeviceParameter": {"str_for_value"},
    "MaxDevice.MaxDevice": {"get_bank_count", "get_bank_name", "get_bank_parameters", "get_value_item_icons"},
    "SimplerDevice.SimplerDevice": {"guess_playback_length"},
    "Song.Song": {"get_beats_loop_length", "get_beats_loop_start", "get_current_beats_song_time",
                  "get_current_smpte_song_time", "is_cue_point_selected"},
    # on classes the phase 2 set did not hold
    "WavetableDevice.WavetableDevice": {"get_modulation_target_parameter_name", "get_modulation_value",
                                        "is_parameter_modulatable"},
    "PluginDevice.PluginDevice": {"get_parameter_names"},
}

# Classes of the table that no property of a published object leads to: the application, its
# control surfaces, licensing, and automation envelopes, which only a function call gives.
NOT_FROM_THE_SONG = {"Application.Application", "Application.ControlSurfaceProxy",
                     "Licensing.PythonLicensingBridge", "Envelope.Envelope"}

# By function name: the same name takes the same arguments on every class that has it
# (a track's and a chain's delete_device, every device's store_chosen_bank).
DESCRIPTIONS = {
    # Song
    "create_scene": "index of the new scene; -1 adds it at the end",
    "delete_return_track": "index of the return track to delete",
    "delete_scene": "index of the scene to delete",
    "delete_track": "index of the track to delete",
    "duplicate_scene": "index of the scene to duplicate",
    "duplicate_track": "index of the track to duplicate",
    "jump_by": "beats to move the playing position by, forward or backward",
    "scrub_by": "beats to move the playing position by, forward or backward, without stopping playback",
    # Track, TakeLane, Chain
    "create_midi_clip": "start time in the arrangement, then length, in beats",
    "delete_device": "index of the device to delete",
    "duplicate_device": "index of the device to duplicate",
    "duplicate_clip_slot": "index of the clip slot to duplicate into the next free slot",
    "insert_device": "name of the Live device to add, as the browser shows it, for example Reverb; "
                     "it is added at the end",
    "jump_in_running_session_clip": "beats to move by, forward or backward, in the running Session clip",
    # ClipSlot, Clip, Scene
    "create_clip": "length of the new MIDI clip, in beats",
    "set_fire_button_state": "true presses the launch button, false releases it",
    "duplicate_region": "start of the region, its length, then the destination time, in beats; "
                        "notes of every pitch, not transposed",
    "move_playing_pos": "beats to move the clip's playing position by, forward or backward",
    "move_warp_marker": "beat time of the warp marker, then the distance to move it by, in beats",
    "remove_warp_marker": "beat time of the warp marker to remove",
    "scrub": "position in beats where scrubbing starts",
    # Device, RackDevice, SimplerDevice, Sample
    "store_chosen_bank": "identifier of the control surface script, then index of the parameter bank it selected",
    "copy_pad": "note number of the source drum pad, then of the destination drum pad, 0 to 127",
    # A Live object, by its address. On every clip slot and clip: short, the tree holds one per object
    "select_device": "address of the device to select; then, optional, false not to appoint it",
    "duplicate_clip_to": "address of the clip slot to copy the clip into, its clip replaced",
    "delete_clip": "address of the clip of this track to delete",
    "duplicate_clip_to_arrangement": "address of the clip to copy into the arrangement of this track, then the time, in beats",
    "create_audio_clip": "absolute path of an audio file of this computer, then the time in the arrangement, in beats",
    "clear_envelope": "address of the device parameter whose envelope is cleared",
    "create_automation_envelope": "address of the device parameter to give an envelope",
    "select_envelope_parameter": "address of the device parameter whose envelope is shown",
    "export_to_clip_slot": "address of the empty clip slot the Looper's content goes into",
    "add_parameter_to_modulation_matrix": "address of the device parameter, not a pitch, to add to the matrix",
    "warp_as": "length in beats to warp the region between the start and end markers to",
    "insert_slice": "time of the new slice point, in sample frames",
    "move_slice": "time of the slice point to move, then its new time, in sample frames",
    "remove_slice": "time of the slice point to remove, in sample frames",
}

# The published functions that have optional arguments, with what Live's default does.
DEFAULTS = {
    "create_audio_track": "the track is added after the selected track",
    "create_midi_track": "the track is added after the selected track",
    "insert_chain": "the chain is added at the end",
    "insert_device": "the device is added at the end",
    "duplicate_region": "notes of every pitch, not transposed",
    "fire": "no forced legato; the scene may be selected on launch",
    "fire_as_selected": "no forced legato",
    "stop_all_clips": "quantized",
    "trigger_session_record": "no fixed record length",
    "capture_midi": "into Session or Arrangement, whichever is shown",
    "capture_and_insert_scene": "every playing clip",
    "select_device": "the device is appointed to the control surface",
}


def return_only(cls, name):
    return name in RETURN_ONLY.get(cls, ())


def describe(cls, name):
    """The DESCRIPTION of a function with required arguments, or None."""
    return DESCRIPTIONS.get(name)
