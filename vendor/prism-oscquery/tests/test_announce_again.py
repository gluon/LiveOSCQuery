# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The device announced again when the machine's addresses change, with a
fake zeroconf: nothing goes on the network."""

import asyncio
import queue
import threading
import time

import pytest

from prism_oscquery.net import announce as A

LOOP = asyncio.new_event_loop()
threading.Thread(target=LOOP.run_forever, daemon=True).start()


class FakeZeroconfModule:
    """What Announcer uses of python-zeroconf, recording what would be sent."""

    def __init__(self):
        self.sent = []          # (what, addresses)
        self.lock = threading.Lock()
        module = self

        class NonUniqueNameException(Exception):
            pass

        class ServiceInfo:
            def __init__(self, type_, name, port, server, parsed_addresses, host_ttl, other_ttl):
                self.name, self.port, self.addresses = name, port, list(parsed_addresses)

        class Registry:
            def __init__(self):
                self.infos = []

            def async_remove(self, info):
                for i in (info if isinstance(info, list) else [info]):
                    if i in self.infos:
                        self.infos.remove(i)

        class Zeroconf:
            def __init__(self, interfaces=None):
                self.loop, self.registry, self.interfaces = LOOP, Registry(), interfaces

            async def async_register_service(self, info, allow_name_change=False):
                self.registry.infos.append(info)
                module.record("register", info.addresses)
                return asyncio.sleep(0)

            async def async_unregister_service(self, info):
                self.registry.async_remove(info)
                module.record("goodbye", info.addresses)
                return asyncio.sleep(0)

            def close(self):
                # as python-zeroconf: the goodbyes of what is still registered
                for info in list(self.registry.infos):
                    module.record("goodbye on close", info.addresses)
                self.registry.infos = []
                module.record("close", self.interfaces)

        self.NonUniqueNameException, self.ServiceInfo, self.Zeroconf = NonUniqueNameException, ServiceInfo, Zeroconf

    def record(self, what, addresses):
        with self.lock:
            self.sent.append((what, list(addresses or [])))

    def of(self, what):
        with self.lock:
            return [a for w, a in self.sent if w == what]


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def events(inbox):
    out = []
    while not inbox.empty():
        out.append(inbox.get_nowait())
    return out


@pytest.fixture
def announced():
    zc = FakeZeroconfModule()
    ips = {"en0": ["192.0.2.10"], "en1": ["198.51.100.20"]}
    inbox = queue.SimpleQueue()
    a = A.Announcer(inbox, zeroconf_module=zc, interfaces_of=lambda: {k: list(v) for k, v in ips.items()}, watch=0.1)
    a.announce("dev", 7110, "")
    assert until(lambda: len(zc.of("register")) == 2)
    assert until(lambda: ("announced", "dev") in events(inbox))
    yield zc, ips, inbox, a
    a.close()
    a.join(3)


def test_a_change_of_address_announces_again_on_the_new_one(announced):
    zc, ips, inbox, a = announced
    ips["en0"] = ["203.0.113.30"]
    assert until(lambda: ["203.0.113.30"] in zc.of("register"), 2.0), zc.sent
    assert until(lambda: len(zc.of("register")) == 4)
    got = events(inbox) + (time.sleep(0.5) or events(inbox))
    changes = [e for e in got if e[0] == "interfaces"]
    assert len(changes) == 1 and "203.0.113.30" in changes[0][1], got
    assert ("announced", "dev") in got


def test_no_goodbye_is_sent_from_an_address_that_is_gone(announced):
    zc, ips, inbox, a = announced
    ips["en0"] = ["203.0.113.30"]
    assert until(lambda: len(zc.of("register")) == 4)
    time.sleep(0.2)
    gone = [w for w, addresses in zc.sent if w.startswith("goodbye") and "192.0.2.10" in addresses]
    assert gone == [], zc.sent
    # the address still there says goodbye before it is announced again
    assert ["198.51.100.20"] in zc.of("goodbye")


def test_nothing_happens_while_the_addresses_stay(announced):
    zc, ips, inbox, a = announced
    time.sleep(0.6)
    assert len(zc.of("register")) == 2
    assert [e for e in events(inbox) if e[0] != "announced"] == []


def test_an_interface_that_goes_away_and_comes_back(announced):
    zc, ips, inbox, a = announced
    del ips["en0"]
    assert until(lambda: len(zc.of("register")) == 3)        # en1 alone
    ips["en0"] = ["192.0.2.10"]
    assert until(lambda: len(zc.of("register")) == 5)        # both again
    assert [e for e in events(inbox) if e[0] == "error"] == []
