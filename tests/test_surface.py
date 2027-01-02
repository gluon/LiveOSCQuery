# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""web/surface.html: its data (web/layout.js) and its lists (web/browse.js), run
in Node.js on a set written in JavaScript, and every address of the lists looked
up in the table of Live's own. The page itself is tried by hand in a browser."""

import json
import os
import re
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from device import Device  # noqa: E402

WEB = os.path.join(ROOT, "web")
CLASSES = {"tracks": "Track.Track", "return_tracks": "Track.Track", "master_track": "Track.Track", "scenes": "Scene.Scene",
           "devices": "Device.Device", "parameters": "DeviceParameter.DeviceParameter", "chains": "Chain.Chain",
           "clip_slots": "ClipSlot.ClipSlot", "volume": "DeviceParameter.DeviceParameter", "panning": "DeviceParameter.DeviceParameter",
           "sends": "DeviceParameter.DeviceParameter"}


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


class Surface(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_the_data_and_the_lists(self):
        done = subprocess.run(["node", os.path.join(ROOT, "tests", "surface.mjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(ROOT, "app", "lom_table.json"), encoding="utf-8") as f:
            table = json.load(f)["classes"]
        for address in json.loads(done.stdout):
            with self.subTest(address):
                *path, leaf = address.split("/")[2:]
                owner = table[next((CLASSES[part] for part in reversed(path) if part in CLASSES), "Song.Song")]
                self.assertTrue(leaf in owner["properties"] or leaf in owner["functions"])

    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_every_script_is_read_as_a_module(self):
        """As a browser does: a name declared twice stops the whole page there, and nowhere else."""
        for name in sorted(n for n in os.listdir(WEB) if n.endswith(".js")):
            with self.subTest(name):
                done = subprocess.run(["node", "--input-type=module", "--check"], input=read(name), capture_output=True,
                                      text=True, encoding="utf-8", timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_nothing_is_written_in_the_page(self):
        """No script, style or handler in the HTML, so that a strict Content-Security-Policy can serve it."""
        page = read("surface.html")
        self.assertEqual(re.findall(r"<script[^>]*>", page), ['<script type="module" src="surface.js">'])
        self.assertNotRegex(page, r"<style|\sstyle=|\son\w+=")
        for name in ("surface.js", "blocks.js", "browse.js", "layout.js", "pads.js", "tile.js", "live.js", "timeline.js"):
            self.assertNotRegex(read(name), r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(")

    def test_the_page_has_what_its_code_names(self):
        page = read("surface.html")
        for name in set(re.findall(r'\$\("(\w+)"\)', read("surface.js"))) - {"empty"}:
            self.assertIn(f'id="{name}"', page)


class NamesOnTheWebSocket(unittest.TestCase):
    """What a page asks for each track, device and parameter: `<path>?DESCRIPTION&FULL_PATH`."""

    def setUp(self):
        self.device = Device()
        self.device.connect("page")

    def ask(self, text):
        self.device.texts.pop("page", None)
        self.device.server._do(self.device.server.core.ws_text("page", text, 0.0))
        return [json.loads(t) for t in self.device.texts.get("page", [])]

    def test_a_container_answers_with_its_name_as_it_is_now(self):
        self.assertEqual(self.ask("/live/tracks/0?DESCRIPTION&FULL_PATH"), [{"DESCRIPTION": "Bass", "FULL_PATH": "/live/tracks/0"}])
        self.device.song.tracks[0].name = "Sub"
        self.device.settle()
        self.assertEqual(self.ask("/live/tracks/0?DESCRIPTION")[0]["DESCRIPTION"], "Sub")
        self.assertEqual(self.ask("/?ACCESS&FULL_PATH"), [{"ACCESS": 0, "FULL_PATH": "/"}])

    def test_the_rest_is_the_core_s(self):
        self.assertEqual(self.ask("/live/tracks/99?DESCRIPTION&FULL_PATH"), [])
        self.assertEqual(self.ask("/live/tracks/0?CONTENTS"), [])
        self.assertEqual(self.ask("/live/tracks/0?VALUE"), [])
        self.assertEqual(self.ask("/live/tempo?VALUE&FULL_PATH")[0]["FULL_PATH"], "/live/tempo")


if __name__ == "__main__":
    unittest.main()
