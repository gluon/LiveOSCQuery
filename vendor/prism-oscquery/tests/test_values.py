# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import pytest

from prism_oscquery.osc import IMPULSE, decode_packet
from prism_oscquery.params import specs_for
from prism_oscquery.tree import parse_tree
from prism_oscquery.values import (
    Refusal, RepeatFilter, clamp, note_incoming, prepare_write,
)


@pytest.fixture
def specs(demo_tree, forms_tree):
    a, _, _ = specs_for(parse_tree(demo_tree))
    b, _, _ = specs_for(parse_tree(forms_tree))
    return {**a, **b}


def sent(packet):
    (msg,) = decode_packet(packet)
    return msg.typetags, msg.args


def test_clamp_follows_the_owner_clipmode(specs):
    # both (the demo's /ui/gain and /ui/voices)
    assert clamp(specs["/ui/gain"], [42.0]) == ((6.0,), True)
    assert clamp(specs["/ui/gain"], [-100]) == ((-60.0,), True)
    assert clamp(specs["/ui/gain"], [0.0]) == ((0.0,), False)
    assert clamp(specs["/ui/voices"], [3.6]) == ((4,), False)
    assert clamp(specs["/ui/voices"], [99]) == ((16,), True)
    assert clamp(specs["/bench/list3"], [-1, 5, 11]) == ((0.0, 5.0, 10.0), True)
    # none (the demo's /manual/level, RANGE 0..1): not bounded
    assert clamp(specs["/manual/level"], [2.0]) == ((2.0,), False)
    assert clamp(specs["/manual/level"], [-1.0]) == ((-1.0,), False)
    # low and high bound one side only
    assert clamp(specs["/bench/float_low"], [-5.0]) == ((0.0,), True)
    assert clamp(specs["/bench/float_low"], [50.0]) == ((50.0,), False)
    assert clamp(specs["/bench/float_high"], [-5.0]) == ((-5.0,), False)
    assert clamp(specs["/bench/float_high"], [50.0]) == ((10.0,), True)
    # wrap is left to the device; no CLIPMODE reads as none
    assert clamp(specs["/bench/float_wrap"], [50.0]) == ((50.0,), False)
    assert clamp(specs["/bench/int_norange"], [10 ** 6]) == ((10 ** 6,), False)


def test_write_is_clamped_and_typed(specs):
    f = RepeatFilter()
    assert sent(prepare_write(specs["/ui/gain"], [42.0], f)) == ("f", (6.0,))
    assert sent(prepare_write(specs["/manual/level"], [2.0], f)) == ("f", (2.0,))
    assert sent(prepare_write(specs["/ui/voices"], [7.0], f)) == ("i", (7,))
    assert sent(prepare_write(specs["/bench/bool_true"], [0], f)) == ("F", (False,))
    assert sent(prepare_write(specs["/bench/bool_true"], [1], f)) == ("T", (True,))
    assert sent(prepare_write(specs["/bench/bang"], [None], f)) == ("I", (IMPULSE,))
    assert sent(prepare_write(specs["/bench/nil"], [None], f)) == ("N", (None,))
    assert sent(prepare_write(specs["/bench/string_vals"], ["world"], f)) == ("s", ("world",))


def test_read_only_and_unknown_menu_value_are_refused_locally(specs):
    f = RepeatFilter()
    r = prepare_write(specs["/bench/float_array"], [1.0], f)
    assert isinstance(r, Refusal) and "GET" in r.reason
    assert isinstance(prepare_write(specs["/bench/string_vals"], ["other"], f), Refusal)


def test_repeats_are_dropped_after_float32_rounding(specs):
    f = RepeatFilter()
    assert prepare_write(specs["/ui/gain"], [0.1], f) is not None
    assert prepare_write(specs["/ui/gain"], [0.1 + 1e-12], f) is None
    assert prepare_write(specs["/ui/gain"], [0.2], f) is not None
    # two clamped values that land on the same bound are one value
    assert prepare_write(specs["/ui/gain"], [50.0], f) is not None
    assert prepare_write(specs["/ui/gain"], [60.0], f) is None


def test_pulses_are_never_filtered(specs):
    f = RepeatFilter()
    assert prepare_write(specs["/bench/bang"], [None], f) is not None
    assert prepare_write(specs["/bench/bang"], [None], f) is not None


def test_a_write_equal_to_a_received_value_goes_and_only_our_own_repeat_is_filtered(specs):
    """JB, R2, A."""
    f = RepeatFilter()
    note_incoming(specs["/ui/gain"], (-3.0,), f)
    assert prepare_write(specs["/ui/gain"], [-3.0], f) is not None
    assert prepare_write(specs["/ui/gain"], [-3.0], f) is None
    note_incoming(specs["/ui/gain"], (-6.0,), f)            # the device moved: our last write goes again
    assert prepare_write(specs["/ui/gain"], [-3.0], f) is not None
    note_incoming(specs["/bench/bool_true"], (False,), f)
    assert prepare_write(specs["/bench/bool_true"], [False], f) is not None
    assert prepare_write(specs["/bench/bool_true"], [False], f) is None
    assert prepare_write(specs["/bench/bool_true"], [True], f) is not None
