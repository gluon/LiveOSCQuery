# The common schema, and the object model it points to

LiveOSCQuery serves two trees, side by side:

- `/live`: Live's object model, complete, as it was served at the root before:
  `/live/tempo`, `/live/tracks/0/mixer_device/volume/value`, every property
  and function of every object. For those who know Live's API.
- At the root: a common schema, version 1.0.0, the same addresses whatever
  the DAW: `/transport`, `/tracks/<n>`, `/master`, every index from 1, the
  volume in dB. A binding or an interface made against another DAW that
  serves this schema works here without rewriting.

Each leaf of the schema is an **alias** of one property of the object model,
not a value of its own: a write on either address is a write of that
property, and a change of the property reaches the clients of both. The one
exception is `/tracks/<n>/guid`, below. `app/schema.py` is the code;
`tests/test_schema.py` proves, outside Live, that a write on one address reads
back on the other with no echo to its writer, and that a client listening to
both receives each change on each.

## The table

`<n>` is a track counted from 1, `<i>` the same track counted from 0 (`<n>` −
1); likewise `<m>`/`<j>` for a send, `<k>`/`<d>` for a device. `<T>` stands
for `/tracks/<n>` on the schema's side and `/live/tracks/<i>` on Live's, or
for `/master` and `/live/master_track`.

| Schema | Object model | Conversion |
| :- | :- | :- |
| `/transport/play` | `/live/is_playing` | none |
| `/transport/stop` | `/live/is_playing` | the opposite: true while stopped; true stops, false does nothing |
| `/transport/record` | `/live/record_mode` | none |
| `/transport/position` | `/live/current_song_time` | beats × 60 / tempo: seconds at the tempo of now |
| `/transport/tempo` | `/live/tempo` | none |
| `/transport/loop` | `/live/loop` | none |
| `/tracks/<n>/name` | `/live/tracks/<i>/name` | none |
| `/tracks/<n>/guid` | none: stored in the set (below) | |
| `/tracks/<n>/guid_from_file` | none: read only (below) | |
| `<T>/volume` | `<T>/mixer_device/volume/display_value` | none: Live's display value is in dB. The minimum is −70, the floor Live reports at a fader's minimum: anything at or below −70 (Live's −inf included) is served as −70, and a write at or below −70 sets the fader to its minimum |
| `<T>/pan` | `<T>/mixer_device/panning/value` | none: −1 to 1 in both |
| `/tracks/<n>/mute`, `solo`, `arm` | `/live/tracks/<i>/mute`, `solo`, `arm` | none |
| `/tracks/<n>/sends/<m>/volume` | `/live/tracks/<i>/mixer_device/sends/<j>/display_value` | as the volume |
| `<T>/fx/<k>/name` | `<T>/devices/<d>/name` | none; read only in the schema |
| `<T>/fx/<k>/enabled` | `<T>/devices/<d>/parameters/0/value` | the "Device On" switch: true at its maximum; served only when the first parameter is named "Device On" |
| `<T>/fx/<k>/params/<p>` | `<T>/devices/<d>/parameters/<p>/value` | (value − min) / (max − min), 0 to 1; written back as min + v × (max − min), to the nearest step when Live quantizes the parameter. `<p>` is Live's own index: parameter 0 is "Device On", served as `enabled` |

`<T>/fx` is a track's own devices, not those inside a rack's chains. The
tracks are `song.tracks`: the return tracks are not in the schema, and stay
under `/live/return_tracks`.

A value the schema wrote is answered as written when Live reads it back
within 10⁻⁴ of it (`schema.TOLERANCE`): a −6 dB written comes back −6, not as
Live's float32 of it, so the writer is not sent a correction it did not
cause.

## The track's identity

Live gives a track no identity that lasts, so `/tracks/<n>/guid` is stored
in the set, with `Track.set_data`, under `liveoscquery.guid`: saved with the
set, read again when it is opened.

- Written only when a client reads that address by itself: `GET
  /tracks/<n>/guid?VALUE` (or `GET /tracks/<n>/guid`). Never when a set
  loads, never when a client reads a container (a full `GET /` serves the
  guids already stored and leaves the others without a value), and never on
  a `LISTEN`.
- A `LISTEN` on a guid not stored yet sends nothing, and keeps nothing in the
  set; when a `GET` stores it, every client that listens to it receives it,
  as any change of value. A `LISTEN` on a guid stored already sends nothing
  either: it does not change.
- A client that listens to every leaf of the tree, as the bundled Python
  client does, so writes nothing into the set.
- A set that is not saved keeps nothing. Live does not count a guid alone
  as a change (Live 12.4.16, 2026-11-25): Cmd-S then writes nothing, and the
  guid is lost at close. It lasts once the set is saved after a change Live
  counts, such as a duplicated track ([track-identity.md](track-identity.md)).
- `/tracks/<n>/guid_from_file`, read only, a boolean: `true` when the track's
  guid was read from the set as it was opened, `false` when it has none yet
  or it was stored in this session. A client that finds `false` knows its
  guid may not be there next time. Reading or listening to it writes
  nothing, and it does not change for a track. It is known only while the
  script runs: if Live restarts the script without loading a set (the
  Control Surface chosen again), a guid stored before reads `true`.
- A duplicated track: if Live copies its stored data, the copy holds the same
  guid; the first track to hold it keeps it, the copy is given a new one the
  first time it is read.
- `"track_guid": false` in the settings ([Settings](settings.md)): nothing is
  written, and neither `/tracks/<n>/guid` nor `guid_from_file` is served.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/guid-states-dark.png">
  <img src="img/guid-states.png" width="900" alt="A track's guid: a new or duplicated track has none and shows no value. A GET of its guid address with ?VALUE writes one into the open set, the only time a guid is written; a LISTEN or reading the tree writes nothing. In the open set guid_from_file reads false, and a save with no other change writes nothing, so the guid is lost at close. Saving the set with a change Live counts keeps it in the saved set; opening that set gives it back, and guid_from_file then reads true.">
</picture>

A track with no guid is served without a `VALUE`; once it has one, with the
guid. The `GET` is the only thing that writes into the set.

## How a value goes both ways

Both trees name the same property; LiveOSCQuery holds one listener on it in
Live while any client listens to either address, and sends each change to
both.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/one-listener-dark.png">
  <img src="img/one-listener.png" width="860" alt="Client A listens to /tracks/1/volume and client B to /live/tracks/0/mixer_device/volume/display_value. LiveOSCQuery keeps one listener in Live on track 1's volume for both: two addresses, one value, and each change reaches both clients.">
</picture>

A write on the schema's address, by client A, while client B listens to the
object model's:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/write-no-echo-dark.png">
  <img src="img/write-no-echo.png" width="924" alt="A write with no echo: 1, client A sends /tracks/1/volume -6 to LiveOSCQuery; 2, LiveOSCQuery sets the volume to -6 dB in Live; 3, Live reports the volume is -6 dB; 4, LiveOSCQuery sends /live/.../volume/display_value -6 to client B; 5, nothing goes back to client A, which already has -6.">
</picture>

The same holds the other way, a write on `/live/...` reaching a client of
`/tracks/1/volume`, and for every alias of the table, with its conversion:
`tests/test_schema.py`, `BothWays`, on a fake set that stores its values in
float32 as Live does. What Live itself does with a `display_value` written is
not proven yet (below).

## Where it departs from the schema

| What | Schema 1.0.0 | Here, and why |
| :- | :- | :- |
| `/transport/tempo` range | 1 to 960 | 20 to 999: Live refuses the rest |
| `/transport/position` range | 0 to none | no `RANGE`: the core serves a range only with both bounds |
| `/transport/position` | seconds | seconds at the tempo of now; a tempo that changes along the song is not followed |
| `<T>/volume`, `/tracks/<n>/sends/<m>/volume` range | −150 to 12, silence served as −150 | −70 to 12, silence served as −70: the floor Live reports at a fader's minimum |
| `/tracks/<n>/guid` value | always a value | no `VALUE` until a client's `GET` of it stores one (The track's identity) |
| `/tracks/<n>/guid` | served | not served with `"track_guid": false` |
| `/tracks/<n>/sends/<m>/pan` | served | not served: Live has no pan per send |
| `<T>/fx/<k>/guid` | served | not served: Live stores nothing on a device |
| `/tracks/<n>/guid_from_file` | not in the schema | served, read only: Live saves a guid only with a change it counts, so a client is told whether its guid came from the saved set |
| A known plugin's parameters | read only, the plugin recognised by its identity | read and write: Live does not give a plugin's identity to a script |
| `/tracks` in a set without tracks | served, empty | not served: a container is served from its leaves |
| A structure change | `PATH_RENAMED` in an order where no address is taken twice, through `moving-<n>` for a cycle | `PATH_RENAMED` sorted by index as for the object model; plus one `PATH_CHANGED` per tree on the highest common path of the change |
| `HOST_INFO`, `EXTENSIONS` | `PEERS`, `CLIENT_NAME`, `PATH_CHANGED` | the core's set, which holds them and more ([Deviations and extensions](protocol.md)) |
| A subtree of the DAW's own beside the schema | not said; the DAW servers' checker refuses any node outside the schema | `/live`, Live's whole object model, at the root beside the schema (decided 2026-11-25, kept by Julien Bayle on 2026-12-20). A client of the schema ignores it; whether the schema admits such a subtree is the DAW servers' to decide |
| `<T>/fx/<k>/enabled` | always served | served only when the device's parameter 0 is named "Device On" |
| A device whose parameter 0 is not "Device On" | | that parameter is not in the schema, only under `/live`: no `enabled`, no `params/0`; `params/<p>` stays Live's index `<p>`, from 1 (Julien Bayle, 2026-12-20). Every device seen so far has "Device On" first; not proven for every device |

Checked against the DAW servers' own checker and schema (REAPER's
server, 1.2.1) on 2026-12-20, outside Live: `tools/schema_vs_daw.py`,
[checks/schema-daw.md](checks/schema-daw.md). It found the rows above that it
can see, and nothing else, once `/live` is left out.

## Not proven yet

Outside Live, with a fake set (`tests/test_schema.py`), everything above is
tested. In Live, `tools/offline_auto.py` C.1 to C.8 passed on 2026-12-11
(prism-oscquery 0.6.0, Live 12.4.16, [checks/offline.md](checks/offline.md)):
both trees read the same value with one listener, −6 dB written on
`/tracks/<n>/volume` read −6.0 in Live with no echo to the writer, −70 sets
the fader to its minimum, a device parameter, `enabled`, play and stop, and
the tempo written over OSC. Still to check there:

- A send's `display_value`: its minimum was not measured, and a write in dB
  on a send was not made in Live.
- That a listener on `display_value` reports when the fader moves, and under
  an envelope that plays.
- `Track.set_data`: measured in Live 12.4.16 on 2026-11-25. A guid is saved
  with the set when Live writes the file, and Live copies it with a
  duplicated track. Live does not count a guid alone as a change, so Cmd-S
  writes nothing and the guid is lost at close. The facts and the options
  are in [track-identity.md](track-identity.md); option A was decided on
  2026-11-26. `guid_from_file` is tested outside Live only: that it reads
  `true` after a save with a change and a reopen, and `false` for a guid
  stored in this session, is not proven in Live.
- The figures of [Performance](performance.md) were measured again with the
  schema served, on 0.6.3, 2026-12-20.
- `Song.set_data` (`/live/surfaces`): measured in Live 12.4.16 on
  2026-12-27. A change of surfaces alone is not a change of the set for
  Live: opening another set asks nothing, Cmd-S leaves the file as it was,
  and the surfaces are lost at close. A surface changed in a browser came
  back from that browser's copy when the set was opened again, and the page
  said so. A surface changed with the tempo, then Cmd-S: Live wrote the
  file, and with every page of the app closed and the set opened again,
  `/live/surfaces` read with curl gave that surface, its last page
  included. So the surfaces are in the file when the set is saved after a
  change Live counts.

## Under `/live`, beside Live's properties

Some leaves under `/live` are this project's, not properties of Live's
object model: Live gives what they hold only through functions that take or
give objects. They are read, written and followed through Live's own API.

| Address | What |
| :- | :- |
| `<clip>/notes` | a MIDI clip's notes, a JSON string `{"notes": [...]}` with the fields of Max's `get_notes_extended`; read only by a `GET` of this address, never with the tree; written whole, in one undo step. From `Clip.get_all_notes_extended()`, `remove_notes_by_id()` and `add_new_notes()` |
| `<clip>/add_note` | a function: pitch, start time, duration, velocity, mute; one note added. From `Clip.add_new_notes()` |
| `/live/view/selected_track`, `selected_scene`, `detail_clip`, `highlighted_clip_slot`, `selected_chain`, `selected_parameter`, `mod_mapping_device`, `mod_mapping_parameter`; `<T>/view/selected_device`, `<T>/group_track`; `<clip>/groove`; `/live/appointed_device` | a reference: the address of the object Live holds there, `""` for none; written with an address where Live sets it. The property itself, which Live gives as an object |
| `<parameter>/value_text` | read only: the value as Live shows it, `1.20 kHz`; read only by a `GET` of this address; follows the value. From `DeviceParameter.str_for_value(value)` |
| `<parameter>/value_items` | read only, on a quantized parameter: the names of its values, a JSON array; read only by a `GET` of this address. From `DeviceParameter.value_items` |
| `<track>/arrangement` | read only: the clips of the track in the arrangement, a JSON string `{"clips": [...]}`, each with `name`, `start_time`, `end_time` (beats), `color`, `muted`, `is_midi_clip`, in the order of `<track>/arrangement_clips/<n>`; read only by a `GET` of this address, never with the tree; polled twice a second while a client listens. Not on a group, a return or the main track. From `Track.arrangement_clips` |
| `<scene>/duplicate_to_arrangement` | a function: optional, a time in beats, below 0 after the last clip, then a length in beats, 0 for the longest clip in whole bars; the scene's clips copied into the arrangement, those that loop repeated, with a locator of its name unless Live plays or one is there. From `Track.duplicate_clip_to_arrangement()` and `Song.set_or_delete_cue()` |
| `/live/scale_intervals`, `<clip>/scale_intervals` | read only: the scale of the set, or of the clip, as Live gives it, a JSON array of half steps from the root, `[0, 2, 4, 5, 7, 9, 11]` for Major; read with the tree, follows Live's own listener. From `Song.scale_intervals`, `Clip.scale_intervals` (Live 12), a list of whole numbers no leaf of one type holds |
| `/live/surfaces` | the surfaces of `web/surface.html`, kept in the set: a JSON object as text, `""` when the set holds none; read only by a `GET` of this address, never with the tree; written whole, refused unless it is `""` or a JSON object of at most 512 KiB; each write is sent to the other clients that listen. From `Song.get_data()` and `Song.set_data()` under the key `liveoscquery.surfaces`. Live does not count a write of it alone as a change of the set: Cmd-S writes nothing, and the set closes without a question. Saved with a change Live counts, the surfaces are in the file |
