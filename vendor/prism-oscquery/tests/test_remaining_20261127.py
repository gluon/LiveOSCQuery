# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The findings of the 2026-11-27 review left after the first series (PO-11,
PO-12, PO-13), and the gaps the frames of the PRISM OSCQuery specification
found (r02, r04, r05, r09), each one reproduced, then fixed.

- PO-11, r04: the keys of an HTTP query in lower case, and several attributes
  in one query.
- r05: a value written to a write-only leaf is not relayed to the clients
  that listen to it.
- r02 (JB, R2, A): a write equal to the last value received always goes;
  only the repeat of the client's own last write may be filtered.
- r09 (JB, R9, A): two HTTP connections at most for a client, one lane for
  the tree, one for the values, HOST_INFO and the commands.
- PO-12: the interfaces of a discovery limited to one are read again at each
  resolution, so that a change of network does not put every device outside.
- PO-13: close() ends an HTTP reading under way.
"""

import asyncio
import ipaddress
import json
import queue
import socket
import threading
import time

import pytest

from prism_oscquery import server as core
from prism_oscquery.osc import decode_packet, encode_message
from prism_oscquery.publish import ParDesc, leaf_of
from prism_oscquery.server import SendBinary
from prism_oscquery.session import Fetch, Session

LAN = "192.0.2.10"


def of(actions, kind):
    return [a for a in actions if isinstance(a, kind)]


# -- PO-11, r04: the keys of an HTTP query -----------------------------------

def served():
    s = core.Server(name="h")
    s.change({"/f": leaf_of(ParDesc("", "/f", "Float", address="/f")),
              "/w": leaf_of(ParDesc("", "/w", "Float", address="/w", writeonly=True))},
             (), {"/f": (0.5,), "/w": (0.25,)})
    return s


@pytest.mark.parametrize("key", ["host_info", "Host_Info", "HOST_INFO"])
def test_host_info_in_lower_case_is_host_info(key):
    r = served().http("/", {key: ""}, now=1.0)
    assert r.code == 200 and json.loads(r.body)["NAME"] == "h"


def test_peers_in_lower_case_is_peers():
    s = served()
    assert s.http("/", {"peers": ""}, now=1.0).body == s.http("/", {"PEERS": ""}, now=1.0).body
    assert s.http("/", {"peers": ""}, now=1.0).code == 200


@pytest.mark.parametrize("key", ["value", "Value"])
def test_value_in_lower_case_is_value(key):
    r = served().http("/f", {key: ""})
    assert r.code == 200 and json.loads(r.body) == {"VALUE": [0.5]}


def test_several_attributes_in_one_query_are_all_answered():
    """As on the WebSocket: one object holding every attribute asked that the
    node has."""
    r = served().http("/f", {"VALUE": "", "TYPE": ""})
    assert r.code == 200 and json.loads(r.body) == {"VALUE": [0.5], "TYPE": "f"}


def test_the_value_of_a_write_only_leaf_is_never_answered_beside_another_attribute():
    s = served()
    assert s.http("/w", {"value": ""}).code == 204
    r = s.http("/w", {"VALUE": "", "TYPE": ""})
    assert r.code == 200 and json.loads(r.body) == {"TYPE": "f"}


# -- r05: a write-only leaf is not streamed ----------------------------------

def test_a_value_written_to_a_write_only_leaf_is_not_relayed():
    s = served()
    for c in ("a", "b"):
        s.ws_open(c)
        s.ws_text(c, json.dumps({"COMMAND": "LISTEN", "DATA": "/w"}))
        s.ws_text(c, json.dumps({"COMMAND": "LISTEN", "DATA": "/f"}))
    s.flush_out()
    s.ws_binary("b", encode_message("/w", [0.75], "f"))
    s.ws_binary("b", encode_message("/f", [0.75], "f"))
    applied = s.flush_in()
    assert ("/w", (0.75,)) in [u for a in of(applied, core.SetValues) for u in a.updates]
    sent = [(m.address, m.args) for a in of(s.flush_out(), SendBinary) if a.client == "a"
            for m in decode_packet(a.data)]
    assert sent == [("/f", (0.75,))]


def test_a_write_only_leaf_bounded_is_not_sent_back_to_its_writer():
    s = core.Server(name="h")
    s.change({"/w": leaf_of(ParDesc("", "/w", "Float", address="/w", writeonly=True,
                                    min=(0.0,), max=(1.0,), clamp_min=(True,), clamp_max=(True,)))},
             (), {"/w": (0.25,)})
    s.ws_open("b")
    s.ws_binary("b", encode_message("/w", [5.0], "f"))
    s.flush_in()
    assert of(s.flush_out(), SendBinary) == []


def test_a_write_only_leaf_written_by_a_deferring_host_is_not_relayed():
    s = served()
    s.defer_writes = True
    for c in ("a", "b"):
        s.ws_open(c)
        s.ws_text(c, json.dumps({"COMMAND": "LISTEN", "DATA": "/w"}))
    s.flush_out()
    s.ws_binary("b", encode_message("/w", [0.75], "f"))
    (w,) = of(s.flush_in(), core.Written)
    s.applied(w.address, (0.75,), w.origin, w.values)
    assert of(s.flush_out(), SendBinary) == []


# -- r02: a write equal to the last value received goes -----------------------

def following(demo_tree, demo_host_info, listening):
    s = Session(listening=listening)
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    s.on_ws_open(now=0.3)
    return s


def written(actions):
    return [(m.address, m.args) for a in actions if hasattr(a, "data") for m in decode_packet(a.data)]


def test_a_write_equal_to_the_last_value_received_is_sent(demo_tree, demo_host_info):
    """The frame r02-write-back-to-last-received: the device sends 0.75, the
    client writes 0.75."""
    s = following(demo_tree, demo_host_info, ["/manual/level"])
    s.on_ws_binary(encode_message("/manual/level", [0.75], "f"), now=1.0)
    s.flush_in(now=1.0)
    s.user_change("/manual/level", [0.75])
    assert written(s.flush_out(now=1.1)) == [("/manual/level", (0.75,))]


def test_a_write_equal_to_the_value_of_the_tree_of_a_leaf_listened_to_is_sent(demo_tree, demo_host_info):
    s = following(demo_tree, demo_host_info, ["/ui/gain"])
    s.user_change("/ui/gain", [-12.0])
    assert written(s.flush_out(now=1.0)) == [("/ui/gain", (-12.0,))]


def test_the_repeat_of_its_own_last_write_is_still_filtered_on_a_leaf_listened_to(demo_tree, demo_host_info):
    s = following(demo_tree, demo_host_info, ["/ui/gain"])
    s.user_change("/ui/gain", [-3.0])
    assert written(s.flush_out(now=1.0)) == [("/ui/gain", (-3.0,))]
    s.user_change("/ui/gain", [-3.0])
    assert written(s.flush_out(now=2.0)) == []


def test_its_own_last_write_goes_again_once_the_device_said_another_value(demo_tree, demo_host_info):
    s = following(demo_tree, demo_host_info, ["/ui/gain"])
    s.user_change("/ui/gain", [-3.0])
    s.flush_out(now=1.0)
    s.on_ws_binary(encode_message("/ui/gain", [-6.0], "f"), now=2.5)
    s.flush_in(now=2.5)
    s.user_change("/ui/gain", [-3.0])
    assert written(s.flush_out(now=2.6)) == [("/ui/gain", (-3.0,))]


def test_a_read_only_leaf_given_its_value_received_is_still_silent(demo_tree, demo_host_info):
    tree = json.loads(json.dumps(demo_tree))
    tree["CONTENTS"]["ui"]["CONTENTS"]["gain"]["ACCESS"] = 1
    s = following(tree, demo_host_info, ["/ui/gain"])
    assert s.user_change("/ui/gain", [-12.0]) == []
    assert s.user_change("/ui/gain", [-3.0]) != []          # refused, and logged


# -- r09: two HTTP connections at most ---------------------------------------

def test_a_client_never_has_more_than_one_http_connection_per_lane(monkeypatch):
    """Twelve values read again after LISTEN and two readings of the tree,
    all asked at once: one connection at a time for the tree, one for the
    rest."""
    pytest.importorskip("websockets")
    from prism_oscquery.net import client as net_client

    lock, open_, most = threading.Lock(), {"tree": 0, "values": 0}, {"all": 0, "tree": 0, "values": 0}

    def fake(host, port, target, timeout, progress=None, etag=None, opened=None):
        lane = "values" if "?" in target else "tree"
        with lock:
            open_[lane] += 1
            most[lane] = max(most[lane], open_[lane])
            most["all"] = max(most["all"], open_["tree"] + open_["values"])
        time.sleep(0.05)
        with lock:
            open_[lane] -= 1
        return False, "refused by the test", None

    monkeypatch.setattr(net_client, "http_fetch", fake)
    c = net_client.OscQueryClient(host="127.0.0.1", port=9)          # never started

    async def main():
        asks = [Fetch("listened", "127.0.0.1", 9, f"/p/{i:02}", "VALUE") for i in range(12)]
        asks += [Fetch("tree", "127.0.0.1", 9), Fetch("host_info", "127.0.0.1", 9, "/", "HOST_INFO"),
                 Fetch("tree", "127.0.0.1", 9)]
        await asyncio.gather(*(c._fetch(a) for a in asks))
    asyncio.run(main())
    assert most == {"all": 2, "tree": 1, "values": 1}


# -- PO-12: the interfaces of a discovery are read again ----------------------

class FakeZeroconf:
    """A zeroconf module whose network can change."""

    def __init__(self, ip, prefix=24):
        self.move(ip, prefix)
        self.devices = {}
        fake = self

        class Zeroconf:
            def get_service_info(self, type_, name, timeout):
                addresses, port = fake.devices[name]

                class Info:
                    def parsed_addresses(self):
                        return list(addresses)
                Info.port = port
                return Info()

            def close(self):
                pass

        class ServiceBrowser:
            def __init__(self, zc, type_, listener):
                pass

            def cancel(self):
                pass
        self.Zeroconf, self.ServiceBrowser = Zeroconf, ServiceBrowser

    def move(self, ip, prefix=24):
        self.adapters = {"en0": [ip], "lo0": ["127.0.0.1"]}
        self.local_interfaces = [ipaddress.ip_interface(f"{ip}/{prefix}")]


def test_a_discovery_limited_to_an_interface_follows_a_change_of_network():
    from prism_oscquery.net import discovery

    zc = FakeZeroconf("192.168.1.5")
    inbox = queue.SimpleQueue()
    d = discovery.Discovery(inbox, zeroconf_module=zc, scope="en0")
    zc.devices["dev._oscjson._tcp.local."] = (["192.168.1.9"], 5678)
    d.add_service(d._zc, discovery.SERVICE, "dev._oscjson._tcp.local.")
    assert inbox.get_nowait() == ("add", "dev._oscjson._tcp.local.", "dev", "192.168.1.9", 5678)
    zc.move("10.0.0.5")                     # the same interface, on another network
    zc.devices["dev._oscjson._tcp.local."] = (["10.0.0.9"], 5678)
    d.update_service(d._zc, discovery.SERVICE, "dev._oscjson._tcp.local.")
    assert inbox.get_nowait() == ("add", "dev._oscjson._tcp.local.", "dev", "10.0.0.9", 5678)


def test_a_discovery_whose_interface_lost_its_address_says_so():
    from prism_oscquery.net import discovery

    zc = FakeZeroconf("192.168.1.5")
    inbox = queue.SimpleQueue()
    d = discovery.Discovery(inbox, zeroconf_module=zc, scope="en0")
    zc.adapters = {"lo0": ["127.0.0.1"]}
    zc.local_interfaces = []
    zc.devices["dev._oscjson._tcp.local."] = (["10.0.0.9"], 5678)
    d.add_service(d._zc, discovery.SERVICE, "dev._oscjson._tcp.local.")
    kind, message = inbox.get_nowait()
    assert kind == "error" and "en0" in message


# -- PO-13: close() ends an HTTP reading under way ----------------------------

def test_close_ends_an_http_reading_under_way():
    """A device that accepts the connection and never answers: the reading
    of HOST_INFO waits for bytes. close() must not leave the thread of the
    client behind it."""
    pytest.importorskip("websockets")
    from prism_oscquery.net import OscQueryClient

    mute = socket.socket()
    mute.bind(("127.0.0.1", 0))
    mute.listen(8)
    accepted = []
    stop = threading.Event()

    def accept():
        mute.settimeout(0.1)
        while not stop.is_set():
            try:
                accepted.append(mute.accept()[0])
            except OSError:
                pass
    t = threading.Thread(target=accept, daemon=True)
    t.start()
    c = OscQueryClient(host="127.0.0.1", port=mute.getsockname()[1])
    c.session.timeout = 60.0
    try:
        c.start()
        end = time.monotonic() + 3
        while not accepted and time.monotonic() < end:
            time.sleep(0.01)
        assert accepted
        thread = c.owner
        t0 = time.monotonic()
        c.close()
        took = time.monotonic() - t0
        assert not thread.is_alive() and took < 2.0
    finally:
        stop.set()
        t.join(1)
        for s in accepted:
            s.close()
        mute.close()
