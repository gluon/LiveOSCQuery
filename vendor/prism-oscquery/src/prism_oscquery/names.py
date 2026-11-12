# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Address to TouchDesigner parameter name table.

TouchDesigner custom parameter names start with an uppercase letter followed
by lowercase letters and digits only, and a multi-component parameter name
cannot end with a digit. A Float of size 3 named Vec occupies Vec1, Vec2 and
Vec3, an RGB named Col occupies Colr, Colg and Colb; creating Vec1 next to
that Float silently replaces it, so every component name is reserved.

Names are deterministic: a fresh table assigns addresses in sorted order.
They are stable: an address already in the table keeps its name when others
arrive. A base name already taken gets a suffix derived from the address
only (CRC-32 in hexadecimal), so it does not depend on arrival order.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass
from typing import Iterable

from .params import ParSpec

COMPONENTS = {"RGB": "rgb", "RGBA": "rgba"}
HEADER = ("address", "name", "style", "size", "page")
_NAME_RE = re.compile(r"^[A-Z][a-z0-9]*$")


def is_valid_name(name: str, size: int = 1) -> bool:
    return bool(_NAME_RE.match(name)) and not (size > 1 and name[-1].isdigit())


def base_name(address: str) -> str:
    """Lowercase alphanumerics of the address, first letter uppercased."""
    body = re.sub(r"[^a-z0-9]", "", address.lower())
    if not body or not body[0].isalpha():
        body = "p" + body
    return body[0].upper() + body[1:]


def component_names(name: str, style: str, size: int) -> list[str]:
    if style in COMPONENTS:
        return [name + c for c in COMPONENTS[style]]
    if size > 1:
        return [f"{name}{i}" for i in range(1, size + 1)]
    return [name]


def _fit(name: str, size: int) -> str:
    return name + "v" if size > 1 and name[-1].isdigit() else name


@dataclass(frozen=True)
class Collision:
    address: str
    wanted: str
    assigned: str


class NameTable:
    def __init__(self, rows: Iterable[Iterable] = (), reserved: Iterable[str] = ()):
        """`reserved` names are never given to an address: the host's own
        parameters, for instance."""
        self.reserved = frozenset(reserved)
        self._name: dict[str, str] = {}
        self._meta: dict[str, tuple[str, int, str]] = {}
        for row in rows:
            row = [str(c) for c in row]
            if tuple(row[:len(HEADER)]) == HEADER:
                continue
            address, name, style, size, page = row[:5]
            self._name[address] = name
            self._meta[address] = (style, int(size), page)

    def name(self, address: str) -> str | None:
        return self._name.get(address)

    def address(self, name: str) -> str | None:
        for a, n in self._name.items():
            if n == name:
                return a
        return None

    def addresses(self) -> list[str]:
        return sorted(self._name)

    def rows(self) -> list[tuple]:
        out = [HEADER]
        for a in sorted(self._name):
            style, size, page = self._meta[a]
            out.append((a, self._name[a], style, str(size), page))
        return out

    def assign(self, specs: Iterable[ParSpec]) -> list[Collision]:
        """Rebuild the table for `specs`, keeping existing names that still fit.
        Returns the addresses whose wanted name was taken."""
        specs = {s.address: s for s in specs}
        previous = self._name
        self._name, self._meta = {}, {}
        taken: set[str] = set(self.reserved)
        collisions: list[Collision] = []

        def place(address: str, name: str) -> None:
            spec = specs[address]
            self._name[address] = name
            self._meta[address] = (spec.style, spec.size, spec.page)
            taken.add(name)
            taken.update(component_names(name, spec.style, spec.size))

        def free(name: str, spec: ParSpec) -> bool:
            return is_valid_name(name, spec.size) and not (
                ({name} | set(component_names(name, spec.style, spec.size))) & taken)

        kept = sorted(a for a in specs if a in previous)
        fresh = sorted(a for a in specs if a not in previous)
        retry = []
        for address in kept:
            if free(previous[address], specs[address]):
                place(address, previous[address])
            else:
                retry.append(address)
        for address in retry + fresh:
            spec = specs[address]
            wanted = _fit(base_name(address), spec.size)
            if free(wanted, spec):
                place(address, wanted)
                continue
            candidate = _fit(wanted + format(zlib.crc32(address.encode()), "08x"), spec.size)
            n = 2
            while not free(candidate, spec):
                candidate = _fit(f"{wanted}{format(zlib.crc32(address.encode()), '08x')}x{n}", spec.size)
                n += 1
            place(address, candidate)
            collisions.append(Collision(address, wanted, candidate))
        return collisions
