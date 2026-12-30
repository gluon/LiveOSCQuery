# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The step's timeout counts only the device's silence: the host's own work on
a reply (decoding, applying) does not count, and an announcement of the device
at another address does not restart an attempt in which the device answered.

Found in Ableton Live with 64 tracks, and outside it with 368,962 leaves: the
whole tree, its decoding included, had the 5 s of one step; every attempt
timed out, and each announcement of the device (one per interface) started a
new attempt, which dropped the late reply of the one under way."""

import json
import queue
import socket
import threading
import time

import pytest

from prism_oscquery.session import Fetch, Log, Session

HOST = "192.0.2.10"
ELSEWHERE = "198.51.100.7"


def of(actions, kind):
    return [a for a in actions if isinstance(a, kind)]


def answered(timeout=5.0):
    """A session whose device answered HOST_INFO at 0.1 and reads the tree."""
    s = Session(timeout=timeout)
    s.connect(HOST, 7002, now=0.0)
    s.on_fetch("host_info", True, json.dumps({"NAME": "big"}), now=0.1, attempt=1)
    return s


def small_tree():
    return {"FULL_PATH": "/", "ACCESS": 0, "CONTENTS": {"p": {"FULL_PATH": "/p", "ACCESS": 0, "TYPE": "f",
                                                               "VALUE": [0.5]}}}


# -- the session, without sockets ----------------------------------------------------

def test_decoding_holds_the_step():
    s = answered()
    s.progress(4.0, attempt=1)              # the headers of GET / come after 4 s
    s.progress(4.1, attempt=1)              # read to its end
    held = s.hold(4.1, attempt=1)           # decoding: 16 s, longer than the step
    assert s.tick(9.5) == [] and s.tick(20.0) == [] and s.state == "fetching"
    s.release(held, 20.1)
    assert s.tick(25.0) == [] and s.state == "fetching"     # its whole timeout again
    s.tick(25.2)
    assert s.state == "waiting"             # 5 s of silence after the work


def test_the_tree_decoded_late_opens_the_websocket_in_the_same_attempt():
    s = answered()
    held = s.hold(4.1, attempt=1)
    s.tick(12.0)
    s.release(held, 12.0)
    s.on_fetch("tree", True, json.dumps(small_tree()), now=12.0, attempt=1)
    assert s.state == "opening" and s.attempt == 1


def test_a_hold_for_an_earlier_attempt_holds_nothing():
    s = answered()
    assert s.hold(1.0, attempt=0) is None
    s.tick(5.2)
    assert s.state == "waiting"


def test_a_release_after_a_new_attempt_changes_nothing():
    s = answered()
    held = s.hold(1.0, attempt=1)
    s.disconnect()
    s.connect(HOST, 7002, now=2.0)          # attempt 2
    s.release(held, 3.0)
    s.tick(7.1)
    assert s.state == "waiting"             # attempt 2 had its own 5 s from 2.0


def test_progress_of_an_earlier_attempt_counts_for_nothing():
    s = answered()
    s.disconnect()
    s.connect(HOST, 7002, now=1.0)          # attempt 2, nothing heard yet
    s.progress(5.0, attempt=1)
    s.tick(6.1)
    assert s.state == "waiting"


def test_an_announcement_elsewhere_does_not_restart_an_attempt_the_device_answered():
    s = answered()
    a = s.announced(ELSEWHERE, 7002, now=2.0)
    assert of(a, Fetch) == [] and s.attempt == 1 and s.host == HOST and s.state == "fetching"
    assert "kept for the next attempt" in of(a, Log)[0].message


def test_the_address_announced_during_the_attempt_is_where_the_retry_goes():
    s = answered()
    s.announced(ELSEWHERE, 7002, now=2.0)
    s.tick(5.2)                             # the attempt fails all the same
    assert s.state == "waiting" and s.host == ELSEWHERE
    (f,) = [f for f in of(s.tick(5.2 + s.retry_delay), Fetch) if f.purpose == "host_info"]
    assert f.host == ELSEWHERE and s.attempt == 2


def test_an_announcement_elsewhere_still_replaces_an_attempt_nothing_answered():
    s = Session()
    s.connect(HOST, 7002, now=0.0)          # a closed port, an interface that does not reach
    a = s.announced(ELSEWHERE, 7002, now=1.0)
    assert of(a, Fetch)[0].host == ELSEWHERE and s.attempt == 2


# -- on real sockets -------------------------------------------------------------------

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryClient, OscQueryServer      # noqa: E402
from prism_oscquery.net import client as net_client                # noqa: E402

LEAVES = 368_962            # the load set of 64 tracks in Live, outside Live
PER_CONTAINER = 1000
GET_DELAY = 4.0             # GET / is answered after 4 s
DECODING = 6.0              # and decoding it takes 6 s more: together longer than one step (5 s)


def big_tree(count):
    tracks = {}
    for t in range(-(-count // PER_CONTAINER)):
        leaves = {}
        for i in range(t * PER_CONTAINER, min(count, (t + 1) * PER_CONTAINER)):
            k = i - t * PER_CONTAINER
            leaves[str(k)] = {"FULL_PATH": f"/tracks/{t}/{k}", "TYPE": "f", "VALUE": [0.5], "ACCESS": 3,
                              "RANGE": [{"MIN": 0.0, "MAX": 1.0}]}
        tracks[str(t)] = {"FULL_PATH": f"/tracks/{t}", "ACCESS": 0, "CONTENTS": leaves}
    return {"FULL_PATH": "/", "ACCESS": 0,
            "CONTENTS": {"tracks": {"FULL_PATH": "/tracks", "ACCESS": 0, "CONTENTS": tracks}}}


class SlowDevice:
    """An HTTP device that answers HOST_INFO at once, pointing the WebSocket at
    `ws_port`, and GET / with `body` after `delay` seconds."""

    def __init__(self, ws_port, body, delay):
        self.ws_port, self.body, self.delay = ws_port, body, delay
        self.asked = threading.Event()      # GET / was asked
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.answer, args=(c,), daemon=True).start()

    def answer(self, c):
        with c:
            request = c.recv(65536)
            if b"HOST_INFO" in request:
                body = json.dumps({"NAME": "big", "WS_PORT": self.ws_port}).encode()
            else:
                self.asked.set()
                time.sleep(self.delay)
                body = self.body
            try:
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n"
                          b"Connection: close\r\n\r\n" % len(body) + body)
            except OSError:
                pass

    def close(self):
        self.sock.close()


@pytest.fixture
def ws_device():
    """A real server, for the WebSocket only: the tree is that of the slow device."""
    server = OscQueryServer("ws", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/p", 0.5)
    with server:
        yield server


def slow_decoding(monkeypatch, seconds):
    decoded = net_client._decoded

    def slow(body, *stopped):
        time.sleep(seconds)
        return decoded(body, *stopped)
    monkeypatch.setattr(net_client, "_decoded", slow)


def test_a_device_of_368962_leaves_slow_to_answer_and_to_decode_connects_at_the_first_attempt(
        ws_device, monkeypatch):
    body = json.dumps(big_tree(LEAVES)).encode()
    slow_decoding(monkeypatch, DECODING)
    device = SlowDevice(ws_device.http_port, body, GET_DELAY)
    statuses = []
    try:
        client = OscQueryClient(host="127.0.0.1", port=device.port, name="big", listen="none")
        assert client.session.timeout == 5.0                    # the default
        client.on_status(lambda state, message: statuses.append((state, message)))
        with client:
            assert client.wait_connected(120), statuses
            assert len(client.parameters) == LEAVES
            assert client.session.attempt == 1, statuses
        assert [s for s, _ in statuses].count("fetching") == 1, statuses
    finally:
        device.close()


class FakeDiscovery:
    made = []

    def __init__(self, inbox, scope=""):
        self.inbox = inbox
        FakeDiscovery.made.append(self)

    def close(self):
        pass


def closed_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_an_announcement_elsewhere_during_the_reading_does_not_restart_it(ws_device, monkeypatch):
    FakeDiscovery.made = []
    monkeypatch.setattr(net_client.discovery_mod, "Discovery", FakeDiscovery)
    monkeypatch.setattr(net_client, "zeroconf_installed", lambda: True)
    body = json.dumps(small_tree()).encode()
    device = SlowDevice(ws_device.http_port, body, GET_DELAY)
    statuses = []
    try:
        client = OscQueryClient(device="big", name="big", listen="none")
        client.on_status(lambda state, message: statuses.append((state, message)))
        with client:
            inbox: queue.SimpleQueue = FakeDiscovery.made[0].inbox
            inbox.put(("add", "big", "big", "127.0.0.1", device.port))
            assert device.asked.wait(5)
            # the device announced on another interface, here an address where nothing answers
            inbox.put(("add", "big", "big", "127.0.0.1", closed_port()))
            assert client.wait_connected(20), statuses
            assert client.session.port == device.port and client.session.attempt == 1, statuses
        assert [s for s, _ in statuses].count("fetching") == 1, statuses
    finally:
        device.close()
