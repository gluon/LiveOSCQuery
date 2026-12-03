# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The wire side of the frame runner: OSC, HTTP and WebSocket on plain sockets.

Nothing here imports the package under test: what judges an implementation
must not be that implementation. Standard library only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import threading
import time

LOOPBACK = "127.0.0.1"
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


# ---------------------------------------------------------------- OSC

def unhex(text: str) -> bytes:
    return bytes.fromhex("".join(text.split()))


def _string(data: bytes, pos: int) -> tuple[bytes, int]:
    end = data.index(b"\0", pos)
    return data[pos:end], (end + 4) & ~3


def osc_messages(packet: bytes, _depth: int = 0) -> list[tuple[str, str, bytes, bool]]:
    """The messages of a packet: (address, type tags, argument bytes, in a bundle).

    A packet that cannot be read gives no message.
    """
    try:
        if packet.startswith(b"#bundle\0"):
            out, pos = [], 16
            while pos + 4 <= len(packet) and _depth < 16:
                size = struct.unpack(">i", packet[pos:pos + 4])[0]
                pos += 4
                if size <= 0 or pos + size > len(packet):
                    break
                for address, tags, args, _ in osc_messages(packet[pos:pos + size], _depth + 1):
                    out.append((address, tags, args, True))
                pos += size
            return out
        address, pos = _string(packet, 0)
        tags = b""
        if pos < len(packet) and packet[pos:pos + 1] == b",":
            tags, pos = _string(packet, pos)
            tags = tags[1:]
        return [(address.decode("utf-8", "replace"), tags.decode("ascii", "replace"), packet[pos:], False)]
    except (ValueError, struct.error, IndexError):
        return []


def osc_values(tags: str, args: bytes) -> list | None:
    """The arguments as Python values, or None when a tag is not one of ours."""
    out, pos = [], 0
    try:
        for tag in tags:
            if tag == "f":
                out.append(struct.unpack(">f", args[pos:pos + 4])[0]); pos += 4
            elif tag == "i":
                out.append(struct.unpack(">i", args[pos:pos + 4])[0]); pos += 4
            elif tag == "d":
                out.append(struct.unpack(">d", args[pos:pos + 8])[0]); pos += 8
            elif tag == "h":
                out.append(struct.unpack(">q", args[pos:pos + 8])[0]); pos += 8
            elif tag == "T":
                out.append(True)
            elif tag == "F":
                out.append(False)
            elif tag == "s":
                raw, pos = _string(args, pos)
                out.append(raw.decode("utf-8", "replace"))
            elif tag in "NI":
                continue
            else:
                return None
    except (ValueError, struct.error, IndexError):
        return None
    return out


def same_value(a, b) -> bool:
    """Two values of a parameter, a float taken with the precision of 32 bits."""
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same_value(x, y) for x, y in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if a != a or b != b:
            return False
        return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))
    return a == b


def contains(got, want) -> bool:
    """Whether a received JSON value contains an expected one (frames/README.md)."""
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and contains(got[k], v) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(got, list) and all(any(contains(g, w) for g in got) for w in want)
    if isinstance(want, bool) or isinstance(got, bool):
        return isinstance(want, bool) and isinstance(got, bool) and want == got
    if isinstance(want, (int, float)) and isinstance(got, (int, float)):
        return same_value(got, want)
    return got == want


def strict_json(text: str):
    """JSON by RFC 8259: NaN and Infinity are refused."""
    def refuse(name):
        raise ValueError(f"{name} is not JSON")
    return json.loads(text, parse_constant=refuse)


# ---------------------------------------------------------------- HTTP

class HttpReply:
    def __init__(self, status: int, headers: dict, body: bytes):
        self.status, self.headers, self.body = status, headers, body


def _dechunk(body: bytes) -> bytes:
    out, pos = b"", 0
    while True:
        end = body.find(b"\r\n", pos)
        if end < 0:
            return out
        size = int(body[pos:end].split(b";")[0] or b"0", 16)
        if size == 0:
            return out
        out += body[end + 2:end + 2 + size]
        pos = end + 2 + size + 2


def http_get(port: int, target: str, timeout: float = 3.0) -> HttpReply:
    """GET on a new connection. status -1: no connection, -2: no answer in time."""
    try:
        sock = socket.create_connection((LOOPBACK, port), timeout=timeout)
    except OSError:
        return HttpReply(-1, {}, b"")
    try:
        sock.sendall(f"GET {target} HTTP/1.1\r\nHost: {LOOPBACK}:{port}\r\nConnection: close\r\n\r\n".encode())
        raw, expected, chunked = b"", None, False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                part = sock.recv(65536)
            except socket.timeout:
                break
            except OSError:
                break
            if not part:
                break
            raw += part
            head_end = raw.find(b"\r\n\r\n")
            if head_end >= 0 and expected is None and not chunked:
                head = raw[:head_end].decode("latin-1").lower()
                status = int(raw[9:12]) if len(raw) >= 12 else 0
                if "transfer-encoding: chunked" in head:
                    chunked = True
                elif "content-length:" in head:
                    expected = head_end + 4 + int(head.split("content-length:")[1].split("\r\n")[0])
                elif status in (204, 304) or 100 <= status < 200:
                    expected = head_end + 4
            if expected is not None and len(raw) >= expected:
                break
            if chunked and raw.endswith(b"0\r\n\r\n"):
                break
    finally:
        sock.close()
    if len(raw) < 12:
        return HttpReply(-2, {}, b"")
    head_end = raw.find(b"\r\n\r\n")
    head = raw[:head_end if head_end >= 0 else len(raw)].decode("latin-1")
    headers = {}
    for line in head.split("\r\n")[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    body = raw[head_end + 4:] if head_end >= 0 else b""
    if headers.get("transfer-encoding", "").lower() == "chunked":
        body = _dechunk(body)
    return HttpReply(int(raw[9:12]), headers, body)


# ---------------------------------------------------------------- WebSocket

class WebSocket:
    """One end of a WebSocket on a connected socket, after the handshake.

    A reader thread calls on_text(str) and on_binary(bytes).
    """

    def __init__(self, sock: socket.socket, client: bool, on_text, on_binary, leftover: bytes = b"",
                 answers_pings: bool = True, on_ping=None, on_closed=None):
        self.sock, self.client = sock, client
        self.on_text, self.on_binary = on_text, on_binary
        # whether a ping is answered; on_ping() for each ping received; on_closed() once when the
        # other end closes, by a close frame or by closing the socket (not when close() is called)
        self.answers_pings, self.on_ping, self.on_closed = answers_pings, on_ping, on_closed
        self.closed = False
        self._buffer = leftover
        self._send = threading.Lock()
        self.sock.settimeout(0.05)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._stop = False
        self._thread.start()

    def send_text(self, text: str) -> None:
        self._frame(0x1, text.encode("utf-8"))

    def send_binary(self, data: bytes) -> None:
        self._frame(0x2, data)

    def close(self) -> None:
        if not self.closed:
            try:
                self._frame(0x8, b"")
            except OSError:
                pass
        self._stop = True
        self._thread.join(timeout=1.0)
        try:
            self.sock.close()
        except OSError:
            pass
        self.closed = True

    def _frame(self, opcode: int, payload: bytes) -> None:
        head = bytes([0x80 | opcode])
        mask_bit = 0x80 if self.client else 0
        n = len(payload)
        if n < 126:
            head += bytes([mask_bit | n])
        elif n < 65536:
            head += bytes([mask_bit | 126]) + struct.pack(">H", n)
        else:
            head += bytes([mask_bit | 127]) + struct.pack(">Q", n)
        if self.client:
            mask = os.urandom(4)
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            head += mask
        with self._send:
            self.sock.sendall(head + payload)

    def _run(self) -> None:
        self._read()
        if self.closed and not self._stop and self.on_closed is not None:
            self.on_closed()

    def _read(self) -> None:
        pending, pending_text = None, False
        while not self._stop and not self.closed:
            try:
                part = self.sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                self.closed = True
                return
            if not part:
                self.closed = True
                return
            self._buffer += part
            while True:
                buf = self._buffer
                if len(buf) < 2:
                    break
                length, head = buf[1] & 0x7F, 2
                if length == 126:
                    if len(buf) < 4:
                        break
                    length, head = struct.unpack(">H", buf[2:4])[0], 4
                elif length == 127:
                    if len(buf) < 10:
                        break
                    length, head = struct.unpack(">Q", buf[2:10])[0], 10
                masked = bool(buf[1] & 0x80)
                if masked:
                    head += 4
                if len(buf) < head + length:
                    break
                payload = buf[head:head + length]
                if masked:
                    mask = buf[head - 4:head]
                    payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
                self._buffer = buf[head + length:]
                opcode, fin = buf[0] & 0x0F, bool(buf[0] & 0x80)
                if opcode == 0x8:
                    self.closed = True
                    return
                if opcode == 0x9:
                    if self.on_ping is not None:
                        self.on_ping()
                    if self.answers_pings:
                        try:
                            self._frame(0xA, payload)
                        except OSError:
                            pass
                    continue
                if opcode in (0x1, 0x2):
                    pending, pending_text = payload, opcode == 0x1
                elif opcode == 0x0 and pending is not None:
                    pending += payload
                else:
                    continue
                if fin:
                    data, pending = pending, None
                    if pending_text:
                        self.on_text(data.decode("utf-8", "replace"))
                    else:
                        self.on_binary(data)


def ws_connect(port: int, on_text, on_binary, path: str = "/", timeout: float = 3.0) -> WebSocket | None:
    try:
        sock = socket.create_connection((LOOPBACK, port), timeout=timeout)
    except OSError:
        return None
    key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {LOOPBACK}:{port}\r\nUpgrade: websocket\r\n"
                  f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    raw = b""
    try:
        while b"\r\n\r\n" not in raw:
            part = sock.recv(4096)
            if not part:
                sock.close()
                return None
            raw += part
    except OSError:
        sock.close()
        return None
    if not raw.startswith(b"HTTP/1.1 101"):
        sock.close()
        return None
    return WebSocket(sock, True, on_text, on_binary, raw[raw.index(b"\r\n\r\n") + 4:])


def ws_accept_key(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()


def free_udp() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((LOOPBACK, 0))
    sock.settimeout(0.05)
    return sock
