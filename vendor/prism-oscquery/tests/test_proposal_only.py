# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""proposal_only: a server that speaks the OSCQuery proposal and nothing
else. HOST_INFO declares no extension outside the proposal, the server sends
none (no ATTRIBUTES_CHANGED: what it said goes into the PATH_CHANGED) and
serves none (?PEERS, ?PRISM_CONNECTIONS: 400; CLIENT_NAME, PRISM_NAME and
START_OSC_STREAMING: ignored). Without it, nothing changes (the other tests)."""

import http.client
import json

import pytest

from prism_oscquery import server as core
from prism_oscquery.osc import decode_packet, encode_message
from prism_oscquery.publish import ParDesc, leaf_of

PROPOSAL = {"ACCESS", "VALUE", "RANGE", "DESCRIPTION", "CLIPMODE", "UNIT", "CRITICAL", "EXTENDED_TYPE", "LISTEN",
            "PATH_ADDED", "PATH_REMOVED", "PATH_RENAMED", "PATH_CHANGED"}
OURS = {"ATTRIBUTES_CHANGED", "OSC_STREAMING", "PRISM_CONNECTIONS", "PEERS", "CLIENT_NAME", "LISTEN_CALLS"}
LAN, PORT = "192.0.2.10", 50123


def leaf(address):
    return leaf_of(ParDesc("", address, "Float", address=address))


def served(proposal_only=True):
    s = core.Server(name="p", proposal_only=proposal_only)
    s.change({"/g/a": leaf("/g/a")}, (), {"/g/a": (0.5,)})
    s.ws_open("c", 0.0, LAN, 40000)
    s.flush_out()
    return s


def commands(s):
    return [(t["COMMAND"], t["DATA"]) for t in (json.loads(a.text) for a in s.flush_out()
                                                  if isinstance(a, core.SendText))]


def test_host_info_declares_the_proposal_only():
    assert set(served().host_info()["EXTENSIONS"]) == PROPOSAL
    assert set(served(False).host_info()["EXTENSIONS"]) == PROPOSAL | OURS


@pytest.mark.parametrize("target", [("/", "PEERS"), ("/", "PRISM_CONNECTIONS"), ("/g/a", "PRISM_CONNECTIONS")])
def test_our_queries_are_not_served(target):
    path, key = target
    assert served().http(path, {key: ""}, now=1.0).code == 400
    assert served(False).http(path, {key: ""}, now=1.0).code == 200


def test_no_attributes_changed_a_path_changed_instead():
    s = served()
    s.change({"/g/b": leaf("/g/b")}, (), {"/g/b": (0.1,)}, described={"/g": "Group"})
    assert commands(s) == [("PATH_ADDED", "/g/b"), ("PATH_CHANGED", "/g")]
    s.change(described={"/g": "Group G"})
    assert commands(s) == [("PATH_CHANGED", "/g")]


def test_the_published_comp_sends_no_attributes_changed():
    from test_server import PARS, VALUES, par
    s = core.Server(proposal_only=True)
    s.update(PARS, VALUES)
    s.ws_open("a")
    s.flush_out()
    s.update(PARS + [par("Float", "Extra", page="New")], {**VALUES, "/new/extra": (0.1,)})
    assert commands(s) == [("PATH_ADDED", "/new"), ("PATH_ADDED", "/new/extra"), ("PATH_CHANGED", "/new")]
    s.update([par("Float", "Gain", label="Gain dB") if p.name == "Gain" else p for p in PARS]
             + [par("Float", "Extra", page="New")], VALUES)
    assert commands(s) == [("PATH_CHANGED", "/look/gain")]           # an attribute: said by PATH_CHANGED


def test_a_name_given_by_a_client_is_ignored():
    for command in ("CLIENT_NAME", "PRISM_NAME"):
        s = served()
        s.ws_text("c", json.dumps({"COMMAND": command, "DATA": "td"}), 0.1)
        assert "NAME" not in s.connections(1.0)["CLIENTS"][0]
        s = served(False)
        s.ws_text("c", json.dumps({"COMMAND": command, "DATA": "td"}), 0.1)
        assert s.connections(1.0)["CLIENTS"][0]["NAME"] == "td"


def echoes(proposal_only):
    """What the client gets of a value it sent over UDP from the port it announced."""
    s = served(proposal_only)
    s.ws_text("c", json.dumps({"COMMAND": "LISTEN", "DATA": "/g/a"}), 0.0)
    s.ws_text("c", json.dumps({"COMMAND": "START_OSC_STREAMING",
                               "DATA": {"LOCAL_SERVER_PORT": PORT, "LOCAL_SENDER_PORT": PORT}}), 0.0)
    s.udp(encode_message("/g/a", [0.25], "f"), (LAN, PORT), 0.2)
    s.flush_in(0.2)
    return [m.args for a in s.flush_out() if isinstance(a, core.SendBinary) for m in decode_packet(a.data)]


def test_osc_streaming_is_ignored():
    assert echoes(False) == []                      # its own datagram: not sent back
    assert echoes(True) == [(0.25,)]                # a datagram of nobody: sent to the listener


# -- on real sockets ------------------------------------------------------------------

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryServer       # noqa: E402


def test_the_server_takes_the_setting():
    server = OscQueryServer("p", http_port=0, osc_port=0, listen="localhost", announce=False, proposal_only=True)
    server.add_float("/f", 0.5)
    with server:
        def get(target):
            c = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=5)
            try:
                c.request("GET", target)
                r = c.getresponse()
                return r.status, r.read()
            finally:
                c.close()
        status, body = get("/?HOST_INFO")
        assert status == 200 and set(json.loads(body)["EXTENSIONS"]) == PROPOSAL
        assert get("/?PEERS")[0] == 400
    assert OscQueryServer("q", announce=False).core.proposal_only is False
