# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The automated step 4: its patch, and how it reads Log.txt and the patch's record.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import step4_max_auto as step4  # noqa: E402

PATCH = os.path.join(ROOT, "tools", "step4", "step4.maxpat")

LOG = """\
2026-11-22T12:01:08.409013: info: RemoteScriptMessage: LiveOSCQuery: prism_oscquery INFO: client 192.0.2.47:60223 connected
2026-11-22T12:44:39.074448: info: RemoteScriptMessage: LiveOSCQuery: listener added /live/tempo (Song.tempo): LISTEN, 1 client(s) listening
2026-11-22T12:45:00.167521: info: RemoteScriptMessage: LiveOSCQuery: write /live/tempo 101 from 192.0.2.47:60223: Song.tempo = 101
2026-11-22T12:45:02.095572: info: Last message repeated 25 time(s): RemoteScriptMessage: LiveOSCQuery: write /live/tempo 101 from 192.0.2.47:60223: Song.tempo = 101
2026-11-22T12:45:02.095572: info: RemoteScriptMessage: LiveOSCQuery: write /live/tempo 120 from 10.0.0.2:5000: Song.tempo = 120
2026-11-22T12:45:02.108185: info: RemoteScriptMessage: LiveOSCQuery: write /live/tempo 133 from 192.0.2.47:60223: Song.tempo = 133
""".splitlines()

CLIENT = {"IP": "192.0.2.47", "PORT": 60223, "NAME": "max_client_82974", "LISTEN": ["/live/tempo"]}


class Patch(unittest.TestCase):
    def setUp(self):
        with open(PATCH, encoding="utf-8") as f:
            self.patcher = json.load(f)["patcher"]
        self.boxes = {b["box"]["id"]: b["box"] for b in self.patcher["boxes"]}
        self.texts = [b.get("text", "") for b in self.boxes.values()]

    def test_it_holds_a_client_by_name_and_a_remote_on_the_address(self):
        self.assertIn("ossia.client", self.texts)
        self.assertIn("connect LiveOSCQuery", self.texts)
        self.assertIn("ossia.remote " + step4.ADDRESS, self.texts)
        self.assertIn("js step4_record.js", self.texts)

    def test_it_holds_no_device_of_its_own(self):
        objects = [t.split()[0] for t, b in zip(self.texts, self.boxes.values())
                   if b["maxclass"] == "newobj" and t]
        self.assertEqual(sorted(o for o in objects if o.startswith("ossia.")),
                         ["ossia.client", "ossia.remote"])

    def test_it_writes_the_values_the_script_expects_and_never_the_live_value(self):
        messages = [float(t) for t, b in zip(self.texts, self.boxes.values())
                    if b["maxclass"] == "message" and t.replace(".", "", 1).isdigit()]
        self.assertEqual(messages, list(step4.WRITES))
        self.assertNotIn(step4.LIVE_VALUE, messages)

    def test_every_line_joins_an_outlet_to_an_inlet_that_exist(self):
        for line in self.patcher["lines"]:
            (src, out), (dst, inlet) = line["patchline"]["source"], line["patchline"]["destination"]
            self.assertLess(out, self.boxes[src]["numoutlets"], line)
            self.assertLess(inlet, self.boxes[dst]["numinlets"], line)

    def test_the_remote_values_reach_the_recorder(self):
        by_text = {b.get("text"): i for i, b in self.boxes.items()}
        pairs = {(l["patchline"]["source"][0], l["patchline"]["source"][1], l["patchline"]["destination"][0])
                 for l in self.patcher["lines"]}
        self.assertIn((by_text["ossia.remote /live/tempo"], 1, by_text["prepend value"]), pairs)
        self.assertIn((by_text["prepend value"], 0, by_text["js step4_record.js"]), pairs)

    def test_the_first_connection_gets_through_the_gate(self):
        # onebang with no argument blocks the first bang: the run of
        # 2026-11-22 16:02 connected, listened, and never wrote
        gates = [t for t in self.texts if t.split()[:1] == ["onebang"]]
        self.assertEqual(len(gates), 1)
        self.assertNotEqual(float(gates[0].split()[1]), 0.0)

    def test_the_recorder_is_beside_the_patch(self):
        for name in step4.PATCH_FILES:
            self.assertTrue(os.path.isfile(os.path.join(step4.PATCH_DIR, name)), name)


class Reading(unittest.TestCase):
    def test_log_events(self):
        events = step4.log_events(LOG)
        self.assertEqual(events["connected"], [("192.0.2.47", 60223)])
        self.assertEqual(events["listeners"], ["/live/tempo"])
        self.assertEqual([w["count"] for w in events["writes"]], [1, 25, 1, 1])
        self.assertEqual(events["failures"], 0)

    def test_a_failure_is_counted(self):
        line = "2026-11-22T12:45:02: info: RemoteScriptMessage: LiveOSCQuery: write /live/tempo failed"
        self.assertEqual(step4.log_events([line])["failures"], 1)

    def test_the_record(self):
        record = step4.read_record("1000 loaded\n1500 client connect 1 LiveOSCQuery\nnoise\n"
                                   "2000 value 120\n3000 value 144\n")
        self.assertEqual(record[1], (1500, "client", ["connect", "1", "LiveOSCQuery"]))
        self.assertEqual(step4.values_after(record, 2500), [144.0])

    def test_the_client_is_found_by_name_then_as_the_only_new_one(self):
        peers = {"CLIENTS": [CLIENT, {"IP": "10.0.0.2", "PORT": 5000, "NAME": "td"}]}
        self.assertEqual(step4.find_client(peers, 82974, set()), (CLIENT, "name"))
        self.assertEqual(step4.find_client(peers, 1, {("10.0.0.2", 5000)}), (CLIENT, "new"))
        self.assertEqual(step4.find_client(peers, 1, set()), (None, None))


class Verdict(unittest.TestCase):
    def test_all_four_steps(self):
        record = step4.read_record("5000 value 133\n9000 value 144\n")
        steps = step4.verdict(step4.log_events(LOG), CLIENT, record, 8000)
        self.assertTrue(all(steps[k] for k in ("connected", "listened", "wrote", "followed")), steps)
        self.assertEqual(steps["writes_applied"], 27)     # the other client's write is not counted

    def test_it_listens_when_another_client_listened_first(self):
        # the run of 2026-11-22 16:06: Log.txt said nothing, ?PEERS did
        log = [line for line in LOG if "listener added" not in line]
        steps = step4.verdict(step4.log_events(log), CLIENT, [], None)
        self.assertTrue(steps["listened"])
        self.assertFalse(steps["listener_added_in_log"])

    def test_not_listening_in_peers_is_not_listening(self):
        client = dict(CLIENT, LISTEN=[])
        self.assertFalse(step4.verdict(step4.log_events(LOG), client, [], None)["listened"])

    def test_a_connection_from_before_the_run_does_not_count(self):
        steps = step4.verdict(step4.log_events(LOG[1:]), CLIENT, [], None)
        self.assertFalse(steps["connected"])

    def test_writes_in_the_wrong_order_do_not_count(self):
        swapped = [LOG[0], LOG[5], LOG[2]]
        self.assertFalse(step4.verdict(step4.log_events(swapped), CLIENT, [], None)["wrote"])

    def test_the_live_value_must_come_after_the_change(self):
        record = step4.read_record("5000 value 144\n")
        self.assertFalse(step4.verdict(step4.log_events(LOG), CLIENT, record, 8000)["followed"])
        self.assertFalse(step4.verdict(step4.log_events(LOG), CLIENT, record, None)["followed"])

    def test_no_client_no_step(self):
        steps = step4.verdict(step4.log_events(LOG), None, [], None)
        self.assertFalse(any(steps[k] for k in ("connected", "listened", "wrote", "followed")))


if __name__ == "__main__":
    unittest.main()
