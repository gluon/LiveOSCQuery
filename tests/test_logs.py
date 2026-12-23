# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Records of other threads reach Live's log; a network error is one line.

    .venv/bin/python -m unittest discover tests
"""

import errno
import logging
import os
import sys
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from prism_oscquery.net.mdns_log import GoneAddressFilter, quiet_gone_addresses  # noqa: E402

from app.logs import Bridge  # noqa: E402


# an address gone: 49 on macOS, 99 on Linux, 10049 on Windows
GONE = errno.EADDRNOTAVAIL


class Logs(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.bridge = Bridge(self.lines.append).install()

    def tearDown(self):
        self.bridge.uninstall()

    def test_a_zeroconf_socket_error_is_one_line(self):
        try:
            raise OSError(GONE, "Can't assign requested address")
        except OSError:
            logging.getLogger("zeroconf").warning("Error with socket %d (%s)): %s", 30, "('<address>', 5353)",
                                                  f"[Errno {GONE}] Can't assign requested address", exc_info=True)
        self.assertEqual(len(self.lines), 1)
        self.assertNotIn("\n", self.lines[0])
        self.assertNotIn("Traceback", self.lines[0])
        self.assertIn(f"Errno {GONE}", self.lines[0])

    def test_with_the_core_s_filter_an_address_gone_is_still_one_line(self):
        # since prism-oscquery 0.5.1: the server's announcer puts this filter on the logger zeroconf, which drops
        # the traceback before the Bridge formats the record
        zeroconf = logging.getLogger("zeroconf")
        self.addCleanup(lambda: [zeroconf.removeFilter(f) for f in list(zeroconf.filters)
                                 if isinstance(f, GoneAddressFilter)])
        quiet_gone_addresses()
        try:
            raise OSError(GONE, "Can't assign requested address")
        except OSError:
            zeroconf.warning("Error with socket %d (%s)): %s", 30, "('<address>', 5353)",
                             f"[Errno {GONE}] Can't assign requested address", exc_info=True)
        try:
            raise OSError(errno.ECONNREFUSED, "Connection refused")
        except OSError:
            zeroconf.warning("Error with socket %d", 31, exc_info=True)
        self.assertEqual(len(self.lines), 2)
        gone, other = self.lines
        self.assertNotIn("\n", gone)
        self.assertNotIn("Traceback", gone)
        self.assertIn(f"Errno {GONE}", gone)
        self.assertIn("an address of this machine went away", gone)
        self.assertEqual(other, f"zeroconf WARNING: Error with socket 31 (ConnectionRefusedError: [Errno {errno.ECONNREFUSED}] Connection refused)")

    def test_the_app_s_own_errors_keep_their_traceback(self):
        try:
            raise ValueError("ours")
        except ValueError:
            logging.getLogger("LiveOSCQuery").error("failed", exc_info=True)
        self.assertIn("Traceback", self.lines[0])

    def test_a_record_of_another_thread_waits_for_live_s_thread(self):
        t = threading.Thread(target=lambda: logging.getLogger("prism_oscquery").info("from the server"))
        t.start()
        t.join()
        self.assertEqual(self.lines, [])
        self.bridge.drain()
        self.assertEqual(self.lines, ["prism_oscquery INFO: from the server"])


if __name__ == "__main__":
    unittest.main()
