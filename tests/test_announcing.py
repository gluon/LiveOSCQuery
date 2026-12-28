# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Two addresses of this computer on one network: the device is announced on both (app/announcing.py)."""

import os
import queue
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app.announcing import DeviceName  # noqa: E402


@unittest.skipUnless(sys.platform.startswith("linux"), "127.0.0.2 is an address of this machine on Linux only")
class TwoAddresses(unittest.TestCase):
    def announced(self, name, port=7120, addresses=("127.0.0.1", "127.0.0.2")):
        inbox = queue.Queue()
        one = DeviceName(inbox, interfaces_of=lambda: {a: [a] for a in addresses})
        self.addCleanup(one.join, 10)
        self.addCleanup(one.close)
        one.announce(name, port)
        return inbox.get(timeout=30)

    def test_the_second_does_not_take_the_first_for_another_device(self):
        for i in range(4):                      # refused 7 times in 8 before
            name = f"Two-{os.getpid()}-{i}"
            self.assertEqual(self.announced(name), ("announced", name))

    def test_who_holds_a_name(self):
        """The same device by another address, or another one: by its port, its host or its address."""
        import zeroconf as z
        service, name = "_oscjson._tcp.local.", f"Held-{os.getpid()}"

        def info(name, port=7120, server="this-mac.local.", address="127.0.0.1"):
            return z.ServiceInfo(service, f"{name}.{service}", port=port, server=server, parsed_addresses=[address])
        here = {"127.0.0.1", "127.0.0.2"}
        for i, (held, ours) in enumerate((({}, True), ({"address": "127.0.0.2"}, True), ({"port": 7300}, False),
                                          ({"server": "other-mac.local."}, False), ({"address": "203.0.113.9"}, False))):
            holder, asker = z.Zeroconf(interfaces=["127.0.0.1"]), z.Zeroconf(interfaces=["127.0.0.1"])
            self.addCleanup(holder.close)
            self.addCleanup(asker.close)
            holder.register_service(info(f"{name}-{i}", **held))
            self.assertEqual(DeviceName._ours(z, asker, info(f"{name}-{i}"), here), ours, held)


if __name__ == "__main__":
    unittest.main()
