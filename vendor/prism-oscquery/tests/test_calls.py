# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A function of the host (0.7.0): each message to it is a call, handed over
in the order received with the arguments sent, where a parameter keeps only
the last value of a tick."""

import http.client
import json
import socket
import time

import pytest

from prism_oscquery import server as core
from prism_oscquery.osc import IMPULSE, decode_packet, encode_bundle, encode_message
from prism_oscquery.publish import ParDesc, leaf_of
from prism_oscquery.server import SendBinary, Server


def leaves():
    return {"/fn": leaf_of(ParDesc("", "/fn", "Call", "a function", address="/fn", typetags="if")),
            "/a": leaf_of(ParDesc("", "/a", "Float", address="/a"))}


@pytest.fixture
def s():
    s = Server()
    s.change(leaves(), values={"/a": (0.5,)})
    s.flush_out()
    s.ws_open("c")
    return s


def called(actions):
    return [(a.address, a.args) for a in actions if type(a).__name__ == "Called"]


@pytest.mark.parametrize("fast", [True, False])
def test_every_message_of_a_bundle_is_a_call_in_order(s, fast, monkeypatch):
    monkeypatch.setattr(core, "FAST_DECODE", fast)
    s.ws_binary("c", encode_bundle([encode_message("/fn", [i, 0.5]) for i in range(4)]), 7.0)
    actions = s.flush_in(8.0)
    assert called(actions) == [("/fn", (i, 0.5)) for i in range(4)]
    assert {(a.origin, a.arrived) for a in actions if type(a).__name__ == "Called"} == {("c", 7.0)}
    assert called(s.flush_in(9.0)) == []


def test_the_arguments_are_those_sent_whatever_the_type_published(s):
    sent = [[], ["text", True, None], [1.5], [1, 2, 3, 4, 5, 6]]
    for args in sent:
        s.ws_binary("c", encode_message("/fn", args))
    s.ws_binary("c", encode_message("/fn", [IMPULSE]))      # an impulse: a call without argument
    assert called(s.flush_in()) == [("/fn", tuple(a)) for a in sent] + [("/fn", ())]
    assert s.stats["refused"] == 0


def test_a_bundle_mixes_calls_and_parameters(s):
    s.ws_binary("c", encode_bundle([encode_message("/a", [0.1]), encode_message("/fn", [1]),
                                    encode_message("/a", [0.25]), encode_message("/fn", [2])]))
    assert called(s.flush_in()) == [("/fn", (1,)), ("/fn", (2,))]
    assert s.values["/a"] == (0.25,)


def test_past_the_limit_calls_are_counted_and_dropped(s, monkeypatch):
    monkeypatch.setattr(core, "MAX_CALLS", 3, raising=False)
    for i in range(5):
        s.ws_binary("c", encode_message("/fn", [i]))
    assert called(s.flush_in()) == [("/fn", (0,)), ("/fn", (1,)), ("/fn", (2,))]
    assert s.stats["dropped"] == 2


def test_a_function_has_no_value_and_is_never_sent(s):
    assert s.node("/fn") == {"FULL_PATH": "/fn", "TYPE": "if", "ACCESS": 2, "DESCRIPTION": "a function", "CRITICAL": True,
                             "LISTEN_CALLS": False}
    assert s.http("/fn", {"VALUE": ""}).code == 204
    s.ws_text("c", json.dumps({"COMMAND": "LISTEN", "DATA": "/fn"}))
    s.ws_binary("c", encode_message("/fn", [1]))
    s.flush_in()
    s.frame_values({"/fn": (1,)})                           # a host that reads everything it has
    assert s.applied("/fn", (1,), "c", (1,)) == []
    assert [a for a in s.flush_out() if isinstance(a, SendBinary)] == [] and "/fn" not in s.values


def test_a_call_waiting_follows_a_rename_and_goes_with_the_function(s):
    s.ws_binary("c", encode_message("/fn", [1]))
    s.change(renamed=[("/fn", "/moved")])
    assert called(s.flush_in()) == [("/moved", (1,))]
    s.ws_binary("c", encode_message("/moved", [1]))
    s.change(removed=["/moved"])
    assert called(s.flush_in()) == []


def test_a_leaf_of_the_host_says_it_is_a_function():
    """A host that makes its own Leaf, of any kind: `call` alone decides."""
    from dataclasses import replace
    s = Server(defer_writes=True)
    s.change({"/n": replace(leaf_of(ParDesc("", "/n", "Float", address="/n", writeonly=True)), call=True)})
    s.udp(encode_bundle([encode_message("/n", [0.1]), encode_message("/n", [0.2])]), ("192.0.2.1", 9))
    assert [round(a, 3) for _, (a,) in called(s.flush_in())] == [0.1, 0.2]


# -- on real sockets ---------------------------------------------------------------

def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def test_on_call_hands_every_call_over():
    pytest.importorskip("websockets")
    from prism_oscquery.net import OscQueryServer
    calls, writes = [], []
    server = OscQueryServer("w", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_call("/transport/jump", "f", "beats to jump by")
    server.add_call("/transport/stop")
    server.add_float("/a", 0.5)
    server.on_call(calls.append)
    server.on_write(writes.append)
    with server, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
        t = time.monotonic()
        out.sendto(encode_bundle([encode_message("/transport/jump", [float(i)]) for i in range(4)]
                                 + [encode_message("/a", [0.25]), encode_message("/transport/stop")]),
                   ("127.0.0.1", server.osc_port))
        assert until(lambda: len(calls) == 5 and writes)
        assert [(c.address, c.args) for c in calls] == [("/transport/jump", (float(i),)) for i in range(4)] \
            + [("/transport/stop", ())]
        assert calls[0].client[0] == "udp" and t <= calls[0].arrived <= time.monotonic()
        assert server.get("/a") == (0.25,) and server.get("/transport/stop") is None
        with pytest.raises(ValueError):
            server.set("/transport/jump", 1.0)
        c = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=3)
        c.request("GET", "/transport/stop")
        node = json.loads(c.getresponse().read())
        c.close()
        assert (node["TYPE"], node["ACCESS"]) == ("I", 2) and "VALUE" not in node
        server.rename("/transport", "/play")
        assert until(lambda: "/play/stop" in server.core.leaves)
        out.sendto(encode_message("/play/stop"), ("127.0.0.1", server.osc_port))
        assert until(lambda: len(calls) == 6) and calls[-1].address == "/play/stop"
    with pytest.raises(ValueError):
        server.add_call("/bad", "x")


def test_the_client_of_this_package_calls_a_function():
    """The client sees an impulse where no type is given."""
    pytest.importorskip("websockets")
    from prism_oscquery.net import OscQueryClient, OscQueryServer
    calls = []
    server = OscQueryServer("w", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_call("/stop")
    server.on_call(calls.append)
    with server, OscQueryClient("127.0.0.1", server.http_port) as client:
        assert client.wait_connected(5)
        client.pulse("/stop")
        client.pulse("/stop")
        assert until(lambda: len(calls) == 2)
        assert [c.args for c in calls] == [(), ()]


def test_a_message_as_sent_is_what_decode_packet_gives():
    (m,) = decode_packet(encode_message("/fn", [1, "a"]))
    assert m.args == (1, "a")
