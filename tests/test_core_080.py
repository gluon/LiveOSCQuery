# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""What prism-oscquery 0.8.0 changed, against this server.

What leaves in a tick leaves in the order it happened, and what waited on a
leaf that moves in that tick goes to its new address. The library does both in
its own change() and its own tick; this server has a restructure() and a
frame_values() in their place, where the value was lost and where the values
Live reported left after the answers to the writes, whenever they came.

LISTEN_CALLS says that a device sends the calls of its functions to the
clients that listen. This one does not: a function of Live is called, and
nobody else hears of it. So it does not declare it.

    .venv/bin/python -m unittest tests.test_core_080
"""

import json
import os
import queue
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from prism_oscquery.net import OscQueryClient  # noqa: E402
from prism_oscquery.osc import decode_packet, encode_bundle, encode_message  # noqa: E402
from prism_oscquery.server import SendBinary  # noqa: E402

from app.server import LiveServer  # noqa: E402

EMPTY = {"generation": 2, "removed": [], "renamed": [], "added": [], "leaves": [], "descriptions": {}, "changed": "/"}
NAMES = ("/tracks/1/a", "/tracks/1/b", "/tracks/2/a")


class Case(unittest.TestCase):

    def setUp(self):
        self.s = LiveServer("test", queue.SimpleQueue(), announce=False)
        leaves = [(a, "Float", False, False, 1, 0.0, 1.0, "", 0.5, None) for a in NAMES]
        leaves.append(("/tracks/1/stop", "Pulse", False, True, 0, None, None, "", None, None))
        self.s._apply_tree({**EMPTY, "generation": 1, "added": ["/"], "leaves": leaves})
        self.now = 0.0
        for client in ("writer", "other"):
            self.s.core.ws_open(client, 0.0, "198.51.100.1", 1000)
            for address in NAMES + ("/tracks/1/stop",):
                self.s.core.ws_text(client, json.dumps({"COMMAND": "LISTEN", "DATA": address}), 0.0)
        self.step()

    def step(self):
        """One tick: what each client is sent, a list per packet."""
        sent, original = {"writer": [], "other": []}, self.s._do

        def do(actions):
            actions = list(actions)
            for a in actions:
                if isinstance(a, SendBinary):
                    sent[a.client].append([(m.address, *m.args) for m in decode_packet(a.data)])
            original(actions)
        self.s._do, self.now = do, self.now + 0.1
        try:
            self.s._step(self.now)
        finally:
            self.s._do = original
        return sent

    def written(self, *messages):
        """A client writes these in one bundle: the Writes handed to Live."""
        self.s.core.ws_binary("writer", encode_bundle([encode_message(a, [v], "f") for a, v in messages]), self.now)
        self.step()
        handed = []
        while not self.s.to_live.empty():
            item = self.s.to_live.get_nowait()
            handed += [item[1]] if item[0] == "write" else []
        return handed


class Renamed(Case):
    """A track moves in the tick where a value of it was to leave."""

    def moves(self):
        self.s.apply_tree({**EMPTY, "renamed": [("/tracks/1", "/tracks/3")]})

    def test_a_write_live_applied_just_before(self):
        write, = self.written(("/tracks/1/a", 0.25))
        self.s.applied_write(write, (0.25,))
        self.moves()
        self.assertEqual(self.step()["other"], [[("/tracks/3/a", 0.25)]])
        self.assertEqual(self.s.core.values["/tracks/3/a"], (0.25,))

    def test_a_value_live_reported_just_before(self):
        self.s.from_live("/tracks/1/a", (0.25,))
        self.moves()
        self.assertEqual(self.step()["other"], [[("/tracks/3/a", 0.25)]])

    def test_a_value_live_reported_just_after(self):
        self.moves()
        self.s.from_live("/tracks/3/a", (0.25,))
        self.assertEqual(self.step()["other"], [[("/tracks/3/a", 0.25)]])

    def test_nothing_is_sent_of_a_track_deleted_meanwhile(self):
        write, = self.written(("/tracks/1/a", 0.25))
        self.s.applied_write(write, (0.25,))
        self.s.apply_tree({**EMPTY, "removed": ["/tracks/1"], "renamed": [("/tracks/2", "/tracks/1")]})
        self.assertEqual(self.step()["other"], [])
        self.assertEqual(self.s.core.values["/tracks/1/a"], (0.5,))


class Order(Case):

    def test_what_live_reports_and_what_it_answers_leave_in_their_order(self):
        write, = self.written(("/tracks/1/b", 0.25))
        self.s.from_live("/tracks/2/a", (0.75,))
        self.s.applied_write(write, (0.25,))
        self.s.from_live("/tracks/1/a", (0.125,))
        self.assertEqual(self.step()["other"], [[("/tracks/2/a", 0.75), ("/tracks/1/b", 0.25), ("/tracks/1/a", 0.125)]])

    def test_of_two_values_of_a_leaf_the_last_one_in_its_own_place(self):
        self.s.from_live("/tracks/1/a", (0.25,))
        self.s.from_live("/tracks/1/b", (0.25,))
        self.s.from_live("/tracks/1/a", (0.75,))
        self.assertEqual(self.step()["other"], [[("/tracks/1/b", 0.25), ("/tracks/1/a", 0.75)]])

    def test_what_a_client_writes_in_one_bundle_reaches_the_others_in_one(self):
        messages = [("/tracks/2/a", 0.25), ("/tracks/1/b", 0.75), ("/tracks/1/a", 0.125)]
        for write in self.written(*messages):
            self.s.applied_write(write, write.values)
        sent = self.step()
        self.assertEqual(sent, {"writer": [], "other": [messages]})


class Functions(Case):
    """The calls of Live's functions are not told to the others, and the device does not say that they are."""

    def test_it_is_not_declared(self):
        self.assertNotIn("LISTEN_CALLS", self.s.core.host_info()["EXTENSIONS"])
        self.assertNotIn("LISTEN_CALLS", self.s.core.node("/tracks/1/stop"))
        self.assertEqual(self.s.core.http("/tracks/1/stop", {"LISTEN_CALLS": ""}).code, 400)

    def test_a_call_reaches_live_and_no_client(self):
        self.s.core.ws_binary("writer", encode_message("/tracks/1/stop", [], ""), self.now)
        self.assertEqual(self.step(), {"writer": [], "other": []})
        self.assertEqual(self.s.to_live.get_nowait()[:3], ("call", "/tracks/1/stop", ()))

    def test_the_library_s_client_asks_for_the_values_and_calls_the_functions(self):
        """Listening to everything, it asked for the functions too until 0.7.3: thousands of LISTEN in a set."""
        device = LiveServer("test", queue.SimpleQueue(), http_port=0, osc_port=0, listen="localhost", announce=False)
        device._apply_tree({**EMPTY, "generation": 1, "added": ["/"], "leaves": [
            ("/a", "Float", False, False, 1, 0.0, 1.0, "", 0.5, None),
            ("/stop", "Pulse", False, True, 0, None, None, "", None, None),
            ("/fire", "Int", False, True, 1, None, None, "", None, None)]})
        self.addCleanup(device.start().close)
        client = OscQueryClient(host="127.0.0.1", port=device.http_port, name="follower", listen="all")
        self.addCleanup(client.close)
        client.start()
        self.assertTrue(client.wait_connected(10))
        client.call("/fire", 3)
        client.call("/stop")
        items, end = [], time.monotonic() + 5
        while time.monotonic() < end and sum(i[0] == "call" for i in items) < 2:
            try:
                items.append(device.to_live.get(timeout=0.1))
            except queue.Empty:
                pass
        self.assertEqual([i[1:3] for i in items if i[0] == "call"], [("/fire", (3,)), ("/stop", ())])
        self.assertEqual([i[1] for i in items if i[0] == "listen"], ["/a"])


if __name__ == "__main__":
    unittest.main()
