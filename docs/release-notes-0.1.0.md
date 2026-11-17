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

Put the folder in `~/Music/Ableton/User Library/Remote Scripts/LiveOSCQuery`,
start Live, and choose **LiveOSCQuery** as a Control Surface in
**Link, Tempo & MIDI**. Input and Output stay on **None**. The README has the
detail.

The device is then announced as `LiveOSCQuery` over mDNS, serving HTTP and
WebSocket on port 7120 and OSC over UDP on port 7121.

## What you get

- The song at the root: the transport and its properties, Live's functions as
  write-only addresses, and the containers below it (`/tracks/0`,
  `/return_tracks/0`, `/master_track`, `/scenes/0`, `/view`, `/groove_pool`).
- Below a track: its properties and functions, its clip slots, its devices and
  their parameters with the `RANGE` Live gives them, its mixer. A rack goes on
  into its chains, a drum rack into its pads.
- A client sees the whole tree and receives only what it asked for with
  `LISTEN`. A property Live cannot observe is polled while a client listens to
  it.
- Found by name from the OSCQuery Inspector, from Python with prism-oscquery,
  from Max with the `ossia` objects, and from TouchDesigner with PRISM's
  `oscquery` component.

## Known limits

macOS only. Reading the whole tree of a large set is expensive (47 MB and
about 3 s on a set of 64 tracks of 8 devices): read the subtree you need and
keep what you read, since a reading carries an `ETag` and the device answers
304. `LISTEN` on everything of such a set costs seconds and memory. A client
does not receive the value Live reports for its own write unless Live holds a
different value. Functions that only return a value are not published, and
optional arguments are not: a function is called with Live's defaults. The
README lists all of it.

## Built on

prism-oscquery 0.5.0 (MIT), with websockets 17.4 (BSD-3-Clause), zeroconf
0.154.0 (LGPL-2.1-or-later) and ifaddr 0.2.0 (MIT), each bundled unmodified
under `vendor/` with its own licence file. LiveOSCQuery itself is MIT, see
`LICENSE`.

## Tested

Ableton Live 12.4.7 and its Python 3.11.6, macOS 15.7.7, Apple M1 Max.
Windows and Linux are not tested.

## Not ready yet

This release cannot go out until:

- the phase 1, 2 and 3 benches have run on the 0.5.0 core in Live, and their
  figures are in the README in place of the 0.4.0 ones;
- `app/lom_table.json` is rebuilt in the Live that is tested (it was built in
  12.4.6), which is also what lets `scale_name` publish Live's scale names;
- Max with the prism.14 `ossia` objects and PRISM's TouchDesigner `oscquery`
  component are checked against 0.5.0;
- the TouchDesigner check (`docs/checks/touchdesigner.md`) has been run.
