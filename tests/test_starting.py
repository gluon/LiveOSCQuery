# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The sockets open before the first tree is applied: app/main.py starts the
server, then gives it the tree, on the server's thread, so that Live does not
wait for a large set. In between, a client let in found no address, and a
LISTEN it sent was refused: its first value never came (the cause of
test_fake_live and test_web_client failing now and then). Until the first
tree, every request and every WebSocket is answered 503, Retry-After: 1;
clients try again (web/oscquery.js every 2 s).

    .venv/bin/python -m unittest tests.test_starting
"""

import http.client
import os
import queue
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app.server import LiveServer  # noqa: E402

TEMPO = ("/live/tempo", "Float", False, False, 1, 20.0, 999.0, "", 120.0, None)


def get(s, path, **headers):
    c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=10)
    c.request("GET", path, headers={"Host": f"127.0.0.1:{s.http_port}", **headers})
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, dict(r.getheaders()), body


class Starting(unittest.TestCase):
    def test_nothing_is_served_before_the_first_tree(self):
        s = LiveServer("test", queue.SimpleQueue(), http_port=0, osc_port=0, listen="localhost", announce=False)
        with s.start():
            for path, headers in (("/?HOST_INFO", {}), ("/live/tempo?VALUE", {}), ("/", {}),
                                  ("/", {"Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Version": "13",
                                         "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="})):
                status, answer, body = get(s, path, **headers)
                self.assertEqual((status, answer["Retry-After"]), (503, "1"), path)
                self.assertIn(b"reading the set", body)
            s.apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/live"], "leaves": [TEMPO],
                          "descriptions": {"/live": "Song"}, "changed": "/"})
            s.listen_counts()               # the tree is applied once an op after it has run
            self.assertEqual(get(s, "/live/tempo?VALUE")[2], b'{"VALUE": [120.0]}')
            self.assertEqual(get(s, "/?HOST_INFO")[0], 200)

    def test_a_refused_host_is_still_refused_first(self):
        s = LiveServer("test", queue.SimpleQueue(), http_port=0, osc_port=0, listen="localhost", announce=False)
        with s.start():
            self.assertEqual(get(s, "/?HOST_INFO", Host="attacker.example")[0], 403)


if __name__ == "__main__":
    unittest.main()
