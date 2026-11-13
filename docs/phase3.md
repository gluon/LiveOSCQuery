# Phase 3, hardening: results

Live 12.4.6, its Python 3.11.6, macOS 15.7.7, Apple M1 Max, 2026-11-13. The
bench is `bench/phase3.py`; Live's state is read on Live's thread through
`tools/live.py exec`. The unit tests of `tests/` run without Live.

This page is filled as each criterion is measured. The measurements of this
first part were taken while another OSCQuery client of this machine, a Max
patch with an ossia client, was connected to the device: see Interoperability.
They are being taken again without it.

## Echo

`bench/phase3.py echo`, in a set of 26,812 leaves, the two clients being
prism-oscquery's, found by name, both listening to every leaf.

| Check | Result |
| :- | :- |
| The writer drags `/tempo` at 60 Hz, 300 values | it receives 0 values for `/tempo`; none older than its last write |
| The other client, same drag | 226 values, which are the 226 changes the server made (one per server tick that held a write), in order, the last one the last written |
| The same at 20 Hz, 100 values | writer 0; other client 100 of 100, in order |
| A raw client writes 1200 to `/tempo` | it receives 999; the other client receives 999; Live's tempo is 999 |
| A raw client writes 5 to `/signature_denominator` | Live holds 8; the writer receives 8 |

At 60 Hz the server applies the last value of each of its ticks, as the core
does: 300 writes made 226 changes. Every change reached the other client.

## Functions

`bench/phase3.py functions`, in the 26,812-leaf set and in the load set.

- The functions that only return a value answer 404, checked on an object of
  each class present: Song (5), Clip (7), Sample (3), SimplerDevice (1),
  DeviceParameter (1), WavetableDevice (2). No MaxDevice or PluginDevice was in
  the sets.
- Every published function with required arguments carries a description of
  `app/descriptions.py`: 367 of 367 in the first set, 2,044 of 2,044 in the
  load set. `tests/test_functions.py` fails when one is missing.
- No method carries a Live docstring; no property carries a `DESCRIPTION`.

## Tree size and stall, on the load set

64 tracks of 8 devices built through the address space. Before: the code of
phase 2 (`b408769`). After: this branch.

| Measure | Before | After |
| :- | :- | :- |
| Leaves | 338,043 | 316,042 (22,001 functions that only return a value are gone) |
| `GET /`, bytes | 86.9 MB, 30.5 MB of it `DESCRIPTION` text | 43.4 MB, 0.1 MB of it `DESCRIPTION` text |
| `GET /`, seconds | 4.56, 4.95, 4.97 | 2.19 to 2.71 over 6 reads |
| Live's tick during the read, at most | 623 to 685 ms | 115 to 127 ms over 6 reads |
| The server's tick during the read, at most | 3.6 to 4.0 s | 211 to 270 ms |

The weight went with the `DESCRIPTION` of every method (the text and its
key), the functions no longer published, and the JSON written without spaces.

What held Live: one `json.dumps` of the whole tree, about 0.5 s with the GIL,
and full collections of Python's garbage collector over the tree's objects,
455 ms measured for 1.23 million tracked objects.

## Polling

A polled property, a clip view's `grid_is_triplet`, is set on Live's thread,
which dates the change; a raw client that listens dates its arrival.

| Polled properties listened | Delay, p50 | p95 | max | One round of polling |
| :- | -: | -: | -: | -: |
| 1,000 (in the 26,812-leaf set) | 118 ms | 223 ms | 240 ms | one Live tick |
| all 10,382 of that set | 316 ms | 515 ms | 537 ms | 403 ms p50 |
| all 128,585 of the load set | 2.4 s | 3.6 s | 3.6 s | 3.0 s p50 |

## Memory

Being measured again without the other client.

## Interoperability: Max's ossia client

Found in Log.txt and in `?PEERS` (`max_client_…`), not planned:

- At every `PATH_CHANGED` it reads the changed path again, as the proposal
  asks (l. 158): `/tracks`, at each track added to the load set. While the
  set was built, 478 readings were asked of Live's thread and 384 were still
  queued at the end; a full read was then cut by websockets' 10 s opening
  timeout. Since then readings for the same target are shared, a reading
  nobody waits for is dropped, and a query waits for Live 5 s at most.
- On the load set's tree it loops: it connects, reads the full tree, and
  disconnects about 3 s later, every 5 s or so. The measurements above on the
  load set include that background.
