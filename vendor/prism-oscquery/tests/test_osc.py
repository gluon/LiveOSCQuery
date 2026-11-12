# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import struct

import pytest

from prism_oscquery.osc import (
    IMPULSE, Message, OscError, decode_packet, encode_bundle, encode_message,
)


def test_float_message_matches_the_osc_spec_bytes():
    # "/bench/float_bi" ,f 2.0 as listed by the reference server's log
    data = encode_message("/bench/float_bi", [2.0])
    assert data == (b"/bench/float_bi\0" + b",f\0\0" + struct.pack(">f", 2.0))
    assert len(data) % 4 == 0


@pytest.mark.parametrize("args, tags", [
    ([1.5], "f"),
    ([-7], "i"),
    (["hello"], "s"),
    (["abc"], "s"),       # exactly 3 bytes: padding must still add one zero
    (["abcd"], "s"),      # 4 bytes: padding adds a full word
    ([True], "T"),
    ([False], "F"),
    ([None], "N"),
    ([IMPULSE], "I"),
    ([1.0, 2.0, 3.0], "fff"),
    ([1, 2.5, "x", True], "ifsT"),
    ([], ""),
])
def test_round_trip(args, tags):
    (msg,) = decode_packet(encode_message("/a/b", args))
    assert msg == Message("/a/b", tags, tuple(args))


def test_forced_typetag_sends_an_integral_value_as_float():
    (msg,) = decode_packet(encode_message("/x", [3], "f"))
    assert msg.typetags == "f" and msg.args == (3.0,)


def test_float32_rounding_is_what_comes_back():
    (msg,) = decode_packet(encode_message("/x", [0.1]))
    assert msg.args[0] == struct.unpack(">f", struct.pack(">f", 0.1))[0]
    assert msg.args[0] != 0.1


def test_bundle_is_flattened_in_order():
    a = encode_message("/a", [1])
    b = encode_message("/b", ["s"])
    inner = encode_bundle([b])
    msgs = decode_packet(encode_bundle([a, inner]))
    assert [m.address for m in msgs] == ["/a", "/b"]


def test_message_without_typetag_string():
    (msg,) = decode_packet(b"/old\0\0\0\0")
    assert msg == Message("/old", "", ())


@pytest.mark.parametrize("data", [
    b"/a\0\0,d\0\0" + b"\0" * 8,           # double: not handled
    b"/a\0\0,f\0\0\0\0",                   # truncated float
    b"/a\0\0,s\0\0abc",                    # unterminated string
    b"a\0\0\0,f\0\0" + b"\0" * 4,           # address without slash
    b"/a\0\0f\0\0\0" + b"\0" * 4,           # typetag without comma
])
def test_malformed_or_unsupported_packets_raise(data):
    with pytest.raises(OscError):
        decode_packet(data)


def test_encode_refuses_bad_input():
    with pytest.raises(OscError):
        encode_message("no/slash", [1])
    with pytest.raises(OscError):
        encode_message("/a", [1, 2], "f")
    with pytest.raises(OscError):
        encode_message("/a", [object()])


def test_frames_received_from_libossia_decode():
    import json
    from pathlib import Path
    doc = json.loads((Path(__file__).parent / "fixtures" / "demo_ws_frames.json").read_text())
    decoded = [decode_packet(bytes.fromhex(h)) for h in doc["frames_hex"]]
    assert decoded == [
        [Message("/ui/gain", "f", (-20.0,))],
        [Message("/ui/gain", "f", (-6.5,))],
        [Message("/ui/gain", "f", (3.25,))],
        [Message("/ui/voices", "i", (7,))],
        [Message("/ui/gain", "f", (-12.0,))],
        [Message("/ui/voices", "i", (4,))],
    ]


def test_split_bundles_keeps_order_and_stays_under_the_limit():
    from prism_oscquery.osc import split_bundles
    packets = [encode_message(f"/p/{i}", [float(i)]) for i in range(300)]
    datagrams = split_bundles(packets, limit=1400)
    assert len(datagrams) > 1 and all(len(d) <= 1400 for d in datagrams)
    assert [m.address for d in datagrams for m in decode_packet(d)] == [f"/p/{i}" for i in range(300)]


def test_split_bundles_sends_a_lone_or_oversized_packet_unbundled():
    from prism_oscquery.osc import split_bundles
    small = encode_message("/a", [1.0])
    assert split_bundles([small]) == [small]
    huge = encode_message("/b", ["x" * 2000])
    assert split_bundles([small, huge, small], limit=1400) == [small, huge, small]



def test_array_brackets_are_typetags_without_an_argument():
    data = encode_message("/n", [100, 1.0, 2.0, 7], "i[ff]i")
    assert data == encode_message("/n", [100, 1.0, 2.0, 7], "iffi").replace(b",iffi\0\0\0", b",i[ff]i\0")
    assert decode_packet(data) == [Message("/n", "i[ff]i", (100, 1.0, 2.0, 7))]


def test_the_arguments_are_counted_without_the_brackets():
    with pytest.raises(OscError):
        encode_message("/n", [1.0], "[ff]")
