# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The release archive holds what Live needs and nothing else, and runs alone.

    .venv/bin/python -m unittest discover tests
"""

import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import package  # noqa: E402

FOLDER = package.FOLDER + "/"

NEEDED = ["__init__.py", "Open the app.html", "app/__init__.py", "app/main.py", "app/settings.py", "app/lom_table.json",
          "LICENSE.md", "THIRD-PARTY.md", "README.md", "CHANGELOG.md",
          "vendor/prism-oscquery/LICENSE", "vendor/prism-oscquery/src/prism_oscquery/__init__.py",
          "vendor/websockets/LICENSE", "vendor/zeroconf/COPYING", "vendor/ifaddr/LICENSE.txt",
          "vendor/cpython-ctypes/LICENSE.txt",
          "docs/img/how-it-works.png", "docs/img/how-it-works-dark.png"]


PAGES = [f"docs/{n}.md" for n in ("install", "app", "settings", "addresses", "clients", "performance", "limits", "protocol")]


class Selection(unittest.TestCase):
    """On the files committed: what goes in, what never does."""

    def setUp(self):
        self.files = package.files()

    def test_what_live_needs_and_the_licences_are_in(self):
        for path in NEEDED:
            self.assertIn(path, self.files)
        for path in package.git("ls-files", "app").split():
            self.assertIn(path, self.files)

    def test_nothing_of_development_is_in(self):
        tops = {p.split("/")[0] for p in self.files}
        self.assertEqual(tops, {"__init__.py", "Open the app.html", "app", "vendor", "docs", "web", "LICENSE.md", "THIRD-PARTY.md",
                                "README.md", "CHANGELOG.md"})
        self.assertEqual([p for p in self.files if p.startswith("web/")], sorted(package.app_files()),
                         "of web/, the app's files only: not check.html, not README.md")
        docs = [p for p in self.files if p.startswith("docs/")]
        pages = {p for p in docs if p.endswith(".md")}
        self.assertEqual(pages, set(PAGES))
        rest = [p for p in docs if p not in pages]
        self.assertTrue(rest and all(p.startswith("docs/img/") and p.endswith(".png") for p in rest), rest)
        core = {p.split("/")[2] for p in self.files if p.startswith("vendor/prism-oscquery/")}
        self.assertEqual(core, {"src", "LICENSE", "LICENSES", "REUSE.toml"})
        for p in self.files:
            self.assertNotRegex(p, r"(__pycache__|\.pyc$|\.DS_Store|(^|/)\.gitignore$)")

    def test_every_image_the_readme_shows_is_in(self):
        shown = set()
        for page in ["README.md", *PAGES]:
            text = open(os.path.join(package.ROOT, page), encoding="utf-8").read()
            shown |= {os.path.normpath(os.path.join(os.path.dirname(page), src))
                      for src in re.findall(r'(?:src|srcset)="([^"]+)"', text)}
        self.assertTrue(shown)
        self.assertEqual(sorted(shown - set(self.files)), [])
        committed = {p for p in package.git("ls-files", "docs/img").split() if p.endswith(".png")}
        self.assertEqual(committed - set(self.files), set())

    def test_the_rules_refuse_what_is_not_listed(self):
        self.assertEqual(package.selected(["bench/phase1.py", "tools/live.py", "tests/test_model.py",
                                           "docs/DESIGN.md", "PITFALLS.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", ".step", ".command",
                                           "app/__pycache__/main.cpython-311.pyc", "app/sub/x.py",
                                           "vendor/prism-oscquery/tests/test_x.py",
                                           "vendor/prism-oscquery/README.md", "app/main.py",
                                           "docs/diagrams/tree.html", "docs/diagrams/style.css", "docs/schema.md",
                                           "docs/img/tree.png", "docs/img/sub/x.png", "docs/img/notes.txt"]),
                         ["app/main.py", "docs/img/tree.png"])


class Archive(unittest.TestCase):
    """Built from HEAD into a temporary folder."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        if package.changed(package.files()):
            raise unittest.SkipTest("files of the archive changed and not committed: built at HEAD only")
        cls.target, cls.paths = package.build(cls.tmp.name)
        with zipfile.ZipFile(cls.target) as z:
            cls.names = z.namelist()
            z.extractall(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_it_is_named_after_the_version(self):
        self.assertEqual(os.path.basename(self.target), f"LiveOSCQuery-{package.version()}.zip")

    def test_it_unpacks_to_one_folder_holding_exactly_the_selection(self):
        self.assertTrue(all(n.startswith(FOLDER) for n in self.names), self.names[:5])
        self.assertEqual(sorted(n[len(FOLDER):] for n in self.names), package.files())

    def test_the_same_commit_gives_the_same_bytes(self):
        with tempfile.TemporaryDirectory() as other:
            again, _ = package.build(other)
            self.assertEqual(open(again, "rb").read(), open(self.target, "rb").read())

    def test_the_unpacked_app_imports_with_its_own_packages_only(self):
        # -I -S: no site-packages, no PYTHONPATH, no current folder; only the standard library and the archive
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import app, prism_oscquery, zeroconf, websockets, "
                "ifaddr; print(app.settings.VERSION, prism_oscquery.__version__, "
                "all(m.__file__.startswith(sys.argv[1]) for m in (prism_oscquery, zeroconf, websockets, ifaddr)))")
        out = subprocess.run([sys.executable, "-I", "-S", "-c", code, os.path.join(self.tmp.name, package.FOLDER)],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.split(), [package.version(), "0.8.0", "True"])


class Refusal(unittest.TestCase):
    def test_a_change_not_committed_stops_the_build(self):
        saved = package.changed
        package.changed = lambda paths: ["app/main.py"]
        try:
            with tempfile.TemporaryDirectory() as out:
                with self.assertRaises(SystemExit) as e:
                    package.build(out)
                self.assertIn("app/main.py", str(e.exception))
                self.assertEqual(os.listdir(out), [])
        finally:
            package.changed = saved


if __name__ == "__main__":
    unittest.main()
