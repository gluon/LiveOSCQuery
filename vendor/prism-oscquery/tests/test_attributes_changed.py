# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""ATTRIBUTES_CHANGED in the client: a command that carries the node is
applied as it is, without reading anything; one that does not is read through
the one-reading-at-a-time queue of PATH_CHANGED, under its ancestor rule."""

import copy
import json

import pytest

from prism_oscquery.session import Fetch, Rebuild, Session

LAN = "192.0.2.10"


def of(actions, kind):
    return [a for a in actions if isinstance(a, kind)]


def text(kind, data):
    return json.dumps({"COMMAND": kind, "DATA": data})


@pytest.fixture
def connected(demo_tree, demo_host_info):
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    s.on_ws_open(now=0.3)
    return s


@pytest.fixture
def gain(demo_tree):
    return copy.deepcopy(demo_tree["CONTENTS"]["ui"]["CONTENTS"]["gain"])


def leaf_node(address, value=0.5, description=None):
    node = {"FULL_PATH": address, "TYPE": "f", "VALUE": value, "RANGE": [{"MIN": 0.0, "MAX": 1.0}], "ACCESS": 3}
    if description is not None:
        node["DESCRIPTION"] = description
    return node


def test_the_node_carried_is_applied_without_a_reading(connected, gain):
    gain["DESCRIPTION"] = "output level"
    gain["RANGE"] = [{"MIN": -80.0, "MAX": 6.0}]
    assert connected.on_ws_text(text("ATTRIBUTES_CHANGED", gain), now=1) == []
    a = connected.flush_in(now=1)
    assert of(a, Fetch) == []
    leaf = connected.tree.leaves["/ui/gain"]
    assert leaf.description == "output level" and (leaf.ranges[0].min, leaf.ranges[0].max) == (-80.0, 6.0)
    assert of(a, Rebuild)


def test_leaves_added_with_their_node_are_not_read_again(connected):
    """The batch of the large tree bench: PATH_ADDED with the node, then
    ATTRIBUTES_CHANGED with the same node, for 16 leaves."""
    for i in range(16):
        node = leaf_node(f"/ui/bench_{i}")
        connected.on_ws_text(text("PATH_ADDED", node), now=1)
        connected.on_ws_text(text("ATTRIBUTES_CHANGED", node), now=1)
    a = connected.flush_in(now=1)
    assert of(a, Fetch) == []
    assert all(f"/ui/bench_{i}" in connected.tree.leaves for i in range(16))


def test_the_last_node_of_the_frame_wins(connected, gain):
    first, second = copy.deepcopy(gain), copy.deepcopy(gain)
    first["DESCRIPTION"], second["DESCRIPTION"] = "first", "second"
    connected.on_ws_text(text("ATTRIBUTES_CHANGED", first), now=1)
    connected.on_ws_text(text("ATTRIBUTES_CHANGED", second), now=1)
    connected.flush_in(now=1)
    assert connected.tree.leaves["/ui/gain"].description == "second"


def test_a_node_for_a_leaf_added_after_it_in_the_frame_does_not_undo_the_addition(connected, gain):
    removal = text("PATH_REMOVED", "/ui/gain")
    gain["DESCRIPTION"] = "older"
    newer = copy.deepcopy(gain)
    newer["DESCRIPTION"] = "newer"
    for t in (text("ATTRIBUTES_CHANGED", gain), removal, text("PATH_ADDED", newer)):
        connected.on_ws_text(t, now=1)
    connected.flush_in(now=1)
    assert connected.tree.leaves["/ui/gain"].description == "newer"


def test_without_the_node_the_readings_go_one_at_a_time(connected):
    for address in ("/ui/gain", "/ui/cutoff", "/ui/voices"):
        connected.on_ws_text(text("ATTRIBUTES_CHANGED", {"FULL_PATH": address, "UNIT": ["gain.db"]}), now=1)
    a = connected.flush_in(now=1)
    assert of(a, Fetch) == [Fetch("node", LAN, 7002, "/ui/gain", attempt=1)]
    assert connected.flush_in(now=1.1) == []
    a = connected.on_fetch("node", True, json.dumps({"FULL_PATH": "/ui/gain", "TYPE": "f", "VALUE": 0.0}),
                           now=1.2, path="/ui/gain", attempt=1)
    assert of(a, Fetch) == [Fetch("node", LAN, 7002, "/ui/cutoff", attempt=1)]


def test_without_the_node_a_leaf_under_a_path_waiting_is_not_read_apart(connected):
    connected.on_ws_text(text("PATH_CHANGED", {"FULL_PATH": "/ui"}), now=1)
    connected.on_ws_text(text("ATTRIBUTES_CHANGED", {"FULL_PATH": "/ui/gain", "UNIT": ["gain.db"]}), now=1)
    a = connected.flush_in(now=1)
    assert of(a, Fetch) == [Fetch("node", LAN, 7002, "/ui", attempt=1)]
    a = connected.on_fetch("node", True, json.dumps(connected_ui(connected)), now=1.2, path="/ui", attempt=1)
    assert of(a, Fetch) == []


def test_without_the_node_a_leaf_waits_for_the_reading_of_its_ancestor(connected):
    connected.on_ws_text(text("PATH_CHANGED", {"FULL_PATH": "/ui"}), now=1)
    assert of(connected.flush_in(now=1), Fetch) == [Fetch("node", LAN, 7002, "/ui", attempt=1)]
    connected.on_ws_text(text("ATTRIBUTES_CHANGED", {"FULL_PATH": "/ui/gain", "UNIT": ["gain.db"]}), now=1.1)
    assert of(connected.flush_in(now=1.1), Fetch) == []
    a = connected.on_fetch("node", True, json.dumps(connected_ui(connected)), now=1.2, path="/ui", attempt=1)
    assert of(a, Fetch) == [Fetch("node", LAN, 7002, "/ui/gain", attempt=1)]


def connected_ui(s):
    return {"FULL_PATH": "/ui", "CONTENTS": {
        a.rsplit("/", 1)[1]: leaf_node(a) for a in s.tree.leaves if a.startswith("/ui/")}}


@pytest.mark.parametrize("removal_first", [True, False])
def test_a_node_for_a_leaf_removed_in_the_frame_does_not_bring_it_back(connected, gain, removal_first):
    removal = text("PATH_REMOVED", "/ui/gain")
    attrs = text("ATTRIBUTES_CHANGED", gain)
    for t in ([removal, attrs] if removal_first else [attrs, removal]):
        connected.on_ws_text(t, now=1)
    a = connected.flush_in(now=1)
    assert "/ui/gain" not in connected.tree.leaves
    assert of(a, Fetch) == []


def test_a_node_for_a_leaf_this_session_does_not_hold_is_read_through_the_queue(connected):
    connected.on_ws_text(text("PATH_CHANGED", {"FULL_PATH": "/ui/gain"}), now=1)
    connected.on_ws_text(text("ATTRIBUTES_CHANGED", leaf_node("/ui/unknown")), now=1)
    a = connected.flush_in(now=1)
    assert of(a, Fetch) == [Fetch("node", LAN, 7002, "/ui/gain", attempt=1)]
    assert "/ui/unknown" not in connected.tree.leaves
    a = connected.on_fetch("node", True, json.dumps(leaf_node("/ui/gain")), now=1.2, path="/ui/gain", attempt=1)
    assert of(a, Fetch) == [Fetch("node", LAN, 7002, "/ui/unknown", attempt=1)]
