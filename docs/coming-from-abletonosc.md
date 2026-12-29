# Coming from AbletonOSC

[AbletonOSC](https://github.com/ideoforms/AbletonOSC) is a Remote Script that
gives Live an OSC interface, with its own addresses for Live's objects. This
page maps its addresses to LiveOSCQuery's, from AbletonOSC's README as of
its commit `0ca6821` (2025-11-19), and says what AbletonOSC does that
LiveOSCQuery does not. LiveOSCQuery is not compatible with AbletonOSC: it
does not listen on port 11000, does not reply on port 11001, and does not
answer AbletonOSC's addresses. Running both scripts in one Live has not been
tried.

## How the two differ

| | AbletonOSC | LiveOSCQuery |
| :- | :- | :- |
| Ports | OSC on 11000, replies on 11001 to the sender's IP | HTTP and WebSocket on 7120, OSC on 7121 (Settings) |
| Addresses | its own: `/live/<object>/get/<property> <indices>` | Live's object model as a tree: `/live/tracks/0/mixer_device/volume/value`, plus a common schema at the root (`/tracks/1/volume`, in dB) |
| Discovery | the README | `GET /` gives the whole tree with types, ranges and access; the device is announced over mDNS |
| Reading | an OSC message, the reply on 11001 | `GET /live/tempo?VALUE` over HTTP; a container gives its subtree as JSON |
| Writing | `/live/<object>/set/<property> <indices> <value>` | the address with its value, over OSC (UDP or the WebSocket): `/live/tempo 120.0` |
| Following | `/live/<object>/start_listen/<property> <indices>`, replies to `/live/<object>/get/<property>` | `LISTEN` over the WebSocket; over UDP, `/oscquery/listen <address> <port>` on the OSC port, renewed within 60 s (README) |
| Objects | by index, in the arguments: `track_id, clip_id` | by address: `/live/tracks/0/clip_slots/2/clip` |
| Indices | from 0 | from 0 under `/live`; from 1 in the schema (`/tracks/1`) |

## Correspondence

`<t>` a track's index, `<s>` a clip slot's or scene's, `<d>` a device's, `<p>`
a parameter's, all from 0. "Read" is `GET <address>?VALUE`; "write" sends the
value to the address; "listen" is `LISTEN` or `/oscquery/listen`.

### Application

| AbletonOSC | LiveOSCQuery |
| :- | :- |
| `/live/test` | `GET /?HOST_INFO` answers when the script runs |
| `/live/application/get/version` | not published |
| `/live/api/reload` | none |
| `/live/api/get/log_level`, `/live/api/set/log_level` | none: LiveOSCQuery writes to Live's log, with no level to set |
| `/live/api/show_message` | none |
| `/live/startup`, `/live/error` sent to the client | none: errors are written to Live's log |

### Song

| AbletonOSC | LiveOSCQuery |
| :- | :- |
| `/live/song/start_playing`, `stop_playing`, `continue_playing`, `undo`, `redo`, `tap_tempo`, `capture_midi`, `stop_all_clips`, `trigger_session_record`, `jump_to_next_cue`, `jump_to_prev_cue`, `create_return_track` | `/live/start_playing`, … : Live's function of the same name, called with an impulse or no argument |
| `/live/song/create_audio_track <index>`, `create_midi_track`, `create_scene`, `delete_track`, `delete_return_track`, `delete_scene`, `duplicate_track`, `duplicate_scene`, `jump_by` | `/live/create_audio_track <index>`, … : the same argument |
| `/live/song/get/<property>`, `/live/song/set/<property>` (`tempo`, `metronome`, `loop`, `loop_start`, `loop_length`, `groove_amount`, `record_mode`, `root_note`, `scale_name`, `signature_numerator`, …) | read or write `/live/<property>`: `/live/tempo`, `/live/metronome`, … Also `/transport/tempo`, `/transport/play`, `/transport/loop` in the schema |
| `/live/song/start_listen/<property>` | listen to `/live/<property>` |
| `/live/song/get/num_tracks`, `num_scenes` | the number of children of `GET /live/tracks`, `GET /live/scenes` |
| `/live/song/get/track_names [min max]` | `GET /live/tracks`: each track's name is the `DESCRIPTION` of its container, and `/live/tracks/<t>/name` |
| `/live/song/get/track_data <min> <max> track.name clip.name …` | `GET /live/tracks`, or `GET /live`: the subtree as one JSON document, values included |
| `/live/song/get/cue_points`, `/live/song/cue_point/jump <index>`, `/live/song/cue_point/set/name` | `/live/cue_points/<n>/name`, `time`, `jump`: not proven, the table of Live's objects was built from a set without cue points |
| `/live/song/cue_point/jump <name>` | none: by index only |
| `/live/song/cue_point/add_or_delete` | `/live/set_or_delete_cue` |
| `/live/song/start_listen/beat`, replies on each beat | none: listen to `/live/current_song_time`, which changes many times a beat |

### View

| AbletonOSC | LiveOSCQuery |
| :- | :- |
| `/live/view/get/selected_track`, `set`, `start_listen` (an index) | `/live/view/selected_track`: the track's address, `/live/tracks/2`; read, write an address, listen |
| `/live/view/get/selected_scene`, `set`, `start_listen` | `/live/view/selected_scene`, as above |
| `/live/view/get/selected_clip`, `set` (track, scene) | `/live/view/detail_clip` (a clip's address) and `/live/view/highlighted_clip_slot` (a slot's) |
| `/live/view/get/selected_device` (track, device) | `/live/tracks/<t>/view/selected_device`, read only |
| `/live/view/set/selected_device <t> <d>` | `/live/view/select_device "/live/tracks/<t>/devices/<d>"` |

### Track

| AbletonOSC | LiveOSCQuery |
| :- | :- |
| `/live/track/get/<property> <t>`, `set` (`arm`, `mute`, `solo`, `name`, `color`, `color_index`, `fold_state`, `current_monitoring_state`, `is_visible`, `has_midi_input`, `playing_slot_index`, `fired_slot_index`, `output_meter_left`, …) | `/live/tracks/<t>/<property>`; also `/tracks/<t+1>/mute`, `solo`, `arm`, `name` in the schema |
| `/live/track/get/volume`, `set` | `/live/tracks/<t>/mixer_device/volume/value` (0 to 1, as AbletonOSC), or `/tracks/<t+1>/volume` in dB |
| `/live/track/get/panning`, `set` | `/live/tracks/<t>/mixer_device/panning/value`, or `/tracks/<t+1>/pan` |
| `/live/track/get/send <t> <n>`, `set` | `/live/tracks/<t>/mixer_device/sends/<n>/value`, or `/tracks/<t+1>/sends/<n+1>/volume` in dB |
| `/live/track/get/input_routing_type`, `output_routing_type`, `input_routing_channel`, `output_routing_channel`, `set` | `/live/tracks/<t>/current_input_routing`, `current_output_routing`, `current_input_sub_routing`, `current_output_sub_routing`: Live's names as strings |
| `/live/track/get/available_input_routing_types`, `…_channels`, output likewise | not published: lists of strings or of routing objects |
| `/live/track/stop_all_clips <t>` | `/live/tracks/<t>/stop_all_clips` |
| `/live/track/get/clips/name`, `length`, `color` | `GET /live/tracks/<t>/clip_slots`: every clip's properties |
| `/live/track/get/arrangement_clips/name`, `length`, `start_time` | `/live/tracks/<t>/arrangement`: the name, start, end and colour of each, in one JSON string; `GET /live/tracks/<t>/arrangement_clips` for every property |
| `/live/track/get/num_devices`, `devices/name`, `devices/type`, `devices/class_name` | `GET /live/tracks/<t>/devices`: each device's `name`, `type`, `class_name` |

### Clip slot

| AbletonOSC | LiveOSCQuery |
| :- | :- |
| `/live/clip_slot/fire <t> <s>` | `/live/tracks/<t>/clip_slots/<s>/fire`; optional record length, launch quantization, force legato |
| `/live/clip_slot/create_clip <t> <s> <length>` | `/live/tracks/<t>/clip_slots/<s>/create_clip <length>` |
| `/live/clip_slot/delete_clip <t> <s>` | `/live/tracks/<t>/clip_slots/<s>/delete_clip` |
| `/live/clip_slot/get/has_clip`, `has_stop_button`, `set/has_stop_button` | `/live/tracks/<t>/clip_slots/<s>/has_clip`, `has_stop_button` |
| `/live/clip_slot/duplicate_clip_to <t> <s> <target t> <target s>` | `/live/tracks/<t>/clip_slots/<s>/duplicate_clip_to "/live/tracks/<target t>/clip_slots/<target s>"` |

### Clip

| AbletonOSC | LiveOSCQuery |
| :- | :- |
| `/live/clip/fire <t> <s>`, `stop`, `duplicate_loop` | `/live/tracks/<t>/clip_slots/<s>/clip/fire`, `stop`, `duplicate_loop` |
| `/live/clip/get/<property> <t> <s>`, `set` (`name`, `color`, `gain`, `length`, `pitch_coarse`, `pitch_fine`, `loop_start`, `loop_end`, `warping`, `warp_mode`, `launch_mode`, `muted`, `start_marker`, `end_marker`, `playing_position`, …) | `/live/tracks/<t>/clip_slots/<s>/clip/<property>` |
| `/live/clip/start_listen/playing_position <t> <s>` | listen to `/live/tracks/<t>/clip_slots/<s>/clip/playing_position` |
| `/live/clip/get/notes <t> <s> [pitch, span, time, span]` | `GET /live/tracks/<t>/clip_slots/<s>/clip/notes?VALUE`: every note, as JSON with all of Max's fields; no range |
| `/live/clip/add/notes <t> <s> pitch start duration velocity mute …` | `…/clip/add_note pitch start duration velocity mute`, one note a message; or write `…/clip/notes` whole |
| `/live/clip/remove/notes [pitch, span, time, span]` | write `…/clip/notes` with the notes to keep |

### Scene

| AbletonOSC | LiveOSCQuery |
| :- | :- |
| `/live/scene/fire <s>`, `fire_as_selected` | `/live/scenes/<s>/fire`, `fire_as_selected` |
| `/live/scene/fire_selected` | none: read `/live/view/selected_scene`, then fire that address |
| `/live/scene/get/<property> <s>`, `set` (`name`, `color`, `tempo`, `tempo_enabled`, `time_signature_numerator`, `is_empty`, `is_triggered`, …) | `/live/scenes/<s>/<property>` |

### Device

| AbletonOSC | LiveOSCQuery |
| :- | :- |
| `/live/device/get/name <t> <d>`, `class_name`, `type` | `/live/tracks/<t>/devices/<d>/name`, `class_name`, `type` |
| `/live/device/get/num_parameters`, `parameters/name`, `parameters/min`, `parameters/max`, `parameters/is_quantized` | `GET /live/tracks/<t>/devices/<d>/parameters`: each parameter's name (its `DESCRIPTION` and `name`), its `RANGE`, `is_quantized` |
| `/live/device/get/parameters/value` | the same `GET`, values included |
| `/live/device/set/parameters/value <t> <d> <value> …` | one message a parameter, `…/parameters/<p>/value`, in one bundle if they must arrive together |
| `/live/device/get/parameter/value <t> <d> <p>`, `set` | `/live/tracks/<t>/devices/<d>/parameters/<p>/value`; also `/tracks/<t+1>/fx/<d+1>/params/<p+1>`, from 0 to 1 |
| `/live/device/start_listen/parameter/value <t> <d> <p>` | listen to `…/parameters/<p>/value` |
| `/live/device/get/parameter/value_string <t> <d> <p>` | `…/parameters/<p>/value_text`, which can also be listened to; `value_items`, the names of a quantized parameter's values |

### MIDI map

| AbletonOSC | LiveOSCQuery |
| :- | :- |
| `/live/midimap/map_cc <t> <d> <p> <channel> <cc>` | none: a MIDI mapping is made by a Remote Script with `Live.MidiMap`, not by Live's object model |

## What AbletonOSC does that LiveOSCQuery does not

- It listens on port 11000 and replies on 11001: its clients and patches
  work as they are. LiveOSCQuery needs its own addresses.
- Every exchange is plain OSC: a client with no HTTP gets every value from
  an OSC message. Here a value is read over HTTP or by subscribing; a client
  with no HTTP subscribes with `/oscquery/listen` and receives the current
  value at once.
- OSC wildcards in a query: `/live/clip/get/* 0 0` gives every property of a
  clip. Here a `GET` of the clip's container gives them, as JSON.
- Bulk replies in one OSC message, such as `track_data` or every parameter's
  value of a device. Here they come as one JSON document over HTTP.
- A beat event, `/live/song/start_listen/beat`.
- Selection by index, and a cue point found by its name.
- A range of notes read or removed (pitch span, time span). Here the notes of
  a clip are read and written whole.
- The lists of available routings, a MIDI CC mapping, a message shown in
  Live's status bar, Live's version, a log level, and
  `/live/startup` and `/live/error` sent to the client.
- It runs on Live 11; LiveOSCQuery needs Live 12.1 or later.
