# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""What prism-oscquery 0.6.0 changed under this server.

Each test here fails on 0.5.3, or on the code of app/server.py written for
it, and names what changed, so that the adaptation is checked and not
supposed (as tests/test_core_050.py did for 0.5.0).

    .venv/bin/python -m unittest discover tests
"""

import asyncio
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import live  # noqa: E402

live.vendor_paths()

from prism_oscquery.server import CloseWs, SendText  # noqa: E402

from test_core_050 import Connection, Request, server  # noqa: E402


def drained(s):
    items = []
    while not s.to_live.empty():
        items.append(s.to_live.get())
    return items


class Closing(unittest.TestCase):
    """0.6.0: a WebSocket this package closes carries a code and a
    reason of its own instead of 1000. A client silent 15 s is closed with 1011."""

    def test_a_silent_client_is_closed_with_1011_and_why(self):
        s = server()
        s.core.ws_open("a", 0.0, "198.51.100.1", 1000)
        actions = []
        for now in (0.0, 5.0, 10.0, 15.0, 16.0):        # a gap over 5 s would count as the server pausing
            actions += s.core.tick(now)
        closes = [a for a in actions if isinstance(a, CloseWs)]
        self.assertEqual([(c.client, c.code, c.reason) for c in closes], [("a", 1011, "answered nothing for 16 s")])


class QueryOnTheWebSocket(unittest.TestCase):
    """0.6.0: `<address>?VALUE&FULL_PATH` on the WebSocket is answered on it,
    from what the server holds. The 0.6.0 client sends one behind each LISTEN."""

    def test_a_query_is_answered_on_the_websocket_and_asks_nothing_of_live(self):
        s = server()
        s.core.ws_open("a", 0.0, "198.51.100.1", 1000)
        drained(s)
        actions = s.core.ws_text("a", "/tempo?VALUE&FULL_PATH", 0.0)
        texts = [json.loads(a.text) for a in actions if isinstance(a, SendText) and a.client == "a"]
        self.assertEqual(texts, [{"VALUE": [120.0], "FULL_PATH": "/tempo"}])
        self.assertEqual([i for i in drained(s) if i[0] == "read"], [])


class Http(unittest.TestCase):
    """0.6.0: an HTTP query gives every attribute asked that the node has, not
    the first alone, and reads its keys in any case."""

    def test_value_asked_after_another_attribute_is_read_in_live(self):
        # 0.5.3 answered TYPE alone for ?TYPE&VALUE, so the value needed no reading; 0.6.0
        # answers VALUE too, and a value Live does not keep up to date must be read first
        s = server()
        self.assertEqual(s._not_fresh("/tempo?TYPE&VALUE"), ["/tempo"])
        self.assertEqual(s._not_fresh("/tempo?type&value"), ["/tempo"])
        self.assertEqual(s._not_fresh("/tempo?TYPE"), [])

    def test_two_attributes_are_answered_together(self):
        s = server()
        s._fresh.add("/tempo")              # kept up to date: answered without Live
        response = asyncio.run(s._http(Connection(), Request("/tempo?TYPE&VALUE")))
        self.assertEqual(json.loads(response.body), {"TYPE": "f", "VALUE": [120.0]})

    def test_host_info_in_lower_case(self):
        s = server()
        response = asyncio.run(s._http(Connection(), Request("/?host_info")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.body)["NAME"], "test")


class Crossings(unittest.TestCase):
    """0.6.0: with defer_writes, as here, a write that crossed a value sent to
    its writer is remembered by address (Server._crossings) until applied();
    a value of the host it cannot hold is remembered too (Server._unheld). The
    core's change() forgets both for a leaf removed or moved; restructure()
    must do the same, or a leaf made later at that address inherits them."""

    def test_a_removed_leaf_leaves_nothing_behind(self):
        s = server()
        s.core._crossings["/tempo"] = "a"
        s.core._unheld.add("/tempo")
        s.core.restructure(["/tempo"], [], {}, {}, [], None, {})
        self.assertNotIn("/tempo", s.core._crossings)
        self.assertNotIn("/tempo", s.core._unheld)

    def test_a_moved_leaf_leaves_nothing_behind(self):
        s = server()
        s.core._crossings["/tempo"] = "a"
        s.core._unheld.add("/tempo")
        s.core.restructure([], [("/tempo", "/tempo2")], {}, {}, [], None, {})
        self.assertEqual((s.core._crossings, s.core._unheld), ({}, set()))


class PublicWrites(unittest.TestCase):
    """0.6.0: OscQueryServer.set() and applied() take a leaf the host put in
    the core itself. 0.5.x raised KeyError (tests/test_core_050.py pinned it).
    This server keeps its own path, _set_local() and core.applied(); the
    public one now works too."""

    def test_the_public_set_takes_a_leaf_this_server_put_in_the_core(self):
        s = server()
        s.set("/tempo", 125.0, after=0)
        s._drain()                          # the loop's turn: set() queues its work for it
        self.assertEqual(s._values["/tempo"], (125.0,))


if __name__ == "__main__":
    unittest.main()
