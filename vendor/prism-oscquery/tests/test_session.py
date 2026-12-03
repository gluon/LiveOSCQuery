# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import json

import pytest

from prism_oscquery import session as S
from prism_oscquery.osc import decode_packet, encode_bundle, encode_message
from prism_oscquery.session import (
    CloseWs, Fetch, Log, OpenWs, Rebuild, SendBinary, SendText, SendUdp, Session, SetValues, Status,
)

LAN = "192.0.2.10"


def of(actions, kind):
    return [a for a in actions if isinstance(a, kind)]


@pytest.fixture
def connected(demo_tree, demo_host_info):
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    s.on_ws_open(now=0.3)
    return s


def test_connection_sequence_uses_the_discovered_host(demo_tree, demo_host_info):
    s = Session()
    a = s.connect(LAN, 7002, now=0)
    assert of(a, Fetch) == [Fetch("host_info", LAN, 7002, "/", "HOST_INFO", attempt=1)]
    a = s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    assert of(a, Fetch) == [Fetch("tree", LAN, 7002, attempt=1)]
    a = s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    (rebuild,) = of(a, Rebuild)
    assert rebuild.added == ("/manual/level", "/ui/cutoff", "/ui/gain", "/ui/voices")
    assert dict(of(a, SetValues)[0].updates)["/ui/gain"] == (-12.0,)
    # WS_IP is 127.0.0.1 in HOST_INFO: never used
    assert of(a, OpenWs) == [OpenWs(LAN, 7002)]
    assert s.state == "opening"
    a = s.on_ws_open(now=0.3)
    assert s.state == "connected"
    assert sorted(json.loads(t.text)["DATA"] for t in of(a, SendText)) == sorted(rebuild.added)
    assert of(a, Status)[0].state == "connected"


def opened(demo_tree, demo_host_info, name, declares):
    """A session up to the WebSocket opening; returns it with what the opening sent."""
    info = dict(demo_host_info, EXTENSIONS=dict(demo_host_info["EXTENSIONS"], PRISM_CONNECTIONS=declares))
    s = Session(client_name=name)
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    return s, [json.loads(t.text) for t in of(s.on_ws_open(now=0.3), SendText)]


def test_the_client_gives_its_name_to_a_server_that_declares_prism_connections(demo_tree, demo_host_info):
    _, sent = opened(demo_tree, demo_host_info, "follow_synth", True)
    assert sent[0] == {"COMMAND": "PRISM_NAME", "DATA": "follow_synth"}
    assert [c["COMMAND"] for c in sent[1:]] == ["LISTEN"] * (len(sent) - 1) and len(sent) > 1


def opened_with(demo_tree, demo_host_info, name, **extensions):
    """What the opening sends to a server that declares `extensions`."""
    info = dict(demo_host_info, EXTENSIONS=dict(demo_host_info["EXTENSIONS"], **extensions))
    s = Session(client_name=name)
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    return [json.loads(t.text) for t in of(s.on_ws_open(now=0.3), SendText)]


def test_the_client_gives_client_name_to_a_server_that_declares_it(demo_tree, demo_host_info):
    sent = opened_with(demo_tree, demo_host_info, "follow_synth", CLIENT_NAME=True, PRISM_CONNECTIONS=False)
    assert sent[0] == {"COMMAND": "CLIENT_NAME", "DATA": "follow_synth"}


def test_a_server_that_declares_both_gets_client_name_only(demo_tree, demo_host_info):
    sent = opened_with(demo_tree, demo_host_info, "follow_synth", CLIENT_NAME=True, PRISM_CONNECTIONS=True)
    assert sent[0] == {"COMMAND": "CLIENT_NAME", "DATA": "follow_synth"}
    assert "PRISM_NAME" not in {c["COMMAND"] for c in sent}
    assert [c["COMMAND"] for c in sent].count("CLIENT_NAME") == 1


def test_client_name_declared_false_falls_back_to_prism_name(demo_tree, demo_host_info):
    sent = opened_with(demo_tree, demo_host_info, "follow_synth", CLIENT_NAME=False, PRISM_CONNECTIONS=True)
    assert sent[0] == {"COMMAND": "PRISM_NAME", "DATA": "follow_synth"}
    assert "CLIENT_NAME" not in {c["COMMAND"] for c in sent}


def test_declaring_peers_alone_does_not_get_a_name(demo_tree, demo_host_info):
    sent = opened_with(demo_tree, demo_host_info, "follow_synth", PEERS=True, PRISM_CONNECTIONS=False)
    assert {c["COMMAND"] for c in sent} == {"LISTEN"}


def test_a_client_without_a_name_sends_no_client_name(demo_tree, demo_host_info):
    assert {c["COMMAND"] for c in opened_with(demo_tree, demo_host_info, None, CLIENT_NAME=True)} == {"LISTEN"}
    assert {c["COMMAND"] for c in opened_with(demo_tree, demo_host_info, "", CLIENT_NAME=True)} == {"LISTEN"}


def test_the_client_gives_no_name_to_a_server_that_does_not_declare_it(demo_tree, demo_host_info):
    _, sent = opened(demo_tree, demo_host_info, "follow_synth", False)
    assert {c["COMMAND"] for c in sent} == {"LISTEN"}


def test_a_client_without_a_name_sends_none(demo_tree, demo_host_info):
    _, sent = opened(demo_tree, demo_host_info, None, True)
    assert {c["COMMAND"] for c in sent} == {"LISTEN"}
    _, sent = opened(demo_tree, demo_host_info, "", True)
    assert {c["COMMAND"] for c in sent} == {"LISTEN"}


def test_the_name_is_given_again_on_each_connection(demo_tree, demo_host_info):
    s, _ = opened(demo_tree, demo_host_info, "follow_synth", True)
    s.on_ws_close(now=1.0)
    s.tick(now=2.5)
    s.on_fetch("host_info", True, json.dumps(dict(
        demo_host_info, EXTENSIONS=dict(demo_host_info["EXTENSIONS"], PRISM_CONNECTIONS=True))), now=2.6)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=2.7)
    sent = [json.loads(t.text) for t in of(s.on_ws_open(now=2.8), SendText)]
    assert sent[0] == {"COMMAND": "PRISM_NAME", "DATA": "follow_synth"}


def test_incoming_frames_update_values_and_unknown_addresses_are_ignored(connected):
    frame = encode_message("/ui/gain", [-20.0])
    assert connected.on_ws_binary(frame, now=1) == []
    assert connected.on_ws_binary(encode_message("/not/here", [1.0]), now=1) == []
    assert of(connected.on_ws_binary(b"garbage", now=1), Log)
    assert connected.flush_in(now=1) == [SetValues((("/ui/gain", (-20.0,)),))]
    assert connected.flush_in(now=2) == []


def test_a_write_equal_to_a_received_value_goes_once(connected):
    """JB, R2, A: a write equal to the last value received always goes;
    only the repeat of our own last write is filtered."""
    connected.on_ws_binary(encode_message("/ui/gain", [-20.0]), now=1)
    connected.flush_in(now=1)
    assert connected.user_change("/ui/gain", [-20.0]) == []
    assert len(connected.flush_out(now=1.1)) == 1
    assert connected.user_change("/ui/gain", [-20.0]) == [] and connected.flush_out(now=1.2) == []


def test_user_change_goes_binary_on_the_websocket_when_streaming_is_announced(connected):
    assert connected.user_change("/ui/gain", [42.0]) == []
    (send,) = connected.flush_out(now=0)
    assert isinstance(send, SendBinary)
    assert decode_packet(send.data)[0].args == (6.0,)      # CLIPMODE both


def test_user_change_falls_back_to_udp_on_the_discovered_host(connected):
    connected.ws_open = False
    connected.user_change("/manual/level", [2.0])
    (send,) = connected.flush_out(now=0)
    assert isinstance(send, SendUdp) and (send.host, send.port) == (LAN, 7001)
    assert decode_packet(send.data)[0].args == (2.0,)       # CLIPMODE none


def test_read_only_is_refused_locally(connected, forms_tree):
    connected.on_fetch("tree", True, forms_tree, now=2)
    a = connected.user_change("/bench/float_array", [1.0])
    assert of(a, Log) and not of(a, SendBinary) and not of(a, SendUdp)


def test_closed_websocket_retries_with_a_growing_delay(connected, demo_host_info):
    a = connected.on_ws_close(now=10)
    assert connected.state == "waiting" and of(a, Status)[0].state == "waiting"
    assert connected.tick(now=10.5) == []
    a = connected.tick(now=11.0)
    assert of(a, Fetch)[0].purpose == "host_info"
    a = connected.tick(now=16.0)                          # no answer within 5 s
    assert connected.state == "waiting" and "2 s" in of(a, Status)[0].message
    assert of(connected.tick(now=17.9), Fetch) == []
    assert of(connected.tick(now=18.0), Fetch)[0].purpose == "host_info"


def test_retry_delay_is_capped_and_reset_on_success(demo_tree, demo_host_info):
    s = Session(retry_max=4.0)
    s.connect(LAN, 7002, now=0)
    for t in range(6):
        s.on_fetch("host_info", False, "refused", now=100 * t)
        s.tick(now=100 * t + 50)
    assert s.retry_delay == 4.0
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=1000)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=1000)
    s.on_ws_open(now=1000)
    assert s.retry_delay == 0.0


def test_websocket_that_never_opens_times_out(demo_tree, demo_host_info):
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0)
    a = s.tick(now=5.0)
    assert of(a, CloseWs) and s.state == "waiting"


def test_reconnection_keeps_parameters_whose_type_did_not_change(connected, demo_tree, demo_host_info):
    connected.on_ws_close(now=10)
    connected.tick(now=11)
    connected.on_fetch("host_info", True, json.dumps(demo_host_info), now=11)
    changed_tree = json.loads(json.dumps(demo_tree))
    changed_tree["CONTENTS"]["ui"]["CONTENTS"]["voices"]["TYPE"] = "f"
    (rebuild,) = of(connected.on_fetch("tree", True, changed_tree, now=11), Rebuild)
    assert rebuild.kept == ("/manual/level", "/ui/cutoff", "/ui/gain")
    assert rebuild.changed == ("/ui/voices",) and rebuild.added == () and rebuild.removed == ()


def test_path_added_as_an_address_fetches_the_node_then_listens(connected):
    assert connected.on_ws_text('{"COMMAND":"PATH_ADDED","DATA":"/ui/new"}', now=1) == []
    assert of(connected.flush_in(now=1), Fetch) == [Fetch("node", LAN, 7002, "/ui/new", attempt=1)]
    node = {"FULL_PATH": "/ui/new", "TYPE": "i", "VALUE": 3, "RANGE": [{"MIN": 0, "MAX": 9}], "ACCESS": 3}
    assert connected.on_fetch("node", True, json.dumps(node), now=1, path="/ui/new") == []
    a = connected.flush_in(now=1)
    assert of(a, Rebuild)[0].added == ("/ui/new",)
    assert [json.loads(t.text) for t in of(a, SendText)] == [{"COMMAND": "LISTEN", "DATA": "/ui/new"}]
    assert ("/ui/new", (3,)) in of(a, SetValues)[0].updates


def test_path_removed_rebuilds_without_the_subtree(connected):
    assert connected.on_ws_text('{"COMMAND":"PATH_REMOVED","DATA":"/ui"}', now=1) == []
    (rebuild,) = of(connected.flush_in(now=1), Rebuild)
    assert rebuild.removed == ("/ui/cutoff", "/ui/gain", "/ui/voices")
    assert list(rebuild.specs) == ["/manual/level"]


def test_refresh_rereads_the_tree(connected):
    assert connected.refresh(now=1) == [Fetch("tree", LAN, 7002, attempt=1)]


def test_disconnect_closes_and_stays_idle(connected):
    a = connected.disconnect()
    assert of(a, CloseWs) and connected.state == "idle"
    assert connected.tick(now=1000) == []


def test_replies_to_an_earlier_attempt_are_ignored(demo_host_info, demo_tree):
    s = Session()
    first = of(s.connect(LAN, 7002, now=0), Fetch)[0]
    s.disconnect()
    second = of(s.connect(LAN, 7002, now=0), Fetch)[0]
    assert (first.attempt, second.attempt) == (1, 2)
    stale = s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1, attempt=first.attempt)
    assert of(stale, Fetch) == [] and of(stale, Log)
    fresh = s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1, attempt=second.attempt)
    assert of(fresh, Fetch) == [Fetch("tree", LAN, 7002, attempt=2)]


def test_replies_after_disconnect_are_ignored(demo_host_info):
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.disconnect()
    assert s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1) == []


def test_a_lost_connection_deactivates_the_websocket(connected):
    a = connected.on_ws_close(now=10)
    assert of(a, CloseWs) and connected.state == "waiting" and not connected.ws_open


def test_an_opening_outside_an_attempt_is_closed_and_logged(connected):
    connected.on_ws_close(now=10)
    a = connected.on_ws_open(now=10.5)                    # the DAT reconnected by itself
    assert of(a, CloseWs)
    assert "outside a connection attempt" in of(a, Log)[0].message
    assert connected.state == "waiting" and not connected.ws_open
    assert of(a, SendText) == [] and of(a, Status) == []


def test_an_announcement_cancels_the_retry_delay(connected):
    connected.on_ws_close(now=10)
    for t in (11, 16, 18, 23, 27, 32, 40, 45):               # retries fail: 1, 2, 4, 8 s
        connected.tick(now=t)
    assert connected.state == "waiting" and connected.retry_delay >= 8
    before = connected.attempt
    a = connected.announced(LAN, 7002, now=46)
    assert of(a, Fetch) == [Fetch("host_info", LAN, 7002, "/", "HOST_INFO", attempt=before + 1)]
    assert "announced" in of(a, Log)[0].message
    # an attempt hanging on a closed port is replaced too, on the announced address
    a = connected.announced("198.51.100.182", 7002, now=46.5)
    assert of(a, Fetch)[0].host == "198.51.100.182" and connected.attempt == before + 2


def test_an_announcement_changes_nothing_when_connected_or_idle(connected):
    assert connected.announced(LAN, 7002, now=1) == []
    connected.disconnect()
    assert connected.announced(LAN, 7002, now=2) == []


def test_a_burst_of_announcements_makes_one_attempt(connected):
    connected.on_ws_close(now=10)
    actions = []
    for _ in range(3):                                  # zeroconf announces in bursts
        actions += connected.announced(LAN, 7002, now=10.2)
    assert len([f for f in of(actions, Fetch) if f.purpose == "host_info"]) == 1
    assert connected.state == "fetching"


# -- per frame -----------------------------------------------------------------

def test_only_the_last_value_of_each_address_is_applied(connected):
    for v in (-30.0, -20.0, -10.0):
        connected.on_ws_binary(encode_message("/ui/gain", [v]), now=1)
    connected.on_ws_binary(encode_message("/ui/voices", [3]), now=1)
    (values,) = of(connected.flush_in(now=1), SetValues)
    assert dict(values.updates) == {"/ui/gain": (-10.0,), "/ui/voices": (3,)}
    assert connected.stats["received"] == 4 and connected.stats["replaced"] == 2
    assert connected.stats["applied"] == 2 and connected.stats["unknown"] == 0
    # a write of the last value applied goes (JB, R2, A)
    assert connected.user_change("/ui/gain", [-10.0]) == [] and len(connected.flush_out(now=0)) == 1


def test_a_bundle_counts_as_its_messages(connected):
    connected.on_ws_binary(encode_bundle([encode_message("/ui/gain", [-5.0]),
                                          encode_message("/ui/gain", [-6.0])]), now=1)
    (values,) = of(connected.flush_in(now=1), SetValues)
    assert values.updates == (("/ui/gain", (-6.0,)),)


def test_unknown_addresses_are_rejected_when_decoded_and_counted(connected):
    connected.on_ws_binary(encode_message("/not/here", [1.0]), now=1)
    connected.on_ws_binary(encode_bundle([encode_message(f"/spam/{i}", [1.0]) for i in range(100)]), now=1)
    connected.on_ws_binary(encode_message("/ui/gain", [-4.0]), now=1)
    assert list(connected._in) == ["/ui/gain"]
    assert connected.stats["unknown"] == 101 and connected.stats["received"] == 102
    (values,) = of(connected.flush_in(now=1), SetValues)
    assert values.updates == (("/ui/gain", (-4.0,)),)


def test_the_last_value_of_a_known_leaf_is_never_dropped(connected):
    big = {"FULL_PATH": "/", "CONTENTS": {f"leaf{i:04d}": {
        "FULL_PATH": f"/leaf{i:04d}", "TYPE": "f", "VALUE": 0.0, "ACCESS": 3} for i in range(5000)}}
    connected.on_fetch("tree", True, big, now=1)
    connected.flush_in(now=1)
    for rnd in (1.0, 2.0):
        for i in range(5000):
            connected.on_ws_binary(encode_message(f"/leaf{i:04d}", [rnd]), now=2)
    assert len(connected._in) == 5000
    (values,) = of(connected.flush_in(now=2), SetValues)
    assert len(values.updates) == 5000 and all(v == (2.0,) for _, v in values.updates)


def test_tree_changes_of_a_frame_make_one_rebuild(connected):
    node = lambda path, v: json.dumps({"COMMAND": "PATH_ADDED", "DATA": {
        "FULL_PATH": path, "TYPE": "i", "VALUE": v, "RANGE": [{"MIN": 0, "MAX": 9}], "ACCESS": 3}})
    assert connected.on_ws_text(node("/load/a", 1), now=1) == []
    assert connected.on_ws_text(node("/load/b", 2), now=1) == []
    assert connected.on_ws_text('{"COMMAND":"PATH_REMOVED","DATA":"/ui/gain"}', now=1) == []
    assert connected.on_ws_text('{"COMMAND":"PATH_REMOVED","DATA":"/ui/voices"}', now=1) == []
    # a value for a leaf added in the same frame is kept until the rebuild
    connected.on_ws_binary(encode_message("/load/b", [7]), now=1)
    a = connected.flush_in(now=1)
    (rebuild,) = of(a, Rebuild)
    assert rebuild.added == ("/load/a", "/load/b")
    assert rebuild.removed == ("/ui/gain", "/ui/voices")
    assert of(a, SetValues)[-1].updates == (("/load/b", (7,)),)
    assert connected.flush_in(now=2) == []


def test_every_announced_removal_is_applied(connected):
    for leaf in ("gain", "voices", "cutoff"):
        connected.on_ws_text(json.dumps({"COMMAND": "PATH_REMOVED", "DATA": f"/ui/{leaf}"}), now=1)
    (rebuild,) = of(connected.flush_in(now=1), Rebuild)
    assert rebuild.removed == ("/ui/cutoff", "/ui/gain", "/ui/voices")
    assert list(connected.specs) == ["/manual/level"]


def test_too_many_tree_changes_read_the_whole_tree(connected):
    connected.max_pending = 2
    for leaf in ("gain", "voices", "cutoff"):
        connected.on_ws_text(json.dumps({"COMMAND": "PATH_REMOVED", "DATA": f"/ui/{leaf}"}), now=1)
    a = connected.flush_in(now=1)
    assert of(a, Fetch) == [Fetch("tree", LAN, 7002, attempt=1)] and not of(a, Rebuild)


def test_a_frame_of_changes_goes_as_one_bundle_on_the_websocket(connected):
    connected.user_change("/ui/gain", [-1.0])
    connected.user_change("/ui/voices", [2])
    connected.user_change("/ui/gain", [-3.0])
    (send,) = connected.flush_out(now=0)
    assert send.data.startswith(b"#bundle\0")
    assert [(m.address, m.args) for m in decode_packet(send.data)] == [("/ui/voices", (2,)), ("/ui/gain", (-3.0,))]
    assert connected.stats["sent"] == 2 and connected.stats["packets"] == 1


def test_without_bundles_each_change_is_its_own_message(connected):
    connected.bundle = False
    connected.user_change("/ui/gain", [-1.0])
    connected.user_change("/ui/voices", [2])
    sends = connected.flush_out(now=0)
    assert len(sends) == 2 and not any(s.data.startswith(b"#bundle") for s in sends)


def test_over_udp_a_frame_is_split_in_bundles_under_1400_bytes(connected):
    connected.ws_open = False
    big = {"FULL_PATH": "/", "CONTENTS": {f"leaf{i:03d}": {
        "FULL_PATH": f"/leaf{i:03d}", "TYPE": "f", "VALUE": 0.0, "ACCESS": 3} for i in range(200)}}
    connected.on_fetch("tree", True, big, now=1)
    for i in range(200):
        connected.user_change(f"/leaf{i:03d}", [float(i + 1)])
    sends = connected.flush_out(now=0)
    assert len(sends) > 1 and all(isinstance(s, SendUdp) and len(s.data) <= 1400 for s in sends)
    got = [m.address for s in sends for m in decode_packet(s.data)]
    assert got == [f"/leaf{i:03d}" for i in range(200)]


def test_a_value_received_on_a_read_only_leaf_is_not_a_refusal(connected, forms_tree):
    connected.on_fetch("tree", True, forms_tree, now=2)
    spec = connected.specs["/bench/float_array"]
    value = [0.5] * spec.size
    connected.on_ws_binary(encode_message("/bench/float_array", value), now=3)
    connected.flush_in(now=3)
    # applying it to the parameter comes back as a user change: silent
    assert connected.user_change("/bench/float_array", value) == []
    # a real change is still refused
    assert of(connected.user_change("/bench/float_array", [0.25] * spec.size), Log)



def test_a_value_for_a_leaf_removed_in_the_same_frame_is_not_applied(connected):
    connected.on_ws_binary(encode_message("/ui/gain", [-4.0]), now=1)
    connected.on_ws_text('{"COMMAND":"PATH_REMOVED","DATA":"/ui/gain"}', now=1)
    a = connected.flush_in(now=1)
    assert of(a, Rebuild)[0].removed == ("/ui/gain",)
    assert not of(a, SetValues)


def test_attributes_changed_reads_the_node_at_the_frame_start(connected):
    attrs = json.dumps({"COMMAND": "ATTRIBUTES_CHANGED", "DATA": {"FULL_PATH": "/ui/gain", "UNIT": ["gain.db"]}})
    assert connected.on_ws_text(attrs, now=1) == []
    assert of(connected.flush_in(now=1), Fetch) == [Fetch("node", LAN, 7002, "/ui/gain", attempt=1)]


@pytest.mark.parametrize("removal_first", [True, False])
def test_attributes_changed_on_a_leaf_removed_in_the_same_frame_is_ignored(connected, removal_first):
    removal = '{"COMMAND":"PATH_REMOVED","DATA":"/ui/gain"}'
    attrs = json.dumps({"COMMAND": "ATTRIBUTES_CHANGED", "DATA": {"FULL_PATH": "/ui/gain", "TYPE": None}})
    for text in ([removal, attrs] if removal_first else [attrs, removal]):
        assert connected.on_ws_text(text, now=1) == []
    a = connected.flush_in(now=1)
    assert of(a, Rebuild)[0].removed == ("/ui/gain",)
    assert not of(a, Fetch)


def test_the_echo_of_our_own_write_is_dropped_before_decoding(connected):
    connected.user_change("/ui/gain", [-1.0])
    (send,) = connected.flush_out(now=0)
    assert connected.on_ws_binary(send.data, now=1) == []
    assert connected.stats["echoes"] == 1 and connected.stats["received"] == 0
    assert connected.flush_in(now=1) == []


def test_a_late_echo_never_brings_an_older_value_back(connected):
    connected.user_change("/ui/gain", [-1.0])
    (first,) = connected.flush_out(now=0)
    connected.user_change("/ui/gain", [-2.0])
    (second,) = connected.flush_out(now=0)
    connected.on_ws_binary(first.data, now=1)
    connected.on_ws_binary(second.data, now=1)
    assert connected.flush_in(now=1) == [] and connected.stats["echoes"] == 2
    # the same value from the device afterwards is a real change again
    connected.on_ws_binary(first.data, now=2)
    assert of(connected.flush_in(now=2), SetValues)[0].updates == (("/ui/gain", (-1.0,)),)


def test_each_message_of_a_bundle_has_its_echo(connected):
    connected.user_change("/ui/gain", [-1.0])
    connected.user_change("/ui/voices", [2])
    (send,) = connected.flush_out(now=0)
    for m in (encode_message("/ui/gain", [-1.0]), encode_message("/ui/voices", [2])):
        assert connected.on_ws_binary(m, now=1) == []
    assert connected.stats["echoes"] == 2 and connected.flush_in(now=1) == []


def test_after_its_echo_the_same_value_from_the_device_is_applied(connected):
    # TouchDesigner sends A, the device sets B, then A again: the second A is a change
    connected.user_change("/ui/gain", [-1.0])
    (a,) = connected.flush_out(now=0)
    b = encode_message("/ui/gain", [-2.0])
    connected.on_ws_binary(a.data, now=0.05)                    # echo of our A
    connected.on_ws_binary(b, now=0.1)
    assert of(connected.flush_in(now=0.1), SetValues)[0].updates == (("/ui/gain", (-2.0,)),)
    connected.on_ws_binary(a.data, now=0.2)                     # A again, from the device
    assert of(connected.flush_in(now=0.2), SetValues)[0].updates == (("/ui/gain", (-1.0,)),)
    assert connected.stats["echoes"] == 1


def test_one_message_sent_cancels_one_echo_only(connected):
    connected.user_change("/ui/gain", [-1.0])
    (a,) = connected.flush_out(now=0)
    connected.on_ws_binary(a.data, now=0.05)
    connected.on_ws_binary(a.data, now=0.06)
    assert connected.stats["echoes"] == 1
    assert of(connected.flush_in(now=0.06), SetValues)[0].updates == (("/ui/gain", (-1.0,)),)


def test_an_echo_is_expected_for_a_bounded_time(connected):
    connected.user_change("/ui/gain", [-1.0])
    (a,) = connected.flush_out(now=0)
    # no echo came: past the timeout the same bytes from the device are a change
    connected.on_ws_binary(a.data, now=connected.echo_timeout + 0.5)
    assert connected.stats["echoes"] == 0
    assert of(connected.flush_in(now=2), SetValues)[0].updates == (("/ui/gain", (-1.0,)),)
    assert connected._echoes == {}



def crossed(s, now=1.0):
    """The session writes 2.0 to /manual/level; 5.0 from the device arrives
    10 ms later: the two messages crossed."""
    s.user_change("/manual/level", [2.0])
    s.flush_out(now=now)
    s.on_ws_binary(encode_message("/manual/level", [5.0]), now=now + 0.01)
    return s.flush_in(now=now + 0.02)


def test_a_value_that_crossed_our_write_reads_the_device_value_again(connected):
    """The device may have applied 2.0 after it sent 5.0, without sending
    2.0 back (ossia-max): the session reads the value the device holds,
    once both messages have arrived, and applies it."""
    assert crossed(connected) == [SetValues((("/manual/level", (5.0,)),))]
    assert of(connected.tick(now=1.05), Fetch) == []
    assert of(connected.tick(now=1.2), Fetch) == [Fetch("value", LAN, 7002, "/manual/level", "VALUE", attempt=1)]
    assert of(connected.tick(now=1.3), Fetch) == []                 # once
    a = connected.on_fetch("value", True, '{"VALUE": 2.0}', now=1.25, path="/manual/level", attempt=1)
    assert a == [SetValues((("/manual/level", (2.0,)),))]
    # the value read is the device's: a write of it goes (JB, R2, A)
    assert connected.user_change("/manual/level", [2.0]) == [] and len(connected.flush_out(now=1.3)) == 1


READING = Fetch("value", LAN, 7002, "/manual/level", "VALUE", attempt=1)


def test_a_value_processed_after_a_stall_reads_the_device_value(connected):
    """TouchDesigner stops for longer than a frame just after our write left:
    the device's value that crossed it is only processed afterwards."""
    connected.user_change("/manual/level", [2.0])
    connected.flush_out(now=1.0)
    connected.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.016)
    assert connected.flush_in(now=283.0) == [SetValues((("/manual/level", (5.0,)),))]
    assert of(connected.tick(now=283.2), Fetch) == [READING]


def test_a_value_the_device_sends_late_reads_its_value(connected):
    connected.user_change("/manual/level", [2.0])
    connected.flush_out(now=1.0)
    connected.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.6)
    connected.flush_in(now=1.61)
    assert of(connected.tick(now=1.8), Fetch) == [READING]


def test_a_value_applied_while_our_write_is_queued_reads_the_device_value(connected):
    """Our write has not left yet when the device's value is applied: it
    leaves afterwards, and the device ends on it."""
    connected.user_change("/manual/level", [2.0])
    connected.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.0)
    assert connected.flush_in(now=1.01) == [SetValues((("/manual/level", (5.0,)),))]
    assert len(of(connected.flush_out(now=1.02), SendBinary)) == 1
    assert of(connected.tick(now=1.2), Fetch) == [READING]


def test_our_own_value_queued_reads_nothing(connected):
    connected.user_change("/manual/level", [2.0])
    connected.on_ws_binary(encode_message("/manual/level", [2.0]), now=1.0)
    connected.flush_in(now=1.01)
    connected.flush_out(now=1.02)
    assert of(connected.tick(now=1.5), Fetch) == []


def test_a_write_is_read_once(connected):
    """Values of the device after the reading of a write are its own."""
    crossed(connected)
    assert of(connected.tick(now=1.2), Fetch) == [READING]
    connected.on_fetch("value", True, '{"VALUE": 2.0}', now=1.25, path="/manual/level", attempt=1)
    connected.on_ws_binary(encode_message("/manual/level", [7.0]), now=2.0)
    connected.flush_in(now=2.01)
    assert of(connected.tick(now=3.0), Fetch) == []


def test_a_failed_reading_is_asked_again(connected):
    crossed(connected)
    assert of(connected.tick(now=1.2), Fetch) == [READING]
    a = connected.on_fetch("value", False, "HTTP 500", now=1.25, path="/manual/level", attempt=1)
    assert of(a, SetValues) == [] and of(a, Log)
    assert of(connected.tick(now=1.3), Fetch) == []
    assert of(connected.tick(now=1.4), Fetch) == [READING]
    a = connected.on_fetch("value", True, '{"VALUE": 2.0}', now=1.45, path="/manual/level", attempt=1)
    assert a == [SetValues((("/manual/level", (2.0,)),))]


def test_a_reading_without_an_answer_is_asked_again(connected):
    crossed(connected)
    assert of(connected.tick(now=1.2), Fetch) == [READING]
    assert of(connected.tick(now=2.1), Fetch) == []
    assert of(connected.tick(now=2.3), Fetch) == []
    assert of(connected.tick(now=2.4), Fetch) == [READING]
    assert of(connected.tick(now=2.5), Fetch) == []                 # once


def test_an_answer_after_the_reading_was_given_up_on_is_ignored(connected):
    crossed(connected)
    connected.tick(now=1.2)
    connected.tick(now=2.3)
    assert connected.on_fetch("value", True, '{"VALUE": 9.0}', now=2.31, path="/manual/level", attempt=1) == []


def test_a_reading_that_keeps_failing_gives_up_and_says_so(connected):
    crossed(connected)
    now, asked, logs = 1.2, 0, []
    for _ in range(10):
        got = of(connected.tick(now=now), Fetch)
        asked += len(got)
        if got:
            logs += of(connected.on_fetch("value", False, "HTTP 500", now=now, path="/manual/level", attempt=1), Log)
        now += 0.2
    assert asked == S.MAX_READS
    assert "leave the two apart" in logs[-1].message
    assert of(connected.tick(now=now + 5), Fetch) == []


def test_a_reading_dropped_for_a_newer_value_is_asked_again(connected):
    crossed(connected)
    assert of(connected.tick(now=1.2), Fetch) == [READING]
    connected.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.6)     # long after the write
    connected.flush_in(now=1.61)
    assert connected.on_fetch("value", True, '{"VALUE": 2.0}', now=1.65, path="/manual/level", attempt=1) == []
    assert of(connected.tick(now=1.7), Fetch) == []
    assert of(connected.tick(now=1.8), Fetch) == [READING]
    a = connected.on_fetch("value", True, '{"VALUE": 2.0}', now=1.85, path="/manual/level", attempt=1)
    assert a == [SetValues((("/manual/level", (2.0,)),))]


def test_a_reading_asked_again_waits_for_the_last_value(connected):
    crossed(connected)
    connected.tick(now=1.2)
    connected.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.6)
    connected.flush_in(now=1.61)
    connected.on_fetch("value", True, '{"VALUE": 2.0}', now=1.65, path="/manual/level", attempt=1)
    connected.on_ws_binary(encode_message("/manual/level", [6.0]), now=1.7)
    connected.flush_in(now=1.71)
    assert of(connected.tick(now=1.76), Fetch) == []
    assert of(connected.tick(now=1.81), Fetch) == [READING]


def test_a_new_write_gets_its_own_readings(connected):
    """Three readings of one write failed: the next write has MAX_READS of its own."""
    crossed(connected)
    now = 1.2
    for _ in range(S.MAX_READS - 1):
        assert of(connected.tick(now=now), Fetch) == [READING]
        connected.on_fetch("value", False, "HTTP 500", now=now, path="/manual/level", attempt=1)
        now += 0.2
    connected.user_change("/manual/level", [3.0])
    connected.flush_out(now=now)
    connected.on_ws_binary(encode_message("/manual/level", [6.0]), now=now + 0.01)
    connected.flush_in(now=now + 0.02)
    asked = 0
    for _ in range(S.MAX_READS + 2):
        now += 0.2
        got = of(connected.tick(now=now), Fetch)
        asked += len(got)
        if got:
            connected.on_fetch("value", False, "HTTP 500", now=now, path="/manual/level", attempt=1)
    assert asked == S.MAX_READS


def test_a_reading_that_succeeds_starts_the_count_again(connected):
    for k in range(S.MAX_READS + 1):
        now = 1.0 + k
        connected.user_change("/manual/level", [float(k)])
        connected.flush_out(now=now)
        connected.on_ws_binary(encode_message("/manual/level", [50.0 + k]), now=now + 0.01)
        connected.flush_in(now=now + 0.02)
        assert of(connected.tick(now=now + 0.2), Fetch) == [READING]
        connected.on_fetch("value", True, json.dumps({"VALUE": float(k)}), now=now + 0.25, path="/manual/level", attempt=1)
    assert connected._reads == {}


def test_a_device_that_keeps_sending_stops_the_readings(connected):
    crossed(connected)
    now, asked = 1.2, 0
    for k in range(40):
        got = of(connected.tick(now=now), Fetch)
        asked += len(got)
        connected.on_ws_binary(encode_message("/manual/level", [10.0 + k]), now=now)
        connected.flush_in(now=now)
        if got:
            connected.on_fetch("value", True, '{"VALUE": 2.0}', now=now, path="/manual/level", attempt=1)
        now += 0.2
    assert asked <= S.MAX_READS


def test_our_own_value_coming_back_reads_nothing(connected):
    connected.user_change("/manual/level", [2.0])
    connected.flush_out(now=1.0)
    connected.on_ws_binary(encode_message("/manual/level", [2.0]), now=1.01)    # its echo, dropped
    connected.flush_in(now=1.02)
    assert of(connected.tick(now=1.5), Fetch) == []


def test_a_value_newer_than_the_reading_wins(connected):
    crossed(connected)
    connected.tick(now=1.2)
    connected.on_ws_binary(encode_message("/manual/level", [7.0]), now=1.21)
    assert connected.flush_in(now=1.22) == [SetValues((("/manual/level", (7.0,)),))]
    assert connected.on_fetch("value", True, '{"VALUE": 2.0}', now=1.25, path="/manual/level", attempt=1) == []


def test_a_device_that_gives_no_value_is_logged(connected):
    crossed(connected)
    connected.tick(now=1.2)
    a = connected.on_fetch("value", True, '{"VALUE": null}', now=1.25, path="/manual/level", attempt=1)
    assert of(a, SetValues) == [] and of(a, Log)


def test_a_value_received_during_a_gesture_by_hand_is_not_applied(connected):
    """Convention of the platform (question 15, a): a parameter moved by
    hand ignores what comes back during the gesture."""
    s = connected
    s.by_hand("/manual/level", now=1.0)
    s.user_change("/manual/level", [2.0])
    s.flush_out(now=1.0)
    s.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.1)
    assert s.flush_in(now=1.1) == []
    assert s.stats["held"] == 1


def test_after_a_gesture_that_held_a_value_the_device_value_is_read(connected):
    s = connected
    s.by_hand("/manual/level", now=1.0)
    s.user_change("/manual/level", [2.0])
    s.flush_out(now=1.0)
    s.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.1)
    s.flush_in(now=1.1)
    assert of(s.tick(now=1.0 + S.GESTURE_HOLD - 0.01), Fetch) == []         # still the gesture
    assert of(s.tick(now=1.0 + S.GESTURE_HOLD), Fetch) == [Fetch("value", LAN, 7002, "/manual/level", "VALUE", attempt=1)]
    a = s.on_fetch("value", True, '{"VALUE": 5.0}', now=1.0 + S.GESTURE_HOLD + 0.01, path="/manual/level", attempt=1)
    assert a == [SetValues((("/manual/level", (5.0,)),))]


def test_after_a_gesture_that_held_nothing_nothing_is_read(connected):
    s = connected
    s.by_hand("/manual/level", now=1.0)
    s.user_change("/manual/level", [2.0])
    s.flush_out(now=1.0)
    assert of(s.tick(now=2.0), Fetch) == []


def test_once_the_gesture_is_over_values_apply_again(connected):
    s = connected
    s.by_hand("/manual/level", now=1.0)
    s.on_ws_binary(encode_message("/manual/level", [5.0]), now=1.0 + S.GESTURE_HOLD)
    assert s.flush_in(now=1.0 + S.GESTURE_HOLD) == [SetValues((("/manual/level", (5.0,)),))]


def test_a_gesture_holds_its_own_address_only(connected):
    s = connected
    s.by_hand("/manual/level", now=1.0)
    s.on_ws_binary(encode_message("/ui/gain", [0.3]), now=1.1)
    assert s.flush_in(now=1.1) == [SetValues((("/ui/gain", (pytest.approx(0.3),)),))]


BOOL_TREE = {"FULL_PATH": "/", "CONTENTS": {"on": {"FULL_PATH": "/on", "TYPE": "T", "ACCESS": 3, "VALUE": [False]}}}


@pytest.fixture
def toggled(demo_host_info):
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(BOOL_TREE), now=0.2)
    s.on_ws_open(now=0.3)
    assert s.specs["/on"].style == "Toggle"
    s.user_change("/on", [True])
    s.flush_out(now=1.0)
    s.on_ws_binary(encode_message("/on", [False], "F"), now=1.01)
    s.flush_in(now=1.02)
    assert of(s.tick(now=1.2), Fetch) == [Fetch("value", LAN, 7002, "/on", "VALUE", attempt=1)]
    return s


@pytest.mark.parametrize("served, value", [("true", True), ("[false]", False), ("1", 1), ("[0]", 0)])
def test_after_a_crossing_a_bool_the_device_serves_is_applied(toggled, served, value):
    """ossia-max up to prism.9 serves VALUE null for a bool, and the client
    could not settle a crossing on a Toggle (0.3.2). A device that serves
    it, in any of these forms, settles it."""
    a = toggled.on_fetch("value", True, '{"VALUE": %s}' % served, now=1.25, path="/on", attempt=1)
    assert a == [SetValues((("/on", (value,)),))]


def test_after_a_crossing_a_bool_served_as_null_is_logged(toggled):
    [log] = toggled.on_fetch("value", True, '{"VALUE": null}', now=1.25, path="/on", attempt=1)
    assert isinstance(log, Log) and "no VALUE" in log.message


def test_after_a_crossing_an_empty_object_means_no_value_yet(toggled):
    """{} is the proposal's answer for a value not yet defined: nothing to
    apply and nothing to warn about."""
    assert toggled.on_fetch("value", True, "{}", now=1.25, path="/on", attempt=1) == []
    assert toggled.state == "connected"


def test_path_changed_reads_the_path_it_names(connected):
    assert connected.on_ws_text(json.dumps({"COMMAND": "PATH_CHANGED", "DATA": "/ui"}), now=1.0) == []
    assert of(connected.flush_in(now=1.0), Fetch) == [Fetch("node", LAN, 7002, "/ui", attempt=1)]


@pytest.fixture
def crossed_nested(demo_host_info):
    """A session whose write to /n crossed a value of the device: it is about to read /n."""
    tree = {"FULL_PATH": "/", "CONTENTS": {"n": {"FULL_PATH": "/n", "TYPE": "i[ff]i", "ACCESS": 3,
                                                 "VALUE": [1, [1.0, 1.0], 1]}}}
    s = Session()
    s.connect(LAN, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(demo_host_info), now=0.1)
    s.on_fetch("tree", True, json.dumps(tree), now=0.2)
    s.on_ws_open(now=0.3)
    s.user_change("/n", [2, 2.0, 2.0, 2])
    s.flush_out(now=1.0)
    s.on_ws_binary(encode_message("/n", [3, 3.0, 3.0, 3], "i[ff]i"), now=1.01)
    s.flush_in(now=1.02)
    assert of(s.tick(now=1.2), Fetch) == [Fetch("value", LAN, 7002, "/n", "VALUE", attempt=1)]
    return s


@pytest.mark.parametrize("served, value", [("[4, [5.0, 6.0], 7]", (4, 5.0, 6.0, 7)), ("[4, 5.0, 6.0, 7]", (4, 5.0, 6.0, 7)),
                                           ("8", (8, 8, 8, 8))])
def test_a_value_read_again_takes_the_forms_of_the_proposal(crossed_nested, served, value):
    a = crossed_nested.on_fetch("value", True, '{"VALUE": %s}' % served, now=1.25, path="/n", attempt=1)
    assert a == [SetValues((("/n", value),))]


def udp_write_target(demo_tree, demo_host_info, host=LAN, **published):
    """Where a value written over UDP goes, with these keys in HOST_INFO."""
    info = dict(demo_host_info, **published)
    info["EXTENSIONS"] = {k: v for k, v in info["EXTENSIONS"].items() if k != "OSC_STREAMING"}
    s = Session()
    s.connect(host, 7002, now=0)
    s.on_fetch("host_info", True, json.dumps(info), now=0.1)
    s.on_fetch("tree", True, json.dumps(demo_tree), now=0.2)
    s.on_ws_open(now=0.3)
    s.user_change("/ui/gain", [-6.0])
    (sent,) = of(s.flush_out(now=1.0), SendUdp)
    return sent.host


def test_values_written_over_udp_go_to_the_published_osc_ip(demo_tree, demo_host_info):
    assert udp_write_target(demo_tree, demo_host_info, OSC_IP="192.0.2.77") == "192.0.2.77"


def test_without_osc_ip_they_go_to_the_host_that_was_reached(demo_tree, demo_host_info):
    assert udp_write_target(demo_tree, demo_host_info) == LAN


def test_a_loopback_osc_ip_says_nothing_about_a_device_on_the_network(demo_tree, demo_host_info):
    """For the reason WS_IP is not used: a server may publish 127.0.0.1 while
    being reached over the network."""
    assert udp_write_target(demo_tree, demo_host_info, OSC_IP="127.0.0.1") == LAN


def test_a_loopback_osc_ip_is_taken_from_a_device_on_this_machine(demo_tree, demo_host_info):
    assert udp_write_target(demo_tree, demo_host_info, host="127.0.0.1", OSC_IP="127.0.0.2") == "127.0.0.2"


def test_every_pulse_received_in_one_tick_is_reported_in_order(connected, forms_tree):
    connected.on_fetch("tree", True, forms_tree, now=2)
    connected.flush_in(now=2)
    order = ["/bench/bang" if i % 3 else "/bench/nil" for i in range(20)]
    for address in order:
        connected.on_ws_binary(encode_message(address, []), now=3)
    connected.on_ws_binary(encode_message("/bench/int_norange", [5]), now=3)
    a = connected.flush_in(now=3)
    assert of(a, S.Pulsed) == [S.Pulsed(tuple(order))]
    assert of(a, SetValues) == [SetValues((("/bench/int_norange", (5,)),))]
    assert connected.stats["replaced"] == 0
    assert not of(connected.flush_in(now=4), S.Pulsed)


def test_pulses_received_are_bounded_and_counted(connected, forms_tree):
    connected.on_fetch("tree", True, forms_tree, now=2)
    connected.flush_in(now=2)
    for _ in range(S.MAX_PENDING + 3):
        connected.on_ws_binary(encode_message("/bench/bang", []), now=3)
    (pulsed,) = of(connected.flush_in(now=3), S.Pulsed)
    assert len(pulsed.addresses) == S.MAX_PENDING
    assert connected.stats["pulses_dropped"] == 3
