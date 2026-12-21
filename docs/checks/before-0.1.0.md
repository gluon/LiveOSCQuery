# Before 0.1.0: the checks in Live, in order

Written 2026-12-06 for Julien Bayle at the Mac, on the branch
`void/release-0.1.0`, core prism-oscquery 0.6.3 since 2026-12-19 (0.6.2 from
2026-12-17). Session 1
ran on 0.6.1 in Live, 2026-12-15: all passed but its phase 1 bench
([offline.md](offline.md), Run so far), whose late changes 0.6.2 is for
([../release-notes-0.1.0.md](../release-notes-0.1.0.md), Blocking). Session
2 ran on 0.6.2, 2026-12-18. Six sessions, each standing alone; do them in this order,
since a later one counts on the earlier ones passing. Note each result in
[../acceptance.md](../acceptance.md), Record, with the commit.

Every session: Live 12.4.16, on mains power, Max and TouchDesigner quit unless
the session uses them. The bench lock is taken only through its script,
`verrou.sh executer`, as a measurement (its default class): it waits for the
queue, for any load (a build, unit tests) and for 5 minutes of calm, then
runs the command and gives the lock back when it ends, Ctrl-C included.
Never `mkdir` the lock by hand: such a lock does not see the loads of
`verrou.sh` version 2. Live's dialogs are yours to answer.

## 0. Once, before the first session

1. Variables, in every terminal used below:
   ```
   W=~/DATA/WORK/_REPOS/_WORKTREE/LiveOSCQuery-core-0.6
   PY=~/DATA/WORK/_REPOS/LiveOSCQuery/.venv/bin/python
   R=~/Music/Ableton/User\ Library/Remote\ Scripts
   V=~/DATA/WORK/_REPOS/prism-ir/scripts/verrou.sh
   cd "$W" && git branch --show-current && git status --short && bash "$V" etat
   ```
   Expected: on `void/release-0.1.0`, nothing changed; "Verrou libre.",
   "Aucune charge en cours.", "File vide." (or the queue you will wait for).
2. Quit Live. Point Live at the release branch (the link points at your clone,
   on `void/oscquery-050`, core 0.5.3):
   ```
   ls -l "$R/LiveOSCQuery"
   ln -sfn "$W" "$R/LiveOSCQuery"
   ```
   It goes back in section 7.
3. Check disk space: `df -h /`. Expected: 5 GB or more free.

## 1. The automated offline run, about 10 minutes plus your answers

Install from the archive, the settings, the guid and `guid_from_file`, the
schema, the phase 1 bench on the installed copy
([offline.md](offline.md), Automated). It runs under the lock that
`verrou.sh` holds for it, and refuses to start otherwise; it puts Remote
Scripts and the settings back.

1. `$PY tools/offline_auto.py --dry-run`. Expected: `dry run: READY`.
2. In `$W`:
   ```
   bash "$V" executer "JB" 50 "LiveOSCQuery 0.1.0: offline_auto" -- $PY tools/offline_auto.py --yes
   ```
   `verrou.sh` says when it waits and when the run starts. It asks its questions
   through files: when `bench/out/offline-auto-question.json` asks, write
   `y`, `n` or `done` into `bench/out/offline-auto-answer-<n>.txt`.
3. Answer Live's dialogs: Don't Save when Live quits (the set is a copy);
   allow the terminal to control System Events if macOS asks.
4. Expected: `PASSED`. SAVE.1 and SAVE.2 are notes since 2026-12-09 (1A):
   they measure what Live keeps and fail nothing. On 2026-11-25 Live kept
   neither the guid alone nor a rename through the API (`kept: false`); if
   a note now reads `kept: true`, Live behaves differently: note it.
   `bench/out/offline-auto-<stamp>/result.json` holds every line. Look first
   at GF.1 to GF.3 (`guid_from_file`, true after a save with a duplicated
   track), C.4 (a write at -70 dB), and F, one line per criterion of the
   phase 1 bench (see section 2, step 4, on "no freeze and no exception").
5. If it stopped: quit Live, then `$PY tools/offline_auto.py --restore`
   (no lock needed: it only puts files back).

## 2. The phase 1 to 3 benches, about 50 minutes (47 on 2026-11-21)

The figures of 0.5.3 measured again on 0.6.3, and the late own values of the
properties bench. Do not touch Live while it runs. Nobody needs to be at the
Mac once the set is open.

1. Open the base set
   (`~/Music/Ableton/LiveOSCQuery-benches/phase3-base-set Project`), with
   LiveOSCQuery selected as the Control Surface.
2. `PY=$PY tools/step2_benches.sh --dry-run` (no lock: it runs nothing).
3. The run, under the lock for 3 hours:
   ```
   bash "$V" executer "JB" 180 "LiveOSCQuery 0.1.0: step2 benches on 0.6.3" -- env PY=$PY tools/step2_benches.sh
   ```
   Run by anyone other than you, their name replaces "JB". Expected:
   each run timed, the JSON of each in `bench/out/`, no `STOPPED`; the lock
   given back when it ends.
4. Note for the phase 1 bench: since 0.6.0, Log.txt writes a `WARNING`
   when a WebSocket is lost without a closing frame (1006). The bench's own
   second client causes one when it changes interface, and the criterion "no
   freeze and no exception" counts every `WARNING`: on the fake Live it failed
   for that reason alone on 2026-12-03, and passed on 2026-12-06. Since
   2026-12-21 (Julien Bayle, option A) the criterion leaves out a 1006 of the
   bench's own clients and lists it; every other line still counts.
5. Expected for 0.1.0: the README's Performance figures replaced by these,
   and in the properties bench, the writer's late own values counted.

Two more runs of the phase 1 bench alone, 2026-12-21, commit `dc0ccc5`,
on a copy of the base set, nobody else connected, under the lock: 8 of 8
criteria each, the second client 25 changes of 25, A to B 71.8 and 60.3 ms at
the median (111.2 and 80.9 at the 95th percentile), no 1006 left out.

What the run of 2026-12-20 found: `fbd9c77`, prism-oscquery 0.6.3, Live
12.4.16 opened by the run on a copy of the base set (31,487 leaves), nobody
at the Mac, on mains power, under the lock from 09:51 to 10:43. The JSON of
each run is in `bench/out/`, stamped `20261220`.

- **Every run passed, 15 of 15, in 47 minutes**, as on 2026-11-21. The base
  set unchanged. Live was asked to quit and stopped on "save the changes to
  the copy?", which Julien Bayle answered.
- **Phase 1: 8 of 8 criteria proven**, "no freeze and no exception" among
  them (no error line). The second client received 25 changes of 25, in
  order; A to B 65.9 ms at the median, 97.7 at the 95th percentile, 127.8 at
  most (174 values). On 0.6.2, 2026-12-18: 62.9, 88.5 and 128.8.
- **WARNING lines in Log.txt: no 1006.** Six others, none in the phase 1
  bench: one WebSocket closed by the device with 1011 ("answered nothing for
  15 s", 10:22:43, during `phase3-connections`), one closed with 1001 (10:25:09,
  the reload of `phase3-listeners`), and four "no value from Live in time
  for 910 to 19,110 addresses, answered with the last known" (10:30 to
  10:31, `phase3-build --reader`, the client that reads again while the 64
  tracks are built).
- **The load set: the client connected, in the order that failed on
  2026-12-18.** 368,962 leaves, `GET /` 54.5 MB in 3.47 s. After the reload of
  `phase3-listeners` and the simulated network changes of `phase3-network`,
  the load bench's client found the device by name, read the tree in 3.46 s,
  applied it in 5.15 s and connected in 11.9 s at its first reading;
  everything listened in 30.1 s (128,875 Live listeners, 140,617 polled
  properties).
- **The writer's late own values: 17, the same 17 on three runs and three
  cores**, 2026-11-21 (0.5.3), 2026-12-18 (0.6.2) and today (0.6.3): the
  `view/is_collapsed` of the instrument rack of track 0 and of the first
  device of each of the 16 chains of the drum rack of track 1, all racks.
  For each, Live took the write without an error (no `failed` line in
  Log.txt), still read the old value at 2.0 s, so the bench counted it
  unchanged, and the writer received its own written value after the
  restore, more than 2 s after writing it. The server sends a client a value
  only when Live reports one, by a listener or by polling, or when it answers
  the write with the value Live read right after it (`applied_write()`,
  which had the old value, sent to the writer since it differed). So Live
  applied these 17 writes later than 2 s. The 43 other `is_collapsed`
  behaved as every other property. Of the other properties, none received
  a late value; 470 received nothing after the restore, all accounted for:
  462 that Live refused at the first value and took at another (`retry()`,
  which records what it heard apart), and the 8 scenes' `tempo`, for which
  Live calls no listener. Not seen directly: when Live changed these 17; a
  check in Live would be to write `is_collapsed` of track 0's rack and read
  it on Live's thread every 100 ms for 5 s.

## 2b. The load set again, about 40 minutes, nobody at the Mac needed

Session 2 ran on 0.6.2 on 2026-12-18, 00:19 to 01:30, unattended, Max open
([offline.md](offline.md), Run so far). Every run went to its end, but in
`phase2-load` the client that listens to every leaf did not connect in 600 s
(11.3 s on 0.5.3): no WebSocket of it in Log.txt, nothing listened. The cause
is not found. It was the only client found by name after `phase3-listeners`
reloaded the script and `phase3-network --simulate` announced the device again
three times; every later run reached the device by its address and port, not by name.
`bench/phase2.py load` now records, when its client does not connect, the
client's state, where discovery placed the device and the core's last 200
lines, and exits 2, so step 2 stops there instead of saying "ok".

What the night of 2026-12-18 found, without the load set in Live (the Live
of session 2 was still open and is never quit by a bench; nothing was rerun
in Live with 64 tracks):

- Found, in both cores, outside Live. On a synthetic device of 368,962
  leaves (the core's `benches/large_tree.py`, 86.6 MB, clevo-linux), the
  client's step `fetching` gets 5 s in all: the wait for `GET /`, its reading,
  its decoding in a worker thread and its application. `Session.progress()`
  was not called during the first reading, and the decoding alone took about
  6 s. Every attempt timed out. The client connected only once an earlier
  attempt's tree was applied while the session was `waiting`, with the same
  attempt number, the application (13.4 s) holding the loop and so the
  retry: by port, 0.6.2 in 41.2 s at attempt 4, 0.5.3 in 28.9 s at attempt 3;
  the core's `connect` scenario, 50.0 s in 5 attempts against 39.6 s in 3.
  With 300 s per step, both connect at once (25.8 and 25.0 s).
- Found against the open Live (26,185 parameters): by name, 0.6.2 and 0.5.3
  both connect, in 1.34 and 1.38 s, so the device was found by mDNS after a
  day of network changes. Live announces itself once per interface (three
  there), each announcement with one address; each one that reaches the
  client during an attempt to another address starts a new attempt
  (`Session.announced()`, the same in both cores), and the device is never
  reached at 127.0.0.1. A new attempt makes the reply of the one under way
  "an earlier attempt", dropped.
- Not established: why 0.5.3 connected in 11.3 s on the load set and 0.6.2
  not in 600 s. The likely reading is the above, near the 5 s edge on the
  Mac (`GET /` alone took 3.7 s): the late reply that saves the connection is
  dropped as soon as an announcement starts a new attempt. `found_by_mdns:
  false` of `phase3-network` on 0.6.2 is not a lead any more: the server's
  lines of that bench are the same on 0.5.3 (2026-11-21), one announcement
  per simulated change in both.
- Proposed for the core, not done (a fix of prism-oscquery, for its own
  repository): the step's timeout counts only the device's silence. Call
  `progress()` when the reply's headers come and when its reading ends,
  and hold the deadline while the client decodes and applies the document,
  which is local work. Then `Session.announced()` should not restart an
  attempt whose reading is under way, whatever the address. The test: a
  device whose `GET /` answers after 4 s and whose document takes 6 s to
  decode connects at the first attempt with the default 5 s.

What the run of 2026-12-19 in Live found, nobody at the Mac, Max open, on
mains power, under the lock from 10:51 to 11:07. Live 12.4.16 on a copy of
the base set, first with prism-oscquery 0.6.3 (not released: the local
branch `prism/0.6.3`, `72e834e`, of its own repository, which has the fix
above; this repository's local branch `void/trial-core-0.6.3`, 185 tests
passed), then on 0.5.3 (`ba055d6`). Each run: `bench/phase2.py load`, then
clients by port and by name, then a reload of the script and
`phase3-network --simulate`, each followed by a client by name.

- Everything connected, on both. The load set: 367,421 leaves (54.2 MB) on
  0.6.3, 344,735 (48.2 MB) on 0.5.3. The load bench's client connected in
  10.9 s on 0.6.3 and 11.2 s on 0.5.3, each with its own core.
- The client of 0.6.3 connected at its first attempt every time, 10.6 to
  11.6 s: by port, by name, after the reload, after the network
  simulation, and against the 0.5.3 device.
- The clients of 0.6.2 and 0.5.3 timed out at 5 s ("nothing from the
  device for 5 s"), then connected thanks to the late reply, at attempt 2
  or 3: on the 0.6.3 device, 0.6.2 in 13.3 and 13.4 s and 0.5.3 in 13.5
  and 13.6 s; on the 0.5.3 device, 0.5.3 in 10.3 to 11.9 s. Once only, on
  the smaller 0.5.3 tree by port, 0.5.3 connected at its first attempt, in
  9.3 s.
- Not reproduced: the client of 0.6.2 that did not connect in 600 s on
  2026-12-18. Here it connected, late. So this run shows that 0.6.3 removes
  the timeout and the retries in Live, not that it fixes that failure.
  0.6.2 was not run as the load bench's own client.
- The first try, at 02:27, stopped before the device started: Live showed
  "the audio section is off" because no audio output was set. Julien Bayle
  set the Mac's built-in output, and this run followed.

Two runs, under the lock, Live freshly opened on a copy of the base set:

1. `.venv/bin/python bench/phase2.py load` alone, about 25 minutes: does the
   client connect when nothing came before it?
2. Then `FROM=phase3-network tools/step2_benches.sh`, about 40 minutes: the
   same order as on 2026-12-18. If the first connects and this one does not,
   the network simulation or the reload before it is where to look.

## One pass at the Mac: Max, the Inspector, the network, about 75 minutes

Sections 3, 4 and 6.1 below, in that order, in one sitting, under one hold
of the lock, 90 minutes. Live 12.4.16 on mains power, the link on this
branch (section 0), TouchDesigner quit. Hold the lock in a terminal of its
own, which does nothing else:
```
bash "$V" executer "JB" 90 "LiveOSCQuery 0.1.0: JB's pass, sections 3, 4, 6.1" -- sleep 7200
```
Start when it says the lock is taken (after the queue and 5 minutes of
calm). At the end, Ctrl-C in that terminal gives it back. Past 90 minutes
plus its margin of 30, `verrou.sh` stops the `sleep` and gives it back by
itself. Within the pass, sections 3 and 4 do not take it again.

| Step | What | Minutes |
| :- | :- | -: |
| 1 | The lock, the link, Live on a new small set | 5 |
| 2 | Section 3, Max: the automated check, then a large set of yours | 20 |
| 3 | Section 4, the Inspector, by hand | 30 |
| 4 | Section 6.1, a real network change ([network.md](network.md)) | 15 |
| 5 | Section 7, back as it was | 5 |

The minutes are those of the sections, not measured as one pass. Section 2b
needs nobody and goes before or after, never during.

## 3. Max, about 20 minutes

1. Alone (not in the pass above), hold the lock as the pass does, 60
   minutes: `bash "$V" executer "JB" 60 "LiveOSCQuery 0.1.0: Max" -- sleep 5400`,
   in a terminal of its own.
2. On a new, small set: `$PY tools/step4_max_auto.py --dry-run`, then
   `$PY tools/step4_max_auto.py`. Expected: exit 0, the four steps passed
   ([max.md](max.md), Automated). Quit that Max yourself.
3. Open a large set of yours (a copy), wait for Live to load it, then run
   step 2 again. Expected: the four steps passed; note how long the client
   took to connect, and whether Log.txt shows the tree read again at every
   structure change (acceptance section 7, step 2).
4. Alone: Ctrl-C in the lock's terminal.

2026-12-21, on 0.6.3, nobody at the Mac: step 2 passed; step 3 not run, Live
not having quit before it. The same day, Julien Bayle at the Mac: step 3 NOT
PASSED, the client refusing a tree over 268,435,456 bytes ([max.md](max.md)).

## 4. The Inspector, about 30 minutes

[../acceptance.md](../acceptance.md), sections 0, 2, 3, 4, 5, 6, 7b and 9,
in that order, by hand, with the OSCQuery Inspector. Section 7b now expects
`guid_from_file` and a counted change before the save (step 6). Alone (not
in the pass above), hold the lock as section 3 does, 60 minutes, and Ctrl-C
in its terminal at the end.

2026-12-21, on 0.6.3, Julien Bayle at the Mac: sections 0, 2, 3, 5, 7b and 9
passed, section 3 with a note on the Inspector; section 4 NOT PASSED (values
lost on the way, no function called); section 6 NOT PASSED, a gap named for
0.1.0 and treated after ([../acceptance.md](../acceptance.md), Record).

## 5. TouchDesigner, about 30 minutes

[touchdesigner.md](touchdesigner.md), parts 1 to 4, and acceptance section 1.
Never run before, on any core. It blocks nothing (2026-12-09): the README
names TouchDesigner as not tested yet until this session passes; then that
mention goes.

## 6. The network, when it can be done

1. A real network change: [network.md](network.md) (acceptance section 10).
   Passed on 0.6.3, 2026-12-21, Wi-Fi off and on ([../phase3.md](../phase3.md),
   Network change).
2. Another machine on the same network (optional, acceptance section 8): the
   device found by name, the tempo changed from there.
3. The macOS firewall prompt: on this Mac Live is already allowed, so it is
   seen only on a machine where it is not. Optional; the README says what it
   looks like.

## 7. Back as it was

1. Quit Live. Point the link back at your clone:
   ```
   ln -sfn ~/DATA/WORK/_REPOS/LiveOSCQuery "$R/LiveOSCQuery"
   ```
2. `bash "$V" etat`: no lock or queue entry of yours left.
3. Write down what passed and what did not; the
   results go into [../release-notes-0.1.0.md](../release-notes-0.1.0.md),
   Not ready yet.
