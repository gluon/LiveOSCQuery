# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The client calls a function of the device (0.7.1): every call() leaves, in
order, neither merged in a tick nor taken for a repeat. set() writes a
parameter, whatever the leaf: the last value of a tick, and not its own last
write again. A function and a write-only parameter read the same in the tree."""

import logging
import time

import pytest

from prism_oscquery.osc import IMPULSE, decode_packet
from prism_oscquery.session import Log, SendBinary, SendUdp, Session
from prism_oscquery.tree import parse_host_info, parse_tree

pytest.importorskip("websockets")
from prism_oscquery.net import OscQueryClient, OscQueryServer  # noqa: E402

CASES = {"f": [(1.0,), (1.0,), (2.0,), (3.0,)], "i": [(1,), (1,), (2,), (3,)], "s": [("a",), ("a",), ("b",), ("c",)],
         "T": [(True,), (True,), (False,), (True,)], "ff": [(1.0, 1.0), (1.0, 1.0), (2.0, 2.0), (3.0, 3.0)],
         "if": [(1, 1.0), (1, 1.0), (2, 2.0), (3, 3.0)], "": [(), (), (), ()],
         "fis": [(1.0, 60, "a"), (1.0, 60, "a"), (2.0, 61, "b"), (3.0, 62, "c")],
         "iiiii": [(1,) * 5, (1,) * 5, (2,) * 5, (3,) * 5]}


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


class Pair:
    """A server of this package with functions, and a client that follows it."""

    def __init__(self, listen="all"):
        self.calls, self.writes = [], []
        self.server = OscQueryServer("bol", http_port=0, osc_port=0, listen="localhost", announce=False)
        self.server.add_call("/bol/strike", "fi", "strike the bowl")
        for typetags in CASES:
            self.server.add_call("/fn/" + (typetags or "none"), typetags)
        self.server.add_float("/a", 0.5)
        self.server.add_float("/w", 0.5, writeonly=True)
        self.server.on_call(lambda c: self.calls.append((c.address, c.args)))
        self.server.on_write(lambda w: self.writes.append((w.address, w.values)))
        self.server.start()
        self.client = OscQueryClient(host="127.0.0.1", port=self.server.http_port, listen=listen)
        self.client.start()
        assert self.client.wait_connected(5)

    def in_one_tick(self, *requests):
        """The requests of a host that are made one after the other, for sure in the same tick."""
        self.client.after(lambda: [r() for r in requests])

    def settled(self, count):
        """The calls received, once `count` came and nothing follows."""
        until(lambda: len(self.calls) >= count)
        time.sleep(0.1)
        return [args for _, args in self.calls]

    def close(self):
        self.client.close()
        self.server.close()


@pytest.fixture
def pair():
    p = Pair()
    yield p
    p.close()


# -- the two cases of the issue --------------------------------------------------------

def test_two_strikes_alike_are_two_calls(pair):
    pair.client.call("/bol/strike", 0.5, 3)
    time.sleep(0.2)
    pair.client.call("/bol/strike", 0.5, 3)
    assert pair.settled(2) == [(0.5, 3), (0.5, 3)]


def test_two_strikes_in_a_row_are_two_calls_in_order(pair):
    pair.in_one_tick(lambda: pair.client.call("/bol/strike", 0.5, 3), lambda: pair.client.call("/bol/strike", 0.75, 4))
    assert pair.settled(2) == [(0.5, 3), (0.75, 4)]


# -- every type a server of this package publishes --------------------------------------

@pytest.mark.parametrize("listen", ["all", "none"])
def test_four_calls_of_any_type_all_arrive_in_order(listen):
    pair = Pair(listen)
    try:
        for typetags, (a, b, c, d) in CASES.items():
            address, send = "/fn/" + (typetags or "none"), pair.client.call
            pair.calls.clear()
            send(address, *a)
            time.sleep(0.05)
            send(address, *b)
            time.sleep(0.05)
            pair.in_one_tick(lambda: send(address, *c), lambda: send(address, *d))
            assert pair.settled(4) == [a, b, c, d], typetags
    finally:
        pair.close()


def test_a_function_of_mixed_types_is_no_parameter_and_is_called(pair, caplog):
    assert "/fn/fis" not in pair.client.parameters
    with caplog.at_level(logging.INFO, "prism_oscquery"):
        pair.client.call("/fn/fis", 1, 60, "a")
        assert pair.settled(1) == [(1.0, 60, "a")]
    assert "/fn/fis" not in caplog.text


def test_calls_of_several_functions_and_a_parameter_keep_their_order(pair):
    c = pair.client
    pair.in_one_tick(lambda: c.call("/fn/i", 1), lambda: c.set("/a", 0.1), lambda: c.call("/fn/s", "x"),
                     lambda: c.set("/a", 0.25), lambda: c.call("/fn/i", 1), lambda: c.call("/fn/none"))
    pair.settled(4)
    assert pair.calls == [("/fn/i", (1,)), ("/fn/s", ("x",)), ("/fn/i", (1,)), ("/fn/none", ())]
    assert pair.writes == [("/a", (0.25,))]


# -- a parameter stays a parameter ---------------------------------------------------

def test_set_of_a_leaf_that_has_a_value_is_as_before(pair):
    c = pair.client
    c.set("/a", 0.25)
    assert until(lambda: len(pair.writes) == 1)
    time.sleep(0.05)
    c.set("/a", 0.25)                                       # its own last write again: not sent
    time.sleep(0.05)
    pair.in_one_tick(lambda: c.set("/a", 0.5), lambda: c.set("/a", 0.75))       # the last of the tick
    assert until(lambda: len(pair.writes) == 2)
    time.sleep(0.1)
    assert pair.writes == [("/a", (0.25,)), ("/a", (0.75,))] and c.get("/a") == (0.75,)
    assert pair.calls == []


def test_set_of_a_write_only_leaf_sends_the_last_value_of_a_tick(pair):
    c = pair.client
    pair.in_one_tick(lambda: c.set("/w", 0.5), lambda: c.set("/w", 0.25), lambda: c.set("/w", 0.75))
    assert until(lambda: pair.writes)
    time.sleep(0.05)
    c.set("/w", 0.75)                                       # its own last write again: not sent
    time.sleep(0.1)
    assert pair.writes == [("/w", (0.75,))]


def test_set_of_a_function_is_as_before_and_says_once_to_use_call(pair, caplog):
    c = pair.client
    with caplog.at_level(logging.INFO, "prism_oscquery"):
        pair.in_one_tick(lambda: c.set("/bol/strike", 0.5, 3), lambda: c.set("/bol/strike", 0.75, 4))
        assert pair.settled(1) == [(0.75, 4)]
        c.set("/bol/strike", 0.75, 4)
        c.set("/fn/none", 1)                                # an impulse, whatever is given
        assert pair.settled(2) == [(0.75, 4), ()]
        c.set("/fn/fis", 1.0, 60, "a")                      # no parameter has that type
        c.set("/a", 0.25)
        assert until(lambda: pair.writes)
    assert pair.settled(2) == [(0.75, 4), ()]
    said = [r.getMessage() for r in caplog.records if "call()" in r.getMessage()]
    assert [m.split(":")[0] for m in said] == ["/bol/strike", "/fn/none", "/fn/fis"]


def test_call_of_a_leaf_that_is_no_function_is_refused_and_said(pair, caplog):
    with caplog.at_level(logging.INFO, "prism_oscquery"):
        pair.client.call("/a", 0.25)
        pair.client.call("/nowhere", 1)
        assert until(lambda: "/nowhere" in caplog.text)
    assert "refused /a: not a function" in caplog.text
    time.sleep(0.1)
    assert pair.writes == [] and pair.calls == []


# -- the core, without a socket --------------------------------------------------------

def leaf(address, typetags, access=2, **more):
    return {"FULL_PATH": address, "TYPE": typetags, "ACCESS": access, **more}


def session(*leaves, streaming=True):
    s = Session()
    s.info = parse_host_info({"OSC_PORT": 9, "OSC_TRANSPORT": "UDP", "EXTENSIONS": {"OSC_STREAMING": streaming}})
    s.host, s.state, s.ws_open = "127.0.0.1", "connected", True
    s._apply_tree(parse_tree({"FULL_PATH": "/", "CONTENTS": {x["FULL_PATH"][1:]: x for x in leaves}}))
    s.flush_out(0.0)
    return s


def sent(s, now=1.0):
    return [m for a in s.flush_out(now) if isinstance(a, (SendBinary, SendUdp)) for m in decode_packet(a.data)]


@pytest.mark.parametrize("node, function", [
    (leaf("/x", "f"), True), (leaf("/x", "T"), True), (leaf("/x", "I"), True), (leaf("/x", "fis"), True),
    (leaf("/x", "f", VALUE=[0.5]), False),                  # written only, but it has a value
    (leaf("/x", "f", 3, VALUE=[0.5]), False), (leaf("/x", "f", 1, VALUE=[0.5]), False),
    (leaf("/x", "I", 3), False),                            # an impulse: pulse()
    ({"FULL_PATH": "/x", "TYPE": "f"}, False)])
def test_a_function_is_access_2_without_a_value(node, function):
    assert session(node).is_function("/x") is function


def test_the_arguments_take_the_type_published_and_the_others_their_own():
    s = session(leaf("/x", "fis"), leaf("/stop", "I"))
    for args in ((1, 2, "a"), (1, 2.0, "a", True, 7), ()):
        actions = s.call("/x", args)
        assert bool(actions) is (args == ())                # fewer than published: refused
    assert "refused /x: 0 arguments for the type 'fis'" in actions[0].message
    assert s.call("/stop", ()) == [] and s.call("/stop", (1.5,)) == []
    assert [(m.address, m.typetags, m.args) for m in sent(s)] == [
        ("/x", "fis", (1.0, 2, "a")), ("/x", "fisTi", (1.0, 2, "a", True, 7)),
        ("/stop", "I", (IMPULSE,)), ("/stop", "f", (1.5,))]


@pytest.mark.parametrize("typetags, args", [("f", (float("nan"),)), ("fis", (float("inf"), 1, "a")), ("i", (2 ** 31,)),
                                           ("f", (1e300,)), ("f", (None,)), ("f", ("a",)), ("I", (float("nan"),)),
                                           ("I", (2 ** 40,)), ("I", (object(),)), ("fb", (1.0, 2))])
def test_what_osc_does_not_carry_is_refused_and_said(typetags, args):
    s = session(leaf("/x", typetags))
    actions = s.call("/x", args)
    assert [type(a) for a in actions] == [Log] and actions[0].message.startswith("refused /x: ")
    assert sent(s) == []


def test_calls_over_udp_all_leave_in_order():
    s = session(leaf("/x", "i"), streaming=False)
    for i in (1, 1, 2, 3):
        s.call("/x", (i,))
    assert [m.args for m in sent(s)] == [(1,), (1,), (2,), (3,)]


def test_a_call_repeated_for_long_keeps_nothing_behind_it():
    """No device answers a call: what the session expects of it does not pile up."""
    s = session(leaf("/x", "i"))
    for tick in range(1000):
        s.call("/x", (1,))
        s.flush_out(tick * 0.1)
    assert sum(map(len, s._echoes.values())) <= 12
