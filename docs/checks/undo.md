# Undo after a stream of writes, with an Undo step

Measured 2026-12-25 in Live 12.4.16 on macOS 15.7.7, with the archive of
`08dfacb` (main after 0.2.0), on a new set never saved: two MIDI tracks
with no instrument, two audio tracks. Measured only: the script was not
changed to get these numbers, and it was not changed after them.

Two parts: first an Undo step held by the client, measured on 0.2.0 with
nothing changed; then, from [A gesture holds the step](#a-gesture-holds-the-step),
a step held by the script for the time of a gesture, built on `void/undo`
and tried in Live.

In 0.2.0, 50 writes of a volume in 2 s took 5 to 11 Undos to take back
([0.2.0.md](0.2.0.md), Undo after a stream of writes). The question here:
does an Undo step held open by the client make one Undo of them, and what
if Live is used meanwhile, or if the client goes away without closing it?

## How

- The stream: the fourth track's volume, at 0 dB, written 50 times over
  UDP at `/tracks/4/volume`, from 0 to -24 dB, one write every 40 ms,
  2.0 s in all.
- The step: `/live/begin_undo_step` before the first write and
  `/live/end_undo_step` after the last, two functions of Live's `Song` that
  any client can call; same UDP socket as the writes.
- A marker before each run: 1 s before the step, the tempo changed from
  inside Live (120 to 121, or back), a parameter of its own.
- The count: `song.undo()`, one call at a time through `tools/live.py exec`,
  until the fourth track reads 0 dB again. Then one more Undo, which must
  take back the marker and nothing else, and a Redo of it. So the count
  takes back the stream and no more.

The marker is a different parameter because Live merges two changes of the
same parameter made one after the other by the script: a first attempt, a
volume set to -6 dB then to 0 dB as a marker, gave one entry in the
history, with no change to see.

## Results

| Case | Undos to come back to 0 dB, three runs | What one Undo took back |
| :- | -: | :- |
| a. The step open during the 50 writes, nobody in Live | 1, 1, 1 | the 50 writes; the next Undo, the marker alone |
| b. The same, while a clip is launched and another fader is moved by hand in Live | 8, 10, 10 | pieces of the stream and of the hand move, in turn |
| c. The step opened, the 50 writes, the client gone without closing it | 1; 2, 2 | the 50 writes; with a fader moved by hand after: that move, then the 50 writes |
| No step, in this set, for comparison | 1, 1, 1 | the 50 writes and the marker set 1 s before them |

**a.** The step makes one Undo of the stream, in each run, and only of the
stream.

**b.** The clip was launched (its launch button, by hand) and the third
track's fader dragged by hand, while the writes went on: both hand moves
fell between the first write and 0.6 s before the last.
The step does not hold through what is done by hand: the history held the
writes made before the hand move as one entry (0 to -12 dB, 25 writes),
then entries of the hand-moved fader and pieces of the stream in turn, one
by one (in run 3: -12, -12.48, -12.96, -13.44, -13.92 dB, and the fader
-3, -27, -43 dB, -inf), then the rest of the stream as one entry. The hand
moves are undone in entries of their own, none joins the stream's. Launching
the clip is not in the history: the clip kept playing through every Undo.

**c.** Three runs:

1. Counted at once after the client went away: 1 Undo, as in a.
2. and 3. A fader moved by hand 2 s after the client went away, then the
   count: 2 Undos, the hand move first, as one entry, then the 50 writes,
   as one entry. The step left open did not take in the hand move.

Then a fourth run, the client gone without closing, followed by another
client that opened a step, wrote 50 times and closed it, with the tempo
at 125 as its marker: the first Undo took back that client's writes only,
the next two took back the two markers, 125 to 121, then 121 to 120. The
50 writes of the client gone, and the 0 dB set from inside Live after them,
came back within one of these two entries, with no change of the volume to
see. Live's API has no property that says whether an Undo step
is open: whether Live still holds the step of a client gone cannot be
read.

**No step.** In this set, one Undo took back the 50 writes and the marker
set by the script 1 s before them: here Live made one entry of changes made
by the script one after the other, with no step. On the set of the 0.2.0
check, the same stream took 5 to 11 Undos. How Live groups changes from a
script without a step changes with the set, or with what else happens in
Live; the rule is not established.

## Is there a safe way

Yes for one Undo per stream when nobody uses Live meanwhile (case a), and
nothing here is lost or wrongly merged when Live is used meanwhile (case b):
Live splits the step at the hand move, and every hand move stays its own
Undo. Case b cannot be made one Undo, and should not be: the hand move would
then be undone with the stream.

Case c is the risk. Any client can call `/live/begin_undo_step` today,
in 0.2.0, and nothing closes a step that its client leaves open. In these
runs that did no visible harm: a hand move after it, and the next client's
step, each came out as their own entry. But the step of a client gone
cannot be read, and in the fourth run its writes shared an entry with
other changes made from inside Live.

A safe way, not built nor tried here, proposed: the script holds the step
itself, not the client. It opens the step at a stream's first write, or at
`begin_gesture`, and closes it at `end_gesture`, after 500 ms with no
write to that parameter, when the client goes away (its WebSocket closes,
or its listen over UDP is not renewed), and before any other function it
runs in Live. A client gone then leaves a step open 500 ms at most. Whether
`/live/begin_undo_step` and `/live/end_undo_step` stay open to clients is a
separate choice.

Decided otherwise, and built: the next section.

## A gesture holds the step

Built in `6969e3b` (`app/live.py`), as Julien Bayle decided on 2026-12-25,
which is not the proposal above:

1. The step opens at a parameter's `begin_gesture` only. A write without a
   gesture is applied as before: a stream that never stops (an LFO, a
   sensor) would never let a step close.
2. Gestures at once share one step, closed at the last `end_gesture`. Two
   clients on one parameter are two gestures.
3. A gesture with no write for 5 s is ended by the script, which calls
   `end_gesture` in Live, and logs `gesture on <address> ended by the
   script: no write in 5 s`. Not 500 ms: a finger can stay still. Clients
   going away are not followed: the 5 s cover them.
4. The step is closed too before any other function is called (`undo`
   among them), before a clip's notes are written (they have a step of
   their own), when the script unloads, and when the parameter of the last
   gesture open leaves the tree.
5. `begin_gesture` and `end_gesture` still reach Live. `begin_undo_step`
   and `end_undo_step` are unchanged; called by a client, they are other
   functions, and close the gestures' step first (point 4).

Also: a `begin_gesture` that arrives in the same frame as writes is applied
before them. Since `6d73534`, a write to a parameter whose gesture is open
opens the step again when another function, or a write of notes, closed
it: the rest of the gesture is one more step, not writes with no step. A
write without a gesture opens nothing, nor a write after the script ended
the gesture.

Tests: `tests/test_gesture_undo.py`, 21 tests on the fake set, each point
above. Against `app/live.py` of main, 13 of the first 17 fail; the 4 others
check what does not change. The 4 added with `6d73534`: a function, then
notes, in the middle of a gesture, each write after them in a step and the
step closed at the end (both fail without the new opening); a write
without a gesture, and one after the script ended the gesture, open
nothing.

### In Live

2026-12-25, Live 12.4.16, macOS 15.7.7, the archive of `6969e3b`, on a new
set (File, New Live Set; the set before closed without saving): two MIDI
tracks, two audio tracks. As in [How](#how): the fourth track from 0 to
-24 dB in 50 writes of `/tracks/4/volume` over UDP, one every 40 ms; the
gesture `/live/tracks/3/mixer_device/volume/begin_gesture` and
`end_gesture`, from the same socket; the tempo marker before each run; the
Undos counted with `song.undo()`, and the next one checked to take back the
marker and nothing else.

| Case | Undos to come back, three runs | What the Undos took back |
| :- | -: | :- |
| 50 writes in a gesture | 1, 1, 1 | the 50 writes; the next Undo, the marker alone |
| Two faders, a gesture each, at once: the third track to -12 dB written with the fourth, the third's gesture ended first | 1, 1, 2 | both faders in one Undo; in run 3, the third track's last write first, alone (-12 back to -11.76 dB), then all the rest |
| One gesture, 3 s still in the middle: 25 writes in 1 s, 3 s with none, 25 writes in 1 s | 1, 1, 1 | the 50 writes |
| A gesture never ended, then the third track's fader moved by hand 6 s after the last write | 2, 2, 2 | the hand move, then the 50 writes. The script ended the gesture 4.98 to 4.99 s after the last write was sent (the sender's clock against Live's log) |
| 50 writes, no gesture | 7, 13, 3 | pieces of the stream, as on 0.2.0 |

Run 3 of the two faders is not explained. Three more runs with the
script's trace of every write and call gave 1, 1, 1: the third track's last
write applied 20 to 40 ms before the two `end_gesture`, each in a tick of
its own. Live, given in one tick the last writes of two parameters, their
`end_gesture` and `end_undo_step`, took them back in one Undo, three times
out of three (from `tools/live.py exec`). So 1 run in 6 where the last
write of the second fader came out of the step.

One more run of the gesture never ended, where the drag missed the fader
and hit a button: 1 Undo, the gesture ended by the script the same way.

After the runs the script held no gesture and no step, and Live's log had
no traceback and no `failed` line.

### A function in the middle of a gesture

2026-12-25, the archive of `6d73534`, the same set, a MIDI clip in the
first slot of the first track. A gesture of 50 writes as above, the clip
launched over OSC between the 25th and the 26th
(`/live/tracks/0/clip_slots/0/fire`), three runs:

| Case | Undos, three runs | What the Undos took back |
| :- | -: | :- |
| 50 writes in a gesture, the clip launched in the middle | 3, 3, 3 | the writes after the launch but the first, -24 to -12.48 dB; the first write after the launch alone, -12.48 to -12 dB; the 25 writes before it, -12 to 0 dB |
| 50 writes in a gesture, for comparison | 1, 1, 1 | the 50 writes |

The launch is not in the history: the clip kept playing through the Undos.
Expected: 1 or 2. With the script's trace, in a fourth run: the 26th write
(-12.48) was applied in the same tick of Live as the launch, 0.4 ms before
it, while the step was still open; the step was then closed, and the clip
launched. Live made an entry of that write alone, outside the step it was
written in. The 27th write opened the step again, as built. The same as
the unexplained run of the two faders: a write applied just before the
step closes can come out of it.

Tried and not kept: when a tick of Live holds both writes and a
function that closes the step, that function waits for the next tick (one
tick of Live, some 10 to 40 ms); the writes still go before the functions.
On the same set, three runs: 2, 2, 2 Undos, the writes before the launch,
then those after it.
Not kept because every function would wait with it, a clip's launch too: a
launch on time counts more than one Undo less.

**Known limit.** The step is Live's, for the whole set, not a client's:
what another client writes during a gesture, to any parameter, enters the
same step, and is taken back by the same Undo. A gesture left open holds
the step 5 s, and what is written in those 5 s joins it. Something done by
hand in Live during a gesture was not tried with this build; with the
client's step (case b above), Live split the step at the hand move.

## Section 1 of 0.2.0.md, on `08dfacb`

Same day, same set, before the Undo runs. The first two tracks of a new set
are MIDI tracks with no instrument, which have no fader in Live: the fader
moved by hand was the third track's.

- `/oscquery/listen si /tracks/1/volume 9000`: `/tracks/1/volume f 0` at
  once, from port 55863, not the OSC port 7121; Live's log
  `listener added /tracks/1/volume (DeviceParameter.display_value)`. The
  same for `/tracks/3/volume`.
- The third track's fader dragged down by hand: `-4`, `-11`, `-21.4`,
  `-36.5`, `-70`. The first track's volume set from inside Live: `-10`.
- 60 s with no renewal: for each address, `listener removed` and
  `1 address(es) not renewed in 60 s, ignored`. Both volumes changed again:
  nothing received.

Passed.

## `web/check.html` in Safari

Same day, Safari 27.2 on this Mac (macOS 15.7.7), the page served by
`python3 -m http.server 8000` from this repository, opened at
`http://localhost:8000/web/check.html`, with Live serving on the same Mac.
Meant to be watched for 10 minutes; it was read after 21 min 33 s. Its
result, as the page gave it:

```
LiveOSCQuery check, 2026-12-25T16:46Z, watched for 21 min 33 s
Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.2
Safari/605.1.15, browser, touch points 0
fell: in use 0, silent 0; answer: median 21.0 ms, 99% 43.0 ms, 1287 measured
0 s: in use: connected
0 s: silent: connected
```

Both connections held for the whole time, none fell; the page was not
hidden in that time (it would have said so). Not tried: Safari on a tablet,
and a device other than this Mac.
