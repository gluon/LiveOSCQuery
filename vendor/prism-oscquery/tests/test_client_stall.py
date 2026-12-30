# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A host thread in the client's process keeps ticking while the client
reads and applies the tree of a large device at its connection.

The bound. A host thread that wants to tick every 100 ms may wait 150 ms at
most (the criterion of the server's own answer), with one exception, written
in the README's Limits: once the tree is applied, one full collection of
Python's garbage collector walks every object of it, 320 to 340 ms for
342,992 leaves. So: at most one gap over 150 ms, during a full collection,
and no longer than ONE_COLLECTION, the figure of the README for 342,992
leaves, which bounds a collection of the 150,000 leaves here. A gap that is
not a collection (the decoding of the tree holding the GIL), or more than one
(collections during the reading), fails.

The server runs in a process of its own, as a device does for its clients:
the client's process holds only what the client makes.
"""

import gc
import json
import os
import subprocess
import sys
import threading
import time

import pytest

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryClient      # noqa: E402

LEAVES = 150_000
TICK, GAP, ONE_COLLECTION = 0.100, 0.150, 0.350
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "src")
SERVER = f"""
import sys, json
from prism_oscquery.net import OscQueryServer
server = OscQueryServer("stall", http_port=0, osc_port=0, listen="localhost", announce=False)
for i in range({LEAVES}):
    server.add_float(f"/t/{{i // 2000}}/d/{{i % 2000 // 50}}/p/{{i % 50}}", (i % 100) / 100)
server.start()
print(json.dumps({{"port": server.http_port}}), flush=True)
sys.stdin.read()
server.close()
"""


class Ticker(threading.Thread):
    def __init__(self, period=TICK):
        super().__init__(daemon=True)
        self.period, self.ticks, self.running = period, [], True

    def run(self):
        next_at = time.perf_counter()
        while self.running:
            next_at += self.period
            delay = next_at - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            self.ticks.append(time.perf_counter())
            next_at = max(next_at, time.perf_counter() - self.period)


class FullCollections:
    def __init__(self):
        self.spans, self._start = [], None

    def __call__(self, phase, info):
        if info["generation"] != 2:
            return
        if phase == "start":
            self._start = time.perf_counter()
        elif self._start is not None:
            self.spans.append((self._start, time.perf_counter()))


@pytest.mark.xfail(sys.platform == "win32", strict=False,
                   reason="two gaps of 0.158 s for a bound of 0.15 on one run of two on a Windows virtual machine")
def test_the_host_keeps_ticking_while_the_client_reads_a_large_tree():
    env = {**os.environ, "PYTHONPATH": SRC, "PYTHONDONTWRITEBYTECODE": "1"}
    server = subprocess.Popen([sys.executable, "-c", SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              env=env, text=True)
    collections, host = FullCollections(), Ticker()
    try:
        port = json.loads(server.stdout.readline())["port"]
        gc.collect()
        gc.callbacks.append(collections)
        host.start()
        time.sleep(0.5)
        client = OscQueryClient(host="127.0.0.1", port=port, name="stall", listen="none")
        start = time.perf_counter()
        with client:
            assert client.wait_connected(60)
            end = time.perf_counter() + 2.0
            while time.perf_counter() < end:
                time.sleep(0.05)
            assert len(client.parameters) == LEAVES
    finally:
        host.running = False
        if collections in gc.callbacks:
            gc.callbacks.remove(collections)
        server.stdin.close()
        server.wait(30)
    long = [(a, b) for a, b in zip(host.ticks, host.ticks[1:]) if a <= end and b >= start and b - a > GAP]
    during = [(a, b) for a, b in long if any(s < b and e > a for s, e in collections.spans)]
    held = [round(b - a, 3) for a, b in long]
    assert len(long) <= 1, f"more than one gap over {GAP} s: {held}"
    assert during == long, f"a gap over {GAP} s outside a full collection: {held}"
    assert all(b - a <= ONE_COLLECTION for a, b in long), f"a full collection over {ONE_COLLECTION} s: {held}"


# -- the pause itself ----------------------------------------------------------------------

from prism_oscquery.net.client import collector_paused     # noqa: E402


def test_the_collector_waits_during_the_pause_and_runs_after():
    assert gc.isenabled()
    with collector_paused():
        assert not gc.isenabled()
        with collector_paused():                # nested: one pause
            assert not gc.isenabled()
        assert not gc.isenabled()
    assert gc.isenabled()


def test_a_collector_the_host_stopped_stays_stopped():
    gc.disable()
    try:
        with collector_paused():
            pass
        assert not gc.isenabled()
    finally:
        gc.enable()


def test_what_the_host_froze_stays_frozen():
    kept = [{"host": i} for i in range(1000)]
    gc.freeze()                                 # the host's own freeze, after the import
    try:
        frozen = gc.get_freeze_count()
        with collector_paused():
            made = [{"tree": i} for i in range(1000)]
        assert gc.get_freeze_count() == frozen, "the pause unfroze the host's objects"
    finally:
        gc.unfreeze()
    assert kept and made
