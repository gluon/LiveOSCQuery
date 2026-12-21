# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""OscQueryClient on real sockets of this machine, following OscQueryServer."""

import base64
import contextlib
import hashlib
import http.server
import json
import logging
import re
import socket
import threading
import time

import pytest

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryClient, OscQueryServer  # noqa: E402
from prism_oscquery.net import client as net_client  # noqa: E402
from prism_oscquery.osc import encode_message       # noqa: E402


WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def until(condition, seconds=4.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.005)
    return condition()


def device(http_port=0, osc_port=0):
    s = OscQueryServer("dev", http_port=http_port, osc_port=osc_port, listen="localhost", announce=False)
    s.add_float("/a/level", 0.5, min=0.0, max=2.0, clip="both")
    s.add_int("/a/count", 3, min=0, max=10)
    s.add_bool("/a/on", True)
    s.add_string("/a/text", "hello")
    s.add_menu("/a/mode", ("one", "two"), "two")
    s.add_pulse("/a/go")
    s.add_float("/a/vec", (1.0, 2.0, 3.0), min=0.0, max=10.0)
    s.add_float("/deep/er/leaf", 0.25)
    return s.start()


@pytest.fixture
def server():
    s = device()
    yield s
    s.close()


@pytest.fixture
def client(server):
    c = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py").start()
    assert c.wait_connected(4)
    yield c
    c.close()


def test_connecting_reads_the_tree_and_the_values(client):
    assert set(client.parameters) >= {"/a/level", "/a/vec", "/deep/er/leaf"}
    assert client.get("/a/level") == (0.5,) and client.get("/a/vec") == (1.0, 2.0, 3.0)
    assert client.get("/a/on") == (True,) and client.get("/a/mode") == ("two",)
    assert client.state == "connected"


def test_a_value_of_the_device_reaches_the_client(server, client):
    seen = []
    client.on_change("/a/level", lambda address, values: seen.append((address, values)))
    time.sleep(0.1)
    server.set("/a/level", 1.5)
    assert until(lambda: client.get("/a/level") == (1.5,))
    assert until(lambda: seen == [("/a/level", (1.5,))])


def test_a_write_of_the_client_reaches_the_device_and_does_not_come_back(server, client):
    seen = []
    client.on_change(lambda address, values: seen.append(address))
    time.sleep(0.1)
    client.set("/a/level", 1.25)
    assert client_value_soon(client, "/a/level", (1.25,))
    assert until(lambda: server.get("/a/level") == (1.25,))
    time.sleep(0.2)
    assert seen == []


def client_value_soon(c, address, value):
    return until(lambda: c.get(address) == value)


@pytest.mark.parametrize("address, value", [
    ("/a/count", (7,)), ("/a/on", (False,)), ("/a/text", ("bye",)), ("/a/mode", ("one",)), ("/a/vec", (4.0, 5.0, 6.0)),
    ("/deep/er/leaf", (0.75,)),
])
def test_every_type_goes_both_ways(server, client, address, value):
    time.sleep(0.05)
    client.set(address, *value)
    assert until(lambda: server.get(address) == value)
    back = tuple(reversed(value)) if len(value) > 1 else None
    if back:
        server.set(address, *back)
        assert until(lambda: client.get(address) == back)


def test_a_write_is_bounded_by_the_client_too(server, client):
    client.set("/a/level", 9.0)
    assert client_value_soon(client, "/a/level", (2.0,))
    assert until(lambda: server.get("/a/level") == (2.0,))


def test_pulses_go_both_ways(server, client):
    device_side, client_side = [], []
    server.on_change("/a/go", lambda address, values: device_side.append(values))
    client.on_change("/a/go", lambda address, values: client_side.append(values))
    time.sleep(0.05)
    client.pulse("/a/go")
    assert until(lambda: device_side == [()])
    for _ in range(20):
        server.pulse("/a/go")
    assert until(lambda: client_side == [()] * 20)
    time.sleep(0.1)
    assert client_side == [()] * 20 and client.get("/a/go") is None


def test_the_pulses_of_one_tick_of_the_device_all_reach_the_client_in_order():
    s = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    s.add_pulse("/p/a")
    s.add_pulse("/p/b")
    s.add_int("/fire", 0, min=0, max=100)
    order = ["/p/a" if i % 3 else "/p/b" for i in range(20)]

    def fire(address, values):                  # on the device's thread: the 20 leave in the same tick
        for a in order:
            s.pulse(a)
    s.on_change("/fire", fire)
    with s.start():
        c = OscQueryClient(host="127.0.0.1", port=s.http_port, name="py").start()
        try:
            assert c.wait_connected(4)
            every, only_a = [], []
            c.on_change(lambda address, values: every.append((address, values)))
            c.on_change("/p/a", lambda address, values: only_a.append(values))
            time.sleep(0.1)
            c.set("/fire", 1)
            assert until(lambda: len(every) >= 20)
            time.sleep(0.1)
            assert every == [(a, ()) for a in order]
            assert only_a == [()] * order.count("/p/a")
        finally:
            c.close()


def test_the_device_sees_the_name_of_the_client(server, client):
    assert until(lambda: [c["NAME"] for c in server.connections()["CLIENTS"]] == ["py"])
    assert [c["NAME"] for c in server.peers()["CLIENTS"]] == ["py"]


def test_a_parameter_added_on_the_device_appears(server, client):
    trees = []
    client.on_tree(lambda parameters: trees.append(set(parameters)))
    server.add_float("/a/new", 0.125)
    assert until(lambda: client.get("/a/new") == (0.125,))
    assert until(lambda: trees and "/a/new" in trees[-1])


def test_a_parameter_removed_on_the_device_goes(server, client):
    server.remove("/a/count")
    assert until(lambda: "/a/count" not in client.parameters)
    assert client.get("/a/count") is None


def test_it_reconnects_by_itself_when_the_device_comes_back():
    first = device()
    http_port, osc_port = first.http_port, first.osc_port
    c = OscQueryClient(host="127.0.0.1", port=http_port, name="py").start()
    try:
        assert c.wait_connected(4)
        first.close()
        assert until(lambda: c.state != "connected")
        second = device(http_port, osc_port)
        try:
            assert c.wait_connected(8)
            second.set("/a/level", 1.5)
            assert until(lambda: c.get("/a/level") == (1.5,))
            c.set("/a/count", 9)
            assert until(lambda: second.get("/a/count") == (9,))
        finally:
            second.close()
    finally:
        c.close()


def test_two_writers_at_once_end_on_the_same_value(server, client):
    for i in range(10):
        a, b = 0.1 + i / 10, 1.0 + i / 10
        client.set("/a/level", a)
        server.set("/a/level", b)
        assert until(lambda: client.get("/a/level") == server.get("/a/level"), 2.0), i


def test_a_stall_right_after_a_write_does_not_leave_the_two_apart(server, client):
    original = client._step

    def stalling(now):
        original(now)
        if stall.is_set():
            stall.clear()
            time.sleep(0.7)

    stall = threading.Event()
    client._step = stalling
    for i in range(3):
        a, b = 0.2 + i / 10, 1.2 + i / 10
        client.set("/a/level", a)
        stall.set()
        time.sleep(0.03)
        server.set("/a/level", b)
        time.sleep(1.4)
        assert client.get("/a/level") == server.get("/a/level"), i


def test_a_local_change_is_not_lost_to_a_value_received_in_the_same_tick():
    c = OscQueryClient(host="127.0.0.1", port=1)
    connected(c)
    c._ws = _Sink()
    c.session.on_ws_binary(encode_message("/a", [3.0], "f"), 1.0)
    c.set("/a", 7.0)
    c._step(1.0)
    assert [m for m in c._ws.items if isinstance(m, bytes)] == [encode_message("/a", [7.0], "f")]
    assert "/a" in c.session._settle        # the value received crossed that write: the device's is read


class _Sink:
    def __init__(self):
        self.items = []

    def put(self, item):
        self.items.append(item)

    def close(self):
        pass


TREE = {"FULL_PATH": "/", "CONTENTS": {"a": {"FULL_PATH": "/a", "TYPE": "f", "ACCESS": 3, "VALUE": [0.0],
                                             "RANGE": [{"MIN": 0.0, "MAX": 10.0}]}}}


def connected(c, extensions=("OSC_STREAMING", "PRISM_CONNECTIONS")):
    info = {"NAME": "x", "OSC_PORT": 9, "OSC_TRANSPORT": "UDP", "EXTENSIONS": {e: True for e in extensions}}
    c._do = _dropping_io(c._do)
    c.session.connect("127.0.0.1", 1, 0.0)
    c.session.on_fetch("host_info", True, json.dumps(info), 0.1)
    c._do(c.session.on_fetch("tree", True, json.dumps(TREE), 0.2))
    c.session.on_ws_open(0.3)


def _dropping_io(do):
    def wrapped(actions):
        do([a for a in actions if type(a).__name__ in ("Rebuild", "SetValues", "SendText", "SendBinary", "Status", "Log")])
    return wrapped


def test_a_client_writing_over_udp_declares_its_real_port_on_the_wire():
    s = device()
    c = OscQueryClient(host="127.0.0.1", port=s.http_port, name="py")
    c.session.write_udp = True
    c.start()
    try:
        assert c.wait_connected(4)
        assert until(lambda: s.connections()["CLIENTS"] and s.connections()["CLIENTS"][0]["SENDER_PORT"] == c.udp_port)
        echoes = c.session.stats["received"]
        time.sleep(0.05)
        c.set("/a/level", 1.25)
        assert until(lambda: s.get("/a/level") == (1.25,))
        time.sleep(0.2)
        assert c.session.stats["received"] == echoes
        assert s.connections()["SENDERS"] == []
        device_side = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        device_side.sendto(encode_message("/a/level", [0.75], "f"), ("127.0.0.1", c.udp_port))
        device_side.close()
        assert until(lambda: c.get("/a/level") == (0.75,))
    finally:
        c.close()
        s.close()


def test_replies_in_chunks_are_read():
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for part in (b'{"NAME"', b':"x"}'):
                self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
            self.wfile.write(b"0\r\n\r\n")

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert net_client.http_get("127.0.0.1", httpd.server_port, "/?HOST_INFO", 3) == (True, '{"NAME":"x"}')
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_an_error_status_is_a_failed_reading(server):
    assert net_client.http_get("127.0.0.1", server.http_port, "/nothing", 3) == (False, "HTTP 404")


def test_a_refused_connection_is_a_failed_reading():
    ok, why = net_client.http_get("127.0.0.1", 1, "/", 1)
    assert not ok and why


def test_an_absent_device_is_retried_without_raising():
    c = OscQueryClient(host="127.0.0.1", port=1, name="py").start()
    try:
        assert until(lambda: c.state == "waiting")
        assert not c.wait_connected(0.05)
    finally:
        c.close()


class FakeDiscovery:
    made = []

    def __init__(self, inbox, scope=""):
        self.inbox, self.scope, self.closed = inbox, scope, False
        FakeDiscovery.made.append(self)

    def close(self):
        self.closed = True


@pytest.fixture
def discovery(monkeypatch):
    FakeDiscovery.made = []
    monkeypatch.setattr(net_client.discovery_mod, "Discovery", FakeDiscovery)
    monkeypatch.setattr(net_client, "zeroconf_installed", lambda: True)
    return FakeDiscovery


def test_a_device_is_followed_by_its_name(server, discovery):
    c = OscQueryClient(device="dev", name="py", interface="localhost").start()
    try:
        assert discovery.made[0].scope == "localhost"
        discovery.made[0].inbox.put(("add", "other._oscjson._tcp.local.", "other", "127.0.0.1", 1))
        time.sleep(0.1)
        assert c.state == "idle"
        discovery.made[0].inbox.put(("add", "dev._oscjson._tcp.local.", "dev", "127.0.0.1", server.http_port))
        assert c.wait_connected(4)
        assert c.session.port == server.http_port
    finally:
        c.close()
    assert discovery.made[0].closed


def test_a_device_announced_again_replaces_the_retry(discovery):
    first = device()
    c = OscQueryClient(device="dev", name="py").start()
    try:
        inbox = discovery.made[0].inbox
        inbox.put(("add", "dev", "dev", "127.0.0.1", first.http_port))
        assert c.wait_connected(4)
        first.close()
        assert until(lambda: c.state == "waiting")
        second = device()                   # on another port
        try:
            inbox.put(("add", "dev", "dev", "127.0.0.1", second.http_port))
            assert c.wait_connected(3)
            assert c.session.port == second.http_port
        finally:
            second.close()
    finally:
        c.close()


def test_following_by_name_without_zeroconf_says_what_to_install(monkeypatch):
    monkeypatch.setattr(net_client, "zeroconf_installed", lambda: False)
    with pytest.raises(RuntimeError, match=r"prism-oscquery\[mdns\]"):
        OscQueryClient(device="dev").start()


@pytest.mark.parametrize("kwargs", [{}, {"host": "x"}, {"port": 1}, {"host": "x", "port": 1, "device": "y"}])
def test_a_client_needs_a_host_and_port_or_a_device(kwargs):
    with pytest.raises(ValueError):
        OscQueryClient(**kwargs)


def test_close_leaves_no_thread_and_no_callback(server):
    before = set(threading.enumerate())
    seen = []
    c = OscQueryClient(host="127.0.0.1", port=server.http_port).start()
    c.on_change(lambda address, values: seen.append(address))
    assert c.wait_connected(4)
    seen.clear()
    c.close()
    assert until(lambda: not [t for t in set(threading.enumerate()) - before if t.name.startswith(("oscquery", "asyncio"))])
    server.set("/a/level", 1.5)
    time.sleep(0.1)
    assert seen == []
    assert until(lambda: server.connections()["CLIENTS"] == [])


def test_status_is_reported(server):
    seen = []
    c = OscQueryClient(host="127.0.0.1", port=server.http_port)
    c.on_status(lambda state, message: seen.append(state))
    c.start()
    try:
        assert c.wait_connected(4)
        assert "connected" in seen
    finally:
        c.close()


def recv_exact(conn, n):
    data = b""
    while len(data) < n:
        part = conn.recv(n - len(data))
        if not part:
            raise OSError("closed")
        data += part
    return data


def answer_pings(conn, pongs, late=None, talk=None):
    """Answer the first `pongs` pings of a WebSocket client, read the rest.
    `late`: the pings after the first are answered too, each `late` seconds
    after it came. `talk`: a value frame for /a every `talk` seconds."""
    send = threading.Lock()
    gone = threading.Event()

    def out(frame):
        with send:
            if not gone.is_set():
                conn.sendall(frame)

    def chatter():
        n = 0
        while not gone.wait(talk):
            n += 1
            data = encode_message("/a", [float(n % 10)])
            try:
                out(bytes([0x82, len(data)]) + data)
            except OSError:
                return

    def pong_later(data):
        if not gone.wait(late):
            try:
                out(bytes([0x8a, len(data)]) + data)
            except OSError:
                pass

    if talk is not None:
        threading.Thread(target=chatter, daemon=True).start()
    try:
        while True:
            head = recv_exact(conn, 2)
            size = head[1] & 0x7f
            if size == 126:
                size = int.from_bytes(recv_exact(conn, 2), "big")
            elif size == 127:
                size = int.from_bytes(recv_exact(conn, 8), "big")
            mask = recv_exact(conn, 4)
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(recv_exact(conn, size)))
            if head[0] & 0x0f != 9:
                continue
            if pongs > 0:
                pongs -= 1
                out(bytes([0x8a, len(data)]) + data)
            elif late is not None:
                threading.Thread(target=pong_later, args=(data,), daemon=True).start()
    except OSError:
        pass
    finally:
        gone.set()


@contextlib.contextmanager
def a_device(pongs, late=None, talk=None):
    """A device whose WebSocket answers `pongs` pings, then none (or each
    `late` seconds late), and sends a value every `talk` seconds."""
    listener = socket.create_server(("127.0.0.1", 0))
    held = []

    def serve():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            request = b""
            while b"\r\n\r\n" not in request:
                request += conn.recv(4096)
            head = request.decode("latin1")
            if "upgrade: websocket" in head.lower():
                key = re.search(r"sec-websocket-key: *(\S+)", head, re.I).group(1)
                accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
                conn.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                              f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
                held.append(conn)
                threading.Thread(target=answer_pings, args=(conn, pongs, late, talk), daemon=True).start()
                continue
            info = {"NAME": "mute", "OSC_PORT": 9, "OSC_TRANSPORT": "UDP", "EXTENSIONS": {"OSC_STREAMING": True}}
            body = json.dumps(info if "HOST_INFO" in head.split("\r\n")[0] else TREE).encode()
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (len(body), body))
            conn.close()

    threading.Thread(target=serve, daemon=True).start()
    try:
        yield listener.getsockname()[1]
    finally:
        listener.close()
        for conn in held:
            conn.close()


@pytest.fixture
def quick_keepalive(monkeypatch):
    monkeypatch.setattr(net_client, "KEEPALIVE", 0.05)
    monkeypatch.setattr(net_client, "KEEPALIVE_TIMEOUT", 0.1)


def test_a_device_that_stops_answering_pings_is_noticed(quick_keepalive):
    with a_device(pongs=2) as port:
        c = OscQueryClient(host="127.0.0.1", port=port).start()
        try:
            assert c.wait_connected(4)
            assert until(lambda: c.state != "connected", 3)
        finally:
            c.close()


def test_a_device_that_never_answers_pings_and_sends_nothing_is_closed(keepalive_015, caplog):
    """R16 (D-0113): no exception for a device that never answered a ping.
    Nothing comes from it, neither a pong nor a value: the client closes after
    KEEPALIVE_TIMEOUT, counted from the opening, not before."""
    caplog.set_level(logging.INFO)
    with a_device(pongs=0) as port:
        c = OscQueryClient(host="127.0.0.1", port=port).start()
        try:
            assert c.wait_connected(4)
            t0 = time.time()
            assert until(lambda: c.last_close is not None, 4)
            assert (c.last_close.by, c.last_close.code) == ("client", 1011)
            assert c.last_close.reason == "nothing came from the device in 0.3 s"
            said = [r.created for r in caplog.records if r.getMessage() == c.last_close.reason]
            assert len(said) == 1
            assert 0.1 <= said[0] - t0 <= 0.7
        finally:
            c.close()


def test_a_device_that_never_answers_pings_but_sends_values_is_kept(keepalive_015):
    """R16 (D-0113): any frame from the device counts as an answer, even from
    one that answers no ping at all."""
    with a_device(pongs=0, talk=0.02) as port:
        c = OscQueryClient(host="127.0.0.1", port=port).start()
        try:
            assert c.wait_connected(4)
            assert stays_connected(c, 2.0)
            assert c.last_close is None
        finally:
            c.close()


def test_the_pings_a_talking_device_never_answers_do_not_pile_up(keepalive_015):
    """Kept by its values, it answers no ping: a ping older than the timeout is
    forgotten, so at most KEEPALIVE_TIMEOUT / KEEPALIVE + 1 of them wait."""
    with a_device(pongs=0, talk=0.02) as port:
        c = OscQueryClient(host="127.0.0.1", port=port).start()
        try:
            assert c.wait_connected(4)
            assert stays_connected(c, 2.0)          # about twenty pings sent
            ws = c._ws.ws
            assert 2 <= len(ws.pending_pings) <= 4
        finally:
            c.close()


@pytest.fixture
def keepalive_015(monkeypatch):
    """KEEPALIVE_TIMEOUT three times KEEPALIVE, as 15 s and 5 s."""
    monkeypatch.setattr(net_client, "KEEPALIVE", 0.1)
    monkeypatch.setattr(net_client, "KEEPALIVE_TIMEOUT", 0.3)


def stays_connected(c, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if c.state != "connected":
            return False
        time.sleep(0.02)
    return True


def test_an_idle_device_that_answers_its_pings_is_kept(keepalive_015):
    """D-0113 (JB, A): the device sends nothing but its pongs; each one is a
    frame from it, and it is kept."""
    with a_device(pongs=10**6) as port:
        c = OscQueryClient(host="127.0.0.1", port=port).start()
        try:
            assert c.wait_connected(4)
            assert stays_connected(c, 2.0)          # past six times KEEPALIVE_TIMEOUT
            assert c.last_close is None
        finally:
            c.close()


def test_a_busy_device_whose_pongs_come_late_is_kept(keepalive_015):
    """D-0113 (JB, A): any frame from the device counts as an answer. Its
    pongs come 1 s late, behind its backlog, while its values keep coming."""
    with a_device(pongs=1, late=1.0, talk=0.02) as port:
        c = OscQueryClient(host="127.0.0.1", port=port).start()
        try:
            assert c.wait_connected(4)
            assert stays_connected(c, 2.5)
            assert c.last_close is None
        finally:
            c.close()


def test_a_device_that_sends_nothing_for_the_timeout_is_closed(keepalive_015, caplog):
    """D-0113 (JB, A): it answered one ping, then nothing comes from it, neither
    a pong nor a value: the client closes after KEEPALIVE_TIMEOUT, not before."""
    caplog.set_level(logging.INFO)
    with a_device(pongs=1) as port:
        c = OscQueryClient(host="127.0.0.1", port=port).start()
        try:
            assert c.wait_connected(4)
            t0 = time.time()
            assert until(lambda: c.last_close is not None, 4)
            assert (c.last_close.by, c.last_close.code) == ("client", 1011)
            assert c.last_close.reason == "nothing came from the device in 0.3 s"
            # decided when the reason is logged; the close then waits for the device's frame
            said = [r.created for r in caplog.records if r.getMessage() == c.last_close.reason]
            assert len(said) == 1
            # the pong came about KEEPALIVE after the opening, the silence is counted from it
            assert 0.2 <= said[0] - t0 <= 0.8
        finally:
            c.close()


def test_the_pings_of_the_client_carry_text():
    """A random payload may not survive a device's text handling, and a pong
    that differs from its ping does not count."""
    assert net_client.ping_data(7).decode("ascii") == "oscquery7"
