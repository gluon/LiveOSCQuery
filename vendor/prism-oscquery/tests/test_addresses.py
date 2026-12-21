# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A leaf at the address its host chose: any depth, case kept. Parameters of
TouchDesigner still give /<page>/<name>, in lowercase."""

import json

from prism_oscquery.publish import ParDesc, leaf_of
from prism_oscquery.server import Server


def par(address, name="N", page="P"):
    return ParDesc(page, name, "Float", size=1, norm_min=(0.0,), norm_max=(1.0,), address=address)


def tree_texts(server):
    """The commands sent, but the PATH_CHANGED that ends each batch (test_path_changed.py)."""
    return [t for t in (json.loads(a.text) for a in server.flush_out() if hasattr(a, "text"))
            if t["COMMAND"] != "PATH_CHANGED"]


def texts_for(server, pars):
    server.ws_open("c", 0.0)
    server.update(pars, {})
    return [t for t in tree_texts(server) if t["COMMAND"] != "ATTRIBUTES_CHANGED"]


def test_an_explicit_address_is_kept_as_it_is():
    assert leaf_of(par("/Synth/Filter/Cutoff")).address == "/Synth/Filter/Cutoff"


def test_without_an_address_a_parameter_stays_at_page_and_name():
    assert leaf_of(ParDesc("Page", "Level", "Float", size=1)).address == "/page/level"


def test_a_deep_leaf_is_found_and_listed_under_its_containers():
    s = Server()
    s.update([par("/a/b/c")], {"/a/b/c": (0.5,)})
    assert s.node("/a/b/c")["VALUE"] == [0.5]
    assert s.node("/")["CONTENTS"]["a"]["CONTENTS"]["b"]["CONTENTS"]["c"]["FULL_PATH"] == "/a/b/c"


def test_every_container_is_added_before_its_leaf():
    texts = texts_for(Server(), [par("/a/b/c")])
    assert [(t["COMMAND"], t["DATA"]) for t in texts] == [
        ("PATH_ADDED", "/a"), ("PATH_ADDED", "/a/b"), ("PATH_ADDED", "/a/b/c")]


def test_a_leaf_at_the_root_adds_no_container():
    assert [t["DATA"] for t in texts_for(Server(), [par("/x")])] == ["/x"]


def test_containers_are_removed_after_their_leaf_the_deepest_first():
    s = Server()
    s.update([par("/a/b/c")], {})
    s.flush_out()
    s.ws_open("c", 0.0)
    s.update([], {})
    assert [(t["COMMAND"], t["DATA"]) for t in tree_texts(s)] == [
        ("PATH_REMOVED", "/a/b/c"), ("PATH_REMOVED", "/a/b"), ("PATH_REMOVED", "/a")]


def test_a_container_still_used_stays():
    s = Server()
    s.update([par("/a/b/c", "C"), par("/a/d", "D")], {})
    s.flush_out()
    s.ws_open("c", 0.0)
    s.update([par("/a/d", "D")], {})
    assert [t["DATA"] for t in tree_texts(s)] == ["/a/b/c", "/a/b"]
