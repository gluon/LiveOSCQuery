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
retries with a delay that doubles up to a ceiling. The timeout counts the time
without anything from the device: the host calls progress() when the headers of
a reply come, as its bytes arrive, when its reading ends and once it is done
with it, and holds the step (hold(), release()) while it decodes a reply, which
is its own work, so that a tree of 80 MB that keeps arriving, or that takes the
host seconds to read and decode, is waited for. Once the device has answered
in an attempt, an announcement of the device elsewhere does not restart that
attempt: the address is kept for the next one.

Values and tree changes from the device are held until the host calls
flush_in() once per frame: only the last value of each address is applied,
and all PATH_ADDED and PATH_REMOVED of the frame make one rebuild. Values
are kept for known leaves only, those of the tree and those added in the
frame, so the values waiting never outnumber the leaves and the last value
of a known leaf is never dropped; values for unknown addresses are rejected
when decoded and counted. A value that does not suit the type of its leaf (a
string for a float, a number no int holds) is ignored, counted (mistyped)
and said once per address, whether it comes as a value, as the answer to a
reading or as the VALUE of the tree; the other values are applied. User
changes are held until flush_out(), which
sends them as one bundle on the WebSocket, or as bundles under 1400 bytes
over UDP. The server sends each value back to every client, the sender
included: a frame whose bytes are those of a message this session sent
within the last ECHO_TIMEOUT seconds is its echo, dropped before decoding,
so that an older value never comes back over a newer one. Each message sent
cancels one echo at most; past the timeout the same bytes are a change from
the device again. A value received for an address ends the wait for the echo
of every write to it: what the device sends for that address afterwards is
its own value, even with the bytes of our write. A server that sends nothing
back to its writer leaves the echo unused, and a device that went to another
value and came back to ours within the timeout was not followed; the value
by which a server settles a crossing has the bytes of our write too.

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

What is listened to is the host's choice: `listening` is "all" (as before),
"none", or the addresses it wants; listen() and ignore() change it while
connected, and an address chosen before it exists is listened to when it
appears. Under "all", ignore() leaves an address out. A write to an address
the host does not want the values of is never a repeat: the device may have
changed it since the tree was read, without saying so.

A function (ACCESS 2, no VALUE) is listened to where the device says that its
calls can be, LISTEN_CALLS in EXTENSIONS and true on the node (R20 of the PRISM
specification), and nowhere else: a LISTEN would give nothing. Its calls are
events: flush_in() gives each one (Called), in order, two alike included,
whatever the types of their arguments; none is taken for the echo of a call of
this session, which such a device does not send back.

LISTEN and IGNORE go LISTEN_BATCH addresses per frame at most, IGNORE
first: the first batch when the WebSocket opens or when listen() or ignore()
is called, the next ones at flush_out(), each while the host has fewer than
LISTEN_ROOM frames waiting for the WebSocket (the backlog it passes to
flush_out()). A device of 340,000 leaves is listened to, or ignored, in a few
seconds, without a queue that the host would have to cut or wait for when it
closes.

A PATH_CHANGED (proposal, l. 158 to 160) reads the path it names, not the
tree; so does a PATH_ADDED that names an address without its node. Readings
start at flush_in(), one at a time: the paths announced meanwhile wait, a
path waiting covers the paths below it, and a reading under way covers
nothing announced after it was asked (D-0066). A path read that is gone (404)
is removed. An ATTRIBUTES_CHANGED that carries the node (a TYPE) is applied
as it is, in its order among the tree changes of the frame, without reading
anything; one that carries some attributes only, or the node of a leaf the
session does not hold, reads it through the same queue. A PATH_RENAMED is applied here, without reading anything: the
leaves below OLD move below NEW, Rebuild.renamed says which, the host keeps
their values, and nothing is listened to again, the device keeping the
LISTEN (l. 165).

A tree read with an ETag is read again, at the next connection, with that
tag: a server that answers it is unchanged (NOT_MODIFIED) keeps the session
on its tree, without reading it again. A server without ETags is read as
before.

A device announces nothing to a client that is not connected yet: what it
publishes, removes or renames between the reading of the tree and the opening
of the WebSocket reaches nobody. The tree is therefore read once more once the
WebSocket is open and the LISTEN have gone, and with read_after_listen once
the device answered on it, with its ETag; one that differs by
its values alone rebuilds nothing. The host compares it a piece at a time
(same_leaves(), when confirming()): at once, on a device of 342,992 leaves
whose values move, it held the session for 2.5 s. The tree changes announced while a tree is read are applied as they
come and played again over the tree read, which may be older than them; past
max_pending of them, it is read again. If that second reading fails, the
connection stays, on the tree of the first.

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

A device sends nothing for a leaf nobody listens to: a value it changes between
the reading of the tree and the moment a LISTEN reaches it is never sent. With
read_after_listen, what is listened to is read again once its LISTEN is
applied. At a reconnection, this is also what gives its value to a leaf kept
from the connection before: the tree read again only gives the new ones theirs.

Up to LISTEN_READS_EACH leaves, each LISTEN of a leaf that has a value is
followed, on the same WebSocket, by `<address>?VALUE&FULL_PATH`.
LISTEN_READS_WS readings at most wait for their answer at once: the others are
held, and go in order as answers come, ahead of the next LISTEN. The writes of
this session and the values of the device wait behind those readings, in the
same WebSocket: 256 of them made a write 0.4 to 1.1 s late in Ableton Live,
whose server answers about 450 per second and per client, for the 53 s that
31,487 readings took (0.6.1). The answer is matched to its reading by its
FULL_PATH, never by its rank: a device answers nothing for a path it no longer
has. Only an object of FULL_PATH and VALUE alone is taken for an answer, never
the node of a tree change. A value of that leaf that arrives before the answer
is newer than it, and so is a write of this session since the reading: the
answer is then dropped. An answer is applied at flush_in(), as a value of the
device. A device that answers nothing on the WebSocket within LISTEN_READ_PROBE
seconds of the first reading is read over HTTP (?VALUE) from then on,
LISTEN_READS_HTTP readings at a time; an answer on the WebSocket later brings
it back. A reading left unanswered for LISTEN_READ_TIMEOUT seconds is asked
again over HTTP, once.

Past LISTEN_READS_EACH leaves they are read together: once every LISTEN has
gone, one reading on the WebSocket behind the last of them, whose answer says
that all are applied, then one HTTP reading (purpose "values") of the smallest
container that holds them all, with the ETag of the tree when that is the root:
a device unchanged since answers 304. A value received for a leaf, or a write
of this session sent since the last LISTEN, is newer: that leaf is left out.
LISTEN_BATCH values at most are applied per frame. A device that answers no
reading on the WebSocket is given LISTEN_READ_PROBE seconds after the last
LISTEN instead. Leaves too few for their container (one in LISTEN_READS_SHARE),
or whose container could not be read LISTEN_READS_TRIES times, are read one by
one.
"""

from __future__ import annotations

import collections
import json
from urllib.parse import quote
from dataclasses import dataclass, field, replace

from .names import NameTable
from .osc import IMPULSE, OscError, decode_packet, encode_bundle, split_bundles
from .params import ParSpec, specs_for
from .protocol import client_name, ignore, listen, parse_command, prism_name, start_osc_streaming
from .tree import ACCESS_SET, Tree, TreeError, parse_host_info, parse_leaf, parse_tree, per_value, values_below
from .values import Refusal, RepeatFilter, encode_call, encode_write, fits, note_incoming, prepare_write

STEP_TIMEOUT = 5.0
RETRY_FIRST = 1.0
RETRY_MAX = 30.0
MAX_PENDING = 4096          # tree changes waiting for the next frame
MAX_CALLS = 65536           # calls received waiting for the next frame; past it, counted, said and dropped
MAX_ECHOES = 65536          # sent messages awaiting their echo; past it, forgotten
ECHO_TIMEOUT = 1.0          # seconds a sent message waits for its echo
SETTLE_DELAY = 0.1          # seconds after the last crossing value before the device's value is read
READ_TIMEOUT = 1.0          # seconds a reading of the device's value waits for its answer
MAX_READS = 4               # readings asked in a row for one write
NEWER = "a newer value came first"
NOT_MODIFIED = object()     # the body of a reply 304: the tree read with that ETag is unchanged
SAME_LEAVES = object()      # the body of a tree read that differs from the tree held by its values alone
COMPARED_AT_ONCE = 100      # nodes compared before the loop of the host runs, under 1 ms
GESTURE_HOLD = 0.5          # seconds after its last change by hand during which a parameter ignores values
LISTEN_BATCH = 1024         # LISTEN sent in one frame at most
LISTEN_ROOM = 4096          # frames waiting for the WebSocket under which a batch of LISTEN may go
LISTEN_READ_PROBE = 1.0     # seconds the first reading after LISTEN waits for an answer on the WebSocket
LISTEN_READ_TIMEOUT = 5.0   # seconds a reading after LISTEN waits before it is asked over HTTP
LISTEN_READS_HTTP = 8       # readings after LISTEN under way over HTTP at once
LISTEN_READS_WS = 32        # readings after LISTEN waiting for their answer on the WebSocket at once
LISTEN_READS_EACH = 256     # leaves listened to at once past which they are read together, not one by one
LISTEN_READS_SHARE = 8      # leaves of a container per leaf to read past which it is not read whole
LISTEN_READS_TRIES = 2      # readings of a container before its leaves are read one by one


@dataclass(frozen=True)
class Fetch:
    purpose: str            # host_info, tree, node, value, listened or values
    host: str
    port: int
    path: str = "/"
    query: str | None = None
    attempt: int = 0        # hand it back to on_fetch: replies of an older attempt are ignored
    etag: str | None = None  # If-None-Match: the tag of the tree the session holds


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
    `changed` changed type or size, `added` are new, `removed` are gone.
    `renamed` pairs (old, new) of `removed` and `added`: the same parameter
    under a new address, whose value the host keeps."""
    specs: dict
    rows: list
    added: tuple
    changed: tuple
    kept: tuple
    removed: tuple
    skipped: tuple
    warnings: tuple
    collisions: tuple
    renamed: tuple = ()


@dataclass(frozen=True)
class Pulsed:
    """Pulses from the device, in the order received, each one reported."""
    addresses: tuple


@dataclass(frozen=True)
class Called:
    """Calls the others made of functions of the device, in the order
    received, each one: (address, args, when it was received). An impulse is
    left out of `args`: it says that there is no argument."""
    calls: tuple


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


def _under(address: str, path: str) -> bool:
    """`address` is `path` or below it."""
    return path == "/" or address == path or address.startswith(path.rstrip("/") + "/")


def _composed(renamed) -> list:
    """(old, new) pairs of a frame, a chain a -> b -> c made a -> c."""
    out = {}
    for old, new in renamed:
        first = next((k for k, v in out.items() if v == old), old)
        out.pop(first, None)
        out[first] = new
    return [(o, n) for o, n in out.items() if o != n]


def _loopback(host: str) -> bool:
    return host.startswith("127.") or host in ("::1", "localhost")


def _shape(spec: ParSpec) -> tuple:
    return (spec.style, spec.size, spec.typetags)


def _alike(leaf, other) -> bool:
    """Whether two readings of a leaf differ by its value alone: the type of
    a boolean, T or F, is its value."""
    return leaf.typetags.replace("F", "T") == other.typetags.replace("F", "T") \
        and leaf.has_value == other.has_value and leaf.access == other.access and leaf.ranges == other.ranges \
        and leaf.clipmodes == other.clipmodes and leaf.units == other.units \
        and leaf.description == other.description and leaf.tags == other.tags \
        and leaf.extended_types == other.extended_types and leaf.critical == other.critical \
        and leaf.listen_calls == other.listen_calls


def same_leaves(doc, held: Tree):
    """Whether the namespace `doc` has the leaves of `held`, whatever their
    values: a generator that yields after every COMPARED_AT_ONCE nodes, for
    the host to let its loop run, and returns the answer. `held`, the tree of
    a session, is replaced, never changed in place."""
    stack, seen, nodes = [doc], set(), 0
    while stack:
        nodes += 1
        if nodes % COMPARED_AT_ONCE == 0:
            yield
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        if "TYPE" in node:
            try:
                leaf = parse_leaf(node, [])
            except TreeError:
                leaf = None             # as when it was first read: no leaf
            if leaf is not None:
                other = held.leaves.get(leaf.address)
                if other is None or not _alike(leaf, other):
                    return False
                seen.add(leaf.address)
        contents = node.get("CONTENTS")
        if isinstance(contents, dict):
            stack.extend(contents.values())
    return len(seen) == len(held.leaves)


def _play(tree: Tree, ops, read=None, renamed=None) -> list:
    """Apply the tree changes `ops` to `tree`, in order; the addresses whose
    attributes changed and that it does not hold, for the caller to read.
    `read`, the leaves of a tree just read: it may hold some of these changes
    already, and a leaf it has at the new address of a renaming was renamed
    before. `renamed` receives the pairs (old, new)."""
    unknown = []
    for op in ops:
        if op[0] == "rename":
            _, old, new = op
            for a in [a for a in tree.leaves if _under(a, old)]:
                to = new + a[len(old):]
                if read is not None and to in tree.leaves:
                    continue
                tree.leaves[to] = replace(tree.leaves.pop(a), address=to)
                if renamed is not None:
                    renamed.append((a, to))
        elif op[0] == "attributes":
            leaf = op[2].leaves.get(op[1])
            if op[1] in tree.leaves and leaf is not None:
                tree.leaves[op[1]] = leaf
                tree.warnings.extend(op[2].warnings)
            elif op[1] not in tree.leaves:
                unknown.append(op[1])       # a leaf this session does not hold
        else:
            for a in [a for a in tree.leaves if _under(a, op[1])]:
                del tree.leaves[a]
            if op[0] == "node":
                tree.leaves.update(op[2].leaves)
                tree.warnings.extend(op[2].warnings)
    return unknown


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
        ("received", "echoes", "unknown", "replaced", "applied", "sent", "packets", "held", "pulses_dropped",
         "mistyped", "calls", "calls_dropped"), 0))
    _in: dict = field(default_factory=dict)         # address -> args, last received
    _pulses_in: list = field(default_factory=list)  # addresses of the pulses received, every one
    functions: set = field(default_factory=set)     # functions of the tree whose calls can be listened to
    _silent: set = field(default_factory=set)       # the others, and what is written and never read: no LISTEN
    _calls_in: list = field(default_factory=list)   # (address, args, time) of the calls received, every one
    _moving: set = field(default_factory=set)       # new addresses of functions renamed in the frame
    _tree_ops: list = field(default_factory=list)   # ("node", path, Tree) or ("remove", path)
    _added: set = field(default_factory=set)        # leaves added by the tree changes waiting
    _attrs: dict = field(default_factory=dict)      # paths whose attributes changed, read at flush_in()
    _echoes: dict = field(default_factory=dict)     # message bytes sent -> deadlines of the echoes expected
    _echo_at: dict = field(default_factory=dict)    # address -> the messages sent to it whose echo is expected
    _mistyped: set = field(default_factory=set)     # addresses whose value of another type was said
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
    listen_batch: int = LISTEN_BATCH
    listening: object = "all"           # "all", "none", or the addresses to listen to
    _to_listen: collections.deque = field(default_factory=collections.deque)    # addresses to LISTEN to
    _to_ignore: dict = field(default_factory=dict)  # addresses to IGNORE, in order (the values unused)
    _budget: int = LISTEN_BATCH                     # LISTEN and IGNORE that may still go in this frame
    _backlog: int = 0                               # frames waiting for the WebSocket, as last counted
    _etag: str | None = None                        # ETag of the tree held, from the last reading of it
    _tree_readings: int = 0                         # readings of the tree under way
    _since: list | None = field(default_factory=list)   # tree changes since the first of them; None: too many
    _to_confirm: bool = False                       # connected, the tree is to be read once more
    _confirming: bool = False                       # that reading is under way
    _changes: dict = field(default_factory=dict)    # paths to read, in the order announced
    _changing: str | None = None                    # the path being read
    _listened: set = field(default_factory=set)     # addresses LISTEN was sent for on this connection
    _left_out: set = field(default_factory=set)     # under "all", the addresses ignore() left out
    read_after_listen: bool = False     # read each value again behind its LISTEN
    listen_read_probe: float = LISTEN_READ_PROBE
    listen_read_timeout: float = LISTEN_READ_TIMEOUT
    listen_reads_http: int = LISTEN_READS_HTTP
    listen_reads_ws: int = LISTEN_READS_WS
    listen_reads_each: int = LISTEN_READS_EACH
    _now: float = 0.0                               # the last time the host gave
    _lr_mode: str = "unknown"                       # how the device answers: unknown, ws or http
    # address -> when its reading went on the WebSocket, oldest first: a time, or a list of them when
    # several wait (a time, a float, is no object the garbage collector tracks: 342,992 lists were
    # enough to start one more full collection)
    _lr_waiting: dict = field(default_factory=dict)
    _lr_http: dict = field(default_factory=dict)        # address -> time asked, to read over HTTP, in order
    _lr_reading: dict = field(default_factory=dict)     # address -> time asked, read over HTTP now
    _lr_held: collections.deque = field(default_factory=collections.deque)  # readings not asked yet, in order
    _lr_value_at: dict = field(default_factory=dict)    # address -> when a value came while it was read
    # the leaves read together, as keys in the order of their LISTEN
    _lr_group: dict = field(default_factory=dict)       # listened to, their reading not asked yet
    _lr_getting: dict = field(default_factory=dict)     # their container is about to be read, or is
    _lr_values: dict = field(default_factory=dict)      # address -> VALUE read, applied at flush_in()
    _lr_path: str | None = None                         # the container of _lr_getting
    _lr_tries: int = 0                                  # readings of it that failed
    _lr_last: str | None = None                         # the last leaf listened to that has a value
    _lr_barrier: str | None = None                      # the leaf whose answer says every LISTEN is applied
    _lr_get_at: float | None = None                     # or when to read it without such an answer
    _wrote: dict = field(default_factory=dict)          # address -> time of our last write sent
    _lr_answers: dict = field(default_factory=dict)     # address -> (values, time asked), applied at flush_in()
    _heard: bool = False                # the device answered in this attempt
    _holds: int = 0                     # the host's own work on a reply of this attempt, under way
    _announced: tuple | None = None     # (host, port) announced during this attempt, for the next one

    def __post_init__(self):
        if self.listening not in ("all", "none"):
            if isinstance(self.listening, str):
                raise ValueError('listening is "all", "none" or addresses')
            self.listening = set(self.listening)
        elif self.listening == "none":
            self.listening = set()

    # -- control -------------------------------------------------------------

    def connect(self, host: str, port: int, now: float) -> list:
        """Start on a host found by discovery or typed by the user."""
        self.host, self.port = host, int(port)
        self.retry_delay = 0.0
        return self._start(now)

    def disconnect(self) -> list:
        actions = [CloseWs()] if self.ws_open or self.state == "opening" else []
        self.state, self.deadline, self.retry_at, self.ws_open = "idle", None, None, False
        self._holds, self._announced = 0, None
        return actions + [Status("idle", "disconnected")]

    def announced(self, host: str, port: int, now: float) -> list:
        """Discovery (re)announced the device this session targets: a pending
        retry is replaced by a new attempt at once, on the announced address.
        Nothing happens while connected or idle, nor during an attempt already
        under way to the same address: discovery often announces in bursts,
        and each announcement would otherwise restart the attempt. An attempt
        to another address is replaced, unless the device has answered in it:
        a device announces itself once per interface, and a new attempt would
        drop the reading under way. That address is then kept for the next
        attempt, if this one fails. Without announcements (address typed by
        hand) only the retry delay applies."""
        if self.state in ("idle", "connected"):
            return []
        if self.state in ("fetching", "opening") and (host, int(port)) == (self.host, self.port):
            return []
        if self.state in ("fetching", "opening") and self._heard:
            self._announced = (host, int(port))
            return [Log(f"device announced at {host}:{port} during a reading from "
                        f"{self.host}:{self.port}: kept for the next attempt")]
        actions = [CloseWs()] if self.state == "opening" or self.ws_open else []
        self.ws_open = False
        self.host, self.port = host, int(port)
        return actions + [Log(f"device announced at {host}:{port}: retry now")] + self._start(now)

    def refresh(self, now: float) -> list:
        """Read the tree again, for servers that do not send PATH_ADDED."""
        if self.host is None:
            return [Log("refresh: no device")]
        return [self._read_tree()]

    def progress(self, now: float, attempt: int | None = None) -> None:
        """The host received something of the step under way, or finished
        with it, at `now`: the step has its whole timeout again. `attempt`,
        when given, is that of the reading: one of an earlier attempt counts
        for nothing."""
        if attempt is not None and attempt != self.attempt:
            return
        if self.state in ("fetching", "opening") and self.deadline is not None:
            self._heard = True
            self.deadline = max(self.deadline, now + self.timeout)

    def hold(self, now: float, attempt: int | None = None) -> int | None:
        """The host has a reply of the device and works on it (decoding): the
        step does not time out until release(). Returns what to give
        release(), None when no step waits or when the reply is of an
        earlier `attempt`."""
        if attempt is not None and attempt != self.attempt:
            return None
        if self.state not in ("fetching", "opening") or self.deadline is None:
            return None
        self._heard = True
        self._holds += 1
        return self.attempt

    def release(self, held: int | None, now: float) -> None:
        """The host's work on that reply is done, at `now`: once none is under
        way, the step has its whole timeout again."""
        if held is None or held != self.attempt or self._holds == 0:
            return
        self._holds -= 1
        if self._holds == 0 and self.state in ("fetching", "opening") and self.deadline is not None:
            self.deadline = max(self.deadline, now + self.timeout)

    def tick(self, now: float) -> list:
        self._now = now
        if self.state in ("fetching", "opening") and self.deadline is not None and now >= self.deadline \
                and not self._holds:
            return self._fail(f"{self.state}: nothing from the device for {self.timeout:g} s", now)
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
        return actions + self._listen_reads_due(now) + self._lr_get()

    # -- HTTP ----------------------------------------------------------------

    def on_fetch(self, purpose: str, ok: bool, body, now: float, path: str = "/",
                 attempt: int | None = None, etag: str | None = None) -> list:
        if attempt is not None and attempt != self.attempt:
            return [Log(f"ignored a reply to an earlier attempt ({purpose})")]
        if self.state == "idle":
            return []
        if ok and self.state in ("fetching", "opening"):
            self._heard = True
        if purpose == "values":
            return self._lr_got(ok, body, now)
        confirming = False
        if purpose == "tree":
            self._tree_readings = max(0, self._tree_readings - 1)
            confirming, self._confirming = self._confirming, False
        if not ok:
            if confirming:
                return self._not_confirmed(body)
            if purpose == "value":
                return self._read_again(path, now, f"failed: {body}")
            if purpose == "listened":
                self._lr_reading.pop(path, None)
                return [Log(f"reading {path} after LISTEN failed: {body}")] + self._listen_reads_http()
            if purpose == "node":
                if body == "HTTP 404":          # gone since it was announced
                    return self._queue_tree(("remove", path)) + self._read_done(path)
                return [Log(f"reading {path} failed: {body}")] + self._read_done(path)
            return self._fail(f"reading {purpose} failed: {body}", now)
        if body is NOT_MODIFIED:
            if purpose != "tree" or self._etag is None:
                return self._fail(f"reading {purpose}: 304 for a tree this session does not hold", now)
            return self._tree_read([], now)
        if body is SAME_LEAVES:
            # the tree held, with its values and their tag, and what was announced since
            return []
        try:
            doc = json.loads(body) if isinstance(body, (str, bytes)) else body
        except ValueError as e:
            if confirming:
                return self._not_confirmed(f"invalid JSON ({e})")
            return self._fail(f"{purpose}: invalid JSON ({e})", now)
        if purpose == "value":
            return self._settled(path, doc, now)
        if purpose == "listened":
            asked = self._lr_reading.pop(path, None)
            if asked is not None and isinstance(doc, dict):
                self._listen_read_answered(path, doc, asked)
            return self._listen_reads_http()
        if purpose == "host_info":
            if self.state != "fetching":
                return []
            self.info = parse_host_info(doc)
            self.deadline = now + self.timeout
            return [self._read_tree(self._etag)]
        if purpose == "tree":
            return self._tree_read(self._tree_got(parse_tree(doc), etag, confirming), now)
        if purpose == "node":
            return self._queue_tree(("node", path, parse_tree(doc))) + self._read_done(path)
        return [Log(f"unknown fetch purpose {purpose!r}")]

    def confirming(self, attempt: int) -> bool:
        """Whether the next tree read, in that attempt, is the one asked once
        connected: the host gives SAME_LEAVES to on_fetch() if same_leaves()
        says so."""
        return self._confirming and attempt == self.attempt

    def _confirm(self) -> list:
        """The tree read once more, when no LISTEN waits: decoding a large one
        meanwhile would slow each of them. If a reading after LISTEN is asked,
        once the device answered it, or did not in time: a device may open the
        WebSocket before it counts the client among those it announces to."""
        if not self._to_confirm or self._to_listen or self._backlog >= self.listen_batch \
                or self._lr_mode == "unknown" and self._lr_waiting:
            return []
        self._to_confirm, self._confirming = False, True
        return [self._read_tree(self._etag)]

    @staticmethod
    def _not_confirmed(why) -> list:
        return [Log(f"reading the tree again once connected failed: {why}; what the device published or "
                    "removed while this client connected may be missing")]

    def _read_tree(self, etag=None) -> Fetch:
        """A reading of the tree; the tree changes received until its reply
        are kept, with those of this frame not applied yet."""
        if not self._tree_readings:
            self._since = list(self._tree_ops)
        self._tree_readings += 1
        return Fetch("tree", self.host, self.port, attempt=self.attempt, etag=etag)

    def _tree_got(self, tree: Tree, etag, confirming: bool) -> list:
        """A tree read. The changes received since it was asked may be newer
        than it, or in it already: applied to what the session holds first,
        then played over it."""
        actions = self._flush_tree() if self._tree_ops or self._tree_overflow else []
        if self._since is None:
            # too many changes to play again: this tree may undo some of them
            return actions + ([] if self._tree_readings else [self._read_tree()])
        if self._since:
            read = dict(tree.leaves)
            _play(tree, self._since, read)
            for a, leaf in tree.leaves.items():
                if a in read and leaf is not read[a] and _alike(leaf, read[a]):
                    tree.leaves[a] = read[a]        # its value is the newer one
            if len(read) != len(tree.leaves) or any(read.get(a) is not leaf for a, leaf in tree.leaves.items()):
                etag = None                         # no longer the tree of that tag
        self._etag = etag
        if confirming and len(tree.leaves) == len(self.tree.leaves) \
                and all((held := self.tree.leaves.get(a)) is not None and _alike(leaf, held)
                        for a, leaf in tree.leaves.items()):
            self.tree = tree                        # its values alone moved: LISTEN and what follows it give them
            return actions
        return actions + self._apply_tree(tree)

    def _to_read(self, path) -> list:
        """A path to read at the next frame, unless one waiting covers it."""
        path = "/" + path.strip("/") if path.strip("/") else "/"
        if any(_under(path, p) for p in self._changes):
            return []
        for p in [p for p in self._changes if _under(p, path)]:
            del self._changes[p]
        self._changes[path] = None
        return []

    def _next_read(self) -> list:
        if self._changing is not None or not self._changes or self.state != "connected":
            return []
        self._changing = next(iter(self._changes))
        del self._changes[self._changing]
        return [Fetch("node", self.host, self.port, self._changing, attempt=self.attempt)]

    def _read_done(self, path) -> list:
        if path != self._changing:
            return []
        self._changing = None
        return self._next_read()

    def _tree_read(self, actions, now) -> list:
        if self.state == "fetching":
            self.state, self.deadline = "opening", now + self.timeout
            port = self.info.ws_port if self.info and self.info.ws_port else self.port
            actions += [OpenWs(self.host, port), Status("opening", f"WebSocket {self.host}:{port}")]
        return actions

    # -- WebSocket -----------------------------------------------------------

    def on_ws_open(self, now: float) -> list:
        if self.state != "opening":
            # a WebSocket DAT left active reconnects by itself: close it, the
            # session reopens it in its own attempt
            self.ws_open = False
            return [CloseWs(), Log("WebSocket opened outside a connection attempt; closed")]
        self.ws_open = True
        self._now = now
        self.state, self.deadline, self.retry_delay = "connected", None, 0.0
        self._lr_clear()
        actions = []
        if self.client_name and self.info is not None:
            if self.info.supports("CLIENT_NAME"):
                actions.append(SendText(client_name(self.client_name)))
            elif self.info.supports("PRISM_CONNECTIONS"):
                actions.append(SendText(prism_name(self.client_name)))
        actions += self._declare_udp()
        self._to_listen = collections.deque(a for a in sorted(self.functions.union(self.specs) if self.functions
                                                              else self.specs) if self._listenable(a))
        self._listened, self._to_ignore = set(), {}
        self._budget, self._backlog = self.listen_batch, 0
        self._to_confirm = True
        actions += self._listens()
        self._backlog = 0           # what has just gone: a batch at most
        actions += self._confirm()
        return actions + [Status("connected", self._summary())]

    def on_ws_close(self, now: float, why: str = "") -> list:
        """The connection is lost: the WebSocket is deactivated at once, so that
        it does not reconnect by itself before the session's next attempt.
        `why`, when given, says who closed it and why; the status says it."""
        was_open, self.ws_open = self.ws_open, False
        if self.state in ("connected", "opening"):
            said = "WebSocket closed" if was_open else "WebSocket did not open"
            return [CloseWs()] + self._fail(f"{said}: {why}" if why and was_open else said, now, close=False)
        return []

    def on_ws_text(self, text: str, now: float) -> list:
        self._now = now
        cmd = parse_command(text)
        if cmd.kind == "UNKNOWN" and self._lr_answer(cmd.raw):
            # the place it frees goes to the next reading held, at once
            return self._lr_get() + self._lr_release()
        if cmd.kind == "PATH_ADDED":
            if cmd.node is not None:
                return self._queue_tree(("node", cmd.path, parse_tree(cmd.node)))
            return self._to_read(cmd.path)
        if cmd.kind == "PATH_REMOVED":
            return self._queue_tree(("remove", cmd.path))
        if cmd.kind == "PATH_CHANGED":
            return self._to_read(cmd.path or "/")
        if cmd.kind == "PATH_RENAMED":
            if not all(isinstance(p, str) and p.startswith("/") and p.strip("/") for p in (cmd.old, cmd.new)):
                return [Log(f"ignored PATH_RENAMED without OLD and NEW: {str(cmd.raw)[:120]}")]
            old, new = "/" + cmd.old.strip("/"), "/" + cmd.new.strip("/")
            self._added.update(new + a[len(old):] for a in self.specs if _under(a, old))
            self._moving.update(new + a[len(old):] for a in self.functions if _under(a, old))
            return self._queue_tree(("rename", old, new))
        if cmd.kind == "ATTRIBUTES_CHANGED" and cmd.path:
            if "TYPE" in cmd.node:
                # the node itself: applied at the frame start, in its order among the tree changes
                return self._queue_tree(("attributes", "/" + cmd.path.strip("/"), parse_tree(cmd.node)))
            # some attributes only: the node is read through the queue, unless a removal
            # of the frame takes the path away
            self._attrs[cmd.path] = None
            return []
        return [Log(f"ignored WebSocket text: {str(cmd.raw)[:120]}")]

    def on_ws_binary(self, data: bytes, now: float) -> list:
        """Decode a frame and keep its values until flush_in(): a newer value
        replaces the one waiting for the same address. Only known leaves are
        kept, so what waits never outnumbers them; unknown addresses are
        rejected and counted. The echo of a message this session sent is
        dropped before decoding; a value for an address ends the wait for the
        echoes of what was written to it."""
        data = bytes(data)
        deadlines = self._echoes.get(data)
        if deadlines is not None:
            while deadlines and deadlines[0] < now:
                deadlines.pop(0)            # sent too long ago: its echo is no longer expected
            if deadlines:
                deadlines.pop(0)            # one message sent, one echo dropped
                if not deadlines:
                    self._echo_over(data)
                self.stats["echoes"] += 1
                return []
            self._echo_over(data)
        try:
            messages = decode_packet(data)
        except OscError as e:
            return [Log(f"undecodable OSC frame: {e}")]
        dropped = 0
        for m in messages:
            self.stats["received"] += 1
            if m.address in self._moving or m.address in self.functions and self._listenable(m.address):
                # an event, as a pulse
                if len(self._calls_in) >= MAX_CALLS:
                    self.stats["calls_dropped"] += 1
                    dropped += 1
                else:
                    self._calls_in.append((m.address, tuple(a for a in m.args if a is not IMPULSE), now))
                continue
            if m.address in self._echo_at:
                # a value of the device: what comes next for this address is no echo of an earlier write
                for packet in self._echo_at.pop(m.address):
                    self._echoes.pop(packet, None)
            if m.address in self._lr_waiting or m.address in self._lr_http or m.address in self._lr_reading:
                self._lr_value_at[m.address] = now      # newer than a reading of it asked before
            # listened to, and its value known: no reading of it is needed, and one under way is older
            self._lr_group.pop(m.address, None)
            self._lr_getting.pop(m.address, None)
            self._lr_values.pop(m.address, None)
            if m.address not in self.specs and m.address not in self._added:
                self.stats["unknown"] += 1
                continue
            spec = self.specs.get(m.address)
            if spec is not None and spec.style == "Pulse":
                # an event, not a state: never replaced by the next one
                if len(self._pulses_in) >= self.max_pending:
                    self.stats["pulses_dropped"] += 1
                else:
                    self._pulses_in.append(m.address)
                continue
            if m.address in self._in:
                self.stats["replaced"] += 1
            self._in[m.address] = m.args
        return [Log(f"{dropped} calls dropped: {MAX_CALLS} wait for the next frame")] if dropped else []

    def _echo_over(self, packet: bytes) -> None:
        """No echo of `packet`, a message this session sent, is expected any more."""
        del self._echoes[packet]
        address = packet[:packet.index(b"\0")].decode("utf-8")
        waiting = self._echo_at.get(address)
        if waiting is not None:
            waiting.discard(packet)
            if not waiting:
                del self._echo_at[address]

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

    def _flush_tree(self) -> list:
        """The tree changes received since the last call, as one rebuild."""
        actions = []
        attrs, self._attrs = list(self._attrs), {}
        removed = [op[1].rstrip("/") for op in self._tree_ops if op[0] == "remove"]
        attrs = [p for p in attrs if not any(p == r or p.startswith(r + "/") for r in removed)]
        if self._tree_overflow:
            self._tree_overflow, self._tree_ops = False, []
            actions += [Log(f"more than {self.max_pending} tree changes in one frame: reading the tree"),
                        self._read_tree()]
        elif self._tree_ops:
            ops, self._tree_ops = self._tree_ops, []
            tree = Tree(dict(self.tree.leaves), list(self.tree.containers))
            renamed = []
            attrs += [p for p in _play(tree, ops, renamed=renamed) if not any(_under(p, r or "/") for r in removed)]
            actions += self._apply_tree(tree, renamed)
        for p in attrs:
            self._to_read(p)
        return actions

    def flush_in(self, now: float) -> list:
        """Once per frame: the tree changes received since the last call as one
        rebuild, then the last value of each address, then every pulse
        received, in order (Pulsed), and every call (Called)."""
        actions = self._flush_tree() + self._next_read()
        self._added, self._moving = set(), set()
        if self._lr_answers or self._lr_values:
            self._lr_take()
        if self._in:
            pending, self._in = self._in, {}
            updates = []
            for address, args in pending.items():
                spec = self.specs.get(address)
                if spec is None or spec.style == "Pulse" or len(args) != spec.size:
                    continue
                if not fits(spec, args):
                    actions += self._unfit(spec, args)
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
        if self._pulses_in:
            pulses, self._pulses_in = self._pulses_in, []
            actions.append(Pulsed(tuple(a for a in pulses if a in self.specs)))
        if self._calls_in:
            calls, self._calls_in = self._calls_in, []
            self.stats["calls"] += len(calls)
            actions.append(Called(tuple(calls)))
        return actions

    # -- user ----------------------------------------------------------------

    def wants(self, address: str) -> bool:
        """Whether the host wants the values of `address`."""
        if self.listening == "all":
            return address not in self._left_out
        return address in self.listening

    def _calls_told(self) -> bool:
        """Whether the device sends the calls of its functions."""
        return self.info is not None and self.info.supports("LISTEN_CALLS")

    def _listenable(self, address: str) -> bool:
        """Whether a LISTEN may go for `address`: a leaf the host wants, and
        for a function only where the device says that it is listened to."""
        if not self.wants(address):
            return False
        if address in self.functions:
            return self._calls_told()
        return address in self.specs and address not in self._silent

    def listen(self, addresses) -> list:
        """Listen to these addresses too: now if connected and they exist,
        when they appear otherwise."""
        for a in addresses:
            if self.listening == "all":
                self._left_out.discard(a)
            else:
                self.listening.add(a)
            if a in self._to_ignore:            # its IGNORE has not left: the device still listens
                del self._to_ignore[a]
                self._listened.add(a)
            elif self.ws_open and a not in self._listened:
                self._to_listen.append(a)
        return self._listens()

    def ignore(self, addresses) -> list:
        """Stop listening to these addresses: IGNORE goes in batches, as LISTEN."""
        for a in addresses:
            if self.listening == "all":
                self._left_out.add(a)
            else:
                self.listening.discard(a)
            if a in self._listened:
                self._listened.discard(a)
                if self.ws_open:
                    self._to_ignore[a] = None
        return self._listens()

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
        try:
            packet = prepare_write(spec, list(values), self.repeats, self.wants(address))
        except ValueError as e:                 # outside its OSC type (D-0126): said, never sent
            return [Log(f"refused {address}: {e}")]
        if isinstance(packet, Refusal):
            return [Log(f"refused {address}: {packet.reason}")]
        if packet is None:
            return []
        # a later change of the same address in the frame replaces this one; pulses all go
        key = (address, len(self._out)) if spec.style == "Pulse" else address
        self._out.pop(key, None)
        self._out[key] = packet
        return []

    def is_function(self, address: str) -> bool:
        """Whether the device publishes a function there (Leaf.function)."""
        leaf = self.tree.leaves.get(address)
        return leaf is not None and leaf.function

    def call(self, address: str, args=()) -> list:
        """Call a function of the device: each call leaves at the next
        flush_out(), in order, neither replaced by the next one nor taken for
        a repeat of the last (encode_call() for its arguments)."""
        leaf = self.tree.leaves.get(address)
        if leaf is None:
            return [Log(f"no function at {address}")]
        if not leaf.function:
            return [Log(f"refused {address}: not a function (ACCESS 2, no VALUE)")]
        try:
            packet = encode_call(leaf, self.specs.get(address), args)
        except (ValueError, TypeError, OverflowError) as e:
            return [Log(f"refused {address}: {e}")]
        if isinstance(packet, Refusal):
            return [Log(f"refused {address}: {packet.reason}")]
        self._out[(address, len(self._out))] = packet       # keyed as a pulse is
        return []

    def flush_out(self, now: float, backlog: int = 0) -> list:
        """Once per frame: a batch of LISTEN if any is waiting and fewer than
        LISTEN_ROOM frames wait for the WebSocket (`backlog`, as the host
        counts them), then the user changes held since the last call, as one
        bundle on the WebSocket, or as bundles under 1400 bytes over UDP. A
        single change goes as a plain message."""
        self._now = now
        self._budget, self._backlog = self.listen_batch, backlog
        listens = self._listens() + self._confirm()
        if not self._out:
            return listens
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
            return listens + [Log(f"cannot send {len(packets)} values: no WebSocket streaming and no UDP OSC port")]
        self.stats["sent"] += len(packets)
        self.stats["packets"] += len(out)
        if len(self._echoes) + len(packets) > MAX_ECHOES:
            self._echoes = {p: d for p, d in self._echoes.items() if d[-1] >= now}
            if len(self._echoes) + len(packets) > MAX_ECHOES:
                self._echoes = {}   # still too many: stop expecting them
            self._echo_at = {a: left for a, waiting in self._echo_at.items()
                             if (left := {p for p in waiting if p in self._echoes})}
        deadline = now + self.echo_timeout
        for key, p in sent.items():
            if isinstance(key, tuple) and key[0] in self.functions and self._calls_told():
                continue                # it does not come back: the same bytes are the call of another
            if not isinstance(key, tuple):          # a pulse is no value: nothing received ends the wait for its echo
                waiting = self._echo_at.setdefault(key, set())
                for late in [q for q in waiting if self._echoes[q][-1] < now]:
                    waiting.discard(late)           # sent too long ago: its echo is no longer expected
                    del self._echoes[late]
                waiting.add(p)
            expected = self._echoes.setdefault(p, [])
            while expected and expected[0] < now:
                expected.pop(0)         # sent too long ago: one call repeated for long, never answered, would pile up
            expected.append(deadline)
        for key, p in sent.items():
            if not isinstance(key, tuple):          # pulses are keyed (address, n): never crossed
                self._sent[key] = (now, p)
                self._wrote[key] = now
                self._lr_getting.pop(key, None)     # newer than the reading of its container
                self._lr_values.pop(key, None)
                self._touched[key] = now
                self._reads.pop(key, None)
        return listens + out

    def _listens(self) -> list:
        """The next IGNORE, then LISTEN, within what this frame may still send
        (`_budget`) and while fewer than LISTEN_ROOM frames wait."""
        if not self.ws_open or self._backlog >= LISTEN_ROOM:
            return []
        out = self._lr_release()        # they take no LISTEN of the budget
        while self._to_ignore and self._budget > 0:
            address = next(iter(self._to_ignore))
            del self._to_ignore[address]
            self._budget -= 1
            out.append(SendText(ignore(address)))
        while self._to_listen and self._budget > 0:
            address = self._to_listen.popleft()
            if address not in self._listened and self._listenable(address):
                self._listened.add(address)
                self._budget -= 1
                out.append(SendText(listen(address)))
                out += self._read_after(address)
        out += self._lr_close()
        self._backlog += len(out)
        return out

    # -- reading after LISTEN ------------------------------------------------

    def _lr_clear(self) -> None:
        self._lr_mode = "unknown"
        self._lr_answers = {}
        self._lr_waiting, self._lr_http, self._lr_reading, self._lr_value_at = {}, {}, {}, {}
        self._lr_held = collections.deque()
        self._lr_group, self._lr_getting, self._lr_values = {}, {}, {}
        self._lr_path = self._lr_last = self._lr_barrier = self._lr_get_at = None
        self._lr_tries = 0

    def listen_reads_left(self) -> int:
        """Values read after LISTEN still to come, or to apply."""
        return len(self._lr_waiting) + len(self._lr_held) + len(self._lr_http) + len(self._lr_reading) \
            + len(self._lr_answers) + len(self._lr_group) + len(self._lr_getting) + len(self._lr_values)

    def _read_after(self, address) -> list:
        """The reading that follows the LISTEN of `address`, if it has a value."""
        spec = self.specs.get(address)          # None: a function whose arguments make no parameter
        if not self.read_after_listen or spec is None or spec.style == "Pulse" or spec.access == ACCESS_SET:
            return []
        self._lr_last = address
        # the first is read alone whatever follows: its answer, or its silence, says where the device answers
        if (self._lr_mode != "unknown" or self._lr_waiting) \
                and (self._lr_group or len(self._to_listen) >= self.listen_reads_each):
            self._lr_group[address] = None
            return []
        return self._read_alone(address)

    def _read_alone(self, address) -> list:
        """One reading of `address`, on the WebSocket, now or when an answer
        frees a place, or over HTTP if the device answers there."""
        if self._lr_mode == "http":
            self._lr_http.pop(address, None)
            self._lr_http[address] = self._now
            return self._listen_reads_http()
        if self._lr_held or len(self._lr_waiting) >= self.listen_reads_ws:
            self._lr_held.append(address)
            return []
        self._lr_wait(address, self._now)
        return [SendText(quote(address, safe="/") + "?VALUE&FULL_PATH")]

    def _lr_close(self) -> list:
        """Every LISTEN has gone: what asks for the leaves read together."""
        if self._to_listen or not self._lr_group or self._lr_path is not None:
            return []
        group = self._lr_group      # counted by listen_reads_left(), from any thread, until it is in another
        first, last = min(group).split("/")[:-1], max(group).split("/")[:-1]
        shared = 0
        while shared < min(len(first), len(last)) and first[shared] == last[shared]:
            shared += 1
        path = "/".join(first[:shared]) or "/"
        below = len(self.specs) if path == "/" else sum(1 for a in self.specs if a.startswith(path + "/"))
        if len(group) <= self.listen_reads_each or len(group) * LISTEN_READS_SHARE < below:
            alone = [a for address in group for a in self._read_alone(address)]
            self._lr_group = {}
            return alone
        self._lr_getting, self._lr_path, self._lr_tries = group, path, 0
        self._lr_group = {}
        if self._lr_mode == "http":
            self._lr_get_at = self._now + self.listen_read_probe
            return []
        self._lr_barrier = self._lr_last
        self._lr_wait(self._lr_barrier, self._now)      # whatever waits already: nothing may go between
        return [SendText(quote(self._lr_barrier, safe="/") + "?VALUE&FULL_PATH")]

    def _lr_get(self) -> list:
        """The reading of the container, once the LISTEN are applied: the
        reading behind the last one was answered, or will not be."""
        if self.state != "connected":
            return []
        if self._lr_barrier is not None:
            if self._lr_barrier in self._lr_waiting:
                return []
            self._lr_barrier = None
            if self._lr_mode == "http":     # no answer to wait for: the time to apply them
                self._lr_get_at = self._now + self.listen_read_probe
                return []
        elif self._lr_get_at is None or self._now < self._lr_get_at:
            return []
        self._lr_get_at = None
        return [Fetch("values", self.host, self.port, self._lr_path, attempt=self.attempt,
                      etag=self._etag if self._lr_path == "/" else None)]

    def _lr_got(self, ok, body, now) -> list:
        """The container read: its values, for the leaves that got none since."""
        self._now = now
        if self._lr_path is None or self.state != "connected":
            return []
        values, why, path = {}, body, self._lr_path
        if ok and body is NOT_MODIFIED:
            # every value is the one of the tree held, which a leaf kept from before was not given
            values = {a: list(leaf.value) for a in self._lr_getting
                      if (leaf := self.tree.leaves.get(a)) is not None and leaf.value is not None}
        elif ok:
            try:
                doc = json.loads(body) if isinstance(body, (str, bytes)) else body
            except ValueError as e:
                ok, why = False, f"invalid JSON ({e})"
            else:
                values = {a: v for a, v in values_below(doc) if a in self._lr_getting}
        if not ok:
            self._lr_tries += 1
            if self._lr_tries < LISTEN_READS_TRIES:
                self._lr_get_at = now + self.listen_read_probe
                return [Log(f"reading {path} after LISTEN failed: {why}; asked again")]
            left = self._lr_getting
            alone = [a for address in left if address in self.specs for a in self._read_alone(address)]
            self._lr_getting, self._lr_path = {}, None
            return [Log(f"reading {path} after LISTEN failed: {why}; "
                        f"{len(left)} values read one by one")] + alone + self._lr_close()
        for address in values:
            self._lr_answers.pop(address, None)     # the reading behind the last LISTEN is older
        self._lr_values.update(values)
        self._lr_getting, self._lr_path = {}, None
        return self._lr_close()

    def _lr_release(self) -> list:
        """The readings held back, in order, while fewer than listen_reads_ws
        wait for their answer on the WebSocket; over HTTP if the device
        answers there."""
        out = []
        while self._lr_held and len(self._lr_waiting) < self.listen_reads_ws:
            address = self._lr_held.popleft()
            if address not in self.specs or address not in self._listened:
                continue                # gone, or ignored since its LISTEN
            if self._lr_mode == "http":
                self._lr_http.pop(address, None)
                self._lr_http[address] = self._now
                continue
            self._lr_wait(address, self._now)
            out.append(SendText(quote(address, safe="/") + "?VALUE&FULL_PATH"))
        return out

    def _lr_wait(self, address, asked) -> None:
        sent = self._lr_waiting.get(address)
        if sent is None:
            self._lr_waiting[address] = asked
        elif isinstance(sent, list):
            sent.append(asked)
        else:
            self._lr_waiting[address] = [sent, asked]

    def _lr_first(self, address) -> float:
        sent = self._lr_waiting[address]
        return sent[0] if isinstance(sent, list) else sent

    def _lr_pop(self, address) -> float | None:
        """The time of the oldest reading of `address` waiting, taken out."""
        sent = self._lr_waiting.get(address)
        if sent is None:
            return None
        if not isinstance(sent, list):
            del self._lr_waiting[address]
            return sent
        asked = sent.pop(0)
        if len(sent) == 1:
            self._lr_waiting[address] = sent[0]
        return asked

    def _lr_answer(self, doc) -> bool:
        """Whether `doc` answers a reading after LISTEN; if so, it is taken."""
        if not isinstance(doc, dict) or not isinstance(doc.get("FULL_PATH"), str) \
                or not set(doc) <= {"FULL_PATH", "VALUE"}:
            return False
        if not (self._lr_waiting or self._lr_http or self._lr_reading or self._lr_held or self._lr_mode != "unknown"):
            return False                # this session asked nothing of the kind
        address = doc["FULL_PATH"]
        if self._lr_mode != "ws":
            # the device answers on the WebSocket: what waits for HTTP waits for its answer again
            self._lr_mode = "ws"
            if self._lr_http:
                for a, asked in self._lr_http.items():
                    self._lr_wait(a, asked)
                self._lr_http = {}
                # oldest first again, as the scan for late readings expects
                self._lr_waiting = dict(sorted(self._lr_waiting.items(), key=lambda item: self._lr_first(item[0])))
        asked = self._lr_pop(address)
        if asked is None:
            return True                 # asked again over HTTP meanwhile, or not asked
        self._listen_read_answered(address, doc, asked)
        return True

    def _listen_read_answered(self, address, doc, asked) -> None:
        overtaken = self._lr_value_at.get(address, -1.0) >= asked
        if address not in self._lr_waiting and address not in self._lr_http and address not in self._lr_reading:
            self._lr_value_at.pop(address, None)
        if overtaken or "VALUE" not in doc:
            return                      # a newer value came first; or the leaf has none
        spec = self.specs.get(address)
        if spec is None or address in self._in or not self.wants(address):
            return                      # gone, not wanted, or a newer value waits
        args = per_value(spec.typetags, doc["VALUE"])
        if args is not None and len(args) == spec.size:
            self._lr_answers[address] = (list(args), asked)

    def _lr_take(self) -> None:
        """At flush_in(), the answers to apply: not one a write of ours since
        its reading makes older, queued in this frame or sent."""
        answers, self._lr_answers = self._lr_answers, {}
        for address, (args, asked) in answers.items():
            if address in self._in or address in self._out or self._wrote.get(address, -1.0) >= asked:
                continue
            self._in[address] = args
        for _ in range(min(len(self._lr_values), self.listen_batch)):
            address, raw = self._lr_values.popitem()    # from the end: from the start, each would walk the ones gone
            spec = self.specs.get(address)
            if spec is None or address in self._in or address in self._out or not self.wants(address):
                continue
            args = per_value(spec.typetags, raw)
            if args is not None and len(args) == spec.size:
                self._in[address] = list(args)

    def _listen_reads_due(self, now) -> list:
        """The readings the device left unanswered on the WebSocket, asked over HTTP."""
        if not self._lr_waiting:
            return self._listen_reads_http()
        if self._lr_mode == "unknown":
            if self._lr_first(next(iter(self._lr_waiting))) + self.listen_read_probe <= now:
                self._lr_mode = "http"
                late = {a: self._lr_first(a) for a in self._lr_waiting}
                self._lr_waiting = {}
                self._lr_http.update(late)
                return [Log(f"the device answers no reading on the WebSocket within {self.listen_read_probe:g} s: "
                            "values read after LISTEN over HTTP")] + self._listen_reads_http()
            return []
        late = []
        for address in self._lr_waiting:        # oldest first: the scan stops at the first in time
            if self._lr_first(address) + self.listen_read_timeout > now:
                break
            late.append(address)
        for address in late:
            asked = self._lr_first(address)
            del self._lr_waiting[address]
            if address not in self._lr_reading:
                self._lr_http[address] = asked
        return self._listen_reads_http()

    def _listen_reads_http(self) -> list:
        out = []
        while self._lr_http and len(self._lr_reading) < self.listen_reads_http and self.state == "connected":
            address = next(iter(self._lr_http))
            asked = self._lr_http.pop(address)
            if address not in self.specs:
                continue
            self._lr_reading[address] = asked
            out.append(Fetch("listened", self.host, self.port, address, "VALUE", self.attempt))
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
        elif self._encoded(spec, args) != write:
            self._settle[address] = now + self.settle_delay

    @staticmethod
    def _encoded(spec, args):
        """A value received as the leaf would send it; None if it could not
        send it (D-0126): it differs from any write."""
        try:
            return encode_write(spec, list(args))
        except ValueError:
            return None

    def _unfit(self, spec, args) -> list:
        """A value of the device that does not suit its leaf: counted, never
        applied, and said the first time for that address."""
        self.stats["mistyped"] += 1
        if spec.address in self._mistyped:
            return []
        self._mistyped.add(spec.address)
        return [Log(f"ignored a value of {spec.address}: {tuple(args)!r} does not suit its type {spec.typetags!r} "
                    "(said once for this address)")]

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
        if value is None or args is None or len(args) != spec.size or not fits(spec, args):
            return [Log(f"reading {path}: the device gives no VALUE of {spec.size} value(s) of type "
                        f"{spec.typetags!r} ({value!r}): "
                        "a write that crossed one of the device may leave the two apart")]
        note_incoming(spec, args, self.repeats)
        return [SetValues(((path, tuple(args)),))]

    def _queue_tree(self, op) -> list:
        if self._tree_readings and self._since is not None:
            if len(self._since) >= self.max_pending:
                self._since = None
            else:
                self._since.append(op)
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
        self._pulses_in, self._calls_in, self._moving = [], [], set()
        self._attrs, self._echoes, self._to_listen, self._listened = {}, {}, collections.deque(), set()
        self._echo_at, self._mistyped = {}, set()
        self._to_ignore = {}
        self._changes, self._changing = {}, None
        self._tree_readings, self._since, self._to_confirm, self._confirming = 0, [], False, False
        self._sent, self._touched, self._settle, self._settling, self._reads = {}, {}, {}, {}, {}
        self._gesture, self._held = {}, set()
        self._wrote = {}
        self._lr_clear()
        self._heard, self._holds, self._announced = False, 0, None
        self.state, self.deadline, self.retry_at = "fetching", now + self.timeout, None
        return [Fetch("host_info", self.host, self.port, "/", "HOST_INFO", self.attempt),
                Status("fetching", f"reading {self.host}:{self.port}")]

    def _fail(self, reason: str, now: float, close: bool = True) -> list:
        actions = [CloseWs()] if close and (self.ws_open or self.state == "opening") else []
        self.ws_open = self.ws_open and not close
        self.retry_delay = min(self.retry_max, self.retry_delay * 2 if self.retry_delay else self.retry_first)
        self.state, self.deadline, self.retry_at = "waiting", None, now + self.retry_delay
        self._holds = 0
        if self._announced is not None:     # announced during the attempt: the retry goes there
            (self.host, self.port), self._announced = self._announced, None
            reason += f"; retry at {self.host}:{self.port}, announced"
        return actions + [Status("waiting", f"{reason}; retry in {self.retry_delay:g} s")]

    def _apply_tree(self, tree: Tree, renamed=()) -> list:
        renamed = _composed(renamed)
        old = self.specs
        specs, skipped, warnings = specs_for(tree)
        collisions = self.names.assign(specs.values())
        self.tree, self.specs = tree, specs
        callable_before = self.functions
        functions = [leaf for leaf in tree.leaves.values() if leaf.access == ACCESS_SET and leaf.function]
        self.functions = {leaf.address for leaf in functions if leaf.listen_calls}
        self._silent = {leaf.address for leaf in functions if not leaf.listen_calls}
        paired = renamed
        added = tuple(sorted(a for a in specs if a not in old))
        removed = tuple(sorted(a for a in old if a not in specs))
        changed = tuple(sorted(a for a in specs if a in old and _shape(specs[a]) != _shape(old[a])))
        kept = tuple(sorted(a for a in specs if a in old and _shape(specs[a]) == _shape(old[a])))
        for a in removed + changed:
            self.repeats.forget(a)
        renamed = tuple((o, n) for o, n in renamed if o in old and n in specs)
        moved = {n for _, n in renamed}
        actions = [Rebuild(specs, self.names.rows(), added, changed, kept, removed,
                           tuple(skipped), tuple(tree.warnings) + tuple(warnings), tuple(collisions), renamed)]
        values = []
        for a in added + changed:
            if a in moved:
                continue            # the host moves the value it holds
            leaf = tree.leaves[a]
            if leaf.value is not None and specs[a].style != "Pulse":
                if not fits(specs[a], leaf.value):
                    actions += self._unfit(specs[a], leaf.value)
                    continue
                note_incoming(specs[a], leaf.value, self.repeats)
                values.append((a, tuple(leaf.value)))
        if values:
            actions.append(SetValues(tuple(values)))
        # the functions that make no parameter are in `functions` alone
        renamed = tuple((o, n) for o, n in paired if (o in old or o in callable_before)
                        and (n in specs or n in self.functions))
        moved = {n for _, n in renamed}
        listened_moved = {n for o, n in renamed if o in self._listened}
        for o, n in renamed:            # what the host chose follows the renaming
            for chosen in ((self.listening,) if self.listening != "all" else ()) + (self._left_out,):
                if o in chosen:
                    chosen.discard(o)
                    chosen.add(n)
        self._listened.difference_update(removed + changed)    # a leaf gone, or new: no longer listened to
        self._listened.difference_update(callable_before - self.functions)
        self._listened.update(listened_moved)                   # the device keeps the LISTEN (l. 165)
        for o, n in renamed:            # an IGNORE not sent yet goes to the new address
            if o in self._to_ignore:
                del self._to_ignore[o]
                self._to_ignore[n] = None
        for a in removed + changed:     # nothing to ignore: the device forgot the leaf
            self._to_ignore.pop(a, None)
        if self.state == "connected":
            new = added + changed
            if self.functions - callable_before:
                new += tuple(sorted(self.functions.difference(callable_before, new)))
            self._to_listen.extend(a for a in new if a not in moved and self.wants(a))
            actions += self._listens()
        return actions

    def _summary(self) -> str:
        name = self.info.name if self.info else None
        return f"{name or self.host}: {len(self.specs)} parameters"
