# TouchDesigner check, phase 1

A check by hand, from TouchDesigner, of what `bench/phase1.py` checks from
Python: discovery by name, the tempo both ways, and the echo while dragging.
It is written for an OSCQuery client component in TouchDesigner, whichever
one is installed: it must browse `_oscjson._tcp` and follow a device by name.
Any OSCQuery client will do for the first two parts; the third needs one whose
parameter can be dragged.

## Before

- Live runs, with LiveOSCQuery selected in Preferences, Link / Tempo /
  MIDI, Control Surface. `python3 tools/live.py log` shows
  `announcement: announced LiveOSCQuery`.
- TouchDesigner runs on this machine or on one on the same network.
- `python3 tools/live.py exec "app.reset_stats(); app.live.trace = True"`,
  so that every write applied in Live is logged.

## 1. Discovery by name

1. In the client, follow a device found over mDNS. Do not type an address.
2. `LiveOSCQuery` is in the list of devices. Choose it.

Expected: the client connects, with one parameter, the tempo, a float
from 20 to 999 whose value is Live's tempo. `python3 tools/live.py log` shows
`listener added /tempo (song.tempo): LISTEN, 1 client(s) listening` (more
clients if others listen already).

## 2. The tempo both ways

1. Change the tempo in Live, by typing a value in its tempo field.
2. Change the tempo parameter in TouchDesigner, by typing a value.

Expected: TouchDesigner shows Live's new tempo within about 100 ms; Live
shows TouchDesigner's value within about 100 ms, and `tools/live.py log`
shows `write /tempo <value> from <client>: song.tempo = <value>`.

## 3. Echo while dragging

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

## Result

Write down, for each part: passed or not, what was seen, the TouchDesigner
version and which OSCQuery client was used, and the output of
`python3 tools/live.py stats`.
Record a jump during the drag as a finding against the echo decision in
`docs/decisions.md`.
