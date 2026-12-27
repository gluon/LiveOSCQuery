# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A gesture: a client writes one address many times while Live answers.

Every value Live holds reaches the clients that listen, even while a newer
write is on its way to Live, except a WebSocket client with a write of that
address on its way; the value Live reports through its listener and the
answer to the write are one value, sent once.

    .venv/bin/python -m unittest tests.test_gesture
"""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live  # noqa: E402

live.vendor_paths()

import app.server as server_module  # noqa: E402
from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402
from prism_oscquery.server import SendBinary  # noqa: E402
from test_tree_json import server  # noqa: E402

CLIENTS = ("writer", "other", "second")


class Gesture(unittest.TestCase):

    def setUp(self):
        self.s = server()
        self.core = self.s.core
        for client in CLIENTS:
            self.core.ws_open(client, 0.0, "198.51.100.1", 1000)
            self.core.ws_text(client, json.dumps({"COMMAND": "LISTEN", "DATA": "/tempo"}), 0.0)
        self.step(0.5)                  # what LISTEN sends at once, out of the way

    def step(self, now):
        """One tick of the server; the values of /tempo each client is sent."""
        sent = {c: [] for c in CLIENTS}
        original = self.s._do

        def do(actions):
            actions = list(actions)
            for a in actions:
                if isinstance(a, SendBinary) and a.client in sent:
                    sent[a.client] += [m.args[0] for m in decode_packet(a.data) if m.address == "/tempo"]
            original(actions)
        self.s._do = do
        try:
            self.s._step(now)
        finally:
            self.s._do = original
        return sent

    def write(self, client, value, now):
        """A client writes, then the server ticks: the Write handed to Live."""
        self.core.ws_binary(client, encode_message("/tempo", [value], "f"), now)
        self.step(now)
        handed = None
        while not self.s.to_live.empty():
            item = self.s.to_live.get_nowait()
            if item[0] == "write":
                handed = item[1]
        return handed

    def live(self, write, value=None):
        """Live applies a write, as LiveSide._write does: its listener reports
        the value in the setter, then the answer."""
        value = write.values[0] if value is None else value
        self.s.from_live("/tempo", (value,), write.number)
        self.s.applied_write(write, (value,))

    def test_a_value_applied_while_the_writer_has_a_newer_one_on_its_way_reaches_the_others(self):
        first = self.write("writer", 121.0, 1.0)
        self.write("writer", 122.0, 1.1)
        self.live(first)                    # Live answers the first while the second is on its way
        sent = self.step(1.2)
        self.assertEqual(sent["other"], [121.0])
        self.assertEqual(sent["second"], [121.0])
        self.assertEqual(sent["writer"], [])            # its fader does not go back

    def test_the_whole_gesture_reaches_the_others_once_and_the_last_value_last(self):
        writes = [self.write("writer", 121.0 + i, 1.0 + i / 100) for i in range(5)]
        got = {c: [] for c in CLIENTS}
        for i, w in enumerate(writes):
            for c, values in self.step(2.0 + i / 100).items():
                got[c] += values
            self.live(w)
        for c, values in self.step(3.0).items():
            got[c] += values
        self.assertEqual(got["other"], [121.0, 122.0, 123.0, 124.0, 125.0])
        self.assertEqual(got["second"], [121.0, 122.0, 123.0, 124.0, 125.0])
        self.assertEqual(got["writer"], [])

    def test_what_live_reports_before_its_answer_is_not_sent_twice(self):
        w = self.write("writer", 121.0, 1.0)
        self.s.from_live("/tempo", (121.0,), w.number)     # the listener, in the setter
        first = self.step(1.1)
        self.s.applied_write(w, (121.0,))                   # the answer, a tick later
        second = self.step(1.2)
        self.assertEqual(first["other"] + second["other"], [121.0])
        self.assertEqual(first["writer"] + second["writer"], [])

    def test_two_clients_writing_at_once_each_keep_their_own_fader(self):
        a = self.write("writer", 121.0, 1.0)
        b = self.write("second", 130.0, 1.1)
        self.live(a)
        sent = self.step(1.2)
        self.assertEqual(sent["other"], [121.0])
        self.assertEqual(sent["second"], [])            # its own write is on its way
        self.assertEqual(sent["writer"], [])            # its own value
        self.live(b)
        sent = self.step(1.3)
        self.assertEqual(sent["other"], [130.0])
        self.assertEqual(sent["writer"], [130.0])       # nothing of its own on its way now
        self.assertEqual(sent["second"], [])

    def test_a_write_live_never_answers_stops_holding_the_writer_back(self):
        self.write("writer", 121.0, 1.0)                # never answered: its address left, say
        self.s.from_live("/tempo", (125.0,), 0)         # Live moves the value itself
        sent = self.step(1.5)
        self.assertEqual(sent["other"], [125.0])
        self.assertEqual(sent["writer"], [])
        self.s.from_live("/tempo", (126.0,), 0)
        sent = self.step(1.0 + server_module.ON_ITS_WAY + 0.1)
        self.assertEqual(sent["writer"], [126.0])

    def test_a_refusal_is_told_to_the_writer_for_its_last_write_only(self):
        first = self.write("writer", 121.0, 1.0)
        last = self.write("writer", 122.0, 1.1)
        self.s.applied_write(first, (120.0,))           # Live refused: it still holds 120
        self.assertEqual(self.step(1.2)["writer"], [])
        self.s.applied_write(last, (120.0,))            # refused again
        self.assertEqual(self.step(1.3)["writer"], [120.0])

    def test_a_udp_sender_has_no_write_on_its_way(self):
        destination = server_module.udp_client("198.51.100.2", 9000)
        self.s._udp_clients[destination] = ("198.51.100.2", 9000)
        self.assertFalse(self.s._websocket(destination))
        self.assertFalse(self.s._websocket(("udp", ("198.51.100.2", 9000))))
        self.assertTrue(self.s._websocket("writer"))

class PumpNap(unittest.TestCase):
    """The pump lets the server's thread have the GIL longer while clients write."""

    def test_the_nap_is_longer_while_writes_are_handed_to_live(self):
        import types
        import app.main as main
        a = main.App.__new__(main.App)
        a._handed, a._writing_until = 0, 0.0
        a.server = types.SimpleNamespace(stats={"forwarded": 0})
        self.assertEqual(a._nap(10.0), main.PUMP_NAP)
        a.server.stats["forwarded"] = 3
        self.assertEqual(a._nap(10.0), main.PUMP_NAP_WRITING)
        self.assertEqual(a._nap(10.0 + main.PUMP_WRITING / 2), main.PUMP_NAP_WRITING)   # still the gesture
        self.assertEqual(a._nap(10.0 + main.PUMP_WRITING * 2), main.PUMP_NAP)           # nothing handed since
        self.assertGreater(main.PUMP_NAP_WRITING, main.PUMP_NAP)


if __name__ == "__main__":
    unittest.main()
