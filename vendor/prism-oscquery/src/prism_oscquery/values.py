# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Outgoing values: refusal on read-only leaves, bounding to the owner's
range according to its CLIPMODE, and a repeat filter that also stops echoes.

The filter compares encoded OSC packets, so two floats that are equal once
rounded to 32 bits count as a repeat. Only the repeat of the client's own
last write is filtered (JB, R2, A): a write equal to the last value received
from the device always goes, and a value received makes the next write go,
whatever it is. It holds for a leaf the device sends the changes of: a leaf
that is not listened to may have moved since the client wrote it, and a
write to it always goes. On a read-only leaf, the value last received is
noted, so that applying it to the parameter is silent rather than refused.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass

from .osc import IMPULSE, encode_message, typetag_of
from .params import ParSpec
from .tree import Leaf, flat_tags


@dataclass(frozen=True)
class Refusal:
    address: str
    reason: str


NOT_FINITE = "NaN and the infinities are no value"
OUT_OF_INT32 = "outside the 32-bit integers OSC carries"
OUT_OF_FLOAT32 = "outside the 32-bit floats OSC carries"


def _not_finite(v) -> bool:
    return isinstance(v, float) and not math.isfinite(v)


def clamp(spec: ParSpec, values) -> tuple[tuple, bool]:
    """Bound each numeric component as the owner's CLIPMODE says: low clamps
    to MIN, high to MAX, both to the two, none (or absent) leaves the value
    as it is. Integers are rounded first. Returns the values and whether any
    changed."""
    out, changed = [], False
    for i, (tag, v) in enumerate(zip(flat_tags(spec.typetags), values)):
        if tag in "fi":
            v = float(v)
            if tag == "i":
                v = int(round(v))
            lo = spec.mins[i] if i < len(spec.mins) else None
            hi = spec.maxs[i] if i < len(spec.maxs) else None
            c = v
            if spec.clamp_min(i) and isinstance(lo, (int, float)) and c < lo:
                c = lo
            if spec.clamp_max(i) and isinstance(hi, (int, float)) and c > hi:
                c = hi
            c = int(c) if tag == "i" else float(c)
            changed |= c != v
            v = c
        out.append(v)
    return tuple(out), changed


class RepeatFilter:
    """The client's last write per address, and the value last received."""

    def __init__(self):
        self._last: dict[str, bytes] = {}           # our own last write
        self._received: dict[str, bytes] = {}       # the device's last value

    def note(self, address: str, packet: bytes) -> None:
        """Record the client's own write to `address`."""
        self._last[address] = packet

    def received(self, address: str, packet: bytes) -> None:
        """Record a value from the device: the next write to `address` goes."""
        self._received[address] = packet
        self._last.pop(address, None)

    def is_repeat(self, address: str, packet: bytes) -> bool:
        """Whether `packet` repeats the client's own last write."""
        return self._last.get(address) == packet

    def is_received(self, address: str, packet: bytes) -> bool:
        return self._received.get(address) == packet

    def forget(self, address: str | None = None) -> None:
        if address is None:
            self._last.clear()
            self._received.clear()
        else:
            self._last.pop(address, None)
            self._received.pop(address, None)


_INT = {"i": ("int32", 2 ** 31), "h": ("int64", 2 ** 63)}


def check_osc_args(typetags: str, values) -> None:
    """Each argument fits its OSC type (D-0126): i an int32, h an int64, f a
    finite float32 within its bounds, d a finite double. Raises ValueError
    naming the type, before struct does it with an error of its own."""
    for tag, value in zip(flat_tags(typetags), values):
        if tag in _INT:
            name, bound = _INT[tag]
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"{value!r} is not finite: no {name}")
            if not -bound <= int(value) < bound:
                raise ValueError(f"{value!r} is outside {name}")
        elif tag in "fd":
            if not math.isfinite(value):
                raise ValueError(f"{value!r} is not finite: no {'float32' if tag == 'f' else 'double'}")
            if tag == "f":
                try:
                    struct.pack(">f", value)
                except OverflowError:
                    raise ValueError(f"{value!r} is outside float32") from None


def wire_typetags(spec: ParSpec, values) -> str:
    """Typetags to send: a boolean's typetag is its value."""
    if spec.style == "Toggle":
        return "T" if values[0] else "F"
    return spec.typetags


def encode_write(spec: ParSpec, values) -> bytes | Refusal:
    """Encode a user change, clamped, without consulting the filter or the
    leaf's access. A number that is not finite is refused, for a numeric
    leaf and for a boolean: it is never sent to the device. A number outside
    its OSC type raises ValueError (D-0126, check_osc_args)."""
    if spec.style == "Pulse":
        arg = IMPULSE if spec.typetags == "I" else None
        return encode_message(spec.address, [arg], spec.typetags)
    if spec.style == "Toggle":
        if _not_finite(values[0]):
            return Refusal(spec.address, NOT_FINITE)
        flag = bool(values[0])
        return encode_message(spec.address, [flag], wire_typetags(spec, [flag]))
    if spec.style == "Menu":
        v = str(values[0])
        if v not in (spec.menu or ()):
            return Refusal(spec.address, f"{v!r} is not one of the device's values")
        return encode_message(spec.address, [v], "s")
    if spec.style == "Str":
        return encode_message(spec.address, [str(values[0])], "s")
    if any(map(_not_finite, values)):
        return Refusal(spec.address, NOT_FINITE)
    clamped, _ = clamp(spec, values)
    check_osc_args(spec.typetags, clamped)
    return encode_message(spec.address, clamped, spec.typetags)


def encode_call(leaf: Leaf, spec: ParSpec | None, args) -> bytes | Refusal:
    """Encode a call of a function of the device. The arguments take the types
    its TYPE publishes, a number for an f sent as a float; those beyond it
    take the type of their Python value, since a device may publish only the
    arguments it needs. Of a TYPE N or I, no argument is an impulse. `spec`:
    what a parameter of that type is, None for a type that has none (a mix
    such as fis), which is called all the same. ValueError, TypeError or
    OverflowError for what OSC does not carry."""
    args, tags = list(args), flat_tags(leaf.typetags)
    if tags in ("N", "I"):
        if not args:
            return encode_message(leaf.address, [IMPULSE if tags == "I" else None], tags)
        published = ""
    else:
        published = leaf.typetags
        if len(args) < len(tags):
            return Refusal(leaf.address, f"{len(args)} arguments for the type {leaf.typetags!r}")
        if spec is not None and len(args) == spec.size:
            return encode_write(spec, args)
    wire, values = call_args(published, args)
    return encode_message(leaf.address, values, wire)


def call_args(published: str, args) -> tuple[str, list]:
    """The type tags and the values of a call: the types of `published`, then
    those of the Python values beyond it. As many arguments as `published`
    has types, at least."""
    wire, values, rest = "", [], iter(args)
    for tag in published:
        if tag in "[]":
            wire += tag
            continue
        v = next(rest)
        if tag in "TF":
            tag = "T" if v else "F"
        elif tag == "i" and isinstance(v, float):
            v = round(v)
        wire += tag
        values.append(v)
    for v in rest:
        wire += typetag_of(v)
        values.append(v)
    check_osc_args(wire, values)
    return wire, values


def prepare_write(spec: ParSpec, values, repeats: RepeatFilter, listened: bool = True) -> bytes | Refusal | None:
    """Packet to send for a user change, a Refusal, or None for a repeat of
    the client's own last write. Pulses are never filtered. On a read-only
    leaf, the value last received is not a change: applying it to the
    parameter is silent, anything else is refused. `listened`: whether the
    device says when the leaf changes; if not, it may have moved since the
    client wrote it, nothing is a repeat and every write goes."""
    if spec.readonly:
        packet = encode_write(spec, values)
        if isinstance(packet, bytes) and repeats.is_received(spec.address, packet):
            return None
        return Refusal(spec.address, "ACCESS GET: read-only")
    packet = encode_write(spec, values)
    if isinstance(packet, Refusal):
        return packet
    if spec.style != "Pulse":
        if listened and repeats.is_repeat(spec.address, packet):
            return None
        repeats.note(spec.address, packet)
    return packet


def fits(spec: ParSpec, args) -> bool:
    """Whether a value received suits the leaf: one argument per value, a
    number for f and i (for i, one that 32 bits hold once rounded; for f, one
    a float32 holds), a string for s, a boolean or a number for T and F. What
    does not fit cannot be encoded for the repeat filter, nor become the value
    of the parameter. A pulse carries no value: anything fits."""
    if spec.style == "Pulse":
        return True
    tags = flat_tags(spec.typetags)
    if len(args) != len(tags):
        return False
    for tag, v in zip(tags, args):
        number = isinstance(v, (int, float)) and not isinstance(v, bool)
        if tag == "i":
            if not number or not -2 ** 31 <= v <= 2 ** 31 - 1:      # false for NaN too
                return False
        elif tag == "f":
            if not number:
                return False
            try:
                struct.pack(">f", v)
            except (OverflowError, struct.error):
                return False
        elif tag == "s":
            if not isinstance(v, str):
                return False
        elif tag in "TF" and not (number or isinstance(v, bool)):
            return False
    return True


def note_incoming(spec: ParSpec, args, repeats: RepeatFilter) -> None:
    """Record a value received from the server: the next write to its leaf
    goes, and on a read-only leaf giving it back is silent."""
    if spec.style == "Pulse":
        return
    if spec.style == "Toggle":
        flag = bool(args[0])
        repeats.received(spec.address, encode_message(spec.address, [flag], wire_typetags(spec, [flag])))
        return
    repeats.received(spec.address, encode_message(spec.address, list(args), spec.typetags))
