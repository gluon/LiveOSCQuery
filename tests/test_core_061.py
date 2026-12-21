# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""What prism-oscquery 0.6.1 changed under this server.

A client that reads each value again behind its LISTEN (the core's
OscQueryClient since 0.6.0) has this server answer one reading per leaf. On
0.6.0 the server's writer sent a client's whole queue, and its reader handled
every frame already received, without letting the loop run: every HTTP
query waited. In Live, where the server's thread has the GIL only when Live
calls Python, ?PEERS took 3.7 s and GET / more than 5 s on the base set of
31,487 leaves, and the phase 1 bench stopped (docs/checks/offline.md,
2026-12-11). 0.6.1 lets the loop run once per 20 ms of work (TURN).

Each test here fails on 0.6.0: one send, or one frame read, holds the GIL
COST seconds, as the encoding and the write do in Live, and the HTTP query
must be answered while a quarter of the frames at least are still to go.

    .venv/bin/python -m unittest discover tests
"""

import http.client
import json
import os
import queue
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from websockets.sync.client import connect  # noqa: E402

from prism_oscquery.net import server as net_server  # noqa: E402

from app.server import LiveServer  # noqa: E402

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
    leaves = [(f"/t/{i}", "Float", False, False, 1, 0.0, 1.0, "", 0.5, None) for i in range(LEAVES)]
    s = LiveServer("test", queue.SimpleQueue(), http_port=0, osc_port=0, listen="localhost", announce=False)
    s._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/"], "leaves": leaves,
                   "descriptions": {"/": "Song"}, "changed": "/"})
    return s


def http_while(s, started):
    """?HOST_INFO, which asks nothing of Live, once `started()`: when it was answered."""
    assert until(started, 10)
    c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=30)
    c.request("GET", "/?HOST_INFO")
    assert c.getresponse().status == 200
    c.close()
    return time.monotonic()


class Turns(unittest.TestCase):

    def test_http_is_answered_while_the_readings_after_listen_are_answered(self):
        sent = []
        send = net_server._Connection.send

        async def slow(self, message, *args, **kwargs):
            time.sleep(COST)
            sent.append(time.monotonic())
            return await send(self, message, *args, **kwargs)

        s = device()
        with mock.patch.object(net_server._Connection, "send", slow), s.start(), \
                connect(f"ws://127.0.0.1:{s.http_port}", compression=None) as ws:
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
            self.assertEqual(len(received), LEAVES)          # every reading answered, in the end
            left = sum(1 for t in sent if t > answered)
            self.assertGreater(left, LEAVES // 4, f"HTTP answered once all but {left} of {LEAVES} answers had gone")

    def test_http_is_answered_while_many_listen_are_read(self):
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
            self.assertTrue(until(lambda: len(read) == 1, 10))
            for i in range(1, LEAVES):
                ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": f"/t/{i}"}))
            answered = http_while(s, lambda: len(read) > 1)
            self.assertTrue(until(lambda: len(read) == LEAVES, 30))     # every frame read, in the end
            left = sum(1 for t in read if t > answered)
            self.assertGreater(left, LEAVES // 4, f"HTTP answered once all but {left} of {LEAVES} frames were read")


if __name__ == "__main__":
    unittest.main()
