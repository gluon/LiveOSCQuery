# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The server frames of the PRISM OSCQuery specification, replayed against LiveServer.

tests/live_frames.py says what is under test and what stands in for Live;
tests/spec/SPEC which frames these are. A frame LiveServer is known to fail is
in tests/spec/known_gaps.json with the reason; any other must pass, or be not
applicable or manual. About 20 seconds, on real sockets on the loopback.

    .venv/bin/python -m unittest tests.test_live_frames
"""

import hashlib
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_frames  # noqa: E402

KNOWN = json.load(open(os.path.join(live_frames.SPEC, "known_gaps.json"), encoding="utf-8"))


class PinnedCopy(unittest.TestCase):
    def test_the_copy_is_what_sha256sums_says(self):
        listed = {}
        with open(os.path.join(live_frames.SPEC, "SHA256SUMS"), encoding="utf-8") as f:
            for line in f.read().splitlines():
                digest, name = line.split("  ", 1)
                listed[name] = digest
        found = {}
        for folder, _, names in os.walk(os.path.join(live_frames.SPEC, "frames")):
            for name in names:
                path = os.path.join(folder, name)
                with open(path, "rb") as f:
                    found[os.path.relpath(path, live_frames.SPEC).replace(os.sep, "/")] = \
                        hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(found, listed)

    def test_every_known_gap_names_a_server_frame_and_says_why(self):
        names = {"server/" + os.path.basename(p)[:-5] for p in live_frames.frames("server")}
        for key, why in KNOWN.items():
            self.assertIn(key, names)
            self.assertGreater(len(why), 40)


class Frames(unittest.TestCase):
    def test_every_server_frame(self):
        for path in live_frames.frames("server"):
            name = "server/" + os.path.basename(path)[:-5]
            with self.subTest(frame=name):
                _, result = live_frames.run(path)
                if name in KNOWN:
                    self.assertEqual(result.status, "fail", f"{name} is listed as failing: {KNOWN[name]}")
                else:
                    self.assertIn(result.status, ("pass", "not applicable", "manual"), str(result))


if __name__ == "__main__":
    unittest.main()
