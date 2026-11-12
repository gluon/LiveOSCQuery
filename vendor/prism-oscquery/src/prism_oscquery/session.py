# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Client session for one OSCQuery device, as a state machine without I/O.

The host feeds it events (HTTP replies, WebSocket open, close and frames,
user changes, the clock) and carries out the actions it returns. Nothing
here touches the network, a thread or TouchDesigner, so the whole client
behaviour runs in tests.

States: idle, fetching (HOST_INFO then the tree), opening (WebSocket),
connected, waiting (before a retry). The WebSocket is never assumed open
until on_ws_open; every step that waits has a timeout, and a failure
retries with a delay that doubles up to a ceiling.

Values and tree changes from the device are held until the host calls
flush_in() once per frame: only the last value of each address is applied,
and all PATH_ADDED and PATH_REMOVED of the frame make one rebuild. Values
are kept for known leaves only, those of the tree and those added in the
frame, so the values waiting never outnumber the leaves and the last value
of a known leaf is never dropped; values for unknown addresses are rejected
when decoded and counted. User changes are held until flush_out(), which
sends them as one bundle on the WebSocket, or as bundles under 1400 bytes
over UDP. The server sends each value back to every client, the sender
included: a frame whose bytes are those of a message this session sent
within the last ECHO_TIMEOUT seconds is its echo, dropped before decoding,
so that an older value never comes back over a newer one. Each message sent
cancels one echo at most; past the timeout the same bytes are a change from
the device again.

A server that does not send a value back to its sender (ossia-max, the
Unity package) leaves the two sides apart when a write of this session and
one made on the device cross: the device applied ours last, we applied its
own. A value that differs from our last write to the same address, queued
or sent, may have crossed it, however long after: time says nothing when
TouchDesigner has stopped, or when the device was late. SETTLE_DELAY seconds
after the last such value, the session reads the value the device holds
(?VALUE) and applies it, once per write. A reading that fails, that has no
answer within READ_TIMEOUT seconds, or that a newer value overtook is asked
again, MAX_READS times in all.

A parameter moved by hand (by_hand(), the convention of the platform for a
gesture) ignores the values that arrive for it during the gesture, until
GESTURE_HOLD seconds after its last change by hand. If one was held, the
device's value is read once the gesture is over, as after a crossing.

A server that declares CLIENT_NAME gets the session's client_name when the
WebSocket opens, before anything else, on each connection. One that does not
but declares PRISM_CONNECTIONS, as every server before oscquery 0.4.0 and
ossia-prism prism.12, gets it as PRISM_NAME. Never both.

A server that does not declare OSC_STREAMING gets the values over UDP, and
nothing else: START_OSC_STREAMING is not in the proposal, and such a server
has not said it knows it. With write_udp, values go over UDP to a server that
does declare it too. It can only tell who sent a datagram if the client says
which port its values leave from, so the session then declares the port of the
host's UDP socket (udp_port, udp_bound()) with START_OSC_STREAMING when the
WebSocket opens, before any LISTEN. The server may then send its values to that
port: the host reads the socket and hands every datagram to on_udp().
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .names import NameTable
from .osc import OscError, decode_packet, encode_bundle, split_bundles
from .params import ParSpec, specs_for
from .protocol import client_name, listen, parse_command, prism_name, start_osc_streaming
from .tree import Tree, parse_host_info, parse_tree, per_value
from .values import Refusal, RepeatFilter, encode_write, note_incoming, prepare_write

STEP_TIMEOUT = 5.0
RETRY_FIRST = 1.0
RETRY_MAX = 30.0
MAX_PENDING = 4096          # tree changes waiting for the next frame
MAX_ECHOES = 65536          # sent messages awaiting their echo; past it, forgotten
ECHO_TIMEOUT = 1.0          # seconds a sent message waits for its echo
SETTLE_DELAY = 0.1          # seconds after the last crossing value before the device's value is read
READ_TIMEOUT = 1.0          # seconds a reading of the device's value waits for its answer
MAX_READS = 4               # readings asked in a row for one write
NEWER = "a newer value came first"
GESTURE_HOLD = 0.5          # seconds after its last change by hand during which a parameter ignores values


@dataclass(frozen=True)
class Fetch:
    purpose: str            # host_info, tree or node
    host: str
    port: int
    path: str = "/"
    query: str | None = None
    attempt: int = 0        # hand it back to on_fetch: replies of an older attempt are ignored


@dataclass(frozen=True)
class OpenWs:
    host: str
    port: int


@dataclass(frozen=True)
class CloseWs:
    pass


@dataclass(frozen=True)
class SendText:
    text: str


@dataclass(frozen=True)
class SendBinary:
    data: bytes


@dataclass(frozen=True)
class SendUdp:
    host: str
    port: int
    data: bytes


@dataclass(frozen=True)
class Rebuild:
    """Parameters to create or update. `kept` keep their parameter and value,
    `changed` changed type or size, `added` are new, `removed` are gone."""
    specs: dict
    rows: list
    added: tuple
    changed: tuple
    kept: tuple
    removed: tuple
    skipped: tuple
    warnings: tuple
    collisions: tuple


@dataclass(frozen=True)
class SetValues:
    """Values from the device, to apply without sending them back."""
    updates: tuple          # (address, tuple of values)


@dataclass(frozen=True)
class Status:
    state: str
    message: str


@dataclass(frozen=True)
class Log:
    message: str


def _loopback(host: str) -> bool:
    return host.startswith("127.") or host in ("::1", "localhost")


def _shape(spec: ParSpec) -> tuple:
    return (spec.style, spec.size, spec.typetags)


@dataclass
class Session:
    timeout: float = STEP_TIMEOUT
    retry_first: float = RETRY_FIRST
    retry_max: float = RETRY_MAX
    state: str = "idle"
    host: str | None = None
    port: int | None = None
    info: object = None
    tree: Tree = field(default_factory=Tree)
    specs: dict = field(default_factory=dict)
    names: NameTable = field(default_factory=NameTable)
    repeats: RepeatFilter = field(default_factory=RepeatFilter)
    deadline: float | None = None
    retry_at: float | None = None
    retry_delay: float = 0.0
    ws_open: bool = False
    attempt: int = 0
    bundle: bool = True                 # send a frame's values as bundles
    client_name: str | None = None      # given to a server that declares CLIENT_NAME or PRISM_CONNECTIONS
    udp_port: int | None = None         # the host's UDP socket: the values leave from it and arrive on it
    write_udp: bool = False             # write over UDP to a server that also streams on the WebSocket
    max_pending: int = MAX_PENDING
    stats: dict = field(default_factory=lambda: dict.fromkeys(
        ("received", "echoes", "unknown", "replaced", "applied", "sent", "packets", "held"), 0))
    _in: dict = field(default_factory=dict)         # address -> args, last received
    _tree_ops: list = field(default_factory=list)   # ("node", path, Tree) or ("remove", path)
    _added: set = field(default_factory=set)        # leaves added by the tree changes waiting
    _attrs: dict = field(default_factory=dict)      # paths whose attributes changed, read at flush_in()
    _echoes: dict = field(default_factory=dict)     # message bytes sent -> deadlines of the echoes expected
    echo_timeout: float = ECHO_TIMEOUT
    settle_delay: float = SETTLE_DELAY
    read_timeout: float = READ_TIMEOUT
    max_reads: int = MAX_READS
    _tree_overflow: bool = False
    _out: dict = field(default_factory=dict)        # key -> packet, last change per address
    _sent: dict = field(default_factory=dict)       # address -> (time, packet) of our last write
    _touched: dict = field(default_factory=dict)    # address -> time a value was last sent or received
    _settle: dict = field(default_factory=dict)     # address -> time to read the device's value
    _reads: dict = field(default_factory=dict)      # address -> readings asked in a row for its last write
    _settling: dict = field(default_factory=dict)   # address -> time that reading was asked
    _gesture: dict = field(default_factory=dict)    # address -> time of its last change by hand
    _held: set = field(default_factory=set)         # addresses that held a value during their gesture
    gesture_hold: float = GESTURE_HOLD

    # -- control -------------------------------------------------------------

    def connect(self, host: str, port: int, now: float) -> list:
        """Start on a host found by discovery or typed by the user."""
        self.host, self.port = host, int(port)
        self.retry_delay = 0.0
        return self._start(now)

    def disconnect(self) -> list:
        actions = [CloseWs()] if self.ws_open or self.state == "opening" else []
        self.state, self.deadline, self.retry_at, self.ws_open = "idle", None, None, False
        return actions + [Status("idle", "disconnected")]

    def announced(self, host: str, port: int, now: float) -> list:
        """Discovery (re)announced the device this session targets: a pending
        retry is replaced by a new attempt at once, on the announced address.
        Nothing happens while connected or idle, nor during an attempt already
        under way to the same address: discovery often announces in bursts,
        and each announcement would otherwise restart the attempt. An attempt
        hanging on a port that was closed when it started therefore runs to
        its timeout. Without announcements (address typed by hand) only the
        retry delay applies."""
        if self.state in ("idle", "connected"):
            return []
        if self.state in ("fetching", "opening") and (host, int(port)) == (self.host, self.port):
            return []
        actions = [CloseWs()] if self.state == "opening" or self.ws_open else []
        self.ws_open = False
        self.host, self.port = host, int(port)
        return actions + [Log(f"device announced at {host}:{port}: retry now")] + self._start(now)

    def refresh(self, now: float) -> list:
        """Read the tree again, for servers that do not send PATH_ADDED."""
        if self.host is None:
            return [Log("refresh: no device")]
        return [Fetch("tree", self.host, self.port, attempt=self.attempt)]

    def tick(self, now: float) -> list:
        if self.state in ("fetching", "opening") and self.deadline is not None and now >= self.deadline:
            return self._fail(f"{self.state}: no answer within {self.timeout:g} s", now)
        if self.state == "waiting" and self.retry_at is not None and now >= self.retry_at:
            return self._start(now)
        for address in [a for a, t in self._gesture.items() if now - t >= self.gesture_hold]:
            del self._gesture[address]
            if address in self._held:
                # values were held during the gesture: read what the device holds
                self._held.discard(address)
                self._settle[address] = now
        actions = []
        for address in [a for a, t in self._settling.items() if now - t >= self.read_timeout]:
            actions += self._read_again(address, now, f"no answer within {self.read_timeout:g} s")
        due = [a for a, t in self._settle.items() if now >= t]
        for address in due:
            del self._settle[address]
            if self.state == "connected" and address in self.specs:
                self._sent.pop(address, None)       # this reading answers for that write
                self._reads[address] = self._reads.get(address, 0) + 1
                self._settling[address] = now
                actions.append(Fetch("value", self.host, self.port, address, "VALUE", self.attempt))
        return actions

    # -- HTTP ----------------------------------------------------------------

    def on_fetch(self, purpose: str, ok: bool, body, now: float, path: str = "/",
                 attempt: int | None = None) -> list:
        if attempt is not None and attempt != self.attempt:
            return [Log(f"ignored a reply to an earlier attempt ({purpose})")]
        if self.state == "idle":
            return []
        if not ok:
            if purpose == "value":
                return self._read_again(path, now, f"failed: {body}")
            if purpose == "node":
                return [Log(f"reading {path} failed: {body}")]
            return self._fail(f"reading {purpose} failed: {body}", now)
        try:
            doc = json.loads(body) if isinstance(body, (str, bytes)) else body
        except ValueError as e:
            return self._fail(f"{purpose}: invalid JSON ({e})", now)
        if purpose == "value":
            return self._settled(path, doc, now)
        if purpose == "host_info":
            if self.state != "fetching":
                return []
            self.info = parse_host_info(doc)
            self.deadline = now + self.timeout
            return [Fetch("tree", self.host, self.port, attempt=self.attempt)]
        if purpose == "tree":
            tree = parse_tree(doc)
            actions = self._apply_tree(tree)
            if self.state == "fetching":
                self.state, self.deadline = "opening", now + self.timeout
                port = self.info.ws_port if self.info and self.info.ws_port else self.port
                actions += [OpenWs(self.host, port), Status("opening", f"WebSocket {self.host}:{port}")]
            return actions
        if purpose == "node":
            return self._queue_tree(("node", path, parse_tree(doc)))
        return [Log(f"unknown fetch purpose {purpose!r}")]

    # -- WebSocket -----------------------------------------------------------

    def on_ws_open(self, now: float) -> list:
        if self.state != "opening":
            # a WebSocket DAT left active reconnects by itself: close it, the
            # session reopens it in its own attempt
            self.ws_open = False
            return [CloseWs(), Log("WebSocket opened outside a connection attempt; closed")]
        self.ws_open = True
        self.state, self.deadline, self.retry_delay = "connected", None, 0.0
        actions = []
        if self.client_name and self.info is not None:
            if self.info.supports("CLIENT_NAME"):
                actions.append(SendText(client_name(self.client_name)))
            elif self.info.supports("PRISM_CONNECTIONS"):
                actions.append(SendText(prism_name(self.client_name)))
        actions += self._declare_udp()
        actions += [SendText(listen(a)) for a in sorted(self.specs)]
        return actions + [Status("connected", self._summary())]

    def on_ws_close(self, now: float) -> list:
        """The connection is lost: the WebSocket is deactivated at once, so that
        it does not reconnect by itself before the session's next attempt."""
        was_open, self.ws_open = self.ws_open, False
        if self.state in ("connected", "opening"):
            return [CloseWs()] + self._fail("WebSocket closed" if was_open else "WebSocket did not open",
                                            now, close=False)
        return []

    def on_ws_text(self, text: str, now: float) -> list:
        cmd = parse_command(text)
        if cmd.kind == "PATH_ADDED":
            if cmd.node is not None:
                return self._queue_tree(("node", cmd.path, parse_tree(cmd.node)))
            return [Fetch("node", self.host, self.port, cmd.path, attempt=self.attempt)]
        if cmd.kind == "PATH_REMOVED":
            return self._queue_tree(("remove", cmd.path))
        if cmd.kind in ("PATH_RENAMED", "PATH_CHANGED"):
            return [Fetch("tree", self.host, self.port, attempt=self.attempt)]
        if cmd.kind == "ATTRIBUTES_CHANGED" and cmd.path:
            # read at the frame start, unless a removal of the frame takes the path away
            self._attrs[cmd.path] = None
            return []
        return [Log(f"ignored WebSocket text: {str(cmd.raw)[:120]}")]

    def on_ws_binary(self, data: bytes, now: float) -> list:
        """Decode a frame and keep its values until flush_in(): a newer value
        replaces the one waiting for the same address. Only known leaves are
        kept, so what waits never outnumbers them; unknown addresses are
        rejected and counted. The echo of a message this session sent is
        dropped before decoding."""
        data = bytes(data)
        deadlines = self._echoes.get(data)
        if deadlines is not None:
            while deadlines and deadlines[0] < now:
                deadlines.pop(0)            # sent too long ago: its echo is no longer expected
            if deadlines:
                deadlines.pop(0)            # one message sent, one echo dropped
                if not deadlines:
                    del self._echoes[data]
                self.stats["echoes"] += 1
                return []
            del self._echoes[data]
        try:
            messages = decode_packet(data)
        except OscError as e:
            return [Log(f"undecodable OSC frame: {e}")]
        for m in messages:
            self.stats["received"] += 1
            if m.address not in self.specs and m.address not in self._added:
                self.stats["unknown"] += 1
                continue
            if m.address in self._in:
                self.stats["replaced"] += 1
            self._in[m.address] = m.args
        return []

    def on_udp(self, data: bytes, now: float) -> list:
        """A datagram received on the port declared to the server: a frame like
        those of the WebSocket. Nothing is expected once the WebSocket is closed."""
        return self.on_ws_binary(data, now) if self.ws_open else []

    def udp_bound(self, port: int) -> list:
        """The host (re)opened its UDP socket on `port`."""
        self.udp_port = int(port)
        return self._declare_udp() if self.ws_open else []

    def osc_host(self) -> str:
        """Where values written over UDP go."""
        published = self.info.osc_ip if self.info is not None else None
        if not isinstance(published, str) or not published:
            return self.host
        return self.host if _loopback(published) and not _loopback(self.host) else published

    def _declare_udp(self) -> list:
        """START_OSC_STREAMING, for a client whose values go over UDP."""
        if self.udp_port is None or self.info is None or not self.write_udp or not self.info.supports("OSC_STREAMING"):
            return []
        if not self.info.osc_port or (self.info.osc_transport or "UDP").upper() != "UDP":
            return []
        return [SendText(start_osc_streaming(self.udp_port))]

    def flush_in(self, now: float) -> list:
        """Once per frame: the tree changes received since the last call as one
        rebuild, then the last value of each address."""
        actions = []
        self._added = set()
        attrs, self._attrs = list(self._attrs), {}
        removed = [op[1].rstrip("/") for op in self._tree_ops if op[0] == "remove"]
        attrs = [p for p in attrs if not any(p == r or p.startswith(r + "/") for r in removed)]
        if self._tree_overflow:
            self._tree_overflow, self._tree_ops = False, []
            actions += [Log(f"more than {self.max_pending} tree changes in one frame: reading the tree"),
                        Fetch("tree", self.host, self.port, attempt=self.attempt)]
        elif self._tree_ops:
            ops, self._tree_ops = self._tree_ops, []
            tree = Tree(dict(self.tree.leaves), list(self.tree.containers))
            for op in ops:
                prefix = op[1].rstrip("/") + "/"
                for a in [a for a in tree.leaves if a == op[1] or a.startswith(prefix)]:
                    del tree.leaves[a]
                if op[0] == "node":
                    tree.leaves.update(op[2].leaves)
                    tree.warnings.extend(op[2].warnings)
            actions += self._apply_tree(tree)
        actions += [Fetch("node", self.host, self.port, p, attempt=self.attempt) for p in attrs]
        if self._in:
            pending, self._in = self._in, {}
            updates = []
            for address, args in pending.items():
                spec = self.specs.get(address)
                if spec is None or spec.style == "Pulse" or len(args) != spec.size:
                    continue
                gesture = self._gesture.get(address)
                if gesture is not None and now - gesture < self.gesture_hold:
                    self._held.add(address)
                    self.stats["held"] += 1
                    continue
                self._crossing(spec, args, now)
                note_incoming(spec, args, self.repeats)
                updates.append((address, tuple(args)))
            self.stats["applied"] += len(updates)
            if updates:
                actions.append(SetValues(tuple(updates)))
        return actions

    # -- user ----------------------------------------------------------------

    def incoming(self):
        """The addresses flush_in() will apply a value to."""
        return self._in

    def by_hand(self, address: str, now: float) -> None:
        """The host saw `address` changed by hand at `now` (a gesture)."""
        self._gesture[address] = now

    def user_change(self, address: str, values) -> list:
        spec = self.specs.get(address)
        if spec is None:
            return [Log(f"no parameter for {address}")]
        packet = prepare_write(spec, list(values), self.repeats)
        if isinstance(packet, Refusal):
            return [Log(f"refused {address}: {packet.reason}")]
        if packet is None:
            return []
        # a later change of the same address in the frame replaces this one; pulses all go
        key = (address, len(self._out)) if spec.style == "Pulse" else address
        self._out.pop(key, None)
        self._out[key] = packet
        return []

    def flush_out(self, now: float) -> list:
        """Once per frame: the user changes held since the last call, as one
        bundle on the WebSocket, or as bundles under 1400 bytes over UDP. A
        single change goes as a plain message."""
        if not self._out:
            return []
        sent, self._out = self._out, {}
        packets = list(sent.values())
        if self.ws_open and self.info is not None and self.info.supports("OSC_STREAMING") and not self.write_udp:
            if self.bundle and len(packets) > 1:
                out = [SendBinary(encode_bundle(packets))]
            else:
                out = [SendBinary(p) for p in packets]
        elif self.info is not None and self.info.osc_port and (self.info.osc_transport or "UDP").upper() == "UDP":
            datagrams = split_bundles(packets) if self.bundle else packets
            out = [SendUdp(self.osc_host(), self.info.osc_port, d) for d in datagrams]
        else:
            return [Log(f"cannot send {len(packets)} values: no WebSocket streaming and no UDP OSC port")]
        self.stats["sent"] += len(packets)
        self.stats["packets"] += len(out)
        if len(self._echoes) + len(packets) > MAX_ECHOES:
            self._echoes = {p: d for p, d in self._echoes.items() if d[-1] >= now}
            if len(self._echoes) + len(packets) > MAX_ECHOES:
                self._echoes = {}   # still too many: stop expecting them
        deadline = now + self.echo_timeout
        for p in packets:
            self._echoes.setdefault(p, []).append(deadline)
        for key, p in sent.items():
            if not isinstance(key, tuple):          # pulses are keyed (address, n): never crossed
                self._sent[key] = (now, p)
                self._touched[key] = now
                self._reads.pop(key, None)
        return out

    # -- internals -----------------------------------------------------------

    def _crossing(self, spec, args, now) -> None:
        """A value received: if it differs from our last write, queued or
        sent, the device's value is read later."""
        address = spec.address
        self._touched[address] = now
        if spec.style == "Pulse":
            return
        sent = self._sent.get(address)
        write = self._out.get(address, sent[1] if sent else None)
        if write is None:
            if address in self._settle:         # a reading is due: after the last value
                self._settle[address] = now + self.settle_delay
        elif encode_write(spec, list(args)) != write:
            self._settle[address] = now + self.settle_delay

    def _read_again(self, path, now, why) -> list:
        """A reading that gave nothing: asked again, or given up on, which is
        said: the two sides may be apart."""
        self._settling.pop(path, None)
        if self._reads.get(path, 0) >= self.max_reads:
            del self._reads[path]
            return [Log(f"reading {path}: {why}; given up after {self.max_reads} readings: "
                        "a write that crossed one of the device may leave the two apart")]
        self._settle[path] = now + self.settle_delay
        return [] if why == NEWER else [Log(f"reading {path}: {why}; asked again")]

    def _settled(self, path, doc, now) -> list:
        asked = self._settling.pop(path, None)
        spec = self.specs.get(path)
        if asked is None or spec is None:
            return []           # not asked, or gone
        if self._touched.get(path, -1.0) > asked:
            return self._read_again(path, now, NEWER)
        self._reads.pop(path, None)
        if doc == {}:
            return []           # the proposal's answer for a value not yet defined
        value = doc.get("VALUE") if isinstance(doc, dict) else None
        args = per_value(spec.typetags, value)
        if value is None or args is None or len(args) != spec.size:
            return [Log(f"reading {path}: the device gives no VALUE of {spec.size} value(s) ({value!r}): "
                        "a write that crossed one of the device may leave the two apart")]
        note_incoming(spec, args, self.repeats)
        return [SetValues(((path, tuple(args)),))]

    def _queue_tree(self, op) -> list:
        if len(self._tree_ops) >= self.max_pending:
            self._tree_overflow = True
        else:
            self._tree_ops.append(op)
            if op[0] == "node":
                self._added.update(op[2].leaves)
        return []

    def _start(self, now: float) -> list:
        self.attempt += 1
        self._in, self._out, self._tree_ops, self._tree_overflow, self._added = {}, {}, [], False, set()
        self._attrs, self._echoes = {}, {}
        self._sent, self._touched, self._settle, self._settling, self._reads = {}, {}, {}, {}, {}
        self._gesture, self._held = {}, set()
        self.state, self.deadline, self.retry_at = "fetching", now + self.timeout, None
        return [Fetch("host_info", self.host, self.port, "/", "HOST_INFO", self.attempt),
                Status("fetching", f"reading {self.host}:{self.port}")]

    def _fail(self, reason: str, now: float, close: bool = True) -> list:
        actions = [CloseWs()] if close and (self.ws_open or self.state == "opening") else []
        self.ws_open = self.ws_open and not close
        self.retry_delay = min(self.retry_max, self.retry_delay * 2 if self.retry_delay else self.retry_first)
        self.state, self.deadline, self.retry_at = "waiting", None, now + self.retry_delay
        return actions + [Status("waiting", f"{reason}; retry in {self.retry_delay:g} s")]

    def _apply_tree(self, tree: Tree) -> list:
        old = self.specs
        specs, skipped, warnings = specs_for(tree)
        collisions = self.names.assign(specs.values())
        self.tree, self.specs = tree, specs
        added = tuple(sorted(a for a in specs if a not in old))
        removed = tuple(sorted(a for a in old if a not in specs))
        changed = tuple(sorted(a for a in specs if a in old and _shape(specs[a]) != _shape(old[a])))
        kept = tuple(sorted(a for a in specs if a in old and _shape(specs[a]) == _shape(old[a])))
        for a in removed + changed:
            self.repeats.forget(a)
        actions = [Rebuild(specs, self.names.rows(), added, changed, kept, removed,
                           tuple(skipped), tuple(tree.warnings) + tuple(warnings), tuple(collisions))]
        values = []
        for a in added + changed:
            leaf = tree.leaves[a]
            if leaf.value is not None and specs[a].style != "Pulse":
                note_incoming(specs[a], leaf.value, self.repeats)
                values.append((a, tuple(leaf.value)))
        if values:
            actions.append(SetValues(tuple(values)))
        if self.state == "connected":
            actions += [SendText(listen(a)) for a in added + changed]
        return actions

    def _summary(self) -> str:
        name = self.info.name if self.info else None
        return f"{name or self.host}: {len(self.specs)} parameters"
