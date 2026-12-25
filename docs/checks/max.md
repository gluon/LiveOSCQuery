# Max check, point 4 step 4

`tools/step4_max_client.sh` watches the device while Julien Bayle drives
Max, and records what the device saw: a client connecting, what it listened
to, what it wrote, and whether Live applied it. The Max and `ossia` package
versions of a run are in its JSON in `bench/out` (docs/decisions.md,
2026-11-17), not here.

## 2026-11-22: Live 12.4.16, prism-oscquery 0.5.3

Set: `phase3-base-set.als`, open since 2026-11-21 15:56. Max on the same Mac.
The Mac's address is written `192.0.2.47`, an address for documentation.
Watch: 12:34:47 to 12:49:47, run `step4-max-20261122-123447`.

The patch: `ossia.client` with `connect LiveOSCQuery`, `ossia.remote /tempo`.

| What | Seen by the device | Seen in Max (Julien Bayle) |
| :- | :- | :- |
| Connect | no new connection during the watch: the one connection from Max, `192.0.2.47:60223`, was opened at 12:01:08 (below) | |
| Listen | `listener added /tempo (Song.tempo)` at 12:44:39; removed and added again at 12:44:53 | the patch showed Live's tempo |
| Write | 110 writes applied, all from `192.0.2.47:60223`, in two drags: 86 from 12:45:00.17 to 12:45:05.37 (20, 28 times, then 59 up to 262), 24 from 12:47:39.38 to 12:47:40.01 (266 up to 320, down to 231) | changed twice from the patch |
| Live to Max | not logged: the device does not log the values it sends. Live's tempo at 12:50 was 188, a value no write of the patch set | changed in Live, the patch followed |
| Failures | none: no `failed` or `Traceback` line in Log.txt | |

The script's verdict: NOT PASSED, `connected=0 listened=1 wrote=1
failures=0`. It counts a connection only when the log shows one during the
watch. Its `writes_applied_in_live` says 86: it counts lines of Log.txt, and
Live wrote 25 identical writes as one `Last message repeated 25 time(s)`
line; the 110 above count them.

What the run proves and does not:

- Proven: a Max `ossia.remote` listened to `/tempo` and its writes were
  applied in Live, with no failure.
- Not proven by this run: that the patch found the device by name. Its
  `ossia.client` opened no connection of its own. The connection it used is
  the one a Max patch opened for another check at 12:01:08, from the same Max
  process (`max_client_82974` in `?PEERS`). That patch's `ossia` package
  connected by itself, no address typed (Julien Bayle): the device found over mDNS, not
  by the name the step asks for. That the two objects share one connection is what the
  device saw, not something checked in Max.
- Not proven by the device: the Live to Max direction. It rests on what Julien
  Bayle saw; the device shows only that Live's tempo changed after the last write
  without a write of the patch.

### A second device with the same name

For about two minutes before the listen, the patch also held an
`ossia.device` named `LiveOSCQuery` by mistake: a local device, announced
under the same name. It did not reach the device's side: Log.txt has no
announcement line after 11:00:41, the listen and the writes came over the
connection opened at 12:01:08, to port 7120, before that device existed, and
at 12:46:42 the one `LiveOSCQuery` announced resolved to port 7120. What a
client looking the name up during those two minutes would have found was not
checked.

### Load

Load average 2.2 to 6.6 (1 min) during the watch. Another job's libossia
build had stopped before the watch.

### Still to check

- A Max client in a fresh Max finding the device by name and connecting
  during a watch: done by the automated run below, 2026-11-22 16:09.
- Section 7, step 2 of [../acceptance.md](../acceptance.md): the large set.
- On a new, small set, as section 7, step 1 asks: this run used the base set.

## Automated: `tools/step4_max_auto.py`

Nobody in Max. The script copies `tools/step4/step4.maxpat` and its recorder
`step4_record.js` into `bench/out/step4-auto-<stamp>/` and opens that patch in
a new Max (`open -n`), beside any Max already running; it quits nothing. The
patch holds an `ossia.client`, sent `connect LiveOSCQuery` at load, and an
`ossia.remote /tempo`, and no other `ossia` object. Two seconds after the
client says `connect 1`, it asks the remote for its value, writes 101, then
133. Every value the remote gives out goes to `received.txt` beside the patch,
with the time.

The script passes when, during the run:

1. a client connects and `?PEERS` shows it under the new Max's name,
   `max_client_<pid>` (else as the only client not there at the start);
2. that client listens to `/tempo`;
3. Live applies 101 then 133 from that client's address;
4. after the script sets the tempo to 144 from Live's side (a command on
   Live's thread, not a client), `received.txt` holds 144 within 10 s. The
   patch never sends 144.

It then sets the tempo back to the value it found, turns tracing off and
leaves the new Max open. `--dry-run` checks the device, the patch and Max,
opens nothing and changes nothing.

### 2026-11-22: passed, on the third run

Live 12.4.16, prism-oscquery 0.5.3, `phase3-base-set.als`. Each run opened a
new Max beside those running, with no dialog: the new Max showed only the
`step4` window. Load average about 2.3 to 4.0 (1 min).

| Run | New Max | Connected | Listened | Wrote | Followed | Verdict |
| :- | :- | :- | :- | :- | :- | :- |
| 16:02:59 | pid 48172 | yes, 16:03:04 | yes | no | not tried | NOT PASSED: the patch's fault |
| 16:06:10 | pid 51025 | yes, 16:06:14 | yes, judged no | 101, 133 | not tried | NOT PASSED: the script's fault |
| 16:09:43 | pid 51452 | yes | yes | 101, 133 | 144 | PASSED in 11.5 s |

- 16:02:59: the patch's `onebang` had no argument, which blocks the first
  bang, so the writes never started. Now `onebang 1`, and a test.
- 16:06:10: the patch did everything (connected, received 188, wrote 101 then
  133). The script also required `listener added /tempo` in Log.txt, which
  Live's side writes only for the first client to listen; the 16:02:59 Max
  was listening already. Now `?PEERS` decides, and Log.txt is reported.
  Live's tempo was left at 133.
- 16:09:43, the patch's record, `received.txt`, in order: `loaded`; `connect 0
  LiveOSCQuery` (not found yet), `connect 1 LiveOSCQuery` 0.6 s later; the
  value 133, Live's tempo; `sent 101`, `sent 133`; then 144, set by the
  script from Live's side, which the patch never sends; then 133, the script
  setting the tempo back. Its client, `max_client_51452`, connected during the
  run, listened to `/tempo`, and Live applied 101 and 133 from its address.
  No failure in Log.txt.

Proven by the third run: a Max `ossia.client` sent `connect LiveOSCQuery`, in
a Max opened for it, finds the device by name and connects; an
`ossia.remote /tempo` listens, its writes are applied in Live, and a change
made in Live reaches it. What the hand run of 12:34 left unproven is proven.
Still not checked: section 7, step 2, the large set, and a new small set as
section 7, step 1 asks; all three runs used the base set.

After the runs Live's tempo was set back to 188, its value before them. The
three Max opened by the runs are left open (pids 48172, 51025, 51452), each
with its client connected and listening to `/tempo`; the Max that was running
before them, pid 36330, was not touched.

### 2026-12-21: passed on a new small set, on 0.6.3; the large set not run

Live 12.4.16, prism-oscquery 0.6.3, commit `d1849a4` of `void/release-0.1.0`,
Max 9.2.1 with the package ossia-prism 2.1.0+prism.23. Nobody at the Mac
(Julien Bayle away, on request), under the bench lock as a measurement.
The set: a copy of Julien Bayle's default template, as File > New gives it
(3 tracks; 26,254 leaves served, `/live` included).

- `--dry-run`: exit 0, nothing opened, nothing changed.
- The run, 03:28:48: PASSED in 25.6 s, exit 0. A new Max, no other Max
  running. Its client was found by name and connected as `max_client_<pid>`:
  the patch's record has `connect 0` (not found yet) 0.6 s after the patch
  loaded and `connect 1` 2.2 s after it. It listened to `/live/tempo`; Live
  applied 101 and 133 from its address, one write each; the patch received
  144, set from Live's side, then 120, the tempo set back. No failure in
  Log.txt. The script's Max was quit afterwards.
- Proven on 0.6.3: acceptance section 7, step 1, on a new small set, which
  the runs of 2026-11-22 (base set) left open.
- Not run: step 2, the large set. The script asked Live to quit "saving no"
  at 03:31:15 to open a copy of a large set; the request timed out after 60 s
  (AppleEvent -1712) and Live stayed open, its log silent after
  `AddOns: process stopped` at 03:33:22. It quit at 09:00:03, not by the
  script. Whether Live showed a dialog was not seen. Its dialogs are
  answered by Julien Bayle only, so the large set waits for Julien Bayle.

### 2026-12-21: NOT PASSED on a copy of a large set, on 0.6.3

Live 12.4.16, prism-oscquery 0.6.3, the same Max and package. Julien Bayle at
the Mac, under the bench lock as a measurement. The set: a copy of one of his
sets, 26 tracks, 127 Max for Live devices; the tree is 98,335 containers,
1,052,315 properties and 300,484 functions, built in 7.5 s; 1,353,546 leaves
served, 268,832,046 bytes for `/`.

- `tools/step4_max_auto.py`, 11:15: NOT PASSED, exit 1. The client found the
  device by name, then never built the tree. Max's console, many times: "the
  body is larger than 268435456 bytes", then "the tree ... is larger than
  268435456 bytes: not built", and once "Host not found (authoritative)".
- What the device saw, 11:15:20 to 11:23:37: 37 connections, 32 full reads of
  `/`, each answered `200`, none with `If-None-Match`, and 37 lines "lost
  without a closing frame (1006)". No traceback. Live at 88 to 146 % of a
  core and 14.8 to 16 GB while the client tried.
- A second run at 11:30 gave the same; its Max was found reading `/` about
  every 13 s 55 minutes later, and quit by Julien Bayle.
- Not checked, then: whether this client reads the tree again at every
  structure change (step 2's question), since it never held one.
- Named a defect for 0.1.0 by Julien Bayle: the time and the size this
  client needs on a tree of 1.35 million leaves. The limit of 268,435,456
  bytes is the client's; the size is the device's.
- Corrected 2026-12-25: the limit is that of the build tried,
  ossia-prism 2.1.0+prism.23. The `ossia` sources upstream (libossia
  `master`, `ba10073`) have no such limit. The `ossia` package of Max's
  Package Manager was not tried on this set.

