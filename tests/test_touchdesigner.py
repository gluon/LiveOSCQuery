# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""examples/touchdesigner/live_touchdesigner.py against the whole app, on the
fake set, with a stand-in for the few TouchDesigner objects its logic uses.
It does not run in TouchDesigner here: what build() asks of the operators is
checked there, by hand (docs/checks/touchdesigner.md).

    .venv/bin/python -m unittest tests.test_touchdesigner
"""

import os
import runpy
import socket
import sys
import time
import types
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_examples import EXAMPLES, Served, taken  # noqa: E402

import fake_set  # noqa: E402

from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402

FILE = os.path.join(EXAMPLES, "touchdesigner", "live_touchdesigner.py")
PORT = 9010


class Par:
    def __init__(self, value):
        self.value, self.pulses = value, 0

    def eval(self):
        return self.value

    def __int__(self):
        return int(self.value)

    def pulse(self):
        self.pulses += 1


class Send:
    """An OSC Out DAT."""

    def __init__(self):
        self.socket, self.sent = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), []

    def sendOSC(self, address, values):
        self.sent.append((address, tuple(values)))
        self.socket.sendto(encode_message(address, values), ("127.0.0.1", 7121))


class Table:
    def __init__(self):
        self.rows = []

    def clear(self):
        self.rows = []

    def appendRow(self, row):
        self.rows.append(row)


@unittest.skipIf(taken(), "port 7120 or 7121 is taken: Live runs with LiveOSCQuery")
class TouchDesigner(unittest.TestCase):
    def setUp(self):
        self.served = Served(song=fake_set.large(tracks=2, devices=1, parameters=2, slots=2, clips=1, scenes=2))
        self.addCleanup(self.served.close)
        end = time.monotonic() + 10
        while time.monotonic() < end:
            try:
                urllib.request.urlopen("http://127.0.0.1:7120/tracks/1/name?VALUE", timeout=2).close()
                break
            except OSError:
                time.sleep(0.05)
        self.receive = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.receive.bind(("127.0.0.1", PORT))
        self.receive.settimeout(0.02)
        self.addCleanup(self.receive.close)
        self.send, self.table = Send(), Table()
        self.addCleanup(self.send.socket.close)
        self.select = types.SimpleNamespace(par=types.SimpleNamespace(channames=""))
        parts = {"send": self.send, "tracks": self.table, "select": self.select}
        self.par = types.SimpleNamespace(Address=Par("127.0.0.1"), Oscport=Par(7121), Httpport=Par(7120),
                                         Receiveport=Par(PORT), Tracks=Par(32), Follow=Par(""))
        self.live = types.ModuleType("logic")
        self.live.op = parts.__getitem__
        self.live.parent = lambda: types.SimpleNamespace(par=self.par)
        exec(compile(runpy.run_path(FILE)["LOGIC"], "logic", "exec"), self.live.__dict__)
        self.channels = {}

    def run_until(self, done, what, at=0.0):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            self.live.frame(at)
            try:
                for message in decode_packet(self.receive.recv(65536)):
                    self.channels[message.address] = message.args[0]
            except socket.timeout:
                pass
            if done():
                return
        self.fail(f"not seen: {what}")

    def followed(self):
        self.run_until(lambda: "/tracks/2/volume" in self.channels and "/transport/tempo" in self.channels
                       and "/live/tracks/1/output_meter_level" in self.channels, "the values of the set")

    def test_the_tracks_are_named_and_followed(self):
        self.followed()
        self.assertEqual(self.table.rows, [["track", "name"], [1, "Track 1"], [2, "Track 2"]])
        self.assertAlmostEqual(self.channels["/tracks/2/volume"], 0.0, places=3)
        self.assertAlmostEqual(self.channels["/live/tracks/1/output_meter_level"], 0.25)

    def test_a_channel_moves_live(self):
        self.followed()
        fader = self.served.song.tracks[0].mixer_device.volume
        self.live.channel("tracks/1/volume", -12.0)
        self.run_until(lambda: abs(self.channels["/tracks/1/volume"] + 12) < 0.5, "-12 dB come back")
        self.assertAlmostEqual(fader.display_value, -12.0)

    def test_a_channel_of_a_toggle(self):
        """A CHOP holds floats: 1.0 mutes."""
        self.followed()
        self.live.channel("tracks/1/mute", 1.0)
        self.run_until(lambda: self.served.song.tracks[0].mute is True, "muted")
        self.live.channel("tracks/1/mute", 0.0)
        self.run_until(lambda: self.served.song.tracks[0].mute is False, "not muted any more")

    def test_every_address_is_accepted(self):
        self.par.Follow.value = "/live/metronome"
        master = "/live/master_track/output_meter_level"        # the fake set has no main track
        self.run_until(lambda: self.live.state["following"]
                       and set(self.channels) >= self.live.state["following"] - {master},
                       "a value for every address followed")
        self.assertIn("/live/metronome", self.channels)

    def test_a_subscription_is_asked_again_before_it_ends(self):
        self.followed()
        asked = sum(a == "/oscquery/listen" for a, _ in self.send.sent)
        self.live.frame(19.0)
        self.assertEqual(asked, sum(a == "/oscquery/listen" for a, _ in self.send.sent))
        self.run_until(lambda: sum(a == "/oscquery/listen" for a, _ in self.send.sent) == 2 * asked, "asked again", 20.0)

    def test_fewer_tracks_are_ignored(self):
        self.followed()
        self.par.Tracks.value = 1
        self.live.refresh()
        kept = self.select.par.channames.split()
        self.assertIn("tracks/2/volume", kept)
        self.run_until(lambda: ("/oscquery/ignore", ("/tracks/2/volume", PORT)) in self.send.sent, "track 2 left")
        kept = self.select.par.channames.split()
        self.assertNotIn("tracks/2/volume", kept)                   # its channels go
        self.assertIn("tracks/1/volume", kept)                      # the others stay
        self.assertEqual(kept, sorted(a.lstrip("/") for a in self.live.state["following"]))

    def test_live_that_does_not_answer(self):
        self.par.Httpport.value = 9
        self.live.frame(0.0)
        self.run_until(lambda: not self.live.state["reading"], "the end of the reading")
        self.assertEqual(self.send.sent, [])
        self.par.Httpport.value = 7120              # Live opens: followed 2 s later, not 20
        self.run_until(lambda: self.live.state["following"], "the tracks", 2.0)

    def test_what_it_launches_is_served(self):
        self.live.fire(1, 1), self.live.scene(1), self.live.play(), self.live.stop()
        for address, _ in self.send.sent:
            with self.subTest(address), urllib.request.urlopen(f"http://127.0.0.1:7120{address}", timeout=5) as answer:
                self.assertEqual(answer.status, 200)
        self.assertEqual(len(self.send.sent), 4)


if __name__ == "__main__":
    unittest.main()
