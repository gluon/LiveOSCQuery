# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""LISTEN goes as fast on a machine whose cores are busy.

A host such as TouchDesigner holds the GIL most of each frame, and other
programs keep the cores busy: each time the client's thread gives the GIL
up, it may wait long to get it back. A writer that let its loop run every
64 frames (0.5.2) gave it up that often, and sent its LISTEN half as fast in
TouchDesigner while other programs ran. Here a thread of the test holds the
GIL 15 ms of every 16.7, as a host's main thread at 60 frames per second,
and processes that spin on every core make the contention: LISTEN must go
at least BUSY_RATIO as fast as without them. The device is in a process of
its own, as a device on the network is.
"""

import json
import os
import subprocess
import sys
import threading
import time

import pytest

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryClient  # noqa: E402

LEAVES = 30_000
# Here, 30,000 leaves, 10 cores. 0.5.2, the regression this test catches: 0.68
# and 0.69. 0.5.3, its fix: 1.01 to 1.05 (27 November). 0.6 on 26 November:
# 0.89 to 1.35. 0.6 at 4e4474f and 3e0410e on the night of 29 November, machine
# calm: 0.69 to 0.74, as the regression; its cause is being sought (D-0124).
BUSY_RATIO = 0.8
ROUNDS = 3                  # each condition measured this many times, alternated; the fastest of each counts
HOLD = 0.015                # seconds of every frame of 1/60 s the test's thread holds the GIL
DEVICE = """
import sys
from prism_oscquery.net import OscQueryServer
server = OscQueryServer("busy", http_port=0, osc_port=0, listen="localhost", announce=False)
with server.batch():
    for i in range(int(sys.argv[1])):
        server.add_float(f"/t/{i // 1000}/{i % 1000}", 0.0)
with server.start():
    print(server.http_port, flush=True)
    sys.stdin.read()
"""


def until(condition, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.005)
    return condition()


@pytest.fixture(scope="module")
def device():
    src = os.path.dirname(os.path.dirname(sys.modules["prism_oscquery"].__file__))
    p = subprocess.Popen([sys.executable, "-c", DEVICE, str(LEAVES)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, env={**os.environ, "PYTHONPATH": src})
    try:
        yield int(p.stdout.readline())
    finally:
        p.stdin.close()
        p.wait(30)


def host_frames(stop):
    """As a host's main thread: holds the GIL HOLD s of every frame."""
    x = 0
    while not stop.is_set():
        end = time.perf_counter() + HOLD
        while time.perf_counter() < end:
            for i in range(200):
                x += i
        time.sleep(1 / 60 - HOLD)


def listen_rate(client, addresses):
    """LISTEN per second for all `addresses`, from listen() to the last frame
    written to the WebSocket; then ignored again, the same way."""
    t0 = time.perf_counter()
    client.listen(*addresses)
    assert until(lambda: client._ask(lambda: not client.session._to_listen and not client._ws.items), 120)
    rate = len(addresses) / (time.perf_counter() - t0)
    client.ignore(*addresses)
    assert until(lambda: client._ask(lambda: not client.session._to_ignore and not client._ws.items), 120)
    return rate


@pytest.mark.xfail(sys.platform == "win32", strict=False,
                   reason="BUSY_RATIO was measured on macOS; 0.26 on a Windows virtual machine, not explained yet")
def test_listen_is_not_slowed_by_busy_cores(device):
    stop = threading.Event()
    threading.Thread(target=host_frames, args=(stop,), daemon=True).start()
    client = OscQueryClient(host="127.0.0.1", port=device, name="py", listen=()).start()
    spinners = []
    try:
        assert client.wait_connected(60)
        assert until(lambda: len(client.parameters) == LEAVES, 60)
        addresses = list(client.parameters)
        rates = {"quiet": [], "busy": []}
        for _ in range(ROUNDS):
            rates["quiet"].append(listen_rate(client, addresses))
            spinners = [subprocess.Popen([sys.executable, "-c", "while True: pass"])
                        for _ in range(os.cpu_count() or 4)]
            time.sleep(0.5)
            rates["busy"].append(listen_rate(client, addresses))
            for p in spinners:
                p.kill()
                p.wait()
            spinners = []
    finally:
        for p in spinners:
            p.kill()
        stop.set()
        client.close()
    ratio = max(rates["busy"]) / max(rates["quiet"])
    assert ratio >= BUSY_RATIO, (round(ratio, 2), {k: [round(r) for r in v] for k, v in rates.items()})
