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
logged once per address; so is a number that is not finite (NaN, an
infinity), for any leaf, and a number 32 bits do not hold for an int leaf:
their writer gets the value the server holds. A value of the host itself
that is not finite, or that 32 bits do not hold for an int leaf
(frame_values(), update(), change(), applied()), is ignored and counted
(host_ignored): the leaf keeps the value it had.
Values to send are gathered until flush_out(),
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
own, which the server applied last, and the two would stay apart; a write
handed to the host (defer_writes) that crossed is answered the same way when
the host says it applied it. A value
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
leaf, emptied whenever the leaves change; an address that is no leaf is not
kept in it. Any other packet, or any doubt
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
after its last one. A container or a leaf renamed gets PATH_RENAMED with
OLD and NEW; the clients that listened to the old addresses listen to the
new ones. Every batch of changes of the structure ends with one
PATH_CHANGED at the highest path common to all it removed, renamed or
added, containers included (proposal, l. 158 to 165), for the clients
that reload a path rather than apply the commands before it.

A client that listens to a function (`Leaf.listen_calls`, LISTEN_CALLS in the
tree and in EXTENSIONS) gets the calls of the others and those of the host
(host_call()), every one, in the order they were accepted, their author
excepted (R20 of the PRISM specification). A call is accepted as it is
received; with judge_calls on, once the host says so: each Called has a
number, answer_call() takes the answer, from any thread, and accept_call() or
refuse_call() applies it. MAX_CALLS wait at most, CALL_TIMEOUT seconds each;
past either the call is refused. Those refused are counted (calls_refused).
A call goes to who listens when it is accepted, and nothing of it is kept.
The calls that find no room in the queue of a client are left out and counted
(calls_lost, and CALLS_LOST in ?PEERS).

What is sent in a frame leaves in the order it was received or changed,
impulses and calls among the values; of two values of a leaf the last one
leaves, in its own place.

A reading of a container (tree_json()) is written a slice of SLICE leaves at a
time, from an index of the containers made when the leaves change and the JSON
of each leaf, kept until its value or its attributes change: no call holds the
GIL for the whole tree, and a host that answers HTTP on its own loop can let
its tick run between two slices. The text is the one json.dumps() gives of
node(). etag() names the state of the tree, leaves and values: it changes
whenever either does, so that a client may keep a tree it read under the same
name.
"""

from __future__ import annotations

import itertools
import json
import math
import operator
import os
import secrets
import struct
from dataclasses import dataclass, field, replace
from urllib.parse import unquote

from .osc import IMPULSE, OscError, decode_packet, encode_bundle, encode_message
from .publish import Leaf, decode, encode, publish_all
from .tree import ACCESS_SET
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
MAX_CALLS = 4096            # calls waiting for the next frame, or for the host that judges them; past it, refused
CALL_TIMEOUT = 5.0          # seconds a host that judges the calls has to answer one
CALLS_QUEUE = 16 << 20      # bytes that may wait for a client before a call to it is left out
MAX_LOGGED = 1024           # lines said once that are remembered; past it, the oldest is forgotten
NUMERIC = ("Float", "Int", "RGB", "RGBA")
FLOAT32_END = 2.0 ** 128 - 2.0 ** 103       # the first number that rounds past the largest float32: struct refuses it
SLICE = 4000                # leaves per slice of a reading of the tree
ATTRIBUTES = ("FULL_PATH", "TYPE", "ACCESS", "VALUE", "RANGE", "CLIPMODE", "UNIT", "EXTENDED_TYPE", "DESCRIPTION", "CRITICAL", "CONTENTS")
NOT_SERVED = ("TAGS", "OVERLOADS", "HTML")     # node attributes of the proposal (l. 108, 113, 114) not served: 204
EXTENSIONS = ("ACCESS", "VALUE", "RANGE", "DESCRIPTION", "CLIPMODE", "UNIT", "CRITICAL", "LISTEN",
              "PATH_ADDED", "PATH_REMOVED", "PATH_RENAMED", "PATH_CHANGED", "ATTRIBUTES_CHANGED", "OSC_STREAMING", "PRISM_CONNECTIONS",
              "EXTENDED_TYPE", "PEERS", "CLIENT_NAME", "LISTEN_CALLS")
OURS = ("ATTRIBUTES_CHANGED", "OSC_STREAMING", "PRISM_CONNECTIONS", "PEERS", "CLIENT_NAME", "LISTEN_CALLS")    # not the proposal's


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
    code: int = 1000
    reason: str = ""


@dataclass(frozen=True)
class Written:
    """A value a client wrote, as flush_in() took it (bounded as CLIPMODE
    says), from `origin` (the client, or ("udp", peer)), received at
    `arrived`. `applied`: the core applied it; with defer_writes it did not,
    and waits for applied(). `as_written`: the values are those the client
    sent; False when CLIPMODE bounded them."""
    address: str
    values: tuple
    origin: object
    arrived: float | None
    applied: bool
    as_written: bool = True


@dataclass(frozen=True)
class Called:
    """A message to a function of the host (`Leaf.call`): one per message,
    in the order received, `args` as sent whatever the TYPE published, an
    impulse left out: it says that there is no value. `origin` and `arrived`
    as for Written. `number`: 0, or with judge_calls the one to give
    answer_call()."""
    address: str
    args: tuple
    origin: object
    arrived: float | None
    number: int = 0


class _Call:
    """A call on its way: its message (`args`, `tags`), who receives it (`to`,
    known once it is accepted) and its place among what leaves."""
    __slots__ = ("address", "args", "tags", "origin", "arrived", "place", "to")

    def __init__(self, address, args, tags, origin, arrived, place=0, to=()):
        self.address, self.args, self.tags, self.origin = address, args, tags, origin
        self.arrived, self.place, self.to = arrived, place, to

    def given(self) -> tuple:
        return tuple(a for a in self.args if a is not IMPULSE)


@dataclass(frozen=True)
class Listening:
    """The first client started listening to `address` (listening True,
    count 1), or the last one stopped (False, 0); `why`: LISTEN, IGNORE,
    disconnected, dropped (silence), removed (the leaf is gone), added (a
    leaf listened to before it existed), reset."""
    address: str
    listening: bool
    count: int
    why: str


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


def _kids_of(addresses) -> dict:
    """Container -> {name of a child: whether it is a container}."""
    kids = {"/": {}}
    for address in addresses:
        _kid_added(kids, address)
    return kids


def _kid_added(kids, address) -> list:
    """`address` among the children of its containers; the containers it made."""
    parts = address[1:].split("/")
    parent, made = "/", []
    for part in parts[:-1]:
        child = ("" if parent == "/" else parent) + "/" + part
        if child not in kids:
            kids[parent][part] = True
            kids[child] = {}
            made.append(child)
        parent = child
    kids[parent][parts[-1]] = False
    return made


def _sorted_kids(kids: dict) -> list:
    """Children as (name, is a container), in the order sorting the addresses
    of the leaves below gives them: a leaf sorts as its name, a container as
    its name and "/"."""
    return sorted(kids.items(), key=lambda k: k[0] + "/" if k[1] else k[0])


def _parent(path: str) -> str:
    return path.rsplit("/", 1)[0] or "/"


def _common_path(paths) -> str:
    """The highest path common to `paths`: "/" when they share nothing.

    The characters common to a set of strings are those common to its least
    and greatest; with "/" after each path they end at the last part common
    to all, whole ("/a" and "/a-b" share "/a", not the part "a"). No loop in
    Python over the paths: 342,992 addresses took 0.70 s split part by part."""
    ended = list(map(operator.add, paths, itertools.repeat("/")))
    if not ended:
        return "/"
    least, greatest = min(ended), max(ended)
    shared = len(os.path.commonprefix((least, greatest)))
    return least[:least.rfind("/", 0, shared)] or "/"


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
         "packets", "dropped", "held", "host_ignored", "calls_refused", "calls_lost"), 0))
    # what is received or changed takes the next place: what leaves is sorted by it
    _places: object = field(default_factory=itertools.count)
    _in: dict = field(default_factory=dict)             # address -> (values, origin, as written, args, place), last
    _pulses_in: list = field(default_factory=list)      # (address, origin, place)
    _calls_in: list = field(default_factory=list)       # _Call, in order
    _out: dict = field(default_factory=dict)            # address -> (values, origin, place), to send
    _pulses_out: list = field(default_factory=list)     # (address, origin, place)
    _calls_out: list = field(default_factory=list)      # _Call accepted, to send
    judge_calls: bool = False       # each call waits for the host: answer_call(), then accept_call() or refuse_call()
    _judging: dict = field(default_factory=dict)        # number -> when it was received, until it is answered
    _judged: dict = field(default_factory=dict)         # number -> _Call, until its answer is applied
    _numbers: object = field(default_factory=lambda: itertools.count(1))
    _lost: dict = field(default_factory=dict)           # client -> calls left out for it
    calls_queue: int = CALLS_QUEUE
    _texts: list = field(default_factory=list)          # tree changes of the frame
    _absorb: dict = field(default_factory=dict)         # address -> [frames left, pulses expected]
    _logged: dict = field(default_factory=dict)         # (kind, key) already logged, the last MAX_LOGGED, oldest first
    _fast: dict = field(default_factory=dict)           # raw address of a leaf -> one-pass entry, or False
    _replies: dict = field(default_factory=dict)        # client -> addresses whose real value it must get
    _sent: dict = field(default_factory=dict)           # client -> {address: (frame, values) last sent to it}
    _frame: int = 0                                     # flush_out() calls
    _heard: dict = field(default_factory=dict)          # client -> last time anything arrived from it
    _mute: set = field(default_factory=set)             # clients that answer nothing: values sent over UDP by the host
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
    _kids: dict = field(default_factory=lambda: {"/": {}})     # container -> {child name: is a container}
    descriptions: dict = field(default_factory=dict)    # container -> its DESCRIPTION
    _order: dict = field(default_factory=dict)          # container -> its children sorted, until they change
    # a leaf's JSON, and the values it was written from: two tables and no tuple, so that filling
    # them allocates nothing the garbage collector tracks (a full collection walks every object,
    # the whole tree, and holds the GIL meanwhile). The leaf is not kept: a host whose table makes
    # its Leaf on demand would get one object per leaf from a reading. What changes a leaf drops
    # its JSON: update(), change(), reindex()
    _json: dict = field(default_factory=dict)           # address -> its JSON
    _json_values: dict = field(default_factory=dict)    # address -> the values it was written from
    listeners: dict = field(default_factory=dict)       # address -> clients that listen to it
    defer_writes: bool = False      # hand the writes of clients to the host, which calls applied()
    _arrived: dict = field(default_factory=dict)        # address -> when its last value was received
    _crossings: dict = field(default_factory=dict)      # address -> the writer whose write, handed over, crossed
    _unheld: set = field(default_factory=set)           # leaves whose last value from the host was ignored
    _notes: list = field(default_factory=list)          # lines to log, returned by the next call that returns actions
    _generation: int = 0                                # changes of the leaves and of the values
    _token: str = field(default_factory=lambda: secrets.token_hex(4))     # this server, for etag()
    proposal_only: bool = False     # declare, send and serve nothing outside the proposal (OURS)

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
        if added or removed or changed:
            self._generation += 1
        if added or removed or len(old) != len(leaves):
            self._kids, self._order = _kids_of(leaves), {}
        for a in removed + changed:
            self._json.pop(a, None)
            self._json_values.pop(a, None)
        for a in removed:
            self.values.pop(a, None)
            self._in.pop(a, None)
            self._out.pop(a, None)
            self._absorb.pop(a, None)
            self._crossings.pop(a, None)
            self._unheld.discard(a)
        self._calls_gone()
        for a in leaves:
            if a not in self.values and a in values:
                v = tuple(values[a])
                if self._holds(a, leaves[a], v):
                    self.values[a] = v
        old_pages, new_pages = _containers(old), _containers(leaves)
        texts = [_command("PATH_REMOVED", a) for a in sorted(removed)]
        texts += [_command("PATH_REMOVED", p) for p in sorted(old_pages - new_pages, key=lambda p: (-p.count("/"), p))]
        texts += [_command("PATH_ADDED", p) for p in sorted(new_pages - old_pages)]
        ours = not self.proposal_only
        for a in sorted(added):
            texts += [_command("PATH_ADDED", a)] + ([self._attributes_changed(a)] if ours else [])
        if ours:
            texts += [self._attributes_changed(a) for a in sorted(changed)]
        if added or removed or (changed and not ours):
            pages = (old_pages - new_pages) | (new_pages - old_pages)
            said = changed if not ours else []
            texts.append(_command("PATH_CHANGED", _common_path(added + removed + said + sorted(pages))))
        self._texts += texts
        actions, self._notes = self._notes, []
        if added or removed or changed:
            actions.append(Log(f"tree: {len(leaves)} leaves, {len(added)} added, {len(removed)} removed, "
                               f"{len(changed)} changed"))
        return actions

    def change(self, added: dict | None = None, removed=(), values: dict | None = None, renamed=(),
               described: dict | None = None) -> list:
        """The leaves changed since the last change, as a host that keeps
        its own leaves gives them: `removed` paths (a leaf, or a container and
        everything below it) go first, then `added` (address -> Leaf), with
        their `values` (address -> values). Only what changed is touched:
        the cost is that of the change, not of the tree. Tree changes are
        queued for the next flush_out() as update() queues them: PATH_REMOVED
        for each path removed and each container left empty, PATH_ADDED for
        each new container, then PATH_ADDED and ATTRIBUTES_CHANGED for each
        new leaf. `renamed` (old, new) paths, after the removals: the leaves
        below move with their values and their listeners, one PATH_RENAMED
        each. `described`: container -> DESCRIPTION, after the additions, one
        ATTRIBUTES_CHANGED each. A change of the structure (anything removed,
        renamed or added) ends with one PATH_CHANGED at the highest path
        common to all it touched (proposal, l. 158 to 160)."""
        added, values, described = added or {}, values or {}, described or {}
        texts, gone, new_containers, touched = [], [], [], []
        for path in removed:
            path = "/" + path.strip("/") if path.strip("/") else "/"
            leaves = self._remove(path)
            if leaves is None:
                continue
            touched.append(path)
            gone += leaves
            texts.append(_command("PATH_REMOVED", path))
            pruned = self._prune(_parent(path))
            touched += pruned
            texts += [_command("PATH_REMOVED", c) for c in pruned]
        moved = False
        for old, new in renamed:
            made = self._rename(old, new)
            if made is not None:
                moved = True
                touched += [old, new]
                texts.append(json.dumps({"COMMAND": "PATH_RENAMED", "DATA": {"OLD": old, "NEW": new}}))
                new_containers += made
        for address, leaf in added.items():
            if address in self.leaves:
                gone += self._remove(address) or []
            made = _kid_added(self._kids, address)
            for c in made + [address]:
                self._order.pop(_parent(c), None)
            new_containers += made
            self._unheld.discard(address)
            self._json.pop(address, None)
            self._json_values.pop(address, None)
            self.leaves[address] = leaf
            if address in values:
                v = tuple(values[address])
                if self._holds(address, leaf, v):
                    self.values[address] = v
        described_texts = []
        for path, text in described.items():          # after the additions: a container described as it is made
            if path in self._kids and path != "/":
                self.descriptions[path] = text
                if self.proposal_only:
                    touched.append(path)            # said by the PATH_CHANGED below
                else:
                    described_texts.append(_command("ATTRIBUTES_CHANGED", {"FULL_PATH": path, "DESCRIPTION": text}))
        actions, self._notes = self._notes, []
        for address in gone:
            if address not in added:
                for d in (self.values, self._in, self._out, self._absorb, self._json, self._json_values,
                          self._crossings):
                    d.pop(address, None)
                self._unheld.discard(address)
                if address in self.listeners:       # its listeners went with it
                    for paths in self.clients.values():
                        paths.discard(address)
                    del self.listeners[address]
                    actions.append(Listening(address, False, 0, "removed"))
        if gone:
            self._calls_gone()
        for address in added:
            if address not in gone and self.listeners.get(address):
                actions.append(Listening(address, True, self.listeners[address], "added"))
        if added or gone or moved or described:
            self._fast = {}
            self._generation += 1
        if self.clients:
            texts += [_command("PATH_ADDED", c) for c in new_containers]
            for address in added:
                texts.append(_command("PATH_ADDED", address))
                if not self.proposal_only:
                    texts.append(self._attributes_changed(address))
            self._texts += texts + described_texts
            if touched or added:
                self._texts.append(_command("PATH_CHANGED", _common_path(touched + new_containers + list(added))))
        if not added and not gone and not moved:
            return actions
        return actions + [Log(f"tree: {len(self.leaves)} leaves, {len(added)} added, {len(gone)} removed")]

    def reindex(self, added=(), removed=(), renamed=()) -> None:
        """For a host that keeps its own table of leaves: it wrote `leaves`
        and `values` itself (any mapping whose get() and [] give a Leaf), and
        says what changed, in the order change() takes it: `removed` paths (a
        leaf, or a container and everything below it) were taken out of
        `leaves`, `renamed` (old, new) paths moved in it, `added` leaves were
        put in it, or changed in place. The index of the containers and the
        JSON kept of each leaf follow, and etag() changes; nothing is queued
        for the clients, whose commands are the host's. Without arguments the
        index is made again from every key of `leaves`. The cost is that of
        the change, or of the tree without arguments."""
        self._fast = {}
        self._generation += 1
        if not added and not removed and not renamed:
            self._kids, self._order = _kids_of(self.leaves), {}
            for d in (self._json, self._json_values):
                d.clear()
            return
        for path in removed:
            path = "/" + path.strip("/") if path.strip("/") else "/"
            self._unindex(path)
        for old, new in renamed:
            for a in self._unindex(old):
                self._index(new + a[len(old):])
        for address in added:
            self._index(address)

    def _unindex(self, path) -> list:
        """`path` out of the index of the containers, with its kept JSON; the
        leaves it held."""
        if path == "/":
            gone = [a for c, kids in self._kids.items() for a, is_c in
                    (((c.rstrip("/") + "/" + n), k) for n, k in kids.items()) if not is_c]
            self._kids, self._order = {"/": {}}, {}
        elif path in self._kids:
            gone, stack = [], [path]
            while stack:
                container = stack.pop()
                for name, is_container in self._kids.pop(container, {}).items():
                    (stack if is_container else gone).append(container + "/" + name)
                self._order.pop(container, None)
        else:
            gone = [path] if path.rsplit("/", 1)[1] in self._kids.get(_parent(path), {}) else []
        if path != "/":
            parent = _parent(path)
            self._kids.get(parent, {}).pop(path.rsplit("/", 1)[1], None)
            self._order.pop(parent, None)
            self._prune(parent)
        for a in gone:
            for d in (self._json, self._json_values):
                d.pop(a, None)
        return gone

    def _index(self, address) -> None:
        for c in _kid_added(self._kids, address) + [address]:
            self._order.pop(_parent(c), None)
        for d in (self._json, self._json_values):
            d.pop(address, None)

    def _rename(self, old, new) -> list | None:
        """Move `old`, a leaf or a container, to `new`, with the values,
        listeners and descriptions below it; the containers made above `new`,
        or None if there is no `old`."""
        if old in self.leaves:
            moving = [old]
        elif old in self._kids and old != "/":
            moving, stack = [], [old]
            while stack:
                container = stack.pop()
                for name, is_container in self._kids.get(container, {}).items():
                    (stack if is_container else moving).append(container + "/" + name)
        else:
            return None
        if new in self.leaves or new in self._kids:
            return None
        leaves = {a: self.leaves[a] for a in moving}
        self._remove(old)
        self._prune(_parent(old))
        made = []
        for a in moving:
            b = new + a[len(old):]
            leaf = leaves[a]
            leaf = replace(leaf, address=b, spec=replace(leaf.spec, address=b))
            made += [c for c in _kid_added(self._kids, b) if not (c == new or c.startswith(new + "/"))]
            for c in _containers([b]) | {b}:
                self._order.pop(_parent(c), None)
            self.leaves[b] = leaf
            for d in (self.values, self.listeners):
                if a in d:
                    d[b] = d.pop(a)
            if a in self._out:              # its listeners follow it: they get it at the new address
                self._out[b] = self._out.pop(a)
            for d in (self._in, self._absorb, self._json, self._json_values,
                      self._arrived, self._gesture, self._crossings):
                d.pop(a, None)
            self._unheld.discard(a)
            for paths in self.clients.values():
                if a in paths:
                    paths.discard(a)
                    paths.add(b)
            for sent in self._sent.values():        # per client: the cost is that of the leaf, not of the table
                sent.pop(a, None)
        # a call waits for the same function, where it is now
        for c in itertools.chain(self._calls_in, self._judged.values(), self._calls_out):
            if c.address == old or c.address.startswith(old + "/"):
                c.address = new + c.address[len(old):]
        self._pulses_out = [(new + a[len(old):] if a == old or a.startswith(old + "/") else a, *rest)
                            for a, *rest in self._pulses_out]
        for path in [p for p in self.descriptions if p == old or p.startswith(old + "/")]:
            self.descriptions[new + path[len(old):]] = self.descriptions.pop(path)
        return made

    def _remove(self, path) -> list | None:
        """Take `path` out of the tree, a leaf or a container with all below
        it; the leaves taken, or None if there is no such path."""
        if path in self.leaves:
            del self.leaves[path]
            parent = _parent(path)
            self._kids.get(parent, {}).pop(path.rsplit("/", 1)[1], None)
            self._order.pop(parent, None)
            return [path]
        if path not in self._kids or path == "/":
            if path == "/":
                taken = list(self.leaves)
                self.leaves.clear()
                self._kids, self._order = {"/": {}}, {}
                return taken
            return None
        taken, stack = [], [path]
        while stack:
            container = stack.pop()
            for name, is_container in self._kids.pop(container, {}).items():
                child = container + "/" + name
                if is_container:
                    stack.append(child)
                else:
                    taken.append(child)
                    self.leaves.pop(child, None)
            self._order.pop(container, None)
            self.descriptions.pop(container, None)
        parent = _parent(path)
        self._kids.get(parent, {}).pop(path.rsplit("/", 1)[1], None)
        self._order.pop(parent, None)
        return taken

    def _prune(self, container) -> list:
        """The containers left empty from `container` up, taken out."""
        out = []
        while container != "/" and not self._kids.get(container, True):
            del self._kids[container]
            self.descriptions.pop(container, None)
            self._order.pop(container, None)
            parent = _parent(container)
            self._kids[parent].pop(container.rsplit("/", 1)[1], None)
            self._order.pop(parent, None)
            out.append(container)
            container = parent
        return out

    def frame_values(self, values: dict, places: dict | None = None) -> None:
        """The values the host read at the end of the frame, by address. A
        value that differs from the last one known is sent to every client
        that listens; a Momentary sends an impulse when it switches on. A
        number that is not finite, or that 32 bits do not hold (an int, or a
        float beyond float32), is ignored: the leaf keeps its value.
        `places`: address -> place() when it changed, for a host that knows
        it; otherwise the values leave before everything else of the frame."""
        places = places or {}
        for address, v in values.items():
            leaf = self.leaves.get(address)
            if leaf is None or leaf.kind == "Pulse" or leaf.call:
                continue
            v = tuple(v)
            old = self.values.get(address)
            if v == old:
                continue
            if not self._holds(address, leaf, v):
                continue
            self.values[address] = v
            self._generation += 1
            if leaf.kind == "Momentary":
                if v[0] and not (old and old[0]) and not self._absorbed(address):
                    self._pulses_out.append((address, None, places.get(address, -1)))
                continue
            self._out[address] = (v, None, places.get(address, -1))

    def place(self) -> int:
        """The place of a change made now among what leaves in this frame."""
        return next(self._places)

    def _holds(self, address, leaf, values) -> bool:
        """Whether the server takes `values`, given by its host, for `leaf`:
        not NaN nor an infinity for a numeric leaf, nor a number 32 bits do
        not hold, as an int or as a float. JSON writes neither NaN nor an
        infinity, and one in the tree makes the whole tree unreadable to a
        strict reader; a number beyond 32 bits cannot be encoded for the
        clients, and stopped the tick with the other values in it. Such
        a value is ignored: counted (host_ignored) each time the value of the
        leaf becomes one, and said once per address by the next call that
        returns actions."""
        if leaf.kind in NUMERIC:
            why = None
            try:
                if not all(map(math.isfinite, values)):
                    why = "is not finite"
                elif leaf.kind == "Int" and not all(-2 ** 31 <= int(v) <= 2 ** 31 - 1 for v in values):
                    why = "is beyond what 32 bits hold"
                elif leaf.kind != "Int" and not all(-FLOAT32_END < v < FLOAT32_END for v in values):
                    why = "is beyond what 32 bits hold"
            except OverflowError:       # an int no double holds
                why = "is beyond what 32 bits hold"
            except TypeError:
                pass                    # no number: not what is looked for here
            if why:
                if address not in self._unheld:
                    self._unheld.add(address)
                    self.stats["host_ignored"] += 1
                    self._notes += self._once("host value", address, f"ignored a value of the host for {address}: "
                                              f"{tuple(values)!r} {why}; the leaf keeps the value it had")
                return False
        if self._unheld:
            self._unheld.discard(address)
        return True

    def by_hand(self, address: str, now: float) -> None:
        """The host saw `address` changed by hand at `now` (a gesture)."""
        self._gesture[address] = now

    def td_pulse(self, address: str) -> None:
        """A Pulse parameter of the published COMP fired. A Momentary is
        followed by its value instead."""
        leaf = self.leaves.get(address)
        if leaf is not None and leaf.kind == "Pulse" and not self._absorbed(address):
            self._pulses_out.append((address, None, next(self._places)))

    def _absorbed(self, address: str) -> bool:
        entry = self._absorb.get(address)
        if entry is None:
            return False
        entry[1] -= 1
        if entry[1] <= 0:
            del self._absorb[address]
        return True

    # -- calls ---------------------------------------------------------------

    def _call_listeners(self, address, origin=None) -> tuple:
        """The clients a call of `address`, accepted now, goes to."""
        leaf = self.leaves.get(address)
        if leaf is None or not leaf.listen_calls or self.proposal_only or not self.listeners.get(address):
            return ()
        return tuple(c for c, paths in self.clients.items() if address in paths and c != origin)

    def host_call(self, address: str, args=(), tags: str | None = None) -> None:
        """The host calls its function: to every client that listens to it.
        `tags`, the type tags of the arguments, those of their Python values
        when not given."""
        to = self._call_listeners(address)
        if to:
            args = tuple(args) or ((IMPULSE,) if not tags or tags == "I" else ())
            self._calls_out.append(_Call(address, args, tags or None, None, None, next(self._places), to))

    def answer_call(self, number: int, now: float) -> bool:
        """The host answers the call `number` at `now`: whether it may. False
        for one answered before, or CALL_TIMEOUT seconds after it was
        received, or gone. From any thread, unlike everything else here: of
        two answers, one is taken. accept_call() or refuse_call() follows,
        with the rest of the host's requests."""
        arrived = self._judging.get(number)
        if arrived is not None and now - arrived >= CALL_TIMEOUT:
            return False                # tick() refuses it
        return self._judging.pop(number, self) is not self

    def accept_call(self, number: int) -> None:
        """The call answered is accepted: it goes to who listens now."""
        call = self._judged.pop(number, None)
        if call is not None:
            call.to, call.place = self._call_listeners(call.address, call.origin), next(self._places)
            if call.to:
                self._calls_out.append(call)

    def refuse_call(self, number: int) -> None:
        """The call answered is refused: it goes to nobody, and is counted."""
        if self._judged.pop(number, None) is not None:
            self.stats["calls_refused"] += 1

    def _calls_gone(self) -> None:
        """The calls that wait for the host, of functions gone: refused."""
        for number in [n for n, c in self._judged.items() if c.address not in self.leaves]:
            if self._judging.pop(number, self) is not self:
                self.stats["calls_refused"] += 1
            del self._judged[number]

    def _calls_late(self, now) -> list:
        """The calls the host did not answer in time: refused."""
        actions = []
        for number, arrived in list(self._judging.items()):     # another thread may answer meanwhile
            if arrived is None:
                continue
            if now - arrived < CALL_TIMEOUT:
                break                   # in the order received
            if self._judging.pop(number, self) is self:
                continue
            call = self._judged.pop(number)
            self.stats["calls_refused"] += 1
            actions += self._once("late call", call.address, f"a call of {call.address} refused: the host did not "
                                  f"answer it within {CALL_TIMEOUT:g} s")
        return actions

    # -- HTTP ----------------------------------------------------------------

    def attributes(self) -> tuple:
        """The attributes a node may be asked for."""
        return ATTRIBUTES if self.proposal_only else ATTRIBUTES + ("LISTEN_CALLS",)

    def _attributes(self, leaf, values) -> dict:
        """The node of a leaf; without LISTEN_CALLS when proposal_only."""
        node = leaf.attributes(values)
        if leaf.call and self.proposal_only:
            node.pop("LISTEN_CALLS", None)
        return node

    def extensions(self) -> tuple:
        """What HOST_INFO declares: EXTENSIONS, without OURS when proposal_only."""
        return tuple(e for e in EXTENSIONS if not (self.proposal_only and e in OURS))

    def host_info(self) -> dict:
        info = {"NAME": self.name, "OSC_TRANSPORT": "UDP",
                "EXTENSIONS": {e: True for e in self.extensions()}}
        if self.osc_port:
            info["OSC_PORT"] = int(self.osc_port)
        return info

    def node(self, path: str) -> dict | None:
        """The node at `path` with its CONTENTS, or None."""
        path = "/" + path.strip("/") if path.strip("/") else "/"
        if path in self.leaves:
            return self._attributes(self.leaves[path], self.values.get(path))
        prefix = "/" if path == "/" else path + "/"
        below = sorted(a for a in self.leaves if a.startswith(prefix))
        if not below and path != "/":
            return None
        node = self._container(path)
        for a in below:
            parts = a[len(prefix):].split("/")
            target, full = node, path.rstrip("/")
            for part in parts[:-1]:
                full += "/" + part
                if part not in target["CONTENTS"]:
                    target["CONTENTS"][part] = self._container(full)
                target = target["CONTENTS"][part]
            target["CONTENTS"][parts[-1]] = self._attributes(self.leaves[a], self.values.get(a))
        return node

    def _exists(self, path) -> bool:
        path = "/" + path.strip("/") if path.strip("/") else "/"
        return path in self.leaves or path in self._kids

    def etag(self) -> str:
        """An HTTP entity tag for every node of the tree as it is now."""
        return f'"{self._token}-{self._generation}"'

    def tree_json(self, path: str):
        """The JSON of the node at `path`, as an iterator of slices of text
        whose concatenation is json.dumps(node(path)), or None when there is
        no such node. The slices follow the tree as it was when this was
        called; values are those of the moment each slice is written."""
        path = "/" + path.strip("/") if path.strip("/") else "/"
        leaves = self.leaves
        if path in leaves:
            return iter([self._leaf_json(leaves, path)])
        if path not in self._kids:
            return None
        return self._slices(path, leaves)

    def _children(self, path) -> list:
        order = self._order.get(path)
        if order is None:
            order = self._order[path] = _sorted_kids(self._kids.get(path, {}))
        return order

    def _leaf_json(self, leaves, address) -> str | None:
        values = self.values.get(address)
        kept = leaves is self.leaves        # not when update() replaced the table during a reading of the one before
        text = self._json.get(address) if kept else None
        if text is not None:
            before = self._json_values[address]
            if (before is values or before == values) and address in leaves:
                return text
        leaf = leaves.get(address)
        if leaf is None:
            return None
        text = json.dumps(self._attributes(leaf, values))
        if kept:
            self._json[address], self._json_values[address] = text, values
        return text

    def _slices(self, path, leaves):
        parts = [self._container_head(path)]
        stack = [[path, iter(self._children(path)), True]]
        written = 0
        while stack:
            top = stack[-1]
            child = next(top[1], None)
            if child is None:
                parts.append("}}")
                stack.pop()
                continue
            name, container = child
            full = ("" if top[0] == "/" else top[0]) + "/" + name
            text = None if container else self._leaf_json(leaves, full)
            if not container and text is None:
                continue                # gone since this reading began
            if not top[2]:
                parts.append(", ")
            top[2] = False
            parts.append(json.dumps(name) + ": ")
            if container:
                parts.append(self._container_head(full))
                stack.append([full, iter(self._children(full)), True])
                continue
            parts.append(text)
            written += 1
            if written >= SLICE:
                yield "".join(parts)
                parts, written = [], 0
        yield "".join(parts)

    def _container(self, path) -> dict:
        node = {"FULL_PATH": path, "ACCESS": 0}
        if path in self.descriptions:
            node["DESCRIPTION"] = self.descriptions[path]
        node["CONTENTS"] = {}
        return node

    def _container_head(self, path) -> str:
        if path in self.descriptions:
            return '{"FULL_PATH": %s, "ACCESS": 0, "DESCRIPTION": %s, "CONTENTS": {' % (
                json.dumps(path), json.dumps(self.descriptions[path]))
        return '{"FULL_PATH": %s, "ACCESS": 0, "CONTENTS": {' % json.dumps(path)

    def http(self, uri: str, query: dict, now: float | None = None) -> Reply:
        """A GET request: `uri` is the path, `query` the query string as a
        dict (`?VALUE` gives {"VALUE": ""}); `now` dates ?PRISM_CONNECTIONS and ?PEERS.
        The status of an attribute (D-0063): one outside the proposal and
        outside what EXTENSIONS declares is 400 (l. 71), even beside one that
        is served, unless the path does not exist (404, l. 72); a node
        attribute of the proposal that this server does not serve (TAGS,
        OVERLOADS, HTML), or a declared extension that is no attribute of the
        node (LISTEN, PEERS below the root), is 204 without a body (l. 64);
        one it serves but the node does not have (the TYPE of a container, a
        value not yet defined) is an empty object. Keys are read in any case
        (`?host_info` is HOST_INFO); several attributes give one object
        holding every one the node has, as on the WebSocket. The VALUE of a
        write-only leaf is never given: asked alone, it is 204."""
        path = unquote((uri or "/").partition("#")[0])
        query = {k.upper(): v for k, v in query.items()}
        keys = set(query)
        known = set(ATTRIBUTES) | set(NOT_SERVED) | set(self.extensions()) | {"HOST_INFO"}
        if keys - known:
            if "HOST_INFO" in keys or self._exists(path):
                return Reply(400, "Bad Request", content_type="")
            return Reply(404, "Not Found")
        if "HOST_INFO" in query:
            return Reply(200, "OK", json.dumps(self.host_info()))
        if "PRISM_CONNECTIONS" in query:
            return Reply(200, "OK", json.dumps(self.connections(now), separators=(",", ":")))
        if "PEERS" in query and not path.strip("/"):
            return Reply(200, "OK", json.dumps(self.peers(now), separators=(",", ":")))
        if not query:
            slices = self.tree_json(path)
            return Reply(404, "Not Found") if slices is None else Reply(200, "OK", "".join(slices))
        node = self.node(path)
        if node is None:
            return Reply(404, "Not Found")
        leaf = self.leaves.get("/" + path.strip("/"))
        attributes = [k for k in query if k in self.attributes()]
        if leaf is not None and leaf.spec.access == ACCESS_SET and "VALUE" in attributes:
            attributes.remove("VALUE")          # written, never read (proposal, l. 96 to 101)
        if not attributes:
            return Reply(204, "No Content", content_type="")
        return Reply(200, "OK", json.dumps({k: node[k] for k in attributes if k in node}))

    # -- WebSocket and UDP ---------------------------------------------------

    def ws_open(self, client, now: float | None = None, host: str | None = None, port: int | None = None,
                osc_port: int | None = None) -> list:
        """A WebSocket client connected, from `host` and `port` when the host
        knows them: the datagrams from that host and the port it announces
        are its own. `osc_port`: no WebSocket, but a program the host sends
        the values to over UDP, on that port (0.7.0): it answers nothing, so
        it gets no Ping and its silence does not close it."""
        self.clients[client] = set()
        self._mute.discard(client)
        self._dropped.discard(client)
        self._hosts[client] = _host(host) if host else None
        self._ports[client] = port
        self._packets[client] = 0
        for d in (self._senders, self._names, self._osc_ports, self._lost):
            d.pop(client, None)
        if osc_port is not None:
            self._mute.add(client)
            self._osc_ports[client] = osc_port
        self._hear(client, now)
        return [Log(f"client {client} connected")]

    def ws_close(self, client) -> list:
        self._heard.pop(client, None)
        self._listened.discard(client)
        self._forget(client)
        self._sent.pop(client, None)
        paths = self.clients.pop(client, None)
        if paths is None:
            return []
        actions = [Log(f"client {client} disconnected")]
        for path in sorted(paths):
            actions += self._count(path, -1, "disconnected")
        return actions

    def _count(self, path, delta, why) -> list:
        """One client more or less listening to `path`: a Listening action
        when it is the first or the last, for a leaf that exists."""
        n = self.listeners.get(path, 0) + delta
        if n > 0:
            self.listeners[path] = n
        else:
            self.listeners.pop(path, None)
        if path in self.leaves and ((delta > 0 and n == 1) or (delta < 0 and n == 0)):
            return [Listening(path, n > 0, max(n, 0), why)]
        return []

    def ws_pong(self, client, now: float | None = None) -> list:
        self._hear(client, now)
        return []

    def _forget(self, client) -> None:
        for d in (self._hosts, self._senders, self._ports, self._names, self._osc_ports, self._packets,
                  self._lost):
            d.pop(client, None)
        self._mute.discard(client)
        if self._crossings:
            self._crossings = {a: c for a, c in self._crossings.items() if c != client}

    def _hear(self, client, now) -> None:
        if now is not None and client in self.clients:
            self._heard[client] = now

    def tick(self, now: float) -> list:
        """Drop the clients silent for PING_TIMEOUT seconds, ping the others
        every PING_PERIOD seconds, and refuse the calls the host did not
        judge within CALL_TIMEOUT seconds."""
        actions = self._calls_late(now) if self._judging else []
        if self._last_tick is not None and now - self._last_tick > PING_PERIOD:
            # the host did not run: that silence is its own, not the clients'
            for client in self._heard:
                self._heard[client] = now
            actions.append(Log(f"server paused for {now - self._last_tick:.0f} s: client silence counted from now"))
        self._last_tick = now
        for client in [c for c in self.clients if c not in self._mute]:
            heard = self._heard.setdefault(client, now)
            if now - heard > PING_TIMEOUT:
                for path in sorted(self.clients[client]):
                    actions += self._count(path, -1, "dropped")
                del self.clients[client], self._heard[client]
                self._forget(client)
                self._sent.pop(client, None)
                self._dropped.add(client)
                silent = f"answered nothing for {now - heard:.0f} s"
                actions += [CloseWs(client, 1011, silent), Log(f"client {client} {silent}: dropped")]
        if self._next_ping is None or now >= self._next_ping:
            self._next_ping = now + PING_PERIOD
            actions += [Ping(client) for client in self.clients if client not in self._mute]
        return actions

    def ws_text(self, client, text: str, now: float | None = None) -> list:
        if client in self._dropped:
            return []
        self._hear(client, now)
        if isinstance(text, str) and text.startswith("/"):
            return self._ws_query(client, text)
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
            paths = self.clients[client]
            if kind == "LISTEN":
                self._listened.add(client)
                if path not in paths:
                    paths.add(path)
                    return traced + self._count(path, 1, kind)
            elif path in paths:
                paths.discard(path)
                return traced + self._count(path, -1, kind)
            return traced
        if kind in ("START_OSC_STREAMING", "CLIENT_NAME", "PRISM_NAME") and self.proposal_only:
            return traced + self._once("text", kind, f"ignored WebSocket command {kind}: proposal only")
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

    def _ws_query(self, client, text) -> list:
        """`<path>?ATTRIBUTE&...` on the WebSocket, as libossia answers it: one
        object holding every attribute asked that the node has, sent to that
        client behind what it sent before (a LISTEN is applied first). A path
        that does not exist, or anything but attributes of a leaf, is answered
        nothing; so is any query under proposal_only, which has none."""
        if self.proposal_only or client not in self.clients:
            return self._once("text", "query", "ignored a query on the WebSocket: proposal only") \
                if self.proposal_only else []
        uri, _, query = text.partition("#")[0].partition("?")
        path = unquote(uri)
        path = "/" + path.strip("/") if path.strip("/") else "/"
        asked = [k.upper() for k in query.split("&") if k and "=" not in k]
        leaf = self.leaves.get(path)
        if leaf is None or not asked or any(k not in self.attributes() or k == "CONTENTS" for k in asked):
            return self._once("text", "query", f"ignored a query on the WebSocket: {text[:120]}")
        node = self._attributes(leaf, self.values.get(path))
        answer = {k: node[k] for k in asked if k in node}
        if leaf.spec.access == ACCESS_SET:
            answer.pop("VALUE", None)               # written, never read (proposal, l. 96 to 101)
        if "FULL_PATH" in asked:
            answer["FULL_PATH"] = path
        traced = [Trace(f"ws {client} query {text[:120]}")] if self.trace else []
        return traced + [SendText(client, json.dumps(answer))]

    def ws_binary(self, client, data: bytes, now: float | None = None) -> list:
        if client in self._dropped:
            return [Trace(f"rx ws {client} {len(data)} bytes -> ignored: client dropped")] if self.trace else []
        self._hear(client, now)
        return self._receive(bytes(data), client, False, now)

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
        return self._receive(bytes(data), client or ("udp", peer), True, now)

    def _sender_of(self, peer):
        if not isinstance(peer, tuple) or len(peer) < 2:
            return None
        host, port = _host(peer[0]), peer[1]
        for client, sender in self._senders.items():
            if sender == port and self._hosts.get(client) == host and client in self.clients:
                return client
        return None

    def _fast_entry(self, raw) -> tuple | bool | None:
        """What the one-pass path needs for the address of a leaf, False for
        a leaf it does not read, None for an address that is no leaf."""
        try:
            address = bytes(raw).decode("utf-8")
        except UnicodeDecodeError:
            return None
        leaf = self.leaves.get(address)
        if leaf is None:
            return None
        if leaf.call or leaf.readonly or leaf.kind not in ("Float", "Int", "RGB", "RGBA"):
            return False
        tags = ("," + leaf.spec.typetags).encode()
        tags += b"\0" * (4 - len(tags) % 4)
        clamped = any(m != "none" for m in leaf.spec.clipmodes)
        return address, tags, struct.Struct(">" + leaf.spec.typetags), clamped, leaf.spec, "f" in leaf.spec.typetags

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
            entry = self._fast_entry(raw)
            if entry is None:
                return None         # no leaf: not kept, or a sender of unknown addresses would fill the cache
            self._fast[bytes(raw)] = entry
        if not entry:
            return None
        address, tags, args_struct, clamped, spec, floats = entry
        tpos = start + ((nul - start + 4) & ~3)
        apos = tpos + len(tags)
        if apos + args_struct.size != end or mv[tpos:apos] != tags:
            return None
        args = args_struct.unpack_from(mv, apos)
        if floats and not all(map(math.isfinite, args)):
            return None             # NaN or an infinity: the general path refuses it
        return address, (clamp(spec, args)[0] if clamped else args), args

    def _receive(self, data: bytes, origin, udp: bool, now: float | None = None) -> list:
        if origin in self._packets:
            self._packets[origin] += 1
        items = self._fast_values(data) if FAST_DECODE else None
        if items is not None:
            self.stats["received"] += len(items)
            self.stats["received_udp" if udp else "received_ws"] += len(items)
            actions = []
            for address, values, args in items:
                if address in self._in:
                    _, before, _, previous, _ = self._in[address]
                    actions += self._trace(before, address, previous, "replaced by a newer value of the frame")
                self._in[address] = (values, origin, values == args, args, next(self._places))
                self._arrived[address] = now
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
            if leaf.call:           # before its arguments are read against the TYPE: the host checks them
                call = _Call(m.address, m.args, m.typetags, origin, now)
                if len(self._calls_in) + len(self._judging) >= MAX_CALLS:
                    self.stats["dropped"] += 1
                    self.stats["calls_refused"] += 1
                    actions += self._trace(origin, m.address, call.given(), "refused: too many calls wait")
                    continue
                if not self.judge_calls:        # accepted now: to who listens now, at the next flush_out()
                    call.to, call.place = self._call_listeners(m.address, origin), next(self._places)
                self._calls_in.append(call)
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
                self._pulses_in.append((m.address, origin, next(self._places)))
            else:
                if m.address in self._in:
                    _, before, _, args, _ = self._in[m.address]
                    actions += self._trace(before, m.address, args, "replaced by a newer value of the frame")
                # as written, or bounded: then the sender gets the real value back
                self._in[m.address] = (values, origin, values == tuple(m.args), m.args, next(self._places))
                self._arrived[m.address] = now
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
        """`message` as a line to log, the first time for (kind, key). The
        last MAX_LOGGED are remembered: past it the oldest is forgotten, and
        would be said again."""
        if (kind, key) in self._logged:
            return []
        if len(self._logged) >= MAX_LOGGED:
            del self._logged[next(iter(self._logged))]
        self._logged[(kind, key)] = None
        return [Log(message)]

    # -- frames --------------------------------------------------------------

    def flush_in(self, now: float | None = None) -> list:
        """Once per frame: the last value received for each address, to write
        into the parameters, then the calls and the pulses received, every
        one. At `now`, a leaf
        moved by hand less than GESTURE_HOLD seconds before keeps its value.
        Each write taken gives a Written action, after the SetValues; with
        defer_writes, the write is not applied nor sent, only handed over."""
        actions, written = [], []
        updates = []
        pending, self._in = self._in, {}
        if now is not None:
            self._gesture = {a: t for a, t in self._gesture.items() if now - t < self.gesture_hold}
        for address, (values, origin, as_written, args, place) in pending.items():
            if address not in self.leaves:
                actions += self._trace(origin, address, args, "ignored: the leaf is gone")
                continue
            if now is not None and address in self._gesture:
                self.stats["held"] += 1
                self._reply(origin, address)
                actions += self._trace(origin, address, args, "held: moved by hand in TouchDesigner")
                continue
            arrived = self._arrived.pop(address, None)
            if self.defer_writes:
                # whether it crossed is known now, not when the host answers: the window is counted in frames
                if self._crossed(origin, address, values):
                    self._crossings[address] = origin
                else:
                    self._crossings.pop(address, None)
                written.append(Written(address, values, origin, arrived, False, as_written))
                actions += self._trace(origin, address, args, "handed to the host")
                continue
            written.append(Written(address, values, origin, arrived, True, as_written))
            if not as_written or self._crossed(origin, address, values):
                self._reply(origin, address)
            if values != self.values.get(address):
                self.values[address] = values
                self._generation += 1
                updates.append((address, values))
                result = "applied" if as_written else f"applied bounded to {' '.join(str(v) for v in values)}"
            else:
                result = "unchanged"
            actions += self._trace(origin, address, args, result)
            self._out[address] = (values, origin, place)
        if updates:
            self.stats["applied"] += len(updates)
            actions.append(SetValues(tuple(updates)))
        actions += written
        calls, self._calls_in = self._calls_in, []
        for call in calls:
            if call.address not in self.leaves:
                continue
            number = 0
            if self.judge_calls:
                number = next(self._numbers)
                self._judged[number] = call
                self._judging[number] = call.arrived
            elif call.to:
                self._calls_out.append(call)
            actions += self._trace(call.origin, call.address, call.given(),
                                   "handed to the host, which judges it" if number else "called")
            actions.append(Called(call.address, call.given(), call.origin, call.arrived, number))
        pulses, self._pulses_in = self._pulses_in, []
        for address, origin, place in pulses:
            if address not in self.leaves:
                continue
            actions += self._trace(origin, address, (), "pulse fired")
            entry = self._absorb.setdefault(address, [ABSORB_FRAMES, 0])
            entry[0], entry[1] = ABSORB_FRAMES, entry[1] + 1
            self._pulses_out.append((address, origin, place))
            actions.append(Pulse(address))
        return actions

    def applied(self, address, values, origin, written, as_written=True) -> list:
        """The host applied a write it was handed (defer_writes) and holds
        `values`: they go to the clients that listen, the writer `origin`
        excepted when it got what it `written`, and to the writer, whether it
        listens or not, when they differ on the wire (a bound, a refusal of
        the host; not 0.7 for the float32 0.69999999 it wrote), or when its
        write crossed a different value sent to it, as for a write applied
        here, or when `written` is not what it sent (`as_written` False, the
        Written's): bounded by CLIPMODE, it is told the bound. Values the
        server cannot hold (not finite, beyond 32 bits) change
        nothing, and the writer gets the value held."""
        if address not in self.leaves or self.leaves[address].call:
            return []
        values, leaf = tuple(values), self.leaves[address]
        if not self._holds(address, leaf, values):
            self._crossings.pop(address, None)
            self._reply(origin, address)        # nothing changed: the writer gets the value held
            return []
        crossed = address in self._crossings and self._crossings.pop(address) == origin
        # as the writer would read it
        if crossed or not as_written or encode(leaf, values) != encode(leaf, tuple(written)):
            self._reply(origin, address)
        if values != self.values.get(address):
            self.values[address] = values
            self._generation += 1
        self._out[address] = (values, origin, next(self._places))
        return []

    def _crossed(self, client, address, values) -> bool:
        """A write from `client` that may have crossed a different value the
        server sent it for the same address."""
        entry = self._sent.get(client, {}).get(address)
        return entry is not None and self._frame - entry[0] < CROSS_FRAMES and entry[1] != values

    def flush_out(self, queued=None) -> list:
        """Once per frame: the tree changes, then one bundle per client.
        `queued(client)`: the bytes that wait to leave for it; a call that
        would make them more than calls_queue is left out for that client, and
        counted. Without it, none is."""
        self._frame += 1
        actions, self._notes = self._notes, []
        texts, self._texts = self._texts, []
        for client in self.clients:
            actions += [SendText(client, t) for t in texts]
            if self.trace:
                actions += [Trace(f"tx ws {client} {t}") for t in texts]
        out, self._out = self._out, {}
        pulses, self._pulses_out = self._pulses_out, []
        calls, self._calls_out = self._calls_out, []
        for address in list(self._absorb):
            self._absorb[address][0] -= 1
            if self._absorb[address][0] <= 0:
                del self._absorb[address]
        replies, self._replies = self._replies, {}
        if not out and not pulses and not calls and not replies:
            return actions
        # the value of a write-only leaf is written, never read: LISTEN gives none (proposal, l. 96 to 101)
        items = [(n, a, v, o, None) for a, (v, o, n) in out.items()
                 if a in self.leaves and self.leaves[a].spec.access != ACCESS_SET]
        items += [(n, a, None, o, None) for a, o, n in pulses if a in self.leaves]
        items += [(c.place, c.address, None, c.origin, c) for c in calls if c.address in self.leaves]
        items.sort(key=operator.itemgetter(0))
        encoded = {}        # item index -> packet, encoded the first time a client needs it
        for client, paths in self.clients.items():
            everything = self.send_unlistened and client not in self._listened
            sent, last, room = [], self._sent.get(client), None
            for i, (_, a, v, o, call) in enumerate(items):
                if o == client or not (a in paths or everything and call is None):
                    continue
                if call is not None:
                    if client not in call.to:
                        continue
                    if i not in encoded:
                        encoded[i] = encode_message(a, call.args, call.tags)
                    if queued is not None:
                        if room is None:
                            room = self.calls_queue - queued(client)
                        if len(encoded[i]) > room:
                            actions += self._call_lost(client)
                            continue
                        room -= len(encoded[i])
                    sent.append((a, encoded[i]))
                    continue
                if i not in encoded:
                    encoded[i] = encode(self.leaves[a], v)
                sent.append((a, encoded[i]))
                if v is not None:
                    if last is None:
                        last = self._sent[client] = {}
                    last[a] = (self._frame, v)
            covered = {a for a, _ in sent}
            for a in sorted(replies.get(client, ())):
                if a in self.leaves and a in self.values and a not in covered \
                        and self.leaves[a].spec.access != ACCESS_SET:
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

    def _call_lost(self, client) -> list:
        self.stats["calls_lost"] += 1
        self._lost[client] = self._lost.get(client, 0) + 1
        if self._lost[client] > 1:
            return []
        return [Log(f"client {client} reads too slowly: {self.calls_queue} bytes wait for it, calls are left out "
                    "(said once; ?PEERS counts them in CALLS_LOST)")]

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
            if not self.proposal_only:
                c["CALLS_LOST"] = self._lost.get(client, 0)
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

    def reset(self) -> list:
        """Forget clients and everything waiting; the published leaves stay.
        Returns a Listening action for each address that had listeners."""
        actions = [a for client in self.clients for path in sorted(self.clients[client])
                   for a in self._count(path, -1, "reset")]
        self.listeners = {}
        self.clients = {}
        self._in, self._pulses_in, self._out, self._pulses_out, self._calls_in = {}, [], {}, [], []
        self._calls_out, self._judging, self._judged, self._lost = [], {}, {}, {}
        self._texts, self._absorb = [], {}
        self._heard, self._dropped, self._next_ping, self._last_tick = {}, set(), None, None
        self._mute = set()
        self._replies, self._listened, self._sent, self._crossings = {}, set(), {}, {}
        self._hosts, self._senders, self._gesture = {}, {}, {}
        self._ports, self._names, self._osc_ports, self._packets, self._udp_sources = {}, {}, {}, {}, {}
        return actions

    def _attributes_changed(self, address: str) -> str:
        return _command("ATTRIBUTES_CHANGED", self._attributes(self.leaves[address], self.values.get(address)))
