# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The functions of app/lom_table.json, as the adapter publishes them.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app import descriptions, lom  # noqa: E402

with open(os.path.join(ROOT, "app", "lom_table.json"), encoding="utf-8") as f:
    TABLE = json.load(f)["classes"]


def published():
    """(class, function, info, number of required arguments) of every function the adapter may publish."""
    for cls, entry in TABLE.items():
        if cls in descriptions.NOT_FROM_THE_SONG:
            continue
        for name, info in entry["functions"].items():
            shape = lom.function_shape(info)
            if not isinstance(shape, str) and not descriptions.return_only(cls, name):
                yield cls, name, info, shape[1]


class Functions(unittest.TestCase):
    def test_every_function_with_required_arguments_has_a_description_written_here(self):
        missing = [f"{cls}.{name}" for cls, name, info, required in published()
                   if required and not descriptions.describe(cls, name)]
        self.assertEqual(missing, [])

    def test_no_description_is_a_live_docstring(self):
        live_texts = set()
        for entry in TABLE.values():
            for info in list(entry["functions"].values()) + list(entry["properties"].values()):
                for text in (info.get("doc"), info.get("signature")):
                    if text:
                        live_texts.add(text.strip())
                        live_texts.add(text.strip().split("\n")[0])
        ours = set(descriptions.DESCRIPTIONS.values())
        self.assertEqual(ours & live_texts, set())

    def test_every_description_and_default_names_a_function_of_the_table(self):
        names = {name for entry in TABLE.values() for name in entry["functions"]}
        self.assertEqual(set(descriptions.DESCRIPTIONS) - names, set())
        self.assertEqual(set(descriptions.DEFAULTS) - names, set())
        for cls, functions in descriptions.RETURN_ONLY.items():
            self.assertEqual(functions - set(TABLE[cls]["functions"]), set(), cls)

    def test_return_only_functions_return_a_value(self):
        for cls, functions in descriptions.RETURN_ONLY.items():
            for name in functions:
                params = TABLE[cls]["functions"][name]["parameters"]
                self.assertNotEqual(params["returns"], "None", f"{cls}.{name}")

    def test_every_published_function_with_optional_arguments_states_live_s_default(self):
        missing = sorted({name for cls, name, info, _ in published()
                          if info["parameters"]["optional"] and name not in descriptions.DEFAULTS})
        self.assertEqual(missing, [])

    def test_no_relation_of_the_table_leads_to_the_classes_left_out(self):
        reached = set()
        for entry in TABLE.values():
            for kinds in entry.get("read", {}).values():
                for kind in kinds:
                    if kind.startswith(("child:", "list:")):
                        reached.add(kind.split(":", 1)[1])
        self.assertEqual(reached & descriptions.NOT_FROM_THE_SONG, set())

    def test_the_count_of_the_decision(self):
        """40 functions with required arguments on the classes read on instances, in the table built
        in Live 12.4.16 on 2026-11-19; the count moves with the classes the set holds (docs/decisions.md).
        46 since 0.2.0: a Live object is given by its address (select_device, duplicate_clip_to,
        delete_clip, clear_envelope, create_automation_envelope, select_envelope_parameter)."""
        read = {cls for cls, entry in TABLE.items() if entry["instances_read"]}
        pairs = [(cls, name) for cls, name, info, required in published() if required and cls in read]
        self.assertEqual(len(pairs), 46)


if __name__ == "__main__":
    unittest.main()
