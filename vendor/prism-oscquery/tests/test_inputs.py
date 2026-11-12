# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import json

from prism_oscquery.inputs import ChopInput, channel_names
from prism_oscquery.params import specs_for
from prism_oscquery.session import SendBinary, Session
from prism_oscquery.osc import decode_packet
from prism_oscquery.tree import parse_tree

TREE = {"FULL_PATH": "/", "CONTENTS": {
    "gain": {"FULL_PATH": "/gain", "TYPE": "f", "VALUE": 0.0, "ACCESS": 3, "RANGE": [{"MIN": -60, "MAX": 6}], "CLIPMODE": "both"},
    "voices": {"FULL_PATH": "/voices", "TYPE": "i", "VALUE": 1, "ACCESS": 3, "RANGE": [{"MIN": 1, "MAX": 16}]},
    "on": {"FULL_PATH": "/on", "TYPE": "F", "VALUE": None, "ACCESS": 3},
    "bang": {"FULL_PATH": "/bang", "TYPE": "I", "ACCESS": 2},
    "pos": {"FULL_PATH": "/pos", "TYPE": "fff", "VALUE": [0, 0, 0], "ACCESS": 3, "RANGE": [{"MIN": -1, "MAX": 1}] * 3},
    "name": {"FULL_PATH": "/name", "TYPE": "s", "VALUE": "a", "ACCESS": 3},
    "meter": {"FULL_PATH": "/meter", "TYPE": "f", "VALUE": 0.0, "ACCESS": 1, "RANGE": [{"MIN": 0, "MAX": 1}]},
}}


def specs():
    return specs_for(parse_tree(TREE))[0]


def test_channel_names_follow_the_address():
    assert channel_names("/gain", 1) == ["/gain"]
    assert channel_names("/pos", 3) == ["/pos:1", "/pos:2", "/pos:3"]


def test_channels_named_after_leaves_become_changes():
    changes, report = ChopInput().frame(specs(), {"/gain": -3.0, "/voices": 4.4, "/on": 0.7,
                                                   "/pos:1": 0.5, "/pos:3": -0.5},
                                        {"/pos": (0.0, 0.25, 0.0)})
    assert dict(changes) == {"/gain": (-3.0,), "/voices": (4,), "/on": (True,), "/pos": (0.5, 0.25, -0.5)}
    assert report == []


def test_unchanged_values_are_not_sent_again():
    current = {"/gain": (-3.0,)}
    assert ChopInput().frame(specs(), {"/gain": -3.0}, current) == ([], [])


def test_unknown_or_undrivable_channels_are_reported_once():
    chop = ChopInput()
    channels = {"/nope": 1.0, "/pos": 1.0, "/pos:4": 1.0, "/name": 1.0, "/meter": 1.0}
    changes, report = chop.frame(specs(), channels, {})
    assert changes == []
    reasons = dict(report)
    assert reasons["/nope"] == "no leaf at this address"
    assert reasons["/pos"].startswith("leaf of 3 components")
    assert reasons["/pos:4"] == "no component '4' on a leaf of 3"
    assert reasons["/name"] == "a Str leaf cannot be driven by a CHOP"
    assert reasons["/meter"] == "read-only leaf"
    assert chop.frame(specs(), channels, {}) == ([], [])


def test_a_pulse_fires_on_a_rising_edge_only():
    chop = ChopInput()
    fired = [chop.frame(specs(), {"/bang": v}, {})[0] for v in (0.0, 1.0, 1.0, 0.0, 1.0)]
    assert fired == [[], [("/bang", (None,))], [], [], [("/bang", (None,))]]


def test_chop_changes_go_out_bounded_and_bundled():
    s = Session()
    s.connect("192.0.2.10", 7002, now=0)
    s.on_fetch("host_info", True, json.dumps({"OSC_PORT": 7001, "WS_PORT": 7002,
                                              "EXTENSIONS": {"OSC_STREAMING": True}}), now=0)
    s.on_fetch("tree", True, json.dumps(TREE), now=0)
    s.on_ws_open(now=0)
    changes, _ = ChopInput().frame(s.specs, {"/gain": 99.0, "/voices": 3.0}, {})
    for address, values in changes:
        s.user_change(address, list(values))
    (send,) = s.flush_out(now=0)
    assert isinstance(send, SendBinary) and send.data.startswith(b"#bundle")
    assert {m.address: m.args for m in decode_packet(send.data)} == {"/gain": (6.0,), "/voices": (3,)}


DOTS = {"FULL_PATH": "/", "CONTENTS": {
    "a.b": {"FULL_PATH": "/a.b", "TYPE": "f", "VALUE": 0.0, "ACCESS": 3},
    "a_b": {"FULL_PATH": "/a_b", "TYPE": "f", "VALUE": 0.0, "ACCESS": 3},
    "c.d": {"FULL_PATH": "/c.d", "TYPE": "f", "VALUE": 0.0, "ACCESS": 3},
}}


def test_a_dotted_address_is_driven_by_its_underscored_channel():
    changes, report = ChopInput().frame(specs_for(parse_tree(DOTS))[0], {"/c_d": 0.5}, {})
    assert changes == [("/c.d", (0.5,))] and report == []
    assert channel_names("/c.d", 2) == ["/c_d:1", "/c_d:2"]


def test_two_leaves_with_the_same_channel_name_are_reported_and_neither_is_driven():
    specs = specs_for(parse_tree(DOTS))[0]
    chop = ChopInput()
    assert chop.index(specs) == [("/a_b", ("/a.b", "/a_b"))]
    changes, report = chop.frame(specs, {"/a_b": 0.5}, {})
    assert changes == []
    assert report == [("/a_b", "names several leaves: /a.b, /a_b")]
