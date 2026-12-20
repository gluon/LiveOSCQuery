# The frames of the specification, replayed against LiveServer

Gap 22 of the PRISM audit of 2026-12-11: no frame of the PRISM
OSCQuery specification had been replayed against this project's device, only
against the core it bundles. Asked by Julien Bayle in D-0170, 2026-12-19.

## What is replayed, and against what

- **The frames**: `spec/frames` of libossia PRISM at `196795ef486`, tag
  `spec/v1.3.0`, pinned in `tests/spec/` (`SPEC`, `SHA256SUMS`), taken from a
  local clone with the core's `update_frames.py`. 49 server frames, 30 client
  frames.
- **The runner**: the core's, `vendor/prism-oscquery/tests/spec/spec_replay.py`
  of prism-oscquery 0.6.3, used as it is. It plays the clients with plain
  sockets on the loopback and imports nothing of this project.
- **Under test**: `app/server.py`'s `LiveServer`, the device this project
  serves in Live, on real sockets: its tick, its HTTP answers and the
  readings it asks of Live, its deferred writes and `applied_write()`, its
  tree batches (`apply_tree()`: removed, renamed, added).
- **Standing in for Live**: `FakeLive` in `tests/live_frames.py`, not
  `app/live.py`. `LiveSide` serves only addresses of Live's object model, and
  a frame builds its own parameters (`/f`, `/mix/gain`). `FakeLive` keeps
  `LiveSide`'s side of the queue `to_live`, item by item (listen, write, call,
  read), drained every 5 ms as `app/main.py`'s pump does; the module's
  docstring says how. So what Live itself does (which properties it reports,
  when it applies a write) is not under test here; the benches in Live are.
- **How a frame's parameter becomes a leaf of LiveServer**: `f` and `i` a
  Float or an Int with the frame's `RANGE`, `T` and `F` a Toggle, `s` a Str,
  `ACCESS` 1 read only; an impulse (`I`) and a parameter a client may only
  write (`ACCESS` 2) are Live functions, `ACCESS` 2 without `VALUE`, as this
  project publishes them.
- **Client frames** are not replayed: this project serves; the clients it
  ships are the core's, whose own suite replays them.

## How to replay them

```
.venv/bin/python tools/spec_frames.py                  # one line per frame, about 20 s
.venv/bin/python tools/spec_frames.py --mutant echo    # a fault put in on purpose: some frame must fail
.venv/bin/python -m unittest tests.test_live_frames    # the same, in the suite
```

On the Mac, under the bench lock (`verrou.sh`), like the other tests: they
open sockets. A frame LiveServer is known to fail is in
`tests/spec/known_gaps.json` with the reason; the tool and the test fail if
any other frame fails, or if a listed one passes.

## Results

On the Mac, 2026-12-20 at 19:18, commit `730616e`, under the bench lock
(`verrou.sh`, class mesure, held 19:18 to 19:20): the whole unit suite, 197
tests OK in 29.8 s; then `tools/spec_frames.py` on the 49 server frames, then
once per mutant. The same figures on a development machine (Linux) before.

| Run | Pass | Fail | Not applicable | Manual | Not as `known_gaps.json` expects |
| :- | -: | -: | -: | -: | :- |
| LiveServer as it is | 39 | 2 | 4 | 4 | none |
| mutant `echo` | 36 | 5 | 4 | 4 | r01-no-echo-udp, r01-no-echo-websocket, r02-no-crossing-no-answer |
| mutant `rename` | 38 | 3 | 4 | 4 | r06-rename-keeps-listeners |
| mutant `never-read` | 38 | 3 | 4 | 4 | r14-boolean |
| mutant `stale` | 38 | 3 | 4 | 4 | r12-local-change-and-received-value |

Each fault put in on purpose makes at least one frame fail that passes
without it. The two failing frames are the known gaps below, and only they.

## The two frames LiveServer fails

Both come from publishing an impulse as a Live function:

- `r11-impulses-are-not-merged`: two impulses a client sends in one bundle
  reach Live as two calls (steps 1 to 6 pass). Step 7 asks the host to fire
  the impulse towards the clients: Live's functions never do, and LiveServer
  has no way to.
- `r15-impulse-value`: `?VALUE` of an impulse answers 204, as for every
  write-only leaf (`r05-write-only-value-query` passes), not 200 with `{}` or
  a null `VALUE`.

Whether to keep this, or to publish Live's functions without arguments as
impulses with `ACCESS` 3, is Julien Bayle's decision
([../decisions.md](../decisions.md)).

## Not applicable, and manual

- `r03-in-hand` needs `host.touch`: Live does not tell a script that a user
  holds a control, and LiveServer has nothing for it.
- `r17-write-drops-the-held-value`, `r17-write-keeps-the-interval` need
  `host.interval`: LiveServer sends at its tick, with no interval a client
  sets.
- `r08-former-names`: no step applies, since LiveServer declares
  `PRISM_CONNECTIONS`.
- `r10a` to `r10d`, mDNS: manual frames, for no runner. The announcement and
  discovery by name are proven in Live by the phase 1 and phase 3 benches.

Steps left out by the frames' own conditions on `EXTENSIONS` (`TAGS`,
`HTML`, `UNIT`) are listed on each frame's line.
