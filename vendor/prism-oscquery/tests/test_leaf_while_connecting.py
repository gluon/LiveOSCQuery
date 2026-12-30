# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""What a device publishes, removes or renames between the reading of its tree
and the opening of the WebSocket is announced to nobody: the client reads the
tree again once the WebSocket is open."""

import asyncio
import json
import time

import pytest

from prism_oscquery.net import OscQueryClient, OscQueryServer
from prism_oscquery import session as session_mod
from prism_oscquery.session import (
    NOT_MODIFIED, SAME_LEAVES, CloseWs, Fetch, Rebuild, SendText, Session, SetValues, same_leaves,
)
from prism_oscquery.tree import parse_tree

HOST = "192.0.2.10"
INFO = json.dumps({"NAME": "dev", "OSC_PORT": 7001, "OSC_TRANSPORT": "UDP",
                   "EXTENSIONS": {"LISTEN": True, "PATH_ADDED": True, "OSC_STREAMING": True}})


def of(actions, kind):
    return [a for a in actions if isinstance(a, kind)]


def leaf(name, value=0.0, type="f"):
    return {"FULL_PATH": "/" + name, "TYPE": type, "ACCESS": 3, "VALUE": [value]}


def tree(*names, **values):
    return json.dumps({"FULL_PATH": "/", "ACCESS": 0,
                       "CONTENTS": {n: leaf(n, values.get(n, 0.0)) for n in names}})


def opened(*names, tag='"1"'):
    """A session whose WebSocket has just opened, and what the opening asked."""
    s = Session()
    s.connect(HOST, 7002, now=0)
    s.on_fetch("host_info", True, INFO, now=0.1)
    s.on_fetch("tree", True, tree(*names), now=0.2, etag=tag)
    return s, s.on_ws_open(now=0.3)


def announce(s, command, data, now=0.4):
    s.on_ws_text(json.dumps({"COMMAND": command, "DATA": data}), now)


def test_the_tree_is_read_again_once_the_websocket_is_open():
    s, a = opened("a")
    assert of(a, Fetch) == [Fetch("tree", HOST, 7002, attempt=1, etag='"1"')]
    assert s.state == "connected"


def test_an_unchanged_tree_changes_nothing():
    s, _ = opened("a")
    assert s.on_fetch("tree", True, NOT_MODIFIED, now=0.4, etag='"1"') == []
    assert sorted(s.specs) == ["/a"]


def test_a_tree_whose_values_alone_moved_rebuilds_nothing():
    s, _ = opened("a")
    assert of(s.on_fetch("tree", True, tree("a", a=3.0), now=0.4, etag='"2"'), (Rebuild, SetValues)) == []
    assert s._etag == '"2"' and s.tree.leaves["/a"].value == (3.0,)


def test_a_leaf_published_while_connecting_is_added_and_listened_to():
    s, _ = opened("a")
    a = s.on_fetch("tree", True, tree("a", "b", b=2.0), now=0.4, etag='"2"')
    (rebuild,) = of(a, Rebuild)
    assert (rebuild.added, rebuild.removed, rebuild.kept) == (("/b",), (), ("/a",))
    assert of(a, SetValues)[0].updates == (("/b", (2.0,)),)
    assert [json.loads(t.text) for t in of(a + s.flush_out(0.5), SendText)] == [{"COMMAND": "LISTEN", "DATA": "/b"}]


def test_a_leaf_removed_while_connecting_is_removed():
    s, _ = opened("a", "b")
    (rebuild,) = of(s.on_fetch("tree", True, tree("a"), now=0.4), Rebuild)
    assert rebuild.removed == ("/b",)


@pytest.mark.parametrize("frame", [False, True])
def test_a_removal_announced_during_the_reading_is_not_undone(frame):
    s, _ = opened("a", "b")
    announce(s, "PATH_REMOVED", "/b")
    if frame:
        s.flush_in(0.45)
    a = s.on_fetch("tree", True, tree("a", "b"), now=0.5) + s.flush_in(0.6)
    assert sorted(s.specs) == ["/a"]
    assert not [r for r in of(a, Rebuild) if "/b" in r.added]


@pytest.mark.parametrize("frame", [False, True])
def test_an_addition_announced_during_the_reading_is_not_undone(frame):
    s, _ = opened("a")
    announce(s, "PATH_ADDED", leaf("b", 2.0))
    if frame:
        s.flush_in(0.45)
    a = s.on_fetch("tree", True, tree("a"), now=0.5) + s.flush_in(0.6)
    assert sorted(s.specs) == ["/a", "/b"]
    assert not [r for r in of(a, Rebuild) if "/b" in r.removed]


@pytest.mark.parametrize("read", [("a",), ("b",), ("a", "b")])
def test_a_renaming_announced_during_the_reading_is_kept(read):
    """The tree read is the one before the renaming, after it, or after a new
    leaf took the old address."""
    s, _ = opened("a")
    announce(s, "PATH_RENAMED", {"OLD": "/a", "NEW": "/b"})
    s.flush_in(0.45)
    s.on_fetch("tree", True, tree(*read), now=0.5)
    s.flush_in(0.6)
    assert sorted(s.specs) == (["/a", "/b"] if len(read) == 2 else ["/b"])


def test_a_path_read_during_the_reading_is_not_undone():
    s, _ = opened("a")
    announce(s, "PATH_ADDED", "/b")
    (asked,) = of(s.flush_in(0.45), Fetch)
    assert (asked.purpose, asked.path) == ("node", "/b")
    s.on_fetch("node", True, json.dumps(leaf("b")), now=0.5, path="/b")
    s.flush_in(0.55)
    s.on_fetch("tree", True, tree("a"), now=0.6)
    s.flush_in(0.65)
    assert sorted(s.specs) == ["/a", "/b"]


def test_a_changed_tree_is_not_held_under_the_tag_of_the_one_read():
    """A reading 304 gives the values of the tree held."""
    s, _ = opened("a")
    announce(s, "PATH_ADDED", leaf("b", 2.0))
    s.on_fetch("tree", True, tree("a", "b", b=5.0), now=0.5, etag='"2"')
    assert (s._etag, s.tree.leaves["/b"].value) == ('"2"', (5.0,))
    s, _ = opened("a")
    announce(s, "PATH_ADDED", leaf("b", 2.0))
    s.on_fetch("tree", True, tree("a"), now=0.5, etag='"2"')
    assert s._etag is None


def test_a_boolean_that_moved_rebuilds_nothing():
    def switch(type):
        return json.dumps({"FULL_PATH": "/", "CONTENTS": {"on": leaf("on", type == "T", type)}})
    s = Session()
    s.connect(HOST, 7002, now=0)
    s.on_fetch("host_info", True, INFO, now=0.1)
    s.on_fetch("tree", True, switch("F"), now=0.2)
    s.on_ws_open(now=0.3)
    assert of(s.on_fetch("tree", True, switch("T"), now=0.4), Rebuild) == []


def test_more_changes_than_kept_during_the_reading_read_the_tree_again():
    s, _ = opened("a")
    s.max_pending = 2
    for i, name in enumerate("bcd"):
        announce(s, "PATH_ADDED", leaf(name))
        s.flush_in(0.4 + i / 100)
    (asked,) = of(s.on_fetch("tree", True, tree("a"), now=0.5), Fetch)
    assert asked.purpose == "tree"
    s.on_fetch("tree", True, tree(*"abcd"), now=0.6)
    assert sorted(s.specs) == ["/a", "/b", "/c", "/d"]


@pytest.mark.parametrize("ok, body, why", [(False, "timed out", "timed out"), (True, "{", "invalid JSON")])
def test_a_second_reading_that_fails_keeps_the_connection(ok, body, why):
    s, _ = opened("a")
    a = s.on_fetch("tree", ok, body, now=0.4)
    assert s.state == "connected" and not of(a, CloseWs)
    assert why in a[0].message
    announce(s, "PATH_ADDED", "/b")
    assert of(s.flush_in(0.5), Fetch)           # the readings held are asked


def test_a_reading_of_the_connection_before_holds_nothing_in_the_next():
    s, _ = opened("a")
    s.on_ws_close(now=1)
    s.connect(HOST, 7002, now=2)
    s.on_fetch("host_info", True, INFO, now=2.1)
    s.on_fetch("tree", True, NOT_MODIFIED, now=2.2, etag='"1"')
    assert s.on_fetch("tree", True, tree("a", "z"), now=2.25, attempt=1)[0].message.startswith("ignored")
    assert len(of(s.on_ws_open(now=2.3), Fetch)) == 1
    s.on_fetch("tree", True, NOT_MODIFIED, now=2.4, attempt=2, etag='"1"')
    announce(s, "PATH_ADDED", "/b", 2.5)
    assert of(s.flush_in(2.6), Fetch)


def same(doc, held):
    """What same_leaves() says, and how many times it let the host run."""
    steps, pauses = same_leaves(doc, held), 0
    while True:
        try:
            next(steps)
            pauses += 1
        except StopIteration as found:
            return found.value, pauses


def test_the_comparison_sees_everything_but_the_values():
    held = parse_tree(json.loads(tree("a", "b")))
    assert same(json.loads(tree("a", "b", a=3.0)), held) == (True, 0)
    for names in (("a",), ("a", "b", "c"), ("a", "c")):
        assert not same(json.loads(tree(*names)), held)[0]
    for change in ({"TYPE": "i", "VALUE": [1]}, {"RANGE": [{"MIN": 0.0, "MAX": 1.0}]}, {"ACCESS": 1},
                   {"DESCRIPTION": "b"}):
        doc = json.loads(tree("a", "b"))
        doc["CONTENTS"]["b"].update(change)
        assert not same(doc, held)[0], change


def test_the_comparison_lets_the_host_run():
    names = [f"n{i}" for i in range(1000)]
    doc = json.loads(tree(*names))
    assert same(doc, parse_tree(doc)) == (True, 1001 // session_mod.COMPARED_AT_ONCE)


def test_the_tree_is_read_again_once_the_listens_have_gone():
    s = Session(listen_batch=2)
    s.connect(HOST, 7002, now=0)
    s.on_fetch("host_info", True, INFO, now=0.1)
    s.on_fetch("tree", True, tree(*"abcde"), now=0.2)
    assert of(s.on_ws_open(now=0.3), Fetch) == []
    assert of(s.flush_out(0.4), Fetch) == []            # c, d
    assert of(s.flush_out(0.5, backlog=2), Fetch) == []     # e, frames still waiting
    (asked,) = of(s.flush_out(0.6, backlog=1), Fetch)
    assert asked.purpose == "tree"
    assert of(s.flush_out(0.7), Fetch) == []            # once


def test_the_tree_is_read_again_once_the_device_has_answered_on_the_websocket():
    """Its answer says that it counts this client among those it announces to."""
    s = Session(read_after_listen=True)
    s.connect(HOST, 7002, now=0)
    s.on_fetch("host_info", True, INFO, now=0.1)
    s.on_fetch("tree", True, tree("a"), now=0.2)
    assert of(s.on_ws_open(now=0.3), Fetch) == []
    assert of(s.flush_out(0.4), Fetch) == []
    s.on_ws_text(json.dumps({"FULL_PATH": "/a", "VALUE": [0.0]}), 0.45)
    assert [f.purpose for f in of(s.flush_out(0.5), Fetch)] == ["tree"]


def test_a_device_silent_on_the_websocket_is_read_again_all_the_same():
    s = Session(read_after_listen=True)
    s.connect(HOST, 7002, now=0)
    s.on_fetch("host_info", True, INFO, now=0.1)
    s.on_fetch("tree", True, tree("a"), now=0.2)
    s.on_ws_open(now=0.3)
    s.tick(1.4)
    assert "tree" in [f.purpose for f in of(s.flush_out(1.41), Fetch)]


def test_a_tree_compared_by_the_host():
    s, _ = opened("a")
    assert s.confirming(1) and not s.confirming(0)
    announce(s, "PATH_ADDED", leaf("b"))
    s.flush_in(0.45)
    # compared with the tree held before /b was announced
    assert s.on_fetch("tree", True, SAME_LEAVES, now=0.5, etag='"2"') == []
    assert sorted(s.specs) == ["/a", "/b"] and s._etag == '"1"' and not s.confirming(1)


# -- the server and the client of the package --------------------------------


def until(condition, timeout=5.0):
    end = time.monotonic() + timeout
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def test_a_client_sees_what_changed_before_the_device_counted_it():
    """A device that answers the opening before it knows the client."""
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/a", 0.0)
    register = server._client

    async def late(ws):
        server.add_float("/b", 0.5)
        await asyncio.sleep(0.1)
        await register(ws)

    server._client = late
    with server:
        with OscQueryClient(host="127.0.0.1", port=server.http_port, name="x") as client:
            assert client.wait_connected(5)
            assert until(lambda: sorted(client.parameters) == ["/a", "/b"]), sorted(client.parameters)


@pytest.mark.parametrize("change", ["added", "removed"])
def test_a_client_sees_what_changed_while_it_connected(change):
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/a", 0.0)
    server.add_float("/old", 0.0)
    answer = server._http

    async def late(connection, request):
        if request.headers.get("Upgrade"):
            # the client holds the tree and asks for its WebSocket: the change is announced to nobody
            if change == "added":
                server.add_float("/b", 0.5)
            else:
                server.remove("/old")
            while ("/b" not in server.core.leaves) if change == "added" else ("/old" in server.core.leaves):
                await asyncio.sleep(0.01)
        return await answer(connection, request)

    server._http = late
    expected = ["/a", "/b", "/old"] if change == "added" else ["/a"]
    with server:
        with OscQueryClient(host="127.0.0.1", port=server.http_port, name="x") as client:
            assert client.wait_connected(5)
            assert until(lambda: sorted(client.parameters) == expected), sorted(client.parameters)
            if change == "added":
                assert until(lambda: client.get("/b") == (0.5,))
                time.sleep(0.2)
                server.set("/b", 0.75)
                assert until(lambda: client.get("/b") == (0.75,)), "listened to"


def test_a_device_whose_values_move_is_rebuilt_once(monkeypatch):
    from prism_oscquery.net import client as net_client
    bodies, rebuilt = [], []
    on_fetch = Session.on_fetch

    def watched(self, purpose, ok, body, *args, **more):
        if purpose == "tree":
            bodies.append(body)
        return on_fetch(self, purpose, ok, body, *args, **more)
    monkeypatch.setattr(net_client.Session, "on_fetch", watched)
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/a", 0.0)
    answer = server._http

    async def moved(connection, request):
        if request.headers.get("Upgrade"):
            tag = server.core.etag()
            server.set("/a", 0.5)
            while server.core.etag() == tag:
                await asyncio.sleep(0.01)
        return await answer(connection, request)
    server._http = moved
    with server:
        client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="x")
        client.on_tree(lambda parameters: rebuilt.append(sorted(parameters)))
        with client:
            assert client.wait_connected(5)
            assert until(lambda: len(bodies) == 2)
            assert bodies[1] is SAME_LEAVES
            assert until(lambda: client.get("/a") == (0.5,))    # read after its LISTEN
    assert rebuilt == [["/a"]]
