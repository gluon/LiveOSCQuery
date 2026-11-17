# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""examples/async_host.py: a host with a thread and a model of its own,
served with the public API only, and what it shows."""

import ast
import http.client
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("websockets")

from websockets.sync.client import connect          # noqa: E402

from prism_oscquery.net import OscQueryServer       # noqa: E402
from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "async_host.py"


def test_the_example_uses_no_internal_name():
    """Nothing private of the package: no attribute or imported name that
    starts with an underscore (dunders excepted)."""
    tree = ast.parse(EXAMPLE.read_text())
    private = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr.startswith("_") and not node.attr.startswith("__"):
            private.append(f"line {node.lineno}: .{node.attr}")
        if isinstance(node, ast.ImportFrom):
            if node.module and any(part.startswith("_") and not part.startswith("__")
                                   for part in node.module.split(".")):
                private.append(f"line {node.lineno}: from {node.module}")
            private += [f"line {node.lineno}: import {a.name}" for a in node.names if a.name.startswith("_")]
    assert private == []


def load():
    spec = importlib.util.spec_from_file_location("async_host", EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.01)
    return condition()


def frames(ws, seconds=0.5):
    """(texts, values) received for `seconds`."""
    texts, values, end = [], [], time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return texts, values
        try:
            frame = ws.recv(timeout=left)
        except TimeoutError:
            return texts, values
        if isinstance(frame, str):
            texts.append(json.loads(frame))
        else:
            values += [(m.address, tuple(round(v, 3) for v in m.args)) for m in decode_packet(frame)]


@pytest.fixture
def running():
    module = load()
    server = OscQueryServer("async", http_port=0, osc_port=0, listen="localhost", announce=False)
    host = module.AsyncHost(server, tracks=3)
    with server:
        host.start()
        try:
            yield module, server, host
        finally:
            host.stop()


def test_a_meter_is_watched_only_while_listened_to(running):
    module, server, host = running
    with connect(f"ws://127.0.0.1:{server.http_port}") as ws:
        ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/tracks/0/meter"}))
        assert until(lambda: "/tracks/0/meter" in host.watched)
        _, values = frames(ws, 0.5)
        assert values and {a for a, _ in values} == {"/tracks/0/meter"}
        ws.send(json.dumps({"COMMAND": "IGNORE", "DATA": "/tracks/0/meter"}))
        assert until(lambda: "/tracks/0/meter" not in host.watched)
    assert host.watched == set()


def test_a_write_is_applied_by_the_host_later_by_its_own_rule(running):
    module, server, host = running
    url = f"ws://127.0.0.1:{server.http_port}"
    with connect(url) as writer, connect(url) as other:
        for ws in (writer, other):
            ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/tracks/1/volume"}))
        time.sleep(0.2)
        writer.send(encode_message("/tracks/1/volume", [0.95]))
        assert frames(writer)[1] == [("/tracks/1/volume", (module.MAX_VOLUME,))]     # held at the host's maximum
        assert frames(other, 0.1)[1] == [("/tracks/1/volume", (module.MAX_VOLUME,))]
        writer.send(encode_message("/tracks/1/volume", [0.5]))
        assert frames(other)[1] == [("/tracks/1/volume", (0.5,))]
        assert frames(writer, 0.2)[1] == []                                         # what it wrote: no echo
    assert [w[2] for w in host.applied_writes] == [pytest.approx(module.MAX_VOLUME), pytest.approx(0.5)]


def test_the_tree_changes_while_serving(running):
    module, server, host = running
    with connect(f"ws://127.0.0.1:{server.http_port}") as ws:
        time.sleep(0.2)
        host.later(lambda: host.add_track(3))
        texts, _ = frames(ws)
        assert ("PATH_ADDED", "/tracks/3/volume") in [(t["COMMAND"], t["DATA"]) for t in texts]
        ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/tracks/3/meter"}))
        assert until(lambda: "/tracks/3/meter" in host.watched)
        host.later(lambda: host.rename_track(3, 7))
        texts, values = frames(ws)
        assert {"COMMAND": "PATH_RENAMED", "DATA": {"OLD": "/tracks/3", "NEW": "/tracks/7"}} in texts
        _, values = frames(ws)
        assert "/tracks/7/meter" in {a for a, _ in values}                          # the LISTEN followed
        host.later(lambda: host.remove_track(7))
        texts, _ = frames(ws)
        assert {"COMMAND": "PATH_REMOVED", "DATA": "/tracks/7"} in texts


def test_the_tracks_are_published_in_bulk_with_their_descriptions(running):
    module, server, host = running
    c = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=5)
    c.request("GET", "/tracks")
    tree = json.loads(c.getresponse().read())
    c.close()
    assert sorted(tree["CONTENTS"]) == ["0", "1", "2"]
    assert tree["CONTENTS"]["2"]["DESCRIPTION"] == "Track 3"
    assert tree["CONTENTS"]["0"]["CONTENTS"]["volume"]["VALUE"] == [0.8]


def test_the_script_runs():
    env = {**os.environ, "PYTHONPATH": str(EXAMPLE.parent.parent / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, str(EXAMPLE), "--http-port", "0", "--osc-port", "0", "--no-announce",
                           "--seconds", "2"], env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert "serving async_host: 4 tracks" in done.stdout
