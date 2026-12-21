# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A client's write handed to the host with its origin and time; with
defer, applied by the host later, the real value sent back to the writer if
it differs, never its own value echoed."""

import contextlib
import json
import time

import pytest

pytest.importorskip("websockets")

from websockets.sync.client import connect          # noqa: E402

from prism_oscquery.net import OscQueryServer       # noqa: E402
from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.01)
    return condition()


def values_of(ws, seconds=0.4):
    """(address, values) of every OSC message received for `seconds`."""
    out, end = [], time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return out
        try:
            frame = ws.recv(timeout=left)
        except TimeoutError:
            return out
        if isinstance(frame, bytes):
            out += [(m.address, tuple(round(v, 4) for v in m.args)) for m in decode_packet(frame)]


@pytest.fixture
def served():
    server = OscQueryServer("w", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/a", 0.5, 0.0, 1.0, clip="both")
    writes = []
    yield server, writes
    server.close()


@contextlib.contextmanager
def clients(server):
    """Two clients that listen to /a: the writer and another."""
    url = f"ws://127.0.0.1:{server.http_port}"
    with connect(url) as writer, connect(url) as other:
        for ws in (writer, other):
            ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/a"}))
        time.sleep(0.2)
        yield writer, other


def test_a_deferred_write_waits_for_the_host_then_reaches_the_others_only(served):
    server, writes = served
    server.on_write(writes.append, defer=True)
    server.start()
    with clients(server) as (writer, other):
        t = time.monotonic()
        writer.send(encode_message("/a", [0.7]))
        assert until(lambda: writes)
        w = writes[0]
        assert (w.address, w.values, w.number) == ("/a", (pytest.approx(0.7),), 1) and w.client is not None
        assert t - 0.1 <= w.arrived <= time.monotonic()
        assert values_of(other) == [] and server.get("/a") == (0.5,)     # not applied yet
        server.applied(w, (0.7,))
        assert values_of(other) == [("/a", (0.7,))]
        assert values_of(writer) == []                                    # never its own value back
        assert until(lambda: server.get("/a") == (0.7,))     # the host's value, as it gave it


def test_a_value_the_host_holds_otherwise_goes_back_to_the_writer(served):
    server, writes = served
    server.on_write(writes.append, defer=True)
    server.start()
    with clients(server) as (writer, other):
        writer.send(encode_message("/a", [0.9]))
        assert until(lambda: writes)
        server.applied(writes[0], (0.6,))                                  # bounded by the host
        assert values_of(writer) == [("/a", (0.6,))]
        assert values_of(other) == [("/a", (0.6,))]


def test_a_write_beyond_the_range_is_handed_bounded(served):
    server, writes = served
    server.on_write(writes.append, defer=True)
    server.start()
    with clients(server) as (writer, other):
        writer.send(encode_message("/a", [3.0]))
        assert until(lambda: writes)
        assert writes[0].values == (1.0,)


def test_a_value_older_than_a_write_on_its_way_is_dropped(served):
    server, writes = served
    server.on_write(writes.append, defer=True)
    server.start()
    with clients(server) as (writer, other):
        writer.send(encode_message("/a", [0.7]))
        assert until(lambda: len(writes) == 1)
        writer.send(encode_message("/a", [0.8]))
        assert until(lambda: len(writes) == 2)
        server.set("/a", 0.7, after=writes[0].number)       # the host read it after the first write only
        assert values_of(other) == []
        server.applied(writes[1], (0.8,))
        assert values_of(other) == [("/a", (0.8,))]
        server.set("/a", 0.2, after=writes[1].number)        # after the last write: a change of the host
        assert values_of(other) == [("/a", (0.2,))]


def test_without_defer_the_host_is_told_after_the_write_is_applied(served):
    server, writes = served
    server.on_write(writes.append)
    server.start()
    with clients(server) as (writer, other):
        writer.send(encode_message("/a", [0.3]))
        assert until(lambda: writes)
        assert writes[0].values == (pytest.approx(0.3),) and server.get("/a") == (pytest.approx(0.3),)
        assert values_of(other) == [("/a", (0.3,))]


@pytest.mark.parametrize("defer", [True, False])
def test_the_host_is_told_whether_a_write_was_bounded(served, defer):
    """as_written: the write as the client sent it, or bounded as CLIPMODE says,
    so that a host that applies it later can tell the writer the bound."""
    server, writes = served
    server.on_write(writes.append, defer=defer)
    server.start()
    with clients(server) as (writer, other):
        writer.send(encode_message("/a", [3.0]))
        assert until(lambda: len(writes) == 1)
        writer.send(encode_message("/a", [0.25]))
        assert until(lambda: len(writes) == 2)
    assert (writes[0].values, writes[0].as_written) == ((1.0,), False)
    assert (writes[1].values, writes[1].as_written) == ((0.25,), True)


def test_the_core_hands_whether_a_write_was_bounded():
    from prism_oscquery.publish import ParDesc
    from prism_oscquery.server import Server, Written
    s = Server(defer_writes=True)
    s.update([ParDesc("A", "A", "Float", min=(0.0,), max=(1.0,), clamp_min=(True,), clamp_max=(True,),
                      address="/a")],
             {"/a": (0.5,)})
    s.ws_open("c")
    s.ws_binary("c", encode_message("/a", [-2.0]))
    (w,) = [a for a in s.flush_in() if isinstance(a, Written)]
    assert (w.values, w.as_written) == ((0.0,), False)
    s.ws_binary("c", encode_message("/a", [0.5]))
    (w,) = [a for a in s.flush_in() if isinstance(a, Written)]
    assert w.as_written is True


@pytest.fixture
def owned():
    """A host that keeps its own tree: its leaves go to the core, not through
    add_*(), whose registry stays empty."""
    from prism_oscquery.publish import ParDesc, leaf_of
    server = OscQueryServer("w", http_port=0, osc_port=0, listen="localhost", announce=False)
    desc = ParDesc("", "/a", "Float", min=(0.0,), max=(1.0,), clamp_min=(True,), clamp_max=(True,), address="/a")
    server.core.change({"/a": leaf_of(desc)}, values={"/a": (0.5,)})
    writes = []
    yield server, writes
    server.close()


def test_applied_and_set_after_work_without_the_registry(owned):
    server, writes = owned
    server.on_write(writes.append, defer=True)
    server.start()
    with clients(server) as (writer, other):
        writer.send(encode_message("/a", [0.7]))
        assert until(lambda: len(writes) == 1)
        server.applied(writes[0], 0.7)
        assert values_of(other) == [("/a", (0.7,))]
        writer.send(encode_message("/a", [0.8]))
        assert until(lambda: len(writes) == 2)
        server.set("/a", 0.6, after=writes[0].number)       # read before the second write: dropped
        assert values_of(other) == []
        server.applied(writes[1], 0.8)
        assert values_of(other) == [("/a", (0.8,))]
        server.set("/a", 2.0, after=writes[1].number)       # a change of the host, bounded as the leaf says
        assert values_of(other) == [("/a", (1.0,))]


def test_set_without_the_registry_still_refuses_an_unknown_address(owned):
    server, _ = owned
    with pytest.raises(KeyError):
        server.set("/nowhere", 1.0)
