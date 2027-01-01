# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The examples, each in a Python of its own, against each other.

The one that finds a device by its name announces it over mDNS, on loopback
only: it runs only with PRISM_MDNS_TESTS=1."""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("websockets")

HERE = Path(__file__).parent
EXAMPLES = HERE.parent / "examples"
ENV = {**os.environ, "PYTHONPATH": str(HERE.parent / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
MDNS = os.environ.get("PRISM_MDNS_TESTS") == "1"


def test_the_examples_run_against_each_other():
    device = subprocess.Popen([sys.executable, str(EXAMPLES / "server.py"), "--name", "example", "--http-port", "0",
                               "--osc-port", "0", "--listen", "localhost", "--no-announce", "--seconds", "6"],
                              env=ENV, stdout=subprocess.PIPE, text=True)
    try:
        banner = device.stdout.readline()
        port = re.search(r"WebSocket on (\d+)", banner).group(1)
        client = subprocess.run([sys.executable, str(EXAMPLES / "client.py"), "--host", "127.0.0.1", "--port", port,
                                 "--seconds", "2.5"], env=ENV, capture_output=True, text=True, timeout=20)
        assert client.returncode == 0, client.stderr
        assert "connected: example: 5 parameters" in client.stdout
        assert "/synth/wave Menu ('saw',)" in client.stdout
        assert "from the device: /synth/lfo" in client.stdout
        out, _ = device.communicate(timeout=10)
        assert device.returncode == 0
        assert "from a client: /synth/cutoff (300.0,)" in out
    finally:
        device.kill()


def example(name, *args):
    return [sys.executable, str(EXAMPLES / name), *args]


def start_device(name, seconds):
    """server.py on free ports of this machine, not announced; returns it and its HTTP port."""
    device = subprocess.Popen(example("server.py", "--name", name, "--http-port", "0", "--osc-port", "0",
                                      "--listen", "localhost", "--no-announce", "--seconds", str(seconds)),
                              env=ENV, stdout=subprocess.PIPE, text=True)
    return device, re.search(r"WebSocket on (\d+)", device.stdout.readline()).group(1)


def test_the_bridge_makes_a_parameter_of_one_device_follow_one_of_another():
    source, source_port = start_device("source", 9)
    target, target_port = start_device("target", 9)
    try:
        bridge = subprocess.run(example("bridge.py", "--source", f"127.0.0.1:{source_port}/synth/lfo",
                                        "--target", f"127.0.0.1:{target_port}/synth/cutoff", "--rescale",
                                        "--seconds", "3"),
                                env=ENV, capture_output=True, text=True, timeout=30)
        assert bridge.returncode == 0, bridge.stderr
        assert f"/synth/lfo of 127.0.0.1:{source_port} -> /synth/cutoff of 127.0.0.1:{target_port}" in bridge.stdout
        out, _ = target.communicate(timeout=20)
        written = [float(v) for v in re.findall(r"from a client: /synth/cutoff \(([-0-9.e+]+),\)", out)]
        assert len(set(written)) >= 3, out          # it follows a value that moves
        assert all(20.0 <= v <= 20000.0 for v in written)
        out, _ = source.communicate(timeout=20)
        assert "from a client" not in out           # the source is only read
    finally:
        source.kill()
        target.kill()


def test_peers_shows_who_follows_a_device_and_what_each_one_listens_to():
    device, port = start_device("watched", 12)
    client = subprocess.Popen(example("client.py", "--host", "127.0.0.1", "--port", port, "--name", "smoke_client",
                                      "--seconds", "8"), env=ENV, stdout=subprocess.PIPE, text=True)
    try:
        for line in client.stdout:                  # fetching, opening, then connected
            if line.startswith("connected: watched"):
                break
        deadline, peers = time.monotonic() + 5, None
        while time.monotonic() < deadline:
            peers = subprocess.run(example("peers.py", "--host", "127.0.0.1", "--port", port),
                                   env=ENV, capture_output=True, text=True, timeout=10)
            if "smoke_client" in peers.stdout and "/synth/cutoff" in peers.stdout:
                break
            time.sleep(0.2)
        assert peers.returncode == 0, peers.stderr
        assert "watched: 1 client" in peers.stdout
        assert re.search(r"smoke_client, 127\.0\.0\.1:\d+, listens to 5: /synth/cutoff, /synth/lfo, /synth/on, "
                         r"/synth/trigger, /synth/wave", peers.stdout), peers.stdout
    finally:
        client.kill()
        device.kill()


def test_peers_says_so_when_a_device_does_not_declare_peers():
    """A device that does not declare PEERS is not asked: here, an HTTP server that is no device at all."""
    import http.server
    import threading

    class NoPeers(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"NAME": "plain", "EXTENSIONS": {"VALUE": true}}'
            self.send_response(200 if self.path == "/?HOST_INFO" else 400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), NoPeers)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        peers = subprocess.run(example("peers.py", "--host", "127.0.0.1", "--port", str(httpd.server_port)),
                               env=ENV, capture_output=True, text=True, timeout=10)
        assert peers.returncode == 1
        assert "plain does not declare PEERS" in peers.stderr
    finally:
        httpd.shutdown()


@pytest.mark.skipif(not MDNS, reason="announces a device over mDNS on loopback: set PRISM_MDNS_TESTS=1")
def test_the_client_follows_a_device_by_its_name():
    pytest.importorskip("zeroconf")
    name = f"smoke_{os.getpid()}"
    device = subprocess.Popen(example("server.py", "--name", name, "--http-port", "0", "--osc-port", "0",
                                      "--listen", "localhost", "--seconds", "12"),
                              env=ENV, stdout=subprocess.PIPE, text=True)
    try:
        device.stdout.readline()
        client = subprocess.run(example("client.py", "--device", name, "--interface", "localhost", "--seconds", "3"),
                                env=ENV, capture_output=True, text=True, timeout=30)
        assert client.returncode == 0, client.stderr
        assert f"connected: {name}: 5 parameters" in client.stdout, client.stdout
        assert "from the device: /synth/lfo" in client.stdout
        device.communicate(timeout=20)              # withdrawn from mDNS before it ends
        assert device.returncode == 0
    finally:
        device.kill()


def test_two_players_see_the_strikes_of_each_other():
    done = subprocess.run(example("calls.py"), capture_output=True, text=True, timeout=30, env=ENV)
    assert done.returncode == 0, done.stderr
    assert sorted(done.stdout.splitlines()) == sorted(
        ["the bowl sounds: 0.5 at 0.25 0.5"] * 2 + ["bo sees a strike: 0.5"] * 2
        + ["ana sees a strike: 0.75", "bo sees a strike: 0.75", "strikes refused: 1"])
