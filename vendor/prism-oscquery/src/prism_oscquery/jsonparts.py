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
so that its error is the same.
"""

from __future__ import annotations

import json
import re

CONTAINER_WINDOW = 2048     # characters after a node's "{" in which its "CONTENTS" is looked for
_WS = re.compile(r"[ \t\n\r]*")
_DECODER = json.JSONDecoder()
_scanstring = json.decoder.scanstring
_CONTENTS = '"CONTENTS"'


def loads(text: str):
    """json.loads(text), a node at a time when text is a JSON object."""
    try:
        start = _WS.match(text, 0).end()
        if start < len(text) and text[start] == "{":
            value, end = _object(text, start)
            if _WS.match(text, end).end() == len(text):
                return value
    except (ValueError, IndexError):
        pass
    return json.loads(text)         # not an object, extra data, or an error: as json.loads says it


def _object(s: str, i: int):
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
            value, i = _contents(s, i)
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


def _contents(s: str, i: int):
    """The CONTENTS object at s[i]: each child node decoded at once when it
    looks like a leaf, walked when it holds CONTENTS of its own."""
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
        if s[i] == "{" and s.find(_CONTENTS, i, i + CONTAINER_WINDOW) >= 0:
            value, i = _object(s, i)        # a container, or a leaf followed by one: walked, the same result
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
