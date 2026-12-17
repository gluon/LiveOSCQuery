# Large tree bench

`benches/large_tree.py` puts the server and the client of this package in front
of a device the size of a Live set of 64 tracks of 8 devices, without Live: a
synthetic tree, built by the script, on `127.0.0.1`. No mDNS, no Max, no other
application. It is not run by `pytest`.

```
python benches/large_tree.py                       # every scenario, about 9 minutes
python benches/large_tree.py serialize slow --leaves 368280 --json out.json
```

## The tree

The tree of libossia's large tree bench (`tests/Network/LargeTreeCommon.hpp`):
`/tracks/<t>`, each with 20 leaves and `devices/<d>` (8), each with 4 leaves and
`parameters/<p>` (48), each a container of 13 leaves. 5,044 leaves and 402
containers per track. `--leaves` sets the count; the last track is cut where it
is reached.

| | Default | libossia's bench | LiveOSCQuery's load set |
| :- | -: | -: | -: |
| Leaves | 342,992 | 342,992 | 340,414 to 368,280 |
| Containers | 27,338 | 27,338 | 25,534 to 25,824 |
| `GET /` | 80.5 MB | 46.6 MB | 47.4 MB |

The same tree is 80.5 MB here: every leaf of this server carries `DESCRIPTION`,
`CRITICAL`, a `RANGE` and a `CLIPMODE` for each numeric value.

## How the device is built

With `add_*()`, the public calls, linear since 0.5.0: about 4 s for 342,992 leaves.
Before 0.5.0 each call compared its address with every leaf already there
(about 3 hours at this size, see `build`), and the bench called `add_*()` with
the table of leaves set aside during each call; the figures of 0.4.0 to the
stall point below were taken that way.

The `PATH_CHANGED` of `changes` and `stall` is the server's own since lot 6: a
`batch()` that adds a leaf to two tracks, which the server ends with
`PATH_CHANGED /tracks` (proposal, l. 160). Before lot 6 the server emitted
none and the bench queued the command in the core, as a host would have done;
it still does so for a version that does not declare `PATH_CHANGED` (0.4.0 to
lot 5), and its JSON says which (`"path_changed": "emitted"` or
`"injected"`). With the real call the client also gets the two leaves
(`PATH_ADDED`, then `ATTRIBUTES_CHANGED`), and reads each of them besides
`/tracks`: `changes` counts those readings apart.

## Scenarios

| Scenario | What it measures |
| :- | :- |
| `build` | `add_*()` at 2,500 to 20,000 leaves; the first publication of the whole tree; a republication after one leaf added; the comparison of every value done at each tick |
| `serialize` | a host thread that wants to tick every 100 ms, and the server's own tick, while a client reads the whole tree, `--reads` times |
| `slow` | a client that reads the whole tree at `--rate` bytes per second |
| `mdns` | whether the device is announced again after its interfaces change; a recording announcer stands for zeroconf |
| `connect` | `OscQueryClient` following the device for `--duration` seconds, with 5 s per step, then `--long-timeout` |
| `stall` | a host thread that wants to tick every 100 ms, in the client's process: while the client reads the whole tree at its connection, while it reads `/tracks` again with the tree held, then `--stall-duration` seconds connected, the server setting `--churn` values per second; every gap over 150 ms and every full collection of the garbage collector |
| `listen_reads` | the connection to the whole tree with the client's reading after `LISTEN` off, then on, `--passes` times each, alternated: when the server has applied every `LISTEN`, when the client holds every answer, the gaps of a host thread that wants to tick every 100 ms, the server's ticks |
| `changes` | a connected client, then `--changes` `PATH_CHANGED` every `--interval` seconds: readings of the tree, and how many at once. The client's `MAX_QUEUED` is raised (`--client-max-queued`) so that the closing of `connect` does not hide this one |

The server of `connect` and `changes` runs in a process of its own.

## Reference figures

342,992 leaves, Python 3.11.14, Apple M1 Max, macOS 15, on mains power, the
eight versions one after the other on 2026-11-16, each once. For each version,
its `src` with the bench of `4d78469` (0.4.0 to the stall point: leaves set
aside during `add_*()`, `PATH_CHANGED` queued in the core) or the bench of
`f24a819` (lots 5 and 6: `add_*()` as is, `PATH_CHANGED` emitted by the server
when it declares it).

- 0.4.0 is `v0.4.0`.
- Lot 1 is `aa065d7`: a tick compares only the values set since the previous
  one, the tree is written a slice at a time, an HTTP reply is bounded by its
  reader's inactivity.
- Lot 2 is `37a7728`: the client reaches a name over IPv4, sends `LISTEN` in
  batches and never closes for its own frames, times a step out after its
  timeout without a byte, listens to what its host asks for, and keeps a tree
  the server says is unchanged (ETag).
- Lot 3 is `21a00ae`: a `PATH_CHANGED` reads the path it names, one reading at
  a time, and a `PATH_RENAMED` is applied without reading anything.
- Lot 4 is `9eddca0`: the device is announced again when the machine's
  addresses change.
- The stall point is `4d78469`: the one full collection after a large
  reading, bounded.
- Lot 5 is `6e6f17c`: `add_*()` linear, `change()`, the public extension
  points.
- Lot 6 is `f24a819`: `PATH_CHANGED` and `PATH_RENAMED` from the server,
  the HTTP statuses of the proposal, `proposal_only`.

| Scenario | Measure | 0.4.0 | lot 1 | lot 2 | lot 3 | lot 4 | stall point | lot 5 | lot 6 |
| :- | :- | -: | -: | -: | -: | -: | -: | -: | -: |
| `build` | `add_*()`, 2,500 / 5,000 / 10,000 / 20,000 leaves | 0.58 / 2.26 / 9.11 / 36.56 s | 0.58 / 2.35 / 9.05 / 36.48 s | 0.59 / 2.27 / 9.03 / 36.31 s | 0.59 / 2.32 / 9.05 / 36.09 s | 0.58 / 2.26 / 8.98 / 36.01 s | 0.57 / 2.26 / 8.98 / 35.86 s | 0.02 / 0.05 / 0.1 / 0.21 s | 0.02 / 0.05 / 0.1 / 0.21 s |
|  | growth | n^2.00 | n^2.01 | n^2.01 | n^2.00 | n^2.00 | n^2.00 | n^1.07 | n^1.07 |
|  | `add_*()` for 342,992 leaves (extrapolated before lot 5, measured since) | 10,899 s | 11,073 s | 10,911 s | 10,483 s | 10,700 s | 10,475 s | 3.96 s | 4.13 s |
|  | the same leaves without the comparison | 2.95 s | 2.91 s | 2.87 s | 2.86 s | 2.81 s | 2.85 s |  |  |
|  | first publication of the tree in the core | 3.55 s | 3.91 s | 3.83 s | 3.81 s | 3.81 s | 3.82 s | 3.77 s | 4.67 s |
|  | republication after one leaf added | 2.58 s | 3.2 s | 3.15 s | 3.07 s | 3.09 s | 3.14 s | 3.01 s | 2.9 s |
|  | `change()`: first publication; one leaf added; one removed |  |  |  |  |  |  | 0.61 s; 0 ms; 0 ms | 0.71 s; 0 ms; 0 ms |
|  | `Server.frame_values()` given every value | 101 ms | 95.5 ms | 90.6 ms | 87.9 ms | 93.3 ms | 86 ms | 103 ms | 104 ms |
| `serialize` | server tick at rest (wanted 16.7 ms) | 90.3 ms p50, 134 ms max | 16.7 ms p50, 21.9 ms max | 16.7 ms p50, 22.5 ms max | 16.7 ms p50, 21.3 ms max | 16.7 ms p50, 24.1 ms max | 16.7 ms p50, 20.8 ms max | 16.7 ms p50, 19.1 ms max | 16.7 ms p50, 23.6 ms max |
|  | time inside one tick at rest | 90.2 ms p50, 134 ms max | 0 ms p50, 0.5 ms max | 0 ms p50, 0.5 ms max | 0 ms p50, 0.4 ms max | 0 ms p50, 0.5 ms max | 0 ms p50, 0.6 ms max | 0 ms p50, 0.7 ms max | 0 ms p50, 6.4 ms max |
|  | host thread at rest (wanted 100 ms) | 105 ms max | 104 ms max | 104 ms max | 109 ms max | 104 ms max | 104 ms max | 103 ms max | 106 ms max |
|  | `GET /`, 10 reads | 3.26 to 5.03 s, 80.5 MB | 0.54 to 1.7 s, 80.5 MB | 0.52 to 1.61 s, 80.5 MB | 0.49 to 1.65 s, 80.5 MB | 0.52 to 1.65 s, 80.5 MB | 0.49 to 1.62 s, 80.5 MB | 0.52 to 1.66 s, 80.5 MB | 0.58 to 1.78 s, 80.5 MB |
|  | host thread during a read, at most | 532 to 643 ms | 103 to 109 ms | 102 to 107 ms | 104 to 110 ms | 103 to 108 ms | 104 to 109 ms | 102 to 107 ms | 104 to 111 ms |
|  | server tick during a read, at most | 1,856 to 2,342 ms | 34.9 to 79 ms | 31.2 to 60.9 ms | 32.2 to 85.1 ms | 32.8 to 59.5 ms | 31.5 to 67.7 ms | 33.8 to 81.6 ms | 33.5 to 72.4 ms |
|  | peak memory of the process | 1.5 GB | 1.5 GB | 1.4 GB | 1.5 GB | 1.5 GB | 1.5 GB | 1.5 GB | 1.4 GB |
| `slow` | reader at 1 MB/s | cut at 11.7 of 80.5 MB, after 11.7 s | 80.5 of 80.5 MB, in 80.5 s | 80.5 of 80.5 MB, in 80.5 s | 80.5 of 80.5 MB, in 80.5 s | 80.5 of 80.5 MB, in 80.5 s | 80.5 of 80.5 MB, in 80.5 s | 80.5 of 80.5 MB, in 80.5 s | 80.5 of 80.5 MB, in 80.5 s |
| `mdns` | announced again after a change of address | no | no | no | no | yes, after 0 s | yes, after 2 s | yes, after 0 s | yes, after 2 s |
| `connect` | 5 s per step: first connection | never in 120 s, 6 attempts | never in 120 s, 7 attempts | 9.59 s, 1 attempt(s) | 8.78 s, 1 attempt(s) | 8.96 s, 1 attempt(s) | 8.49 s, 1 attempt(s) | 8.66 s, 1 attempt(s) | 8.96 s, 1 attempt(s) |
|  | 300 s per step: first connection | 15.15 s | 10.74 s | 8.09 s | 8.35 s | 8.32 s | 8.73 s | 9.02 s | 8.92 s |
|  | connections in 120 s, both timeouts; closed | 0 and 8; code 1000 (8) | 0 and 13; code 1000 (12) | 1 and 1; none | 1 and 1; none | 1 and 1; none | 1 and 1; none | 1 and 1; none | 1 and 1; none |
|  | `LISTEN` received by the server, 300 s per step | 0 | 0 | 342,992 | 342,992 | 342,992 | 342,992 | 342,992 | 342,992 |
|  | server tick, at most | 2,468 ms | 64.2 ms | 62.6 ms | 66.1 ms | 92 ms | 65.5 ms | 57 ms | 56.9 ms |
| `changes` | `PATH_CHANGED`, 0.5 s apart | 8, injected | 8, injected | 8, injected | 8, injected | 8, injected | 8, injected | 8, injected | 8, emitted |
|  | readings after the connection: of `/`; of `/tracks`; others | 9; 0; 0 | 9; 0; 0 | 9; 0; 0 | 0; 4; 0 | 0; 3; 0 | 0; 3; 0 | 0; 3; 0 | 0; 3; 16 |
|  | readings at once, at most | 8 | 7 | 5 | 1 | 1 | 1 | 1 | 10 |
|  | server tick, at most | 6,645 ms | 134 ms | 94.3 ms | 63.5 ms | 61 ms | 53 ms | 76.9 ms | 56 ms |
|  | connections lost | 1 (code None) | 1 (code 1000) | 1 (code 1006) | 0 | 0 | 0 | 0 | 0 |
| `stall` | host thread during the connection's reading |  |  | 311 ms max; 4 over 150 ms | 345 ms max; 6 over 150 ms | 324 ms max; 3 over 150 ms | 114 ms max; 0 over 150 ms | 114 ms max; 0 over 150 ms | 121 ms max; 0 over 150 ms |
|  | its full collections |  |  | 138 to 236 ms (4) | 98.3 to 250 ms (6) | 46.4 to 241 ms (8) | none | none | none |
|  | host thread while `/tracks` is read, the tree held |  |  | 527 ms max; 3 over 150 ms | 611 ms max; 3 over 150 ms | 494 ms max; 3 over 150 ms | 530 ms max; 1 over 150 ms | 611 ms max; 1 over 150 ms | 112 ms max; 0 over 150 ms |
|  | its full collections |  |  | 285 to 505 ms (3) | 320 to 523 ms (3) | 302 to 493 ms (3) | 483 ms (1) | 504 ms (1) | none |
|  | 10 min connected, 1,000 values/s: host thread |  |  | 175 ms max; 1 over 150 ms | 111 ms max; 0 over 150 ms | 127 ms max; 0 over 150 ms | 112 ms max; 0 over 150 ms | 110 ms max; 0 over 150 ms | 470 ms max; 1 over 150 ms |
|  | its full collections |  |  | 0 | 0 | 0 | 0 | 0 | 1 |

Read with the table:

- `changes`, lot 6: the batches add 16 leaves, which the client read one
  by one on their `ATTRIBUTES_CHANGED`, outside the one-reading-at-a-time
  queue of `PATH_CHANGED`; hence 10 readings at once. Fixed after lot 6
  (`e0cd204`): with `37fc177`, the same scenario gives 2 readings of
  `/tracks`, one at a time, and none of a leaf.
- `stall` and `build`, lot 6: see below; the three figures that stood apart
  come back, and are explained.
- `build`, lot 6: one tick at rest took 6.4 ms (0.7 ms at most before); one
  run, not explained.
- `connect`, 0.4.0 and lot 1: the closings are the client's own (code 1000)
  at each frame over its queue; from lot 2 on it never closes for them.

## `stall` and `build`, three runs each, before and after the client fix

On mains power, 2026-11-16, Python 3.11.14, each run `build stall` with the
revision's own `src` and bench, one after the other: `fa7321f` (lot 6, the
reference above) from 12:49 to 13:32, then `37fc177` (an `ATTRIBUTES_CHANGED`
that carries the node is applied without reading it) from 13:40 to 14:13.
`fa7321f` was run four times: during the first run's 10 min connected, from
its 4th minute, the test suite ran on the same machine for 2 minutes; its
full collection came before that, at 3.7 s, and its figures are in line with
the others.

| Measure | fa7321f run 1 | fa7321f run 2 | fa7321f run 3 | fa7321f run 4 | 37fc177 run 1 | 37fc177 run 2 | 37fc177 run 3 |
| :- | -: | -: | -: | -: | -: | -: | -: |
| `build`: `add_*()`, 342,992 leaves | 4.24 s | 3.98 s | 3.96 s | 3.79 s | 3.93 s | 3.97 s | 3.95 s |
| first publication of the tree in the core | 4.8 s | 4.69 s | 4.69 s | 4.44 s | 4.58 s | 4.54 s | 4.53 s |
| republication after one leaf added | 2.96 s | 2.9 s | 2.93 s | 2.77 s | 2.82 s | 2.8 s | 2.83 s |
| `change()`, first publication | 0.62 s | 0.57 s | 0.6 s | 0.53 s | 0.54 s | 0.57 s | 0.54 s |
| `Server.frame_values()` given every value | 98.2 ms | 96.6 ms | 104 ms | 84.4 ms | 88.3 ms | 90.2 ms | 89.4 ms |
| `stall`: host thread during the connection's reading, at most | 126.5 ms | 114.1 ms | 128.8 ms | 117.7 ms | 127.5 ms | 125.9 ms | 132.9 ms |
| its full collections | none | none | none | none | none | none | none |
| `PATH_CHANGED` of the reading of `/tracks` | emitted | emitted | emitted | emitted | emitted | emitted | emitted |
| from the change asked to the tree given after the first HTTP reading that ends (`until_applied_s`) | 2.7 s | 2.6 s | 2.4 s | 2.5 s | 9.5 s | 9.7 s | 9.7 s |
| host thread meanwhile, at most | 115.8 ms | 114.8 ms | 118.4 ms | 115.7 ms | 464.4 ms | 487.5 ms | 463.9 ms |
| its full collections, at so many seconds from the change asked | none | none | none | none | 455.1 ms at 7.4 s | 454.9 ms at 7.5 s | 443.3 ms at 7.5 s |
| 10 min connected, 1,000 values/s: host thread, at most | 517.1 ms | 486 ms | 124.4 ms | 540 ms | 129.7 ms | 124.2 ms | 119.1 ms |
| its full collections, at so many seconds from the start of the 10 min | 458.1 ms at 3.7 s | 449.9 ms at 3.5 s | none | 448.4 ms at 3.4 s | none | none | none |

- **`/tracks` read again in 2.6 s, without a full collection** (lot 6): it
  comes back, 2.4 to 2.7 s, but it is not the reading of `/tracks`. The span
  runs from the change asked to the first tree the client gives after the
  first HTTP reading of a tree that *ends* (the bench records a reading when
  it ends). With `fa7321f`, the client also read the two leaves added; one of
  those readings ended first, and the tree given after it is the one timed.
  With `37fc177` it reads no leaf: the 9.5 to 9.7 s span from the change asked
  to the tree given after the reading of `/tracks` has ended, the server's
  change, the HTTP reading, its parsing and its application included. It has
  one full collection of 443 to 455 ms, 7.4 to 7.5 s after the change asked,
  as with the queued command before lot 6 (7.5 s and 483 to 504 ms).
- **A full collection of 441 ms while connected** (lot 6): it comes back in
  three runs of four, 448 to 458 ms, 3.4 to 3.7 s into the 10 min connected.
  It is in that same reading of `/tracks`, which ran past the bench's window.
  The 10 min start about 1 s after the end of that window (1 s of waiting,
  plus a few milliseconds not recorded), so it falls 2.7 + 1 + 3.7 = 7.4 s,
  2.6 + 1 + 3.5 = 7.1 s and 2.5 + 1 + 3.4 = 6.9 s after the change asked
  (each term rounded to 0.1 s), where `37fc177` has it at 7.4 to 7.5 s. With
  `37fc177`, nothing while connected: 119 to 130 ms at most, no full
  collection. The one run of `fa7321f` without it (run 3) did not have it in
  either window; not explained.
- **Is the reading of `/tracks` slower on `37fc177`?** Not known. The end of
  that reading was never recorded with `fa7321f`: the bench's window closes
  on the leaf readings, so there is no `fa7321f` figure to set against 9.5 to
  9.7 s. The only instant both revisions share is that full collection: 6.9
  to 7.4 s with `fa7321f`, worked out from two windows, against 7.4 to 7.5 s
  measured with `37fc177`. That is 0 to 0.6 s later, within the rounding of
  three terms and the unrecorded milliseconds, on three runs each; not
  proven either way. Settling it needs a `stall` run whose window waits for
  the reading of `/tracks` itself, on both revisions.
- **First publication in 4.67 s** (lot 6): it comes back, 4.44 to 4.8 s
  (`fa7321f`) and 4.53 to 4.58 s (`37fc177`), against 3.55 to 3.91 s up to lot 5.
  Lot 6 ends each publication with a `PATH_CHANGED` at the path common to
  every address added: on 342,992 addresses that computation alone takes
  0.70 s (0.84 s with the pages), which is the difference. Fixed in
  `3b22155`, below.

## `build` after the common path without a loop in Python

`3b22155` finds the path of the `PATH_CHANGED` from the least and the
greatest address, with no loop in Python over the paths: 0.026 s instead of
0.61 to 0.79 s on the 342,992 addresses and 27,337 pages of the bench, timed
alone. On mains power, 2026-11-16, Python 3.11.14, `build` only, three runs
one after the other from 15:40 to 15:41, with the revision's own `src` and
bench.

| Measure | 3b22155 run 1 | 3b22155 run 2 | 3b22155 run 3 |
| :- | -: | -: | -: |
| `add_*()`, 2,500 / 5,000 / 10,000 / 20,000 leaves | 0.02 / 0.05 / 0.09 / 0.2 s | 0.02 / 0.05 / 0.09 / 0.21 s | 0.02 / 0.05 / 0.09 / 0.19 s |
| growth | n^1.15 | n^1.22 | n^1.08 |
| `add_*()`, 342,992 leaves | 3.98 s | 4.07 s | 4.01 s |
| first publication of the tree in the core | 3.79 s | 3.84 s | 3.82 s |
| republication after one leaf added | 3.08 s | 3.08 s | 3.01 s |
| `change()`: first publication; one leaf added; one removed | 0.58 s; 0 ms; 0 ms | 0.58 s; 0 ms; 0 ms | 0.57 s; 0 ms; 0 ms |
| `Server.frame_values()` given every value | 90.2 ms | 94.5 ms | 90.8 ms |

The first publication is back at the level of lot 5 (3.77 s; 3.55 to 3.91 s
from 0.4.0 to lot 5), 0.7 to 0.8 s under `37fc177` (4.53 to 4.58 s). The
republication after one leaf added, 3.01 to 3.08 s, is above `37fc177`'s
2.80 to 2.83 s a few hours earlier and in the range of lots 1 to 5 (3.01 to
3.2 s); it computes the common path of one address and a few pages, which
the change does not touch; the difference is not explained.

The bench is run again for each change that touches these figures, and before
each release.

## The reading after `LISTEN` (0.6.0)

`python benches/large_tree.py listen_reads --passes 2`, 342,992 leaves, Apple M1
Max, Python 3.11.14, on mains, load 3.6 to 4.9, the code of 0.6.0 before its
version was raised (the JSON says 0.5.3). Times from the connection:

| Reading | Every `LISTEN` applied | Every answer held | Over the WebSocket | Server's tick p95, max | Host thread, max gap |
| :- | -: | -: | -: | -: | -: |
| off | 6.1 s | | | 18.0 ms, 73.9 ms | 359 ms (the full collection) |
| on | 8.8 s | 8.9 s | 342,992 | 23.2 ms, 54.8 ms | 107 ms |
| off | 5.6 s | | | 17.7 ms, 58.7 ms | 105 ms |
| on | 9.3 s | 9.5 s | 342,992 | 23.1 ms, 63.3 ms | 109 ms |

The reading makes the `LISTEN` of the whole tree 2.7 to 3.7 s longer here, one
text frame more each way per leaf. No reading went over HTTP.

## The window of readings (0.6.1)

The same command, the code of 0.6.1 before its version was raised (3e14f17)
and the tag v0.6.0, two runs of each alternated, on mains, load 2.7 to 5.7.
0.6.1 keeps 256 readings at most waiting for their answer, the next one going
as an answer comes. Times from the connection, reading on:

| Version | Every `LISTEN` applied | Every answer held | Over the WebSocket | Server's tick p95, max | Host thread, max gap |
| :- | -: | -: | -: | -: | -: |
| 0.6.0 | 8.9 to 9.2 s | 9.3 s | 342,992 | 23.0 to 23.4 ms, 53.7 to 72.9 ms | 109 to 224 ms |
| 0.6.1 | 5.6 to 5.7 s | 9.6 to 9.8 s | 342,992 | 18.1 to 18.2 ms, 53.0 to 63.5 ms | 134 to 232 ms |

Reading off, both versions: every `LISTEN` applied 5.6 to 6.1 s after the
connection. The `LISTEN` of the whole tree go as without the reading, the
readings end 0.3 to 0.5 s later than in 0.6.0, and the host thread's longest
gap is over 150 ms in three runs of four, against one in four. With the
readings held until the client's next tick (60 per second, 256 each), as at
982e25e, they ended after 22.6 to 22.7 s; the scenario did not wait for them
before f577686.

## The reading of the container (0.6.2)

The same command, the code of 0.6.2, two runs, load 4.8 to 5.0; 0.6.1 is the
table above, not run again that day. Past 256 leaves, 0.6.2 reads what it
listens to with one reading on the WebSocket and one `GET /`, here answered
304. Times from the connection, reading on:

| Version | Every `LISTEN` applied | Every answer held | Over the WebSocket | Server's tick p95, max | Host thread, max gap |
| :- | -: | -: | -: | -: | -: |
| 0.6.2 | 5.6 to 5.7 s | 14.0 to 14.1 s | 2 | 18.9 to 19.4 ms, 65.9 to 68.3 ms | 131 to 164 ms |

The values are applied 1,024 per tick, which takes 5.6 s of it for 342,992
leaves. In 0.6.1 they were applied as the answers came, along with the
`LISTEN`.

Two clients in one process on a device that changes 301 leaves at the first
`LISTEN`, one write every 200 ms, two runs each alternated: every changed value
held after 24.7 s, against 24.5 to 24.8 s in 0.6.1; a write reaches the other
client in 112 to 150 ms (p50 per 4 s) over the first 8 s in both versions, then
in 57 to 99 ms from 12 to 20 s, while the namespace is read again, against 39
to 46 ms; none is lost. In one run of 0.6.2, 21 writes of 38
between 4 and 12 s came to the client in the same tick as the next one, which
replaced them; the cause is not established.
