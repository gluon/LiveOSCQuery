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
import shutil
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

import fake_set  # noqa: E402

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

    def __init__(self, http_port=7120, osc_port=7121, song=None):
        self.song = song or Set().song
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


@unittest.skipIf(taken(), "port 7120 or 7121 is taken: Live runs with LiveOSCQuery")
class MutateClip(unittest.TestCase):
    """python/mutate_clip.py on the set of tools/fake_set.py, whose clip plays:
    its position moves as Live's would, at 480 BPM, a loop of 4 beats in 0.5 s."""

    TEMPO = 480.0

    def setUp(self):
        song = fake_set.song()
        song.__dict__.update(_tempo=self.TEMPO, scale_mode=True, root_note=2, scale_name="Dorian", scale_intervals=(0, 2, 3, 5, 7, 9, 10))
        self.clip = song.view.detail_clip
        self.clip.__dict__.update(loop_start=0.0, loop_end=4.0, looping=True, is_playing=True, playing_position=0.0)
        self.writes, began = [], time.monotonic()
        add = self.clip.add_new_notes

        def seen(specs):
            specs = list(specs)
            self.writes.append((self.clip.playing_position, specs))
            return add(specs)

        self.clip.__dict__["add_new_notes"] = seen
        self.served = Served(song=song)
        self.addCleanup(self.served.close)
        original = self.served.app.tick

        def tick():
            self.clip.__dict__["playing_position"] = (time.monotonic() - began) * self.TEMPO / 60 % 4
            original()

        self.served.app.tick = tick
        end = time.monotonic() + 10
        while time.monotonic() < end:
            try:
                urllib.request.urlopen("http://127.0.0.1:7120/live/tempo?VALUE", timeout=2).close()
                return
            except OSError:
                time.sleep(0.05)
        raise AssertionError("the app does not answer")

    def run_it(self, *arguments):
        return subprocess.run([sys.executable, os.path.join(EXAMPLES, "python", "mutate_clip.py"), *arguments],
                              capture_output=True, text=True, timeout=60)

    def test_the_clip_changes_in_the_scale_of_the_set_before_its_loop_starts_again(self):
        done = self.run_it("--seed", "7", "--times", "4", "--every", "1", "--home", "4")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("16 steps, D Dorian, seed 7", done.stdout)
        self.assertIn("5 Undo in Live", done.stdout)
        self.assertEqual(len(self.writes), 5)                               # the first pattern, four changes
        self.assertEqual(self.served.song.undo_steps, 5)
        as_text = [json.dumps([vars(n) for n in specs]) for _, specs in self.writes]
        self.assertEqual(as_text[4], as_text[0])                            # home
        self.assertGreater(len(set(as_text)), 2)
        for position, specs in self.writes:
            for n in specs:
                self.assertIn((n.pitch - 2) % 12, (0, 2, 3, 5, 7, 9, 10))
                self.assertGreaterEqual(n.start_time, 0)
                self.assertLessEqual(n.start_time + n.duration, 4.0)
        for position, _ in self.writes[1:]:                                 # 0.2 s is 1.6 beats at this tempo
            self.assertGreater(position, 2.0)

    def test_the_same_seed_gives_the_same_music(self):
        drawn = [[line for line in self.run_it("--seed", "3", "--times", "2", "--every", "1", "--pitches", "36", "42")
                  .stdout.splitlines() if line[:7].strip() in ("first", "1", "2")] for _ in range(2)]
        self.assertEqual(len(drawn[0]), 3)
        self.assertEqual(drawn[0], drawn[1])
        self.assertLessEqual({n.pitch for _, specs in self.writes for n in specs}, {36, 42})

    def test_a_drum_rack_is_played_by_its_pads(self):
        class RackDevice(fake_set.Device):
            pass

        class DrumPad(fake_set.Obj):
            pass

        RackDevice.__module__, DrumPad.__module__ = "RackDevice", "DrumPad"
        RackDevice.__qualname__, DrumPad.__qualname__ = "RackDevice", "DrumPad"
        track = self.served.song.tracks[0]
        rack = RackDevice(track, "Drum Rack")
        pads = [DrumPad(rack, note=36, name="Kick", chains=[]), DrumPad(rack, note=37, name="C\u266f1", chains=[]),
                DrumPad(rack, note=38, name="D1", chains=[]), DrumPad(rack, note=42, name="Hat", chains=[])]   # empty pads as Live names them
        rack.__dict__.update(can_have_drum_pads=True, has_drum_pads=True, drum_pads=pads)
        with self.served.lock:
            track.devices = [rack]
        time.sleep(0.5)
        done = self.run_it("--seed", "3", "--times", "1", "--every", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("pads Kick, Hat, seed 3", done.stdout)
        self.assertLessEqual({n.pitch for _, specs in self.writes for n in specs}, {36, 42})

    def test_what_cannot_be_done_is_said(self):
        with self.served.lock:
            self.clip.loop_end = 64.0
        done = self.run_it()
        self.assertEqual((done.returncode, self.writes), (1, []))
        self.assertIn("64 beats long", done.stderr)
        with self.served.lock:
            self.served.song.view.detail_clip = None
        done = self.run_it()
        self.assertEqual((done.returncode, self.writes), (1, []))
        self.assertIn("no MIDI clip is open", done.stderr)


class EmptyDrumPads(unittest.TestCase):
    """An empty pad of a Drum Rack has its note's name, as Live writes it: C\u266f-2
    with the sharp sign (Live 12.4.16), not C#-2. Such a pad is not one that
    holds something, in web/live.js as in examples/python/mutate_clip.py."""

    PADS = {1: "C\u266f-2", 2: "D-2", 36: "Kick", 37: "C\u266f1", 38: "D1", 42: "Hat", 49: "Crash \u266f"}

    def test_mutate_clip(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("mutate_clip", os.path.join(EXAMPLES, "python", "mutate_clip.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.named_pads(self.PADS), {36: "Kick", 42: "Hat", 49: "Crash \u266f"})

    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_web_live_js(self):
        code = """
            const { drumPads } = await import(process.argv[1]);
            const pads = JSON.parse(process.argv[2]);
            const value = v => ({ VALUE: [v] });
            const live = {
              get: async address => address.endsWith("/devices/0/can_have_drum_pads") ? true : undefined,
              node: async () => ({ CONTENTS: Object.fromEntries(Object.entries(pads).map(([note, name], i) =>
                [i, { CONTENTS: { note: value(Number(note)), name: value(name) } }])) }),
            };
            console.log(JSON.stringify([...await drumPads(live, "/live/tracks/0")]));
        """
        done = subprocess.run(["node", "--input-type=module", "-e", code, "file://" + os.path.join(ROOT, "web", "live.js"),
                               json.dumps(self.PADS)], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [[36, "Kick"], [42, "Hat"], [49, "Crash \u266f"]])


class SelectedDevice(unittest.TestCase):
    """web/device.html and web/live.js, on the set of tools/fake_set.py, which has a
    selection: each address they name answers, with what they do with it."""

    def test_the_addresses_of_the_page_are_served(self):
        with open(os.path.join(EXAMPLES, "web", "device.html"), encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(ROOT, "web", "live.js"), encoding="utf-8") as f:
            code = f.read()
        with open(os.path.join(ROOT, "app", "lom_table.json"), encoding="utf-8") as f:
            classes = json.load(f)["classes"]
        for leaf in ("default_value", "is_enabled"):        # nor these, that the page can do without
            self.assertIn(leaf, classes["DeviceParameter.DeviceParameter"]["properties"])
        d = Device()
        track = d.value("/live/view/selected_track")
        device = d.value(track + "/view/selected_device")
        places = {"track": track}
        for where, rest in sorted(set(re.findall(r"`\$\{(track)\}(/[\w/]+)`", page))):
            with self.subTest(where + rest):
                if rest == "/color":                        # the fake set's tracks have none
                    self.assertIn("color", classes["Track.Track"]["properties"])
                elif rest == "/devices":
                    self.assertIn("0", d.get(track + rest)["CONTENTS"])
                else:
                    self.assertIn("VALUE", d.get(places[where] + rest + "?VALUE"))
        parameter = device + "/parameters/1"
        leaves = set(re.findall(r"`\$\{at\}/(\w+)`", code)) - {"can_have_drum_pads", "drum_pads"}
        for leaf in ("can_have_drum_pads", "drum_pads"):
            self.assertIn(leaf, classes["RackDevice.RackDevice"]["properties"])
        self.assertEqual(leaves, {"value", "value_text", "value_items", "begin_gesture", "end_gesture"})
        node = d.get(parameter)["CONTENTS"]
        for leaf in ("name", "min", "max", "is_quantized", "value", "value_text"):
            with self.subTest(leaf):
                self.assertIn(leaf, node)
        for leaf in ("begin_gesture", "end_gesture"):
            self.assertEqual(node[leaf]["TYPE"], "I")
        self.assertEqual(json.loads(d.value(device + "/parameters/2/value_items")), ["Low", "High", "Band", "Notch"])
        self.assertEqual(d.get("/live/view/select_device")["TYPE"], "s")


class GridPage(unittest.TestCase):
    """web/grid.html: every address it names is one of Live's, read or called as it does."""

    OWNERS = (("${track}/view/", "Track.Track.View"), ("/clip/", "Clip.Clip"), ("${slot}/", "ClipSlot.ClipSlot"), ("${at}/", "ClipSlot.ClipSlot"),
              ("${clip}/", "Clip.Clip"), ("${track}/", "Track.Track"), ("/live/scenes/", "Scene.Scene"),
              ("/live/tracks/", "Track.Track"), ("/live/view/", "Song.Song.View"), ("/live/", "Song.Song"))
    NOT_IN_THE_TABLE = {"notes"}            # LiveOSCQuery's own (app/notes.py)
    CONTAINERS = {"clip_slots", "clip", "tracks", "scenes"}

    def test_the_files_of_the_pages_are_there(self):
        for name in ("device.html", "grid.html"):
            with open(os.path.join(EXAMPLES, "web", name), encoding="utf-8") as f:
                modules = re.search(r"Promise\.all\((\[.+?\])\.map\(name => import\(`\.\./\.\./web/\$\{name\}\.js`", f.read()).group(1)
            for module in json.loads(modules):
                self.assertTrue(os.path.isfile(os.path.join(ROOT, "web", module + ".js")), module)

    def test_every_address_is_in_live(self):
        with open(os.path.join(EXAMPLES, "web", "grid.html"), encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(ROOT, "app", "lom_table.json"), encoding="utf-8") as f:
            classes = json.load(f)["classes"]
        found = set()
        for address in re.findall(r"[`\"]((?:/live|\$\{(?:slot|at|clip|track)\})/[^`\"]+)[`\"]", page):
            leaf = address.rsplit("/", 1)[1]
            if "$" in leaf or leaf in self.CONTAINERS | self.NOT_IN_THE_TABLE:
                continue
            owners = [name for start, name in self.OWNERS if start in address]
            if address.startswith("${at}/") and "/clip/" not in address:
                owners = ["ClipSlot.ClipSlot", "Scene.Scene"]       # `at` is a slot, or a scene
            else:
                owners = owners[:1]
            found.add(leaf)
            with self.subTest(address):
                self.assertTrue(any(leaf in classes[o]["properties"] or leaf in classes[o]["functions"] for o in owners))
        self.assertLessEqual({"has_clip", "fire", "stop_all_clips", "playing_slot_index", "fired_slot_index", "detail_clip",
                              "is_triggered", "playing_position", "output_meter_level", "undo"}, found)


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
