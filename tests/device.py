# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The device on tools/fake_set.py's set, in one process, for the tests:
the object model from app/lom_table.json, app/server.py's LiveServer and
Live's side, ticked by hand. Clients are names; what each receives over the
WebSocket is kept per client, and what leaves over UDP by destination.
"""

import asyncio
import json
import os
import queue
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live as livectl  # noqa: E402

livectl.vendor_paths()

import fake_set  # noqa: E402
from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402
from prism_oscquery.server import SendBinary, SendText  # noqa: E402

from app.live import LiveSide  # noqa: E402
from app.lom import Model  # noqa: E402
from app.server import LiveServer  # noqa: E402


class Recorder:
    """The server's UDP transport."""

    def __init__(self):
        self.sent = []

    def sendto(self, data, address):
        self.sent.append((data, address))

    def close(self):
        pass


class Device:
    def __init__(self, song=None):
        self.song = song or fake_set.song()
        self.lines = []
        self.model = Model(lambda: self.song, self.lines.append)
        self.wire = queue.SimpleQueue()
        self.server = LiveServer("test", self.wire, announce=False)
        self.server._apply_tree(self.model.build())
        self.server._udp = self.udp = Recorder()
        self.live = LiveSide(self.model, self.server, self.lines.append, self.wire)
        if hasattr(self.song, "turn"):          # what Live does between two ticks of the script
            tick = self.live.tick

            def turned(*args, **kwargs):
                self.song.turn()
                tick(*args, **kwargs)
            self.live.tick = turned
        self.received, self.texts = {}, {}
        self.now, self.ports = 0.0, 1000
        original = self.server._do

        def do(actions):
            actions = list(actions)
            for a in actions:
                if isinstance(a, SendBinary):
                    self.received.setdefault(a.client, []).extend(
                        (m.address, tuple(m.args)) for m in decode_packet(a.data))
                elif isinstance(a, SendText):
                    self.texts.setdefault(a.client, []).append(a.text)
            original(actions)

        self.server._do = do

    # -- clients -----------------------------------------------------------------

    def connect(self, who):
        self.ports += 1
        self.server._do(self.server.core.ws_open(who, self.now, "198.51.100.1", self.ports))

    def listen(self, who, *addresses, command="LISTEN"):
        for address in addresses:
            self.server._do(self.server.core.ws_text(who, json.dumps({"COMMAND": command, "DATA": address}),
                                                     self.now))
        self.settle()

    def send(self, who, address, *args, typetags=None):
        """An OSC message from a WebSocket client."""
        self.server._do(self.server.core.ws_binary(who, encode_message(address, list(args), typetags), self.now))
        self.settle()

    def send_udp(self, data, peer=("198.51.100.9", 5000)):
        self.server._datagram(data, peer)
        self.settle()

    def take(self, who):
        got, self.received[who] = self.received.get(who, []), []
        return got

    # -- reading -----------------------------------------------------------------

    def get(self, path):
        """What an HTTP GET answers, the values read in Live first: the JSON."""
        async def run():
            addresses = self.server._not_fresh(path)
            task = None
            if addresses:
                task = asyncio.ensure_future(self.server._read(path.partition("?")[0], addresses))
                for _ in range(500):
                    await asyncio.sleep(0)
                    self.live.tick()
                    if task.done():
                        break
            uri, _, query = path.partition("?")
            if not query and uri not in self.server.core.leaves:
                body = await self.server._container(uri)
                return None if body is None else json.loads(body)
            return self.server.core.node(uri) if not query else \
                json.loads(self.server.core.http(uri, {query: ""}).body or "null")
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(run())
        finally:
            loop.close()

    def value(self, address):
        """The value of a leaf, read in Live as a GET of its address reads it."""
        got = self.get(address + "?VALUE")
        return None if got is None else got["VALUE"][0]

    def settle(self):
        for _ in range(6):
            self.now += 0.02
            self.server._step(self.now)
            self.live.tick()
            self.server._step(self.now)

    def said(self, text):
        return [line for line in self.lines if text in line]
