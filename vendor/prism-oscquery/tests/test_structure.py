# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Changing the tree of a running server: a container removed with all below
it, a leaf or a container renamed, a container described, write-only leaves,
changes grouped in one publication."""

import http.client
import json
import time

import pytest

pytest.importorskip("websockets")

from websockets.sync.client import connect          # noqa: E402

from prism_oscquery.net import OscQueryServer       # noqa: E402
from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.01)
    return condition()


def get(server, target):
    c = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=5)
    try:
        c.request("GET", target)
        r = c.getresponse()
        body = r.read()
        return r.status, (json.loads(body) if body else None)
    finally:
        c.close()


def texts(ws, seconds=0.5):
    out, end = [], time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return out
        try:
            frame = ws.recv(timeout=left)
        except TimeoutError:
            return out
        if isinstance(frame, str):
            out.append(json.loads(frame))


def values(ws, seconds=0.5):
    out, end = [], time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return out
        try:
            frame = ws.recv(timeout=left)
        except TimeoutError:
            return out
        if isinstance(frame, bytes):
            out += [(m.address, m.args) for m in decode_packet(frame)]


@pytest.fixture
def server():
    s = OscQueryServer("s", http_port=0, osc_port=0, listen="localhost", announce=False)
    for a in ("/g/a", "/g/b", "/g/sub/c", "/h", "/q/x", "/q/y"):
        s.add_float(a, 0.5)
    s.start()
    yield s
    s.close()


def peer(server):
    return connect(f"ws://127.0.0.1:{server.http_port}")


def test_a_container_is_removed_with_everything_below_it(server):
    calls = []
    server.on_listen(lambda *a: calls.append(a))
    with peer(server) as ws:
        ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/g/a"}))
        assert until(lambda: calls)
        server.remove("/g")
        assert texts(ws) == [{"COMMAND": "PATH_REMOVED", "DATA": "/g"}, {"COMMAND": "PATH_CHANGED", "DATA": "/g"}]
    assert get(server, "/g")[0] == 404 and get(server, "/h")[0] == 200
    assert ("/g/a", False, 0, "removed") in calls
    server.add_float("/g/a", 0.1)                    # free again
    assert until(lambda: get(server, "/g/a")[0] == 200)


def test_a_container_is_renamed_and_its_listeners_follow(server):
    with peer(server) as ws:
        ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/q/x"}))
        time.sleep(0.2)
        server.set("/q/x", 0.25)
        assert until(lambda: server.get("/q/x") == (0.25,))
        values(ws, 0.3)
        server.rename("/q", "/r")
        assert texts(ws) == [{"COMMAND": "PATH_RENAMED", "DATA": {"OLD": "/q", "NEW": "/r"}},
                             {"COMMAND": "PATH_CHANGED", "DATA": "/"}]
        assert get(server, "/q")[0] == 404
        assert get(server, "/r/x?VALUE")[1] == {"VALUE": [0.25]}
        server.set("/r/x", 0.75)                     # no LISTEN again: the server kept it (proposal, l. 165)
        assert values(ws) == [("/r/x", (pytest.approx(0.75),))]
    with pytest.raises(KeyError):
        server.set("/q/x", 0.1)


def test_a_leaf_is_renamed(server):
    server.rename("/h", "/k")
    assert until(lambda: get(server, "/k")[0] == 200)
    assert get(server, "/h")[0] == 404 and server.get("/k") == (0.5,)


@pytest.mark.parametrize("old, new", [("/q", "/g"), ("/q", "/g/a/z"), ("/q", "/q/inside"), ("/nope", "/n"),
                                      ("/q", "bad name")])
def test_a_renaming_that_would_conflict_is_refused(server, old, new):
    with pytest.raises((ValueError, KeyError)):
        server.rename(old, new)
    assert server.get("/q/x") == (0.5,)


def test_a_container_is_described(server):
    server.describe("/g", "Group G")
    assert until(lambda: get(server, "/g")[1].get("DESCRIPTION") == "Group G")
    tree = get(server, "/")[1]
    assert tree["CONTENTS"]["g"]["DESCRIPTION"] == "Group G"
    assert list(tree["CONTENTS"]["g"]) == ["FULL_PATH", "ACCESS", "DESCRIPTION", "CONTENTS"]


def test_a_write_only_leaf(server):
    server.add_float("/do", 0.0, writeonly=True)
    got = []
    server.on_change("/do", lambda a, v: got.append(v))
    assert until(lambda: get(server, "/do")[0] == 200)
    node = get(server, "/do")[1]
    assert node["ACCESS"] == 2 and "VALUE" not in node
    assert get(server, "/do?VALUE")[0] == 204
    with peer(server) as ws:
        ws.send(encode_message("/do", [0.4]))
        assert until(lambda: got)
    with pytest.raises(ValueError):
        server.set("/do", 0.1)


def test_changes_in_a_batch_are_published_together(server):
    with peer(server) as ws:
        time.sleep(0.2)
        with server.batch():
            server.add_float("/n/one", 0.1)
            time.sleep(0.2)                          # several ticks: nothing published yet
            assert texts(ws, 0.1) == []
            server.add_float("/n/two", 0.2)
            server.remove("/h")
        got = [(t["COMMAND"], t["DATA"]) for t in texts(ws) if t["COMMAND"] != "ATTRIBUTES_CHANGED"]
    assert got == [("PATH_REMOVED", "/h"), ("PATH_ADDED", "/n"), ("PATH_ADDED", "/n/one"),
                   ("PATH_ADDED", "/n/two"), ("PATH_CHANGED", "/")]
