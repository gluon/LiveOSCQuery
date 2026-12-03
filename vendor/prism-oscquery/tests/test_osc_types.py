# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""D-0126: encode_write checks each argument against its OSC type (i int32,
h int64, f float32 finite and within its bounds, d finite) and raises
ValueError; each caller deals with it without ending the frame or the
connection. One check for every path: Write() of the TD component, the CHOP
input, the h and d leaves."""

import dataclasses
import json
import struct

import pytest

from prism_oscquery.osc import decode_packet
from prism_oscquery.params import specs_for
from prism_oscquery.session import Log, Session
from prism_oscquery.tree import parse_tree
from prism_oscquery.values import encode_write

LAN = "192.168.1.10"


@pytest.fixture
def specs(demo_tree, forms_tree):
    a, _, _ = specs_for(parse_tree(demo_tree))
    b, _, _ = specs_for(parse_tree(forms_tree))
    return {**a, **b}


def as_tags(spec, tags):
    return dataclasses.replace(spec, typetags=tags)


def args(packet):
    (m,) = decode_packet(packet)
    return m.typetags, m.args


@pytest.mark.parametrize("value", [2 ** 31, -(2 ** 31) - 1, 1e10, -1e10])
def test_an_int_outside_int32_raises_value_error(specs, value):
    with pytest.raises(ValueError, match="int32"):
        encode_write(specs["/bench/int_norange"], [value])


def test_the_bounds_of_int32_go(specs):
    for v in (2 ** 31 - 1, -(2 ** 31)):
        assert args(encode_write(specs["/bench/int_norange"], [v])) == ("i", (v,))


@pytest.mark.parametrize("value", [1e300, -1e300, 3.5e38])
def test_a_float_outside_float32_raises_value_error(specs, value):
    with pytest.raises(ValueError, match="float32"):
        encode_write(specs["/manual/level"], [value])


def test_a_float_at_the_bound_of_float32_goes(specs):
    assert args(encode_write(specs["/manual/level"], [3.4e38]))[0] == "f"


def test_a_component_of_a_vector_is_checked(specs):
    vec = as_tags(specs["/bench/list3"], "fif")
    vec = dataclasses.replace(vec, clipmodes=("none",) * 3)
    with pytest.raises(ValueError, match="int32"):
        encode_write(vec, [0.0, 1e10, 0.0])


def test_an_h_leaf_is_checked_against_int64(specs):
    h = as_tags(specs["/bench/int_norange"], "h")
    # the decoder reads no h nor d (no leaf of the client has them): the bytes are read here
    for v in (2 ** 40, 2 ** 63 - 1, -(2 ** 63)):
        packet = encode_write(h, [v])
        assert b",h\0\0" in packet and packet.endswith(struct.pack(">q", v))
    for bad in (2 ** 63, -(2 ** 63) - 1):
        with pytest.raises(ValueError, match="int64"):
            encode_write(h, [bad])


def test_a_d_leaf_takes_a_large_finite_double(specs):
    d = as_tags(specs["/manual/level"], "d")
    packet = encode_write(d, [1e300])
    assert b",d\0\0" in packet and packet.endswith(struct.pack(">d", 1e300))


@pytest.mark.parametrize("bad", [float("inf"), float("nan")])
def test_a_d_or_f_value_not_finite_is_never_sent(specs, bad):
    """Refused before the check, as before (D-0105): a Refusal, not sent."""
    for spec in (specs["/manual/level"], as_tags(specs["/manual/level"], "d")):
        assert not isinstance(encode_write(spec, [bad]), bytes)


@pytest.fixture
def connected(demo_tree, demo_host_info):
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    s.on_ws_open(now=0.3)
    return s


def test_a_user_change_outside_its_osc_type_is_refused_and_logged(connected):
    """The path of Write() and of the CHOP input: the session says it and
    sends nothing; the frame does not fall."""
    actions = connected.user_change("/manual/level", [1e300])
    assert len(actions) == 1 and isinstance(actions[0], Log)
    assert actions[0].message.startswith("refused /manual/level: ") and "float32" in actions[0].message
    assert connected.flush_out(now=1.0) == []
    assert connected.user_change("/manual/level", [0.5]) == []          # the next write still goes
    assert connected.flush_out(now=1.1) != []


def test_a_value_received_that_its_leaf_cannot_send_does_not_end_the_frame(connected):
    """A value from the device, compared with a write held: it differs, and
    the device's value is read later, without raising."""
    spec = connected.specs["/manual/level"]
    connected.user_change("/manual/level", [0.5])
    connected._crossing(spec, [1e300], now=1.0)
    assert "/manual/level" in connected._settle


def test_a_set_outside_float32_leaves_the_client_connected_and_the_next_set_goes():
    """The client's own thread runs user_change: a ValueError there would end
    the client. The write is refused, the device keeps its value, the next
    write goes."""
    pytest.importorskip("websockets")
    import time
    from prism_oscquery.net import OscQueryClient, OscQueryServer
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/a", 0.25)
    server.start()
    client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py").start()
    try:
        assert client.wait_connected(5)
        client.set("/a", 1e300)
        client.set("/a", 0.75)
        end = time.monotonic() + 4
        while time.monotonic() < end and server.get("/a") != (0.75,):
            time.sleep(0.01)
        assert server.get("/a") == (0.75,)
        assert client.state == "connected"
    finally:
        client.close()
        server.close()


@pytest.mark.parametrize("tags,value,name", [("d", float("inf"), "double"), ("d", float("nan"), "double"),
                                             ("f", float("inf"), "float32"), ("i", float("inf"), "int32"),
                                             ("h", float("nan"), "int64")])
def test_the_check_itself_refuses_what_is_not_finite(tags, value, name):
    """encode_write refuses these before (D-0105); the check alone does too."""
    from prism_oscquery.values import check_osc_args
    with pytest.raises(ValueError, match=name):
        check_osc_args(tags, [value])
