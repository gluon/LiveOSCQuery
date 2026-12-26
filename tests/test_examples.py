# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The programs of examples/ against the whole app, on the fake set of
tests/test_schema.py: what they read and write is what Live's side holds.

The web page needs a browser and the patch needs Max: here only their
addresses are checked, against the tree served.

    .venv/bin/python -m unittest tests.test_examples
"""

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from device import Device  # noqa: E402
from test_schema import ROOT, Set  # noqa: E402

from app.main import App  # noqa: E402

EXAMPLES = os.path.join(ROOT, "examples")


def taken():
    """Whether a program answers on port 7120, or holds port 7121."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(2)
        if s.connect_ex(("127.0.0.1", 7120)) == 0:
            return True
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind(("0.0.0.0", 7121))
        except OSError:
            return True
    return False


class Host:
    """What the app uses of the control surface."""

    def __init__(self, song):
        self.song, self.lines = song, []

    def log(self, message):
        self.lines.append(message)

    def show(self, message):
        pass


class Served:
    """The app on the fake set, ticked every 10 ms by a thread, as Live does."""

    def __init__(self, http_port=7120, osc_port=7121):
        self.song = Set().song
        for i, track in enumerate(self.song.tracks):
            track.__dict__.update(color=0x5B7F8C + i * 0x180000, output_meter_level=0.25)
        self.folder = tempfile.TemporaryDirectory()
        self.app = App(Host(self.song), name=f"examples-{os.getpid()}", http_port=http_port, osc_port=osc_port,
                       folder=self.folder.name)
        self.lock, self.stop = threading.Lock(), threading.Event()
        self.thread = threading.Thread(target=self._tick, daemon=True)
        self.thread.start()

    def _tick(self):
        while not self.stop.wait(0.01):
            with self.lock:
                self.app.tick()

    def close(self):
        self.stop.set()
        self.thread.join()
        self.app.disconnect()
        self.folder.cleanup()


@unittest.skipIf(taken(), "port 7120 or 7121 is taken: Live runs with LiveOSCQuery")
class Examples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.served = Served()
        cls.addClassCleanup(cls.served.close)
        end = time.monotonic() + 10
        while time.monotonic() < end:
            try:
                urllib.request.urlopen("http://127.0.0.1:7120/tracks/1/name?VALUE", timeout=2).close()
                return
            except OSError:
                time.sleep(0.05)
        raise AssertionError("the app does not answer")

    def run_fade(self, *arguments):
        return subprocess.run([sys.executable, os.path.join(EXAMPLES, "python", "fade_out.py"), *arguments],
                              capture_output=True, text=True, timeout=30)

    def test_the_tracks_are_listed(self):
        done = self.run_fade()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "  1     0.0 dB  Bass\n  2     0.0 dB  Drums\n")

    def test_the_fader_goes_to_its_minimum_and_back(self):
        fader = self.served.song.tracks[1].mixer_device.volume
        seen, start = [], fader.value
        fader.heard.setdefault("value", []).append(lambda: seen.append(fader.value))
        done = self.run_fade("2", "--seconds", "0.5")
        self.assertEqual(done.returncode, 0, done.stderr)
        end = time.monotonic() + 5
        while fader.value != start and time.monotonic() < end:
            time.sleep(0.02)
        self.assertEqual(min(seen), 0.0)
        self.assertEqual(fader.value, start)

    def test_a_track_that_is_not_there(self):
        done = self.run_fade("9")
        self.assertEqual(done.returncode, 1)
        self.assertIn("there is no track 9", done.stderr)

    def test_the_addresses_of_the_page_are_served(self):
        with open(os.path.join(EXAMPLES, "web", "mixer.html"), encoding="utf-8") as f:
            page = f.read()
        places = {"track": "/tracks/1", "live": "/live/tracks/0"}
        found = set(re.findall(r'"(/transport/\w+)"', page))
        found |= {places[where] + rest for where, rest in re.findall(r"`\$\{(track|live)\}(/[\w/]+)`", page)}
        self.assertGreaterEqual(len(found), 10)
        for address in sorted(found):
            with self.subTest(address):
                with urllib.request.urlopen(f"http://127.0.0.1:7120{address}?VALUE", timeout=5) as answer:
                    self.assertIn("VALUE", json.load(answer))

    def test_the_addresses_of_the_patch_are_served(self):
        with open(os.path.join(EXAMPLES, "max", "live_control.maxpat"), encoding="utf-8") as f:
            patcher = json.load(f)["patcher"]
        boxes = [b["box"] for b in patcher["boxes"]]
        self.assertIn("connect LiveOSCQuery", [b.get("text") for b in boxes])
        found = [b["text"].split()[1] for b in boxes if b.get("text", "").startswith("ossia.remote ")]
        self.assertEqual(len(found), 9)
        with open(os.path.join(ROOT, "app", "lom_table.json"), encoding="utf-8") as f:
            classes = json.load(f)["classes"]
        for address in found:
            with self.subTest(address):
                if address.startswith("/live/"):            # a function of Live: the fake set has none
                    owner = classes["Scene.Scene" if "/scenes/" in address else "Song.Song"]
                    function = owner["functions"][address.rsplit("/", 1)[1]]
                    self.assertEqual(function["parameters"]["required"], [])        # so a bang calls it
                    continue
                with urllib.request.urlopen(f"http://127.0.0.1:7120{address}?VALUE", timeout=5) as answer:
                    self.assertIn("VALUE", json.load(answer))

    def test_the_native_patches_name_addresses_that_exist(self):
        with open(os.path.join(ROOT, "app", "lom_table.json"), encoding="utf-8") as f:
            classes = json.load(f)["classes"]
        with open(os.path.join(EXAMPLES, "max", "live_native_mixer.maxpat"), encoding="utf-8") as f:
            texts = [b["box"].get("text", "") for b in json.load(f)["patcher"]["boxes"]]
        written = {t.split()[1] for t in texts if t.startswith("prepend /")}
        heard = {m.split()[1] for t in texts if t.startswith("/oscquery/listen") for m in t.split(", ")}
        self.assertEqual(written, heard)
        self.assertEqual(sorted(next(t for t in texts if t.startswith("route ")).split()[1:]), sorted(heard))
        for address in heard:
            address = re.sub("^/tracks/[34]/", "/tracks/1/", address)       # the fake set has two tracks
            with self.subTest(address), \
                    urllib.request.urlopen(f"http://127.0.0.1:7120{address}?VALUE", timeout=5) as answer:
                self.assertIn("VALUE", json.load(answer))
        for address in [t for t in texts if t.startswith("/live/")]:
            with self.subTest(address):
                owner = classes["Scene.Scene" if "/scenes/" in address else "Song.Song"]
                self.assertEqual(owner["functions"][address.rsplit("/", 1)[1]]["parameters"]["required"], [])

    def test_the_patches_find_their_scripts_and_their_ports(self):
        for name in ("live_selected_device", "live_clip_notes"):
            with self.subTest(name), open(os.path.join(EXAMPLES, "max", name + ".maxpat"), encoding="utf-8") as f:
                texts = [b["box"].get("text", "") for b in json.load(f)["patcher"]["boxes"]]
                script = next(t for t in texts if t.startswith("js ")).split()
                self.assertTrue(os.path.isfile(os.path.join(EXAMPLES, "max", script[1])))
                self.assertIn(f"udpreceive {script[2]}", texts)


class SelectedDevice(unittest.TestCase):
    """web/device.html, on the set of tools/fake_set.py, which has a selection:
    each address it writes in its code answers, with what it does with it."""

    def test_the_addresses_of_the_page_are_served(self):
        with open(os.path.join(EXAMPLES, "web", "device.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertTrue(os.path.isfile(os.path.join(EXAMPLES, "web", *re.search(r'import\("(.+?)"\)', page).group(1).split("/"))))
        with open(os.path.join(ROOT, "app", "lom_table.json"), encoding="utf-8") as f:
            classes = json.load(f)["classes"]
        for leaf in ("default_value", "is_enabled"):        # nor these, that the page can do without
            self.assertIn(leaf, classes["DeviceParameter.DeviceParameter"]["properties"])
        d = Device()
        track = d.value("/live/view/selected_track")
        device = d.value(track + "/view/selected_device")
        places = {"track": track, "address": device, "power.address": device + "/parameters/0"}
        for where, rest in sorted(set(re.findall(r"`\$\{(track|power\.address)\}(/[\w/]+)`", page))):
            with self.subTest(where + rest):
                if rest == "/color":                        # the fake set's tracks have none
                    self.assertIn("color", classes["Track.Track"]["properties"])
                elif rest == "/devices":
                    self.assertIn("0", d.get(track + rest)["CONTENTS"])
                else:
                    self.assertIn("VALUE", d.get(places[where] + rest + "?VALUE"))
        parameter = device + "/parameters/1"
        leaves = set(re.findall(r"`\$\{address\}/(\w+)`", page)) - {"parameters"}
        self.assertEqual(leaves, {"value", "value_text", "value_items", "begin_gesture", "end_gesture"})
        node = d.get(parameter)["CONTENTS"]
        for leaf in ("name", "min", "max", "is_quantized", "value", "value_text"):
            with self.subTest(leaf):
                self.assertIn(leaf, node)
        for leaf in ("begin_gesture", "end_gesture"):
            self.assertEqual(node[leaf]["TYPE"], "I")
        self.assertEqual(json.loads(d.value(device + "/parameters/2/value_items")), ["Low", "High", "Band", "Notch"])
        self.assertEqual(d.get("/live/view/select_device")["TYPE"], "s")


class TextInMessageBoxes(unittest.TestCase):
    """What the two scripts show goes to message boxes: a text with a space, or a word
    that reads as a number, is shown there in quotes, `"38.6" Hz`. Seen in Max 9.2.1
    on 2026-12-25; no-break spaces make it one word that is no number, `38.6 Hz`."""

    def script(self, name):
        with open(os.path.join(EXAMPLES, "max", name), encoding="utf-8") as f:
            return f.read()

    def test_the_parameter_text_goes_out_as_one_word(self):
        show = re.search(r"function show\(i, what, text\) \{.*?\n\}", self.script("live_selected_device.js"), re.S).group()
        self.assertIn('outlet(1, i, what, String(text).replace(/ /g, "\\u00a0"))', show)
        self.assertNotIn("split(", show)

    def test_the_clip_messages_go_out_as_one_word(self):
        code = self.script("live_clip_notes.js")
        self.assertIn('outlet(1, String(text).replace(/ /g, "\\u00a0"));', code)
        self.assertEqual(code.count("outlet(1,"), 1)            # only in say()


if __name__ == "__main__":
    unittest.main()
