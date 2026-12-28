# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The short address of the app (app/shortname.py): the name on the network, and the port a browser asks."""

import http.client
import os
import queue
import socket
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app import settings, shortname, webapp  # noqa: E402
from app.server import host_allowed  # noqa: E402


class Door(unittest.TestCase):
    def setUp(self):
        self.door = shortname.Door(7120, lambda host: host_allowed([host]), port=0)
        self.addCleanup(self.door.close)

    def ask(self, host, method="GET", path="/"):
        c = http.client.HTTPConnection("127.0.0.1", self.door.port, timeout=5)
        self.addCleanup(c.close)
        c.request(method, path, headers={"Host": host})
        r = c.getresponse()
        return r.status, r.getheader("Location"), r.read()

    def test_the_name_alone_leads_to_the_app(self):
        for host in ("myliveset.local", "MyLiveSet.local:80", "192.168.1.20"):
            name = host.split(":")[0]
            self.assertEqual(self.ask(host), (302, f"http://{name}:7120/app/", b""))
        self.assertEqual(self.ask("myliveset.local", path="/anything?a=b")[1], "http://myliveset.local:7120/app/")

    def test_a_name_that_is_not_this_computer_s_is_refused(self):
        self.assertEqual(self.ask("example.org")[:2], (403, None))
        self.assertEqual(self.ask("example.org\\evil.local x")[:2][1] or "", "")

    def test_it_only_answers_get_and_head(self):
        self.assertEqual(self.ask("myliveset.local", "HEAD")[0], 302)
        self.assertEqual(self.ask("myliveset.local", "POST")[0], 405)

    def test_connections_that_say_nothing_hold_nobody_back(self):
        silent = [socket.create_connection(("127.0.0.1", self.door.port)) for _ in range(6)]
        start = time.monotonic()
        self.assertEqual(self.ask("myliveset.local")[0], 302)
        self.assertLess(time.monotonic() - start, 1)
        self.door.close()
        self.assertFalse(self.door._thread.is_alive())
        for s in silent:
            s.close()

    def test_a_port_already_taken(self):
        with self.assertRaises(OSError):
            shortname.Door(7120, bool, port=self.door.port)

    def test_the_port_is_free_again_once_closed(self):
        self.ask("myliveset.local")
        self.door.close()
        shortname.Door(7120, bool, port=self.door.port).close()


class Name(unittest.TestCase):
    """On loopback alone: nothing leaves this machine."""

    def named(self, name):
        inbox = queue.Queue()
        one = shortname.ShortName(inbox)
        self.addCleanup(one.join, 10)
        self.addCleanup(one.close)
        one.announce(name, 80, "localhost")
        return inbox.get(timeout=20)

    def test_two_scripts_of_one_computer_share_it(self):
        name = f"test-{os.getpid()}"
        self.assertEqual(self.named(name), ("announced", name))
        self.assertEqual(self.named(name), ("announced", name))
        import zeroconf
        zc = zeroconf.Zeroconf(interfaces=["127.0.0.1"])
        self.addCleanup(zc.close)
        found = zeroconf.AddressResolverIPv4(f"{name}.local.")
        self.assertTrue(found.request(zc, 3000))
        self.assertEqual(found.parsed_addresses(), ["127.0.0.1"])

    def test_the_name_of_another_computer_is_left_to_it(self):
        import zeroconf
        name = f"other-{os.getpid()}"
        zc = zeroconf.Zeroconf(interfaces=["127.0.0.1"])
        self.addCleanup(zc.close)
        zc.register_service(zeroconf.ServiceInfo(shortname.SERVICE, f"{name}.{shortname.SERVICE}", port=80,
                                                 server=f"{name}.local.", parsed_addresses=["203.0.113.9"]))
        self.assertEqual(self.named(name), ("announced", f"{name}-2"))


class Setting(unittest.TestCase):
    def test_what_it_takes(self):
        for good in ("", "myliveset", "studio-2", "a"):
            self.assertEqual(settings.CHECKS["short_name"](good), good)
        for bad in ("My Set", "a.b", "-a", "a-", "é", "A", "a" * 61, None, 3, "a\n"):
            self.assertIsNone(settings.CHECKS["short_name"](bad), bad)

    def test_the_page_gives_the_short_one_and_the_numbers(self):
        urls = webapp.address_urls(7120, ["10.0.0.2"], "liveoscquery-mac.local.", "http://myliveset.local")
        self.assertEqual(urls, ["http://myliveset.local", "http://10.0.0.2:7120/app/"])


if __name__ == "__main__":
    unittest.main()
