# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Integration with the ossia-prism demo device, outside TouchDesigner.

Runs only on explicit request, never by default: set PRISM_LIVE_DEVICE to
the device's HTTP address, for instance PRISM_LIVE_DEVICE=127.0.0.1:7002,
after opening ossia.v8connector.demo.maxpat in Max and sending it
`expose oscquery 7001 7002`. The test writes /ui/voices and /manual/level
on that device and puts the previous values back.
"""

import json
import os
import socket
import time
import urllib.request

import pytest

from prism_oscquery.names import NameTable
from prism_oscquery.params import specs_for
from prism_oscquery.protocol import http_url
from prism_oscquery.tree import parse_host_info, parse_tree
from prism_oscquery.values import RepeatFilter, prepare_write

LIVE = os.environ.get("PRISM_LIVE_DEVICE", "")
HOST, _, PORT = LIVE.rpartition(":")
PORT = int(PORT) if PORT.isdigit() else 0


def get(path="/", query=None):
    with urllib.request.urlopen(http_url(HOST, PORT, path, query), timeout=2) as r:
        return json.loads(r.read())


def demo_running() -> bool:
    try:
        return get("/", "HOST_INFO").get("NAME") is not None
    except OSError:
        return False


if not LIVE:
    pytestmark = pytest.mark.skip(reason="live device test not requested (PRISM_LIVE_DEVICE unset)")
elif not demo_running():
    pytestmark = pytest.mark.skip(reason=f"no OSCQuery device at {LIVE}")


def test_live_tree_reads_like_the_recorded_fixture(demo_tree):
    live = parse_tree(get("/"))
    recorded = parse_tree(demo_tree)
    assert sorted(live.leaves) == sorted(recorded.leaves)
    for a, leaf in recorded.leaves.items():
        assert (live.leaves[a].typetags, live.leaves[a].ranges, live.leaves[a].access) == \
               (leaf.typetags, leaf.ranges, leaf.access)
    specs, skipped, _ = specs_for(live)
    t = NameTable()
    assert t.assign(specs.values()) == [] and skipped == []


def wait_value(path, expected, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = get(path, "VALUE")["VALUE"]
        if value == pytest.approx(expected):
            return value
        time.sleep(0.05)
    return get(path, "VALUE")["VALUE"]


def test_write_over_udp_follows_the_owner_clipmode():
    info = parse_host_info(get("/", "HOST_INFO"))
    assert info.osc_transport == "UDP"
    specs, _, _ = specs_for(parse_tree(get("/")))
    voices, level = specs["/ui/voices"], specs["/manual/level"]
    assert voices.clipmode() == "both" and level.clipmode() == "none"
    voices_before = get("/ui/voices", "VALUE")["VALUE"]
    level_before = get("/manual/level", "VALUE")["VALUE"]
    target = 5 if voices_before != 5 else 6
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        f = RepeatFilter()
        sock.sendto(prepare_write(voices, [target], f), (HOST, info.osc_port))
        assert wait_value("/ui/voices", target) == target
        # CLIPMODE both: 99 leaves as the owner's MAX
        packet = prepare_write(voices, [99], f)
        sock.sendto(packet, (HOST, info.osc_port))
        assert wait_value("/ui/voices", 16) == 16
        # CLIPMODE none: 2.0 leaves as is, above RANGE 0..1, and the device keeps it
        packet = prepare_write(level, [2.0], f)
        sock.sendto(packet, (HOST, info.osc_port))
        assert wait_value("/manual/level", 2.0) == pytest.approx(2.0)
    finally:
        sock.sendto(prepare_write(voices, [voices_before], RepeatFilter()), (HOST, info.osc_port))
        sock.sendto(prepare_write(level, [level_before], RepeatFilter()), (HOST, info.osc_port))
        sock.close()
    assert wait_value("/ui/voices", voices_before) == voices_before
    assert wait_value("/manual/level", level_before) == pytest.approx(level_before)
