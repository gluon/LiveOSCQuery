# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Which OSCQuery leaf a TouchDesigner custom parameter becomes, or why it
is not published, and its values both ways.

The host reads each parameter of the published COMP into a ParDesc, plain
data with no TouchDesigner type in it. Styles are named as TouchDesigner
reports them: XY and XYZ report XYZW, UV reports UVW, RGB reports RGBA with
three components, so the size always comes from the parameter's tuplet.

A host other than TouchDesigner may give a leaf its address, kept as it is, at
any depth. Otherwise a leaf lives at /<page>/<name>, both in lowercase; characters outside
[a-z0-9._-] of a page name become "_". TouchDesigner parameter names are
unique within a COMP and made of an uppercase letter then lowercase letters
and digits, so two leaves never share an address unless two pages map to
the same segment and hold the same name; the host keeps the table from
address to parameter, which makes the address reversible.

Ranges follow the clamps: on a clamped side the bound is min or max, on a
free side normMin or normMax, the slider range; CLIPMODE says which sides
are clamped. A Menu publishes its names as VALS; a StrMenu, which accepts
any string, publishes none. RGB and RGBA carry the color unit as libossia
reads it, one name per component.

Every leaf is CRITICAL in the OSCQuery sense: its values need a reliable
transport. A libossia client then writes on the WebSocket instead of over
UDP, so the server knows the sender and does not send its value back.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .osc import IMPULSE, Message, encode_message
from .params import COMPONENT_COLOR_UNITS, ParSpec
from .tree import ACCESS_BI, ACCESS_GET, ACCESS_SET
from .values import NOT_FINITE, Refusal, clamp

FLOAT_STYLES = ("Float", "XYZW", "UVW", "WH")
_SEGMENT_RE = re.compile(r"[^a-z0-9._-]")


@dataclass(frozen=True)
class ParDesc:
    """One custom parameter of the published COMP, as read by the host."""
    page: str
    name: str               # tuplet name
    style: str
    label: str = ""
    size: int = 1
    norm_min: tuple = ()
    norm_max: tuple = ()
    min: tuple = ()
    max: tuple = ()
    clamp_min: tuple = ()
    clamp_max: tuple = ()
    readonly: bool = False
    menu: tuple | None = None
    address: str | None = None      # set by a host that chooses it; otherwise /<page>/<name>
    writeonly: bool = False         # ACCESS 2: written by clients, never read
    typetags: str = ""              # style Call only: the TYPE published, an impulse when empty
    listen_calls: bool = False      # style Call only: its calls can be listened to (LISTEN_CALLS)


@dataclass(frozen=True)
class Leaf:
    address: str
    page: str               # TouchDesigner page name
    name: str               # TouchDesigner tuplet name
    kind: str               # Float, Int, Toggle, Menu, Str, Pulse, Momentary, RGB, RGBA, Call
    spec: ParSpec           # typetags, range and clip modes, for bounding
    description: str
    call: bool = False      # a function of the host: every message to it is a call, whatever its arguments (0.7.0)
    listen_calls: bool = False      # a function whose calls go to the clients that listen to it (0.8.0)

    @property
    def size(self) -> int:
        return self.spec.size

    @property
    def readonly(self) -> bool:
        return self.spec.readonly

    def type_of(self, values=None) -> str:
        """TYPE of the leaf; a Toggle's is its value, as libossia publishes it."""
        if self.kind == "Toggle":
            return "T" if values and values[0] else "F"
        return self.spec.typetags

    def attributes(self, values=None) -> dict:
        """The leaf's node, without CONTENTS."""
        node = {"FULL_PATH": self.address, "TYPE": self.type_of(values),
                "ACCESS": self.spec.access, "DESCRIPTION": self.description,
                "CRITICAL": True}
        if self.kind == "Menu":
            node["RANGE"] = [{"VALS": list(self.spec.menu)}]
        elif self.spec.bounded:
            node["RANGE"] = [{"MIN": lo, "MAX": hi} for lo, hi in zip(self.spec.mins, self.spec.maxs)]
            node["CLIPMODE"] = list(self.spec.clipmodes)
        if self.spec.units:     # the components of a color: not units, in the proposal
            node["EXTENDED_TYPE"] = list(self.spec.units)
        if self.call:
            node["LISTEN_CALLS"] = self.listen_calls
        value = json_value(self, values) if self.spec.access != ACCESS_SET else None
        if value is not None:
            node["VALUE"] = value
        return node

    def shape(self) -> tuple:
        """What a client cannot update in place: a change here is a removal
        and an addition."""
        return (self.kind, self.spec.typetags)


@dataclass(frozen=True)
class Unpublished:
    name: str
    style: str
    reason: str


def segment(text: str) -> str:
    """Address segment of a page or parameter name."""
    return _SEGMENT_RE.sub("_", text.lower()) or "_"


def address_of(page: str, name: str) -> str:
    return f"/{segment(page)}/{segment(name)}"


def _clipmode(lo: bool, hi: bool) -> str:
    return "both" if lo and hi else "low" if lo else "high" if hi else "none"


def _component(seq: tuple, i: int, default):
    return seq[i] if i < len(seq) else default


def leaf_of(par: ParDesc) -> Leaf | Unpublished:
    style, size = par.style, par.size
    if style == "Call":
        address = par.address or address_of(par.page, par.name)
        spec = ParSpec(address, style, 1, par.typetags or "I", (), (), None, False, False, segment(par.page), (),
                       ACCESS_SET)
        return Leaf(address, par.page, par.name, style, spec, par.label or par.name, True, par.listen_calls)
    if style in FLOAT_STYLES or style == "Int":
        kind = "Int" if style == "Int" else "Float"
    elif style == "RGBA" and size in COMPONENT_COLOR_UNITS:
        kind = "RGB" if size == 3 else "RGBA"
    elif style in ("Toggle", "Menu", "Str", "Pulse", "Momentary"):
        kind = style
    elif style == "StrMenu":
        kind = "Str"
    else:
        return Unpublished(par.name, style, f"{style} parameters are not published")
    if kind in ("Float", "Int") and not 1 <= size <= 4:
        return Unpublished(par.name, style, f"size {size} is not published")
    if kind == "Menu" and not par.menu:
        return Unpublished(par.name, style, "a Menu without names is not published")
    address = par.address or address_of(par.page, par.name)
    numeric = kind in ("Float", "Int", "RGB", "RGBA")
    mins, maxs, clipmodes = [], [], []
    if numeric:
        tag = "i" if kind == "Int" else "f"
        cast = (lambda v: int(round(v))) if tag == "i" else float
        for i in range(size):
            lo_clamped = bool(_component(par.clamp_min, i, False))
            hi_clamped = bool(_component(par.clamp_max, i, False))
            lo = _component(par.min if lo_clamped else par.norm_min, i, 0.0)
            hi = _component(par.max if hi_clamped else par.norm_max, i, 1.0)
            mins.append(cast(lo))
            maxs.append(cast(hi))
            clipmodes.append(_clipmode(lo_clamped, hi_clamped))
        typetags = tag * size
    elif kind == "Toggle":
        typetags = "T"
    elif kind in ("Pulse", "Momentary"):
        typetags = "I"
    else:
        typetags = "s"
    units = COMPONENT_COLOR_UNITS[size] if kind in ("RGB", "RGBA") else ()
    spec = ParSpec(address, kind, size if numeric else 1, typetags, tuple(mins), tuple(maxs),
                   tuple(str(m) for m in par.menu) if kind == "Menu" else None,
                   par.readonly, numeric, segment(par.page), tuple(clipmodes),
                   ACCESS_SET if par.writeonly else ACCESS_GET if par.readonly else ACCESS_BI, units)
    return Leaf(address, par.page, par.name, kind, spec, par.label or par.name)


def publish_all(pars) -> tuple[dict, list, list]:
    """Leaves by address, the parameters not published, and warnings: pages
    that share an address segment, addresses claimed twice (the first
    parameter keeps it)."""
    leaves: dict[str, Leaf] = {}
    unpublished: list[Unpublished] = []
    warnings: list[str] = []
    pages: dict[str, str] = {}
    shared: set[tuple] = set()
    for par in pars:
        leaf = leaf_of(par)
        if isinstance(leaf, Unpublished):
            unpublished.append(leaf)
            continue
        seg = segment(par.page)
        other = pages.setdefault(seg, par.page)
        if other != par.page and (other, par.page) not in shared:
            shared.add((other, par.page))
            warnings.append(f"pages {other!r} and {par.page!r} both publish under /{seg}")
        if leaf.address in leaves:
            first = leaves[leaf.address]
            unpublished.append(Unpublished(par.name, par.style, f"address {leaf.address} already taken by {first.name}"))
            warnings.append(f"address collision {leaf.address}: {first.name} kept, {par.name} not published")
            continue
        leaves[leaf.address] = leaf
    return leaves, unpublished, warnings


# -- values ----------------------------------------------------------------

def json_value(leaf: Leaf, values) -> list | None:
    """VALUE of the leaf, always as an array; None for an impulse or an
    unknown value."""
    if leaf.kind in ("Pulse", "Momentary") or values is None:
        return None
    if leaf.kind == "Toggle":
        return [bool(values[0])]
    if leaf.kind in ("Menu", "Str"):
        return [str(values[0])]
    if leaf.kind == "Int":
        return [int(v) for v in values]
    return [float(v) for v in values]


def encode(leaf: Leaf, values=None) -> bytes:
    """OSC message carrying a value of the leaf, or an impulse."""
    if leaf.kind in ("Pulse", "Momentary"):
        return encode_message(leaf.address, [IMPULSE], "I")
    if leaf.kind == "Toggle":
        flag = bool(values[0])
        return encode_message(leaf.address, [flag], "T" if flag else "F")
    return encode_message(leaf.address, json_value(leaf, values), leaf.spec.typetags)


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)




def decode(leaf: Leaf, message: Message) -> tuple | Refusal:
    """Values a received message sets on the leaf, bounded as its CLIPMODE
    says, or why it is refused. An impulse leaf takes any message and gives
    (IMPULSE,). A number that is not finite is refused for every leaf: no
    range bounds NaN, an integer cannot hold it, and JSON cannot write it,
    so that one such value in the tree makes the whole tree unreadable. So
    is a number that 32 bits do not hold, for an int leaf that does not
    bound it: it could not be sent to the clients."""
    args = message.args
    if leaf.readonly:
        return Refusal(leaf.address, "ACCESS 1: read-only")
    if leaf.kind in ("Pulse", "Momentary"):
        return (IMPULSE,)
    if leaf.kind == "Toggle":
        if len(args) == 1 and _number(args[0]) and not math.isfinite(args[0]):
            return Refusal(leaf.address, NOT_FINITE)
        if len(args) == 1 and (isinstance(args[0], bool) or _number(args[0])):
            return (bool(args[0]),)
        return Refusal(leaf.address, f"expects T, F or a number, got {message.typetags!r}")
    if leaf.kind == "Menu":
        if len(args) == 1 and isinstance(args[0], str) and args[0] in leaf.spec.menu:
            return (args[0],)
        return Refusal(leaf.address, f"{args!r} is not one of the menu's names")
    if leaf.kind == "Str":
        if len(args) == 1 and isinstance(args[0], str):
            return (args[0],)
        return Refusal(leaf.address, f"expects a string, got {message.typetags!r}")
    if len(args) != leaf.size or not all(_number(a) for a in args):
        return Refusal(leaf.address, f"expects {leaf.spec.typetags!r}, got {message.typetags!r}")
    if not all(map(math.isfinite, args)):
        return Refusal(leaf.address, NOT_FINITE)
    values = clamp(leaf.spec, args)[0]
    if leaf.kind == "Int" and not all(-2 ** 31 <= v <= 2 ** 31 - 1 for v in values):
        # once bounded: beyond a clamp it is the bound; without one, nothing can encode it
        return Refusal(leaf.address, "a number 32 bits do not hold")
    return values
