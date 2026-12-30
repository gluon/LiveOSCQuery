# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Binary OSC 1.0 codec for the types f, i, s, T, F, N and I.

Messages carry a list of arguments; a typetag of several characters is a
list value. The array brackets [ and ] are typetags that take no argument:
the arguments stay flat. Bundles are decoded recursively; their time tags
are dropped.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

SUPPORTED_TYPES = "fisTFNI"


class OscError(ValueError):
    """Malformed packet, or a type this codec does not handle."""


class _Impulse:
    """The OSC impulse value (typetag I), distinct from None (typetag N)."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "IMPULSE"


IMPULSE = _Impulse()


@dataclass(frozen=True)
class Message:
    address: str
    typetags: str
    args: tuple = field(default_factory=tuple)


def _pad(data: bytes) -> bytes:
    return data + b"\0" * (4 - len(data) % 4)


def _osc_string(text: str) -> bytes:
    return _pad(text.encode("utf-8"))


def typetag_of(value) -> str:
    """Typetag a Python value maps to when no typetag is imposed."""
    if value is True:
        return "T"
    if value is False:
        return "F"
    if value is None:
        return "N"
    if value is IMPULSE:
        return "I"
    if isinstance(value, int):
        return "i"
    if isinstance(value, float):
        return "f"
    if isinstance(value, str):
        return "s"
    raise OscError(f"no OSC type for {value!r}")


def encode_message(address: str, args=(), typetags: str | None = None) -> bytes:
    """Encode one message. `typetags` forces the wire type of each argument,
    for instance `f` for an integral value held by a float parameter."""
    if not address.startswith("/"):
        raise OscError(f"address must start with '/': {address!r}")
    args = list(args)
    if typetags is None:
        typetags = "".join(typetag_of(a) for a in args)
    types = typetags.replace("[", "").replace("]", "")
    if len(types) != len(args):
        raise OscError(f"{len(args)} arguments for typetag {typetags!r}")
    body = b""
    for tag, value in zip(types, args):
        if tag == "f":
            body += struct.pack(">f", float(value))
        elif tag == "i":
            body += struct.pack(">i", int(value))
        elif tag == "h":
            body += struct.pack(">q", int(value))
        elif tag == "d":
            body += struct.pack(">d", float(value))
        elif tag == "s":
            body += _osc_string(str(value))
        elif tag in "TFNI":
            pass
        else:
            raise OscError(f"unsupported typetag {tag!r}")
    return _osc_string(address) + _osc_string("," + typetags) + body


def _read_string(data: bytes, pos: int) -> tuple[str, int]:
    end = data.find(b"\0", pos)
    if end < 0:
        raise OscError("unterminated string")
    try:
        text = data[pos:end].decode("utf-8")
    except UnicodeDecodeError as e:
        raise OscError(f"a string that is not UTF-8: {bytes(data[pos:end])[:32]!r}") from e
    return text, (end + 4) & ~3


def _decode_message(data: bytes) -> Message:
    address, pos = _read_string(data, 0)
    if not address.startswith("/"):
        raise OscError(f"bad address {address!r}")
    if pos >= len(data):
        return Message(address, "", ())
    tags, pos = _read_string(data, pos)
    if not tags.startswith(","):
        raise OscError(f"bad typetag string {tags!r}")
    tags = tags[1:]
    args = []
    for tag in tags:
        if tag in "[]":
            continue
        if tag == "f":
            if pos + 4 > len(data):
                raise OscError("truncated float")
            args.append(struct.unpack_from(">f", data, pos)[0])
            pos += 4
        elif tag == "i":
            if pos + 4 > len(data):
                raise OscError("truncated int")
            args.append(struct.unpack_from(">i", data, pos)[0])
            pos += 4
        elif tag == "s":
            text, pos = _read_string(data, pos)
            args.append(text)
        elif tag == "T":
            args.append(True)
        elif tag == "F":
            args.append(False)
        elif tag == "N":
            args.append(None)
        elif tag == "I":
            args.append(IMPULSE)
        else:
            raise OscError(f"unsupported typetag {tag!r} at {address}")
    return Message(address, tags, tuple(args))


def decode_packet(data: bytes) -> list[Message]:
    """Decode a message or a bundle into its messages, in order."""
    if data.startswith(b"#bundle\0"):
        pos = 16
        out: list[Message] = []
        while pos < len(data):
            if pos + 4 > len(data):
                raise OscError("truncated bundle element size")
            size = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            if size < 0 or pos + size > len(data):
                raise OscError("bad bundle element size")
            out.extend(decode_packet(data[pos:pos + size]))
            pos += size
        return out
    return [_decode_message(data)]


def encode_bundle(packets, timetag: int = 1) -> bytes:
    """Bundle already encoded packets; time tag 1 means immediately."""
    body = b"".join(struct.pack(">i", len(p)) + p for p in packets)
    return b"#bundle\0" + struct.pack(">Q", timetag) + body


def packets_of(data: bytes) -> list[bytes]:
    """The packets of a bundle this module encoded, as they are; [data] for
    a message."""
    if not data.startswith(b"#bundle\0"):
        return [data]
    out, pos = [], BUNDLE_HEADER
    while pos < len(data):
        size = struct.unpack_from(">i", data, pos)[0]
        out.append(data[pos + 4:pos + 4 + size])
        pos += 4 + size
    return out


BUNDLE_HEADER = 16          # "#bundle\0" and the time tag
UDP_LIMIT = 1400            # stays under a usual Ethernet MTU


def split_bundles(packets, limit: int = UDP_LIMIT, timetag: int = 1) -> list[bytes]:
    """Group encoded packets into bundles of at most `limit` bytes, in order.
    A packet too large for a bundle of its own under the limit goes alone,
    unbundled; a group of one packet goes unbundled too."""
    out, group, size = [], [], BUNDLE_HEADER

    def close():
        if group:
            out.append(group[0] if len(group) == 1 else encode_bundle(group, timetag))

    for p in packets:
        if BUNDLE_HEADER + 4 + len(p) > limit:
            close()
            group, size = [], BUNDLE_HEADER
            out.append(p)
            continue
        if size + 4 + len(p) > limit:
            close()
            group, size = [], BUNDLE_HEADER
        group.append(p)
        size += 4 + len(p)
    close()
    return out

