# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The common schema beside the object model (docs/schema.md, docs/decisions.md):
each address of the schema is an alias of a property of the object model, a
write on one reads back on the other with no echo to the writer, and a client
that listens to both receives every change on each.

The device is app/server.py's LiveServer with the core, Live's side
app/live.py's LiveSide, on a fake set whose objects call their listeners
when a property changes and keep floats as float32, as Live does.

    .venv/bin/python -m unittest discover tests
"""

import asyncio
import json
import math
import os
import queue
import struct
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live as livectl  # noqa: E402

livectl.vendor_paths()

from prism_oscquery.osc import decode_packet  # noqa: E402
from prism_oscquery.server import SendBinary, SendText  # noqa: E402

from app import schema  # noqa: E402
from app.introspect import class_name  # noqa: E402
from app.live import LiveSide  # noqa: E402
from app.lom import Model  # noqa: E402
from app.server import LiveServer  # noqa: E402


def f32(x):
    return struct.unpack(">f", struct.pack(">f", x))[0]


class Obj:
    """A Live object: a pointer, a parent, listeners called at once when a
    property changes, floats kept as float32."""

    count = 0

    def __init__(self, parent=None, **values):
        Obj.count += 1
        object.__setattr__(self, "_live_ptr", Obj.count)
        object.__setattr__(self, "heard", {})
        object.__setattr__(self, "canonical_parent", parent)
        for k, v in values.items():
            object.__setattr__(self, k, v)

    def __getattr__(self, name):
        if name.startswith("add_") and name.endswith("_listener"):
            return lambda callback: self.heard.setdefault(name[4:-9], []).append(callback)
        if name.startswith("remove_") and name.endswith("_listener"):
            return lambda callback: self.heard[name[7:-9]].remove(callback)
        raise AttributeError(name)

    def __setattr__(self, name, value):
        if isinstance(value, float):
            value = f32(value)
        object.__setattr__(self, name, value)
        self.fire(name)

    def fire(self, name):
        for callback in list(self.heard.get(name, ())):
            callback()


class Song(Obj):
    pass


class Track(Obj):
    def get_data(self, key, default):
        return self.__dict__.get("data", {}).get(key, default)

    def set_data(self, key, value):
        self.__dict__.setdefault("data", {})[key] = value
        Track.writes.append((self._live_ptr, key, value))

    writes = []


class MixerDevice(Obj):
    pass


class Device(Obj):
    pass


class DeviceParameter(Obj):
    """value from min to max; display_value as Live shows it. A volume shows
    dB = 40 (value - 0.85), -inf at its minimum, a law of this test only."""

    def __getattribute__(self, name):
        if name == "display_value":
            d = object.__getattribute__(self, "__dict__")
            if d.get("db"):
                v = d["value"]
                return float("-inf") if v <= d["min"] else f32((v - 0.85) * 40.0)
            return d["value"]
        return object.__getattribute__(self, name)

    def __setattr__(self, name, value):
        if name == "display_value" and self.__dict__.get("db"):
            Obj.__setattr__(self, "value", min(self.max, max(self.min, 0.85 + float(value) / 40.0)))
            self.fire("display_value")
            return
        Obj.__setattr__(self, name, value)
        if name == "value":
            self.fire("display_value")


for cls in (Song, Track, MixerDevice, Device, DeviceParameter):
    cls.__module__ = cls.__qualname__ = cls.__name__


def prop(settable=True, observe=True):
    return {"set": settable, "observe": observe, "doc": ""}


TABLE = {"classes": {
    class_name(Song): {"properties": {"tempo": prop(), "is_playing": prop(), "record_mode": prop(),
                                      "current_song_time": prop(), "loop": prop(), "tracks": prop(False),
                                      "master_track": prop(False)}, "functions": {}},
    class_name(Track): {"properties": {"name": prop(), "mute": prop(), "solo": prop(), "arm": prop(),
                                       "mixer_device": prop(False, False), "devices": prop(False)},
                        "functions": {}},
    class_name(MixerDevice): {"properties": {"volume": prop(False, False), "panning": prop(False, False),
                                             "sends": prop(False)}, "functions": {}},
    class_name(Device): {"properties": {"name": prop(), "parameters": prop(False)}, "functions": {}},
    class_name(DeviceParameter): {"properties": {"name": prop(False, False), "value": prop(),
                                                 "display_value": prop(), "min": prop(False, False),
                                                 "max": prop(False, False), "is_quantized": prop(False, False)},
                                  "functions": {}},
}}


def parameter(parent, name, lo, hi, value, db=False, quantized=False):
    return DeviceParameter(parent, name=name, min=float(lo), max=float(hi), value=f32(float(value)), db=db,
                           is_quantized=quantized)


def track(song, name, first_parameter="Device On"):
    t = Track(song, name=name, mute=False, solo=False, arm=False)
    mixer = MixerDevice(t)
    mixer.__dict__.update(volume=parameter(mixer, "Track Volume", 0.0, 1.0, 0.85, db=True),
                          panning=parameter(mixer, "Track Panning", -1.0, 1.0, 0.0),
                          sends=[parameter(mixer, "A-Return", 0.0, 1.0, 0.0, db=True)])
    eq = Device(t, name="EQ Eight")
    eq.__dict__["parameters"] = [parameter(eq, first_parameter, 0.0, 1.0, 1.0, quantized=True),
                                 parameter(eq, "1 Frequency A", 10.0, 22000.0, 1000.0)]
    t.__dict__.update(mixer_device=mixer, devices=[eq])
    return t


class Set:
    """The server and Live's side on a set of two tracks and a main track.
    Clients are names; what each receives is kept per client."""

    def __init__(self, track_guid=True, stored=(), first_parameter="Device On"):
        self.song = Song(tempo=120.0, is_playing=False, record_mode=False, current_song_time=8.0, loop=False)
        self.song.__dict__["tracks"] = [track(self.song, "Bass", first_parameter), track(self.song, "Drums")]
        for t, guid in zip(self.song.tracks, stored):       # what the set holds when it is opened
            if guid:
                t.__dict__["data"] = {schema.GUID_KEY: guid}
        main = Track(self.song, name="Main")
        mixer = MixerDevice(main)
        mixer.__dict__.update(volume=parameter(mixer, "Master Volume", 0.0, 1.0, 0.85, db=True),
                              panning=parameter(mixer, "Master Panning", -1.0, 1.0, 0.0), sends=[])
        main.__dict__.update(mixer_device=mixer, devices=[])
        self.song.__dict__["master_track"] = main
        self.lines = []
        self.guids = schema.Guids(write=track_guid)
        self.model = Model(lambda: self.song, self.lines.append, table=TABLE, guids=self.guids)
        self.wire = queue.SimpleQueue()
        self.server = LiveServer("test", self.wire, announce=False)
        self.server._apply_tree(self.model.build())
        self.live = LiveSide(self.model, self.server, self.lines.append, self.wire)
        self.received = {}          # client -> [(address, values)]
        self.texts = {}             # client -> [text]
        self.ports = 1000
        self.now = 0.0
        original = self.server._do

        def do(actions):
            actions = list(actions)
            for a in actions:
                if isinstance(a, SendBinary):
                    self.received.setdefault(a.client, []).extend(
                        (m.address, tuple(m.args)) for m in decode_packet(a.data))
                elif isinstance(a, SendText):
                    self.texts.setdefault(a.client, []).append(a.text)
            original(actions)

        self.server._do = do

    def connect(self, who):
        self.ports += 1
        self.server._do(self.server.core.ws_open(who, 0.0, "198.51.100.1", self.ports))

    def listen(self, who, *addresses, command="LISTEN"):
        for address in addresses:
            self.server._do(self.server.core.ws_text(who, json.dumps({"COMMAND": command, "DATA": address}),
                                                     self.now))
        self.settle()

    def write(self, who, address, value):
        """A client's write over the WebSocket, as an OSC message."""
        from prism_oscquery.osc import encode_message
        leaf = self.server.core.leaves[address]
        tag = leaf.spec.typetags[0]
        if tag == "T":
            data = encode_message(address, (bool(value),), "T" if value else "F")
        else:
            data = encode_message(address, (value,), tag)
        self.server._do(self.server.core.ws_binary(who, data, self.now))
        self.settle()

    def settle(self):
        """The server's and Live's ticks until nothing is left to do."""
        for _ in range(6):
            self.now += 0.02
            self.server._step(self.now)
            self.live.tick()
            self.server._step(self.now)

    def take(self, who):
        got, self.received[who] = self.received.get(who, []), []
        return got

    def value(self, address):
        return self.server.core.values.get(address)


def values_of(got, address):
    return [v[0] for a, v in got if a == address]


class Addresses(unittest.TestCase):
    """Every leaf of the schema names its property of the object model."""

    CASES = {
        "/transport/play": "/live/is_playing", "/transport/stop": "/live/is_playing",
        "/transport/record": "/live/record_mode", "/transport/position": "/live/current_song_time",
        "/transport/tempo": "/live/tempo", "/transport/loop": "/live/loop",
        "/tracks/1/name": "/live/tracks/0/name", "/tracks/12/mute": "/live/tracks/11/mute",
        "/tracks/1/solo": "/live/tracks/0/solo", "/tracks/1/arm": "/live/tracks/0/arm",
        "/tracks/2/volume": "/live/tracks/1/mixer_device/volume/display_value",
        "/tracks/2/pan": "/live/tracks/1/mixer_device/panning/value",
        "/tracks/2/sends/3/volume": "/live/tracks/1/mixer_device/sends/2/display_value",
        "/tracks/1/fx/2/name": "/live/tracks/0/devices/1/name",
        "/tracks/1/fx/2/enabled": "/live/tracks/0/devices/1/parameters/0/value",
        "/tracks/1/fx/2/params/5": "/live/tracks/0/devices/1/parameters/5/value",
        "/master/volume": "/live/master_track/mixer_device/volume/display_value",
        "/master/pan": "/live/master_track/mixer_device/panning/value",
        "/master/fx/1/params/1": "/live/master_track/devices/0/parameters/1/value",
    }

    def test_each_schema_address_names_its_object_model_property(self):
        for address, lom in self.CASES.items():
            self.assertEqual(schema.lom_of(address), lom, address)

    def test_what_is_not_in_the_schema_names_nothing(self):
        for address in ("/tracks/0/name", "/tracks/01/mute", "/tracks/1/guid", "/tracks/1/sends/1/pan",
                        "/master/name", "/master/sends/1/volume", "/tracks/1/fx/1/params/0", "/tempo",
                        "/live/tempo", "/tracks/1/fx/1/guid"):
            self.assertIsNone(schema.lom_of(address), address)

    def test_containers_follow_from_0_to_1(self):
        for lom, mine in (("/live/tracks/0", "/tracks/1"), ("/live/master_track", "/master"),
                          ("/live/tracks/4/mixer_device/sends/0", "/tracks/5/sends/1"),
                          ("/live/tracks/4/devices/2", "/tracks/5/fx/3"),
                          ("/live/master_track/devices/0", "/master/fx/1"),
                          ("/live/tracks/4/devices/2/parameters/0", "/tracks/5/fx/3/enabled"),
                          ("/live/tracks/4/devices/2/parameters/7", "/tracks/5/fx/3/params/7")):
            self.assertEqual(schema.container_in_schema(lom), mine, lom)
        for lom in ("/live/return_tracks/0", "/live/tracks/0/devices/0/chains/0", "/live/scenes/0",
                    "/live/tracks/0/clip_slots/0"):
            self.assertIsNone(schema.container_in_schema(lom), lom)


class Tree(unittest.TestCase):
    def setUp(self):
        self.s = Set()
        self.tree = json.loads(asyncio.run(self.s.server._container("/")))

    def node(self, address):
        n = self.tree
        for part in address.strip("/").split("/"):
            n = n["CONTENTS"][part]
        return n

    def test_the_object_model_stays_whole_under_live(self):
        for address in ("/live/tempo", "/live/tracks/0/mute", "/live/tracks/1/mixer_device/volume/value",
                        "/live/tracks/0/devices/0/parameters/1/display_value", "/live/master_track/name"):
            self.assertIn(address, self.s.server.core.leaves, address)
        self.assertEqual(sorted(self.tree["CONTENTS"]), ["live", "master", "tracks", "transport"])

    def test_the_schema_leaves_carry_its_types_ranges_and_units(self):
        tempo = self.node("/transport/tempo")
        self.assertEqual((tempo["TYPE"], tempo["ACCESS"], tempo["UNIT"], tempo["VALUE"]), ("f", 3, ["time.bpm"], [120.0]))
        volume = self.node("/tracks/1/volume")
        self.assertEqual((volume["UNIT"], volume["RANGE"]), (["gain.db"], [{"MIN": -70.0, "MAX": 12.0}]))
        self.assertAlmostEqual(volume["VALUE"][0], 0.0, places=4)     # the float32 of 0.85, at unity
        self.assertEqual(self.node("/tracks/1/pan")["RANGE"], [{"MIN": -1.0, "MAX": 1.0}])
        self.assertEqual(self.node("/tracks/1/sends/1/volume")["VALUE"], [-70.0])      # Live's -inf
        self.assertEqual(self.node("/transport/position")["VALUE"], [4.0])     # 8 beats at 120 bpm
        self.assertEqual(self.node("/transport/stop")["TYPE"], "T")         # stopped
        self.assertEqual(self.node("/tracks/2/name")["VALUE"], ["Drums"])
        self.assertEqual((self.node("/tracks/1/fx/1/name")["VALUE"], self.node("/tracks/1/fx/1/name")["ACCESS"]),
                         (["EQ Eight"], 1))
        self.assertEqual(self.node("/tracks/1/fx/1/enabled")["TYPE"], "T")
        param = self.node("/tracks/1/fx/1/params/1")
        self.assertEqual((param["DESCRIPTION"], param["RANGE"]), ("1 Frequency A", [{"MIN": 0.0, "MAX": 1.0}]))
        self.assertAlmostEqual(param["VALUE"][0], (1000.0 - 10.0) / (22000.0 - 10.0), places=6)
        self.assertAlmostEqual(self.node("/master/volume")["VALUE"][0], 0.0, places=4)

    def test_a_guid_is_served_without_a_value_and_nothing_is_written_when_the_set_loads(self):
        self.assertNotIn("VALUE", self.node("/tracks/1/guid"))
        self.assertEqual((self.node("/tracks/1/guid")["ACCESS"], self.node("/tracks/1/guid")["TYPE"]), (1, "s"))
        self.assertEqual(self.s.guids.written, 0)

    def test_reading_the_tree_leaves_the_guids_out_of_what_live_is_asked(self):
        self.assertNotIn("/tracks/1/guid", self.s.server._not_fresh("/"))
        self.assertNotIn("/tracks/1/guid", self.s.server._not_fresh("/tracks/1"))
        self.assertEqual(self.s.server._not_fresh("/tracks/1/guid"), ["/tracks/1/guid"])

    def test_no_guid_leaf_when_the_setting_is_off(self):
        s = Set(track_guid=False)
        self.assertNotIn("/tracks/1/guid", s.server.core.leaves)
        self.assertIn("/tracks/1/name", s.server.core.leaves)

    def test_a_first_parameter_that_is_not_device_on_is_only_under_live(self):
        # decided by Julien Bayle on 2026-12-20: no `enabled`, no `params/0`, the indices stay Live's
        s = Set(first_parameter="Gain")
        leaves = s.server.core.leaves
        self.assertNotIn("/tracks/1/fx/1/enabled", leaves)
        self.assertNotIn("/tracks/1/fx/1/params/0", leaves)
        self.assertIn("/tracks/1/fx/1/params/1", leaves)
        self.assertIn("/live/tracks/0/devices/0/parameters/0/value", leaves)
        self.assertIn("/tracks/2/fx/1/enabled", leaves)


class BothWays(unittest.TestCase):
    """A write on one address reads back on the other, with no echo to the
    writer, and a client that listens to both gets each change on each."""

    PAIRS = [  # schema address, object model address, a value to write on each, as the schema shows it
        ("/transport/tempo", "/live/tempo", 133.0, 96.5),
        ("/tracks/1/volume", "/live/tracks/0/mixer_device/volume/display_value", -6.0, -12.25),
        ("/tracks/2/pan", "/live/tracks/1/mixer_device/panning/value", -0.5, 0.25),
        ("/tracks/1/mute", "/live/tracks/0/mute", True, True),      # from False: a change either way
        ("/tracks/2/name", "/live/tracks/1/name", "Keys", "Pads"),
        ("/tracks/1/sends/1/volume", "/live/tracks/0/mixer_device/sends/0/display_value", -3.0, -9.0),
    ]

    def setUp(self):
        self.s = Set()
        for who in ("writer", "other"):
            self.s.connect(who)

    def both(self, schema_address, lom_address):
        self.s.listen("writer", schema_address, lom_address)
        self.s.listen("other", schema_address, lom_address)
        self.s.take("writer"), self.s.take("other")

    def test_a_write_on_the_schema_reads_back_on_the_object_model_without_echo(self):
        for mine, lom, value, _ in self.PAIRS:
            with self.subTest(address=mine):
                self.both(mine, lom)
                self.s.write("writer", mine, value)
                writer, other = self.s.take("writer"), self.s.take("other")
                self.assertEqual(values_of(writer, mine), [], f"echo of {mine} to its writer")
                self.assertEqual(len(values_of(writer, lom)), 1, f"{lom} not sent to the writer")
                self.assertEqual(values_of(other, mine), [value])
                self.assertEqual(len(values_of(other, lom)), 1)
                self.assertEqual(self.s.value(mine), (value,))

    def test_a_write_on_the_object_model_reads_back_on_the_schema_without_echo(self):
        for mine, lom, _, value in self.PAIRS:
            with self.subTest(address=lom):
                self.both(mine, lom)
                self.s.write("writer", lom, value)
                writer, other = self.s.take("writer"), self.s.take("other")
                self.assertEqual(values_of(writer, lom), [], f"echo of {lom} to its writer")
                self.assertEqual(len(values_of(writer, mine)), 1, f"{mine} not sent to the writer")
                self.assertEqual(len(values_of(other, lom)), 1)
                got = values_of(other, mine)
                self.assertEqual(len(got), 1)
                if isinstance(value, float):
                    self.assertAlmostEqual(got[0], value, places=4)
                else:
                    self.assertEqual(got[0], value)

    def test_a_change_in_live_reaches_both_addresses(self):
        mine, lom = "/tracks/1/volume", "/live/tracks/0/mixer_device/volume/value"
        self.s.listen("other", mine, lom, "/transport/tempo", "/live/tempo")
        self.s.take("other")
        self.s.song.tracks[0].mixer_device.volume.value = 0.75      # moved in Live
        self.s.song.tempo = 140.0
        self.s.settle()
        got = self.s.take("other")
        self.assertAlmostEqual(values_of(got, mine)[0], -4.0, places=4)
        self.assertAlmostEqual(values_of(got, lom)[0], 0.75, places=6)
        self.assertEqual((values_of(got, "/transport/tempo"), values_of(got, "/live/tempo")), ([140.0], [140.0]))

    def test_normalized_parameters_both_ways(self):
        mine, lom = "/tracks/1/fx/1/params/1", "/live/tracks/0/devices/0/parameters/1/value"
        self.both(mine, lom)
        self.s.write("writer", mine, 0.5)
        writer, other = self.s.take("writer"), self.s.take("other")
        self.assertEqual(values_of(writer, mine), [])
        self.assertAlmostEqual(values_of(writer, lom)[0], 10.0 + 0.5 * 21990.0, places=1)
        self.assertEqual(values_of(other, mine), [0.5])
        self.s.write("writer", lom, 22000.0)
        writer, other = self.s.take("writer"), self.s.take("other")
        self.assertEqual(values_of(writer, lom), [])
        self.assertEqual(values_of(writer, mine), [1.0])

    def test_enabled_is_the_device_on_switch(self):
        mine, lom = "/tracks/1/fx/1/enabled", "/live/tracks/0/devices/0/parameters/0/value"
        self.both(mine, lom)
        self.s.write("writer", mine, False)
        self.assertEqual(self.s.song.tracks[0].devices[0].parameters[0].value, 0.0)
        writer, other = self.s.take("writer"), self.s.take("other")
        self.assertEqual((values_of(writer, mine), values_of(writer, lom)), ([], [0.0]))
        self.assertEqual(values_of(other, mine), [False])

    def test_play_and_stop_are_one_property(self):
        self.s.listen("writer", "/transport/play", "/transport/stop", "/live/is_playing")
        self.s.listen("other", "/transport/play", "/transport/stop", "/live/is_playing")
        self.s.take("writer"), self.s.take("other")
        self.s.write("writer", "/transport/play", True)
        self.assertTrue(self.s.song.is_playing)
        writer, other = self.s.take("writer"), self.s.take("other")
        self.assertEqual(values_of(writer, "/transport/play"), [])
        self.assertEqual((values_of(writer, "/transport/stop"), values_of(writer, "/live/is_playing")), ([False], [True]))
        self.assertEqual(values_of(other, "/transport/play"), [True])
        self.s.write("other", "/transport/stop", False)     # does nothing
        self.assertTrue(self.s.song.is_playing)
        self.s.write("other", "/transport/stop", True)
        self.assertFalse(self.s.song.is_playing)
        self.assertEqual(values_of(self.s.take("writer"), "/transport/play"), [False])

    def test_position_in_seconds(self):
        self.both("/transport/position", "/live/current_song_time")
        self.s.write("writer", "/transport/position", 10.0)
        self.assertAlmostEqual(self.s.song.current_song_time, 20.0, places=4)     # beats at 120 bpm
        writer = self.s.take("writer")
        self.assertEqual(values_of(writer, "/transport/position"), [])
        self.assertAlmostEqual(values_of(writer, "/live/current_song_time")[0], 20.0, places=4)

    def test_silence(self):
        mine = "/tracks/1/volume"
        self.both(mine, "/live/tracks/0/mixer_device/volume/value")
        self.s.write("writer", mine, -70.0)
        volume = self.s.song.tracks[0].mixer_device.volume
        self.assertEqual(volume.value, volume.min)
        self.assertEqual(self.s.value(mine), (-70.0,))
        self.assertEqual(values_of(self.s.take("writer"), mine), [])

    def test_one_live_listener_while_either_address_is_listened(self):
        volume = self.s.song.tracks[0].mixer_device.volume
        mine, lom = "/tracks/1/volume", "/live/tracks/0/mixer_device/volume/display_value"
        self.s.listen("other", mine, lom)
        self.assertEqual(len(volume.heard["display_value"]), 1)
        self.s.listen("other", lom, command="IGNORE")
        self.assertEqual(len(volume.heard["display_value"]), 1, "the schema still listens")
        self.s.song.tracks[0].mixer_device.volume.value = 0.65
        self.s.settle()
        got = self.s.take("other")
        self.assertEqual(values_of(got, lom), [])
        self.assertAlmostEqual(values_of(got, mine)[-1], -8.0, places=4)
        self.s.listen("other", mine, command="IGNORE")
        self.assertEqual(volume.heard["display_value"], [])


class Structure(unittest.TestCase):
    def test_a_track_inserted_renames_the_schema_tracks_after_it(self):
        s = Set()
        s.connect("c")
        s.listen("c", "/tracks/2/mute")
        drums = s.song.tracks[1]
        s.song.__dict__["tracks"] = [s.song.tracks[0], track(s.song, "New"), drums]
        s.song.fire("tracks")
        s.settle()
        texts = [json.loads(t) for t in s.texts.get("c", [])]
        renamed = [t["DATA"] for t in texts if t["COMMAND"] == "PATH_RENAMED"]
        self.assertIn({"OLD": "/tracks/2", "NEW": "/tracks/3"}, renamed)
        self.assertIn({"OLD": "/live/tracks/1", "NEW": "/live/tracks/2"}, renamed)
        added = [t["DATA"] for t in texts if t["COMMAND"] == "PATH_ADDED"]
        self.assertIn("/tracks/2", added)
        self.assertEqual(s.value("/tracks/2/name"), ("New",))
        s.take("c")
        drums.mute = True
        s.settle()
        self.assertEqual(values_of(s.take("c"), "/tracks/3/mute"), [True])      # its listener followed it


class Guid(unittest.TestCase):
    def setUp(self):
        Track.writes.clear()
        self.s = Set()

    def read(self, *addresses):
        got = {}

        class Ticket:
            abandoned = False

            def answer(_self, values, numbers):
                got.update(zip(addresses, values))

        self.s.wire.put(("read", addresses, Ticket(), self.s.model.generation))
        self.s.live.tick()
        return got

    def test_written_once_when_a_client_reads_it_and_kept(self):
        first = self.read("/tracks/1/guid")["/tracks/1/guid"]
        self.assertRegex(first, r"^[0-9a-f]{32}$")
        self.assertEqual(Track.writes, [(self.s.song.tracks[0]._live_ptr, schema.GUID_KEY, first)])
        self.assertEqual(self.read("/tracks/1/guid")["/tracks/1/guid"], first)
        self.assertEqual(len(Track.writes), 1)
        self.assertEqual(self.s.song.tracks[1].get_data(schema.GUID_KEY, None), None, "the other track untouched")

    def get(self, address):
        """GET <address>?VALUE through the server's HTTP answer, Live's side ticking meanwhile."""
        class Request:
            def __init__(self, path):
                self.path, self.headers = path, {}

        async def run():
            answer = asyncio.ensure_future(self.s.server._http(None, Request(f"{address}?VALUE")))
            for _ in range(200):
                if answer.done():
                    break
                await asyncio.sleep(0)
                self.s.live.tick()
            return await answer
        response = asyncio.run(run())
        self.s.settle()
        return response

    def test_written_by_a_get_of_its_value(self):
        response = self.get("/tracks/2/guid")
        self.assertEqual(response.status_code, 200)
        stored = self.s.song.tracks[1].get_data(schema.GUID_KEY, None)
        self.assertRegex(stored, r"^[0-9a-f]{32}$")
        self.assertEqual(json.loads(response.body)["VALUE"], [stored])
        self.assertEqual(Track.writes, [(self.s.song.tracks[1]._live_ptr, schema.GUID_KEY, stored)])

    def test_a_listen_writes_nothing_and_sends_nothing_until_a_get_stores_it(self):
        self.s.connect("c")
        self.s.listen("c", "/tracks/2/guid")
        self.assertEqual(Track.writes, [])
        self.assertEqual(self.s.guids.written, 0)
        self.assertEqual(values_of(self.s.take("c"), "/tracks/2/guid"), [])
        self.assertIsNone(self.s.value("/tracks/2/guid"))
        self.assertEqual(self.s.server._not_fresh("/tracks/2/guid"), ["/tracks/2/guid"], "a GET still asks Live")
        self.s.connect("other")
        response = self.get("/tracks/2/guid")
        stored = self.s.song.tracks[1].get_data(schema.GUID_KEY, None)
        self.assertEqual(json.loads(response.body)["VALUE"], [stored])
        self.assertEqual(len(Track.writes), 1)
        self.assertEqual(values_of(self.s.take("c"), "/tracks/2/guid"), [stored], "the listener gets it once it exists")
        self.assertEqual(values_of(self.s.take("other"), "/tracks/2/guid"), [], "a client not listening gets nothing")

    def test_a_query_on_the_websocket_writes_no_guid(self):
        # prism-oscquery 0.6.0 answers <address>?VALUE&FULL_PATH on the WebSocket, from what the
        # server holds, and its client sends one behind each LISTEN: no guid is stored by it
        self.s.connect("c")
        self.s.server._do(self.s.server.core.ws_text("c", "/tracks/2/guid?VALUE&FULL_PATH", self.s.now))
        self.s.settle()
        self.assertEqual(Track.writes, [])
        self.assertEqual(self.s.guids.written, 0)
        texts = [json.loads(t) for t in self.s.texts.get("c", []) if '"FULL_PATH"' in t and "COMMAND" not in t]
        self.assertEqual(texts, [{"FULL_PATH": "/tracks/2/guid"}])

    def test_a_client_listening_to_every_leaf_writes_no_guid(self):
        self.s.connect("c")
        self.s.listen("c", *sorted(self.s.server.core.leaves))
        self.assertEqual(Track.writes, [])
        self.assertEqual(self.s.guids.written, 0)
        self.assertEqual([a for a, _ in self.s.take("c") if a.endswith("/guid")], [])
        for t in self.s.song.tracks:
            self.assertIsNone(t.get_data(schema.GUID_KEY, None))

    def test_a_listen_on_a_stored_guid_writes_nothing_and_a_get_reads_it_back(self):
        Track.writes.clear()
        self.s = Set(stored=("b" * 32, ""))
        self.s.connect("c")
        self.s.listen("c", "/tracks/1/guid", "/tracks/2/guid")
        self.assertEqual(json.loads(self.get("/tracks/1/guid").body)["VALUE"], ["b" * 32])
        self.assertEqual(Track.writes, [])
        self.assertEqual(values_of(self.s.take("c"), "/tracks/1/guid"), [], "unchanged: nothing to send")

    def test_a_stored_guid_is_served_when_the_set_loads_and_not_written_again(self):
        Track.writes.clear()
        self.s = Set(stored=("b" * 32, "c" * 32))
        tree = json.loads(asyncio.run(self.s.server._container("/tracks")))
        self.assertEqual(tree["CONTENTS"]["1"]["CONTENTS"]["guid"]["VALUE"], ["b" * 32])
        self.assertEqual(self.read("/tracks/2/guid")["/tracks/2/guid"], "c" * 32)
        self.assertEqual(Track.writes, [])

    def test_two_tracks_saved_with_one_guid_keep_it_for_the_first(self):
        Track.writes.clear()
        self.s = Set(stored=("d" * 32, "d" * 32))
        self.assertEqual(self.s.value("/tracks/1/guid"), ("d" * 32,))
        self.assertNotIn("/tracks/2/guid", self.s.server.core.values)
        self.assertNotEqual(self.read("/tracks/2/guid")["/tracks/2/guid"], "d" * 32)

    def test_a_duplicated_track_is_given_a_new_guid(self):
        original = self.read("/tracks/1/guid")["/tracks/1/guid"]
        copy = track(self.s.song, "Bass copy")
        copy.__dict__["data"] = {schema.GUID_KEY: original}      # Live copies set_data with the track
        tracks = self.s.song.tracks
        self.s.song.__dict__["tracks"] = [tracks[0], copy, tracks[1]]
        self.s.song.fire("tracks")
        self.s.settle()
        self.assertEqual(self.read("/tracks/1/guid")["/tracks/1/guid"], original)
        fresh = self.read("/tracks/2/guid")["/tracks/2/guid"]
        self.assertNotEqual(fresh, original)
        self.assertEqual(copy.get_data(schema.GUID_KEY, None), fresh)

    def test_nothing_is_written_when_the_setting_is_off(self):
        s = Set(track_guid=False)
        Track.writes.clear()
        self.s = s
        self.assertEqual(self.read("/tracks/1/guid"), {"/tracks/1/guid": None})
        self.assertEqual(Track.writes, [])



class FromFile(unittest.TestCase):
    """/tracks/<n>/guid_from_file, read only: true when the track's guid was read from the set
    as it was opened, false when it has none yet or it was stored in this session (decided
    2026-11-26, docs/track-identity.md, option A). Reading it writes nothing."""

    read, get = Guid.read, Guid.get

    def setUp(self):
        Track.writes.clear()

    def from_file(self, n):
        return json.loads(self.get(f"/tracks/{n}/guid_from_file").body)["VALUE"]

    def test_a_guid_read_from_the_set_is_from_the_file_and_one_absent_is_not(self):
        self.s = Set(stored=("b" * 32, ""))
        self.assertEqual(self.from_file(1), [True])
        self.assertEqual(self.from_file(2), [False])
        self.assertEqual(Track.writes, [], "reading it stores no guid")
        self.assertEqual(self.s.guids.written, 0)

    def test_served_in_the_tree_read_only_beside_the_guid(self):
        self.s = Set(stored=("b" * 32, ""))
        tree = json.loads(asyncio.run(self.s.server._container("/tracks")))
        one, two = tree["CONTENTS"]["1"]["CONTENTS"], tree["CONTENTS"]["2"]["CONTENTS"]
        self.assertEqual((one["guid_from_file"]["TYPE"], one["guid_from_file"]["ACCESS"]), ("T", 1))
        self.assertEqual(one["guid_from_file"]["VALUE"], [True])
        self.assertEqual(two["guid_from_file"]["TYPE"], "F")
        self.assertEqual(Track.writes, [])

    def test_a_guid_stored_in_this_session_is_not_from_the_file(self):
        self.s = Set()
        self.assertEqual(self.from_file(1), [False])
        stored = self.read("/tracks/1/guid")["/tracks/1/guid"]
        self.assertRegex(stored, r"^[0-9a-f]{32}$")
        self.assertEqual(self.from_file(1), [False], "stored now, not in the saved file yet")

    def test_of_two_tracks_saved_with_one_guid_only_the_first_is_from_the_file(self):
        self.s = Set(stored=("d" * 32, "d" * 32))
        self.assertEqual(self.from_file(1), [True])
        self.assertEqual(self.from_file(2), [False])

    def test_a_duplicate_holding_a_copied_guid_is_not_from_the_file(self):
        self.s = Set(stored=("e" * 32, ""))
        copy = track(self.s.song, "Bass copy")
        copy.__dict__["data"] = {schema.GUID_KEY: "e" * 32}     # Live copies set_data with the track
        tracks = self.s.song.tracks
        self.s.song.__dict__["tracks"] = [tracks[0], copy, tracks[1]]
        self.s.song.fire("tracks")
        self.s.settle()
        self.assertEqual(self.from_file(1), [True])
        self.assertEqual(self.from_file(2), [False])

    def test_a_track_that_comes_back_with_a_guid_of_this_session_is_not_from_the_file(self):
        self.s = Set()
        stored = self.read("/tracks/1/guid")["/tracks/1/guid"]
        bass, drums = self.s.song.tracks
        self.s.song.__dict__["tracks"] = [drums]                # deleted
        self.s.song.fire("tracks")
        self.s.settle()
        back = track(self.s.song, "Bass")                       # undone: another object, the same data
        back.__dict__["data"] = {schema.GUID_KEY: stored}
        self.s.song.__dict__["tracks"] = [back, drums]
        self.s.song.fire("tracks")
        self.s.settle()
        self.assertEqual(self.read("/tracks/1/guid")["/tracks/1/guid"], stored)
        self.assertEqual(self.from_file(1), [False])

    def test_a_listen_writes_nothing_and_it_does_not_change(self):
        self.s = Set(stored=("b" * 32, ""))
        self.s.connect("c")
        self.s.listen("c", "/tracks/1/guid_from_file", "/tracks/2/guid_from_file")
        self.assertEqual(Track.writes, [])
        self.assertEqual(self.s.value("/tracks/1/guid_from_file"), (True,))
        self.assertEqual(self.s.value("/tracks/2/guid_from_file"), (False,))
        self.read("/tracks/2/guid")                             # a guid stored now: still not from the file
        self.assertEqual(values_of(self.s.take("c"), "/tracks/2/guid_from_file"), [])
        self.assertEqual(self.from_file(2), [False])

    def test_not_served_when_the_setting_is_off(self):
        self.s = Set(track_guid=False, stored=("b" * 32, ""))
        self.assertNotIn("/tracks/1/guid_from_file", self.s.server.core.leaves)
        self.assertNotIn("/tracks/1/guid", self.s.server.core.leaves)


class Conversions(unittest.TestCase):
    def test_db_serves_silence_as_minus_70_the_floor_live_reports(self):
        # Live 12.4.16, 2026-11-25 (tools/offline_auto.py, C.4): a fader at its minimum reads -70.0
        self.assertEqual(schema.SILENCE, -70.0)
        self.assertEqual(schema.DB.read(None, -70.0), -70.0)
        self.assertEqual(schema.DB.read(None, float("-inf")), -70.0)
        self.assertEqual(schema.DB.read(None, -150.0), -70.0)
        self.assertEqual(schema.DB.read(None, float("nan")), -70.0)
        self.assertEqual(schema.DB.read(None, -69.9), -69.9)
        self.assertEqual(schema.DB.read(None, -6.0), -6.0)
        self.assertTrue(schema.DB.silence(-70.0) and schema.DB.silence(-150.0) and not schema.DB.silence(-69.9))

    def test_a_quantized_parameter_is_written_on_a_step(self):
        class P:
            min, max, is_quantized = 0.0, 4.0, True

        class N:
            obj = P()
        self.assertEqual(schema.NORMALIZED.write(N, 0.6), 2.0)
        self.assertEqual(schema.NORMALIZED.write(N, 1.7), 4.0)      # bounded first

    def test_close_is_for_floats_only(self):
        self.assertTrue(schema.close(-6.00001, -6.0))
        self.assertTrue(schema.close(-29.437999725341797, -29.438127517700195))   # Live's dB, to the thousandth
        self.assertFalse(schema.close(-6.01, -6.0))
        self.assertFalse(schema.close(-6.001, -6.0))
        self.assertFalse(schema.close(True, False))
        self.assertTrue(schema.close(-22.052999496459961, -22.053510665893555))   # 0.00051 apart
        self.assertTrue(math.isclose(schema.TOLERANCE, 6e-4))


if __name__ == "__main__":
    unittest.main()
