# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Defects found by reading the code on 2026-11-27, each one reproduced, then
fixed.

Every test states the behaviour expected, and failed before the fix of its
defect: an echo expected from a server that sends none, a deferred write that
crossed a value, numbers that are not finite, strings that are not UTF-8,
values of another type, a repeat filtered on a leaf nobody listens to, the
cost of a renaming, tables that grew without bound, and get() after a write
the client refused; then values of the host that are not finite or that no
int32 holds, a float no int32 holds from a client, and a client that writes
NaN.
"""

import json
import math
import time
from dataclasses import replace

import pytest
from pytest import approx

from prism_oscquery.osc import OscError, decode_packet, encode_bundle, encode_message
from prism_oscquery.publish import ParDesc
from prism_oscquery.server import MAX_LOGGED, Log as ServerLog, SendBinary, Server, SetValues as Applied, Written
from prism_oscquery.session import Fetch, Log, Rebuild, Session, SetValues

LAN = "192.0.2.10"


def of(actions, kind):
    return [a for a in actions if isinstance(a, kind)]


def par(style, name, page="Look", size=1, **kw):
    defaults = dict(label=name, norm_min=(0.0,) * size, norm_max=(1.0,) * size, min=(0.0,) * size,
                    max=(1.0,) * size, clamp_min=(False,) * size, clamp_max=(False,) * size)
    defaults.update(kw)
    return ParDesc(page, name, style, size=size, **defaults)


def server():
    s = Server(name="review", osc_port=7111)
    s.update([par("Float", "Gain"), par("Int", "Count", max=(10.0,)), par("Str", "Label")],
             {"/look/gain": (0.5,), "/look/count": (3,), "/look/label": ("a",)})
    s.flush_out()
    return s


def listening(s, client, *paths):
    s.ws_open(client)
    for p in paths:
        s.ws_text(client, json.dumps({"COMMAND": "LISTEN", "DATA": p}))


def sent_to(actions, client):
    out = []
    for a in actions:
        if isinstance(a, SendBinary) and a.client == client:
            out += [(m.address, m.args) for m in decode_packet(a.data)]
    return out


@pytest.fixture
def connected(demo_tree, demo_host_info):
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    s.on_ws_open(now=0.3)
    return s


# -- client ------------------------------------------------------------------

def test_a_device_that_comes_back_to_our_value_is_followed(connected):
    """We write 2. A server that sends no value back to its writer (ours do
    not) never uses up the echo the session expects. The device then moves to
    5 and back to 2 within ECHO_TIMEOUT: the second message has the bytes of
    our write, and is a value of the device, not the echo of our write. The
    5 in between ended the wait for that echo."""
    held = {}

    def apply(actions):
        for sv in of(actions, SetValues):
            held.update(dict(sv.updates))

    connected.user_change("/manual/level", [2.0])
    connected.flush_out(now=1.0)
    connected.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.2)
    apply(connected.flush_in(now=1.2))
    for read in of(connected.tick(now=1.31), Fetch):            # the reading after a crossing
        apply(connected.on_fetch("value", True, '{"VALUE": 5.0}', now=1.32, path=read.path, attempt=read.attempt))
    assert held["/manual/level"] == (5.0,)
    connected.on_ws_binary(encode_message("/manual/level", [2.0]), now=1.5)
    apply(connected.flush_in(now=1.5))
    for now in (1.7, 2.5, 5.0):
        for read in of(connected.tick(now=now), Fetch):
            apply(connected.on_fetch("value", True, '{"VALUE": 2.0}', now=now, path=read.path, attempt=read.attempt))
    assert held["/manual/level"] == (2.0,)


@pytest.mark.parametrize("order, held", [(("device", "ours"), 2.0), (("ours", "device"), 5.0)])
def test_with_a_server_that_sends_every_value_back_the_client_ends_on_the_value_it_holds(connected, order, held):
    """A server that sends each value to every client, its writer included,
    sends them in the order it applied them. We write 2 while the device goes
    to 5. Applied after the 5, our 2 comes back behind it and is the value the
    server holds: it is applied, at once, without waiting for a reading.
    Applied before, it comes back first and is dropped as our echo."""
    connected.user_change("/manual/level", [2.0])
    (write,) = connected.flush_out(now=1.0)
    frames = {"ours": write.data, "device": encode_message("/manual/level", [5.0])}
    values = {}
    for who in order:
        connected.on_ws_binary(frames[who], now=1.01)
    for sv in of(connected.flush_in(now=1.02), SetValues):
        values.update(dict(sv.updates))
    assert values.get("/manual/level", (2.0,)) == (held,)
    assert connected.stats["echoes"] == (1 if order[0] == "ours" else 0) and connected._echoes == {}


def test_a_value_of_another_type_does_not_lose_the_values_of_the_frame(connected):
    """A device sends a string for a float leaf, in the frame of a good value
    for another leaf: flush_in() raised, and the good value, already taken
    out of what waits, was never applied. The string is ignored, counted and
    said once."""
    for now in (1.0, 2.0):
        connected.on_ws_binary(encode_message("/ui/gain", [-3.0 * now]), now=now)
        connected.on_ws_binary(encode_message("/manual/level", ["high"]), now=now)
        actions = connected.flush_in(now=now)
        assert dict(of(actions, SetValues)[0].updates) == {"/ui/gain": (-3.0 * now,)}
        assert len(of(actions, Log)) == (1 if now == 1.0 else 0)
    assert connected.stats["mistyped"] == 2 and connected.stats["applied"] == 2


@pytest.mark.parametrize("value", [math.nan, math.inf, 1e12, "3", None])
def test_a_value_no_int_holds_is_ignored_for_an_int_leaf(connected, value):
    """/ui/voices is an int: NaN, an infinity, a float beyond 32 bits, a
    string, nil. Each raised in flush_in(), from the encoding of the value."""
    connected.on_ws_binary(encode_message("/ui/voices", [value]), now=1.0)
    assert of(connected.flush_in(now=1.0), SetValues) == [] and connected.stats["mistyped"] == 1


def test_a_float_for_an_int_leaf_and_an_int_for_a_float_leaf_are_values(connected):
    connected.on_ws_binary(encode_message("/ui/voices", [3.0], "f"), now=1.0)
    connected.on_ws_binary(encode_message("/ui/gain", [-3], "i"), now=1.0)
    (applied,) = of(connected.flush_in(now=1.0), SetValues)
    assert dict(applied.updates) == {"/ui/voices": (3.0,), "/ui/gain": (-3,)} and connected.stats["mistyped"] == 0


def test_a_reading_answered_with_a_value_of_another_type_is_said_not_raised(connected):
    """The reading after a crossing: the device answers ?VALUE with a string
    for a float leaf. on_fetch() raised."""
    connected.user_change("/manual/level", [2.0])
    connected.flush_out(now=1.0)
    connected.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.2)
    connected.flush_in(now=1.2)
    (read,) = of(connected.tick(now=1.31), Fetch)
    actions = connected.on_fetch("value", True, '{"VALUE": "high"}', now=1.32, path=read.path, attempt=read.attempt)
    assert of(actions, SetValues) == [] and "'high'" in of(actions, Log)[0].message


def test_a_tree_whose_value_is_of_another_type_gives_the_leaf_without_that_value(demo_tree, demo_host_info):
    """The device serves a string as the VALUE of a float leaf: reading the
    tree raised. The leaf is there, its value is not, and it is said."""
    tree = json.loads(json.dumps(demo_tree))
    tree["CONTENTS"]["manual"]["CONTENTS"]["level"]["VALUE"] = "high"
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    actions = s.on_fetch("tree", True, json.dumps(tree), now=0.2)
    (rebuild,), (values,) = of(actions, Rebuild), of(actions, SetValues)
    assert "/manual/level" in rebuild.specs and "/manual/level" not in dict(values.updates)
    assert "/ui/gain" in dict(values.updates) and s.stats["mistyped"] == 1


def test_a_string_that_is_not_utf8_is_an_undecodable_frame_for_the_client(connected):
    """The address is known, the string argument is Latin-1. decode_packet()
    raised UnicodeDecodeError, which is no OscError; on_ws_binary() let it
    out, and the host's WebSocket reader ended: the client reconnected each
    time the device sent that value."""
    frame = b"/manual/level\0\0\0,s\0\0" + b"caf\xe9\0\0\0\0"
    (line,) = connected.on_ws_binary(frame, now=1.0)
    assert line.message.startswith("undecodable OSC frame")


@pytest.mark.parametrize("packet", [b"/a\0\0,s\0\0caf\xe9\0\0\0\0",                # the argument
                                    b"/caf\xe9\0\0\0,f\0\0\0\0\0\0",              # the address
                                    b"/a\0\0,\xe9\0\0\0\0\0\0"])                   # the typetags
def test_a_string_that_is_not_utf8_is_an_osc_error(packet):
    with pytest.raises(OscError):
        decode_packet(packet)


@pytest.mark.parametrize("address", ["/manual/level", "/ui/voices"])
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_the_client_refuses_to_write_a_value_that_is_not_finite(connected, address, value):
    """A float leaf and an int leaf. NaN left for the device on the float
    leaf, and raised on the int leaf. Nothing is sent, and it is said."""
    (line,) = connected.user_change(address, [value])
    assert isinstance(line, Log) and line.message.startswith(f"refused {address}")
    assert connected.flush_out(now=1.0) == []
    connected.user_change(address, [1.0])
    (write,) = connected.flush_out(now=2.0)
    assert decode_packet(write.data)[0].args == (1.0,)


def test_get_keeps_the_value_of_the_device_after_a_write_that_is_not_finite(demo_tree, demo_host_info):
    pytest.importorskip("websockets")
    from prism_oscquery.net import OscQueryClient

    c = OscQueryClient(host="127.0.0.1", port=9)            # never started: no socket
    s = c.session
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    c._do([a for a in s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2) if isinstance(a, (Rebuild, SetValues))])
    for address in ("/ui/gain", "/ui/voices"):
        before = c.get(address)
        c._set_local(address, (math.nan,))
        assert c.get(address) == before and before is not None


# -- server ------------------------------------------------------------------

def test_a_string_that_is_not_utf8_is_an_undecodable_packet_for_the_server():
    """Over the WebSocket the exception ended the handler of that client,
    which was disconnected; counted as undecodable, it is only logged."""
    s = server()
    listening(s, "a", "/look/label")
    s.ws_binary("a", b"/look/label\0,s\0\0caf\xe9\0\0\0\0")
    assert s.stats["undecodable"] == 1


def test_a_deferred_write_that_crossed_a_value_goes_back_to_its_writer():
    """The crossing of test_server.py, with defer_writes: the server sends
    0.7 to a while a sends 0.2. The host applies 0.2 as written and says so.
    As without defer, the writer gets 0.2 back: it showed 0.7 last."""
    s = server()
    s.defer_writes = True
    listening(s, "a", "/look/gain")
    s.frame_values({"/look/gain": (0.7,)})
    assert sent_to(s.flush_out(), "a") == [("/look/gain", (approx(0.7),))]
    s.ws_binary("a", encode_message("/look/gain", [0.2], "f"))
    (w,) = of(s.flush_in(), Written)
    s.applied(w.address, w.values, w.origin, w.values)
    assert sent_to(s.flush_out(), "a") == [("/look/gain", (approx(0.2),))]


def test_a_deferred_write_that_crossed_is_answered_however_late_the_host_applies_it():
    """The crossing window is counted in frames from the value sent to the
    writer to its write, not to the moment the host says it applied it."""
    s = server()
    s.defer_writes = True
    listening(s, "a", "/look/gain")
    s.frame_values({"/look/gain": (0.7,)})
    s.flush_out()
    s.ws_binary("a", encode_message("/look/gain", [0.2], "f"))
    (w,) = of(s.flush_in(), Written)
    for _ in range(60):                                 # a second at 60 frames per second
        assert sent_to(s.flush_out(), "a") == []
    s.applied(w.address, w.values, w.origin, w.values)
    assert sent_to(s.flush_out(), "a") == [("/look/gain", (approx(0.2),))]


def test_a_deferred_write_that_did_not_cross_is_not_sent_back():
    s = server()
    s.defer_writes = True
    listening(s, "a", "/look/gain")
    s.ws_binary("a", encode_message("/look/gain", [0.2], "f"))
    (w,) = of(s.flush_in(), Written)
    s.applied(w.address, w.values, w.origin, w.values)
    assert sent_to(s.flush_out(), "a") == []


def strict(token):
    raise ValueError(f"{token} is not JSON")


def test_a_nan_written_by_a_client_leaves_the_tree_valid_json():
    """A client writes NaN to a float leaf without bounds (a division by zero
    upstream is enough). Applied, the tree would carry the token NaN, which
    is not JSON: a strict parser refuses the whole tree, for every client,
    until the value changes. It is refused, and the writer gets the value
    the server holds."""
    s = server()
    s.ws_open("a")
    s.ws_binary("a", encode_message("/look/gain", [math.nan], "f"))
    assert s.flush_in() == [] and s.stats["refused"] == 1
    json.loads(s.http("/", {}).body, parse_constant=strict)
    assert sent_to(s.flush_out(), "a") == [("/look/gain", (0.5,))]


@pytest.mark.parametrize("value", [math.inf, -math.inf])
def test_an_infinity_written_by_a_client_is_refused(value):
    s = server()
    s.ws_open("a")
    s.udp(encode_message("/look/gain", [value], "f"), ("192.0.2.9", 9000), 0.0)
    assert s.flush_in() == [] and s.stats["refused"] == 1
    json.loads(s.http("/", {}).body, parse_constant=strict)


def test_a_nan_in_a_bundle_does_not_take_the_other_values_with_it():
    s = server()
    s.ws_open("a")
    s.ws_binary("a", encode_bundle([encode_message("/look/gain", [math.nan], "f"),
                                    encode_message("/look/count", [4], "i")]))
    (applied,) = of(s.flush_in(), Applied)
    assert applied.updates == (("/look/count", (4,)),) and s.stats["refused"] == 1


def test_a_nan_for_an_int_leaf_is_refused_not_raised():
    """round(nan) raised ValueError in clamp(): over the WebSocket the
    exception ended the handler of that client."""
    s = server()
    s.ws_open("a")
    s.ws_binary("a", encode_message("/look/count", [math.nan], "f"))
    assert s.stats["refused"] == 1


def test_a_nan_for_a_toggle_is_refused():
    s = Server(name="review", osc_port=7111)
    s.update([par("Toggle", "On")], {"/look/on": (False,)})
    s.ws_open("a")
    s.ws_binary("a", encode_message("/look/on", [math.nan], "f"))
    assert s.flush_in() == [] and s.stats["refused"] == 1


@pytest.mark.parametrize("value", [math.nan, math.inf])
def test_the_host_cannot_set_a_value_that_is_not_finite(value):
    pytest.importorskip("websockets")
    from prism_oscquery.net import OscQueryServer

    s = OscQueryServer("review", announce=False)            # never started: no socket
    s.add_float("/gain", 0.5)
    s.add_int("/count", 3)
    for address in ("/gain", "/count"):
        with pytest.raises(ValueError, match="finite"):
            s.set(address, value)
    with pytest.raises(ValueError, match="finite"):
        s.add_float("/other", value)
    assert s.get("/gain") == (0.5,) and s.get("/count") == (3,)


# -- the host's own values --------------------------------------------------

def tree_of(s):
    return json.loads(s.http("/", {}).body, parse_constant=strict)


@pytest.mark.parametrize("address, bad, held, moved", [("/look/gain", math.nan, 0.5, 0.75), ("/look/gain", math.inf, 0.5, 0.75),
                                                       ("/look/gain", 1e300, 0.5, 0.75), ("/look/gain", -3.5e38, 0.5, 0.75),
                                                       ("/look/count", math.nan, 3, 4), ("/look/count", 10 ** 12, 3, 4),
                                                       ("/look/count", -2 ** 31 - 1, 3, 2 ** 31 - 1), ("/look/count", 1e12, 3, 4)])
def test_a_value_of_the_host_the_server_cannot_hold_is_ignored_and_counted(address, bad, held, moved):
    """The host reads NaN from one of its parameters, frame after frame, or a
    number 32 bits do not hold from an int parameter. The tree carried the
    token NaN (or reading it raised, for an int leaf), and encoding the int
    for the listeners raised at the end of the frame: the leaf keeps the
    value it had, nothing is sent, the count goes up once, the line is said
    once, and the next value it can hold is a value again."""
    s = server()
    listening(s, "a", address)
    lines = []
    for _ in range(3):
        s.frame_values({address: (bad,)})
        actions = s.flush_out()
        lines += of(actions, ServerLog)
        assert sent_to(actions, "a") == []
    name = address.rsplit("/", 1)[1]
    assert tree_of(s)["CONTENTS"]["look"]["CONTENTS"][name]["VALUE"] == [held]
    assert s.stats["host_ignored"] == 1 and len(lines) == 1 and address in lines[0].message
    s.frame_values({address: (moved,)})
    assert sent_to(s.flush_out(), "a") == [(address, (moved,))]
    s.frame_values({address: (bad,)})
    assert of(s.flush_out(), ServerLog) == [] and s.stats["host_ignored"] == 2      # said once, counted each time
    assert tree_of(s)["CONTENTS"]["look"]["CONTENTS"][name]["VALUE"] == [moved]


def test_the_largest_float32_of_the_host_is_a_value():
    """And so is what rounds to it: the encoder takes it."""
    s = server()
    listening(s, "a", "/look/gain")
    largest = (2 - 2 ** -23) * 2.0 ** 127
    for value in (largest, -largest, math.nextafter(2.0 ** 128 - 2.0 ** 103, 0)):
        s.frame_values({"/look/gain": (value,)})
        assert sent_to(s.flush_out(), "a") == [("/look/gain", (math.copysign(largest, value),))]
    assert s.stats["host_ignored"] == 0
    s.frame_values({"/look/gain": (2.0 ** 128 - 2.0 ** 103,)})
    assert sent_to(s.flush_out(), "a") == [] and s.stats["host_ignored"] == 1


def test_the_largest_and_the_smallest_int32_of_the_host_are_values():
    s = server()
    listening(s, "a", "/look/count")
    for value in (2 ** 31 - 1, -2 ** 31):
        s.frame_values({"/look/count": (value,)})
        assert sent_to(s.flush_out(), "a") == [("/look/count", (value,))]
    assert s.stats["host_ignored"] == 0


def test_a_leaf_the_host_gives_with_a_value_the_server_cannot_hold_has_no_value():
    """update() and change(): the leaf is published, without the value."""
    s = Server(name="review", osc_port=7111)
    actions = s.update([par("Float", "Gain"), par("Float", "Level")], {"/look/gain": (math.nan,), "/look/level": (0.25,)})
    assert [a for a in of(actions, ServerLog) if "/look/gain" in a.message] and s.stats["host_ignored"] == 1
    look = tree_of(s)["CONTENTS"]["look"]["CONTENTS"]
    assert "VALUE" not in look["gain"] and look["level"]["VALUE"] == [0.25]
    leaf = s.leaves["/look/level"]
    more = replace(leaf, address="/look/more", spec=replace(leaf.spec, address="/look/more"))
    actions = s.change(added={"/look/more": more}, values={"/look/more": (math.inf,)})
    assert [a for a in of(actions, ServerLog) if "/look/more" in a.message] and s.stats["host_ignored"] == 2
    assert "VALUE" not in tree_of(s)["CONTENTS"]["look"]["CONTENTS"]["more"]
    actions = s.update([par("Float", "Gain"), par("Float", "Level"), par("Int", "Count")],
                       {"/look/gain": (0.5,), "/look/level": (0.25,), "/look/count": (10 ** 12,)})
    assert [a for a in of(actions, ServerLog) if "/look/count" in a.message] and s.stats["host_ignored"] == 3
    assert "VALUE" not in tree_of(s)["CONTENTS"]["look"]["CONTENTS"]["count"]


@pytest.mark.parametrize("address, wrote, tags, bad, held", [("/look/gain", 0.2, "f", math.nan, 0.5),
                                                              ("/look/gain", 0.2, "f", 1e300, 0.5),
                                                              ("/look/count", 4, "i", 10 ** 12, 3)])
def test_a_host_that_says_it_applied_a_value_the_server_cannot_hold_keeps_the_value_held(address, wrote, tags, bad, held):
    """defer_writes: the host answers applied() with NaN, or with a number 32
    bits do not hold for an int leaf. Nothing changes, and the writer gets
    the value the server holds."""
    s = server()
    s.defer_writes = True
    listening(s, "a", address)
    listening(s, "b", address)
    s.ws_binary("a", encode_message(address, [wrote], tags))
    (w,) = of(s.flush_in(), Written)
    s.applied(w.address, (bad,), w.origin, w.values)
    actions = s.flush_out()
    assert sent_to(actions, "a") == [(address, (held,))] and sent_to(actions, "b") == []
    name = address.rsplit("/", 1)[1]
    assert s.stats["host_ignored"] == 1 and tree_of(s)["CONTENTS"]["look"]["CONTENTS"][name]["VALUE"] == [held]


# -- an int leaf and a number 32 bits do not hold ---------------------------

@pytest.mark.parametrize("value", [1e12, -1e12, 2147483648.0])
def test_a_float_no_int32_holds_is_refused_for_an_int_leaf(value):
    """Count is an int without clamp. The value was applied, and flush_out()
    raised when it encoded it for the listeners: the values of that frame
    were lost. It is refused, and the writer gets the value held."""
    s = server()
    listening(s, "a", "/look/count")
    listening(s, "b", "/look/count")
    s.ws_binary("a", encode_message("/look/count", [value], "f"))
    assert s.flush_in() == [] and s.stats["refused"] == 1
    actions = s.flush_out()
    assert sent_to(actions, "a") == [("/look/count", (3,))] and sent_to(actions, "b") == []


def test_a_float_beyond_the_bounds_of_a_clamped_int_leaf_is_still_bounded():
    s = Server(name="review", osc_port=7111)
    s.update([par("Int", "Count", max=(10.0,), clamp_min=(True,), clamp_max=(True,))], {"/look/count": (3,)})
    s.ws_open("a")
    s.ws_binary("a", encode_message("/look/count", [1e12], "f"))
    (applied,) = of(s.flush_in(), Applied)
    assert applied.updates == (("/look/count", (10,)),) and s.stats["refused"] == 0
    s.ws_binary("a", encode_message("/look/count", [2147483647], "i"))        # the largest int32, on the wire as one
    assert s.stats["refused"] == 0


def test_unknown_addresses_do_not_grow_the_tables_without_bound():
    """Each address never seen left an entry in the one-pass cache and one
    in the lines already logged, for as long as the leaves did not change: a
    sender that follows an older tree, or sprays addresses, grew them
    without end. The cache holds leaves only, the lines the last MAX_LOGGED."""
    s = server()
    for i in range(20000):
        s.udp(encode_message(f"/gone/{i}", [0.5], "f"), ("192.0.2.9", 9000), 0.0)
    assert len(s._fast) == 0 and len(s._logged) == MAX_LOGGED < 5000
    assert s.stats["unknown"] == 20000


def test_unknown_commands_do_not_grow_the_lines_logged_without_bound():
    s = server()
    s.ws_open("a")
    for i in range(20000):
        s.ws_text("a", json.dumps({"COMMAND": f"NOT_ONE_{i}"}))
    assert len(s._logged) == MAX_LOGGED


def test_a_line_is_still_logged_once_and_the_cache_still_holds_the_leaves():
    s = server()
    first = s.udp(encode_message("/gone", [0.5], "f"), ("192.0.2.9", 9000), 0.0)
    again = s.udp(encode_message("/gone", [0.5], "f"), ("192.0.2.9", 9000), 0.0)
    assert len(of(first, ServerLog)) == 1 and of(again, ServerLog) == []
    for address, value, tags in (("/look/gain", 0.25, "f"), ("/look/label", "b", "s")):
        s.udp(encode_message(address, [value], tags), ("192.0.2.9", 9000), 0.0)
    # a leaf read in one pass, and one that is not: both kept, so that neither is looked up again
    assert set(s._fast) == {b"/look/gain", b"/look/label"} and s._fast[b"/look/label"] is False


def test_renaming_a_container_costs_what_it_moves():
    """_rename() made the table of the values last sent again for every leaf
    it moved: moving n leaves a client listens to walked n * n entries. 4000
    leaves took half a second, with the GIL held; twice as many, four times."""
    def timed(n):
        s = Server(name="review", osc_port=7111)
        pars = [par("Float", f"P{i}", page="Old", address=f"/old/p{i}") for i in range(n)]
        s.update(pars, {f"/old/p{i}": (0.0,) for i in range(n)})
        s.ws_open("a")
        for i in range(n):
            s.ws_text("a", json.dumps({"COMMAND": "LISTEN", "DATA": f"/old/p{i}"}))
        s.frame_values({f"/old/p{i}": (1.0,) for i in range(n)})
        s.flush_out()                                   # a value sent to the client for every leaf
        t = time.perf_counter()
        s.change(renamed=[("/old", "/new")])
        return time.perf_counter() - t

    small, large = timed(1000), timed(4000)
    assert large < small * 8                            # linear would be 4


def following(demo_tree, demo_host_info, listening):
    s = Session(listening=listening)
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    s.on_ws_open(now=0.3)
    return s


def test_a_write_back_to_the_value_read_with_the_tree_is_sent(demo_tree, demo_host_info):
    """Nothing is listened to: the device may have moved /ui/gain since the
    tree was read (-12). Writing -12 is then a change for the device, but the
    repeat filter compared it with the value last received and sent nothing;
    the same write could be repeated for ever without effect. Every write to
    a leaf that is not listened to goes."""
    s = following(demo_tree, demo_host_info, "none")
    for now in (1.0, 2.0):
        s.user_change("/ui/gain", [-12.0])
        (write,) = s.flush_out(now=now)
        assert decode_packet(write.data)[0].args == (-12.0,)


def test_the_repeat_of_our_own_write_is_filtered_only_on_a_leaf_listened_to(demo_tree, demo_host_info):
    """The leaf is listened to: the device says when it moves, and our own
    last write repeated is no change. A leaf that is not listened to may
    have moved since: the same write goes again. (A write equal to the value
    read with the tree goes in both cases: JB, R2, A.)"""
    s = following(demo_tree, demo_host_info, ["/ui/gain"])
    s.user_change("/ui/gain", [-3.0])
    s.user_change("/manual/level", [0.25])
    s.flush_out(now=1.0)
    s.user_change("/ui/gain", [-3.0])
    s.user_change("/manual/level", [0.25])
    (write,) = s.flush_out(now=2.0)
    assert decode_packet(write.data)[0].address == "/manual/level"
    s.ignore(["/ui/gain"])
    s.user_change("/ui/gain", [-3.0])
    assert [m.address for a in of(s.flush_out(now=3.0), type(write)) for m in decode_packet(a.data)] == ["/ui/gain"]


def test_get_does_not_tell_a_value_the_device_refused(demo_tree, demo_host_info):
    """set() on a read-only leaf is refused by the session and logged, but
    the client had already put the value in what get() tells."""
    pytest.importorskip("websockets")
    from prism_oscquery.net import OscQueryClient

    tree = json.loads(json.dumps(demo_tree))
    tree["CONTENTS"]["ui"]["CONTENTS"]["gain"]["ACCESS"] = 1
    c = OscQueryClient(host="127.0.0.1", port=9)            # never started: no socket
    s = c.session
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    actions = s.on_fetch("tree", True, json.dumps(tree), now=0.2)
    c._do([a for a in actions if isinstance(a, (Rebuild, SetValues))])     # no socket is opened
    assert c.get("/ui/gain") == (-12.0,)
    c._set_local("/ui/gain", (3.0,))
    assert c.get("/ui/gain") == (-12.0,)
    c._set_local("/ui/nothing", (3.0,))                     # no such parameter
    assert c.get("/ui/nothing") is None
    c._set_local("/manual/level", (3.0,))                   # taken: get() tells it at once, as before
    assert c.get("/manual/level") == (3.0,)
    c._set_local("/ui/voices", (2.6,))                      # an int, as the device will hold it
    assert c.get("/ui/voices") == (3,)
