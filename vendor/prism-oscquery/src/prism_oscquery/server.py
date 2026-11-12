# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""OSCQuery server for the custom parameters of one COMP, as a state machine
without I/O.

The host feeds it what it reads from the published COMP (the parameters
about once per second, their values every frame, pulses as they fire),
HTTP requests, WebSocket clients and their frames, and UDP datagrams. It
answers with actions: HTTP replies, frames for a client, values to write
into parameters, pulses to fire, log lines. Nothing here touches the
network, a thread or TouchDesigner.

Received values are decoded on arrival and kept until flush_in(), once per
frame: only the last value of each address is applied, bounded as its
CLIPMODE says. Writes to a read-only leaf are refused here, counted, and
logged once per address. Values to send are gathered until flush_out(),
once per frame: the tree changes of the frame first, as text frames to
every client, then one bundle per client holding the last value of each
address that client listens to. A client listens to an address when it
sent LISTEN for that very address, and stops with IGNORE: as the proposal
says, a LISTEN on a container does not deliver what is below it.
A value is encoded only for the clients that get it: a value whose only
listener is its sender costs nothing more. With `send_unlistened` on, a
client that never sent LISTEN gets every value, as a server that ignores
LISTEN would send it; some clients never send LISTEN.

A value is not sent back to the WebSocket client it came from when it was
applied as written. A write refused, or applied bounded, sends the leaf's
real value back to that client, whether it listens or not, so that it does
not keep showing a value the server does not hold. So does a write that
crossed a different value sent to that client less than CROSS_FRAMES
frames before: the client applied the server's value after it sent its
own, which the server applied last, and the two would stay apart. A value
received over UDP comes from the WebSocket client that announced, with
START_OSC_STREAMING, the port it sends from (LOCAL_SENDER_PORT), on the
same host, as libossia does for a leaf that is not CRITICAL: it is skipped
and answered as if it had come over its WebSocket. Any other datagram has
no client to skip or to answer.

Every PING_PERIOD seconds each WebSocket client gets a ping. A client from
which nothing arrived for PING_TIMEOUT seconds, no frame and no pong, is
dropped (time during which the host itself did not run, more than
PING_PERIOD between two ticks, is not held against the clients): its connection is closed, it is logged once and gets nothing more,
and what it might still send is ignored. A connection whose peer vanished
from the network stays open on the server's side otherwise, and the
server would keep encoding values for it.

With `trace` on, every WebSocket command and every message received gives
a Trace line: where it came from, its address and values, and what became
of it (applied, applied bounded, unchanged, refused and why, replaced by a
newer value of the same frame, pulse, unknown address, ignored); so does
every tree change sent to a client.

A packet whose every message carries a value for a numeric leaf open to
writing, with exactly that leaf's typetags, is read in one pass: a
memoryview, precompiled structs, and a cache from the raw address to its
leaf, emptied whenever the leaves change. Any other packet, or any doubt
(unknown address, other types, read-only leaf, nested bundle, a size that
does not add up), goes through the general path, which gives the same
result.

A parameter moved by hand in the host (by_hand(), the convention of the
platform for a gesture) ignores what clients write to it during the
gesture, until GESTURE_HOLD seconds after its last change by hand: the
write is not applied and its sender gets the value the host holds, as for
a refused write.

?PRISM_CONNECTIONS, on any path as HOST_INFO, a PRISM extension of
OSCQuery declared in EXTENSIONS, answers who follows the server, in the
format of libossia's server (ossia-prism 2.1.0+prism.10): the WebSocket
clients, with the name a client gave with PRISM_NAME, the UDP ports it
announced with START_OSC_STREAMING, what it listens to and the OSC packets
it sent; and the UDP sources that are none of them, at most MAX_SENDERS,
with their packets and the milliseconds since the last one.

?PEERS, at the root only and declared in EXTENSIONS, answers the same
question under the name PRISM proposes for OSCQuery (D-0059). It differs in
two ways: the SENDERS come most recent first, and a field the server cannot
fill is omitted. ?PRISM_CONNECTIONS stays for the transition, unchanged.
A client gives its name with CLIENT_NAME, or PRISM_NAME during the
transition: both set the same name, kept for that WebSocket connection, and
a later one replaces it.

When the host fires a pulse that a client asked for, the pulse it reports
back from the parameter within ABSORB_FRAMES frames is that same pulse,
not a new one.

A leaf that appears gets PATH_ADDED with its address, as libossia sends
it, then ATTRIBUTES_CHANGED with the whole node, from which a libossia
client creates the parameter. A leaf whose type changes is removed and
added again. A page container is added before its first leaf and removed
after its last one.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from urllib.parse import unquote

from .osc import IMPULSE, OscError, decode_packet, encode_bundle
from .publish import Leaf, decode, encode, publish_all
from .values import Refusal, clamp

FAST_DECODE = True          # the one-pass path below; the general path stays the reference
_SIZE = struct.Struct(">i")
_BUNDLE = b"#bundle\0"

ABSORB_FRAMES = 3
CROSS_FRAMES = 10           # frames during which a value sent to a client may cross one it sends
GESTURE_HOLD = 0.5          # seconds after its last change by hand during which a leaf ignores writes
MAX_SENDERS = 256           # UDP sources listed by ?PRISM_CONNECTIONS; past it, the oldest go
PING_PERIOD = 5.0           # seconds between two pings to every WebSocket client
PING_TIMEOUT = 15.0         # seconds without anything from a client before it is dropped
MAX_PULSES = 4096           # pulses waiting for the next frame; past it, counted and dropped
ATTRIBUTES = ("FULL_PATH", "TYPE", "ACCESS", "VALUE", "RANGE", "CLIPMODE", "UNIT", "EXTENDED_TYPE", "DESCRIPTION", "CRITICAL", "CONTENTS")
EXTENSIONS = ("ACCESS", "VALUE", "RANGE", "DESCRIPTION", "CLIPMODE", "UNIT", "CRITICAL", "LISTEN",
              "PATH_ADDED", "PATH_REMOVED", "ATTRIBUTES_CHANGED", "OSC_STREAMING", "PRISM_CONNECTIONS",
              "EXTENDED_TYPE", "PEERS", "CLIENT_NAME")


@dataclass(frozen=True)
class Reply:
    code: int
    reason: str
    body: str = ""
    content_type: str = "application/json"


@dataclass(frozen=True)
class SendText:
    client: object
    text: str


@dataclass(frozen=True)
class SendBinary:
    client: object
    data: bytes


@dataclass(frozen=True)
class SetValues:
    """Values received from clients, to write into the parameters."""
    updates: tuple          # (address, tuple of values)


@dataclass(frozen=True)
class Pulse:
    address: str


@dataclass(frozen=True)
class Ping:
    client: object


@dataclass(frozen=True)
class CloseWs:
    client: object


@dataclass(frozen=True)
class Trace:
    message: str


@dataclass(frozen=True)
class Log:
    message: str


def _command(kind: str, data) -> str:
    return json.dumps({"COMMAND": kind, "DATA": data})


def _host(host) -> str:
    """A host as a WebSocket peer or a datagram gives it: IPv4 mapped into
    IPv6 and brackets taken off."""
    host = str(host).strip("[]")
    return host[7:] if host.startswith("::ffff:") else host


def _ancestors(address: str) -> list[str]:
    """The address and its containers up to the root."""
    out = [address]
    while address != "/":
        address = address.rsplit("/", 1)[0] or "/"
        out.append(address)
    return out


def _containers(addresses) -> set[str]:
    """Every container of these leaves, the root excepted."""
    return {c for address in addresses for c in _ancestors(address)[1:] if c != "/"}


@dataclass
class Server:
    name: str = "TouchDesigner"
    osc_port: int | None = None
    leaves: dict = field(default_factory=dict)          # address -> Leaf
    values: dict = field(default_factory=dict)          # address -> values, last known on both sides
    unpublished: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    clients: dict = field(default_factory=dict)         # client -> paths it listens to
    stats: dict = field(default_factory=lambda: dict.fromkeys(
        ("received", "received_ws", "received_udp", "applied", "refused", "unknown", "undecodable", "sent",
         "packets", "dropped", "held"), 0))
    _in: dict = field(default_factory=dict)             # address -> (values, origin), last received
    _pulses_in: list = field(default_factory=list)      # (address, origin)
    _out: dict = field(default_factory=dict)            # address -> (values, origin), to send
    _pulses_out: list = field(default_factory=list)     # (address, origin)
    _texts: list = field(default_factory=list)          # tree changes of the frame
    _absorb: dict = field(default_factory=dict)         # address -> [frames left, pulses expected]
    _logged: set = field(default_factory=set)           # (kind, key) already logged
    _fast: dict = field(default_factory=dict)           # raw address -> one-pass entry, or False
    _replies: dict = field(default_factory=dict)        # client -> addresses whose real value it must get
    _sent: dict = field(default_factory=dict)           # (client, address) -> (frame, values) last sent to it
    _frame: int = 0                                     # flush_out() calls
    _heard: dict = field(default_factory=dict)          # client -> last time anything arrived from it
    _dropped: set = field(default_factory=set)          # clients dropped for silence
    _next_ping: float | None = None
    _last_tick: float | None = None
    trace: bool = False
    send_unlistened: bool = False   # send everything to a client that never sent LISTEN
    _listened: set = field(default_factory=set)         # clients that sent LISTEN at least once
    _hosts: dict = field(default_factory=dict)          # client -> host it connects from
    _senders: dict = field(default_factory=dict)        # client -> UDP port it announced it sends from
    _ports: dict = field(default_factory=dict)          # client -> TCP port it connects from
    _names: dict = field(default_factory=dict)          # client -> name it gave with CLIENT_NAME or PRISM_NAME
    _osc_ports: dict = field(default_factory=dict)      # client -> UDP port it announced it receives on
    _packets: dict = field(default_factory=dict)        # client -> OSC packets received from it
    _udp_sources: dict = field(default_factory=dict)    # (host, port) -> [packets, last time], none a client
    _gesture: dict = field(default_factory=dict)        # address -> time of its last change by hand
    gesture_hold: float = GESTURE_HOLD

    # -- the published COMP --------------------------------------------------

    def update(self, pars, values: dict) -> list:
        """A new reading of the published COMP: its parameters as ParDesc,
        and their current values by address. Tree changes are queued for
        the next flush_out()."""
        leaves, self.unpublished, self.warnings = publish_all(pars)
        self._fast = {}
        old = self.leaves
        removed = [a for a in old if a not in leaves or leaves[a].shape() != old[a].shape()]
        added = [a for a in leaves if a not in old or a in removed]
        changed = [a for a in leaves if a in old and a not in removed
                   and leaves[a].attributes() != old[a].attributes()]
        self.leaves = leaves
        for a in removed:
            self.values.pop(a, None)
            self._in.pop(a, None)
            self._out.pop(a, None)
            self._absorb.pop(a, None)
        for a in leaves:
            if a not in self.values and a in values:
                self.values[a] = tuple(values[a])
        old_pages, new_pages = _containers(old), _containers(leaves)
        texts = [_command("PATH_REMOVED", a) for a in sorted(removed)]
        texts += [_command("PATH_REMOVED", p) for p in sorted(old_pages - new_pages, key=lambda p: (-p.count("/"), p))]
        texts += [_command("PATH_ADDED", p) for p in sorted(new_pages - old_pages)]
        for a in sorted(added):
            texts += [_command("PATH_ADDED", a), self._attributes_changed(a)]
        texts += [self._attributes_changed(a) for a in sorted(changed)]
        self._texts += texts
        actions = []
        if added or removed or changed:
            actions.append(Log(f"tree: {len(leaves)} leaves, {len(added)} added, {len(removed)} removed, "
                               f"{len(changed)} changed"))
        return actions

    def frame_values(self, values: dict) -> None:
        """The values the host read at the end of the frame, by address. A
        value that differs from the last one known is sent to every client
        that listens; a Momentary sends an impulse when it switches on."""
        for address, v in values.items():
            leaf = self.leaves.get(address)
            if leaf is None or leaf.kind == "Pulse":
                continue
            v = tuple(v)
            old = self.values.get(address)
            if v == old:
                continue
            self.values[address] = v
            if leaf.kind == "Momentary":
                if v[0] and not (old and old[0]) and not self._absorbed(address):
                    self._pulses_out.append((address, None))
                continue
            self._out[address] = (v, None)

    def by_hand(self, address: str, now: float) -> None:
        """The host saw `address` changed by hand at `now` (a gesture)."""
        self._gesture[address] = now

    def td_pulse(self, address: str) -> None:
        """A Pulse parameter of the published COMP fired. A Momentary is
        followed by its value instead."""
        leaf = self.leaves.get(address)
        if leaf is not None and leaf.kind == "Pulse" and not self._absorbed(address):
            self._pulses_out.append((address, None))

    def _absorbed(self, address: str) -> bool:
        entry = self._absorb.get(address)
        if entry is None:
            return False
        entry[1] -= 1
        if entry[1] <= 0:
            del self._absorb[address]
        return True

    # -- HTTP ----------------------------------------------------------------

    def host_info(self) -> dict:
        info = {"NAME": self.name, "OSC_TRANSPORT": "UDP",
                "EXTENSIONS": {e: True for e in EXTENSIONS}}
        if self.osc_port:
            info["OSC_PORT"] = int(self.osc_port)
        return info

    def node(self, path: str) -> dict | None:
        """The node at `path` with its CONTENTS, or None."""
        path = "/" + path.strip("/") if path.strip("/") else "/"
        if path in self.leaves:
            return self.leaves[path].attributes(self.values.get(path))
        prefix = "/" if path == "/" else path + "/"
        below = sorted(a for a in self.leaves if a.startswith(prefix))
        if not below and path != "/":
            return None
        node = {"FULL_PATH": path, "ACCESS": 0, "CONTENTS": {}}
        for a in below:
            parts = a[len(prefix):].split("/")
            target, full = node, path.rstrip("/")
            for part in parts[:-1]:
                full += "/" + part
                target = target["CONTENTS"].setdefault(part, {"FULL_PATH": full, "ACCESS": 0, "CONTENTS": {}})
            target["CONTENTS"][parts[-1]] = self.leaves[a].attributes(self.values.get(a))
        return node

    def http(self, uri: str, query: dict, now: float | None = None) -> Reply:
        """A GET request: `uri` is the path, `query` the query string as a
        dict (`?VALUE` gives {"VALUE": ""}); `now` dates ?PRISM_CONNECTIONS and ?PEERS.
        An attribute this server does not know is 204; one it knows but the
        node does not have (the TYPE of a container, a value not yet defined)
        is an empty object."""
        if "HOST_INFO" in query:
            return Reply(200, "OK", json.dumps(self.host_info()))
        if "PRISM_CONNECTIONS" in query:
            return Reply(200, "OK", json.dumps(self.connections(now), separators=(",", ":")))
        path = unquote((uri or "/").partition("#")[0])
        if "PEERS" in query and not path.strip("/"):
            return Reply(200, "OK", json.dumps(self.peers(now), separators=(",", ":")))
        node = self.node(path)
        if node is None:
            return Reply(404, "Not Found")
        attributes = [k for k in query if k.upper() in ATTRIBUTES]
        if not query:
            return Reply(200, "OK", json.dumps(node))
        if not attributes:
            return Reply(204, "No Content", content_type="")
        key = attributes[0].upper()
        return Reply(200, "OK", json.dumps({key: node[key]} if key in node else {}))

    # -- WebSocket and UDP ---------------------------------------------------

    def ws_open(self, client, now: float | None = None, host: str | None = None, port: int | None = None) -> list:
        """A WebSocket client connected, from `host` and `port` when the host
        knows them: the datagrams from that host and the port it announces
        are its own."""
        self.clients[client] = set()
        self._dropped.discard(client)
        self._hosts[client] = _host(host) if host else None
        self._ports[client] = port
        self._packets[client] = 0
        for d in (self._senders, self._names, self._osc_ports):
            d.pop(client, None)
        self._hear(client, now)
        return [Log(f"client {client} connected")]

    def ws_close(self, client) -> list:
        self._heard.pop(client, None)
        self._listened.discard(client)
        self._forget(client)
        self._sent = {k: v for k, v in self._sent.items() if k[0] != client}
        if self.clients.pop(client, None) is None:
            return []
        return [Log(f"client {client} disconnected")]

    def ws_pong(self, client, now: float | None = None) -> list:
        self._hear(client, now)
        return []

    def _forget(self, client) -> None:
        for d in (self._hosts, self._senders, self._ports, self._names, self._osc_ports, self._packets):
            d.pop(client, None)

    def _hear(self, client, now) -> None:
        if now is not None and client in self.clients:
            self._heard[client] = now

    def tick(self, now: float) -> list:
        """Drop the clients silent for PING_TIMEOUT seconds, and ping the
        others every PING_PERIOD seconds."""
        actions = []
        if self._last_tick is not None and now - self._last_tick > PING_PERIOD:
            # the host did not run: that silence is its own, not the clients'
            for client in self._heard:
                self._heard[client] = now
            actions.append(Log(f"server paused for {now - self._last_tick:.0f} s: client silence counted from now"))
        self._last_tick = now
        for client in list(self.clients):
            heard = self._heard.setdefault(client, now)
            if now - heard > PING_TIMEOUT:
                del self.clients[client], self._heard[client]
                self._forget(client)
                self._sent = {k: v for k, v in self._sent.items() if k[0] != client}
                self._dropped.add(client)
                actions += [CloseWs(client),
                            Log(f"client {client} answered nothing for {now - heard:.0f} s: dropped")]
        if self._next_ping is None or now >= self._next_ping:
            self._next_ping = now + PING_PERIOD
            actions += [Ping(client) for client in self.clients]
        return actions

    def ws_text(self, client, text: str, now: float | None = None) -> list:
        if client in self._dropped:
            return []
        self._hear(client, now)
        try:
            doc = json.loads(text)
        except ValueError:
            doc = None
        if not isinstance(doc, dict) or not isinstance(doc.get("COMMAND"), str):
            return self._once("text", "malformed", f"ignored WebSocket text: {str(text)[:120]}")
        kind, data = doc["COMMAND"], doc.get("DATA")
        traced = [Trace(f"ws {client} {kind} {data}")] if self.trace else []
        if kind in ("LISTEN", "IGNORE") and isinstance(data, str) and client in self.clients:
            path = "/" + data.strip("/") if data.strip("/") else "/"
            if kind == "LISTEN":
                self.clients[client].add(path)
                self._listened.add(client)
            else:
                self.clients[client].discard(path)
            return traced
        if kind == "START_OSC_STREAMING" and isinstance(data, dict) and client in self.clients:
            for key, ports in (("LOCAL_SENDER_PORT", self._senders), ("LOCAL_SERVER_PORT", self._osc_ports)):
                port = data.get(key)
                if isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536:
                    ports[client] = port
            return traced
        if kind in ("CLIENT_NAME", "PRISM_NAME") and client in self.clients:
            if isinstance(data, str):
                self._names[client] = data
            return traced
        return traced + self._once("text", kind, f"ignored WebSocket command {kind}")

    def ws_binary(self, client, data: bytes, now: float | None = None) -> list:
        if client in self._dropped:
            return [Trace(f"rx ws {client} {len(data)} bytes -> ignored: client dropped")] if self.trace else []
        self._hear(client, now)
        return self._receive(bytes(data), client, False)

    def udp(self, data: bytes, peer=None, now: float | None = None) -> list:
        """A datagram from `peer`, (host, port), at `now`: from the client
        that announced that port on that host, or from a source of its own."""
        client = self._sender_of(peer)
        if client is None and isinstance(peer, tuple) and len(peer) >= 2:
            key = (_host(peer[0]), peer[1])
            entry = self._udp_sources.pop(key, [0, now])
            entry[0], entry[1] = entry[0] + 1, now
            self._udp_sources[key] = entry          # the last to send, last
            if len(self._udp_sources) > MAX_SENDERS:
                del self._udp_sources[next(iter(self._udp_sources))]
        return self._receive(bytes(data), client or ("udp", peer), True)

    def _sender_of(self, peer):
        if not isinstance(peer, tuple) or len(peer) < 2:
            return None
        host, port = _host(peer[0]), peer[1]
        for client, sender in self._senders.items():
            if sender == port and self._hosts.get(client) == host and client in self.clients:
                return client
        return None

    def _fast_entry(self, raw) -> tuple | bool:
        """What the one-pass path needs for an address, or False."""
        try:
            address = bytes(raw).decode("utf-8")
        except UnicodeDecodeError:
            return False
        leaf = self.leaves.get(address)
        if leaf is None or leaf.readonly or leaf.kind not in ("Float", "Int", "RGB", "RGBA"):
            return False
        tags = ("," + leaf.spec.typetags).encode()
        tags += b"\0" * (4 - len(tags) % 4)
        clamped = any(m != "none" for m in leaf.spec.clipmodes)
        return address, tags, struct.Struct(">" + leaf.spec.typetags), clamped, leaf.spec

    def _fast_values(self, data: bytes) -> list | None:
        """(address, values, args) of every message of the packet, or None
        when the packet needs the general path."""
        mv = memoryview(data)
        n = len(data)
        if data.startswith(_BUNDLE):
            if n < 16:
                return None
            out, pos = [], 16
            while pos < n:
                if pos + 4 > n:
                    return None
                size = _SIZE.unpack_from(mv, pos)[0]
                pos += 4
                if size <= 0 or pos + size > n:
                    return None
                item = self._fast_message(data, mv, pos, pos + size)
                if item is None:
                    return None
                out.append(item)
                pos += size
            return out
        item = self._fast_message(data, mv, 0, n)
        return None if item is None else [item]

    def _fast_message(self, data, mv, start: int, end: int):
        nul = data.find(b"\0", start, end)
        if nul <= start:
            return None
        raw = mv[start:nul]
        entry = self._fast.get(raw)
        if entry is None:
            entry = self._fast[bytes(raw)] = self._fast_entry(raw)
        if not entry:
            return None
        address, tags, args_struct, clamped, spec = entry
        tpos = start + ((nul - start + 4) & ~3)
        apos = tpos + len(tags)
        if apos + args_struct.size != end or mv[tpos:apos] != tags:
            return None
        args = args_struct.unpack_from(mv, apos)
        return address, (clamp(spec, args)[0] if clamped else args), args

    def _receive(self, data: bytes, origin, udp: bool) -> list:
        if origin in self._packets:
            self._packets[origin] += 1
        items = self._fast_values(data) if FAST_DECODE else None
        if items is not None:
            self.stats["received"] += len(items)
            self.stats["received_udp" if udp else "received_ws"] += len(items)
            actions = []
            for address, values, args in items:
                if address in self._in:
                    _, before, _, previous = self._in[address]
                    actions += self._trace(before, address, previous, "replaced by a newer value of the frame")
                self._in[address] = (values, origin, values == args, args)
            return actions
        try:
            messages = decode_packet(data)
        except OscError as e:
            self.stats["undecodable"] += 1
            return self._once("undecodable", None, f"undecodable OSC packet: {e}")
        actions = []
        for m in messages:
            self.stats["received"] += 1
            self.stats["received_udp" if udp else "received_ws"] += 1
            leaf = self.leaves.get(m.address)
            if leaf is None:
                self.stats["unknown"] += 1
                actions += self._once("unknown", m.address, f"value for unknown address {m.address}")
                actions += self._trace(origin, m.address, m.args, "unknown address")
                continue
            values = decode(leaf, m)
            if isinstance(values, Refusal):
                self.stats["refused"] += 1
                actions += self._once("refused", m.address, f"refused {m.address}: {values.reason}")
                actions += self._trace(origin, m.address, m.args, f"refused: {values.reason}")
                if m.address in self.values:
                    self._reply(origin, m.address)
                continue
            if values == (IMPULSE,):
                if len(self._pulses_in) >= MAX_PULSES:
                    self.stats["dropped"] += 1
                    actions += self._trace(origin, m.address, m.args, "dropped: too many pulses in the frame")
                    continue
                self._pulses_in.append((m.address, origin))
            else:
                if m.address in self._in:
                    _, before, _, args = self._in[m.address]
                    actions += self._trace(before, m.address, args, "replaced by a newer value of the frame")
                # as written, or bounded: then the sender gets the real value back
                self._in[m.address] = (values, origin, values == tuple(m.args), m.args)
        return actions

    def _trace(self, origin, address, args, result) -> list:
        if not self.trace:
            return []
        source = f"udp {origin[1][0]}:{origin[1][1]}" if isinstance(origin, tuple) and origin[0] == "udp" \
            and isinstance(origin[1], tuple) else f"ws {origin}"
        shown = " ".join(f"{a:g}" if isinstance(a, float) else repr(a) if isinstance(a, str) else str(a) for a in args)
        return [Trace(f"rx {source} {address} {shown} -> {result}")]

    def _reply(self, client, address) -> None:
        if client in self.clients:
            self._replies.setdefault(client, set()).add(address)

    def _once(self, kind, key, message) -> list:
        if (kind, key) in self._logged:
            return []
        self._logged.add((kind, key))
        return [Log(message)]

    # -- frames --------------------------------------------------------------

    def flush_in(self, now: float | None = None) -> list:
        """Once per frame: the last value received for each address, to write
        into the parameters, then the pulses received. At `now`, a leaf
        moved by hand less than GESTURE_HOLD seconds before keeps its value."""
        actions = []
        updates = []
        pending, self._in = self._in, {}
        if now is not None:
            self._gesture = {a: t for a, t in self._gesture.items() if now - t < self.gesture_hold}
        for address, (values, origin, as_written, args) in pending.items():
            if address not in self.leaves:
                actions += self._trace(origin, address, args, "ignored: the leaf is gone")
                continue
            if now is not None and address in self._gesture:
                self.stats["held"] += 1
                self._reply(origin, address)
                actions += self._trace(origin, address, args, "held: moved by hand in TouchDesigner")
                continue
            if not as_written or self._crossed(origin, address, values):
                self._reply(origin, address)
            if values != self.values.get(address):
                self.values[address] = values
                updates.append((address, values))
                result = "applied" if as_written else f"applied bounded to {' '.join(str(v) for v in values)}"
            else:
                result = "unchanged"
            actions += self._trace(origin, address, args, result)
            self._out[address] = (values, origin)
        if updates:
            self.stats["applied"] += len(updates)
            actions.append(SetValues(tuple(updates)))
        pulses, self._pulses_in = self._pulses_in, []
        for address, origin in pulses:
            if address not in self.leaves:
                continue
            actions += self._trace(origin, address, (), "pulse fired")
            entry = self._absorb.setdefault(address, [ABSORB_FRAMES, 0])
            entry[0], entry[1] = ABSORB_FRAMES, entry[1] + 1
            self._pulses_out.append((address, origin))
            actions.append(Pulse(address))
        return actions

    def _crossed(self, client, address, values) -> bool:
        """A write from `client` that may have crossed a different value the
        server sent it for the same address."""
        entry = self._sent.get((client, address))
        return entry is not None and self._frame - entry[0] < CROSS_FRAMES and entry[1] != values

    def flush_out(self) -> list:
        """Once per frame: the tree changes, then one bundle per client."""
        self._frame += 1
        actions = []
        texts, self._texts = self._texts, []
        for client in self.clients:
            actions += [SendText(client, t) for t in texts]
            if self.trace:
                actions += [Trace(f"tx ws {client} {t}") for t in texts]
        out, self._out = self._out, {}
        pulses, self._pulses_out = self._pulses_out, []
        for address in list(self._absorb):
            self._absorb[address][0] -= 1
            if self._absorb[address][0] <= 0:
                del self._absorb[address]
        replies, self._replies = self._replies, {}
        if not out and not pulses and not replies:
            return actions
        items = [(a, v, o) for a, (v, o) in out.items() if a in self.leaves]
        items += [(a, None, o) for a, o in pulses if a in self.leaves]
        encoded = {}        # item index -> packet, encoded the first time a client needs it
        for client, paths in self.clients.items():
            everything = self.send_unlistened and client not in self._listened
            sent = []
            for i, (a, v, o) in enumerate(items):
                if o == client or not (everything or a in paths):
                    continue
                if i not in encoded:
                    encoded[i] = encode(self.leaves[a], v)
                sent.append((a, encoded[i]))
                if v is not None:
                    self._sent[(client, a)] = (self._frame, v)
            covered = {a for a, _ in sent}
            for a in sorted(replies.get(client, ())):
                if a in self.leaves and a in self.values and a not in covered:
                    # an answer is the client's own value: it opens no crossing window
                    sent.append((a, encode(self.leaves[a], self.values[a])))
            packets = [p for _, p in sent]
            if not packets:
                continue
            data = packets[0] if len(packets) == 1 else encode_bundle(packets)
            actions.append(SendBinary(client, data))
            self.stats["sent"] += len(packets)
            self.stats["packets"] += 1
        return actions

    def connections(self, now: float | None = None) -> dict:
        """The answer to ?PRISM_CONNECTIONS, as libossia writes it."""
        clients = []
        for client, paths in self.clients.items():
            c = {"IP": self._hosts.get(client) or "", "PORT": self._ports.get(client) or 0}
            if self._names.get(client):
                c["NAME"] = self._names[client]
            if self._osc_ports.get(client):
                c["OSC_PORT"] = self._osc_ports[client]
            if self._senders.get(client):
                c["SENDER_PORT"] = self._senders[client]
            c["LISTEN"] = sorted(paths)
            c["PACKETS"] = self._packets.get(client, 0)
            clients.append(c)
        senders = [{"IP": host, "PORT": port, "PACKETS": packets,
                    # truncated, as std::chrono::duration_cast does
                    "LAST_MS": int((now - last) * 1000) if now is not None and last is not None else 0}
                   for (host, port), (packets, last) in self._udp_sources.items()]
        return {"CLIENTS": clients, "SENDERS": senders}

    def peers(self, now: float | None = None) -> dict:
        """The answer to ?PEERS: who is connected and who follows what. A
        field that cannot be filled is omitted, the most recent UDP source
        comes first, and a source matched to a client since is not listed."""
        clients = []
        for client, paths in self.clients.items():
            c = {}
            for key, known in (("IP", self._hosts), ("PORT", self._ports), ("NAME", self._names),
                               ("OSC_PORT", self._osc_ports), ("SENDER_PORT", self._senders)):
                if known.get(client):
                    c[key] = known[client]
            c["LISTEN"] = sorted(paths)
            c["PACKETS"] = self._packets.get(client, 0)
            clients.append(c)
        senders = []
        for (host, port), (packets, last) in reversed(self._udp_sources.items()):
            if self._sender_of((host, port)) is not None:
                continue
            s = {"IP": host, "PORT": port, "PACKETS": packets}
            if now is not None and last is not None:
                s["LAST_MS"] = int((now - last) * 1000)
            senders.append(s)
        return {"CLIENTS": clients, "SENDERS": senders}

    def reset(self) -> None:
        """Forget clients and everything waiting; the published leaves stay."""
        self.clients = {}
        self._in, self._pulses_in, self._out, self._pulses_out = {}, [], {}, []
        self._texts, self._absorb = [], {}
        self._heard, self._dropped, self._next_ping, self._last_tick = {}, set(), None, None
        self._replies, self._listened, self._sent = {}, set(), {}
        self._hosts, self._senders, self._gesture = {}, {}, {}
        self._ports, self._names, self._osc_ports, self._packets, self._udp_sources = {}, {}, {}, {}, {}

    def _attributes_changed(self, address: str) -> str:
        return _command("ATTRIBUTES_CHANGED", self.leaves[address].attributes(self.values.get(address)))
