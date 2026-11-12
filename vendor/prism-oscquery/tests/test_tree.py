# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import pytest

from prism_oscquery.tree import (
    ACCESS_GET, Range, TreeError, parse_host_info, parse_leaf, parse_tree,
)


def test_demo_tree_leaves(demo_tree):
    tree = parse_tree(demo_tree)
    assert sorted(tree.leaves) == ["/manual/level", "/ui/cutoff", "/ui/gain", "/ui/voices"]
    gain = tree.leaves["/ui/gain"]
    assert gain.typetags == "f"
    assert gain.value == (-12.0,)
    assert gain.ranges == (Range(-60.0, 6.0),)
    assert gain.units == ("gain.db",)
    assert gain.access == 3
    assert gain.page == "ui"
    assert tree.leaves["/ui/voices"].value == (4,)
    assert tree.leaves["/manual/level"].clipmodes == ("none",)
    assert "/ui" in tree.containers
    assert tree.warnings == []


def test_demo_host_info(demo_host_info):
    info = parse_host_info(demo_host_info)
    assert (info.name, info.osc_port, info.osc_transport, info.ws_port) == ("v8connector_demo", 7001, "UDP", 7002)
    assert info.supports("LISTEN") and info.supports("PATH_ADDED")
    assert not info.supports("PATH_CHANGED")


def test_scalar_and_array_forms_are_the_same_leaf(forms_tree):
    leaves = parse_tree(forms_tree).leaves
    s, a = leaves["/bench/float_scalar"], leaves["/bench/float_array"]
    for attr in ("typetags", "value", "ranges", "clipmodes", "units"):
        assert getattr(s, attr) == getattr(a, attr), attr
    assert s.value == (1.5,)
    assert s.units == ("gain.db",)      # not "g", the first character
    assert s.clipmodes == ("both",)     # not "b"
    assert a.access == ACCESS_GET


def test_null_booleans_take_their_value_from_the_typetag(forms_tree):
    leaves = parse_tree(forms_tree).leaves
    assert leaves["/bench/bool_true"].value == (True,)
    assert leaves["/bench/bool_false"].value == (False,)
    assert leaves["/bench/bool_json"].value == (True,)


def test_other_cases(forms_tree):
    tree = parse_tree(forms_tree)
    leaves = tree.leaves
    assert leaves["/bench/int_norange"].ranges == ()
    assert leaves["/bench/string_vals"].ranges == (Range(None, None, ("hello", "world")),)
    assert leaves["/bench/list3"].value == (7.0, 8.0, 9.0)
    assert leaves["/bench/bang"].value is None
    assert leaves["/toplevel"].page == "root"
    assert leaves["/bench/mismatch"].value is None
    assert any("mismatch" in w for w in tree.warnings)


def test_leaf_without_type_or_path_is_refused():
    with pytest.raises(TreeError):
        parse_leaf({"FULL_PATH": "/a"})
    with pytest.raises(TreeError):
        parse_leaf({"TYPE": "f"})


def test_subtree_as_sent_after_path_added():
    tree = parse_tree({"FULL_PATH": "/ui/new", "TYPE": "i", "VALUE": 1, "ACCESS": 3})
    assert list(tree.leaves) == ["/ui/new"]


def test_a_single_value_stands_for_every_element():
    """The proposal, 'Other notes on attributes': one value instead of an
    array when all the elements share it."""
    warnings = []
    leaf = parse_leaf({"FULL_PATH": "/v", "TYPE": "ff", "VALUE": 0.5, "RANGE": {"MIN": 0, "MAX": 1},
                       "CLIPMODE": "both", "UNIT": "distance.m", "EXTENDED_TYPE": "position.cartesian.x"}, warnings)
    assert leaf.value == (0.5, 0.5)
    assert leaf.ranges == (Range(0, 1), Range(0, 1))
    assert leaf.clipmodes == ("both", "both")
    assert leaf.units == ("distance.m", "distance.m")
    assert leaf.extended_types == ("position.cartesian.x", "position.cartesian.x")
    assert warnings == []


NESTED = {"FULL_PATH": "/n", "TYPE": "i[ff]i", "VALUE": [100, [1.0, 2.0], 7],
          "RANGE": [{"MIN": 0, "MAX": 100}, [{"MIN": 0.0, "MAX": 1.0}, {"MIN": 0.0, "MAX": 5.0}], {"MIN": 0, "MAX": 9}],
          "UNIT": ["distance.mm", ["distance.miles", "distance.miles"], "distance.mm"], "ACCESS": 3}


def test_nested_arrays_follow_the_brackets_of_the_type():
    """The example of the proposal for a TYPE with an array in it."""
    warnings = []
    leaf = parse_leaf(NESTED, warnings)
    assert leaf.value == (100, 1.0, 2.0, 7)
    assert leaf.ranges == (Range(0, 100), Range(0.0, 1.0), Range(0.0, 5.0), Range(0, 9))
    assert leaf.units == ("distance.mm", "distance.miles", "distance.miles", "distance.mm")
    assert warnings == []


def test_a_single_value_may_stand_for_the_elements_of_an_inner_array():
    assert parse_leaf(dict(NESTED, VALUE=[1, 0.5, 2])).value == (1, 0.5, 0.5, 2)


def test_a_type_with_brackets_also_reads_a_flat_array():
    assert parse_leaf(dict(NESTED, VALUE=[1, 2.0, 3.0, 4])).value == (1, 2.0, 3.0, 4)


def test_an_array_of_the_wrong_shape_is_still_refused():
    warnings = []
    leaf = parse_leaf(dict(NESTED, VALUE=[1, [2.0], 3], RANGE=[{"MIN": 0, "MAX": 1}]), warnings)
    assert leaf.value is None and leaf.ranges == ()
    assert len(warnings) == 2


def test_brackets_that_do_not_balance_are_not_a_leaf():
    tree = parse_tree({"FULL_PATH": "/", "CONTENTS": {"x": {"FULL_PATH": "/x", "TYPE": "f[f", "ACCESS": 3}}})
    assert not tree.leaves and any("/x" in w for w in tree.warnings)
