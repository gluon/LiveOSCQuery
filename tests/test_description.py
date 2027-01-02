# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A container's DESCRIPTION follows the Live object's name.

Up to 0.1.1 it was read once, when the container was published: a track
renamed Drums kept "1-MIDI", under /live and in the schema (the demonstration
set, 2026-12-23). Since 0.1.2 a listener on the name sends the new
DESCRIPTION in the next batch, without reading the tree again, and the
clients connected hear it as ATTRIBUTES_CHANGED. Each test here fails on
0.1.1.

    .venv/bin/python -m unittest discover tests
"""

import http.client
import json
import os
import queue
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import live as livectl  # noqa: E402

livectl.vendor_paths()

from websockets.sync.client import connect  # noqa: E402

from app.introspect import class_name  # noqa: E402
from app.lom import Model  # noqa: E402
from app.server import LiveServer  # noqa: E402
from test_recall_writes import Obj, prop  # noqa: E402


class Song(Obj):
    pass


class Track(Obj):
    pass


class DeviceParameter(Obj):
    pass


for cls in (Song, Track, DeviceParameter):
    cls.__module__ = cls.__qualname__ = cls.__name__


TABLE = {"classes": {
    class_name(Song): {"properties": {"tempo": prop(), "tracks": prop(False)}, "functions": {}},
    class_name(Track): {"properties": {"mute": prop(), "name": prop(), "parameters": prop(False)}, "functions": {}},
    class_name(DeviceParameter): {"properties": {"name": prop(False), "value": prop()}, "functions": {}},
}}


class Description(unittest.TestCase):
    def setUp(self):
        self.song = Song(tempo=120.0)
        self.track = Track(self.song, mute=False, name="1-MIDI")
        self.param = DeviceParameter(self.track, name="Macro 1", value=0.0, min=0.0, max=1.0)
        self.track.__dict__["parameters"] = [self.param]
        self.song.__dict__["tracks"] = [self.track]
        self.model = Model(lambda: self.song, lambda line: None, table=TABLE)
        self.first = self.model.build()

    def test_a_renamed_track_s_description_follows_under_live_and_in_the_schema(self):
        self.assertEqual(self.first["descriptions"]["/live/tracks/0"], "1-MIDI")
        self.track.change("name", "Drums")
        batch = self.model.update()
        self.assertIsNotNone(batch, "the rename made no batch")
        self.assertEqual(batch["descriptions"], {"/live/tracks/0": "Drums", "/tracks/1": "Drums"})
        self.assertEqual((batch["removed"], batch["renamed"], batch["added"], batch["leaves"]), ([], [], [], []))

    def test_an_empty_name_gives_the_class_and_the_same_name_gives_nothing(self):
        self.track.change("name", "1-MIDI")
        self.assertIsNone(self.model.update())
        self.track.change("name", "")
        self.assertEqual(self.model.update()["descriptions"]["/live/tracks/0"], "Track")

    def test_a_parameter_s_name_is_not_followed(self):
        self.assertNotIn("name", self.param.heard)
        self.assertIn("name", self.track.heard)

    def test_served_and_said_to_the_clients(self):
        s = LiveServer("test", queue.SimpleQueue(), http_port=0, osc_port=0, listen="localhost", announce=False)
        s._apply_tree(self.first)
        with s.start(), connect(f"ws://127.0.0.1:{s.http_port}", compression=None) as ws:
            self.track.change("name", "Drums")
            batch = self.model.update()
            self.assertIsNotNone(batch, "the rename made no batch")
            s.apply_tree(batch)
            said = []
            end = time.monotonic() + 5
            while time.monotonic() < end and len(said) < 2:
                try:
                    message = json.loads(ws.recv(timeout=0.5))
                except TimeoutError:
                    continue
                if message.get("COMMAND") == "ATTRIBUTES_CHANGED":
                    said.append(message["DATA"])
            self.assertIn({"FULL_PATH": "/live/tracks/0", "DESCRIPTION": "Drums"}, said)
            self.assertIn({"FULL_PATH": "/tracks/1", "DESCRIPTION": "Drums"}, said)
            for path in ("/live/tracks/0", "/tracks/1"):
                c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=10)
                c.request("GET", path)
                self.assertEqual(json.loads(c.getresponse().read())["DESCRIPTION"], "Drums", path)
                c.close()


if __name__ == "__main__":
    unittest.main()
