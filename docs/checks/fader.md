# A continuous gesture on a fader, measured in Live

2026-12-27, LiveOSCQuery 0.3.0 in Ableton Live 12.4.16, macOS 15.7.7, Apple
M1 Max, on a copy of a set with a clip playing. Measured with
[bench/fader.py](../../bench/fader.py), 3 runs of each case, with no other
load on the machine: first with 0.3.0 as released, then with the fix
([After the fix](#after-the-fix)).

## What was measured

Track 1's volume, then its pan, at two addresses each: the schema's
(`/tracks/1/volume`, `/tracks/1/pan`) and the object model's
(`/live/tracks/0/mixer_device/volume/value`,
`/live/tracks/0/mixer_device/panning/value`). Two sources for each:

- **client**: a WebSocket client writes 300 values, 60 a second for 5 s, a
  ramp of distinct values (-30 to -6 dB, 0.40 to 0.80, -0.6 to 0.6);
- **Live**: the value moves in Live, set 300 times through Live's API by a
  `Live.Base.Timer` of 16 ms, not by a hand on the fader. Live's timer fires
  every 20 ms: this source moves 50 times a second, not 60.

Meanwhile, a second WebSocket client listens (`LISTEN`) and a UDP subscriber
listens (`/oscquery/listen`). A value listener put on the parameter for the
run stamps when Live holds each value, with `time.monotonic()`, which is the
same clock in Live's Python and in the measuring script (checked at the
start of each run: Live's reading fell between two of the script's).

- **Write to Live**: from the client's write to the value held in Live.
- **Write to reception**: from the write (the client's, or Live's for the
  Live source) to the value received by each listener. Every value received
  was matched to one written.
- **Values a second**: values received by a listener over the gesture.

## Results with 0.3.0

p50 / p95 in ms, the 3 runs together; values a second, lowest to highest of
the 3 runs.

| Address | Source | Values held by Live /s | Write to Live | Write to WebSocket | Write to UDP | Received /s, WebSocket and UDP |
| :- | :- | -: | -: | -: | -: | -: |
| `/tracks/1/volume` | client | 45.6 to 52.6 | 17.6 / 29.0 | 33.5 / 52.5 | 25.4 / 42.0 | 3.0 to 5.0 |
| `/tracks/1/volume` | Live | 50.0 | | 20.9 / 32.9 | 11.6 / 21.7 | 46.6 to 47.3 |
| `/live/tracks/0/mixer_device/volume/value` | client | 46.6 to 54.8 | 15.8 / 29.1 | 44.4 / 66.2 | 31.5 / 57.7 | 2.0 to 4.0 |
| `/live/tracks/0/mixer_device/volume/value` | Live | 50.0 | | 21.1 / 34.5 | 12.6 / 22.2 | 45.6 to 46.9 |
| `/tracks/1/pan` | client | 47.7 to 51.4 | 17.9 / 29.1 | 37.7 / 61.0 | 24.3 / 47.7 | 2.2 to 6.0 |
| `/tracks/1/pan` | Live | 50.0 | | 21.4 / 34.4 | 12.0 / 22.2 | 45.9 to 46.8 |
| `/live/tracks/0/mixer_device/panning/value` | client | 44.9 to 46.7 | 17.1 / 29.8 | 35.7 / 62.2 | 26.3 / 47.9 | 5.0 to 6.2 |
| `/live/tracks/0/mixer_device/panning/value` | Live | 50.0 | | 21.4 / 38.4 | 11.5 / 22.1 | 45.0 to 46.7 |

The WebSocket listener and the UDP subscriber received the same values in
every run; the UDP subscriber received them 8 to 14 ms sooner at p50.

The schema's address and the object model's do not differ beyond what
varies from one run to the next: same values a second, same delays within a
few ms.

## The values a client writes do not reach the other listeners

When a client writes 60 values a second, Live holds 45 to 55 of them a
second, but the other listeners receive 2 to 6 a second. When the value
moves in Live 50 times a second, they receive 45 to 47.

No case came back to about 20 values a second: the client's gesture fell to
2 to 6, and Live's stayed at 45 to 47.

**Cause found**: the server drops the value Live holds after a client's
write whenever a newer write of the same address is already on its way to
Live. Two places do it, with the same test, in
[app/server.py](../../app/server.py):

- `_applied_write()`, the answer of the write applied:
  `write.number < self._forwarded.get(write.address, 0)`;
- `_from_live()`, the value Live's listener reports: `number <
  self._forwarded.get(address, 0)`.

Both count the drop in the server's `stale`. At 60 writes a second, a newer
write is nearly always forwarded before Live's answer to the last one comes
back to the server's tick, so nearly every value is dropped, twice. Read
from the code, a value gets through only when the writes leave a gap longer
than the way to Live and back (about 20 to 30 ms); in every run the last
write of the gesture reached the listeners, 35 to 66 ms after it was sent.
Live's own moves carry no write number and are never dropped.

The counts show it run by run: `stale` is twice the writes Live applied
minus the values received, exactly in 8 runs of 12 and give or take one in
the other 4 (why one, not looked into).

| Address | Run | Writes applied by Live | Received by each listener | `stale` | 2 × (applied − received) |
| :- | -: | -: | -: | -: | -: |
| `/tracks/1/volume` | 1 | 263 | 15 | 496 | 496 |
| | 2 | 228 | 25 | 406 | 406 |
| | 3 | 250 | 17 | 466 | 466 |
| `/live/tracks/0/mixer_device/volume/value` | 1 | 274 | 10 | 528 | 528 |
| | 2 | 264 | 13 | 502 | 502 |
| | 3 | 233 | 20 | 426 | 426 |
| `/tracks/1/pan` | 1 | 257 | 11 | 492 | 492 |
| | 2 | 250 | 20 | 461 | 460 |
| | 3 | 239 | 30 | 419 | 418 |
| `/live/tracks/0/mixer_device/panning/value` | 1 | 226 | 28 | 395 | 396 |
| | 2 | 231 | 31 | 400 | 400 |
| | 3 | 236 | 25 | 421 | 422 |

## Other things the runs show

- **Live holds 45 to 55 of the 60 writes a second.** Of the 300 writes,
  the server forwarded 227 to 276 to Live, and Live applied 226 to 274. The core keeps the last
  value of each of its ticks, and the server ticked every 19.4 to 19.9 ms at
  p50 (about 51 a second, against 60 asked for), 30 ms at p95. Live itself
  coalesced 1 to 5 writes a run.
- **The pump** was called 10 times per Live tick, Live's own tick coming
  every 100 ms at p50: about 100 calls a second.
- **Live's source**: Live's 16 ms timer fired every 20 ms, so that source is
  50 moves a second; the listeners got 269 to 283 of the 300 (90 to 94 %).
  The rest were probably kept out by the core's last value of a tick (the
  server ticks about 51 times a second, unevenly); not counted.

## After the fix

The server now sends the value Live holds to every listener, even while a
newer write of the same address is on its way, except to a WebSocket client
whose own write of that address is on its way: its fader does not go back.
Two clients writing one address follow the same rule, each for its own
writes. What Live reports before its answer to a write is not sent, so a
value is sent once. The writer also listened to its address in these runs,
to count what it receives.

| Address | Source | Values held by Live /s | Write to Live | Write to WebSocket | Write to UDP | Received /s, WebSocket and UDP |
| :- | :- | -: | -: | -: | -: | -: |
| `/tracks/1/volume` | client | 49.6 to 56.0 | 15.7 / 25.4 | 36.7 / 50.2 | 32.4 / 42.6 | 49.8 to 56.2 |
| `/tracks/1/volume` | Live | 49.9 to 50.0 | | 21.3 / 31.9 | 11.7 / 21.6 | 46.6 to 48.7 |
| `/live/tracks/0/mixer_device/volume/value` | client | 50.8 to 53.2 | 14.6 / 25.3 | 37.3 / 50.6 | 31.1 / 43.4 | 51.0 to 53.4 |
| `/live/tracks/0/mixer_device/volume/value` | Live | 49.9 to 50.0 | | 21.4 / 33.4 | 12.2 / 22.2 | 46.4 to 48.2 |
| `/tracks/1/pan` | client | 50.6 to 53.6 | 14.3 / 23.9 | 36.2 / 47.7 | 30.8 / 40.6 | 50.8 to 53.8 |
| `/tracks/1/pan` | Live | 50.0 | | 21.6 / 31.6 | 11.8 / 21.5 | 47.0 to 49.5 |
| `/live/tracks/0/mixer_device/panning/value` | client | 51.0 to 54.0 | 14.8 / 25.5 | 35.6 / 50.4 | 31.5 / 42.7 | 51.2 to 54.4 |
| `/live/tracks/0/mixer_device/panning/value` | Live | 49.9 to 50.0 | | 21.4 / 32.1 | 11.7 / 22.0 | 47.0 to 48.2 |

Each listener receives every value Live holds, and nothing else: in every
run the WebSocket listener and the UDP subscriber received exactly the
writes Live applied, each matched to one written, and the writer received
none.

| Address | Run | Writes applied by Live | Received by each listener | `stale` | `passed_on` | Received by the writer |
| :- | -: | -: | -: | -: | -: | -: |
| `/tracks/1/volume` | 1 | 280 | 280 | 0 | 268 | 0 |
| | 2 | 248 | 248 | 0 | 207 | 0 |
| | 3 | 266 | 266 | 0 | 243 | 0 |
| `/live/tracks/0/mixer_device/volume/value` | 1 | 254 | 254 | 0 | 220 | 0 |
| | 2 | 266 | 266 | 0 | 238 | 0 |
| | 3 | 260 | 260 | 0 | 231 | 0 |
| `/tracks/1/pan` | 1 | 268 | 268 | 0 | 240 | 0 |
| | 2 | 253 | 253 | 0 | 220 | 0 |
| | 3 | 258 | 258 | 0 | 225 | 0 |
| `/live/tracks/0/mixer_device/panning/value` | 1 | 271 | 271 | 0 | 246 | 0 |
| | 2 | 255 | 255 | 0 | 226 | 0 |
| | 3 | 262 | 262 | 0 | 229 | 0 |

`passed_on` counts the values sent to the others while the writer had a
newer write on its way.

Two more changes were needed, both seen in a first run of the fix:

- **Live held fewer writes**: 35.9 to 40.9 a second instead of 45 to 55.
  Sending every value takes the server's thread longer, and inside Live it
  runs only while the pump releases the GIL, 0.2 ms each time. The pump now
  releases it for 0.6 ms while clients write (a write handed to Live in the
  last 100 ms), and 0.2 ms otherwise. Live's own tick stayed at 100.1 to
  100.6 ms p50 in every run; the pump's time per call was not measured
  again.
- **The writer of `/tracks/1/volume` received its own values**: 47 to 56 a
  run, each one it had written. Live holds a volume in dB to the thousandth
  (-29.438 for -29.438128 written), and the server took that difference for
  a bound and told the writer. A value read back within 0.0006 of the one
  written now counts as it (it was 0.0001). The same happened with 0.3.0, 11
  to 20 times a run, as `corrections`.

Not measured after the fix: the server's tick under a heavier set, and
several writers at once in Live (the tests cover two).

### Max, during a drag

[examples/max/live_native_mixer.maxpat](../../examples/max/live_native_mixer.maxpat)
in Max 9.2.1, track 1's volume number box dragged with the mouse while the patch
listens over UDP, so it receives its own writes back. Over 28 writes, about
7 a second, Live's values went down in steps, never back up. The mouse
could not be moved faster from here, so an echo never came back after a
newer write. To see what such a late echo does, the old value -50 was sent
to the patch's `udpreceive` in the middle of a drag at -43: the next values
written were -45, -47, -49 and -52. The number box follows the mouse, not
the value set: Live's fader does not tremble. Whether the box shows the old
value for an instant between two mouse moves was not seen.

## Not measured

- A hand on Live's fader or on a control surface: Live's moves were set
  through its API.
- A client on another machine, over Wi-Fi.
- Writes wrapped in `begin_gesture` and `end_gesture`.
- A set under load.
