# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""examples/touchdesigner/live_on_screen.py against the whole app, on the fake
arranged set, with a stand-in for the few TouchDesigner objects its logic uses.
The operators build() makes are checked in TouchDesigner, by hand. It needs
numpy and OpenCV, which TouchDesigner has.

    .venv/bin/python -m unittest tests.test_live_on_screen
"""

import os
import runpy
import sys
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_examples import EXAMPLES, Served, taken  # noqa: E402
from test_touchdesigner import Par, Send, Table  # noqa: E402

import fake_set  # noqa: E402

try:
    import cv2  # noqa: F401
    import numpy as np
except ImportError:
    np = None

FILE = os.path.join(EXAMPLES, "touchdesigner", "live_on_screen.py")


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


class Number(Par):
    def __float__(self):
        return float(self.value)


@unittest.skipIf(np is None, "numpy and OpenCV are not here")
@unittest.skipIf(taken(), "port 7120 or 7121 is taken: Live runs with LiveOSCQuery")
class OnScreen(unittest.TestCase):
    def setUp(self):
        self.served = Served(song=fake_set.arranged())
        self.addCleanup(self.served.close)
        self.channels, self.at = {"live/is_playing": 1.0, "live/tempo": 120.0, "live/current_song_time": 0.0}, 0.0
        class Receive:                                                  # an OSC In CHOP: None where there is no such channel
            __getitem__ = staticmethod(lambda name: Par(self.channels[name]) if name in self.channels else None)
        self.parts = {"send": Send(), "section": Cells(), "receive": Receive(),
                      "numbers": Picture(), "song": Picture(), "word": Picture()}
        self.addCleanup(self.parts["send"].socket.close)
        par = types.SimpleNamespace(Address=Par("127.0.0.1"), Httpport=Number(7120), Receiveport=Par(9011), Every=Number(0.2))
        self.screen = types.ModuleType("logic")
        self.screen.op = self.parts.__getitem__
        self.screen.parent = lambda: types.SimpleNamespace(par=par)
        exec(compile(runpy.run_path(FILE)["LOGIC"], "logic", "exec"), self.screen.__dict__)
        self.addCleanup(self.screen.state.__setitem__, "run", -1)       # its thread ends
        self.until(lambda: self.screen.state["song"]["marks"], "the song")

    def until(self, done, what):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            self.at += 1 / 60
            self.screen.frame(self.at)
            if done():
                return
            time.sleep(0.01)
        self.fail(f"not seen: {what}")

    def go(self, beat):
        self.channels["live/current_song_time"] = float(beat)
        for _ in range(2):
            self.at += 1 / 60
            self.screen.frame(self.at)

    def test_the_song_is_read(self):
        song = self.screen.state["song"]
        self.assertEqual([mark["name"] for mark in song["marks"]], ["Intro", "Verse", "Break", "Drop", "Outro"])
        self.assertEqual(len(song["tracks"]), 3)                        # the group has no clip of its own
        self.assertEqual(song["end"], 224.0)

    def test_the_section_that_plays(self):
        self.go(130)
        name, number, progress = self.parts["section"].rows[1]
        self.assertEqual((name, number), ("Drop", 3))
        self.assertAlmostEqual(progress, 2 / 64, places=2)
        words = self.parts["word"].cooked
        self.go(131)
        self.assertEqual(self.parts["word"].cooked, words)              # drawn once for a section
        self.go(200)
        self.assertEqual(self.parts["word"].cooked, words + 1)

    def test_what_changes_in_live_is_drawn_again(self):
        drawn = self.parts["song"].cooked
        with self.served.lock:
            self.served.song.cue_points[3].name = "Peak"
        self.until(lambda: self.screen.state["song"]["marks"][3]["name"] == "Peak", "the new name")
        self.assertEqual(self.parts["song"].cooked, drawn + 1)

    def test_a_click_goes_to_the_locator_of_the_section(self):
        self.parts["send"].sent.clear()
        long = self.screen.WIDTH - self.screen.LEFT
        self.screen.click((self.screen.LEFT + 140 / 224 * long) / self.screen.WIDTH, 0.1)       # in Drop
        self.screen.click(0.5, 0.9)                                     # in the room: nothing
        self.screen.jump("Verse")
        self.screen.jump("no such name")
        self.assertEqual([address for address, _ in self.parts["send"].sent], ["/live/cue_points/3/jump", "/live/cue_points/1/jump"])

    def test_the_pictures(self):
        self.go(130)
        state = self.screen.state
        self.assertEqual((state["layer"].shape, state["layer"].dtype), ((300, 1280, 4), np.uint8))
        self.assertEqual((state["word"].shape, state["word"].dtype), ((420, 1280, 4), np.uint8))
        self.assertEqual((state["numbers"].shape, state["numbers"].dtype), ((4, 256, 4), np.float32))
        self.assertGreater(int((state["word"][:, :, 0] > 127).sum()), 5000)                     # the name is there
        self.assertTrue(all(picture.flags["C_CONTIGUOUS"] for picture in (state["layer"], state["word"], state["numbers"])))

    def test_it_says_what_is_missing(self):
        with self.served.lock:
            self.served.song.cue_points = []
        self.until(lambda: "No locator" in self.screen.state["note"], "that there is no locator")
        self.assertEqual(self.parts["section"].rows[1], ["", -1, 0])
        self.screen.parent().par.Httpport.value = 9
        self.screen.start()
        self.until(lambda: "does not answer" in self.screen.state["note"], "that Live does not answer")
        self.assertEqual(self.screen.state["song"], self.screen.NOTHING)

    def test_what_build_makes(self):
        """With a stand-in for TouchDesigner: a path that starts inside the component is written so."""
        made = {}

        class Node:
            def __init__(self, name=""):
                self.name, self.par = name, types.SimpleNamespace(**{key: types.SimpleNamespace(expr="") for key in ("address", "port")})
                self.inputConnectors = [types.SimpleNamespace(connect=lambda other: None) for _ in range(3)]

            def op(self, name):
                return None

            def create(self, kind, name):
                made[name] = Node(name)
                return made[name]

            def appendCustomPage(self, name):
                return types.SimpleNamespace(**{"append" + kind: lambda name, label: None for kind in ("Str", "Int", "Float", "Pulse")})

        kinds = "containerCOMP textDAT tableDAT oscoutDAT oscinCHOP glslTOP scriptTOP outTOP panelexecuteDAT parameterexecuteDAT executeDAT"
        screen = runpy.run_path(FILE)
        screen["build"].__globals__.update({kind: kind for kind in kinds.split()})
        comp = screen["build"](Node())
        self.assertEqual(comp.par.top, "./out")
        self.assertIn("out", made)
        self.assertEqual({made[name].par.callbacks for name in ("numbers", "song", "word")}, {"numbers_script", "song_script", "word_script"})

    def test_names_no_font_has(self):
        for name in ("", "Pré-chorus", "\u6b4c", "A name that is much longer than the room"):
            with self.subTest(name):
                self.assertEqual(self.screen.draw_word(name).shape, (420, 1280, 4))


if __name__ == "__main__":
    unittest.main()
