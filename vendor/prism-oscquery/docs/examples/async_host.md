# Example: a host with a thread and a model of its own

[`examples/async_host.py`](../../examples/async_host.py) serves a device whose
host owns its state and its thread, as a sequencer or a game engine does, with
the public API of the package only (a test fails if it uses a name that starts
with an underscore).

```
python examples/async_host.py
python examples/async_host.py --tracks 64 --http-port 7110 --seconds 60
```

```
serving async_host: 4 tracks, HTTP and WebSocket on 7110
track 4 added
track 4 renamed 5
track 5 removed
```

The host is a model of tracks, each with a `volume`, a `mute` and a `meter`,
that its own thread reads and changes 20 times per second (`TICK`). The server
never touches the model; the two threads meet through a queue.

## What it shows

- **What is listened to.** `on_listen()` tells the host when the first client
  listens to a meter and when the last one stops, whatever the way (`IGNORE`,
  disconnection, silence, removal). The host watches a meter only while it is
  listened to, as an application attaches a listener to one of its objects
  only when someone follows it.
- **Writes applied later.** `on_write(callback, defer=True)` hands each value
  a client writes to the host's thread, which applies it at its next tick by
  its own rule (a volume above `MAX_VOLUME`, 0.9, is held at it), then calls
  `applied(write, value)` with what it holds: the other clients get it; the
  writer gets it only if it differs from what it wrote.
- **The tree in bulk.** The tracks are declared in one `batch()`: one
  publication, whatever their number.
- **The tree changed while serving.** Every 5 s the script adds a track,
  renames it (`rename()`: its listeners follow it, without a new `LISTEN`),
  removes it (`remove()` of the container); each track is described with
  `describe()`. Clients get `PATH_ADDED`, `PATH_RENAMED`, `PATH_REMOVED`, then
  one `PATH_CHANGED` at the highest common path of the change.
- **Only what changed.** The host passes to `set()` only the meters that
  moved, with `after=` the number of the last write it applied, so that a
  value it read before a newer write is not sent over it.

Changes of the model made after `start()` go through `later()`, which runs
them on the host's thread at its next tick.

Tests: `tests/test_async_host.py`.
