# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""PATH_CHANGED and PATH_RENAMED (proposal, l. 158 to 165): every batch of
changes of the structure ends with one PATH_CHANGED at the highest path common
to what it changed (l. 160), a renaming gives one PATH_RENAMED with OLD and
NEW, and both are declared in EXTENSIONS."""

import json
import sys

import pytest

from prism_oscquery import server as core
from prism_oscquery.publish import ParDesc, leaf_of

from test_server import PARS, VALUES, par


def leaf(address):
    return leaf_of(ParDesc("", address, "Float", address=address))


def served(*addresses):
    s = core.Server(name="p")
    s.change({a: leaf(a) for a in addresses}, (), {a: (0.5,) for a in addresses})
    s.ws_open("c", 0.0)
    s.flush_out()
    return s


def commands(s):
    return [(t["COMMAND"], t["DATA"]) for t in (json.loads(a.text) for a in s.flush_out()
                                                  if isinstance(a, core.SendText))]


def changed(s):
    return [d for k, d in commands(s) if k == "PATH_CHANGED"]


@pytest.mark.parametrize("added, removed, renamed, common", [
    (["/tracks/3/volume", "/tracks/3/mute"], [], [], "/tracks/3"),
    (["/tracks/3/volume"], [], [], "/tracks/3"),                 # with its new container
    (["/tracks/0/mute"], [], [], "/tracks/0/mute"),
    ([], ["/q/x", "/q/y"], [], "/q"),                            # and the container left empty
    ([], ["/g"], [], "/g"),
    ([], ["/g/a", "/g/sub/c"], [], "/g"),
    (["/g/new"], ["/g/sub"], [], "/g"),
    (["/n/one"], ["/h"], [], "/"),
    ([], [], [("/g/a", "/g/z")], "/g"),
    ([], [], [("/q", "/r")], "/"),
    (["/g/sub/d"], [], [("/g/a", "/g/b2")], "/g"),
])
def test_a_batch_ends_with_one_path_changed_at_the_highest_common_path(added, removed, renamed, common):
    s = served("/g/a", "/g/b", "/g/sub/c", "/h", "/q/x", "/q/y", "/tracks/0/volume")
    s.change({a: leaf(a) for a in added}, removed, {a: (0.1,) for a in added}, renamed)
    got = commands(s)
    assert [d for k, d in got if k == "PATH_CHANGED"] == [common]
    assert got[-1] == ("PATH_CHANGED", common)                   # after the commands it sums up


def test_no_path_changed_without_a_change_of_the_structure():
    s = served("/g/a", "/g/b")
    s.change({}, (), {"/g/a": (0.2,)})
    s.change(described={"/g": "Group"})
    s.change({}, ["/nothing"], {})
    s.change(renamed=[("/nope", "/n")])
    assert changed(s) == []


def test_a_renaming_gives_old_and_new():
    s = served("/q/x", "/q/y")
    s.change(renamed=[("/q", "/r")])
    assert commands(s) == [("PATH_RENAMED", {"OLD": "/q", "NEW": "/r"}), ("PATH_CHANGED", "/")]


def test_the_published_comp_ends_its_batch_with_one_path_changed():
    s = core.Server()
    s.update(PARS, VALUES)
    s.ws_open("a")
    s.flush_out()
    s.update(PARS + [par("Float", "Extra", page="New")], {**VALUES, "/new/extra": (0.1,)})
    assert changed(s) == ["/new"]
    s.update([p for p in PARS if p.name != "Count"], VALUES)
    assert changed(s) == ["/"]
    s.update([par("Float", "Gain", label="Gain dB") if p.name == "Gain" else p for p in PARS
              if p.name != "Count"], VALUES)
    assert changed(s) == []                                       # an attribute: no change of structure


def test_both_are_declared():
    extensions = core.Server().host_info()["EXTENSIONS"]
    assert extensions["PATH_CHANGED"] is True and extensions["PATH_RENAMED"] is True


# -- on real sockets ------------------------------------------------------------------

pytest.importorskip("websockets")

import time                                          # noqa: E402

from websockets.sync.client import connect          # noqa: E402

from prism_oscquery.net import OscQueryServer       # noqa: E402


def texts(ws, seconds=0.5):
    out, end = [], time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return out
        try:
            frame = ws.recv(timeout=left)
        except TimeoutError:
            return out
        if isinstance(frame, str):
            out.append(json.loads(frame))


def test_a_batch_of_the_server_ends_with_one_path_changed():
    server = OscQueryServer("p", http_port=0, osc_port=0, listen="localhost", announce=False)
    for a in ("/tracks/0/volume", "/tracks/1/volume", "/h"):
        server.add_float(a, 0.5)
    with server:
        with connect(f"ws://127.0.0.1:{server.http_port}") as ws:
            time.sleep(0.2)
            with server.batch():
                server.add_float("/tracks/2/volume", 0.1)
                server.remove("/tracks/0")
            got = [(t["COMMAND"], t["DATA"]) for t in texts(ws) if t["COMMAND"] != "ATTRIBUTES_CHANGED"]
            assert got == [("PATH_REMOVED", "/tracks/0"), ("PATH_ADDED", "/tracks/2"),
                           ("PATH_ADDED", "/tracks/2/volume"), ("PATH_CHANGED", "/tracks")]
            server.rename("/tracks/1", "/tracks/7")
            assert texts(ws) == [{"COMMAND": "PATH_RENAMED", "DATA": {"OLD": "/tracks/1", "NEW": "/tracks/7"}},
                                 {"COMMAND": "PATH_CHANGED", "DATA": "/tracks"}]


def reference_common_path(paths):
    """The highest path common to `paths`, part by part, as the proposal says it."""
    split = [p.strip("/").split("/") for p in paths]
    common = []
    for parts in zip(*split):
        if any(part != parts[0] for part in parts) or not parts[0]:
            break
        common.append(parts[0])
    return "/" + "/".join(common)


@pytest.mark.parametrize("paths", [
    [], ["/"], ["/", "/a"], ["/a"], ["/a", "/a"], ["/a", "/b"],
    ["/a", "/a-b"], ["/a-b", "/a/x"], ["/a", "/a-b/x", "/a/x"], ["/a.b/x", "/a/y", "/a/z"],
    ["/g/sub", "/g/sub/c", "/g/subway"], ["/tracks/1/volume", "/tracks/10/volume"],
    ["/tracks/3/volume", "/tracks/3/mute", "/tracks/3"], ["/q/x", "/q/y", "/q"],
    ["/a/", "/a/b"], ["/x/y/z", "/x/y/z/w", "/x/y/zz"],
])
def test_the_common_path_is_the_common_parts_not_the_common_characters(paths):
    assert core._common_path(paths) == reference_common_path(paths)
    assert core._common_path(list(reversed(paths))) == reference_common_path(paths)


def python_steps(fn, *args):
    """The Python lines run, in every frame, while fn runs: the work done
    outside C."""
    steps = 0

    def trace(frame, event, arg):
        nonlocal steps
        steps += 1
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        fn(*args)
    finally:
        sys.settrace(previous)
    return steps


def tree_addresses(tracks):
    addresses = [f"/tracks/{t}/devices/{d}/parameters/{p}" for t in range(tracks) for d in range(4) for p in range(12)]
    return addresses + sorted(core._containers(addresses))


def test_the_common_path_of_a_large_tree_does_no_python_work_per_path():
    """A first publication of 342,992 leaves spent 0.70 s here, a loop in
    Python over every part of every path; the work left in Python must not
    grow with the number of paths."""
    small, large = tree_addresses(20), tree_addresses(2000)          # 1,000 and 100,000 leaves
    assert core._common_path(large) == reference_common_path(large) == "/tracks"
    assert python_steps(core._common_path, large) == python_steps(core._common_path, small)
