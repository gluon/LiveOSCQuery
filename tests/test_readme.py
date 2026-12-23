# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The README lists what app/descriptions.py leaves out or calls with defaults.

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

from app import descriptions  # noqa: E402

with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
    README = f.read()


class Readme(unittest.TestCase):
    def test_the_version_shown_is_the_version_of_the_script(self):
        from app import settings
        self.assertEqual(re.findall(r"\bVersion (\d+\.\d+\.\d+)", README), [settings.VERSION])
        self.assertEqual(re.findall(r"^LiveOSCQuery: LiveOSCQuery (\S+)$", README, re.M), [settings.VERSION])

    def test_every_setting_is_documented_with_its_default_and_the_file(self):
        from app import settings
        if os.name == "nt":
            self.assertIn("`%APPDATA%\\LiveOSCQuery\\settings.json`", README)
        else:
            self.assertIn(settings.PATH.replace(os.path.expanduser("~"), "~"), README)
        for key, default in settings.DEFAULTS.items():
            shown = json.dumps(default) if isinstance(default, bool) else default
            self.assertIn(f"| `{key}` | `{shown}` |", README, key)
        for value in settings.NETWORK:
            self.assertIn(f'"{value}"', README, value)

    def test_every_function_not_published_is_listed(self):
        missing = [f"{cls}.{name}" for cls, names in descriptions.RETURN_ONLY.items() for name in names
                   if f"`{name}`" not in README or cls.split(".")[1].replace("Device", "") not in README]
        self.assertEqual(missing, [])

    def test_every_function_with_optional_arguments_is_listed_with_its_default(self):
        for name, default in descriptions.DEFAULTS.items():
            self.assertIn(f"`{name}`", README, name)
            self.assertIn(default, README, name)


if __name__ == "__main__":
    unittest.main()
