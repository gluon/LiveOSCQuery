# Phase 1, feasibility: results

Live 12.4.6 (build 2026-09-10_0de5c8fa9a), its Python 3.11.6, macOS 15.7.7,
Apple M1 Max. The bench is `bench/phase1.py`, run from the repository's venv
(Python 3.11.14) with the vendored prism-oscquery 0.4.0 client, on the same
machine, 2026-11-12. Every client follows the device by its mDNS name.

## Criteria

| Criterion | Result | Evidence |
| :- | :- | :- |
| Discovered by its mDNS name, no IP typed | proven | `OscQueryClient(device="LiveOSCQuery")` connected to this machine's network address, port 7120, in 0.27 s; `dns-sd -B _oscjson._tcp` lists `LiveOSCQuery`; `dns-sd -L` resolves it to `liveoscquery-<machine>.local.:7120` |
| The address space is readable | proven | `GET /` gives `/tempo`: `TYPE` `f`, `ACCESS` 3, `RANGE` 20 to 999, `CLIPMODE` `both`, `VALUE` Live's tempo; `GET /tempo?VALUE` equals `song.tempo` read on Live's thread |
| `LISTEN /tempo` then a write changes the tempo in Live | proven | `?PEERS` shows the writer listening to `/tempo`; after `set(/tempo, 121.5)`, `song.tempo` read on Live's thread is 121.5; Log.txt: `write /tempo 121.5 from <client>: song.tempo = 121.5` |
| A second listening client receives every change | proven | 25 changes, 20 written by the first client at 10 Hz and 5 made on Live's thread: the second client received all 25, in order |
| A client without `LISTEN` receives nothing | proven | the core's client with its `LISTEN` commands taken out: 0 frames, 0 values during the 25 changes; `?PEERS` shows it with `LISTEN` `[]` |
| Log.txt: listener added on the first `LISTEN`, removed on the last `IGNORE` or disconnection | proven | `listener added /tempo (song.tempo): LISTEN, 1 client(s) listening`; an `IGNORE` while another client listens: no line; the last `IGNORE`: `listener removed /tempo (song.tempo): IGNORE, no client listening`; `LISTEN` again: added; the second client's disconnection: no line; the last one's: `listener removed /tempo (song.tempo): disconnection, no client listening`; no Live listener left |
| No freeze and no exception | proven during the bench | no error line from LiveOSCQuery in Log.txt during the bench; Live's tick, 100 ms p50, 110.6 ms at most; the app's work per tick 2 ms at most; the pump 5 ms at most |
| Latency from reception to tempo change measured | proven | below |
| Written TouchDesigner check | written, not run | [checks/touchdesigner.md](checks/touchdesigner.md) |

Before the bench, while the script was brought up, Log.txt recorded three
failures, each fixed by a reload: `ControlSurface.song` is a property in
Live 12.4.6, not a method (`TypeError: 'Song' object is not callable`); then
`module '_ctypes' has no attribute 'c_uint8'` twice, from ifaddr (below).

## Measurements

Writes from one client at 20 Hz, 200 values:

| Stage | p50 | p95 | max |
| :- | -: | -: | -: |
| Reception by the server to `song.tempo` set | 1.2 ms | 21.5 ms | 29.2 ms |
| of which: reception to the server's tick | 0.2 ms | 20.3 ms | 28.4 ms |
| of which: the queue to Live's thread | 0.2 ms | 0.9 ms | 2.5 ms |
| of which: the setter | 0.3 ms | 0.7 ms | 3.1 ms |
| One client's write to another client's reception | 41.5 ms | 61.8 ms | 68.9 ms |
| One client's write to its own echo through Live | 48.9 ms | 68.9 ms | 85.3 ms |

The client to client times include both clients' 60 Hz ticks.

Threads inside Live:

| | p50 | p95 | max |
| :- | -: | -: | -: |
| Server tick interval, without the pump | 99.5 ms | 200.7 ms | 511.7 ms |
| Server tick interval, with the pump | 19.2 ms | 30.6 ms | 62.1 ms |
| Live's `update_display` period | 100.1 ms | 110.0 ms | 110.6 ms |
| The pump, per call, on Live's thread | 0.34 ms | 1.15 ms | 5.02 ms |

The pump fires about 100 times a second: 0.49 ms per call on average, about
5 % of Live's thread. Closing the server, on a reload, takes 280 to 285 ms on
Live's thread, most of it the mDNS goodbyes. The announcement takes about 2 s
with the pump; without it, the first one, which also imported zeroconf, took 30.4 s.

Echo while dragging, one client writing at 60 Hz for 5 s (300 values): the
writer received 97 values back from Live, 96 of them older than its last
write when they arrived; prism-oscquery's client drops them as echoes of its
own writes (byte for byte, within 1 s). A client that does not filter its
echoes would see its value jump back. The other listening client received
206 values, none going backwards. The server dropped 259 values reported by
Live while a newer write was on its way. Live ended on the last value written.

## What was found inside Live

Each point checked by introspection on Live's thread (`tools/live.py exec`):

- The control surface's classes: `ableton.v2.control_surface.control_surface.ControlSurface`,
  `SimpleControlSurface`, `ableton.v2.base.event.EventObject`. `c_instance` is a
  `MidiRemoteScript.MidiRemoteScript`, with `log_message`, `show_message`, `song`.
- `ControlSurface.song` is a property that gives the `Song.Song`.
- `update_display()` is called every 100 ms, on Python's main thread.
- `Song.tempo`: "Get/Set the global project tempo."; outside 20 to 999,
  setting it raises `RuntimeError('Tempo out of range')`.
- A tempo listener is not called inside the setter: it comes later.
  Adding the same listener twice raises `RuntimeError('Observer already connected')`.
- Python 3.11.6, switch interval 5 ms. The built-in module registered as
  `ctypes` is the C module `_ctypes` (`ctypes.__name__ == "_ctypes"`, loaded by
  `BuiltinImporter`); there is no `ctypes` package and `import _ctypes` fails.
  ifaddr is imported with the vendored package of CPython 3.11.14 put over it.
- Live keeps the GIL between its calls into Python: Python threads advance
  only while Live's thread runs Python. `Live.Base.Timer(callback, interval,
  repeat, start)` fires at most about 100 times a second (intervals of 1 to
  5 ms all gave about 100 calls a second).
- The `ThreadPoolExecutor-0_0` thread present in Live belongs to Live's
  licensing (`abl.live.licensing.pool.JobPool`).
- Another client on this machine, `max_client_…` (Max), connects to every
  announced device and listens to nothing.

## Reload

Two reloads in a row: each closed the server (280 and 285 ms), opened port
7120 again, announced `LiveOSCQuery` again within 2 s, with the same set of
threads; a client found the device by name afterwards.
