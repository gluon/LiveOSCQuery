# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A device reached by a name that resolves to IPv6 and IPv4 (localhost):
the client comes over IPv4. A server in dual stack sends its OSC values to
the address the client came from, and the client's UDP socket is IPv4 only:
over IPv6 the values would be lost."""

import asyncio
import json
import socket
import threading

import pytest

pytest.importorskip("websockets")

from websockets.asyncio.server import serve        # noqa: E402
from websockets.datastructures import Headers      # noqa: E402
from websockets.http11 import Response             # noqa: E402

from prism_oscquery.net import OscQueryClient      # noqa: E402

HOST_INFO = {"NAME": "dual", "OSC_TRANSPORT": "UDP", "EXTENSIONS": {"LISTEN": True, "VALUE": True}}
TREE = {"FULL_PATH": "/", "ACCESS": 0, "CONTENTS": {
    "a": {"FULL_PATH": "/a", "TYPE": "f", "VALUE": [0.5], "ACCESS": 3}}}


class DualStackServer:
    """HTTP and WebSocket on one port of a socket in dual stack, noting the
    address each connection comes from."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("::", 0))
        self.port = self.sock.getsockname()[1]
        self.http_from, self.ws_from = [], []
        self.ready, self.stop = threading.Event(), None
        self.thread = threading.Thread(target=lambda: asyncio.run(self.main()), daemon=True)

    def answer(self, connection, request):
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return None
        self.http_from.append(connection.remote_address[0])
        doc = HOST_INFO if "HOST_INFO" in request.path else TREE
        body = json.dumps(doc).encode()
        return Response(200, "OK", Headers([("Content-Length", str(len(body))), ("Connection", "close"),
                                            ("Content-Type", "application/json")]), body)

    async def handler(self, ws):
        self.ws_from.append(ws.remote_address[0])
        async for _ in ws:
            pass

    async def main(self):
        self.stop = asyncio.get_running_loop().create_future()
        async with serve(self.handler, sock=self.sock, process_request=self.answer):
            self.ready.set()
            await self.stop

    def __enter__(self):
        self.thread.start()
        self.ready.wait(5)
        return self

    def __exit__(self, *exc):
        loop = self.stop.get_loop()
        loop.call_soon_threadsafe(self.stop.set_result, None)
        self.thread.join(5)


def ipv4(address):
    return address.startswith("127.") or address.startswith("::ffff:127.")


def test_localhost_is_reached_over_ipv4_on_a_dual_stack_server():
    families = {info[0] for info in socket.getaddrinfo("localhost", 0, type=socket.SOCK_STREAM)}
    if socket.AF_INET6 not in families:
        pytest.skip("localhost has no IPv6 address here")
    with DualStackServer() as server:
        client = OscQueryClient(host="localhost", port=server.port, name="ipv4")
        with client:
            assert client.wait_connected(5)
        assert server.http_from and server.ws_from
        assert all(ipv4(a) for a in server.http_from + server.ws_from), (server.http_from, server.ws_from)


def test_an_ipv6_address_given_as_is_is_kept():
    with DualStackServer() as server:
        client = OscQueryClient(host="::1", port=server.port, name="ipv6")
        with client:
            assert client.wait_connected(5)
        assert set(server.http_from + server.ws_from) == {"::1"}
