"""The device is announced again when the network addresses change.

    .venv/bin/python -m unittest discover tests
"""

import os
import queue
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app.server import INTERFACES_EVERY, LiveServer  # noqa: E402


class Announcer:
    def __init__(self):
        self.calls = []

    def announce(self, name, port, interface=""):
        self.calls.append((name, port, interface))


class Announce(unittest.TestCase):
    def test_a_change_of_addresses_announces_again_and_nothing_else_does(self):
        s = LiveServer("test", queue.SimpleQueue(), http_port=7199, announce=False)
        s._announcer = Announcer()
        addresses = {"en0": ["198.51.100.7"]}
        s.interfaces_of = lambda: dict(addresses)
        now = 100.0
        s._watch_interfaces(now)                    # first reading: nothing to compare with
        now += INTERFACES_EVERY
        s._watch_interfaces(now)                    # unchanged
        self.assertEqual(s._announcer.calls, [])
        addresses["en0"] = ["203.0.113.9"]          # another network
        s._watch_interfaces(now + 1)                # read at most every INTERFACES_EVERY seconds
        self.assertEqual(s._announcer.calls, [])
        now += INTERFACES_EVERY
        s._watch_interfaces(now)
        self.assertEqual(s._announcer.calls, [("test", 7199, "")])
        now += INTERFACES_EVERY
        s._watch_interfaces(now)
        self.assertEqual(len(s._announcer.calls), 1)
        self.assertEqual(s.stats["announced_again"], 1)


if __name__ == "__main__":
    unittest.main()
