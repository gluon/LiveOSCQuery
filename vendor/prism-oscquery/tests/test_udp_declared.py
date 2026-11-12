# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A client that writes over UDP says which port its values leave from, to a
server that declares OSC_STREAMING, the only sign that it knows the command.

The server can only skip the echo of a datagram if it knows which WebSocket
client sent it. libossia reads LOCAL_SENDER_PORT only when LOCAL_SERVER_PORT
is there and is not 0, and then sends its non critical values to that port:
so the client declares one socket for both, and reads it.
"""

import json

import pytest

from prism_oscquery.osc import decode_packet, encode_message
from prism_oscquery.server import SendBinary as ServerBinary
from prism_oscquery.server import Server
from prism_oscquery.publish import ParDesc
from prism_oscquery.session import SendText, SendUdp, Session, SetValues

LAN = "192.0.2.10"
PORT = 50123


def udp_only(info):
    info = dict(info)
    info["EXTENSIONS"] = {k: v for k, v in info.get("EXTENSIONS", {}).items() if k != "OSC_STREAMING"}
    return info


def opened(tree, info, udp_port=PORT, write_udp=False):
    s = Session(udp_port=udp_port, client_name="py", write_udp=write_udp)
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(info), now=0.1)
    s.on_fetch("tree", True, json.dumps(tree), now=0.2)
    return s, s.on_ws_open(now=0.3)


def commands(actions):
    return [json.loads(a.text) for a in actions if isinstance(a, SendText)]


def declarations(actions):
    return [c for c in commands(actions) if c["COMMAND"] == "START_OSC_STREAMING"]


def test_a_client_writing_over_udp_declares_its_port_for_both_roles(demo_tree, demo_host_info):
    _, actions = opened(demo_tree, demo_host_info, write_udp=True)
    assert declarations(actions) == [
        {"COMMAND": "START_OSC_STREAMING", "DATA": {"LOCAL_SERVER_PORT": PORT, "LOCAL_SENDER_PORT": PORT}}]


def test_the_declaration_comes_before_any_listen(demo_tree, demo_host_info):
    _, actions = opened(demo_tree, demo_host_info, write_udp=True)
    kinds = [c["COMMAND"] for c in commands(actions)]
    assert "LISTEN" in kinds
    assert kinds.index("START_OSC_STREAMING") < kinds.index("LISTEN")


def test_a_client_writing_on_the_websocket_declares_nothing(demo_tree, demo_host_info):
    _, actions = opened(demo_tree, demo_host_info)
    assert declarations(actions) == []


def test_without_a_socket_nothing_is_declared(demo_tree, demo_host_info):
    _, actions = opened(demo_tree, demo_host_info, udp_port=None, write_udp=True)
    assert declarations(actions) == []


def test_a_new_socket_is_declared_at_once(demo_tree, demo_host_info):
    s, _ = opened(demo_tree, demo_host_info, write_udp=True)
    assert declarations(s.udp_bound(50200)) == [
        {"COMMAND": "START_OSC_STREAMING", "DATA": {"LOCAL_SERVER_PORT": 50200, "LOCAL_SENDER_PORT": 50200}}]
    assert s.udp_port == 50200


def test_a_new_socket_is_not_declared_on_a_websocket_client(demo_tree, demo_host_info):
    s, _ = opened(demo_tree, demo_host_info)
    assert s.udp_bound(50200) == []
    assert s.udp_port == 50200


def test_a_new_socket_before_the_connection_only_remembers_the_port():
    s = Session()
    assert s.udp_bound(50200) == []
    assert s.udp_port == 50200


def test_values_received_on_the_declared_port_are_applied(demo_tree, demo_host_info):
    s, _ = opened(demo_tree, demo_host_info, write_udp=True)
    assert s.on_udp(encode_message("/manual/level", [0.25], "f"), now=1) == []
    (values,) = [a for a in s.flush_in(now=1) if isinstance(a, SetValues)]
    assert values.updates == (("/manual/level", (0.25,)),)


def test_a_datagram_is_ignored_when_the_websocket_is_closed(demo_tree, demo_host_info):
    s, _ = opened(demo_tree, demo_host_info, write_udp=True)
    s.on_ws_close(now=1)
    s.on_udp(encode_message("/manual/level", [0.25], "f"), now=1.1)
    assert not s.incoming()


def test_our_server_skips_the_echo_of_the_declared_sender(demo_tree, demo_host_info):
    """The contract end to end: what the session declares is what the server
    matches a datagram against."""
    server = Server(name="dev", osc_port=7111)
    desc = ParDesc("Page", "Level", "Float", size=1, norm_min=(0.0,), norm_max=(1.0,),
                   min=(0.0,), max=(1.0,), clamp_min=(False,), clamp_max=(False,))
    server.update([desc], {"/page/level": (0.0,)})
    server.flush_out()
    server.ws_open("c", 0.0, LAN, 40000)
    server.ws_text("c", json.dumps({"COMMAND": "LISTEN", "DATA": "/page/level"}), 0.0)
    s, actions = opened(demo_tree, demo_host_info, write_udp=True)
    for text in (a.text for a in actions if isinstance(a, SendText)):
        if "START_OSC_STREAMING" in text:
            server.ws_text("c", text, 0.1)

    server.udp(encode_message("/page/level", [0.5], "f"), (LAN, PORT), 0.2)
    server.flush_in(0.2)
    server.frame_values({"/page/level": (0.5,)})
    assert not [a for a in server.flush_out() if isinstance(a, ServerBinary)]

    server.udp(encode_message("/page/level", [0.75], "f"), (LAN, PORT + 1), 0.3)
    server.flush_in(0.3)
    server.frame_values({"/page/level": (0.75,)})
    (sent,) = [a for a in server.flush_out() if isinstance(a, ServerBinary)]
    assert decode_packet(sent.data)[0].args == (0.75,)


def test_a_new_socket_is_not_declared_once_the_websocket_is_closed(demo_tree, demo_host_info):
    s, _ = opened(demo_tree, demo_host_info, write_udp=True)
    s.on_ws_close(now=1)
    assert s.udp_bound(50200) == []
    assert s.udp_port == 50200


@pytest.mark.parametrize("write_udp", [False, True])
def test_a_device_that_does_not_declare_osc_streaming_is_not_sent_the_command(demo_tree, demo_host_info, write_udp):
    """START_OSC_STREAMING is not in the proposal: a peer that never declared
    OSC_STREAMING has not said it knows it."""
    s, actions = opened(demo_tree, udp_only(demo_host_info), write_udp=write_udp)
    assert declarations(actions) == []
    assert declarations(s.udp_bound(50200)) == []


def test_such_a_device_is_still_written_to_over_udp(demo_tree, demo_host_info):
    s, _ = opened(demo_tree, udp_only(demo_host_info))
    s.user_change("/ui/gain", [-6.0])
    assert [type(a) for a in s.flush_out(now=1.0)] == [SendUdp]


def test_write_udp_writes_over_udp_to_a_device_that_streams(demo_tree, demo_host_info):
    s, _ = opened(demo_tree, demo_host_info, write_udp=True)
    s.user_change("/ui/gain", [-6.0])
    assert [type(a) for a in s.flush_out(now=1.0)] == [SendUdp]
