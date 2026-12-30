# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""json.loads() for an OSCQuery namespace, a node at a time.

json.loads() of the tree of a large device is one call into C that holds the
GIL for its whole length: 0.35 s for 80 MB, and a host thread waits as long.
loads() gives the same result, but walks the containers itself and leaves to
json's own decoder (JSONDecoder.raw_decode) one child node at a time: a leaf,
or a container whose CONTENTS is not in its first CONTAINER_WINDOW characters.
No call lasts longer than a node takes, and the GIL passes between two. A text
that is not an object, or that json.loads() refuses, is decoded by it as is,
so that its error is the same. loads() can be told to stop between two nodes.

Letting such a document go is as long a call: its last reference dropped, its
millions of objects are freed in one chain of deallocations, 65 ms with the
GIL held for 342,992 leaves. release() empties it a node at a time instead,
and yields every RELEASE_BATCH leaves, so that its caller can let its loop
run in between.
"""

from __future__ import annotations

import json
import re

CONTAINER_WINDOW = 2048     # characters after a node's "{" in which its "CONTENTS" is looked for
RELEASE_BATCH = 4096        # leaves freed by release() between two yields
_WS = re.compile(r"[ \t\n\r]*")
_DECODER = json.JSONDecoder()
_scanstring = json.decoder.scanstring
_CONTENTS = '"CONTENTS"'


class Stopped(Exception):
    """loads() was told to stop: there is no document."""


def loads(text: str, stopped=None):
    """json.loads(text), a node at a time when text is a JSON object.
    stopped(), if given, is asked before each child node: once it is true,
    what was decoded is let go a node at a time and Stopped is raised."""
    try:
        start = _WS.match(text, 0).end()
        if start < len(text) and text[start] == "{":
            value, end = _object(text, start, stopped)
            if _WS.match(text, end).end() == len(text):
                return value
    except (ValueError, IndexError):
        pass
    return json.loads(text)         # not an object, extra data, or an error: as json.loads says it


def _object(s: str, i: int, stopped=None):
    """The object at s[i] == "{": its members decoded one by one, CONTENTS
    walked a child node at a time."""
    out = {}
    i = _WS.match(s, i + 1).end()
    if s[i] == "}":
        return out, i + 1
    while True:
        if s[i] != '"':
            raise ValueError("expected a key")
        key, i = _scanstring(s, i + 1)
        i = _WS.match(s, i).end()
        if s[i] != ":":
            raise ValueError("expected ':'")
        i = _WS.match(s, i + 1).end()
        if key == "CONTENTS" and s[i] == "{":
            value, i = _contents(s, i, stopped)
        else:
            value, i = _DECODER.raw_decode(s, i)
        out[key] = value
        i = _WS.match(s, i).end()
        if s[i] == ",":
            i = _WS.match(s, i + 1).end()
        elif s[i] == "}":
            return out, i + 1
        else:
            raise ValueError("expected ',' or '}'")


def _contents(s: str, i: int, stopped=None):
    """The CONTENTS object at s[i]: each child node decoded at once when it
    looks like a leaf, walked when it holds CONTENTS of its own."""
    out = {}
    try:
        return _children(s, i, stopped, out)
    except Stopped:
        for _ in release({"CONTENTS": out}):
            pass
        raise


def _children(s: str, i: int, stopped, out: dict):
    i = _WS.match(s, i + 1).end()
    if s[i] == "}":
        return out, i + 1
    while True:
        if stopped is not None and stopped():
            raise Stopped
        if s[i] != '"':
            raise ValueError("expected a key")
        key, i = _scanstring(s, i + 1)
        i = _WS.match(s, i).end()
        if s[i] != ":":
            raise ValueError("expected ':'")
        i = _WS.match(s, i + 1).end()
        if s[i] == "{" and s.find(_CONTENTS, i, i + CONTAINER_WINDOW) >= 0:
            value, i = _object(s, i, stopped)       # a container, or a leaf followed by one: walked, the same result
        else:
            value, i = _DECODER.raw_decode(s, i)
        out[key] = value
        i = _WS.match(s, i).end()
        if s[i] == ",":
            i = _WS.match(s, i + 1).end()
        elif s[i] == "}":
            return out, i + 1
        else:
            raise ValueError("expected ',' or '}'")


def release(doc, batch: int = RELEASE_BATCH):
    """Empty `doc`, a namespace as loads() gives it, in place, a child node at
    a time, deepest first; a generator that yields after every `batch` leaves
    freed. What is not a node is left as it is; a node that something else
    still holds lives on."""
    stack = [doc] if isinstance(doc, dict) else []
    freed = 0
    while stack:
        contents = stack[-1].get("CONTENTS")
        if not isinstance(contents, dict) or not contents:
            stack.pop()
            continue
        _, child = contents.popitem()
        if isinstance(child, dict) and isinstance(child.get("CONTENTS"), dict) and child["CONTENTS"]:
            stack.append(child)
            continue
        del child               # a leaf, or an empty container: freed here, on its own
        freed += 1
        if freed >= batch:
            freed = 0
            yield
