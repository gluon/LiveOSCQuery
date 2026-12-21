# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""What Live refuses to set is not published as writable, and a range Live
states is published.

Measured in Live on 2026-11-16, with Live's own API beside each case:
docs/properties-refused.md. Each test here fails on the code written before
that reading.

    .venv/bin/python -m unittest discover tests
"""

import asyncio
import json
import os
import queue
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app.introspect import class_name  # noqa: E402
from app.lom import Model  # noqa: E402
from app.server import LiveServer  # noqa: E402


class Obj:
    """A Live object: a pointer, a parent, and listeners per property."""

    count = 0

    def __init__(self, parent=None, **values):
        Obj.count += 1
        self._live_ptr = Obj.count
        self.canonical_parent = parent
        self.heard = {}
        self.__dict__.update(values)

    def __getattr__(self, name):
        if name.startswith("add_") and name.endswith("_listener"):
            return lambda callback: self.heard.setdefault(name[4:-9], []).append(callback)
        if name.startswith("remove_") and name.endswith("_listener"):
            return lambda callback: self.heard[name[7:-9]].remove(callback)
        raise AttributeError(name)


class Song(Obj):
    pass


class Track(Obj):
    pass


class Scene(Obj):
    pass


Song.__module__, Song.__qualname__ = "Song", "Song"
Track.__module__, Track.__qualname__ = "Track", "Track"
Scene.__module__, Scene.__qualname__ = "Scene", "Scene"


def prop(set=True, observe=True, doc=""):
    return {"set": set, "observe": observe, "doc": doc}


SCALES = ("Set and access the currently selected scale by name. The default scale names that can be "
          "saved with a set and recalled are\n'Major', 'Minor', 'Dorian'")

TABLE = {"live": "12.4.6", "classes": {
    class_name(Song): {"properties": {"tempo": prop(), "scale_name": prop(doc=SCALES),
                                      "back_to_arranger": prop(), "tracks": prop(False),
                                      "master_track": prop(False), "scenes": prop(False)},
                       "functions": {}},
    class_name(Track): {"properties": {"name": prop(), "is_showing_chains": prop(),
                                       "can_show_chains": prop(False, False), "mute": prop()},
                        "functions": {}},
    class_name(Scene): {"properties": {"tempo": prop(), "tempo_enabled": prop()}, "functions": {}},
}}


def model(song, **kw):
    m = Model(lambda: song, lambda *a: None, table=TABLE, **kw)
    m.build()
    return m


def song_with(**kw):
    song = Song(tempo=120.0, scale_name="Major", back_to_arranger=False, **kw)
    return song


def leaf_of(batch, address):
    for leaf in batch["leaves"]:
        if leaf[0] == address:
            return leaf
    return None


class ReadOnlyWhereLiveRefuses(unittest.TestCase):
    """A property Live will not set is published read-only, so that a client
    is not offered a write Live throws away."""

    def test_is_showing_chains_follows_can_show_chains(self):
        song = song_with()
        without = Track(song, name="A", mute=False, is_showing_chains=False, can_show_chains=False)
        with_rack = Track(song, name="B", mute=False, is_showing_chains=False, can_show_chains=True)
        song.tracks = [without, with_rack]
        song.master_track = Track(song, name="Main", mute=False, is_showing_chains=False, can_show_chains=False)
        song.scenes = []
        m = model(song)
        self.assertFalse(m.nodes["/live/tracks/0"].props["is_showing_chains"][1],
                         "can_show_chains False: Live refuses the write, so it is read-only")
        self.assertTrue(m.nodes["/live/tracks/1"].props["is_showing_chains"][1],
                        "can_show_chains True: the track holds a rack, the write works")

    def test_the_master_track_s_name_is_read_only_and_the_others_are_not(self):
        song = song_with()
        song.tracks = [Track(song, name="A", mute=False, is_showing_chains=False, can_show_chains=False)]
        song.master_track = Track(song, name="Main", mute=False, is_showing_chains=False, can_show_chains=False)
        song.scenes = []
        m = model(song)
        self.assertFalse(m.nodes["/live/master_track"].props["name"][1], "Live refuses to rename the main track")
        self.assertTrue(m.nodes["/live/tracks/0"].props["name"][1], "every other track can be renamed")

    def test_back_to_arranger_stays_writable(self):
        """Live's own doc: setting 0 goes back to the Arranger playback. The
        write is a real control; only True is meaningless."""
        song = song_with()
        song.tracks, song.scenes = [], []
        song.master_track = Track(song, name="Main", mute=False, is_showing_chains=False, can_show_chains=False)
        m = model(song)
        self.assertTrue(m.nodes["/live"].props["back_to_arranger"][1])


class SceneTempo(unittest.TestCase):
    """Live takes 20 to 999 and reports -1 when the scene has no tempo."""

    def song(self):
        song = song_with()
        song.tracks = []
        song.master_track = Track(song, name="Main", mute=False, is_showing_chains=False, can_show_chains=False)
        song.scenes = [Scene(song, tempo=-1.0, tempo_enabled=False), Scene(song, tempo=128.0, tempo_enabled=True)]
        return song

    def test_the_range_live_states_is_published(self):
        batch = Model(lambda: self.song(), lambda *a: None, table=TABLE).build()
        leaf = leaf_of(batch, "/live/scenes/0/tempo")
        self.assertIsNotNone(leaf)
        self.assertEqual((leaf[5], leaf[6]), (20.0, 999.0), "the range Live takes, as for the song's tempo")

    def test_a_disabled_scene_still_publishes_the_minus_one_live_reports(self):
        """The range says what a client may write; it must not rewrite what
        Live reports. A disabled scene reads -1, outside the range."""
        song = self.song()
        batch = Model(lambda: song, lambda *a: None, table=TABLE).build()
        s = LiveServer("test", queue.SimpleQueue(), announce=False)
        s._apply_tree(batch)
        tree = json.loads(asyncio.run(s._container("/live/scenes")))
        self.assertEqual(tree["CONTENTS"]["0"]["CONTENTS"]["tempo"]["VALUE"], [-1.0])
        self.assertEqual(tree["CONTENTS"]["1"]["CONTENTS"]["tempo"]["VALUE"], [128.0])

    def test_a_value_live_reports_outside_the_range_is_not_moved(self):
        song = self.song()
        s = LiveServer("test", queue.SimpleQueue(), announce=False)
        s._apply_tree(Model(lambda: song, lambda *a: None, table=TABLE).build())
        s.from_live("/live/scenes/1/tempo", (-1.0,))     # the scene's tempo was switched off
        s._step(1.0)
        self.assertEqual(s.core.values["/live/scenes/1/tempo"], (-1.0,))


class ScaleName(unittest.TestCase):
    """Live takes one of its named scales. The names live in the docstring of
    the table, so they are only published when the table was built in the Live
    that is running."""

    def song(self):
        song = song_with()
        song.tracks, song.scenes = [], []
        song.master_track = Track(song, name="Main", mute=False, is_showing_chains=False, can_show_chains=False)
        return song

    def test_the_names_are_read_from_the_table_s_docstring(self):
        from app.lom import scale_names
        self.assertEqual(scale_names(SCALES), ("Major", "Minor", "Dorian"))

    def test_the_names_are_published_when_the_table_matches_the_running_live(self):
        batch = Model(lambda: self.song(), lambda *a: None, table=TABLE, live="12.4.6").build()
        leaf = leaf_of(batch, "/live/scale_name")
        self.assertEqual(leaf[1], "Menu")
        self.assertEqual(leaf[9], ("Major", "Minor", "Dorian"))

    def test_nothing_is_published_from_a_table_built_in_another_live(self):
        """The table here was built in 12.4.6; under another Live its list of
        scales cannot be trusted, so the property stays a plain string."""
        batch = Model(lambda: self.song(), lambda *a: None, table=TABLE, live="12.4.7").build()
        leaf = leaf_of(batch, "/live/scale_name")
        self.assertEqual(leaf[1], "Str")
        self.assertIsNone(leaf[9])

    def test_a_menu_property_reads_as_its_name(self):
        """What Live reports for a Menu is the name itself: a listener's
        report, the answer to a write and a read all go through read()."""
        model = Model(lambda: self.song(), lambda *a: None, table=TABLE, live="12.4.6")
        model.build()
        prop = model.props["/live/scale_name"]
        self.assertEqual(prop.kind, "Menu")
        self.assertEqual(prop.get(), ("Major",))

    def test_a_menu_leaf_publishes_its_values_as_a_range(self):
        s = LiveServer("test", queue.SimpleQueue(), announce=False)
        s._apply_tree(Model(lambda: self.song(), lambda *a: None, table=TABLE, live="12.4.6").build())
        node = json.loads(s.core.http("/live/scale_name", {"VALUE": ""}).body)
        self.assertEqual(node["VALUE"], ["Major"])
        tree = json.loads(asyncio.run(s._container("/live")))
        self.assertEqual(tree["CONTENTS"]["scale_name"]["RANGE"], [{"VALS": ["Major", "Minor", "Dorian"]}])


if __name__ == "__main__":
    unittest.main()
