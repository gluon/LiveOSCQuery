# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

from prism_oscquery.osc import decode_packet
from prism_oscquery.params import ParSpec, Skipped, describe, spec_for, specs_for
from prism_oscquery.values import encode_write
from prism_oscquery.tree import parse_leaf, parse_tree


def test_demo_specs(demo_tree):
    specs, skipped, warnings = specs_for(parse_tree(demo_tree))
    assert skipped == [] and warnings == []
    gain = specs["/ui/gain"]
    assert (gain.style, gain.size, gain.mins, gain.maxs, gain.bounded) == ("Float", 1, (-60.0,), (6.0,), True)
    assert specs["/ui/voices"].style == "Int"
    assert gain.page == "ui" and gain.label == "/ui/gain"
    assert not gain.readonly


def test_every_type_case(forms_tree):
    specs, skipped, warnings = specs_for(parse_tree(forms_tree))
    style = {a: (s.style, s.size) for a, s in specs.items()}
    assert style["/bench/float_scalar"] == ("Float", 1)
    assert style["/bench/bool_true"] == ("Toggle", 1)
    assert style["/bench/bool_false"] == ("Toggle", 1)
    assert style["/bench/string_vals"] == ("Menu", 1)
    assert specs["/bench/string_vals"].menu == ("hello", "world")
    assert style["/bench/string_free"] == ("Str", 1)
    assert style["/bench/bang"] == ("Pulse", 1)
    assert style["/bench/nil"] == ("Pulse", 1)
    assert style["/bench/list3"] == ("Float", 3)
    assert style["/bench/color"] == ("RGBA", 4)
    assert specs["/bench/float_array"].readonly
    assert {s.address: s.reason for s in skipped} == {
        "/bench/list6": "unsupported type 'ffffff'",
        "/bench/double": "unsupported type 'd'",
        "/bench/noaccess": "ACCESS 0: nothing to read or write",
    }
    assert warnings == ["/bench/color: no RANGE, created unbounded",
                        "/bench/float_wrap: CLIPMODE wrap left to the device",
                        "/bench/int_norange: no RANGE, created unbounded",
                        "/bench/mismatch: no RANGE, created unbounded"]
    assert not specs["/bench/int_norange"].bounded


def test_clamp_flags_for_touchdesigner(demo_tree, forms_tree):
    specs = {**specs_for(parse_tree(demo_tree))[0], **specs_for(parse_tree(forms_tree))[0]}

    def flags(a, i=0):
        return specs[a].clamp_min(i), specs[a].clamp_max(i)

    assert flags("/ui/gain") == (True, True)
    assert flags("/manual/level") == (False, False)
    assert flags("/bench/float_low") == (True, False)
    assert flags("/bench/float_high") == (False, True)
    assert flags("/bench/float_wrap") == (False, False)
    assert flags("/bench/int_norange") == (False, False)
    assert [flags("/bench/list3", i) for i in range(3)] == [(True, True)] * 3
    # the slider range stays RANGE whatever the mode
    assert specs["/manual/level"].bounded and specs["/manual/level"].maxs == (1.0,)


def test_color_unit_needs_the_matching_size():
    tree = parse_tree({"FULL_PATH": "/c", "TYPE": "fff", "VALUE": [0, 0, 0], "ACCESS": 3, "UNIT": ["color.rgba"]})
    specs, _, _ = specs_for(tree)
    assert specs["/c"].style == "Float"


def int_leaf(typetags):
    return {"FULL_PATH": "/", "CONTENTS": {"v": {
        "FULL_PATH": "/v", "TYPE": typetags, "VALUE": [1] * len(typetags), "ACCESS": 3,
        "RANGE": [{"MIN": 0, "MAX": 9}] * len(typetags)}}}


def test_color_as_libossia_writes_it():
    """libossia v2.1.0 writes a color as one name per component, in
    EXTENDED_TYPE, and reads UNIT through the same table."""
    rgb = ["color.rgb.r", "color.rgb.g", "color.rgb.b"]
    for key in ("EXTENDED_TYPE", "UNIT"):
        tree = parse_tree({"CONTENTS": {
            "c": {"FULL_PATH": "/c", "TYPE": "fff", "VALUE": [0, 0, 0], "ACCESS": 3, key: rgb},
            "a": {"FULL_PATH": "/a", "TYPE": "ffff", "VALUE": [0, 0, 0, 1], "ACCESS": 3, key: rgb + ["color.rgb.a"]},
            "v": {"FULL_PATH": "/v", "TYPE": "ffff", "VALUE": [0, 0, 0, 1], "ACCESS": 3, key: rgb}}})
        specs, _, _ = specs_for(tree)
        assert {a: s.style for a, s in specs.items()} == {"/c": "RGB", "/a": "RGBA", "/v": "Float"}, key


def test_lists_of_two_to_four_integers_are_int_parameters():
    for t in ("ii", "iii", "iiii"):
        spec = specs_for(parse_tree(int_leaf(t)))[0]["/v"]
        assert (spec.style, spec.size) == ("Int", len(t))
    # one float among them: Float
    assert specs_for(parse_tree(int_leaf("ifi")))[0]["/v"].style == "Float"


def test_describe_gives_access_type_range_and_unit(demo_tree, forms_tree):
    specs = {**specs_for(parse_tree(demo_tree))[0], **specs_for(parse_tree(forms_tree))[0]}
    assert describe(specs["/ui/gain"]) == ("RW", "f", "-60..6", "gain.db")
    assert describe(specs["/bench/float_array"])[0] == "R"
    assert describe(specs["/bench/bang"])[0] == "W"
    assert describe(specs["/bench/string_vals"]) == ("RW", "s", "hello | world", "")
    assert describe(specs["/bench/int_norange"])[2] == ""
    mixed = specs_for(parse_tree({"FULL_PATH": "/", "CONTENTS": {"m": {
        "FULL_PATH": "/m", "TYPE": "ff", "VALUE": [0, 0], "ACCESS": 3,
        "RANGE": [{"MIN": 0, "MAX": 1}, {"MIN": -5, "MAX": 5}]}}}))[0]["/m"]
    assert describe(mixed)[2] == "0..1 -5..5"
    same = specs_for(parse_tree(int_leaf("iii")))[0]["/v"]
    assert describe(same)[2] == "0..9"



NESTED = {"FULL_PATH": "/n", "TYPE": "i[ff]i", "VALUE": [100, [1.0, 2.0], 7], "ACCESS": 3, "CLIPMODE": "both",
          "RANGE": [{"MIN": 0, "MAX": 100}, [{"MIN": 0.0, "MAX": 1.0}, {"MIN": 0.0, "MAX": 5.0}], {"MIN": 0, "MAX": 9}]}


def test_a_numeric_type_with_brackets_is_a_parameter_of_its_values():
    spec = spec_for(parse_leaf(NESTED))
    assert (spec.style, spec.size, spec.typetags) == ("Float", 4, "i[ff]i")
    assert spec.mins == (0, 0.0, 0.0, 0) and spec.maxs == (100, 1.0, 5.0, 9)
    assert spec.clipmodes == ("both",) * 4


def test_a_write_keeps_the_brackets_and_is_bounded_value_by_value():
    (m,) = decode_packet(encode_write(spec_for(parse_leaf(NESTED)), [500, 2.0, 2.0, 3]))
    assert (m.typetags, m.args) == ("i[ff]i", (100, 1.0, 2.0, 3))


def test_brackets_around_a_type_that_is_not_numeric_stay_unsupported():
    assert isinstance(spec_for(parse_leaf({"FULL_PATH": "/s", "TYPE": "[s]", "ACCESS": 3})), Skipped)
