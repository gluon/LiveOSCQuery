# Writes bench

`benches/writes.py` measures what a client writes with and without bundles:
a writer `OscQueryClient` sets every one of `--leaves` floats each tick for
`--seconds`; a watcher client, in a process of its own, listens to them through
the device and reads the latency of each value from the value itself (the
writer's `time.monotonic()` modulo 1000). It is not run by `pytest`.

```
python benches/writes.py                       # a Python device of its own, bundles off then on
python benches/writes.py --busy                # a thread of the writer's process holds the GIL 10 ms per frame
python benches/writes.py --host 127.0.0.1 --port 5678 --no-bundle-only
```

With `--port`, the device is one already running (Max, TouchDesigner): it
must publish `/bench/w/0` to `/bench/w/<leaves - 1>`, floats open to writing,
from 0 to 1000 or wider.

## Results

0.6.0, Apple M1 Max, Python 3.11, 128 leaves, 60 writes of each per second
(7,680 per second), 5 s, a Python device in its own process, load 3 to 4:

| | Bundles | Frames sent | Values at the watcher per second | p50 | p99 |
| :- | :- | -: | -: | -: | -: |
| | off | 32,256 | 6,277 | 18.0 ms | 38.8 ms |
| | on | 250 | 6,426 | 33.3 ms | 43.1 ms |
| `--busy` | off | 30,464 | 5,733 | 20.5 ms | 37.1 ms |
| `--busy` | on | 226 | 5,504 | 31.2 ms | 48.2 ms |

The watcher gets fewer values than the writer sends: the device applies the
last value of each address once per tick, and sends that one.
