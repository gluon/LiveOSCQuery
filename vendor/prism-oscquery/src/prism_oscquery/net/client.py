# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Following an OSCQuery device from Python: the core Session on real sockets.

In a tick, local changes reach the session before received values are applied
(a local change is never lost to a value received in the same tick), then the
values received, the session's clock, and what leaves. One UDP socket, bound
from the start, is both where the values leave from and where they arrive: the
session declares it to a device that takes values over UDP.
"""

from __future__ import annotations

import asyncio
import http.client
import threading
import time
from urllib.parse import urlsplit

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from ..names import NameTable
from ..protocol import http_url, ws_url
from ..session import CloseWs, Fetch, Log, OpenWs, Rebuild, SendBinary, SendText, SendUdp, Session, SetValues, Status
from ..values import clamp
from . import discovery as discovery_mod
from .host import RATE, Host, Outgoing, flat, log, zeroconf_installed
from .server import _Udp

KEEPALIVE = 5.0             # seconds between two pings to the device
KEEPALIVE_TIMEOUT = 15.0    # seconds it has to answer one


def ping_data(n: int) -> bytes:
    return b"oscquery%d" % n


def http_get(host: str, port: int, target: str, timeout: float) -> tuple[bool, str]:
    """(True, body) for a 200, else (False, why). http.client reads chunked replies."""
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        connection.request("GET", target)
        response = connection.getresponse()
        body = response.read().decode("utf-8", "replace")
        return (True, body) if response.status == 200 else (False, f"HTTP {response.status}")
    except (OSError, http.client.HTTPException) as e:
        return False, str(e) or type(e).__name__
    finally:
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
    to localhost, an interface or one of its addresses.
    """

    def __init__(self, host: str | None = None, port: int | None = None, device: str | None = None,
                 name: str = "python", interface: str = "", rate: float = RATE):
        super().__init__(rate)
        if bool(device) == (host is not None or port is not None) or (not device and (host is None or port is None)):
            raise ValueError("give host and port, or device")
        self.host, self.port, self.device, self.interface = host, port, device, interface
        self.session = Session(names=NameTable(), client_name=name)
        self.status = ("idle", "not connected")
        self.udp_port = None
        self._values = {}
        self._parameters = {}
        self._connected = threading.Event()
        self._tree, self._status = [], []
        self._ws = None                     # Outgoing, while the WebSocket is open
        self._ws_task = None
        self._generation = 0                # of the WebSocket: an older one reports nothing
        self._udp = self._discovery = None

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
        """Write a value, from any thread. What the device refuses is logged."""
        values = flat(values)
        self._ops.put(lambda: self._set_local(address, values))

    def pulse(self, address) -> None:
        self._ops.put(lambda: self._do(self.session.user_change(address, [None])))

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
        self._do(self.session.flush_out(now))

    def _set_local(self, address, values) -> None:
        spec = self.session.specs.get(address)
        if spec is not None and len(values) == spec.size and spec.style in ("Float", "Int", "RGB", "RGBA"):
            self._values[address] = clamp(spec, values)[0]
        elif spec is not None and len(values) == spec.size and spec.style != "Pulse":
            self._values[address] = tuple(values)
        self._do(self.session.user_change(address, list(values)))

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
            elif isinstance(a, Status):
                self._set_status(a.state, a.message)
            elif isinstance(a, Log):
                log.info(a.message)

    def _rebuilt(self, a: Rebuild) -> None:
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
        self._do(self.session.disconnect())
        if self._discovery is not None:
            self._discovery.close()
        if self._udp is not None:
            self._udp.close()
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
        ok, body = await asyncio.get_running_loop().run_in_executor(
            None, http_get, a.host, a.port, target, self.session.timeout)
        self._do(self.session.on_fetch(a.purpose, ok, body, time.monotonic(), a.path or "/", a.attempt))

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

    async def _keepalive(self, ws) -> None:
        """A device that answered a ping and then stops answering has gone
        without closing: the connection is closed, and the session retries.
        One that never answered may just not do it: nothing can be told from
        its silence, so it is left alone and pings stop."""
        answered = 0
        while True:
            await asyncio.sleep(KEEPALIVE)
            try:
                waiter = await ws.ping(ping_data(answered))
                await asyncio.wait_for(waiter, KEEPALIVE_TIMEOUT)
            except TimeoutError:
                if answered:
                    log.info("the device stopped answering pings")
                    await ws.close()
                else:
                    log.info("the device does not answer pings: its silence will not be noticed")
                return
            except ConnectionClosed:
                return
            answered += 1

    async def _websocket(self, generation, host, port) -> None:
        now = time.monotonic
        try:
            ws = await connect(ws_url(host, port, None), compression=None, proxy=None, max_size=None, close_timeout=1,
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
        peer = self._ws = Outgoing(ws, lambda: None)
        writer = asyncio.create_task(peer.run())
        keepalive = asyncio.create_task(self._keepalive(ws))
        self._do(self.session.on_ws_open(now()))
        try:
            async for message in ws:
                if generation != self._generation:
                    break
                if isinstance(message, str):
                    self._do(self.session.on_ws_text(message, now()))
                else:
                    self._do(self.session.on_ws_binary(bytes(message), now()))
        except ConnectionClosed:
            pass
        finally:
            keepalive.cancel()
            log.info("WebSocket closed: code %s, %s", ws.close_code, ws.close_reason)
            if generation == self._generation:
                self._ws = None
                writer.cancel()
                self._do(self.session.on_ws_close(now()))
            else:
                await asyncio.wait([writer], timeout=2.0)
