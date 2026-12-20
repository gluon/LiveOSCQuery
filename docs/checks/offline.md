# Offline sheet: the checks that need no internet and no network change

One sheet for a run alone, offline, maybe on battery, with nobody to ask.
It takes from [install.md](install.md), [../acceptance.md](../acceptance.md)
and [../schema.md](../schema.md) only what runs on this Mac by itself:

- A. the release archive in place of the development link;
- B. the settings;
- C. the common schema beside `/live`;
- D. the track's guid, checks 1 to 3 of D-0101;
- E. Max on the large set.

Left out, because they need another machine, the internet or a network
change: TouchDesigner, the network check ([network.md](network.md)),
acceptance section 8 (another machine) and the part of setting `network`
seen from another machine.

Everything runs on the archive, not on the development link: the link points
to `~/DATA/WORK/_REPOS/LiveOSCQuery`, whose branch has neither `/live` nor
the schema. So do A first, and B to E before F puts the link back.

**Do not change the network during the run.** Choose Wi-Fi off, or on and
joined to nothing, before step 0, and keep it that way. If the Mac joins or
leaves a network during the run, note the time: what follows is a network
change, which this sheet does not check.

**Battery.** Times measured on battery are not compared with the README
figures. Note them, but they replace nothing.

**Discovery offline.** Whether the device is found by name with no network
(mDNS on this Mac alone) has not been tried. Where a step finds the device by
name (`dns-sd`, `bench/phase1.py`, Max), the result is the finding itself:
if nothing is found, note it and go on with the steps that use `localhost`.

## Automated

At the Mac, most of this sheet runs by itself: `tools/offline_auto.py`
installs the archive in place of the link, starts Live 12 on a copy of the
base set, drives the checks through OSCQuery (the settings, the guid on a
GET only, save and reopen, `guid_from_file`, a duplicated track, the schema
beside `/live`, a write in dB), runs the phase 1 bench against the installed
copy (`checks/install.md`, step 5), quits that Live and puts everything back,
under the bench lock, which only `verrou.sh` takes for it (as a measurement:
the queue, the loads and 5 minutes of calm first); it refuses to start
otherwise. JB answers the dialogs, and says in the terminal whether Live
asked to save.

```
.venv/bin/python tools/offline_auto.py --dry-run
bash ~/DATA/WORK/_REPOS/prism-ir/scripts/verrou.sh executer "JB" 50 "LiveOSCQuery 0.1.0: offline_auto" -- .venv/bin/python tools/offline_auto.py --yes
.venv/bin/python tools/offline_auto.py --restore     # after a run that stopped
```

What stays by hand, and why, is at the top of the script. This sheet stays
for a run with no Mac to come back to: on a train, alone.

**Run so far.** Once, 2026-11-25 at 16:47, commit c97372d, prism-oscquery
0.5.3, Live 12.4.16, before `guid_from_file` and the phase 1 bench were
added: 32 checks passed, 4 failed, 6 noted (`bench/out/offline-auto-20261125-164715/result.json`,
not committed, rebuilt from the printed lines).

- Passed: A.1 to A.5 (the archive of 194 files installed, `HOST_INFO`, the
  version line in Log.txt, the packages loaded from the installed folder),
  D.1, D.2, D.3, B.1 to B.5, C.1 to C.3 and C.5 to C.8, E.1 (no traceback).
- Failed: SAVE.1 and SAVE.2, the guid gone after save and reopen; Cmd-S
  wrote nothing, a guid or a rename through the API alone is not a change
  Live counts (`docs/track-identity.md`, decided 2026-11-26). C.4, a write of
  -150 dB: the fader went to its minimum and Live reported -70.0, below the
  -150 the schema then served; the floor is -70 since.
- Since 2026-12-09 (1A), SAVE.1 and SAVE.2 are notes, not failures: they
  record what Live kept (`kept`) and fail nothing. Read that way, the run
  of 2026-11-25 had 1 failure, C.4.
- It stopped at question 4: Live did not quit at the end, and the script
  waited 30 minutes. It now writes `result.json` before quitting Live.
- On prism-oscquery 0.6.0: 2026-12-11 at 19:45, commit ba7766b, Live
  12.4.16, on mains power, Julien Bayle at the Mac: NOT PASSED, 39 checks
  passed, 1 failed, 10 noted (`bench/out/offline-auto-20261211-194509/`,
  not committed). Passed: A.1 to A.5, D.1 to D.3, GF.1, GF.2, GF.SAVE.1,
  GF.SAVE.2, GF.3, B.1 to B.5, C.1 to C.8 (C.4: -70 sets the fader to its
  minimum, `display_value` -70.0), E.1. Noted: Live kept neither the guid
  alone nor the guid with a rename through the API (SAVE.1, SAVE.2: Cmd-S
  wrote nothing, `kept: false`, Live did not ask to save at close, as on
  2026-11-25); a duplicated track holds its original's guid until read
  (Live copies the data); saved with that change, both guids kept and
  `guid_from_file` true on both. Failed: F, the phase 1 bench did not reach
  its summary: 17 s after it started, its `GET /` got no answer within its
  5 s, while its client A was adding a Live listener on every leaf of the
  set (the base set plus a duplicated track, 27,520 properties). On 0.5.1,
  2026-11-19, the same bench on the base set (29,054 leaves) ran to its
  summary. Traced the same day outside Live: the core's writer holds the
  server's replies while it answers the readings after `LISTEN` of 0.6.0,
  fixed in prism-oscquery 0.6.1, bundled 2026-12-14. Live showed one dialog
  at the first set change, "the audio playback will stop", answered yes.
- On prism-oscquery 0.6.1: 2026-12-15, 22:59 to 23:06, commit a126002, Live
  12.4.16, on mains power, Julien Bayle at the Mac: NOT PASSED, 43 checks
  passed, 4 failed, 10 noted (`bench/out/offline-auto-20261215-225917/`,
  not committed). A to E as on 2026-12-11, all passed, SAVE.1 and SAVE.2
  noted the same. F, the phase 1 bench, ran to its summary: `GET /` is
  answered while a client listens to every leaf. 4 of its 8 criteria were
  not proven:
  - three by the bench's own checks, two of them not moved when the object
    model went under `/live` (2026-11-25): it looked for `/tempo` in the
    tree and in Log.txt, and its client without `LISTEN` still sent the
    reading that follows each `LISTEN` since 0.6.0. Fixed in
    `bench/phase1.py`;
  - one real: the second listening client received 12 of 25 changes, and a
    write reached it after 959 ms at the median, against 65 ms on 0.5.3.

  Traced at once, in the same Live on the base set (31,487 leaves,
  `LiveOSCQuery` linked to the branch), one write every 200 ms, two clients
  listening to everything, per 4 s:

  | Clients | Write to the second client, median | Lost | Server tick, median |
  | :- | -: | -: | -: |
  | reading each value after `LISTEN` (the default), while they read | 420 to 1,095 ms after the first 4 s | 0 to 5 of 19 or 20 | 58 to 69 ms |
  | the same, once every reading is answered (about 53 s after connecting) | 58 to 67 ms | 0 | 19 to 20 ms |
  | not reading (`read_after_listen=False`) | 57 to 78 ms | 0 | 19 to 20 ms |

  The phase 1 bench so corrected, its clients not reading: 8 of 8 proven,
  25 changes of 25, 62 ms at the median. With its clients as they are by
  default it has not been run again
  ([../release-notes-0.1.0.md](../release-notes-0.1.0.md), Blocking).
- The clients of prism-oscquery 0.6.2, not yet released then (its branch
  `prism/0.6.2`, `dfcf12a`, whose `src/` and `tests/` are those of the tag
  `v0.6.2`, `655d233`, bundled here 2026-12-17), 2026-12-16, 22:11 to 22:17, commit 21f8f8b, the
  device still on 0.6.1, Live 12.4.16, nobody at the Mac, a copy of the base
  set: past 256 leaves, a client reads what it listens to again in one
  `GET` of their container, not one by one. Same trace as above, one write
  every 200 ms (`bench/out/diag-0.6.2-20261216-2212.log`, not committed):

  | Clients | Every value read again after | Write to the second client, median, first 4 s | Then, while they read | Once read |
  | :- | -: | -: | -: | -: |
  | 0.6.1 | 54.6 s | 1,795 ms | 221 to 821 ms | 69 to 76 ms |
  | 0.6.2, first run | 2.7 s | 100 ms | | 61 to 75 ms |
  | 0.6.2, second run | 1.6 s | 79 ms | | 64 to 77 ms |
  | 0.6.2, not reading | | 82 ms | | 69 to 86 ms |

  No write was lost: each one the second client did not receive was replaced
  by a later one (0.6.1: 12 of 20 in the first 4 s, then 0 to 4 of 19 or 20;
  0.6.2: 2 of 20 in the first 4 s of the first run, then none). The worst
  delay in the first 4 s: 2,026 ms on 0.6.1; 613 and 271 ms on 0.6.2, 250 ms
  without reading. At the end of each run both clients held the values of
  `GET /`, 24,528 of them, but for the 3 or 4 `performance_impact`, which
  move all the time. The tree held 31,434 leaves in the four runs, not the
  31,487 that the same set gave on the other openings: not explained. Not
  measured: a client that listens to a few addresses; a value changed in
  Live between the reading of the tree and the `LISTEN`.
- Session 2 on prism-oscquery 0.6.2, device and clients: 2026-12-18, 00:19
  to 01:30, commit 9940e4e, Live 12.4.16, nobody at the Mac, Max open (asked
  by Julien Bayle), on mains power, a copy of the base set (31,487 leaves),
  `tools/step2_benches.sh`, files `bench/out/*-20261218-*.json` (not
  committed). The phase 1 bench with its clients as they are by default: 8
  of 8 criteria proven; the second client received the 25 changes of 25, in
  order, 62.9 ms at the median from A's send (p95 88.5, at most 128.8); from
  reception to the tempo set in Live 2.0 ms at the median, 38.9 at most; no
  error line from LiveOSCQuery in Log.txt. Every run went to its end, but
  not every one passed: in `phase2-load`, on 64 tracks of 8 devices (368,962
  leaves, `GET /` 54.5 MB in 3.7 s), the client that listens to every leaf
  did not connect in 600 s, nothing was listened to, and the bench said
  "ok" ([before-0.1.0.md](before-0.1.0.md), section 2b). Live did not quit
  at the end (quit cancelled, -128), probably on a save dialog when the
  clean copy was opened; left to Julien Bayle.
- An earlier try the same day, 17:50, stopped at question 1 when the Mac
  went to sleep; its result is not counted.
- On prism-oscquery 0.6.3: 2026-12-20, 20:45 to 21:06, commit 80c78ee, Live
  12.4.16, on mains power, Julien Bayle at the Mac, under the lock of
  `verrou.sh`: PASSED, 47 checks passed, 0 failed, 10 noted
  (`bench/out/offline-auto-20261220-204550/`, not committed). A to E as on
  2026-12-11; C.4: -70 sets the fader to its minimum. F, the phase 1 bench on
  the installed copy, its clients as they are by default: 8 of 8 criteria
  proven, connected 1.5 s after discovery, from A's send to the second
  client 68.1 ms at the median (p95 101.1, at most 117.0, n=176), from
  reception to the tempo set in Live 4.7 ms at the median. Noted as on
  2026-12-11: SAVE.1 and SAVE.2, Cmd-S pressed by Julien Bayle (macOS
  refused the keystroke), wrote nothing, `kept: false`, track 2 read
  "2-707 Core Kit" again; D.3, the same gesture on the same set after a
  duplicate through the API, wrote it, and both guids were kept,
  `guid_from_file` true on both. An earlier try the same day, 18:41 on
  c2adff6, stopped at question 1, unanswered in 30 minutes; not counted.

## 0. Before

### Before leaving, with the network

1. The worktree up to date, nothing changed:
   ```
   git -C ~/DATA/WORK/_REPOS/_WORKTREE/LiveOSCQuery-phase4 fetch -q origin
   git -C ~/DATA/WORK/_REPOS/_WORKTREE/LiveOSCQuery-phase4 status -sb
   ```
   Expected: `## void/phase4...origin/void/phase4` with nothing after it, and
   no file listed. If it says `behind`: `git -C <worktree> pull --ff-only`.
2. On this Mac's disk: a copy of the large set of acceptance section 6 (not
   the original), the OSCQuery Inspector, Max with its `ossia` package. Open
   Max once with the network, so that it does not ask for its authorization
   on the train.

### On the train

One terminal window for the whole run: the variables and the record live in
it. If it closes, run the block of step 1 again; `L` is kept in a file.

1. The variables, the record, and the Mac kept awake while this shell lives:
   ```
   W=~/DATA/WORK/_REPOS/_WORKTREE/LiveOSCQuery-phase4
   V=~/DATA/WORK/_REPOS/LiveOSCQuery/.venv/bin/python
   R=~/Music/Ableton/User\ Library/Remote\ Scripts
   A="$R/LiveOSCQuery"
   S=~/Library/Application\ Support/LiveOSCQuery/settings.json
   cd "$W"; mkdir -p bench/out
   N="bench/out/offline-$(date +%Y%m%d-%H%M).txt"
   note() { printf '%s  %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "$N"; }
   lv() { "$V" tools/live.py --dir "$A" "$@"; }
   caffeinate -di -w $$ &
   ```
   `note <text>` writes a line to the record, with the time. Every "Note"
   below means: `note <what you saw>`.
2. The bench lock, held in a terminal of its own that does nothing else,
   through its script as a measurement (never a `mkdir` by hand, which does
   not see the loads of `verrou.sh` version 2):
   ```
   bash ~/DATA/WORK/_REPOS/prism-ir/scripts/verrou.sh executer "JB" 240 "LiveOSCQuery 0.1.0: offline sheet" -- sleep 16200
   ```
   Go on once it says the lock is taken (after the queue, any load and 5
   minutes of calm). Past 4 hours plus its margin of 30 minutes it gives the
   lock back by itself.
3. The machine:
   ```
   note "commit $(git rev-parse --short HEAD), macOS $(sw_vers -productVersion)"
   note "$(pmset -g batt | tail -1)"
   note "$(pmset -g | grep -i lowpowermode)"
   note "Wi-Fi: $(networksetup -getairportpower en0)"
   ```
   Then note Live's version (Live, About Live).
4. The tests, and the archive:
   ```
   "$V" -m unittest discover tests 2>&1 | tail -3
   "$V" tools/package.py
   ```
   Expected: `OK`, with no `skipped` (the archive test runs only when nothing
   is changed); then `dist/LiveOSCQuery-0.1.0.zip: 194 files, ... bytes, ...` (194 since the README's images are in it)
   and `sha256 ...`. Note the test count, the file count and the sha256.

## A. The archive in place of the link

1. Quit Live.
2. Replace the link with the unpacked archive:
   ```
   L="$(readlink "$A")"; echo "$L" | tee bench/out/link-before.txt
   rm "$A"
   unzip -q dist/LiveOSCQuery-*.zip -d "$R"
   ls "$A"
   ```
   Expected: `$L` is the path of your clone of this repository; `rm`
   removes the link only; `ls` shows `CHANGELOG.md LICENSE README.md
   __init__.py app docs vendor` and nothing else (`docs` holds only the
   README's images, `docs/img`).
3. Start Live on a new set. In Preferences, Link / Tempo / MIDI, the
   Control Surface row shows LiveOSCQuery; if it is empty, choose it again.
4. Its first lines, and where its log starts:
   ```
   lv log 12
   LOG="$(ls -t ~/Library/Preferences/Ableton/Live\ */Log.txt | head -1)"; n=$(wc -l < "$LOG")
   ```
   Expected, among them in this order: `settings: no file at
   ~/Library/Application Support/LiveOSCQuery/settings.json, defaults used`,
   `LiveOSCQuery 0.1.0`, the `diagnosis:` line with every package under
   `Remote Scripts/LiveOSCQuery/vendor`, `serving LiveOSCQuery: HTTP and
   WebSocket on port 7120, OSC over UDP on port 7121`. Note the
   `announcement:` line as it is (offline: see Discovery, above). No
   `Traceback`.
   Whenever a step says "no traceback": `tail -n +$((n + 1)) "$LOG" | grep -c Traceback`, expected `0`.
5. The phase 1 bench against the installed copy:
   ```
   "$V" bench/phase1.py --dir "$A" 2>&1 | tee -a "$N" | tail -25
   ```
   Expected: every criterion passes, as on the development link
   ([../phase1.md](../phase1.md)). Its clients find the device by name: if
   they find nothing offline, note it; that is the discovery result, not a
   failure of the archive. The bench changes the tempo of the new set; do
   not save it.

## B. The settings

Each step writes the file, then restarts the script: in Preferences, set the
LiveOSCQuery row to None, then back to LiveOSCQuery. Then `lv log 8`.

1. Name and ports:
   ```
   mkdir -p "$(dirname "$S")"
   printf '{"name": "LiveOSCQuery-check", "http_port": 7220, "osc_port": 7221}\n' > "$S"
   ```
   Restart, `lv log 8`. Expected: `settings: ~/Library/Application
   Support/LiveOSCQuery/settings.json read: name 'LiveOSCQuery-check',
   http_port 7220, osc_port 7221`; `serving LiveOSCQuery-check: HTTP and
   WebSocket on port 7220, OSC over UDP on port 7221`.
   ```
   curl -s http://localhost:7220/?HOST_INFO; echo
   dns-sd -B _oscjson._tcp
   ```
   Expected: `"NAME": "LiveOSCQuery-check"` and `"OSC_PORT": 7221`.
   `dns-sd` (ctrl-C after 5 s): note what it shows; with a network it would
   be `Add ... LiveOSCQuery-check` and no `LiveOSCQuery`.
2. This machine only, seen from this machine:
   ```
   printf '{"network": "this machine"}\n' > "$S"
   ```
   Restart, `lv log 8`. Expected: `read: network 'this machine'`. Then
   ```
   curl -s -m 3 http://localhost:7120/?HOST_INFO | head -c 120; echo
   lsof -nP -iTCP:7120 -sTCP:LISTEN
   ```
   Expected: the first answers; `lsof` shows the port bound to `127.0.0.1`
   (or `[::1]`), not `*:7120`. Note what `lsof` shows.
3. A file it does not take:
   ```
   printf '{"name": "a.b", "http_port": 80, "colour": 1\n' > "$S"
   ```
   Restart, `lv log 8`. Expected: `is not JSON (...), defaults used`;
   serving on 7120 and 7121 as `LiveOSCQuery`. Then with the brace closed:
   ```
   printf '{"name": "a.b", "http_port": 80, "colour": 1}\n' > "$S"
   ```
   Restart, `lv log 8`. Expected: one line for `colour` (unknown key), one
   for `name`, one for `http_port`, each with its default used. No
   `Traceback`.
4. No guid:
   ```
   printf '{"track_guid": false}\n' > "$S"
   ```
   Restart, `lv log 8`. Expected: `read: track_guid False`. Then
   ```
   curl -s -o /dev/null -w "%{http_code}\n" "http://localhost:7120/tracks/1/guid?VALUE"
   curl -s http://localhost:7120/tracks/1 | "$V" -c 'import json,sys; print(sorted(json.load(sys.stdin)["CONTENTS"]))'
   ```
   Expected: not `200` (note the code); the list holds `name`, `volume` and
   the rest, and no `guid`.
5. Back to the defaults:
   ```
   rm "$S"
   ```
   Restart, `lv log 8`. Expected: `settings: no file at ..., defaults used`,
   serving on 7120 and 7121.

## C. The schema beside `/live`

Set: a new set (do not save the current one). On track 1, drop an audio
effect from the browser (Audio Effects, EQ Eight; on a MIDI track, an
instrument first, then EQ Eight). Open the Inspector and select
`LiveOSCQuery`. Start a trace of writes:
```
lv exec "app.reset_stats(); app.live.trace = True"
```

1. Both trees, read:
   ```
   for a in /transport/tempo /live/tempo /tracks/1/volume /live/tracks/0/mixer_device/volume/display_value /live/tracks/0/mixer_device/volume/value; do printf '%s  ' $a; curl -s "http://localhost:7120$a?VALUE"; echo; done
   ```
   Expected: the two tempos equal; `/tracks/1/volume` and `display_value`
   equal, in dB (0 at a new track's unity); `value` 0.85 at unity. Note the
   five lines.
2. One listener, both addresses: start this, then move track 1's fader in
   Live during the 15 s:
   ```
   "$V" tools/listen.py /tracks/1/volume /live/tracks/0/mixer_device/volume/display_value --seconds 15 | tail -6
   ```
   Expected: lines on both addresses, the same values on each, and the last
   line `received ... on 2 address(es)`.
3. A write in dB: in the Inspector, write -6 on `/tracks/1/volume`. Then:
   ```
   for a in /tracks/1/volume /live/tracks/0/mixer_device/volume/display_value /live/tracks/0/mixer_device/volume/value; do printf '%s  ' $a; curl -s "http://localhost:7120$a?VALUE"; echo; done
   ```
   Expected: Live's fader shows -6.0 dB; the first two read -6. **This is
   the step not known yet**: whether Live takes `display_value` in dB when
   written. If the fader shows anything else, note what, and the three lines.
4. The fader's minimum: drag track 1's fader down to the bottom in Live, then
   run the loop of step 3 again. Expected: `/tracks/1/volume` reads `-70`.
   Note what `display_value` reads (Live 12.4.16 read -70.0 on 2026-11-25). Then
   write -70 on `/tracks/1/volume` from the Inspector after setting the
   fader to 0 dB in Live. Expected: the fader goes to its minimum.
5. A device parameter: pin `/tracks/1/fx/1/params/1` in the Inspector, move
   that knob of EQ Eight in Live, then write 0.5 on it. Expected: the row
   moves from 0 to 1 over the knob's range; at 0.5 the knob is halfway in
   Live's own value (`curl -s "http://localhost:7120/live/tracks/0/devices/0/parameters/1/value?VALUE"`,
   halfway between its `min` and `max`). Note both.
6. On and off: write false on `/tracks/1/fx/1/enabled`, then true. Expected:
   the device's power button in Live turns off, then on.
7. The transport: write true on `/transport/play`, then true on
   `/transport/stop`. Expected: Live plays, then stops; `/live/is_playing`
   follows (pin it). Write false on `/transport/stop`: nothing happens.
8. The writes as Live applied them, and no traceback:
   ```
   tail -n +$((n + 1)) "$LOG" | grep "LiveOSCQuery: write " | tail -8
   tail -n +$((n + 1)) "$LOG" | grep -c Traceback
   lv exec "app.live.trace = False"
   ```
   Expected: the writes of steps 3 to 7; `0`.

Proves in Live: the aliases both ways, the dB of `display_value` read and,
if step 3 passes, written.

## D. The track's guid, checks 1 to 3

Set: File, New Live Set, then File, Save Live Set As, `guid-check`, on the
Desktop. Then File, New Live Set, and File, Open Recent Set, `guid-check`:
the set opened fresh. What it stores, before anything reads a guid:
```
lv exec 'result = [t.get_data("liveoscquery.guid", None) for t in song.tracks]'
lv stats | grep -E '"version"|"guids_written"'
```
Expected: a list of `null`, one per track (a new set has four);
`"guids_written": 0`.

**1. Loading the set and browsing the tree change nothing.**

1. The baseline, nothing read: File, New Live Set, then Open Recent Set,
   `guid-check`; wait 10 s; File, New Live Set. Expected: Live does not ask
   to save. If it asks, choose Don't Save and note it: the rest of check 1
   then proves nothing about LiveOSCQuery.
2. Open Recent Set, `guid-check` again. Then read the whole tree, listen to
   every leaf, then to every guid alone:
   ```
   curl -s -o /dev/null -w "%{http_code} %{size_download}\n" http://localhost:7120/
   "$V" tools/listen.py --all --seconds 5 --quiet
   "$V" tools/listen.py --match '/guid$' --seconds 5
   lv exec 'result = [t.get_data("liveoscquery.guid", None) for t in song.tracks]'
   lv stats | grep '"guids_written"'
   ```
   Expected: `200`; both `listen.py` end with `guids received: 0`; the list
   all `null`; `"guids_written": 0`.
3. Optional: browse the whole tree in the Inspector, open
   `/tracks/1`, without selecting a guid.
4. File, New Live Set. Expected: Live does not ask to save. If it asks:
   Don't Save, and note after which of the steps above.

**2. A guid written is kept once the set is saved with a change Live counts.**

Live 12.4.16, 2026-11-25: a guid alone does not make Live save the set, so
Cmd-S writes nothing and the guid is lost at close (`docs/track-identity.md`).
`A` below is the set's file, in the folder Live made on the Desktop.

1. Open Recent Set, `guid-check`. Listen to track 1's guid in the
   background, then read it by its own address:
   ```
   "$V" tools/listen.py /tracks/1/guid --seconds 15 > bench/out/guid-listen.txt &
   sleep 5; curl -s "http://localhost:7120/tracks/1/guid?VALUE"; echo
   wait; cat bench/out/guid-listen.txt
   lv exec 'result = [t.get_data("liveoscquery.guid", None) for t in song.tracks]'
   curl -s "http://localhost:7120/tracks/1/guid_from_file?VALUE"; echo
   ```
   Expected: `{"VALUE": ["<32 hexadecimal characters>"]}`; the listener
   printed nothing for 5 s, then that same value once (`guids received:
   1`); the list holds it for track 1 and `null` for the others;
   `guid_from_file` `{"VALUE": [false]}`: stored in this session. Note the
   guid as G1.
2. Cmd-S, nothing else changed:
   ```
   A=~/Desktop/"guid-check Project"/guid-check.als; ls -lT "$A"; sleep 3; ls -lT "$A"
   ```
   Run the first `ls` before Cmd-S and the second after. Expected, as on
   2026-11-25: the same time twice, nothing written. Note it.
3. A change by hand: rename track 2 in Live (Cmd-R), then Cmd-S, and the
   `ls -lT "$A"` again. Expected: a new time: the file is written.
4. File, New Live Set (if Live asks, note it, Don't Save). Open Recent Set,
   `guid-check`. Then:
   ```
   lv stats | grep -E '"uptime_s"|"guids_written"'
   for n in 1 2; do curl -s "http://localhost:7120/tracks/$n/guid_from_file?VALUE"; echo; done
   curl -s "http://localhost:7120/tracks/1/guid?VALUE"; echo
   lv stats | grep -E '"uptime_s"|"guids_written"'
   ```
   Expected: `guid_from_file` `true` for track 1, `false` for track 2; G1
   again, read from the set; `guids_written` the same before and after the
   `curl`: nothing written. Note both lines: whether Live starts the script
   again with each set it opens (`uptime_s` of a few seconds, count 0).

**3. A duplicated track is given a new guid.**

1. In the reopened set, select track 1, Cmd-D. The copy is track 2. What
   each track stores, before any read:
   ```
   lv exec 'result = [t.get_data("liveoscquery.guid", None) for t in song.tracks]'
   ```
   Note it: does track 2 hold G1 (Live copies the stored data with the
   track) or `null` (it does not)? This is not known yet.
2. Read both:
   ```
   curl -s "http://localhost:7120/tracks/1/guid?VALUE"; echo
   curl -s "http://localhost:7120/tracks/2/guid?VALUE"; echo
   lv exec 'result = [t.get_data("liveoscquery.guid", None) for t in song.tracks]'
   ```
   Expected: track 1, G1; track 2, a new value, not G1 (note it as G2); the
   list now holds G1 then G2.
3. Cmd-S (the duplicate is a change Live counts), File, New Live Set, Open
   Recent Set, `guid-check`, and the two `curl` of step 2 again, with:
   ```
   for n in 1 2; do curl -s "http://localhost:7120/tracks/$n/guid_from_file?VALUE"; echo; done
   ```
   Expected: G1 and G2, and `guid_from_file` `true` for both.
4. No traceback.

## E. Max on the large set

Acceptance section 7, step 2. Set: the copy of the large set, from this
Mac's disk (File, Open Live Set; do not save the current one). If a plugin
asks for a licence online, note which, and go on.

1. Wait for Live to load it, then:
   ```
   lv log 4
   lv stats > bench/out/large-before.json
   ```
   Expected: a `tree:` line with the set's counts. Note them.
2. The full tree, three times:
   ```
   for i in 1 2 3; do curl -s -o /dev/null -w "%{http_code} %{size_download} %{time_total}\n" http://localhost:7120/; done | tee -a "$N"
   ```
   Expected: `200` each time, each under 10 s. On battery: noted, not
   compared with the README.
3. Max, automated: first the check, which opens nothing, then the run:
   ```
   "$V" tools/step4_max_auto.py --dir "$A" --dry-run
   "$V" tools/step4_max_auto.py --dir "$A" 2>&1 | tee -a "$N"
   ```
   It opens a new Max with `tools/step4/step4.maxpat`, which finds
   `LiveOSCQuery` by name, listens to `/live/tempo` and writes 101 then 133;
   the script then sets the tempo to 144 from Live's side and puts it back.
   Expected: `PASSED`, and the two paths it prints. If Max shows a window
   that asks something (authorization, an update, a crash report), note
   what it says; the script answers nothing. If it is not found by name
   offline, the verdict is `NOT PASSED` on `connected`: note it, it is the
   discovery result.
4. What the patch saw, and how long Max took to load the tree:
   ```
   cat "$(ls -td bench/out/step4-auto-* | head -1)/received.txt" | tail -12
   ```
   Note the time between `loaded` and `connect 1`.
5. A structure change while Max is connected: in Live, select the last
   track, Cmd-Shift-T (a new MIDI track), wait 10 s, delete it. Then:
   ```
   lv stats > bench/out/large-after.json
   "$V" -c 'import json; a, b = (json.load(open(f"bench/out/large-{x}.json")) for x in ("before", "after")); print({k: (a["server"].get(k), b["server"].get(k)) for k in ("reads", "read_timeouts")}); print(b["reads"][-5:])'
   tail -n +$((n + 1)) "$LOG" | grep -c "no value from Live in time"
   ```
   Note the counts and the last readings (addresses, ms). On the 0.4.0 core
   this client read `/tracks` again at every structure change, and a full
   reading of the large set was cut: note whether a reading of many
   addresses follows each change, and whether any timed out.
6. Quit the Max the script opened (Max, Quit, Don't Save). Do not touch any
   other Max. No traceback.

## F. Back as it was

1. Quit Live (do not save the large set).
2. ```
   rm -f "$S"
   rm -r "$A"
   ln -s "$(cat bench/out/link-before.txt)" "$A"
   ls -la "$R" | grep LiveOSCQuery
   ```
   Expected: `LiveOSCQuery -> ` followed by the path of your clone, as in
   `bench/out/link-before.txt`.
3. Start Live; `"$V" tools/live.py log 4` shows `serving LiveOSCQuery`.
4. The lock back (Ctrl-C in its terminal), the record kept:
   ```
   echo "$N"
   ```
   The record, `bench/out/link-before.txt`, `guid-listen.txt`,
   `large-*.json` and `step4-auto-*` stay in the worktree's `bench/out`,
   which git ignores.

## Record

Copy into the record with `note`, or fill in here afterwards.

| Step | Result | Seen, if different |
| :- | :- | :- |
| 0. commit, macOS, Live, battery, Wi-Fi | | |
| 0.4 tests, archive files, sha256 | | |
| A. archive installed, first lines | | |
| A.5 phase 1 bench (found by name offline?) | | |
| B.1 name and ports | | |
| B.2 this machine (`lsof`) | | |
| B.3 a file it does not take | | |
| B.4 `track_guid` false | | |
| C.1-2 both trees, one listener | | |
| C.3 -6 dB written (the unknown) | | |
| C.4 the minimum | | |
| C.5-7 parameter, enabled, transport | | |
| D.1 loading and browsing change nothing | | |
| D.2 guid kept across a save | | |
| D.3 duplicated track (copied data?) | | |
| E.2 full tree times | | |
| E.3 Max run (found by name offline?) | | |
| E.5 structure change with Max | | |
| F. back as it was | | |

Afterwards, the results go to [../acceptance.md](../acceptance.md) (sections
7, 7b and 11), [install.md](install.md) and [../schema.md](../schema.md), Not
proven yet.
