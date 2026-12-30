# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""OscQueryServer on real sockets of this machine: HTTP and WebSocket on one
port, OSC over UDP, the tick, and what it leaves behind when it closes."""

import http.client
import json
import logging
import socket
import threading
import time

import pytest

pytest.importorskip("websockets")

from websockets.sync.client import connect          # noqa: E402

from prism_oscquery import server as core           # noqa: E402
from prism_oscquery.net import OscQueryServer       # noqa: E402
from prism_oscquery.net import host as net_host     # noqa: E402
from prism_oscquery.net import server as net_server  # noqa: E402
from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402

GONE = 1.0          # seconds after which nothing more will come


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.005)
    return condition()


def get(server, target):
    c = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=3)
    c.request("GET", target)
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, json.loads(body) if body else None


def peer(server):
    return connect(f"ws://127.0.0.1:{server.http_port}", compression=None)


def listen(ws, path):
    ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": path}))


def receive_osc(ws, timeout=GONE):
    """The OSC messages of the next binary frame, or None."""
    end = time.monotonic() + timeout
    while True:
        try:
            frame = ws.recv(timeout=max(0.0, end - time.monotonic()))
        except TimeoutError:
            return None
        if isinstance(frame, bytes):
            return decode_packet(frame)


def values_of(messages):
    return {m.address: m.args for m in messages}


@pytest.fixture
def server():
    s = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    s.add_float("/a/level", 0.5, min=0.0, max=2.0, clip="both", description="Level")
    s.add_int("/a/count", 3, min=0, max=10)
    s.add_bool("/a/on", True)
    s.add_string("/a/text", "hello")
    s.add_menu("/a/mode", ("one", "two"), "two")
    s.add_pulse("/a/go")
    s.add_float("/a/vec", (1.0, 2.0, 3.0), min=0.0, max=10.0)
    s.add_rgb("/a/color", (0.1, 0.2, 0.3))
    s.add_float("/a/meter", 0.25, readonly=True)
    s.start()
    yield s
    s.close()


# -- HTTP --------------------------------------------------------------------

def test_host_info_answers_on_the_http_port(server):
    status, info = get(server, "/?HOST_INFO")
    assert status == 200 and info["NAME"] == "dev" and info["OSC_PORT"] == server.osc_port
    assert info["EXTENSIONS"]["PRISM_CONNECTIONS"] is True


def test_the_tree_and_a_value_are_served(server):
    _, tree = get(server, "/")
    assert tree["CONTENTS"]["a"]["CONTENTS"]["level"]["RANGE"] == [{"MIN": 0.0, "MAX": 2.0}]
    assert get(server, "/a/level?VALUE") == (200, {"VALUE": [0.5]})


def test_booleans_are_served_as_booleans(server):
    assert get(server, "/a/on?VALUE") == (200, {"VALUE": [True]})


def test_an_unknown_path_is_not_found(server):
    assert get(server, "/nothing")[0] == 404


# -- values ------------------------------------------------------------------

def test_a_local_value_reaches_who_listens_and_only_them(server):
    with peer(server) as listening, peer(server) as other:
        listen(listening, "/a/level")
        until(lambda: server.connections()["CLIENTS"] and all("/a/level" in c["LISTEN"] or c["LISTEN"] == []
                                                              for c in server.connections()["CLIENTS"]))
        time.sleep(0.05)
        server.set("/a/level", 1.5)
        assert values_of(receive_osc(listening)) == {"/a/level": (1.5,)}
        assert receive_osc(other, 0.2) is None
    assert server.get("/a/level") == (1.5,)


def test_a_write_over_the_websocket_is_applied_relayed_and_not_echoed(server):
    seen = []
    server.on_change("/a/level", lambda address, values: seen.append((address, values)))
    with peer(server) as writer, peer(server) as other:
        listen(writer, "/a/level")
        listen(other, "/a/level")
        time.sleep(0.05)
        writer.send(encode_message("/a/level", [1.25], "f"))
        assert values_of(receive_osc(other)) == {"/a/level": (1.25,)}
        assert receive_osc(writer, 0.2) is None
    assert server.get("/a/level") == (1.25,)
    assert seen == [("/a/level", (1.25,))]


def test_a_write_beyond_the_range_is_bounded_and_its_writer_told(server):
    with peer(server) as writer:
        listen(writer, "/a/level")
        time.sleep(0.05)
        writer.send(encode_message("/a/level", [9.0], "f"))
        assert values_of(receive_osc(writer)) == {"/a/level": (2.0,)}
    assert server.get("/a/level") == (2.0,)


def test_a_write_to_a_read_only_leaf_is_refused(server):
    with peer(server) as writer:
        writer.send(encode_message("/a/meter", [0.9], "f"))
        assert values_of(receive_osc(writer)) == {"/a/meter": (0.25,)}
    assert server.get("/a/meter") == (0.25,)


def test_a_datagram_is_applied(server):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(encode_message("/a/count", [7], "i"), ("127.0.0.1", server.osc_port))
    s.close()
    assert until(lambda: server.get("/a/count") == (7,))


def test_a_datagram_from_the_port_a_client_declared_is_not_echoed_to_it(server):
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind(("127.0.0.1", 0))
    port = udp.getsockname()[1]
    with peer(server) as writer, peer(server) as other:
        writer.send(json.dumps({"COMMAND": "START_OSC_STREAMING",
                                "DATA": {"LOCAL_SERVER_PORT": port, "LOCAL_SENDER_PORT": port}}))
        listen(writer, "/a/level")
        listen(other, "/a/level")
        time.sleep(0.05)
        udp.sendto(encode_message("/a/level", [1.75], "f"), ("127.0.0.1", server.osc_port))
        assert values_of(receive_osc(other)) == {"/a/level": (1.75,)}
        assert receive_osc(writer, 0.2) is None
    udp.close()


def test_pulses_go_both_ways_and_a_client_pulse_is_not_sent_twice(server):
    fired = []
    server.on_change("/a/go", lambda address, values: fired.append(values))
    with peer(server) as writer, peer(server) as other:
        listen(writer, "/a/go")
        listen(other, "/a/go")
        time.sleep(0.05)
        writer.send(encode_message("/a/go", [], ""))
        assert [m.address for m in receive_osc(other)] == ["/a/go"]
        assert receive_osc(other, 0.2) is None
        assert fired == [()]
        server.pulse("/a/go")
        assert [m.address for m in receive_osc(other)] == ["/a/go"]


def test_a_value_set_right_after_a_client_pulse_still_leaves():
    """A pulse reported back by the host is absorbed: a local pulse just after is a new one."""
    s = OscQueryServer("dev", announce=False)
    s.add_pulse("/go")
    s._open_core()
    s.core.ws_open("c", 0.0)
    s.core.ws_text("c", json.dumps({"COMMAND": "LISTEN", "DATA": "/go"}), 0.0)
    s._peers["c"] = sent = _Sink()
    s.core.ws_binary("c", encode_message("/go", [], ""), 0.1)
    s._step(0.1)
    sent.items.clear()
    s.pulse("/go")
    s._step(0.2)
    assert len(sent.items) == 1


class _Sink:
    def __init__(self):
        self.items = []

    def put(self, item):
        self.items.append(item)

    def close(self):
        self.items.append("closed")


def stepped(*addresses):
    s = OscQueryServer("dev", announce=False)
    for a in addresses:
        s.add_float(a, 0.0, max=10.0)
    s._open_core()
    s._step(0.0)
    return s


def wired(s, name, *addresses):
    s.core.ws_open(name, 0.0)
    for a in addresses:
        s.core.ws_text(name, json.dumps({"COMMAND": "LISTEN", "DATA": a}), 0.0)
    s._peers[name] = sink = _Sink()
    return sink


def test_the_values_of_a_tick_leave_as_one_bundle():
    s = stepped("/a", "/b")
    sink = wired(s, "c", "/a", "/b")
    s.set("/a", 1.0)
    s.set("/b", 2.0)
    s._step(0.1)
    (frame,) = [i for i in sink.items if isinstance(i, bytes)]
    assert frame.startswith(b"#bundle") and values_of(decode_packet(frame)) == {"/a": (1.0,), "/b": (2.0,)}


def test_a_local_change_is_not_lost_to_a_value_received_in_the_same_tick():
    s = stepped("/a")
    writer = wired(s, "w", "/a")
    s.core.ws_binary("w", encode_message("/a", [3.0], "f"), 0.1)
    s.set("/a", 7.0)
    s._step(0.1)
    assert s.get("/a") == (7.0,)
    (frame,) = [i for i in writer.items if isinstance(i, bytes)]
    assert values_of(decode_packet(frame)) == {"/a": (7.0,)}


def test_set_keeps_the_type_and_the_bounds_of_the_leaf(server):
    server.set("/a/level", 5)
    server.set("/a/count", 4.6)
    assert until(lambda: server.get("/a/level") == (2.0,) and server.get("/a/count") == (5,))
    assert isinstance(server.get("/a/level")[0], float) and isinstance(server.get("/a/count")[0], int)


def test_vectors_and_colors_are_values_of_several_components(server):
    server.set("/a/vec", 4.0, 5.0, 6.0)
    server.set("/a/color", (0.4, 0.5, 0.6))
    assert until(lambda: server.get("/a/vec") == (4.0, 5.0, 6.0))
    assert until(lambda: server.get("/a/color") == (0.4, 0.5, 0.6))
    _, node = get(server, "/a/color")
    assert node["EXTENDED_TYPE"] == ["color.rgb.r", "color.rgb.g", "color.rgb.b"]


@pytest.mark.parametrize("address, values, error", [
    ("/nothing", (1.0,), KeyError),
    ("/a/vec", (1.0,), ValueError),
    ("/a/mode", ("three",), ValueError),
])
def test_a_wrong_set_raises_in_the_caller(server, address, values, error):
    with pytest.raises(error):
        server.set(address, *values)


# -- the tree ----------------------------------------------------------------

def test_a_parameter_added_while_serving_is_announced(server):
    with peer(server) as ws:
        time.sleep(0.05)
        server.add_float("/b/new", 0.1)
        kinds = [json.loads(ws.recv(timeout=GONE)) for _ in range(3)]
    assert [(k["COMMAND"], k["DATA"]) for k in kinds[:2]] == [("PATH_ADDED", "/b"), ("PATH_ADDED", "/b/new")]
    assert kinds[2]["COMMAND"] == "ATTRIBUTES_CHANGED"
    assert until(lambda: get(server, "/b/new?VALUE")[1] == {"VALUE": [pytest.approx(0.1)]})


def test_a_parameter_removed_while_serving_is_announced(server):
    with peer(server) as ws:
        time.sleep(0.05)
        server.remove("/a/meter")
        assert json.loads(ws.recv(timeout=GONE)) == {"COMMAND": "PATH_REMOVED", "DATA": "/a/meter"}
    assert get(server, "/a/meter")[0] == 404


@pytest.mark.parametrize("address", ["nope", "/", "/a//b", "/a b", "/a#b", "/a/*", "/a/"])
def test_a_bad_address_is_refused(address):
    with pytest.raises(ValueError):
        OscQueryServer("dev", announce=False).add_float(address)


def test_an_address_is_taken_once():
    s = OscQueryServer("dev", announce=False)
    s.add_float("/a")
    with pytest.raises(ValueError):
        s.add_int("/a")


@pytest.mark.parametrize("first, second", [("/a", "/a/b"), ("/a/b", "/a")])
def test_a_leaf_cannot_be_the_container_of_another(first, second):
    s = OscQueryServer("dev", announce=False)
    s.add_float(first)
    with pytest.raises(ValueError):
        s.add_float(second)


# -- who follows it ----------------------------------------------------------

def test_prism_connections_shows_the_name_a_client_gave(server):
    with peer(server) as ws:
        ws.send(json.dumps({"COMMAND": "PRISM_NAME", "DATA": "mapper"}))
        assert until(lambda: [c["NAME"] for c in server.connections()["CLIENTS"]] == ["mapper"])
        _, doc = get(server, "/?PRISM_CONNECTIONS")
        assert doc["CLIENTS"][0]["NAME"] == "mapper" and doc["CLIENTS"][0]["IP"] == "127.0.0.1"


def test_peers_is_served_over_http_and_by_the_api(server):
    with peer(server) as ws:
        ws.send(json.dumps({"COMMAND": "PRISM_NAME", "DATA": "mapper"}))
        assert until(lambda: [c.get("NAME") for c in server.peers()["CLIENTS"]] == ["mapper"])
        _, doc = get(server, "/?PEERS")
        assert doc["CLIENTS"][0]["NAME"] == "mapper" and doc["CLIENTS"][0]["IP"] == "127.0.0.1"
        assert doc["CLIENTS"][0]["PORT"] > 0


def test_the_api_gives_the_senders_most_recent_first(server):
    first, second = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
    try:
        first.sendto(encode_message("/a/count", [1], "i"), ("127.0.0.1", server.osc_port))
        assert until(lambda: len(server.peers()["SENDERS"]) == 1)
        second.sendto(encode_message("/a/count", [2], "i"), ("127.0.0.1", server.osc_port))
        assert until(lambda: len(server.peers()["SENDERS"]) == 2)
        assert [s["PORT"] for s in server.peers()["SENDERS"]] == [second.getsockname()[1], first.getsockname()[1]]
        assert all("LAST_MS" in s for s in server.peers()["SENDERS"])
    finally:
        first.close()
        second.close()


@pytest.fixture
def quick_pings(monkeypatch):
    """Before the server, whose first tick schedules the next ping."""
    # longer than any tick: past PING_PERIOD between two ticks, 47 ms on Windows,
    # the server takes the silence for its own
    monkeypatch.setattr(core, "PING_PERIOD", 0.1)
    monkeypatch.setattr(core, "PING_TIMEOUT", 0.3)


def test_a_client_gets_pings_and_stays_while_it_answers(quick_pings, server):
    with peer(server):
        time.sleep(0.7)
        assert len(server.connections()["CLIENTS"]) == 1


def test_a_client_that_answers_nothing_is_dropped(quick_pings, server):
    raw = socket.create_connection(("127.0.0.1", server.http_port))
    raw.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n")
    assert until(lambda: len(server.connections()["CLIENTS"]) == 1)
    assert until(lambda: server.connections()["CLIENTS"] == [])
    raw.settimeout(3)
    try:
        while raw.recv(4096):       # pings, then the close: the server ends it
            pass
    except ConnectionResetError:
        pass
    raw.close()


def test_a_client_that_goes_is_forgotten(server):
    with peer(server):
        assert until(lambda: len(server.connections()["CLIENTS"]) == 1)
    assert until(lambda: server.connections()["CLIENTS"] == [])


def test_a_client_too_slow_to_read_is_closed(monkeypatch):
    monkeypatch.setattr(net_host, "MAX_QUEUED", 2)
    closed = []

    class Socket:
        async def close(self):
            closed.append(True)

    p = net_host.Outgoing(Socket(), lambda: None)
    p.put(b"1")
    p.put(b"2")
    assert not p.overflowed
    p.put(b"3")
    assert p.overflowed and list(p.items) == [b"1", b"2"]


# -- the thread --------------------------------------------------------------

def test_a_callback_that_fails_does_not_stop_the_server(server, caplog):
    def wrong(address, values):
        raise RuntimeError("boom")

    server.on_change("/a/level", wrong)
    with peer(server) as ws, caplog.at_level(logging.ERROR, logger="prism_oscquery"):
        ws.send(encode_message("/a/level", [1.0], "f"))
        assert until(lambda: "boom" in caplog.text)
    assert until(lambda: server.get("/a/level") == (1.0,))
    assert get(server, "/a/level?VALUE")[0] == 200


def test_a_callback_that_fails_does_not_stop_the_next_one():
    s = stepped("/a")
    seen = []

    def wrong(address, values):
        raise RuntimeError("boom")

    s.on_change(wrong)
    s.on_change("/a", lambda address, values: seen.append(values))
    s.core.ws_open("c", 0.0)
    s.core.ws_binary("c", encode_message("/a", [1.0], "f"), 0.1)
    s._step(0.1)
    assert seen == [(1.0,)]


def test_on_change_for_one_address_hears_only_that_one():
    s = stepped("/a", "/b")
    seen = []
    s.on_change("/a", lambda address, values: seen.append(address))
    s.core.ws_open("c", 0.0)
    s.core.ws_binary("c", encode_message("/b", [1.0], "f"), 0.1)
    s._step(0.1)
    assert seen == []


def test_a_tick_that_fails_does_not_stop_the_server(server, caplog):
    original, failed = server._step, []

    def once(now):
        if not failed:
            failed.append(True)
            raise RuntimeError("tick broken")
        original(now)

    with caplog.at_level(logging.ERROR, logger="prism_oscquery"):
        server._step = once
        assert until(lambda: failed)
        server.set("/a/count", 8)
        assert until(lambda: server.get("/a/count") == (8,))
    assert "tick failed" in caplog.text


def test_on_change_for_every_address():
    s = stepped("/a", "/b")
    seen = []
    s.on_change(lambda address, values: seen.append(address))
    s.core.ws_open("c", 0.0)
    s.core.ws_binary("c", encode_message("/b", [1.0], "f"), 0.1)
    s._step(0.1)
    assert seen == ["/b"]


def test_a_taken_port_raises_from_start():
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    s = OscQueryServer("dev", http_port=holder.getsockname()[1], osc_port=0, listen="localhost", announce=False)
    with pytest.raises(OSError):
        s.start()
    holder.close()
    assert not [t for t in threading.enumerate() if t.name.startswith("oscquery")]


def test_close_frees_the_ports_and_leaves_no_thread():
    before = set(threading.enumerate())
    s = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    s.add_float("/a")
    s.start()
    http_port, osc_port = s.http_port, s.osc_port
    with peer(s) as ws:
        time.sleep(0.05)
        s.close()
        with pytest.raises(Exception):
            for _ in range(3):
                ws.recv(timeout=GONE)
    assert until(lambda: not set(threading.enumerate()) - before)
    again = OscQueryServer("dev", http_port=http_port, osc_port=osc_port, listen="localhost", announce=False)
    again.start()
    again.close()


def test_close_twice_and_context_manager():
    with OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False) as s:
        assert get(s, "/?HOST_INFO")[0] == 200
    s.close()


def test_the_values_are_not_touched_by_several_threads(server):
    assert server.owner is not threading.current_thread() and server.owner.name.startswith("oscquery")


# -- announcement ------------------------------------------------------------

class FakeAnnouncer:
    made = []

    def __init__(self, inbox):
        self.inbox, self.calls = inbox, []
        FakeAnnouncer.made.append(self)

    def announce(self, name, port, interface=""):
        self.calls.append(("announce", name, port, interface))
        self.inbox.put(("announced", name))

    def close(self):
        self.calls.append(("close",))

    def join(self, timeout=None):
        self.calls.append(("join",))


@pytest.fixture
def announcer(monkeypatch):
    FakeAnnouncer.made = []
    monkeypatch.setattr(net_server.announce_mod, "Announcer", FakeAnnouncer)
    monkeypatch.setattr(net_server, "zeroconf_installed", lambda: True)
    return FakeAnnouncer


def test_the_device_is_announced_where_it_listens_and_withdrawn_at_close(announcer):
    s = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost")
    s.start()
    port = s.http_port
    assert until(lambda: s.announced == "dev")
    s.close()
    assert announcer.made[0].calls == [("announce", "dev", port, "localhost"), ("close",), ("join",)]


def test_without_zeroconf_the_server_still_serves_and_says_so(monkeypatch, caplog):
    monkeypatch.setattr(net_server, "zeroconf_installed", lambda: False)
    with caplog.at_level(logging.WARNING, logger="prism_oscquery"):
        with OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost") as s:
            assert get(s, "/?HOST_INFO")[0] == 200
    assert "prism-oscquery[mdns]" in caplog.text


@pytest.mark.parametrize("name", ["", "a.b"])
def test_a_name_that_cannot_be_announced_is_refused(name):
    with pytest.raises(ValueError):
        OscQueryServer(name)


@pytest.mark.parametrize("target, status, body", [("/a/level#frag", 200, "FULL_PATH"), ("/a/level?VALUE#frag", 200, "VALUE")])
def test_the_fragment_of_a_url_is_disregarded(server, target, status, body):
    """http.client sends what it is given: a browser would not send the fragment."""
    connection = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=GONE)
    connection.request("GET", target)
    response = connection.getresponse()
    assert response.status == status and body in response.read().decode()
