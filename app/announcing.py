# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The core's announcer, made to last, and told of the computer's own second address.

Persistent tries again: the core announces once, and what failed then (Live
holding Python while it opens a set, a network not ready) left the device
without its name until the interfaces changed. One interface that fails, a
VPN for example, does not keep the others from being announced.

DeviceName knows two addresses of this computer on one network. The core
announces the device once per interface, each announcement asking first
whether the name is taken. Two interfaces on one network (Wi-Fi and
Ethernet, or, on Windows, one card with two IPv4 addresses, which
app/without_ctypes gives as two) hear each other: the second was told that
the name was taken, by the first, and the device was not announced at all.
Here a name said to be taken is looked up: if what holds it is this device,
by its host name, its port and its addresses, the announcement goes on.
"""

from __future__ import annotations

import asyncio

from prism_oscquery.net import announce
from prism_oscquery.net.announce import SERVICE, TTL, Announcer, InterfaceNotFound, _on_loop, chosen, host_name
from prism_oscquery.net.host import log

LOOK_WAIT = 2000        # ms to be told who holds a name
WAIT = 12.0             # seconds an interface has to announce: about 1.3, more while Live holds Python


class Persistent(Announcer):
    """An announcer that tries again, each `watch` seconds, until it is announced."""

    def __init__(self, *args, **kwargs):
        self._failed = None         # why the last try failed, None once announced or if a try would change nothing
        super().__init__(*args, **kwargs)

    def _announce(self, name, port, interface):
        try:
            self._try(name, port, interface)
        except (ImportError, InterfaceNotFound):
            self._failed = None
            raise
        except Exception as e:      # many of them have no text of their own
            self._failed = f"{type(e).__name__}: {e}".rstrip(": ")
            raise RuntimeError(f"{self._failed}; tried again every {self.watch:g} s") from e
        self._failed = None

    def _check(self):
        if self._announced is None or self._failed is None:
            return super()._check()
        before = self._failed
        try:
            self._announce(*self._announced)
        except Exception:
            if self._failed != before:
                raise               # said once for each cause

    def _open(self, interface):
        """[(zeroconf instance, ips)], one per interface."""
        announce.quiet_gone_addresses()
        if self._zeroconf is None:
            import zeroconf
            self._zeroconf = zeroconf
        z = self._zeroconf
        self._seen = self._interfaces()
        opened, error = [], None
        for iface, ips in chosen(self._seen, interface):
            try:
                opened.append((z.Zeroconf() if iface is None else z.Zeroconf(interfaces=ips), ips))
            except OSError as e:
                error = e
                log.warning("not announced on %s: %s: %s", iface, type(e).__name__, e)
        if not opened:
            raise error or OSError("no network interface")
        return opened

    @staticmethod
    def _some(registered, errors):
        """What did not work on some interfaces is said; on all of them, it is raised."""
        if errors and not registered:
            raise errors[0][1]
        for info, e in errors:
            log.warning("not announced at %s: %s: %s", ", ".join(info.parsed_addresses()), type(e).__name__, e)

    @staticmethod
    def _close(opened, but=()):
        kept = {id(zc) for zc, _ in but}
        for zc, _ in opened:
            if id(zc) not in kept:
                zc.close()


class DeviceName(Persistent):
    def _try(self, name, port, interface):
        opened = self._open(interface)
        z = self._zeroconf
        here = {ip for _, ips in opened for ip in ips}.union(*self._seen.values())
        registered, heard, errors = [], [], []
        try:
            infos = [(zc, z.ServiceInfo(SERVICE, f"{name}.{SERVICE}", port=port, server=host_name(name),
                                        parsed_addresses=ips, host_ttl=TTL, other_ttl=TTL)) for zc, ips in opened]
            pending = [_on_loop(zc, lambda zc=zc, info=info: zc.async_register_service(info, allow_name_change=False))
                       for zc, info in infos]
            for one, future in zip(infos, pending):
                try:
                    future.result(WAIT)
                    registered.append(one)
                except z.NonUniqueNameException:
                    heard.append(one)
                except Exception as e:
                    errors.append((one[1], e))
            for zc, info in heard:
                try:
                    if not self._ours(z, zc, info, here):
                        self._unregister(registered)    # goodbyes only where the name was ours
                        self._close(opened)
                        self.inbox.put(("taken", name))
                        return
                    _on_loop(zc, lambda zc=zc, info=info: zc.async_register_service(
                        info, cooperating_responders=True)).result(WAIT)
                    registered.append((zc, info))
                except Exception as e:
                    errors.append((info, e))
            self._some(registered, errors)
        except Exception:
            self._unregister(registered)
            self._close(opened)
            raise
        self._close(opened, registered)
        self._registered = registered
        self.inbox.put(("announced", name))

    @staticmethod
    def _ours(z, zc, info, here):
        """Whether the device that has this name on the network is this one, by another address."""
        held = z.ServiceInfo(SERVICE, info.name)
        asyncio.run_coroutine_threadsafe(
            held.async_request(zc, LOOK_WAIT, question_type=z.DNSQuestionType.QM), zc.loop).result(WAIT)
        return ((held.server or "").lower() == info.server.lower() and held.port == info.port
                and set(held.parsed_addresses()) <= here)
