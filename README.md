# LiveOSCQuery

A Python MIDI Remote Script that exposes Ableton Live's object model as an OSCQuery server: discoverable by name over mDNS, readable and writable in both directions.

- Design and acceptance criteria: [docs/DESIGN.md](docs/DESIGN.md)
- Decisions: [docs/decisions.md](docs/decisions.md)

## Status

- Phase 1, feasibility (tempo only): proven in Live 12.4.6 from the core's Python client, 2026-11-12, with the server inside Live: [docs/phase1.md](docs/phase1.md). The TouchDesigner check is written, not run: [docs/checks/touchdesigner.md](docs/checks/touchdesigner.md).
- Phase 2, full object model: the six steps tested; the load set of 64 tracks of 8 devices built, read and listened to: [docs/phase2.md](docs/phase2.md). Open: prism-oscquery's client cannot follow a device of more than 65,536 leaves.
- Phase 3, hardening: proven in Live 12.4.6, 2026-11-13, but for what [docs/phase3.md](docs/phase3.md) lists as not proven: echo without the writer's own values; functions that only return a value not published, descriptions written here for those with arguments, no Live docstring; the load set's full tree from 86.9 MB to 47.4 MB, Live's tick at most 127 ms while it is read; memory flat over reloads, listening, reading and building, Live's own growth identified; no listener left; polling of 1,000 properties at 238 ms p95; a network change proven by simulation inside Live, a real one still to check ([docs/checks/network.md](docs/checks/network.md)); the phase 1 and phase 2 benches pass again.
- Core on prism-oscquery 0.5.0, 2026-11-17: `vendor/prism-oscquery` is the tree of the tag `v0.5.0`, and the server takes the listeners, the writes and the echo rule from its extension points (`on_listen()`, `on_write(defer=True)`, `applied()`); the tree still goes through the core's tables, not `change()`, which would want a Leaf object per leaf. Proven outside Live with `tools/fake_live.py` and 55 unit tests. Inside Live 12.4.7: it loads, serves and rebuilds over six cold starts, 21,928 properties published on the point 9 set, no failure in `Log.txt`; the phase 1, 2 and 3 benches have **not** been run on it yet. What the core is asked for next: [docs/core-requests.md](docs/core-requests.md).
- Cold start, 2026-11-17: **not reproduced with the 0.5.0 core**. Checked by hand in the OSCQuery Inspector, where the device is listed, connects and works after a start of Live with no reselection, and by `tools/check_cold_start.sh`, 6 runs of 6 (Live's default template and a saved set). Nothing was changed to correct it; the build-before-load race is still there and three causes are refuted: [docs/cold-start.md](docs/cold-start.md).
- Properties Live refuses, 2026-11-17: `is_showing_chains` is published read-only where `can_show_chains` is False, `/master_track/name` read-only, a scene's `tempo` carries Live's range 20 to 999 and still publishes the -1 of a disabled scene, and `back_to_arranger` stays writable (Live takes 0, which goes back to the Arranger). `scale_name` becomes a menu of Live's 35 scale names once `app/lom_table.json` is rebuilt in the Live that runs it. Measured, decided and tested: [docs/properties-refused.md](docs/properties-refused.md).
- Backlog: run the phase 1, 2 and 3 benches on the 0.5.0 core in Live; try the cold start on a document that loads slowly ([docs/cold-start.md](docs/cold-start.md)); the properties Live refuses as writable and the scene tempo's range, decisions open in [docs/properties-refused.md](docs/properties-refused.md); rebuild `app/lom_table.json` in Live 12.4.7, it was introspected in 12.4.6; run the TouchDesigner check; publish 0.1.0 (macOS, MIT) with its `LICENSE`.

## Layout

- `__init__.py`: the entry point Live loads; it runs `app/` and reloads it on command.
- `app/`: the server (`server.py`, a subclass of the core's), Live's side (`live.py`), the app (`main.py`).
- `tools/live.py`: reload the app in Live, run code on Live's thread, read its measurements and log lines.
- `tools/fake_live.py`: the app outside Live, against a fake song.
- `bench/phase1.py`, `bench/phase2.py`, `bench/phase3.py`: the acceptance benches, from the core's Python client.
- `app/descriptions.py`: the functions not published and the descriptions of those with arguments.
- `tests/`: unit tests without Live, `.venv/bin/python -m unittest discover tests`.
- `app/introspect.py`, `app/lom_table.json`: the object model table, built inside Live; `app/lom.py`: the adapter that reads it.

## Development

```
ln -s "$PWD" ~/Music/Ableton/User\ Library/Remote\ Scripts/LiveOSCQuery
python3.11 -m venv .venv
python3 tools/live.py reload
.venv/bin/python bench/phase1.py
```

The bench and the tools use the vendored packages; the venv needs nothing installed.

## Deviations and extensions

Against the OSCQuery proposal at `e3d8e3b` (line numbers of its `README.md`):

- l. 149, echo: a client does not receive the value Live reports for its own write. It receives the value Live holds only when that value differs from what it wrote (a bound, a refusal), whether it listens or not. Every other listening client receives every change. The proposal sends a written value to every listening client, the writer included. This is the core's own rule since prism-oscquery 0.5.0 (`applied()`), no longer written here.
- l. 158 to 167: followed. A structure change gives one `PATH_REMOVED`, `PATH_RENAMED` or `PATH_ADDED` per container, not per method, then one `PATH_CHANGED` with the highest common path of the batch (l. 160). The core's `ATTRIBUTES_CHANGED` after `PATH_ADDED` is not sent for these containers.
- l. 96 to 101: Live functions are methods with `ACCESS` 2 and no `VALUE`; `?VALUE` on them is 204. A function without required argument has `TYPE` `I`; one with required arguments has the `TYPE` of their values. Writing calls it.
- l. 103: numbers have a `RANGE` only where Live gives one (a device parameter's value, the song's tempo, a scene's tempo). A `RANGE` says what a client may write, and a write is bounded to it; a value Live reports is published as Live reports it, even outside the range (a scene with no tempo of its own reads -1). A string Live takes only certain values of carries them as `RANGE` `VALS` (`scale_name`), when the object model table was built in the Live that is running.
- l. 107, `DESCRIPTION`: a container carries the Live object's name when it has one, read when the container is published. A function with required arguments carries a description written in this project, which names its arguments and their units (`app/descriptions.py`). Properties and functions without required argument carry none. Live's docstrings are not published; they stay in `app/lom_table.json`.

Not published:

- Functions that only return a value, since OSCQuery has no return value; their addresses answer 404. Clip: `get_all_notes_extended`, `get_selected_notes`, `get_selected_notes_extended`, `beat_to_sample_time`, `sample_to_beat_time`, `seconds_to_sample_time`, `note_number_to_name`. Sample: `beat_to_sample_time`, `sample_to_beat_time`, `gain_display_string`. DeviceParameter: `str_for_value`. SimplerDevice: `guess_playback_length`. Song: `get_beats_loop_length`, `get_beats_loop_start`, `get_current_beats_song_time`, `get_current_smpte_song_time`, `is_cue_point_selected`. WavetableDevice: `get_modulation_target_parameter_name`, `get_modulation_value`. MaxDevice: `get_bank_count`, `get_bank_name`, `get_bank_parameters`. PluginDevice: `get_parameter_names`.
- Optional arguments: a function is called with Live's defaults for them.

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

- Properties whose values have no OSC type here (references to other objects, vectors of strings, routing objects), and functions with object arguments or arguments of several types (counted in `tools/live.py stats`, `tree.unpublished`).

Extensions served, from the core, declared in `HOST_INFO`: `PEERS` and `CLIENT_NAME`, `PRISM_CONNECTIONS` and `PRISM_NAME`, `ATTRIBUTES_CHANGED`, `OSC_STREAMING` with `START_OSC_STREAMING`. See the core's README, Extensions.

## Third-party code

Copied unmodified under `vendor/`, each with its own license:

- `vendor/prism-oscquery`: OSCQuery core, prism-oscquery 0.5.0 (MIT, Copyright CNRS), the tree of its tag `v0.5.0`.
- `vendor/websockets`: websockets 17.4 (BSD-3-Clause), pure Python, built with `BUILD_EXTENSION=no`.
- `vendor/zeroconf`: zeroconf 0.154.0 (LGPL-2.1-or-later), pure Python, built with `SKIP_CYTHON=1`.
- `vendor/ifaddr`: ifaddr 0.2.0 (MIT).
- `vendor/cpython-ctypes`: the `ctypes` package of CPython 3.11.14 (PSF-2.0), used only by a Python that lacks it, as Live's does.

The versions satisfy what prism-oscquery 0.5.0 requires: websockets 17 or later, zeroconf 0.151.5 or later, ifaddr 0.2 or later. The sdists' SHA-256: websockets-17.4.tar.gz `09d3939b70df0c8ad2da145ebd50978bccaee1d565e838b0e7921a34d38571eb`, zeroconf-0.154.0.tar.gz `830315497af9bbd75924c2218cd3b64f0bde0e808ee316aabb5d9288836c0c43`, ifaddr-0.2.0-py3-none-any.whl `085e0305cfe6f16ab12d72e2024030f5d52674afad6911bb1eee207177b8a748`.

## License

MIT, decided on 2026-11-13; the `LICENSE` file comes with the publication. The vendored packages keep their own licenses (above).

## Platforms

Version 0.1.0 targets macOS. Windows is not tested: the path through `ctypes` and ifaddr, which the mDNS announcement needs, is proven only inside Live on macOS.

Tested in **Ableton Live 12.4.7** (its Python 3.11.6), macOS 15.7.7, Apple M1 Max. The figures of phases 1, 2 and 3 were measured in Live 12.4.6 and say so where they are given ([docs/phase1.md](docs/phase1.md), [docs/phase2.md](docs/phase2.md), [docs/phase3.md](docs/phase3.md)); everything measured from 2026-11-17 on is Live 12.4.7.
