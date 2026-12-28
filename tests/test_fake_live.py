# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The device over real sockets, against tools/fake_live.py, with no
WebSocket: what a plain OSC client and an HTTP reader do.

- An OSC client subscribes to a track's volume with /oscquery/listen and
  receives the value held, then each change Live makes, over UDP.
- A client reads the notes of a clip over HTTP, writes them back over UDP,
  and reads them again: the same notes, but for their note_id.
- Another track selected changes the address published at
  /live/view/selected_track, sent to a client subscribed over UDP.

tools/fake_live.py runs in a process of its own, on free ports, listening on
this machine only; a change "in Live" is made on its thread with
tools/live.py exec.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402

VOLUME = "/live/tracks/0/mixer_device/volume/value"
NOTES = "/live/tracks/0/clip_slots/0/clip/notes"


def free_port(kind):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeLive:
    """tools/fake_live.py in a process of its own."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="fake-live-")
        self.log = os.path.join(self.dir, "Log.txt")
        self.http, self.osc = free_port(socket.SOCK_STREAM), free_port(socket.SOCK_DGRAM)
        self.process = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "tools", "fake_live.py"), "--name", f"fake-{self.http}",
             "--http-port", str(self.http), "--osc-port", str(self.osc), "--listen", "localhost",
             "--dir", self.dir, "--log", self.log, "--seconds", "120"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                self.get("/?HOST_INFO")
                return
            except OSError:
                time.sleep(0.1)
        self.close()
        raise RuntimeError("tools/fake_live.py did not answer")

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.http}{path}", timeout=10) as r:
            return json.loads(r.read() or b"null")

    def put(self, path, value):
        """An OSC write from a socket of its own."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(encode_message(path, value), ("127.0.0.1", self.osc))

    def exec(self, code):
        """Code run on the fake Live's thread, as tools/live.py exec runs it in Live."""
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "live.py"), "--dir", self.dir,
                              "--log", self.log, "exec", code], capture_output=True, text=True, timeout=30)
        if out.returncode:
            raise RuntimeError(out.stdout + out.stderr)
        return json.loads(out.stdout)["result"]

    def lines(self):
        with open(self.log, encoding="utf-8") as f:
            return f.read()

    def close(self):
        self.process.terminate()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        shutil.rmtree(self.dir, ignore_errors=True)


class Client:
    """A plain OSC client: one UDP socket, which receives on its own port."""

    def __init__(self, device):
        self.device = device
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]

    def send(self, address, *args):
        self.sock.sendto(encode_message(address, list(args)), ("127.0.0.1", self.device.osc))

    def receive(self, address, seconds=5.0, until=None):
        """The values received at `address` within `seconds`, until one is `until`."""
        got, deadline = [], time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                data, _ = self.sock.recvfrom(65536)
            except socket.timeout:
                continue
            got += [tuple(m.args) for m in decode_packet(data) if m.address == address]
            if got and (until is None or until(got[-1])):
                break
        return got

    def close(self):
        self.sock.close()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.device = FakeLive()

    @classmethod
    def tearDownClass(cls):
        cls.device.close()

    def client(self):
        c = Client(self.device)
        self.addCleanup(c.close)
        return c


class ListenOverUdp(Base):
    def test_the_status_bar_gives_the_app_s_address_once(self):
        said = f"status bar: fake-{self.device.http}: open http://localhost:{self.device.http}/app/ in a browser"
        deadline = time.monotonic() + 10
        while said not in self.device.lines() and time.monotonic() < deadline:
            time.sleep(0.1)
        time.sleep(0.3)
        self.assertEqual(self.device.lines().count("status bar: "), 1)
        self.assertIn(said, self.device.lines())

    def test_an_osc_client_receives_a_track_volume_over_udp(self):
        c = self.client()
        c.send("/oscquery/listen", VOLUME, c.port)
        first = c.receive(VOLUME)
        self.assertAlmostEqual(first[0][0], 0.85, places=5, msg="the value held, at once")
        self.device.exec("song.tracks[0].mixer_device.volume.value = 0.5")
        self.assertIn((0.5,), c.receive(VOLUME, until=lambda v: v == (0.5,)), "a change made in Live")
        self.device.put(VOLUME, [0.25])
        self.assertIn((0.25,), c.receive(VOLUME, until=lambda v: v == (0.25,)), "a change another client wrote")
        c.send("/oscquery/ignore", VOLUME, c.port)
        time.sleep(0.5)
        self.device.exec("song.tracks[0].mixer_device.volume.value = 0.75")
        self.assertEqual(c.receive(VOLUME, seconds=1.0), [], "ignored: nothing more")
        self.assertIn("listener removed /live/tracks/0/mixer_device/volume/value", self.device.lines())

    def test_a_listener_that_closed_does_not_end_the_writes(self):
        """On Windows, a send to its port makes the next read of the socket it
        left from fail, and asyncio before 3.11.9 stops reading there: the
        values must not leave from the OSC port. Seen on every system by the
        port they come from; the writes themselves only fail on Windows."""
        gone, c = self.client(), self.client()
        for one in (gone, c):
            one.send("/oscquery/listen", VOLUME, one.port)
        c.sock.settimeout(5)                # the first value: a Live tick or two, more on a busy machine
        _, source = c.sock.recvfrom(65536)
        c.sock.settimeout(0.2)
        self.assertNotEqual(source[1], self.device.osc)
        self.assertTrue(gone.receive(VOLUME))
        gone.close()
        for value in (0.5, 0.25, 0.75, 0.85):
            self.device.put(VOLUME, [value])
            got = c.receive(VOLUME, until=lambda v: abs(v[0] - value) < 1e-5)
            self.assertTrue(got, "nothing received for a write made after it closed")
            self.assertAlmostEqual(got[-1][0], value, places=5)
        for port in (gone.port, c.port):
            c.send("/oscquery/ignore", VOLUME, port)


class Notes(Base):
    def notes(self):
        return json.loads(self.device.get(NOTES)["VALUE"][0])["notes"]

    def test_notes_read_written_back_over_udp_and_read_again(self):
        before = self.notes()
        self.assertEqual(len(before), 3)
        self.assertEqual(list(before[0]), ["note_id", "pitch", "start_time", "duration", "velocity", "mute",
                                           "probability", "velocity_deviation", "release_velocity"])
        tree = self.device.get("/live/tracks/0/clip_slots/0/clip")
        self.assertNotIn("VALUE", tree["CONTENTS"]["notes"], "never read with the tree")
        c = self.client()
        c.send(NOTES, json.dumps({"notes": before}))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            after = self.notes()
            if {n["note_id"] for n in after} != {n["note_id"] for n in before}:
                break
            time.sleep(0.1)
        strip = lambda notes: [{k: v for k, v in n.items() if k != "note_id"} for n in notes]  # noqa: E731
        self.assertEqual(strip(after), strip(before))
        self.assertNotEqual([n["note_id"] for n in after], [n["note_id"] for n in before],
                            "rewritten: Live gave the notes new ids")
        self.assertEqual(self.device.exec("result = song.undo_steps"), 1, "one undo step for the write")


class Selection(Base):
    def test_another_track_selected_changes_the_address_published(self):
        c = self.client()
        c.send("/oscquery/listen", "/live/view/selected_track", c.port)
        self.assertEqual(c.receive("/live/view/selected_track")[0], ("/live/tracks/0",))
        self.device.exec("song.view.selected_track = song.tracks[2]")
        self.assertIn(("/live/tracks/2",), c.receive("/live/view/selected_track",
                                                    until=lambda v: v == ("/live/tracks/2",)))
        self.device.put("/live/view/selected_track", ["/live/tracks/1"])
        self.assertIn(("/live/tracks/1",), c.receive("/live/view/selected_track",
                                                    until=lambda v: v == ("/live/tracks/1",)))
        self.assertEqual(self.device.exec("result = song.tracks.index(song.view.selected_track)"), 1)
        self.assertEqual(self.device.get("/live/view/selected_track?VALUE"), {"VALUE": ["/live/tracks/1"]})


if __name__ == "__main__":
    unittest.main()
