# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Replays a frame of the PRISM OSCQuery specification against an implementation.

A frame is a JSON file (tests/spec/frames/README.md). This module plays the
other side of the wire with plain sockets and reaches the implementation's
host side through an adapter: ServerAdapter for a `server` frame,
ClientAdapter for a `client` frame. Nothing here imports the package under
test.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from dataclasses import dataclass
from urllib.parse import unquote

from spec_wire import (LOOPBACK, WebSocket, contains, free_udp, http_get, osc_messages, osc_values, same_value,
                       strict_json, unhex, ws_accept_key, ws_connect)

POLL = 0.005


@dataclass
class Result:
    status: str            # pass, fail, not applicable, manual
    step: int | None = None
    detail: str = ""

    def __str__(self) -> str:
        where = "" if self.step is None else f" at step {self.step + 1}"
        return f"{self.status}{where}{': ' + self.detail if self.detail else ''}"


class StepFailed(Exception):
    pass


class ServerAdapter:
    """The host side of a server under test. `provides`: the needs it can give."""

    provides: frozenset = frozenset()

    def prepare(self, frame: dict) -> None:
        """Before anything starts: the frame, for an adapter that configures itself from its needs."""

    def start(self, tree: dict) -> int:
        """Builds the parameters, starts the server, returns its HTTP port."""
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def set(self, address: str, value: list) -> None:
        raise NotImplementedError

    def get(self, address: str) -> list | None:
        raise NotImplementedError

    def set_many(self, values: dict) -> None:
        raise NotImplementedError

    def pulse(self, address: str) -> None:
        raise NotImplementedError

    def pulses(self, address: str) -> int:
        raise NotImplementedError

    def touch(self, address: str, value: list) -> None:
        raise NotImplementedError

    def rename(self, old: str, new: str) -> None:
        raise NotImplementedError

    def remove(self, address: str) -> None:
        raise NotImplementedError

    def add(self, address: str, leaf: dict) -> None:
        raise NotImplementedError

    def defer_writes(self) -> None:
        raise NotImplementedError

    def apply_writes(self) -> None:
        raise NotImplementedError

    def calls(self, address: str) -> list:
        """The calls the application received there since the start: lists of arguments."""
        raise NotImplementedError

    def call(self, address: str, arguments: list) -> None:
        raise NotImplementedError

    def judge_calls(self) -> None:
        raise NotImplementedError

    def answer_call(self, address: str, arguments: list, accept: bool) -> bool | None:
        """Answers the oldest call given with these arguments and not answered: whether the server
        took the answer; None when there is no such call yet."""
        raise NotImplementedError

    def refused_calls(self) -> int:
        raise NotImplementedError


class ClientAdapter:
    """The host side of a client under test."""

    provides: frozenset = frozenset()

    def prepare(self, frame: dict) -> None:
        """Before anything starts: the frame, for an adapter that configures itself from its needs."""

    def connect(self, port: int) -> None:
        """Connects to the device on the loopback; returns once the tree is read, raises otherwise."""
        raise NotImplementedError

    def disconnect(self) -> None:
        raise NotImplementedError

    def listen(self, address: str) -> None:
        raise NotImplementedError

    def set(self, address: str, value: list) -> None:
        raise NotImplementedError

    def get(self, address: str) -> list | None:
        raise NotImplementedError

    def bind(self, address: str) -> None:
        raise NotImplementedError

    def call(self, address: str, arguments: list) -> None:
        raise NotImplementedError

    def calls(self, address: str) -> list:
        """The calls received there since the start: lists of arguments."""
        raise NotImplementedError


# ---------------------------------------------------------------- shared

def _wait(condition, within_ms: float):
    deadline = time.monotonic() + within_ms / 1000.0
    while True:
        found = condition()
        if found is not None and found is not False:
            return found
        if time.monotonic() >= deadline:
            return None
        time.sleep(POLL)


def _first_message(text: str) -> tuple[str, str, bytes]:
    messages = osc_messages(unhex(text))
    if not messages:
        raise StepFailed(f"the frame's own packet cannot be read: {text}")
    return messages[0][:3]


def _show(entry) -> str:
    values = osc_values(entry["tags"], entry["args"])
    return f"{entry['address']} ,{entry['tags']} {values if values is not None else entry['args'].hex()}"


def _substitute(value, names: dict):
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        key = value[2:-1]
        if key not in names:
            raise StepFailed(f"{value} is not known at this step")
        return names[key]
    if isinstance(value, dict):
        return {k: _substitute(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_substitute(v, names) for v in value]
    return value


class Inbox:
    """OSC messages in order of arrival, read once by the expectations."""

    def __init__(self):
        self.lock = threading.Lock()
        self.entries: list[dict] = []
        self.cursor = 0
        self.packets = 0
        self.holds: dict[str, list] = {}

    def packet(self, data: bytes, via: str) -> None:
        with self.lock:
            index, self.packets = self.packets, self.packets + 1
            for address, tags, args, bundled in osc_messages(data):
                self.entries.append({"address": address, "tags": tags, "args": args, "bundle": bundled,
                                     "packet": index, "via": via})
                values = osc_values(tags, args)
                if values is not None:
                    self.holds[address] = values

    def sent(self, data: bytes) -> None:
        with self.lock:
            for address, tags, args, _ in osc_messages(data):
                values = osc_values(tags, args)
                if values is not None:
                    self.holds[address] = values

    def unread(self) -> list[dict]:
        with self.lock:
            return self.entries[self.cursor:]

    def drain(self) -> None:
        with self.lock:
            self.cursor = len(self.entries)

    def expect(self, osc: str | None, within_ms: float, via: str = "any", address: str | None = None) -> None:
        """A message equal to `osc`, or any message for `address` when no packet is given."""
        want = _first_message(osc) if osc is not None else (address, None, None)

        def found():
            with self.lock:
                for i in range(self.cursor, len(self.entries)):
                    e = self.entries[i]
                    equal = e["address"] == address if osc is None else (e["address"], e["tags"], e["args"]) == want
                    if equal and via in ("any", e["via"]):
                        self.cursor = i + 1
                        return True
            return None
        if _wait(found, within_ms) is None:
            got = "; ".join(f"{_show(e)} ({e['via']})" for e in self.unread()) or "nothing"
            shown = f"a message for {address}" if osc is None else _show({"address": want[0], "tags": want[1], "args": want[2]})
            raise StepFailed(f"expected {shown}{'' if via == 'any' else ' over ' + via}, received: {got}")

    def expect_none(self, address: str, for_ms: float) -> None:
        time.sleep(for_ms / 1000.0)
        got = [e for e in self.unread() if e["address"] == address]
        self.drain()
        if got:
            raise StepFailed(f"expected nothing for {address}, received: " + "; ".join(_show(e) for e in got))

    def expect_last(self, osc: str, for_ms: float) -> None:
        want = _first_message(osc)
        time.sleep(for_ms / 1000.0)
        got = [e for e in self.unread() if e["address"] == want[0]]
        self.drain()
        shown = _show({"address": want[0], "tags": want[1], "args": want[2]})
        if not got:
            raise StepFailed(f"expected {shown} as the last message, received nothing for {want[0]}")
        last = got[-1]
        if (last["address"], last["tags"], last["args"]) != want:
            raise StepFailed(f"expected {shown} as the last message, received: " + "; ".join(_show(e) for e in got))

    def expect_bundle(self, addresses: list, within_ms: float) -> None:
        def found():
            with self.lock:
                by_packet: dict[int, set] = {}
                last: dict[int, int] = {}
                for i in range(self.cursor, len(self.entries)):
                    e = self.entries[i]
                    if e["bundle"]:
                        by_packet.setdefault(e["packet"], set()).add(e["address"])
                        last[e["packet"]] = i
                for packet, seen in by_packet.items():
                    if set(addresses) <= seen:
                        self.cursor = last[packet] + 1
                        return True
            return None
        if _wait(found, within_ms) is None:
            got = "; ".join(f"{_show(e)} (packet {e['packet']}{', bundle' if e['bundle'] else ''})"
                            for e in self.unread()) or "nothing"
            raise StepFailed(f"expected one bundle holding {addresses}, received: {got}")

    def expect_all(self, addresses: list, within_ms: float) -> None:
        def found():
            seen = {e["address"] for e in self.unread()}
            return True if set(addresses) <= seen else None
        ok = _wait(found, within_ms)
        seen = {e["address"] for e in self.unread()}
        self.drain()
        if ok is None:
            missing = sorted(set(addresses) - seen)
            raise StepFailed(f"expected a message for each of {len(addresses)} addresses, "
                             f"{len(missing)} never came, first: {missing[:3]}")


class Texts:
    """WebSocket text frames received; an expectation consumes the one it matches."""

    def __init__(self):
        self.lock = threading.Lock()
        self.entries: list[dict] = []

    def add(self, text: str) -> None:
        try:
            doc = json.loads(text)
        except ValueError:
            doc = None
        with self.lock:
            self.entries.append({"text": text, "json": doc, "consumed": False})

    def _match(self, want) -> dict | None:
        with self.lock:
            for e in self.entries:
                if not e["consumed"] and e["json"] is not None and contains(e["json"], want):
                    return e
        return None

    def expect(self, want, within_ms: float) -> None:
        def found():
            e = self._match(want)
            if e is not None:
                e["consumed"] = True
                return True
            return None
        if _wait(found, within_ms) is None:
            with self.lock:
                got = "; ".join(e["text"][:200] for e in self.entries if not e["consumed"]) or "nothing"
            raise StepFailed(f"expected a text frame containing {json.dumps(want)}, received: {got}")

    def expect_none(self, want, for_ms: float) -> None:
        time.sleep(for_ms / 1000.0)
        e = self._match(want)
        if e is not None:
            raise StepFailed(f"expected no text frame containing {json.dumps(want)}, received: {e['text'][:200]}")

    def drain(self) -> None:
        with self.lock:
            for e in self.entries:
                e["consumed"] = True


def _missing(frame: dict, provides) -> str | None:
    for need in frame.get("needs", []):
        if need not in provides:
            return need
    return None


def _when(step: dict, extensions: dict) -> bool:
    when = step.get("when")
    if not when:
        return True
    return bool(extensions.get(when["extension"]) is True) == bool(when.get("is", True))


def _left_out(frame: dict, skipped: list) -> Result:
    """The result of a frame that did not fail: which steps `when` left out, and whether any was replayed."""
    told = "; ".join(
        f"step {i + 1} not replayed: EXTENSIONS {'declares' if not frame['steps'][i]['when'].get('is', True) else 'does not declare'} "
        f"{frame['steps'][i]['when']['extension']}" for i in skipped)
    if skipped and len(skipped) == len(frame["steps"]):
        return Result("not applicable", detail="no step applies to this server: " + told)
    return Result("pass", detail=told)


# ---------------------------------------------------------------- server frames

class Peer:
    def __init__(self, name: str):
        self.name = name
        self.ws: WebSocket | None = None
        self.udp: socket.socket | None = None
        self.inbox = Inbox()
        self.texts = Texts()
        self._stop = False
        self._thread: threading.Thread | None = None

    def open_udp(self) -> int:
        self.udp = free_udp()
        self._thread = threading.Thread(target=self._read_udp, daemon=True)
        self._thread.start()
        return self.udp.getsockname()[1]

    def _read_udp(self) -> None:
        while not self._stop:
            try:
                data, _ = self.udp.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            self.inbox.packet(data, "udp")

    def close(self) -> None:
        self._stop = True
        if self.ws is not None:
            self.ws.close()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        if self.udp is not None:
            self.udp.close()


def _check_http(reply, expect: dict) -> None:
    text = reply.body.decode("utf-8", "replace")
    where = f"status {reply.status}, body {text[:300]!r}"
    if "status" in expect:
        allowed = expect["status"] if isinstance(expect["status"], list) else [expect["status"]]
        if reply.status not in allowed:
            raise StepFailed(f"expected status {expect['status']}: {where}")
    if expect.get("body") == "empty" and reply.body:
        raise StepFailed(f"expected no body: {where}")
    doc = None
    for needle in expect.get("body_lacks", []):
        if needle in text:
            raise StepFailed(f"expected a body without {needle}: {where}")
    if any(k in expect for k in ("json", "json_exact", "json_any_of", "strict_json")):
        try:
            doc = strict_json(text) if expect.get("strict_json") else json.loads(text)
        except ValueError as e:
            raise StepFailed(f"the body is not JSON ({e}): {where}")
    if "json" in expect and not contains(doc, expect["json"]):
        raise StepFailed(f"expected a body containing {json.dumps(expect['json'])}: {where}")
    if "json_exact" in expect and not _equal(doc, expect["json_exact"]):
        raise StepFailed(f"expected the body {json.dumps(expect['json_exact'])}: {where}")
    if "json_any_of" in expect and not any(_equal(doc, w) for w in expect["json_any_of"]):
        raise StepFailed(f"expected one of {json.dumps(expect['json_any_of'])}: {where}")


def _equal(got, want) -> bool:
    if isinstance(want, dict):
        return isinstance(got, dict) and got.keys() == want.keys() and all(_equal(got[k], v) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(got, list) and len(got) == len(want) and all(_equal(g, w) for g, w in zip(got, want))
    return contains(got, want)


def _host_expect(get, address: str, value: list, within_ms: float, who: str) -> None:
    seen = []

    def found():
        seen[:] = [get(address)]
        return True if seen[0] is not None and same_value(seen[0], value) else None
    if _wait(found, within_ms) is None:
        raise StepFailed(f"expected {who} to see {value} at {address}, it sees {seen[0]}")


def _expect_calls(calls, address: str, want: list, within_ms: float, who: str) -> None:
    def same(got) -> bool:
        return len(got) == len(want) and all(len(g) == len(w) and same_value(list(g), w) for g, w in zip(got, want))
    _wait(lambda: len(calls(address)) >= len(want), within_ms)
    time.sleep(0.2)     # one more than expected is a failure too
    got = [list(c) for c in calls(address)]
    if not same(got):
        raise StepFailed(f"expected {who} to receive the calls {want} at {address}, it received {got}")


def replay_server(frame: dict, adapter: ServerAdapter) -> Result:
    if frame.get("kind") == "manual":
        return Result("manual")
    need = _missing(frame, adapter.provides)
    if need is not None:
        return Result("not applicable", detail=f"needs {need}")
    peers: dict[str, Peer] = {}
    names: dict = {}
    stopped = False
    index = None
    try:
        adapter.prepare(frame)
        port = adapter.start(frame.get("tree", {}))
        info = http_get(port, "/?HOST_INFO")
        try:
            host_info = json.loads(info.body.decode("utf-8", "replace")) if info.status == 200 else {}
        except ValueError:
            host_info = {}
        extensions = host_info.get("EXTENSIONS") or {}
        osc_port = host_info.get("OSC_PORT") or port
        ws_port = host_info.get("WS_PORT") or port
        names["server.osc_port"] = osc_port
        names["server.http_port"] = port
        skipped = []
        for index, raw in enumerate(frame["steps"]):
            if not _when(raw, extensions):
                skipped.append(index)
                continue
            step = _substitute(raw, names)
            if "wait_ms" in step:
                time.sleep(step["wait_ms"] / 1000.0)
            elif "peer" in step:
                peer = peers.setdefault(step["peer"], Peer(step["peer"]))
                do = step["do"]
                if do == "http_get":
                    _check_http(http_get(port, step["target"]), step.get("expect", {}))
                elif do == "ws_open":
                    peer.ws = ws_connect(ws_port, peer.texts.add, lambda d, p=peer: p.inbox.packet(d, "ws"))
                    if peer.ws is None:
                        raise StepFailed("the WebSocket did not open")
                elif do == "ws_close":
                    peer.ws.close()
                elif do == "ws_text":
                    peer.ws.send_text(json.dumps(step["json"]) if "json" in step else step["text"])
                elif do == "udp_open":
                    names[f"{peer.name}.udp_port"] = peer.open_udp()
                elif do == "send_osc":
                    data = unhex(step["osc"])
                    for _ in range(step.get("repeat", 1) - 1):
                        if step.get("via", "ws") == "udp":
                            peer.udp.sendto(data, (LOOPBACK, osc_port))
                        else:
                            peer.ws.send_binary(data)
                    if step.get("via", "ws") == "udp":
                        peer.udp.sendto(data, (LOOPBACK, osc_port))
                    else:
                        peer.ws.send_binary(data)
                    peer.inbox.sent(data)
                elif do == "expect_osc":
                    peer.inbox.expect(step.get("osc"), step.get("within_ms", 1000), address=step.get("address"))
                elif do == "expect_no_osc":
                    peer.inbox.expect_none(step["address"], step.get("for_ms", 300))
                elif do == "expect_last_osc":
                    peer.inbox.expect_last(step["osc"], step.get("for_ms", 500))
                elif do == "expect_bundle":
                    peer.inbox.expect_bundle(step["addresses"], step.get("within_ms", 1000))
                elif do == "expect_all_osc":
                    peer.inbox.expect_all(step["addresses"], step.get("within_ms", 2000))
                elif do == "expect_ws_text":
                    peer.texts.expect(step["json"], step.get("within_ms", 1000))
                elif do == "expect_no_ws_text":
                    peer.texts.expect_none(step["json"], step.get("for_ms", 300))
                elif do == "drain":
                    peer.inbox.drain()
                    peer.texts.drain()
                else:
                    raise StepFailed(f"unknown step: peer {do}")
            elif "host" in step:
                do = step["host"]
                if do == "set":
                    adapter.set(step["address"], step["value"])
                elif do == "set_many":
                    adapter.set_many(step["values"])
                elif do == "expect":
                    _host_expect(adapter.get, step["address"], step["value"], step.get("within_ms", 1000), "the host")
                elif do == "expect_stays":
                    deadline = time.monotonic() + step.get("for_ms", 300) / 1000.0
                    while True:
                        got = adapter.get(step["address"])
                        if got is None or not same_value(got, step["value"]):
                            raise StepFailed(f"expected the host to stay on {step['value']} at {step['address']}, "
                                             f"it sees {got}")
                        if time.monotonic() >= deadline:
                            break
                        time.sleep(POLL)
                elif do == "pulse":
                    adapter.pulse(step["address"])
                elif do == "expect_pulses":
                    count = step["count"]
                    _wait(lambda: True if adapter.pulses(step["address"]) >= count else None, step.get("within_ms", 1000))
                    time.sleep(0.2)     # one more than expected is a failure too
                    if adapter.pulses(step["address"]) != count:
                        raise StepFailed(f"expected {count} pulse(s) at {step['address']}, "
                                         f"the host counted {adapter.pulses(step['address'])}")
                elif do == "touch":
                    adapter.touch(step["address"], step["value"])
                elif do == "rename":
                    adapter.rename(step["from"], step["to"])
                elif do == "remove":
                    adapter.remove(step["address"])
                elif do == "add":
                    adapter.add(step["address"], step["leaf"])
                elif do == "defer_writes":
                    adapter.defer_writes()
                elif do == "apply_writes":
                    adapter.apply_writes()
                elif do == "expect_calls":
                    _expect_calls(adapter.calls, step["address"], step["calls"], step.get("within_ms", 1000), "the host")
                elif do == "call":
                    adapter.call(step["address"], step["arguments"])
                elif do == "judge_calls":
                    adapter.judge_calls()
                elif do in ("accept_call", "refuse_call"):
                    accept = do == "accept_call"
                    taken = []

                    def answered():
                        taken[:] = [adapter.answer_call(step["address"], step["arguments"], accept)]
                        return True if taken[0] is not None else None
                    if not _wait(answered, step.get("within_ms", 1000)):
                        raise StepFailed(f"the host was given no call {step['arguments']} at {step['address']}")
                    if taken[0] == bool(step.get("too_late")):
                        raise StepFailed(f"the answer to the call {step['arguments']} at {step['address']} was "
                                         f"{'taken, too late' if taken[0] else 'rejected'}")
                elif do == "expect_refused_calls":
                    _wait(lambda: adapter.refused_calls() >= step["count"], step.get("within_ms", 1000))
                    time.sleep(0.05)
                    if adapter.refused_calls() != step["count"]:
                        raise StepFailed(f"expected {step['count']} call(s) refused, "
                                         f"the server counted {adapter.refused_calls()}")
                elif do == "stop":
                    adapter.stop()
                    stopped = True
                else:
                    raise StepFailed(f"unknown step: host {do}")
            elif "expect_converged" in step:
                spec = step["expect_converged"]
                time.sleep(spec.get("for_ms", 500) / 1000.0)
                held = adapter.get(spec["address"])
                for name in spec["peers"]:
                    theirs = peers[name].inbox.holds.get(spec["address"])
                    if held is None or theirs is None or not same_value(theirs, held):
                        raise StepFailed(f"at {spec['address']} the host holds {held} and peer {name} holds {theirs}")
            else:
                raise StepFailed(f"unknown step: {json.dumps(raw)}")
        return _left_out(frame, skipped)
    except StepFailed as e:
        return Result("fail", index, str(e))
    finally:
        for peer in peers.values():
            peer.close()
        if not stopped:
            adapter.stop()


# ---------------------------------------------------------------- client frames

class Device:
    """The server a `client` frame talks to: fixed behaviour, everything recorded."""

    def __init__(self, frame: dict):
        self.options = frame.get("device", {})
        self.tree: dict = dict(frame.get("tree", {}))
        self.held = {a: list(leaf["VALUE"]) for a, leaf in self.tree.items() if isinstance(leaf.get("VALUE"), list)}
        self.lock = threading.Lock()
        self.http: list[dict] = []
        self.texts = Texts()
        self.inbox = Inbox()
        self.ws: WebSocket | None = None
        self.client_udp_port: int | None = None
        self.open_http = 0
        self.max_http = 0
        self.pings = self.pings_taken = 0          # WebSocket pings from the client, and those a step took
        self.ws_closed = self.closed_taken = 0     # closings of its WebSocket by the client
        self._stop = False
        self.tcp = socket.create_server((LOOPBACK, 0))
        self.tcp.settimeout(0.05)
        self.udp = free_udp()
        self.http_port = self.tcp.getsockname()[1]
        while self.udp.getsockname()[1] == self.http_port:     # OSC_PORT is never the HTTP port
            other = free_udp()
            self.udp.close()
            self.udp = other
        self.osc_port = self.udp.getsockname()[1]
        self.names = {"device.http_port": self.http_port, "device.osc_port": self.osc_port}
        self._threads = [threading.Thread(target=self._accept, daemon=True),
                         threading.Thread(target=self._read_udp, daemon=True)]
        for t in self._threads:
            t.start()

    def close(self) -> None:
        self._stop = True
        if self.ws is not None:
            self.ws.close()
        for t in self._threads:
            t.join(timeout=1.0)
        self.tcp.close()
        self.udp.close()

    # -- what it serves

    def _node(self, path: str):
        path = "/" + path.strip("/") if path.strip("/") else "/"
        if path in self.tree:
            node = {"FULL_PATH": path, **self.tree[path]}
            if path in self.held:
                node["VALUE"] = self.held[path]
            return node
        prefix = "" if path == "/" else path
        below = sorted(a for a in self.tree if a.startswith(prefix + "/"))
        if not below and path != "/":
            return None
        contents = {}
        for a in below:
            contents.setdefault(a[len(prefix) + 1:].split("/")[0], None)
        return {"FULL_PATH": path, "CONTENTS": {name: self._node(f"{prefix}/{name}") for name in contents}}

    def _reply(self, target: str) -> tuple[int, str]:
        raw_path, _, query = target.partition("?")
        path = unquote(raw_path) or "/"
        keys = [k.split("=")[0] for k in query.split("&") if k]
        if "HOST_INFO" in keys:
            return 200, json.dumps(_substitute(self.options.get("host_info", {}), self.names))
        node = self._node(path)
        if node is None:
            return 404, ""
        if not keys:
            return 200, json.dumps(node)
        if "VALUE" in keys:
            return 200, json.dumps({"VALUE": self._answered(node["VALUE"])} if "VALUE" in node else {})
        return 204, ""

    def _answered(self, value):
        """The value as a value query gives it: the array of the proposal, or bare when the frame asks."""
        if self.options.get("bare_value_answers") and isinstance(value, list) and len(value) == 1:
            return value[0]
        return value

    def _received(self, data: bytes, via: str) -> None:
        self.inbox.packet(data, via)
        with self.lock:
            for address, tags, args, _ in osc_messages(data):
                values = osc_values(tags, args)
                if address in self.held and values:
                    self.held[address] = values

    def _text(self, text: str) -> None:
        self.texts.add(text)
        try:
            doc = json.loads(text)
        except ValueError:
            doc = None
        if isinstance(doc, dict) and doc.get("COMMAND") == "START_OSC_STREAMING" and isinstance(doc.get("DATA"), dict):
            port = doc["DATA"].get("LOCAL_SERVER_PORT")
            if isinstance(port, int):
                self.client_udp_port = port
        if self.options.get("ws_queries") and text.startswith("/") and "?" in text:
            raw_path, _, query = text.partition("?")
            path = unquote(raw_path)
            with self.lock:
                node = self._node(path)
            if node is not None and "VALUE" in query.split("&"):
                answer = {"FULL_PATH": path}
                if "VALUE" in node:
                    answer["VALUE"] = self._answered(node["VALUE"])
                self.opened().send_text(json.dumps(answer))

    # -- sockets

    def _read_udp(self) -> None:
        while not self._stop:
            try:
                data, _ = self.udp.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            self._received(data, "udp")

    def _accept(self) -> None:
        while not self._stop:
            try:
                conn, _ = self.tcp.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with self.lock:
                self.open_http += 1
                self.max_http = max(self.max_http, self.open_http)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        counted = True
        try:
            conn.settimeout(0.05)
            buffer = b""
            while not self._stop:
                while b"\r\n\r\n" not in buffer:
                    try:
                        part = conn.recv(65536)
                    except socket.timeout:
                        if self._stop:
                            return
                        continue
                    if not part:
                        return
                    buffer += part
                head, _, buffer = buffer.partition(b"\r\n\r\n")
                lines = head.decode("latin-1").split("\r\n")
                target = lines[0].split(" ")[1] if len(lines[0].split(" ")) > 1 else "/"
                headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
                if headers.get("upgrade", "").lower() == "websocket":
                    with self.lock:
                        self.open_http -= 1
                    counted = False
                    conn.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                                  f"Sec-WebSocket-Accept: {ws_accept_key(headers.get('sec-websocket-key', ''))}\r\n\r\n"
                                  ).encode())
                    self.ws = WebSocket(conn, False, self._text, lambda d: self._received(d, "ws"), buffer,
                                        answers_pings=self.options.get("answers_pings", True),
                                        on_ping=self._pinged, on_closed=self._ws_ended)
                    conn = None
                    return
                with self.lock:
                    self.http.append({"target": target, "consumed": False})
                    status, body = self._reply(target)
                delay = self.options.get("reply_delay_ms", 0)
                if "VALUE" in [k.split("=")[0] for k in target.partition("?")[2].split("&")]:
                    delay = self.options.get("value_reply_delay_ms", delay)
                if delay:
                    time.sleep(delay / 1000.0)
                reason = {200: "OK", 204: "No Content", 404: "Not Found"}[status]
                keep = bool(self.options.get("keep_alive"))
                out = f"HTTP/1.1 {status} {reason}\r\n"
                payload = body.encode()
                if status == 200:
                    out += "Content-Type: application/json\r\n"
                if status == 200 and self.options.get("chunked"):
                    out += "Transfer-Encoding: chunked\r\n"
                    half = max(1, len(payload) // 2)
                    parts = [payload[:half], payload[half:]]
                    payload = b"".join(f"{len(p):x}\r\n".encode() + p + b"\r\n" for p in parts if p) + b"0\r\n\r\n"
                else:
                    out += f"Content-Length: {len(payload)}\r\n"
                out += "Connection: keep-alive\r\n\r\n" if keep else "Connection: close\r\n\r\n"
                conn.sendall(out.encode() + payload)
                if not keep:
                    return
        except OSError:
            return
        finally:
            if counted:
                with self.lock:
                    self.open_http -= 1
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass

    def _pinged(self) -> None:
        with self.lock:
            self.pings += 1

    def _ws_ended(self) -> None:
        with self.lock:
            self.ws_closed += 1

    # -- expectations

    def expect_ws_ping(self, within_ms: float) -> None:
        """The client pinged the device, since the ping an earlier step took."""
        if not _wait(lambda: self.pings > self.pings_taken, within_ms):
            raise StepFailed(f"expected a WebSocket ping within {within_ms:g} ms, the client sent none")
        self.pings_taken += 1

    def opened(self) -> WebSocket:
        """The client's WebSocket. The client may see it open, and the frame go
        on, before the thread that answered it has kept it here."""
        ws = _wait(lambda: self.ws, 1000)
        if ws is None:
            raise StepFailed("the client opened no WebSocket")
        return ws

    def expect_ws_open(self, for_ms: float) -> None:
        """The client keeps its WebSocket open all that time."""
        self.opened()
        t0 = time.monotonic()
        if _wait(lambda: self.ws_closed > self.closed_taken, for_ms):
            raise StepFailed(f"expected the WebSocket open for {for_ms:g} ms, the client closed it after "
                             f"{(time.monotonic() - t0) * 1000:.0f} ms")

    def expect_ws_closed(self, within_ms: float) -> None:
        """The client closes its WebSocket, by a close frame or by closing the socket."""
        if not _wait(lambda: self.ws_closed > self.closed_taken, within_ms):
            raise StepFailed(f"expected the client to close its WebSocket within {within_ms:g} ms, it kept it open")
        self.closed_taken += 1

    def expect_http(self, targets: list, within_ms: float) -> None:
        def found():
            with self.lock:
                for e in self.http:
                    if not e["consumed"] and e["target"] in targets:
                        e["consumed"] = True
                        return True
            return None
        if _wait(found, within_ms) is None:
            with self.lock:
                got = ", ".join(e["target"] for e in self.http if not e["consumed"]) or "nothing"
            raise StepFailed(f"expected GET {' or '.join(targets)}, the client asked: {got}")

    def expect_no_http(self, target: str, for_ms: float) -> None:
        time.sleep(for_ms / 1000.0)
        with self.lock:
            if any(not e["consumed"] and e["target"] == target for e in self.http):
                raise StepFailed(f"expected no GET {target}, the client asked it")

    def expect_read(self, address: str, within_ms: float) -> None:
        def asks(target: str) -> bool:
            raw_path, _, query = target.partition("?")
            return unquote(raw_path) == address and "VALUE" in [k.split("=")[0] for k in query.split("&")]

        def found():
            with self.lock:
                for e in self.http:
                    if not e["consumed"] and asks(e["target"]):
                        e["consumed"] = True
                        return True
            with self.texts.lock:
                for e in self.texts.entries:
                    if not e["consumed"] and e["text"].startswith("/") and asks(e["text"]):
                        e["consumed"] = True
                        return True
            return None
        if _wait(found, within_ms) is None:
            with self.lock:
                got = ", ".join(e["target"] for e in self.http if not e["consumed"]) or "no HTTP request"
            raise StepFailed(f"expected the client to read {address}?VALUE, over HTTP or on the WebSocket; it asked: {got}")


def replay_client(frame: dict, adapter: ClientAdapter) -> Result:
    if frame.get("kind") == "manual":
        return Result("manual")
    need = _missing(frame, adapter.provides)
    if need is not None:
        return Result("not applicable", detail=f"needs {need}")
    device = Device(frame)
    connected = False
    index = None
    try:
        adapter.prepare(frame)
        for index, raw in enumerate(frame["steps"]):
            step = _substitute(raw, device.names)
            if "wait_ms" in step:
                time.sleep(step["wait_ms"] / 1000.0)
            elif "client" in step:
                do = step["client"]
                if do == "connect":
                    try:
                        adapter.connect(device.http_port)
                    except Exception as e:
                        raise StepFailed(f"the client did not connect: {e}")
                    connected = True
                elif do == "disconnect":
                    adapter.disconnect()
                    connected = False
                elif do == "listen":
                    adapter.listen(step["address"])
                elif do == "bind":
                    adapter.bind(step["address"])
                elif do == "set":
                    adapter.set(step["address"], step["value"])
                elif do == "call":
                    adapter.call(step["address"], step["arguments"])
                elif do == "expect_calls":
                    _expect_calls(adapter.calls, step["address"], step["calls"], step.get("within_ms", 2000), "the client")
                elif do == "expect":
                    _host_expect(adapter.get, step["address"], step["value"], step.get("within_ms", 2000), "the client")
                else:
                    raise StepFailed(f"unknown step: client {do}")
            elif "device" in step:
                do = step["device"]
                if do == "expect_http":
                    targets = step["target_any_of"] if "target_any_of" in step else [step["target"]]
                    device.expect_http(targets, step.get("within_ms", 2000))
                elif do == "expect_no_http":
                    device.expect_no_http(step["target"], step.get("for_ms", 500))
                elif do == "expect_ws_text":
                    device.texts.expect(step["json"], step.get("within_ms", 2000))
                elif do == "expect_no_ws_text":
                    device.texts.expect_none(step["json"], step.get("for_ms", 500))
                elif do == "expect_osc":
                    device.inbox.expect(step.get("osc"), step.get("within_ms", 2000), step.get("via", "any"),
                                        step.get("address"))
                elif do == "expect_no_osc":
                    device.inbox.expect_none(step["address"], step.get("for_ms", 500))
                elif do == "expect_read":
                    device.expect_read(step["address"], step.get("within_ms", 2000))
                elif do == "send_osc":
                    data, via = unhex(step["osc"]), step.get("via", "auto")
                    if via == "auto":
                        via = "udp" if device.client_udp_port else "ws"
                    if via == "udp":
                        if not device.client_udp_port:
                            raise StepFailed("the client declared no UDP port (START_OSC_STREAMING)")
                        device.udp.sendto(data, (LOOPBACK, device.client_udp_port))
                    else:
                        device.opened()
                        device.ws.send_binary(data)
                    if step.get("hold", True):      # a device that sends a value holds it
                        with device.lock:
                            for address, tags, args, _ in osc_messages(data):
                                values = osc_values(tags, args)
                                if address in device.held and values:
                                    device.held[address] = values
                elif do == "add":
                    with device.lock:
                        device.tree[step["address"]] = step["leaf"]
                        if isinstance(step["leaf"].get("VALUE"), list):
                            device.held[step["address"]] = list(step["leaf"]["VALUE"])
                elif do == "send_text":
                    device.opened()
                    device.ws.send_text(json.dumps(step["json"]))
                elif do == "set":
                    with device.lock:
                        device.held[step["address"]] = list(step["value"])
                elif do == "expect_max_http_connections":
                    if device.max_http > step["max"]:
                        raise StepFailed(f"expected at most {step['max']} HTTP connections at once, "
                                         f"the client had {device.max_http}")
                elif do == "expect_ws_ping":
                    device.expect_ws_ping(step.get("within_ms", 2000))
                elif do == "expect_ws_open":
                    device.expect_ws_open(step.get("for_ms", 500))
                elif do == "expect_ws_closed":
                    device.expect_ws_closed(step.get("within_ms", 2000))
                elif do == "drain":
                    with device.lock:
                        for e in device.http:
                            e["consumed"] = True
                    device.texts.drain()
                    device.inbox.drain()
                else:
                    raise StepFailed(f"unknown step: device {do}")
            else:
                raise StepFailed(f"unknown step: {json.dumps(raw)}")
        return Result("pass")
    except StepFailed as e:
        return Result("fail", index, str(e))
    finally:
        if connected:
            try:
                adapter.disconnect()
            except Exception:
                pass
        device.close()


def replay(frame: dict, server: ServerAdapter | None = None, client: ClientAdapter | None = None) -> Result:
    if frame["role"] == "server":
        return replay_server(frame, server)
    return replay_client(frame, client)
