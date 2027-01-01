# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""examples/touchdesigner/live_on_screen.py against the whole app, on the fake
arranged set, with a stand-in for the few TouchDesigner objects its logic uses.
The operators build() makes are checked in TouchDesigner, by hand. It needs
numpy and OpenCV, which TouchDesigner has.

    .venv/bin/python -m unittest tests.test_live_on_screen
"""

import math
import os
import runpy
import sys
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_examples import EXAMPLES, Served, taken  # noqa: E402
from test_touchdesigner import Par, Table  # noqa: E402

import fake_set  # noqa: E402

try:
    import cv2  # noqa: F401
    import numpy as np
except ImportError:
    np = None

FILE = os.path.join(EXAMPLES, "touchdesigner", "live_on_screen.py")
VOLUME = "/live/tracks/%d/mixer_device/volume/value"


class Picture:
    def __init__(self):
        self.cooked = 0

    def cook(self, force):
        self.cooked += 1


class Cells(Table):
    @property
    def numRows(self):
        return len(self.rows)

    def __setitem__(self, place, cell):
        self.rows[place[0]][place[1]] = cell


@unittest.skipIf(np is None, "numpy and OpenCV are not here")
@unittest.skipIf(taken(), "port 7120 or 7121 is taken: Live runs with LiveOSCQuery")
class OnScreen(unittest.TestCase):
    def setUp(self):
        self.served = Served(song=fake_set.arranged())
        self.addCleanup(lambda: self.served.close())
        self.at, self.parts = 0.0, {"section": Cells(), "numbers": Picture(), "words": Picture()}
        self.par = types.SimpleNamespace(Address=Par("127.0.0.1"), Httpport=Par(7120))
        self.panel = types.SimpleNamespace(**{name: types.SimpleNamespace(val=0.0) for name in ("lselect", "u", "v")})
        self.screen = types.ModuleType("logic")
        self.screen.op = self.parts.__getitem__
        self.screen.parent = lambda: types.SimpleNamespace(par=self.par, panel=self.panel)
        exec(compile(runpy.run_path(FILE)["LOGIC"], "logic", "exec"), self.screen.__dict__)
        self.state = self.screen.state
        self.addCleanup(self.state.__setitem__, "run", -1)              # its thread ends
        self.until(lambda: self.state["song"]["parts"] and self.state["link"], "the set")

    def until(self, done, what, most=10):
        end = time.monotonic() + most
        while time.monotonic() < end:
            self.at += 1 / 60
            self.screen.frame(self.at)
            if done():
                return
            time.sleep(0.005)
        self.fail(f"not seen: {what}")

    def frames(self, count=3):
        for _ in range(count):
            self.at += 1 / 60
            self.screen.frame(self.at)

    def in_live(self, change):
        with self.served.lock:
            return change(self.served.song)

    def names(self):
        return [part["name"] for part in self.state["song"]["parts"]]

    def mouse(self, down, far=0.0, turn=0.0):
        """At a distance from the centre, and a turn from the top."""
        x = self.screen.MIDDLE[0] + far * math.sin(2 * math.pi * turn)
        y = self.screen.MIDDLE[1] - far * math.cos(2 * math.pi * turn)
        self.panel.lselect.val, self.panel.u.val, self.panel.v.val = float(down), x / 1280, 1 - y / 720
        self.frames(1)

    def test_the_set_is_read(self):
        self.assertEqual(self.names(), self.in_live(lambda song: [track.name for track in song.tracks]))
        song, first = self.state["song"], self.state["song"]["parts"][0]
        self.assertEqual([mark["name"] for mark in song["marks"]], ["Intro", "Verse", "Break", "Drop", "Outro"])
        self.assertEqual(song["end"], 224.0)
        self.assertEqual([bar["name"] for bar in first["bars"]][-2:], ["Mute", "Solo"] if "/live/tracks/0/arm" not in self.state["values"]
                         else ["Solo", "Arm"])
        self.assertEqual(sorted(first["clips"]), [0, 1])
        parameters = self.in_live(lambda song: [one.name for device in song.tracks[0].devices for one in device.parameters])
        self.assertTrue(parameters)
        for name in parameters:
            self.assertIn(name, [bar["name"] for bar in first["bars"]])

    def test_a_track_that_comes_or_goes_is_seen_at_once(self):
        tracks = self.in_live(lambda song: list(song.tracks))
        for kept in (tracks[:2], tracks):
            def change(song):
                object.__setattr__(song, "tracks", kept)
                song.fire("tracks")
            self.in_live(change)
            self.until(lambda: len(self.names()) == len(kept), "the tracks", 1.5)
        self.in_live(lambda song: setattr(song.tracks[1], "name", "Again"))
        self.until(lambda: self.names()[1] == "Again", "its name", 1.5)
        self.in_live(lambda song: song.tracks[1].clip_slots[2].create_clip(4))
        self.until(lambda: 2 in self.state["song"]["parts"][1]["clips"], "a new clip", 1.5)

    def test_what_moves_in_live(self):
        address = "/live/tracks/0/mixer_device/volume/value"
        self.in_live(lambda song: setattr(song.tracks[0].mixer_device.volume, "value", 0.25))
        self.until(lambda: self.state["values"][address] == 0.25, "the volume", 1.5)
        ring, column = self.state["cells"][address]
        value, _, heard, wrote = self.state["table"][12 + ring, column]
        self.assertAlmostEqual(float(value), 0.25)
        self.assertLess(heard, 1)                                       # its trait runs out of Live, and none back
        self.assertGreater(wrote, 90)
        self.assertEqual(self.state["now"]["at"], address)
        self.assertEqual((self.state["log"][0]["at"], self.state["log"][0]["back"]), (address, False))
        self.until(lambda: self.state["text"], "the value as Live writes it", 1.5)

    def test_a_value_that_moves_while_the_set_is_read(self):
        """The answer to a question is older than what Live told after it: it does not cover it."""
        ask, moved, volume = self.screen.Reader.ask, [], self.in_live(lambda song: song.tracks[0].mixer_device.volume)

        def slow(reader, addresses, *what):
            addresses = list(addresses)
            answers = ask(reader, addresses, *what)
            if VOLUME % 0 in addresses and VOLUME % 0 in reader.listened and not moved:
                moved.append(self.in_live(lambda song: setattr(volume, "value", 0.375)))
                end = time.monotonic() + 2
                while VOLUME % 0 not in reader.told and time.monotonic() < end:
                    reader.hear(0.02)
            return answers
        self.screen.Reader.ask = slow
        self.in_live(lambda song: setattr(song.tracks[0], "name", "Again"))      # the set is read again
        self.until(lambda: moved and "Again" in self.names(), "the reading")
        for _ in range(60):                                             # the end of the reading comes too
            self.frames(1)
            time.sleep(0.01)
        self.assertEqual(self.state["values"][VOLUME % 0], 0.375)

    def test_a_bar_is_dragged(self):
        address = "/live/tracks/1/mixer_device/volume/value"
        volume = self.in_live(lambda song: song.tracks[1].mixer_device.volume)
        ring, column = self.state["cells"][address]
        turn, tall = (column + 0.5) / self.state["around"], (self.screen.BARS[1] - self.screen.BARS[0]) / self.state["rings"]
        for along in (0.5, 0.3, 0.06 + 0.88 * 0.75):
            self.mouse(True, self.screen.BARS[0] + (ring + along) * tall, turn)
        self.mouse(True, self.screen.BARS[0] + (ring + 0.06 + 0.88 * 0.75) * tall, turn)
        self.mouse(False)
        self.until(lambda: abs(volume.value - 0.75) < 1e-3 and volume.gestures == ["begin", "end"], "Live's volume", 1.5)
        self.assertLess(self.state["table"][12 + ring, column, 3], 1)
        self.assertTrue(self.state["now"]["back"])

    def test_a_click(self):
        """On a clip, on a part of the song, in the middle, on a mute; and on nothing."""
        screen, part, wrote = self.screen, self.state["song"]["parts"][0], []
        write, screen.write = screen.write, lambda address, value=None: wrote.append(address) or write(address, value)
        for far, turn in ((screen.CLIPS[0] + 9, part["turn"]), (screen.CLIPS[1] - 3, part["turn"]), (screen.BARS[1] + 8, 140 / 224)):
            self.mouse(True, far, turn)
            self.mouse(False)
        left, right, top, bottom = screen.SONG                          # a line, apart from the circle
        self.panel.lselect.val, self.panel.u.val = 1.0, (left + 140 / 224 * (right - left)) / 1280
        self.panel.v.val = 1 - (top + bottom) / 2 / 720
        self.frames(1)
        self.mouse(False)
        self.mouse(True, 10, 0)
        self.mouse(False)
        self.assertEqual(wrote, ["/live/tracks/0/clip_slots/1/fire", "/live/cue_points/3/jump", "/live/start_playing"])
        ring, column = self.state["cells"]["/live/tracks/0/mute"]
        self.mouse(True, screen.BARS[0] + (ring + 0.5) * (screen.BARS[1] - screen.BARS[0]) / self.state["rings"], (column + 0.5) / self.state["around"])
        self.mouse(False)
        self.until(lambda: self.in_live(lambda song: song.tracks[0].mute), "the mute", 1.5)
        screen.jump("Verse")
        screen.jump("no such name")
        self.assertEqual(wrote[-1], "/live/cue_points/1/jump")

    def test_the_section_that_plays(self):
        def go(beat):
            def change(song):
                object.__setattr__(song, "_position", float(beat))
                song.fire("current_song_time")
            self.in_live(change)
            self.until(lambda: self.state["values"]["/live/current_song_time"] == beat, "the position", 1.5)
        go(130)
        name, number, progress = self.parts["section"].rows[1]
        self.assertEqual((name, number), ("Drop", 3))
        self.assertAlmostEqual(progress, 2 / 64, places=1)

    def test_the_pictures(self):
        self.frames(10)
        words, table = self.state["words"], self.state["table"]
        self.assertEqual((words.shape, words.dtype), ((720, 1280, 4), np.uint8))
        self.assertEqual((table.shape, table.dtype), ((20, 512, 4), np.float32))
        self.assertTrue(words.flags["C_CONTIGUOUS"] and table.flags["C_CONTIGUOUS"])
        self.assertGreater(int((words[:, :, 3] > 127).sum()), 500)
        for name in ("", "Pr\u00e9-chorus", "\u6b4c", "A name that is much longer than the room there is for it"):
            with self.subTest(name):
                self.state["song"]["parts"][0]["name"] = name
                self.assertEqual(self.screen.draw_labels(self.state["song"]).shape, (720, 1280, 4))

    def test_many_bars_fit(self):
        for counts in ([8] * 3, [8, 300, 8], [160] * 32, [8] * 77, []):
            with self.subTest(counts=len(counts)):
                rings, wide = self.screen.arrange(counts)
                self.assertLessEqual(rings, self.screen.RINGS)
                self.assertLessEqual(sum(wide) + len(wide), 512)        # what the picture of numbers holds
                self.assertTrue(all(width >= 3 for width in wide))

    def test_live_that_closes_and_comes_back(self):
        self.served.close()
        self.until(lambda: "No answer" in self.state["note"], "that Live does not answer")
        self.assertEqual(self.state["song"], self.screen.NOTHING)
        self.assertEqual(self.parts["section"].rows[1], ["", -1, 0])
        self.assertFalse(self.screen.write("/live/start_playing"))
        self.served = Served(song=fake_set.arranged())
        self.until(lambda: self.state["song"]["parts"], "Live again")
        self.assertEqual(self.state["note"], "")

    def test_what_build_makes(self):
        """With a stand-in for TouchDesigner: a path that starts inside the component is written so."""
        made = {}

        class Node:
            def __init__(self, name=""):
                self.name, self.par = name, types.SimpleNamespace()
                self.inputConnectors = [types.SimpleNamespace(connect=lambda other: None) for _ in range(3)]

            def op(self, name):
                return None

            def create(self, kind, name):
                made[name] = Node(name)
                return made[name]

            def appendCustomPage(self, name):
                return types.SimpleNamespace(**{"append" + kind: lambda name, label: None for kind in ("Str", "Int", "Pulse")})

        kinds = "containerCOMP textDAT tableDAT glslTOP scriptTOP outTOP parameterexecuteDAT executeDAT"
        screen = runpy.run_path(FILE)
        screen["build"].__globals__.update({kind: kind for kind in kinds.split()})
        comp = screen["build"](Node())
        self.assertEqual(comp.par.top, "./out")
        self.assertIn("out", made)
        self.assertEqual({made[name].par.callbacks for name in ("numbers", "words")}, {"numbers_script", "words_script"})


if __name__ == "__main__":
    unittest.main()
