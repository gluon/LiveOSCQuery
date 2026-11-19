# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The demo of examples/demo: its server and its client in this process, on
this machine, not announced. No optional dependency: no sound, no window, no
mDNS."""

import math
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("websockets")

sys.path.insert(0, str(Path(__file__).parent.parent / "examples" / "demo"))
import demo_client  # noqa: E402
import demo_server  # noqa: E402


def until(check, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.02)
    return check()


def near(value):
    return pytest.approx((value,), rel=1e-6, abs=1e-6)     # OSC floats are 32-bit


@pytest.fixture
def demo():
    server = demo_server.make_server("prism-demo-test", http_port=0, osc_port=0, listen="localhost",
                                     announce=False)
    with server:
        client = demo_client.make_client(host="127.0.0.1", port=server.http_port)
        with client:
            assert client.wait_connected(10)
            yield server, client


def test_what_the_client_writes_reaches_the_server(demo):
    server, client = demo
    frequency, hue = demo_client.sweep(1.0)
    assert server.get("/tone/frequency") != near(frequency) and server.get("/color/hue") != near(hue)
    demo_client.step_sweep(client, 1.0)
    assert until(lambda: server.get("/tone/frequency") == near(frequency) and server.get("/color/hue") == near(hue))

    assert server.get("/tone/on") == (False,)                  # silent at the start
    assert demo_client.press(client, " ")
    assert until(lambda: server.get("/tone/on") == (True,))
    assert demo_client.press(client, "F")
    assert until(lambda: server.get("/tone/frequency") == near(frequency * demo_client.SEMITONE))

    written = {}                                        # two keys read in the same frame add up
    assert demo_client.press(client, "F", written) and demo_client.press(client, "F", written)
    assert until(lambda: server.get("/tone/frequency") == near(frequency * demo_client.SEMITONE ** 3))


def test_what_moves_on_the_server_reaches_the_client(demo):
    server, client = demo
    seen = []
    client.on_change("/lfo/value", lambda address, values: seen.append(values[0]))
    for t in (1.0, 2.5, 5.0):
        expected = math.sin(2 * math.pi * t / demo_server.LFO_PERIOD)
        demo_server.move(server, t)
        assert until(lambda: client.get("/lfo/value") == near(expected))
        assert seen and (seen[-1],) == near(expected)
