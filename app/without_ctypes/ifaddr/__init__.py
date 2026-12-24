# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""ifaddr's get_adapters(), read through socket, for a Python without ctypes.

Live's Python on Windows has neither ctypes nor _ctypes, and the ifaddr of
vendor/ needs them; zeroconf imports ifaddr, and the core reads the
machine's addresses with it to announce the device. app/paths.py puts the
folder above this one first on sys.path when `import ctypes` fails, so that
`import ifaddr` finds this package; elsewhere vendor/ifaddr is used.

The addresses are those of socket.gethostbyname_ex(socket.gethostname()),
read again at each call: the core compares them every 2 s to announce the
device again when they change. Each address is an adapter of its own, named
after the address: the interface's name and the network prefix are not
known this way (the prefix is given as 32). IPv4 only, and 127.0.0.1 is
always there, as the loopback interface is with ifaddr.
"""

import socket

__all__ = ["Adapter", "IP", "get_adapters"]


class IP:
    def __init__(self, ip, network_prefix, nice_name):
        self.ip = ip
        self.network_prefix = network_prefix
        self.nice_name = nice_name

    @property
    def is_IPv4(self):
        return isinstance(self.ip, str)

    @property
    def is_IPv6(self):
        return isinstance(self.ip, tuple)

    def __repr__(self):
        return f"IP(ip={self.ip!r}, network_prefix={self.network_prefix!r}, nice_name={self.nice_name!r})"


class Adapter:
    def __init__(self, name, nice_name, ips, index=None):
        self.name = name
        self.nice_name = nice_name
        self.ips = ips
        self.index = index

    def __repr__(self):
        return f"Adapter(name={self.name!r}, nice_name={self.nice_name!r}, ips={self.ips!r}, index={self.index!r})"


def addresses():
    """This machine's IPv4 addresses as its name resolves, 127.0.0.1 first."""
    try:
        found = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        found = []
    out = ["127.0.0.1"]
    for address in found:
        if address not in out:
            out.append(address)
    return out


def get_adapters(include_unconfigured=False):
    """One adapter per address, named after it."""
    return [Adapter(address, address, [IP(address, 32, address)]) for address in addresses()]
