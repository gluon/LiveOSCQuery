# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Outgoing values: refusal on read-only leaves, bounding to the owner's
range according to its CLIPMODE, and a repeat filter that also stops echoes.

The filter compares encoded OSC packets, so two floats that are equal once
rounded to 32 bits count as a repeat. A value received from the server is
noted, so that applying it to the parameter does not send it back.
"""

from __future__ import annotations

from dataclasses import dataclass

from .osc import IMPULSE, encode_message
from .params import ParSpec
from .tree import flat_tags


@dataclass(frozen=True)
class Refusal:
    address: str
    reason: str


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
    def __init__(self):
        self._last: dict[str, bytes] = {}

    def note(self, address: str, packet: bytes) -> None:
        """Record the last value known on both sides for `address`."""
        self._last[address] = packet

    def is_repeat(self, address: str, packet: bytes) -> bool:
        return self._last.get(address) == packet

    def forget(self, address: str | None = None) -> None:
        if address is None:
            self._last.clear()
        else:
            self._last.pop(address, None)


def wire_typetags(spec: ParSpec, values) -> str:
    """Typetags to send: a boolean's typetag is its value."""
    if spec.style == "Toggle":
        return "T" if values[0] else "F"
    return spec.typetags


def encode_write(spec: ParSpec, values) -> bytes | Refusal:
    """Encode a user change, clamped, without consulting the filter or the
    leaf's access."""
    if spec.style == "Pulse":
        arg = IMPULSE if spec.typetags == "I" else None
        return encode_message(spec.address, [arg], spec.typetags)
    if spec.style == "Toggle":
        flag = bool(values[0])
        return encode_message(spec.address, [flag], wire_typetags(spec, [flag]))
    if spec.style == "Menu":
        v = str(values[0])
        if v not in (spec.menu or ()):
            return Refusal(spec.address, f"{v!r} is not one of the device's values")
        return encode_message(spec.address, [v], "s")
    if spec.style == "Str":
        return encode_message(spec.address, [str(values[0])], "s")
    clamped, _ = clamp(spec, values)
    return encode_message(spec.address, clamped, spec.typetags)


def prepare_write(spec: ParSpec, values, repeats: RepeatFilter) -> bytes | Refusal | None:
    """Packet to send for a user change, a Refusal, or None for a repeat.
    Pulses are never filtered. On a read-only leaf, the value last received
    is not a change: applying it to the parameter is silent, anything else
    is refused."""
    if spec.readonly:
        packet = encode_write(spec, values)
        if isinstance(packet, bytes) and repeats.is_repeat(spec.address, packet):
            return None
        return Refusal(spec.address, "ACCESS GET: read-only")
    packet = encode_write(spec, values)
    if isinstance(packet, Refusal):
        return packet
    if spec.style != "Pulse":
        if repeats.is_repeat(spec.address, packet):
            return None
        repeats.note(spec.address, packet)
    return packet


def note_incoming(spec: ParSpec, args, repeats: RepeatFilter) -> None:
    """Record a value received from the server so it is not echoed back."""
    if spec.style == "Pulse":
        return
    if spec.style == "Toggle":
        flag = bool(args[0])
        repeats.note(spec.address, encode_message(spec.address, [flag], wire_typetags(spec, [flag])))
        return
    repeats.note(spec.address, encode_message(spec.address, list(args), spec.typetags))
