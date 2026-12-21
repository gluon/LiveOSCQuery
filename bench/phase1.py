#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Phase 1 acceptance bench (docs/DESIGN.md), from prism-oscquery's Python client.

    .venv/bin/python bench/phase1.py                 # Live, found by its name LiveOSCQuery
    .venv/bin/python bench/phase1.py --device LiveOSCQuery-fake --dir DIR --log DIR/Log.txt

Every client is the core's OscQueryClient, following the device by its mDNS
name, never by an address typed in. Four of them:

- A, which listens to every leaf (the core's client does) and writes;
- B, which listens and only receives;
- C, the core's client with its LISTEN commands taken out: it must receive
  nothing;
- D, made as C is, which then listens to /tempo alone: the last listener of
  /tempo to leave, in step 6 (LISTENER_STEPS).

Live's side is checked in Log.txt and read directly on Live's thread through
tools/live.py exec. The results go to bench/out/phase1-<time>.json and are
printed per criterion.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live as livectl  # noqa: E402

livectl.vendor_paths()

from prism_oscquery.net import OscQueryClient  # noqa: E402
from prism_oscquery.osc import decode_packet  # noqa: E402
from prism_oscquery.protocol import ignore, listen  # noqa: E402
from prism_oscquery.session import SendText  # noqa: E402

TEMPO = "/live/tempo"

# Step 6, the Live listener of /tempo follows the count of the clients that listen to it:
# (what, the client, what it does, the listener line Log.txt shows for /tempo or None for none,
#  what Live then holds, its listeners and polled properties, or None when not checked).
# A and B are the core's client, which listens to every leaf at connection; D listens to /tempo
# alone. The last to leave /tempo is D: A's departure removes at once every listener it holds,
# a burst Log.txt sums up (docs/decisions.md, 2026-11-13 and 2026-11-19), so it cannot name
# /tempo, while D's removes /tempo alone. Where Live holds is checked, the bench waits for it,
# so that the next step does not start inside a burst.
# tests/test_listener_steps.py runs these steps outside Live.
# The tempo has two addresses: the object model's and the schema's alias, which share one Live
# listener. A and B listen to every leaf, so each step of A and B acts on both; D, made silent,
# listens to the object model's address alone.
TEMPO_ALIAS = "/transport/tempo"
STEP_ADDRESSES = {"A": (TEMPO, TEMPO_ALIAS), "B": (TEMPO, TEMPO_ALIAS), "D": (TEMPO,)}

LISTENER_STEPS = (
    ("B: IGNORE the tempo (A still listens)", "B", "IGNORE", None, None),
    ("A: IGNORE the tempo (last listener)", "A", "IGNORE", f"listener removed {TEMPO}", None),
    ("A: LISTEN the tempo (first listener)", "A", "LISTEN", f"listener added {TEMPO}", None),
    ("B: LISTEN the tempo (second)", "B", "LISTEN", None, None),
    ("B disconnects (A still listens)", "B", "close", None, None),
    ("D: LISTEN /live/tempo (A still listens)", "D", "LISTEN", None, None),
    ("A disconnects (D still listens to /live/tempo)", "A", "close", None, [TEMPO]),
    ("D disconnects (last listener)", "D", "close", f"listener removed {TEMPO}", []),
)


def tempo_listener_lines(lines):
    """The lines of a step that name the Live listener of /tempo."""
    return [line for line in lines if "listener" in line and f" {TEMPO} (" in line]


LOST = re.compile(r"WebSocket (\S+) lost without a closing frame \(1006\)")


def problem_lines(lines, own):
    """The error lines of Log.txt the criterion "no freeze and no exception"
    counts, and those it leaves out: a WebSocket lost without a closing frame
    (1006) from an endpoint `own` holds, one of this bench's own clients (its
    second client changing interface), decided by Julien Bayle, 2026-12-21."""
    counted, left_out = [], []
    for line in lines:
        if not any(w in line for w in ("Traceback", "failed", "ERROR", "Exception", "WARNING")):
            continue
        m = LOST.search(line)
        (left_out if m and m.group(1) in own else counted).append(line)
    return counted, left_out


def as_expected(expect, lines):
    """None: no line; else exactly one line, the one expected."""
    return (expect is None and not lines) or (expect is not None and len(lines) == 1 and expect in lines[0])


def f32(x):
    return struct.unpack(">f", struct.pack(">f", x))[0]


class SilentClient(OscQueryClient):
    """The core's client, except that it sends no LISTEN, nor the reading that
    follows each LISTEN since 0.6.0: its answer is a value it asked for."""

    def __init__(self, **options):
        super().__init__(read_after_listen=False, **options)

    def _do(self, actions):
        super()._do([a for a in actions if not (isinstance(a, SendText) and '"LISTEN"' in a.text)])


def record_frames(client):
    """Every binary frame the client receives, (perf_counter, values of /tempo),
    before the core's client filters its echoes."""
    frames = []
    original = client.session.on_ws_binary

    def wrapped(data, now):
        try:
            values = [tuple(m.args) for m in decode_packet(bytes(data)) if m.address == TEMPO]
        except Exception:
            values = []
        frames.append((time.perf_counter(), values))
        return original(data, now)
    client.session.on_ws_binary = wrapped
    return frames


def record_changes(client):
    changes = []
    client.on_change(TEMPO, lambda address, values: changes.append((time.perf_counter(), values[0])))
    return changes


def send_text(client, text):
    done = threading.Event()

    def op():
        if client._ws is not None:
            client._ws.put(text)
        done.set()
    client._ops.put(op)
    done.wait(2)


def http_json(host, port, target):
    with urllib.request.urlopen(f"http://{host}:{port}{target}", timeout=5) as r:
        body = r.read().decode()
        return r.status, (json.loads(body) if body else None)


def dns_sd(args, seconds=3.0):
    try:
        p = subprocess.Popen(["dns-sd", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except FileNotFoundError:
        return "dns-sd not found"
    time.sleep(seconds)
    p.terminate()
    out, _ = p.communicate(timeout=5)
    return out.strip()


class Bench:
    def __init__(self, a):
        self.a = a
        self.device = a.device
        self.log = a.log or livectl.live_log()
        self.criteria = {}
        self.measures = {}
        self.clients = []
        self.own_endpoints = set()       # "host:port" of every WebSocket of this bench's own clients
        self.started = time.perf_counter()

    def say(self, *text):
        print(f"[{time.perf_counter() - self.started:7.2f}] " + " ".join(str(t) for t in text), flush=True)

    def verdict(self, key, ok, evidence, false=False):
        status = "proven" if ok else ("false" if false else "not proven")
        self.criteria[key] = {"status": status, "evidence": evidence}
        self.say(f"{key}: {status.upper()}")
        for line in evidence if isinstance(evidence, list) else [evidence]:
            self.say("   ", line)

    def live(self, code):
        answer = livectl.execute(code, self.a.dir, 10)
        if not answer.get("ok"):
            raise RuntimeError(f"exec failed: {answer}")
        return answer["result"]

    def client(self, name, cls=OscQueryClient):
        c = cls(device=self.device, name=name)
        self.clients.append(c)
        c.on_status(lambda state, message, c=c: self.note_endpoint(c))
        return c

    def note_endpoint(self, c):
        """The address the device sees for each WebSocket of this bench's own
        clients ("host:port", as in its Log.txt lines)."""
        ws = getattr(getattr(c, "_ws", None), "ws", None)
        local = getattr(ws, "local_address", None)
        if local:
            self.own_endpoints.add(f"{local[0]}:{local[1]}")

    def peers(self, host, port):
        return http_json(host, port, "/?PEERS")[1]

    def run(self):
        tail = livectl.LogTail(self.log)
        self.original_tempo = self.live("result = song.tempo")
        self.live("app.reset_stats(); app.live.trace = True")
        self.say("device", self.device, "log", self.log, "tempo", self.original_tempo)

        # 1. Discovery by name
        browse = dns_sd(["-B", "_oscjson._tcp", "local."])
        resolve = dns_sd(["-L", self.device, "_oscjson._tcp", "local."])
        A = self.client("bench-A")
        frames_a = record_frames(A)
        changes_a = record_changes(A)
        t0 = time.perf_counter()
        A.start()
        connected = A.wait_connected(20)
        host, port = A.session.host, A.session.port
        self.measures["discovery_to_connected_s"] = time.perf_counter() - t0
        self.verdict("discovered by name", connected and self.device in browse and f":{port}" in resolve,
                     [f"OscQueryClient(device={self.device!r}) connected to {host}:{port} in "
                      f"{self.measures['discovery_to_connected_s']:.2f} s, no address given",
                      "dns-sd -B: " + " | ".join(line for line in browse.splitlines() if self.device in line),
                      "dns-sd -L: " + " | ".join(line for line in resolve.splitlines() if "reached" in line)])
        if not connected:
            return
        others = [c for c in self.peers(host, port)["CLIENTS"] if c.get("NAME") != "bench-A"]
        self.measures["other_clients_at_start"] = others
        if others:
            self.say("other clients connected to the device:", others)

        # 2. The address space is readable
        status_tree, tree = http_json(host, port, "/")
        _, info = http_json(host, port, "/?HOST_INFO")
        status_value, value = http_json(host, port, TEMPO + "?VALUE")
        node = tree or {}
        for name in TEMPO.strip("/").split("/"):
            node = node.get("CONTENTS", {}).get(name, {})
        spec = A.parameters.get(TEMPO)
        live_tempo = self.live("result = song.tempo")
        ok = (status_tree == 200 and node.get("TYPE") == "f" and node.get("ACCESS") == 3
              and spec is not None and spec.style == "Float" and status_value == 200
              and abs(value["VALUE"][0] - live_tempo) < 1e-3)
        self.verdict("address space readable", ok,
                     [f"GET / -> {status_tree} {json.dumps(tree)}",
                      f"GET /?HOST_INFO -> {json.dumps(info)}",
                      f"GET /tempo?VALUE -> {status_value} {json.dumps(value)}; song.tempo read in Live: {live_tempo}",
                      f"client parameters: {TEMPO} {spec.style if spec else None} range "
                      f"{spec.mins if spec else None}..{spec.maxs if spec else None}"])

        # 3. LISTEN /tempo, then a write changes the tempo in Live
        listening = [c for c in self.peers(host, port)["CLIENTS"] if c.get("NAME") == "bench-A"]
        target = f32(round(live_tempo + 1.5, 2) if live_tempo < 900 else 120.5)
        A.set(TEMPO, target)
        deadline = time.monotonic() + 3
        after = None
        while time.monotonic() < deadline:
            after = self.live("result = song.tempo")
            if abs(after - target) < 1e-4:
                break
            time.sleep(0.05)
        trace = [line for line in tail.ours() if f"write {TEMPO} {target:g}" in line]
        self.verdict("LISTEN /tempo then a write changes the tempo in Live",
                     bool(listening) and TEMPO in listening[0].get("LISTEN", []) and abs(after - target) < 1e-4
                     and bool(trace),
                     [f"?PEERS bench-A LISTEN {listening[0].get('LISTEN') if listening else None}",
                      f"A.set({TEMPO}, {target}) -> song.tempo read in Live: {after}"] + trace[-1:])

        # 4 and 5. A second listening client gets every change; a client without LISTEN gets nothing
        B = self.client("bench-B")
        changes_b = record_changes(B)
        C = self.client("bench-C-silent", SilentClient)
        frames_c = record_frames(C)
        changes_c = record_changes(C)
        B.start()
        C.start()
        if not (B.wait_connected(20) and C.wait_connected(20)):
            self.verdict("second listening client receives every change", False, "B or C did not connect")
            return
        time.sleep(0.5)
        mark, mark_c = len(changes_b), len(changes_c)    # C's first value comes from reading the tree
        frames_c.clear()
        sent = []
        base = 100.0 if target > 200 else target + 10
        for i in range(20):
            v = f32(base + i * 0.25)
            sent.append(("A", v))
            A.set(TEMPO, v)
            time.sleep(0.1)
        for i in range(5):
            v = round(base - 5 - i * 0.5, 2)
            sent.append(("Live", f32(v)))
            self.live(f"song.tempo = {v}")
            time.sleep(0.2)
        time.sleep(1.0)
        got_b = [v for _, v in changes_b[mark:]]
        expected = [v for _, v in sent]
        missing = [v for v in expected if not any(abs(v - g) < 1e-4 for g in got_b)]
        from_live = [v for who, v in sent if who == "Live"]
        got_a_live = [v for v in from_live if any(abs(v - g) < 1e-4 for _, g in changes_a)]
        self.verdict("second listening client receives every change", not missing and got_b == expected,
                     [f"{len(expected)} changes: 20 written by A at 10 Hz, 5 made in Live (song.tempo = x on Live's thread)",
                      f"B received {len(got_b)} values, in order: {got_b == expected}; missing: {missing}",
                      f"A received the {len(got_a_live)}/{len(from_live)} changes made in Live"])
        peers = self.peers(host, port)["CLIENTS"]
        silent = [c for c in peers if c.get("NAME") == "bench-C-silent"]
        self.verdict("client without LISTEN receives nothing",
                     not frames_c and not changes_c[mark_c:] and C.session.stats["received"] == 0 and bool(silent)
                     and silent[0].get("LISTEN") == [],
                     [f"C (no LISTEN) connected; ?PEERS: {silent}",
                      f"C received {len(frames_c)} binary frames, {C.session.stats['received']} values, "
                      f"{len(changes_c[mark_c:])} changes (after the value read with the tree at connection), during the {len(expected)} changes B received"])

        # 6. The Live listener follows the count of listening clients
        criterion = "Log.txt: tempo listener added on the first LISTEN, removed on the last IGNORE or disconnection"
        D = self.client("bench-D-tempo", SilentClient)
        D.start()
        if not D.wait_connected(20):
            self.verdict(criterion, False, "D did not connect")
            return
        clients = {"A": A, "B": B, "D": D}
        steps = []
        for what, who, command, expect, held in LISTENER_STEPS:
            client = clients[who]
            before = len(tail.ours())
            if command == "close":
                client.close()
            else:
                for address in STEP_ADDRESSES[who]:
                    send_text(client, (listen if command == "LISTEN" else ignore)(address))
            time.sleep(0.6)
            holds = None
            if held is not None:
                deadline = time.monotonic() + 10
                while True:
                    holds = self.live("result = sorted(app.live.listeners) + sorted(app.live.polled)")
                    if holds == held or time.monotonic() > deadline:
                        break
                    time.sleep(0.1)
            ours = tail.ours()[before:]
            lines = tempo_listener_lines(ours)
            summed = [line.split(livectl.PREFIX, 1)[-1].split(" ", 1)[0] for line in ours
                      if "not listed one by one" in line]
            steps.append((what, as_expected(expect, lines) and (held is None or holds == held), lines,
                          (f"; summed up in Log.txt: {' + '.join(summed)} listener changes" if summed else "")
                          + (f"; Live then holds {holds}" if held is not None else "")))
        state = self.live("result = sorted(app.live.listeners)")
        first = [line for line in tail.ours() if f"listener added {TEMPO}" in line][:1]
        self.verdict(criterion,
                     all(ok for _, ok, _, _ in steps) and bool(first) and state == [] and not [c for c in others if TEMPO in c.get("LISTEN", [])],
                     first + [f"{what}: {'as expected' if ok else 'NOT as expected'}: {lines or 'no listener line'}{more}"
                              for what, ok, lines, more in steps] + [f"Live listeners left: {state}"])

        # 7. Latency, and echo while dragging
        A = self.client("bench-A2")
        frames_a = record_frames(A)
        B = self.client("bench-B2")
        changes_b = record_changes(B)
        A.start()
        B.start()
        A.wait_connected(20)
        B.wait_connected(20)
        time.sleep(0.5)
        self.live("app.reset_stats(); app.live.trace = False")
        sends = []
        for i in range(200):
            v = f32(110.0 + i * 0.25)
            sends.append((time.perf_counter(), v))
            A.set(TEMPO, v)
            time.sleep(0.05)
        time.sleep(1.0)
        stats = self.live("result = app.stats()")
        relay = []
        for t, v in sends:
            got = [tb for tb, vb in changes_b if abs(vb - v) < 1e-4 and tb >= t]
            if got:
                relay.append(got[0] - t)
        echo = []
        for t, v in sends:
            got = [tf for tf, values in frames_a if tf >= t and any(abs(x[0] - v) < 1e-4 for x in values)]
            if got:
                echo.append(got[0] - t)
        self.measures["writes_at_20_hz"] = {
            "live_side": stats["write_latency"], "live_tick_period": stats["live_tick_period"],
            "server_tick_interval": stats["server_tick_interval"], "counts": stats["live"],
            "server": stats["server"],
            "client_A_send_to_B_receive_ms": summary(relay), "client_A_send_to_own_echo_ms": summary(echo)}
        self.verdict("latency from reception to tempo change measured",
                     stats["write_latency"]["reception_to_applied"] is not None,
                     [f"reception to song.tempo set (ms): {fmt(stats['write_latency']['reception_to_applied'])}",
                      f"  reception to forwarded (server tick): {fmt(stats['write_latency']['reception_to_forwarded'])}",
                      f"  forwarded to dequeued (Live tick): {fmt(stats['write_latency']['forwarded_to_dequeued'])}",
                      f"  dequeued to applied (setter): {fmt(stats['write_latency']['dequeued_to_applied'])}",
                      f"A send to B receive (ms): {fmt(summary(relay))}",
                      f"A send to A's echo through Live (ms): {fmt(summary(echo))}",
                      f"Live tick period (ms): {fmt(stats['live_tick_period'])}",
                      f"server tick interval (ms): {fmt(stats['server_tick_interval'])}"])

        # dragging: 60 Hz for 5 s
        self.live("app.reset_stats()")
        mark_a, mark_b = len(frames_a), len(changes_b)
        history = []
        for i in range(300):
            v = f32(100.0 + i * 0.05)
            history.append((time.perf_counter(), v))
            A.set(TEMPO, v)
            time.sleep(1 / 60)
        time.sleep(1.0)
        last = history[-1][1]
        final = self.live("result = song.tempo")
        echoes = [(t, x[0]) for t, values in frames_a[mark_a:] for x in values]
        late = 0
        for t, x in echoes:
            sent_before = [v for ts, v in history if ts <= t]
            if sent_before and abs(x - sent_before[-1]) > 1e-4:
                late += 1
        b_values = [v for _, v in changes_b[mark_b:]]
        backwards = sum(1 for p, q in zip(b_values, b_values[1:]) if q < p)
        stats = self.live("result = app.stats()")
        self.measures["drag_60_hz"] = {"writes": len(history), "frames_to_A": len(echoes), "late_to_A": late,
                                       "A_session": dict(A.session.stats),
                                       "B_values": len(b_values), "B_backwards": backwards,
                                       "final_in_live": final, "last_sent": last, "stats": stats}
        self.say(f"drag 60 Hz: A sent {len(history)}, received {len(echoes)} values back, {late} of them older "
                 f"than its last write, {A.session.stats['echoes']} dropped by A as echoes of its own writes; B received {len(b_values)} values, {backwards} going backwards; "
                 f"Live ends at {final} (last sent {last}); Live coalesced {stats['live']['coalesced']}, "
                 f"server dropped {stats['server']['stale']} stale values from Live")

        # 8. No freeze, no exception
        for c in self.clients:
            self.note_endpoint(c)
        problems, left_out = problem_lines(tail.ours(), self.own_endpoints)
        whole = self.live("result = app.stats()")
        tick_max = whole["live_tick_period"]["max"] if whole["live_tick_period"] else None
        self.verdict("no freeze and no exception", not problems and tick_max is not None and tick_max < 300,
                     [f"error lines from LiveOSCQuery in Log.txt during the bench: {len(problems)}"] + problems[:10]
                     + [f"left out, a WebSocket of this bench's own clients lost without a closing frame (1006): "
                        f"{len(left_out)}"] + left_out[:5]
                     + [f"Live tick period during the drag (ms): {fmt(whole['live_tick_period'])}",
                        f"our work per Live tick (ms): {fmt(whole['live_tick_duration'])}",
                        f"server tick interval (ms): {fmt(whole['server_tick_interval'])}"])
        for c in self.clients:
            c.close()

    def save(self):
        os.makedirs(os.path.join(ROOT, "bench", "out"), exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = os.path.join(ROOT, "bench", "out", f"phase1-{self.device}-{stamp}.json")
        with open(path, "w") as f:
            json.dump({"device": self.device, "criteria": self.criteria, "measures": self.measures}, f, indent=2,
                      default=str)
        self.say("results:", path)


def summary(samples):
    if not samples:
        return None
    s = sorted(samples)
    pick = lambda q: s[min(len(s) - 1, int(q * len(s)))] * 1000  # noqa: E731
    return {"n": len(s), "min": s[0] * 1000, "mean": sum(s) / len(s) * 1000, "p50": pick(0.5),
            "p95": pick(0.95), "p99": pick(0.99), "max": s[-1] * 1000}


def fmt(s):
    if not s:
        return "none"
    return (f"n={s['n']} min {s['min']:.1f} p50 {s['p50']:.1f} mean {s['mean']:.1f} p95 {s['p95']:.1f} "
            f"p99 {s['p99']:.1f} max {s['max']:.1f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--device", default="LiveOSCQuery")
    parser.add_argument("--dir", default=ROOT, help="the app's folder for .command (tools/live.py --dir)")
    parser.add_argument("--log", help="Live's Log.txt")
    bench = Bench(parser.parse_args())
    try:
        bench.run()
    finally:
        for c in bench.clients:
            c.close()
        if getattr(bench, "original_tempo", None) is not None:
            bench.live(f"song.tempo = {bench.original_tempo!r}; app.live.trace = False")
            bench.say("tempo set back to", bench.original_tempo)
        bench.save()
    print()
    for key, c in bench.criteria.items():
        print(f"{c['status'].upper():11} {key}")
    return 0 if bench.criteria and all(c["status"] == "proven" for c in bench.criteria.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
