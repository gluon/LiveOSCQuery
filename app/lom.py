"""The address space as Live's object model: one generic adapter over the
table of app/lom_table.json.

Every Live object is a container, at a path made of property names and list
indices from the song: /tracks/0/mixer_device/volume. Its leaves are:

- its properties whose value is a bool, an int, a float or a string: ACCESS 3
  if the table says they can be set, else 1. Floats and ints have no RANGE,
  except a device parameter's value (its min and max) and the song's tempo
  (20 to 999, as Live refuses the rest);
- its functions whose required arguments are none, or up to four of one type
  among int, float, str and bool: ACCESS 2, called when written, with Live's
  defaults for their optional arguments. Those that only return a value are
  not published, and those with required arguments carry the DESCRIPTION of
  app/descriptions.py. Live's docstrings are not published.

Its children are the Live objects its properties hold, single (child:) or in
lists (list:), when the object's canonical_parent is the owner. An object
is published once: a list that repeats objects already published
(visible_tracks) is not followed. References to objects published elsewhere
(the selected track, a parameter's canonical_parent) are not published.

The structure follows Live: a listener on every list and every single child
that Live can observe marks it, and at the next tick the model compares the
objects there with what it had, by identity: objects that left are removed
with what they contain, new ones are added, those that moved are renamed.
Each such batch has a generation number. The server stamps what it asks of
Live with the generation it has applied, and an address from an older
generation is translated through the batches since.

Everything here runs on Live's thread.
"""

from __future__ import annotations

import collections
import gc
import re
import time
import traceback

from .descriptions import describe, return_only
from .introspect import class_name, is_lom, load, same

SCALAR_KINDS = {bool: "Toggle", int: "Int", float: "Float", str: "Str"}
ARG_KINDS = {"int": ("Int", int), "float": ("Float", float), "str": ("Str", str), "bool": ("Toggle", bool)}
RANGES = {("Song.Song", "tempo"): (20.0, 999.0)}
NOT_PROPERTIES = {"canonical_parent"}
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


def function_shape(info):
    """(kind, number of required arguments, cast) of a function of the table
    that can be published, or why it cannot."""
    params = info.get("parameters")
    if params is None:
        return "function without a signature"
    required = params["required"]
    if not required:
        return "Pulse", 0, None
    types = {t for t, _, _ in required}
    if len(types) != 1 or len(required) > 4 or next(iter(types)) not in ARG_KINDS:
        return "function with arguments of several or unsupported types"
    kind, cast = ARG_KINDS[next(iter(types))]
    if kind in ("Str", "Toggle") and len(required) > 1:
        return "function with several string or bool arguments"
    return kind, len(required), cast


def _segment(name):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name)


class Prop:
    __slots__ = ("address", "node", "name", "kind", "settable", "observable", "lo", "hi", "description",
                 "applied", "where")

    def __init__(self, node, name, kind, settable, observable, lo, hi, description):
        self.node, self.name, self.kind = node, name, kind
        self.address = f"{node.path.rstrip('/')}/{name}"
        self.settable, self.observable, self.lo, self.hi = settable, observable, lo, hi
        self.description = description
        self.applied = 0            # number of the last write applied
        self.where = f"{node.cls.split('.')[-1]}.{name}"

    def get(self):
        value = getattr(self.node.obj, self.name)
        return (value,) if self.kind in ("Toggle", "Str") else ((int(value),) if self.kind == "Int" else (float(value),))

    def read(self):
        """The bare value: bulk readings and polling make no tuple, which the
        garbage collector would have to look at."""
        value = getattr(self.node.obj, self.name)
        kind = self.kind
        return value if kind == "Toggle" or kind == "Str" else (int(value) if kind == "Int" else float(value))

    def set(self, values):
        setattr(self.node.obj, self.name, values[0])

    def add_listener(self, callback):
        getattr(self.node.obj, f"add_{self.name}_listener")(callback)

    def remove_listener(self, callback):
        getattr(self.node.obj, f"remove_{self.name}_listener")(callback)


class Func:
    __slots__ = ("address", "node", "name", "kind", "size", "cast", "description", "where")

    def __init__(self, node, name, kind, size, cast, description):
        self.node, self.name, self.kind, self.size, self.cast = node, name, kind, size, cast
        self.address = f"{node.path.rstrip('/')}/{name}"
        self.description = description
        self.where = f"{node.cls.split('.')[-1]}.{name}()"

    def call(self, values):
        args = [self.cast(v) for v in values] if self.kind != "Pulse" else []
        return getattr(self.node.obj, self.name)(*args)


class Node:
    __slots__ = ("path", "obj", "ptr", "cls", "props", "funcs", "children", "lists", "watchers", "description")

    def __init__(self, path, obj, cls):
        self.path, self.obj, self.cls = path, obj, cls
        self.ptr = obj._live_ptr
        self.props, self.funcs = {}, {}
        self.children = {}          # relation -> Node or None
        self.lists = {}             # relation -> [Node]
        self.watchers = []          # (property name, callback) added on obj for the structure
        self.description = ""


class Model:
    def __init__(self, song, log, step=6, table=None):
        self.song = song            # callable giving the song
        self.log = log
        self.relations = STEPS[step]
        self.step = step
        self.table = (table or load())["classes"]
        self.nodes = {}             # path -> Node
        self.props = {}             # address -> Prop
        self.funcs = {}             # address -> Func
        self.ptrs = {}              # _live_ptr -> path
        self.dirty = []             # (Node, relation) whose objects Live says changed
        self.generation = 0
        self.history = collections.deque(maxlen=HISTORY)    # (generation, removed, renames)
        self.on_remove = None       # callback(Prop) for a property that leaves the model
        self.build_seconds = 0.0
        self.unpublished = collections.Counter()   # why properties and functions were left out
        self.failures = 0           # relations whose update raised

    # -- building ----------------------------------------------------------------

    def build(self):
        """The whole tree, as one batch."""
        start = time.perf_counter()
        added = []
        collecting = gc.isenabled()
        gc.disable()                # no collection over a tree half made, on Live's thread
        try:
            self.root = self._node("/", self.song(), added)
            batch = self._batch([], [], added)
        finally:
            gc.freeze()             # see app/server.py
            if collecting:
                gc.enable()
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
        base = path.rstrip("/")
        singles, lists = [], []
        for prop, info in entry["properties"].items():
            if prop in NOT_PROPERTIES:
                continue
            try:
                value = getattr(obj, prop)
            except Exception:
                self.unpublished["property raises when read"] += 1
                continue
            kind = SCALAR_KINDS.get(type(value))
            if kind is not None:
                lo = hi = None
                if (cls, prop) in RANGES:
                    lo, hi = RANGES[(cls, prop)]
                elif prop == "value" and cls == "DeviceParameter.DeviceParameter":
                    lo, hi = float(obj.min), float(obj.max)
                p = Prop(node, prop, kind, info["set"], info["observe"], lo, hi, "")
                node.props[prop] = p
                self.props[p.address] = p
            elif self.relations is None or prop in self.relations:
                if is_lom(value) or value is None:
                    singles.append((prop, value, info))
                elif hasattr(value, "__len__") and hasattr(value, "__getitem__") and not isinstance(value, str):
                    lists.append((prop, value, info))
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
            node.children[prop] = None if value is None else self._node(f"{base}/{prop}", value, added)
            if observable:
                self._watch(node, prop, "has_" + prop if not info["observe"] else prop)
        for func, info in entry["functions"].items():
            if return_only(cls, func):
                self.unpublished["function that only returns a value"] += 1
                continue
            spec = self._function(info)
            if spec is None:
                continue
            kind, size, cast = spec
            description = ""
            if size:
                description = describe(cls, func)
                if description is None:
                    self.unpublished["function with arguments and no description written here"] += 1
                    continue
            f = Func(node, func, kind, size, cast, description)
            node.funcs[func] = f
            self.funcs[f.address] = f
        return node

    @staticmethod
    def _owned_list(owner, items):
        """Drum pads' and some lists' items name another parent; they are
        owned by the list's object when no other list publishes them."""
        parent = getattr(items[0], "canonical_parent", None)
        return parent is None or not is_lom(parent)

    def _function(self, info):
        shape = function_shape(info)
        if isinstance(shape, str):
            self.unpublished[shape] += 1
            return None
        return shape

    def _watch(self, node, relation, prop):
        def changed():
            self.dirty.append((node, relation))
        try:
            getattr(node.obj, f"add_{prop}_listener")(changed)
        except Exception:               # "Main track has no send amounts!"
            self.unpublished["structure listener refused by Live"] += 1
            return
        node.watchers.append((prop, changed))

    def _unwatch(self, node, relation):
        for prop, callback in [w for w in node.watchers if w[0] in (relation, "has_" + relation)]:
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
                if relation in node.lists:
                    self._update_list(node, relation, removed, renames, added)
                elif relation in node.children:
                    self._update_child(node, relation, removed, added)
            except Exception:           # one relation that fails must not lose the others
                self.failures += 1
                if self.failures <= 5:
                    self.log(f"structure of {node.path} {relation} not followed\n{traceback.format_exc()}")
        if not (removed or renames or added):
            return None
        return self._batch(removed, renames, added)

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
            node.children[relation] = self._node(f"{node.path.rstrip('/')}/{relation}", value, added)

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
        base = f"{node.path.rstrip('/')}/{relation}"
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

    def _forget(self, node):
        """Take a subtree out of the indexes before it moves."""
        stack = [node]
        while stack:
            n = stack.pop()
            if self.nodes.get(n.path) is n:
                del self.nodes[n.path]
            for p in n.props.values():
                self.props.pop(p.address, None)
            for f in n.funcs.values():
                self.funcs.pop(f.address, None)
            stack.extend(c for c in n.children.values() if c is not None)
            for items in n.lists.values():
                stack.extend(items)

    def _move(self, node, new):
        old = node.path
        stack = [node]
        while stack:
            n = stack.pop()
            n.path = new + n.path[len(old):]
            self.nodes[n.path] = n
            self.ptrs[n.ptr] = n.path
            for p in n.props.values():
                p.address = f"{n.path.rstrip('/')}/{p.name}"
                self.props[p.address] = p
            for f in n.funcs.values():
                f.address = f"{n.path.rstrip('/')}/{f.name}"
                self.funcs[f.address] = f
            stack.extend(c for c in n.children.values() if c is not None)
            for items in n.lists.values():
                stack.extend(items)

    def _drop(self, node):
        """Remove a subtree: its structure listeners, and its properties
        through on_remove (their value listeners)."""
        stack = [node]
        while stack:
            n = stack.pop()
            for prop, callback in n.watchers:
                try:
                    getattr(n.obj, f"remove_{prop}_listener")(callback)
                except Exception:
                    pass            # the object is gone, with its listeners
            n.watchers = []
            for p in n.props.values():
                if self.on_remove is not None:
                    self.on_remove(p)
                if self.props.get(p.address) is p:
                    del self.props[p.address]
            for f in n.funcs.values():
                if self.funcs.get(f.address) is f:
                    del self.funcs[f.address]
            if self.nodes.get(n.path) is n:
                del self.nodes[n.path]
            if self.ptrs.get(n.ptr) == n.path:
                del self.ptrs[n.ptr]
            stack.extend(c for c in n.children.values() if c is not None)
            for items in n.lists.values():
                stack.extend(items)
            # the node and its properties refer to each other: undone here, they are freed at
            # once, without the garbage collector, which no longer looks at the tree (gc.freeze)
            n.props, n.funcs, n.children, n.lists = {}, {}, {}, {}

    def disconnect(self):
        """Remove the structure listeners and undo the tree."""
        for node in list(self.nodes.values()):
            for prop, callback in node.watchers:
                try:
                    getattr(node.obj, f"remove_{prop}_listener")(callback)
                except Exception:
                    pass
            node.watchers = []
            node.props, node.funcs, node.children, node.lists = {}, {}, {}, {}
        self.nodes, self.props, self.funcs, self.ptrs, self.dirty = {}, {}, {}, {}, []

    # -- batches -----------------------------------------------------------------

    def _batch(self, removed, renames, added):
        """What the server needs: containers removed, renamed and added, the
        leaves of the added containers with their values, and the highest
        common path for PATH_CHANGED."""
        self.generation += 1
        self.history.append((self.generation, tuple(removed), tuple(renames)))
        leaves, descriptions = [], {}
        for path in added:
            node = self.nodes.get(path)
            if node is None:
                continue
            descriptions[path] = node.description
            for p in node.props.values():
                try:
                    value = p.get()
                except Exception:
                    value = None
                leaves.append((p.address, p.kind, not p.settable, False, 1, p.lo, p.hi, p.description, value))
            for f in node.funcs.values():
                leaves.append((f.address, f.kind, False, True, f.size or 1, None, None, f.description, None))
        roots = _roots(added)
        changed = [p for p in removed] + [p for pair in renames for p in pair] + roots
        return {"generation": self.generation, "removed": _roots(removed), "renamed": renames,
                "added": roots, "leaves": leaves, "descriptions": descriptions,
                "changed": _common(changed) if changed else None}

    def translate(self, address, generation):
        """`address` as of `generation`, in the current tree; None if it was removed."""
        if generation >= self.generation:
            return address
        for gen, removed, renames in self.history:
            if gen <= generation:
                continue
            for r in removed:
                if address == r or address.startswith(r.rstrip("/") + "/"):
                    return None
            for old, new in renames:
                if address == old or address.startswith(old + "/"):
                    address = new + address[len(old):]
                    break
        return address

    def counts(self):
        kinds = collections.Counter(n.cls for n in self.nodes.values())
        return {"containers": len(self.nodes), "properties": len(self.props), "functions": len(self.funcs),
                "classes": dict(kinds.most_common()), "unpublished": dict(self.unpublished),
                "build_ms": self.build_seconds * 1000, "generation": self.generation}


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
