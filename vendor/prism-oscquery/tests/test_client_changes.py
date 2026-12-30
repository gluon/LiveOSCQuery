# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""PATH_CHANGED and PATH_RENAMED on the client: the path announced is read,
one reading at a time, never the whole tree; a renaming is applied here."""

import json
import time

import pytest

from prism_oscquery.session import Fetch, Rebuild, SendText, Session, SetValues


def tree():
    def leaf(path, v):
        return {"FULL_PATH": path, "TYPE": "f", "VALUE": [v], "ACCESS": 3}
    return {"FULL_PATH": "/", "ACCESS": 0, "CONTENTS": {
        "ui": {"FULL_PATH": "/ui", "ACCESS": 0, "CONTENTS": {
            "a": leaf("/ui/a", 0.1), "x": {"FULL_PATH": "/ui/x", "ACCESS": 0, "CONTENTS": {"b": leaf("/ui/x/b", 0.2)}}}},
        "other": {"FULL_PATH": "/other", "ACCESS": 0, "CONTENTS": {"c": leaf("/other/c", 0.3)}}}}


def connected():
    s = Session()
    s.connect("127.0.0.1", 7110, now=0.0)
    s.on_fetch("host_info", True, json.dumps({"NAME": "d", "EXTENSIONS": {"LISTEN": True}}), now=0.1, attempt=1)
    s.on_fetch("tree", True, json.dumps(tree()), now=0.2, attempt=1)
    s.on_ws_open(now=0.3)
    return s


def changed(s, path, now=1.0):
    """A PATH_CHANGED, then the frame: readings start at flush_in()."""
    return s.on_ws_text(json.dumps({"COMMAND": "PATH_CHANGED", "DATA": path}), now=now) + s.flush_in(now)


def fetches(actions):
    return [a for a in actions if isinstance(a, Fetch)]


def node(path, leaves):
    return json.dumps({"FULL_PATH": path, "ACCESS": 0, "CONTENTS": {
        a.rsplit("/", 1)[1]: {"FULL_PATH": a, "TYPE": "f", "VALUE": [v], "ACCESS": 3} for a, v in leaves.items()}})


def test_one_reading_at_a_time_and_the_changes_meanwhile_make_one_more():
    s = connected()
    assert fetches(changed(s, "/ui")) == [Fetch("node", "127.0.0.1", 7110, "/ui", attempt=1)]
    for path in ("/ui/x", "/ui", "/ui/x", "/ui"):         # while /ui is read
        assert fetches(changed(s, path)) == []
    after = s.on_fetch("node", True, node("/ui", {"/ui/a": 0.5}), now=2.0, path="/ui", attempt=1)
    # the reading under way was asked before these changes: it does not cover them
    assert fetches(after) == [Fetch("node", "127.0.0.1", 7110, "/ui", attempt=1)]
    assert fetches(s.on_fetch("node", True, node("/ui", {"/ui/a": 0.6}), now=3.0, path="/ui", attempt=1)) == []


def test_a_pending_ancestor_covers_its_descendants_and_not_the_reverse():
    s = connected()
    changed(s, "/other")                                    # under way
    assert fetches(changed(s, "/ui/x")) == []
    assert fetches(changed(s, "/ui")) == []                 # replaces /ui/x
    assert fetches(changed(s, "/ui/x")) == []               # covered by /ui
    nxt = s.on_fetch("node", True, node("/other", {"/other/c": 0.3}), now=2.0, path="/other", attempt=1)
    assert [f.path for f in fetches(nxt)] == ["/ui"]
    assert fetches(s.on_fetch("node", True, node("/ui", {"/ui/a": 0.1}), now=3.0, path="/ui", attempt=1)) == []


def test_the_whole_tree_is_never_read_for_a_change():
    s = connected()
    actions = []
    for i, path in enumerate(["/ui", "/other", "/ui/x"]):
        actions += changed(s, path, now=1.0 + i)
    assert not [f for f in fetches(actions) if f.purpose == "tree"]


def test_a_batch_of_additions_and_its_change_make_one_reading():
    s = connected()
    for path in ("/ui/x", "/ui/y", "/ui/y/z"):
        s.on_ws_text(json.dumps({"COMMAND": "PATH_ADDED", "DATA": path}), now=1.0)
    s.on_ws_text(json.dumps({"COMMAND": "PATH_CHANGED", "DATA": "/ui"}), now=1.0)
    assert [f.path for f in fetches(s.flush_in(now=1.0))] == ["/ui"]


def test_a_changed_path_that_is_gone_is_removed():
    s = connected()
    changed(s, "/ui/x")
    s.on_fetch("node", False, "HTTP 404", now=2.0, path="/ui/x", attempt=1)
    rebuilds = [a for a in s.flush_in(now=2.1) if isinstance(a, Rebuild)]
    assert rebuilds and rebuilds[0].removed == ("/ui/x/b",)
    assert "/ui/a" in s.specs and "/other/c" in s.specs


def test_a_changed_subtree_replaces_what_was_there():
    s = connected()
    changed(s, "/ui")
    s.on_fetch("node", True, node("/ui", {"/ui/a": 0.1, "/ui/d": 0.4}), now=2.0, path="/ui", attempt=1)
    rebuild = [a for a in s.flush_in(now=2.1) if isinstance(a, Rebuild)][0]
    assert rebuild.added == ("/ui/d",) and rebuild.removed == ("/ui/x/b",)


def renamed(s, old, new, now=1.0):
    return s.on_ws_text(json.dumps({"COMMAND": "PATH_RENAMED", "DATA": {"OLD": old, "NEW": new}}), now=now)


def test_a_renaming_is_applied_without_reading_anything():
    s = connected()
    assert fetches(renamed(s, "/ui", "/panel")) == []
    actions = s.flush_in(now=1.1)
    assert not fetches(actions)
    rebuild = [a for a in actions if isinstance(a, Rebuild)][0]
    assert set(rebuild.renamed) == {("/ui/a", "/panel/a"), ("/ui/x/b", "/panel/x/b")}
    assert sorted(s.specs) == ["/other/c", "/panel/a", "/panel/x/b"]
    # the device keeps the LISTEN across the renaming (proposal, l. 165), and the
    # values are the host's: nothing is listened to again, no value of the tree applied
    assert not [a for a in actions if isinstance(a, SendText)]
    assert not [a for a in actions if isinstance(a, SetValues)]
    assert not [a for a in s.flush_out(now=1.2) if isinstance(a, SendText)]


def test_a_renaming_with_a_bad_payload_is_ignored():
    s = connected()
    s.on_ws_text(json.dumps({"COMMAND": "PATH_RENAMED", "DATA": {"OLD": "/ui"}}), now=1.0)
    assert not [a for a in s.flush_in(now=1.1) if isinstance(a, Rebuild)]


# -- on real sockets ------------------------------------------------------------------

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryClient, OscQueryServer      # noqa: E402


def until(condition, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.02)
    return condition()


def test_the_client_reads_the_changed_path_and_its_values_move_with_a_renaming():
    server = OscQueryServer("chg", http_port=0, osc_port=0, listen="localhost", announce=False)
    for i in range(30):
        server.add_float(f"/p/{i}", 0.5)
        server.add_float(f"/q/{i}", 0.5)
    targets = []
    answer = server._http

    async def counted(connection, request):
        if "?" not in request.path and request.headers.get("Upgrade", "").lower() != "websocket":
            targets.append(request.path)
        return await answer(connection, request)
    server._http = counted
    with server:
        client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="chg")
        with client:
            assert client.wait_connected(5)
            server.set("/q/3", 0.75)
            assert until(lambda: client.get("/q/3") == (0.75,), 3)
            for _ in range(5):          # a PATH_CHANGED has no public way out of the server yet
                server._ops.put(lambda: server.core._texts.append(json.dumps({"COMMAND": "PATH_CHANGED",
                                                                                "DATA": "/p"})))
            time.sleep(1.0)
            # the tree when it connects, and once the WebSocket is open; never for a change
            assert targets[:2] == ["/", "/"] and "/" not in targets[2:], targets
            assert 1 <= targets.count("/p") <= 2, targets
            server._ops.put(lambda: server.core._texts.append(json.dumps({"COMMAND": "PATH_RENAMED",
                                                                            "DATA": {"OLD": "/q", "NEW": "/r"}})))
            assert until(lambda: "/r/3" in client.parameters and "/q/3" not in client.parameters, 3)
            assert client.get("/r/3") == (0.75,)
            assert client.state == "connected"
            assert "/" not in targets[2:], targets


def test_the_batches_of_the_large_tree_bench_read_one_path_at_a_time_and_no_leaf():
    """8 batches as the server sends them: two leaves under two containers
    (PATH_ADDED and ATTRIBUTES_CHANGED with the node), then PATH_CHANGED at
    their common parent, a batch every frame while the parent is read."""
    s = connected()
    asked, in_flight, most = [], 0, 0

    def took(actions):
        nonlocal in_flight, most
        for f in fetches(actions):
            asked.append(f.path)
            in_flight += 1
            most = max(most, in_flight)

    def batch(i, now):
        for path in (f"/ui/n{i}", f"/ui/x/n{i}"):
            leaf = {"FULL_PATH": path, "TYPE": "f", "VALUE": [0.0], "ACCESS": 3}
            s.on_ws_text(json.dumps({"COMMAND": "PATH_ADDED", "DATA": leaf}), now=now)
            s.on_ws_text(json.dumps({"COMMAND": "ATTRIBUTES_CHANGED", "DATA": leaf}), now=now)
        s.on_ws_text(json.dumps({"COMMAND": "PATH_CHANGED", "DATA": "/ui"}), now=now)
        took(s.flush_in(now))

    def answer(now):
        nonlocal in_flight
        leaves = {a: 0.0 for a in s.tree.leaves if a.startswith("/ui/") and a.count("/") == 2}
        in_flight -= 1
        took(s.on_fetch("node", True, node("/ui", leaves), now=now, path="/ui", attempt=1))

    for i in range(8):
        batch(i, now=1.0 + i)
        if i in (3, 7):
            answer(now=1.5 + i)
    while in_flight:
        answer(now=20.0)
    assert set(asked) == {"/ui"} and most == 1
    assert len(asked) == 3
    assert all(f"/ui/n{i}" in s.tree.leaves for i in range(8))
