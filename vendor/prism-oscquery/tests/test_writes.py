# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A client's write handed to the host with its origin and time; with
defer, applied by the host later, the real value sent back to the writer if
it differs, never its own value echoed."""

import contextlib
import json
import threading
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


# -- the writer of a bounded write is told the bound (0.7.0) -----------------------

def test_the_writer_of_a_bounded_write_is_told_once_the_host_applied_it(served):
    """It wrote 3, the host holds 1 as CLIPMODE says: without an answer it keeps
    showing 3 (proposal, l. 149). Without defer the core tells it."""
    server, writes = served
    server.on_write(writes.append, defer=True)
    server.start()
    with clients(server) as (writer, other):
        writer.send(encode_message("/a", [3.0]))
        assert until(lambda: writes)
        server.applied(writes[0], *writes[0].values)
        assert values_of(writer) == [("/a", (1.0,))]
        assert values_of(other) in ([("/a", (1.0,))], [])       # received while the writer was read
        writer.send(encode_message("/a", [0.25]))               # in the range: nothing to tell
        assert until(lambda: len(writes) == 2)
        server.applied(writes[1], 0.25)
        assert values_of(writer) == []


@pytest.mark.parametrize("listens", [True, False])
@pytest.mark.parametrize("held", [1.0, 0.5, 0.9])
def test_the_core_tells_the_writer_of_a_bounded_write_once(listens, held):
    """The bound, the value held before, or another: one answer, whether the
    writer listens or not."""
    from prism_oscquery.publish import ParDesc, leaf_of
    from prism_oscquery.server import SendBinary, Server, Written
    s = Server(defer_writes=True)
    s.change({"/a": leaf_of(ParDesc("", "/a", "Float", min=(0.0,), max=(1.0,), clamp_min=(True,), clamp_max=(True,),
                                    address="/a"))}, values={"/a": (0.5,)})
    s.ws_open("c")
    if listens:
        s.ws_text("c", json.dumps({"COMMAND": "LISTEN", "DATA": "/a"}))
    s.flush_out()
    s.ws_binary("c", encode_message("/a", [3.0]))
    (w,) = [a for a in s.flush_in() if isinstance(a, Written)]
    s.applied(w.address, (held,), w.origin, w.values, w.as_written)
    sent = [m.args for a in s.flush_out() if isinstance(a, SendBinary) for m in decode_packet(a.data)]
    assert sent == [(pytest.approx(held),)]
    assert s.flush_out() == []


# -- a value the host really holds, outside the range it declared (0.7.0) ----------

def wait_tick(server):
    done = threading.Event()
    server.after(done.set)
    assert done.wait(3.0)
    time.sleep(2 / server.rate)


def test_a_value_set_without_bound_is_published_as_the_host_holds_it(served):
    """A host whose parameter leaves its declared range (-1 on a 0 to 1): the
    clients are told what it holds, a write of theirs is still bounded."""
    server, writes = served
    server.on_write(writes.append, defer=True)
    server.start()
    with clients(server) as (writer, other):
        server.set("/a", -1, bound=False)
        assert values_of(other) == [("/a", (-1.0,))] and server.get("/a") == (-1.0,)
        assert server.core.values["/a"] == (-1.0,)
        server.set("/a", -2)
        assert values_of(other) == [("/a", (0.0,))]             # bounded unless told not to
        writer.send(encode_message("/a", [3.0]))
        assert until(lambda: writes)
        assert writes[0].values == (1.0,)
        server.applied(writes[0], 1.5, bound=False)
        assert values_of(writer, 0.6)[-1:] == [("/a", (1.5,))]
        assert until(lambda: server.get("/a") == (1.5,))


def test_a_value_without_bound_is_still_typed_and_checked():
    server = OscQueryServer("w", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/f", 0.5, 0.0, 1.0, clip="both")
    server.add_int("/i", 5, 0, 10, clip="both")
    server.add_menu("/m", ["a", "b"])
    server.add_float("/v", (0.0, 0.0), 0.0, 1.0, clip="both")
    with server:
        server.set("/i", 41.6, bound=False)
        server.set("/v", (-1, 2), bound=False)
        assert until(lambda: server.get("/i") == (42,)) and isinstance(server.get("/i")[0], int)
        assert until(lambda: server.get("/v") == (-1.0, 2.0))
        for address, value in (("/f", float("nan")), ("/f", float("inf")), ("/i", float("-inf")), ("/m", "c"),
                               ("/f", (1.0, 2.0)), ("/f", 1e300)):
            with pytest.raises(ValueError):
                server.set(address, value, bound=False)
        server.set("/i", 2 ** 40, bound=False)                  # nothing can send it: ignored
        server.set("/f", 7.0, bound=False)                      # and the tick goes on
        assert until(lambda: server.core.values["/f"] == (7.0,))
        assert server.core.values["/i"] == (42,) and server.core.stats["host_ignored"] == 1


def test_a_value_read_before_a_write_is_dropped_once_the_write_is_applied_too(served):
    """The reading of the host arrives after its own applied(): it is as old
    as before, and would put the value from before the write back."""
    server, writes = served
    server.on_write(writes.append, defer=True)
    server.start()
    with clients(server) as (writer, other):
        writer.send(encode_message("/a", [0.7]))
        assert until(lambda: len(writes) == 1)
        writer.send(encode_message("/a", [0.8]))
        assert until(lambda: len(writes) == 2)
        server.applied(writes[1], 0.8)
        server.set("/a", 0.5, after=0)
        server.applied(writes[0], 0.7)                          # late, and older
        assert values_of(other) == [("/a", (0.8,))]
        server.set("/a", 0.6, after=writes[1].number)
        assert values_of(other) == [("/a", (0.6,))]
        server.rename("/a", "/b")
        wait_tick(server)
        server.set("/b", 0.1, after=0)                          # the leaf moved, its last write too
        wait_tick(server)
        assert server.get("/b") == (0.6,)
        server.remove("/b")
        assert server._handed == {}


@pytest.mark.parametrize("value", [1e300, -1e300, 3.5e38])
def test_a_float_no_float32_holds_is_refused_and_the_tick_goes_on(served, value):
    """On a leaf nothing bounds, set(1e300) went to the encoder at the tick,
    which raised: the other values set in that tick reached no client."""
    server, writes = served
    server.on_write(writes.append, defer=True)
    server.add_float("/wide", 0.5)
    server.add_float("/pair", (0.0, 0.0))
    server.add_float("/b", 0.5)
    server.start()
    with clients(server) as (writer, other):
        other.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/b"}))
        for address, bad in (("/wide", value), ("/pair", (1.0, value))):
            with pytest.raises(ValueError):
                server.set(address, bad)
        writer.send(encode_message("/wide", [0.7]))
        assert until(lambda: writes)
        with pytest.raises(ValueError):
            server.applied(writes[0], value)
        with pytest.raises(ValueError):
            server.add_float("/late", value)
        server.set("/a", value)                                 # bounded to its range: sent
        server.set("/b", 0.25)
        assert dict(values_of(other, 0.6)) == {"/a": (1.0 if value > 0 else 0.0,), "/b": (0.25,)}
        assert server.get("/wide") == (0.5,)
