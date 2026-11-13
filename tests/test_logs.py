"""Records of other threads reach Live's log; a network error is one line.

    .venv/bin/python -m unittest discover tests
"""

import logging
import os
import sys
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.logs import Bridge  # noqa: E402


class Logs(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.bridge = Bridge(self.lines.append).install()

    def tearDown(self):
        self.bridge.uninstall()

    def test_a_zeroconf_socket_error_is_one_line(self):
        try:
            raise OSError(49, "Can't assign requested address")
        except OSError:
            logging.getLogger("zeroconf").warning("Error with socket %d (%s)): %s", 30, "('<address>', 5353)",
                                                  "[Errno 49] Can't assign requested address", exc_info=True)
        self.assertEqual(len(self.lines), 1)
        self.assertNotIn("\n", self.lines[0])
        self.assertNotIn("Traceback", self.lines[0])
        self.assertIn("Errno 49", self.lines[0])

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
