# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The README and its pages in docs/ say what the script does: the version, the
settings, what app/descriptions.py leaves out or calls with defaults. Their links
lead to a file and a heading that exist, and the README stays short.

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

PAGES = ["README.md"] + [f"docs/{n}.md" for n in (
    "install", "app", "settings", "addresses", "clients", "performance", "limits", "protocol")]


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


README = "\n".join(read(page) for page in PAGES)


def anchors(text):
    """The anchors GitHub gives the headings of a page."""
    text = re.sub(r"^ *```.*?^ *```", "", text, flags=re.M | re.S)
    found = set()
    for title in re.findall(r"^#{1,6} (.+)$", text, re.M):
        slug = re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-")
        n, name = 0, slug
        while name in found:
            n += 1
            name = f"{slug}-{n}"
        found.add(name)
    return found


class Readme(unittest.TestCase):
    def test_the_readme_stays_short(self):
        self.assertLess(len(read("README.md").splitlines()), 160, "details go in a page of docs/")

    def test_every_link_leads_to_a_file_and_a_heading(self):
        wrong = []
        for page in PAGES + ["CONTRIBUTING.md", "THIRD-PARTY.md", "examples/README.md", "docs/schema.md"]:
            for link in re.findall(r"\]\(([^)\s]+)\)", read(page)):
                if re.match(r"[a-z]+:", link):
                    continue
                path, _, heading = link.partition("#")
                target = os.path.normpath(os.path.join(os.path.dirname(page), path)) if path else page
                if not os.path.exists(os.path.join(ROOT, target)):
                    wrong.append(f"{page}: {link}")
                elif heading and target.endswith(".md") and heading not in anchors(read(target)):
                    wrong.append(f"{page}: {link}, no such heading")
        self.assertEqual(wrong, [])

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
