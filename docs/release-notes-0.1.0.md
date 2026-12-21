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

macOS only. Reading the whole tree of a large set is expensive (54 MB and
about 3.5 s on a set of 64 tracks of 8 devices): read the subtree you need and
keep what you read, since a reading carries an `ETag` and the device answers
304. `LISTEN` on everything of such a set costs seconds and memory. A client
does not receive the value Live reports for its own write unless Live holds a
different value. Functions that only return a value are not published, and
optional arguments are not: a function is called with Live's defaults. The
README lists all of it.

## Built on

prism-oscquery 0.6.3 (MIT), with websockets 17.4 (BSD-3-Clause), zeroconf
0.154.0 (LGPL-2.1-or-later) and ifaddr 0.2.0 (MIT), each bundled unmodified
under `vendor/` with its own licence file. LiveOSCQuery itself is MIT, see
`LICENSE`.

## Tested

Ableton Live 12.4.16 and its Python 3.11.6, macOS 15.7.7, Apple M1 Max.
Windows and Linux are not tested.

## Not ready yet

This release cannot go out until every item below marked **blocking** or
**JB's** is closed. Where each stands on 2026-12-09, on the branch
`void/release-0.1.0` (core prism-oscquery 0.6.3 since 2026-12-19). Julien Bayle then makes
the repository public and publishes the release himself. His checks in Live,
in order and step by step: [checks/before-0.1.0.md](checks/before-0.1.0.md).

- **Done**: nothing is left to do.
- **JB's**: a check in Live or a decision only Julien Bayle can make; nothing
  known to be wrong.
- **Blocking**: something known to be missing or wrong in what would be
  released; it must change before release, whoever changes it.

Before 2026-12-11, everything done in Live was done on 0.5.3, in Live
12.4.16. On 0.6.0, session 1 ran in Live on 2026-12-11 (below); the rest of
the checks in Live have not. On 0.6.1, bundled 2026-12-14, session 1 ran in
Live on 2026-12-15 (below). 0.6.2, bundled 2026-12-17, ran in Live as the
device in session 2, 2026-12-18. 0.6.3, bundled 2026-12-19, ran in Live on
the 64-track set that day, before its release, with the same code.

### Done

- [checks/before-0.1.0.md](checks/before-0.1.0.md), session 1, on 0.6.3:
  PASSED, 47 checks passed, 0 failed, 10 noted, 2026-12-20, commit
  `80c78ee`, Julien Bayle at the Mac. F, the phase 1 bench on the installed
  copy: 8 of 8 criteria proven, 68.1 ms at the median from a client's
  write to the second client. SAVE.1 and SAVE.2 noted as before: Live does
  not count a rename through the API ([checks/offline.md](checks/offline.md),
  Run so far).
- The phase 1 bench's "no freeze and no exception": a WebSocket of the
  bench's own clients lost without a closing frame (1006), as its second
  client changing interface causes, is left out; every other `WARNING`
  still counts, a 1006 of any other client included. Decided by Julien
  Bayle, 2026-12-21 ([decisions.md](decisions.md)); `bench/phase1.py`,
  tested outside Live (`tests/test_phase1_warnings.py`, 202 tests green).
- Session 3, Max, step 1 on 0.6.3: `tools/step4_max_auto.py` on a new small
  set passed, 2026-12-21, commit `281ef04`, nobody at the Mac: found by
  name, listened, wrote, followed Live ([checks/max.md](checks/max.md)).
- Session 6.1, a real network change on 0.6.3: Wi-Fi off 20 s and on,
  2026-12-21, commit `281ef04`, nobody at the Mac: `200` all the time,
  announced again 2.4 s after the new address, 19 lines in Log.txt, no
  traceback, a client by name connected after ([phase3.md](phase3.md),
  Network change).
- Session 4, the Inspector, on 0.6.3, 2026-12-21, commit `1a6eb31`, Julien
  Bayle at the Mac: acceptance sections 0, 2, 3, 5, 7b and 9 passed. Section
  3's step 6 notes the Inspector: a pinned row went on writing to a moved
  track's old address. Section 7b: a guid survives a save and a reopening, a
  `LISTEN` or browsing stores none, a duplicated track gets its own
  ([acceptance.md](acceptance.md), Record). Sections 4 and 6 are below.
- The decision rows that were "default, not yet confirmed" in
  [decisions.md](decisions.md), six of them, among them the zip attached to
  a GitHub release (2026-11-13) and the settings file (2026-11-25):
  confirmed as they are by Julien Bayle, 2026-12-20.
- The archive: `tools/package.py`, `tests/test_package.py`. Installed in
  place of the development link and loaded by Live from the installed folder,
  194 files, 2026-11-25 (`tools/offline_auto.py`, A.1 to A.5).
- The version: `LiveOSCQuery 0.1.0` seen in Live's log at load, 2026-11-25
  (A.4).
- The settings file: each setting read in Live, `"this machine"` bound to
  127.0.0.1, `track_guid` off, 2026-11-25 (B.1 to B.5).
- The common schema (D-0093, D-0101) in Live: C.1 to C.8, 2026-11-25, C.4
  failed at -150 dB; the floor is -70 dB since 2026-11-26, the value Live
  reports at a fader's minimum (tested outside Live).
- A track's guid: decided 2026-11-26, option A with
  `/tracks/<n>/guid_from_file` ([track-identity.md](track-identity.md),
  [decisions.md](decisions.md)); written and tested outside Live.
- The README for users (install, firewall, updating, uninstalling,
  troubleshooting), `docs/DEVELOPMENT.md`, `LICENSE`, the CHANGELOG.
- The core moved to prism-oscquery 0.6.0, 2026-12-03: vendored byte for byte
  from its tag, `tests/test_core_060.py`, every test outside Live green.
- The core moved to prism-oscquery 0.6.1, 2026-12-14: vendored byte for byte
  from its tag `v0.6.1` (`61db842`), which fixes the cause of F below.
  `tests/test_core_061.py`, 2 tests, both failing on 0.6.0; 181 tests
  outside Live run green, under the bench lock, the 4 of the archive
  skipped, its files not being committed yet. Run on 2026-12-16, on
  `5ddade5`: 184 of 185 green, one of the archive's still expecting 0.6.0;
  the test is corrected. Outside Live, Live's GIL
  emulated, 31,487 leaves, a client listening to every leaf: `GET /` 0.52
  and 0.58 s, against 0.41 s on 0.5.1 and 3.7 to 4.3 s on 0.6.0.
- The core moved to prism-oscquery 0.6.2, 2026-12-17: vendored byte for byte
  from its tag `v0.6.2` (`655d233`), whose `src/` and `tests/` are those of
  `dfcf12a`, against which the 185 tests ran green on 2026-12-16. Its client
  reads the values after `LISTEN` together past 256 leaves; its server is
  that of 0.6.1 (`tree.py` gains a function the client uses). Nothing
  changes in `app/`.
- The core moved to prism-oscquery 0.6.3, 2026-12-19: vendored byte for byte
  from the commit of its tag `v0.6.3` (`f515c96`), whose code is that of
  `72e834e`, run in Live that morning (only `CHANGELOG.md` and `README.md`
  differ, by their date). Its client's step timeout counts only the
  device's silence, and an announcement elsewhere no longer restarts an
  attempt the device answered. Its server is that of 0.6.2. Nothing changes
  in `app/`.
- The phase 1 bench against the installed copy (`checks/install.md`, step
  5) is part of `tools/offline_auto.py`, section F, 2026-12-06.
- The tests outside Live, 181, and the phase 1 bench against
  `tools/fake_live.py`, under the bench lock, 2026-12-06 at commit
  `9aa676a`, twice (the first while another job cleared disk caches):
  5 of 8 criteria proven both times. The 3 others were not proven on
  2026-12-03 either, on 0.6.0 and on 0.5.3: the fake Live's address space,
  4 of 25 changes missing at the second listening client, and the listener
  lines of Log.txt. `tools/offline_auto.py --dry-run`: ready, but for the
  lock, which this run held.
- `tools/offline_auto.py`: SAVE.1 and SAVE.2 are notes since 2026-12-09
  (1A). They record what Live kept and fail nothing, so a run where Live
  behaves as on 2026-11-25 can pass. Tested outside Live.
- `void/publication`'s two commits are in this branch: the acceptance
  checklist as it was, and the Phase 4 criteria under another hash, `2de42f0`.
- The grep of the whole history for machine identifiers and assistance
  traces: run again 2026-12-06 over 75 commits of every branch. This Mac's
  address on the local network is in commits `30edf92` and `e258a59`, and a
  home folder path with a note on who ran a check is in `ac25b44`; each is
  fixed in the files. Commits are signed by two names, "Gluon" and "Julien
  Bayle", with one email. Nothing else was found. The history is not
  rewritten (Julien Bayle, 2026-12-09, [decisions.md](decisions.md)).

### JB's

- **A preset recall loses values on the way** (session 4, acceptance
  section 4, 2026-12-21, on 0.6.3): of 4,835 values the Inspector captured
  and sent in about 5 s, 4,205 then 4,248 reached Live; track 1's mute and
  volume were among those lost. During the second recall the Mac counted 724
  more UDP datagrams "dropped due to full socket buffers". The device's UDP
  socket keeps the default receive buffer (786,896 bytes) and is read every
  5 ms; the Inspector does not pace what it sends. No function was called,
  which is what the section proves. Whether this blocks 0.1.0 or is a gap
  named and treated after is Julien Bayle's decision.
- **Max on the large set** (session 3, step 2, 2026-12-21, on 0.6.3): NOT
  PASSED, named a defect by Julien Bayle. Max's ossia client finds the device
  by name, then refuses a tree over 268,435,456 bytes; this one is 268.8 MB.
  It tried 37 times in 8 min 17 s, each time reading the whole tree
  ([checks/max.md](checks/max.md)). Whether it is treated after 0.1.0, as
  the large set's gaps below, is Julien Bayle's decision.
- Session 6, optional: another machine; the macOS firewall prompt, not seen
  on this Mac, where Live was already allowed. The real network change is
  done (above).
- The release date in the CHANGELOG (`[0.1.0] - not released yet`, and the
  `[Unreleased]` entries moved under it), the merge into `main`, the tag,
  and making the repository and the release public.

### Blocking

- **Changes arrive late for about 53 s after two clients that listen to
  everything connect**, and some are replaced by later ones on the way. In Live on 0.6.1, 2026-12-15, base
  set, 31,487 leaves: a write reaches the other client after 420 to 1,095 ms
  at the median, against 57 to 78 ms, and up to 5 of 20 never do (14 of 20 in the first
  4 s). The cause
  is the reading of each value after its `LISTEN` by the bundled client
  (`read_after_listen`, on by default since prism-oscquery 0.6.0): with it
  off, none of this, and it ends when the last reading is answered. A client
  that listens to a few addresses sends as many readings and was not
  measured. 0.6.1 let HTTP through during the readings; it did not make them
  cheap. prism-oscquery 0.6.2, released and bundled 2026-12-17, has its
  client read them in one request. Tried in Live on 2026-12-16, for the clients alone:
  read in 1.6 and 2.7 s against 54.6 s, 61 to 77 ms at the median after the
  first 4 s, no write lost ([checks/offline.md](checks/offline.md), Run so
  far). In session 2 on 0.6.2, 2026-12-18, the phase 1 bench with its
  clients as they are by default proved 8 of 8 criteria, the second client
  receiving 25 changes of 25, 62.9 ms at the median; in section 2 on 0.6.3,
  2026-12-20, the same, 65.9 ms ([checks/before-0.1.0.md](checks/before-0.1.0.md),
  section 2); in session 1's F that evening, 68.1 ms, the second client's
  changes all received (8 of 8 criteria). Left: whether that holds on more runs, and a client that
  listens to a few addresses.
- **The performance figures.** Measured again on 0.6.3 by section 2 on
  2026-12-20, 15 runs of 15 passed ([checks/before-0.1.0.md](checks/before-0.1.0.md),
  section 2, JSON in `bench/out/`), and put in the README, Performance, and
  the 54 MB and 3.5 s above, in place of 0.5.3's of 2026-11-21. One run:
  a write's median way into Live was 8.3 ms, against 1.1 to 2.0 ms before,
  not explained. Whether one series closes this item is Julien Bayle's
  decision.
- **A client listening to every leaf of the 64-track set did not connect**
  in 600 s in session 2 on 0.6.2, 2026-12-18 (11.3 s on 0.5.3). Found
  outside Live: the client's step gave 5 s to wait for, read, decode and
  apply the tree, so every attempt timed out and the connection hung on a
  late reply, which an announcement could throw away. prism-oscquery 0.6.3
  fixes that. In Live on 2026-12-19 its client connected at its first
  attempt every time, in 10.6 to 11.6 s; those of 0.6.2 and 0.5.3 timed out
  and connected late, in 13.3 to 13.6 s. The failure of 2026-12-18 was not
  reproduced, so it is not proven fixed
  ([checks/before-0.1.0.md](checks/before-0.1.0.md), section 2b). In
  section 2 on 0.6.3, 2026-12-20, in the order that failed (the script
  reloaded, then the network changes simulated), the load bench's client
  found the device by name and connected in 11.9 s at its first reading.
  0.6.2 was not run again in that order.
- **The writer's late own values**, seen in the properties bench of phase 2,
  a Phase 4 criterion of [DESIGN.md](DESIGN.md): traced to Live by the data
  of three runs on three cores (2026-11-21 on 0.5.3, 2026-12-18 on 0.6.2,
  2026-12-20 on 0.6.3): the same 17 `view/is_collapsed` of racks each time,
  writes Live takes without an error and applies later than the 2.0 s the
  bench waits; no other property received a late value
  ([checks/before-0.1.0.md](checks/before-0.1.0.md), section 2). Not watched
  in Live directly. The criterion asks for a fix only if the cause is in this
  project; whether this trace closes it is Julien Bayle's decision.

### Gaps named for 0.1.0, treated after

Decided by Julien Bayle, 2026-12-21 ([decisions.md](decisions.md)).

- **A large set: the full tree takes more than 10 s to serve.** A copy of a
  set of 26 tracks and 127 Max for Live devices, 1,353,546 leaves: `/` is
  268,832,046 bytes, served `200` in 12.5 to 13.1 s with no client, 14.0 to
  17.8 s with a client reading too, 17.6 to 18.5 s during playback
  (acceptance section 6). The device's side.
- **The Inspector's 10 s request.** On that set it shows no tree, "no answer
  ... within the timeout", also after Retry, while `curl` gets the tree in
  under 18 s by the same address. The Inspector's side.

### Not proven, and not a criterion

The frames of the specification (`spec/v1.3.0`), replayed against
`LiveServer` with a stand-in for Live, gap 22 of the PRISM audit of
2026-12-11: see [checks/spec-frames.md](checks/spec-frames.md). Two server
frames fail, both because an impulse is published as a Live function; the
choice is Julien Bayle's.


TouchDesigner, never checked on any core, blocks nothing (decided
2026-12-09): the README names it as not tested yet until session 5 of
[checks/before-0.1.0.md](checks/before-0.1.0.md) passes
([checks/touchdesigner.md](checks/touchdesigner.md)).

Listed in the README, Performance: a second listening client receiving every
change of a client's drag, and a client that reads `/tracks` again at every
structure change while the 64 tracks are built. Neither is a criterion of
Phase 4. On 0.4.0, in Live 12.4.6, the second client received every change,
and 2 readings of `/tracks` of 69 were cut. Not measured on 0.5.3 or 0.6.0.
