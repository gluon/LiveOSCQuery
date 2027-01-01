# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Every internal of prism-oscquery this project touches, pinned.

app/server.py publishes Live's tree through the core's own tables instead of
change() and batch(), which take a Leaf object per leaf: phase 3 removed that
object after measuring what the garbage collector then costs Live. The price
is the list below, which is the whole of what this project reaches into. Each
row fails here if the core renames it, moves it, or changes its shape, so that
a core update names the work instead of breaking inside Live.

Nothing outside this list is touched. The public API carries the rest:
on_listen(), on_write(defer=True), applied(), listen_counts(), batch() where
it is used, and every public attribute (leaves, values, listeners,
descriptions, clients, inbox, announced).

    .venv/bin/python -m unittest discover tests
"""

import inspect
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

import prism_oscquery  # noqa: E402
from prism_oscquery.net.host import Host  # noqa: E402
from prism_oscquery.net.server import OscQueryServer  # noqa: E402
from prism_oscquery.server import Server, _command  # noqa: E402

from app.server import CountingServer, LiveServer  # noqa: E402

VERSION = "0.8.0"

# the core's own tables, written by CountingServer.restructure() and read by its flush_in()
# and frame_values(): name -> what it holds
TABLES = {
    "_in": dict,            # address -> (values, origin, as written, raw args, place) received this frame
    "_out": dict,           # address -> (values, origin, place) to send at the next flush_out()
    "_absorb": dict,        # address -> [frames left, count], a pulse just fired
    "_fast": dict,          # the one-pass decoder's cache, dropped when the tree changes
    "_sent": dict,          # client -> {address: (frame, values) last sent}, since 0.6.0
    "_crossings": dict,     # address -> the writer whose deferred write crossed a value sent to it (0.6.0)
    "_unheld": set,         # leaves whose last value from the host the core did not take (0.6.0)
    "_texts": list,         # the tree commands waiting for the next flush_out()
    "_json": dict,          # address -> the JSON of a leaf asked for by its address, dropped when the tree changes
    "_json_values": dict,   # address -> the values it was written from
    "_generation": int,     # raised by every change of the leaves or the values; names the ETag
}

# methods of the core this project calls or overrides: name -> the signature it is called with
SIGNATURES = {
    Server: {
        "_reply": "(self, client, address) -> 'None'",
        "flush_in": "(self, now: 'float | None' = None) -> 'list'",
        "flush_out": "(self, queued=None) -> 'list'",
        "frame_values": "(self, values: 'dict', places: 'dict | None' = None) -> 'None'",
        "place": "(self) -> 'int'",
        "applied": "(self, address, values, origin, written, as_written=True) -> 'list'",
        "tick": "(self, now: 'float') -> 'list'",
        "etag": "(self) -> 'str'",
        "node": "(self, path: 'str') -> 'dict | None'",
        "extensions": "(self) -> 'tuple'",
        "attributes": "(self) -> 'tuple'",
        # a message to a function is taken as a call before the core's frame (docs/core-requests.md, 5)
        "_receive": "(self, data: 'bytes', origin, udp: 'bool', now: 'float | None' = None) -> 'list'",
        # a destination subscribed over UDP is a client of the core: opened, listening, heard, closed
        "ws_open": "(self, client, now: 'float | None' = None, host: 'str | None' = None, "
                   "port: 'int | None' = None, osc_port: 'int | None' = None) -> 'list'",
        "ws_text": "(self, client, text: 'str', now: 'float | None' = None) -> 'list'",
        "ws_close": "(self, client) -> 'list'",
        "ws_pong": "(self, client, now: 'float | None' = None) -> 'list'",
    },
    OscQueryServer: {
        "_do": "(self, actions) -> 'None'",
        "_publish": "(self) -> 'None'",
        "_step": "(self, now: 'float') -> 'None'",
        "_set_local": "(self, address, values, after=None) -> 'None'",
        "_http": "(self, connection, request)",
        "_announce_events": "(self) -> 'None'",
        "_unbound": "(self, connection) -> 'None'",
        "on_listen": "(self, callback) -> 'None'",
        "on_write": "(self, callback, defer=False) -> 'None'",
        "_datagram": "(self, data, peer) -> 'None'",       # /oscquery/listen is taken before the core
    },
    Host: {
        "_drain": "(self) -> 'None'",
        "_changed": "(self, address, values) -> 'None'",
        "_ask": "(self, op)",
        "_shutdown": "(self) -> 'None'",
        "_spawn": "(self, coroutine) -> 'asyncio.Task'",
    },
}


class Version(unittest.TestCase):
    def test_the_vendored_core_is_the_version_this_was_written_against(self):
        self.assertEqual(prism_oscquery.__version__, VERSION)


class Tables(unittest.TestCase):
    """The core's tables restructure() writes."""

    def setUp(self):
        self.core = CountingServer(name="test")

    def test_every_table_is_there_and_holds_what_is_expected(self):
        for name, kind in TABLES.items():
            with self.subTest(name):
                self.assertTrue(hasattr(self.core, name), f"Server.{name} is gone")
                self.assertIsInstance(getattr(self.core, name), kind)

    def test_a_received_value_lands_in_in_as_five_members(self):
        """restructure() and flush_in() read _in[address][2], as written."""
        from prism_oscquery.osc import encode_message
        s = LiveServer("pin", queue.SimpleQueue(), announce=False)
        s._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/"],
                       "leaves": [("/tempo", "Float", False, False, 1, 20.0, 999.0, "", 120.0, None)],
                       "descriptions": {}, "changed": "/"})
        s.core.udp(encode_message("/tempo", [1200.0], "f"), ("198.51.100.1", 9000), 1.0)
        entry = s.core._in["/tempo"]
        self.assertEqual(len(entry), 5, "_in holds (values, origin, as written, raw args, place)")
        self.assertEqual(entry[0], (999.0,), "the value is bounded as CLIPMODE says")
        self.assertIs(entry[2], False, "entry[2] says the value was not taken as written")

    def test_the_generation_moves_when_the_tree_changes(self):
        s = LiveServer("pin", queue.SimpleQueue(), announce=False)
        before = s.core._generation
        s._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": ["/"],
                       "leaves": [("/tempo", "Float", False, False, 1, 20.0, 999.0, "", 120.0, None)],
                       "descriptions": {}, "changed": "/"})
        self.assertGreater(s.core._generation, before, "the ETag must change with the tree")


class Signatures(unittest.TestCase):
    """What this project calls, and what it overrides, by signature."""

    def test_every_signature_is_the_one_this_project_was_written_against(self):
        for cls, methods in SIGNATURES.items():
            for name, expected in methods.items():
                with self.subTest(f"{cls.__name__}.{name}"):
                    f = getattr(cls, name, None)
                    self.assertIsNotNone(f, f"{cls.__name__}.{name} is gone")
                    self.assertEqual(str(inspect.signature(f)), expected)

    def test_no_method_of_this_project_has_the_name_of_another_of_the_core(self):
        """A name both have is an override, listed here: 0.7.0 brought a _udp_command() of its own."""
        overrides = {"__init__", "_announce_events", "_datagram", "_do", "_http", "_open", "_publish", "_set_local", "_shutdown",
                     "_start_announcing", "_step", "listen_counts"}
        both = {n for n in vars(LiveServer) if callable(getattr(LiveServer, n)) and hasattr(OscQueryServer, n)}
        self.assertEqual(both - {"__doc__", "__module__"}, overrides)

    def test_command_writes_a_command_as_the_proposal_asks(self):
        self.assertEqual(json.loads(_command("PATH_ADDED", "/a")),
                         {"COMMAND": "PATH_ADDED", "DATA": "/a"})


class PublicApiUsed(unittest.TestCase):
    """What the project takes from the public API instead of an internal."""

    def test_the_actions_and_attributes_it_reads_are_public(self):
        from prism_oscquery.server import Listening, Pulse, SetValues, Written
        for dataclass_, members in ((Listening, ("address", "listening", "count", "why")),
                                    (Written, ("address", "values", "origin", "arrived", "applied")),
                                    (Pulse, ("address",)), (SetValues, ("updates",))):
            with self.subTest(dataclass_.__name__):
                for member in members:
                    self.assertIn(member, dataclass_.__dataclass_fields__)

    def test_a_write_handed_over_carries_what_live_needs(self):
        from prism_oscquery.net.server import Write
        for member in ("address", "values", "client", "arrived", "number"):
            self.assertIn(member, Write.__dataclass_fields__)

    def test_the_udp_socket_is_where_the_values_subscribed_over_udp_leave(self):
        """OscQueryServer._udp, the transport the core opens on the OSC port."""
        s = OscQueryServer("pin", announce=False)
        self.assertTrue(hasattr(s, "_udp"), "OscQueryServer._udp is gone")
        from prism_oscquery.osc import split_bundles
        self.assertEqual(split_bundles([b"x" * 8], 1400), [b"x" * 8])

    def test_the_core_counts_the_listeners_and_holds_the_descriptions(self):
        core = CountingServer(name="test")
        for public in ("listeners", "descriptions", "defer_writes", "clients", "values", "leaves"):
            self.assertTrue(hasattr(core, public), f"Server.{public} is gone")


if __name__ == "__main__":
    unittest.main()
