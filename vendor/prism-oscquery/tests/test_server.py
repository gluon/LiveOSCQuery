# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import json

from pytest import approx

from prism_oscquery.osc import decode_packet, encode_bundle, encode_message
from prism_oscquery.publish import ParDesc
from prism_oscquery.server import CROSS_FRAMES, GESTURE_HOLD, MAX_SENDERS, Log, Pulse, SendBinary, SendText, Server, SetValues
from prism_oscquery.session import Session
from prism_oscquery import session as S


def par(style, name, page="Look", size=1, **kw):
    defaults = dict(label=name, norm_min=(0.0,) * size, norm_max=(1.0,) * size, min=(0.0,) * size,
                    max=(1.0,) * size, clamp_min=(True,) * size, clamp_max=(True,) * size)
    defaults.update(kw)
    return ParDesc(page, name, style, size=size, **defaults)


PARS = [par("Float", "Gain"), par("Int", "Count", max=(10.0,)), par("Toggle", "Enable"),
        par("Menu", "Shape", menu=("sine", "saw")), par("RGBA", "Color", size=3),
        par("Pulse", "Go"), par("Momentary", "Hold"), par("Float", "Lock", readonly=True),
        par("Python", "Py", page="Other")]
VALUES = {"/look/gain": (0.5,), "/look/count": (3,), "/look/enable": (False,), "/look/shape": ("sine",),
          "/look/color": (1.0, 0.5, 0.0), "/look/hold": (False,), "/look/lock": (0.25,)}


def server():
    s = Server(name="tdtest", osc_port=7111)
    s.update(PARS, VALUES)
    s.flush_out()
    return s


def listening(s, client, *paths):
    s.ws_open(client)
    for p in paths:
        s.ws_text(client, json.dumps({"COMMAND": "LISTEN", "DATA": p}))


def listening_to_all(s, client):
    listening(s, client, *s.leaves)


def sent_to(actions, client):
    out = []
    for a in actions:
        if isinstance(a, SendBinary) and a.client == client:
            out += [(m.address, m.typetags, m.args) for m in decode_packet(a.data)]
    return out


def test_host_info_lists_only_what_is_served():
    s = server()
    info = json.loads(s.http("/", {"HOST_INFO": "1"}).body)
    assert info["NAME"] == "tdtest" and info["OSC_PORT"] == 7111 and info["OSC_TRANSPORT"] == "UDP"
    assert set(info["EXTENSIONS"]) == {"ACCESS", "VALUE", "RANGE", "DESCRIPTION", "CLIPMODE", "UNIT", "CRITICAL", "LISTEN",
                                       "PATH_ADDED", "PATH_REMOVED", "PATH_RENAMED", "PATH_CHANGED",
                                       "ATTRIBUTES_CHANGED", "OSC_STREAMING",
                                       "PRISM_CONNECTIONS", "EXTENDED_TYPE", "PEERS", "CLIENT_NAME",
                                       "LISTEN_CALLS"}
    assert json.loads(s.http("/", {"HOST_INFO": ""}).body) == info


def test_tree_subtree_attribute_and_errors():
    s = server()
    root = json.loads(s.http("/", {}).body)
    assert root["FULL_PATH"] == "/" and list(root["CONTENTS"]) == ["look"]
    look = root["CONTENTS"]["look"]
    assert sorted(look["CONTENTS"]) == ["color", "count", "enable", "gain", "go", "hold", "lock", "shape"]
    assert look["CONTENTS"]["gain"]["VALUE"] == [0.5]
    assert json.loads(s.http("/look", {}).body)["FULL_PATH"] == "/look"
    assert json.loads(s.http("/look/", {}).body)["FULL_PATH"] == "/look"
    assert json.loads(s.http("/look/count", {"VALUE": ""}).body) == {"VALUE": [3]}
    assert json.loads(s.http("/look/count", {"RANGE": ""}).body) == {"RANGE": [{"MIN": 0, "MAX": 10}]}
    assert s.http("/nope", {}).code == 404


def empty(reply):
    return reply.code == 200 and json.loads(reply.body) == {}


def test_a_known_attribute_a_node_does_not_have_is_an_empty_object():
    """The proposal shows {} for the TYPE of a container, and asks it for a
    value not yet defined."""
    s = server()
    assert empty(s.http("/look", {"TYPE": ""}))
    assert empty(s.http("/look", {"VALUE": ""}))
    assert empty(s.http("/", {"RANGE": ""}))
    assert empty(s.http("/look/go", {"VALUE": ""}))
    assert empty(s.http("/look/gain", {"UNIT": ""}))
    assert json.loads(s.http("/look/gain", {"CRITICAL": ""}).body) == {"CRITICAL": True}


def test_a_value_not_yet_defined_is_an_empty_object():
    s = Server(name="tdtest", osc_port=7111)
    s.update(PARS, {})
    assert empty(s.http("/look/gain", {"VALUE": ""}))


def test_an_unknown_attribute_is_400_without_a_body():
    """D-0063: 204 until 0.4.0; the other cases are in test_http_status.py."""
    s = server()
    for path in ("/look/gain", "/look", "/"):
        reply = s.http(path, {"FOOBAR": ""})
        assert (reply.code, reply.body) == (400, "")
    assert s.http("/nope", {"FOOBAR": ""}).code == 404
    assert s.unpublished[0].name == "Py"


def test_values_go_only_to_listeners_once_per_frame_last_value():
    s = server()
    listening(s, "a", "/look/gain")
    listening_to_all(s, "b")
    s.ws_open("c")                          # listens to nothing
    s.frame_values({"/look/gain": (0.6,), "/look/count": (4,)})
    s.frame_values({"/look/gain": (0.7,)})
    out = s.flush_out()
    assert sent_to(out, "a") == [("/look/gain", "f", (0.699999988079071,))]
    assert sorted(sent_to(out, "b")) == [("/look/count", "i", (4,)), ("/look/gain", "f", (0.699999988079071,))]
    assert sent_to(out, "c") == []
    assert [a for a in out if isinstance(a, SendBinary) and a.client == "b"][0].data.startswith(b"#bundle")
    assert s.flush_out() == []              # nothing new


def test_ignore_stops_the_values():
    s = server()
    listening(s, "a", "/look/gain")
    s.ws_text("a", json.dumps({"COMMAND": "IGNORE", "DATA": "/look/gain"}))
    s.frame_values({"/look/gain": (0.9,)})
    assert sent_to(s.flush_out(), "a") == []


def test_incoming_values_are_applied_once_per_frame_bounded_and_not_echoed():
    s = server()
    listening_to_all(s, "a")
    listening_to_all(s, "b")
    s.ws_binary("a", encode_message("/look/gain", [0.2], "f"))
    s.ws_binary("a", encode_bundle([encode_message("/look/gain", [5.0], "f"),
                                    encode_message("/look/count", [7], "i")]))
    actions = s.flush_in()
    [sv] = [a for a in actions if isinstance(a, SetValues)]
    assert dict(sv.updates) == {"/look/gain": (1.0,), "/look/count": (7,)}
    out = s.flush_out()
    # count applied as written: no echo; gain bounded from 5.0 to 1.0: the sender gets 1.0 back
    assert sent_to(out, "a") == [("/look/gain", "f", (1.0,))]
    assert sorted(sent_to(out, "b")) == [("/look/count", "i", (7,)), ("/look/gain", "f", (1.0,))]
    # the host reads back what it wrote: no change, nothing sent again
    s.frame_values({"/look/gain": (1.0,), "/look/count": (7,)})
    assert s.flush_out() == []


def test_udp_values_reach_every_websocket_listener():
    s = server()
    listening_to_all(s, "a")
    s.udp(encode_message("/look/enable", [True], "T"), ("127.0.0.1", 50000))
    s.ws_binary("a", encode_message("/look/count", [2], "i"))
    assert (s.stats["received_udp"], s.stats["received_ws"]) == (1, 1)
    s.flush_in()
    assert sent_to(s.flush_out(), "a") == [("/look/enable", "T", (True,))]     # count was a's own


def test_readonly_writes_are_refused_counted_and_logged_once():
    s = server()
    listening_to_all(s, "a")
    logs = s.ws_binary("a", encode_message("/look/lock", [0.9], "f"))
    logs += s.ws_binary("a", encode_message("/look/lock", [0.8], "f"))
    assert s.stats["refused"] == 2
    assert [l.message for l in logs if isinstance(l, Log)] == ["refused /look/lock: ACCESS 1: read-only"]
    assert not [a for a in s.flush_in() if isinstance(a, SetValues)]


def test_unknown_and_undecodable_are_counted():
    s = server()
    s.ws_open("a")
    s.ws_binary("a", encode_message("/nope", [1], "i"))
    s.ws_binary("a", b"garbage")
    assert s.stats["unknown"] == 1 and s.stats["undecodable"] == 1


def test_received_pulse_fires_once_and_is_not_reported_back_as_new():
    s = server()
    listening_to_all(s, "a")
    listening_to_all(s, "b")
    s.ws_binary("a", encode_message("/look/go", [], ""))
    actions = s.flush_in()
    assert [a for a in actions if isinstance(a, Pulse)] == [Pulse("/look/go")]
    s.td_pulse("/look/go")                  # the parameter reports the pulse it was given
    out = s.flush_out()
    assert sent_to(out, "a") == []
    assert [m[:2] for m in sent_to(out, "b")] == [("/look/go", "I")]
    s.td_pulse("/look/go")                  # a later pulse from TouchDesigner is new
    assert sent_to(s.flush_out(), "a")[0][:2] == ("/look/go", "I")


def test_momentary_sends_an_impulse_when_it_switches_on():
    s = server()
    listening(s, "a", "/look/hold")
    s.frame_values({"/look/hold": (True,)})
    assert [m[:2] for m in sent_to(s.flush_out(), "a")] == [("/look/hold", "I")]
    s.frame_values({"/look/hold": (False,)})
    assert s.flush_out() == []


def test_tree_changes_are_batched_and_libossia_gets_the_node():
    s = server()
    s.ws_open("a")
    pars = [p for p in PARS if p.name != "Count"] + [par("Float", "Extra", page="New")]
    pars = [par("Float", "Gain", label="Gain dB") if p.name == "Gain" else p for p in pars]
    pars = [par("Float", "Color", size=3) if p.name == "Color" else p for p in pars]
    s.update(pars, {**VALUES, "/new/extra": (0.1,)})
    texts = [json.loads(a.text) for a in s.flush_out() if isinstance(a, SendText)]
    kinds = [(t["COMMAND"], t["DATA"] if isinstance(t["DATA"], str) else t["DATA"]["FULL_PATH"]) for t in texts]
    assert kinds == [
        ("PATH_REMOVED", "/look/color"), ("PATH_REMOVED", "/look/count"),
        ("PATH_ADDED", "/new"),
        ("PATH_ADDED", "/look/color"), ("ATTRIBUTES_CHANGED", "/look/color"),
        ("PATH_ADDED", "/new/extra"), ("ATTRIBUTES_CHANGED", "/new/extra"),
        ("ATTRIBUTES_CHANGED", "/look/gain"),
        ("PATH_CHANGED", "/")]
    added = texts[6]["DATA"]
    assert added["TYPE"] == "f" and added["VALUE"] == [0.1] and "RANGE" in added
    assert texts[-2]["DATA"]["DESCRIPTION"] == "Gain dB"
    s.update([p for p in pars if p.page != "New"], VALUES)
    texts = [json.loads(a.text) for a in s.flush_out() if isinstance(a, SendText)]
    assert [(t["COMMAND"], t["DATA"]) for t in texts] == [("PATH_REMOVED", "/new/extra"), ("PATH_REMOVED", "/new"),
                                                          ("PATH_CHANGED", "/new")]


def test_unchanged_reading_sends_nothing():
    s = server()
    s.ws_open("a")
    s.update(PARS, VALUES)
    assert s.flush_out() == []


def test_the_phase_one_client_reads_this_server():
    """The client session of this package connects to the server and sees
    every published type, range and access."""
    s = server()
    c = Session()
    actions = c.connect("tdtest", 7110, 0.0)
    fetch = [a for a in actions if isinstance(a, S.Fetch)][0]
    reply = s.http(fetch.path, {fetch.query: ""})
    actions = c.on_fetch(fetch.purpose, True, reply.body, 0.0, attempt=fetch.attempt)
    fetch = [a for a in actions if isinstance(a, S.Fetch)][0]
    actions = c.on_fetch(fetch.purpose, True, s.http(fetch.path, {}).body, 0.0, attempt=fetch.attempt)
    styles = {a: (sp.style, sp.size, sp.readonly) for a, sp in c.specs.items()}
    assert styles == {
        "/look/gain": ("Float", 1, False), "/look/count": ("Int", 1, False), "/look/enable": ("Toggle", 1, False),
        "/look/shape": ("Menu", 1, False), "/look/color": ("RGB", 3, False), "/look/go": ("Pulse", 1, False),
        "/look/hold": ("Pulse", 1, False), "/look/lock": ("Float", 1, True)}
    assert c.specs["/look/count"].maxs == (10,)
    assert c.specs["/look/shape"].menu == ("sine", "saw")


def test_a_silent_client_is_dropped_once_and_gets_nothing_more():
    from prism_oscquery.server import PING_PERIOD, PING_TIMEOUT, CloseWs, Ping
    s = server()
    s.ws_open("alive", now=0.0)
    s.ws_open("ghost", now=0.0)
    for c in ("alive", "ghost"):
        s.ws_text(c, json.dumps({"COMMAND": "LISTEN", "DATA": "/look/gain"}), now=0.0)
    assert sorted(a.client for a in s.tick(0.0) if isinstance(a, Ping)) == ["alive", "ghost"]
    assert s.tick(PING_PERIOD / 2) == []                    # no ping before the period
    t = 0.0
    while t < PING_TIMEOUT:
        t += 1.0
        s.ws_pong("alive", now=t)                           # only the live client answers
        actions = s.tick(t)
        assert not [a for a in actions if isinstance(a, CloseWs)], t
    t += 1.0
    s.ws_pong("alive", now=t)
    actions = s.tick(t)
    assert [a for a in actions if isinstance(a, CloseWs)] == [CloseWs("ghost", 1011, "answered nothing for 16 s")]
    assert [l.message for l in actions if isinstance(l, Log)] == ["client ghost answered nothing for 16 s: dropped"]
    assert sorted(s.clients) == ["alive"]
    assert not [a for a in s.tick(t + PING_PERIOD) if isinstance(a, (CloseWs, Log))]   # logged once
    assert [a.client for a in s.tick(t + 2 * PING_PERIOD) if isinstance(a, Ping)] == ["alive"]
    s.frame_values({"/look/gain": (0.9,)})
    assert sent_to(s.flush_out(), "ghost") == []           # gets nothing more
    s.ws_binary("ghost", encode_message("/look/gain", [0.1], "f"), now=t)
    assert s.stats["received"] == 0                         # what it still sends is ignored
    assert s.ws_close("ghost") == []                        # its late close changes nothing


def test_any_frame_from_a_client_counts_as_an_answer():
    from prism_oscquery.server import PING_TIMEOUT, CloseWs
    s = server()
    s.ws_open("a", now=0.0)
    s.tick(0.0)
    t = 0.0
    while t < 3 * PING_TIMEOUT:
        t += 2.0
        s.ws_binary("a", encode_message("/look/gain", [0.5], "f"), now=t)
        assert not [x for x in s.tick(t) if isinstance(x, CloseWs)]


def test_a_refused_write_sends_the_real_value_back_to_its_sender_only():
    s = server()
    s.ws_open("a")                          # a listens to nothing: the answer goes all the same
    listening_to_all(s, "b")
    s.ws_binary("a", encode_bundle([encode_message("/look/lock", [0.9], "f"),
                                    encode_message("/look/shape", ["noise"], "s")]))
    assert s.stats["refused"] == 2
    assert not [x for x in s.flush_in() if isinstance(x, SetValues)]
    out = s.flush_out()
    assert sorted(sent_to(out, "a")) == [("/look/lock", "f", (0.25,)), ("/look/shape", "s", ("sine",))]
    assert sent_to(out, "b") == []
    assert s.flush_out() == []              # once


def test_a_write_applied_as_written_is_not_echoed():
    s = server()
    listening_to_all(s, "a")
    s.ws_binary("a", encode_message("/look/gain", [0.75], "f"))
    s.ws_binary("a", encode_message("/look/count", [4], "i"))
    s.flush_in()
    assert sent_to(s.flush_out(), "a") == []


def test_a_write_that_crossed_a_value_sent_to_its_sender_goes_back_to_it():
    """TouchDesigner sends 0.7 to a while a sends 0.2: the two messages
    cross. The server applies 0.2, last; a, which received 0.7 after it
    sent 0.2, shows 0.7. Without an answer, the two would stay apart."""
    s = server()
    listening_to_all(s, "a")
    s.frame_values({"/look/gain": (0.7,)})
    assert sent_to(s.flush_out(), "a") == [("/look/gain", "f", (approx(0.7),))]
    s.ws_binary("a", encode_message("/look/gain", [0.2], "f"))
    [sv] = [x for x in s.flush_in() if isinstance(x, SetValues)]
    assert dict(sv.updates) == {"/look/gain": (approx(0.2),)}
    assert sent_to(s.flush_out(), "a") == [("/look/gain", "f", (approx(0.2),))]
    assert s.flush_out() == []              # once


def test_the_answer_to_a_crossing_write_does_not_make_the_next_writes_crossings():
    """Measured by tests/bidir_td.py: an answer counted as a value sent made
    the client's next write a crossing, whose answer made the next one a
    crossing: 50 writes from Max, one every frame or so, 50 values back.
    Only the writes within CROSS_FRAMES frames of TouchDesigner's own value
    are answered."""
    s = server()
    listening_to_all(s, "a")
    s.frame_values({"/look/gain": (0.7,)})
    s.flush_out()
    answered = 0
    for k in range(2 * CROSS_FRAMES):
        s.ws_binary("a", encode_message("/look/gain", [0.1 + 0.01 * k], "f"))
        s.flush_in()
        answered += len(sent_to(s.flush_out(), "a"))
    assert answered == CROSS_FRAMES


def test_a_write_long_after_the_last_value_sent_to_its_sender_is_not_echoed():
    s = server()
    listening_to_all(s, "a")
    s.frame_values({"/look/gain": (0.7,)})
    s.flush_out()
    for _ in range(CROSS_FRAMES):
        s.flush_out()
    s.ws_binary("a", encode_message("/look/gain", [0.2], "f"))
    s.flush_in()
    assert sent_to(s.flush_out(), "a") == []


def test_a_write_of_the_value_just_sent_to_its_sender_is_not_echoed():
    s = server()
    listening_to_all(s, "a")
    listening_to_all(s, "b")
    s.frame_values({"/look/gain": (0.75,)})
    s.flush_out()
    s.ws_binary("a", encode_message("/look/gain", [0.75], "f"))
    s.ws_binary("b", encode_message("/look/count", [4], "i"))
    s.flush_in()
    out = s.flush_out()
    assert sent_to(out, "a") == [("/look/count", "i", (4,))]   # b's value, not its own


def test_a_refused_udp_write_answers_nobody():
    s = server()
    listening_to_all(s, "a")
    s.udp(encode_message("/look/lock", [0.9], "f"), ("127.0.0.1", 50000))
    s.flush_in()
    assert s.flush_out() == []


def streaming(s, client, host, sender, *paths):
    """A client that follows over the WebSocket and writes over UDP from the
    port it announced, as libossia does for a leaf that is not CRITICAL."""
    s.ws_open(client, host=host)
    for p in paths:
        s.ws_text(client, json.dumps({"COMMAND": "LISTEN", "DATA": p}))
    s.ws_text(client, json.dumps({"COMMAND": "START_OSC_STREAMING",
                                  "DATA": {"LOCAL_SERVER_PORT": 0, "LOCAL_SENDER_PORT": sender}}))


def test_a_udp_write_from_the_sender_port_a_client_announced_is_not_echoed_to_it():
    """Measured by tests/bidir_td.py before this: a peer that listens over
    the WebSocket and writes 50 values over UDP got all 50 back."""
    s = server()
    streaming(s, "a", "127.0.0.1", 50000, *s.leaves)
    listening_to_all(s, "b")
    s.udp(encode_message("/look/gain", [0.75], "f"), ("127.0.0.1", 50000))
    assert (s.stats["received_udp"], s.stats["received_ws"]) == (1, 0)
    s.flush_in()
    out = s.flush_out()
    assert sent_to(out, "a") == []
    assert sent_to(out, "b") == [("/look/gain", "f", (approx(0.75),))]


def test_a_udp_write_that_crossed_a_value_sent_to_its_sender_goes_back_to_it():
    s = server()
    streaming(s, "a", "127.0.0.1", 50000, *s.leaves)
    s.frame_values({"/look/gain": (0.7,)})
    s.flush_out()
    s.udp(encode_message("/look/gain", [0.2], "f"), ("127.0.0.1", 50000))
    s.flush_in()
    assert sent_to(s.flush_out(), "a") == [("/look/gain", "f", (approx(0.2),))]
    assert s.flush_out() == []


def test_a_bounded_udp_write_sends_the_real_value_to_its_sender():
    s = server()
    streaming(s, "a", "127.0.0.1", 50000, "/look/gain")
    s.udp(encode_message("/look/count", [40], "i"), ("127.0.0.1", 50000))
    s.flush_in()
    assert sent_to(s.flush_out(), "a") == [("/look/count", "i", (10,))]


def test_a_udp_sender_is_known_by_its_host_and_port_together():
    s = server()
    streaming(s, "a", "10.0.0.2", 50000, *s.leaves)
    s.udp(encode_message("/look/gain", [0.75], "f"), ("10.0.0.3", 50000))   # another machine, same port
    s.flush_in()
    assert sent_to(s.flush_out(), "a") == [("/look/gain", "f", (approx(0.75),))]


def test_a_closed_client_no_longer_owns_its_sender_port():
    s = server()
    streaming(s, "a", "127.0.0.1", 50000, *s.leaves)
    s.ws_close("a")
    streaming(s, "b", "127.0.0.1", 50001, *s.leaves)
    s.udp(encode_message("/look/gain", [0.75], "f"), ("127.0.0.1", 50000))
    s.flush_in()
    assert sent_to(s.flush_out(), "b") == [("/look/gain", "f", (approx(0.75),))]


def traces(actions):
    from prism_oscquery.server import Trace
    return [a.message for a in actions if isinstance(a, Trace)]


def test_trace_says_what_became_of_every_message():
    s = server()
    s.trace = True
    s.ws_open("a")
    out = s.ws_text("a", json.dumps({"COMMAND": "LISTEN", "DATA": "/look"}))
    out += s.ws_binary("a", encode_bundle([
        encode_message("/look/gain", [0.2], "f"), encode_message("/look/gain", [0.4], "f"),
        encode_message("/look/count", [99], "i"), encode_message("/look/shape", ["sine"], "s"),
        encode_message("/look/lock", [0.9], "f"), encode_message("/nope", [1], "i"),
        encode_message("/look/go", [], "")]))
    out += s.udp(encode_message("/look/enable", [True], "T"), ("10.0.0.2", 50000))
    out += s.flush_in()
    assert traces(out) == [
        "ws a LISTEN /look",
        "rx ws a /look/gain 0.2 -> replaced by a newer value of the frame",
        "rx ws a /look/lock 0.9 -> refused: ACCESS 1: read-only",
        "rx ws a /nope 1 -> unknown address",
        "rx ws a /look/gain 0.4 -> applied",
        "rx ws a /look/count 99 -> applied bounded to 10",
        "rx ws a /look/shape 'sine' -> unchanged",
        "rx udp 10.0.0.2:50000 /look/enable True -> applied",
        "rx ws a /look/go  -> pulse fired"]


def test_no_trace_when_off():
    s = server()
    s.ws_open("a")
    out = s.ws_text("a", json.dumps({"COMMAND": "LISTEN", "DATA": "/"}))
    out += s.ws_binary("a", encode_message("/look/gain", [0.2], "f")) + s.flush_in()
    assert traces(out) == []


def test_a_pause_of_the_server_is_not_held_against_its_clients():
    from prism_oscquery.server import PING_TIMEOUT, CloseWs
    s = server()
    s.ws_open("a", now=0.0)
    s.tick(0.0)
    s.tick(1.0)
    out = s.tick(1.0 + 420.0)                   # the host did not run for 420 s
    assert not [x for x in out if isinstance(x, CloseWs)]
    assert "server paused for 420 s" in [x for x in out if isinstance(x, Log)][0].message
    t = 421.0
    while t < 421.0 + PING_TIMEOUT:            # silent from then on: dropped after the timeout
        t += 1.0
        assert not [x for x in s.tick(t) if isinstance(x, CloseWs)]
    t += 1.0
    assert [x for x in s.tick(t) if isinstance(x, CloseWs)] == [CloseWs("a", 1011, "answered nothing for 16 s")]


def test_trace_shows_the_tree_changes_sent():
    s = server()
    s.trace = True
    s.ws_open("a")
    s.update([p for p in PARS if p.name != "Count"], VALUES)
    out = traces(s.flush_out())
    assert out == ['tx ws a {"COMMAND": "PATH_REMOVED", "DATA": "/look/count"}',
                   'tx ws a {"COMMAND": "PATH_CHANGED", "DATA": "/look/count"}']
    s.update(PARS, VALUES)
    out = traces(s.flush_out())
    assert out[0] == 'tx ws a {"COMMAND": "PATH_ADDED", "DATA": "/look/count"}'
    assert out[1].startswith('tx ws a {"COMMAND": "ATTRIBUTES_CHANGED"')
    s.update(PARS, VALUES)
    assert traces(s.flush_out()) == []                # nothing changed, nothing sent


def test_a_value_whose_only_listener_is_its_sender_is_not_encoded(monkeypatch):
    import prism_oscquery.server as server_module
    calls = []
    real = server_module.encode
    monkeypatch.setattr(server_module, "encode", lambda leaf, v=None: calls.append(leaf.address) or real(leaf, v))
    s = server()
    listening_to_all(s, "a")
    s.ws_open("b")                                  # listens to nothing
    s.ws_binary("a", encode_bundle([encode_message("/look/gain", [0.3], "f"),
                                    encode_message("/look/count", [5], "i")]))
    s.flush_in()
    assert s.flush_out() == [] and calls == []
    listening(s, "c", "/look/gain")                 # a listener other than the sender: encoded once
    s.ws_binary("a", encode_bundle([encode_message("/look/gain", [0.4], "f"),
                                    encode_message("/look/count", [6], "i")]))
    s.flush_in()
    listening(s, "d", "/look/gain")
    assert sent_to(s.flush_out(), "c") == [("/look/gain", "f", (0.4000000059604645,))]
    assert calls == ["/look/gain"]


def test_send_to_clients_that_never_sent_listen():
    s = server()
    s.send_unlistened = True
    s.ws_open("browser")                            # never sends LISTEN
    listening(s, "picky", "/look/gain")
    s.ws_text("picky", json.dumps({"COMMAND": "IGNORE", "DATA": "/look/gain"}))
    s.frame_values({"/look/count": (6,), "/look/gain": (0.9,)})
    out = s.flush_out()
    assert sorted(m[0] for m in sent_to(out, "browser")) == ["/look/count", "/look/gain"]
    assert sent_to(out, "picky") == []              # it sent LISTEN once: its choice holds
    s.send_unlistened = False
    s.frame_values({"/look/count": (7,)})
    assert sent_to(s.flush_out(), "browser") == []  # off by default
    assert Server().send_unlistened is False


EQUIVALENCE_PARS = PARS + [par("Float", "Pos", size=3, clamp_min=(False, True, False), clamp_max=(False, False, True)),
                           par("Float", "Free", clamp_min=(False,), clamp_max=(False,), norm_max=(1e7,))]
PACKETS = [
    encode_message("/look/gain", [0.5], "f"),
    encode_message("/look/gain", [7.0], "f"),                         # bounded
    encode_message("/look/free", [1234567.0], "f"),                   # no clamp: the values as received
    encode_message("/look/count", [12], "i"),                         # bounded int
    encode_message("/look/count", [3.7], "f"),                        # wrong typetag for the leaf
    encode_message("/look/pos", [-1.0, -2.0, 5.0], "fff"),
    encode_message("/look/pos", [1.0, 2.0], "ff"),                    # wrong size
    encode_message("/look/color", [0.2, 0.4, 0.6], "fff"),
    encode_message("/look/lock", [0.9], "f"),                         # read-only
    encode_message("/look/enable", [True], "T"),
    encode_message("/look/shape", ["saw"], "s"),
    encode_message("/look/go", [], ""),
    encode_message("/nope", [1.0], "f"),
    encode_bundle([encode_message("/look/gain", [0.1], "f"), encode_message("/look/gain", [0.2], "f"),
                   encode_message("/look/free", [9.0], "f")]),
    encode_bundle([encode_message("/look/gain", [0.3], "f"), encode_message("/look/shape", ["sine"], "s")]),
    encode_bundle([encode_bundle([encode_message("/look/gain", [0.4], "f")])]),   # nested
    encode_bundle([encode_message("/look/gain", [0.6], "f")])[:-2],               # truncated
    encode_message("/look/gain", [0.5], "f")[:-1],                                # truncated
    b"#bundle\0" + b"\0" * 8 + b"\0\0\0\0",                                       # empty element
    b"garbage",
]


def run_packets(monkeypatch, fast, packets, trace=True):
    import prism_oscquery.server as server_module
    monkeypatch.setattr(server_module, "FAST_DECODE", fast)
    s = Server(name="eq", osc_port=1)
    s.update(EQUIVALENCE_PARS, VALUES)
    s.trace = trace
    for client in ("a", "b"):
        s.ws_open(client)
        for address in s.leaves:
            s.ws_text(client, json.dumps({"COMMAND": "LISTEN", "DATA": address}))
    log = []
    for i, packet in enumerate(packets):
        log.append(repr(s.ws_binary("a", packet) if i % 2 else s.udp(packet, ("10.0.0.2", 9))))
        if i % 3 == 2:
            log.append(repr(s.flush_in()))
            log.append(repr(s.flush_out()))
    log.append(repr(s.flush_in()))
    log.append(repr(s.flush_out()))
    return log, dict(s.stats), dict(s.values)


def test_the_one_pass_path_gives_what_the_general_path_gives(monkeypatch):
    for trace in (True, False):
        for order in (PACKETS, PACKETS[::-1], PACKETS[1::2] + PACKETS[::2]):
            assert run_packets(monkeypatch, True, order, trace) == run_packets(monkeypatch, False, order, trace)


def test_the_one_pass_path_is_taken_and_follows_a_tree_change(monkeypatch):
    s = server()
    bundle = encode_bundle([encode_message("/look/gain", [0.5], "f"), encode_message("/look/count", [4], "i")])
    assert s._fast_values(bundle) == [("/look/gain", (0.5,), (0.5,)), ("/look/count", (4,), (4,))]
    s.update([p for p in PARS if p.name != "Count"], VALUES)       # /look/count is gone
    assert s._fast_values(bundle) is None
    s.update([par("Float", "Count") if p.name == "Count" else p for p in PARS], VALUES)   # now a Float
    assert s._fast_values(bundle) is None                           # its typetag no longer matches


def test_a_numeric_packet_does_not_go_through_the_general_decoder(monkeypatch):
    import prism_oscquery.server as server_module
    calls = []
    real = server_module.decode_packet
    monkeypatch.setattr(server_module, "decode_packet", lambda data: calls.append(data) or real(data))
    s = server()
    s.ws_open("a")
    s.ws_binary("a", encode_bundle([encode_message("/look/gain", [0.5], "f"),
                                    encode_message("/look/color", [0.1, 0.2, 0.3], "fff")]))
    assert calls == [] and s._in["/look/gain"][0] == (0.5,)
    s.ws_binary("a", encode_message("/look/shape", ["saw"], "s"))      # a string: the general path
    assert len(calls) == 1


def test_a_write_during_a_gesture_by_hand_in_touchdesigner_is_answered_with_its_value():
    """Convention of the platform (question 15, a): a parameter moved by
    hand in TouchDesigner ignores what clients write during the gesture;
    the writer gets the value TouchDesigner holds, as for a refused write."""
    s = server()
    listening(s, "a", "/look/gain")
    s.frame_values({"/look/gain": (0.7,)})
    s.by_hand("/look/gain", now=1.0)
    s.flush_out()
    s.ws_binary("a", encode_message("/look/gain", [0.2], "f"))
    assert [x for x in s.flush_in(now=1.1) if isinstance(x, SetValues)] == []
    assert sent_to(s.flush_out(), "a") == [("/look/gain", "f", (approx(0.7),))]
    assert s.stats["held"] == 1


def test_once_the_gesture_in_touchdesigner_is_over_writes_apply_again():
    s = server()
    listening(s, "a", "/look/gain")
    s.by_hand("/look/gain", now=1.0)
    s.ws_binary("a", encode_message("/look/gain", [0.2], "f"))
    [sv] = [x for x in s.flush_in(now=1.0 + GESTURE_HOLD) if isinstance(x, SetValues)]
    assert dict(sv.updates) == {"/look/gain": (approx(0.2),)}


def test_host_info_declares_prism_connections():
    info = json.loads(server().http("/", {"HOST_INFO": ""}).body)
    assert info["EXTENSIONS"]["PRISM_CONNECTIONS"] is True


def test_prism_connections_lists_clients_and_senders_as_libossia_does():
    """The format of libossia's asio server (prism/consolidation-10,
    oscquery_server_protocol_base::query_connections), read in its code:
    compact JSON, CLIENTS then SENDERS; a client's IP, PORT, NAME if it gave
    one, OSC_PORT and SENDER_PORT if not 0, LISTEN sorted, PACKETS; a
    sender's IP, PORT, PACKETS, LAST_MS. On any path, as HOST_INFO."""
    s = server()
    s.ws_open("a", now=0.0, host="127.0.0.1", port=56451)
    s.ws_text("a", json.dumps({"COMMAND": "PRISM_NAME", "DATA": "max_patch"}))
    s.ws_text("a", json.dumps({"COMMAND": "START_OSC_STREAMING",
                               "DATA": {"LOCAL_SERVER_PORT": 10203, "LOCAL_SENDER_PORT": 61680}}))
    for path in ("/look/shape", "/look/gain"):
        s.ws_text("a", json.dumps({"COMMAND": "LISTEN", "DATA": path}))
    s.ws_open("b", now=0.0, host="::ffff:10.0.0.2", port=50000)
    s.ws_binary("a", encode_message("/look/gain", [0.5], "f"))
    s.ws_binary("a", encode_bundle([encode_message("/look/gain", [0.6], "f"),
                                    encode_message("/look/count", [2], "i")]))
    s.udp(encode_message("/look/gain", [0.7], "f"), ("127.0.0.1", 61680), now=1.0)     # a's sender
    s.udp(encode_message("/look/count", [3], "i"), ("127.0.0.1", 57654), now=1.0)
    s.udp(encode_message("/look/count", [4], "i"), ("127.0.0.1", 57654), now=1.75)
    reply = s.http("/look", {"PRISM_CONNECTIONS": ""}, now=2.0)
    assert (reply.code, reply.content_type) == (200, "application/json")
    assert reply.body == (
        '{"CLIENTS":['
        '{"IP":"127.0.0.1","PORT":56451,"NAME":"max_patch","OSC_PORT":10203,"SENDER_PORT":61680,'
        '"LISTEN":["/look/gain","/look/shape"],"PACKETS":3},'
        '{"IP":"10.0.0.2","PORT":50000,"LISTEN":[],"PACKETS":0}],'
        '"SENDERS":[{"IP":"127.0.0.1","PORT":57654,"PACKETS":2,"LAST_MS":250}]}')


def test_a_client_that_leaves_leaves_the_connections():
    s = server()
    s.ws_open("a", now=0.0, host="127.0.0.1", port=56451)
    s.ws_text("a", json.dumps({"COMMAND": "PRISM_NAME", "DATA": "gone"}))
    s.ws_close("a")
    assert json.loads(s.http("/", {"PRISM_CONNECTIONS": ""}, now=1.0).body) == {"CLIENTS": [], "SENDERS": []}


def test_the_senders_kept_are_bounded():
    s = server()
    for port in range(40000, 40000 + 2 * MAX_SENDERS):
        s.udp(encode_message("/look/count", [1], "i"), ("192.0.2.9", port), now=port - 40000.0)
    senders = json.loads(s.http("/", {"PRISM_CONNECTIONS": ""}, now=1e6).body)["SENDERS"]
    assert len(senders) == MAX_SENDERS and senders[-1]["PORT"] == 40000 + 2 * MAX_SENDERS - 1


def test_listen_on_a_container_delivers_only_that_address():
    """The proposal: a LISTEN on /foo does not get what is sent to /foo/bar."""
    s = server()
    listening(s, "root", "/")
    listening(s, "page", "/look")
    listening(s, "leaf", "/look/gain")
    s.frame_values({"/look/gain": (0.75,)})
    out = s.flush_out()
    assert sent_to(out, "root") == []
    assert sent_to(out, "page") == []
    assert sent_to(out, "leaf") == [("/look/gain", "f", approx((0.75,)))]


def test_the_fragment_of_a_path_is_disregarded():
    s = server()
    assert json.loads(s.http("/look/gain#frag", {}).body)["FULL_PATH"] == "/look/gain"


def test_a_color_is_served_in_extended_type_and_read_back_as_a_color():
    s = server()
    components = ["color.rgb.r", "color.rgb.g", "color.rgb.b"]
    assert json.loads(s.http("/look/color", {"EXTENDED_TYPE": ""}).body) == {"EXTENDED_TYPE": components}
    assert empty(s.http("/look/color", {"UNIT": ""}))
    c = Session()
    c.connect("127.0.0.1", 1, now=0.0)
    c.on_fetch("host_info", True, s.http("/", {"HOST_INFO": ""}).body, 0.0)
    c.on_fetch("tree", True, s.http("/", {}).body, 0.0)
    assert c.specs["/look/color"].style == "RGB"
