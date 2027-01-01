# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A function is listened to (0.8.0, R20 of the PRISM specification): a call
goes to every client that listens, its author excepted, once accepted. The
frames of tests/spec cover what the rule says on the wire; here, what they do
not: the 5 s of a judge, a client too slow, renames, two threads that answer."""

import http.client
import json
import logging
import threading
import time

import pytest

from prism_oscquery import server as core
from prism_oscquery import session as client_core
from prism_oscquery.osc import IMPULSE, decode_packet, encode_bundle, encode_message
from prism_oscquery.publish import ParDesc, leaf_of
from prism_oscquery.server import Called, Log, SendBinary, Server
from prism_oscquery.session import SendText, Session
from prism_oscquery.tree import parse_host_info, parse_tree

websockets = pytest.importorskip("websockets")
from websockets.sync.client import connect  # noqa: E402

from prism_oscquery.net import OscQueryClient, OscQueryServer  # noqa: E402


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def function(address, typetags="ff", listen=True):
    return leaf_of(ParDesc("", address, "Call", address=address, typetags=typetags, listen_calls=listen))


def listen(s, client, address="/hit", command="LISTEN"):
    s.ws_text(client, json.dumps({"COMMAND": command, "DATA": address}))


@pytest.fixture
def s():
    s = Server()
    s.change({"/hit": function("/hit"), "/a": leaf_of(ParDesc("", "/a", "Float", address="/a"))}, values={"/a": (0.5,)})
    for client in ("author", "b", "c"):
        s.ws_open(client, now=0.0)
        listen(s, client)
    s.flush_out()
    return s


def hit(*args, address="/hit"):
    return encode_message(address, args)


def sent(actions, client="b"):
    return [(m.address, *m.args) for a in actions if isinstance(a, SendBinary) and a.client == client
            for m in decode_packet(a.data)]


def handed(actions):
    return [a for a in actions if isinstance(a, Called)]


# -- the core of the server --------------------------------------------------------------

def test_a_call_keeps_its_place_among_values_and_goes_in_their_bundle(s):
    listen(s, "b", "/a")
    s.ws_binary("author", encode_bundle([hit(0.25, 0.5), encode_message("/a", [0.75]), hit(0.25, 0.5)]))
    s.flush_in()
    out = s.flush_out()
    assert sent(out) == [("/hit", 0.25, 0.5), ("/a", 0.75), ("/hit", 0.25, 0.5)]
    assert sent(out, "c") == [("/hit", 0.25, 0.5)] * 2 and sent(out, "author") == []


def test_a_client_that_listens_after_the_call_does_not_get_it(s):
    """Received, so accepted, before the LISTEN, in the same tick."""
    s.ws_open("late", now=0.0)
    s.ws_binary("author", hit(0.25, 0.5))
    listen(s, "late")
    listen(s, "c", command="IGNORE")
    s.flush_in()
    out = s.flush_out()
    assert sent(out, "b") == [("/hit", 0.25, 0.5)] and sent(out, "late") == sent(out, "c") == []


def test_the_arguments_leave_as_they_were_sent(s):
    """Beyond the TYPE published, with their own types; an impulse as an impulse; no tag as no tag."""
    for packet in (encode_message("/hit", [1, "x", True, None, 0.5]), encode_message("/hit", [IMPULSE]),
                   b"/hit\0\0\0\0,\0\0\0", encode_message("/hit", [0.5, 1], "[f]i")):
        s.ws_binary("author", packet)
        s.flush_in()
        assert [a.data for a in s.flush_out() if isinstance(a, SendBinary) and a.client == "b"] == [packet]


def test_a_client_that_never_sent_listen_gets_no_call_even_with_send_unlistened(s):
    s.send_unlistened = True
    s.ws_open("mute", now=0.0)
    s.ws_binary("author", hit(0.25, 0.5))
    s.flush_in()
    assert sent(s.flush_out(), "mute") == []


def test_calls_past_the_bound_of_a_tick_are_refused_and_counted(s, monkeypatch):
    monkeypatch.setattr(core, "MAX_CALLS", 3)
    for i in range(5):
        s.ws_binary("author", hit(float(i), 0.0))
    s.flush_in()
    assert [a[1] for a in sent(s.flush_out())] == [0.0, 1.0, 2.0]
    assert s.stats["calls_refused"] == 2


def test_a_function_renamed_or_removed_takes_its_calls_with_it(s):
    s.judge_calls = True
    s.ws_binary("author", hit(0.25, 0.5), now=1.0)
    s.ws_binary("author", hit(0.5, 0.75), now=1.0)
    s.ws_binary("author", hit(0.75, 1.0), now=1.0)
    first, second, _ = [a.number for a in handed(s.flush_in(1.0))]
    s.change(renamed=[("/hit", "/bol/hit")])
    assert s.answer_call(first, 1.1)
    s.accept_call(first)
    s.change(renamed=[("/bol", "/plate")])                  # accepted, not sent yet
    assert sent(s.flush_out()) == [("/plate/hit", 0.25, 0.5)]
    s.change(removed=["/plate"])
    assert not s.answer_call(second, 1.2) and s.stats["calls_refused"] == 2
    s.accept_call(second)
    assert sent(s.flush_out()) == []


def test_a_call_has_five_seconds(s):
    """From when it was received; an answer in time but applied after is taken."""
    s.judge_calls = True
    s.tick(10.0)
    for _ in range(3):
        s.ws_binary("author", hit(0.25, 0.5), now=10.0)
    s.ws_binary("author", hit(0.5, 0.75), now=12.0)
    a, b, c, later = [x.number for x in handed(s.flush_in(10.0))]
    assert s.answer_call(a, 14.99)
    assert not s.answer_call(b, 15.0)                       # too late, whether the tick ran or not
    said = [x.message for x in s.tick(15.01) if isinstance(x, Log) and "did not answer" in x.message]
    assert len(said) == 1 and s.stats["calls_refused"] == 2
    s.accept_call(a)
    assert sent(s.flush_out()) == [("/hit", 0.25, 0.5)]
    assert not s.answer_call(c, 15.02) and not s.answer_call(a, 15.02)
    assert s.answer_call(later, 16.9)
    s.refuse_call(later)
    assert s.stats["calls_refused"] == 3 and sent(s.flush_out()) == []


def test_a_slow_client_misses_calls_that_are_counted_and_the_others_none(s):
    s.calls_queue = 100
    waits = {"b": 0, "c": 0}
    size, got, said = len(hit(0.0, 0.0)), [], []
    for i in range(6):
        waits["b"] = [0, 90, 200, 100 - size, 100 - size + 1, 0][i]
        s.ws_binary("author", hit(float(i), 0.0))
        s.flush_in()
        out = s.flush_out(waits.get)
        got += [a[1] for a in sent(out)]
        said += [a.message for a in out if isinstance(a, Log)]
        assert [a[1] for a in sent(out, "c")] == [float(i)]
    assert got == [0.0, 3.0, 5.0] and s.stats["calls_lost"] == 3
    assert len(said) == 1 and "client b reads too slowly" in said[0]
    assert {c["CALLS_LOST"] for c in s.peers()["CLIENTS"]} == {0, 3}
    s.ws_close("b")
    s.ws_open("b", now=0.0)
    assert {c["CALLS_LOST"] for c in s.peers()["CLIENTS"]} == {0}               # since it connected


def test_a_value_is_not_left_out_for_a_slow_client(s):
    s.calls_queue = 1
    listen(s, "b", "/a")
    s.ws_binary("author", encode_bundle([hit(0.25, 0.5), encode_message("/a", [0.75])]))
    s.flush_in()
    assert sent(s.flush_out(lambda c: 10)) == [("/a", 0.75)]


def test_only_a_function_carries_the_attribute_and_proposal_only_says_nothing(s):
    s.change({"/w": leaf_of(ParDesc("", "/w", "Float", address="/w", writeonly=True)),
              "/quiet": function("/quiet", listen=False)})
    tree = json.loads("".join(s.tree_json("/")))["CONTENTS"]
    assert {n: tree[n].get("LISTEN_CALLS") for n in tree} == {"a": None, "hit": True, "quiet": False, "w": None}
    s.ws_text("b", "/hit?LISTEN_CALLS&TYPE")
    p = Server(proposal_only=True)
    p.change({"/hit": function("/hit")})
    p.ws_open("a")
    p.ws_open("b")
    listen(p, "b")
    assert "LISTEN_CALLS" not in "".join(p.tree_json("/")) + json.dumps(p.host_info()) + json.dumps(p.node("/hit"))
    assert p.http("/hit", {"LISTEN_CALLS": ""}).code == 400
    p.ws_binary("a", hit(0.25, 0.5))
    p.flush_in()
    assert sent(p.flush_out()) == []


# -- OscQueryServer -----------------------------------------------------------------------

@pytest.fixture
def server():
    s = OscQueryServer("bol", http_port=0, osc_port=0, listen="localhost", announce=False)
    s.add_call("/hit", "ff", listen=True)
    s.add_call("/go", listen=True)
    s.add_call("/mixed", "fis", listen=True)
    s.add_call("/quiet", "ff")
    s.add_float("/a", 0.5)
    with s:
        yield s


def follow(server, **options):
    c = OscQueryClient(host="127.0.0.1", port=server.http_port, **options)
    c.got = []
    c.on_call(c.got.append)
    c.start()
    assert c.wait_connected(5)
    assert until(lambda: any(p["PORT"] and "/hit" in p["LISTEN"] for p in server.peers()["CLIENTS"])
                 or options.get("listen") == "none")
    return c


def test_the_host_calls_with_the_types_published(server):
    c = follow(server)
    try:
        assert until(lambda: server.listeners("/mixed") == 1)
        server.call("/hit", 1, 0)
        server.call("/hit", (1, 0))
        server.call("/go")
        server.call("/mixed", 1, 60.0, "a")
        assert until(lambda: len(c.got) == 4)
        assert [(x.address, x.args) for x in c.got] == [("/hit", (1.0, 0.0))] * 2 + [("/go", ()), ("/mixed", (1.0, 60, "a"))]
        assert all(x.client is None and x.number == 0 and abs(time.monotonic() - x.arrived) < 5 for x in c.got)
        for wrong in (("/hit", 1.0), ("/quiet", 1.0, 1.0), ("/a", 1.0), ("/hit", "x", 1.0), ("/mixed", 1.0, 2 ** 40, "a")):
            with pytest.raises(ValueError):
                server.call(*wrong)
        with pytest.raises(KeyError):
            server.call("/nothing")
    finally:
        c.close()


def test_two_threads_answer_the_same_calls_and_each_is_answered_once(server):
    c, waiting, yes = follow(server), [], []
    server.on_call(waiting.append, judge=True)
    try:
        with connect(f"ws://127.0.0.1:{server.http_port}") as author:
            for i in range(500):
                author.send(hit(float(i), 0.0))
            assert until(lambda: len(waiting) == 500)
            assert c.got == []
            accepted = [threading.Thread(target=lambda: yes.extend(x for x in list(waiting) if server.accept_call(x)))
                        for _ in range(4)]
            for t in accepted:
                t.start()
            for t in accepted:
                t.join()
            assert until(lambda: len(c.got) >= 500)
            time.sleep(0.1)
        assert sorted(x.args[0] for x in c.got) == [float(i) for i in range(500)]
        assert len(yes) == 500 and not server.refuse_call(waiting[0]) and server.calls_refused == 0
    finally:
        c.close()


def test_a_call_that_waits_for_nothing_cannot_be_answered(server):
    calls = []
    server.on_call(calls.append)
    with connect(f"ws://127.0.0.1:{server.http_port}") as author:
        author.send(hit(0.25, 0.5))
        assert until(lambda: calls)
    with pytest.raises(ValueError):
        server.accept_call(calls[0])


def test_the_host_is_told_that_it_answers_too_late(server, monkeypatch):
    monkeypatch.setattr(core, "CALL_TIMEOUT", 0.2)
    waiting = []
    server.on_call(waiting.append, judge=True)
    with connect(f"ws://127.0.0.1:{server.http_port}") as author:
        author.send(hit(0.25, 0.5))
        assert until(lambda: server.calls_refused == 1)
    assert server.accept_call(waiting[0]) is False and server.refuse_call(waiting[0]) is False
    time.sleep(0.05)
    assert server.calls_refused == 1


def test_a_client_that_does_not_read_misses_calls_and_keeps_its_connection(caplog):
    caplog.set_level(logging.INFO, "prism_oscquery")
    s = OscQueryServer("bol", http_port=0, osc_port=0, listen="localhost", announce=False, calls_queue=1 << 20)
    s.add_call("/big", "is", listen=True)
    text, count = "x" * 65536, 1500
    with s, connect(f"ws://127.0.0.1:{s.http_port}", max_queue=1, max_size=None, compression=None) as slow:
        slow.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/big"}))
        assert until(lambda: s.listeners("/big") == 1)
        for i in range(count):          # 94 MiB: past what the system and the queue hold
            s.call("/big", i, text)
            if i % 8 == 7:
                time.sleep(0.004)
        assert until(lambda: s.calls_lost > 0)
        s._ask(lambda: None)
        lost = s.peers()["CLIENTS"][0]["CALLS_LOST"]
        got = []
        while len(got) < count - lost:
            got += [m.args[0] for m in decode_packet(slow.recv(timeout=5))]
        assert got == sorted(set(got)) and len(got) + s.calls_lost == count and lost == s.calls_lost
        s.call("/big", count, text)
        assert decode_packet(slow.recv(timeout=5))[0].args[0] == count          # the connection holds
    assert len([r for r in caplog.records if "reads too slowly" in r.getMessage()]) == 1


def test_a_program_with_udp_only_listens_to_a_function(server):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as screen:
        screen.bind(("127.0.0.1", 0))
        screen.settimeout(2)
        client = server.udp_open("127.0.0.1", screen.getsockname()[1])
        server.udp_listen(client, "/hit")
        assert until(lambda: server.listeners("/hit") == 1)
        server.call("/hit", 0.25, 0.5)
        assert screen.recv(65536) == hit(0.25, 0.5)


# -- OscQueryClient -----------------------------------------------------------------------

def test_two_players_make_the_same_call_and_each_gets_the_other_s(server):
    """The same bytes as its own call are not its echo."""
    one, two = follow(server), follow(server)
    try:
        assert until(lambda: server.listeners("/hit") == 2)
        for _ in range(3):
            one.call("/hit", 0.25, 0.5)
            two.call("/hit", 0.25, 0.5)
        assert until(lambda: len(one.got) >= 3 and len(two.got) >= 3)
        time.sleep(0.2)
        assert [x.args for x in one.got] == [x.args for x in two.got] == [(0.25, 0.5)] * 3
    finally:
        one.close()
        two.close()


def test_a_call_reaches_on_call_and_neither_on_change_nor_get(server):
    c, changed = follow(server), []
    c.on_change(lambda *a: changed.append(a))
    try:
        server.call("/hit", 0.25, 0.5)
        server.call("/go")
        assert until(lambda: len(c.got) == 2)
        c.ignore("/hit")
        assert until(lambda: server.listeners("/hit") == 0)
        server.call("/hit", 0.5, 0.5)
        server.call("/go")
        assert until(lambda: len(c.got) == 3) and [x.address for x in c.got] == ["/hit", "/go", "/go"]
        assert changed == [] and c.get("/hit") is None
    finally:
        c.close()


def test_a_function_published_renamed_and_removed_while_connected(server):
    c = follow(server)
    try:
        server.add_call("/new/fn", "fis", listen=True)          # a type that makes no parameter
        assert until(lambda: server.listeners("/new/fn") == 1)
        server.rename("/new", "/moved")
        server.call("/moved/fn", 0.5, 1, "a")
        assert until(lambda: c.got) and (c.got[0].address, c.got[0].args) == ("/moved/fn", (0.5, 1, "a"))
        server.remove("/moved")
        assert until(lambda: server.listeners("/moved/fn") == 0)        # its LISTEN went with it
        server.add_call("/moved/fn", "fis", listen=True)
        assert until(lambda: server.listeners("/moved/fn") == 1)
        server.call("/moved/fn", 0.5, 2, "b")
        assert until(lambda: len(c.got) == 2)
    finally:
        c.close()


def test_a_function_is_listened_to_again_after_a_reconnection():
    port, clients = 0, []
    for turn in range(2):
        s = OscQueryServer("bol", http_port=port, osc_port=0, listen="localhost", announce=False)
        s.add_call("/mixed", "fis", listen=True)
        with s:
            port = s.http_port
            if not clients:
                c = OscQueryClient(host="127.0.0.1", port=port, listen=["/mixed"])
                c.got = []
                c.on_call(c.got.append)
                clients.append(c.start())
            assert until(lambda: s.listeners("/mixed") == 1, 10)
            s.call("/mixed", 0.5, turn, "a")
            assert until(lambda: len(c.got) == turn + 1)
    clients[0].close()


# -- the session ---------------------------------------------------------------------------

def session(functions, extensions, listening="all"):
    x = Session(listening=listening)
    x.connect("192.0.2.1", 7110, 0.0)
    x.info = parse_host_info({"NAME": "d", "OSC_PORT": 7111, "EXTENSIONS": {"OSC_STREAMING": True, **extensions}})
    x._apply_tree(parse_tree({"FULL_PATH": "/", "CONTENTS": {a[1:]: {"FULL_PATH": a, "TYPE": "ff", "ACCESS": 2, **f}
                                                               for a, f in functions.items()}}))
    x.state = "opening"
    return x, [json.loads(a.text)["DATA"] for a in x.on_ws_open(0.0) if isinstance(a, SendText)]


def test_listen_goes_only_where_the_device_says_so():
    tree = {"/yes": {"LISTEN_CALLS": True}, "/no": {"LISTEN_CALLS": False}, "/unsaid": {}, "/odd": {"LISTEN_CALLS": 1},
            "/w": {"VALUE": [0.5, 0.5]}}
    assert session(tree, {"LISTEN_CALLS": True})[1] == ["/w", "/yes"]
    assert session(tree, {})[1] == ["/w"]


def test_a_function_that_becomes_listened_to_gets_its_listen():
    x, _ = session({"/hit": {"LISTEN_CALLS": False}}, {"LISTEN_CALLS": True})
    for said, expected in ((True, ["/hit"]), (False, []), (True, ["/hit"])):
        node = {"FULL_PATH": "/hit", "TYPE": "ff", "ACCESS": 2, "LISTEN_CALLS": said}
        x.on_ws_text(json.dumps({"COMMAND": "ATTRIBUTES_CHANGED", "DATA": node}), 1.0)
        assert [json.loads(a.text)["DATA"] for a in x.flush_in(1.0) if isinstance(a, SendText)] == expected


def test_a_call_received_with_the_rename_of_its_function_is_kept():
    x, _ = session({"/hit": {"LISTEN_CALLS": True}}, {"LISTEN_CALLS": True}, listening=["/hit"])
    x.on_ws_binary(hit(0.25, 0.5), 1.0)
    x.on_ws_text(json.dumps({"COMMAND": "PATH_RENAMED", "DATA": {"OLD": "/hit", "NEW": "/bol"}}), 1.0)
    x.on_ws_binary(hit(0.5, 0.75, address="/bol"), 1.0)
    calls = [c for a in x.flush_in(1.0) if isinstance(a, client_core.Called) for c in a.calls]
    assert [c[:2] for c in calls] == [("/hit", (0.25, 0.5)), ("/bol", (0.5, 0.75))]


def test_calls_past_the_bound_of_the_client_are_counted_and_said(monkeypatch):
    monkeypatch.setattr(client_core, "MAX_CALLS", 2)
    x, _ = session({"/hit": {"LISTEN_CALLS": True}}, {"LISTEN_CALLS": True})
    said = x.on_ws_binary(encode_bundle([hit(float(i), 0.0) for i in range(5)]), 1.0)
    assert x.stats["calls_dropped"] == 3 and "3 calls dropped" in said[0].message


def test_the_attribute_over_http(server):
    c = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=5)
    c.request("GET", "/quiet?LISTEN_CALLS")
    assert json.loads(c.getresponse().read()) == {"LISTEN_CALLS": False}
    c.close()
