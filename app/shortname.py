# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The short address of the app: myliveset.local, typed in a browser, and nothing else.

Two parts, each of which may be missing without the other:

- ShortName announces the host name over mDNS, on every interface, as the core
  announces the device (its Announcer, vendored), with a service of its own
  (_http._tcp). A name that another computer of the network has is not taken:
  this one is myliveset-2, then myliveset-3.
- Door listens on port 80, the one a browser asks when no port is typed, and
  answers one thing: go to /app/ on the device's own port. It serves nothing
  else and reads nothing of Live. macOS lets a program that is not root listen
  there on every address, not on one; Windows has no such rule. If another
  program holds port 80, the short name works with the port:
  myliveset.local:7120/app/.

Neither is there when only this machine may connect ("network" in the settings).
"""

from __future__ import annotations

import asyncio
import os
import socket
import threading

from prism_oscquery.net import announce
from prism_oscquery.net.announce import REGISTER_WAIT, TTL, Announcer, _on_loop, chosen

from . import webapp

SERVICE = "_http._tcp.local."
PORT = 80
NAMES = 9               # myliveset, myliveset-2 ... myliveset-9
ASK_WAIT = 1600         # ms another computer has to say that a name is its own: it may keep silent 1 s after saying it
READ_WAIT = 5.0         # seconds a browser has to say what it wants
HEAD = 16384            # bytes of a request's head
CONNECTIONS = 32        # at a time


class ShortName(Announcer):
    """The core's announcer, for a host name instead of a device: `inbox`
    receives ("announced", the name got) and ("error", why).

    The name is asked for on the network first, by a question every machine
    hears: zeroconf's own check asks to be answered directly, on port 5353,
    where another responder of this computer may get the answer in its place.
    Two scripts of one computer share the name: it leads to the same address."""

    def _announce(self, name, port, interface):
        announce.quiet_gone_addresses()
        z = self._zeroconf
        if z is None:
            import zeroconf as z
            self._zeroconf = z
        self._seen = self._interfaces()
        targets = chosen(self._seen, interface)
        here = {ip for _, ips in targets for ip in ips}.union(*self._seen.values())
        opened = []
        try:
            for iface, ips in targets:
                opened.append((z.Zeroconf() if iface is None else z.Zeroconf(interfaces=ips), ips))
            for label in [name] + [f"{name}-{n}" for n in range(2, NAMES + 1)]:
                if not self._elsewhere(z, [zc for zc, _ in opened], label, here):
                    break
            else:
                raise RuntimeError(f"{name} to {name}-{NAMES} are all taken on this network")
            registered = [(zc, z.ServiceInfo(SERVICE, f"{label} {port}.{SERVICE}", port=port, server=f"{label}.local.",
                                             properties={"path": webapp.PREFIX + "/"}, parsed_addresses=ips,
                                             host_ttl=TTL, other_ttl=TTL)) for zc, ips in opened]
            pending = [_on_loop(zc, lambda zc=zc, info=info: zc.async_register_service(info, cooperating_responders=True))
                       for zc, info in registered]
            for future in pending:
                future.result(REGISTER_WAIT)
        except Exception:
            for zc, _ in opened:
                zc.close()
            raise
        self._registered = registered
        self.inbox.put(("announced", label))

    @staticmethod
    def _elsewhere(z, all_zc, label, here):
        """Whether another computer answers to this name, on one of the interfaces."""
        asked = []
        for zc in all_zc:
            one = z.AddressResolverIPv4(f"{label}.local.")
            asked.append((one, asyncio.run_coroutine_threadsafe(
                one.async_request(zc, ASK_WAIT, question_type=z.DNSQuestionType.QM), zc.loop)))
        for _, future in asked:
            future.result(REGISTER_WAIT)
        return any(set(one.parsed_addresses()) - here for one, _ in asked)


def answer(head, port, allowed):
    """The answer to the head of a request, whatever its path: the app, on the
    device's own port, under the name the browser used."""
    lines = head.decode("latin-1").split("\r\n")
    hosts = [line.split(":", 1)[1].strip() for line in lines[1:] if line.lower().startswith("host:")]
    host = hosts[0] if len(hosts) == 1 else ""
    name = host.rsplit(":", 1)[0] if host.rsplit(":", 1)[-1].isdigit() and not host.endswith("]") else host
    if lines[0].split(" ")[0] not in ("GET", "HEAD"):
        status, more = "405 Method Not Allowed", ["Allow: GET, HEAD"]
    elif not name or not allowed(host):
        status, more = "403 Forbidden", []
    else:
        # found, not moved for good: a browser would keep that for the next program on port 80
        status, more = "302 Found", [f"Location: http://{name}:{port}{webapp.PREFIX}/"]
    return "\r\n".join([f"HTTP/1.1 {status}", "Content-Length: 0", "Connection: close", "Cache-Control: no-store",
                        "X-Content-Type-Options: nosniff", *more, "", ""]).encode("latin-1")


def listening(port):
    """A socket on `port` of every IPv4 address, or OSError."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":                 # there SO_REUSEADDR would share a port already taken
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", port))
        s.listen(16)
        s.setblocking(False)
    except OSError:
        s.close()
        raise
    return s


class Door:
    """Port 80, on a thread and an event loop of its own. Raises OSError if the port is not to be had."""

    def __init__(self, to, allowed, port=PORT):
        self.to, self.allowed = to, allowed
        self._socket = listening(port)
        self.port = self._socket.getsockname()[1]
        self._loop = asyncio.new_event_loop()
        self._stop = asyncio.Event()
        self._open = 0
        self._thread = threading.Thread(target=self._run, name="liveoscquery port 80", daemon=True)
        self._thread.start()

    def close(self, wait=2.0):
        try:
            self._loop.call_soon_threadsafe(self._stop.set)
        except RuntimeError:                # already ended
            return
        self._thread.join(wait)

    def _run(self):
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve())
        finally:
            self._socket.close()
            self._loop.close()

    async def _serve(self):
        server = await asyncio.start_server(self._client, sock=self._socket, limit=HEAD)
        await self._stop.wait()
        server.close()
        rest = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for task in rest:
            task.cancel()
        await asyncio.gather(*rest, return_exceptions=True)

    async def _client(self, reader, writer):
        self._open += 1
        try:
            if self._open <= CONNECTIONS:
                head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), READ_WAIT)
                writer.write(answer(head, self.to, self.allowed))
                await asyncio.wait_for(writer.drain(), READ_WAIT)
        except (OSError, EOFError, asyncio.LimitOverrunError, asyncio.TimeoutError):
            pass                            # a browser opens connections ahead that it never uses
        finally:
            self._open -= 1
            writer.close()
