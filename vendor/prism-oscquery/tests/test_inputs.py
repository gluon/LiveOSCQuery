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


def test_an_input_that_comes_back_to_the_value_received_is_sent():
    """D-0108: the input wrote -3, the device then sent -6; the input moving
    to -6 is a write, whatever the device holds."""
    chop = ChopInput()
    assert chop.frame(specs(), {"/gain": -3.0}, {"/gain": (0.0,)})[0] == [("/gain", (-3.0,))]
    assert chop.frame(specs(), {"/gain": -6.0}, {"/gain": (-6.0,)})[0] == [("/gain", (-6.0,))]


def test_a_component_that_moves_to_the_value_held_is_sent():
    chop = ChopInput()
    chop.frame(specs(), {"/pos:2": 0.5}, {"/pos": (0.0, 0.0, 0.0)})
    changes, _ = chop.frame(specs(), {"/pos:2": 0.25}, {"/pos": (0.0, 0.25, 0.0)})
    assert changes == [("/pos", (0.0, 0.25, 0.0))]


def test_a_channel_that_did_not_move_since_its_last_reading_is_not_sent_again():
    chop = ChopInput()
    assert chop.frame(specs(), {"/gain": -3.0}, {})[0] == [("/gain", (-3.0,))]
    assert chop.frame(specs(), {"/gain": -3.0}, {}) == ([], [])
    assert chop.frame(specs(), {"/gain": -3.0}, {"/gain": (-6.0,)}) == ([], [])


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


def test_a_channel_not_finite_on_an_int_leaf_is_refused_counted_and_reported_once():
    """D-0105: inf, -inf and 1e999 (inf as a float) on an int leaf are refused,
    not rounded: int(round(inf)) raised OverflowError and the frame of the
    host fell. The other channels of the frame still go."""
    for bad in (float("inf"), float("-inf"), float("1e999")):
        chop = ChopInput()
        changes, report = chop.frame(specs(), {"/voices": bad, "/gain": -3.0}, {})
        assert changes == [("/gain", (-3.0,))]
        assert report == [("/voices", "NaN and the infinities are no value")]
        assert chop.refused == 1
        assert chop.frame(specs(), {"/voices": bad}, {}) == ([], [])   # reported once, counted once
        assert chop.refused == 1
        assert chop.frame(specs(), {"/voices": 4.0}, {})[0] == [("/voices", (4,))]


def test_a_channel_not_finite_is_refused_on_every_leaf_a_chop_drives():
    """D-0105: NaN on a Toggle was sent as off, inf on a Float went on to the
    session; both are refused here, as on an int leaf."""
    chop = ChopInput()
    changes, report = chop.frame(specs(), {"/on": float("nan"), "/gain": float("inf"), "/pos:2": float("nan")},
                                 {"/pos": (0.0, 0.0, 0.0)})
    assert changes == []
    assert sorted(name for name, _ in report) == ["/gain", "/on", "/pos:2"]
    assert chop.refused == 3
    assert chop.frame(specs(), {"/on": float("nan"), "/gain": float("inf"), "/pos:2": float("nan")}, {}) == ([], [])
    assert chop.refused == 3                                           # still the same refusal: counted once


def test_a_channel_refused_again_after_a_finite_value_is_counted_again():
    chop = ChopInput()
    chop.frame(specs(), {"/voices": float("inf")}, {})
    chop.frame(specs(), {"/voices": 4.0}, {})
    changes, report = chop.frame(specs(), {"/voices": float("-inf")}, {})
    assert (changes, report, chop.refused) == ([], [], 2)               # reported once only, counted twice


INT32 = "outside the 32-bit integers OSC carries"
FLOAT32 = "outside the 32-bit floats OSC carries"


def test_a_channel_outside_int32_on_an_int_leaf_is_refused_counted_and_reported_once():
    """D-0121: 1e10 on an int leaf without CLIPMODE went to encode_write, where
    struct.error made the frame of the host fall. It is refused as a value not
    finite is; the bounds of int32 themselves still go."""
    for bad in (1e10, -1e10, 2.0 ** 31, -(2.0 ** 31) - 1):
        chop = ChopInput()
        changes, report = chop.frame(specs(), {"/voices": bad, "/gain": -3.0}, {})
        assert changes == [("/gain", (-3.0,))]
        assert report == [("/voices", INT32)]
        assert chop.refused == 1
        assert chop.frame(specs(), {"/voices": bad * 2}, {}) == ([], [])    # the same stretch: counted once
        assert chop.refused == 1
    for edge in (2.0 ** 31 - 1, -(2.0 ** 31)):
        assert ChopInput().frame(specs(), {"/voices": edge}, {})[0] == [("/voices", (int(edge),))]


def test_a_channel_outside_float32_on_a_float_leaf_is_refused_counted_and_reported_once():
    """D-0121, extended: 1e300 on a Float leaf went to encode_message, where
    OverflowError made the frame fall; so on a component of a vector."""
    chop = ChopInput()
    changes, report = chop.frame(specs(), {"/gain": 1e300, "/pos:1": -1e300, "/voices": 4.0}, {"/pos": (0.0, 0.0, 0.0)})
    assert changes == [("/voices", (4,))]
    assert sorted(report) == [("/gain", FLOAT32), ("/pos:1", FLOAT32)]
    assert chop.refused == 2
    assert chop.frame(specs(), {"/gain": 1e300}, {}) == ([], [])
    assert chop.refused == 2
    assert chop.frame(specs(), {"/gain": 3.4e38}, {})[0] == [("/gain", (3.4e38,))]   # within float32


def test_a_pulse_not_finite_does_not_fire_and_is_refused_once():
    """D-0121: inf was above 0.5 and fired; NaN is no value either. Neither
    fires, nor counts as the low before a rising edge."""
    for bad in (float("inf"), float("nan")):
        chop = ChopInput()
        assert chop.frame(specs(), {"/bang": 0.0}, {}) == ([], [])
        changes, report = chop.frame(specs(), {"/bang": bad}, {})
        assert (changes, report, chop.refused) == ([], [("/bang", "NaN and the infinities are no value")], 1)
        assert chop.frame(specs(), {"/bang": 1.0}, {})[0] == [("/bang", (None,))]


def test_what_a_chop_sends_is_always_encodable():
    """Whatever a channel holds, a change ChopInput gives encodes without
    raising: the frame of the host never falls on it."""
    from prism_oscquery.values import encode_write
    sp = specs()
    for bad in (float("inf"), float("nan"), 1e10, -1e10, 1e300, -1e300, 2.0 ** 63):
        chop = ChopInput()
        channels = {n: bad for n in ("/gain", "/voices", "/on", "/bang", "/pos:0")}
        for address, values in chop.frame(sp, channels, {"/pos": (0.0, 0.0, 0.0)})[0]:
            encode_write(sp[address], values)
