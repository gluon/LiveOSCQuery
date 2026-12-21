# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A server answers HTTP while it sends a long queue to a client, and while
it reads many frames of a client (TURN).

A client that reads each value again behind its LISTEN (OscQueryClient's
read_after_listen, on by default since 0.6.0) sends two frames per leaf and
has the server answer one reading per leaf: on a tree of 31,487 leaves, 62,974
frames to read and 31,487 to send. 0.6.0's writer sent its queue whole, and
its reader handled every frame websockets already held, without letting the
loop run: every HTTP query waited. In Ableton Live, where the server's thread
seldom has the GIL, GET / took 3.7 to 4.3 s instead of 0.5 s. Here each send,
or each frame read, holds the GIL COST seconds, as the encoding and the write
do on a busy host, so that the frames take about a second."""

import http.client
import json
import threading
import time

import pytest

pytest.importorskip("websockets")

from websockets.sync.client import connect          # noqa: E402

from prism_oscquery.net import OscQueryServer       # noqa: E402
from prism_oscquery.net import server as net_server  # noqa: E402

LEAVES = 2000
COST = 0.0005           # seconds one send, or one frame read, holds the GIL


def until(condition, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.002)
    return condition()


def device():
    s = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    with s.batch():
        for i in range(LEAVES):
            s.add_float(f"/t/{i}", 0.5)
    return s


def http_while(s, started):
    """GET of one value once `started()`: when it was answered."""
    assert until(started, 10)
    c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=30)
    c.request("GET", "/t/0?VALUE")
    assert c.getresponse().status == 200
    c.close()
    return time.monotonic()


def test_http_is_answered_while_a_long_queue_goes(monkeypatch):
    sent = []
    send = net_server._Connection.send

    async def slow(self, message, *args, **kwargs):
        time.sleep(COST)
        sent.append(time.monotonic())
        return await send(self, message, *args, **kwargs)

    monkeypatch.setattr(net_server._Connection, "send", slow)
    s = device()
    with s.start(), connect(f"ws://127.0.0.1:{s.http_port}", compression=None) as ws:
        received = []

        def read():
            while len(received) < LEAVES:
                ws.recv(timeout=30)
                received.append(time.monotonic())
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        for i in range(LEAVES):
            ws.send(f"/t/{i}?VALUE&FULL_PATH")
        answered = http_while(s, lambda: len(sent) > 0)
        reader.join(30)
        assert len(received) == LEAVES                       # every reading answered, in the end
        left = sum(1 for t in sent if t > answered)
        assert left > LEAVES // 4, f"HTTP answered once all but {left} of {LEAVES} answers had gone"


def test_http_is_answered_while_many_frames_are_read():
    s = device()
    read = []
    with s.start(), connect(f"ws://127.0.0.1:{s.http_port}", compression=None) as ws:
        ws_text = s.core.ws_text

        def slow(client, text, now):
            time.sleep(COST)
            read.append(time.monotonic())
            return ws_text(client, text, now)
        s.core.ws_text = slow           # the server's thread reads frames only after start()
        ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/t/0"}))
        assert until(lambda: len(read) == 1, 10)
        for i in range(1, LEAVES):
            ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": f"/t/{i}"}))
        answered = http_while(s, lambda: len(read) > 1)
        assert until(lambda: len(read) == LEAVES, 30)        # every frame read, in the end
        left = sum(1 for t in read if t > answered)
        assert left > LEAVES // 4, f"HTTP answered once all but {left} of {LEAVES} frames were read"
