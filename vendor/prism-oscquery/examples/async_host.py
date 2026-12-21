# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A device whose host has a thread and a model of its own, served with the
public API of prism-oscquery only.

    python async_host.py
    python async_host.py --tracks 64 --http-port 7110 --seconds 60

The host stands for an application such as a sequencer: a model of tracks,
each with a volume, a mute and a meter, that its own thread reads and changes
TICK times per second, and that the server must not touch. What it shows:

- what is listened to: the host watches a meter of its model only while a
  client listens to it (on_listen), as an application attaches a listener to
  an object only when someone follows it;
- writes applied later: a value a client writes goes to the host's thread
  (on_write with defer), which applies it at its next tick, by its own rule
  (a volume above MAX_VOLUME is held at it), then says what it holds
  (applied): the other clients get it, the writer only if it differs;
- the tree in bulk: the tracks are declared in one batch();
- the tree changed while serving: a track added, removed, renamed (its
  listeners follow it), a container described;
- only what changed: the host passes to set() the meters that moved, with the
  number of the last write it applied (after=), so that a value it read
  before a newer write is not sent over it.
"""

from __future__ import annotations

import argparse
import math
import queue
import threading
import time

from prism_oscquery.net import OscQueryServer

TICK = 20                   # the host's ticks per second
MAX_VOLUME = 0.9            # the host's own rule for a volume
TRACK = ("volume", "mute", "meter")


class AsyncHost:
    """A model of tracks on a thread of its own, served by `server`."""

    def __init__(self, server: OscQueryServer, tracks: int = 4):
        self.server = server
        self.model = {}             # address -> value: the host's own state
        self.watched = set()        # meters the host follows, because a client listens to them
        self.applied_writes = []    # (address, value written, value held), for the curious
        self.todo = queue.SimpleQueue()     # what the server's thread hands to the host's
        self.last_write = 0         # number of the last write applied
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="host")
        server.on_listen(lambda address, on, count, why: self.todo.put(("listen", address, on)))
        server.on_write(lambda write: self.todo.put(("write", write)), defer=True)
        with server.batch():                                    # the whole model, published at once
            for i in range(tracks):
                self.add_track(i)

    # -- the model: before start(), on any thread; after it, on the host's (later()) --

    def add_track(self, i: int) -> None:
        base = f"/tracks/{i}"
        self.model.update({f"{base}/volume": 0.8, f"{base}/mute": False, f"{base}/meter": 0.0})
        self.server.add_float(f"{base}/volume", 0.8, 0.0, 1.0, clip="both", description="Volume")
        self.server.add_bool(f"{base}/mute", False, description="Mute")
        self.server.add_float(f"{base}/meter", 0.0, 0.0, 1.0, readonly=True, description="Output level")
        self.server.describe(base, f"Track {i + 1}")

    def remove_track(self, i: int) -> None:
        base = f"/tracks/{i}"
        for name in TRACK:
            self.model.pop(f"{base}/{name}", None)
            self.watched.discard(f"{base}/{name}")
        self.server.remove(base)

    def rename_track(self, old: int, new: int) -> None:
        a, b = f"/tracks/{old}", f"/tracks/{new}"
        for name in TRACK:
            if f"{a}/{name}" in self.model:
                self.model[f"{b}/{name}"] = self.model.pop(f"{a}/{name}")
            if f"{a}/{name}" in self.watched:
                self.watched.discard(f"{a}/{name}")
                self.watched.add(f"{b}/{name}")
        self.server.rename(a, b)

    # -- the host's thread -------------------------------------------------------------

    def later(self, change) -> None:
        """Run `change()` on the host's thread, at its next tick."""
        self.todo.put(("call", change))

    def start(self) -> "AsyncHost":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.stopping.set()
        self.thread.join(2)

    def run(self) -> None:
        start = time.monotonic()
        while not self.stopping.wait(1 / TICK):
            self.tick(time.monotonic() - start)

    def tick(self, t: float) -> None:
        while True:
            try:
                item = self.todo.get_nowait()
            except queue.Empty:
                break
            if item[0] == "listen":
                _, address, on = item
                if address.endswith("/meter"):
                    (self.watched.add if on else self.watched.discard)(address)
            elif item[0] == "write":
                self.apply(item[1])
            else:
                item[1]()                            # a change of the model, made on this thread
        for address in list(self.watched):           # only the meters followed, only if they moved
            track = int(address.split("/")[2])
            level = round(0.5 + 0.5 * math.sin(t * 2 + track), 2)
            if self.model.get(address) != level:
                self.model[address] = level
                self.server.set(address, level, after=self.last_write)

    def apply(self, write) -> None:
        if write.address not in self.model:
            return                                   # the track went meanwhile
        value = write.values[0]
        if write.address.endswith("/volume"):
            value = min(value, MAX_VOLUME)
        self.model[write.address] = value
        self.last_write = write.number
        self.applied_writes.append((write.address, write.values[0], value))
        self.server.applied(write, value)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default="async_host")
    parser.add_argument("--tracks", type=int, default=4)
    parser.add_argument("--http-port", type=int, default=7110, help="HTTP and WebSocket; 0 takes a free port")
    parser.add_argument("--osc-port", type=int, default=7111, help="OSC over UDP; 0 takes a free port")
    parser.add_argument("--no-announce", action="store_true", help="do not announce the device over mDNS")
    parser.add_argument("--seconds", type=float, default=0.0, help="stop after this time; 0 runs until Ctrl-C")
    args = parser.parse_args()

    server = OscQueryServer(args.name, http_port=args.http_port, osc_port=args.osc_port,
                            announce=not args.no_announce)
    host = AsyncHost(server, args.tracks)
    with server:
        host.start()
        print(f"serving {args.name}: {args.tracks} tracks, HTTP and WebSocket on {server.http_port}", flush=True)
        start, step = time.monotonic(), 0
        try:
            while not args.seconds or time.monotonic() - start < args.seconds:
                time.sleep(5)
                step += 1
                n = args.tracks
                if step % 3 == 1:
                    host.later(lambda: host.add_track(n))
                    print(f"track {n} added", flush=True)
                elif step % 3 == 2:
                    host.later(lambda: host.rename_track(n, n + 1))
                    print(f"track {n} renamed {n + 1}", flush=True)
                else:
                    host.later(lambda: host.remove_track(n + 1))
                    print(f"track {n + 1} removed", flush=True)
        except KeyboardInterrupt:
            pass
        finally:
            host.stop()


if __name__ == "__main__":
    main()
