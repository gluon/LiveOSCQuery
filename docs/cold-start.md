# The cold start: an incomplete tree, not reproduced with 0.5.0

**Status, 2026-11-17: not reproduced with prism-oscquery 0.5.0.** Checked by
hand by Julien Bayle in the OSCQuery Inspector: after a start of Live,
LiveOSCQuery is listed, connects and works, with no reselection. Checked by
`tools/check_cold_start.sh`, 6 runs of 6. The build-before-load race is still
there, and nothing was changed to correct it. **2026-11-21, with 0.5.3 in
Live 12.4.16: not reproduced in the 4 runs made of 6** (below).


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

`DISCOVERY=1 tools/check_cold_start.sh`, from 15:24, on `6c26c2a`, in Live
12.4.16 (its Python 3.11.6), macOS 15.7.7, Apple M1 Max. The console is
`bench/out/step3-console-20261121-152407.log` (not versioned); the script
writes its JSON only when every run is made, so there is none for this one.

| Case | Document | Cold start | After `tools/live.py reload` | Found by name, followed | Verdict |
| :- | :- | -: | -: | :- | :- |
| new | `DefaultLiveSet.als` | 1,831 properties | 1,831 | yes, 3 of 3 | pass, 3 of 3 |
| saved | `point9-base-set.als` | 21,928 properties | 21,928 | yes, 1 of 1 | pass, 1 of 1; runs 2 and 3 not made |

Serving 8 to 12 s after the start. With `DISCOVERY=1`, each run found the
device by name over mDNS from a process of its own, connected, listened to
`/tempo` and saw a value change. No failure on Live's side.

The run stopped at step 1 of the saved case's second run: Live, asked to quit
at 15:31:38, was still running at 15:35 (the script waits 120 s). The script
names a dialog asking to save as the likely cause; nobody looked at the
screen, so it is not seen. A cause consistent with it: `tools/check_discovery.py`
writes `/tempo` over OSC to see a change, so after step 5b the set Live holds
differs from the file. The four quits that completed took 14, 15, 229 and
44 s; the 229 s one (15:25:50 to 15:29:39, the new case's third run) is not
explained here.

**The defect did not reproduce in the 4 runs made.** The saved case has 1 run
of 3.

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
   — 1.4 MB against the 152 KB of the point 9 set, with Max for Live devices,
   which load slowly. Nothing to build.
2. The load set of phase 2 (64 tracks of 8 devices, 25,824 containers), built
   by `bench/phase2.py load` and saved as an `.als`, then the same check on
   it. The heaviest document this project has measured.

If neither reproduces it, the report of 2026-11-16 stands as a one-off whose
cause the log cannot separate from a set edited by hand, and the ordering
stays written here as a hazard: the tree is built on a document Live has not
finished building, and only the structure listeners carry what comes after.
