# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""An OSCQuery device in Python: the core Server on real sockets.

HTTP and the WebSocket share one port, as the Web Server DAT gives them to the
component; OSC arrives over UDP. In a tick, received values are applied first
and local changes after them, so that a local change is never lost to a value
received in the same tick: its value then reaches every client, the writer
included.
"""

from __future__ import annotations

import asyncio
import re
import threading
import time
from urllib.parse import parse_qsl

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

from ..publish import ParDesc, leaf_of
from ..server import CloseWs, Log, Ping, Pulse, Reply, SendBinary, SendText, Server, SetValues, Trace
from ..values import clamp
from . import announce as announce_mod
from .host import MAX_QUEUED, PING, RATE, Host, Outgoing, flat, log, zeroconf_installed  # noqa: F401

_ADDRESS = re.compile(r"^(/[^\s/#*,?\[\]{}]+)+$")
CLIPS = {"none": (False, False), "low": (True, False), "high": (False, True), "both": (True, True)}
HTTP_PORT, OSC_PORT = 7110, 7111
WITHDRAW_WAIT = 3.0


def _tuple(value, size) -> tuple:
    value = tuple(value) if isinstance(value, (tuple, list)) else (value,) * size
    if len(value) != size:
        raise ValueError(f"expected {size} values, got {len(value)}")
    return value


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
    """

    def __init__(self, name: str, http_port: int = HTTP_PORT, osc_port: int = OSC_PORT, listen: str = "",
                 announce: bool = True, interface: str = "", rate: float = RATE):
        super().__init__(rate)
        problem = announce_mod.check_name(name)
        if problem:
            raise ValueError(problem)
        self.name, self.http_port, self.osc_port = name, int(http_port), int(osc_port)
        self.listen, self.interface, self.announce = listen, interface, announce
        self.announced = None               # the name it is announced under, once it is
        self.core = Server(name=name, osc_port=self.osc_port)
        self._leaves, self._pars = {}, {}   # address -> Leaf, ParDesc, in the order added
        self._values = {}                   # address -> values, written on the owner's thread once started
        self._tree_changed = True
        self._lock = threading.Lock()
        self._peers = {}                    # client -> Outgoing
        self._ws = self._udp = self._announcer = None

    # -- parameters ------------------------------------------------------------

    def add_float(self, address, value=0.0, min=0.0, max=1.0, clip="none", readonly=False, description=""):
        """A float, or a vector of 2 to 4 when value is a sequence. clip says
        which of min and max bound the values; the range is published anyway."""
        size = len(value) if isinstance(value, (tuple, list)) else 1
        self._numeric(address, "Float", size, value, min, max, clip, readonly, description)

    def add_int(self, address, value=0, min=0, max=100, clip="none", readonly=False, description=""):
        size = len(value) if isinstance(value, (tuple, list)) else 1
        self._numeric(address, "Int", size, value, min, max, clip, readonly, description)

    def add_rgb(self, address, value=(0.0, 0.0, 0.0), readonly=False, description=""):
        self._numeric(address, "RGBA", 3, value, 0.0, 1.0, "none", readonly, description)

    def add_rgba(self, address, value=(0.0, 0.0, 0.0, 1.0), readonly=False, description=""):
        self._numeric(address, "RGBA", 4, value, 0.0, 1.0, "none", readonly, description)

    def add_bool(self, address, value=False, readonly=False, description=""):
        self._add(ParDesc("", address, "Toggle", description, readonly=readonly, address=address), (bool(value),))

    def add_string(self, address, value="", readonly=False, description=""):
        self._add(ParDesc("", address, "Str", description, readonly=readonly, address=address), (str(value),))

    def add_menu(self, address, names, value=None, readonly=False, description=""):
        """A string among names."""
        names = tuple(str(n) for n in names)
        if not names:
            raise ValueError("a menu needs names")
        value = names[0] if value is None else str(value)
        if value not in names:
            raise ValueError(f"{value!r} is not one of {names}")
        self._add(ParDesc("", address, "Menu", description, readonly=readonly, menu=names, address=address), (value,))

    def add_pulse(self, address, description=""):
        """An impulse: pulse() fires it; a client's arrives as values ()."""
        self._add(ParDesc("", address, "Pulse", description, address=address), None)

    def _numeric(self, address, style, size, value, lo, hi, clip, readonly, description) -> None:
        if clip not in CLIPS:
            raise ValueError(f"clip is one of {tuple(CLIPS)}")
        low, high = CLIPS[clip]
        los, his = _tuple(lo, size), _tuple(hi, size)
        desc = ParDesc("", address, style, description, size, los, his, los, his, (low,) * size, (high,) * size,
                       readonly, address=address)
        self._add(desc, _tuple(value, size))

    def _add(self, desc: ParDesc, values) -> None:
        address = desc.address
        if not _ADDRESS.match(address):
            raise ValueError(f"{address!r} is not an OSC address")
        leaf = leaf_of(desc)
        if not hasattr(leaf, "spec"):
            raise ValueError(f"{address}: {leaf.reason}")
        with self._lock:
            for other in self._leaves:
                if other == address or other.startswith(address + "/") or address.startswith(other + "/"):
                    raise ValueError(f"{address} conflicts with {other}")
            self._leaves[address], self._pars[address] = leaf, desc
            if values is not None:
                self._values[address] = self._coerce(leaf, values)
            self._tree_changed = True

    def remove(self, address) -> None:
        with self._lock:
            del self._leaves[address], self._pars[address]
            self._values.pop(address, None)
            self._tree_changed = True

    # -- values ----------------------------------------------------------------

    def set(self, address, *values) -> None:
        """Set a value, from any thread. Raises KeyError for an unknown address,
        ValueError for a value that does not fit it."""
        leaf = self._leaves[address]
        if leaf.kind == "Pulse":
            raise ValueError(f"{address} is a pulse: use pulse()")
        coerced = self._coerce(leaf, flat(values))
        self._ops.put(lambda: self._set_local(address, coerced))

    def pulse(self, address) -> None:
        leaf = self._leaves[address]
        if leaf.kind != "Pulse":
            raise ValueError(f"{address} is not a pulse")
        self._ops.put(lambda: self.core.td_pulse(address))

    def get(self, address):
        """The values of a parameter as a tuple, or None."""
        return self._values.get(address)

    def connections(self) -> dict:
        """Who follows this device, as ?PRISM_CONNECTIONS answers."""
        return self._ask(lambda: self.core.connections(time.monotonic()))

    def peers(self) -> dict:
        """Who follows this device, as ?PEERS answers."""
        return self._ask(lambda: self.core.peers(time.monotonic()))

    @staticmethod
    def _coerce(leaf, values) -> tuple:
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
        return clamp(leaf.spec, values)[0]

    def _set_local(self, address, values) -> None:
        if address in self._leaves:
            self._values[address] = values

    # -- the tick --------------------------------------------------------------

    def _open_core(self) -> None:
        self._publish()

    def _publish(self) -> None:
        with self._lock:
            pars, values = list(self._pars.values()), dict(self._values)
            self._tree_changed = False
        self._do(self.core.update(pars, values))

    def _step(self, now: float) -> None:
        self._announce_events()
        self._do(self.core.tick(now))
        self._do(self.core.flush_in(now))
        self._drain()                       # after flush_in: see the module's docstring
        if self._tree_changed:
            self._publish()
        self.core.frame_values(dict(self._values))
        self._do(self.core.flush_out())

    def _do(self, actions) -> None:
        for a in actions:
            if isinstance(a, (SendBinary, SendText)):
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
                    peer.close()
            elif isinstance(a, Trace):
                log.debug(a.message)
            elif isinstance(a, Log):
                log.info(a.message)

    # -- sockets ---------------------------------------------------------------

    async def _open(self) -> None:
        address, interface = announce_mod.listen(self.listen)
        host = address or "0.0.0.0"
        self._ws = await serve(self._client, host, self.http_port, process_request=self._http, compression=None,
                               ping_interval=None, ping_timeout=None, max_size=None, close_timeout=1)
        self.http_port = self._ws.sockets[0].getsockname()[1]
        loop = asyncio.get_running_loop()
        self._udp, _ = await loop.create_datagram_endpoint(lambda: _Udp(self._datagram), local_addr=(host, self.osc_port))
        self.osc_port = self._udp.get_extra_info("sockname")[1]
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
        if self._udp is not None:
            self._udp.close()
        if self._ws is not None:
            self._ws.close()
            await self._ws.wait_closed()

    def _http(self, connection, request):
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return None
        uri, _, query = request.path.partition("#")[0].partition("?")
        try:
            reply = self.core.http(uri, dict(parse_qsl(query, keep_blank_values=True)), time.monotonic())
        except Exception:
            log.exception("HTTP %s", request.path)
            reply = Reply(500, "Internal Server Error")
        body = reply.body.encode()
        headers = Headers([("Content-Length", str(len(body))), ("Connection", "close"),
                           ("Access-Control-Allow-Origin", "*")])
        if reply.content_type:
            headers["Content-Type"] = reply.content_type
        return Response(reply.code, reply.reason, headers, body)

    def _datagram(self, data, peer) -> None:
        self._do(self.core.udp(bytes(data), (peer[0], peer[1]), time.monotonic()))

    async def _client(self, ws) -> None:
        host, port = ws.remote_address[:2]
        client = f"{host}:{port}"
        peer = self._peers[client] = Outgoing(ws, lambda: self._do(self.core.ws_pong(client, time.monotonic())))
        self._do(self.core.ws_open(client, time.monotonic(), host, port))
        writer = asyncio.create_task(peer.run())
        try:
            async for message in ws:
                if isinstance(message, str):
                    self._do(self.core.ws_text(client, message, time.monotonic()))
                else:
                    self._do(self.core.ws_binary(client, bytes(message), time.monotonic()))
        except ConnectionClosed:
            pass
        finally:
            writer.cancel()
            del self._peers[client]
            self._do(self.core.ws_close(client))
