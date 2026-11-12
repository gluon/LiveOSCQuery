# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import json

from prism_oscquery.protocol import client_name, http_url, ignore, listen, parse_command, prism_name, ws_url
from prism_oscquery.tree import parse_host_info


def test_urls_use_the_discovered_host_not_ws_ip(demo_host_info):
    info = parse_host_info(demo_host_info)
    assert info.ws_ip == "127.0.0.1"
    assert ws_url("192.0.2.10", 7002, info) == "ws://192.0.2.10:7002"
    assert http_url("192.0.2.10", 7002, "/", "HOST_INFO") == "http://192.0.2.10:7002/?HOST_INFO"
    assert ws_url("fe80::1", 7002, None) == "ws://[fe80::1]:7002"


def test_listen_and_ignore():
    assert json.loads(listen("/ui/gain")) == {"COMMAND": "LISTEN", "DATA": "/ui/gain"}
    assert json.loads(ignore("/ui/gain")) == {"COMMAND": "IGNORE", "DATA": "/ui/gain"}


def test_path_added_as_libossia_sends_it_and_as_a_node():
    c = parse_command('{"COMMAND":"PATH_ADDED","DATA":"/ui/new"}')
    assert (c.kind, c.path, c.node) == ("PATH_ADDED", "/ui/new", None)
    node = {"FULL_PATH": "/ui/new", "TYPE": "f"}
    c = parse_command(json.dumps({"COMMAND": "PATH_ADDED", "DATA": node}))
    assert (c.kind, c.path, c.node) == ("PATH_ADDED", "/ui/new", node)


def test_other_commands():
    assert parse_command('{"COMMAND":"PATH_REMOVED","DATA":"/ui/gain"}').path == "/ui/gain"
    c = parse_command('{"COMMAND":"PATH_RENAMED","DATA":{"OLD":"/a","NEW":"/b"}}')
    assert (c.old, c.new) == ("/a", "/b")
    c = parse_command('{"COMMAND":"ATTRIBUTES_CHANGED","DATA":{"FULL_PATH":"/a","RANGE":[{"MIN":0,"MAX":2}]}}')
    assert c.path == "/a" and c.attributes == {"RANGE": [{"MIN": 0, "MAX": 2}]}


def test_garbage_is_unknown_not_an_exception():
    for text in ("not json", "[]", '{"COMMAND":"PATH_ADDED","DATA":3}', '{"COMMAND":"NEW_THING"}'):
        assert parse_command(text).kind == "UNKNOWN"


def test_client_name_is_the_command_of_the_peers_extension():
    assert json.loads(client_name("follow_synth")) == {"COMMAND": "CLIENT_NAME", "DATA": "follow_synth"}


def test_prism_name_is_the_command_ossia_clients_send():
    assert json.loads(prism_name("follow_synth")) == {"COMMAND": "PRISM_NAME", "DATA": "follow_synth"}


def test_path_changed_carries_a_string_in_the_proposal():
    cmd = parse_command(json.dumps({"COMMAND": "PATH_CHANGED", "DATA": "/baz"}))
    assert (cmd.kind, cmd.path) == ("PATH_CHANGED", "/baz")


def test_path_changed_as_an_object_is_still_read():
    cmd = parse_command(json.dumps({"COMMAND": "PATH_CHANGED", "DATA": {"FULL_PATH": "/baz"}}))
    assert (cmd.kind, cmd.path) == ("PATH_CHANGED", "/baz")
