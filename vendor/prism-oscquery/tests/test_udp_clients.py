# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A client that has UDP only (0.7.0): the host opens it and says what it
listens to; the values go to it one message a datagram. It answers nothing,
so its silence closes nothing. The host may take a datagram before the core,
which is where commands of its own would be read."""

import socket
import time

import pytest

pytest.importorskip("websockets")

from websockets.sync.client import connect          # noqa: E402

from prism_oscquery import server as core           # noqa: E402
from prism_oscquery.net import OscQueryServer       # noqa: E402
from prism_oscquery.osc import decode_packet, encode_bundle, encode_message, packets_of  # noqa: E402


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def received(sock, seconds=0.3):
    """The datagrams received for `seconds`, each as the messages it holds."""
    out, end = [], time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        sock.settimeout(left)
        try:
            data = sock.recv(65536)
        except TimeoutError:
            break
        out += [(m.address, tuple(round(a, 4) if isinstance(a, float) else a for a in m.args))
                for m in decode_packet(data)]
    return out


@pytest.fixture
def server():
    s = OscQueryServer("w", http_port=0, osc_port=0, listen="localhost", announce=False)
    for name in "abc":
        s.add_float(f"/p/{name}", 0.5)
    s.add_string("/text", "short")
    with s:
        yield s


@pytest.fixture
def screen():
    """The other end: a program that knows OSC over UDP and nothing else."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        yield s


def test_it_gets_the_value_held_then_every_change(server, screen):
    client = server.udp_open("127.0.0.1", screen.getsockname()[1])
    server.udp_listen(client, "/p/a")
    server.udp_listen(client, "/p/b")
    assert sorted(received(screen)) == [("/p/a", (0.5,)), ("/p/b", (0.5,))]
    server.set("/p/a", 0.25)
    server.set("/p/b", 0.75)
    server.set("/p/c", 0.1)             # not listened to
    assert sorted(received(screen)) == [("/p/a", (0.25,)), ("/p/b", (0.75,))]
    server.udp_ignore(client, "/p/a")
    server.set("/p/a", 0.3)
    server.set("/p/b", 0.4)
    assert received(screen) == [("/p/b", (0.4,))]
    server.udp_close(client)
    server.set("/p/b", 0.5)
    assert received(screen) == [] and server.peers()["CLIENTS"] == []
    for call in (server.udp_listen, server.udp_ignore):
        with pytest.raises(KeyError):
            call(client, "/p/a")
    server.udp_close(client)            # twice: nothing


def datagrams(sock, seconds=0.3):
    out, end = [], time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        sock.settimeout(left)
        try:
            out.append(sock.recv(65536))
        except TimeoutError:
            break
    return out


def test_the_values_of_a_tick_are_one_bundle(server, screen):
    """R11: the values of a tick, and what another client wrote in a bundle; one value alone needs none."""
    client = server.udp_open("127.0.0.1", screen.getsockname()[1])
    for name in "abc":
        server.udp_listen(client, f"/p/{name}")
    received(screen)
    server.after(lambda: [server.set(f"/p/{name}", 0.25) for name in "abc"])
    of_the_host = datagrams(screen)
    assert [packets_of(d) for d in of_the_host] == [[encode_message(f"/p/{name}", [0.25]) for name in "abc"]]
    assert of_the_host[0].startswith(b"#bundle\0")
    written = [encode_message("/p/c", [0.75]), encode_message("/p/a", [0.125])]
    with connect(f"ws://127.0.0.1:{server.http_port}") as ws:
        ws.send(encode_bundle(written))
        assert datagrams(screen) == [encode_bundle(written)]
        ws.send(written[0])
        assert datagrams(screen) == [written[0]]


def test_what_does_not_fit_one_datagram_leaves_in_several_in_order(server, screen):
    with server.batch():
        for i in range(200):
            server.add_float(f"/many/{i:03}", 0.0)
    client = server.udp_open("127.0.0.1", screen.getsockname()[1])
    for i in range(200):
        server.udp_listen(client, f"/many/{i:03}")
    received(screen)
    server.after(lambda: [server.set(f"/many/{i:03}", 0.5) for i in range(200)])
    got = datagrams(screen)
    assert len(got) > 1 and all(d.startswith(b"#bundle\0") and len(d) <= 1400 for d in got)
    assert [m.address for d in got for m in decode_packet(d)] == [f"/many/{i:03}" for i in range(200)]


def test_a_write_of_another_client_reaches_it(server, screen):
    client = server.udp_open("127.0.0.1", screen.getsockname()[1])
    server.udp_listen(client, "/p/a")
    received(screen)
    with connect(f"ws://127.0.0.1:{server.http_port}") as ws:
        ws.send(encode_message("/p/a", [0.125]))
        assert received(screen) == [("/p/a", (0.125,))]


def test_a_rename_follows(server, screen):
    client = server.udp_open("127.0.0.1", screen.getsockname()[1])
    server.udp_listen(client, "/p/a")
    received(screen)
    server.rename("/p", "/q")
    server.set("/q/a", 0.25)
    assert ("/q/a", (0.25,)) in received(screen)


def test_the_host_sees_it_as_any_listener(server, screen):
    heard = []
    server.on_listen(lambda *a: heard.append(a))
    port = screen.getsockname()[1]
    client = server.udp_open("127.0.0.1", port)
    assert server.udp_open("127.0.0.1", port) == client         # the same destination: the same client
    server.udp_listen(client, "/p/a")
    assert until(lambda: heard) and heard == [("/p/a", True, 1, "LISTEN")]
    assert server.listeners("/p/a") == 1
    # it receives on that port, and connects from none
    assert server.peers()["CLIENTS"] == [{"IP": "127.0.0.1", "OSC_PORT": port, "LISTEN": ["/p/a"], "PACKETS": 0,
                                          "CALLS_LOST": 0}]
    server.udp_close(client)
    assert until(lambda: len(heard) == 2) and heard[1] == ("/p/a", False, 0, "disconnected")


def test_its_silence_closes_nothing(server, screen, monkeypatch):
    monkeypatch.setattr(core, "PING_TIMEOUT", 0.2)
    monkeypatch.setattr(core, "PING_PERIOD", 0.05)
    client = server.udp_open("127.0.0.1", screen.getsockname()[1])
    server.udp_listen(client, "/p/a")
    received(screen, 0.6)
    server.set("/p/a", 0.25)
    assert received(screen) == [("/p/a", (0.25,))]


def test_the_core_neither_pings_it_nor_waits_for_it():
    s = core.Server()
    s.ws_open("ws", 0.0, "127.0.0.1", 50000)
    s.ws_open("udp", 0.0, "127.0.0.1", osc_port=9000)
    pinged, closed = set(), set()
    for t in range(40):
        for a in s.tick(float(t)):
            if isinstance(a, core.Ping):
                pinged.add(a.client)
            elif isinstance(a, core.CloseWs):
                closed.add(a.client)
    assert (pinged, closed, set(s.clients)) == ({"ws"}, {"ws"}, {"udp"})
    s.ws_close("udp")
    s.ws_open("udp", 40.0, "127.0.0.1", 50001)                  # the same name, a WebSocket this time
    assert any(isinstance(a, core.Ping) for t in range(41, 48) for a in s.tick(float(t)))


def test_a_value_too_long_for_a_datagram_is_said_and_stops_nothing(server, screen, caplog):
    caplog.set_level("INFO", "prism_oscquery")
    client = server.udp_open("127.0.0.1", screen.getsockname()[1])
    server.udp_listen(client, "/text")
    server.udp_listen(client, "/p/a")
    received(screen)
    for i in range(3):
        server.set("/text", "x" * (20000 + i))
        server.set("/p/a", 0.1 * i)
        assert received(screen, 0.15) == [("/p/a", (pytest.approx(0.1 * i),))]
    said = [r.getMessage() for r in caplog.records if "too long" in r.getMessage() or "bytes" in r.getMessage()]
    assert len(said) == 1 and "/text" in said[0]


def test_an_address_that_is_no_ipv4_or_no_port_is_refused(server):
    for host, port in (("localhost", 9000), ("::1", 9000), ("127.0.0.1", 0), ("127.0.0.1", 65536)):
        with pytest.raises(ValueError):
            server.udp_open(host, port)


def test_it_opens_only_while_the_server_runs(screen):
    s = OscQueryServer("w", http_port=0, osc_port=0, listen="localhost", announce=False)
    s.add_float("/a", 0.5)
    with pytest.raises(RuntimeError):
        s.udp_open("127.0.0.1", 9000)
    gone = []
    s.on_listen(lambda *a: gone.append(a[1:]))
    s.start()
    client = s.udp_open("127.0.0.1", screen.getsockname()[1])
    s.udp_listen(client, "/a")
    assert received(screen)
    s.close()
    assert gone[-1] == (False, 0, "disconnected")
    with pytest.raises(KeyError):
        s.udp_listen(client, "/a")


class Failing:
    """A socket whose sends fail as given, then go."""

    def __init__(self, *errors):
        self.errors, self.sent = list(errors), []

    def sendto(self, data, to):
        if self.errors:
            raise self.errors.pop(0)
        self.sent.append((data, to))

    def close(self):
        pass


def test_a_send_that_fails_is_tried_once_more_only_after_a_closed_port(server, screen, caplog):
    """Windows reports a send to a port nobody holds at the next send, which
    then does not go. Simulated: the real thing needs Windows."""
    caplog.set_level("INFO", "prism_oscquery")
    to = ("127.0.0.1", screen.getsockname()[1])
    client = server.udp_open(*to)
    server._udp_out.close()
    fake = server._udp_out = Failing(ConnectionResetError())
    server.udp_listen(client, "/p/a")
    assert until(lambda: fake.sent) and fake.sent == [(encode_message("/p/a", [0.5]), to)]
    fake.errors = [OSError("no route"), OSError("no route")]
    server.set("/p/a", 0.1)
    assert until(lambda: len(fake.errors) == 1)
    server.set("/p/a", 0.2)
    assert until(lambda: not fake.errors)
    server.set("/p/a", 0.3)
    assert until(lambda: len(fake.sent) == 2)
    assert sum("no route" in r.getMessage() for r in caplog.records) == 1


def test_a_client_that_left_does_not_stop_the_writes_over_udp(server, screen):
    """A send to a port nobody holds, from a socket of its own: the OSC port
    goes on reading. On Windows this is what the socket of its own is for."""
    client = server.udp_open("127.0.0.1", screen.getsockname()[1])
    server.udp_listen(client, "/p/a")
    received(screen)
    screen.close()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
        for i in range(10):
            server.set("/p/a", i / 10)
            time.sleep(0.03)
            out.sendto(encode_message("/p/b", [i / 10]), ("127.0.0.1", server.osc_port))
        assert until(lambda: server.get("/p/b") == (pytest.approx(0.9),))


# -- a datagram the host takes before the core -------------------------------------

def test_the_host_takes_a_datagram_before_the_core(server):
    seen = []

    def take(data, peer):
        seen.append((bytes(data), peer))
        messages = decode_packet(data)
        if any(m.address == "/cmd" for m in messages):
            rest = [encode_message(m.address, m.args) for m in messages if m.address != "/cmd"]
            return encode_bundle(rest) if rest else True

    server.on_datagram(take)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
        out.bind(("127.0.0.1", 0))
        for packet in (encode_message("/cmd", [1]),                                               # taken
                       encode_message("/p/a", [0.25]),                                            # left
                       encode_bundle([encode_message("/cmd", [2]), encode_message("/p/b", [0.75])])):  # its rest
            out.sendto(packet, ("127.0.0.1", server.osc_port))
        assert until(lambda: server.get("/p/b") == (0.75,)) and server.get("/p/a") == (0.25,)
        assert [p for _, p in seen] == [out.getsockname()] * 3
    assert server.core.stats["unknown"] == 0


def test_a_callback_that_fails_leaves_the_datagram_to_the_core(server, caplog):
    server.on_datagram(lambda data, peer: 1 / 0)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
        out.sendto(encode_message("/p/a", [0.25]), ("127.0.0.1", server.osc_port))
        assert until(lambda: server.get("/p/a") == (0.25,))
    assert "callback failed" in caplog.text


def test_a_host_makes_its_own_commands_of_it(server, screen):
    """What LiveOSCQuery does: listen over UDP, asked over UDP."""
    def commands(data, peer):
        (m, *_) = decode_packet(data)
        if m.address == "/listen":
            server.udp_listen(server.udp_open(peer[0], m.args[1]), m.args[0])
            return True

    server.on_datagram(commands)
    screen.sendto(encode_message("/listen", ["/p/a", screen.getsockname()[1]]), ("127.0.0.1", server.osc_port))
    assert received(screen) == [("/p/a", (0.5,))]


def test_the_packets_of_a_bundle():
    a, b = encode_message("/a", [1]), encode_message("/b", ["x"])
    assert packets_of(a) == [a]
    assert packets_of(encode_bundle([a, b])) == [a, b]
