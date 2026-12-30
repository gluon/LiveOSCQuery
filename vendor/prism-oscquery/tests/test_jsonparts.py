# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""jsonparts.loads() gives what json.loads() gives, errors included."""

import json
import random

import pytest

from prism_oscquery import jsonparts


def leaf(path, rnd):
    node = {"FULL_PATH": path, "TYPE": rnd.choice(["f", "i", "s", "T", "ff"]), "ACCESS": 3}
    if rnd.random() < 0.8:
        node["VALUE"] = rnd.choice([[0.5], [1], ["a \"quoted\" é \\ / ☃"], [True], [1e300, -0.0], [None]])
    if rnd.random() < 0.5:
        node["RANGE"] = [{"MIN": 0, "MAX": 1}]
    return node


def tree(rnd, depth=0, path=""):
    node = {"FULL_PATH": path or "/", "ACCESS": 0}
    contents = {}
    for i in range(rnd.randint(0, 6)):
        name = rnd.choice(["a", "b-c", "é", "x y", "1", "é́", 'q"'] ) + str(i)
        child = f"{path}/{name}"
        contents[name] = tree(rnd, depth + 1, child) if depth < 3 and rnd.random() < 0.4 else leaf(child, rnd)
    keys = list(node.items()) + [("CONTENTS", contents)]
    if rnd.random() < 0.3:
        keys.append(("DESCRIPTION", "x" * rnd.randint(0, 3000)))    # pushes CONTENTS past the window
    rnd.shuffle(keys)
    return dict(keys)


@pytest.mark.parametrize("seed", range(40))
@pytest.mark.parametrize("dumps", [
    json.dumps,
    lambda d: json.dumps(d, indent=2),
    lambda d: json.dumps(d, separators=(",", ":")),
    lambda d: json.dumps(d, ensure_ascii=False),
    lambda d: " \n\t" + json.dumps(d, indent="\t") + " \r\n",
])
def test_the_same_as_json_loads(seed, dumps):
    text = dumps(tree(random.Random(seed)))
    assert jsonparts.loads(text) == json.loads(text)


@pytest.mark.parametrize("text", ['{}', '{"CONTENTS": {}}', '{"CONTENTS": {"a": {}}}', '[1, 2]', '"s"', '3',
                                  'null', '{"a": 1, "a": 2}', '{"CONTENTS": {"x": 1, "x": {"CONTENTS": {}}}}',
                                  '{"CONTENTS": []}', '{"v": NaN}'])
def test_odd_documents(text):
    assert jsonparts.loads(text) == json.loads(text) or text == '{"v": NaN}'


@pytest.mark.parametrize("text", ['', '{', '{"a": 1', '{"a": 1}}', '{"a" 1}', '{"CONTENTS": {"a": {"b": }}}',
                                  '{"a": 1} x', '{1: 2}'])
def test_the_same_errors_as_json_loads(text):
    with pytest.raises(json.JSONDecodeError) as expected:
        json.loads(text)
    with pytest.raises(json.JSONDecodeError) as got:
        jsonparts.loads(text)
    assert str(got.value) == str(expected.value)


def test_no_call_decodes_more_than_a_node(monkeypatch):
    """The largest piece handed to json's decoder in one call, on a tree of
    5,000 leaves: one leaf, not the tree."""
    rnd = random.Random(1)
    doc = {"FULL_PATH": "/", "ACCESS": 0, "CONTENTS": {
        f"t{t}": {"FULL_PATH": f"/t{t}", "ACCESS": 0, "CONTENTS": {
            f"p{p}": leaf(f"/t{t}/p{p}", rnd) for p in range(100)}} for t in range(50)}}
    text = json.dumps(doc)
    sizes = []
    real = jsonparts._DECODER.raw_decode

    class Spy:
        def raw_decode(self, s, i):
            value, end = real(s, i)
            sizes.append(end - i)
            return value, end
    monkeypatch.setattr(jsonparts, "_DECODER", Spy())
    assert jsonparts.loads(text) == doc
    assert max(sizes) < 1000 < len(text) / 100, (max(sizes), len(text))


# -- letting a decoded namespace go a piece at a time ---------------------------

def wide(leaves, per=100):
    return {"FULL_PATH": "/", "ACCESS": 0, "CONTENTS": {
        f"c{c}": {"FULL_PATH": f"/c{c}", "ACCESS": 0, "CONTENTS": {
            f"l{i}": {"FULL_PATH": f"/c{c}/l{i}", "TYPE": "f", "VALUE": [0.5]} for i in range(per)}}
        for c in range(leaves // per)}}


def test_release_empties_the_document_and_hands_back_every_batch():
    doc = wide(10000)
    pauses = sum(1 for _ in jsonparts.release(doc, batch=1000))
    assert pauses == 10
    assert doc == {"FULL_PATH": "/", "ACCESS": 0, "CONTENTS": {}}


def test_release_walks_nested_containers_and_leaves_what_is_not_a_node():
    rnd = random.Random(7)
    doc = tree(rnd)
    list(jsonparts.release(doc, batch=1))
    assert doc["CONTENTS"] == {}
    assert list(jsonparts.release([1, 2], batch=1)) == [] and list(jsonparts.release("x")) == []


def test_a_leaf_kept_elsewhere_survives_the_release():
    doc = wide(200)
    kept = doc["CONTENTS"]["c1"]["CONTENTS"]["l3"]
    list(jsonparts.release(doc))
    assert kept == {"FULL_PATH": "/c1/l3", "TYPE": "f", "VALUE": [0.5]}


def test_loads_stops_between_two_nodes_and_says_so():
    # what it had decoded is emptied, at every depth, not left to one long chain of deallocations
    text = json.dumps({"CONTENTS": {"g": {"CONTENTS": {str(i): {"VALUE": [i]} for i in range(100)}}}})
    asked = []

    def stopped():
        asked.append(1)
        return len(asked) > 50
    with pytest.raises(jsonparts.Stopped):
        jsonparts.loads(text, stopped)
    assert len(asked) == 51
    assert jsonparts.loads(text, lambda: False) == json.loads(text)
