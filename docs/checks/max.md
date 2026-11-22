# Max check, point 4 step 4

`tools/step4_max_client.sh` watches the device while Julien Bayle drives
Max, and records what the device saw: a client connecting, what it listened
to, what it wrote, and whether Live applied it. The Max and `ossia` package
versions of a run are in its JSON in `bench/out` (docs/decisions.md,
2026-11-17), not here.

## 2026-11-22: Live 12.4.16, prism-oscquery 0.5.3

Set: `phase3-base-set.als`, open since 2026-11-21 15:56. Max on the same Mac.
Watch: 12:34:47 to 12:49:47, run `step4-max-20261122-123447`.

The patch: `ossia.client` with `connect LiveOSCQuery`, `ossia.remote /tempo`.

| What | Seen by the device | Seen in Max (JB) |
| :- | :- | :- |
| Connect | no new connection during the watch: the one connection from Max, `192.168.1.47:60223`, was opened at 12:01:08 (below) | |
| Listen | `listener added /tempo (Song.tempo)` at 12:44:39; removed and added again at 12:44:53 | the patch showed Live's tempo |
| Write | 110 writes applied, all from `192.168.1.47:60223`, in two drags: 86 from 12:45:00.17 to 12:45:05.37 (20, 28 times, then 59 up to 262), 24 from 12:47:39.38 to 12:47:40.01 (266 up to 320, down to 231) | changed twice from the patch |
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
  connected by itself, no address typed (JB): the device found over mDNS, not
  by the name the step asks for. That the two objects share one connection is what the
  device saw, not something checked in Max.
- Not proven by the device: the Live to Max direction. It rests on what JB
  saw; the device shows only that Live's tempo changed after the last write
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
  during a watch.
- Section 7, step 2 of [../acceptance.md](../acceptance.md): the large set.
- On a new, small set, as section 7, step 1 asks: this run used the base set.

## Automated: `tools/step4_max_auto.py`, prepared 2026-11-22, not run yet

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
opens nothing and changes nothing. Not tried yet: whether a second Max opens
beside a running one without a dialog, and the recorder in Max's `js`.
