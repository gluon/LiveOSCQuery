# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

from prism_oscquery.osc import IMPULSE, Message, decode_packet
from prism_oscquery.params import spec_for
from prism_oscquery.publish import (
    Leaf, ParDesc, Unpublished, address_of, decode, encode, json_value, leaf_of, publish_all)
from prism_oscquery.tree import parse_leaf
from prism_oscquery.values import Refusal


def par(style, name="Gain", page="Look", size=1, **kw):
    defaults = dict(label=name, norm_min=(0.0,) * size, norm_max=(1.0,) * size, min=(0.0,) * size,
                    max=(1.0,) * size, clamp_min=(False,) * size, clamp_max=(False,) * size)
    defaults.update(kw)
    return ParDesc(page, name, style, size=size, **defaults)


def test_address_is_page_and_name_in_lowercase():
    assert address_of("Look", "Gain") == "/look/gain"
    assert address_of("My Page", "Pos") == "/my_page/pos"
    assert address_of("", "X") == "/_/x"


def test_float_range_follows_the_clamps():
    # min..max on a clamped side, normMin..normMax on a free one
    leaf = leaf_of(par("Float", norm_min=(-1.0,), norm_max=(2.0,), min=(-10.0,), max=(10.0,),
                       clamp_min=(True,), clamp_max=(False,)))
    node = leaf.attributes((0.5,))
    assert node["TYPE"] == "f"
    assert node["RANGE"] == [{"MIN": -10.0, "MAX": 2.0}]
    assert node["CLIPMODE"] == ["low"]
    assert node["ACCESS"] == 3
    assert node["VALUE"] == [0.5]
    assert node["DESCRIPTION"] == "Gain"
    free_low = leaf_of(par("Float", norm_min=(-1.0,), min=(-10.0,), clamp_min=(False,), clamp_max=(True,)))
    assert free_low.attributes()["RANGE"] == [{"MIN": -1.0, "MAX": 1.0}]


def test_clipmode_of_each_side():
    for lo, hi, mode in ((False, False, "none"), (True, False, "low"), (False, True, "high"), (True, True, "both")):
        assert leaf_of(par("Float", clamp_min=(lo,), clamp_max=(hi,))).attributes()["CLIPMODE"] == [mode]


def test_int_of_size_two_has_integer_bounds_per_component():
    leaf = leaf_of(par("Int", "Grid", size=2, min=(0.0, 1.0), max=(8.0, 9.0), clamp_min=(True, True),
                       clamp_max=(True, False), norm_max=(4.0, 5.0)))
    node = leaf.attributes((3, 4))
    assert node["TYPE"] == "ii"
    assert node["RANGE"] == [{"MIN": 0, "MAX": 8}, {"MIN": 1, "MAX": 5}]
    assert all(isinstance(r["MIN"], int) for r in node["RANGE"])
    assert node["CLIPMODE"] == ["both", "low"]
    assert node["VALUE"] == [3, 4]


def test_vector_styles_are_floats_of_their_tuplet_size():
    # TouchDesigner reports XY and XYZ as XYZW, UV as UVW
    for style, size in (("XYZW", 2), ("XYZW", 3), ("XYZW", 4), ("UVW", 2), ("UVW", 3), ("WH", 2)):
        leaf = leaf_of(par(style, "V", size=size))
        assert (leaf.kind, leaf.spec.typetags) == ("Float", "f" * size), style


def test_rgb_and_rgba_carry_their_components_in_extended_type():
    rgb = leaf_of(par("RGBA", "Color", size=3)).attributes((1.0, 0.5, 0.0))
    rgba = leaf_of(par("RGBA", "Tint", size=4)).attributes((1.0, 0.5, 0.0, 1.0))
    assert rgb["TYPE"] == "fff" and rgb["EXTENDED_TYPE"] == ["color.rgb.r", "color.rgb.g", "color.rgb.b"]
    assert rgba["TYPE"] == "ffff" and rgba["EXTENDED_TYPE"] == ["color.rgb.r", "color.rgb.g", "color.rgb.b", "color.rgb.a"]
    assert "UNIT" not in rgb and "UNIT" not in rgba
    assert "EXTENDED_TYPE" not in leaf_of(par("Float", "Pos", size=3)).attributes()


def test_the_client_reads_the_published_color_as_rgb():
    # the client of this package sees the server's color as a color
    for size, style in ((3, "RGB"), (4, "RGBA")):
        node = leaf_of(par("RGBA", "Color", size=size)).attributes((0.0,) * size)
        assert spec_for(parse_leaf(node)).style == style


def test_toggle_type_is_its_value():
    leaf = leaf_of(par("Toggle", "Enable"))
    assert leaf.attributes((True,))["TYPE"] == "T"
    assert leaf.attributes((False,))["TYPE"] == "F"
    assert leaf.attributes((False,))["VALUE"] == [False]
    assert "RANGE" not in leaf.attributes((False,))


def test_menu_publishes_its_names_and_strmenu_none():
    menu = leaf_of(par("Menu", "Shape", menu=("sine", "saw"))).attributes(("saw",))
    assert menu["TYPE"] == "s" and menu["RANGE"] == [{"VALS": ["sine", "saw"]}] and menu["VALUE"] == ["saw"]
    strmenu = leaf_of(par("StrMenu", "Smenu", menu=("a", "b"))).attributes(("free text",))
    assert strmenu["TYPE"] == "s" and "RANGE" not in strmenu and strmenu["VALUE"] == ["free text"]
    assert leaf_of(par("Str", "Text")).attributes(("hi",))["TYPE"] == "s"


def test_pulse_and_momentary_are_impulses_without_value():
    for style in ("Pulse", "Momentary"):
        node = leaf_of(par(style, "Go")).attributes((False,))
        assert node["TYPE"] == "I" and "VALUE" not in node and "RANGE" not in node


def test_readonly_is_access_one():
    assert leaf_of(par("Float", readonly=True)).attributes()["ACCESS"] == 1


def test_every_leaf_is_critical_so_libossia_writes_on_the_websocket():
    for p in (par("Float"), par("Toggle", "Enable"), par("Pulse", "Go"), par("Str", "Text"),
              par("Menu", "Shape", menu=("a",)), par("RGBA", "Color", size=3)):
        assert leaf_of(p).attributes()["CRITICAL"] is True, p.style


def test_other_styles_are_not_published():
    for style in ("File", "Folder", "OP", "COMP", "TOP", "CHOP", "DAT", "SOP", "MAT", "PanelCOMP",
                  "Python", "Header", "Object", "Sequence"):
        out = leaf_of(par(style, "X"))
        assert isinstance(out, Unpublished) and out.style == style


def test_publish_all_reports_collisions_and_shared_pages():
    pars = [par("Float", "Gain", page="My Page"), par("Float", "Gain", page="My_Page"),
            par("Float", "Pos", page="My_Page"), par("File", "Path")]
    leaves, unpublished, warnings = publish_all(pars)
    assert sorted(leaves) == ["/my_page/gain", "/my_page/pos"]
    assert leaves["/my_page/gain"].page == "My Page"
    assert [u.name for u in unpublished] == ["Gain", "Path"]
    assert "already taken" in unpublished[0].reason
    assert any("both publish under /my_page" in w for w in warnings)
    assert any("collision /my_page/gain" in w for w in warnings)


def test_encode_and_decode_round_trip():
    cases = [(par("Float", size=3), (0.25, 0.5, 1.0)), (par("Int", "Count"), (7,)),
             (par("Toggle", "Enable"), (True,)), (par("Toggle", "Enable"), (False,)),
             (par("Menu", "Shape", menu=("sine", "saw")), ("saw",)), (par("Str", "Text"), ("hello",))]
    for p, values in cases:
        leaf = leaf_of(p)
        [m] = decode_packet(encode(leaf, values))
        assert decode(leaf, m) == values, p.style


def test_decode_bounds_as_the_clipmode_says():
    leaf = leaf_of(par("Float", min=(-1.0,), max=(1.0,), clamp_min=(True,), clamp_max=(False,),
                       norm_max=(2.0,)))
    assert decode(leaf, Message("/look/gain", "f", (-5.0,))) == (-1.0,)
    assert decode(leaf, Message("/look/gain", "f", (5.0,))) == (5.0,)     # high side free
    ints = leaf_of(par("Int", "Count", min=(0.0,), max=(10.0,), clamp_min=(True,), clamp_max=(True,)))
    assert decode(ints, Message("/look/count", "f", (3.6,))) == (4,)
    assert decode(ints, Message("/look/count", "i", (99,))) == (10,)


def test_decode_refusals():
    ro = leaf_of(par("Float", readonly=True))
    assert isinstance(decode(ro, Message("/look/gain", "f", (0.5,))), Refusal)
    menu = leaf_of(par("Menu", "Shape", menu=("sine", "saw")))
    assert isinstance(decode(menu, Message("/look/shape", "s", ("noise",))), Refusal)
    vec = leaf_of(par("Float", "Pos", size=3))
    assert isinstance(decode(vec, Message("/look/pos", "ff", (1.0, 2.0))), Refusal)
    assert isinstance(decode(vec, Message("/look/pos", "sff", ("a", 1.0, 2.0))), Refusal)
    assert isinstance(decode(leaf_of(par("Str", "Text")), Message("/look/text", "i", (1,))), Refusal)


def test_toggle_accepts_numbers_and_impulses_take_anything():
    toggle = leaf_of(par("Toggle", "Enable"))
    assert decode(toggle, Message("/look/enable", "i", (1,))) == (True,)
    assert decode(toggle, Message("/look/enable", "f", (0.0,))) == (False,)
    pulse = leaf_of(par("Pulse", "Go"))
    assert decode(pulse, Message("/look/go", "", ())) == (IMPULSE,)
    assert decode(pulse, Message("/look/go", "N", (None,))) == (IMPULSE,)


def test_json_value_types():
    assert json_value(leaf_of(par("Int", "Count")), (3,)) == [3]
    assert json_value(leaf_of(par("Float")), (3,)) == [3.0]
    assert json_value(leaf_of(par("Pulse", "Go")), (False,)) is None
    assert isinstance(leaf_of(par("Float")), Leaf)
