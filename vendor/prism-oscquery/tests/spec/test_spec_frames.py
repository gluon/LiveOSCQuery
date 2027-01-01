# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The frames of the PRISM OSCQuery specification, replayed against this package.

tests/spec/frames/ is a pinned copy of spec/frames of libossia PRISM: SPEC
names where it comes from, SHA256SUMS what it holds, update_frames.py takes
another one. frames/README.md describes a frame.

Each frame is one test. OscQueryServer and OscQueryClient run on real
sockets, on the loopback; the other side of the wire is played by
spec_replay.py, which imports nothing of the package. A frame this package
is known to fail is listed in known_gaps.json with the reason: it is an
expected failure, and a failure that stops is reported, so that the list
follows the package. A reason that starts with "Intermittent:" marks a frame
that fails on some runs only: it may pass.

PRISM_SPEC_RESULTS=<file>: one line per frame is appended there, tab
separated: role/id, kind, result, detail.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

import update_frames
from spec_replay import ClientAdapter, ServerAdapter, replay

HERE = Path(__file__).parent
FRAMES = sorted((HERE / "frames").glob("*/*.json"))
KNOWN = json.loads((HERE / "known_gaps.json").read_text())


# ---------------------------------------------------------------- the pinned copy (no socket)

def test_the_pinned_copy_is_what_sha256sums_says():
    listed = {}
    for line in (HERE / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        listed[name] = digest
    found = {p.relative_to(HERE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted((HERE / "frames").rglob("*")) if p.is_file()}
    assert found == listed


def test_spec_names_the_commit_the_copy_comes_from():
    fields = dict(line.split(": ", 1) for line in (HERE / "SPEC").read_text().splitlines() if ": " in line)
    assert fields["path"] == "spec/frames"
    assert re.fullmatch(r"[0-9a-f]{40}", fields["commit"])
    assert re.fullmatch(r"\d+\.\d+\.\d+", fields["version"])
    assert fields["tag"] == "none" or fields["tag"] == f"spec/v{fields['version']}"


def _commit(repo: Path, message: str) -> str:
    git = ["git", "-C", str(repo), "-c", "user.name=spec", "-c", "user.email=spec@example.org"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", message], check=True)
    return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_update_frames_takes_the_frames_of_a_commit_and_nothing_else(tmp_path, capsys):
    repo, here = tmp_path / "libossia", tmp_path / "spec"
    (repo / "spec" / "frames" / "server").mkdir(parents=True)
    here.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "spec" / "VERSION").write_text("1.2.3\n")
    (repo / "spec" / "rules.md").write_text("not a frame\n")
    (repo / "spec" / "frames" / "README.md").write_text("the format\n")
    (repo / "spec" / "frames" / "server" / "r01-a.json").write_text('{"frame": 1}\n')
    first = _commit(repo, "one frame")
    (repo / "spec" / "frames" / "server" / "r02-b.json").write_text('{"frame": 1, "b": true}\n')
    second = _commit(repo, "two frames")
    (repo / "spec" / "frames" / "server" / "r03-not-committed.json").write_text("{}\n")
    (here / "frames").mkdir()
    (here / "frames" / "stale.json").write_text("{}\n")

    update_frames.main(["update_frames.py", str(repo), first], here=here)
    assert sorted(p.relative_to(here).as_posix() for p in (here / "frames").rglob("*") if p.is_file()) == [
        "frames/README.md", "frames/server/r01-a.json"]
    spec = (here / "SPEC").read_text()
    assert f"commit: {first}\n" in spec and "version: 1.2.3\n" in spec and "tag: none\n" in spec
    assert "path: spec/frames\n" in spec

    update_frames.main(["update_frames.py", str(repo)], here=here)         # HEAD, not the working tree
    assert sorted(p.name for p in (here / "frames" / "server").iterdir()) == ["r01-a.json", "r02-b.json"]
    assert f"commit: {second}\n" in (here / "SPEC").read_text()
    sums = dict(reversed(line.split("  ", 1)) for line in (here / "SHA256SUMS").read_text().splitlines())
    assert sums == {p.relative_to(here).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (here / "frames").rglob("*") if p.is_file()}

    subprocess.run(["git", "-C", str(repo), "tag", "spec/v1.2.3", first], check=True)
    update_frames.main(["update_frames.py", str(repo), "spec/v1.2.3"], here=here)
    assert "tag: spec/v1.2.3\n" in (here / "SPEC").read_text() and f"commit: {first}\n" in (here / "SPEC").read_text()
    subprocess.run(["git", "-C", str(repo), "tag", "spec/v9.9.9", first], check=True)
    with pytest.raises(SystemExit):                                         # a tag that is not the version it holds
        update_frames.main(["update_frames.py", str(repo), "spec/v9.9.9"], here=here)
    capsys.readouterr()


def test_every_frame_has_the_name_of_its_file_and_a_known_shape():
    assert FRAMES
    for path in FRAMES:
        frame = json.loads(path.read_text())
        assert frame["frame"] == 1 and frame["id"] == path.stem and frame["role"] == path.parent.name
        assert re.fullmatch(r"R\d+", frame["rule"]) and frame["id"].startswith(f"r{int(frame['rule'][1:]):02d}")
        assert frame.get("kind") in (None, "case", "observation", "manual")
        assert ("procedure" in frame) == (frame.get("kind") == "manual") and ("steps" in frame) != ("procedure" in frame)


def test_every_known_gap_names_a_frame_and_says_why():
    names = {f"{p.parent.name}/{p.stem}" for p in FRAMES}
    for key, why in KNOWN.items():
        assert key in names, f"{key} is not a frame"
        assert isinstance(why, str) and len(why) > 20


# ---------------------------------------------------------------- this package behind the adapters

class PrismServer(ServerAdapter):
    """OscQueryServer, loopback, not announced."""

    provides = frozenset({"host.set_many", "host.tick", "host.touch", "host.rename", "host.remove", "host.add",
                          "host.deferred_writes", "host.calls", "host.listen_calls", "host.judged_calls"})

    def __init__(self):
        self.server = None
        self.types: dict[str, str] = {}
        self.fired: dict[str, int] = {}
        self.writes: list = []
        self.called: list = []
        self.waiting: list = []

    def _add(self, address: str, leaf: dict) -> None:
        kind, access = leaf["TYPE"], leaf.get("ACCESS", 3)
        how = {"readonly": access == 1, "writeonly": access == 2}
        value = (leaf.get("VALUE") or [None])[0]
        self.types[address] = kind
        if access == 2 and "VALUE" not in leaf:         # a function (R19), whatever its TYPE
            self._add_function(address, kind, leaf)
        elif kind in ("f", "i"):
            bounds = (leaf.get("RANGE") or [{}])[0]
            lo, hi = bounds.get("MIN", -1000000), bounds.get("MAX", 1000000)
            clip = (leaf.get("CLIPMODE") or "none")
            add = self.server.add_float if kind == "f" else self.server.add_int
            cast = float if kind == "f" else int
            add(address, cast(value if value is not None else lo), min=cast(lo), max=cast(hi), clip=clip, **how)
        elif kind in ("T", "F"):
            self.server.add_bool(address, bool(value), **how)
        elif kind == "s":
            self.server.add_string(address, value or "", **how)
        elif kind == "I":
            self.server.add_pulse(address)
            self.fired[address] = 0
            self.server.on_change(address, lambda a, values: self.fired.__setitem__(a, self.fired[a] + 1))
        else:
            raise ValueError(f"{address}: TYPE {kind} is not one the frames use")

    def _add_function(self, address: str, kind: str, leaf: dict) -> None:
        self.server.add_call(address, "" if kind == "I" else kind, listen=leaf.get("LISTEN_CALLS", False))

    def start(self, tree: dict) -> int:
        from prism_oscquery.net import OscQueryServer
        self.server = OscQueryServer("spec-server", http_port=0, osc_port=0, listen="localhost", announce=False)
        for address, leaf in tree.items():
            self._add(address, leaf)
        self.server.on_call(self.called.append)
        self.server.start()
        return self.server.http_port

    def stop(self) -> None:
        if self.server is not None:
            self.server.close()
            self.server = None

    def set(self, address, value) -> None:
        self.server.set(address, *value)

    def set_many(self, values) -> None:
        # after() runs on the server's thread, and what it asks enters the core in the same tick
        self.server.after(lambda: [self.server.set(a, *v) for a, v in values.items()])

    def get(self, address):
        values = self.server.get(address)
        if values is None:
            return None
        return [bool(v) for v in values] if self.types.get(address) in ("T", "F") else list(values)

    def pulse(self, address) -> None:
        self.server.pulse(address)

    def pulses(self, address) -> int:
        return self.fired.get(address, 0)

    def touch(self, address, value) -> None:
        # the core's by_hand() is what a host calls for a control a user holds; OscQueryServer has no method for it
        self.server.after(lambda: self.server.core.by_hand(address, time.monotonic()))
        self.server.set(address, *value)

    def rename(self, old, new) -> None:
        self.server.rename(old, new)
        self.types = {(new + a[len(old):] if a == old or a.startswith(old + "/") else a): t
                      for a, t in self.types.items()}

    def remove(self, address) -> None:
        self.server.remove(address)

    def add(self, address, leaf) -> None:
        self._add(address, leaf)

    def defer_writes(self) -> None:
        self.server.on_write(self.writes.append, defer=True)

    def apply_writes(self) -> None:
        writes, self.writes = self.writes, []
        for write in writes:
            self.server.applied(write, *write.values)

    def calls(self, address) -> list:
        return [list(c.args) for c in self.called if c.address == address]

    def call(self, address, arguments) -> None:
        self.server.call(address, *arguments)

    def judge_calls(self) -> None:
        self.server.on_call(self.waiting.append, judge=True)

    def answer_call(self, address, arguments, accept) -> bool | None:
        for call in self.waiting:
            if call.address == address and list(call.args) == arguments:
                self.waiting.remove(call)
                return self.server.accept_call(call) if accept else self.server.refuse_call(call)
        return None

    def refused_calls(self) -> int:
        return self.server.calls_refused


class PrismClient(ClientAdapter):
    """OscQueryClient, which listens to nothing until the frame says so."""

    provides = frozenset({"client.udp", "client.call", "client.bind", "client.listen_calls"})

    def __init__(self):
        self.client = None
        self.udp = False

    def prepare(self, frame) -> None:
        self.udp = "client.udp" in frame.get("needs", [])

    def connect(self, port: int) -> None:
        from prism_oscquery.net import OscQueryClient
        client = OscQueryClient(host="127.0.0.1", port=port, name="spec-client", listen="none")
        if self.udp:
            client.session.write_udp = True
        self.called = []
        client.on_call(self.called.append)
        client.start()
        if not client.wait_connected(10):
            status = client.status
            client.close()
            raise RuntimeError(f"not connected after 10 s: {status}")
        self.client = client

    def disconnect(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None

    def listen(self, address) -> None:
        self.client.listen(address)

    def set(self, address, value) -> None:
        self.client.set(address, *value)

    def bind(self, address) -> None:
        """A control of the host that writes the leaf and follows it."""
        self.client.listen(address)

    def call(self, address, arguments) -> None:
        self.client.call(address, *arguments)

    def calls(self, address) -> list:
        return [list(c.args) for c in self.called if c.address == address]

    def get(self, address):
        values = self.client.get(address)
        return None if values is None else list(values)


# ---------------------------------------------------------------- one test per frame

def _record(key: str, kind: str, result: str, detail: str = "") -> None:
    out = os.environ.get("PRISM_SPEC_RESULTS")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"{key}\t{kind}\t{result}\t{detail}\n")


@pytest.mark.parametrize("path", FRAMES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_frame(path):
    pytest.importorskip("websockets")
    frame = json.loads(path.read_text())
    key, kind = f"{frame['role']}/{frame['id']}", frame.get("kind", "rule")
    result = replay(frame, PrismServer(), PrismClient())
    where = "" if result.step is None else f"step {result.step + 1}: "
    if kind == "observation" and result.status in ("pass", "fail"):
        _record(key, kind, "observed: yes" if result.status == "pass" else "observed: no", where + result.detail)
        return
    _record(key, kind, result.status, where + result.detail)
    if result.status == "manual":
        pytest.skip("manual: replayed by hand, see its procedure")
    if result.status == "not applicable":
        pytest.skip(result.detail)
    if key in KNOWN:
        if KNOWN[key].startswith("Intermittent:") and result.status == "pass":
            return
        assert result.status == "fail", f"{key} passes now: remove it from known_gaps.json"
        pytest.xfail(f"{KNOWN[key]} [{result}]")
    assert result.status == "pass", str(result)
