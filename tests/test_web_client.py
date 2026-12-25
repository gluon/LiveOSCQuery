# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""web/oscquery.js, the OSCQuery client for browsers, against the device:
tests/web_client.mjs, run by Node 22 or later. Skipped without it.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import re
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from prism_oscquery.osc import encode_bundle, encode_message  # noqa: E402

NODE = shutil.which("node")


def node_version():
    if NODE is None:
        return 0
    out = subprocess.run([NODE, "--version"], capture_output=True, text=True).stdout
    return int(re.match(r"v(\d+)", out).group(1)) if out.startswith("v") else 0


@unittest.skipIf(node_version() < 22, "Node 22 or later is needed: its WebSocket is a browser's")
class WebClient(unittest.TestCase):
    def test_against_the_device(self):
        one = [("/a", [0.5]), ("/tempo/x", [3, "four", True, False, "é"]), ("/none", [])]
        samples = [{"hex": encode_message(a, v).hex(), "messages": [[a, v]]} for a, v in one]
        samples.append({"hex": encode_bundle([encode_message(a, v) for a, v in one]).hex(), "messages": [list(m) for m in one]})
        out = subprocess.run([NODE, os.path.join(ROOT, "tests", "web_client.mjs"), sys.executable], input=json.dumps(samples),
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("all passed", out.stdout)


if __name__ == "__main__":
    unittest.main()
