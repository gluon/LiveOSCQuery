# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The object model table, built by introspection inside Live.

    python3 tools/live.py exec "from LiveOSCQuery.app import introspect; result = introspect.write(song)"

writes app/lom_table.json. For every class met while walking the song (and
every class of the Live module), it records:

- properties: get (always), set (the property has a setter), observe
  (add_<name>_listener exists), the docstring, and what the walk read there:
  bool, int, float, str, none, child:<class> (a Live object whose
  canonical_parent is the owner), ref:<class> (a Live object owned elsewhere),
  list:<class> and reflist:<class> likewise for vectors of Live objects,
  vector:<type> for other vectors, error:<message> when reading raised;
- functions: the first line of the docstring, which Boost.Python makes the
  signature, and the arguments parsed from it.

The adapter (app/lom.py) reads this table; the types it publishes come from
the values it reads, the table telling it what may be set and observed.
"""

from __future__ import annotations

import collections
import datetime
import json
import os
import re

TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lom_table.json")
_SIGNATURE = re.compile(r"^\s*(\w+)\(\s*(.*)\)\s*->\s*([\w.]+)")
# a type may be qualified, (Device.Device)device: Live 12.4.16 writes its classes so
_PARAM = re.compile(r"\(([\w.]+)\)\s*(\w+)(?:=([^,\]]*))?")
MAX_INSTANCES = 4           # instances read per class while walking


def class_name(cls):
    return f"{cls.__module__}.{cls.__qualname__}"


def is_lom(value):
    return hasattr(value, "_live_ptr")


def same(a, b):
    try:
        return a is not None and b is not None and a._live_ptr == b._live_ptr
    except Exception:
        return False


def parse_signature(doc):
    """(required, optional) parameters after the object itself, each (type,
    name, default), from a Boost.Python signature line; None if it is not one."""
    m = _SIGNATURE.match(doc or "")
    if not m:
        return None
    params = m.group(2)
    head, _, tail = params.partition("[")
    required = [(t, n, None) for t, n, _ in _PARAM.findall(head)][1:]
    optional = [(t, n, d.strip() if d else None) for t, n, d in _PARAM.findall(tail)]
    return {"required": required, "optional": optional, "returns": m.group(3)}


def kind_of(owner, value):
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if value is None:
        return "none"
    if is_lom(value):
        parent = getattr(value, "canonical_parent", None)
        return ("child:" if same(parent, owner) else "ref:") + class_name(type(value))
    if hasattr(value, "__len__") and hasattr(value, "__getitem__"):
        items = list(value)
        if not items:
            return "list:?"
        first = items[0]
        if is_lom(first):
            owned = same(getattr(first, "canonical_parent", None), owner)
            return ("list:" if owned else "reflist:") + class_name(type(first))
        return "vector:" + type(first).__name__
    return "other:" + type(value).__name__


def describe_class(cls):
    """Properties and functions from the class alone."""
    props, functions = {}, {}
    for name in sorted(dir(cls)):
        if name.startswith("_"):
            continue
        try:
            member = getattr(cls, name)
        except Exception:
            continue
        if isinstance(member, property):
            props[name] = {"set": member.fset is not None,
                           "observe": hasattr(cls, f"add_{name}_listener"),
                           "doc": (member.__doc__ or "").strip()}
        elif callable(member) and not isinstance(member, type):
            if name.startswith(("add_", "remove_")) and name.endswith("_listener") or name.endswith("_has_listener"):
                continue
            doc = (getattr(member, "__doc__", "") or "").strip()
            first = doc.split("\n")[0]
            functions[name] = {"signature": first, "parameters": parse_signature(first),
                               "doc": doc[len(first):].strip(" :\n")}
    return {"properties": props, "functions": functions}


def build(song):
    import Live
    classes = {}
    seen = collections.Counter()
    queue = collections.deque([song])
    visited = set()
    while queue:
        obj = queue.popleft()
        try:
            key = obj._live_ptr
        except Exception:
            continue
        if key in visited:
            continue
        visited.add(key)
        cls = type(obj)
        name = class_name(cls)
        entry = classes.get(name)
        if entry is None:
            entry = classes[name] = describe_class(cls)
            entry["read"] = {}
        seen[name] += 1
        for prop in entry["properties"]:
            try:
                value = getattr(obj, prop)
            except Exception as e:
                kind = f"error:{type(e).__name__}: {e}"[:160]
                value = None
            else:
                kind = kind_of(obj, value)
            kinds = entry["read"].setdefault(prop, [])
            if kind not in kinds and len(kinds) < 8:
                kinds.append(kind)
            if kind.startswith("child:"):
                queue.append(value)
            elif kind.startswith("list:") and kind != "list:?":
                queue.extend(list(value)[:MAX_INSTANCES])
    for name in sorted(dir(Live)):
        module = getattr(Live, name)
        for cname in dir(module):
            cls = getattr(module, cname, None)
            if isinstance(cls, type) and cname[:1].isupper() and class_name(cls) not in classes:
                if any(isinstance(getattr(cls, n, None), property) for n in dir(cls)):
                    entry = classes[class_name(cls)] = describe_class(cls)
                    entry["read"] = {}
    for name, entry in classes.items():
        entry["instances_read"] = seen.get(name, 0)
    return {
        "live": live_version(),
        "date": datetime.date.today().isoformat(),
        "classes": dict(sorted(classes.items())),
    }


def write(song, path=TABLE):
    table = build(song)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(table, f, indent=1, sort_keys=False)
        f.write("\n")
    read = {n: c["instances_read"] for n, c in table["classes"].items() if c["instances_read"]}
    return {"classes": len(table["classes"]), "read": read, "path": path}


def live_version():
    """The Live that is running, "major.minor.bugfix", or None outside Live.

    The object model table records it; what the table says about a version of
    Live only holds for that version, so what is read from its docstrings is
    published only when the two agree (app/lom.py, ENUMS)."""
    try:
        import Live
        app = Live.Application.get_application()
        return f"{app.get_major_version()}.{app.get_minor_version()}.{app.get_bugfix_version()}"
    except Exception:
        return None


def load(path=TABLE):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
