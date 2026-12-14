# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A client reads the value again after its LISTEN, on real sockets.

A value the device changes between the reading of the tree and the moment its
LISTEN reaches the device is never sent: the device sends nothing for a leaf
nobody listens to."""

import time

import pytest

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryClient, OscQueryServer  # noqa: E402


def until(condition, seconds=4.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.005)
    return condition()


def test_a_leaf_listened_to_after_the_device_changed_it_gets_its_value():
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/a", 0.25)
    server.start()
    client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py", listen="none").start()
    try:
        assert client.wait_connected(5)
        assert until(lambda: client.get("/a") == (0.25,))
        server.set("/a", 0.75)                  # nobody listens: the device sends nothing
        assert until(lambda: server.get("/a") == (0.75,))
        time.sleep(0.1)
        client.listen("/a")
        assert until(lambda: client.get("/a") == (0.75,), 2.0), client.get("/a")
    finally:
        client.close()
        server.close()


# -- the core Session, without sockets ----------------------------------------

import json  # noqa: E402

from prism_oscquery.osc import encode_message  # noqa: E402
from prism_oscquery.session import Fetch, Log, SendText, Session, SetValues  # noqa: E402

LAN = "192.0.2.10"


def of(actions, kind):
    return [a for a in actions if isinstance(a, kind)]


def reads(actions):
    return [t.text for t in of(actions, SendText) if not t.text.startswith("{")]


def session(demo_tree, demo_host_info, **kw):
    s = Session(read_after_listen=True, **kw)
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    return s, s.on_ws_open(now=0.3)


def applied(s, now):
    return dict(u for a in of(s.flush_in(now), SetValues) for u in a.updates)


def test_off_by_default_nothing_follows_listen(demo_tree, demo_host_info):
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    sent = of(s.on_ws_open(now=0.3), SendText)
    assert all(json.loads(t.text)["COMMAND"] == "LISTEN" for t in sent)


def test_each_listen_is_followed_by_its_reading(demo_tree, demo_host_info):
    _, a = session(demo_tree, demo_host_info)
    texts = [t.text for t in of(a, SendText)]
    for i, t in enumerate(texts):
        if t.startswith("{") and json.loads(t)["COMMAND"] == "LISTEN":
            assert texts[i + 1] == json.loads(t)["DATA"] + "?VALUE&FULL_PATH"


def test_answers_are_matched_by_full_path_whatever_their_order(demo_tree, demo_host_info):
    s, _ = session(demo_tree, demo_host_info)
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/voices", "VALUE": 7}), now=0.4)
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/gain", "VALUE": -3.0}), now=0.4)
    s.on_ws_text(json.dumps({"FULL_PATH": "/nowhere", "VALUE": 1.0}), now=0.4)     # never asked
    got = applied(s, 0.5)
    assert got["/ui/gain"] == (-3.0,) and got["/ui/voices"] == (7,)
    assert "/nowhere" not in got


def test_an_answer_is_taken_once(demo_tree, demo_host_info):
    s, _ = session(demo_tree, demo_host_info)
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/gain", "VALUE": -3.0}), now=0.4)
    assert applied(s, 0.5) == {"/ui/gain": (-3.0,)}
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/gain", "VALUE": -6.0}), now=0.6)    # not asked again
    assert applied(s, 0.7) == {}


def test_a_value_before_the_answer_wins(demo_tree, demo_host_info):
    s, _ = session(demo_tree, demo_host_info)
    s.on_ws_binary(encode_message("/ui/gain", [-1.0], "f"), now=0.35)
    s.flush_in(0.36)
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/gain", "VALUE": -3.0}), now=0.4)
    assert applied(s, 0.5) == {}


def test_a_write_since_the_reading_wins(demo_tree, demo_host_info):
    s, _ = session(demo_tree, demo_host_info)
    s.user_change("/ui/gain", [-20.0])
    s.flush_out(0.35)
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/gain", "VALUE": -3.0}), now=0.4)
    assert applied(s, 0.5) == {}


def test_a_write_of_the_same_frame_wins_over_the_answer(demo_tree, demo_host_info):
    """The host hands its changes before flush_in(): the answer, older, is dropped."""
    s, _ = session(demo_tree, demo_host_info)
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/gain", "VALUE": -3.0}), now=0.4)
    s.user_change("/ui/gain", [-20.0])
    assert applied(s, 0.5) == {}


def test_the_node_of_a_tree_change_is_no_answer(demo_tree, demo_host_info):
    s, _ = session(demo_tree, demo_host_info)
    a = s.on_ws_text(json.dumps({"FULL_PATH": "/ui/gain", "VALUE": -3.0, "TYPE": "f"}), now=0.4)
    assert of(a, Log)               # an unknown text, as before
    assert applied(s, 0.5) == {}


def test_a_device_silent_on_the_websocket_is_read_over_http(demo_tree, demo_host_info):
    s, a = session(demo_tree, demo_host_info, listen_reads_http=2)
    asked = sorted(r.split("?")[0] for r in reads(a))
    assert s.tick(1.0) == []
    a = s.tick(1.4)
    fetches = of(a, Fetch)
    assert [f.purpose for f in fetches] == ["listened", "listened"]       # two at a time
    a = s.on_fetch("listened", True, json.dumps({"VALUE": -3.0}), now=1.5, path=fetches[0].path, attempt=s.attempt)
    assert len(of(a, Fetch)) == 1                                         # the next one
    got = applied(s, 1.6)
    assert list(got) == [fetches[0].path]
    done = {fetches[0].path, fetches[1].path, of(a, Fetch)[0].path}
    assert done <= set(asked)
    # a LISTEN from now on is read over HTTP at once
    s.ignore(["/ui/gain"])
    s.flush_out(1.7)
    a = s.listen(["/ui/gain"])
    assert not reads(a)


def test_an_answer_on_the_websocket_brings_the_device_back(demo_tree, demo_host_info):
    s, _ = session(demo_tree, demo_host_info, listen_reads_http=1)
    s.tick(1.4)                     # gone over to HTTP
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/voices", "VALUE": 9}), now=1.45)
    assert applied(s, 1.5).get("/ui/voices") == (9,)
    s.ignore(["/ui/voices"])
    s.flush_out(1.6)
    assert reads(s.listen(["/ui/voices"])) == ["/ui/voices?VALUE&FULL_PATH"]


def test_a_reading_left_unanswered_is_asked_over_http(demo_tree, demo_host_info):
    s, _ = session(demo_tree, demo_host_info)
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/voices", "VALUE": 9}), now=0.4)   # the device answers
    assert of(s.tick(3.0), Fetch) == []
    late = [f for f in of(s.tick(5.4), Fetch) if f.purpose == "listened"]
    assert late and "/ui/voices" not in [f.path for f in late]


def test_pulses_and_write_only_leaves_are_not_read():
    tree = {"FULL_PATH": "/", "CONTENTS": {
        "go": {"FULL_PATH": "/go", "TYPE": "I", "ACCESS": 3},
        "w": {"FULL_PATH": "/w", "TYPE": "f", "ACCESS": 2},
        "r": {"FULL_PATH": "/r", "TYPE": "f", "ACCESS": 3, "VALUE": [0.5]}}}
    info = {"NAME": "d", "OSC_TRANSPORT": "UDP", "EXTENSIONS": {"LISTEN": True, "OSC_STREAMING": True}}
    s = Session(read_after_listen=True)
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(info), now=0.1)
    s.on_fetch("tree", True, json.dumps(tree), now=0.2)
    assert reads(s.on_ws_open(now=0.3)) == ["/r?VALUE&FULL_PATH"]


# -- under load, on real sockets ------------------------------------------------

LEAVES = 20000
FINAL = 500000


def stale_after_load(read_after_listen, wait):
    """Leaves whose final value the client does not hold: the device changes
    every leaf once, when the first LISTEN reaches it, while the others are
    still on their way. Each leaf ends on a value of its own, so that an
    answer given to another leaf would show."""
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    with server.batch():
        for i in range(LEAVES):
            server.add_int(f"/p/{i // 100}/v{i}", i, min=0, max=FINAL * 2)
    fired = []

    def first(address, listening, count, why):
        if not fired:
            fired.append(address)
            for i in range(LEAVES):
                server.set(f"/p/{i // 100}/v{i}", FINAL + i)
    server.on_listen(first)
    server.start()
    client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py",
                            read_after_listen=read_after_listen).start()
    try:
        assert client.wait_connected(20)
        want = {f"/p/{i // 100}/v{i}": (FINAL + i,) for i in range(LEAVES)}

        def stale():
            return [a for a, v in want.items() if client.get(a) != v]
        until(lambda: not stale(), wait)
        return stale(), fired
    finally:
        client.close()
        server.close()


def test_under_load_every_reading_gets_the_value_of_its_own_leaf():
    stale, fired = stale_after_load(True, 30.0)
    assert fired
    assert stale == []


def test_under_load_without_the_reading_leaves_stay_stale():
    """What the reading fixes: the same run without it."""
    stale, fired = stale_after_load(False, 3.0)
    assert fired
    assert len(stale) > LEAVES // 2


def test_a_device_that_answers_nothing_on_the_websocket_is_read_over_http():
    """A server of the proposal only answers no query on the WebSocket."""
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False, proposal_only=True)
    server.add_float("/a", 0.25)
    server.start()
    client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py", listen="none").start()
    try:
        assert client.wait_connected(5)
        server.set("/a", 0.75)
        assert until(lambda: server.get("/a") == (0.75,))
        time.sleep(0.1)
        client.listen("/a")
        assert until(lambda: client.get("/a") == (0.75,), 4.0), client.get("/a")
        assert client.session._lr_mode == "http"
    finally:
        client.close()
        server.close()


# -- the core Server answers a query on the WebSocket ---------------------------

from prism_oscquery.publish import ParDesc  # noqa: E402
from prism_oscquery.server import SendText as ServerText, Server  # noqa: E402


def served(**kw):
    s = Server(**kw)
    s.update([ParDesc("Level", "Level", "Float", address="/a/level"),
              ParDesc("Out", "Out", "Float", address="/a/out", writeonly=True)], {"/a/level": (0.5,)})
    s.ws_open("c")
    return s


def test_the_server_answers_value_and_full_path_on_the_websocket():
    s = served()
    a = s.ws_text("c", "/a/level?VALUE&FULL_PATH")
    assert [json.loads(t.text) for t in of(a, ServerText)] == [{"FULL_PATH": "/a/level", "VALUE": [0.5]}]


def test_the_server_gives_no_value_of_a_write_only_leaf():
    a = served().ws_text("c", "/a/out?VALUE&FULL_PATH")
    assert [json.loads(t.text) for t in of(a, ServerText)] == [{"FULL_PATH": "/a/out"}]


def test_the_server_answers_nothing_for_a_path_it_does_not_have_nor_under_proposal_only():
    assert of(served().ws_text("c", "/nowhere?VALUE&FULL_PATH"), ServerText) == []
    assert of(served().ws_text("c", "/a?VALUE&FULL_PATH"), ServerText) == []
    assert of(served(proposal_only=True).ws_text("c", "/a/level?VALUE&FULL_PATH"), ServerText) == []


def test_a_reading_waiting_is_no_object_the_garbage_collector_tracks(demo_tree, demo_host_info):
    """342,992 lists, one per reading, were enough to start one more full
    collection (about 230 ms) after the connection to a large tree."""
    import gc
    s, _ = session(demo_tree, demo_host_info)
    assert s._lr_waiting and not any(gc.is_tracked(v) for v in s._lr_waiting.values())


def test_two_readings_of_one_address_are_answered_in_their_order(demo_tree, demo_host_info):
    s, _ = session(demo_tree, demo_host_info)
    s.ignore(["/ui/gain"])
    s.flush_out(0.31)
    assert reads(s.listen(["/ui/gain"])) == ["/ui/gain?VALUE&FULL_PATH"]      # a second reading waits
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/gain", "VALUE": -3.0}), now=0.4)
    s.on_ws_binary(encode_message("/ui/gain", [-1.0], "f"), now=0.41)        # newer than the first only
    assert applied(s, 0.42) == {"/ui/gain": (-1.0,)}
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/gain", "VALUE": -5.0}), now=0.5)
    assert applied(s, 0.6) == {}        # the second was asked before that value: older


def test_late_readings_are_found_without_walking_the_others(demo_tree, demo_host_info):
    s, _ = session(demo_tree, demo_host_info)
    s.on_ws_text(json.dumps({"FULL_PATH": "/ui/voices", "VALUE": 9}), now=0.4)   # the device answers
    s.ignore(["/ui/voices"])
    s.flush_out(3.0)
    s.listen(["/ui/voices"])            # asked at 3.0: not late at 5.4
    late = sorted(f.path for f in of(s.tick(5.4), Fetch) if f.purpose == "listened")
    assert "/ui/voices" not in late and late
    assert "/ui/voices" in s._lr_waiting


# -- readings waiting at once on the WebSocket (LISTEN_READS_WS) -------------------

def path_of(reading):
    return reading.split("?")[0]


def test_at_most_listen_reads_ws_readings_wait_at_once(demo_tree, demo_host_info):
    """A device answers a few readings at a time, not one per leaf at once:
    31,487 at once held a server's HTTP for seconds (0.6.0)."""
    _, a = session(demo_tree, demo_host_info)
    every = reads(a)
    assert len(every) > 3
    s, a = session(demo_tree, demo_host_info, listen_reads_ws=2)
    asked = reads(a)
    assert len(asked) == 2                                  # the others are held
    answered, now = 0, 0.4
    while answered < len(asked):
        asked += reads(s.on_ws_text(json.dumps({"FULL_PATH": path_of(asked[answered])}), now=now))
        answered += 1
        asked += reads(s.flush_out(now))
        assert len(asked) - answered <= 2
        now += 0.01
    assert asked == every                                   # every one, in the order of their LISTEN


def test_readings_held_go_over_http_when_the_device_answers_none(demo_tree, demo_host_info):
    _, a = session(demo_tree, demo_host_info)
    every = {path_of(r) for r in reads(a)}
    s, a = session(demo_tree, demo_host_info, listen_reads_ws=2)
    assert len(reads(a)) == 2
    s.tick(1.4)                                             # nothing came: the device is read over HTTP
    assert s._lr_mode == "http"
    assert reads(s.flush_out(1.5)) == []                    # none on the WebSocket any more
    assert set(s._lr_http) | set(s._lr_reading) == every and not s._lr_held


def test_a_leaf_ignored_before_its_reading_went_is_not_read(demo_tree, demo_host_info):
    s, a = session(demo_tree, demo_host_info, listen_reads_ws=1)
    first = reads(a)[0]
    held = s._lr_held[0]
    s.ignore([held])
    s.flush_out(0.35)
    s.on_ws_text(json.dumps({"FULL_PATH": path_of(first)}), now=0.4)
    assert held not in [path_of(r) for r in reads(s.flush_out(0.45))]


def test_an_answer_lets_the_next_reading_held_go_at_once(demo_tree, demo_host_info):
    """A reading held goes when an answer frees its place, not at the next tick:
    one tick of the client's 60 per second let 256 go, and 342,992 readings
    took 22.6 s where every LISTEN took 5.6 s."""
    _, a = session(demo_tree, demo_host_info)
    every = reads(a)
    s, a = session(demo_tree, demo_host_info, listen_reads_ws=2)
    asked = reads(a)
    answered, now = 0, 0.4
    while answered < len(asked):
        asked += reads(s.on_ws_text(json.dumps({"FULL_PATH": path_of(asked[answered])}), now=now))
        answered += 1
        assert len(asked) - answered == min(2, len(every) - answered)   # the window stays full, no tick between
        now += 0.01
    assert asked == every
