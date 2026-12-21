#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Phase 2 acceptance bench (docs/DESIGN.md), from prism-oscquery's Python client.

    .venv/bin/python bench/phase2.py properties [--prefix /tracks/0]   every written and every listened property
    .venv/bin/python bench/phase2.py structure                        a track created and deleted through the address space
    .venv/bin/python bench/phase2.py load [--tracks 64 --devices 8]   the load set, built through the address space

Clients follow the device by its mDNS name. Live's state is read on Live's
thread through tools/live.py exec, never through the server. Results go to
bench/out/phase2-<check>-<time>.json.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "bench"))
import live as livectl  # noqa: E402

livectl.vendor_paths()

from prism_oscquery.net import OscQueryClient  # noqa: E402
from clientwatch import Watch  # noqa: E402

DEVICE = "LiveOSCQuery"
STAMP = ""      # of this run's files in bench/out, set by main()
STRING = "LOSCQ"


def say(*text):
    print(f"[{time.strftime('%H:%M:%S')}] " + " ".join(str(t) for t in text), flush=True)


def ex(code, timeout=60):
    answer = livectl.execute(code, ROOT, timeout)
    if not answer.get("ok"):
        raise RuntimeError(f"exec failed: {answer.get('error')}")
    return answer["result"]


def http(port, target, timeout=120):
    start = time.perf_counter()
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{target}", timeout=timeout) as r:
        body = r.read()
    return r.status, body, time.perf_counter() - start


def leaves_of(node, out=None):
    out = {} if out is None else out
    if "CONTENTS" in node:
        for child in node["CONTENTS"].values():
            leaves_of(child, out)
    else:
        out[node["FULL_PATH"]] = node
    return out


class Recorder:
    """A core client that keeps every value and every text command it receives."""

    def __init__(self, name, timeout=None, log=None):
        self.client = OscQueryClient(device=DEVICE, name=name)
        if timeout is not None:
            self.client.session.timeout = timeout   # the core's 5 s per step is shorter than reading a large tree
        # with `log`, what the client does while it connects, to that file as it goes (bench/clientwatch.py)
        self.watch = Watch(self.client, log) if log else None
        self.changes, self.texts = [], []
        self.client.on_change(lambda a, v: self.changes.append((time.perf_counter(), a, v)))
        original = self.client.session.on_ws_text

        def text(data, now):
            self.texts.append((time.perf_counter(), data))
            return original(data, now)
        self.client.session.on_ws_text = text

    def start(self, timeout=60):
        self.client.start()
        return self.client.wait_connected(timeout)

    def where(self):
        """What the client was at: its state, where it was told the device is,
        its counters, and its last lines."""
        return self.watch.summary() if self.watch else {"state": self.client.session.state}

    def close(self):
        self.client.close()
        if self.watch:
            self.watch.close()


def new_value(leaf, current):
    kind, rng = leaf["TYPE"], leaf.get("RANGE")
    if kind in ("T", "F"):
        return not current
    if kind == "s":
        return STRING if current != STRING else STRING + "2"
    if kind == "i":
        return current + 1
    if kind == "f":
        if rng and "MIN" in rng[0]:
            lo, hi = rng[0]["MIN"], rng[0]["MAX"]
            target = lo + (hi - lo) * 0.37
            return target if abs(target - current) > 1e-6 else lo + (hi - lo) * 0.61
        return current + 0.25
    return None


def same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        return abs(float(a) - float(b)) < 1e-4 * max(1.0, abs(float(b)))
    return a == b


def properties(a):
    """Every writable property changes Live; every listened property reports back."""
    port = 7120
    status, body, seconds = http(port, "/")
    tree = leaves_of(json.loads(body))
    import re
    match = re.compile(a.match) if a.match else None
    scope = {k: v for k, v in tree.items() if k.startswith(a.prefix) and k not in a.skip
             and (match is None or match.search(k))}
    writable = {k: v for k, v in scope.items() if v.get("ACCESS") == 3 and "VALUE" in v}
    say(f"tree: {len(tree)} leaves, {len(scope)} under {a.prefix}, {len(writable)} writable; GET / in {seconds:.2f} s")
    tail = livectl.LogTail(livectl.live_log())
    ex("app.live.trace = False")
    A = Recorder("bench2-A")
    if not A.start():
        raise SystemExit("A did not connect")
    time.sleep(1.0)
    observable = set(ex("result = [a for a, p in app.model.props.items() if p.observable]"))
    results = {}
    items = sorted(writable.items())
    for i in range(0, len(items), a.batch):
        chunk = items[i:i + a.batch]
        before = ex(f"result = {{a: list(app.model.props[a].get()) for a in {[k for k, _ in chunk]!r} if a in app.model.props}}")
        targets = {}
        for address, leaf in chunk:
            if address not in before:
                continue
            target = new_value(leaf, before[address][0])
            if target is not None:
                targets[address] = target
                A.client.set(address, target)
        time.sleep(a.wait)
        after = ex(f"result = {{a: list(app.model.props[a].get()) for a in {list(targets)!r} if a in app.model.props}}")
        # the listener path: Live's thread sets the original value back; A must receive it
        mark = len(A.changes)
        ex("for a, v in %r.items():\n    p = app.model.props.get(a)\n    try:\n        p.set(v)\n    except Exception:\n        pass" %
           {k: before[k] for k in targets})
        time.sleep(a.wait)
        back, heard_all = {}, {}
        for _, address, values in A.changes[mark:]:
            back[address] = values
            heard_all.setdefault(address, []).append(values[0])
        restored = ex(f"result = {{a: list(app.model.props[a].get()) for a in {list(targets)!r} if a in app.model.props}}")
        for address, target in targets.items():
            b, f = before[address][0], after.get(address, [None])[0]
            if f is None:
                outcome = "gone"
            elif same(f, target):
                outcome = "changed as written"
            elif not same(f, b):
                outcome = "changed, Live adjusted the value"
            else:
                outcome = "unchanged"
            heard = None
            if same(restored.get(address, [None])[0], b) and not same(f, b):
                heard = address in back and same(back[address][0], b)
            results[address] = {"before": b, "written": target, "after": f, "write": outcome,
                                "observable": address in observable, "reported_back": heard,
                                "received_after_restore": heard_all.get(address, [])[-6:]}
        say(f"{min(i + a.batch, len(items))}/{len(items)} written")
    retry(A, results, scope, a)
    failures = [line for line in tail.ours() if "failed" in line]
    A.close()
    counts = {}
    for r in results.values():
        counts[r["write"]] = counts.get(r["write"], 0) + 1
    listened = [r for r in results.values() if r["reported_back"] is not None]
    heard = [r for r in listened if r["reported_back"]]
    by_kind = {"observable": [r for r in listened if r["observable"]], "polled": [r for r in listened if not r["observable"]]}
    summary = {"writable": len(results), "write_outcomes": counts,
               "listened_checked": len(listened), "reported_back": len(heard),
               "reported_back_observable": sum(1 for r in by_kind["observable"] if r["reported_back"]),
               "observable_checked": len(by_kind["observable"]),
               "reported_back_polled": sum(1 for r in by_kind["polled"] if r["reported_back"]),
               "polled_checked": len(by_kind["polled"]),
               "not_reported": sorted(k for k, r in results.items() if r["reported_back"] is False),
               "unchanged": sorted(k for k, r in results.items() if r["write"] == "unchanged"),
               "failures_in_log": failures[:200]}
    say(json.dumps({k: v for k, v in summary.items() if k not in ("failures_in_log",)}, indent=1)[:4000])
    return {"summary": summary, "results": results}


def alternatives(address, leaf, before):
    """Other values to try, one property at a time, for a write Live did not take."""
    kind, name = leaf["TYPE"], address.rsplit("/", 1)[1]
    if kind == "s" and name.startswith("current_"):
        sibling = address.rsplit("/", 1)[0]
        listed = name[len("current_"):] + "s"
        names = ex(f"p = app.model.nodes['{sibling}'].obj\nresult = [str(n) for n in getattr(p, {listed!r}, [])]")
        return [n for n in names if n != before][:2]
    if kind == "i":
        return [before - 1, 0, 1, before + 2]
    if kind == "f":
        return [before - 0.25, before * 0.5, 1.0]
    if kind in ("T", "F"):
        return [not before]     # alone this time: arm and solo are exclusive between tracks
    return []


def retry(A, results, scope, a):
    for address, r in sorted(results.items()):
        if r["write"] != "unchanged":
            continue
        for target in alternatives(address, scope[address], r["before"]):
            A.client.set(address, target)
            time.sleep(0.35)
            after = ex(f"result = list(app.model.props['{address}'].get())")[0]
            if not same(after, r["before"]):
                mark = len(A.changes)
                ex(f"try:\n    app.model.props['{address}'].set([{r['before']!r}])\nexcept Exception:\n    pass")
                time.sleep(0.35)
                back = [v for _, x, v in A.changes[mark:] if x == address]
                now = ex(f"result = list(app.model.props['{address}'].get())")[0]
                r.update({"written": target, "after": after, "retried": True,
                          "write": "changed as written" if same(after, target) else "changed, Live adjusted the value",
                          # None: Live refused the value back, so nothing changed to report
                          "reported_back": (bool(back) and same(back[-1][0], now)) if same(now, r["before"]) else None})
                break
        else:
            r["retried"] = True


def structure(a):
    """A track created through the address space appears with all its content
    (PATH_ADDED), and disappears when deleted (PATH_REMOVED)."""
    port = 7120
    A = Recorder("bench2-structure")
    if not A.start():
        raise SystemExit("A did not connect")
    time.sleep(1.0)
    # Live adds the track after the selected track: the last one is selected, so that the new track
    # comes at the end and its deletion leaves no other track renamed into its path
    ex("song.view.selected_track = song.tracks[-1]")
    before = ex("result = [t._live_ptr for t in song.tracks]")
    mark = len(A.texts)
    A.client.pulse("/live/create_midi_track")
    wait_for(lambda: ex("result = len(song.tracks)") > len(before), 20)
    # Live adds the track after the selected track: found by identity
    n = ex(f"result = [i for i, t in enumerate(song.tracks) if t._live_ptr not in {before!r}][0]")
    path = f"/live/tracks/{n}"
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and not any(path + "/" in a_ for a_ in A.client.parameters):
        time.sleep(0.1)
    time.sleep(1.0)
    created = [t for _, t in A.texts[mark:]]
    in_live = ex(f"result = [len(song.tracks), song.tracks[{n}].name]")
    _, body, _ = http(port, path)
    server_leaves = leaves_of(json.loads(body))
    client_leaves = [p for p in A.client.parameters if p.startswith(path + "/")]
    model = ex(f"result = len([p for p in app.model.props if p.startswith('{path}/')]) + len([f for f in app.model.funcs if f.startswith('{path}/')])")
    say(f"created: Live has {in_live}; texts {created}; server {len(server_leaves)} leaves under {path}, "
        f"model {model}, client {len(client_leaves)}")
    mark = len(A.texts)
    A.client.set("/live/delete_track", n)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and any(p.startswith(path + "/") for p in A.client.parameters):
        time.sleep(0.1)
    time.sleep(1.0)
    deleted = [t for _, t in A.texts[mark:]]
    after = ex("result = len(song.tracks)")
    left = [p for p in A.client.parameters if p.startswith(path + "/")]
    status = http_status(port, path)
    A.close()
    say(f"deleted: Live has {after} tracks; texts {deleted}; client leaves left {len(left)}; GET {path} -> {status}")
    renamed = renames(port)
    return {"created_texts": created, "live_after_create": in_live, "server_leaves": len(server_leaves),
            "model_leaves": model, "client_leaves": len(client_leaves), "deleted_texts": deleted,
            "live_after_delete": after, "client_leaves_left": len(left), "get_after_delete": status,
            "renames": renamed}


def renames(port):
    """A raw WebSocket client LISTENs to /tracks/1/mute and nothing else, and
    never reads the tree again. Duplicating track 0 moves track 1 to
    /tracks/2: the server must say PATH_RENAMED and keep sending that track's
    mute, now at /tracks/2/mute, to that client (l. 164, 165)."""
    import asyncio
    from websockets.asyncio.client import connect
    from prism_oscquery.osc import decode_packet
    from prism_oscquery.protocol import listen

    async def run():
        texts, frames = [], []
        async with connect(f"ws://127.0.0.1:{port}/", compression=None, max_size=None) as ws:
            async def reader():
                async for m in ws:
                    if isinstance(m, str):
                        texts.append(m)
                    else:
                        frames.extend((x.address, tuple(x.args)) for x in decode_packet(bytes(m)))
            task = asyncio.create_task(reader())
            await ws.send(listen("/live/tracks/1/mute"))
            await asyncio.sleep(0.5)
            moved = ex("result = song.tracks[1]._live_ptr")    # by identity: Live renumbers default names
            ex("song.duplicate_track(0)")
            await asyncio.sleep(1.5)
            at = ex(f"result = [t._live_ptr for t in song.tracks].index({moved!r})")
            before = ex(f"result = song.tracks[{at}].mute")
            ex(f"song.tracks[{at}].mute = {not before}")
            await asyncio.sleep(0.8)
            ex(f"song.tracks[{at}].mute = {before}")
            await asyncio.sleep(0.8)
            ex("song.delete_track(1)")
            await asyncio.sleep(1.5)
            task.cancel()
        return {"moved_track": moved, "now_at": at, "texts": texts, "frames": frames}
    out = asyncio.run(run())
    say(f"renames: {out['moved_track']!r} moved to /tracks/{out['now_at']}; texts {out['texts'][:6]}; "
        f"values received {out['frames']}")
    return out


def http_status(port, target):
    try:
        return http(port, target)[0]
    except urllib.error.HTTPError as e:
        return e.code


def live_process():
    out = subprocess.run(["ps", "-o", "rss=,%cpu=", "-p", pid()], capture_output=True, text=True).stdout.split()
    return {"rss_mb": int(out[0]) / 1024, "cpu_percent": float(out[1])} if out else None


def pid():
    return subprocess.run(["pgrep", "-f", "Ableton Live 12 Suite.app/Contents/MacOS/Live"],
                          capture_output=True, text=True).stdout.split()[0]


def cpu_over(seconds):
    """Live's CPU time over `seconds`, as a percentage of one core."""
    def cputime():
        t = subprocess.run(["ps", "-o", "time=", "-p", pid()], capture_output=True, text=True).stdout.strip()
        parts = [float(x) for x in t.replace("-", ":").split(":")]
        total = 0.0
        for x in parts:
            total = total * 60 + x
        return total
    a = cputime()
    time.sleep(seconds)
    return (cputime() - a) / seconds * 100


class Udp:
    """Writes over OSC/UDP to the device's OSC port, with the core's encoder:
    the builder needs no tree, and reads none at each structure change."""

    def __init__(self, port=7121):
        import socket
        from prism_oscquery.osc import encode_message
        self.encode, self.port = encode_message, port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(self, address, *args):
        tags = "".join("s" if isinstance(x, str) else "i" if isinstance(x, int) else "f" for x in args) or "I"
        from prism_oscquery.osc import IMPULSE
        self.sock.sendto(self.encode(address, list(args) or [IMPULSE], tags), ("127.0.0.1", self.port))


def load(a):
    """The load set, built through the address space: one MIDI track with
    `devices` devices, duplicated to `tracks` tracks. Then the time to read the
    full tree and the cost of the listeners."""
    port = 7120
    out = {}
    W = Udp()
    before = ex("result = [t._live_ptr for t in song.tracks]")
    out["tracks_before"] = len(before)
    # the addresses are under /live since 0.1.0's branch, at the root before (0.5.3's runs)
    P = "/live" if ex("result = '/live/create_midi_track' in app.model.funcs") else ""
    out["prefix"] = P
    idle = {"live": live_process(), "cpu_percent_10s": cpu_over(10)}
    ex("app._timer.stop()")
    idle["cpu_percent_10s_without_pump"] = cpu_over(10)
    ex("app._timer.start()")
    out["idle_before"] = idle
    say(f"idle: Live CPU {idle['cpu_percent_10s']:.0f}% with the pump, {idle['cpu_percent_10s_without_pump']:.0f}% without")
    start = time.perf_counter()
    W.send(f"{P}/create_midi_track")      # Live inserts it after the selected track: found by identity
    wait_for(lambda: ex("result = len(song.tracks)") > len(before), 30)
    first = ex(f"result = [i for i, t in enumerate(song.tracks) if t._live_ptr not in {before!r}][0]")
    path = f"{P}/tracks/{first}"
    wait_for(lambda: ex(f"result = '{path}/insert_device' in app.model.funcs"), 30)
    names = ["Wavetable", "Auto Filter", "EQ Eight", "Compressor", "Chorus-Ensemble", "Delay", "Reverb", "Utility",
             "Saturator", "Phaser-Flanger"][:a.devices]
    for name in names:
        W.send(f"{path}/insert_device", name)
        time.sleep(0.4)
    wait_for(lambda: ex(f"result = len(song.tracks[{first}].devices)") >= len(names), 30)
    for i in range(a.tracks - 1):
        W.send(f"{P}/duplicate_track", first + i)      # the last copy: the next lands right after it
        wait_for(lambda: ex("result = len(song.tracks)") >= len(before) + i + 2, 60)
    wait_for(lambda: ex("result = len(song.tracks)") >= len(before) + a.tracks, 600)
    out["build_s"] = time.perf_counter() - start
    time.sleep(3)
    created = ex(f"result = [t._live_ptr for t in song.tracks if t._live_ptr not in {before!r}]")
    devices = ex(f"result = [len(t.devices) for t in song.tracks if t._live_ptr in {created!r}]")
    out["built"] = {"tracks": len(devices), "devices_per_track": sorted(set(devices))}
    stats = ex("result = app.stats()")
    out["tree"] = stats["tree"]
    out["server_leaves"] = stats["server_leaves"]
    say(f"built {len(devices)} tracks of {set(devices)} devices in {out['build_s']:.1f} s; "
        f"tree {stats['tree']['containers']} containers, {stats['server_leaves']} leaves")
    ex("app.reset_stats()")
    status, body, seconds = http(port, "/", timeout=600)
    s = ex("result = app.stats()")
    out["read_full_tree"] = {"status": status, "seconds": seconds, "bytes": len(body),
                             "leaves": len(leaves_of(json.loads(body))), "live_reads": s["reads"],
                             "live_tick_period": s["live_tick_period"], "pump_duration": s["pump_duration"]}
    say(f"GET / : {status}, {len(body) / 1e6:.1f} MB, {seconds:.2f} s; Live reads {s['reads'][-1:] if s['reads'] else None}")
    status, body, seconds = http(port, "/", timeout=600)
    out["read_full_tree_again"] = {"seconds": seconds}
    if a.raw_listener:
        out["listeners"] = raw_listener(port, sorted(leaves_of(json.loads(body))))
        out["listeners_removed_s"] = out["listeners"].pop("removed_s")
        cleanup(a, W, out, before, created, P)
        return out
    # listeners: a client that listens to every leaf, as the core's client does
    ex("app.reset_stats()")
    unheard = {"live": live_process(), "cpu_percent_10s": cpu_over(10)}
    client_log = os.path.join(ROOT, "bench", "out", f"phase2-load-{STAMP}-client.log")
    L = Recorder("bench2-listener", timeout=a.client_timeout, log=client_log)
    out["client_log"] = client_log
    say(f"the listening client's lines: {client_log}")
    start = time.perf_counter()
    ok = L.start(timeout=a.connect_wait)
    connected = time.perf_counter() - start
    if ok:
        wait_for(lambda: ex("result = app.stats()['live_listeners']") >= 0.95 * ex("result = len([p for p in app.model.props.values() if p.observable])"), 600)
    listening = time.perf_counter() - start
    time.sleep(2)
    ex("app.reset_stats()")
    during = {"live": live_process(), "cpu_percent_10s": cpu_over(10)}
    s = ex("result = app.stats()")
    out["listeners"] = {"client_connected": ok, "connect_s": connected, "all_listened_s": listening,
                        "live_listeners": s["live_listeners"], "polled": s["polled"],
                        "listened_addresses": s["listened_addresses"], "listener_add": s["listener_add"],
                        "before": unheard, "during": during, "live_tick_period": s["live_tick_period"],
                        "live_tick_duration": s["live_tick_duration"], "pump_duration": s["pump_duration"],
                        "server_tick_interval": s["server_tick_interval"]}
    if not ok:
        # 2026-12-18, on 0.6.2: never connected in 600 s, and nothing said why
        w = out["listeners"]["client"] = L.where()
        out["failed"] = f"the listening client did not connect in {connected:.0f} s"
        say(f"FAILED: {out['failed']}: state {w['state']}, device at {w['host']}:{w['port']}, "
            f"attempt {w['attempt']}, {w['counts']}; the last: {w['last'][-1] if w['last'] else None}")
    say(f"listening to everything: {s['live_listeners']} Live listeners, {s['polled']} polled; connect "
        f"{connected:.1f} s, all listened {listening:.1f} s; CPU {unheard['cpu_percent_10s']:.0f}% -> "
        f"{during['cpu_percent_10s']:.0f}%, RSS {unheard['live']['rss_mb']:.0f} -> {during['live']['rss_mb']:.0f} MB")
    # playing: values that move by themselves
    ex("song.start_playing()")
    time.sleep(1)
    ex("app.reset_stats()")
    mark = len(L.changes)
    playing = {"cpu_percent_10s": cpu_over(10)}
    s = ex("result = app.stats()")
    playing.update({"values_received_10s": len(L.changes) - mark, "live_tick_period": s["live_tick_period"],
                    "pump_duration": s["pump_duration"], "server_tick_interval": s["server_tick_interval"]})
    ex("song.stop_playing()")
    out["listeners_while_playing"] = playing
    say(f"playing with everything listened: CPU {playing['cpu_percent_10s']:.0f}%, {playing['values_received_10s']} values in 10 s")
    start = time.perf_counter()
    L.close()
    wait_for(lambda: ex("result = app.stats()['live_listeners']") == 0, 600)
    out["listeners_removed_s"] = time.perf_counter() - start
    cleanup(a, W, out, before, created, P)
    return out


def cleanup(a, W, out, before, created, P="/live"):
    if not a.keep:
        start = time.perf_counter()
        for i in range(len(created)):
            index = ex(f"result = max(i for i, t in enumerate(song.tracks) if t._live_ptr in {created!r})")
            W.send(f"{P}/delete_track", index)
            ok = wait_for(lambda: ex("result = len(song.tracks)") <= len(before) + len(created) - 1 - i, 60)
            if not ok:
                say(f"cleanup: track {index} not deleted in 60 s; Live has {ex('result = len(song.tracks)')} tracks")
        out["cleanup_s"] = time.perf_counter() - start
        out["tracks_left_are_the_old_ones"] = ex("result = [t._live_ptr for t in song.tracks]") == before


def raw_listener(port, addresses, chunk=2000):
    """A raw WebSocket client that sends LISTEN for every leaf, `chunk` at a
    time: prism-oscquery's client queues them all at once and closes its own
    connection past 65,536 frames waiting (MAX_QUEUED)."""
    import asyncio
    from websockets.asyncio.client import connect
    from prism_oscquery.protocol import listen
    observable = ex("result = len([p for p in app.model.props.values() if p.observable])")
    polled_props = ex("result = len([p for p in app.model.props.values() if not p.observable])")
    out = {"leaves": len(addresses), "observable_properties": observable, "polled_properties": polled_props}

    async def run():
        frames = [0]
        ex("app.reset_stats()")
        out["before"] = {"live": live_process(), "cpu_percent_10s": cpu_over(10)}
        async with connect(f"ws://127.0.0.1:{port}/", compression=None, max_size=None, ping_interval=None) as ws:
            async def reader():
                async for m in ws:
                    if not isinstance(m, str):
                        frames[0] += 1
            task = asyncio.create_task(reader())
            start = time.perf_counter()
            for i in range(0, len(addresses), chunk):
                for address in addresses[i:i + chunk]:
                    await ws.send(listen(address))
                await asyncio.sleep(0.01)
            out["sent_s"] = time.perf_counter() - start
            loop = asyncio.get_running_loop()
            while time.perf_counter() - start < 600:
                s = await loop.run_in_executor(None, ex, "result = [app.stats()['live_listeners'], app.stats()['polled'], app.stats()['listened_addresses']]")
                if s[0] + s[1] >= 0.99 * (observable + polled_props):
                    break
                await asyncio.sleep(0.5)
            out["all_listened_s"] = time.perf_counter() - start
            out["live_listeners"], out["polled"], out["listened_addresses"] = s
            await asyncio.sleep(2)
            await loop.run_in_executor(None, ex, "app.reset_stats()")
            out["during"] = {"live": await loop.run_in_executor(None, live_process),
                             "cpu_percent_10s": await loop.run_in_executor(None, cpu_over, 10)}
            st = await loop.run_in_executor(None, ex, "result = app.stats()")
            for k in ("live_tick_period", "live_tick_duration", "pump_duration", "server_tick_interval", "poll_cycle",
                      "listener_add"):
                out[k] = st[k]
            await loop.run_in_executor(None, ex, "song.start_playing()")
            await asyncio.sleep(1)
            await loop.run_in_executor(None, ex, "app.reset_stats()")
            mark = frames[0]
            cpu = await loop.run_in_executor(None, cpu_over, 10)
            st = await loop.run_in_executor(None, ex, "result = app.stats()")
            out["playing"] = {"cpu_percent_10s": cpu, "frames_received_10s": frames[0] - mark,
                              "live_tick_period": st["live_tick_period"], "pump_duration": st["pump_duration"],
                              "server_tick_interval": st["server_tick_interval"]}
            await loop.run_in_executor(None, ex, "song.stop_playing()")
            task.cancel()
        start = time.perf_counter()
        while time.perf_counter() - start < 600:
            n = ex("result = app.stats()['live_listeners'] + app.stats()['polled']")
            if n == 0:
                break
            await asyncio.sleep(0.25)
        out["removed_s"] = time.perf_counter() - start
    asyncio.run(run())
    say(f"raw listener: {out['live_listeners']} Live listeners, {out['polled']} polled, for {len(addresses)} leaves; "
        f"sent in {out['sent_s']:.1f} s, all listened in {out['all_listened_s']:.1f} s; CPU {out['before']['cpu_percent_10s']:.0f}% "
        f"-> {out['during']['cpu_percent_10s']:.0f}% idle, {out['playing']['cpu_percent_10s']:.0f}% playing "
        f"({out['playing']['frames_received_10s']} frames in 10 s); removed in {out['removed_s']:.1f} s")
    return out


def wait_for(condition, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if condition():
                return True
        except Exception:
            pass
        time.sleep(0.25)
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("check", choices=("properties", "structure", "load"))
    parser.add_argument("--prefix", default="/live/")
    parser.add_argument("--skip", nargs="*", default=[])
    parser.add_argument("--match", help="a regular expression the addresses must contain")
    parser.add_argument("--batch", type=int, default=40)
    parser.add_argument("--wait", type=float, default=2.0)
    parser.add_argument("--tracks", type=int, default=64)
    parser.add_argument("--devices", type=int, default=8)
    parser.add_argument("--pace", type=float, default=0.3)
    parser.add_argument("--keep", action="store_true", help="keep the load set")
    parser.add_argument("--raw-listener", action="store_true",
                        help="listen to everything with a raw WebSocket client sending LISTEN in chunks")
    parser.add_argument("--client-timeout", type=float, default=None,
                        help="seconds per step of the listening client (the core's default: 5)")
    parser.add_argument("--connect-wait", type=float, default=600.0,
                        help="seconds the listening client is given to connect")
    a = parser.parse_args()
    global STAMP
    STAMP = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    os.makedirs(os.path.join(ROOT, "bench", "out"), exist_ok=True)
    result = {"properties": properties, "structure": structure, "load": load}[a.check](a)
    path = os.path.join(ROOT, "bench", "out", f"phase2-{a.check}-{STAMP}.json")
    with open(path, "w") as f:
        json.dump(result, f, indent=1, default=str)
    say("results:", path)
    if result.get("failed"):
        say("FAILED:", result["failed"])
        sys.exit(2)


if __name__ == "__main__":
    main()
