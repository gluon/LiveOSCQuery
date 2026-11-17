# Phase 3, hardening: results

Live 12.4.6, its Python 3.11.6, macOS 15.7.7, Apple M1 Max, 2026-11-13. The
bench is `bench/phase3.py`; Live's state is read on Live's thread through
`tools/live.py exec`. The unit tests of `tests/` run without Live
(`.venv/bin/python -m unittest discover tests`, 28 tests).

Two sets: the base set, Live's default set with an instrument rack, a drum
kit, five audio effects and a clip (about 27,000 leaves); the load set, the
base set plus 64 MIDI tracks of 8 devices built through the address space
(25,534 containers, 340,414 leaves). Unless said otherwise, no other client
was connected: the Max patch whose ossia client was connected to the device
during the first measurements was closed, then Max quit (see
Interoperability).

Before: the code of phase 2 (`b408769`, the branch's start). After: this
branch.

## The base set, built once

The base set of the figures above was never saved, so a later run could not be
compared with them. Build it once, by hand, and save it; every bench run after
that measures the same set, and says which file it measured.

Save it at:

```
~/Music/Ableton/LiveOSCQuery-benches/phase3-base-set.als
```

Live puts a new set in a project folder of its own, so the file may land at
`~/Music/Ableton/LiveOSCQuery-benches/phase3-base-set Project/phase3-base-set.als`.
Either is fine: what matters is that the set is saved and that the path is
given to the scripts that take one (`SET=`). `tools/step2_benches.sh` reads
the path from Live itself and prints it, so the figures carry it.

1. In Live, **File > New Live Set**. It opens with two MIDI tracks and two
   audio tracks.
2. On the first MIDI track, drop an **instrument rack**: Browser,
   Instruments, Instrument Rack. Leave it as it comes.
3. On the second MIDI track, drop a **drum kit**: Browser, Drums, Drum Rack,
   and one of the kits (the figures above were taken with a Core Library kit).
   This is the track the drum chain checks use, so it must be the second one.
4. On the first audio track, drop **five audio effects**, one after another:
   any five, each left at its defaults (the figures were taken with a plain
   chain of five).
5. On the first MIDI track, in Session view, record or draw **one MIDI clip**
   in the first clip slot. Any length, any notes: one clip is what the clip
   and clip-slot checks need.
6. **File > Save Live Set As**, make the folder `LiveOSCQuery-benches` under
   `~/Music/Ableton`, and name the set `phase3-base-set`.
7. Check what it publishes, with LiveOSCQuery selected as a Control Surface:

   ```
   tools/count_published.py
   ```

   It should be of the order of 27,000 leaves. Below 10,000,
   `tools/step2_benches.sh` refuses to run: a set that small is not this one,
   and its figures would compare with nothing.

A set built this way is not identical to the one of 2026-11-13, since the
devices and the kit are chosen by hand. Record in the run which kit and which
effects were used, so the next run can be built the same way.

## Criteria

| Criterion | Result | Evidence |
| :- | :- | :- |
| Echo: dragging `/tempo` at 60 Hz, the writer receives no value older than its last write | proven | 0 values for `/tempo` received by the writer over 300 writes |
| Echo: a second listening client receives every change, in order | proven | 226 of the 226 changes the server made, in order, the last one the last written; at 20 Hz, 100 of 100 |
| Echo: a write of 1200 brings 999 back to the writer | proven | the writer receives 999, the other client 999, Live holds 999 |
| Functions that only return a value answer 404 | proven | 404 on an object of each class present: Song (5), Clip (7), Sample (3), SimplerDevice (1), DeviceParameter (1), WavetableDevice (2); no MaxDevice or PluginDevice was in the sets |
| Every published function with required arguments has a `DESCRIPTION` written here, a test fails if one is missing | proven | 367 of 367 in the base set, 2,044 of 2,044 in the load set; `tests/test_functions.py` fails when one is taken out of `app/descriptions.py` |
| No method carries a Live docstring | proven | 0 in both sets; no property carries a `DESCRIPTION` |
| Tree size before and after the change of `DESCRIPTION`, bytes and seconds | measured | below |
| Stall: Live's tick at or under 150 ms during a full read of the load set | proven | 110 to 127 ms at most over 10 reads |
| Memory: four operations, three cycles each | proven, Live's part identified | below |
| No listener left after `LISTEN` then `IGNORE` of everything, after the last client's disconnection, after a reload | proven | 0 of 126,814 value listeners still attached in each case; below |
| Polling: delay with 1,000 polled properties listened, at most 300 ms at p95 | proven | 238 ms at p95 |
| Polling: delay with all of them | measured | 6.2 s p50, 8.2 s p95, for 138,126 |
| Network change: reachable, announced again in less than 10 s, one line per event in Log.txt | proven by simulation inside Live; not proven on a real change | 3.80 to 3.95 s; 3 lines per event, no traceback; Network change below |
| The phase 1 and phase 2 benches pass again on the final code | proven | phase 1: 8 of 8; phase 2 structure and load pass; properties 4,764 of 4,772 reported back at a 2.0 s wait, the 8 others the scenes' tempo, as in phase 2; below |
| The README lists the deviations and the status | done | README, Deviations and extensions, Status |

## Echo

`bench/phase3.py echo`, in the base set, the two clients being
prism-oscquery's, found by name, both listening to every leaf.

| Check | Result |
| :- | :- |
| The writer drags `/tempo` at 60 Hz, 300 values | it receives 0 values for `/tempo` |
| The other client, same drag | 226 values: the 226 changes the server made (one per server tick that held a write), in order, the last one the last written |
| The same at 20 Hz, 100 values | writer 0; other client 100 of 100, in order |
| A raw client writes 1200 to `/tempo` | it receives 999, the other client 999; Live's tempo is 999 |
| A raw client writes 5 to `/signature_denominator` | Live holds 8; the writer receives 8 |

At 60 Hz the server applies the last value of each of its ticks, as the core
does: 300 writes made 226 changes, and every change reached the other client.
The same rule is checked without Live in `tests/test_tree_json.py`.

## Tree size and stall, on the load set

| Measure | Before | After |
| :- | :- | :- |
| Leaves | 338,043 | 340,414 (functions that only return a value gone; the set was built again) |
| `GET /`, bytes | 86.9 MB, of which 30.5 MB of `DESCRIPTION` text | 47.4 MB, of which 0.1 MB of `DESCRIPTION` text |
| `GET /`, seconds | 4.56, 4.95, 4.97 | 2.82 to 3.06 over 10 reads |
| Live's tick during the read, at most | 623 to 685 ms | 110 to 127 ms over 10 reads |
| The server's tick during the read, at most | 3.6 to 4.0 s | 170 to 200 ms |
| Live's thread reading the 265,012 values | 564 to 621 ms | 552 to 619 ms, over 57 to 63 ticks |

The weight went with the `DESCRIPTION` of every method (the text and its
key), the functions no longer published, and the JSON written without spaces.

What held Live, measured: one `json.dumps` of the whole tree, about 0.5 s
with the GIL; and full collections of Python's garbage collector, which hold
the GIL for as long as they walk: 455 ms over the 1.23 million objects the
tree made, one or more per leaf. The JSON is now written from each leaf's
ready members, 4,000 leaves at a time. And the tree no longer makes objects
per leaf: on the server a leaf is the number of its shape in a table, on
Live's side there is one node per Live object. With the load set, the
collector tracks 194,000 objects instead of 2.3 million, of which 129,000
are there without this script, and a full collection takes 31 to 34 ms.

`gc.freeze()` was tried first and is not used: it acts on Live's whole
interpreter, and three cycles of building and deleting the load set left 3.8
million Python blocks allocated instead of 0.7 million, freed only by
`gc.unfreeze()` (`docs/decisions.md`).

## Memory

Each operation three times, Live's memory recorded before and after each
cycle, after a collection, when no HTTP answer is under way:

- resident memory (RSS), as `ps` gives it;
- the physical footprint, what macOS counts for the process (Activity
  Monitor), from `footprint`;
- of it, Python's small-object arenas (untagged VM_ALLOCATE) and malloc's
  memory in use; and malloc's memory freed but still resident, which RSS
  counts and the footprint does not;
- Python's allocated blocks without the bench's measurement buffers, the
  objects the collector tracks, and how many are frozen.

| Operation × 3, set | Python blocks | Tracked objects | Frozen | Footprint | RSS | Freed but resident |
| :- | :- | :- | -: | :- | :- | :- |
| Reloading the app, base set | 491,681 → 486,795 | 129,781 → 128,927 | 0 | 1,779 → 1,751 MB | 7,430 → 7,347 MB | 5,874 → 5,818 MB |
| `LISTEN` on every leaf, then `IGNORE`, load set | 1,356,162 → 1,356,915 | 193,523 → 193,713 | 0 | 2,333 → 2,330 MB | 7,728 → 7,733 MB | 5,618 → 5,627 MB |
| A full read, load set | 1,355,810 → 1,356,150 | 193,554 → 193,523 | 0 | 2,333 → 2,333 MB | 7,728 → 7,728 MB | 5,618 → 5,618 MB |
| Building then deleting the load set, through the address space | 486,821 → 491,059 | 128,927 → 129,269 | 0 | 1,751 → 1,758 MB | 7,347 → 8,251 MB | 5,818 → 6,716 MB |
| The same tracks made and deleted on Live's thread, no tree published (step 1) | 409,161 → 410,897 | 120,884 → 121,297 | 0 | 1,715 → 1,725 MB | 8,165 → 8,642 MB | 6,674 → 7,141 MB |

What the script holds is flat: Python's blocks and tracked objects come back
to their level at every cycle (the drift of about 1,000 blocks per cycle is
also there without the tree), nothing is frozen, and the footprint moves by
less than 0.5 %.

Live's resident memory rises when tracks are built and deleted: 898 MB over
three cycles through the address space, 467 MB over three cycles without any
tree published. In both cases the rise is malloc's memory freed but kept
resident (`footprint`'s reclaimable column grows by the same amount: 898 and
467 MB), not memory in use, and the footprint does not grow. Live's own
allocations, made and freed while devices are created and deleted, leave
that memory with malloc; the script's, while it publishes the tree of those
devices and drops it, do the same. macOS takes such pages back under memory
pressure; neither Live nor the script holds them.

## Listeners left

`bench/phase3.py listeners`, on the load set: a raw client sends `LISTEN` on
each of the 340,414 leaves. While everything is listened, the bench takes on
Live's thread every (object, property, callback) the script added to Live,
then asks Live `<property>_has_listener(callback)` for each.

| After | Value listeners added | Still attached | Structure listeners of that app |
| :- | -: | -: | :- |
| (while listened) | 126,814 | 126,814 | 2,835 |
| `IGNORE` of every leaf | 126,814 | 0 | 2,835 attached, as by principle |
| the last client's disconnection | 126,814 | 0 | 2,835 attached |
| a reload | 126,814 | 0 | 2,835 of the old app, 0 attached; the new app added its own 2,833 |

138,126 more properties were polled, which adds no listener to Live.

## Polling

A polled property, a clip view's `grid_is_triplet`, is set on Live's thread,
which dates the change; a raw client that listens dates its arrival, on the
same machine's clock. Polling runs at Live's 100 ms tick, 4 ms of work per
tick, round robin.

| Polled properties listened | Delay p50 | p95 | max | One round of polling |
| :- | -: | -: | -: | -: |
| 1,000 (load set) | 130 ms | 238 ms | 344 ms | 100 ms p50 |
| all 138,126 of the load set | 6.2 s | 8.2 s | 9.5 s | 6.7 s p50 |
| all 10,382 of the base set | 316 ms | 515 ms | 537 ms | 403 ms p50 |

The delay of a property follows one round over everything polled. A client
that listens to every leaf of the load set waits seconds for what Live cannot
observe (a device's `is_active`, a parameter's `min`, a clip's `length`).
Proposal: poll what a client listens to often first, or let a client ask for
a polling period per address; not done here.

## Connections a client leaves

`bench/phase3.py connections`: the client opens a connection, does what the
case says, then keeps its socket open and reads nothing; the server's side is
watched with `lsof`.

| Case, in Live, base set | Closed by the server after |
| :- | -: |
| TCP connection opened, nothing sent | 10.1 s |
| HTTP query answered and read, socket never closed | 1.3 s |
| HTTP query for the full tree (4.4 MB), answer never read | 10.1 s |
| WebSocket opened, then silent (no pong, nothing read) | 16.3 s |

A connection whose client has gone is closed within 16.3 s. The bounds come
from the core's settings: websockets' 10 s to open a connection, answer
included (`open_timeout`, which the core leaves at its default), its close
after an HTTP answer, and the core's ping every 5 s with a drop after 15 s of
silence.

The 10 s bound also cuts a slow reader: against a server holding a tree of
46.6 MB, a client reading at about 1 MB/s received 10.3 MB, then the
connection was closed. On the load set a client must receive 47 MB within
about 7 s, once the values are read. Proposal: raise `open_timeout` for HTTP
answers in the core, or serve the tree in parts (each container on its own
query); not done here, since the core is not modified.

## Interoperability: Max's ossia client

A Max patch with an ossia client, standalone Max on the same machine, was
connected to the device during the first measurements, not planned. It
listens to nothing. Seen in Log.txt and `?PEERS`:

- At every `PATH_CHANGED` it reads the changed path again, as the proposal
  asks (l. 158): `/tracks`, at each track added to the load set. While the
  set was built, 478 readings were asked of Live's thread and 384 were still
  queued at the end; a full read was then cut by the 10 s bound above. Since
  then readings for the same target are shared, a reading nobody waits for
  any more is dropped, and a query waits for Live 5 s at most.
- On the load set's tree it loops: it connects its WebSocket, reads the full
  tree, and disconnects about 3 s later, every 5 s or so. With it, 10 full
  reads took 4 to 5.9 s instead of 2.8 to 3.1 s, and Live's tick reached 150,
  152 and 174 ms on three of them: two reads of 47 MB at once.
- `lsof` showed 14 TCP connections established at once between Max and
  Live's port.

Those connections come from the client's pattern, not from connections the
server leaves open. The server closes every connection a client leaves
within 16.3 s (above), and closed each WebSocket Max dropped at once
(Log.txt). The pattern, reproduced by `bench/phase3.py build --reader`: a
client that, at every `PATH_CHANGED`, opens a new HTTP connection to read
the changed path again, while the readings it asked before are still being
answered. Building the load set with it:

| Measure | Result |
| :- | :- |
| `PATH_CHANGED` received, readings of `/tracks` asked | 69, 69 |
| Readings under way at once, at most | 9 |
| TCP connections the server held at once, at most | 10 |
| Seconds per reading | 3.0 p50, 6.1 p95, 8.7 at most; up to 23 MB each |
| Readings cut by the 10 s bound | 2 |
| Readings of Live's values that took the 5 s bound (answered with the last values known) | 25, 24 of them then dropped on Live's thread |

Each reading of `/tracks` holds a connection for the seconds it takes to
read Live's values and send megabytes; at the rate tracks are added, they
pile up. Whether ossia closes a connection it no longer waits for was not
observed: Max has been quit. Proposals: a client should not read a large
path again while its last reading of it is under way; on the server, queries
for the same path are already shared, and their answer could be too.

## Phase 1 and phase 2 benches, on the final code

On the base set, no other client connected.

- `bench/phase1.py`: the 8 criteria of phase 1 proven again (discovery by
  name, address space readable, `LISTEN /tempo` then a write, a second
  client receives every change, no value without `LISTEN`, the tempo
  listener added and removed in Log.txt, latency measured, no freeze and no
  exception).
- `bench/phase2.py structure`: a track created, then deleted, then moved,
  from prism-oscquery's client following the device by name:
  `PATH_ADDED`/`PATH_CHANGED`, 246 leaves under the new track in the server,
  the model and the client; `PATH_REMOVED`, no leaf left in the client,
  `GET` 404; the moves as `PATH_RENAMED`, the moved track found by its
  identity in Live.
- `bench/phase2.py load`: 64 tracks of 8 devices built in 61.5 s; 340,414
  leaves; the full tree read in 3.1 s, 47.4 MB (phase 2: 86.9 MB); Live's
  tick at most 121 ms during the read; everything listened in 11.3 s, 125,611
  Live listeners and 136,813 polled properties; every listener removed in
  4.2 s; the load set deleted, the 4 tracks left are the base set's.
- `bench/phase2.py properties --wait 2.0`, the whole tree: 5,216 writable
  properties; 4,818 changed Live (2,627 as written, 2,191 adjusted by Live),
  398 unchanged, for the reasons Live gives in Log.txt and phase 2 lists
  (a disabled parameter, a variation index out of range, a rack without two
  chains, a routing not among the available ones...); 4,764 of 4,772
  listened properties reported back. The 8 not reported are the scenes'
  `tempo`, set back to -1 on Live's thread, for which Live does not call the
  listener, as in phase 2. No parameter is among them, where phase 2 left
  22 quantized ones not reported.

With a wait of 0.5 s, the bench's default until now, fewer are reported
back: 3,743 of 4,185 on a first run. On the seven chains of the drum kit,
1,531 of 1,536 at 0.7 s and 1,536 of 1,536 at 2.0 s. What the writing client
receives after the original value is set back on Live's thread, in that
2.0 s run: the restored value once (1,298), twice (52), or its own written
value first, then the restored value twice (12). In the 0.7 s run, the 5
missing ones had received the restored value, then their own written value,
when the check came. So no report is lost: the writer's own older value can
come late, around the restored one, and the restored value is the last at
2.0 s. Where the late value comes from is not traced; it is consistent with
prism-oscquery's client reading a value again with `?VALUE` when one it
receives differs from what it wrote, the answer arriving after Live's report
of the restore. The bench checks the last value received, so it now waits
2.0 s by default (docs/decisions.md).

## Network change

The criterion: after the machine's network changes (an interface cut then
restored, an IP address that changes), the server stays reachable, is
announced again on the new address in less than 10 s, and Log.txt keeps one
line per event, not a traceback per packet.

What happened, before the criterion: this machine changed address twice
(between the night and the morning, and again during the morning). Each
time, zeroconf failed to send from the address that was gone, and Log.txt
received one warning with its traceback: `[Errno 49] Can't assign requested
address`, at 09:15:42 in the Live instance of the night and at 12:05:10 in
the one of the morning, once each, not repeated. After the second change,
the device stayed announced on the address that was gone: a browse of
`_oscjson._tcp` found no service, and prism-oscquery's client, following the
device by name, never connected. The server answered all the time on the
loopback address and, once the new address existed, on it: it listens on
every interface.

What is done: the server reads the network interfaces every 2 s and, when
the addresses change, announces the device again on the new ones; the
core's announcer first withdraws the old announcement. A record of zeroconf,
websockets or asyncio that carries an exception is one line in Log.txt,
without its traceback (`tests/test_logs.py`).

Proven by simulation inside Live (`bench/phase3.py network --simulate`): the
server is made to read, once, the addresses with one more interface, then
the real ones again. Five times:

| Measure | Result |
| :- | :- |
| From the change to `announcement: announced LiveOSCQuery` in Log.txt | 3.80 to 3.95 s |
| Announcements per run | 2: one for the change, one for the way back |
| Lines added to Log.txt per run | 6: for each of the two changes, `network interfaces changed (...): announcing again`, `announcement: withdrawn LiveOSCQuery`, `announcement: announced LiveOSCQuery`; no traceback |
| Found over mDNS by a zeroconf browser afterwards | yes |

In the second run an outside client, from this machine's network address,
listened to 17 properties of the song and then ignored them; its 17 lines
were left out of the count above. It was not one of the benches.

Not proven here: a real change of network. The machine's network was not
cut, as other work depended on it. The check by hand is
`docs/checks/network.md`, for the next real change of network or a Wi-Fi
cut when nothing else runs. The simulation does not cover what zeroconf does
with a socket whose address is gone, nor the delay of the system before the
new address exists.
