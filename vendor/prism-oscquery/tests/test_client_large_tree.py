# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The client in front of a device with many leaves: LISTEN in batches,
never a connection closed for its own frames."""

import json
import logging
import time

import pytest

from prism_oscquery import session as S
from prism_oscquery.session import SendText, Session

LEAVES = 5000


def tree(n):
    return {"FULL_PATH": "/", "ACCESS": 0, "CONTENTS": {"p": {"FULL_PATH": "/p", "ACCESS": 0, "CONTENTS": {
        str(i): {"FULL_PATH": f"/p/{i}", "TYPE": "f", "VALUE": [0.5], "ACCESS": 3} for i in range(n)}}}}


def listens(actions):
    return [json.loads(a.text)["DATA"] for a in actions
            if isinstance(a, SendText) and json.loads(a.text)["COMMAND"] == "LISTEN"]


def opened(n):
    s = Session()
    s.connect("127.0.0.1", 7110, now=0.0)
    s.on_fetch("host_info", True, json.dumps({"NAME": "big", "EXTENSIONS": {"LISTEN": True}}), now=0.1, attempt=1)
    s.on_fetch("tree", True, json.dumps(tree(n)), now=0.2, attempt=1)
    return s, s.on_ws_open(now=0.3)


def test_listen_goes_in_batches_once_the_websocket_opens():
    s, first = opened(LEAVES)
    sent = listens(first)
    assert 0 < len(sent) <= S.LISTEN_BATCH
    frames = 0
    while len(sent) < LEAVES and frames < 100:
        batch = listens(s.flush_out(now=0.3 + frames / 60, backlog=0))
        assert len(batch) <= S.LISTEN_BATCH
        sent += batch
        frames += 1
    assert sorted(sent) == sorted(f"/p/{i}" for i in range(LEAVES))


def test_listen_waits_while_the_websocket_has_frames_waiting():
    s, first = opened(LEAVES)
    assert listens(s.flush_out(now=0.4, backlog=S.LISTEN_ROOM)) == []
    assert len(listens(s.flush_out(now=0.5, backlog=S.LISTEN_ROOM - 1))) > 0


def test_a_small_tree_is_listened_to_at_once_as_before():
    s, first = opened(20)
    assert sorted(listens(first)) == sorted(f"/p/{i}" for i in range(20))


# -- on real sockets ------------------------------------------------------------------

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryClient, OscQueryServer      # noqa: E402
from prism_oscquery.net import host as net_host                    # noqa: E402

NET_LEAVES = 30000


def until(condition, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.02)
    return condition()


def declare_fast(server, addresses):
    """add_float() for each address: linear since 0.5.0."""
    for i, address in enumerate(addresses):
        server.add_float(address, (i % 100) / 100)


class Closings(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        if record.getMessage().startswith("WebSocket closed"):
            self.lines.append(record.getMessage())


def test_the_client_listens_to_every_leaf_and_keeps_its_connection(monkeypatch):
    # past MAX_QUEUED frames waiting, a peer is closed: here 500 instead of 65,536, fewer than
    # one batch of LISTEN, so that a client that held its own frames to it would close itself
    monkeypatch.setattr(net_host, "MAX_QUEUED", 500)
    server = OscQueryServer("big", http_port=0, osc_port=0, listen="localhost", announce=False)
    declare_fast(server, [f"/t/{i // 100}/p/{i % 100}" for i in range(NET_LEAVES)])
    closings = Closings()
    log = logging.getLogger("prism_oscquery")
    log.addHandler(closings)
    try:
        with server:
            client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="big")
            client.session.timeout = 30.0
            with client:
                assert client.wait_connected(30)
                listened = until(lambda: [len(p) for p in server.core.clients.values()] == [NET_LEAVES], 30)
                time.sleep(1.0)
                assert listened, [len(p) for p in server.core.clients.values()]
                assert client.state == "connected"
                assert closings.lines == []
    finally:
        log.removeHandler(closings)


# -- a step bounded by inactivity, not by its length -----------------------------------

def test_a_step_that_keeps_receiving_does_not_time_out():
    s = Session(timeout=5.0)
    s.connect("127.0.0.1", 7110, now=0.0)
    s.on_fetch("host_info", True, json.dumps({"NAME": "big"}), now=0.1, attempt=1)
    for t in (4.0, 8.0, 12.0):          # bytes of the tree keep arriving
        s.progress(t)
        assert s.tick(t) == [] and s.state == "fetching"
    assert s.tick(16.9) == [] and s.state == "fetching"
    s.tick(17.1)
    assert s.state == "waiting"         # 5 s without anything


def test_the_websocket_has_its_whole_timeout_after_a_long_parse():
    s = Session(timeout=5.0)
    s.connect("127.0.0.1", 7110, now=0.0)
    s.on_fetch("host_info", True, json.dumps({"NAME": "big"}), now=0.1, attempt=1)
    s.on_fetch("tree", True, json.dumps(tree(10)), now=1.0, attempt=1)
    s.progress(7.0)                     # the host was parsing the tree until 7.0
    s.tick(11.5)
    assert s.state == "opening"


import socket            # noqa: E402
import threading         # noqa: E402


class Dribble:
    """An HTTP server that answers HOST_INFO at once, pointing the WebSocket
    at `ws_port`, and the tree `body` slowly, over about `seconds`."""

    def __init__(self, ws_port, body, seconds):
        self.ws_port, self.body, self.seconds = ws_port, body, seconds
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.answer, args=(c,), daemon=True).start()

    def answer(self, c):
        with c:
            request = c.recv(65536)
            if b"HOST_INFO" in request:
                body = json.dumps({"NAME": "slow", "WS_PORT": self.ws_port,
                                   "EXTENSIONS": {"LISTEN": True}}).encode()
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body)
                return
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(self.body))
            pieces = 20
            size = -(-len(self.body) // pieces)
            try:
                for i in range(pieces):
                    c.sendall(self.body[i * size:(i + 1) * size])
                    time.sleep(self.seconds / pieces)
            except OSError:
                pass            # the client left during its second reading

    def close(self):
        self.sock.close()


def test_a_tree_that_takes_longer_than_the_step_timeout_to_arrive_still_connects():
    import http.client
    server = OscQueryServer("slow", http_port=0, osc_port=0, listen="localhost", announce=False)
    for i in range(50):
        server.add_float(f"/p/{i}", 0.5)
    with server:
        c = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=5)
        c.request("GET", "/")
        body = c.getresponse().read()
        c.close()
        slow = Dribble(server.http_port, body, seconds=3.0)
        statuses = []
        try:
            client = OscQueryClient(host="127.0.0.1", port=slow.port, name="slow")
            client.session.timeout = 1.0
            client.on_status(lambda state, message: statuses.append(state))
            with client:
                assert client.wait_connected(10), statuses
                assert len(client.parameters) == 50
            assert statuses.count("fetching") == 1, statuses
        finally:
            slow.close()


# -- listening to what the host asks for --------------------------------------------

def commands(actions, kind):
    return [json.loads(a.text)["DATA"] for a in actions
            if isinstance(a, SendText) and json.loads(a.text)["COMMAND"] == kind]


def opened_with(n, listening):
    s = Session(listening=listening)
    s.connect("127.0.0.1", 7110, now=0.0)
    s.on_fetch("host_info", True, json.dumps({"NAME": "big", "EXTENSIONS": {"LISTEN": True}}), now=0.1, attempt=1)
    s.on_fetch("tree", True, json.dumps(tree(n)), now=0.2, attempt=1)
    return s, s.on_ws_open(now=0.3)


def test_a_client_that_listens_to_nothing_sends_no_listen_until_asked():
    s, first = opened_with(50, "none")
    assert commands(first, "LISTEN") == []
    assert commands(s.flush_out(0.4), "LISTEN") == []
    assert commands(s.listen(["/p/3", "/p/4"]) + s.flush_out(0.5), "LISTEN") == ["/p/3", "/p/4"]
    assert commands(s.listen(["/p/3"]) + s.flush_out(0.6), "LISTEN") == []          # once
    assert commands(s.ignore(["/p/3"]), "IGNORE") == ["/p/3"]
    assert commands(s.ignore(["/p/3"]), "IGNORE") == []                             # once


def test_a_chosen_address_is_listened_to_when_it_appears():
    s, first = opened_with(5, ["/p/2", "/p/40"])
    assert commands(first, "LISTEN") == ["/p/2"]
    actions = s.on_fetch("tree", True, json.dumps(tree(50)), now=1.0, attempt=1)
    assert commands(actions + s.flush_out(1.1), "LISTEN") == ["/p/40"]


def test_listening_to_all_but_some():
    s, first = opened_with(5, "all")
    assert sorted(commands(first, "LISTEN")) == [f"/p/{i}" for i in range(5)]
    assert commands(s.ignore(["/p/1"]), "IGNORE") == ["/p/1"]
    s.on_ws_close(now=2.0)
    s.tick(10.0)                                  # the retry
    s.on_fetch("host_info", True, json.dumps({"NAME": "big", "EXTENSIONS": {"LISTEN": True}}), now=10.1,
               attempt=s.attempt)
    s.on_fetch("tree", True, json.dumps(tree(5)), now=10.2, attempt=s.attempt)
    again = commands(s.on_ws_open(now=10.3), "LISTEN")
    assert sorted(again) == ["/p/0", "/p/2", "/p/3", "/p/4"]


def test_the_server_sees_exactly_what_the_client_asks_for():
    server = OscQueryServer("big", http_port=0, osc_port=0, listen="localhost", announce=False)
    for i in range(20):
        server.add_float(f"/p/{i}", 0.5)
    with server:
        client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="some", listen=["/p/3"])
        with client:
            assert client.wait_connected(5)

            def listened():
                return [sorted(p) for p in server.core.clients.values()]
            assert until(lambda: listened() == [["/p/3"]], 3), listened()
            client.listen("/p/4", "/p/5")
            assert until(lambda: listened() == [["/p/3", "/p/4", "/p/5"]], 3), listened()
            client.ignore("/p/3")
            assert until(lambda: listened() == [["/p/4", "/p/5"]], 3), listened()
            server.set("/p/4", 0.25)
            server.set("/p/9", 0.75)
            assert until(lambda: client.get("/p/4") == (0.25,), 3)
            time.sleep(0.3)
            assert client.get("/p/9") == (0.5,)       # not listened to: the value of the tree


# -- a tree read again only when it changed ---------------------------------------------

import http.client      # noqa: E402


def read(port, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        c.request("GET", "/", headers=headers or {})
        r = c.getresponse()
        return r.status, r.getheader("ETag"), r.read()
    finally:
        c.close()


def test_the_server_tags_the_tree_and_answers_304_while_it_is_unchanged():
    server = OscQueryServer("tag", http_port=0, osc_port=0, listen="localhost", announce=False)
    for i in range(5):
        server.add_float(f"/p/{i}", 0.5)
    with server:
        status, tag, body = read(server.http_port)
        assert status == 200 and tag and body
        assert read(server.http_port)[1] == tag
        assert read(server.http_port, {"If-None-Match": tag})[0] == 304
        server.set("/p/1", 0.25)
        assert until(lambda: read(server.http_port)[1] != tag, 3)
        status, again, body = read(server.http_port, {"If-None-Match": tag})
        assert status == 200 and b"0.25" in body and again != tag


def test_a_reconnection_does_not_read_an_unchanged_tree_again():
    server = OscQueryServer("tag", http_port=0, osc_port=0, listen="localhost", announce=False)
    for i in range(50):
        server.add_float(f"/p/{i}", 0.5)
    served = []
    answer = server._http

    async def counted(connection, request):
        response = await answer(connection, request)
        if response is not None and "?" not in request.path:
            served.append(response.status_code)
        return response
    server._http = counted
    with server:
        client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="again")
        with client:
            assert client.wait_connected(5)
            assert until(lambda: len(served) == 2, 3)       # once the WebSocket is open
            for peer in list(server._peers.values()):       # the server drops the client
                peer.close()
            assert until(lambda: client.state != "connected", 3)
            assert client.wait_connected(10)
            assert len(client.parameters) == 50
            assert until(lambda: len(served) == 4, 3)
    assert served == [200, 304, 304, 304], served


def test_a_tree_not_modified_keeps_the_parameters():
    s, _ = opened(10)
    s.on_ws_close(now=1.0)
    s.tick(5.0)
    attempt = s.attempt
    a = s.on_fetch("host_info", True, json.dumps({"NAME": "big", "EXTENSIONS": {"LISTEN": True}}), now=5.1,
                   attempt=attempt)
    assert [f.etag for f in a if isinstance(f, S.Fetch)] == [None]      # no tag was given
    s2 = Session()
    s2.connect("127.0.0.1", 7110, now=0.0)
    s2.on_fetch("host_info", True, json.dumps({"NAME": "big"}), now=0.1, attempt=1)
    s2.on_fetch("tree", True, json.dumps(tree(10)), now=0.2, attempt=1, etag='"x-1"')
    s2.on_ws_open(now=0.3)
    s2.on_ws_close(now=1.0)
    s2.tick(5.0)
    a = s2.on_fetch("host_info", True, json.dumps({"NAME": "big"}), now=5.1, attempt=s2.attempt)
    assert [f.etag for f in a if isinstance(f, S.Fetch)] == ['"x-1"']
    a = s2.on_fetch("tree", True, S.NOT_MODIFIED, now=5.2, attempt=s2.attempt, etag='"x-1"')
    assert not [x for x in a if isinstance(x, S.Rebuild)]
    assert s2.state == "opening" and len(s2.specs) == 10


def ignores(actions):
    return [json.loads(a.text)["DATA"] for a in actions
            if isinstance(a, SendText) and json.loads(a.text)["COMMAND"] == "IGNORE"]


def listened_to_all(n):
    s, first = opened(n)
    frames = 0
    while s._to_listen and frames < 100:
        s.flush_out(now=0.3 + frames / 60, backlog=0)
        frames += 1
    assert not s._to_listen
    return s


def test_ignore_goes_in_batches_as_listen():
    s = listened_to_all(LEAVES)
    everything = [f"/p/{i}" for i in range(LEAVES)]
    sent = ignores(s.ignore(everything))
    assert 0 < len(sent) <= S.LISTEN_BATCH
    frames = 0
    while len(sent) < LEAVES and frames < 100:
        batch = ignores(s.flush_out(now=1 + frames / 60, backlog=0))
        assert len(batch) <= S.LISTEN_BATCH
        sent += batch
        frames += 1
    assert sent == everything               # each once, in the order asked


def test_ignore_waits_while_the_websocket_has_frames_waiting():
    s = listened_to_all(LEAVES)
    s.flush_out(now=1, backlog=S.LISTEN_ROOM)       # the host counts LISTEN_ROOM frames waiting
    assert ignores(s.ignore([f"/p/{i}" for i in range(LEAVES)])) == []
    assert ignores(s.flush_out(now=1.1, backlog=S.LISTEN_ROOM)) == []
    assert len(ignores(s.flush_out(now=1.2, backlog=S.LISTEN_ROOM - 1))) > 0


def test_one_address_at_a_time_still_goes_one_batch_per_frame():
    s = listened_to_all(LEAVES)
    s.flush_out(now=1, backlog=0)
    sent = []
    for i in range(LEAVES):                 # a host that ignores its leaves one call each, in one frame
        sent += ignores(s.ignore([f"/p/{i}"]))
    assert len(sent) == S.LISTEN_BATCH


def test_listening_again_before_the_ignore_left_sends_neither():
    s = listened_to_all(LEAVES)
    s.flush_out(now=1, backlog=S.LISTEN_ROOM)       # nothing may go in this frame
    s.ignore(["/p/1", "/p/2"])
    s.listen(["/p/1"])
    a = s.flush_out(now=1.1, backlog=0)
    assert ignores(a) == ["/p/2"] and listens(a) == []
    assert "/p/1" in s._listened and "/p/2" not in s._listened


def test_the_client_lets_the_decoded_tree_go_a_piece_at_a_time(monkeypatch):
    """Freeing the document of a reading of 342,992 leaves at once is one
    chain of deallocations: 65 ms with the GIL held. The client empties it a
    node at a time instead, the loop running between two batches."""
    from prism_oscquery import jsonparts
    from prism_oscquery.net import OscQueryClient, OscQueryServer
    from prism_oscquery.net import client as client_mod
    released = []
    real = jsonparts.release

    def spy(doc, *args, **kwargs):
        released.append(doc.get("FULL_PATH") if isinstance(doc, dict) else doc)
        yield from real(doc, *args, **kwargs)
    monkeypatch.setattr(client_mod.jsonparts, "release", spy)
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    for i in range(50):
        server.add_float(f"/p/{i}", 0.5)
    server.start()
    client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py")
    rebuilds, do = [], client._do

    def seen(actions):
        rebuilds.extend(a for a in actions if type(a).__name__ == "Rebuild")
        do(actions)
    client._do = seen
    client.start()
    try:
        assert client.wait_connected(5)
        assert len(client.parameters) == 50
        assert released == ["/"]
        # the table of names of the Rebuild, unused by this client, goes in pieces too
        assert rebuilds and all(r.rows == [] for r in rebuilds)
    finally:
        client.close()
        server.close()
