# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""What prism-oscquery 0.7.3 changed, against this server.

A client of the library reads the tree over HTTP, then opens its WebSocket. A
change of the set between the two was announced to nobody: the client stayed
without the new track, or with one that is gone, until it connected again.
Since 0.7.3 the client reads the tree again once connected, with the ETag it
holds. The device has its part in it: this server answers the tree and the ETag
itself (app/server.py), so the tests run the library's client against it.

The changes are made on the server's thread when the WebSocket asks to open,
after the tree was read: each time, not by luck. Each test here fails with
the client of 0.6.4.

Between 0.6.4 and 0.7.3 the library also stopped looking, before it answers a
leaf from the JSON it keeps, whether the leaf is still the same: OneLeaf checks
that a track that takes the address of another is described as itself.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import queue
import sys
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from prism_oscquery.net import OscQueryClient  # noqa: E402

from app.server import LiveServer  # noqa: E402


def leaf(address, value=0.5):
    return address, "Float", False, False, 1, 0.0, 1.0, "", value, None


class Device(LiveServer):
    """One leaf, /a, and a change of the tree made while a client connects."""

    def __init__(self, change=None):
        super().__init__("test", queue.SimpleQueue(), http_port=0, osc_port=0, listen="localhost", announce=False)
        self.change, self.trees = change, []
        self._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/"], "leaves": [leaf("/a"), leaf("/old")],
                          "descriptions": {"/": "Song"}, "changed": "/"})

    async def _http(self, connection, request):
        if request.headers.get("Upgrade", "").lower() == "websocket" and self.change:
            change, self.change = self.change, None
            self._apply_tree({"generation": 2, "removed": [], "renamed": [], "added": [], "leaves": [], "descriptions": {},
                              "changed": "/", **change})
            self._do(self.core.flush_out())             # announced now, to the clients there are: none
        answer = await super()._http(connection, request)
        if answer is not None and request.path == "/":
            self.trees.append(answer.status_code)
        return answer


class WhileConnecting(unittest.TestCase):

    def follow(self, device, done, seconds=3):
        """The client once `done`, or once the time is over."""
        self.addCleanup(device.start().close)
        client = OscQueryClient(host="127.0.0.1", port=device.http_port, name="follower")
        self.addCleanup(client.close)
        client.start()
        self.assertTrue(client.wait_connected(10))
        self.assertIsNone(device.change, "the change was not made")
        end = time.monotonic() + seconds
        while time.monotonic() < end and not done(client):
            time.sleep(0.01)
        return client

    def test_a_leaf_that_comes_while_a_client_connects(self):
        client = self.follow(Device({"added": ["/new"], "leaves": [leaf("/new", 0.25)]}), lambda c: "/new" in c.parameters)
        self.assertEqual(sorted(client.parameters), ["/a", "/new", "/old"])
        self.assertEqual(client.get("/new"), (0.25,))
        self.assertEqual(client.get("/a"), (0.5,))

    def test_a_leaf_that_goes_while_a_client_connects(self):
        client = self.follow(Device({"removed": ["/old"]}), lambda c: "/old" not in c.parameters)
        self.assertEqual(sorted(client.parameters), ["/a"])

    def test_a_tree_that_did_not_change_is_not_sent_twice(self):
        device = Device()
        self.follow(device, lambda c: len(device.trees) > 1)
        self.assertEqual(device.trees, [200, 304])


class OneLeaf(unittest.TestCase):

    def test_an_address_that_names_something_else_now(self):
        """By its address alone, the whole leaf: a track deleted, the next one takes its place, with the same value."""
        def gain(address):
            return address, "Float", False, False, 1, 0.0, 8.0, "Gain", 0.5, None

        device = Device()
        self.addCleanup(device.start().close)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def get(address):
            with opener.open(f"http://127.0.0.1:{device.http_port}{address}", timeout=10) as answer:
                node = json.load(answer)
            return node.get("DESCRIPTION"), node["RANGE"][0]["MAX"]

        def change(**what):
            batch = {"generation": 2, "removed": [], "renamed": [], "added": [], "leaves": [], "descriptions": {}, "changed": "/"}
            device._ask(lambda: device._apply_tree({**batch, **what}))

        self.assertEqual(get("/a"), (None, 1.0))
        change(leaves=[gain("/b")])
        change(removed=["/a"], renamed=[("/b", "/a")])
        self.assertEqual(get("/a"), ("Gain", 8.0))
        change(leaves=[leaf("/a")])                     # the same address, published again as something else
        self.assertEqual(get("/a"), (None, 1.0))


if __name__ == "__main__":
    unittest.main()
