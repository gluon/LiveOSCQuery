# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The common address schema of the DAW servers, beside Live's object model.

The object model is served complete under /live (app/lom.py). Beside it, at
the root, the schema a family of DAW servers serves
(schema/schema.json, version 1.0.0): /transport, /tracks/<n>, /master, every
index counted from 1. Each leaf of the schema is an alias of one property of
the object model, with a conversion where the units differ, and no value of
its own: a write on either address is a write of that property, and a change
of the property reaches the clients of both (docs/schema.md is the table).

    /transport/tempo                 /live/tempo
    /tracks/1/volume                 /live/tracks/0/mixer_device/volume/display_value, dB
    /tracks/1/fx/2/params/3          /live/tracks/0/devices/1/parameters/3/value, 0 to 1

The one leaf that is not an alias is /tracks/<n>/guid: Live gives a track no
identity that lasts, so one is stored in the set with Track.set_data, the
first time a client reads it by its own address (GET ?VALUE), never when a
set loads, a container is read or a client listens (Guids). Beside it,
/tracks/<n>/guid_from_file, read only, says whether that guid was read from
the set as it was opened: a guid stored in this session lasts only if the set
is saved after a change Live counts (docs/track-identity.md).

Everything here runs on Live's thread, except the address functions, which
are pure.
"""

from __future__ import annotations

import math
import re
import uuid

LIVE = "/live"                     # where the object model is served
SILENCE = -70.0                    # dB: the floor Live reports at a fader's minimum; a write at or below it silences
GUID_KEY = "liveoscquery.guid"     # the key of Track.set_data
NOTHING = object()                 # a write that changes nothing (/transport/stop false)
TOLERANCE = 6e-4                   # in the schema's units: a value read back this close to the one written is it;
                                   # over half of Live's step in dB, with float32's error: Live holds -22.053
                                   # for -22.05351 written


# -- conversions ---------------------------------------------------------------

class Same:
    """The value as Live holds it."""

    def read(self, node, value):
        return value

    def write(self, node, value):
        return value


class Not(Same):
    """/transport/stop: true while stopped; true stops, false does nothing."""

    def read(self, node, value):
        return not value

    def write(self, node, value):
        return False if value else NOTHING


class Seconds(Same):
    """Song.current_song_time is in beats; the schema's position in seconds,
    at the song's tempo. A tempo that changes along the song is not taken into
    account: the seconds are the beats at the tempo of now."""

    def read(self, node, value):
        return float(value) * 60.0 / float(node.obj.tempo)

    def write(self, node, value):
        return max(0.0, float(value)) * float(node.obj.tempo) / 60.0


class Db(Same):
    """DeviceParameter.display_value of a volume or a send, in dB as Live
    shows it. Live reports a fader at its minimum as -70.0 (Live 12.4.16,
    2026-11-25), so the schema's minimum is that floor: anything at or below
    SILENCE, -inf included, is served as SILENCE, and a write at or below it
    sets the parameter to its minimum."""

    def read(self, node, value):
        value = float(value)
        return SILENCE if not math.isfinite(value) or value <= SILENCE else value

    def write(self, node, value):
        return float(value)

    def silence(self, value):
        return float(value) <= SILENCE


class Enabled(Same):
    """The first parameter of a device, "Device On": on when at its maximum."""

    def read(self, node, value):
        return float(value) > (float(node.obj.min) + float(node.obj.max)) / 2

    def write(self, node, value):
        return float(node.obj.max if value else node.obj.min)


class Normalized(Same):
    """A device parameter's value from 0 to 1 over its min and max; a
    quantized one is written as the nearest of its steps."""

    def read(self, node, value):
        lo, hi = float(node.obj.min), float(node.obj.max)
        return 0.0 if hi == lo else (float(value) - lo) / (hi - lo)

    def write(self, node, value):
        lo, hi = float(node.obj.min), float(node.obj.max)
        raw = lo + min(1.0, max(0.0, float(value))) * (hi - lo)
        return float(round(raw)) if getattr(node.obj, "is_quantized", False) else raw


SAME, NOT, SECONDS, DB, ENABLED, NORMALIZED = Same(), Not(), Seconds(), Db(), Enabled(), Normalized()


class Alias:
    """A leaf of the schema: its address, the conversion of its property, the
    shape it is served with, and its key: what tells it from the other
    aliases of the same property (/transport/play and /transport/stop)."""

    __slots__ = ("address", "key", "conv", "kind", "readonly", "lo", "hi", "unit", "description")

    def __init__(self, address, key, conv, kind, readonly=False, lo=None, hi=None, unit="", description=""):
        self.address, self.key, self.conv, self.kind = address, key, conv, kind
        self.readonly, self.lo, self.hi, self.unit, self.description = readonly, lo, hi, unit, description

    def __repr__(self):
        return f"Alias({self.address!r})"


# -- addresses -----------------------------------------------------------------

_N = r"([1-9][0-9]*)"              # an index of the schema: from 1, no leading zero
_I = r"(0|[1-9][0-9]*)"            # an index of the object model: from 0

TRANSPORT = {"play": "is_playing", "stop": "is_playing", "record": "record_mode",
             "position": "current_song_time", "tempo": "tempo", "loop": "loop"}
TRACK = ("name", "mute", "solo", "arm")


def _track_of(schema_track):
    """/tracks/3 -> /live/tracks/2, /master -> /live/master_track."""
    if schema_track == "/master":
        return f"{LIVE}/master_track"
    return f"{LIVE}/tracks/{int(schema_track.rsplit('/', 1)[1]) - 1}"


def _track_in_schema(live_track):
    """/live/tracks/2 -> /tracks/3, /live/master_track -> /master."""
    if live_track == f"{LIVE}/master_track":
        return "/master"
    return f"/tracks/{int(live_track.rsplit('/', 1)[1]) + 1}"


_SCHEMA = [
    (re.compile(r"^/transport/(play|stop|record|position|tempo|loop)$"),
     lambda m: f"{LIVE}/{TRANSPORT[m[1]]}"),
    (re.compile(rf"^(/tracks/{_N})/(name|mute|solo|arm)$"), lambda m: f"{_track_of(m[1])}/{m[3]}"),
    (re.compile(rf"^(/tracks/{_N}|/master)/volume$"),
     lambda m: f"{_track_of(m[1])}/mixer_device/volume/display_value"),
    (re.compile(rf"^(/tracks/{_N}|/master)/pan$"),
     lambda m: f"{_track_of(m[1])}/mixer_device/panning/value"),
    (re.compile(rf"^(/tracks/{_N})/sends/{_N}/volume$"),
     lambda m: f"{_track_of(m[1])}/mixer_device/sends/{int(m[3]) - 1}/display_value"),
    (re.compile(rf"^(/tracks/{_N}|/master)/fx/{_N}/name$"),
     lambda m: f"{_track_of(m[1])}/devices/{int(m[3]) - 1}/name"),
    (re.compile(rf"^(/tracks/{_N}|/master)/fx/{_N}/enabled$"),
     lambda m: f"{_track_of(m[1])}/devices/{int(m[3]) - 1}/parameters/0/value"),
    (re.compile(rf"^(/tracks/{_N}|/master)/fx/{_N}/params/{_N}$"),
     lambda m: f"{_track_of(m[1])}/devices/{int(m[3]) - 1}/parameters/{m[4]}/value"),
]

GUID = re.compile(rf"^(/tracks/{_N})/guid$")
FROM_FILE = re.compile(rf"^(/tracks/{_N})/guid_from_file$")


def lom_of(address):
    """The object model's address an address of the schema is an alias of,
    or None. /tracks/<n>/guid and guid_from_file are not aliases: None."""
    for pattern, make in _SCHEMA:
        m = pattern.match(address)
        if m:
            return make(m)
    return None


_T = rf"({LIVE}/tracks/{_I}|{LIVE}/master_track)"
_TRACK_ONLY = rf"({LIVE}/tracks/{_I})"
_LOM_CONTAINERS = [
    (re.compile(rf"^{_TRACK_ONLY}$"), lambda m: _track_in_schema(m[1])),
    (re.compile(rf"^{LIVE}/master_track$"), lambda m: "/master"),
    (re.compile(rf"^{_TRACK_ONLY}/mixer_device/sends/{_I}$"),
     lambda m: f"{_track_in_schema(m[1])}/sends/{int(m[3]) + 1}"),
    (re.compile(rf"^{_T}/devices/{_I}$"), lambda m: f"{_track_in_schema(m[1])}/fx/{int(m[3]) + 1}"),
    # a parameter is a container in the object model and a leaf in the schema
    (re.compile(rf"^{_T}/devices/{_I}/parameters/0$"), lambda m: f"{_track_in_schema(m[1])}/fx/{int(m[3]) + 1}/enabled"),
    (re.compile(rf"^{_T}/devices/{_I}/parameters/([1-9][0-9]*)$"),
     lambda m: f"{_track_in_schema(m[1])}/fx/{int(m[3]) + 1}/params/{m[4]}"),
]


def container_in_schema(path):
    """The schema's path of a container of the object model that the schema
    has too (a track, a send, a device, a parameter), or None."""
    for pattern, make in _LOM_CONTAINERS:
        m = pattern.match(path)
        if m:
            return make(m)
    return None


def aliases(node, name):
    """The aliases of the property `name` of `node`, a node of the object
    model: [] for most. Reads the node's class and path, and for a device's
    first parameter its name."""
    path, cls = node.path, node.cls
    if path == LIVE:
        if name == "is_playing":
            return [Alias("/transport/play", "play", SAME, "Toggle"),
                    Alias("/transport/stop", "stop", NOT, "Toggle")]
        if name == "record_mode":
            return [Alias("/transport/record", "record", SAME, "Toggle")]
        if name == "current_song_time":
            return [Alias("/transport/position", "position", SECONDS, "Float", unit="time.second")]
        if name == "tempo":
            # Live's range, not the schema's 1 to 960: Live refuses a tempo outside 20 to 999
            return [Alias("/transport/tempo", "tempo", SAME, "Float", lo=20.0, hi=999.0, unit="time.bpm")]
        if name == "loop":
            return [Alias("/transport/loop", "loop", SAME, "Toggle")]
        return []
    if cls == "Track.Track":
        m = re.match(rf"^{_TRACK_ONLY}$", path)
        if m and name in TRACK:
            kind = "Str" if name == "name" else "Toggle"
            return [Alias(f"{_track_in_schema(path)}/{name}", name, SAME, kind)]
        return []
    if cls == "DeviceParameter.DeviceParameter":
        return _parameter_aliases(node, name)
    if cls.endswith("Device") and name == "name":
        schema = container_in_schema(path)
        if schema is not None and "/fx/" in schema:
            return [Alias(f"{schema}/name", "fx_name", SAME, "Str", readonly=True)]
    return []


def _parameter_aliases(node, name):
    path = node.path
    m = re.match(rf"^{_T}/mixer_device/(volume|panning|sends/{_I})$", path)
    if m:
        track, which = _track_in_schema(m[1]), m[3]
        if which == "panning" and name == "value":
            return [Alias(f"{track}/pan", "pan", SAME, "Float", lo=-1.0, hi=1.0)]
        if which == "volume" and name == "display_value":
            return [Alias(f"{track}/volume", "volume", DB, "Float", lo=SILENCE, hi=12.0, unit="gain.db")]
        if which.startswith("sends/") and name == "display_value" and track != "/master":
            return [Alias(f"{track}/sends/{int(m[4]) + 1}/volume", "send", DB, "Float", lo=SILENCE, hi=12.0,
                          unit="gain.db")]
        return []
    if name != "value":
        return []
    schema = container_in_schema(path)
    if schema is None:
        return []
    if schema.endswith("/enabled"):
        try:
            first = getattr(node.obj, "name", None)
        except Exception:
            return []               # deleted in Live, which has not said so yet: not even a name to read
        if first != "Device On":
            return []               # a device whose first parameter is not its switch: no enabled
        return [Alias(schema, "enabled", ENABLED, "Toggle")]
    return [Alias(schema, "param", NORMALIZED, "Float", lo=0.0, hi=1.0, description=node.description)]


def alias_at(model, address):
    """(node, name, spec, alias) of an address of the schema, or None."""
    lom = lom_of(address)
    if lom is None:
        return None
    found = model.find(lom)
    if found is None:
        return None
    node, name, spec = found
    for alias in aliases(node, name):
        if alias.address == address:
            return node, name, spec, alias
    return None


def close(a, b):
    """Two values of the schema that are the same for a client."""
    if isinstance(a, float) and isinstance(b, (int, float)) and not isinstance(b, bool):
        return abs(a - float(b)) <= TOLERANCE
    return a == b


# -- the track's identity --------------------------------------------------------

class Guids:
    """The identity of each track of song.tracks, stored in the set with
    Track.set_data under GUID_KEY, so that it is saved with the set and read
    again when the set is opened.

    A guid is written only by ensure(), which runs when a client reads
    /tracks/<n>/guid by its own address (GET ?VALUE, or GET of the node, whose
    JSON carries the value): loading a set, reading a container or listening
    writes nothing. A track whose stored guid
    another track already holds (Live copies set_data with a duplicated
    track) is given a new one, the first time it is read; the track that
    held it first keeps it.

    from_file() tells a guid read from the set as it was opened from one
    stored in this session, which Live saves only with a change it counts
    (Live 12.4.16, 2026-11-25: a guid alone is not saved). A guid of this
    session stays one, even on a track that comes back with it (an undone
    deletion). What this session stored is known only while the script runs:
    if Live restarts the script without loading a set, a guid stored before
    reads as from the file."""

    def __init__(self, write=True):
        self.write = write          # settings.json "track_guid": off, nothing is written or published
        self.by_ptr = {}            # track's _live_ptr -> its guid, or None when it has none yet
        self.owner = {}             # guid -> _live_ptr of the track that holds it
        self.mine = set()           # the guids stored in this session
        self.written = 0

    def seen(self, node):
        """A track of song.tracks that enters the tree: read what it stores."""
        if node.ptr in self.by_ptr:
            return
        try:
            stored = node.obj.get_data(GUID_KEY, "")
        except Exception:
            stored = ""
        if isinstance(stored, str) and stored and self.owner.get(stored, node.ptr) == node.ptr:
            self.by_ptr[node.ptr] = stored
            self.owner[stored] = node.ptr
        else:
            self.by_ptr[node.ptr] = None    # none, or a copy's: a new one when it is asked for

    def gone(self, node):
        guid = self.by_ptr.pop(node.ptr, None)
        if guid is not None and self.owner.get(guid) == node.ptr:
            del self.owner[guid]

    def value(self, node):
        """The guid held, None when there is none yet; writes nothing."""
        return self.by_ptr.get(node.ptr)

    def ensure(self, node):
        """The track's guid, stored in the set the first time it is asked for."""
        self.seen(node)
        guid = self.by_ptr.get(node.ptr)
        if guid is None and self.write:
            guid = uuid.uuid4().hex
            node.obj.set_data(GUID_KEY, guid)
            self.by_ptr[node.ptr] = guid
            self.owner[guid] = node.ptr
            self.mine.add(guid)
            self.written += 1
        return guid

    def from_file(self, node):
        """True when the track's guid was read from the set as it was opened;
        false when it has none yet or it was stored in this session. Writes nothing."""
        self.seen(node)
        guid = self.by_ptr.get(node.ptr)
        return guid is not None and guid not in self.mine


FROM_FILE_DESCRIPTION = ("true: this guid was read from the set as it was opened; false: none yet, "
                         "or stored in this session and kept only if the set is saved after a change Live counts")


def guid_leaves(node, guids):
    """The leaves of the batch for the guid of a track of song.tracks, and
    whether it came from the saved set; none when guids are off."""
    if guids is None or not guids.write or not re.match(rf"^{_TRACK_ONLY}$", node.path):
        return []
    guids.seen(node)
    track = _track_in_schema(node.path)
    # address, kind, read-only, function, size, min, max, description, value, values, unit
    return [(f"{track}/guid", "Str", True, False, 1, None, None, "", guids.value(node), None, ""),
            (f"{track}/guid_from_file", "Toggle", True, False, 1, None, None, FROM_FILE_DESCRIPTION,
             guids.from_file(node), None, "")]


def track_of_guid(model, address):
    """The node of the track whose guid, or guid_from_file, `address` is, or None."""
    m = GUID.match(address) or FROM_FILE.match(address)
    if not m:
        return None
    return model.nodes.get(_track_of(m[1]))
