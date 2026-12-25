# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The frames of the OSCQuery specification, replayed against LiveServer.

tests/spec/ is a pinned copy of spec/frames of a libossia fork (SPEC says which
commit, SHA256SUMS what it holds), taken with the core's
vendor/prism-oscquery/tests/spec/update_frames.py. The runner is the core's
spec_replay.py, used as it is in vendor/: it plays the clients with plain
sockets and imports nothing of this project.

What is under test: app/server.py's LiveServer, the device of this project,
on real sockets on the loopback, with its own tick, HTTP answers, readings
from Live, deferred writes and tree batches. What stands in for Live is
FakeLive below, not app/live.py: LiveSide serves only addresses of Live's
object model (app/lom.py), and a frame builds its own parameters (/f,
/mix/gain). FakeLive keeps LiveSide's side of the contract of the queue
`to_live` (LiveServer's docstring), item by item:

- ("listen", address, on, ...): the property is listened to; its value is
  given at once with from_live(), and set_fresh() says Live keeps it up to
  date, as LiveSide._listen() does.
- ("write", write, ...): Live applies the write; a listened property reports
  its new value at once (Live's listeners run in the setter), then
  applied_write() answers, as LiveSide._write() does. A write to a function
  is a call.
- ("call", address, values, ...): a Live function is called with the
  arguments sent; nothing comes back. Since 0.2.0 a message to a function
  arrives as a call, never as a write: the server takes it before the
  core's frame, so that every call counts.
- ("read", addresses, ticket, ...): the values, with the number of the last
  write applied to each, through ticket.answer().

A value the host sets reaches the server only if it is listened to, as in
Live: an address nobody listens to is read when an HTTP query needs it.

How a frame's parameter becomes a leaf of LiveServer: f and i are Float and
Int with the frame's RANGE (LiveServer always clips, as Live does), T and F a
Toggle, s a Str, ACCESS 1 read only. A parameter a client may only write
(ACCESS 2) and an impulse (I) are Live functions: ACCESS 2 without VALUE, a
write is a call, which is how this project publishes them.

    .venv/bin/python tools/spec_frames.py          # every frame, one line each
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, "tests", "spec")
RUNNER = os.path.join(ROOT, "vendor", "prism-oscquery", "tests", "spec")
for path in (ROOT, os.path.join(ROOT, "tools"), RUNNER):
    if path not in sys.path:
        sys.path.insert(0, path)
import live  # noqa: E402

live.vendor_paths()

from spec_replay import ServerAdapter, StepFailed, replay  # noqa: E402

from app.server import LiveServer  # noqa: E402

PUMP = 0.005        # seconds between two drains of the queue: app/main.py's pump, PUMP_MS


def frames(role="server"):
    folder = os.path.join(SPEC, "frames", role)
    return [os.path.join(folder, name) for name in sorted(os.listdir(folder)) if name.endswith(".json")]


def leaf(address, attributes):
    """The tuple of a leaf in a batch of app/lom.py, and its first value."""
    kind, access = attributes["TYPE"], attributes.get("ACCESS", 3)
    value = (attributes.get("VALUE") or [None])[0]
    bounds = (attributes.get("RANGE") or [{}])[0]
    lo, hi = bounds.get("MIN"), bounds.get("MAX")
    if kind == "I":
        return (address, "Pulse", False, True, 0, None, None, "", None, None), None
    if kind in ("f", "i"):
        name = "Float" if kind == "f" else "Int"
    elif kind in ("T", "F"):
        name, lo, hi = "Toggle", None, None
    elif kind == "s":
        name, lo, hi = "Str", None, None
    else:
        raise ValueError(f"{address}: TYPE {kind} is not one the frames use")
    function = access == 2
    return (address, name, access == 1, function, 1, lo, hi, "", None if function else value, None), value


class FakeLive:
    """Live's thread: drains `to_live` every PUMP seconds, holds the values."""

    def __init__(self):
        self.to_live = queue.SimpleQueue()
        self.server = None
        self.lock = threading.Lock()
        self.values = {}            # address -> value Live holds
        self.kinds = {}             # address -> TYPE of the frame
        self.functions = set()
        self.listened = set()
        self.applied = {}           # address -> number of the last write applied
        self.calls = {}             # address -> number of calls
        self.held = None            # writes held by the host (defer_writes), or None
        self.generation = 1
        self.renames = []           # (generation, [(old, new)]) of the batches sent
        self._stop = threading.Event()
        self._thread = None

    def start(self, server):
        self.server = server
        self._thread = threading.Thread(target=self._run, name="fake Live", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5)

    def _run(self):
        while not self._stop.is_set():
            time.sleep(PUMP)
            with self.lock:
                self._tick()

    def _translate(self, address, generation):
        """An address stamped with an older generation, in today's tree."""
        for when, pairs in self.renames:
            if when > generation:
                for old, new in pairs:
                    if address == old or address.startswith(old + "/"):
                        address = new + address[len(old):]
        return address

    def _tick(self):
        while True:
            try:
                item = self.to_live.get_nowait()
            except queue.Empty:
                return
            kind, generation = item[0], item[-1]
            if kind == "read":
                addresses, ticket = item[1], item[2]
                if ticket.abandoned:
                    continue
                values, numbers = [], {}
                for i, raw in enumerate(addresses):
                    address = self._translate(raw, generation)
                    values.append(self.values.get(address))
                    if address in self.applied:
                        numbers[i] = self.applied[address]
                ticket.answer(values, numbers)
            elif kind == "listen":
                address, on = self._translate(item[1], generation), item[2]
                if address not in self.values or address in self.functions:
                    continue
                if on:
                    self.listened.add(address)
                    self.server.from_live(address, (self.values[address],), self.applied.get(address, 0))
                    self.server.set_fresh(address, True)
                else:
                    self.listened.discard(address)
                    self.server.set_fresh(address, False)
            elif kind == "call":
                address = self._translate(item[1], generation)
                self.calls[address] = self.calls.get(address, 0) + 1
                if item[2]:
                    self.values[address] = item[2][0]     # what the host saw it called with
            elif kind == "write":
                write = item[1]
                address = self._translate(write.address, generation)
                if address in self.functions:
                    self.calls[address] = self.calls.get(address, 0) + 1
                    if write.values:
                        self.values[address] = write.values[0]
                elif self.held is not None:
                    self.held.append((address, write))
                else:
                    self._apply(address, write)

    def _apply(self, address, write):
        if address not in self.values:
            return
        self.applied[address] = write.number
        self.values[address] = write.values[0]
        if address in self.listened:        # Live's listener, called by the setter
            self.server.from_live(address, (self.values[address],), write.number)
        self.server.applied_write(write, (self.values[address],))

    # -- the host's side, from the runner's thread ---------------------------

    def set(self, address, value):
        with self.lock:
            self.values[address] = value
            if address in self.listened:
                self.server.from_live(address, (value,), self.applied.get(address, 0))

    def batch(self, removed=(), renamed=(), leaves=(), added=(), changed=None):
        """A batch of the tree, as app/lom.py's update() gives it."""
        with self.lock:
            self.generation += 1
            if renamed:
                self.renames.append((self.generation, list(renamed)))
                move = lambda a: next((new + a[len(old):] for old, new in renamed  # noqa: E731
                                       if a == old or a.startswith(old + "/")), a)
                for table in (self.values, self.kinds, self.applied, self.calls):
                    moved = {move(a): v for a, v in table.items()}
                    table.clear()
                    table.update(moved)
                self.functions = {move(a) for a in self.functions}
                self.listened = {move(a) for a in self.listened}
            for r in removed:
                gone = [a for a in self.values if a == r or a.startswith(r + "/")]
                for a in gone:
                    for table in (self.values, self.kinds, self.applied, self.calls):
                        table.pop(a, None)
                    self.functions.discard(a)
                    self.listened.discard(a)    # Live drops the listeners with the object
            self.server.apply_tree({"generation": self.generation, "removed": list(removed),
                                    "renamed": list(renamed), "added": list(added), "leaves": list(leaves),
                                    "descriptions": {}, "changed": changed})


class LiveServerAdapter(ServerAdapter):
    """LiveServer, loopback, not announced, with FakeLive for Live."""

    provides = frozenset({"host.set_many", "host.tick", "host.rename", "host.remove", "host.add",
                          "host.deferred_writes"})

    def __init__(self):
        self.server = None
        self.live = None

    def _leaves(self, tree):
        leaves = []
        for address, attributes in tree.items():
            entry, value = leaf(address, attributes)
            leaves.append(entry)
            self.live.kinds[address] = attributes["TYPE"]
            if entry[3]:
                self.live.functions.add(address)
                self.live.values[address] = None
            else:
                self.live.values[address] = value
        return leaves

    def start(self, tree):
        self.live = FakeLive()
        self.server = LiveServer("spec-live", self.live.to_live, http_port=0, osc_port=0, listen="localhost",
                                 announce=False)
        self.server._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/"],
                                 "leaves": self._leaves(tree), "descriptions": {"/": "Song"}, "changed": "/"})
        self.server.start()
        self.live.start(self.server)
        return self.server.http_port

    def stop(self):
        if self.live is not None:
            self.live.stop()
        if self.server is not None:
            self.server.close()
            self.server = None

    def set(self, address, value):
        self.live.set(address, value[0])

    def set_many(self, values):
        with self.live.lock:            # one tick of Live: its listeners report in the same pump
            for address, value in values.items():
                self.live.values[address] = value[0]
                if address in self.live.listened:
                    self.server.from_live(address, (value[0],), self.live.applied.get(address, 0))

    def get(self, address):
        with self.live.lock:
            if address not in self.live.values:
                return None
            value = self.live.values[address]
            if value is None:
                return None
            return [bool(value)] if self.live.kinds.get(address) in ("T", "F") else [value]

    def pulse(self, address):
        raise StepFailed("LiveServer has no host pulse: an impulse is a Live function, which clients call "
                         "and which never fires towards them")

    def pulses(self, address):
        with self.live.lock:
            return self.live.calls.get(address, 0)

    def rename(self, old, new):
        self.live.batch(renamed=[(old, new)], changed=os.path.dirname(old) or "/")

    def remove(self, address):
        self.live.batch(removed=[address], changed=os.path.dirname(address) or "/")

    def add(self, address, attributes):
        with self.live.lock:
            entry = self._leaves({address: attributes})
        self.live.batch(leaves=entry, added=[address], changed=address)

    def defer_writes(self):
        with self.live.lock:
            self.live.held = []

    def apply_writes(self):
        with self.live.lock:
            held, self.live.held = self.live.held or [], None
            for address, write in held:
                self.live._apply(address, write)


def run(path):
    with open(path, encoding="utf-8") as f:
        frame = json.load(f)
    return frame, replay(frame, LiveServerAdapter())


# -- mutants: a fault put in this project's code on purpose, that a frame must catch --

def _echo():
    import app.server as s
    original = s.LiveServer._applied_write

    def applied_write(self, write, values):
        write.client = None                     # the core no longer knows who wrote
        return original(self, write, values)
    s.LiveServer._applied_write = applied_write
    return lambda: setattr(s.LiveServer, "_applied_write", original)


def _rename():
    import app.server as s
    original = s.Mover.__call__
    s.Mover.__call__ = lambda self, address: address
    return lambda: setattr(s.Mover, "__call__", original)


def _never_read():
    import app.server as s
    original = s.LiveServer._not_fresh
    s.LiveServer._not_fresh = lambda self, target: []
    return lambda: setattr(s.LiveServer, "_not_fresh", original)


def _stale():
    import app.server as s
    original = s.LiveServer._from_live

    def from_live(self, address, values, number):
        return original(self, address, values, 1 << 60)    # every value read counts as the newest
    s.LiveServer._from_live = from_live
    return lambda: setattr(s.LiveServer, "_from_live", original)


MUTANTS = {
    "echo": ("LiveServer._applied_write loses the writer: it hears its own write back", _echo),
    "rename": ("Mover moves nothing: a rename of the tree leaves the listeners behind", _rename),
    "never-read": ("LiveServer._not_fresh: an HTTP query never asks Live for a value", _never_read),
    "stale": ("LiveServer._from_live keeps a value Live read before a newer write", _stale),
}
