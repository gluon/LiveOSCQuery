# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Values from a CHOP, sent to the device.

A channel named after a leaf's address drives that leaf; a leaf of N
components takes the channels `<address>:1` to `<address>:N`. Each frame,
the leaves whose channels moved since their last reading become user
changes, which the session then bounds, filters and bundles like any other.
A channel is compared with its own last reading, never with the value the
device holds: an input that comes back to the value received is a write
(D-0108). A Toggle is on from 0.5, an Int
is rounded, a Pulse fires when its channel crosses 0.5 upwards. A channel
that names no leaf, or a leaf a CHOP cannot drive, is reported once. A
channel that is not finite (NaN, an infinity) is refused, whatever the leaf
(D-0105), a Pulse included, which does not fire; so is one outside what OSC
carries for its component (D-0121): an integer outside int32, a float
outside float32. Refused, it is reported once, counted in `refused` each time
it becomes so, and never rounded nor sent, so the host's frame does not fall
on OverflowError or struct.error.

TouchDesigner turns a dot in a channel name into an underscore, so a leaf's
channel is its address with dots replaced. Two leaves whose channels would
have the same name are reported, and that channel drives neither.
"""

from __future__ import annotations

import math
import struct

from .values import NOT_FINITE, OUT_OF_FLOAT32, OUT_OF_INT32

SEP = ":"
DRIVABLE = ("Float", "Int", "Toggle", "Pulse", "RGB", "RGBA")


def channel_of(address: str) -> str:
    """The channel name TouchDesigner keeps for an address."""
    return address.replace(".", "_")


def channel_names(address: str, size: int) -> list[str]:
    """Names of the channels that drive a leaf."""
    base = channel_of(address)
    return [base] if size == 1 else [f"{base}{SEP}{i}" for i in range(1, size + 1)]


class ChopInput:
    def __init__(self):
        self.previous: dict[str, float] = {}    # channel -> value at the last frame, for pulses
        self.last: dict[str, float] = {}        # channel -> value at its last reading, for the other leaves
        self.reported: set[str] = set()
        self.refused = 0                        # readings refused, counted once per stretch
        self._refusing: set[str] = set()        # channels whose last reading was refused
        self._specs = None
        self._by_channel: dict[str, str] = {}   # channel name -> address
        self.ambiguous: dict[str, tuple] = {}   # channel name -> the addresses it would name

    def index(self, specs: dict) -> list:
        """Map channel names to the leaves of `specs`. Returns the channel
        names that would name several leaves, with those leaves."""
        self._specs = specs
        by_channel: dict[str, list] = {}
        for address in sorted(specs):
            by_channel.setdefault(channel_of(address), []).append(address)
        self._by_channel = {c: a[0] for c, a in by_channel.items() if len(a) == 1}
        self.ambiguous = {c: tuple(a) for c, a in by_channel.items() if len(a) > 1}
        return sorted(self.ambiguous.items())

    def _target(self, name: str, specs: dict):
        """(address, component index) a channel drives, or (None, reason)."""
        base, sep, index = name.rpartition(SEP)
        if not sep or not index.isdigit():
            base, index = name, None
        if base in self.ambiguous:
            return None, "names several leaves: " + ", ".join(self.ambiguous[base])
        address = self._by_channel.get(base)
        if address is None:
            return None, "no leaf at this address"
        spec = specs[address]
        if index is None:
            if spec.size == 1:
                return address, 0
            return None, f"leaf of {spec.size} components: name its channels {base}{SEP}1 to {base}{SEP}{spec.size}"
        if not 1 <= int(index) <= spec.size or (spec.size == 1 and int(index) != 1):
            return None, f"no component {index!r} on a leaf of {spec.size}"
        return address, int(index) - 1

    def frame(self, specs: dict, channels: dict, current: dict) -> tuple[list, list]:
        """Changes to send, as (address, values), and the channels to report,
        as (name, reason), each reported once. `current` holds the last known
        values by address: it fills the components of a leaf whose channels
        did not move, and never stops a write."""
        if specs is not self._specs:
            self.index(specs)
        changes, report, moved = [], [], {}
        for name, value in channels.items():
            address, index = self._target(name, specs)
            spec = specs.get(address) if address else None
            reason = index if address is None else None
            if spec is not None and spec.style not in DRIVABLE:
                reason = f"a {spec.style} leaf cannot be driven by a CHOP"
            elif spec is not None and spec.readonly:
                reason = "read-only leaf"
            if reason is not None:
                if name not in self.reported:
                    self.reported.add(name)
                    report.append((name, reason))
                continue
            refusal = _refusal(spec, index, value)
            if refusal is not None:
                if name not in self._refusing:
                    self._refusing.add(name)
                    self.refused += 1
                    if name not in self.reported:
                        self.reported.add(name)
                        report.append((name, refusal))
                continue                        # refused: never rounded, never sent, never fires
            self._refusing.discard(name)
            if spec.style == "Pulse":
                before = self.previous.get(name, 0.0)
                self.previous[name] = value
                if value > 0.5 >= before:
                    changes.append((address, (None,)))
                continue
            if name in self.last and self.last[name] == value:
                continue                        # not moved since its last reading
            self.last[name] = value
            values = moved.setdefault(address, list(current.get(address) or (0,) * spec.size))
            if spec.style == "Toggle":
                values[index] = value >= 0.5
            elif spec.typetags[index] == "i":
                values[index] = int(round(value))
            else:
                values[index] = float(value)
        for address, values in moved.items():
            changes.append((address, tuple(values)))
        return changes, report


def _refusal(spec, index, value) -> str | None:
    """Why a channel's reading cannot go to the component it drives, or None."""
    if not math.isfinite(value):
        return NOT_FINITE
    if spec.style in ("Pulse", "Toggle"):
        return None
    tag = spec.typetags[index]
    if tag == "i" and not -2 ** 31 <= round(value) < 2 ** 31:
        return OUT_OF_INT32
    if tag == "f":
        try:
            struct.pack(">f", value)
        except OverflowError:
            return OUT_OF_FLOAT32
    return None
