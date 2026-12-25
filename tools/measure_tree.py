#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The size and the reading time of the whole tree on a large fake set,
outside Live: tools/fake_set.py's large(), served by the app's own server
and Live's side, read with GET / over HTTP as a client reads it.

    .venv/bin/python tools/measure_tree.py [--tracks 64] [--reads 3]

Also counts the listeners on names (a container's DESCRIPTION follows its
object's name, since 0.1.2) and the time they take to add, by building the
tree with and without them. Outside Live a listener is a Python list append:
the figures say how many there are, not what Live pays for each.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import statistics
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live as livectl  # noqa: E402

livectl.vendor_paths()

import fake_set  # noqa: E402
from app import lom  # noqa: E402
from app.live import LiveSide  # noqa: E402
from app.lom import Model  # noqa: E402
from app.server import LiveServer  # noqa: E402


def build(song, names=True):
    """The model and its first batch; the listeners on names left out when not `names`."""
    model = Model(lambda: song, lambda m: None)
    if not names:
        watch = model._watch
        model._watch = lambda node, relation, prop: None if relation == lom.NAME else watch(node, relation, prop)
    start = time.perf_counter()
    batch = model.build()
    return model, batch, time.perf_counter() - start


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tracks", type=int, default=64)
    parser.add_argument("--reads", type=int, default=3)
    a = parser.parse_args()
    song = fake_set.large(tracks=a.tracks)
    times = {True: [], False: []}
    for _ in range(3):
        for names in (False, True):
            times[names].append(build(song, names)[2])
    model, batch, _ = build(song, True)
    named = sum(1 for n in model.nodes.values() for w in n.watchers or () if w[0] == "name")
    inbox = queue.SimpleQueue()
    server = LiveServer("measure", inbox, http_port=0, osc_port=0, listen="localhost", announce=False)
    server._apply_tree(batch)
    side = LiveSide(model, server, lambda m: None, inbox)
    stop = threading.Event()
    reads = []

    def reader():
        for _ in range(a.reads):
            start = time.perf_counter()
            with urllib.request.urlopen(f"http://127.0.0.1:{server.http_port}/", timeout=120) as r:
                body = r.read()
            reads.append((len(body), time.perf_counter() - start))
        json.loads(body)
        stop.set()

    with server.start():
        thread = threading.Thread(target=reader)
        thread.start()
        while not stop.is_set():
            side.tick()
            time.sleep(0.01)
        thread.join()
    leaves = len(server.core.leaves)
    lazy = sum(1 for a in dict.keys(server.core.leaves) if server.core.leaves.shape(a).lazy) \
        if hasattr(server.core.leaves.shapes[0], "lazy") else 0
    print(json.dumps({
        "tracks": a.tracks, "containers": len(model.nodes), "leaves": leaves, "leaves_read_on_demand": lazy,
        "tree_bytes": reads[-1][0], "read_seconds": [round(t, 3) for _, t in reads],
        "read_seconds_median": round(statistics.median(t for _, t in reads), 3),
        "name_listeners": named,
        "build_ms_without_name_listeners": round(statistics.median(times[False]) * 1000, 1),
        "build_ms_with_name_listeners": round(statistics.median(times[True]) * 1000, 1),
    }, indent=1))


if __name__ == "__main__":
    main()
