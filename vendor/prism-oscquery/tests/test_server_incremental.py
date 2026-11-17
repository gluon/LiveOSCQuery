# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Declaring and changing the leaves of a large device: add_*() in linear
time, and a change published without the rest of the tree."""

import gc
import json
import time

import pytest

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryServer       # noqa: E402


def addresses(n):
    return [f"/t/{i // 1000}/d/{i % 1000 // 50}/p/{i % 50}" for i in range(n)]


def declared(n, collector=True):
    server = OscQueryServer("inc", http_port=0, osc_port=0, listen="localhost", announce=False)
    if not collector:
        gc.collect()
        gc.disable()
    try:
        start = time.perf_counter()
        for a in addresses(n):
            server.add_float(a, 0.5)
        return server, time.perf_counter() - start
    finally:
        gc.enable()


def test_declaring_leaves_takes_linear_time():
    # timed with the garbage collector paused: its full collections walk every
    # object of the process, whatever the tests before left, which is not the
    # cost of add_*() (the stall scenario of the bench measures the collector)
    _, small = declared(10_000, collector=False)
    _, large = declared(40_000, collector=False)
    # linear: 4 times the leaves, about 4 times the time; quadratic: about 16
    assert large / small < 7, (small, large)


@pytest.mark.parametrize("first, second", [("/a", "/a"), ("/a", "/a/b"), ("/a/b", "/a"), ("/a/b/c", "/a/b"),
                                            ("/a/b", "/a/b/c/d")])
def test_an_address_and_its_containers_still_conflict(first, second):
    server = OscQueryServer("inc", announce=False)
    server.add_float(first)
    with pytest.raises(ValueError):
        server.add_float(second)


def test_an_address_removed_is_free_again_and_so_are_its_containers():
    server = OscQueryServer("inc", announce=False)
    server.add_float("/a/b/c")
    server.remove("/a/b/c")
    server.add_float("/a/b")            # /a/b was a container of /a/b/c only
    server.add_float("/a/x")


def test_one_leaf_added_to_a_large_device_is_published_alone():
    server, _ = declared(30_000)
    ticks = []
    step = server._step

    def timed(now):
        start = time.perf_counter()
        step(now)
        ticks.append(time.perf_counter() - start)
    server._step = timed
    with server:
        time.sleep(0.5)
        ticks.clear()
        server.add_float("/t/0/extra", 0.25)
        end = time.monotonic() + 3
        while "/t/0/extra" not in server.core.leaves and time.monotonic() < end:
            time.sleep(0.01)
        time.sleep(0.2)
        assert "/t/0/extra" in server.core.leaves
        server.remove("/t/1/d/0/p/0")
        time.sleep(0.3)
        assert "/t/1/d/0/p/0" not in server.core.leaves
    assert max(ticks) < 0.030, max(ticks)


def test_the_tree_read_after_changes_is_the_tree():
    server = OscQueryServer("inc", http_port=0, osc_port=0, listen="localhost", announce=False)
    for a in ("/a/x", "/a/y", "/b/z", "/c"):
        server.add_float(a, 0.5)
    import http.client
    with server:
        server.remove("/a/x")
        server.remove("/b/z")
        server.add_float("/b/w", 0.25)
        server.add_float("/d/e/f", 0.75)
        time.sleep(0.3)
        c = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=5)
        c.request("GET", "/")
        tree = json.loads(c.getresponse().read())
        c.close()

    def walk(node, out):
        for name, child in node.get("CONTENTS", {}).items():
            if "CONTENTS" in child:
                walk(child, out)
            else:
                out[child["FULL_PATH"]] = child["VALUE"]
        return out
    assert walk(tree, {}) == {"/a/y": [0.5], "/b/w": [0.25], "/c": [0.5], "/d/e/f": [0.75]}
    assert sorted(tree["CONTENTS"]) == ["a", "b", "c", "d"]
