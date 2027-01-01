# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Reading and normalising an OSCQuery namespace.

An attribute given per value (VALUE, RANGE, CLIPMODE, UNIT, EXTENDED_TYPE)
is an array with one item per value. The proposal also lets a server write
one item for all the values, and asks for an inner array where the TYPE has
brackets: both come out here as one item per value, flat, brackets kept in
the typetags only. A boolean published as TYPE "T" or "F" with VALUE null
takes its value from the typetag.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ACCESS_NONE, ACCESS_GET, ACCESS_SET, ACCESS_BI = 0, 1, 2, 3


class TreeError(ValueError):
    """A node that cannot be read at all."""


@dataclass(frozen=True)
class Range:
    min: float | int | None = None
    max: float | int | None = None
    vals: tuple | None = None


@dataclass(frozen=True)
class Leaf:
    """A node that carries a TYPE: one OSC method of the device."""
    address: str
    typetags: str
    value: tuple | None
    ranges: tuple
    access: int | None
    clipmodes: tuple = ()
    units: tuple = ()
    description: str | None = None
    tags: tuple = ()
    extended_types: tuple = ()
    critical: bool = False
    raw: dict = field(default_factory=dict, compare=False, repr=False)     # kept for compatibility: no longer filled
    has_value: bool = True      # its node carries a VALUE; `value` of a T or an F is made from its TYPE without one
    listen_calls: bool | None = None    # LISTEN_CALLS: whether the calls of a function can be listened to

    @property
    def page(self) -> str:
        """First level of the address; root leaves go to "root"."""
        parts = [p for p in self.address.split("/") if p]
        return parts[0] if len(parts) > 1 else "root"

    @property
    def function(self) -> bool:
        """Whether the tree publishes a function: ACCESS 2 and no VALUE. A
        parameter that is only written, published without its value, reads the
        same: nothing in the tree tells the two apart."""
        return self.access == ACCESS_SET and not self.has_value


@dataclass
class Tree:
    leaves: dict[str, Leaf] = field(default_factory=dict)
    containers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class HostInfo:
    name: str | None
    osc_port: int | None
    osc_transport: str | None
    ws_port: int | None
    ws_ip: str | None
    extensions: dict
    osc_ip: str | None = None

    def supports(self, extension: str) -> bool:
        return bool(self.extensions.get(extension, False))


def as_list(value) -> list:
    """Scalar or array form of an attribute, always as a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def flat_tags(typetags: str) -> str:
    """The types of a TYPE, one character per value, without the brackets."""
    return typetags.replace("[", "").replace("]", "")


def _nested(typetags: str) -> list | None:
    """A TYPE as lists of types and lists; None if its brackets do not balance."""
    stack: list[list] = [[]]
    for c in typetags:
        if c == "[":
            stack.append([])
        elif c == "]":
            if len(stack) == 1:
                return None
            inner = stack.pop()
            stack[-1].append(inner)
        else:
            stack[-1].append(c)
    return stack[0] if len(stack) == 1 else None


def _count(shape: list) -> int:
    return sum(_count(n) if isinstance(n, list) else 1 for n in shape)


def _walk(shape: list, raw) -> list | None:
    if not isinstance(raw, list):
        return [raw] * _count(shape)
    if len(raw) != len(shape):
        return None
    out: list = []
    for node, item in zip(shape, raw):
        if isinstance(node, list):
            inner = _walk(node, item)
            if inner is None:
                return None
            out += inner
        elif isinstance(item, list):
            return None
        else:
            out.append(item)
    return out


def per_value(typetags: str, raw) -> list | None:
    """An attribute with one item per value of `typetags`, flat, from any of
    the forms of the proposal; None when it has another shape."""
    shape = _nested(typetags)
    if shape is None:
        return None
    if isinstance(raw, list) and len(raw) == _count(shape) and not any(isinstance(r, list) for r in raw):
        return list(raw)
    return _walk(shape, raw)


def _per_value_or_given(typetags: str, raw) -> tuple:
    """For attributes that a wrong number of items does not make unusable."""
    if raw is None:
        return ()
    items = per_value(typetags, raw)
    return tuple(items if items is not None else as_list(raw))


def _range(entry) -> Range | None:
    if entry is None or not isinstance(entry, dict):
        return None
    vals = entry.get("VALS")
    return Range(entry.get("MIN"), entry.get("MAX"), tuple(vals) if vals is not None else None)


def _value(typetags: str, raw_value, address: str, warnings: list) -> tuple | None:
    tags = flat_tags(typetags)
    if raw_value is None and not any(t in "TF" for t in tags):
        return None
    if raw_value is None:
        values = [None] if len(tags) == 1 else []
    else:
        values = per_value(typetags, raw_value)
    if values is None or len(values) != len(tags):
        warnings.append(f"{address}: VALUE has {len(as_list(raw_value))} items for TYPE {typetags!r}")
        return None
    out = []
    for tag, v in zip(tags, values):
        if tag == "T" and v is None:
            out.append(True)
        elif tag == "F" and v is None:
            out.append(False)
        else:
            out.append(v)
    return tuple(out)


def parse_leaf(node: dict, warnings: list | None = None) -> Leaf:
    """Normalise one node that has a TYPE."""
    if warnings is None:
        warnings = []
    address = node.get("FULL_PATH")
    if not isinstance(address, str) or not address.startswith("/"):
        raise TreeError(f"node without a valid FULL_PATH: {address!r}")
    typetags = node.get("TYPE")
    if not isinstance(typetags, str) or not typetags:
        raise TreeError(f"{address}: no TYPE")
    if _nested(typetags) is None:
        raise TreeError(f"{address}: the brackets of TYPE {typetags!r} do not balance")
    access = node.get("ACCESS")
    raw_range = node.get("RANGE")
    items = per_value(typetags, raw_range) if as_list(raw_range) else []
    if items is None:
        warnings.append(f"{address}: RANGE has {len(as_list(raw_range))} items for TYPE {typetags!r}")
        items = []
    ranges = tuple(_range(r) for r in items)
    return Leaf(
        address=address,
        typetags=typetags,
        value=_value(typetags, node.get("VALUE"), address, warnings),
        ranges=ranges,
        access=access if isinstance(access, int) else None,
        clipmodes=_per_value_or_given(typetags, node.get("CLIPMODE")),
        units=_per_value_or_given(typetags, node.get("UNIT")),
        description=node.get("DESCRIPTION"),
        tags=tuple(as_list(node.get("TAGS"))),
        extended_types=_per_value_or_given(typetags, node.get("EXTENDED_TYPE")),
        critical=bool(node.get("CRITICAL", False)),
        has_value=bool(as_list(node.get("VALUE"))),
        listen_calls=node["LISTEN_CALLS"] if isinstance(node.get("LISTEN_CALLS"), bool) else None,
    )


def parse_tree(doc: dict) -> Tree:
    """Walk a namespace (the root or any subtree) into leaves and containers.
    A node may be both a leaf and a container."""
    tree = Tree()
    stack = [doc]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            tree.warnings.append(f"ignored non-object node {node!r}")
            continue
        if "TYPE" in node:
            try:
                leaf = parse_leaf(node, tree.warnings)
                tree.leaves[leaf.address] = leaf
            except TreeError as e:
                tree.warnings.append(str(e))
        elif isinstance(node.get("FULL_PATH"), str):
            tree.containers.append(node["FULL_PATH"])
        contents = node.get("CONTENTS")
        if isinstance(contents, dict):
            stack.extend(contents[k] for k in sorted(contents, reverse=True))
    return tree


def values_below(doc):
    """(address, VALUE as given) of every leaf of a namespace that has one."""
    stack = [doc]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        if "VALUE" in node and isinstance(node.get("FULL_PATH"), str):
            yield node["FULL_PATH"], node["VALUE"]
        contents = node.get("CONTENTS")
        if isinstance(contents, dict):
            stack.extend(contents.values())


def parse_host_info(doc: dict) -> HostInfo:
    ext = doc.get("EXTENSIONS")
    return HostInfo(
        name=doc.get("NAME"),
        osc_port=doc.get("OSC_PORT"),
        osc_transport=doc.get("OSC_TRANSPORT"),
        ws_port=doc.get("WS_PORT"),
        ws_ip=doc.get("WS_IP"),
        osc_ip=doc.get("OSC_IP"),
        extensions=ext if isinstance(ext, dict) else {},
    )
