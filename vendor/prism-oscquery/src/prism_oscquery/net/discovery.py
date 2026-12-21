# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""mDNS discovery of OSCQuery devices (_oscjson._tcp) with python-zeroconf.

zeroconf calls back from its own threads. This module therefore never
touches a TouchDesigner operator: it only puts tuples into a thread-safe
queue, which the component drains at the start of a frame.

    ("add", key, label, host, port)
    ("remove", key)
    ("error", message)
"""

import ipaddress

from .mdns_log import quiet_gone_addresses

SERVICE = "_oscjson._tcp.local."


def local_interfaces():
    """IPv4 interfaces (address and network) of this machine, loopback excluded."""
    import ifaddr
    out = []
    for adapter in ifaddr.get_adapters():
        for ip in adapter.ips:
            if isinstance(ip.ip, str):
                try:
                    iface = ipaddress.ip_interface(f"{ip.ip}/{ip.network_prefix}")
                except ValueError:
                    continue
                if not iface.ip.is_loopback:
                    out.append(iface)
    return out


def in_scope(addresses, scope, interfaces=()):
    """The address to reach a device at, or None if it is outside `scope`:
    empty, every device (pick_address); localhost, the devices of this
    machine (one of its announced addresses is ours, or loopback); one of
    our addresses, the devices with an address on its network, reached
    there (Discovery turns an interface name into its address)."""
    if not scope:
        return pick_address(addresses, interfaces)
    parsed = []
    for a in addresses:
        try:
            parsed.append(ipaddress.ip_address(a))
        except ValueError:
            pass
    if scope in ("localhost", "127.0.0.1"):
        own = {i.ip for i in interfaces}
        if any(ip.is_loopback or ip in own for ip in parsed):
            return "127.0.0.1"
        return None
    networks = [i.network for i in interfaces if str(i.ip) == scope]
    for ip in parsed:
        if any(ip in n for n in networks):
            return str(ip)
    return None


def scope_address(scope, adapters=None):
    """The scope as in_scope() takes it: empty, localhost, or an IPv4 address
    of this machine; an interface name becomes its first IPv4 address.
    ValueError for a name or an address this machine does not have."""
    scope = scope.strip()
    if scope in ("", "localhost", "127.0.0.1"):
        return "localhost" if scope else ""
    if adapters is None:
        import ifaddr
        adapters = {a.nice_name: [ip.ip for ip in a.ips if isinstance(ip.ip, str)] for a in ifaddr.get_adapters()}
    for name, ips in sorted(adapters.items()):
        ips = [ip for ip in ips if not ip.startswith("127.")]
        if scope == name and ips:
            return ips[0]
        if scope in ips:
            return scope
    known = ", ".join(["localhost"] + sorted(n for n, ips in adapters.items()
                                              if any(not ip.startswith("127.") for ip in ips)))
    raise ValueError(f"no interface or address {scope!r} with an IPv4 address (known: {known})")


def pick_address(addresses, interfaces=()):
    """A device on this machine (it announces one of our own addresses) is
    reached on 127.0.0.1 when announced, which survives a network change.
    Otherwise prefer an IPv4 on one of our networks (a device often
    announces virtual interfaces too, unreachable from elsewhere), then
    another routable IPv4, then loopback IPv4, then IPv6."""
    own = {i.ip for i in interfaces}
    networks = [i.network for i in interfaces]
    parsed = set()
    for a in addresses:
        try:
            parsed.add(ipaddress.ip_address(a))
        except ValueError:
            pass
    if parsed & own and "127.0.0.1" in addresses:
        return "127.0.0.1"

    def rank(a):
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            return 9
        if ip.version == 4 and not ip.is_loopback and not ip.is_link_local:
            return 0 if any(ip in n for n in networks) else 1
        if ip.version == 4:
            return 2
        if not ip.is_link_local:
            return 3
        return 4
    ordered = sorted(addresses, key=rank)
    return ordered[0] if ordered else None


def unavailable(error) -> str:
    """Status note when discovery cannot start: what to install, and that a
    typed Host and Port still work."""
    if isinstance(error, ImportError):
        return ("discovery off: zeroconf is not installed; install requirements.txt in the "
                "project's venv with tdPyEnvManager. Host and Port work without it")
    return f"discovery off ({error}); Host and Port work without it"


class Discovery:
    def __init__(self, inbox, zeroconf_module=None, scope=""):
        """Lists the devices of `scope` (see in_scope); a scope this machine
        does not have raises ValueError before anything starts. The
        interfaces, and the address of a scope given as an interface name,
        are read again at each resolution: after a change of network, a
        device is placed against the networks this machine has now."""
        self.inbox = inbox
        self._fake = zeroconf_module
        if zeroconf_module is None:
            import zeroconf as zeroconf_module
        self._given = scope
        self._where()                       # raises ValueError for a scope this machine does not have
        quiet_gone_addresses()
        self._zc = zeroconf_module.Zeroconf()
        self._browser = zeroconf_module.ServiceBrowser(self._zc, SERVICE, self)

    def _where(self) -> None:
        """Read this machine's interfaces and the address of the scope now."""
        if self._fake is None:
            interfaces = local_interfaces()
            scope = scope_address(self._given)
        else:
            interfaces = getattr(self._fake, "local_interfaces", ())
            scope = scope_address(self._given, getattr(self._fake, "adapters", {}))
        self.interfaces, self.scope = tuple(interfaces), scope

    def _resolve(self, zc, type_, name):
        try:
            info = zc.get_service_info(type_, name, 2000)
        except Exception as e:
            self.inbox.put(("error", f"{name}: {e}"))
            return
        if info is None:
            self.inbox.put(("error", f"{name}: no answer"))
            return
        try:
            self._where()
        except ValueError as e:             # the interface of the scope has no address now
            self.inbox.put(("error", f"{name}: {e}"))
            return
        host = in_scope(info.parsed_addresses(), self.scope, self.interfaces)
        if host is None:
            if self.scope:
                self.inbox.put(("error", f"{name}: outside {self.scope}, not listed"))
            else:
                self.inbox.put(("error", f"{name}: no address"))
            return
        label = name[:-len(SERVICE)].rstrip(".") if name.endswith(SERVICE) else name
        self.inbox.put(("add", name, label, host, int(info.port)))

    def add_service(self, zc, type_, name):
        self._resolve(zc, type_, name)

    def update_service(self, zc, type_, name):
        self._resolve(zc, type_, name)

    def remove_service(self, zc, type_, name):
        self.inbox.put(("remove", name))

    def close(self):
        self._browser.cancel()
        self._zc.close()
