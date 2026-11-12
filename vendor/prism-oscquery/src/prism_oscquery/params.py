# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Which TouchDesigner custom parameter a leaf becomes, or why it is skipped.

Styles are TouchDesigner parameter styles, named here as plain strings so
that this module stays free of any TouchDesigner import. A type that has no
faithful parameter is skipped and reported, never approximated.
"""

from __future__ import annotations

from dataclasses import dataclass

from .tree import ACCESS_BI, ACCESS_GET, ACCESS_NONE, ACCESS_SET, Leaf, Tree, flat_tags

NUMERIC = "fi"
COLOR_UNITS = {3: ("color.rgb", "RGB"), 4: ("color.rgba", "RGBA")}
# libossia writes and reads a color as one name per component, in UNIT or in
# EXTENDED_TYPE; a single "color.rgb" is not a unit it knows.
COMPONENT_COLOR_UNITS = {
    3: ("color.rgb.r", "color.rgb.g", "color.rgb.b"),
    4: ("color.rgb.r", "color.rgb.g", "color.rgb.b", "color.rgb.a"),
}
# CLIPMODE values of the spec, plus wrap and fold that libossia also publishes.
# Only low, high and both bound a value here; wrap and fold are left to the
# device, which applies them on reception.
CLIPMODES = ("none", "low", "high", "both", "wrap", "fold")


@dataclass(frozen=True)
class ParSpec:
    address: str
    style: str          # Float, Int, Toggle, Str, Menu, Pulse, RGB, RGBA
    size: int
    typetags: str
    mins: tuple
    maxs: tuple
    menu: tuple | None
    readonly: bool
    bounded: bool       # MIN and MAX present: the slider range
    page: str
    clipmodes: tuple = ()   # one per component; absent means none
    access: int | None = ACCESS_BI
    units: tuple = ()

    @property
    def label(self) -> str:
        return self.address

    def clipmode(self, i: int = 0) -> str:
        return self.clipmodes[i] if i < len(self.clipmodes) else "none"

    def clamp_min(self, i: int = 0) -> bool:
        return self.clipmode(i) in ("low", "both")

    def clamp_max(self, i: int = 0) -> bool:
        return self.clipmode(i) in ("high", "both")


@dataclass(frozen=True)
class Skipped:
    address: str
    reason: str


def _bounds(leaf: Leaf) -> tuple[tuple, tuple, bool]:
    mins = tuple(r.min if r else None for r in leaf.ranges)
    maxs = tuple(r.max if r else None for r in leaf.ranges)
    bounded = bool(leaf.ranges) and all(
        isinstance(a, (int, float)) and isinstance(b, (int, float)) for a, b in zip(mins, maxs))
    return mins, maxs, bounded


def _clipmodes(leaf: Leaf) -> tuple:
    """One clip mode per component; a single CLIPMODE covers every component.
    Unknown values read as none."""
    modes = [m.lower() if isinstance(m, str) else "none" for m in leaf.clipmodes]
    size = len(flat_tags(leaf.typetags))
    if len(modes) == 1:
        modes = modes * size
    if len(modes) != size:
        modes = ["none"] * size
    return tuple(m if m in CLIPMODES else "none" for m in modes)


def spec_for(leaf: Leaf) -> ParSpec | Skipped:
    t = flat_tags(leaf.typetags)
    if t != leaf.typetags and not all(c in NUMERIC for c in t):
        return Skipped(leaf.address, f"unsupported type {leaf.typetags!r}")
    if leaf.access == ACCESS_NONE:
        return Skipped(leaf.address, "ACCESS 0: nothing to read or write")
    readonly = leaf.access == ACCESS_GET
    clipmodes = _clipmodes(leaf)

    def make(style, size=1, mins=(), maxs=(), menu=None, bounded=False):
        return ParSpec(leaf.address, style, size, leaf.typetags, mins, maxs, menu, readonly, bounded, leaf.page,
                       clipmodes, leaf.access, tuple(str(u) for u in leaf.units))

    if len(t) == 1:
        if t in NUMERIC:
            mins, maxs, bounded = _bounds(leaf)
            return make("Float" if t == "f" else "Int", 1, mins, maxs, bounded=bounded)
        if t in "TF":
            return make("Toggle")
        if t == "s":
            vals = leaf.ranges[0].vals if leaf.ranges and leaf.ranges[0] else None
            if vals:
                return make("Menu", menu=tuple(str(v) for v in vals), bounded=True)
            return make("Str")
        if t in "NI":
            return make("Pulse")
        return Skipped(leaf.address, f"unsupported type {t!r}")
    if 2 <= len(t) <= 4 and all(c in NUMERIC for c in t):
        mins, maxs, bounded = _bounds(leaf)
        unit, style = COLOR_UNITS.get(len(t), (None, None))
        components = COMPONENT_COLOR_UNITS.get(len(t))
        if unit and (unit in leaf.units or components in (tuple(leaf.units), tuple(leaf.extended_types))):
            return make(style, len(t), mins, maxs, bounded=bounded)
        return make("Int" if all(c == "i" for c in t) else "Float", len(t), mins, maxs, bounded=bounded)
    return Skipped(leaf.address, f"unsupported type {t!r}")


def specs_for(tree: Tree) -> tuple[dict[str, ParSpec], list[Skipped], list[str]]:
    """Specs by address, skipped leaves, and warnings for unbounded numerics."""
    specs: dict[str, ParSpec] = {}
    skipped: list[Skipped] = []
    warnings: list[str] = []
    for address in sorted(tree.leaves):
        spec = spec_for(tree.leaves[address])
        if isinstance(spec, Skipped):
            skipped.append(spec)
            continue
        specs[address] = spec
        if spec.style in ("Float", "Int", "RGB", "RGBA") and not spec.bounded:
            warnings.append(f"{address}: no RANGE, created unbounded")
        published = [m.lower() for m in tree.leaves[address].clipmodes if isinstance(m, str)]
        for mode in sorted(set(published)):
            if mode in ("wrap", "fold"):
                warnings.append(f"{address}: CLIPMODE {mode} left to the device")
            elif mode not in CLIPMODES:
                warnings.append(f"{address}: unknown CLIPMODE {mode!r}, read as none")
    return specs, skipped, warnings


ACCESS_TEXT = {ACCESS_GET: "R", ACCESS_SET: "W", ACCESS_BI: "RW", None: "RW"}


def _number(v) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) else str(v)


def describe(spec: ParSpec) -> tuple[str, str, str, str]:
    """Access (R, W, RW), OSC type, range and unit of a leaf, as text for the
    values table. A range common to every component is written once."""
    access = ACCESS_TEXT.get(spec.access, "RW")
    if spec.style == "Menu":
        rng = " | ".join(spec.menu or ())
    elif spec.bounded:
        parts = [f"{_number(lo)}..{_number(hi)}" for lo, hi in zip(spec.mins, spec.maxs)]
        rng = parts[0] if len(set(parts)) == 1 else " ".join(parts)
    else:
        rng = ""
    return access, spec.typetags, rng, " ".join(spec.units)

