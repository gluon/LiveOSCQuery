# Phase 2, the whole object model: results

Live 12.4.6, its Python 3.11.6, macOS 15.7.7, Apple M1 Max, the server
inside Live with the pump of phase 1. The bench is `bench/phase2.py`, run
from the repository's venv with the vendored prism-oscquery 0.4.0 client, on
the same machine, 2026-11-13, in Live's default set (unsaved) to which
devices, a drum kit and a clip were added. Live's state is read on Live's
thread through `tools/live.py exec`, never through the server.

## The address space

`app/introspect.py` built `app/lom_table.json` inside Live: 68 classes, 26
of them read on instances. `app/lom.py` publishes from it, at the song's
root, every owned Live object as a container (`/tracks/0/mixer_device/volume`),
its bool, int, float and string properties as leaves, its functions with
simple arguments as `ACCESS` 2 leaves. With every relation followed, in the
bench's set: 2,433 containers, 24,980 properties, 9,268 functions; built on
Live's thread in 150 to 260 ms. Left out there: 3,162 property reads that
raise in Live (an audio track's `arm`, a return track's monitoring, and the
like), 182 functions with object arguments or arguments of several types, 4
structure listeners Live refuses (the main track's sends).

## Steps

Each step widens the relations followed (`app/lom.py`, STEPS). For each, the
bench writes every writable property through the address space (a first value
for all, then other values one property at a time for writes Live did not
take), reads Live on its thread, then sets the original value back on Live's
thread and checks that a listening client receives it.

| Step | Containers, leaves | Writable | Changed Live | Reported back to a listening client |
| :- | -: | -: | -: | -: |
| 1. Song and transport | 1, 79 | 28 | 27 (25 as written, 2 adjusted by Live) | 24 of 24 |
| 2. Tracks, returns, main track, mixers | 58, 1,029 | 226 | 205 (144 as written, 61 adjusted) | 168 of 168 |
| 3. Devices, parameters, racks, chains, drum pads | 1,980, 28,124 | 4,326 | 3,923 (2,013 as written, 1,910 adjusted) | 3,876 of 3,898 |
| 4. Clip slots and clips (under `/tracks/0/clip_slots`) | 2,294, 32,734 | 25 | 24 (21 as written, 3 adjusted) | 24 of 24 |
| 5. Scenes (under `/scenes`) | 2,302, 32,830 | 56 | 56 (24 as written, 32 adjusted) | 24 of 32 |
| 6. The rest of the table (views, groove pool, samples, split stereo, chain selector and activator) | 2,433, 34,248 | 488 | 487 (418 as written, 69 adjusted) | 464 of 464, 2 of them polled |

"Adjusted" is Live's own: a color snaps to its palette, a time signature
denominator to a power of 2, a quantized parameter to a step, a return track's
name gets its letter, `display_value` is in displayed units.

Writes that did not change Live, with the reason Live gave in Log.txt or the
state that explains them:

- a disabled parameter: `Value cannot be set, the parameter is disabled` (116);
- `mute` and `solo` of the drum rack's 112 empty pads;
- `is_showing_chains` without a rack of two chains (`Rack needs at least 2 chains to show in-line mixer`);
- `selected_variation_index` without variations (`Variation index out of range`);
- a routing that is not among the available ones, when no other was available;
- `back_to_arranger` set to true, which Live ignores;
- the main track's name, which does not change; an unknown scale name, ignored;
- `arm` of an audio track whose input had become No Input;
- a clip's `is_playing` with the transport stopped (launch is quantized);
- `selected_slice` of a Simpler without slices.

Not reported back:

- 22 quantized on/off parameters, in the second pass, where their `value` and
  `display_value` (the same parameter) were written one after the other: not
  investigated further;
- the 8 scenes' `tempo`: set back to -1 (no scene tempo) on Live's thread, Live
  does not call the tempo listener; `tempo_enabled` is reported.

## Structure

From prism-oscquery's client, following the device by name:

- `/create_midi_track`: Live has a new track; the client receives
  `PATH_ADDED /tracks/5` then `PATH_CHANGED /tracks/5`, and has 116 leaves
  under `/tracks/5`, as many as the server and the model.
- `/delete_track 5`: `PATH_REMOVED /tracks/5`, `PATH_CHANGED /tracks/5`; the
  client keeps no leaf under it; `GET /tracks/5` is 404.
- `/tracks/0/clip_slots/1/create_clip 4.0`: a clip of 4 beats in Live,
  `PATH_ADDED /tracks/0/clip_slots/1/clip` (53 leaves); `delete_clip`:
  `PATH_REMOVED`.
- `/create_scene -1`: `PATH_ADDED /scenes/8` and one `PATH_ADDED` per track's
  new clip slot, then `PATH_CHANGED /`; `/delete_scene 8`: the same removed.
- Renames (l. 161 to 165): duplicating track 0 gives `PATH_RENAMED` from
  `/tracks/4` to `/tracks/5` down to `/tracks/1` to `/tracks/2`, then
  `PATH_ADDED /tracks/1`, `PATH_CHANGED /tracks`. A raw WebSocket client that
  had sent only `LISTEN /tracks/1/mute`, and never read the tree again,
  received that track's mute, changed in Live, at `/tracks/2/mute`.

## Load: 64 tracks of 8 devices

Built through the address space over OSC/UDP (`/create_midi_track`, eight
`/tracks/N/insert_device` with Wavetable, Auto Filter, EQ Eight, Compressor,
Chorus-Ensemble, Delay, Reverb, Utility, then 63 `/duplicate_track`): 39.7 s.
The tree then has 25,824 containers and 368,280 leaves. The 64 tracks were
deleted the same way afterwards (33.7 s), leaving the set's own tracks.

| Measure | Result |
| :- | :- |
| `GET /`, the full tree | 95.5 MB in 4.74 s |
| of which Live's thread, reading 268,084 values | 664 ms, spread over 66 ticks |
| Live's tick during that reading | 100 ms p50, 370 ms p95, 672 ms at most |
| Live's CPU, idle, with and without the pump, before the build | 60 % and 60 % |
| Live's CPU, idle, with the 64 tracks | 95 % |
| Live's resident memory | 2.2 GB before, 6.1 GB after the bench, still 6.0 GB after a reload |

The serialization of 95 MB of JSON on the server's thread holds the GIL:
Live's thread waits, up to 0.67 s. A client that reads the full tree of such a
set makes Live's interface stall for that long.

prism-oscquery's client cannot follow this set:

- with its default of 5 s per step, it never connected: reading the tree takes
  longer, the attempt fails, and the next one reads the tree again (600 s
  without connecting; one pump call waited 571 ms);
- with 300 s per step (`session.timeout`), it connected in 12.5 s, then queued
  its 368,280 `LISTEN` at once: past 65,536 frames waiting (`MAX_QUEUED`,
  `net/host.py`), it closes its own connection, and starts again: 46
  connections in 11 minutes, no address listened. The server's tick then
  stalled up to 3.8 s.

The cost of the listeners was therefore measured with a raw WebSocket client
that sends a `LISTEN` for every leaf, 2,000 at a time:

| Measure | Result |
| :- | :- |
| `LISTEN` sent for the 368,280 leaves | 11.1 s |
| everything listened, from the first `LISTEN` | 12.2 s: 128,253 Live listeners, 139,758 properties polled |
| Live's CPU, idle: not listened, then everything listened | 102 %, then 105 % |
| Live's CPU, playing, everything listened | 106 %, 497 bundles received in 10 s |
| Live's tick, everything listened | 101 ms p50, 113 ms p95 |
| the pump, per call | 0.45 ms p50, 2.9 ms p95, 6.6 ms at most |
| the server's tick | 19 ms p50, 29 ms p95 |
| one round of polling the 139,758 polled properties | 9.1 s |
| every listener removed, after the client closed | 3.6 s |

One Live tick of 463 ms and one server tick of 464 ms were measured in that
run, while the bench read `app.stats()` on Live's thread, which copies the
counts of 368,280 listened addresses: probably the measurement itself, not
verified.

The three runs (build, read, listeners, cleanup) gave the same build and read
times within 2 s. Live's resident memory went from 2.2 GB before the first to
8.4 GB after the third, and does not come back down.

## Phase 1 on this code

`bench/phase1.py`, run on the final code of this branch with `.step` at 1
(the song alone): the 8 criteria of phase 1 proven again; reception to tempo
set 5.2 ms p50, 42.9 ms at most.

## Not proven

- 22 quantized on/off parameters and the 8 scenes' tempo do not come back to a
  listening client (above).
- The read-only observable properties are not all exercised: those that only
  Live changes (meters, playing positions, `can_undo`) were seen moving while
  playing (497 bundles in 10 s), not checked one by one.
- Writes that Live refuses in the bench's set may change Live in another
  state (a rack with two chains, a parameter enabled, a pad with a chain).
- prism-oscquery's client cannot follow the 64-track set (above).
