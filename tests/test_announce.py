# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The device is announced again when the network addresses change.

Since prism-oscquery 0.5.0 the core's announcer reads the interfaces itself
every 2 s and announces the device again on the new addresses; the vendored
core has its own test for that (tests/test_announce_again.py). What is left
here is this project's side: it counts what the core reports, and it no longer
watches the interfaces itself.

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

from app.server import LiveServer  # noqa: E402


class Announce(unittest.TestCase):
    def server(self):
        return LiveServer("test", queue.SimpleQueue(), http_port=7199, announce=False)

    def test_the_core_s_announcements_are_logged_and_the_new_ones_counted(self):
        s = self.server()
        s.inbox.put(("announced", "test"))
        s.inbox.put(("interfaces", "en0 198.51.100.7 -> 203.0.113.9"))
        s.inbox.put(("announced", "test"))
        s._announce_events()
        self.assertEqual(s.announced, "test")
        self.assertEqual(s.stats["announced_again"], 1)

    def test_an_announcement_that_changes_nothing_is_not_counted(self):
        s = self.server()
        for event in (("announced", "test"), ("withdrawn", "test"), ("error", "no interface")):
            s.inbox.put(event)
        s._announce_events()
        self.assertEqual(s.stats["announced_again"], 0)

    def test_this_project_no_longer_watches_the_interfaces_itself(self):
        """Two watchers would announce the device again twice per change."""
        s = self.server()
        for gone in ("_watch_interfaces", "interfaces_of", "_next_look", "_interfaces"):
            self.assertFalse(hasattr(s, gone), f"{gone} is the core's work since 0.5.0")


if __name__ == "__main__":
    unittest.main()
