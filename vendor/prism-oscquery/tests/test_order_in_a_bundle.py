# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""What a client writes in one bundle reaches the others in the order written
(R11 of the PRISM specification): until 0.8.0 the impulses came after the
values. And a value written as JSON in a text frame, which another server of
PRISM took without bounding it: this one writes nothing."""

import json
import time

import pytest

from prism_oscquery.osc import IMPULSE, decode_packet, encode_bundle, encode_message
from prism_oscquery.publish import ParDesc, leaf_of
from prism_oscquery.server import Log, SendBinary, Server


def bounded(address):
    return leaf_of(ParDesc("", address, "Float", address=address, min=(0.0,), max=(1.0,), clamp_min=(True,),
                           clamp_max=(True,)))


@pytest.fixture
def s():
    s = Server()
    s.change({"/a": bounded("/a"), "/b": bounded("/b"), "/go": leaf_of(ParDesc("", "/go", "Pulse", address="/go"))},
             values={"/a": (0.5,), "/b": (0.5,)})
    for client in ("writer", "other"):
        s.ws_open(client)
        for address in ("/a", "/b", "/go"):
            s.ws_text(client, json.dumps({"COMMAND": "LISTEN", "DATA": address}))
    s.flush_out()
    return s


def sent(actions, client="other"):
    return [m.address if m.args == (IMPULSE,) else (m.address, *m.args)
            for a in actions if isinstance(a, SendBinary) and a.client == client for m in decode_packet(a.data)]


def bundle(*messages):
    return encode_bundle([encode_message(m, [IMPULSE]) if isinstance(m, str) else encode_message(m[0], m[1:])
                          for m in messages])


@pytest.mark.parametrize("written", [
    ["/go", ("/a", 0.25)],
    [("/a", 0.25), "/go", ("/b", 0.75)],
    ["/go", ("/a", 0.25), "/go", ("/b", 0.75), "/go"],
])
def test_impulses_and_values_keep_their_order(s, written):
    s.ws_binary("writer", bundle(*written))
    s.flush_in()
    out = s.flush_out()
    assert sent(out) == written and sent(out, "writer") == []
    assert len([a for a in out if isinstance(a, SendBinary)]) == 1          # in one bundle


def test_the_last_of_two_values_leaves_in_its_own_place(s):
    s.ws_binary("writer", bundle(("/a", 0.25), "/go", ("/a", 0.75)))
    s.flush_in()
    assert sent(s.flush_out()) == ["/go", ("/a", 0.75)]


def test_a_host_that_reads_its_values_at_the_end_of_the_frame_gives_them_first(s):
    """It does not know when they changed: a pulse finds the values set with it, as before."""
    s.td_pulse("/go")
    s.frame_values({"/a": (0.25,)})
    assert sent(s.flush_out()) == [("/a", 0.25), "/go"]
    s.td_pulse("/go")
    s.frame_values({"/a": (0.75,)}, {"/a": s.place()})
    assert sent(s.flush_out()) == ["/go", ("/a", 0.75)]


def test_a_value_and_a_pulse_of_the_frame_of_a_rename_reach_the_listeners_at_the_new_address(s):
    s.ws_binary("writer", bundle(("/a", 0.25), "/go"))
    s.flush_in()
    s.change(renamed=[("/a", "/new/a"), ("/go", "/new/go")])
    assert sent(s.flush_out()) == [("/new/a", 0.25), "/new/go"]


# -- OscQueryServer ------------------------------------------------------------------------

@pytest.fixture
def server():
    pytest.importorskip("websockets")
    from prism_oscquery.net import OscQueryServer
    s = OscQueryServer("w", http_port=0, osc_port=0, listen="localhost", announce=False)
    for name in "zyx":
        s.add_float(f"/p/{name}", 0.5)
    s.add_pulse("/p/go")
    with s:
        yield s


@pytest.fixture
def screen(server):
    """What a client that listens to everything receives, read by next()."""
    from websockets.sync.client import connect
    with connect(f"ws://127.0.0.1:{server.http_port}") as ws:
        for name in ("z", "y", "x", "go"):
            ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": f"/p/{name}"}))
        end = time.monotonic() + 3
        while len(server.listen_counts()) < 4 and time.monotonic() < end:
            time.sleep(0.01)

        def received(count):
            got = []
            while len(got) < count:
                data = ws.recv(timeout=2)
                if isinstance(data, bytes):
                    got += [m.address if m.args == (IMPULSE,) else (m.address, *m.args) for m in decode_packet(data)]
            return got
        yield received


def test_what_the_host_does_in_a_tick_leaves_in_that_order(server, screen):
    def host():
        server.set("/p/z", 0.25)
        server.pulse("/p/go")
        server.set("/p/x", 0.25)
        server.set("/p/y", 0.25)
        server.set("/p/z", 0.75)
        server.pulse("/p/go")
    server.after(host)
    assert screen(5) == ["/p/go", ("/p/x", 0.25), ("/p/y", 0.25), ("/p/z", 0.75), "/p/go"]


def test_what_the_host_does_just_before_and_after_a_rename_is_not_lost(server, screen):
    for turn, (old, new) in enumerate([("/p", "/q"), ("/q", "/r"), ("/r", "/p")] * 10):
        server.set(f"{old}/z", turn / 64)
        server.pulse(f"{old}/go")
        server.rename(old, new)
        server.pulse(f"{new}/go")
        server.set(f"{new}/x", turn / 64)
        assert sorted(screen(4), key=str) == sorted([(f"{new}/z", turn / 64), (f"{new}/x", turn / 64)] + [f"{new}/go"] * 2,
                                              key=str), turn
        assert server.get(f"{new}/z") == (turn / 64,)


@pytest.mark.parametrize("text", [{"/a": 7.5}, {"/a": [7.5]}, {"/a": 0.25}, {"FULL_PATH": "/a", "VALUE": [7.5]}])
def test_a_value_written_as_json_changes_nothing(s, text):
    """It is not in the proposal: the text is ignored, and said once. The same value in OSC is bounded."""
    said = s.ws_text("writer", json.dumps(text))
    assert [type(a) for a in said] == [Log] and "ignored" in said[0].message
    assert s.flush_in() == [] and s.values["/a"] == (0.5,) and sent(s.flush_out()) == []
    s.ws_binary("writer", encode_message("/a", [7.5]))
    s.flush_in()
    assert s.values["/a"] == (1.0,)
