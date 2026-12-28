# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The core's announcer, when two of this computer's addresses are on one network.

The core announces the device once per interface, each announcement asking
first whether the name is taken. Two interfaces on one network (Wi-Fi and
Ethernet, or, on Windows, one card with two IPv4 addresses, which
app/without_ctypes gives as two) hear each other: the second was told that
the name was taken, by the first, and the device was not announced at all.

Here a name said to be taken is looked up: if what holds it is this device,
by its host name, its port and its addresses, the announcement goes on.
"""

from __future__ import annotations

import asyncio

from prism_oscquery.net import announce
from prism_oscquery.net.announce import REGISTER_WAIT, SERVICE, TTL, Announcer, _on_loop, chosen, host_name

LOOK_WAIT = 2000        # ms to be told who holds a name


class DeviceName(Announcer):
    def _announce(self, name, port, interface):
        announce.quiet_gone_addresses()
        z = self._zeroconf
        if z is None:
            import zeroconf as z
            self._zeroconf = z
        self._seen = self._interfaces()
        targets = chosen(self._seen, interface)
        here = {ip for _, ips in targets for ip in ips}.union(*self._seen.values())
        opened, registered = [], []
        try:
            for iface, ips in targets:
                info = z.ServiceInfo(SERVICE, f"{name}.{SERVICE}", port=port, server=host_name(name),
                                     parsed_addresses=ips, host_ttl=TTL, other_ttl=TTL)
                opened.append((z.Zeroconf() if iface is None else z.Zeroconf(interfaces=ips), info))
            pending = [_on_loop(zc, lambda zc=zc, info=info: zc.async_register_service(info, allow_name_change=False))
                       for zc, info in opened]
            errors, heard = [], []
            for one, future in zip(opened, pending):
                try:
                    future.result(REGISTER_WAIT)
                    registered.append(one)
                except z.NonUniqueNameException:
                    heard.append(one)
                except Exception as e:
                    errors.append(e)
            if errors:
                raise errors[0]
            for zc, info in heard:
                if not self._ours(z, zc, info, here):
                    self._unregister(registered)        # goodbyes only where the name was ours
                    for other, _ in opened:
                        other.close()
                    self.inbox.put(("taken", name))
                    return
                _on_loop(zc, lambda zc=zc, info=info: zc.async_register_service(
                    info, cooperating_responders=True)).result(REGISTER_WAIT)
                registered.append((zc, info))
        except Exception:
            self._unregister(registered)
            for zc, _ in opened:
                zc.close()
            raise
        self._registered = registered
        self.inbox.put(("announced", name))

    @staticmethod
    def _ours(z, zc, info, here):
        """Whether the device that has this name on the network is this one, by another address."""
        held = z.ServiceInfo(SERVICE, info.name)
        asyncio.run_coroutine_threadsafe(
            held.async_request(zc, LOOK_WAIT, question_type=z.DNSQuestionType.QM), zc.loop).result(REGISTER_WAIT)
        return ((held.server or "").lower() == info.server.lower() and held.port == info.port
                and set(held.parsed_addresses()) <= here)
