# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A device parameter's text (docs/decisions.md, 2026-12-24): value_text,
the value as Live shows it ("1.20 kHz"), follows the value; value_items,
the names of its values, on quantized parameters only. Both read on demand,
never with the tree.

On tools/fake_set.py's set (tests/device.py): the first device of the first
track has "Device On" (quantized: Off, On), "Frequency" (continuous, shown
in Hz or kHz) and "Filter Type" (quantized: Low, High, Band, Notch).

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from device import Device  # noqa: E402

P = "/live/tracks/0/devices/0/parameters"


def values_of(got, address):
    return [v[0] for a, v in got if a == address]


class Text(unittest.TestCase):
    def setUp(self):
        self.d = Device()
        self.frequency = self.d.song.tracks[0].devices[0].parameters[1]

    def test_the_value_as_live_shows_it(self):
        self.assertEqual(self.d.value(f"{P}/1/value_text"), "1.00 kHz")
        self.assertEqual(self.d.value(f"{P}/0/value_text"), "On")
        self.assertEqual(self.d.value(f"{P}/2/value_text"), "High")
        self.frequency.value = 440.0
        self.assertEqual(self.d.value(f"{P}/1/value_text"), "440 Hz")

    def test_it_follows_the_value(self):
        self.d.connect("c")
        self.d.listen("c", f"{P}/1/value_text")
        self.assertEqual(self.frequency.listeners("value"), 1, "the value's own listener")
        self.d.take("c")
        self.frequency.value = 1200.0
        self.d.settle()
        self.assertEqual(values_of(self.d.take("c"), f"{P}/1/value_text"), ["1.20 kHz"])
        self.d.listen("c", f"{P}/1/value")
        self.assertEqual(self.frequency.listeners("value"), 2, "one for each leaf, both on Live's value")
        self.d.listen("c", f"{P}/1/value_text", f"{P}/1/value", command="IGNORE")
        self.assertEqual(self.frequency.listeners("value"), 0)

    def test_read_only(self):
        self.d.connect("w")
        self.d.send("w", f"{P}/1/value_text", "2 kHz")
        self.assertEqual(self.frequency.value, 1000.0)
        self.assertEqual(self.d.get(f"{P}/1")["CONTENTS"]["value_text"]["ACCESS"], 1)


class Items(unittest.TestCase):
    def setUp(self):
        self.d = Device()

    def test_the_names_of_a_quantized_parameter(self):
        self.assertEqual(json.loads(self.d.value(f"{P}/2/value_items")), ["Low", "High", "Band", "Notch"])
        self.assertEqual(json.loads(self.d.value(f"{P}/0/value_items")), ["Off", "On"])

    def test_a_continuous_parameter_has_none(self):
        """Live raises on value_items when is_quantized is false: no leaf."""
        self.assertNotIn(f"{P}/1/value_items", self.d.server.core.leaves)
        self.assertIn(f"{P}/1/value_text", self.d.server.core.leaves)


class OnDemand(unittest.TestCase):
    def test_never_read_with_the_tree(self):
        d = Device()
        for path in (f"{P}/1", "/live/tracks/0", "/"):
            fresh = d.server._not_fresh(path)
            self.assertFalse([a for a in fresh if a.endswith(("/value_text", "/value_items"))], path)
        d.value(f"{P}/1/value_text")
        leaf = d.get(f"{P}/1")["CONTENTS"]["value_text"]
        self.assertNotIn("VALUE", leaf)
        self.assertEqual(leaf["TYPE"], "s")


if __name__ == "__main__":
    unittest.main()
