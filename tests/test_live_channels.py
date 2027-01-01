# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""examples/touchdesigner/live_channels.py against the whole app, on the fake
arranged set, with a stand-in for the few TouchDesigner objects its logic uses.
The operators build() makes are checked in TouchDesigner, by hand. It needs
numpy and OpenCV, which TouchDesigner has.

    .venv/bin/python -m unittest tests.test_live_channels
"""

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

FILE = os.path.join(EXAMPLES, "touchdesigner", "live_channels.py")
VOLUME = "/live/tracks/%d/mixer_device/volume/value"


class Value:
    """A custom parameter of TouchDesigner: turned by hand, or driven by something else."""

    def __init__(self, page, name, label):
        self.page, self.name, self.label = page, name, label
        self.val, self.mode, self.normMin, self.normMax = 0.0, "constant", 0.0, 1.0

    def eval(self):
        return self.val

    def destroy(self):
        self.page.pars.remove(self)


class Page:
    def __init__(self, name):
        self.name, self.pars = name, []

    def appendFloat(self, name, label):
        assert name[0].isupper() and name[1:] == name[1:].lower() and name.isalnum() and all(name != par.name for par in self.pars)
        self.pars.append(Value(self, name, label))
        return [self.pars[-1]]


class Component(types.SimpleNamespace):
    def appendCustomPage(self, name):
        self.customPages.append(Page(name))
        return self.customPages[-1]


class Cooks:
    def cook(self, force):
        pass


class Cells(Table):
    @property
    def numRows(self):
        return len(self.rows)

    def __getitem__(self, place):
        return self.rows[place[0]][place[1]]


@unittest.skipIf(np is None, "numpy and OpenCV are not here")
@unittest.skipIf(taken(), "port 7120 or 7121 is taken: Live runs with LiveOSCQuery")
class Channels(unittest.TestCase):
    def setUp(self):
        song = fake_set.arranged()
        for track in song.tracks:
            track.__dict__["playing_slot_index"] = -1
        self.served = Served(song=song)
        self.addCleanup(lambda: self.served.close())
        self.at, self.table, self.pages = 0.0, Cells(), []
        self.scale = Par("live")
        self.panel = types.SimpleNamespace(**{name: types.SimpleNamespace(val=0.0) for name in ("lselect", "u", "v")})
        self.opened()

    def opened(self):
        """The component, as when the project is opened: only its table stays."""
        if hasattr(self, "live"):
            self.state["run"] = -1
        self.live = types.ModuleType("logic")
        parts = {"chosen": self.table, "values": Cooks(), "window": Cooks()}
        par = types.SimpleNamespace(Address=Par("127.0.0.1"), Httpport=Par(7120), Scale=self.scale)
        self.live.op = parts.__getitem__
        self.live.ParMode = types.SimpleNamespace(CONSTANT="constant")
        comp = Component(par=par, panel=self.panel, customPages=self.pages)
        self.live.parent = lambda: comp
        exec(compile(runpy.run_path(FILE)["LOGIC"], "logic", "exec"), self.live.__dict__)
        self.state = self.live.state
        self.addCleanup(self.state.__setitem__, "run", -1)              # its thread ends
        self.until(lambda: self.state.get("set", {}).get("tracks") and self.state["link"], "the set")

    def until(self, done, what, most=5):
        end = time.monotonic() + most
        while time.monotonic() < end:
            self.frames(1)
            if done():
                return
            time.sleep(0.005)
        here = [(one["at"], one["lost"], one["new"], one["value"], one["turned"]) for one in self.state["chosen"]]
        self.fail(f"not seen: {what}. Chosen: {here}. Followed: {self.heard()}. Link: {self.state['link'] is not None}. Tracks: {self.names()}")

    def frames(self, count):
        for _ in range(count):
            self.at += 1 / 60
            self.live.frame(self.at)

    def in_live(self, change):
        with self.served.lock:
            return change(self.served.song)

    def channels(self):
        return dict(self.live.channels())

    def heard(self):
        """What the app has been asked to follow, besides names and colours."""
        with self.served.lock:
            return {path for path in self.served.app.server.core.listeners if not path.endswith(("/name", "/color"))}

    def click(self, text, x=60):
        self.until(lambda: any(line[3] == text for line in self.state["rows"]), text)
        n = next(n for n, line in enumerate(self.state["rows"]) if line[3] == text)
        self.state["top"] = max(0, n * self.live.ROW - 100)
        y = self.live.TOP + n * self.live.ROW - self.state["top"] + 12
        self.panel.u.val, self.panel.v.val = x / self.live.WIDTH, 1 - y / self.live.HEIGHT
        for down in (1.0, 0.0):
            self.panel.lselect.val = down
            self.frames(1)
        self.at += 0.1
        self.frames(1)

    def names(self):
        return [track["name"] for track in self.state["set"]["tracks"]]

    def test_only_what_is_chosen_is_followed(self):
        self.frames(30)
        self.assertEqual(self.channels(), {})
        self.assertEqual(self.heard(), set())
        first = self.names()[0]
        self.click(first)
        self.until(lambda: any(line[3] == "Volume" for line in self.state["rows"]), "what is in the track")
        self.click("Volume")
        name = self.live.re.sub("[^a-z0-9]+", "_", first.lower()) + "/volume"
        self.assertEqual(list(self.channels()), [name])
        self.until(lambda: self.heard() == {VOLUME % 0}, "its address, alone")
        self.in_live(lambda song: setattr(song.tracks[0].mixer_device.volume, "value", 0.25))
        self.until(lambda: self.channels()[name] == 0.25, "its value")
        self.click("Volume")
        self.until(lambda: not self.channels() and not self.heard(), "nothing any more")

    def test_a_whole_device(self):
        device = self.in_live(lambda song: song.tracks[0].devices[0])
        self.click(self.names()[0])
        self.click(device.name, self.live.WIDTH - 20)
        self.until(lambda: len(self.channels()) == len(device.parameters), "its parameters")
        self.click(device.name, self.live.WIDTH - 20)
        self.assertEqual(self.channels(), {})

    def test_a_few_letters(self):
        device = self.in_live(lambda song: song.tracks[1].devices[0])
        for letter in "%s %s" % (self.names()[1][:4], device.parameters[1].name[:5]):
            self.live.key("space" if letter == " " else letter.lower(), letter)
        self.until(lambda: self.state["rows"] and self.state["rows"][-1][0] == "thing", "what has these letters")
        self.assertTrue(all(line[1]["track"] == self.names()[1] or self.names()[1][:4].lower() in line[3].lower() for line in self.state["rows"]))
        self.assertIn("/live/tracks/1/devices/0/parameters/1/value", [line[1]["at"] for line in self.state["rows"]])
        self.assertEqual(self.channels(), {})
        self.live.key("enter", "")
        self.assertEqual(len(self.channels()), 1)
        self.live.key("backspace", "")
        self.live.key("esc", "")
        self.assertEqual(self.state["find"], "")

    def test_a_channel_dragged_moves_live(self):
        self.live.choose(VOLUME % 0)
        self.until(self.channels, "the channel")
        self.state["page"], self.state["stale"] = "chosen", True
        self.frames(20)
        self.panel.v.val = 1 - (self.live.TOP + 12) / self.live.HEIGHT
        for down, x in ((1.0, 100), (1.0, 150), (1.0, 8 + (self.live.WIDTH - 48) * 0.75), (0.0, 0)):
            self.panel.lselect.val, self.panel.u.val = down, x / self.live.WIDTH
            self.frames(1)
        self.until(lambda: self.in_live(lambda song: abs(song.tracks[0].mixer_device.volume.value - 0.75) < 1e-6), "the fader")

    def test_a_value_that_moves_while_the_set_is_read(self):
        """The answer to a question is older than what Live told after it: it does not cover it."""
        self.live.choose(VOLUME % 0)
        self.until(lambda: self.channels() and VOLUME % 0 in self.heard(), "the channel")
        ask, moved, volume = self.live.Reader.ask, [], self.in_live(lambda song: song.tracks[0].mixer_device.volume)

        def slow(reader, addresses, *what):
            addresses = list(addresses)
            answers = ask(reader, addresses, *what)
            if VOLUME % 0 in addresses and VOLUME % 0 in reader.listened and not moved:
                moved.append(self.in_live(lambda song: setattr(volume, "value", 0.375)))
                end = time.monotonic() + 2
                while VOLUME % 0 not in reader.told and time.monotonic() < end:
                    reader.hear(0.02)
            return answers
        self.live.Reader.ask = slow
        self.in_live(lambda song: setattr(song.tracks[0], "name", "Again"))      # the set is read again
        self.until(lambda: moved and "Again" in self.names(), "the reading")
        for _ in range(60):                                             # the end of the reading comes too
            self.frames(1)
            time.sleep(0.01)
        self.assertEqual(list(self.channels().values())[0], 0.375)

    def test_the_way_back(self):
        self.live.choose(VOLUME % 1)
        self.until(self.channels, "the channel")
        name, volume = list(self.channels())[0], self.in_live(lambda song: song.tracks[1].mixer_device.volume)
        self.until(lambda: self.channels()[name] == volume.value, "its value")
        self.assertTrue(self.live.give(name, 0.4))
        self.until(lambda: self.in_live(lambda song: abs(volume.value - 0.4) < 1e-6), "the fader")
        self.assertAlmostEqual(self.channels()[name], 0.4)
        self.assertTrue(self.state["moves"])
        self.until(lambda: not self.state["moves"], "the end of the move", 1.5)
        self.assertFalse(self.live.give("no/such", 1))

    def test_a_parameter_of_the_component(self):
        self.live.choose(VOLUME % 0)
        self.live.choose("/live/tracks/0/output_meter_level")
        self.until(lambda: len(self.channels()) == 2, "the channels")
        volume = self.in_live(lambda song: song.tracks[0].mixer_device.volume)
        par, = self.pages[0].pars                                       # a level is only read: it has none
        self.assertEqual((par.name, par.label), ("Bassvolume", "bass/volume"))
        self.until(lambda: par.val == volume.value, "the value of Live")
        self.in_live(lambda song: setattr(volume, "value", 0.25))
        self.until(lambda: par.val == 0.25, "Live moved")
        par.val = 0.5                                                   # by hand
        self.until(lambda: self.in_live(lambda song: volume.value) == 0.5, "the fader")
        self.in_live(lambda song: setattr(volume, "value", 0.75))
        self.until(lambda: par.val == 0.75, "Live moved again")
        par.mode = "export"                                             # a CHOP was dropped on it
        par.val = 0.375
        self.until(lambda: self.in_live(lambda song: volume.value) == 0.375, "the fader, by the CHOP")
        self.in_live(lambda song: setattr(volume, "value", 0.875))
        self.until(lambda: self.channels()["bass/volume"] == 0.875, "Live moved")
        self.assertEqual(par.val, 0.375)                                # it is the CHOP's
        self.opened()                                                   # the project is opened: what drives it stays, and nothing jumps
        self.until(lambda: self.channels().get("bass/volume") == 0.875, "the value of Live")
        self.assertIs(self.pages[0].pars[0], par)
        self.frames(20)
        self.assertEqual(self.in_live(lambda song: volume.value), 0.875)
        self.live.choose(VOLUME % 0, False)
        self.assertEqual(self.pages[0].pars, [])
        self.live.choose("/live/tracks/0/mute")
        par, = self.pages[0].pars
        self.frames(20)
        par.val = 1.0
        self.until(lambda: self.in_live(lambda song: song.tracks[0].mute), "the mute")
        self.state["run"] = -1                                          # unmuted while the project is closed
        self.in_live(lambda song: setattr(song.tracks[0], "mute", False))
        self.opened()
        self.until(lambda: par.val == 0.0, "its value now")

    def test_zero_to_one(self):
        self.live.choose("/live/tracks/0/mixer_device/panning/value")
        self.until(self.channels, "the channel")
        name = list(self.channels())[0]
        self.until(lambda: self.state["chosen"][0]["low"] == -1.0, "its range")
        self.scale.value = "unit"
        self.frames(1)
        self.assertEqual(self.channels()[name], 0.5)
        self.live.give(name, 1.0)
        self.until(lambda: self.in_live(lambda song: song.tracks[0].mixer_device.panning.value) == 1.0, "the pan")

    def test_a_clip(self):
        self.live.choose("/live/tracks/0/clip_slots/1")
        name = list(self.channels())[0]
        self.frames(20)
        self.assertTrue(self.live.give(name, 1))
        slot = self.in_live(lambda song: song.tracks[0].clip_slots[1])
        self.until(lambda: self.in_live(lambda song: slot.__dict__.get("fired")), "the clip launched")

        def plays(song):
            song.tracks[0].playing_slot_index = 1
        self.in_live(plays)
        self.until(lambda: self.channels()[name] == 1.0, "the clip plays")

    def test_a_track_that_moves_takes_its_channels(self):
        self.live.choose(VOLUME % 1)
        self.until(self.channels, "the channel")
        name, tracks = list(self.channels())[0], self.in_live(lambda song: list(song.tracks))

        def put(kept):
            def change(song):
                object.__setattr__(song, "tracks", kept)
                song.fire("tracks")
            self.in_live(change)
            self.until(lambda: self.names()[:len(kept)] == [track.name for track in kept], "the tracks")
        put(tracks[1:])
        self.assertEqual(self.state["chosen"][0]["at"], VOLUME % 0)
        self.in_live(lambda song: setattr(tracks[1].mixer_device.volume, "value", 0.375))
        self.until(lambda: self.channels()[name] == 0.375, "its value")
        put(tracks[2:])                                                 # it goes: its channel stays, with its last value
        self.assertEqual(self.channels(), {name: 0.375})
        self.assertTrue(self.state["chosen"][0]["lost"])
        self.assertFalse(self.live.give(name, 1))
        put(tracks)
        self.until(lambda: not self.state["chosen"][0]["lost"], "it is back")
        self.assertEqual(self.state["chosen"][0]["at"], VOLUME % 1)

    def test_the_project_is_opened_on_a_set_that_changed(self):
        self.live.choose(VOLUME % 0)
        self.live.choose("song/tempo")
        self.until(lambda: len(self.channels()) == 2, "the channels")
        before = set(self.channels())

        def change(song):
            object.__setattr__(song, "tracks", list(song.tracks)[::-1])
            song.fire("tracks")
        last = self.in_live(lambda song: len(song.tracks)) - 1
        self.state["run"] = -1
        self.in_live(change)
        self.opened()
        self.assertEqual(set(self.channels()), before)
        self.until(lambda: VOLUME % last in [one["at"] for one in self.state["chosen"]], "the track, where it is now")
        tempo = self.in_live(lambda song: song.tempo)
        self.until(lambda: self.channels()["song/tempo"] == tempo, "the tempo")

    def test_grab(self):
        self.live.grab(True)
        self.until(lambda: "/live/view/selected_parameter" in self.heard(), "the selection followed")
        self.until(lambda: not self.state["skip"], "the one already selected is passed over")
        self.assertEqual(self.channels(), {})
        parameter = self.in_live(lambda song: song.tracks[0].devices[0].parameters[1])

        def select(song):
            object.__setattr__(song.view, "selected_parameter", parameter)
            song.view.fire("selected_parameter")
        self.in_live(select)
        self.until(self.channels, "the parameter")
        self.assertEqual(self.state["chosen"][0]["label"], parameter.name)
        self.live.grab(False)
        self.until(lambda: "/live/view/selected_parameter" not in self.heard(), "no longer followed")

    def test_the_names_of_channels(self):
        add, thing = self.live.add, self.live.thing
        for at, label, track, device in (("/a/value", "Dry/Wet", "1-MIDI", "R\u00e9verb"), ("/b/value", "Dry/Wet", "1-MIDI", "R\u00e9verb"),
                                         ("/c/value", "\u97f3", "\u6b4c", "")):
            add(thing(at, label, track, device))
        self.assertEqual(list(self.channels()), ["track_1_midi/reverb/dry_wet", "track_1_midi/reverb/dry_wet_2", "track/value"])

    def test_the_picture(self):
        for page in ("set", "chosen"):
            self.state["page"] = page
            picture = self.live.draw()
            self.assertEqual((picture.shape, picture.dtype, picture.flags["C_CONTIGUOUS"]), ((720, 480, 4), np.uint8, True))


if __name__ == "__main__":
    unittest.main()
