# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The entry point on a Live whose Python is older than 3.11.

Live 12.0.5 has Python 3.7, and app/ needs 3.11: there, __init__.py writes
one line, in the log and in Live's status bar, without a traceback, and does
not import app/. The entry point is loaded here with a stand-in for Live's
ControlSurface and sys.version_info set to 3.7. The file itself is parsed
as Python 3.7 grammar; it is not run by a real Python 3.7 here.

    .venv/bin/python -m unittest tests.test_python_version
"""

import ast
import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRY = os.path.join(ROOT, "__init__.py")
PACKAGE = "liveoscquery_entry_test"


class ControlSurface:
    """What the entry point uses of Live's ControlSurface."""

    def __init__(self, c_instance):
        self.c_instance = c_instance

    def update_display(self):
        pass

    def disconnect(self):
        pass


class CInstance:
    def __init__(self):
        self.logged, self.shown = [], []

    def log_message(self, message):
        self.logged.append(message)

    def show_message(self, message):
        self.shown.append(message)


def load_entry():
    """__init__.py as a package of its own, Live's modules stood in for."""
    names = ["ableton", "ableton.v2", "ableton.v2.control_surface", "ableton.v2.control_surface.control_surface"]
    stand_ins = {name: types.ModuleType(name) for name in names}
    stand_ins[names[-1]].ControlSurface = ControlSurface
    patcher = mock.patch.dict(sys.modules, stand_ins)
    patcher.start()
    spec = importlib.util.spec_from_file_location(PACKAGE, ENTRY, submodule_search_locations=[ROOT])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, patcher


class OldPython(unittest.TestCase):
    def setUp(self):
        self.entry, patcher = load_entry()
        self.addCleanup(patcher.stop)
        self.addCleanup(lambda: [sys.modules.pop(n) for n in list(sys.modules) if n.startswith(PACKAGE)])

    def test_python_3_7_one_line_no_traceback_app_not_imported(self):
        live = CInstance()
        with mock.patch.object(sys, "version_info", (3, 7, 9, "final", 0)), \
                mock.patch.object(self.entry.importlib, "import_module",
                                  side_effect=AssertionError("app/ imported")) as imported:
            surface = self.entry.create_instance(live)
            surface.update_display()
            self.entry.LiveOSCQuery._reload(surface)          # a reload asked on that Live
        message = "needs Live 12.1 or later, this Live has Python 3.7"
        self.assertEqual(live.logged, ["LiveOSCQuery: " + message] * 2)
        self.assertEqual(live.shown, ["LiveOSCQuery: " + message] * 2)
        self.assertFalse(any("Traceback" in line for line in live.logged))
        imported.assert_not_called()
        self.assertNotIn(PACKAGE + ".app", sys.modules)
        self.assertIsNone(surface.app)

    def test_python_3_11_imports_app(self):
        live = CInstance()
        app = types.SimpleNamespace(create=lambda host: types.SimpleNamespace(tick=lambda: None,
                                                                             disconnect=lambda: None))
        with mock.patch.object(sys, "version_info", (3, 11, 6, "final", 0)), \
                mock.patch.object(self.entry.importlib, "import_module", return_value=app) as imported:
            surface = self.entry.create_instance(live)
        imported.assert_called_once_with(PACKAGE + ".app")
        self.assertRegex(live.logged[0], r"^LiveOSCQuery: load: started in \d+ ms$")
        self.assertEqual(live.shown, [])

    def test_the_entry_point_is_python_3_7_grammar(self):
        with open(ENTRY, encoding="utf-8") as f:
            ast.parse(f.read(), ENTRY, feature_version=(3, 7))


if __name__ == "__main__":
    unittest.main()
