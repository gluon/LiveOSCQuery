# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""close() of a client is not held by what it still has to send: its thread
ends and the client is freed, without the garbage collector, within
CLOSED_WITHIN seconds."""

import gc
import json
import socket
import threading
import time
import weakref

import pytest

pytest.importorskip("websockets")

from prism_oscquery import jsonparts                    # noqa: E402
from prism_oscquery import session as S                 # noqa: E402
from prism_oscquery.net import OscQueryClient, OscQueryServer  # noqa: E402

CLOSED_WITHIN = 1.5         # seconds: the writer's CLOSE_FLUSH, the closing handshake, a loaded machine
HANDSHAKE_WITHIN = 0.75     # seconds: CLOSE_FLUSH (0.25) and the handshake, under the 1 s it may wait for
IGNORED = 200_000


def until(condition, seconds=4.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def closed_and_freed(held):
    """Close the client of the list `held`, which holds the only reference to
    it, the collector off: seconds until close() returned, until its thread
    ended, until it was freed (None: not within 10 s)."""
    client = held.pop()
    thread, freed = client._thread, threading.Event()
    weakref.finalize(client, freed.set)
    ref = weakref.ref(client)
    del client
    gc.disable()
    try:
        t0 = time.monotonic()
        ref().close()
        returned = time.monotonic() - t0
        thread.join(10)
        ended = time.monotonic() - t0 if not thread.is_alive() else None
        released = time.monotonic() - t0 if freed.wait(10) else None
    finally:
        gc.enable()
    return returned, ended, released


def test_close_is_not_held_by_a_long_queue_of_frames():
    # a million frames waiting for the WebSocket, as a host that asked for a
    # great deal just before closing: a send on this machine never waits, so a
    # writer that sends them all holds the loop, and close() with it
    with OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False) as server:
        server.add_float("/a", 0.5)
        client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py").start()
        assert client.wait_connected(4)
        frame = json.dumps({"COMMAND": "IGNORE", "DATA": "/a"})
        client._ask(lambda: [client._ws.put(frame) for _ in range(1_000_000)])
        held = [client]
        del client                  # the lambda above shares this variable
        returned, ended, released = closed_and_freed(held)
    assert returned < CLOSED_WITHIN, returned
    assert ended is not None and ended < CLOSED_WITHIN, ended
    assert released is not None and released < CLOSED_WITHIN, released


def test_close_is_not_held_by_the_closing_handshake_while_the_device_sends():
    # the same queue, while the device sends values: what it sends once close()
    # began has to be read, or its closing frame, behind it, waits for room and
    # the handshake for its timeout (1 s); 0.5.2 took 1.26 s here, 1.3 s in TouchDesigner
    with OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False) as server:
        for i in range(50):
            server.add_float(f"/a/{i}", 0.0)
        client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py").start()
        assert client.wait_connected(4)
        assert until(lambda: client._ask(lambda: len(client.session._listened)) == 50)
        stop = threading.Event()

        def values():
            n = 0
            while not stop.is_set():
                server.set(f"/a/{n % 50}", (n % 100) / 100)
                n += 1
                time.sleep(0.001)
        setter = threading.Thread(target=values, daemon=True)
        setter.start()
        time.sleep(0.5)
        frame = json.dumps({"COMMAND": "IGNORE", "DATA": "/a/0"})
        client._ask(lambda: [client._ws.put(frame) for _ in range(1_000_000)])
        held = [client]
        del client
        try:
            returned, ended, released = closed_and_freed(held)
        finally:
            stop.set()
            setter.join()
    assert returned < HANDSHAKE_WITHIN, returned
    assert ended is not None and ended < HANDSHAKE_WITHIN, ended
    assert released is not None and released < HANDSHAKE_WITHIN, released


def test_a_request_left_at_close_does_not_hold_the_client():
    # a listen() asked while the writer still sends, and close() at once: the
    # loop ends without draining it, and the request, which holds the client,
    # stayed in the client's queue of requests: a cycle that only a full
    # collection freed (in TouchDesigner, 18 to 20 s later, 5 times of 5)
    with OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False) as server:
        server.add_float("/a", 0.5)
        client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py", listen=()).start()
        assert client.wait_connected(4)
        frame = json.dumps({"COMMAND": "IGNORE", "DATA": "/a"})
        client._ask(lambda: [client._ws.put(frame) for _ in range(1_000_000)])
        client.listen("/a")
        held = [client]
        del client
        returned, ended, released = closed_and_freed(held)
    assert ended is not None and ended < CLOSED_WITHIN, ended
    assert released is not None and released < CLOSED_WITHIN, released


@pytest.fixture(scope="module")
def large_device():
    server = OscQueryServer("big", http_port=0, osc_port=0, listen="localhost", announce=False)
    with server.batch():
        for i in range(IGNORED):
            server.add_float(f"/t/{i // 1000}/{i % 1000}", 0.0)
    with server.start():
        yield server


def test_ignoring_200000_leaves_goes_in_batches_and_does_not_delay_close(large_device):
    client = OscQueryClient(host="127.0.0.1", port=large_device.http_port, name="py").start()
    assert client.wait_connected(60)
    assert until(lambda: client._ask(lambda: not client.session._to_listen), 60)
    assert until(lambda: client._ask(lambda: len(client._ws.items)) == 0, 30)
    queued = []
    client.ignore(*client.parameters)
    for _ in range(20):         # what waits for the WebSocket, the first 20 ticks after
        queued.append(client._ask(lambda: len(client._ws.items)))
    assert max(queued) <= S.LISTEN_ROOM + S.LISTEN_BATCH, max(queued)
    held = [client]
    del client                      # the lambdas above share this variable
    returned, ended, released = closed_and_freed(held)
    assert returned < CLOSED_WITHIN, returned
    assert ended is not None and ended < CLOSED_WITHIN, ended
    assert released is not None and released < CLOSED_WITHIN, released


HOST_INFO = {"NAME": "dev", "OSC_PORT": 9, "OSC_TRANSPORT": "UDP",
             "EXTENSIONS": {"ACCESS": True, "VALUE": True, "LISTEN": True}}


class Device:
    """An HTTP device that announces the end of each connection, as this
    package's server does, and gives its tree through tree(connection)."""

    def __init__(self, tree):
        self._tree = tree
        self._listening = socket.create_server(("127.0.0.1", 0))
        self.port = self._listening.getsockname()[1]
        for _ in range(4):
            threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                connection = self._listening.accept()[0]
            except OSError:
                return
            with connection:
                try:
                    request = b""
                    while b"\r\n\r\n" not in request:
                        request += connection.recv(4096) or b"\r\n\r\n"
                    if b"HOST_INFO" in request:
                        self.reply(connection, json.dumps(HOST_INFO).encode())
                    else:
                        self._tree(connection)
                except OSError:
                    pass                # the client is gone

    @staticmethod
    def reply(connection, body, length=None):
        connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n"
                           b"Content-Length: %d\r\n\r\n" % (length or len(body)) + body)

    def close(self):
        self._listening.close()


def test_close_ends_a_reading_whose_body_is_arriving():
    # http.client forgets the socket of a "Connection: close" reply once its
    # headers came: up to 0.7.1 close() found nothing to end, returned after
    # its 5 s and left its thread behind
    arriving, stop = threading.Event(), threading.Event()

    def trickle(connection):
        Device.reply(connection, b"{", length=5_000_000)
        while not stop.wait(0.05):
            connection.sendall(b" " * 100)
            arriving.set()
    device = Device(trickle)
    try:
        held = [OscQueryClient(host="127.0.0.1", port=device.port, name="py").start()]
        assert arriving.wait(5)
        time.sleep(0.2)                 # the headers are read, and part of the body
        returned, ended, released = closed_and_freed(held)
    finally:
        stop.set()
        device.close()
    assert returned < CLOSED_WITHIN, returned
    assert ended is not None and ended < CLOSED_WITHIN, ended
    assert released is not None and released < CLOSED_WITHIN, released


def test_close_ends_the_decoding_of_a_tree(monkeypatch):
    # a tree read whole, whose decoding takes 4 s at least on any machine
    nodes, started, decoded = 4000, threading.Event(), []
    real = jsonparts._DECODER.raw_decode

    class Slow:
        def raw_decode(self, s, i):
            decoded.append(i)
            if len(decoded) == 50:
                started.set()
            time.sleep(0.001)
            return real(s, i)
    leaves = {f"p{i}": {"FULL_PATH": f"/g/p{i}", "TYPE": "f", "ACCESS": 3, "VALUE": [0.0]} for i in range(nodes)}
    tree = json.dumps({"FULL_PATH": "/", "CONTENTS": {"g": {"FULL_PATH": "/g", "CONTENTS": leaves}}}).encode()
    monkeypatch.setattr(jsonparts, "_DECODER", Slow())
    device = Device(lambda connection: Device.reply(connection, tree))
    try:
        held = [OscQueryClient(host="127.0.0.1", port=device.port, name="py").start()]
        assert started.wait(10)
        returned, ended, released = closed_and_freed(held)
    finally:
        device.close()
    assert len(decoded) < nodes, len(decoded)
    assert returned < CLOSED_WITHIN, returned
    assert ended is not None and ended < CLOSED_WITHIN, ended
    assert released is not None and released < CLOSED_WITHIN, released
