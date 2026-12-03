# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""after(callback): told, on the object's thread, once every request made
before it has entered the core, in order with what on_change() reports."""

import threading
import time

import pytest

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryClient, OscQueryServer  # noqa: E402


def until(condition, seconds=4.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.005)
    return condition()


@pytest.fixture
def pair():
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/a", 0.25)
    server.add_float("/b", 0.25)
    server.start()
    client = OscQueryClient(host="127.0.0.1", port=server.http_port, name="py").start()
    assert client.wait_connected(5)
    yield server, client
    client.close()
    server.close()


def test_a_write_has_entered_the_session_when_after_runs(pair):
    server, client = pair
    seen = []

    def mark():
        session = client.session
        seen.append((threading.current_thread() is client.owner, client.get("/a"),
                     "/a" in session._out or "/a" in session._sent))
    client.set("/a", 0.75)
    client.after(mark)
    assert until(lambda: seen)
    assert seen == [(True, (0.75,), True)]
    assert until(lambda: server.get("/a") == (0.75,))


def test_after_runs_after_listen_and_ignore_in_order(pair):
    _, client = pair
    order = []
    client.ignore("/b")
    client.after(lambda: order.append(client.session.wants("/b")))
    client.listen("/b")
    client.after(lambda: order.append(client.session.wants("/b")))
    assert until(lambda: len(order) == 2)
    assert order == [False, True]


def test_after_on_the_server_runs_once_set_is_in(pair):
    server, _ = pair
    seen = []
    server.set("/b", 0.5)
    server.after(lambda: seen.append(server.get("/b")))
    assert until(lambda: seen) and seen == [(0.5,)]


def test_after_close_nothing_runs():
    server = OscQueryServer("dev", http_port=0, osc_port=0, listen="localhost", announce=False).start()
    server.close()
    seen = []
    server.after(lambda: seen.append(1))
    time.sleep(0.1)
    assert seen == []
