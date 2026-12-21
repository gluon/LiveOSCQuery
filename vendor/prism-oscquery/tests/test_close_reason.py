# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Why a WebSocket closed, kept on both sides: which side closed it, its code
and its reason. The client keeps the last one (last_close) and says it in its
status; the device keeps the last ones (closes) and logs them. A side that
closes for a reason of its own sends that reason: too many frames waiting
(1013), a peer silent too long or no longer answering pings (1011)."""

import asyncio
import logging
import socket
import time

import pytest

pytest.importorskip("websockets")

from websockets.exceptions import ConnectionClosed  # noqa: E402
from websockets.sync.client import connect          # noqa: E402

from prism_oscquery import server as core           # noqa: E402
from prism_oscquery import net                      # noqa: E402
from prism_oscquery.net import OscQueryClient, OscQueryServer  # noqa: E402
from prism_oscquery.net import client as net_client  # noqa: E402
from prism_oscquery.net import host as net_host     # noqa: E402
from prism_oscquery.session import Session, Status  # noqa: E402


def until(condition, seconds=4.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.005)
    return condition()


@pytest.fixture
def server():
    s = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    s.add_float("/a", 0.25)
    s.start()
    yield s
    s.close()


def ws_url(server):
    return f"ws://127.0.0.1:{server.http_port}/"


def test_a_client_too_slow_to_read_is_told_why(monkeypatch, server):
    monkeypatch.setattr(net_host, "MAX_QUEUED", 0)      # the first frame for it is one too many
    with connect(ws_url(server)) as ws:
        ws.send("/a?VALUE")
        with pytest.raises(ConnectionClosed):
            while True:
                ws.recv(timeout=3)
        assert ws.close_code == 1013
        assert "frames waiting" in ws.close_reason
    assert until(lambda: server.closes)
    last = server.closes[-1]
    assert (last.by, last.code) == ("device", 1013) and "frames waiting" in last.reason
    assert last.client.startswith("127.0.0.1:")


def test_the_device_keeps_why_a_client_went(server):
    with connect(ws_url(server)) as ws:
        ws.close(1000, "done here")
    assert until(lambda: server.closes)
    last = server.closes[-1]
    assert (last.by, last.code, last.reason) == ("client", 1000, "done here")


def test_a_connection_lost_without_a_closing_frame_is_kept_as_such(server):
    raw = socket.create_connection(("127.0.0.1", server.http_port))
    raw.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n")
    assert until(lambda: len(server.connections()["CLIENTS"]) == 1)
    raw.close()
    assert until(lambda: server.closes)
    last = server.closes[-1]
    assert (last.by, last.code) == ("", 1006)
    assert str(last) == "lost without a closing frame (1006)"


def test_a_silent_client_is_dropped_with_a_code_and_a_reason():
    s = core.Server("dev")
    s.ws_open("c", 0.0, "127.0.0.1", 1)
    actions = []
    for t in range(1, int(core.PING_TIMEOUT) + 3):
        actions += s.tick(float(t))
    closes = [a for a in actions if isinstance(a, core.CloseWs)]
    assert len(closes) == 1
    assert closes[0].code == 1011 and "answered nothing" in closes[0].reason


def test_the_device_logs_a_close_that_is_not_a_plain_goodbye(monkeypatch, server, caplog):
    monkeypatch.setattr(net_host, "MAX_QUEUED", 0)
    with caplog.at_level(logging.WARNING, logger="prism_oscquery"):
        with connect(ws_url(server)) as ws:
            ws.send("/a?VALUE")
            with pytest.raises(ConnectionClosed):
                while True:
                    ws.recv(timeout=3)
        assert until(lambda: any("1013" in r.getMessage() for r in caplog.records))


def test_the_client_says_why_the_device_closed_it(monkeypatch, server):
    monkeypatch.setattr(net_host, "MAX_QUEUED", 0)
    said = []
    client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py")
    client.on_status(lambda state, message: said.append((state, message)))
    client.start()
    try:
        assert until(lambda: client.last_close is not None, 6)
        assert (client.last_close.by, client.last_close.code) == ("device", 1013)
        assert until(lambda: any(st == "waiting" and "closed by the device: 1013" in m for st, m in said), 6)
    finally:
        client.close()


def test_the_client_tells_a_device_that_stopped_answering_pings_why(monkeypatch):
    monkeypatch.setattr(net_client, "KEEPALIVE", 0.01)
    monkeypatch.setattr(net_client, "KEEPALIVE_TIMEOUT", 0.05)
    closed = []

    class Silent:
        """Answers the first ping, then none."""
        pings = 0

        async def ping(self, data):
            self.pings += 1
            f = asyncio.get_running_loop().create_future()
            if self.pings == 1:
                f.set_result(0.0)
            return f

        async def close(self, code=1000, reason=""):
            closed.append((code, reason))

    client = OscQueryClient(host="127.0.0.1", port=9, name="py")
    asyncio.run(asyncio.wait_for(client._keepalive(Silent()), 5))
    assert closed == [(1011, "nothing came from the device in 0.05 s")]


def test_the_session_says_why_the_websocket_closed():
    s = Session()
    s.state, s.ws_open = "connected", True
    status = [a for a in s.on_ws_close(0.0, why="closed by the device: 1013 (70000 frames waiting)")
              if isinstance(a, Status)]
    assert status and status[0].state == "waiting"
    assert status[0].message.startswith("WebSocket closed: closed by the device: 1013 (70000 frames waiting); retry")


def test_closed_says_who_closed_it():
    Closed = net.Closed
    assert str(Closed("device", 1013, "70000 frames waiting")) == "closed by the device: 1013 (70000 frames waiting)"
    assert str(Closed("client", 1000, "")) == "closed by the client: 1000"
