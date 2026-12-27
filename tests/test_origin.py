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

Since 0.3.0 the device serves its app under /app/, through the same check:
a foreign origin gets none of its files (Refused, which fails without the
check). One rule is added: an origin that is the very host and port of the
request's Host header is answered, once that Host is, so that the app
opened by the device's .local name loads its files and opens its WebSocket
(Answered.test_the_app_by_the_device_s_name, which fails without the rule).
The rule takes nothing else: another port, https, another name
(Refused.test_the_host_s_own_origin_and_nothing_near_it).

    .venv/bin/python -m unittest discover tests
"""

import http.client
import os
import queue
import socket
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
from app import settings, webapp  # noqa: E402
from app.server import LiveServer  # noqa: E402

FOREIGN = "https://evil.example"


def device(**options):
    leaves = [("/live/tempo", "Float", False, False, 1, 20.0, 999.0, "", 120.0, None)]
    s = LiveServer("test", queue.SimpleQueue(), http_port=0, osc_port=0, listen="localhost", announce=False,
                   app=webapp.Files(ROOT), **options)
    s._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/live"], "leaves": leaves,
                   "descriptions": {"/live": "Song"}, "changed": "/"})
    return s


def get(s, path, origin=None, host=None):
    c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=10)
    headers = {"Origin": origin} if origin else {}
    if host:
        headers["Host"] = host
    c.request("GET", path, headers=headers)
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


def ws_named(s, host, origin):
    """ws_status() for a WebSocket sent to `host` (its Host header) with this Origin."""
    sock = socket.create_connection(("127.0.0.1", s.http_port), timeout=10)
    try:
        with connect(f"ws://{host}/", sock=sock, origin=origin, compression=None, open_timeout=10,
                     close_timeout=0.1):
            return 101
    except InvalidStatus as e:
        return e.response.status_code
    finally:
        sock.close()


class Refused(unittest.TestCase):
    def test_a_foreign_origin_gets_none_of_the_app(self):
        s = device()
        script = open(os.path.join(ROOT, "web", "oscquery.js"), "rb").read()
        with s.start():
            for path in ("/app/", "/app/oscquery.js", "/app/app.css", "/app"):
                status, headers, body = get(s, path, FOREIGN)
                self.assertEqual(status, 403, path)
                self.assertNotIn("Access-Control-Allow-Origin", headers, path)
                self.assertNotIn(b"export", body)
            self.assertEqual(get(s, "/app/oscquery.js")[2], script, "the same file to a native client")

    def test_the_host_s_own_origin_and_nothing_near_it(self):
        s = device()
        with s.start():
            port = s.http_port
            host = f"studio.local:{port}"
            for origin in (f"http://studio.local:{port + 1}", f"https://studio.local:{port}",
                           f"http://other.local:{port}", "http://studio.local", f"http://studio.local.:{port}x",
                           f"http://studio.local:{port}/app/", "null"):
                self.assertEqual(get(s, "/app/oscquery.js", origin, host)[0], 403, origin)
                self.assertEqual(ws_named(s, host, origin), 403, origin)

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

    def test_the_app_by_the_device_s_name(self):
        """The app opened at http://studio.local:<port>/app/: its module scripts and its
        WebSocket carry that origin, the Host header that name."""
        s = device()
        with s.start():
            port = s.http_port
            for host, origin in ((f"studio.local:{port}", f"http://studio.local:{port}"),
                                 (f"Studio.Local:{port}", f"http://studio.local:{port}"),
                                 ("studio.local", "http://studio.local"),
                                 ("studio.local:80", "http://studio.local")):
                for path in ("/app/oscquery.js", "/app/", "/live/tempo?VALUE"):
                    self.assertEqual(get(s, path, origin, host)[0], 200, (host, path))
                self.assertEqual(ws_named(s, host, origin), 101, host)

    def test_this_computer_s_pages_are_answered(self):
        s = device()
        with s.start():
            for origin in ("http://localhost:3000", "http://127.0.0.1", "https://[::1]:8443",
                           f"http://127.0.0.1:{s.http_port}"):
                self.assertEqual(get(s, "/live/tempo?VALUE", origin)[0], 200, origin)
                self.assertEqual(ws_status(s, origin), 101, origin)

    def test_an_app_installed_on_an_iphone(self):
        """Capacitor's origin on iOS, and nothing near it. On Android it is a localhost, answered above."""
        s = device()
        with s.start():
            for path in ("/live/tempo?VALUE", "/?HOST_INFO"):
                status, headers, _ = get(s, path, "capacitor://localhost")
                self.assertEqual((status, headers["Access-Control-Allow-Origin"]), (200, "*"), path)
            self.assertEqual(ws_status(s, "capacitor://localhost"), 101)
            for origin in ("capacitor://evil.example", "capacitor://localhost.evil.example",
                           "capacitor://localhost:80", "ionic://localhost", "capacitor://"):
                self.assertEqual(get(s, "/live/tempo?VALUE", origin)[0], 403, origin)
                self.assertEqual(ws_status(s, origin), 403, origin)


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
        self.assertTrue(allowed(["http://studio.local:7120"], "192.168.1.5", (), "studio.local:7120"))
        self.assertTrue(allowed(["http://studio.local"], "192.168.1.5", (), "Studio.Local."))
        self.assertFalse(allowed(["http://studio.local:7120"], "192.168.1.5"), "no Host given: no rule")
        self.assertFalse(allowed(["http://studio.local:7121"], "192.168.1.5", (), "studio.local:7120"))
        self.assertFalse(allowed(["https://studio.local:7120"], "192.168.1.5", (), "studio.local:7120"))

    def test_the_setting_takes_a_list_of_origins(self):
        self.assertEqual(settings.DEFAULTS.get("allowed_origins"), [])
        check = settings.CHECKS["allowed_origins"]
        self.assertEqual(check(["https://Example.org/", "http://studio.local:8080"]),
                         ["https://example.org", "http://studio.local:8080"])
        for bad in ("https://example.org", ["https://example.org/page"], ["null"], [3], ["example.org"]):
            self.assertIsNone(check(bad), bad)


if __name__ == "__main__":
    unittest.main()
