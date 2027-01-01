# TouchDesigner check

Three checks: the two components that show and choose, seen on 2027-01-01, the
component made of OSC operators,
[live_touchdesigner.py](../../examples/README.md#ableton-live-in-touchdesigner),
done on 2026-12-27, then a check with an OSCQuery client component, not done
yet.

## What one chooses, and the picture of the set

2027-01-01, by Julien Bayle, TouchDesigner 2022.35280, macOS, on the Mac that
runs Live, the files dropped by hand and run with **Run Script**. What his
pictures of the screen show:

| File | Seen |
| :- | :- |
| `live_on_screen.py` | the circle with the tracks of the set by name and in their colours, the parameters of the two return devices, the position of Live, the list of what moved. That version had the song around the circle; it has a line of its own since, seen in a rendering of the shader and not yet in TouchDesigner |
| `live_channels.py` | the component built, its window drawn; four values of a Drift chosen, out as four channels; a Noise CHOP wired into its input with a channel of the same kind of name. The second channel read 0.131 while Live showed 49.5 Hz for the frequency of the filter: 20 Hz to 20 kHz, 0.131 of the way is 49.4 Hz |

The same day, at 13:55, with the page Channels: a send chosen was at once a
parameter of the component, at 0.255 as in the window and on the output, while
the level and the bar of the song, which are only read, had none. Julien Bayle
reports that all of it works.

Not noted: the mouse wheel, and TouchDesigner 2025. The logic of both files is tested against
the whole script on a fake set (`tests/test_live_channels.py`,
`tests/test_live_on_screen.py`).

## The example component

2026-12-27, TouchDesigner 2022.35280 and 2025.33230 (Non-Commercial), macOS
15.7.7, Apple M1 Max, on the Mac that runs Live 12.4.16 with LiveOSCQuery: a
work build after 0.3.0, the fix of a gesture to the listeners included. A
copy of a set of four tracks, one clip on track 1. Each value changed in Live
through its API, and read in TouchDesigner from the component's `out`.

The file was not dropped by hand: a Text DAT was made with the file as its
`file` and loaded, then run with `run()`, which is what **Run Script** does.

| Point | 2022.35280 | 2025.33230 |
| :- | :- | :- |
| Built with no error, the channels named as written | passed: no error or warning in the component, 24 channels, `tracks/1/volume` to `tracks/4/solo`, `live/tracks/0/output_meter_level` to `live/tracks/3/output_meter_level`, `live/master_track/output_meter_level`, `live/current_song_time`, `transport/play`, `transport/tempo`; the table `tracks` held the four names | passed: the same 24 channels |
| Volume, pan, mute, solo, meter, tempo, position received | passed: -12 dB, pan 0.5, mute 1, solo 1, tempo 120, `transport/play` 1, the position going up; mute and solo, sent as OSC true and false, came as 1 and 0. The meter of track 1 and of the main track moved, 0.763 to 0.78, while track 1's clip played; tracks 2 to 4 had no clip and stayed at 0 | passed: the same values; meter 0.536 with the clip playing |
| A CHOP going in, `tracks/1/volume`, moves Live | passed: -20, Live showed -20.0 dB, and -20 came back on the output. The value the channel held when wired, -6, was not sent: on purpose, so that wiring a cable does not make a fader jump | passed: -18, Live showed -18.0 dB; -6 at wiring not sent |
| fire, scene, play, stop | passed: `play()` started Live, `stop()` stopped it, `fire(1, 1)` played track 1's clip, `scene(1)` launched scene 1 | `fire(1, 1)` passed; the others not tried |
| A track added, then deleted, followed | passed: a track added at the end came out 18 s later, one inserted second 7 s later; deleted, its channels went 12 and 20 s later, at the next reading. With a Select CHOP keeping the addresses followed, the output was watched at each frame (2508 frames): only the deleted track's channels went, no other channel was ever missing | not tried |
| Still following after 2 minutes (a subscription lasts 60 s) | passed: tempo 121, a mute and a pan changed 2 min 45 s after the build came through; the component ran 23 minutes in all | not tried |
| Follows Live closed, then opened again, by itself | passed: Live quit and opened again on the same set; with no action in TouchDesigner, a tempo of 133 and a mute changed in Live came through, and the server listed the component's UDP subscription again. How long it took was not measured | not tried |

The first build cleared all the channels when a track was deleted (the OSC In
CHOP's Reset Channels): for an instant only 5 of 24 were left, all back within
2 s. That is what the Select CHOP replaced.

Live's log showed no `Traceback`, `failed` or `WARNING` line from the
component during the check.

Not checked: the drop and the right-click by hand, TouchDesigner on Windows or
on another machine than Live's, meters of tracks with clips playing at once,
and the other addresses to follow (the parameter `Follow`).

The picture in `examples/README.md` was taken in 2025.33230.

## With an OSCQuery client component

A check by hand, from TouchDesigner, of what `bench/phase1.py` and
`bench/phase2.py` check from Python: discovery by name, the tempo both ways,
the echo while dragging (parts 1 to 3), then the rest of the address space:
the types, a track, a device parameter, a function, and a structure change
(part 4).
It is written for an OSCQuery client component in TouchDesigner, whichever
one is installed: it must browse `_oscjson._tcp` and follow a device by name.
Any OSCQuery client will do for the first two parts; the third needs one whose
parameter can be dragged.

### Before

- Live runs, with LiveOSCQuery selected in Preferences, Link / Tempo /
  MIDI, Control Surface. `python3 tools/live.py log` shows
  `announcement: announced LiveOSCQuery`.
- TouchDesigner runs on this machine or on one on the same network.
- `python3 tools/live.py exec "app.reset_stats(); app.live.trace = True"`,
  so that every write applied in Live is logged.

### 1. Discovery by name

1. In the client, follow a device found over mDNS. Do not type an address.
2. `LiveOSCQuery` is in the list of devices. Choose it.

Expected: the client connects, with one parameter, the tempo, a float
from 20 to 999 whose value is Live's tempo. `python3 tools/live.py log` shows
`listener added /tempo (song.tempo): LISTEN, 1 client(s) listening` (more
clients if others listen already).

### 2. The tempo both ways

1. Change the tempo in Live, by typing a value in its tempo field.
2. Change the tempo parameter in TouchDesigner, by typing a value.

Expected: TouchDesigner shows Live's new tempo within about 100 ms; Live
shows TouchDesigner's value within about 100 ms, and `tools/live.py log`
shows `write /tempo <value> from <client>: song.tempo = <value>`.

### 3. Echo while dragging

The server does not send a client the value Live reports for that client's
own write. It sends it the value Live holds only when that value differs from
what the client wrote: a bound, a refusal. Every other listening client
receives every change. This departs from the proposal, which sends a written
value to every listening client, the writer included (l. 149).

1. Drag the tempo parameter in TouchDesigner slowly, for about 5 seconds,
   then fast, back and forth.
2. Release it.
3. Type 1200 in the tempo parameter.

Expected:

- During the drag, the parameter in TouchDesigner never jumps back to an
  older value, and Live's tempo follows the drag.
- At release, Live's tempo is the value TouchDesigner shows.
- After 1200, TouchDesigner and Live both show 999.
- `python3 tools/live.py stats` shows the latencies (`write_latency`) and how
  many values from Live were dropped as stale (`server.stale`); `tools/live.py
  log` shows no `failed`, `Traceback` or `WARNING` line.

### 4. The full address space

On a new set with at least two tracks, the first holding an instrument and
one clip, as the base set of the benches does. Follow the addresses below
in the component; where it shows a tree, read them there.

1. The types. Follow `/live/tracks/0/name` (`s`, read and write),
   `/live/tracks/0/mute` (`T`/`F`, read and write),
   `/live/tracks/0/mixer_device/volume/value` (`f`, with a `RANGE`),
   `/live/tracks/0/has_midi_input` (`T`/`F`, read only), and the schema's
   `/tracks/1/volume` (`f`, in dB).
   Expected: each shows Live's value; the component offers no way to write
   `has_midi_input`, or a write to it changes nothing in Live.
2. A track. Mute track 1 in Live, then unmute it from TouchDesigner; rename
   it from TouchDesigner.
   Expected: each change shows on the other side within about 100 ms; the
   name in Live is the one typed.
3. A device parameter. Follow a parameter of the first device of track 1,
   `/live/tracks/0/devices/0/parameters/1/value`. Drag it in TouchDesigner, then
   move the same knob in Live.
   Expected: its `RANGE` is the one Live shows for that knob (min and max);
   Live follows the drag; TouchDesigner follows the knob; a value typed past
   the range ends at the bound on both sides.
4. A function. Send `/live/tracks/0/clip_slots/0/fire` from TouchDesigner, then
   `/live/stop_all_clips`.
   Expected: the clip plays, then stops. Functions are write-only addresses:
   the component may show them as pulses or as parameters without a value.
5. A structure change. In Live, create a MIDI track after the last one, then
   delete it.
   Expected: the new `/live/tracks/N` and `/tracks/N+1` appear in the component without reloading,
   then disappears; if the component needs a reload to see either, note it:
   the server sends `PATH_ADDED` and `PATH_REMOVED` (proven by
   `bench/phase2.py`), so the difference is in the client. A parameter the
   component followed on a track that moved follows it if the component
   applies `PATH_RENAMED`; note what it does.
6. `python3 tools/live.py log` shows no `failed`, `Traceback` or `WARNING`
   line since the start of the check.

### Result

Write down, for each part: passed or not, what was seen, the TouchDesigner
version and which OSCQuery client was used, and the output of
`python3 tools/live.py stats`.
Record a jump during the drag as a finding against the echo decision in
`docs/decisions.md`.
