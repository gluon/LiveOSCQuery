# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The container JSON written slice by slice is the core's node(), and the
echo rule of the server.

    .venv/bin/python -m unittest discover tests
"""

import asyncio
import json
import os
import queue
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app.server import LiveServer  # noqa: E402

LEAVES = [
    # address, kind, read-only, function, size, min, max, description, value, the values it takes
    ("/tempo", "Float", False, False, 1, 20.0, 999.0, "", 120.0, None),
    ("/is_playing", "Toggle", False, False, 1, None, None, "", True, None),
    ("/name", "Str", True, False, 1, None, None, "", 'a "quoted" name\\ é', None),
    ("/start_playing", "Pulse", False, True, 1, None, None, "", None, None),
    ("/delete_track", "Int", False, True, 1, None, None, "index of the track to delete", None, None),
    ("/tracks/0/mute", "Toggle", False, False, 1, None, None, "", False, None),
    ("/tracks/0/color", "Int", False, False, 1, None, None, "", 16725558, None),
    ("/tracks/0/set_fire_button_state", "Toggle", False, True, 1, None, None, "true presses, false releases", None, None),
    ("/tracks/0/mixer_device/volume/value", "Float", False, False, 1, 0.0, 1.0, "", 0.85, None),
    ("/tracks/0/mixer_device/volume/min", "Float", True, False, 1, None, None, "", float("inf"), None),
    ("/tracks/0/mixer_device/volume/unread", "Float", True, False, 1, None, None, "", None, None),
    ("/tracks/1/mute", "Toggle", False, False, 1, None, None, "", True, None),
    ("/tracks/1/devices/0/name", "Str", False, False, 1, None, None, "", "Reverb", None),
]
NAMES = {"/": "Song", "/tracks/0": '1-MIDI "é"', "/tracks/0/mixer_device": "MixerDevice",
         "/tracks/0/mixer_device/volume": "Track Volume", "/tracks/1": "2-Audio", "/tracks/1/devices/0": "Reverb"}


def server():
    s = LiveServer("test", queue.SimpleQueue(), announce=False)
    s._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/"], "leaves": LEAVES,
                   "descriptions": NAMES, "changed": "/"})
    return s


class TreeJson(unittest.TestCase):
    def test_every_container_is_the_core_s_node(self):
        s = server()
        for path in ("/", "/tracks", "/tracks/0", "/tracks/0/mixer_device/volume", "/tracks/1/devices"):
            body = asyncio.run(s._container(path))
            self.assertEqual(json.loads(body), s.core.node(path), path)

    def test_nothing_there_is_none(self):
        self.assertIsNone(asyncio.run(server()._container("/scenes")))

    def test_methods_carry_no_description_but_functions_with_arguments(self):
        tree = json.loads(asyncio.run(server()._container("/")))
        contents = tree["CONTENTS"]
        self.assertNotIn("DESCRIPTION", contents["tempo"])
        self.assertNotIn("DESCRIPTION", contents["start_playing"])
        self.assertEqual(contents["delete_track"]["DESCRIPTION"], "index of the track to delete")
        self.assertEqual(contents["delete_track"]["ACCESS"], 2)
        self.assertNotIn("VALUE", contents["delete_track"])
        self.assertEqual(contents["tracks"]["CONTENTS"]["0"]["DESCRIPTION"], '1-MIDI "é"')

    def test_a_rename_keeps_the_json(self):
        s = server()
        s._apply_tree({"generation": 2, "removed": [], "renamed": [("/tracks/1", "/tracks/2")], "added": [],
                       "leaves": [], "descriptions": {}, "changed": "/tracks"})
        body = json.loads(asyncio.run(s._container("/tracks")))
        self.assertEqual(body, s.core.node("/tracks"))
        self.assertEqual(body["CONTENTS"]["2"]["CONTENTS"]["mute"]["FULL_PATH"], "/tracks/2/mute")


class Echo(unittest.TestCase):
    """A client does not receive what Live reports for its own write, unless
    Live holds another value than the one it wrote."""

    def setUp(self):
        self.s = server()
        self.core = self.s.core
        for client in ("writer", "other"):
            self.core.ws_open(client, 0.0, "198.51.100.1", 1000)
            self.core.ws_text(client, json.dumps({"COMMAND": "LISTEN", "DATA": "/tempo"}), 0.0)

    def step(self, now):
        """One tick of the server; what each client is sent, as (address, values)."""
        from prism_oscquery.osc import decode_packet
        from prism_oscquery.server import SendBinary
        sent = {"writer": [], "other": []}
        original = self.s._do

        def do(actions):
            actions = list(actions)
            for a in actions:
                if isinstance(a, SendBinary):
                    sent[a.client] += [(m.address, tuple(m.args)) for m in decode_packet(a.data)]
            original(actions)
        self.s._do = do
        try:
            self.s._step(now)
        finally:
            self.s._do = original
        return sent

    def write(self, value):
        from prism_oscquery.osc import encode_message
        self.core.ws_binary("writer", encode_message("/tempo", [value], "f"), 0.0)

    def forwarded(self):
        """The last Write handed to Live, as on_write(defer=True) gives it."""
        item = None
        while not self.s.to_live.empty():
            got = self.s.to_live.get_nowait()
            if got[0] == "write":
                item = got[1]
        return item

    def test_nothing_is_sent_before_live_has_applied_the_write(self):
        # the core hands the write over instead of applying it (defer_writes): until Live
        # answers, no client has been told a value Live may yet refuse
        self.write(121.5)
        self.assertEqual(self.step(1.0), {"writer": [], "other": []})
        self.assertEqual(self.forwarded().values, (121.5,))

    def test_the_writer_gets_nothing_back_when_live_holds_what_it_wrote(self):
        self.write(121.5)
        self.step(1.0)
        write = self.forwarded()
        self.s.applied_write(write, (121.5,))                      # Live applied it and holds it
        self.assertEqual(self.step(1.1), {"writer": [], "other": [("/tempo", (121.5,))]})

    def test_the_writer_gets_the_value_live_holds_when_it_differs(self):
        self.write(121.5)
        self.step(1.0)
        write = self.forwarded()
        self.s.applied_write(write, (120.0,))                      # Live refused: it still holds 120
        self.assertEqual(self.step(1.1), {"writer": [("/tempo", (120.0,))], "other": [("/tempo", (120.0,))]})

    def test_a_writer_that_does_not_listen_is_told_of_a_refusal(self):
        self.core.ws_text("writer", json.dumps({"COMMAND": "IGNORE", "DATA": "/tempo"}), 0.0)
        self.write(121.5)
        self.step(1.0)
        self.s.applied_write(self.forwarded(), (120.0,))
        self.assertEqual(self.step(1.1)["writer"], [("/tempo", (120.0,))])

    def test_a_write_beyond_the_range_brings_the_bound_back(self):
        self.write(1200.0)
        self.step(1.0)
        write = self.forwarded()
        self.assertEqual(write.values, (999.0,))                # the core bounded it
        self.s.applied_write(write, (999.0,))                      # Live holds the bound
        self.assertEqual(self.step(1.1), {"writer": [("/tempo", (999.0,))], "other": [("/tempo", (999.0,))]})

    def test_a_value_applied_while_a_newer_write_is_on_its_way_reaches_the_others_only(self):
        self.write(121.0)
        self.step(1.0)
        first = self.forwarded()
        self.write(122.0)
        self.step(1.1)                                          # the second write is handed over
        self.s.applied_write(first, (121.0,))                      # Live answers the first
        sent = self.step(1.2)
        self.assertEqual(sent, {"writer": [], "other": [("/tempo", (121.0,))]})
        self.assertEqual(self.s.stats["passed_on"], 1)


if __name__ == "__main__":
    unittest.main()
