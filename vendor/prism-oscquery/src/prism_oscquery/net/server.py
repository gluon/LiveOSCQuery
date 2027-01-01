# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""An OSCQuery device in Python: the core Server on real sockets.

HTTP and the WebSocket share one port, as the Web Server DAT gives them to the
component; OSC arrives over UDP. In a tick, received values are applied first
and local changes after them, so that a local change is never lost to a value
received in the same tick: its value then reaches every client, the writer
included. A tick compares only the values set() since the previous one, not
every value of the device.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import ipaddress
import json
import math
import re
import socket
import sys
import threading
import time
from dataclasses import dataclass, replace
from urllib.parse import parse_qsl, unquote

from websockets.asyncio.server import ServerConnection, serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

from ..osc import IMPULSE, packets_of, split_bundles
from ..publish import ParDesc, leaf_of
from ..tree import ACCESS_SET, flat_tags
from ..server import (CALLS_QUEUE, Called, CloseWs, Listening, Log, Ping, Pulse, Reply, SendBinary, SendText, Server,
                      SetValues, Trace, Written)
from ..values import call_args, check_osc_args, clamp
from ..weborigin import WebOrigins, from_browser
from . import announce as announce_mod
from .host import CLOSES_KEPT, MAX_QUEUED, PING, RATE, TURN, Closed, Host, Outgoing, closed, flat, log, \
    zeroconf_installed  # noqa: F401

_ADDRESS = re.compile(r"^(/[^\s/#*,?\[\]{}]+)+$")
CLIPS = {"none": (False, False), "low": (True, False), "high": (False, True), "both": (True, True)}
HTTP_PORT, OSC_PORT = 7110, 7111
WITHDRAW_WAIT = 3.0
UDP_SEND_MAX = 9216         # bytes of the longest datagram sent: macOS's limit as installed (net.inet.udp.maxdgram)
OPEN_TIMEOUT = 10.0         # seconds for a request to arrive and a WebSocket to open
HTTP_IDLE_TIMEOUT = 30.0    # seconds an HTTP reply waits for a reader that takes nothing
# Bytes of datagrams the system keeps while the server's thread is busy; past them it drops the next
# ones and tells nobody. The most macOS gives by default (kern.ipc.maxsockbuf): 43,690 datagrams of one
# float, at 192 bytes each, where its own default (786,896) keeps 4,098. It is a bound, not a
# reservation: memory is taken by the datagrams that wait.
UDP_RECEIVE_BUFFER = 8 << 20
REFUSALS_LOGGED = 64        # pages or names refused that get a line in the log, one each


def _tuple(value, size) -> tuple:
    value = tuple(value) if isinstance(value, (tuple, list)) else (value,) * size
    if len(value) != size:
        raise ValueError(f"expected {size} values, got {len(value)}")
    return value


@dataclass(frozen=True)
class Write:
    """A value a client wrote: `values` bounded as its CLIPMODE says, from
    `client`, received at `arrived` (time.monotonic()), the `number`-th write
    handed to the host. `as_written`: the values are those the client sent;
    False when CLIPMODE bounded them, and the writer is to be told."""
    address: str
    values: tuple
    client: object
    arrived: float | None
    number: int
    as_written: bool = True


@dataclass(frozen=True)
class Call:
    """A call of a function (add_call()): `args` as the client sent them,
    whatever the types published, () for an impulse or no argument; from
    `client`, received at `arrived` (time.monotonic()). `number`: 0, or the
    call's own when it waits for accept_call() or refuse_call(). On a client
    (OscQueryClient.on_call()) `client` is None: the device does not say who
    called."""
    address: str
    args: tuple
    client: object
    arrived: float | None
    number: int = 0


def _containers_of(address) -> list:
    """The containers of `address`, the root excepted: /a/b/c -> /a, /a/b."""
    parts = address.split("/")
    return ["/".join(parts[:i]) for i in range(2, len(parts))]


class _Connection(ServerConnection):
    """A connection whose opening handshake is bounded by OPEN_TIMEOUT, as
    websockets bounds it with open_timeout; an HTTP reply lifts the bound
    (see OscQueryServer._unbound)."""

    deadline = None

    async def handshake(self, *args, **kwargs):
        async with asyncio.timeout(OPEN_TIMEOUT) as self.deadline:
            await super().handshake(*args, **kwargs)


def _receive_buffer(sock, size) -> int:
    """Ask `size` bytes of receive buffer for `sock`, 0 to leave the system's;
    what getsockopt then tells, on Linux twice what the system gives. One that refuses the size (ENOBUFS on some systems;
    others give less without a word) is asked half of it, down to what the
    socket already has."""
    given = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    ask = first = min(size, 2 ** 31 - 1)        # an int, for setsockopt
    while ask and (ask == first or ask > given):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, ask)
            break
        except OSError:
            ask //= 2
    given = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    linux = sys.platform == "linux"
    if (given // 2 if linux else given) < size:
        log.info("UDP receive buffer: %d bytes%s, %d asked: the system gives no more", given,
                 " (Linux tells twice what it gives)" if linux else "", size)
    return given


class _Udp(asyncio.DatagramProtocol):
    def __init__(self, receive):
        self.datagram_received = receive


class OscQueryServer(Host):
    """Publish parameters over OSCQuery.

        server = OscQueryServer("synth", http_port=7110, osc_port=7111)
        server.add_float("/filter/cutoff", 0.5)
        server.on_change("/filter/cutoff", lambda address, values: print(values))
        server.start()
        server.set("/filter/cutoff", 0.7)
        server.close()

    Port 0 takes a free one (http_port, osc_port tell it once started). listen
    restricts where it listens: empty, every interface; localhost; an interface
    or one of its addresses. Parameters may be added and removed while it
    runs. set() takes effect at the next tick, and get() tells it from then on.

    A reading of the tree carries an ETag; a request whose If-None-Match is
    the tree's current one is answered 304, without the tree.

    An HTTP reply takes as long as its reader needs: it is cut only when the
    reader took nothing for http_idle_timeout seconds. A connection must still
    send its request, and a WebSocket open, within OPEN_TIMEOUT seconds.

    The values that come over UDP while this object's thread is busy wait in
    the system's receive buffer, udp_receive_buffer bytes (0: the system's
    default); once started, the attribute tells what the system gave.

    A web page of another site is answered 403, over HTTP as over the
    WebSocket: a browser lets any site open a WebSocket here. Those of this
    machine and of its local network are answered, and the origins of
    allowed_origins: "http://example.org:8080", "null" for a page opened from a
    file, "*" for every page. A program that is not a browser sends no origin,
    and is answered. The rule: prism_oscquery.weborigin.

    calls_queue: the bytes that may wait for a client that reads too slowly
    before the calls of others (add_call(listen=True)) are left out for it.
    """

    def __init__(self, name: str, http_port: int = HTTP_PORT, osc_port: int = OSC_PORT, listen: str = "",
                 announce: bool = True, interface: str = "", rate: float = RATE,
                 http_idle_timeout: float = HTTP_IDLE_TIMEOUT, proposal_only: bool = False,
                 udp_receive_buffer: int = UDP_RECEIVE_BUFFER, allowed_origins=(), calls_queue: int = CALLS_QUEUE):
        super().__init__(rate)
        problem = announce_mod.check_name(name)
        if problem:
            raise ValueError(problem)
        self.name, self.http_port, self.osc_port = name, int(http_port), int(osc_port)
        self.listen, self.interface, self.announce = listen, interface, announce
        if http_idle_timeout <= 0:
            raise ValueError("http_idle_timeout must be above 0")
        self.http_idle_timeout = float(http_idle_timeout)
        if udp_receive_buffer < 0:
            raise ValueError("udp_receive_buffer must be 0 or above")
        self.udp_receive_buffer = int(udp_receive_buffer)
        if calls_queue <= 0:
            raise ValueError("calls_queue must be above 0")
        self._web_origins = WebOrigins(allowed_origins, socket.gethostname())
        self._pages_refused = set()         # what was refused and logged
        self.announced = None               # the name it is announced under, once it is
        self.core = Server(name=name, osc_port=self.osc_port, proposal_only=bool(proposal_only),
                           calls_queue=int(calls_queue))
        self._leaves, self._pars = {}, {}   # address -> Leaf, ParDesc, in the order added
        self._values = {}                   # address -> values, written on the owner's thread once started
        self._dirty = {}                    # address -> place of its last set() since the last tick, in order
        self._late = []                     # (address, request) of pulse() and call(), its leaf not published yet
        self._moves = []                    # the renames of the last publication
        self._below = {}                    # container -> leaves below it, for the check of add_*()
        self._added, self._removed = {}, []  # changes of the leaves since the last tick: address -> Leaf, paths
        self._renamed, self._descriptions_changed = [], {}  # (old, new); container -> DESCRIPTION
        self._described = {}                # container -> DESCRIPTION, as published
        self._batching = 0                  # batch() under way: nothing published
        self._tree_changed = True
        self._lock = threading.Lock()
        self._peers = {}                    # client -> Outgoing
        self._udp_peers = {}                # client opened by udp_open() -> (host, port)
        self._udp_out = None                # the socket their values leave from
        self._on_datagram = []              # callback(data, peer)
        self._closes = collections.deque(maxlen=CLOSES_KEPT)   # Closed, the last ones
        self._on_listen = []                # callback(address, listening, count, why)
        self._on_write = []                 # callback(Write)
        self._on_call = []                  # callback(Call)
        self._written = 0                   # writes handed to the host
        self._handed = {}                   # address -> number of its last write handed, applied or not
        self._ws = self._udp = self._announcer = None

    # -- parameters ------------------------------------------------------------

    def add_float(self, address, value=0.0, min=0.0, max=1.0, clip="none", readonly=False, description="",
                  writeonly=False):
        """A float, or a vector of 2 to 4 when value is a sequence. clip says
        which of min and max bound the values; the range is published anyway.
        writeonly (every add_*() but add_pulse()): ACCESS 2, a leaf clients
        write and never read, without VALUE (a function of the host)."""
        size = len(value) if isinstance(value, (tuple, list)) else 1
        self._numeric(address, "Float", size, value, min, max, clip, readonly, description, writeonly)

    def add_int(self, address, value=0, min=0, max=100, clip="none", readonly=False, description="",
                writeonly=False):
        size = len(value) if isinstance(value, (tuple, list)) else 1
        self._numeric(address, "Int", size, value, min, max, clip, readonly, description, writeonly)

    def add_rgb(self, address, value=(0.0, 0.0, 0.0), readonly=False, description="", writeonly=False):
        self._numeric(address, "RGBA", 3, value, 0.0, 1.0, "none", readonly, description, writeonly)

    def add_rgba(self, address, value=(0.0, 0.0, 0.0, 1.0), readonly=False, description="", writeonly=False):
        self._numeric(address, "RGBA", 4, value, 0.0, 1.0, "none", readonly, description, writeonly)

    def add_bool(self, address, value=False, readonly=False, description="", writeonly=False):
        self._add(ParDesc("", address, "Toggle", description, readonly=readonly, address=address,
                          writeonly=writeonly), (bool(value),))

    def add_string(self, address, value="", readonly=False, description="", writeonly=False):
        self._add(ParDesc("", address, "Str", description, readonly=readonly, address=address,
                          writeonly=writeonly), (str(value),))

    def add_menu(self, address, names, value=None, readonly=False, description="", writeonly=False):
        """A string among names."""
        names = tuple(str(n) for n in names)
        if not names:
            raise ValueError("a menu needs names")
        value = names[0] if value is None else str(value)
        if value not in names:
            raise ValueError(f"{value!r} is not one of {names}")
        self._add(ParDesc("", address, "Menu", description, readonly=readonly, menu=names, address=address,
                          writeonly=writeonly), (value,))

    def add_pulse(self, address, description=""):
        """An impulse: pulse() fires it; a client's arrives as values ()."""
        self._add(ParDesc("", address, "Pulse", description, address=address), None)

    def add_call(self, address, typetags="", description="", listen=False):
        """A function: every message to it is a call, given to on_call() in
        the order received. `typetags` is the TYPE published, for the clients
        to read; the arguments are not checked against it. Empty, an impulse
        is published. It has no value: ACCESS 2. `listen`: the calls of a
        client, and those of call(), go to the clients that listen to it, each
        one, its author excepted (LISTEN_CALLS); otherwise to nobody but the
        host."""
        if not re.fullmatch(r"[ifsTFNI\[\]]*", typetags):
            raise ValueError(f"typetags are among i, f, s, T, F, N, I, [ and ], got {typetags!r}")
        self._add(ParDesc("", address, "Call", description, address=address, typetags=typetags,
                          listen_calls=bool(listen)), None)

    def _numeric(self, address, style, size, value, lo, hi, clip, readonly, description, writeonly=False) -> None:
        if clip not in CLIPS:
            raise ValueError(f"clip is one of {tuple(CLIPS)}")
        low, high = CLIPS[clip]
        los, his = _tuple(lo, size), _tuple(hi, size)
        desc = ParDesc("", address, style, description, size, los, his, los, his, (low,) * size, (high,) * size,
                       readonly, address=address, writeonly=writeonly)
        self._add(desc, _tuple(value, size))

    def _add(self, desc: ParDesc, values) -> None:
        address = desc.address
        if not _ADDRESS.match(address):
            raise ValueError(f"{address!r} is not an OSC address")
        if desc.readonly and desc.writeonly:
            raise ValueError(f"{address}: readonly and writeonly")
        leaf = leaf_of(desc)
        if not hasattr(leaf, "spec"):
            raise ValueError(f"{address}: {leaf.reason}")
        containers = _containers_of(address)
        with self._lock:
            if address in self._leaves:
                raise ValueError(f"{address} conflicts with {address}")
            if address in self._below:
                other = next(a for a in self._leaves if a.startswith(address + "/"))
                raise ValueError(f"{address} conflicts with {other}")
            for container in containers:
                if container in self._leaves:
                    raise ValueError(f"{address} conflicts with {container}")
            self._register(address, leaf, desc)
            if values is not None:
                self._values[address] = self._coerce(leaf, values)
            self._added[address] = leaf
            self._tree_changed = True

    def remove(self, path) -> None:
        """Remove a leaf, or a container with every leaf below it: one
        PATH_REMOVED for `path`. Raises KeyError for a path that is neither."""
        with self._lock:
            gone = self._under(path)
            for address in gone:
                self._forget_leaf(address)
                self._handed.pop(address, None)
            for container in [c for c in self._described if c == path or c.startswith(path + "/")]:
                del self._described[container]
            self._removed.append(path)
            self._tree_changed = True

    def rename(self, old, new) -> None:
        """Move a leaf or a container, with everything below it, its values
        and its listeners, to `new`: one PATH_RENAMED. Raises KeyError for an
        `old` that is not there, ValueError for a `new` that is not an OSC
        address, is taken, or is inside `old`."""
        if not _ADDRESS.match(new):
            raise ValueError(f"{new!r} is not an OSC address")
        with self._lock:
            moving = self._under(old)
            if new == old or new.startswith(old + "/"):
                raise ValueError(f"{old} cannot move into itself ({new})")
            if new in self._leaves or new in self._below:
                raise ValueError(f"{new} is taken")
            for container in _containers_of(new):
                if container in self._leaves:
                    raise ValueError(f"{new} conflicts with {container}")
            for a in moving:
                b = new + a[len(old):]
                desc = replace(self._pars[a], address=b)
                leaf = leaf_of(desc)
                values = self._values.get(a)
                pending = a in self._added
                self._forget_leaf(a)
                self._register(b, leaf, desc)
                if values is not None:
                    self._values[b] = values
                if pending:                 # not published yet: added at its new address
                    self._added[b] = leaf
                else:
                    self._added.pop(b, None)
                if a in self._handed:
                    self._handed[b] = self._handed.pop(a)
            for container in [c for c in self._described if c == old or c.startswith(old + "/")]:
                self._described[new + container[len(old):]] = self._described.pop(container)
            self._renamed.append((old, new))
            self._tree_changed = True

    def describe(self, path, text) -> None:
        """The DESCRIPTION of a container. Raises KeyError for a path that is
        not a container."""
        with self._lock:
            if path not in self._below:
                raise KeyError(path)
            self._described[path] = str(text)
            self._descriptions_changed[path] = str(text)
            self._tree_changed = True

    @contextlib.contextmanager
    def batch(self):
        """Changes made inside it (add_*(), remove(), rename(), describe())
        are published together, at the first tick after it ends."""
        with self._lock:
            self._batching += 1
        try:
            yield self
        finally:
            with self._lock:
                self._batching -= 1

    def _under(self, path) -> list:
        """The leaves of `path`, a leaf or a container; KeyError if neither."""
        if path in self._leaves:
            return [path]
        if path in self._below:
            prefix = path + "/"
            return [a for a in self._leaves if a.startswith(prefix)]
        raise KeyError(path)

    def _register(self, address, leaf, desc) -> None:
        for container in _containers_of(address):
            self._below[container] = self._below.get(container, 0) + 1
        self._leaves[address], self._pars[address] = leaf, desc

    def _forget_leaf(self, address) -> None:
        del self._leaves[address], self._pars[address]
        for container in _containers_of(address):
            n = self._below[container] - 1
            if n:
                self._below[container] = n
            else:
                del self._below[container]
        self._values.pop(address, None)
        self._dirty.pop(address, None)
        self._added.pop(address, None)

    # -- values ----------------------------------------------------------------

    def set(self, address, *values, after=None, bound=True) -> None:
        """Set a value, from any thread. Raises KeyError for an unknown address,
        ValueError for a value that does not fit it, NaN, the infinities and
        a float beyond 32 bits, once bounded, among them. `after`: the number of the
        last write (on_write(defer=True)) the host had applied when it read the
        value; a value read before a newer write is dropped, whether that write
        was applied since or not. `bound` False: the value the host really
        holds, outside the range it declared; published as it is, an int
        still rounded. A leaf the host put in the core itself, not with
        add_*(), is taken there."""
        leaf = self._leaf(address)
        if leaf.kind == "Pulse":
            raise ValueError(f"{address} is a pulse: use pulse()")
        if leaf.spec.access == ACCESS_SET:
            raise ValueError(f"{address} is write-only: clients write it, it holds no value to set")
        coerced = self._coerce(leaf, flat(values), bound)
        self._ops.put(lambda: self._set_local(address, coerced, after))

    def pulse(self, address) -> None:
        leaf = self._leaves[address]
        if leaf.kind != "Pulse":
            raise ValueError(f"{address} is not a pulse")
        self._ops.put(lambda: self._event(address, self.core.td_pulse))

    def call(self, address, *args) -> None:
        """Call a function added with listen=True, from any thread: every
        client that listens to it gets the call, two alike included, and
        on_call() does not. The arguments take the types it publishes, those
        beyond them the type of their value. KeyError for an unknown address,
        ValueError for what is no such function, or arguments that do not fit."""
        leaf = self._leaf(address)
        if not leaf.call or not leaf.listen_calls:
            raise ValueError(f"{address} is not a function that clients listen to: add_call(listen=True)")
        args, tags = flat(args), leaf.spec.typetags
        if tags in ("I", "N"):
            values, tags = [IMPULSE if tags == "I" else None], tags
            if args:
                tags, values = call_args("", args)
        elif len(args) < len(flat_tags(tags)):
            raise ValueError(f"{address} takes {len(flat_tags(tags))} argument(s), got {len(args)}")
        else:
            try:
                tags, values = call_args(tags, args)
            except (TypeError, OverflowError) as e:
                raise ValueError(f"{address}: {e}") from None
        self._ops.put(lambda: self._event(address, lambda a: self.core.host_call(a, values, tags)))

    def _event(self, address, request) -> None:
        """An event of the host: request(address) now, or once what add_*()
        and rename() changed is published."""
        address = self._moved(address)
        if address in self.core.leaves:
            request(address)
        elif address in self._leaves:
            self._late.append((address, request))

    def _moved(self, address):
        """Where the leaf that was at `address` when a request was made is
        now: a rename() made since is known here before the core has it."""
        if address not in self._leaves:
            for old, new in self._moves + self._renamed:
                if address == old or address.startswith(old + "/"):
                    address = new + address[len(old):]
        return address

    def get(self, address):
        """The values of a parameter as a tuple, or None."""
        return self._values.get(address)

    def on_listen(self, callback) -> None:
        """callback(address, listening, count, why) when the first client
        starts listening to a leaf (True, 1) and when the last one stops
        (False, 0), whatever the way: why is LISTEN, IGNORE, disconnected,
        dropped (silence), removed, added (listened to before it existed) or
        reset. It runs on the thread of this object: it should not wait."""
        self._on_listen.append(callback)

    def on_write(self, callback, defer=False) -> None:
        """callback(write), a Write, for each value a client writes. Without
        defer, after the value is applied, as on_change(). With defer, the
        value is neither applied nor sent: the host applies it when it can,
        then calls applied(write, values) with the value it holds. It runs on
        the thread of this object: it should not wait."""
        self._on_write.append(callback)
        if defer:
            self.core.defer_writes = True

    def on_call(self, callback, judge=False) -> None:
        """callback(call), a Call, for every message to a function
        (add_call()), in the order received, at the tick. With judge, the host
        judges the calls: each one, of every function, waits for accept_call()
        or refuse_call(), and goes to the clients that listen once accepted.
        It runs on the thread of this object: it should not wait."""
        self._on_call.append(callback)
        if judge:
            self.core.judge_calls = True

    def accept_call(self, call) -> bool:
        """The host accepts `call`, of on_call(judge=True): it goes to the
        clients that listen, in the order of the acceptances. From any thread,
        at once. False when it is too late (5 s after the call was received),
        when it was answered before or when its function is gone: the call is
        refused, and goes to nobody. So accept first, and apply then."""
        return self._answer(call, self.core.accept_call)

    def refuse_call(self, call) -> bool:
        """The host refuses `call`: it goes to nobody, its author is not told,
        and calls_refused counts it. As accept_call() otherwise."""
        return self._answer(call, self.core.refuse_call)

    def _answer(self, call, then) -> bool:
        if not call.number:
            raise ValueError("this call does not wait for an answer: on_call(callback, judge=True)")
        if not self.core.answer_call(call.number, time.monotonic()):
            return False
        self._ops.put(lambda: then(call.number))
        return True

    @property
    def calls_refused(self) -> int:
        """The calls refused since the start: by refuse_call(), for want of an
        answer within 5 s, or because 4096 waited. From any thread."""
        return self.core.stats["calls_refused"]

    @property
    def calls_lost(self) -> int:
        """The calls left out since the start for clients that read too
        slowly, one for each client that missed one; peers() tells them by
        client (CALLS_LOST). From any thread."""
        return self.core.stats["calls_lost"]

    def applied(self, write, *values, bound=True) -> None:
        """The host applied `write` and holds `values`, from any thread: they
        go to the clients that listen, the writer excepted if it got what it
        wrote, the writer too if they differ or if CLIPMODE bounded what it
        wrote. A write older than the last one handed for its address is
        dropped: a newer one is on its way. `bound`: as for set(). A leaf the
        host put in the core itself, not with add_*(), is taken there."""
        leaf = self._leaf(write.address)
        coerced = self._coerce(leaf, flat(values), bound)
        self._ops.put(lambda: self._applied(write, coerced))

    def _leaf(self, address):
        """The leaf of `address`: added with add_*(), or put in the core by a
        host that keeps its own tree. KeyError if neither."""
        leaf = self._leaves.get(address)
        if leaf is None:
            leaf = self.core.leaves.get(address)
        if leaf is None:
            raise KeyError(address)
        return leaf

    def _known(self, address) -> bool:
        return address in self._leaves or address in self.core.leaves

    def _applied(self, write, values) -> None:
        if write.number < self._handed.get(write.address, 0) or not self._known(write.address):
            return                          # its number stays: a set(after=) read before it may still come
        self._values[write.address] = values
        self._do(self.core.applied(write.address, values, write.client, write.values, write.as_written))

    def listeners(self, address) -> int:
        """How many clients listen to `address` now, from any thread."""
        return self._ask(lambda: self.core.listeners.get(address, 0))

    def listen_counts(self) -> dict:
        """address -> how many clients listen to it, from any thread."""
        return self._ask(lambda: dict(self.core.listeners))

    def connections(self) -> dict:
        """Who follows this device, as ?PRISM_CONNECTIONS answers."""
        return self._ask(lambda: self.core.connections(time.monotonic()))

    @property
    def closes(self) -> tuple:
        """The last CLOSES_KEPT WebSocket closes (Closed), oldest first: who
        closed, code, reason, the client (host:port). From any thread."""
        return tuple(self._closes)

    def peers(self) -> dict:
        """Who follows this device, as ?PEERS answers."""
        return self._ask(lambda: self.core.peers(time.monotonic()))

    # -- clients that have UDP only ----------------------------------------------

    def udp_open(self, host, port) -> str:
        """Send values over UDP to `host` (an IPv4 address), `port`: a
        program that has no WebSocket. Returns the client, for udp_listen();
        the same one for a destination already open. It is sent the values it
        listens to, those of a tick in one bundle, or in several under 1400
        bytes, in order; one value alone goes as a message. Nothing else.
        It answers nothing and nothing says that it left: the host closes it.
        From any thread, while the server runs (RuntimeError otherwise)."""
        try:
            host = str(ipaddress.IPv4Address(host))
        except ValueError:
            raise ValueError(f"udp_open takes an IPv4 address, got {host!r}") from None
        port = int(port)
        if not 0 < port < 65536:
            raise ValueError(f"{port} is not a port")
        if self._thread is None or self._udp is None:
            raise RuntimeError("udp_open: the server does not run")
        return self._ask(lambda: self._udp_open(host, port))

    def _udp_open(self, host, port) -> str:
        client = f"udp:{host}:{port}"
        if client not in self._udp_peers:
            if self._udp_out is None:
                # not the OSC port's: on Windows a send to a port nobody holds makes the next read of the same
                # socket fail, and asyncio may then stop reading it. Nothing reads this one
                self._udp_out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self._udp_out.setblocking(False)
                self._udp_out.bind((self._udp.get_extra_info("sockname")[0], 0))
            self._udp_peers[client] = (host, port)
            self._do(self.core.ws_open(client, time.monotonic(), host, osc_port=port))
        return client

    def udp_listen(self, client, address) -> None:
        """`client`, of udp_open(), listens to `address`, as LISTEN: it is
        sent the value held, then every change. Again for an address it
        listens to: the value held once more. From any thread; KeyError for a
        client that is not open."""
        self._udp_command(client, "LISTEN", address)

    def udp_ignore(self, client, address) -> None:
        """`client` stops listening to `address`, as IGNORE."""
        self._udp_command(client, "IGNORE", address)

    def _udp_command(self, client, command, address) -> None:
        if client not in self._udp_peers:
            raise KeyError(client)
        text = json.dumps({"COMMAND": command, "DATA": str(address)})

        def do():
            if client in self._udp_peers:       # closed since
                self._do(self.core.ws_text(client, text, time.monotonic()))
                if command == "LISTEN":
                    self.core._reply(client, address)
        self._ops.put(do)

    def udp_close(self, client) -> None:
        """Stop sending to `client`; nothing if it is not open. From any
        thread."""
        self._ops.put(lambda: self._udp_close(client))

    def _udp_close(self, client) -> None:
        if self._udp_peers.pop(client, None) is not None:
            self._do(self.core.ws_close(client))

    def on_datagram(self, callback) -> None:
        """callback(data, peer), for each datagram of the OSC port before
        it is read; peer is (host, port). It returns None to leave it, True
        when the host took it, or the bytes to read instead: what is left of
        a bundle once the host took its own messages out. It runs on the
        thread of this object: it should not wait."""
        self._on_datagram.append(callback)

    def _send_udp(self, client, data) -> None:
        to = self._udp_peers[client]
        for packet in split_bundles(packets_of(data)):
            if len(packet) > UDP_SEND_MAX:
                address = packet[:packet.find(b"\0")].decode()
                self._do(self.core._once("udp length", (client, address), f"{address} not sent to {client}: "
                                         f"{len(packet)} bytes, and a datagram takes {UDP_SEND_MAX}"))
                continue
            try:
                try:
                    self._udp_out.sendto(packet, to)
                except ConnectionResetError:    # Windows: an earlier send, to a port nobody holds, not this one
                    self._udp_out.sendto(packet, to)
            except OSError as e:
                self._do(self.core._once("udp send", client, f"a value not sent to {client}: {e!r}"))

    # -- the values of the host -------------------------------------------------

    @staticmethod
    def _coerce(leaf, values, bound=True) -> tuple:
        if len(values) != leaf.size:
            raise ValueError(f"{leaf.address} takes {leaf.size} value(s), got {len(values)}")
        if leaf.kind == "Toggle":
            return (bool(values[0]),)
        if leaf.kind == "Str":
            return (str(values[0]),)
        if leaf.kind == "Menu":
            if str(values[0]) not in leaf.spec.menu:
                raise ValueError(f"{values[0]!r} is not one of {leaf.spec.menu}")
            return (str(values[0]),)
        if not all(math.isfinite(float(v)) for v in values):
            raise ValueError(f"{leaf.address} takes finite numbers, got {values!r}")
        if bound:
            values = clamp(leaf.spec, values)[0]
        elif leaf.kind == "Int":
            values = tuple(int(round(float(v))) for v in values)
        else:
            values = tuple(float(v) for v in values)
        if leaf.kind != "Int":                          # an int beyond 32 bits: the core ignores and counts it
            check_osc_args(leaf.spec.typetags, values)  # beyond a float32: nothing could send it
        return values

    def _set_local(self, address, values, after=None) -> None:
        address = self._moved(address)
        if after is not None and after < self._handed.get(address, 0):
            return                          # read before a write handed since
        if self._known(address):
            self._values[address] = values
            self._dirty.pop(address, None)
            self._dirty[address] = self.core.place()

    # -- the tick --------------------------------------------------------------

    def _open_core(self) -> None:
        self._publish()

    def _publish(self) -> None:
        """The leaves added and removed since the last tick, to the core:
        only them, not the whole tree."""
        with self._lock:
            if self._batching:
                return
            added, removed, renamed, described = self._added, self._removed, self._renamed, \
                self._descriptions_changed
            self._added, self._removed, self._renamed, self._descriptions_changed = {}, [], [], {}
            self._moves = renamed
            values = {a: self._values[a] for a in added if a in self._values}
            self._tree_changed = False
        self._do(self.core.change(added, removed, values, renamed, described))
        late, self._late = self._late, []
        for address, request in late:
            self._event(address, request)

    def _step(self, now: float) -> None:
        self._announce_events()
        self._do(self.core.tick(now))
        self._do(self.core.flush_in(now))
        self._drain()                       # after flush_in: see the module's docstring
        if self._tree_changed:
            self._publish()
        if self._dirty:
            dirty, self._dirty = self._dirty, {}
            self.core.frame_values({a: self._values[a] for a in dirty if a in self._values}, dirty)
        self._do(self.core.flush_out(self._queued))

    def _queued(self, client) -> int:
        """The bytes that wait for a client: none over UDP."""
        peer = self._peers.get(client)
        return 0 if peer is None else peer.bytes

    def _do(self, actions) -> None:
        for a in actions:
            if isinstance(a, SendBinary) and a.client in self._udp_peers:
                self._send_udp(a.client, a.data)
            elif isinstance(a, (SendBinary, SendText)):
                peer = self._peers.get(a.client)
                if peer is not None:
                    peer.put(a.data if isinstance(a, SendBinary) else a.text)
            elif isinstance(a, SetValues):
                for address, values in a.updates:
                    values = tuple(values)
                    if address in self._leaves and self._values.get(address) != values:
                        self._values[address] = values
                        self._changed(address, values)
            elif isinstance(a, Pulse):
                self.core.td_pulse(a.address)       # reported back, as a parameter that fires does
                self._changed(a.address, ())
            elif isinstance(a, Ping):
                peer = self._peers.get(a.client)
                if peer is not None:
                    peer.put(PING)
            elif isinstance(a, CloseWs):
                peer = self._peers.get(a.client)
                if peer is not None:
                    peer.close(a.code, a.reason)
            elif isinstance(a, Written):
                self._written += 1
                if not a.applied:
                    self._handed[a.address] = self._written
                write = Write(a.address, a.values, a.origin, a.arrived, self._written, a.as_written)
                for callback in list(self._on_write):
                    self._emit(callback, write)
            elif isinstance(a, Called):
                call = Call(a.address, a.args, a.origin, a.arrived, a.number)
                for callback in list(self._on_call):
                    self._emit(callback, call)
            elif isinstance(a, Listening):
                for callback in list(self._on_listen):
                    self._emit(callback, a.address, a.listening, a.count, a.why)
            elif isinstance(a, Trace):
                log.debug(a.message)
            elif isinstance(a, Log):
                log.info(a.message)

    # -- sockets ---------------------------------------------------------------

    async def _open(self) -> None:
        address, interface = announce_mod.listen(self.listen)
        host = address or "0.0.0.0"
        self._ws = await serve(self._client, host, self.http_port, process_request=self._http, compression=None,
                               ping_interval=None, ping_timeout=None, max_size=None, close_timeout=1,
                               open_timeout=None, create_connection=_Connection)
        self.http_port = self._ws.sockets[0].getsockname()[1]
        loop = asyncio.get_running_loop()
        self._udp, _ = await loop.create_datagram_endpoint(lambda: _Udp(self._datagram), local_addr=(host, self.osc_port))
        self.osc_port = self._udp.get_extra_info("sockname")[1]
        self.udp_receive_buffer = _receive_buffer(self._udp.get_extra_info("socket"), self.udp_receive_buffer)
        self.core.osc_port = self.osc_port
        self._open_core()
        if self.announce:
            self._start_announcing(interface or self.interface)

    def _start_announcing(self, interface) -> None:
        if not zeroconf_installed():
            log.warning("not announced: zeroconf is not installed; pip install prism-oscquery[mdns]")
            return
        self._announcer = announce_mod.Announcer(self.inbox)
        self._announcer.announce(self.name, self.http_port, interface)

    def _announce_events(self) -> None:
        while not self.inbox.empty():
            kind, detail = self.inbox.get_nowait()
            if kind == "announced":
                self.announced = detail
            log.info("announcement: %s %s", kind, detail)

    async def _shutdown(self) -> None:
        if self._announcer is not None:
            self._announcer.close()
            await asyncio.get_running_loop().run_in_executor(None, self._announcer.join, WITHDRAW_WAIT)
        for client in list(self._udp_peers):
            self._udp_close(client)
        if self._udp_out is not None:
            self._udp_out.close()
            self._udp_out = None
        if self._udp is not None:
            self._udp.close()
            self._udp = None
        if self._ws is not None:
            self._ws.close()
            await self._ws.wait_closed()

    def _page_refused(self, connection, request):
        """403 to a web page of another site, None to every other request."""
        websocket = request.headers.get("Upgrade", "").lower() == "websocket"
        reached = connection.local_address
        why = self._web_origins.refused(request.headers.get_all("Origin"), request.headers.get_all("Host"), websocket,
                                        reached[0] if reached else "",
                                        from_browser(request.headers.get_all("Accept-Language"),
                                                     request.headers.get_all("User-Agent")))
        if why is None:
            return None
        if why not in self._pages_refused and len(self._pages_refused) < REFUSALS_LOGGED:
            self._pages_refused.add(why)
            log.warning("%s refused, %s: not a page of this machine or of its network; allowed_origins opens it",
                        "WebSocket" if websocket else "HTTP", why)
        body = b"Forbidden: this web page may not reach this server\n"
        return Response(403, "Forbidden", Headers([("Content-Length", str(len(body))), ("Connection", "close"),
                                                   ("Content-Type", "text/plain")]), body)

    async def _http(self, connection, request):
        refused = self._page_refused(connection, request)
        if refused is not None:
            return refused
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return None
        self._unbound(connection)
        uri, _, query = request.path.partition("#")[0].partition("?")
        try:
            if not query:
                tag = self.core.etag()
                if request.headers.get("If-None-Match") == tag and self.core.tree_json(unquote(uri or "/")):
                    return self._response(Reply(304, "Not Modified", content_type=""), b"", tag)
                body = await self._tree(uri)
                if body is not None:
                    return self._response(Reply(200, "OK"), body, tag)
            reply = self.core.http(uri, dict(parse_qsl(query, keep_blank_values=True)), time.monotonic())
        except Exception:
            log.exception("HTTP %s", request.path)
            reply = Reply(500, "Internal Server Error")
        return self._response(reply, reply.body.encode())

    async def _tree(self, uri):
        """A container or a leaf, written a slice at a time: the tick runs
        between two slices (see Server.tree_json)."""
        slices = self.core.tree_json(unquote(uri or "/"))
        if slices is None:
            return None
        parts = []
        for text in slices:
            parts.append(text.encode())
            await asyncio.sleep(0)
        return b"".join(parts)

    def _unbound(self, connection) -> None:
        """An HTTP reply: no bound on its length, only on the time its reader
        takes nothing, measured by what is left to send."""
        deadline = getattr(connection, "deadline", None)
        if deadline is None:
            return
        connection.close_timeout = None     # the reader closes once it has read everything
        idle, loop = self.http_idle_timeout, asyncio.get_running_loop()
        deadline.reschedule(loop.time() + idle)

        async def watch():
            left = None
            while not connection.transport.is_closing():
                await asyncio.sleep(min(0.5, idle / 4))
                size = connection.transport.get_write_buffer_size()
                if left is not None and size < left:
                    try:
                        deadline.reschedule(loop.time() + idle)
                    except RuntimeError:        # the reply is over
                        return
                left = size
        self._spawn(watch())

    @staticmethod
    def _response(reply, body, etag=None):
        headers = Headers([("Content-Length", str(len(body))), ("Connection", "close"),
                           ("Access-Control-Allow-Origin", "*")])
        if etag:
            headers["ETag"] = etag
        if reply.content_type:
            headers["Content-Type"] = reply.content_type
        return Response(reply.code, reply.reason, headers, body)

    def _datagram(self, data, peer) -> None:
        data, peer = bytes(data), (peer[0], peer[1])
        for callback in list(self._on_datagram):
            try:
                left = callback(data, peer)
            except Exception:
                log.exception("callback failed")
                continue
            if left is True:
                return
            if isinstance(left, (bytes, bytearray)):
                data = bytes(left)
        self._do(self.core.udp(data, peer, time.monotonic()))

    async def _client(self, ws) -> None:
        host, port = ws.remote_address[:2]
        client = f"{host}:{port}"
        peer = self._peers[client] = Outgoing(ws, lambda: self._do(self.core.ws_pong(client, time.monotonic())),
                                              stopping=self._stop.is_set, write_slice=TURN)
        self._do(self.core.ws_open(client, time.monotonic(), host, port))
        writer = asyncio.create_task(peer.run())
        turn = time.monotonic() + TURN
        try:
            async for message in ws:
                if isinstance(message, str):
                    self._do(self.core.ws_text(client, message, time.monotonic()))
                else:
                    self._do(self.core.ws_binary(client, bytes(message), time.monotonic()))
                if time.monotonic() >= turn:
                    # the frames websockets already holds come without a wait: the loop runs once per TURN
                    await asyncio.sleep(0)
                    turn = time.monotonic() + TURN
        except ConnectionClosed:
            pass
        finally:
            writer.cancel()
            del self._peers[client]
            why = closed(ws, "device", "client", client)
            self._closes.append(why)
            if why.by == "client" and why.code in (1000, 1001):
                log.info("WebSocket %s %s", client, why)
            else:
                log.warning("WebSocket %s %s", client, why)
            self._do(self.core.ws_close(client))
