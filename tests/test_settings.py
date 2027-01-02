# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The settings file and the version: read without Live.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app import settings  # noqa: E402


class Read(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "settings.json")

    def tearDown(self):
        self.dir.cleanup()

    def given(self, value):
        if not isinstance(value, bytes):
            value = (value if isinstance(value, str) else json.dumps(value)).encode("utf-8")
        with open(self.path, "wb") as f:
            f.write(value)
        return settings.read(self.path)

    def test_no_file_gives_the_defaults_and_says_so(self):
        found, notes = settings.read(self.path)
        self.assertEqual(found, settings.DEFAULTS)
        self.assertEqual(notes, [f"settings: no file at {settings.shown(self.path)}, defaults used"])

    def test_each_key_is_read(self):
        found, notes = self.given({"name": "Studio A", "http_port": 7220, "osc_port": 7221,
                                   "network": "this machine", "track_guid": False,
                                   "allowed_origins": ["https://studio.example"], "app": False, "short_name": "myliveset"})
        self.assertEqual(found, {"name": "Studio A", "http_port": 7220, "osc_port": 7221,
                                 "network": "this machine", "track_guid": False,
                                 "allowed_origins": ["https://studio.example"], "app": False, "short_name": "myliveset"})
        self.assertEqual(len(notes), 1)
        self.assertIn("name 'Studio A'", notes[0])

    def test_a_key_left_out_keeps_its_default(self):
        found, _ = self.given({"http_port": 7300})
        self.assertEqual(found, dict(settings.DEFAULTS, http_port=7300))

    def test_an_empty_object_changes_nothing(self):
        found, notes = self.given({})
        self.assertEqual(found, settings.DEFAULTS)
        self.assertIn("nothing changed from the defaults", notes[-1])

    def test_a_file_that_is_not_json_gives_the_defaults(self):
        found, notes = self.given('{"name": "x",')
        self.assertEqual(found, settings.DEFAULTS)
        self.assertIn("is not JSON", notes[0])

    def test_what_windows_editors_save(self):
        for encoding in ("utf-8-sig", "utf-16"):
            found, notes = self.given('{"name": "Été"}'.encode(encoding))
            self.assertEqual(found["name"], "Été", encoding)
        found, notes = self.given('{"name": "Été"}'.encode("cp1252"))
        self.assertEqual(found, settings.DEFAULTS)
        self.assertIn("not saved as UTF-8", notes[0])

    def test_a_file_that_holds_no_object_gives_the_defaults(self):
        found, notes = self.given([1, 2])
        self.assertEqual(found, settings.DEFAULTS)
        self.assertIn("no JSON object", notes[0])

    def test_an_unknown_key_is_ignored_and_said(self):
        found, notes = self.given({"port": 7300, "name": "B"})
        self.assertEqual(found, dict(settings.DEFAULTS, name="B"))
        self.assertTrue(any("unknown key 'port'" in n for n in notes), notes)

    def test_invalid_values_keep_their_defaults_one_by_one(self):
        cases = {"name": ["", "  ", "a.b", "x" * 64, 7], "http_port": [80, 70000, "7120", 7120.0, True],
                 "osc_port": [0, None], "network": ["local", "", None, "localhost"],
                 "track_guid": [0, 1, "true", None]}
        for key, values in cases.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    found, notes = self.given({key: value})
                    self.assertEqual(found[key], settings.DEFAULTS[key])
                    self.assertTrue(any(n.startswith(f"settings: {key} = ") for n in notes), notes)

    def test_one_invalid_value_does_not_spoil_the_others(self):
        found, _ = self.given({"name": "C", "http_port": 1})
        self.assertEqual(found["name"], "C")
        self.assertEqual(found["http_port"], settings.DEFAULTS["http_port"])

    def test_the_two_ports_cannot_be_the_same(self):
        found, notes = self.given({"http_port": 7400, "osc_port": 7400})
        self.assertEqual((found["http_port"], found["osc_port"]), (7120, 7121))
        self.assertTrue(any("both 7400" in n for n in notes), notes)

    def test_the_log_writes_the_home_folder_as_a_tilde(self):
        home = os.path.expanduser("~")
        self.assertEqual(settings.shown(os.path.join(home, "a", "b.json")), os.path.join("~", "a", "b.json"))
        self.assertEqual(settings.shown("/etc/b.json"), "/etc/b.json")
        self.assertEqual(settings.shown(home + "x/b.json"), home + "x/b.json")
        _, notes = settings.read(os.path.join(home, "no-such-dir-liveoscquery", "settings.json"))
        self.assertNotIn(home + os.sep, notes[0])

    def test_a_name_of_63_bytes_is_kept(self):
        found, _ = self.given({"name": "x" * 63})
        self.assertEqual(found["name"], "x" * 63)


class Options(unittest.TestCase):
    def test_network_all_listens_everywhere(self):
        self.assertEqual(settings.options(settings.DEFAULTS),
                         {"name": "LiveOSCQuery", "http_port": 7120, "osc_port": 7121, "listen": "",
                          "track_guid": True, "allowed_origins": (), "app": True, "short_name": "myliveset"})

    def test_network_this_machine_listens_on_localhost(self):
        given = dict(settings.DEFAULTS, network="this machine")
        self.assertEqual(settings.options(given)["listen"], "localhost")

    def test_the_file_is_outside_the_script_folder(self):
        # replacing the folder with a new release must keep the settings
        self.assertFalse(os.path.abspath(settings.PATH).startswith(ROOT + os.sep))
        if os.name == "nt":
            self.assertEqual(settings.PATH, os.path.join(os.environ["APPDATA"], "LiveOSCQuery", "settings.json"))
        else:
            self.assertTrue(settings.PATH.endswith(os.path.join("Library", "Application Support",
                                                                "LiveOSCQuery", "settings.json")))

    def test_on_macos_the_file_is_in_application_support(self):
        path = settings.settings_path("posix", {})
        self.assertEqual(path, os.path.join(os.path.expanduser("~"), "Library", "Application Support",
                                            "LiveOSCQuery", "settings.json"))

    def test_on_windows_the_file_is_in_appdata(self):
        path = settings.settings_path("nt", {"APPDATA": os.path.join("C:", "Users", "jb", "AppData", "Roaming")})
        self.assertEqual(path, os.path.join("C:", "Users", "jb", "AppData", "Roaming", "LiveOSCQuery",
                                            "settings.json"))

    def test_on_windows_without_appdata_the_roaming_folder_is_used(self):
        path = settings.settings_path("nt", {})
        self.assertEqual(path, os.path.join(os.path.expanduser("~"), "AppData", "Roaming", "LiveOSCQuery",
                                            "settings.json"))


class Create(unittest.TestCase):
    """create() reads the file only when it is given no options."""

    class Host:
        def __init__(self):
            self.lines = []

        def log(self, message):
            self.lines.append(message)

    def setUp(self):
        import app
        self.app = app
        self.seen = None
        self.saved = app.App, app.settings.read
        app.App = lambda host, **options: options
        app.settings.read = lambda: (dict(settings.DEFAULTS, network="this machine"), ["settings: read"])

    def tearDown(self):
        self.app.App, self.app.settings.read = self.saved

    def test_without_options_the_settings_decide(self):
        host = self.Host()
        options = self.app.create(host)
        self.assertEqual(options["listen"], "localhost")
        self.assertEqual(host.lines, ["settings: read"])

    def test_with_options_no_file_is_read(self):
        host = self.Host()
        self.assertEqual(self.app.create(host, name="fake"), {"name": "fake"})
        self.assertEqual(host.lines, [])


class Version(unittest.TestCase):
    def test_one_version_in_the_code(self):
        self.assertRegex(settings.VERSION, r"^\d+\.\d+\.\d+$")
        found = []
        for folder, _, files in os.walk(os.path.join(ROOT, "app")):
            for name in files:
                if name.endswith(".py"):
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        if re.search(r"^\s*(VERSION|__version__)\s*=", f.read(), re.M):
                            found.append(name)
        self.assertEqual(found, ["settings.py"])

    def test_the_app_logs_it_first(self):
        with open(os.path.join(ROOT, "app", "main.py"), encoding="utf-8") as f:
            text = f.read()
        body = text[text.index("class App:"):]
        first_log = re.search(r"self\.log\((.*)\)", body).group(1)
        self.assertEqual(first_log, 'f"LiveOSCQuery {VERSION}"')

    def test_the_changelog_has_a_section_for_it(self):
        with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
            self.assertIn(f"## [{settings.VERSION}]", f.read())


if __name__ == "__main__":
    unittest.main()
