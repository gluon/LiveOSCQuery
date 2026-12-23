# The cold start: an incomplete tree, not reproduced with 0.5.0

**Status, 2026-11-17: not reproduced with prism-oscquery 0.5.0.** Checked by
hand by Julien Bayle in the OSCQuery Inspector: after a start of Live,
LiveOSCQuery is listed, connects and works, with no reselection. Checked by
`tools/check_cold_start.sh`, 6 runs of 6. The build-before-load race is still
there, and nothing was changed to correct it. **2026-11-21, with 0.5.3 in
Live 12.4.16: not reproduced, 6 runs of 6** (below).


The defect as reported: with LiveOSCQuery selected as a control surface, Live
starts and the script publishes a tree short of what the document holds, until
the control surface is deselected and selected again.

Checked with `tools/check_cold_start.sh`. Live 12.4.7, its Python 3.11.6,
macOS 15.7.7, Apple M1 Max, the vendored prism-oscquery 0.5.0.

## What was observed, 2026-11-16

Read in Live's `Log.txt`, not measured again:

- 15:54:36, the tree is built with 179 containers, 1,831 properties, 611
  functions, while `Loading document DefaultLiveSet.als` is under way and
  before `Finish building application` (15:54:41).
- Nothing rebuilds it for 36 s: no tree line, no structure change.
- 15:55:12 the control surface is deselected (`server closed`,
  `disconnected`), 15:55:15 the tree is built again on the same document:
  197 containers, 2,011 properties, 681 functions. A `tools/live.py exec`
  command was run at 15:54:53, between the two.
- The same 1,831 at 19:26:43.

## What the check measured, 2026-11-17

Six cold starts, `bench/out/cold-start-20261117-102551.json`:

| Case | Document | Cold start | After `tools/live.py reload` | Verdict |
| :- | :- | -: | -: | :- |
| new | `DefaultLiveSet.als` | 1,831 properties | 1,831 | pass, 3 of 3 |
| saved | `point9-base-set.als` | 21,928 properties | 21,928 | pass, 3 of 3 |

Serving 8 to 10 s after the start; the model built in 13 ms on the template
and 124 to 152 ms on the saved set. No failure, no traceback.

**The defect did not reproduce: 6 of 6.** It is not corrected either, since
nothing was changed to correct it.

## Point 4, step 3, 2026-11-21: Live 12.4.16, prism-oscquery 0.5.3

`DISCOVERY=1 tools/check_cold_start.sh` in Live 12.4.16 (its Python 3.11.6),
macOS 15.7.7, Apple M1 Max, on `9e1afb0` then `94cb259` (documents only
between the two), in two parts:

- from 15:24, the whole check: the new case 3 of 3, the saved case 1 run,
  then a stop at step 1 of its second run, Live not quitting within the
  script's 120 s (console `bench/out/step3-console-20261121-152407.log`; no
  JSON, which the script writes only when every run is made);
- from 15:51, the two saved runs that were missing,
  `CASES=saved RUNS=2 DISCOVERY=1 tools/check_cold_start.sh`, with Julien
  Bayle at the Mac to answer Don't Save at each quit
  (`bench/out/cold-start-20261121-155112.json`, console
  `bench/out/step3b-console-20261121-155112.log`).

| Case, run | Time | Document | Cold start | After `tools/live.py reload` | Found by name, followed | Serving after | Load (1, 5 min) | Verdict |
| :- | :- | :- | -: | -: | :- | -: | :- | :- |
| new 1 | 15:24:07 to 15:24:48 | `DefaultLiveSet.als` | 1,831 properties | 1,831 | yes | 12 s | not recorded | pass |
| new 2 | 15:24:48 to 15:25:50 | `DefaultLiveSet.als` | 1,831 | 1,831 | yes | 8 s | not recorded | pass |
| new 3 | 15:25:50 to 15:30:01 | `DefaultLiveSet.als` | 1,831 | 1,831 | yes | 8 s | not recorded | pass |
| saved 1 | 15:30:01 to 15:31:38 | `point9-base-set.als` | 21,928 | 21,928 | yes | 8 s | not recorded | pass |
| saved 2 | 15:51:12 to 15:51:53 | `point9-base-set.als` | 21,928 | 21,928 | yes | 10 s | not recorded; before a libossia build that started on this Mac at about 15:53 | pass |
| saved 3 | 15:51:53 to 15:55:39 | `point9-base-set.als` | 21,928 | 21,928 | yes | 8 s | 8.81 to 10.54, 5.56 to 6.10, sampled every 5 s from 15:54:46; 12.71, 5.83 at 15:54:36; during that build, which stopped soon after | pass |

Saved 2 and 3 are runs 1 and 2 of the second part. Nothing recorded the load
before 15:54:36: neither the script nor macOS keeps it, so the first four runs
and saved 2 have none.

With `DISCOVERY=1`, each run found the device by name over mDNS from a
process of its own, connected, listened to `/tempo` and saw a value change.
No failure on Live's side, no reselection of the control surface.

The quits of Live, each asked with AppleScript `quit`: 14, 15, 229 and 44 s
for the four of the first part that completed; then, at 15:31:38, one that
had not completed after the script's 120 s, the stop; in the second part,
179 s before saved 3, Julien Bayle answering at the Mac; and 4 s for the
quit asked at 15:55:52, after the check. Live was started again at 15:56:10
on `phase3-base-set.als` by Julien Bayle, for a TouchDesigner load bench, not by this check. The stop has a cause
written in [../PITFALLS.md](../PITFALLS.md): `DISCOVERY=1` writes `/tempo`, so
the set is left modified and the quit asks to save. **The 229 s quit of the
new case's third run (15:25:50 to 15:29:39) is not explained**: nobody
looked at the screen then, and nothing in Log.txt says what Live waited on.

**The defect did not reproduce: 6 of 6**, the new case 3 of 3 and the saved
case 3 of 3, on 0.5.3 in Live 12.4.16. It is not corrected either, since
nothing was changed to correct it.

## What is settled, and what is not

The ordering that makes it possible is still there, measured in both cases of
2026-11-17: the tree is built **before** `Finish building application` and
before the last `End ExchangeDocument`. The build races the document, as it
did on 2026-11-16. On these two documents the document was far enough along
for the race to cost nothing.

Three causes are refuted, not merely untested:

- **Not a stale `Song`.** The model is built on the object Live holds:
  `same_song` true in every run. Identity has to be read from `_live_ptr`:
  `model.root.obj is song` is False even when both point at the same Live
  object, because Live hands out a fresh wrapper per access. A check built on
  `is` would have confirmed this cause wrongly.
- **Not a structure listener Live refused.** Four are refused, and both are
  Live saying something true: `Track.clip_slots` on the main and the two
  return tracks ("Main and Return Tracks have no Clip Slot list") and
  `MixerDevice.sends` on the main track ("Main track has no send amounts!").
  Neither hides a track, a device or a scene.
- **Not a relation whose update raised.** `model.failures` is 0 in every run.

So the cause of 1,831 against 2,011 is **not found**. The 180 properties that
appeared on 2026-11-16 came with no `Loading document` line between the two
builds, so the document gained them while Live was running: a set edited by
hand between the two builds would explain it as well as a defect would, and
nothing in the log separates the two.

## Checked by hand in the Inspector

2026-11-17, Julien Bayle, after a start of Live with the 0.5.0 core: the
device is listed in the OSCQuery Inspector, connects and works, with no
reselection of the control surface. That is the check a user makes, and it
passes.

## What would settle the 2026-11-16 observation

A document whose loading runs well past the control surface's construction,
where the race has room to cost something. In order of cost:

1. `SET="$HOME/Music/Ableton/User Library/Beam/2.0 Demo Project/Beam Demo.als" CASES=saved tools/check_cold_start.sh`
   The set is 1.4 MB, against the 152 KB of the point 9 set, with Max for Live
   devices, which load slowly. Nothing to build.
2. The load set of phase 2 (64 tracks of 8 devices, 25,824 containers), built
   by `bench/phase2.py load` and saved as an `.als`, then the same check on
   it. The heaviest document this project has measured.

If neither reproduces it, the report of 2026-11-16 stands as a one-off whose
cause the log cannot separate from a set edited by hand, and the ordering
stays written here as a hazard: the tree is built on a document Live has not
finished building, and only the structure listeners carry what comes after.
