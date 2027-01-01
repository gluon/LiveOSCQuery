# Deviations and extensions

Against the OSCQuery proposal at `e3d8e3b` (line numbers of its `README.md`):

- l. 149, echo: a client does not receive the value Live reports for its own write. It receives the value Live holds only when that value differs from what it wrote (a bound, a refusal), for its last write of that address, whether it listens or not. Every other listening client receives every change, during a gesture too. The proposal sends a written value to every listening client, the writer included. This is the core's own rule since prism-oscquery 0.5.0 (`applied()`), no longer written here.
- l. 158 to 167: followed. A structure change gives one `PATH_REMOVED`, `PATH_RENAMED` or `PATH_ADDED` per container, not per method, then one `PATH_CHANGED` with the highest common path of the batch (l. 160). The core's `ATTRIBUTES_CHANGED` after `PATH_ADDED` is not sent for these containers.
- l. 96 to 101: Live functions are methods with `ACCESS` 2 and no `VALUE`; `?VALUE` on them is 204. A function without required argument has `TYPE` `I`; one with required arguments has the `TYPE` of their values. Writing calls it.
- l. 103: numbers have a `RANGE` only where Live gives one (a device parameter's value, the song's tempo, a scene's tempo). A `RANGE` says what a client may write, and a write is bounded to it; a value Live reports is published as Live reports it, even outside the range (a scene with no tempo of its own reads -1). A string Live takes only certain values of carries them as `RANGE` `VALS` (`scale_name`), when the object model table was built in the Live that is running.
- l. 107, `DESCRIPTION`: a container carries the Live object's name when it has one, under `/live` and in the schema. It follows the name: an object renamed in Live gets its new `DESCRIPTION`, and the clients connected receive it as `ATTRIBUTES_CHANGED`. A device parameter keeps the name read when it was published (a rack's renamed macro), since a listener on every parameter's name would cost a large set too much. A function with required arguments carries a description written in this project, which names its arguments and their units (`app/descriptions.py`). Properties and functions without required argument carry none. Live's docstrings are not published; they stay in `app/lom_table.json`.

Not published:

- Functions that only return a value, since OSCQuery has no return value; their addresses answer 404. Clip: `automation_envelope`, `get_all_notes_extended`, `get_selected_notes`, `get_selected_notes_extended`, `beat_to_sample_time`, `sample_to_beat_time`, `seconds_to_sample_time`, `note_number_to_name`. Sample: `beat_to_sample_time`, `sample_to_beat_time`, `gain_display_string`. DeviceParameter: `str_for_value`. SimplerDevice: `guess_playback_length`. Song: `get_beats_loop_length`, `get_beats_loop_start`, `get_current_beats_song_time`, `get_current_smpte_song_time`, `is_cue_point_selected`. WavetableDevice: `get_modulation_target_parameter_name`, `get_modulation_value`, `is_parameter_modulatable`. MaxDevice: `get_bank_count`, `get_bank_name`, `get_bank_parameters`, `get_value_item_icons`. PluginDevice: `get_parameter_names`.
- Optional arguments are not in `TYPE`: a function takes them if they are
  sent after the required ones, in Live's order, of the types Live's
  signature gives (ClipSlot `fire`: record length in beats, launch
  quantization, force legato; Song.View `select_device`: whether to appoint
  the device). A call with more arguments than the function takes, or fewer
  than it requires, is said in Live's log. Not sent, Live's defaults apply:

  | Function | With Live's default |
  | :- | :- |
  | Song `create_audio_track`, `create_midi_track` | the track is added after the selected track |
  | Song `capture_midi` | into Session or Arrangement, whichever is shown |
  | Song `capture_and_insert_scene` | every playing clip |
  | Song and Track `stop_all_clips` | quantized |
  | Song `trigger_session_record` | no fixed record length |
  | Track, Chain and DrumChain `insert_device` | the device is added at the end |
  | RackDevice `insert_chain` | the chain is added at the end |
  | Clip `duplicate_region` | notes of every pitch, not transposed |
  | Scene `fire` | no forced legato; the scene may be selected on launch |
  | Scene `fire_as_selected` | no forced legato |
  | Song.View `select_device` | the device is appointed to the control surface |

- Properties whose values have no OSC type here (vectors of strings, routing objects), and functions with arguments of several types, such as Song `move_device` (a device, a target, an index), but for the two that write the arrangement (counted in `tools/live.py stats`, `tree.unpublished`). A reference to another object is published as that object's address (What is exposed).

A function that takes a Live object takes its address, a string: `select_device`
under `/live/view`, `duplicate_clip_to` on a clip slot, `delete_clip` on a
track, `clear_envelope` and `create_automation_envelope` on a clip,
`select_envelope_parameter` on a clip's view, `export_to_clip_slot` on a
Looper, `add_parameter_to_modulation_matrix` on a Wavetable. Its `TYPE` is
`s`. An address that names no object of the tree, or an object of a kind
Live refuses there, is said in Live's log.

```bash
oscsend 127.0.0.1 7121 /live/view/select_device s /live/tracks/1/devices/0
oscsend 127.0.0.1 7121 /live/tracks/0/clip_slots/0/duplicate_clip_to s /live/tracks/0/clip_slots/1
```

Coming from AbletonOSC: its addresses and LiveOSCQuery's side by side, and
what it does that LiveOSCQuery does not, in
[docs/coming-from-abletonosc.md](coming-from-abletonosc.md). The same for
TDAbleton, in [docs/coming-from-tdableton.md](coming-from-tdableton.md).

Extensions of this project, declared in `HOST_INFO`: `UDP_LISTEN`, a
subscription over UDP with `/oscquery/listen` and `/oscquery/ignore` on the
OSC port ([LISTEN over UDP](clients.md#a-plain-osc-client-listen-over-udp)).

Extensions served, declared in `HOST_INFO`: `PEERS` and `CLIENT_NAME`, `ATTRIBUTES_CHANGED`, `OSC_STREAMING` with `START_OSC_STREAMING`, and the bundled library's own. They come from that library, which documents each of them in `vendor/prism-oscquery/README.md`, Extensions. One of them is left out, `LISTEN_CALLS`: a call of one of Live's functions goes to Live, and the other clients are not told. A client that uses none of them loses nothing but those.
