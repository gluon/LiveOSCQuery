# The common schema, and the object model it points to

LiveOSCQuery serves two trees, side by side (docs/decisions.md, 2026-11-25,
D-0101 of the PRISM working group):

- `/live`: Live's object model, complete, as it was served at the root before:
  `/live/tempo`, `/live/tracks/0/mixer_device/volume/value`, every property
  and function of every object. For those who know Live's API.
- At the root: the address schema every DAW server of PRISM serves,
  `prism-daw-oscquery`, `schema/schema.json` version 1.0.0: `/transport`,
  `/tracks/<n>`, `/master`, every index from 1, the volume in dB. A binding or
  an interface made against REAPER's server works here without rewriting.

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
| `<T>/volume` | `<T>/mixer_device/volume/display_value` | none: Live's display value is in dB. Silence (Live's −inf, or anything at or below −150) is served as −150; a write at or below −150 sets the fader to its minimum |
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
- A client that listens to every leaf of the tree, as prism-oscquery's Python
  client does, so writes nothing into the set.
- A set that is not saved keeps nothing: the guid lasts once the set is
  saved.
- A duplicated track: if Live copies its stored data, the copy holds the same
  guid; the first track to hold it keeps it, the copy is given a new one the
  first time it is read.
- `"track_guid": false` in the settings (README, Settings): nothing is
  written, and `/tracks/<n>/guid` is not served.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/guid-states-dark.png">
  <img src="img/guid-states.png" width="1040" alt="A track's guid has three states. None: served without a value, the state of a new track or of a copy holding another track's guid, unchanged by a LISTEN, a GET of a container or the set loading. A GET of /tracks/n/guid?VALUE writes it with Track.set_data, the only write into the set, and it is stored in the open set, unchanged by a LISTEN or a GET. Saving the set saves it in the set's file; opening the set again gives it back as stored.">
</picture>

`none` is served without a `VALUE`; `stored` and `saved` with the guid. Only
the one arrow from `none` to `stored` writes into the set.

## How a value goes both ways

Both trees name the same property; Live's side holds one listener for it
while any client listens to either address, and sends each change to both.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/one-listener-dark.png">
  <img src="img/one-listener.png" width="1080" alt="Client A listens to /tracks/1/volume and client B to /live/tracks/0/mixer_device/volume/display_value. Both go through the LiveOSCQuery server, which holds one value per address, to Live's side, which holds one listener on display_value of track 1's volume in Live. The listener is added when a client listens to either address and removed when no client listens to either; each change goes out on both addresses.">
</picture>

A write on the schema's address, by client A, while client B listens to the
object model's:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/write-no-echo-dark.png">
  <img src="img/write-no-echo.png" width="1044" alt="A write with no echo, in seven steps. 1: client A writes /tracks/1/volume -6.0 to the server. 2: the server passes the write to Live's side. 3: Live's side sets display_value to -6.0 in Live. 4: Live's listener reports a value close to -6.0. 5: Live's side gives the server -6.0 on both addresses. 6: the server sends /live/tracks/0/mixer_device/volume/display_value -6.0 to client B, which listens to it. 7: nothing goes back to client A, which wrote -6.0 while Live holds -6.0.">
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
| `/tracks/<n>/sends/<m>/pan` | served | not served: Live has no pan per send |
| `<T>/fx/<k>/guid` | served | not served: Live stores nothing on a device |
| PRISM Automation's parameters | read only, by the plugin's identity | read and write: Live does not give a plugin's identity to a script |
| `/tracks` in a set without tracks | served, empty | not served: a container is served from its leaves |
| A structure change | `PATH_RENAMED` in an order where no address is taken twice, through `moving-<n>` for a cycle | `PATH_RENAMED` sorted by index as for the object model; plus one `PATH_CHANGED` per tree on the highest common path of the change |
| `HOST_INFO`, `EXTENSIONS` | `PEERS`, `CLIENT_NAME`, `PATH_CHANGED` | the core's set, which holds them and more (README, Deviations and extensions) |

## Not proven yet

Outside Live, with a fake set (`tests/test_schema.py`), everything above is
tested. In Live, nothing yet. To check there:

- `display_value` of a track's volume and of a send: in dB when read, as the
  bench records of phase 2 show (0.0 at unity, −19.44 for a value of 0.37);
  **taken in dB when written** is not known; what Live reports at the
  fader's minimum (−inf, or a floor such as −70).
- That a listener on `display_value` reports when the fader moves, and under
  an envelope that plays.
- `Track.set_data`: that a guid written is saved with the set and read again
  at reopening; that loading a set, browsing the tree and listening to every
  guid mark nothing as changed; that Live copies the data with a duplicated
  track, or not.
- The figures of the README, Performance, were measured before the schema:
  the tree now holds more leaves (about one per device parameter more), and
  its full reading and `LISTEN` on everything cost more. The benches are to
  run again.
