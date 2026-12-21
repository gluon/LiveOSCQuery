# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The arguments of Live's functions, read from their Boost.Python
signatures by app/introspect.py, as app/lom_table.json holds them.

Live 12.4.16 qualifies the classes in its signatures, (Device.Device)device
where 12.4.6 wrote (Device)device. An argument the parser does not read is
not an error: it is left out, and a function that takes a Live object looks
like one that takes nothing, or only its numbers.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app.introspect import parse_signature  # noqa: E402

with open(os.path.join(ROOT, "app", "lom_table.json"), encoding="utf-8") as f:
    TABLE = json.load(f)["classes"]

# every "(type)name" of a signature's arguments, whatever the type is written with
_ANY_PARAM = re.compile(r"\(([^()\s]+)\)\s*\w+")


def as_json(parsed):
    return json.loads(json.dumps(parsed))


class Signatures(unittest.TestCase):
    def test_a_qualified_class_is_read_as_an_argument(self):
        parsed = parse_signature("move_device( (Song)arg1, (Device.Device)device, (LomObject.LomObject)target, "
                                 "(int)target_position) -> int :")
        self.assertEqual([t for t, _, _ in parsed["required"]], ["Device.Device", "LomObject.LomObject", "int"])

    def test_the_object_a_function_belongs_to_is_not_taken_for_an_argument(self):
        parsed = parse_signature("select_device( (Song.View)arg1, (Device.Device)arg2 "
                                 "[, (bool)ShouldAppointDevice=True]) -> None :")
        self.assertEqual(parsed["required"], [("Device.Device", "arg2", None)])
        self.assertEqual(parsed["optional"], [("bool", "ShouldAppointDevice", "True")])

    def test_every_argument_of_every_function_of_the_table_is_read(self):
        missed = []
        for cls, entry in TABLE.items():
            for name, info in entry["functions"].items():
                params = info.get("parameters")
                if params is None:
                    continue
                written = len(_ANY_PARAM.findall(info["signature"].split("->")[0]))
                if written != 1 + len(params["required"]) + len(params["optional"]):
                    missed.append(f"{cls}.{name}")
        self.assertEqual(missed, [])

    def test_the_table_holds_what_the_parser_reads_from_its_signatures(self):
        differ = [f"{cls}.{name}" for cls, entry in TABLE.items() for name, info in entry["functions"].items()
                  if info.get("parameters") != as_json(parse_signature(info["signature"]))]
        self.assertEqual(differ, [])


if __name__ == "__main__":
    unittest.main()
