"""What prism-oscquery 0.5.0 changed under this server.

The subclass in app/server.py relies on the core's internals. 0.5.0 moved
six of them; each test here fails on the code written for 0.4.0 and names
what moved, so that the adaptation is checked and not supposed.

    .venv/bin/python -m unittest discover tests
"""

import asyncio
import json
import os
import queue
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from app.server import LiveServer  # noqa: E402

LEAVES = [
    # address, kind, read-only, function, size, min, max, description, value
    ("/tempo", "Float", False, False, 1, 20.0, 999.0, "", (120.0,)),
    ("/fire", "Pulse", False, True, 1, None, None, "", None),
]


def server():
    s = LiveServer("test", queue.SimpleQueue(), announce=False)
    s._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/"], "leaves": LEAVES,
                   "descriptions": {"/": "Song"}, "changed": "/"})
    return s


class Request:
    """A GET, as websockets hands it to process_request."""

    def __init__(self, path):
        self.path = path
        self.headers = {}


class Listening(unittest.TestCase):
    """0.5.0 counts the clients that listen to each address itself, in
    Server.listeners, and names the transitions with Server._count(), which
    returns a list of Listening actions. The subclass had a _count() of its
    own, of the same name and arity, returning None."""

    def test_a_listen_does_not_raise_and_is_counted(self):
        s = server()
        s.core.ws_open("a", 0.0, "198.51.100.1", 1000)
        s.core.ws_text("a", json.dumps({"COMMAND": "LISTEN", "DATA": "/tempo"}), 0.0)
        self.assertEqual(s.listen_counts().get("/tempo"), 1)

    def test_a_disconnection_is_counted_back(self):
        s = server()
        s.core.ws_open("a", 0.0, "198.51.100.1", 1000)
        s.core.ws_text("a", json.dumps({"COMMAND": "LISTEN", "DATA": "/tempo"}), 0.0)
        s.core.ws_close("a")
        self.assertEqual(s.listen_counts().get("/tempo"), None)

    def test_live_is_told_when_the_first_client_listens(self):
        s = server()
        s.core.ws_open("a", 0.0, "198.51.100.1", 1000)
        s.core.ws_text("a", json.dumps({"COMMAND": "LISTEN", "DATA": "/tempo"}), 0.0)
        items = []
        while not s.to_live.empty():
            items.append(s.to_live.get())
        self.assertIn(("listen", "/tempo", True, 1), [(i[0], i[1], i[2], i[3]) for i in items])


class Http(unittest.TestCase):
    """0.5.0's OscQueryServer._http is a coroutine: it awaits the tree, slice
    by slice, and carries an ETag. Returning it without awaiting it answers
    nothing at all, and every attribute query dies."""

    def test_an_attribute_query_is_answered(self):
        s = server()
        response = asyncio.run(s._http(None, Request("/tempo?VALUE")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.body)["VALUE"], [120.0])

    def test_value_on_a_function_is_no_content(self):
        s = server()
        response = asyncio.run(s._http(None, Request("/fire?VALUE")))
        self.assertEqual(response.status_code, 204)

    def test_a_container_is_still_served_whole(self):
        s = server()
        response = asyncio.run(s._http(None, Request("/")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.body)["CONTENTS"]["tempo"]["VALUE"], [120.0])


class Internals(unittest.TestCase):
    """Three signatures and one type the core now expects."""

    def test_set_takes_the_number_of_the_write_it_was_read_after(self):
        # 0.5.0: OscQueryServer.set(address, *values, after=None) -> _set_local(address, values, after)
        s = server()
        s.set("/tempo", 125.0, after=0)
        s._drain()
        self.assertEqual(s._values["/tempo"], (125.0,))

    def test_a_datagram_carries_the_time_it_arrived(self):
        # 0.5.0: Server._receive(data, origin, udp, now=None), called with now by udp() and ws_data()
        from prism_oscquery.osc import encode_message
        s = server()
        s.core.udp(encode_message("/tempo", [130.0]), ("198.51.100.1", 9000), 1.0)
        self.assertIn("/tempo", s.core._in)

    def test_reset_gives_back_the_listeners_it_dropped(self):
        # 0.5.0: Server.reset() -> list of Listening actions, where 0.4.0 returned None
        s = server()
        s.core.ws_open("a", 0.0, "198.51.100.1", 1000)
        s.core.ws_text("a", json.dumps({"COMMAND": "LISTEN", "DATA": "/tempo"}), 0.0)
        actions = s.core.reset()
        self.assertEqual([(a.address, a.listening, a.why) for a in actions], [("/tempo", False, "reset")])

    def test_the_addresses_set_since_the_last_tick_are_a_set(self):
        # 0.5.0: OscQueryServer._dirty is a set, and the core calls _dirty.discard()
        s = server()
        self.assertTrue(hasattr(s._dirty, "discard"), "_dirty must be a set: the core discards from it")


if __name__ == "__main__":
    unittest.main()
