# Performance

Measured inside Live 12.4.16, on an Apple M1 Max, macOS 15.7.7, on mains
power, with the bundled library at 0.6.3 as server and client: the device
served from the Remote Script and a **Python client** on the same machine,
no other client connected, 2026-12-20, every bench of
`docs/checks/before-0.1.0.md`, section 2, passed (the JSON of each in
`bench/out/`, stamped `20261220`). The method, the earlier figures and what
was not proven are in `docs/phase1.md`, `docs/phase2.md` and
`docs/phase3.md`. The previous series, on 0.5.3 on 2026-11-21, was taken
before the common schema was served beside the object model: the tree holds
more leaves now, so a full reading and `LISTEN` on everything cost more.

The saved base set of the benches, a default set with an instrument rack, a
drum kit, five audio effects and a clip, 31,487 leaves, 31,265 of them under
`/live` (`docs/phase1.md`, `docs/phase3.md`):

| | |
| :- | -: |
| Found by name and connected | 1.37 s |
| A client's write to the value set in Live | 8.3 ms p50, 21.4 ms p95, 31.5 ms at most |
| Live's own tick while the device is served | 100.1 ms p50, 112.0 ms at most |
| The server's tick | 19.4 ms p50, 32.7 ms p95 |
| `GET /`, the whole tree | 5.6 MB in 0.34 to 0.36 s |

The median of a write's way into Live was 1.1 to 2.0 ms on the runs of
2026-11-21 to 2026-12-18; on this run, 8.3 ms, all of it before the write
leaves the server's tick (6.8 ms at the median), the 95th percentile and the
maximum unchanged. One run: not explained.

The base set plus 64 tracks of 8 devices, 25,975 containers and 368,962
leaves (`docs/phase2.md`):

| | |
| :- | -: |
| `GET /`, the whole tree | 54.5 MB in 3.47 s, then 3.44 s |
| Live's tick during that read | 100 ms p50, 116 ms at most |
| `LISTEN` on every leaf, from the Python client | connected in 11.9 s, everything listened 30.1 s from the start: 128,875 Live listeners, 140,617 properties polled |
| Live's CPU, before, then everything listened | 102 %, then 105 % |
| Every Live listener removed after the client closed | 6.3 s |

On 0.5.3: `GET /` 48.5 MB in 2.94 s on 346,276 leaves; connected in 11.3 s,
everything listened in 24.5 s; the listeners removed in 3.4 s.

Not proven on 0.6.3: a second listening client receiving every change of a
client's drag (94 values for 300 writes at 60 Hz, none out of order, the last
one the last written; 99 on 0.5.3); a client that reads `/tracks` again at
every structure change while the 64 tracks are built (80 readings of 144 not
answered within its 30 s; 38 of 72 on 0.5.3). Not measured on the 64-track
set in this run: one round of polling, the listeners left after a client
goes, and 10 reads in a row under Live's 150 ms. On 0.4.0, in Live 12.4.6, a
round of polling 139,758 properties of that set took 9.1 s.
