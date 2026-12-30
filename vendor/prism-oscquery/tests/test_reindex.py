# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Server.reindex(): a host that keeps its own table of leaves writes
Server.leaves and Server.values itself, then says what changed; the server
reads them as if change() had been called."""

import gc
import json
import weakref
from dataclasses import replace

from prism_oscquery.publish import ParDesc, leaf_of
from prism_oscquery.server import Server


def leaf(address, kind="Float"):
    return leaf_of(ParDesc("", address, kind, address=address))


START = ["/a/x", "/a/y", "/b/c/z", "/top"]


def by_change():
    s = Server()
    s.change({a: leaf(a) for a in START}, values={a: (0.5,) for a in START})
    return s


def by_hand():
    """The host's own table: no Leaf made by change()."""
    s = Server()
    for a in START:
        s.leaves[a], s.values[a] = leaf(a), (0.5,)
    s.reindex(added=START)
    return s


def text(s, path="/"):
    slices = s.tree_json(path)
    return None if slices is None else "".join(slices)


def test_the_containers_of_leaves_written_by_hand_are_served():
    assert json.loads(text(by_hand())) == json.loads(text(by_change()))
    assert text(by_hand(), "/b/c") == text(by_change(), "/b/c")
    assert by_hand().node("/a") == by_change().node("/a")


def test_reindex_without_arguments_reads_every_key_of_leaves():
    s = Server()
    for a in START:
        s.leaves[a], s.values[a] = leaf(a), (0.5,)
    s.reindex()
    assert text(s) == text(by_change())


def test_removed_paths_leave_the_index_and_their_json():
    s = by_hand()
    text(s)                                     # every leaf's JSON kept
    for a in ("/a/x", "/a/y"):
        del s.leaves[a]
    s.reindex(removed=["/a"])
    assert text(s, "/a") is None
    assert "/a/x" not in s._json and "/a/y" not in s._json
    expected = by_change()
    expected.change(removed=["/a"])
    assert text(s) == text(expected)


def test_a_leaf_removed_prunes_the_containers_left_empty():
    s = by_hand()
    del s.leaves["/b/c/z"]
    s.reindex(removed=["/b/c/z"])
    assert text(s, "/b") is None and text(s, "/b/c") is None


def test_renamed_paths_move_in_the_index():
    s = by_hand()
    for a in ("/a/x", "/a/y"):
        b = "/moved" + a[2:]
        old = s.leaves.pop(a)                   # the same leaf at its new address
        s.leaves[b] = replace(old, address=b, spec=replace(old.spec, address=b))
        s.values[b] = s.values.pop(a)
    s.reindex(renamed=[("/a", "/moved")])
    expected = by_change()
    expected.change(renamed=[("/a", "/moved")])
    assert json.loads(text(s)) == json.loads(text(expected))
    assert text(s, "/a") is None


def test_a_leaf_changed_in_place_is_written_again():
    s = by_hand()
    before = text(s, "/top")
    s.leaves["/top"] = leaf_of(ParDesc("", "/top", "Float", "a new description", address="/top"))
    s.reindex(added=["/top"])
    assert text(s, "/top") != before and "a new description" in text(s, "/top")


def test_reindex_changes_the_etag():
    s = by_hand()
    tag = s.etag()
    s.leaves["/new"] = leaf("/new")
    s.reindex(added=["/new"])
    assert s.etag() != tag
    tag = s.etag()
    s.reindex()
    assert s.etag() != tag


def test_reindex_sends_nothing():
    s = by_hand()
    s.ws_open("c")
    s.leaves["/new"] = leaf("/new")
    s.reindex(added=["/new"])
    assert s.flush_out() == []


# -- a leaf made on demand is not kept by a reading (0.7.0) ------------------------

class OnDemand(dict):
    """A host's table: address -> description, the Leaf made each time it is asked."""

    def __init__(self, *a):
        super().__init__(*a)
        self.made = []                          # weak references to every Leaf made

    def get(self, address, default=None):
        text = super().get(address)
        if text is None:
            return default
        leaf = leaf_of(ParDesc("", address, "Float", text, address=address))
        self.made.append(weakref.ref(leaf))
        return leaf

    def __getitem__(self, address):
        leaf = self.get(address)
        if leaf is None:
            raise KeyError(address)
        return leaf


def on_demand():
    s = Server()
    s.leaves = OnDemand((a, "one") for a in START)
    s.values = {a: (0.5,) for a in START}
    s.reindex()
    return s


def test_a_reading_of_the_tree_keeps_no_leaf():
    """One object per leaf kept is what a host with its own table avoids: on
    200,000 leaves a reading left 410,000 objects for the garbage collector
    to walk, and a full collection 61 ms long instead of 5."""
    s = on_demand()
    first = text(s)
    gc.collect()
    assert s.leaves.made and [r() for r in s.leaves.made if r() is not None] == []
    s.leaves.made.clear()
    assert text(s) == first == json.dumps(s.node("/"))


def test_the_json_kept_is_read_again_without_making_the_leaves():
    s = on_demand()
    first = text(s)
    s.leaves.made.clear()
    assert text(s) == first and s.leaves.made == []


def test_a_leaf_of_the_host_changed_in_place_and_said_is_written_again():
    s = on_demand()
    text(s)
    dict.__setitem__(s.leaves, "/top", "two")
    s.reindex(added=["/top"])
    assert json.loads(text(s))["CONTENTS"]["top"]["DESCRIPTION"] == "two"


def described(address, text):
    return ParDesc("", address, "Float", text, address=address)


def test_a_leaf_whose_attributes_change_is_written_again_by_change_and_update():
    s = Server()
    s.update([described("/a", "one"), described("/b", "one")], {"/a": (0.5,), "/b": (0.5,)})
    text(s)
    s.update([described("/a", "two"), described("/b", "one")], {"/a": (0.5,), "/b": (0.5,)})
    assert text(s) == json.dumps(s.node("/")) and '"two"' in text(s)
    s.change({"/a": leaf_of(described("/a", "three"))})
    assert text(s) == json.dumps(s.node("/")) and '"three"' in text(s)


def test_a_reading_under_way_when_the_leaves_are_replaced_leaves_no_old_json(monkeypatch):
    """update() replaces the table of the leaves while a reading, a slice at a
    time, still goes through the one before: what it writes is of its time."""
    from prism_oscquery import server
    monkeypatch.setattr(server, "SLICE", 1)
    s = Server()
    s.update([described(a, "one") for a in ("/a", "/b", "/c")], {})
    reading = s.tree_json("/")
    first = next(reading)
    s.update([described(a, "two") for a in ("/a", "/b", "/c")], {})
    whole = first + "".join(reading)
    assert json.loads(whole)["CONTENTS"]["c"]["DESCRIPTION"] == "one"
    assert text(s) == json.dumps(s.node("/"))
