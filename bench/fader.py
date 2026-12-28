# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A continuous gesture on track 1's volume and pan, measured in Live.

    python3 bench/fader.py --dir "<the script's folder in Live>" [--runs 3] [--out results.json]

For each address (/tracks/1/volume, /live/tracks/0/mixer_device/volume/value,
/tracks/1/pan, /live/tracks/0/mixer_device/panning/value) and each source:

  client  a WebSocket client writes 60 values a second for 5 s;
  live    the value moves in Live, 60 times a second for 5 s, set through
          Live's API by a Live.Base.Timer (not a hand on the fader).

Meanwhile another WebSocket client listens (LISTEN) and a UDP subscriber
listens (/oscquery/listen). The client that writes listens to its address
too, as a fader does: a value it receives back that is not the last it sent
is counted as old. A value listener put on the parameter through
`exec` stamps when Live holds each value, with time.monotonic(): on macOS it
is the same clock in Live's Python and here, which the run checks. Nothing in
the app is changed: the listener and the timer are added for the run and
taken away after it.

For each case: the delay from the write to Live (client only), from the
write to each listener's reception, p50 and p95, and the values received a
second. The app's own counts of the run come along: writes applied and
coalesced, Live ticks, pump calls, server ticks.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import statistics
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import live  # noqa: E402

live.vendor_paths()
from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402
from websockets.sync.client import connect  # noqa: E402

HOST = "127.0.0.1"
WS = f"ws://{HOST}:7120"
OSC_PORT = 7121
RATE = 60
SECONDS = 5.0
N = int(RATE * SECONDS)

# address, parameter, what Live's record is compared with, values written by a client, raw values set in Live
CASES = [
    ("/tracks/1/volume", "volume", "display_value", (-30.0, -6.0), (0.40, 0.80)),
    ("/live/tracks/0/mixer_device/volume/value", "volume", "value", (0.40, 0.80), (0.40, 0.80)),
    ("/tracks/1/pan", "panning", "value", (-0.6, 0.6), (-0.6, 0.6)),
    ("/live/tracks/0/mixer_device/panning/value", "panning", "value", (-0.6, 0.6), (-0.6, 0.6)),
]

SETUP = """
import time
p = getattr(song.tracks[0].mixer_device, {param!r})
rec = []
def cb():
    rec.append((time.monotonic(), p.value, p.display_value))
p.add_value_listener(cb)
app._fader = {{"p": p, "rec": rec, "cb": cb, "timer": None, "start": p.value,
              "coalesced": app.live.counts.get("coalesced", 0), "writes": app.live.counts.get("writes", 0),
              "server": dict(app.server.stats)}}
app.reset_stats()
result = time.monotonic()
"""

MOVE = """
import time
f = app._fader
p = f["p"]
vals = {vals!r}
state = {{"i": 0}}
def step():
    try:
        i = state["i"]
        if i < len(vals):
            p.value = vals[i]
            state["i"] = i + 1
    except Exception:
        state["i"] = len(vals)
t = Live.Base.Timer(callback=step, interval={interval}, repeat=True)
f["timer"] = t
t.start()
result = time.monotonic()
"""

TEARDOWN = """
import statistics
f = app._fader
if f["timer"] is not None:
    f["timer"].stop()
f["p"].remove_value_listener(f["cb"])
f["p"].value = f["start"]
iv = list(app.server.intervals)
tp = list(app.tick_periods)
lat = list(app.live.latencies)
result = {{"rec": f["rec"],
           "coalesced": app.live.counts.get("coalesced", 0) - f["coalesced"],
           "writes": app.live.counts.get("writes", 0) - f["writes"],
           "pump_calls": len(app.pump_durations),
           "live_ticks": len(tp),
           "live_tick_p50_ms": statistics.median(tp) * 1000 if tp else None,
           "server_ticks": len(iv),
           "server_tick_p50_ms": statistics.median(iv) * 1000 if iv else None,
           "server_tick_p95_ms": sorted(iv)[int(len(iv) * 0.95)] * 1000 if iv else None,
           "server": {{k: v - f["server"].get(k, 0) for k, v in app.server.stats.items()}},
           "latencies": lat}}
del app._fader
"""


def ramp(lo, hi, n=N):
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


def pct(values, q):
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def nearest(refs, value, tol):
    """refs: (time, key) sorted by key; the time of the key nearest to value, None past tol."""
    lo, hi = 0, len(refs)
    while lo < hi:
        mid = (lo + hi) // 2
        if refs[mid][1] < value:
            lo = mid + 1
        else:
            hi = mid
    best = None
    for j in (lo - 1, lo):
        if 0 <= j < len(refs) and (best is None or abs(refs[j][1] - value) < abs(best[1] - value)):
            best = refs[j]
    if best is None or abs(best[1] - value) > tol:
        return None
    return best[0]


class Listener(threading.Thread):
    """Receptions of one address, over a WebSocket (LISTEN) or UDP (/oscquery/listen)."""

    def __init__(self, address, kind):
        super().__init__(daemon=True)
        self.address, self.kind = address, kind
        self.got = []                       # (time.monotonic(), value)
        self.ready = threading.Event()
        self.stop = threading.Event()

    def run(self):
        if self.kind == "ws":
            with connect(WS, max_size=None) as ws:
                ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": self.address}))
                self.ready.set()
                while not self.stop.is_set():
                    try:
                        frame = ws.recv(timeout=0.2)
                    except TimeoutError:
                        continue
                    now = time.monotonic()
                    if isinstance(frame, str):
                        continue
                    for m in decode_packet(frame):
                        if m.address == self.address and m.args:
                            self.got.append((now, float(m.args[0])))
                ws.send(json.dumps({"COMMAND": "IGNORE", "DATA": self.address}))
        else:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind((HOST, 0))
            s.settimeout(0.2)
            port = s.getsockname()[1]
            s.sendto(encode_message("/oscquery/listen", [self.address, port]), (HOST, OSC_PORT))
            self.ready.set()
            while not self.stop.is_set():
                try:
                    data = s.recv(65536)
                except socket.timeout:
                    continue
                now = time.monotonic()
                for m in decode_packet(data):
                    if m.address == self.address and m.args:
                        self.got.append((now, float(m.args[0])))
            s.sendto(encode_message("/oscquery/ignore", [self.address, port]), (HOST, OSC_PORT))
            s.close()


def ex(folder, code, timeout=10.0):
    answer = live.execute(code, folder=folder, timeout=timeout)
    if not answer.get("ok"):
        raise RuntimeError(answer.get("error"))
    return answer["result"]


def clock_check(folder):
    before = time.monotonic()
    there = ex(folder, "import time\nresult = time.monotonic()")
    after = time.monotonic()
    return {"before": before, "live": there, "after": after, "same_clock": before <= there <= after}


def one(folder, case, source):
    address, param, key, written, moved = case
    ex(folder, SETUP.format(param=param))
    listeners = [Listener(address, "ws"), Listener(address, "udp")]
    for each in listeners:
        each.start()
        each.ready.wait(5)
    time.sleep(1.0)                         # the value held, sent at once, arrives before the gesture
    start_mark = time.monotonic()
    sent = []
    if source == "client":
        values = ramp(*written)
        with connect(WS, max_size=None) as ws:
            # the writer listens to its address too, as a fader does: what it receives back is kept
            ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": address}))
            heard, done = [], threading.Event()

            def hear():
                while not done.is_set():
                    try:
                        frame = ws.recv(timeout=0.2)
                    except TimeoutError:
                        continue
                    except Exception:
                        return
                    now = time.monotonic()
                    if isinstance(frame, str):
                        continue
                    for m in decode_packet(frame):
                        if m.address == address and m.args:
                            heard.append((now, float(m.args[0])))
            hearing = threading.Thread(target=hear, daemon=True)
            hearing.start()
            time.sleep(0.5)                 # the value held, sent at once on LISTEN, out of the way
            heard.clear()
            t0 = time.monotonic()
            for i, v in enumerate(values):
                target = t0 + i / RATE
                while True:
                    left = target - time.monotonic()
                    if left <= 0:
                        break
                    time.sleep(min(left, 0.002))
                now = time.monotonic()
                ws.send(encode_message(address, [float(v)]))
                sent.append((now, v))
            time.sleep(1.5)
            done.set()
            hearing.join(1)
    else:
        ex(folder, MOVE.format(vals=ramp(*moved), interval=int(1000 / RATE)))
        time.sleep(SECONDS + 2.0)
    for each in listeners:
        each.stop.set()
    for each in listeners:
        each.join(3)
    out = ex(folder, TEARDOWN.format(), timeout=15)
    rec = [r for r in out["rec"] if r[0] >= start_mark]
    idx = 2 if key == "display_value" else 1
    result = {"address": address, "source": source, "sent": len(sent), "live_values": len(rec)}
    if source == "client":
        step = abs(written[1] - written[0]) / (N - 1)
        refs = sorted(sent, key=lambda r: r[1])
        span = sent[-1][0] - sent[0][0]
        to_live = []
        for t, *vals in rec:
            ts = nearest(refs, vals[idx - 1], step / 2)
            if ts is not None:
                to_live.append(t - ts)
        result["to_live_ms"] = [x * 1000 for x in to_live]
        first = sent[0][0]
        # a value the writer receives back is old when it is not the last it sent before receiving it
        old = 0
        for t, v in heard:
            before = [s for s in sent if s[0] <= t]
            if not before or abs(before[-1][1] - v) > step / 2:
                old += 1
        result["writer"] = {"received": len(heard), "old": old, "values": heard}
    else:
        step = abs(moved[1] - moved[0]) / (N - 1)
        refs = sorted(((t, vals[idx - 1]) for t, *vals in rec), key=lambda r: r[1])
        if key == "display_value":     # a dB step: the smallest gap between keys, roughly
            keys = sorted(k for _, k in refs)
            gaps = [b - a for a, b in zip(keys, keys[1:]) if b > a]
            step = min(gaps) if gaps else 0.01
        span = (rec[-1][0] - rec[0][0]) if len(rec) > 1 else SECONDS
        first = rec[0][0] if rec else start_mark
    result["live_rate"] = (len(rec) - 1) / span if len(rec) > 1 and span > 0 else None
    for each in listeners:
        got = [g for g in each.got if g[0] >= first]
        delays = []
        for t, v in got:
            ts = nearest(refs, v, step / 2 + 1e-6)
            if ts is not None:
                delays.append(t - ts)
        result[each.kind] = {"received": len(got), "matched": len(delays),
                             "rate": len(got) / span if span > 0 else None,
                             "delay_ms": [d * 1000 for d in delays],
                             "times": [g[0] - first for g in got]}
    result["app"] = {k: v for k, v in out.items() if k not in ("rec", "latencies")}
    lat = out["latencies"]
    result["app"]["arrived_to_applied_ms"] = [(p - a) * 1000 for a, f, d, p in lat]
    result["app"]["forwarded_to_dequeued_ms"] = [(d - f) * 1000 for a, f, d, p in lat]
    result["live_times"] = [r[0] - first for r in rec]
    result["first"] = first
    result["live_records"] = rec
    result["sent_times"] = [s[0] - first for s in sent]
    return result


def summary(results):
    rows = []
    for r in results:
        row = {"address": r["address"], "source": r["source"], "sent": r["sent"],
               "live_values": r["live_values"], "live_rate": r["live_rate"]}
        if "to_live_ms" in r:
            row["to_live_p50"] = pct(r["to_live_ms"], 0.5)
            row["to_live_p95"] = pct(r["to_live_ms"], 0.95)
        for kind in ("ws", "udp"):
            d = r[kind]["delay_ms"]
            row[f"{kind}_p50"] = pct(d, 0.5)
            row[f"{kind}_p95"] = pct(d, 0.95)
            row[f"{kind}_rate"] = r[kind]["rate"]
            row[f"{kind}_matched"] = f"{r[kind]['matched']}/{r[kind]['received']}"
        if "writer" in r:
            row["writer_received"] = r["writer"]["received"]
            row["writer_old"] = r["writer"]["old"]
        a = r["app"]
        row.update({k: a[k] for k in ("writes", "coalesced", "pump_calls", "live_ticks", "server_ticks",
                                      "server_tick_p50_ms", "server_tick_p95_ms")})
        row.update({f"server_{k}": a["server"].get(k) for k in ("forwarded", "stale", "passed_on", "corrections")})
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", required=True, help="the script's folder in Live")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--only", help="a substring of the addresses to measure")
    parser.add_argument("--source", choices=("client", "live"), help="one source only")
    parser.add_argument("--out", default="fader.json")
    args = parser.parse_args()
    clock = clock_check(args.dir)
    print("clock", json.dumps(clock))
    results = []
    for run in range(args.runs):
        for case in CASES:
            if args.only and args.only not in case[0]:
                continue
            for source in ("client", "live"):
                if args.source and source != args.source:
                    continue
                r = one(args.dir, case, source)
                r["run"] = run
                results.append(r)
                s = summary([r])[0]
                print(json.dumps({k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items()}))
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"clock": clock, "results": results}, f)


if __name__ == "__main__":
    main()
