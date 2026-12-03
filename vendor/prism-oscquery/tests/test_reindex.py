# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Server.reindex(): a host that keeps its own table of leaves writes
Server.leaves and Server.values itself, then says what changed; the server
reads them as if change() had been called."""

import json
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
