# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A device with many leaves: what each tick compares, the tree answered
while the server and its host keep ticking, a slow reader."""

import gc
import sys
import time

import pytest

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryServer       # noqa: E402


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.005)
    return condition()


def small_server(n):
    server = OscQueryServer("large", http_port=0, osc_port=0, listen="localhost", announce=False)
    for i in range(n):
        server.add_float(f"/p/{i}", 0.0)
    return server


def test_a_tick_compares_only_the_values_set_since_the_last_one():
    server = small_server(200)
    compared = []
    with server:
        real = server.core.frame_values

        def frame_values(values, *more):
            compared.append(set(values))
            return real(values, *more)
        server.core.frame_values = frame_values
        time.sleep(0.2)
        compared.clear()
        server.set("/p/3", 0.5)
        assert until(lambda: {"/p/3"} in compared)
        time.sleep(0.1)
    assert all(c <= {"/p/3"} for c in compared), max(compared, key=len)


def test_a_value_set_reaches_a_listening_client_once():
    from websockets.sync.client import connect
    from prism_oscquery.osc import decode_packet
    server = small_server(20)
    with server:
        with connect(f"ws://127.0.0.1:{server.http_port}") as ws:
            ws.send('{"COMMAND": "LISTEN", "DATA": "/p/7"}')
            time.sleep(0.2)
            server.set("/p/7", 0.25)
            got = [m for m in decode_packet(ws.recv(timeout=2))]
            assert [(m.address, m.args) for m in got] == [("/p/7", (0.25,))]
            with pytest.raises(TimeoutError):
                ws.recv(timeout=0.3)


# -- point 3: the tree answered in slices -----------------------------------------

import http.client       # noqa: E402
import json              # noqa: E402
import threading         # noqa: E402

from prism_oscquery import server as core      # noqa: E402


def declare_fast(server, addresses):
    """add_float() for each address: linear since 0.5.0."""
    for i, address in enumerate(addresses):
        server.add_float(address, (i % 100) / 100)


def get(port, target, timeout=60):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        c.request("GET", target)
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def reference_node(srv: core.Server, path):
    """The node as 0.4.0 built it, to compare with byte for byte."""
    path = "/" + path.strip("/") if path.strip("/") else "/"
    if path in srv.leaves:
        return srv.leaves[path].attributes(srv.values.get(path))
    prefix = "/" if path == "/" else path + "/"
    below = sorted(a for a in srv.leaves if a.startswith(prefix))
    if not below and path != "/":
        return None
    node = {"FULL_PATH": path, "ACCESS": 0, "CONTENTS": {}}
    for a in below:
        parts = a[len(prefix):].split("/")
        target, full = node, path.rstrip("/")
        for part in parts[:-1]:
            full += "/" + part
            target = target["CONTENTS"].setdefault(part, {"FULL_PATH": full, "ACCESS": 0, "CONTENTS": {}})
        target["CONTENTS"][parts[-1]] = srv.leaves[a].attributes(srv.values.get(a))
    return node


ODD_NAMES = ["/a-b", "/a/x", "/a/y/z", "/a_b", "/p/10", "/p/2", "/p/1/q", "/p/1-0", "/z", "/é/ü", "/q\"uote"]


@pytest.mark.parametrize("path", ["/", "/a", "/a/y", "/p", "/p/1", "/p/2", "/é", "/missing", ""])
def test_the_tree_is_answered_byte_for_byte_as_before(path):
    from urllib.parse import quote
    server = OscQueryServer("large", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_string("/s", "hello \"you\"")
    server.add_bool("/b", True)
    for a in ODD_NAMES:
        server.add_float(a, 0.5)
    with server:
        status, body = get(server.http_port, quote(path or "/"))
        expected = reference_node(server.core, path)
        assert status == (404 if expected is None else 200)
        if expected is not None:
            assert body == json.dumps(expected).encode()
        server.set("/p/2", 0.75)
        assert until(lambda: server.core.values.get("/p/2") == (0.75,))
        status, body = get(server.http_port, quote(path or "/"))
        if expected is not None:
            assert body == json.dumps(reference_node(server.core, path)).encode()


class Ticker(threading.Thread):
    def __init__(self, period=0.1):
        super().__init__(daemon=True)
        self.period, self.ticks, self.running = period, [], True

    def run(self):
        next_at = time.perf_counter()
        while self.running:
            next_at += self.period
            delay = next_at - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            self.ticks.append(time.perf_counter())
            next_at = max(next_at, time.perf_counter() - self.period)


def max_gap(ticks, start, end):
    """The longest time between two ticks, among those that overlap the
    reading of the tree."""
    return max([b - a for a, b in zip(ticks, ticks[1:]) if a <= end and b >= start] or [0.0])


LEAVES = 100_000


def test_the_server_and_its_host_keep_ticking_while_the_tree_is_read():
    server = OscQueryServer("large", http_port=0, osc_port=0, listen="localhost", announce=False)
    declare_fast(server, [f"/t/{i // 1000}/d/{i % 1000 // 50}/p/{i % 50}" for i in range(LEAVES)])
    steps = []
    step = server._step

    def timed(now):
        steps.append(time.perf_counter())
        step(now)
    server._step = timed
    host = Ticker(0.1)
    with server:
        host.start()
        time.sleep(1.0)
        # what the process held before the readings (pytest, the tests before) frozen: a full
        # collection then walks only what the readings make, which is what this test is about
        gc.collect()
        gc.freeze()
        host_gaps, server_gaps, bodies = [], [], []
        for _ in range(3):
            start = time.perf_counter()
            status, body = get(server.http_port, "/")
            end = time.perf_counter()
            bodies.append((status, body))
            host_gaps.append(max_gap(host.ticks, start, end))
            server_gaps.append(max_gap(steps, start, end))
            time.sleep(0.2)
        host.running = False
        gc.unfreeze()
    for status, body in bodies:         # decoded afterwards: json.loads() holds the GIL too
        assert status == 200 and len(json.loads(body)["CONTENTS"]["t"]["CONTENTS"]) == 100
    assert max(host_gaps) <= 0.150, host_gaps
    assert max(server_gaps) <= 0.150, server_gaps


# -- point 5: a reply bounded by inactivity, not by the handshake -------------------

import functools         # noqa: E402
import socket            # noqa: E402

from prism_oscquery.net import server as net_server     # noqa: E402


def body_of_a_slow_read(port, rate, stop_after=None, seconds=30.0):
    """Bytes of body received at `rate` bytes per second, until the server
    closes or, with stop_after, until that many bytes, then nothing read."""
    s = socket.create_connection(("127.0.0.1", port))
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16384)
    s.settimeout(seconds)
    s.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
    data, start = b"", time.perf_counter()
    try:
        while True:
            if stop_after is not None and len(data) >= stop_after:
                time.sleep(seconds)
                return data, "stopped reading, still open"
            chunk = s.recv(16384)
            if not chunk:
                break
            data += chunk
            delay = start + len(data) / rate - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
    except ConnectionResetError:
        return data, "reset"
    except TimeoutError:
        return data, "timed out"
    finally:
        s.close()
    return data, "closed"


def body(data):
    return data.partition(b"\r\n\r\n")[2]


def test_a_slow_reader_gets_the_whole_tree_past_the_handshake_bound(monkeypatch):
    # the opening handshake is bounded at 1 s here; reading takes about 5 s
    monkeypatch.setattr(net_server, "serve", functools.partial(net_server.serve, open_timeout=1.0))
    monkeypatch.setattr(net_server, "OPEN_TIMEOUT", 1.0, raising=False)
    server = OscQueryServer("large", http_port=0, osc_port=0, listen="localhost", announce=False)
    declare_fast(server, [f"/t/{i // 100}/p/{i % 100}" for i in range(20000)])
    with server:
        expected = get(server.http_port, "/")[1]
        assert 3_000_000 < len(expected) < 5_000_000
        data, end = body_of_a_slow_read(server.http_port, rate=1_000_000)
    assert end == "closed"
    assert body(data) == expected


@pytest.mark.xfail(sys.platform != "darwin", strict=False,
                   reason="the system takes the whole reply (Windows), or the end comes after 19.5 s (Linux): not explained yet")
def test_a_reader_that_reads_nothing_is_cut_after_the_idle_timeout():
    server = OscQueryServer("large", http_port=0, osc_port=0, listen="localhost", announce=False,
                            http_idle_timeout=1.0)
    declare_fast(server, [f"/t/{i // 100}/p/{i % 100}" for i in range(20000)])
    with server:
        full = len(get(server.http_port, "/")[1])
        start = time.perf_counter()
        s = socket.create_connection(("127.0.0.1", server.http_port))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16384)
        s.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        received = len(s.recv(1000))
        time.sleep(2.5)                                 # reads nothing for 2.5 s
        s.settimeout(5)
        closed = None
        try:
            while True:
                chunk = s.recv(1 << 20)
                if not chunk:
                    closed = time.perf_counter() - start
                    break
                received += len(chunk)
        except ConnectionResetError:
            closed = time.perf_counter() - start
        finally:
            s.close()
    assert closed is not None and closed < 6.0
    assert received < full / 2, (received, full)        # cut while it read nothing


def test_a_connection_that_sends_no_request_is_closed_after_the_open_timeout(monkeypatch):
    monkeypatch.setattr(net_server, "OPEN_TIMEOUT", 0.5, raising=False)
    monkeypatch.setattr(net_server, "serve", functools.partial(net_server.serve, open_timeout=10.0))
    server = small_server(1)
    with server:
        s = socket.create_connection(("127.0.0.1", server.http_port))
        s.settimeout(3)
        start = time.perf_counter()
        try:
            got = s.recv(10)
        except (ConnectionResetError, TimeoutError) as e:
            got = type(e).__name__
        finally:
            s.close()
    assert got in (b"", "ConnectionResetError") and time.perf_counter() - start < 2.0
