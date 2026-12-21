# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Who listens to an address: the count, and a callback when the first client
starts and the last one stops, whatever the way it stops."""

import json
import time

import pytest

from prism_oscquery import server as core
from prism_oscquery.publish import ParDesc, leaf_of


def leaf(address):
    return leaf_of(ParDesc("", address, "Float", address=address))


def served(*addresses):
    s = core.Server(name="l")
    s.change({a: leaf(a) for a in addresses}, (), {a: (0.5,) for a in addresses})
    return s


def listening(actions):
    return [(a.address, a.listening, a.count, a.why) for a in actions if isinstance(a, core.Listening)]


def text(kind, path):
    return json.dumps({"COMMAND": kind, "DATA": path})


def test_the_first_listen_and_the_last_ignore():
    s = served("/a", "/b")
    s.ws_open("c1", 0.0)
    s.ws_open("c2", 0.0)
    assert listening(s.ws_text("c1", text("LISTEN", "/a"), 0.1)) == [("/a", True, 1, "LISTEN")]
    assert listening(s.ws_text("c2", text("LISTEN", "/a"), 0.1)) == []
    assert listening(s.ws_text("c2", text("LISTEN", "/a"), 0.1)) == []           # twice: once
    assert s.listeners == {"/a": 2}
    assert listening(s.ws_text("c1", text("IGNORE", "/a"), 0.2)) == []
    assert listening(s.ws_text("c2", text("IGNORE", "/a"), 0.2)) == [("/a", False, 0, "IGNORE")]
    assert listening(s.ws_text("c2", text("IGNORE", "/a"), 0.2)) == []
    assert s.listeners == {}


def test_a_client_that_goes_stops_listening():
    s = served("/a", "/b")
    s.ws_open("c1", 0.0)
    s.ws_text("c1", text("LISTEN", "/a"), 0.1)
    s.ws_text("c1", text("LISTEN", "/b"), 0.1)
    assert sorted(listening(s.ws_close("c1"))) == [("/a", False, 0, "disconnected"), ("/b", False, 0, "disconnected")]


def test_a_client_dropped_for_silence_stops_listening():
    s = served("/a")
    s.ws_open("c1", 0.0)
    s.ws_text("c1", text("LISTEN", "/a"), 0.1)
    actions = []
    for t in range(1, int(core.PING_TIMEOUT) + 3):      # a tick a second: a silent client, a host that runs
        actions += s.tick(float(t))
    assert listening(actions) == [("/a", False, 0, "dropped")]


def test_an_address_listened_to_before_it_exists_counts_once_added():
    s = served("/a")
    s.ws_open("c1", 0.0)
    assert listening(s.ws_text("c1", text("LISTEN", "/later"), 0.1)) == []
    assert listening(s.change({"/later": leaf("/later")}, (), {})) == [("/later", True, 1, "added")]


def test_an_address_removed_stops_being_listened_to():
    s = served("/a", "/g/b")
    s.ws_open("c1", 0.0)
    s.ws_text("c1", text("LISTEN", "/g/b"), 0.1)
    assert listening(s.change({}, ["/g"], {})) == [("/g/b", False, 0, "removed")]


def test_a_reset_stops_every_listener():
    s = served("/a")
    s.ws_open("c1", 0.0)
    s.ws_text("c1", text("LISTEN", "/a"), 0.1)
    assert listening(s.reset() or []) == [("/a", False, 0, "reset")]


# -- on real sockets ------------------------------------------------------------------

pytest.importorskip("websockets")

from websockets.sync.client import connect          # noqa: E402

from prism_oscquery.net import OscQueryServer       # noqa: E402


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def test_the_server_calls_back_and_counts():
    server = OscQueryServer("l", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/a", 0.5)
    calls = []
    server.on_listen(lambda address, on, count, why: calls.append((address, on, count, why)))
    with server:
        with connect(f"ws://127.0.0.1:{server.http_port}") as ws:
            ws.send(text("LISTEN", "/a"))
            assert until(lambda: calls == [("/a", True, 1, "LISTEN")]), calls
            assert server.listeners("/a") == 1 and server.listen_counts() == {"/a": 1}
        assert until(lambda: calls[-1:] == [("/a", False, 0, "disconnected")]), calls
        assert server.listeners("/a") == 0
