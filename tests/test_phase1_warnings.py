# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Criterion 8 of bench/phase1.py, "no freeze and no exception", outside Live:
a WebSocket of the bench's own clients lost without a closing frame (1006) is
left out (Julien Bayle, 2026-12-21, docs/decisions.md); every other error
line still counts, the same 1006 from another client included.
"""

import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

_spec = importlib.util.spec_from_file_location("phase1", os.path.join(ROOT, "bench", "phase1.py"))
phase1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(phase1)

PREFIX = "2026-12-21T10:00:00.000000: info: RemoteScriptMessage: LiveOSCQuery: "
OWN = PREFIX + "prism_oscquery WARNING: WebSocket 127.0.0.1:50001 lost without a closing frame (1006)"
OTHER = PREFIX + "prism_oscquery WARNING: WebSocket 127.0.0.1:50999 lost without a closing frame (1006)"
CLOSED = PREFIX + "prism_oscquery WARNING: WebSocket 127.0.0.1:50001 closed by the device: 1011 answered nothing for 15 s"
TRACE = PREFIX + "Traceback (most recent call last):"
PLAIN = PREFIX + "prism_oscquery INFO: client 127.0.0.1:50001 connected"


class ProblemLines(unittest.TestCase):

    def test_the_benchs_own_1006_is_left_out(self):
        counted, left_out = phase1.problem_lines([PLAIN, OWN], {"127.0.0.1:50001"})
        self.assertEqual(counted, [])
        self.assertEqual(left_out, [OWN])

    def test_a_1006_from_another_client_counts(self):
        counted, left_out = phase1.problem_lines([OWN, OTHER], {"127.0.0.1:50001"})
        self.assertEqual(counted, [OTHER])
        self.assertEqual(left_out, [OWN])

    def test_other_warnings_and_tracebacks_count_whoever_the_client(self):
        counted, left_out = phase1.problem_lines([CLOSED, TRACE, PLAIN], {"127.0.0.1:50001"})
        self.assertEqual(counted, [CLOSED, TRACE])
        self.assertEqual(left_out, [])

    def test_with_no_endpoint_known_every_1006_counts(self):
        counted, left_out = phase1.problem_lines([OWN], set())
        self.assertEqual(counted, [OWN])
        self.assertEqual(left_out, [])


if __name__ == "__main__":
    unittest.main()
