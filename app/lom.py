# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The address space as Live's object model: one generic adapter over the
table of app/lom_table.json.

Every Live object is a container, at a path made of property names and list
indices from the song, under /live: /live/tracks/0/mixer_device/volume. Its
leaves are:

- its properties whose value is a bool, an int, a float or a string: ACCESS 3
  if the table says they can be set, else 1. Floats and ints have no RANGE,
  except a device parameter's value (its min and max) and the song's tempo
  (20 to 999, as Live refuses the rest);
- its functions whose required arguments are none, or up to four of one type
  among int, float, str and bool, or one Live object: ACCESS 2, called when
  written. A Live object is given by its address in the tree, a string
  ("/live/tracks/0/devices/1"). Optional arguments are taken if sent, of the
  same types, else Live's defaults apply. Those that only return a value
  are not published, and those with required arguments carry the
  DESCRIPTION of app/descriptions.py. Live's docstrings are not published.

Its children are the Live objects its properties hold, single (child:) or in
lists (list:), when the object's canonical_parent is the owner. An object
is published once: a list that repeats objects already published
(visible_tracks) is not followed. A reference to an object published
elsewhere (the selected track, the detail clip, a track's selected device)
is a string leaf holding that object's address, "/live/tracks/3", empty when
it holds nothing or an object the tree does not publish; written with an
address where Live lets it be set, and read again after every change of the
tree, so that an object that moved is told at its new address. A
parameter's canonical_parent is not published.

The structure follows Live: a listener on every list and every single child
that Live can observe marks it, and at the next tick the model compares the
objects there with what it had, by identity: objects that left are removed
with what they contain, new ones are added, those that moved are renamed.
A container's DESCRIPTION is the Live object's name, or its class: a
listener on the name of every object whose name Live can observe, a device
parameter's excepted, sends a renamed object's new DESCRIPTION in the next
batch, under /live and in the schema, without reading the tree again. A
parameter keeps the name it had when it was published: they are the most
numerous objects, and Live renames few of them (a rack's macros).
Each such batch has a generation number. The server stamps what it asks of
Live with the generation it has applied, and an address from an older
generation is translated through the batches since.

The model keeps one object per Live object, a Node, and none per property
or function: what a class publishes is described once and shared by its
nodes, and a property is found from its address when it is needed. A tree of
hundreds of thousands of leaves then gives Python's garbage collector tens
of thousands of objects to walk, not a million: a full collection, which
holds the GIL and Live with it, stays short.

Beside Live's properties and functions, a class may have leaves of this
project (Model._extras(), OWN_FUNCTIONS): a MIDI clip's notes as one JSON
string, and add_note; a device parameter's value_text, as Live shows the
value, and value_items, the names of a quantized parameter's values; the
song's and a clip's scale_intervals, a list of whole numbers in Live, as a
JSON array; a track's arrangement, its clips there as one JSON string
(app/arrangement.py); the song's surfaces, the surfaces of web/surface.html kept in
the set with Song.set_data, a JSON text read and written. An extra is read, written and followed through Live's own API by
functions of its own; one read only on demand (lazy) is published without
its value, never read with the tree, and read when its own address is.

Beside it, at the root, the common schema of the DAW servers (app/schema.py):
each batch carries the schema's leaves, containers and renames of the objects
it has, derived from the object model's.

Everything here runs on Live's thread.
"""

from __future__ import annotations

import collections
import json
import re
import time
import traceback

from . import arrangement, notes, schema
from .descriptions import describe, return_only
from .introspect import class_name, is_lom, load, parse_signature, same

SCALAR_KINDS = {bool: "Toggle", int: "Int", float: "Float", str: "Str"}
NAME = " name"              # the relation of a name's listener in Model.dirty: no list or child is called so
NAMES_NOT_FOLLOWED = {"DeviceParameter.DeviceParameter"}
ARG_KINDS = {"int": ("Int", int), "float": ("Float", float), "str": ("Str", str), "bool": ("Toggle", bool)}
RANGES = {("Song.Song", "tempo"): (20.0, 999.0),
          # Live takes 20 to 999 and reports -1 when the scene has no tempo of its own
          # (tempo_enabled says which); a value it reports outside the range is published as it is
          ("Scene.Scene", "tempo"): (20.0, 999.0)}
NOT_PROPERTIES = {"canonical_parent"}
# References app/lom_table.json saw only empty when it was built, as Live had nothing selected
# there: the others are the properties it read as "ref:<class>"
REFERENCES = {("Song.Song.View", "selected_chain"), ("Song.Song.View", "selected_parameter"),
              ("Song.Song.View", "mod_mapping_device"), ("Song.Song.View", "mod_mapping_parameter"),
              ("Track.Track", "group_track")}

# A property Live publishes as settable and refuses to set unless something else holds. The
# guard is read when the property is published: a write a client could not make must not be
# offered. Measured in docs/properties-refused.md. The guards are read-only and not
# observable, so a track that gains a rack keeps a read-only is_showing_chains until its
# subtree is published again.
REFUSED = {
    # (class, property): (why, whether Live takes a write, read on the object and its path)
    ("Track.Track", "is_showing_chains"):
        ("the track holds no rack that can show its chains (can_show_chains)",
         lambda path, obj: bool(getattr(obj, "can_show_chains", False))),
    ("Track.Track", "name"):
        ("the main track cannot be renamed",
         lambda path, obj: path != f"{schema.LIVE}/master_track"),
}

# A property Live takes only one of a list of values. Live states the list nowhere a program
# can read, only in the docstring of the property, so the names come from the table and are
# published only when the table was built in the Live that is running.
ENUMS = {("Song.Song", "scale_name"): "scale_names"}


def scale_names(doc):
    """The scale names Live names in the docstring of Song.scale_name."""
    if not doc:
        return ()
    return tuple(re.findall(r"'([^']+)'", doc))


def _takes_a_write(cls, prop, path, obj):
    """Whether Live takes a write of `prop` on this object (REFUSED)."""
    try:
        return REFUSED[(cls, prop)][1](path, obj)
    except Exception:
        return False                # a guard that cannot be read is a write not offered
HISTORY = 64                # structure batches kept to translate late addresses

# Phase 2 steps: the relations followed at each step; None follows all of them.
STEPS = {
    1: set(),
    2: {"tracks", "return_tracks", "master_track", "mixer_device", "volume", "panning", "sends",
        "track_activator", "crossfader", "cue_volume", "song_tempo"},
}
STEPS[3] = STEPS[2] | {"devices", "parameters", "chains", "return_chains", "drum_pads"}
STEPS[4] = STEPS[3] | {"clip_slots", "clip"}
STEPS[5] = STEPS[4] | {"scenes"}
STEPS[6] = None


# Argument types of the table that are Live objects of the tree, given by their address. A
# LomObject is any of them (Song.move_device's target).
OBJECT_TYPES = {"Device.Device", "DeviceParameter.DeviceParameter", "Clip.Clip", "ClipSlot", "ClipSlot.ClipSlot",
                "LomObject.LomObject"}
OBJECT = "object"           # the cast of an argument given as an address


def _cast(type_name):
    if type_name in OBJECT_TYPES:
        return "Str", OBJECT
    return ARG_KINDS.get(type_name)


def _optional(info, required):
    """The optional arguments of a function: those of its signature, or of
    the overload Live documents with the same required arguments and the
    most optional ones (ClipSlot.fire)."""
    best = info["parameters"]["optional"]
    for line in (info.get("doc") or "").splitlines():
        other = parse_signature(line)
        if other and [t for t, _, _ in other["required"]] == required and len(other["optional"]) > len(best):
            best = other["optional"]
    return best


def function_shape(info):
    """(kind, number of required arguments, casts) of a function of the table
    that can be published, or why it cannot. `casts`, one per argument it
    takes, required then optional: int, float, str, bool, or OBJECT."""
    params = info.get("parameters")
    if params is None:
        return "function without a signature"
    required = [t for t, _, _ in params["required"]]
    casts = []
    for t, _, _ in _optional(info, required):
        found = _cast(t)
        if found is None:
            break                   # the optional arguments it can take stop at the first it cannot
        casts.append(found[1])
    if not required:
        return "Pulse", 0, tuple(casts)
    found = [_cast(t) for t in required]
    if None in found or len({k for k, _ in found}) != 1 or len(required) > 4:
        return "function with arguments of several or unsupported types"
    kind = found[0][0]
    if kind in ("Str", "Toggle") and len(required) > 1:
        return "function with several string or bool arguments"
    return kind, len(required), tuple(c for _, c in found) + tuple(casts)


class Prop:
    """A property of a node, made when it is needed and not kept."""

    __slots__ = ("node", "name", "kind", "settable", "observable")

    def __init__(self, node, name, spec):
        self.node, self.name = node, name
        self.kind, self.settable, self.observable = spec

    @property
    def address(self):
        return f"{self.node.base}/{self.name}"

    @property
    def where(self):
        return f"{self.node.cls.split('.')[-1]}.{self.name}"

    @property
    def applied(self):
        """The number of the last write applied."""
        return self.node.applied.get(self.name, 0) if self.node.applied else 0

    def read(self):
        """The bare value."""
        return read(self.node, self.name, self.kind)

    def get(self):
        return (self.read(),)

    def set(self, values):
        setattr(self.node.obj, self.name, values[0])


class Func:
    __slots__ = ("node", "name", "kind", "size", "cast", "description")

    def __init__(self, node, name, spec):
        self.node, self.name = node, name
        self.kind, self.size, self.cast, self.description = spec

    @property
    def address(self):
        return f"{self.node.base}/{self.name}"

    @property
    def where(self):
        return f"{self.node.cls.split('.')[-1]}.{self.name}()"

    def call(self, values, model=None):
        """Call it with the arguments sent: the required ones, then as many of
        the optional ones as were sent. A Live object is given by its address."""
        casts = self.cast
        if not self.size <= len(values) <= len(casts):
            raise TypeError(f"takes {self.size}" + (f" to {len(casts)}" if len(casts) > self.size else "")
                            + f" argument(s), {len(values)} sent")
        args = []
        for cast, value in zip(casts, values):
            if cast is OBJECT:
                if not isinstance(value, str) or model is None:
                    raise TypeError(f"{value!r}: a Live object is given by its address, a string")
                found = model.object_at(value)
                if found is None:
                    raise ValueError("an empty address names no object")
                args.append(found)
            elif cast is bool and isinstance(value, str):
                raise TypeError(f"{value!r} is no bool")
            else:
                args.append(cast(value))
        own = OWN_FUNCTIONS.get((self.node.cls, self.name))
        if own is not None:
            return own[5](self.node, args)
        return getattr(self.node.obj, self.name)(*args)


SURFACES_KEY = "liveoscquery.surfaces"     # the key of Song.set_data
SURFACES_MOST = 512 * 1024                  # characters


def surfaces_text(value):
    """What /live/surfaces stores: the JSON text of an object, or "" for
    none. Anything else is refused (ValueError), and the set keeps what it
    had."""
    if not isinstance(value, str):
        raise ValueError("the surfaces are a JSON text")
    if len(value) > SURFACES_MOST:
        raise ValueError(f"the surfaces are longer than {SURFACES_MOST} characters")
    if value and not isinstance(json.loads(value), dict):
        raise ValueError("the surfaces are not a JSON object")
    return value


class Extra:
    """A leaf of this project beside a Live object's properties. It stands
    where a property's kind stands in a node's layout, so that read(), the
    listeners and the writes of Live's side find it. `follows`: the Live
    property whose listener tells it changed, None to poll it; `lazy`: read
    on demand only, never with the tree; `every`: when polled, the seconds
    between two readings, for one that costs more than a property;
    `applies(obj)`: whether the object has it, read when the object is published. Like Live's properties, it
    carries no DESCRIPTION: on every parameter of a large set, one would
    make the tree heavier by a tenth (tools/measure_tree.py)."""

    __slots__ = ("name", "kind", "settable", "follows", "lazy", "applies", "reader", "writer", "description", "every")

    def __init__(self, name, kind, settable, follows, lazy, applies, reader, writer=None, description="", every=0.0):
        self.name, self.kind, self.settable, self.follows, self.lazy = name, kind, settable, follows, lazy
        self.applies, self.reader, self.writer, self.description = applies, reader, writer, description
        self.every = every

    def read(self, node):
        return self.reader(node)

    def write(self, node, value):
        self.writer(node, value)


def observed(node, name):
    """The Live property whose listener follows `name` on the node."""
    kind = node.props[name][0]
    return kind.follows if kind.__class__ is Extra else name


# Functions of Live whose arguments are of several types: (class, name) -> (kind, number of arguments, casts). A kind "Args:sf" is a string
# then a float; the path of a file is an `object` in the table. The other ones stay unpublished (docs/decisions.md, 2026-12-24 and 2026-12-29).
TYPED = {
    ("Track.Track", "duplicate_clip_to_arrangement"): ("Args:sf", 2, (OBJECT, float)),
    ("Track.Track", "create_audio_clip"): ("Args:sf", 2, (arrangement.audio_file, float)),
    ("TakeLane.TakeLane", "create_audio_clip"): ("Args:sf", 2, (arrangement.audio_file, float)),
}

# A function of this project on a class of Live's: (class, name) -> (kind, number of required
# arguments, casts, description, applies(obj), call(node, values))
OWN_FUNCTIONS = {
    ("Clip.Clip", "add_note"): (
        "Float", 5, (float,) * 5, "pitch (0 to 127), start time in beats, duration in beats, velocity (0 to 127), "
        "mute (0 or 1): one note added to the clip, the others kept",
        lambda obj: bool(getattr(obj, "is_midi_clip", False)),
        lambda node, values: notes.add_note(node.obj, values)),
    ("Scene.Scene", "duplicate_to_arrangement"): (
        "Pulse", 0, (float, float), "optional: time in the arrangement, in beats, below 0 after its last clip; then length "
        "in beats, 0 for the longest clip. The clips of the scene copied there, those that loop repeated, with a locator",
        lambda obj: True,
        lambda node, values: arrangement.duplicate_scene(node.obj.canonical_parent, int(node.path.rsplit("/", 1)[1]), *values)),
}


def read(node, name, kind):
    if kind.__class__ is Extra:
        return kind.read(node)
    value = getattr(node.obj, name)
    if kind in ("Toggle", "Str", "Menu"):       # a Menu reads as the name Live reports
        return value
    return int(value) if kind == "Int" else float(value)


class Node:
    """A Live object in the tree. `props` is shared by the nodes that publish
    the same properties: name -> (kind, settable, observable). What only some
    nodes have stays None until it is needed."""

    __slots__ = ("path", "base", "obj", "ptr", "cls", "props", "children", "lists", "watchers", "description",
                 "listening", "polled", "applied", "wanted", "written")

    def __init__(self, path, obj, cls):
        self.path, self.obj, self.cls = path, obj, cls
        self.base = "" if path == "/" else path     # an address below it is base + "/" + name
        self.ptr = obj._live_ptr
        self.props = None
        self.children = None        # relation -> Node or None
        self.lists = None           # relation -> [Node]
        self.watchers = None        # [(property name, callback)] added on obj for the structure
        self.description = ""
        self.listening = None       # name -> callback added to Live, while a client listens
        self.polled = None          # name -> last value read, for what Live cannot observe
        self.applied = None         # name -> number of the last write applied
        self.wanted = None          # name -> {"lom", or the key of an alias of the schema}: who listens
        self.written = None         # name -> {key of an alias: the value of the schema written last}


class Views:
    """The properties or the functions of the model by address, for the
    benches and tools/live.py exec: props[address], address in props,
    props.items(). The objects are made on the way."""

    def __init__(self, model, functions):
        self.model, self.functions = model, functions

    def get(self, address, default=None):
        found = self.model.find_func(address) if self.functions else self.model.find(address)
        if found is None:
            return default
        return Func(*found) if self.functions else Prop(*found)

    def __getitem__(self, address):
        found = self.get(address)
        if found is None:
            raise KeyError(address)
        return found

    def __contains__(self, address):
        return self.get(address) is not None

    def __len__(self):
        return self.model.function_count if self.functions else self.model.property_count

    def items(self):
        for node in list(self.model.nodes.values()):
            specs = self.model.functions_of(node.cls) if self.functions else node.props
            for name, spec in specs.items():
                yield f"{node.base}/{name}", (Func if self.functions else Prop)(node, name, spec)

    def __iter__(self):
        return (address for address, _ in self.items())

    def values(self):
        return (value for _, value in self.items())


class Model:
    def __init__(self, song, log, step=6, table=None, live=None, guids=None):
        self.song = song            # callable giving the song
        self.guids = guids          # schema.Guids, or None: no /tracks/<n>/guid
        self.log = log
        self.relations = STEPS[step]
        self.step = step
        table = table or load()
        self.table = table["classes"]
        # the values of an enumerated property come from the table's docstrings: they are
        # published only when the table was built in the Live that is running, since another
        # Live may name other values (`live`: "major.minor.bugfix", None outside Live)
        self.enums = {}             # (class, property) -> the values Live takes
        self.table_live = table.get("live")
        self.enums_trusted = bool(live and self.table_live and live == self.table_live)
        self.nodes = {}             # path -> Node
        self.ptrs = {}              # _live_ptr -> path
        self.layouts = {}           # (class, ((name, kind), ...)) -> {name: (kind, settable, observable)}
        self.class_functions = {}   # class -> ({name: (kind, size, cast, description)}, why others are left out)
        self.property_count = self.function_count = 0
        self.dirty = []             # (Node, relation) whose objects Live says changed
        self.generation = 0
        self.history = collections.deque(maxlen=HISTORY)    # (generation, removed, renames, replaced)
        self._replaced = []         # children Live replaced in place since the last batch
        self.on_remove = None       # callback(Node) for a node that leaves the model
        self.build_seconds = 0.0
        self.unpublished = collections.Counter()   # why properties and functions were left out
        self.refused = collections.Counter()       # "Class.relation: error" -> structure listeners Live refused
        self.failures = 0           # relations whose update raised
        self._made = []             # (node, the values of its properties, (name, min, max) or None)
                                    # of the nodes made since the last batch
        self._described = []        # nodes whose name changed since the last batch
        self.props = Views(self, False)
        self.funcs = Views(self, True)
        self.extras = self._extras()  # class -> [Extra]
        self.refs = {(cls, prop) for cls, entry in self.table.items() for prop, types in entry.get("read", {}).items()
                     if prop not in NOT_PROPERTIES and any(t.startswith("ref:") for t in types)} | REFERENCES
        self.ref_extras = {}        # (class, property) -> its Extra, shared by the layouts
        self.ref_nodes = set()      # the nodes that publish a reference: read again after each batch

    def address_of(self, obj):
        """The address of a Live object in the tree; "" for None or an object
        the tree does not publish."""
        if obj is None:
            return ""
        try:
            return self.ptrs.get(obj._live_ptr, "")
        except AttributeError:
            return ""

    def object_at(self, address):
        """The Live object at `address`, for a write of a reference; None for
        ""; ValueError for an address that names no object of the tree."""
        if address == "":
            return None
        path = "/" + str(address).strip("/")
        node = self.nodes.get(path)
        if node is None:
            raise ValueError(f"{address!r} is no object of the tree")
        return node.obj

    def _reference(self, cls, prop, info):
        """The Extra of a reference."""
        key = (cls, prop)
        extra = self.ref_extras.get(key)
        if extra is None:
            def reader(node):
                return self.address_of(getattr(node.obj, prop))

            def writer(node, value):
                setattr(node.obj, prop, self.object_at(value))
            extra = self.ref_extras[key] = Extra(
                prop, "Str", bool(info.get("set")), prop if info.get("observe") else None, False,
                lambda obj: True, reader, writer)
        return extra

    def references(self):
        """(node, name, Extra) of every reference published."""
        for node in list(self.ref_nodes):
            if self.nodes.get(node.path) is not node:
                self.ref_nodes.discard(node)
                continue
            for name, (kind, _, _) in node.props.items():
                if kind.__class__ is Extra and (node.cls, name) in self.refs:
                    yield node, name, kind

    def _extras(self):
        """The leaves of this project, per class of Live's."""
        def notes_write(node, value):
            notes.write(self.song(), node.obj, value)
        def value_text(node):
            obj = node.obj
            return str(obj.str_for_value(obj.value))

        def value_items(node):
            return json.dumps([str(i) for i in node.obj.value_items], ensure_ascii=False)

        def intervals(node):
            return json.dumps([int(i) for i in node.obj.scale_intervals])
        # Live 12's scale: a list of whole numbers, which no leaf of one type holds, as value_items
        scale = Extra("scale_intervals", "Str", False, "scale_intervals", False,
                      lambda obj: hasattr(obj, "scale_intervals"), intervals)

        def surfaces_read(node):
            stored = node.obj.get_data(SURFACES_KEY, "")
            return stored if isinstance(stored, str) else ""

        def surfaces_write(node, value):
            node.obj.set_data(SURFACES_KEY, surfaces_text(value))
        # no listener tells a set_data: polled while a client listens, read only when asked for
        surfaces = Extra("surfaces", "Str", True, None, True, lambda obj: hasattr(obj, "set_data"),
                         surfaces_read, surfaces_write)
        # polled: a listener on the list is not known to tell of a clip moved or renamed
        clips = Extra("arrangement", "Str", False, None, True, arrangement.has,
                      lambda node: arrangement.read(node.obj), every=0.5)
        return {
            "Song.Song": [scale, surfaces],
            "Track.Track": [clips],
            "DeviceParameter.DeviceParameter": [
                Extra("value_text", "Str", False, "value", True, lambda obj: True, value_text),
                Extra("value_items", "Str", False, None, True, lambda obj: bool(getattr(obj, "is_quantized", False)),
                      value_items)],
            "Clip.Clip": [Extra(
                "notes", "Str", True, "notes", True, lambda obj: bool(getattr(obj, "is_midi_clip", False)),
                lambda node: notes.read(node.obj), notes_write), scale],
        }

    # -- finding -----------------------------------------------------------------

    def find(self, address):
        """(node, name, (kind, settable, observable)) of the property at `address`, or None."""
        cut = address.rfind("/")
        node = self.nodes.get(address[:cut] or "/")
        if node is None:
            return None
        name = address[cut + 1:]
        spec = node.props.get(name)
        return None if spec is None else (node, name, spec)

    def find_func(self, address):
        """(node, name, (kind, size, cast, description)) of the function at `address`, or None."""
        cut = address.rfind("/")
        node = self.nodes.get(address[:cut] or "/")
        if node is None:
            return None
        name = address[cut + 1:]
        spec = self.functions_of(node.cls).get(name)
        return None if spec is None else (node, name, spec)

    def resolve(self, address):
        """(node, name, spec, alias) of a property of the object model (alias
        None) or of an alias of the schema, or None."""
        if address.startswith(schema.LIVE + "/"):
            found = self.find(address)
            return None if found is None else found + (None,)
        return schema.alias_at(self, address)

    def functions_of(self, cls):
        return self._functions(cls)[0]

    def _functions(self, cls):
        found = self.class_functions.get(cls)
        if found is None:
            specs, left_out = {}, collections.Counter()
            entry = self.table.get(cls) or {"functions": {}}
            for func, info in entry["functions"].items():
                if return_only(cls, func):
                    left_out["function that only returns a value"] += 1
                    continue
                shape = TYPED.get((cls, func)) or function_shape(info)
                if isinstance(shape, str):
                    left_out[shape] += 1
                    continue
                kind, size, cast = shape
                description = ""
                if size:
                    description = describe(cls, func)
                    if description is None:
                        left_out["function with arguments and no description written here"] += 1
                        continue
                specs[func] = (kind, size, cast, description)
            for (owner, func), (kind, size, cast, description, _, _) in OWN_FUNCTIONS.items():
                if owner == cls:
                    specs[func] = (kind, size, cast, description)
            found = self.class_functions[cls] = (specs, left_out)
        return found

    # -- building ----------------------------------------------------------------

    def build(self):
        """The whole tree, as one batch."""
        start = time.perf_counter()
        added = []
        self.root = self._node(schema.LIVE, self.song(), added)
        batch = self._batch([], [], added)
        self.build_seconds = time.perf_counter() - start
        return batch

    def _node(self, path, obj, added):
        cls = class_name(type(obj))
        node = Node(path, obj, cls)
        entry = self.table.get(cls) or {"properties": {}, "functions": {}}
        name = getattr(obj, "name", None) if "name" in entry["properties"] else None
        node.description = name if isinstance(name, str) and name else cls.split(".")[-1]
        self.nodes[path] = node
        self.ptrs[node.ptr] = path
        added.append(path)
        if entry["properties"].get("name", {}).get("observe") and cls not in NAMES_NOT_FOLLOWED:
            self._watch(node, NAME, "name")      # its DESCRIPTION follows the name
        base = node.base
        published, values, ranged, singles, lists = [], [], None, [], []
        for prop, info in entry["properties"].items():
            if prop in NOT_PROPERTIES:
                continue
            try:
                value = getattr(obj, prop)
            except Exception:
                self.unpublished["property raises when read"] += 1
                continue
            kind = SCALAR_KINDS.get(type(value))
            if kind is None and (cls, prop) in self.refs and (value is None or is_lom(value)):
                extra = self._reference(cls, prop, info)
                published.append((prop, extra))
                values.append(self.address_of(value))
                self.ref_nodes.add(node)
                continue
            if kind is not None:
                if (cls, prop) in RANGES:
                    ranged = (prop,) + RANGES[(cls, prop)]
                elif prop == "value" and cls == "DeviceParameter.DeviceParameter":
                    ranged = (prop, float(obj.min), float(obj.max))
                if (cls, prop) in ENUMS and self.enums_trusted:
                    names = globals()[ENUMS[(cls, prop)]](info.get("doc"))
                    if names:
                        self.enums[(cls, prop)] = names
                        kind = "Menu"   # the leaf carries the names as its RANGE
                published.append((prop, kind))
                values.append(value)
            elif self.relations is None or prop in self.relations:
                if is_lom(value) or value is None:
                    singles.append((prop, value, info))
                elif hasattr(value, "__len__") and hasattr(value, "__getitem__") and not isinstance(value, str):
                    lists.append((prop, value, info))
        for extra in self.extras.get(cls, ()):
            try:
                if not extra.applies(obj):
                    continue
                value = None if extra.lazy else extra.read(node)
            except Exception:
                self.unpublished["property raises when read"] += 1
                continue
            published.append((extra.name, extra))
            values.append(value)
        # what Live refuses to set on this object, in the key: two tracks of the same class
        # differ when one holds a rack and the other does not, so they cannot share a layout
        refused = tuple(sorted((prop, bool(_takes_a_write(cls, prop, path, obj)))
                               for prop, _ in published if (cls, prop) in REFUSED))
        key = (cls, tuple(published), refused)
        layout = self.layouts.get(key)
        if layout is None:
            properties, takes = entry["properties"], dict(refused)
            layout = self.layouts[key] = {
                prop: (kind, kind.settable, kind.follows is not None) if kind.__class__ is Extra else
                (kind, properties[prop]["set"] and takes.get(prop, True), properties[prop]["observe"])
                for prop, kind in published}
        node.props = layout
        self.property_count += len(layout)
        functions, left_out = self._functions(cls)
        self.unpublished.update(left_out)
        self.function_count += len(functions)
        self._made.append((node, values, ranged))
        # lists first: an object in a list and also held alone (a rack's chain_selector, one of its
        # parameters) keeps its address in the list
        for prop, value, info in lists:
            items = list(value)
            if items and not is_lom(items[0]):
                continue
            if items and (not same(getattr(items[0], "canonical_parent", None), obj)
                          and not self._owned_list(obj, items)):
                continue
            if any(i._live_ptr in self.ptrs for i in items):
                continue            # a view of objects published elsewhere (visible_tracks)
            if node.lists is None:
                node.lists = {}
            node.lists[prop] = [self._node(f"{base}/{prop}/{i}", item, added) for i, item in enumerate(items)]
            if info["observe"]:
                self._watch(node, prop, prop)
        for prop, value, info in singles:
            observable = info["observe"] or ("has_" + prop in entry["properties"]
                                             and entry["properties"]["has_" + prop]["observe"])
            if value is not None and not (same(getattr(value, "canonical_parent", None), obj)
                                          and value._live_ptr not in self.ptrs):
                continue            # owned elsewhere, or published already
            if value is None and not observable:
                continue
            if node.children is None:
                node.children = {}
            node.children[prop] = None if value is None else self._node(f"{base}/{prop}", value, added)
            if observable:
                self._watch(node, prop, "has_" + prop if not info["observe"] else prop)
        return node

    @staticmethod
    def _owned_list(owner, items):
        """Drum pads' and some lists' items name another parent; they are
        owned by the list's object when no other list publishes them."""
        parent = getattr(items[0], "canonical_parent", None)
        return parent is None or not is_lom(parent)

    def _watch(self, node, relation, prop):
        def changed():
            self.dirty.append((node, relation))
        try:
            getattr(node.obj, f"add_{prop}_listener")(changed)
        except Exception as e:          # "Main track has no send amounts!"
            self.unpublished["structure listener refused by Live"] += 1
            # which one, and what Live said: a relation nobody watches is a relation whose
            # later contents never reach the address space, which is how a tree stays short
            self.refused[f"{node.cls.split('.')[-1]}.{prop}: {e!r}"] += 1
            return
        if node.watchers is None:
            node.watchers = []
        node.watchers.append((prop, changed))

    def _unwatch(self, node, relation):
        for prop, callback in [w for w in node.watchers or () if w[0] in (relation, "has_" + relation)]:
            try:
                getattr(node.obj, f"remove_{prop}_listener")(callback)
            except Exception:
                pass
            node.watchers.remove((prop, callback))

    # -- following Live ----------------------------------------------------------

    def update(self):
        """The batch of what changed since the last call, or None."""
        if not self.dirty:
            return None
        dirty, self.dirty = self.dirty, []
        removed, renames, added = [], [], []
        seen = set()
        for node, relation in dirty:
            if (id(node), relation) in seen or self.nodes.get(node.path) is not node:
                continue            # already done, or the node itself is gone
            seen.add((id(node), relation))
            try:
                if relation == NAME:
                    self._renamed(node)
                elif node.lists and relation in node.lists:
                    self._update_list(node, relation, removed, renames, added)
                elif node.children and relation in node.children:
                    self._update_child(node, relation, removed, added)
            except Exception:           # one relation that fails must not lose the others
                self.failures += 1
                if self.failures <= 5:
                    self.log(f"structure of {node.path} {relation} not followed\n{traceback.format_exc()}")
        if not (removed or renames or added or self._described):
            return None
        return self._batch(removed, renames, added)

    def _renamed(self, node):
        name = getattr(node.obj, "name", None)
        description = name if isinstance(name, str) and name else node.cls.split(".")[-1]
        if description != node.description:
            node.description = description
            self._described.append(node)

    def _update_child(self, node, relation, removed, added):
        try:
            value = getattr(node.obj, relation)
        except Exception:
            value = None
        if value is not None and not (is_lom(value) and same(getattr(value, "canonical_parent", None), node.obj)):
            value = None            # a reference to an object published elsewhere
        old = node.children.get(relation)
        if old is not None and value is not None and old.ptr == value._live_ptr:
            return
        if old is not None:
            removed.append(old.path)
            self._drop(old)
        node.children[relation] = None
        if value is not None:
            node.children[relation] = self._node(f"{node.base}/{relation}", value, added)
            if old is not None:
                # the same relation holds a new object (a Simpler's sample after some of its
                # settings): a write sent to the old one is meant for this one
                self._replaced.append(old.path)

    def _update_list(self, node, relation, removed, renames, added):
        try:
            items = list(getattr(node.obj, relation))
        except Exception:
            items = []
        old = node.lists[relation]
        if items and not is_lom(items[0]):
            # empty when the node was built, it now holds values that are not Live objects
            # (a track's available routing channels): not a list of containers
            self._unwatch(node, relation)
            del node.lists[relation]
            for n in old:
                removed.append(n.path)
                self._drop(n)
            return
        by_ptr = {n.ptr: n for n in old}
        keep = {item._live_ptr for item in items if item._live_ptr in by_ptr}
        for n in old:
            if n.ptr not in keep:
                removed.append(n.path)
                self._drop(n)
        base = f"{node.base}/{relation}"
        moved = []
        for i, item in enumerate(items):
            n = by_ptr.get(item._live_ptr)
            if n is not None and n.path != f"{base}/{i}":
                moved.append((n, f"{base}/{i}"))
        for n, _ in moved:                 # out of the way first: renames may swap places
            self._forget(n)
        for n, new in moved:
            renames.append((n.path, new))
            self._move(n, new)
        new_list = []
        for i, item in enumerate(items):
            n = by_ptr.get(item._live_ptr)
            if n is None:
                n = self._node(f"{base}/{i}", item, added)
            new_list.append(n)
        node.lists[relation] = new_list

    @staticmethod
    def _below(node):
        """The nodes right below `node`."""
        if node.children:
            yield from (c for c in node.children.values() if c is not None)
        if node.lists:
            for items in node.lists.values():
                yield from items

    def _forget(self, node):
        """Take a subtree out of the index before it moves."""
        stack = [node]
        while stack:
            n = stack.pop()
            if self.nodes.get(n.path) is n:
                del self.nodes[n.path]
            stack.extend(self._below(n))

    def _move(self, node, new):
        """Give a subtree its new paths. What is listened or polled stays on
        its nodes: nothing else to carry."""
        old = node.path
        stack = [node]
        while stack:
            n = stack.pop()
            n.path = n.base = new + n.path[len(old):]
            self.nodes[n.path] = n
            self.ptrs[n.ptr] = n.path
            stack.extend(self._below(n))

    def _drop(self, node):
        """Remove a subtree: its structure listeners, and through on_remove
        what was listened or polled on its nodes."""
        stack = [node]
        while stack:
            n = stack.pop()
            for prop, callback in n.watchers or ():
                try:
                    getattr(n.obj, f"remove_{prop}_listener")(callback)
                except Exception:
                    pass            # the object is gone, with its listeners
            n.watchers = None
            if self.on_remove is not None:
                self.on_remove(n)
            if self.guids is not None and n.cls == "Track.Track":
                self.guids.gone(n)
            self.property_count -= len(n.props)
            self.function_count -= len(self.functions_of(n.cls))
            if self.nodes.get(n.path) is n:
                del self.nodes[n.path]
            if self.ptrs.get(n.ptr) == n.path:
                del self.ptrs[n.ptr]
            stack.extend(self._below(n))
            n.children = n.lists = None

    def disconnect(self):
        """Remove the structure listeners and let go of the tree."""
        for node in list(self.nodes.values()):
            for prop, callback in node.watchers or ():
                try:
                    getattr(node.obj, f"remove_{prop}_listener")(callback)
                except Exception:
                    pass
            node.watchers = node.children = node.lists = None
        self.nodes, self.ptrs, self.dirty = {}, {}, []
        self.property_count = self.function_count = 0

    # -- batches -----------------------------------------------------------------

    def _batch(self, removed, renames, added):
        """What the server needs: containers removed, renamed and added, the
        leaves of the added containers with their values, and the highest
        common path for PATH_CHANGED; the object model's and the schema's."""
        self.generation += 1
        removed_s = _roots([p for p in map(schema.container_in_schema, removed) if p])
        renames_s = [(a, b) for a, b in ((schema.container_in_schema(o), schema.container_in_schema(n))
                                         for o, n in renames) if a and b]
        replaced, self._replaced = self._replaced, []
        replaced = set(replaced) | {p for p in map(schema.container_in_schema, replaced) if p}
        self.history.append((self.generation, tuple(removed) + tuple(removed_s), tuple(renames) + tuple(renames_s),
                             frozenset(replaced)))
        made, self._made = self._made, []
        leaves, descriptions = [], {}
        described, self._described = self._described, []
        for node in described:
            if self.nodes.get(node.path) is node:
                self._describe(node, descriptions)
        for node, values, ranged in made:
            if self.nodes.get(node.path) is not node:
                continue            # made in this batch, and dropped by a later relation of it
            base = node.base
            self._describe(node, descriptions)
            for (name, (kind, settable, _)), value in zip(node.props.items(), values):
                if kind.__class__ is Extra:
                    leaves.append((f"{base}/{name}", kind.kind, not settable, False, 1, None, None,
                                   kind.description, value, None, "", kind.lazy))
                    continue
                lo, hi = ranged[1:] if ranged is not None and ranged[0] == name else (None, None)
                # address, kind, read-only, function, size, min, max, description, value, values, unit[, lazy]
                leaves.append((f"{base}/{name}", kind, not settable, False, 1, lo, hi, "", value,
                               self.enums.get((node.cls, name)), ""))
                for alias in schema.aliases(node, name):
                    try:
                        shown = alias.conv.read(node, value)
                    except Exception:
                        shown = None
                    leaves.append((alias.address, alias.kind, alias.readonly or not settable, False, 1,
                                   alias.lo, alias.hi, alias.description, shown, None, alias.unit))
            for name, (kind, size, _, description) in self.functions_of(node.cls).items():
                own = OWN_FUNCTIONS.get((node.cls, name))
                if own is not None and not own[4](node.obj):
                    continue
                leaves.append((f"{base}/{name}", kind, False, True, size or 1, None, None, description, None, None, ""))
            if node.cls == "Track.Track":
                leaves.extend(schema.guid_leaves(node, self.guids))
        present = [p for p in added if p in self.nodes]
        roots = _roots(present)
        roots_s = [p for p in map(schema.container_in_schema, present) if p]
        if schema.LIVE in present:
            roots_s.append("/transport")
        roots_s = _roots(roots_s)
        changed = [p for p in removed] + [p for pair in renames for p in pair] + roots
        changed_s = removed_s + [p for pair in renames_s for p in pair] + roots_s
        return {"generation": self.generation, "removed": _roots(removed) + removed_s,
                "renamed": list(renames) + renames_s, "added": roots + roots_s, "leaves": leaves,
                "descriptions": descriptions,
                "changed": [_common(c) for c in (changed, changed_s) if c]}

    @staticmethod
    def _describe(node, descriptions):
        """The DESCRIPTION of the node's container, and of its container in the schema."""
        descriptions[node.path] = node.description
        in_schema = schema.container_in_schema(node.path)
        if in_schema is not None and "/params/" not in in_schema and not in_schema.endswith("/enabled"):
            descriptions[in_schema] = node.description

    def translate(self, address, generation):
        """`address` as of `generation`, in the current tree; None if it was
        removed. A child Live replaced in place (the same relation, a new
        object) keeps its addresses."""
        if generation >= self.generation:
            return address
        for gen, removed, renames, replaced in self.history:
            if gen <= generation:
                continue
            for r in removed:
                if r in replaced:
                    continue
                if address == r or address.startswith(r.rstrip("/") + "/"):
                    return None
            for old, new in renames:
                if address == old or address.startswith(old + "/"):
                    address = new + address[len(old):]
                    break
        return address

    def counts(self):
        kinds = collections.Counter(n.cls for n in self.nodes.values())
        return {"containers": len(self.nodes), "properties": self.property_count, "functions": self.function_count,
                "classes": dict(kinds.most_common()), "unpublished": dict(self.unpublished),
                "refused": dict(self.refused.most_common()),
                "layouts": len(self.layouts), "build_ms": self.build_seconds * 1000, "generation": self.generation}


def _roots(paths):
    """The paths not below another of them."""
    out = []
    for p in sorted(set(paths), key=lambda p: (p.count("/"), p)):
        if not any(p == r or p.startswith(r.rstrip("/") + "/") for r in out):
            out.append(p)
    return out


def _common(paths):
    """The highest common path (l. 160)."""
    parts = [p.strip("/").split("/") if p.strip("/") else [] for p in paths]
    common = []
    for segs in zip(*parts):
        if all(s == segs[0] for s in segs):
            common.append(segs[0])
        else:
            break
    return "/" + "/".join(common)
