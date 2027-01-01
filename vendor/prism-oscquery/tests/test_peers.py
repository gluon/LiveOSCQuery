# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

"""?PEERS, the OSCQuery extension proposed by PRISM (D-0059): who is connected
to a server and who follows what, at the root only. Where it differs from
?PRISM_CONNECTIONS, kept during the transition: the SENDERS come most recent
first, and a field the server cannot fill is omitted."""

import json

from prism_oscquery.osc import encode_message
from prism_oscquery.server import MAX_SENDERS

from test_server import server


def peers(s, now=2.0):
    reply = s.http("/", {"PEERS": ""}, now=now)
    assert (reply.code, reply.content_type) == (200, "application/json")
    return json.loads(reply.body)


def udp(s, port, now, host="127.0.0.1"):
    s.udp(encode_message("/look/count", [1], "i"), (host, port), now=now)


def text(s, client, command, data):
    return s.ws_text(client, json.dumps({"COMMAND": command, "DATA": data}))


def test_host_info_declares_peers():
    info = json.loads(server().http("/", {"HOST_INFO": ""}).body)
    assert info["EXTENSIONS"]["PEERS"] is True


def test_prism_connections_stays_declared_during_the_transition():
    info = json.loads(server().http("/", {"HOST_INFO": ""}).body)
    assert info["EXTENSIONS"]["PRISM_CONNECTIONS"] is True


def test_peers_lists_a_client_with_every_field_it_declared():
    s = server()
    s.ws_open("a", now=0.0, host="192.0.2.20", port=53122)
    text(s, "a", "PRISM_NAME", "td-scene")
    text(s, "a", "START_OSC_STREAMING", {"LOCAL_SERVER_PORT": 9001, "LOCAL_SENDER_PORT": 9002})
    text(s, "a", "LISTEN", "/look/shape")
    text(s, "a", "LISTEN", "/look/gain")
    s.ws_binary("a", encode_message("/look/gain", [0.5], "f"))
    s.udp(encode_message("/look/gain", [0.6], "f"), ("192.0.2.20", 9002), now=1.0)
    assert peers(s) == {
        "CLIENTS": [{"IP": "192.0.2.20", "PORT": 53122, "NAME": "td-scene",
                     "OSC_PORT": 9001, "SENDER_PORT": 9002,
                     "LISTEN": ["/look/gain", "/look/shape"], "PACKETS": 2, "CALLS_LOST": 0}],
        "SENDERS": []}


def test_peers_omits_what_a_client_did_not_declare():
    s = server()
    s.ws_open("a", now=0.0, host="10.0.0.2", port=50000)
    assert peers(s)["CLIENTS"] == [{"IP": "10.0.0.2", "PORT": 50000, "LISTEN": [], "PACKETS": 0, "CALLS_LOST": 0}]


def test_peers_omits_a_host_and_port_it_does_not_know():
    """?PRISM_CONNECTIONS writes "" and 0 there, as libossia does."""
    s = server()
    s.ws_open("a", now=0.0)
    assert peers(s)["CLIENTS"] == [{"LISTEN": [], "PACKETS": 0, "CALLS_LOST": 0}]
    connections = json.loads(s.http("/", {"PRISM_CONNECTIONS": ""}, now=2.0).body)
    assert connections["CLIENTS"] == [{"IP": "", "PORT": 0, "LISTEN": [], "PACKETS": 0}]


def test_peers_never_answers_null():
    s = server()
    s.ws_open("a")
    s.udp(encode_message("/look/count", [1], "i"), ("192.0.2.9", 40000))
    assert "null" not in s.http("/", {"PEERS": ""}).body


def test_peers_gives_the_senders_most_recent_first():
    s = server()
    udp(s, 40000, now=0.0)
    udp(s, 40001, now=0.5)
    udp(s, 40000, now=1.0)
    udp(s, 40002, now=1.25)
    assert peers(s, now=2.0)["SENDERS"] == [
        {"IP": "127.0.0.1", "PORT": 40002, "PACKETS": 1, "LAST_MS": 750},
        {"IP": "127.0.0.1", "PORT": 40000, "PACKETS": 2, "LAST_MS": 1000},
        {"IP": "127.0.0.1", "PORT": 40001, "PACKETS": 1, "LAST_MS": 1500}]


def test_prism_connections_keeps_the_senders_in_its_order():
    s = server()
    udp(s, 40000, now=0.0)
    udp(s, 40001, now=0.5)
    connections = json.loads(s.http("/", {"PRISM_CONNECTIONS": ""}, now=2.0).body)
    assert [c["PORT"] for c in connections["SENDERS"]] == [40000, 40001]


def test_peers_omits_last_ms_when_it_cannot_date_the_packet():
    s = server()
    s.udp(encode_message("/look/count", [1], "i"), ("192.0.2.9", 40000))
    assert s.connections(2.0)["SENDERS"][0]["LAST_MS"] == 0
    assert peers(s, now=2.0)["SENDERS"] == [{"IP": "192.0.2.9", "PORT": 40000, "PACKETS": 1}]
    udp(s, 40001, now=1.0)
    assert peers(s, now=None)["SENDERS"][0] == {"IP": "127.0.0.1", "PORT": 40001, "PACKETS": 1}


def test_peers_keeps_the_most_recent_senders_when_bounded():
    s = server()
    for port in range(40000, 40000 + 2 * MAX_SENDERS):
        udp(s, port, now=port - 40000.0)
    senders = peers(s, now=1e6)["SENDERS"]
    assert len(senders) == MAX_SENDERS
    assert senders[0]["PORT"] == 40000 + 2 * MAX_SENDERS - 1


def test_a_source_matched_to_a_client_since_is_not_a_sender_any_more():
    """It sent before it declared its port: it is a client now, not a stranger."""
    s = server()
    udp(s, 9002, now=0.5, host="192.0.2.20")
    s.ws_open("a", now=1.0, host="192.0.2.20", port=53122)
    assert [p["PORT"] for p in peers(s)["SENDERS"]] == [9002]
    text(s, "a", "START_OSC_STREAMING", {"LOCAL_SERVER_PORT": 9001, "LOCAL_SENDER_PORT": 9002})
    assert peers(s)["SENDERS"] == []


def test_peers_is_answered_at_the_root_only():
    s = server()
    assert s.http("/", {"PEERS": ""}, now=1.0).code == 200
    assert s.http("", {"PEERS": ""}, now=1.0).code == 200
    assert s.http("/look", {"PEERS": ""}, now=1.0).code == 204
    assert s.http("/look/gain", {"PEERS": ""}, now=1.0).code == 204
    assert s.http("/nowhere", {"PEERS": ""}, now=1.0).code == 404


def test_a_client_that_leaves_leaves_peers():
    s = server()
    s.ws_open("a", now=0.0, host="127.0.0.1", port=56451)
    s.ws_close("a")
    assert peers(s) == {"CLIENTS": [], "SENDERS": []}


# -- CLIENT_NAME -------------------------------------------------------------

def test_host_info_declares_client_name():
    info = json.loads(server().http("/", {"HOST_INFO": ""}).body)
    assert info["EXTENSIONS"]["CLIENT_NAME"] is True


def named(command="CLIENT_NAME", data="mapper"):
    s = server()
    s.ws_open("a", now=0.0, host="127.0.0.1", port=56451)
    actions = text(s, "a", command, data)
    return s, actions


def test_a_client_name_shows_in_peers():
    s, actions = named()
    assert peers(s)["CLIENTS"][0]["NAME"] == "mapper"
    assert actions == []


def test_a_client_name_shows_in_prism_connections_too():
    s, _ = named()
    assert json.loads(s.http("/", {"PRISM_CONNECTIONS": ""}, now=1.0).body)["CLIENTS"][0]["NAME"] == "mapper"


def test_prism_name_still_shows_in_peers():
    s, _ = named("PRISM_NAME")
    assert peers(s)["CLIENTS"][0]["NAME"] == "mapper"


def test_a_later_client_name_replaces_the_first():
    s, _ = named()
    text(s, "a", "CLIENT_NAME", "renamed")
    assert peers(s)["CLIENTS"][0]["NAME"] == "renamed"


def test_a_client_name_that_is_not_a_string_is_ignored():
    s, _ = named()
    for data in (3, None, ["x"], {"NAME": "x"}):
        assert text(s, "a", "CLIENT_NAME", data) == []
    assert peers(s)["CLIENTS"][0]["NAME"] == "mapper"


def test_a_client_name_is_kept_for_that_connection_only():
    s, _ = named()
    s.ws_close("a")
    assert s._names == {}
    s.ws_open("a", now=1.0, host="127.0.0.1", port=56452)
    assert "NAME" not in peers(s)["CLIENTS"][0]


def test_a_connection_reopened_without_a_close_loses_its_name():
    s, _ = named()
    s.ws_open("a", now=1.0, host="127.0.0.1", port=56452)
    assert "NAME" not in peers(s)["CLIENTS"][0]


def test_a_client_name_from_no_client_is_not_kept():
    s = server()
    text(s, "ghost", "CLIENT_NAME", "x")
    assert s._names == {}
