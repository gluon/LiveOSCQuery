# LiveOSCQuery 0.1.0, release notes

Draft. What is still missing before this can be published is at the end.

## What it is

Ableton Live's object model as an OSCQuery server, served from a MIDI Remote
Script inside Live. The set is discoverable by name over mDNS, readable and
writable in both directions, and the address space follows Live: a track you
create appears, a track you delete disappears.

One component: the server runs inside Live. No helper process, nothing else to
start, nothing to install with `pip`.

## Install and enable

Unzip `LiveOSCQuery-0.1.0.zip`, put its folder in
`~/Music/Ableton/User Library/Remote Scripts/LiveOSCQuery`, start Live, and choose **LiveOSCQuery** as a Control Surface in
**Link, Tempo & MIDI**. Input and Output stay on **None**. The README has the
detail.

The device is then announced as `LiveOSCQuery` over mDNS, serving HTTP and
WebSocket on port 7120 and OSC over UDP on port 7121.

## What you get

- Live's object model under `/live`: the song, its properties, Live's
  functions as write-only addresses, and the containers below it
  (`/live/tracks/0`, `/live/return_tracks/0`, `/live/master_track`,
  `/live/scenes/0`, `/live/view`, `/live/groove_pool`).
- Beside it, at the root, the address schema of PRISM's DAW servers
  (`/transport`, `/tracks/<n>`, `/master`, from 1, the volume in dB, device
  parameters from 0 to 1), each address an alias of a property of `/live`:
  docs/schema.md.
- Below a track: its properties and functions, its clip slots, its devices and
  their parameters with the `RANGE` Live gives them, its mixer. A rack goes on
  into its chains, a drum rack into its pads.
- A client sees the whole tree and receives only what it asked for with
  `LISTEN`. A property Live cannot observe is polled while a client listens to
  it.
- Found by name from the [OSCQuery Inspector](https://github.com/gluon/oscq-inspector),
  from Python with the bundled library, from Max with the `ossia` objects, and
  from any OSCQuery client that browses `_oscjson._tcp`.

## Known limits

macOS only. Reading the whole tree of a large set is expensive (48 MB and
about 3 s on a set of 64 tracks of 8 devices): read the subtree you need and
keep what you read, since a reading carries an `ETag` and the device answers
304. `LISTEN` on everything of such a set costs seconds and memory. A client
does not receive the value Live reports for its own write unless Live holds a
different value. Functions that only return a value are not published, and
optional arguments are not: a function is called with Live's defaults. The
README lists all of it.

## Built on

prism-oscquery 0.6.0 (MIT), with websockets 17.4 (BSD-3-Clause), zeroconf
0.154.0 (LGPL-2.1-or-later) and ifaddr 0.2.0 (MIT), each bundled unmodified
under `vendor/` with its own licence file. LiveOSCQuery itself is MIT, see
`LICENSE`.

## Tested

Ableton Live 12.4.16 and its Python 3.11.6, macOS 15.7.7, Apple M1 Max.
Windows and Linux are not tested.

## Not ready yet

This release cannot go out until what follows is done. Each item says where
it stands on 2026-11-25; none of it is proven by this draft. Julien Bayle
then makes the repository public and publishes the release himself.

### Checks by hand, in Live

From [acceptance.md](acceptance.md). Its record table is empty: no full run
is recorded, on any core. The bundled core is 0.6.0 since 2026-12-03: every
check below that was done was done on 0.5.3, and the phase 1 to 3 benches
have not run in Live on 0.6.0.

- Section 1, TouchDesigner: not checked on 0.5.3
  ([checks/touchdesigner.md](checks/touchdesigner.md)).
- Section 7, Max with the `ossia` objects. Step 1 asks for a new, small set:
  on 0.5.3 and the base set, a Max client found the device by name, listened
  to `/tempo`, wrote it and followed a change made in Live, 2026-11-22
  ([checks/max.md](checks/max.md)). Step 2, the large set: not checked.
- Section 10, a real network change: proven by a simulation inside Live, on
  0.5.3 (announced again in 2.49 to 4.21 s, [phase3.md](phase3.md)); not on a
  real change ([checks/network.md](checks/network.md)).
- Section 11, the install from the release archive, and the settings in
  Live: [checks/install.md](checks/install.md), not run yet.
- Sections 0, 2 to 6, 8 and 9: no run recorded. What comes closest, by
  script: cold starts of Live on 0.5.3, 6 of 6 with a complete tree
  ([cold-start.md](cold-start.md)), for section 9.

### Work not done yet

From [DESIGN.md](DESIGN.md), Phase 4. Most of it is code and text, with
no bench; the settings then need a check in Live to be proven, and tracing
the late values needs a run in Live.

- Settings without editing Python, in one documented file that an update
  does not overwrite: the device name, the ports, and network access, open by
  default, with a setting for this machine only. Written and tested outside
  Live, 2026-11-25 (README, Settings); not yet proven in Live: each setting
  read, and `"this machine"` refusing a client from another machine.
- The version defined once in the code and written to Log.txt at load:
  written, 2026-11-25; not yet seen in Live's log.
- A packaging command that builds `LiveOSCQuery-0.1.0.zip`, with a test that
  lists the archive and fails on anything Live does not need: written,
  2026-11-25 (`tools/package.py`, `tests/test_package.py`). Not yet installed
  in Live (section 11 above).
- `checks/install.md`, the check by hand of that archive: written,
  2026-11-25, not run.
- The README's install: the macOS firewall prompt, updating, uninstalling,
  troubleshooting. Written, 2026-11-25 (README, Install and
  Troubleshooting); the install from the archive is section 11 above, and
  the firewall prompt was not seen: on the Mac tested, Live was already
  allowed.
- The development documentation in `docs/DEVELOPMENT.md`: moved,
  2026-11-25.
- The writer's late own values seen in the properties bench, traced to their
  source: not traced ([phase3.md](phase3.md), Phase 1 and phase 2 benches,
  on the final code).
- [checks/touchdesigner.md](checks/touchdesigner.md) to cover the full
  address space: written, 2026-11-25 (part 4: types, a track, a device
  parameter, a function, a structure change); not run.
- The grep of the whole history for machine identifiers and assistance
  traces: run 2026-11-25, 56 commits of every branch. No assistance trace,
  no machine name, no home path. One finding: this Mac's address on the
  local network, in `docs/checks/max.md` and `tests/test_step4_auto.py`,
  committed in `30edf92` and `e258a59`; replaced in the files by a
  documentation address, still in those two commits. Rewriting them is
  Julien Bayle's decision, before the repository goes public. The other
  addresses found are an example in ifaddr's own metadata and an invented
  one in a test.

### The common schema (D-0093, D-0101)

Written and tested outside Live, 2026-11-25 (`app/schema.py`,
`tests/test_schema.py`, the table in [schema.md](schema.md)). Not run in
Live: section 7b of the acceptance, and what [schema.md](schema.md), Not
proven yet, lists (the dB of `display_value` when written, the guid kept
across a save, nothing written by browsing or by a `LISTEN`). The
performance figures were measured before it and are to measure again.

### Not proven on 0.5.3, and not a criterion

Listed in the README, Performance: a second listening client receiving every
change of a client's drag, and a client that reads `/tracks` again at every
structure change while the 64 tracks are built. Neither is a criterion of
Phase 4. On 0.4.0, in Live 12.4.6, the second client received every change,
and 2 readings of `/tracks` of 69 were cut.
