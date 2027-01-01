# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Following an OSCQuery device from Python: the core Session on real sockets.

In a tick, local changes reach the session before received values are applied
(a local change is never lost to a value received in the same tick), then the
values received, the session's clock, and what leaves. One UDP socket, bound
from the start, is both where the values leave from and where they arrive: the
session declares it to a device that takes values over UDP.

A reading of the tree, or of a node, is decoded a node at a time
(jsonparts.loads) on a worker thread, then applied; meanwhile the garbage
collector waits (collector_paused()): the full collections it would start
among the hundreds of thousands of objects a large tree makes, each holding
the GIL for as long as it walks them all, are what froze a host thread for up
to a second. Once the tree is applied, its objects go to the oldest generation
without being walked (gc.freeze() then gc.unfreeze() at once: nothing stays
frozen), unless the host froze objects since this module was imported. The
document decoded is let go a node at a time (jsonparts.release()), the loop
running between two batches: dropped at once, it was freed in one chain of
deallocations, 65 ms with the GIL held for 342,992 leaves.

A name that resolves to IPv4 and IPv6 addresses (localhost, a name on the
network) is reached at its first IPv4 address. A server in dual stack would
otherwise see the client come over IPv6 and send its OSC values there, where
the client's UDP socket, IPv4 only, never gets them. An IPv6 address given as
is stays as it is.
"""

from __future__ import annotations

import asyncio
import contextlib
import gc
import http.client
import socket
import sys
import threading
import time
from urllib.parse import urlsplit

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from .. import jsonparts
from ..names import NameTable
from ..protocol import http_url, ws_url
from ..session import (NOT_MODIFIED, SAME_LEAVES, Called, CloseWs, Fetch, Log, OpenWs, Pulsed, Rebuild, SendBinary,
                       SendText, SendUdp, Session, SetValues, Status, same_leaves)
from ..values import clamp
from . import discovery as discovery_mod
from .host import RATE, Closed, Host, Outgoing, closed, flat, log, zeroconf_installed  # noqa: F401
from .server import Call, _Udp

DOCUMENTS = ("tree", "node", "values")     # the readings whose reply is a namespace, large on a large device
KEEPALIVE = 5.0             # seconds between two pings to the device
KEEPALIVE_TIMEOUT = 15.0    # seconds without any frame from the device, once it answered a ping


def ping_data(n: int) -> bytes:
    return b"oscquery%d" % n


_pause = {"count": 0, "was": False, "lock": threading.Lock()}
# what was frozen when this module was imported: the interpreter's own (Python 3.12 freezes a few hundred
# objects at its start), or the host's from before; frozen after that, the host's, never unfrozen here
_FROZEN_AT_IMPORT = gc.get_freeze_count()


@contextlib.contextmanager
def collector_paused():
    """No collection by the garbage collector while a tree is decoded and
    applied; afterwards, what it made goes to the oldest generation unwalked,
    unless the host has frozen objects since this module was imported. Nested
    and concurrent uses make one pause; a collector the host stopped stays
    stopped."""
    with _pause["lock"]:
        if _pause["count"] == 0:
            _pause["was"] = gc.isenabled()
            gc.disable()
        _pause["count"] += 1
    try:
        yield
    finally:
        with _pause["lock"]:
            _pause["count"] -= 1
            if _pause["count"] == 0 and _pause["was"]:
                if gc.get_freeze_count() <= _FROZEN_AT_IMPORT:     # the host froze nothing since: unfreeze()
                    gc.freeze()                                    # undoes no freeze of its own
                    gc.unfreeze()
                gc.enable()


def _decoded(body, stopped=None):
    """The JSON of a reading, decoded a node at a time; as it is when it is not
    JSON, so that the session says why; None once stopped() is true."""
    try:
        return jsonparts.loads(body, stopped)
    except jsonparts.Stopped:
        return None
    except ValueError:
        return body


def prefer_ipv4(host: str, port: int) -> str:
    """The first IPv4 address of `host` when it has one, else `host`."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return host             # connecting will tell why
    for family, _, _, _, address in infos:
        if family == socket.AF_INET:
            return address[0]
    return host


PROGRESS_EVERY = 0.25       # seconds between two reports of bytes arriving
CHUNK = 1 << 20


def http_get(host: str, port: int, target: str, timeout: float, progress=None) -> tuple[bool, str]:
    """(True, body) for a 200, else (False, why)."""
    return http_fetch(host, port, target, timeout, progress)[:2]


class OpenConnections:
    """The sockets of the HTTP connections under way, from the threads that
    read them; close() ends them at once, and refuses any new one. The sockets
    and not the HTTPConnections: http.client forgets its socket as soon as the
    headers of a "Connection: close" reply came, its body still to be read."""

    def __init__(self):
        self._lock = threading.Lock()
        self._open = set()
        self.closed = False

    def add(self, sock) -> bool:
        with self._lock:
            if not self.closed:
                self._open.add(sock)
            return not self.closed

    def discard(self, sock) -> None:
        with self._lock:
            self._open.discard(sock)

    def close(self) -> None:
        with self._lock:
            self.closed = True
            sockets = list(self._open)
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)     # the read under way returns now
            except OSError:
                pass
            if sys.platform == "win32":     # there it goes on waiting until the socket itself is closed
                try:
                    socket.close(sock.detach())
                except OSError:
                    pass


def http_fetch(host: str, port: int, target: str, timeout: float, progress=None, etag=None, opened=None):
    """(True, body, ETag) for a 200, (True, NOT_MODIFIED, ETag) for a 304 to
    If-None-Match `etag`, else (False, why, None). http.client reads chunked
    replies. progress(), if given, is called when the headers come, as the body
    arrives, at most every PROGRESS_EVERY seconds, and when the body is read;
    timeout bounds each wait for bytes, not the whole.
    `opened`, an OpenConnections, holds the socket while it is read, so that
    closing it ends the reading; a connection being opened is not in it yet."""
    if opened is not None and opened.closed:
        return False, "closed", None
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    sock = None
    try:
        if opened is not None:
            connection.connect()
            sock = connection.sock
            if not opened.add(sock):
                return False, "closed", None
        connection.request("GET", target, headers={"If-None-Match": etag} if etag else {})
        response = connection.getresponse()
        if progress is not None:
            progress()                      # the device answered: the wait for it starts again
        if response.status == 304 and etag:
            response.read()
            return True, NOT_MODIFIED, response.getheader("ETag") or etag
        chunks, reported = [], time.monotonic()
        while True:
            chunk = response.read1(CHUNK)          # what has arrived, up to CHUNK
            if not chunk:
                break
            chunks.append(chunk)
            if progress is not None and time.monotonic() - reported >= PROGRESS_EVERY:
                reported = time.monotonic()
                progress()
        if progress is not None:
            progress()                      # read to its end: what follows is the host's own work
        body = b"".join(chunks).decode("utf-8", "replace")
        if response.status != 200:
            return False, f"HTTP {response.status}", None
        return True, body, response.getheader("ETag")
    except (OSError, http.client.HTTPException) as e:
        return False, str(e) or type(e).__name__, None
    finally:
        if opened is not None:
            opened.discard(sock)
        connection.close()


class OscQueryClient(Host):
    """Follow a device, by address or by name.

        client = OscQueryClient(host="127.0.0.1", port=7110, name="me").start()
        client.wait_connected(5)
        client.on_change(lambda address, values: print(address, values))
        client.set("/filter/cutoff", 0.2)
        client.close()

    With device="synth" the device is found over mDNS and followed when it comes
    back at another address. It reconnects by itself. name is what the device
    shows in ?PEERS. interface restricts discovery and the UDP socket
    to localhost, an interface or one of its addresses. listen is what the
    client listens to: "all" the device's parameters, "none", or these
    addresses; listen() and ignore() change it. read_after_listen reads each
    value again behind its LISTEN (Session), so that a value the device changed
    before the LISTEN reached it is not left stale.
    """

    def __init__(self, host: str | None = None, port: int | None = None, device: str | None = None,
                 name: str = "python", interface: str = "", rate: float = RATE, listen="all",
                 read_after_listen: bool = True):
        super().__init__(rate)
        if bool(device) == (host is not None or port is not None) or (not device and (host is None or port is None)):
            raise ValueError("give host and port, or device")
        self.host, self.port, self.device, self.interface = host, port, device, interface
        self.session = Session(names=NameTable(), client_name=name, listening=listen,
                               read_after_listen=bool(read_after_listen))
        self.status = ("idle", "not connected")
        self.last_close: Closed | None = None   # why the last WebSocket closed: who, code, reason
        self.udp_port = None
        self._values = {}
        self._parameters = {}
        self._call_said = set()             # functions set() was used on: call() was named once for each
        self._connected = threading.Event()
        self._tree, self._status = [], []
        self._on_call = []                  # callback(Call)
        self._ws = None                     # Outgoing, while the WebSocket is open
        self._ws_task = None
        self._generation = 0                # of the WebSocket: an older one reports nothing
        self._udp = self._discovery = None
        self._lanes = {}                    # HTTP: one lane for the tree, one for the rest (R9)
        self._http = OpenConnections()      # the HTTP connections under way, ended by close()

    # -- public ----------------------------------------------------------------

    @property
    def state(self) -> str:
        """idle, fetching, opening, connected or waiting."""
        return self.status[0]

    @property
    def parameters(self) -> dict:
        """The device's parameters: address -> ParSpec."""
        return dict(self._parameters)

    def wait_connected(self, timeout: float | None = None) -> bool:
        return self._connected.wait(timeout)

    def get(self, address):
        """The last values known of a parameter as a tuple, or None."""
        return self._values.get(address)

    def set(self, address, *values) -> None:
        """Write a value, from any thread. What the device refuses is logged.
        A parameter, whatever the leaf: the last value of a tick leaves, and
        not the client's own last write again. For a function, call()."""
        values = flat(values)
        self._ops.put(lambda: self._set_local(address, values))

    def call(self, address, *args) -> None:
        """Call a function of the device (ACCESS 2, no VALUE), from any
        thread: every call leaves, in order, two alike and several in one tick
        included. An address that is no function is refused, and logged."""
        args = flat(args)
        self._ops.put(lambda: self._do(self.session.call(address, args)))

    def listen(self, *addresses) -> None:
        """Receive the values of these addresses too, from any thread; for a
        function, the calls of the others (on_call()), where the device says
        that they can be listened to (LISTEN_CALLS)."""
        self._ops.put(lambda: self._do(self.session.listen(addresses)))

    def ignore(self, *addresses) -> None:
        """Stop receiving the values of these addresses, from any thread."""
        self._ops.put(lambda: self._do(self.session.ignore(addresses)))

    def pulse(self, address) -> None:
        self._ops.put(lambda: self._do(self.session.user_change(address, [None])))

    def on_call(self, callback) -> None:
        """callback(call), a Call, for each call another client or the device
        makes of a function this client listens to, in the order received, two
        alike included. The calls of this client do not come back: nothing
        says whether the device refused one. It runs on the thread of this
        object: it should not wait."""
        self._on_call.append(callback)

    def on_tree(self, callback) -> None:
        """callback(parameters) when the device's parameters change."""
        self._tree.append(callback)

    def on_status(self, callback) -> None:
        """callback(state, message)."""
        self._status.append(callback)

    # -- the tick --------------------------------------------------------------

    def _step(self, now: float) -> None:
        self._discovered(now)
        self._drain()                       # before flush_in: see the module's docstring
        self._do(self.session.flush_in(now))
        self._do(self.session.tick(now))
        self._do(self.session.flush_out(now, len(self._ws.items) if self._ws is not None else 0))

    def _set_local(self, address, values) -> None:
        if address not in self._call_said and self.session.is_function(address):
            self._call_said.add(address)
            log.info("%s: ACCESS 2 without VALUE, a function or a write-only parameter: set() sends the last value of "
                     "a tick; if it is a function, call() sends every call (said once for this address)", address)
        actions = self.session.user_change(address, list(values))
        # the session answers a write it does not take (read-only, not one of a menu's names, no such
        # parameter) with the line to log, and nothing else: get() keeps the value of the device
        if not any(isinstance(a, Log) for a in actions):
            spec = self.session.specs.get(address)
            if spec is not None and len(values) == spec.size and spec.style in ("Float", "Int", "RGB", "RGBA"):
                self._values[address] = clamp(spec, values)[0]
            elif spec is not None and len(values) == spec.size and spec.style != "Pulse":
                self._values[address] = tuple(values)
        self._do(actions)

    def _do(self, actions) -> None:
        for a in actions:
            if isinstance(a, Fetch):
                self._spawn(self._fetch(a))
            elif isinstance(a, OpenWs):
                self._open_ws(a.host, a.port)
            elif isinstance(a, CloseWs):
                self._close_ws()
            elif isinstance(a, (SendText, SendBinary)):
                if self._ws is not None:
                    self._ws.put(a.text if isinstance(a, SendText) else a.data)
            elif isinstance(a, SendUdp):
                if self._udp is not None:
                    self._udp.sendto(a.data, (a.host, a.port))
            elif isinstance(a, Rebuild):
                self._rebuilt(a)
            elif isinstance(a, SetValues):
                for address, values in a.updates:
                    values = tuple(values)
                    if self._values.get(address) != values:
                        self._values[address] = values
                        self._changed(address, values)
            elif isinstance(a, Pulsed):
                for address in a.addresses:         # each one: never compared with the last
                    self._changed(address, ())
            elif isinstance(a, Called):
                for address, args, arrived in a.calls:
                    call = Call(address, args, None, arrived)
                    for callback in list(self._on_call):
                        self._emit(callback, call)
            elif isinstance(a, Status):
                self._set_status(a.state, a.message)
            elif isinstance(a, Log):
                log.info(a.message)

    def _rebuilt(self, a: Rebuild) -> None:
        for old, new in a.renamed:          # the same parameter at a new address keeps its value
            if old in self._values:
                self._values[new] = self._values.pop(old)
        for address in a.removed + a.changed:
            self._values.pop(address, None)
        self._parameters = dict(a.specs)
        for s in a.skipped:
            log.warning("skipped %s: %s", s.address, s.reason)
        for w in a.warnings:
            log.info("warning %s", w)
        for callback in list(self._tree):
            self._emit(callback, self.parameters)

    def _set_status(self, state: str, message: str) -> None:
        self.status = (state, message)
        if state == "connected":
            self._connected.set()
        else:
            self._connected.clear()
        log.info("%s: %s", state, message)
        for callback in list(self._status):
            self._emit(callback, state, message)

    def _discovered(self, now: float) -> None:
        while not self.inbox.empty():
            event = self.inbox.get_nowait()
            if event[0] == "add":
                _, _key, label, host, port = event
                if label == self.device:
                    self._do(self.session.announced(host, port, now) if self.session.state != "idle"
                             else self.session.connect(host, port, now))
            else:
                log.info("discovery: %s", event[1])

    # -- sockets ---------------------------------------------------------------

    async def _open(self) -> None:
        if self.device and not zeroconf_installed():
            raise RuntimeError("following a device by name needs zeroconf: pip install prism-oscquery[mdns]")
        local = "0.0.0.0"
        if self.interface:
            scope = discovery_mod.scope_address(self.interface)
            local = "127.0.0.1" if scope == "localhost" else scope
        loop = asyncio.get_running_loop()
        self._udp, _ = await loop.create_datagram_endpoint(lambda: _Udp(self._datagram), local_addr=(local, 0))
        self.udp_port = self._udp.get_extra_info("sockname")[1]
        self._do(self.session.udp_bound(self.udp_port))
        if self.device:
            self._discovery = discovery_mod.Discovery(self.inbox, scope=self.interface)
        else:
            self._do(self.session.connect(self.host, self.port, time.monotonic()))

    async def _shutdown(self) -> None:
        opened, self._http, self._lanes = self._http, OpenConnections(), {}
        opened.close()                      # a reading under way would keep this thread alive
        self._do(self.session.disconnect())
        if self._discovery is not None:
            self._discovery.close()
        if self._udp is not None:
            self._udp.close()
            self._udp = None                # its transport holds this client, for good on Windows: a cycle
        task = self._ws_task
        if task is not None:
            await asyncio.wait([task], timeout=2.0)
        if self._tasks:
            await asyncio.wait(list(self._tasks), timeout=2.0)

    def _datagram(self, data, peer) -> None:
        self._do(self.session.on_udp(bytes(data), time.monotonic()))

    async def _fetch(self, a: Fetch) -> None:
        parts = urlsplit(http_url(a.host, a.port, a.path, a.query))
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        loop = asyncio.get_running_loop()

        def progress():
            loop.call_soon_threadsafe(lambda: self.session.progress(time.monotonic(), a.attempt))
        # two HTTP connections at most (R9, JB): one at a time for the tree, one at a time for the
        # values, HOST_INFO and the commands, each lane in the order asked
        lane = self._lanes.setdefault("tree" if a.purpose in DOCUMENTS else "values", asyncio.Lock())
        opened = self._http
        async with lane:
            ok, body, tag = await loop.run_in_executor(
                None, lambda: http_fetch(prefer_ipv4(a.host, a.port), a.port, target, self.session.timeout,
                                         progress, a.etag, opened))
        doc = None
        with collector_paused() if ok and isinstance(body, str) and a.purpose in DOCUMENTS \
                else contextlib.nullcontext():
            if ok and isinstance(body, str) and a.purpose in DOCUMENTS:
                # decoding is the host's work, not the device's silence: the step waits for it
                held = self.session.hold(time.monotonic(), a.attempt)
                try:
                    doc = body = await loop.run_in_executor(None, _decoded, body, lambda: opened.closed)
                finally:
                    self.session.release(held, time.monotonic())
            if a.purpose == "tree" and isinstance(doc, dict) and self.session.confirming(a.attempt) \
                    and await self._same(doc, opened):
                body = SAME_LEAVES
            actions = []
            if not opened.closed:               # else the client left meanwhile: nothing to apply
                actions = self.session.on_fetch(a.purpose, ok, body, time.monotonic(), a.path or "/", a.attempt, tag)
                # applying the reply took the host its own time
                self.session.progress(time.monotonic(), a.attempt)
                self._do(actions)
            # freed before the collector runs again, which would otherwise walk all of it
            if isinstance(doc, dict):
                # freed a node at a time, the loop running between two batches: dropped at once, the
                # document of a large tree would be one chain of deallocations with the GIL held
                for _ in jsonparts.release(doc):
                    await asyncio.sleep(0)
            for rows in [a.rows for a in actions if isinstance(a, Rebuild)]:
                # the table of names a Rebuild carries, one tuple per leaf, unused here: 21 ms at once
                # for 342,992 leaves
                while rows:
                    del rows[-jsonparts.RELEASE_BATCH:]
                    await asyncio.sleep(0)

    async def _same(self, doc, opened) -> bool:
        """Whether a tree read again has the leaves of the one held, compared
        while the loop runs. On a thread, the comparison and the frames sent
        meanwhile waited for each other: 0.7 s without a tick, 100,000 leaves."""
        steps = same_leaves(doc, self.session.tree)
        while not opened.closed:
            try:
                next(steps)
            except StopIteration as found:
                return found.value
            await asyncio.sleep(0)
        return False

    def _open_ws(self, host, port) -> None:
        self._close_ws()
        self._generation += 1
        self._ws_task = self._spawn(self._websocket(self._generation, host, port))

    def _close_ws(self) -> None:
        self._generation += 1
        if self._ws is not None:
            self._ws.close()
            self._ws = None
        elif self._ws_task is not None:
            self._ws_task.cancel()

    async def _keepalive(self, ws, heard=None) -> None:
        """A ping every KEEPALIVE seconds, without waiting for the pong of the
        last one. Any frame from the device counts as an answer (D-0113, JB,
        A; R16): a device busy with a backlog may answer its pings late, or not
        at all, but its values still come. A device from which nothing came
        for KEEPALIVE_TIMEOUT has gone without closing, whether it ever
        answered a ping or not: the connection is closed, and the session
        retries. `heard` holds the time of the last frame read from the device
        (time.monotonic()); the silence is counted from the opening."""
        heard = heard if heard is not None else [time.monotonic()]
        sent = 0
        waiting = []                     # (sent at, data) of the pings not answered yet

        def answered(data):
            def pong(f):
                waiting[:] = [w for w in waiting if w[1] != data]
                if not f.cancelled() and f.exception() is None:
                    heard[0] = max(heard[0], time.monotonic())
            return pong
        next_ping = time.monotonic() + KEEPALIVE
        while True:
            await asyncio.sleep(max(0.0, min(next_ping, heard[0] + KEEPALIVE_TIMEOUT) - time.monotonic()))
            now = time.monotonic()
            if now - heard[0] >= KEEPALIVE_TIMEOUT:
                why = f"nothing came from the device in {KEEPALIVE_TIMEOUT:g} s"
                log.info(why)
                with contextlib.suppress(ConnectionClosed):
                    await ws.close(1011, why)
                return
            if now < next_ping:
                continue
            next_ping = now + KEEPALIVE
            # a device that never answers its pings but keeps talking is kept:
            # forget the pings older than the timeout, or they would pile up
            pending = getattr(ws, "pending_pings", None)
            while waiting and now - waiting[0][0] >= KEEPALIVE_TIMEOUT:
                _, data = waiting.pop(0)
                if pending is not None:
                    pending.pop(data, None)
            data = ping_data(sent)
            try:
                waiter = await ws.ping(data)
            except ConnectionClosed:
                return
            sent += 1
            waiting.append((now, data))
            waiter.add_done_callback(answered(data))

    async def _websocket(self, generation, host, port) -> None:
        now = time.monotonic
        try:
            address = await asyncio.get_running_loop().run_in_executor(None, prefer_ipv4, host, port)
            ws = await connect(ws_url(address, port, None), compression=None, proxy=None, max_size=None, close_timeout=1,
                               open_timeout=self.session.timeout, ping_interval=None)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.info("WebSocket %s:%s: %s", host, port, e)
            if generation == self._generation:
                self._do(self.session.on_ws_close(now()))
            return
        if generation != self._generation:
            await ws.close()
            return
        # its own frames never close the connection: LISTEN waits for room (Session.flush_out)
        peer = self._ws = Outgoing(ws, lambda: None, limit=None, stopping=self._stop.is_set)
        writer = asyncio.create_task(peer.run())
        heard = [now()]
        keepalive = asyncio.create_task(self._keepalive(ws, heard))
        self._do(self.session.on_ws_open(now()))
        try:
            async for message in ws:
                heard[0] = now()
                if generation != self._generation:
                    # closing: what the device still sends is read and dropped, or its closing
                    # frame, behind it, would wait for room and the handshake for close_timeout
                    continue
                if isinstance(message, str):
                    self._do(self.session.on_ws_text(message, now()))
                else:
                    self._do(self.session.on_ws_binary(bytes(message), now()))
        except ConnectionClosed:
            pass
        finally:
            keepalive.cancel()
            why = closed(ws, "client", "device")
            log.info("WebSocket %s", why)
            if generation == self._generation:
                self.last_close = why
                self._ws = None
                writer.cancel()
                self._do(self.session.on_ws_close(now(), why=str(why)))
            else:
                await asyncio.wait([writer], timeout=2.0)
