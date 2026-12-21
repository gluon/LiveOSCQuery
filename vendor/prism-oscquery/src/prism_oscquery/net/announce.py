# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""mDNS announcement of the server (_oscjson._tcp) with python-zeroconf.

Announcing and withdrawing take a second or so, so they run one after the
other in a worker thread of their own. That thread never touches a
TouchDesigner operator: it only puts tuples into the queue the component
drains at the start of a frame.

    ("announced", name)
    ("taken", name)             another device on the network has the name
    ("withdrawn", name)
    ("interfaces", what changed)    the addresses changed: announced again
    ("error", message)

A name already on the network is refused, not renamed: a client that
looks the device up by name must find the name it was given. Every record
is announced with a TTL of TTL seconds instead of zeroconf's 75 minutes for
the service pointer, so that a TouchDesigner that stops without withdrawing
(a crash, a kill) disappears from browsers within that time.

Each network interface announces only its own addresses, as the system's
mDNS responders do: a client on one network is never offered the address
of another network of this machine. python-zeroconf sends the same records
on every interface it serves, so there is one Zeroconf instance per
interface, each with the addresses of its interface; a chosen interface
restricts the announcement to that one. The instances register and
withdraw together, each on its own event loop, and the worker thread waits
for them: a withdrawal returns once the three goodbye packets of every
interface are sent, before the sockets close.

Once announced, the worker reads the interfaces every WATCH seconds. When an
address appears or goes, the device is withdrawn and announced again on the
addresses of the moment: a browser on the new network finds it, and none is
offered an address that is gone. No goodbye leaves from an address that is
gone (the system would refuse it, Errno 49): there the announcement is only
dropped; elsewhere the goodbyes go as usual.

The server may listen on one address only (listen()): localhost, for this
machine only, is announced on loopback alone, which browsers of this
machine see and no other machine does; an address is announced alone, on
its interface.
"""

import queue
import re
import socket
import threading

from .mdns_log import quiet_gone_addresses

SERVICE = "_oscjson._tcp.local."
TTL = 60
WITHDRAW_WAIT = 3.0         # seconds a synchronous withdrawal may take
REGISTER_WAIT = 5.0         # probing and announcing, about 1.3 s
GOODBYE_WAIT = 2.0          # three goodbyes 125 ms apart
WATCH = 2.0                 # seconds between two readings of the interfaces, once announced


def interfaces():
    """IPv4 addresses of this machine by interface, loopback and link-local
    excluded: a client on another machine must not be offered 127.0.0.1."""
    import ifaddr
    out = {}
    for adapter in ifaddr.get_adapters():
        ips = sorted({ip.ip for ip in adapter.ips if isinstance(ip.ip, str)
                      and not ip.ip.startswith("127.") and not ip.ip.startswith("169.254.")})
        if ips:
            out[adapter.nice_name] = ips
    return out


def unavailable(error):
    """Why the device is not announced."""
    if isinstance(error, ImportError):
        return ("zeroconf is not installed; install requirements.txt in the project's venv with "
                "tdPyEnvManager. Clients still reach the server by host and port")
    return f"announcement failed ({error})"


def check_name(name):
    """None if `name` can be announced as it is, else why not."""
    if not name:
        return "the device name is empty"
    if "." in name:
        return f"the device name {name!r} contains a dot"
    if len(name.encode("utf-8")) > 63:
        return f"the device name {name!r} is longer than 63 bytes"
    return None


def host_name(name):
    """Host name of the service records, unique to this device and machine."""
    machine = socket.gethostname().split(".")[0]
    label = re.sub(r"[^a-z0-9-]+", "-", f"{name}-{machine}".lower()).strip("-") or "touchdesigner"
    return label[:63] + ".local."


class InterfaceNotFound(Exception):
    pass


LOCALHOST = ("localhost", "127.0.0.1")


def _unknown(value, groups):
    known = ", ".join(["localhost"] + sorted(groups))
    return InterfaceNotFound(f"no interface or address {value!r} with an IPv4 address (known: {known})")


def chosen(groups, interface):
    """The interfaces to announce on, as (name, addresses): all of them, the
    one named, the one that holds an address (that address alone), or
    loopback for localhost. No interface with an address at all: loopback
    only, on zeroconf's default sockets (name None)."""
    if interface in LOCALHOST:
        return [("localhost", ["127.0.0.1"])]
    if interface:
        if interface in groups:
            return [(interface, groups[interface])]
        for name, ips in sorted(groups.items()):
            if interface in ips:
                return [(name, [interface])]
        raise _unknown(interface, groups)
    if not groups:
        return [(None, ["127.0.0.1"])]
    return sorted(groups.items())


def listen(value, interfaces_of=interfaces):
    """Where the server listens, from the Listen parameter, as (address for
    the DATs, interface to announce on): ("", "") every interface,
    ("127.0.0.1", "localhost") this machine only, an interface's first IPv4
    address or the address given, announced alone. The interfaces are read
    only for a name or an address, so that localhost needs no ifaddr."""
    value = value.strip()
    if not value:
        return "", ""
    if value in LOCALHOST:
        return "127.0.0.1", "localhost"
    groups = interfaces_of()
    if value in groups:
        return groups[value][0], groups[value][0]
    if any(value in ips for ips in groups.values()):
        return value, value
    raise _unknown(value, groups)


def changes(before, after):
    """What changed between two readings of the interfaces, in one line."""
    out = []
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        if old != new:
            out.append(f"{name} {' '.join(old) if old else 'none'} -> {' '.join(new) if new else 'none'}")
    return "; ".join(out)


def _addresses(info):
    """The addresses a ServiceInfo announces."""
    parsed = getattr(info, "parsed_addresses", None)
    return parsed() if callable(parsed) else list(getattr(info, "addresses", []))


def _forget(zc, info):
    """Take `info` out of `zc` without a goodbye: closing `zc` then sends
    nothing from an address that is gone."""
    import asyncio

    async def remove():
        zc.registry.async_remove(info)
    try:
        asyncio.run_coroutine_threadsafe(remove(), zc.loop).result(GOODBYE_WAIT)
    except Exception:
        pass


def _on_loop(zc, make):
    """Run the coroutine `make()` on the event loop of `zc` and wait for the
    awaitable it starts there, from the calling (worker) thread. asyncio is
    imported here, on the worker thread, as zeroconf is: imported while
    TouchDesigner loads this DAT as a module, it was left half initialised
    and the module failed to load."""
    import asyncio

    async def started_and_done():
        await (await make())
    return asyncio.run_coroutine_threadsafe(started_and_done(), zc.loop)


class Announcer:
    def __init__(self, inbox, zeroconf_module=None, interfaces_of=interfaces, watch=WATCH):
        self.inbox = inbox
        self._zeroconf = zeroconf_module
        self._interfaces = interfaces_of
        self.watch = watch
        self._announced = None      # (name, port, interface) while announced
        self._seen = None           # the interfaces it was announced with
        self._jobs = queue.Queue()
        self._registered = []       # (zeroconf instance, service info), one per interface
        self._thread = threading.Thread(target=self._run, name="oscquery announce", daemon=True)
        self._thread.start()

    def announce(self, name, port, interface=""):
        self._jobs.put(("announce", name, int(port), interface or ""))

    def withdraw(self, wait=False):
        """Withdraw the announcement. With `wait`, return once it is done or
        after WITHDRAW_WAIT seconds: for the exit of TouchDesigner."""
        done = threading.Event()
        self._jobs.put(("withdraw", done))
        if wait:
            done.wait(WITHDRAW_WAIT)

    def close(self):
        """Withdraw the announcement, then end the thread: for a server that
        goes away. What is already queued comes first."""
        self._jobs.put(("close",))

    def join(self, timeout=None):
        """Wait for the end of the thread, after close()."""
        self._thread.join(timeout)

    def _run(self):
        while True:
            try:
                job = self._jobs.get(timeout=self.watch)
            except queue.Empty:
                try:
                    self._check()
                except Exception as e:
                    self.inbox.put(("error", str(e) if isinstance(e, InterfaceNotFound) else unavailable(e)))
                continue
            try:
                self._withdraw()
                self._announced = None
                if job[0] == "announce":
                    self._announced = (job[1], job[2], job[3])
                    self._announce(job[1], job[2], job[3])
                elif job[0] == "withdraw":
                    job[1].set()
            except Exception as e:
                self.inbox.put(("error", str(e) if isinstance(e, InterfaceNotFound) else unavailable(e)))
                if job[0] == "withdraw":
                    job[1].set()
            if job[0] == "close":
                return

    def _announce(self, name, port, interface):
        quiet_gone_addresses()
        z = self._zeroconf
        if z is None:
            import zeroconf as z
            self._zeroconf = z
        self._seen = self._interfaces()
        targets = chosen(self._seen, interface)
        started, pending = [], []
        try:
            for iface, ips in targets:
                info = z.ServiceInfo(SERVICE, f"{name}.{SERVICE}", port=port, server=host_name(name),
                                     parsed_addresses=ips, host_ttl=TTL, other_ttl=TTL)
                zc = z.Zeroconf() if iface is None else z.Zeroconf(interfaces=ips)
                started.append((zc, info))
                pending.append(_on_loop(zc, lambda zc=zc, info=info: zc.async_register_service(
                    info, allow_name_change=False)))
            registered, errors = [], []
            for reg, f in zip(started, pending):
                try:
                    f.result(REGISTER_WAIT)
                    registered.append(reg)
                except Exception as e:
                    errors.append(e)
        except Exception:
            for zc, _ in started:
                zc.close()
            raise
        if errors:
            # goodbyes only where the name was ours; elsewhere it may be
            # another device's
            self._unregister(registered)
            for zc, _ in started:
                zc.close()
            if any(isinstance(e, z.NonUniqueNameException) for e in errors):
                self.inbox.put(("taken", name))
                return
            raise errors[0]
        self._registered = registered
        self.inbox.put(("announced", name))

    def _unregister(self, registered):
        """Goodbyes on every interface, waited for, then the sockets close."""
        pending = []
        for zc, info in registered:
            try:
                pending.append(_on_loop(zc, lambda zc=zc, info=info: zc.async_unregister_service(info)))
            except Exception:
                pass
        try:
            for f in pending:
                try:
                    f.result(GOODBYE_WAIT)
                except Exception:
                    pass
        finally:
            for zc, _ in registered:
                zc.close()

    def _check(self):
        """The interfaces changed since the announcement: announce again."""
        if self._announced is None:
            return
        current = self._interfaces()
        if current == self._seen:
            return
        self.inbox.put(("interfaces", changes(self._seen or {}, current)))
        here = {ip for ips in current.values() for ip in ips}
        self._withdraw(here, quiet=True)
        self._announce(*self._announced)

    def _withdraw(self, here=None, quiet=False):
        """Withdraw the announcement: goodbyes where the address is still
        `here` (every address when None), dropped without one elsewhere."""
        if not self._registered:
            return
        registered, self._registered = self._registered, []
        gone = [(zc, info) for zc, info in registered
                if here is not None and not set(_addresses(info)) <= here]
        self._unregister([r for r in registered if r not in gone])
        for zc, info in gone:
            _forget(zc, info)
            zc.close()
        if not quiet:
            name = registered[0][1].name
            self.inbox.put(("withdrawn", name[:-len(SERVICE) - 1]))
