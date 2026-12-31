# What is exposed

Two trees, side by side: the common schema at the root, Live's object model
under `/live`. A schema address has no value of its own: it is another name
for one property of `/live`, converted where the units differ.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/tree-dark.png">
  <img src="img/tree.png" width="900" alt="The common schema and Live's own objects side by side: /transport/tempo is the same value as /live/tempo, and /tracks/1/volume is the same value, in dB, as /live/tracks/0/mixer_device/volume/display_value. /tracks/1/guid has its own value, saved with the set. Tracks count from 1 in the schema and from 0 under /live.">
</picture>

A write on `/transport/tempo` changes Live's tempo, and a client listening
to `/live/tempo` receives it, and the other way round.

**`/live`: Live's object model**, complete, starting at the song. `GET /live`
gives it as OSCQuery JSON, values included; `GET /live/tracks/0` one subtree;
`GET /live/tempo?VALUE` one value.
Live's names are not addresses: a track is `/live/tracks/0` by index, and its
name is in `DESCRIPTION`.

**At the root: a common schema**, the same addresses whatever the DAW
(`/transport`, `/tracks/<n>`, `/master`, indices from 1). Each of its leaves points to a
property of `/live`, converted where the units differ: the volume in dB, a
device parameter from 0 to 1, the position in seconds. A write on either
address changes the same property in Live, and both report the change. The
table, and where Live differs from the schema, is in
[docs/schema.md](schema.md).

| Address | What |
| :- | :- |
| `/transport/play`, `stop`, `record`, `position`, `tempo`, `loop` | the transport, in the schema |
| `/tracks/1/name`, `guid`, `guid_from_file`, `volume`, `pan`, `mute`, `solo`, `arm` | the first track, in the schema; `/tracks/1/sends/1/volume`, `/tracks/1/fx/1/params/1`, … below it |
| `/master/volume`, `/master/pan`, `/master/fx/1/…` | the main track, in the schema |
| `/live/tempo`, `/live/is_playing`, `/live/metronome`, `/live/loop`, … | the song's properties, read/write where Live allows it |
| `/live/start_playing`, `/live/stop_playing`, `/live/undo`, `/live/create_midi_track`, `/live/delete_track`, … | Live's functions, written to call them (`ACCESS` 2, no value). One that creates, deletes or edits is one Undo in Live |
| `/live/tracks/0`, `/live/tracks/1`, … | the tracks, in Live's order |
| `/live/return_tracks/0`, … | the return tracks |
| `/live/master_track` | the main track |
| `/live/scenes/0`, … | the scenes |
| `/live/view`, `/live/groove_pool` | the song's view and its groove pool |

**A MIDI clip's notes**, at `/live/tracks/0/clip_slots/0/clip/notes`: one
JSON string, `{"notes": [...]}`, each note with the fields of Max's
`get_notes_extended` (`note_id`, `pitch`, `start_time`, `duration`,
`velocity`, `mute`, `probability`, `velocity_deviation`,
`release_velocity`). It is read only by a `GET` of that address, never with
the tree: the tree shows the leaf without its value. Writing it replaces
every note of the clip, all or nothing, in one undo step in Live; `note_id`
is ignored, Live gives the notes new ones, and only `pitch`, `start_time`
and `duration` are required. A document that is not JSON, or a note out of
its range, changes nothing and is said in Live's log. For tools without
JSON, `/live/tracks/0/clip_slots/0/clip/add_note` takes `pitch start_time
duration velocity mute` and adds one note. A large clip is read over HTTP
and written over the WebSocket: over UDP, a datagram holds 9,216 bytes at
most from a Mac, about 58 notes (measured: 60 notes make 9,352 bytes).

```bash
curl -s "http://127.0.0.1:7120/live/tracks/0/clip_slots/0/clip/notes?VALUE"
oscsend 127.0.0.1 7121 /live/tracks/0/clip_slots/0/clip/add_note fffff 60 0 1 100 0
```

**A device parameter's text**: `/live/tracks/0/devices/0/parameters/3/value_text`
is the value as Live shows it, `1.20 kHz`, and follows the value: a client
that listens to it receives the new text at each change. `value_items`, on a
quantized parameter only, is the names of its values as a JSON array,
`["Low", "High", "Band", "Notch"]`. Both are read only by a `GET` of their
address, never with the tree, and are read only.

```bash
curl -s "http://127.0.0.1:7120/live/tracks/0/devices/0/parameters/3/value_text?VALUE"
```

**The arrangement**: `/live/tracks/0/arrangement` is every clip of a track in the
arrangement, as a JSON string, `{"clips": [{"name": "Verse", "start_time": 32.0,
"end_time": 96.0, "color": 3847625, "muted": 0, "is_midi_clip": 1}, ...]}`, in
beats. The clip at place 2 is the object `/live/tracks/0/arrangement_clips/2`,
with all its properties. Read only, by a `GET` of this address, never with the
tree; a client that listens to it receives the new text about half a second
after a change. A group, a return and the main track have none. The locators are
`/live/cue_points/<n>`: `name`, `time`, and `jump`, that goes there, at the launch
quantization while Live plays. Live numbers them in the order they were made: sort
them by `time`.

```bash
curl -s "http://127.0.0.1:7120/live/tracks/0/arrangement?VALUE"
oscsend 127.0.0.1 7121 /live/cue_points/2/jump
```

Three functions write it, times in beats: `/live/tracks/0/duplicate_clip_to_arrangement`
takes the address of a clip, of the Session or not, and a time;
`/live/tracks/2/create_audio_clip`, on an audio track, the absolute path of a file of the
computer that runs Live, and a time; `/live/scenes/0/duplicate_to_arrangement` copies a
scene, and takes nothing, or a time (below 0: after the last clip), then a length (0:
the longest clip of the scene, in whole bars). Clips that loop are repeated to that
length. A locator with the scene's name is made at its start; none while Live plays,
since Live makes one only at the position that plays. The copy is made about a tenth of a
second after the call, and what is sent next, an edit, an Undo or Play, waits for it. What a copy falls on is replaced, as in
Live. Between `/live/begin_undo_step` and `/live/end_undo_step`, several are one Undo.

```bash
oscsend 127.0.0.1 7121 /live/tracks/0/duplicate_clip_to_arrangement sf /live/tracks/0/clip_slots/0/clip 32
oscsend 127.0.0.1 7121 /live/scenes/0/duplicate_to_arrangement
oscsend 127.0.0.1 7121 /live/scenes/1/duplicate_to_arrangement ff 64 32
```

**The scale**: `/live/scale_intervals` is the scale chosen in Live, as half
steps from the root in a JSON array, `[0, 2, 4, 5, 7, 9, 11]` for Major; a
clip has its own, `<clip>/scale_intervals`. Read only, read with the tree,
and followed: a client that listens to it receives the new scale at each
change. With `root_note` and `scale_name`, a client needs no table of
scales of its own.

```bash
curl -s "http://127.0.0.1:7120/live/scale_intervals?VALUE"
```

**The selection, and every reference to another object**, is the address
of that object: `/live/view/selected_track` reads `/live/tracks/3`, an empty
string when nothing is selected. `selected_scene`, `detail_clip`,
`highlighted_clip_slot`, `selected_chain`, `selected_parameter` under
`/live/view`, and `/live/tracks/0/view/selected_device`, likewise. A client
that listens receives the new address when the selection changes in Live,
and also when the selected object moves (a track inserted before it); write
an address to select its object, where Live lets it be set
(`selected_parameter` and a track's `selected_device` are read only: select a
device with `select_device`). An address that names no object of the tree
changes nothing and is said in Live's log; so is an object of the tree that
Live does not publish here, which reads as an empty string.

```bash
oscsend 127.0.0.1 7121 /live/view/selected_track s /live/tracks/2
```

Below a track of `/live`: its properties (`arm`, `mute`, `solo`, `color`,
`name`, the routings), its functions, and `/live/tracks/0/clip_slots/0/…`,
`/live/tracks/0/devices/0/…`, `/live/tracks/0/mixer_device/…`. A device's
parameters are `/live/tracks/0/devices/0/parameters/0/value`, with the `RANGE`
Live gives them; a
rack goes on into `chains`, and a drum rack into its pads.

The shape of a leaf:

| In the node | Meaning |
| :- | :- |
| `ACCESS` 1, 2, 3 | read-only, write-only (a Live function), read/write |
| `TYPE` | `f`, `i`, `s`, `T`/`F` (a bool), `I` (a function without argument) |
| `RANGE` | where Live states one: a device parameter's value, the song's tempo and a scene's tempo (20 to 999); in the schema, its ranges (docs/schema.md). A write is bounded to it |
| `UNIT` | in the schema: `gain.db` on a volume, `time.second` on the position, `time.bpm` on the tempo |
| `DESCRIPTION` | the Live object's name on a container; on a function with required arguments, what its arguments are and their units; on a parameter of the schema, its name |
| `CLIPMODE` | `both` where there is a range |

A property Live refuses to set is published read-only, so that a client is not
offered a write Live throws away: `is_showing_chains` on a track that holds no
rack able to show its chains, `name` on the main track. A value Live reports
outside a range is published as Live reports it: a scene with no tempo of its
own reads -1 where the range is 20 to 999, and `tempo_enabled` says which.

To see the whole thing, point the [OSCQuery
Inspector](https://github.com/gluon/oscq-inspector) at the device, or:

```bash
curl -s http://127.0.0.1:7120/ | python3 -m json.tool | less
```
