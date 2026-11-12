# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import random
import zlib

import pytest

from prism_oscquery.names import (
    NameTable, base_name, component_names, is_valid_name,
)
from prism_oscquery.params import ParSpec, specs_for
from prism_oscquery.tree import parse_tree


def spec(address, style="Float", size=1):
    return ParSpec(address, style, size, "f" * size, (), (), None, False, False, "p")


@pytest.mark.parametrize("address, name", [
    ("/ui/gain", "Uigain"),
    ("/UI/Gain_2", "Uigain2"),
    ("/2d/x", "P2dx"),
    ("/é/", "P"),
])
def test_base_name_follows_touchdesigner_rules(address, name):
    assert base_name(address) == name
    assert is_valid_name(name)


def test_validity_rules_seen_in_touchdesigner():
    # accepted and refused by Page.appendFloat in 2025.33230
    for ok in ("Uigain", "Ui2", "Uigaindeadbeef"):
        assert is_valid_name(ok)
    for bad in ("UiGain", "Ui_gain", "2ui", "ui"):
        assert not is_valid_name(bad)
    assert not is_valid_name("Vec2", size=3)


def test_component_names_seen_in_touchdesigner():
    assert component_names("Vec", "Float", 3) == ["Vec1", "Vec2", "Vec3"]
    assert component_names("Ivec", "Int", 2) == ["Ivec1", "Ivec2"]
    assert component_names("Col", "RGB", 3) == ["Colr", "Colg", "Colb"]
    assert component_names("Cola", "RGBA", 4) == ["Colar", "Colag", "Colab", "Colaa"]


def test_demo_names_are_plain_and_reversible(demo_tree):
    specs, _, _ = specs_for(parse_tree(demo_tree))
    t = NameTable()
    assert t.assign(specs.values()) == []
    assert t.name("/ui/gain") == "Uigain"
    for a in specs:
        assert t.address(t.name(a)) == a


def test_collision_is_resolved_from_the_address_and_reported():
    t = NameTable()
    collisions = t.assign([spec("/ui/gain"), spec("/uig/ain")])
    assert t.name("/ui/gain") == "Uigain"
    expected = "Uigain" + format(zlib.crc32(b"/uig/ain"), "08x")
    assert t.name("/uig/ain") == expected
    assert [(c.address, c.wanted, c.assigned) for c in collisions] == [("/uig/ain", "Uigain", expected)]


def test_component_names_are_reserved():
    # /vec1 alone would be named Vec1 and would replace the Float of size 3 named Vec
    t = NameTable()
    collisions = t.assign([spec("/vec", "Float", 3), spec("/vec1")])
    assert t.name("/vec") == "Vec"
    assert t.name("/vec1") != "Vec1"
    assert [c.address for c in collisions] == ["/vec1"]


def test_multi_component_name_never_ends_with_a_digit():
    t = NameTable()
    t.assign([spec("/pos2", "Float", 2)])
    assert t.name("/pos2") == "Pos2v"
    assert is_valid_name(t.name("/pos2"), 2)


def test_fresh_tables_do_not_depend_on_order():
    specs = [spec(a) for a in ("/a/b", "/ab", "/a/b/", "/A/B", "/x")]
    reference = None
    for seed in range(5):
        random.Random(seed).shuffle(specs)
        t = NameTable()
        t.assign(specs)
        rows = t.rows()
        reference = reference or rows
        assert rows == reference


def test_existing_names_survive_a_new_address_that_sorts_first():
    t = NameTable()
    t.assign([spec("/uig/ain")])
    assert t.name("/uig/ain") == "Uigain"
    collisions = t.assign([spec("/uig/ain"), spec("/ui/gain")])
    assert t.name("/uig/ain") == "Uigain"
    assert [c.address for c in collisions] == ["/ui/gain"]


def test_rows_round_trip_through_a_table():
    t = NameTable()
    t.assign([spec("/ui/gain"), spec("/uig/ain"), spec("/c", "RGB", 3)])
    t2 = NameTable(t.rows())
    assert t2.rows() == t.rows()
    t2.assign([spec("/ui/gain"), spec("/uig/ain"), spec("/c", "RGB", 3)])
    assert t2.rows() == t.rows()


def test_reserved_names_are_never_given():
    t = NameTable(reserved={"Host", "Port", "Status"})
    collisions = t.assign([spec("/host"), spec("/port", "Float", 2), spec("/gain")])
    assert t.name("/host") != "Host"
    assert t.name("/port") != "Port"       # a group named Port would sit next to the Port parameter
    assert t.name("/gain") == "Gain"
    assert {c.address for c in collisions} == {"/host", "/port"}
