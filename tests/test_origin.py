# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Which web pages the device answers.

A browser sends the page's origin with every request it lets a page make to
another site (the Origin header), and with every WebSocket. Up to 0.1.1 the
device answered any origin, with Access-Control-Allow-Origin: *, so a web
page could read the set and write to it. Since 0.1.2 a request without
Origin (a native client) is answered, one from this computer's pages or from
the address the device is served at too, and any other origin is answered
403, on HTTP and on the WebSocket, with a line in the log. Every test of
Refused fails on 0.1.1.

    .venv/bin/python -m unittest discover tests
"""

import http.client
import os
import queue
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from websockets.exceptions import InvalidStatus  # noqa: E402
from websockets.sync.client import connect  # noqa: E402

from prism_oscquery.net.host import log  # noqa: E402

import app.server  # noqa: E402
from app import settings  # noqa: E402
from app.server import LiveServer  # noqa: E402

FOREIGN = "https://evil.example"


def device(**options):
    leaves = [("/live/tempo", "Float", False, False, 1, 20.0, 999.0, "", 120.0, None)]
    s = LiveServer("test", queue.SimpleQueue(), http_port=0, osc_port=0, listen="localhost", announce=False,
                   **options)
    s._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/live"], "leaves": leaves,
                   "descriptions": {"/live": "Song"}, "changed": "/"})
    return s


def get(s, path, origin=None):
    c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=10)
    c.request("GET", path, headers={"Origin": origin} if origin else {})
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, dict(r.getheaders()), body


def ws_status(s, origin=None):
    """101 if the WebSocket opens, else the status the device answered."""
    try:
        with connect(f"ws://127.0.0.1:{s.http_port}", origin=origin, compression=None, open_timeout=10):
            return 101
    except InvalidStatus as e:
        return e.response.status_code


class Refused(unittest.TestCase):
    def test_a_foreign_origin_gets_403_over_http_with_a_line_in_the_log(self):
        s = device()
        with s.start(), self.assertLogs(log, "WARNING") as said:
            for path in ("/live/tempo?VALUE", "/live", "/?HOST_INFO"):
                status, headers, _ = get(s, path, FOREIGN)
                self.assertEqual(status, 403, path)
                self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertIn(f"origin refused: {FOREIGN}", said.output[0])

    def test_a_foreign_origin_gets_403_on_the_websocket(self):
        s = device()
        with s.start():
            self.assertEqual(ws_status(s, FOREIGN), 403)

    def test_null_and_a_name_pointing_here_are_refused(self):
        s = device()
        with s.start():
            for origin in ("null", f"http://localhost.evil.example:{s.http_port}", "file://",
                           f"http://rebind.example:{s.http_port}"):
                self.assertEqual(get(s, "/live/tempo?VALUE", origin)[0], 403, origin)
                self.assertEqual(ws_status(s, origin), 403, origin)

    def test_a_refused_origin_is_logged_once_however_often_it_tries(self):
        s = device()
        with s.start(), self.assertLogs(log, "WARNING") as said:
            for _ in range(5):
                get(s, "/live/tempo?VALUE", FOREIGN)
            log.warning("end")
        self.assertEqual(sum("origin refused" in line for line in said.output), 1)

    def test_settings_open_an_origin(self):
        s = device(allowed_origins=("https://Studio.example/",))
        with s.start():
            self.assertEqual(get(s, "/live/tempo?VALUE", "https://studio.example")[0], 200)
            self.assertEqual(ws_status(s, "https://studio.example"), 101)
            self.assertEqual(get(s, "/live/tempo?VALUE", "https://other.example")[0], 403)


class Answered(unittest.TestCase):
    def test_a_client_without_origin_is_answered_as_before(self):
        s = device()
        with s.start():
            status, headers, body = get(s, "/live/tempo?VALUE")
            self.assertEqual((status, body), (200, b'{"VALUE": [120.0]}'))
            self.assertEqual(ws_status(s), 101)

    def test_this_computer_s_pages_are_answered(self):
        s = device()
        with s.start():
            for origin in ("http://localhost:3000", "http://127.0.0.1", "https://[::1]:8443",
                           f"http://127.0.0.1:{s.http_port}"):
                self.assertEqual(get(s, "/live/tempo?VALUE", origin)[0], 200, origin)
                self.assertEqual(ws_status(s, origin), 101, origin)


class Rule(unittest.TestCase):
    def test_the_address_served_is_compared_not_the_host_header(self):
        allowed = getattr(app.server, "origin_allowed", None)
        self.assertIsNotNone(allowed, "no origin rule in app/server.py")
        self.assertTrue(allowed(["http://192.168.1.5:8000"], "192.168.1.5"))
        self.assertTrue(allowed(["http://192.168.1.5"], "::ffff:192.168.1.5"))
        self.assertFalse(allowed(["http://192.168.1.6"], "192.168.1.5"))
        self.assertFalse(allowed(["http://studio.local"], "192.168.1.5"))
        self.assertFalse(allowed(["http://localhost", "http://localhost"], "127.0.0.1"))
        self.assertTrue(allowed(None, None))
        self.assertTrue(allowed([], "127.0.0.1"))

    def test_the_setting_takes_a_list_of_origins(self):
        self.assertEqual(settings.DEFAULTS.get("allowed_origins"), [])
        check = settings.CHECKS["allowed_origins"]
        self.assertEqual(check(["https://Example.org/", "http://studio.local:8080"]),
                         ["https://example.org", "http://studio.local:8080"])
        for bad in ("https://example.org", ["https://example.org/page"], ["null"], [3], ["example.org"]):
            self.assertIsNone(check(bad), bad)


if __name__ == "__main__":
    unittest.main()
