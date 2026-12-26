# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Which Host headers the device answers.

A page served under a domain name that leads to this computer, on the
device's port, is of the same origin as the device: its browser sends no
Origin with a GET, so up to 0.1.3 it passed for a native client and read
the set over HTTP (its WebSocket, which carries an Origin, was refused).
Since 0.1.4 the Host header is checked too, on HTTP and on the WebSocket:
no Host, an IP address, localhost, a name in .local, this machine's name or
a host of allowed_origins is answered, port, case and final dot aside; any
other is answered 403 with a line in the log. The HTTP tests of Refused fail
on 0.1.3.

Since 0.3.0 the app under /app/ goes through the same check, and the Host
is checked before the Origin: an origin equal to the Host is answered once
that Host is (tests/test_origin.py). A page under a foreign name sends that
very origin, and still fails at Host, on HTTP and on the WebSocket
(Refused.test_a_foreign_host_gets_none_of_the_app,
test_a_foreign_host_with_its_own_origin: both fail without the Host check).

    .venv/bin/python -m unittest tests.test_host
"""

import http.client
import os
import queue
import socket
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from websockets.exceptions import InvalidStatus  # noqa: E402
from websockets.sync.client import connect  # noqa: E402

from prism_oscquery.net.host import log  # noqa: E402

import app.server  # noqa: E402
from app import webapp  # noqa: E402
from app.server import LiveServer  # noqa: E402

FOREIGN = "evil.example"
MACHINE = "Studio-PC.lan"           # socket.gethostname() in these tests


def device(**options):
    leaves = [("/live/tempo", "Float", False, False, 1, 20.0, 999.0, "", 120.0, None)]
    s = LiveServer("test", queue.SimpleQueue(), http_port=0, osc_port=0, listen="localhost", announce=False,
                   app=webapp.Files(ROOT), **options)
    s._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/live"], "leaves": leaves,
                   "descriptions": {"/live": "Song"}, "changed": "/"})
    return s


def get(s, path, *hosts, origin=None):
    """GET with these Host headers, as given; none at all when none is given."""
    c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=10)
    c.putrequest("GET", path, skip_host=True, skip_accept_encoding=True)
    for host in hosts:
        c.putheader("Host", host)
    if origin:
        c.putheader("Origin", origin)
    c.endheaders()
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, body


def ws_status(s, host, origin=None):
    """101 if a WebSocket with this Host opens, else the status answered. The
    socket is connected to the device; the host is only what the URI names."""
    sock = socket.create_connection(("127.0.0.1", s.http_port), timeout=10)
    try:
        with connect(f"ws://{host}/", sock=sock, origin=origin, compression=None, open_timeout=10,
                     close_timeout=0.1):
            return 101
    except InvalidStatus as e:
        return e.response.status_code
    finally:
        sock.close()


class Machine(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("socket.gethostname", return_value=MACHINE)
        patcher.start()
        self.addCleanup(patcher.stop)


class Refused(Machine):
    def test_a_foreign_host_gets_403_over_http_with_a_line_in_the_log(self):
        s = device()
        with s.start(), self.assertLogs(log, "WARNING") as said:
            for path in ("/live/tempo?VALUE", "/live", "/?HOST_INFO", "/"):
                status, body = get(s, path, f"{FOREIGN}:{s.http_port}")
                self.assertEqual(status, 403, path)
                self.assertNotIn(b"120", body)
        self.assertIn(f"host refused: {FOREIGN}:{s.http_port}, HTTP /live/tempo?VALUE from 127.0.0.1",
                      said.output[0])

    def test_a_foreign_host_gets_none_of_the_app(self):
        s = device()
        with s.start():
            for path in ("/app/", "/app/oscquery.js", "/app/app.css", "/app"):
                status, body = get(s, path, f"{FOREIGN}:{s.http_port}")
                self.assertEqual(status, 403, path)
                self.assertNotIn(b"export", body)
                self.assertNotIn(b"<html", body)

    def test_a_foreign_host_with_its_own_origin(self):
        """A page at http://evil.example:<port>/ sends Host and Origin of that name: the
        origin equals the Host, and the Host is refused first."""
        s = device()
        with s.start(), self.assertLogs(log, "WARNING") as said:
            host, origin = f"{FOREIGN}:{s.http_port}", f"http://{FOREIGN}:{s.http_port}"
            for path in ("/app/oscquery.js", "/live/tempo?VALUE", "/?HOST_INFO"):
                self.assertEqual(get(s, path, host, origin=origin)[0], 403, path)
            self.assertEqual(ws_status(s, host, origin), 403)
        self.assertTrue(all("host refused" in line for line in said.output), said.output)

    def test_evil_example_7120_gets_403(self):
        s = device()
        with s.start():
            self.assertEqual(get(s, "/live/tempo?VALUE", f"{FOREIGN}:7120")[0], 403)

    def test_a_foreign_host_gets_403_on_the_websocket(self):
        s = device()
        with s.start():
            self.assertEqual(ws_status(s, f"{FOREIGN}:{s.http_port}"), 403)

    def test_names_that_look_local_are_refused(self):
        s = device()
        with s.start():
            for host in ("localhost.evil.example", "evil.example.", "127.0.0.1.evil.example",
                         "local", "studio-pc.evil.example", "studio.local.evil.example", "evil.example:x",
                         "[::1", "::1]"):
                self.assertEqual(get(s, "/live/tempo?VALUE", host)[0], 403, host)
            self.assertEqual(ws_status(s, "rebind.example"), 403)

    def test_two_host_headers_are_refused(self):
        s = device()
        with s.start():
            self.assertEqual(get(s, "/live/tempo?VALUE", "127.0.0.1", FOREIGN)[0], 403)

    def test_a_refused_host_is_logged_once_a_minute(self):
        s = device()
        with s.start(), self.assertLogs(log, "WARNING") as said:
            for _ in range(5):
                self.assertEqual(get(s, "/live/tempo?VALUE", FOREIGN)[0], 403)
            log.warning("end")
        self.assertEqual(len([line for line in said.output if "host refused" in line]), 1)


class Answered(Machine):
    def assert_answered(self, s, host):
        status, body = get(s, "/?HOST_INFO", host)     # answered without reading Live
        self.assertEqual(status, 200, host)
        self.assertIn(b'"NAME": "test"', body)
        self.assertEqual(ws_status(s, host), 101, host)

    def test_no_host_and_a_value_read(self):
        s = device()
        with s.start():
            self.assertEqual(get(s, "/live/tempo?VALUE"), (200, b'{"VALUE": [120.0]}'))
            self.assertEqual(get(s, "/live/tempo?VALUE", "127.0.0.1"), (200, b'{"VALUE": [120.0]}'))

    def test_an_ip_address(self):
        s = device()
        with s.start():
            for host in (f"127.0.0.1:{s.http_port}", "192.0.2.5", "192.0.2.5:7120"):
                self.assert_answered(s, host)

    def test_an_ipv6_address_in_brackets(self):
        s = device()
        with s.start():
            for host in (f"[::1]:{s.http_port}", "[::1]", "[2001:db8::7]:7120", "[fe80::1%25en0]:7120"):
                self.assert_answered(s, host)

    def test_localhost(self):
        s = device()
        with s.start():
            for host in (f"localhost:{s.http_port}", "LocalHost", "localhost."):
                self.assert_answered(s, host)

    def test_a_name_in_dot_local(self):
        s = device()
        with s.start():
            for host in ("liveoscquery-studio.local:7120", "Studio.Local", "studio.local."):
                self.assert_answered(s, host)

    def test_this_machine_s_name(self):
        s = device()
        with s.start():
            for host in ("studio-pc.lan:7120", "Studio-PC", "STUDIO-PC.LAN."):
                self.assert_answered(s, host)

    def test_a_host_of_allowed_origins(self):
        s = device(allowed_origins=["https://studio.example", "http://desk.example:8080"])
        with s.start():
            for host in ("studio.example:7120", "Studio.Example.", "desk.example"):
                self.assert_answered(s, host)
            self.assertEqual(get(s, "/live/tempo?VALUE", "other.example")[0], 403)

    def test_a_page_of_this_computer_with_its_origin(self):
        """A page at http://localhost:3000 reading the device: Origin and Host both local."""
        s = device()
        with s.start():
            c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=10)
            c.request("GET", "/live/tempo?VALUE", headers={"Host": f"localhost:{s.http_port}",
                                                           "Origin": "http://localhost:3000"})
            r = c.getresponse()
            self.assertEqual((r.status, r.read()), (200, b'{"VALUE": [120.0]}'))
            c.close()


class Rule(Machine):
    def test_host_allowed(self):
        allowed = app.server.host_allowed
        for hosts in (None, [], [""], ["127.0.0.1:7120"], ["[::1]:7120"], ["::1"], ["localhost"],
                      ["x.local."], ["studio-pc"], ["Studio-PC.lan:80"]):
            self.assertTrue(allowed(hosts), hosts)
        for hosts in (["evil.example:7120"], ["evil.example."], ["a", "b"], ["[::1"], ["host:port"],
                      ["studio-pc.example"]):
            self.assertFalse(allowed(hosts), hosts)
        self.assertTrue(allowed(["studio.example"], frozenset({"studio.example"})))

    def test_the_hosts_of_allowed_origins(self):
        s = device(allowed_origins=["https://Studio.Example", "http://desk.example:8080", "null"])
        self.assertEqual(s.allowed_hosts, {"studio.example", "desk.example"})


if __name__ == "__main__":
    unittest.main()
