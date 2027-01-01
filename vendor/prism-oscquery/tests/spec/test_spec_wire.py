# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""What the frame runner itself reads and compares, without a socket: OSC
packets, JSON, placeholders, the inbox the expectations read, and the steps
the frames use."""

import json
import socket
import struct
import time
from pathlib import Path

import pytest

from spec_replay import Device, Inbox, StepFailed, Texts, _equal, _left_out, _substitute
from spec_wire import WebSocket, contains, osc_messages, osc_values, same_value, strict_json, unhex

F_HALF = "2f6600002c6600003f000000"      # /f ,f 0.5


def _bundle(*packets: bytes) -> bytes:
    return b"#bundle\0" + struct.pack(">Q", 1) + b"".join(struct.pack(">i", len(p)) + p for p in packets)


def test_a_message_is_read_with_its_address_its_tags_and_the_bytes_of_its_arguments():
    assert osc_messages(unhex(F_HALF)) == [("/f", "f", bytes.fromhex("3f000000"), False)]
    assert osc_messages(unhex("2f 66 00 00 2c 66 00 00 3f 00 00 00")) == osc_messages(unhex(F_HALF))
    assert osc_messages(unhex("2f676f002c000000")) == [("/go", "", b"", False)]
    assert osc_messages(unhex("2f676f00")) == [("/go", "", b"", False)]


def test_a_bundle_is_opened_to_any_depth():
    f, g = unhex(F_HALF), unhex("2f6700002c6600003e800000")
    assert [m[0] for m in osc_messages(_bundle(f, g))] == ["/f", "/g"]
    assert all(m[3] for m in osc_messages(_bundle(f, g)))
    assert [m[0] for m in osc_messages(_bundle(f, _bundle(g, f)))] == ["/f", "/g", "/f"]


def test_a_packet_that_cannot_be_read_gives_no_message():
    assert osc_messages(b"") == []
    assert osc_messages(b"/f") == []
    assert osc_messages(b"#bundle\0" + b"\0" * 8 + struct.pack(">i", 400) + b"/f\0\0") == []


def test_the_arguments_are_decoded_for_the_types_the_frames_use():
    assert osc_values("f", bytes.fromhex("3f000000")) == [0.5]
    assert osc_values("i", struct.pack(">i", -3)) == [-3]
    assert osc_values("TF", b"") == [True, False]
    assert osc_values("s", b"abc\0") == ["abc"]
    assert osc_values("I", b"") == [] and osc_values("", b"") == []
    assert osc_values("b", b"\0\0\0\0") is None
    assert osc_values("f", b"\0") is None


def test_two_values_are_the_same_with_the_precision_of_a_float_of_32_bits():
    assert same_value([0.1], [struct.unpack(">f", struct.pack(">f", 0.1))[0]])
    assert not same_value([0.1], [0.1001])
    assert not same_value([1], [True]) and not same_value([False], [0])
    assert same_value([True, "a"], [True, "a"]) and not same_value([0.5], [0.5, 0.5])
    assert not same_value([float("nan")], [float("nan")])


def test_a_json_value_contains_another():
    got = {"CLIENTS": [{"NAME": "a", "PORT": 1}, {"NAME": "b", "LISTEN": ["/f", "/g"]}], "SENDERS": []}
    assert contains(got, {"CLIENTS": [{"NAME": "b", "LISTEN": ["/g"]}]})
    assert contains(got, {"CLIENTS": [{}]}) and not contains({"CLIENTS": []}, {"CLIENTS": [{}]})
    assert not contains(got, {"CLIENTS": [{"NAME": "b", "LISTEN": ["/h"]}]})
    assert not contains(got, {"CLIENTS": [{"NAME": "a", "LISTEN": ["/f"]}]})
    assert not contains({"VALUE": [1]}, {"VALUE": [True]}) and not contains({"VALUE": None}, {"VALUE": [None]})
    assert contains({"VALUE": None}, {"VALUE": None}) and not contains({}, {"VALUE": None})


def test_two_json_values_are_equal_key_for_key():
    assert _equal({}, {}) and not _equal({"VALUE": None}, {}) and not _equal({}, {"VALUE": None})
    assert _equal({"VALUE": [0.5]}, {"VALUE": [0.5]}) and not _equal({"VALUE": [0.5, 0.5]}, {"VALUE": [0.5]})
    assert not _equal({"VALUE": 0.5}, {"VALUE": [0.5]})


def test_strict_json_refuses_what_rfc_8259_does_not_have():
    assert strict_json('{"VALUE": [0.5]}') == {"VALUE": [0.5]}
    for text in ('{"VALUE": [NaN]}', '{"VALUE": [Infinity]}', '{"VALUE": [-Infinity]}', ""):
        with pytest.raises(ValueError):
            strict_json(text)


def test_a_placeholder_becomes_the_integer_it_names():
    names = {"a.udp_port": 9001}
    assert _substitute({"DATA": {"LOCAL_SERVER_PORT": "${a.udp_port}"}, "x": ["${a.udp_port}", "a ${a.udp_port}"]},
                       names) == {"DATA": {"LOCAL_SERVER_PORT": 9001}, "x": [9001, "a ${a.udp_port}"]}
    with pytest.raises(StepFailed):
        _substitute({"p": "${b.udp_port}"}, names)


def test_an_expectation_reads_the_inbox_in_order_and_once():
    inbox = Inbox()
    for value in ("3e800000", "3f000000", "3f400000"):
        inbox.packet(unhex("2f6600002c660000" + value), "ws")
    inbox.expect("2f6600002c6600003f000000", 10)             # consumes 0.25 and 0.5
    with pytest.raises(StepFailed):
        inbox.expect("2f6600002c6600003e800000", 10)
    inbox.expect(None, 10, address="/f")                      # 0.75, by its address
    assert inbox.unread() == []
    assert inbox.holds["/f"] == [0.75]
    inbox.sent(unhex(F_HALF))
    assert inbox.holds["/f"] == [0.5]


def test_an_absence_and_a_last_message_are_judged_on_what_is_unread():
    inbox = Inbox()
    inbox.packet(unhex(F_HALF), "udp")
    with pytest.raises(StepFailed):
        inbox.expect_none("/f", 0)
    inbox.expect_none("/f", 0)                                # consumed by the failure above
    inbox.packet(unhex(F_HALF), "udp")
    inbox.packet(unhex("2f6600002c6600003f400000"), "udp")
    with pytest.raises(StepFailed):
        inbox.expect_last(F_HALF, 0)
    with pytest.raises(StepFailed):
        inbox.expect_last(F_HALF, 0)                          # nothing left for /f
    inbox.packet(unhex(F_HALF), "udp")
    inbox.expect(F_HALF, 10, via="udp")
    inbox.packet(unhex(F_HALF), "udp")
    with pytest.raises(StepFailed):
        inbox.expect(F_HALF, 10, via="ws")


def test_a_bundle_is_one_packet_that_holds_every_address():
    f, g = unhex(F_HALF), unhex("2f6700002c6600003e800000")
    inbox = Inbox()
    inbox.packet(f, "ws")
    inbox.packet(g, "ws")
    with pytest.raises(StepFailed):
        inbox.expect_bundle(["/f", "/g"], 10)                 # two packets are not a bundle
    inbox.packet(_bundle(f, g), "ws")
    inbox.expect_bundle(["/f", "/g"], 10)
    assert inbox.unread() == []
    inbox.packet(_bundle(f), "ws")
    with pytest.raises(StepFailed):
        inbox.expect_all(["/f", "/g"], 10)


def test_a_text_frame_is_matched_by_what_it_contains_and_consumed_once():
    texts = Texts()
    texts.add('{"COMMAND": "LISTEN", "DATA": "/f"}')
    texts.add("/f?VALUE&FULL_PATH")
    texts.expect({"COMMAND": "LISTEN"}, 10)
    with pytest.raises(StepFailed):
        texts.expect({"COMMAND": "LISTEN"}, 10)
    texts.add('{"COMMAND": "CLIENT_NAME", "DATA": "a"}')
    with pytest.raises(StepFailed):
        texts.expect_none({"COMMAND": "CLIENT_NAME"}, 0)
    texts.expect_none({"COMMAND": "IGNORE"}, 0)


def test_a_frame_of_which_no_step_was_replayed_is_not_applicable():
    frame = {"steps": [{"peer": "a", "when": {"extension": "TAGS", "is": False}},
                       {"peer": "a", "when": {"extension": "UNIT", "is": True}}, {"wait_ms": 1}]}
    assert _left_out(frame, []).status == "pass" and _left_out(frame, []).detail == ""
    some = _left_out(frame, [0, 1])
    assert some.status == "pass"
    assert some.detail == ("step 1 not replayed: EXTENSIONS declares TAGS; "
                           "step 2 not replayed: EXTENSIONS does not declare UNIT")
    none = _left_out({"steps": frame["steps"][:2]}, [0, 1])
    assert none.status == "not applicable" and "step 2 not replayed" in none.detail


STEPS = {
    "peer": {"http_get", "ws_open", "ws_close", "ws_text", "udp_open", "send_osc", "expect_osc", "expect_no_osc",
             "expect_last_osc", "expect_bundle", "expect_all_osc", "expect_ws_text", "expect_no_ws_text", "drain"},
    "host": {"set", "set_many", "expect", "expect_stays", "pulse", "expect_pulses", "touch", "rename", "remove",
             "add", "defer_writes", "apply_writes", "stop", "expect_calls", "call", "judge_calls", "accept_call",
             "refuse_call", "expect_refused_calls", "interval"},
    "device": {"expect_http", "expect_no_http", "expect_ws_text", "expect_no_ws_text", "expect_osc", "expect_no_osc",
               "expect_read", "send_osc", "send_text", "set", "add", "expect_max_http_connections",
               "expect_ws_ping", "expect_ws_open", "expect_ws_closed", "drain"},
    "client": {"connect", "disconnect", "listen", "bind", "set", "call", "expect", "expect_calls"},
}
NEEDS = {"host.set_many", "host.tick", "host.touch", "host.rename", "host.remove", "host.add",
         "host.deferred_writes", "host.calls", "host.listen_calls", "host.judged_calls", "host.interval",
         "client.udp", "client.call", "client.listen_calls", "client.bind"}


def test_every_step_of_every_frame_is_one_the_runner_knows():
    frames = sorted((Path(__file__).parent / "frames").glob("*/*.json"))
    assert frames
    for path in frames:
        frame = json.loads(path.read_text())
        assert set(frame.get("needs", [])) <= NEEDS, path.name
        for step in frame.get("steps", []):
            if "wait_ms" in step or "expect_converged" in step:
                continue
            actor = next((a for a in STEPS if a in step), None)
            assert actor is not None, (path.name, step)
            assert actor in (("peer", "host") if frame["role"] == "server" else ("device", "client")), (path.name, step)
            assert (step["do"] if actor == "peer" else step[actor]) in STEPS[actor], (path.name, step)
            for key in ("osc",):
                if key in step:
                    assert osc_messages(unhex(step[key])), (path.name, step)


def _ping(sock: socket.socket, payload: bytes = b"p1") -> None:
    """A masked ping, as a client sends it."""
    mask = b"\x01\x02\x03\x04"
    sock.sendall(bytes([0x89, 0x80 | len(payload)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


def _pong(sock: socket.socket, within: float) -> bytes | None:
    sock.settimeout(within)
    try:
        head = sock.recv(2)
    except socket.timeout:
        return None
    assert head[0] == 0x8A, head
    return sock.recv(head[1] & 0x7F)


def _until(condition, seconds: float = 2.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end and not condition():
        time.sleep(0.01)
    return condition()


@pytest.mark.parametrize("answers", [True, False])
def test_the_device_counts_the_pings_and_answers_them_unless_told_not_to(answers):
    """R16: `answers_pings` false, the device leaves the pings unanswered; it counts them either way."""
    raw, end = socket.socketpair()
    pings = []
    ws = WebSocket(end, False, lambda t: None, lambda d: None, answers_pings=answers, on_ping=lambda: pings.append(1))
    try:
        _ping(raw, b"p1")
        assert _until(lambda: len(pings) == 1)
        assert _pong(raw, 0.3) == (b"p1" if answers else None)
    finally:
        ws.close()
        raw.close()


@pytest.mark.parametrize("how", ["close frame", "socket closed"])
def test_the_device_is_told_once_when_the_client_closes_its_websocket(how):
    raw, end = socket.socketpair()
    ended = []
    ws = WebSocket(end, False, lambda t: None, lambda d: None, on_closed=lambda: ended.append(1))
    try:
        if how == "close frame":
            raw.sendall(bytes([0x88, 0x80]) + b"\x00\x00\x00\x00")
        else:
            raw.close()
        assert _until(lambda: ended == [1])
        time.sleep(0.1)
        assert ended == [1]
    finally:
        ws.close()
        raw.close()


def test_the_device_closing_its_own_end_is_not_a_closing_by_the_client():
    raw, end = socket.socketpair()
    ended = []
    ws = WebSocket(end, False, lambda t: None, lambda d: None, on_closed=lambda: ended.append(1))
    ws.close()
    time.sleep(0.1)
    raw.close()
    assert ended == []


class _Ws:
    def close(self):
        pass


def test_a_ping_and_a_closing_are_each_taken_by_one_step():
    """R16: two expect_ws_ping need two pings; a closing breaks expect_ws_open and is taken by expect_ws_closed."""
    device = Device({"tree": {}})
    device.ws = _Ws()
    try:
        device.pings = 1
        device.expect_ws_ping(50)
        with pytest.raises(StepFailed, match="sent none"):
            device.expect_ws_ping(50)
        device.expect_ws_open(50)
        with pytest.raises(StepFailed, match="kept it open"):
            device.expect_ws_closed(50)
        device.ws_closed = 1
        with pytest.raises(StepFailed, match="closed it after"):
            device.expect_ws_open(50)
        device.expect_ws_closed(50)
        device.expect_ws_open(50)
        with pytest.raises(StepFailed, match="kept it open"):
            device.expect_ws_closed(50)
    finally:
        device.close()

