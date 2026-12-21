#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Phase 3 bench (docs/DESIGN.md, hardening).

    .venv/bin/python bench/phase3.py echo                 drag /tempo at 60 Hz; a write of 1200
    .venv/bin/python bench/phase3.py functions            return-only functions are 404; descriptions
    .venv/bin/python bench/phase3.py build [--tracks 64 --devices 8]   build the load set and keep it
    .venv/bin/python bench/phase3.py delete               delete the load set built by `build`
    .venv/bin/python bench/phase3.py tree [--label L]     full tree: bytes, seconds, Live's tick meanwhile
    .venv/bin/python bench/phase3.py memory --ops reload,listen,read,build   three cycles each
    .venv/bin/python bench/phase3.py polling              delay of a polled property
    .venv/bin/python bench/phase3.py listeners            no listener left after IGNORE, disconnection, reload
    .venv/bin/python bench/phase3.py connections          how long the server keeps a connection gone silent
    .venv/bin/python bench/phase3.py network [--simulate] the device after a change of network

Live's state is read on Live's thread through tools/live.py exec. Results go
to bench/out/phase3-<check>-<time>.json. The clients connect to this machine
by loopback, except where the check is about discovery.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import os
import re
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phase2 as p2  # noqa: E402
from phase2 import ROOT, Udp, ex, http, leaves_of, say, wait_for  # noqa: E402

from prism_oscquery.net import OscQueryClient  # noqa: E402
from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402
from prism_oscquery.protocol import ignore, listen  # noqa: E402
from websockets.asyncio.client import connect  # noqa: E402

PORT = 7120
LOADSET = os.path.join(ROOT, "bench", "out", "loadset.json")
DEVICES = ["Wavetable", "Auto Filter", "EQ Eight", "Compressor", "Chorus-Ensemble", "Delay", "Reverb", "Utility",
           "Saturator", "Phaser-Flanger"]


def f32(x):
    return struct.unpack(">f", struct.pack(">f", x))[0]


def summary(samples, scale=1000.0):
    if not samples:
        return None
    s = sorted(samples)
    pick = lambda q: s[min(len(s) - 1, int(q * len(s)))] * scale  # noqa: E731
    return {"n": len(s), "min": s[0] * scale, "p50": pick(0.5), "p95": pick(0.95), "p99": pick(0.99),
            "max": s[-1] * scale, "mean": sum(s) / len(s) * scale}


def fmt(s):
    if not s:
        return "none"
    return f"n={s['n']} p50 {s['p50']:.1f} p95 {s['p95']:.1f} p99 {s['p99']:.1f} max {s['max']:.1f}"


# -- echo ----------------------------------------------------------------------

TEMPO = "/live/tempo"


class Raw:
    """A raw WebSocket client: what it sends and every value it receives, timed."""

    def __init__(self):
        self.received = []          # (time, address, values)
        self.texts = []

    async def __aenter__(self):
        self.ws = await connect(f"ws://127.0.0.1:{PORT}/", compression=None, max_size=None, ping_interval=None)
        self.task = asyncio.create_task(self._read())
        return self

    async def __aexit__(self, *exc):
        self.task.cancel()
        await self.ws.close()

    async def _read(self):
        async for m in self.ws:
            now = time.time()
            if isinstance(m, str):
                self.texts.append((now, m))
            else:
                self.received += [(now, x.address, tuple(x.args)) for x in decode_packet(bytes(m))]

    async def listen(self, *addresses):
        for a in addresses:
            await self.ws.send(listen(a))

    async def write(self, address, value, tag="f"):
        await self.ws.send(encode_message(address, [value], tag))


def echo(a):
    out = {}
    original = ex("result = song.tempo")
    forwarded = lambda: ex("result = [app.server.stats['forwarded'], app.server.stats['stale'], app.server.stats['corrections'], app.live.counts['coalesced']]")  # noqa: E731

    # 1. the core's client, found by name, drags /tempo at 60 Hz while it listens; another one listens
    A = OscQueryClient(device=p2.DEVICE, name="bench3-A")
    B = OscQueryClient(device=p2.DEVICE, name="bench3-B")
    frames_a, changes_b = [], []
    inner = A.session.on_ws_binary

    def on_binary(data, now):
        try:
            frames_a.extend((time.perf_counter(), tuple(m.args)) for m in decode_packet(bytes(data)) if m.address == TEMPO)
        except Exception:
            pass
        return inner(data, now)
    A.session.on_ws_binary = on_binary
    # B: every value the server sends it, before the client keeps the last one of its own tick
    inner_b = B.session.on_ws_binary

    def on_binary_b(data, now):
        try:
            changes_b.extend((time.perf_counter(), m.args[0]) for m in decode_packet(bytes(data)) if m.address == TEMPO)
        except Exception:
            pass
        return inner_b(data, now)
    B.session.on_ws_binary = on_binary_b
    A.start()
    B.start()
    if not (A.wait_connected(30) and B.wait_connected(30)):
        raise SystemExit("clients did not connect")
    time.sleep(1.0)
    for rate, count in ((60, 300), (20, 100)):
        A.set(TEMPO, 100.0)
        time.sleep(1.0)
        before = forwarded()
        mark_a, mark_b = len(frames_a), len(changes_b)
        sent = []
        for i in range(count):
            v = f32(101.0 + i * 0.05)
            sent.append((time.perf_counter(), v))
            A.set(TEMPO, v)
            time.sleep(1 / rate)
        time.sleep(1.0)
        after = forwarded()
        back = frames_a[mark_a:]
        older = [x for t, x in back if x[0] != [v for ts, v in sent if ts <= t][-1]]
        got = [v for _, v in changes_b[mark_b:]]
        values = [v for _, v in sent]
        positions = [values.index(v) if v in values else -1 for v in got]
        in_order = all(p >= 0 for p in positions) and positions == sorted(set(positions))
        applied = after[0] - before[0]
        run = {"rate_hz": rate, "written": count, "received_by_writer": len(back), "older_than_last_write": len(older),
               "server_ticks_with_a_write": applied, "received_by_other": len(got),
               "other_received_every_change_of_the_server": len(got) == applied, "other_in_order": in_order,
               "other_last_is_the_last_written": bool(got) and got[-1] == values[-1],
               "live_ends_at": ex("result = song.tempo"), "last_written": values[-1],
               "stale_dropped": after[1] - before[1], "corrections": after[2] - before[2],
               "coalesced_by_live": after[3] - before[3]}
        out[f"drag_{rate}_hz"] = run
        say(f"drag at {rate} Hz: {run}")
    A.close()
    B.close()

    # 2. a write of 1200: 999 comes back to the writer
    async def bound():
        async with Raw() as w, Raw() as other:
            await w.listen(TEMPO)
            await other.listen(TEMPO)
            await asyncio.sleep(0.5)
            await w.write(TEMPO, 1200.0)
            await asyncio.sleep(1.0)
            loop = asyncio.get_running_loop()
            return {"written": 1200.0, "writer_received": [v for _, x, v in w.received if x == TEMPO],
                    "other_received": [v for _, x, v in other.received if x == TEMPO],
                    "live": await loop.run_in_executor(None, ex, "result = song.tempo")}
    out["write_1200"] = asyncio.run(bound())
    say(f"write of 1200: {out['write_1200']}")

    # 3. a refusal by Live: an int that Live does not take comes back as the value Live holds
    async def refusal():
        address = "/live/signature_denominator"
        async with Raw() as w:
            await w.listen(address)
            await asyncio.sleep(0.5)
            loop = asyncio.get_running_loop()
            held = await loop.run_in_executor(None, ex, "result = song.signature_denominator")
            await w.write(address, 5, "i")      # not a power of 2
            await asyncio.sleep(1.0)
            now = await loop.run_in_executor(None, ex, "result = song.signature_denominator")
            got = [v for _, x, v in w.received if x == address]
            await loop.run_in_executor(None, ex, f"song.signature_denominator = {held}")
            return {"address": address, "held": held, "written": 5, "live_after": now, "writer_received": got}
    out["write_live_adjusts"] = asyncio.run(refusal())
    say(f"write Live adjusts: {out['write_live_adjusts']}")
    ex(f"song.tempo = {original!r}")
    return out


# -- functions -----------------------------------------------------------------

def functions(a):
    """Return-only functions answer 404; every function with arguments has a
    description written in this project; no method carries a Live docstring."""
    sys.path.insert(0, ROOT)
    from app import descriptions
    with open(os.path.join(ROOT, "app", "lom_table.json"), encoding="utf-8") as f:
        table = json.load(f)["classes"]
    live_texts = set()
    for entry in table.values():
        for info in list(entry["functions"].values()) + list(entry["properties"].values()):
            for text in (info.get("doc"), info.get("signature")):
                if text and text.strip():
                    live_texts.add(text.strip())
                    live_texts.add(text.strip().split("\n")[0])
    # where the objects of each class are, from the model
    where = ex("""
first = {}
for path, node in app.model.nodes.items():
    first.setdefault(node.cls, path)
result = first""")
    gone, present = [], []
    for cls, names in sorted(descriptions.RETURN_ONLY.items()):
        base = where.get(cls)
        if base is None:
            gone.append({"class": cls, "status": "no object of this class in the set"})
            continue
        for name in sorted(names):
            status = p2.http_status(PORT, f"{base.rstrip('/')}/{name}")
            gone.append({"class": cls, "address": f"{base.rstrip('/')}/{name}", "status": status})
        present.append(cls)
    _, body, seconds = http(PORT, "/", timeout=600)
    leaves = leaves_of(json.loads(body))
    described = {k: v for k, v in leaves.items() if "DESCRIPTION" in v}
    with_arguments = {k: v for k, v in leaves.items() if v["ACCESS"] == 2 and v["TYPE"] != "I"}
    ours = set(descriptions.DESCRIPTIONS.values())
    out = {
        "return_only": gone,
        "return_only_all_404": all(g["status"] == 404 for g in gone if "address" in g),
        "classes_checked": present,
        "leaves": len(leaves),
        "functions": sum(1 for v in leaves.values() if v["ACCESS"] == 2),
        "functions_with_arguments": len(with_arguments),
        "distinct_function_names_with_arguments": sorted({k.rsplit("/", 1)[1] for k in with_arguments}),
        "functions_with_arguments_without_our_description": sorted(
            k for k, v in with_arguments.items() if v.get("DESCRIPTION") not in ours)[:20],
        "methods_with_a_description_that_is_not_ours": sorted(
            k for k, v in described.items() if v["DESCRIPTION"] not in ours)[:20],
        "methods_with_a_live_docstring": sorted(k for k, v in described.items() if v["DESCRIPTION"] in live_texts)[:20],
        "properties_with_a_description": sum(1 for v in described.values() if v["ACCESS"] != 2),
        "unpublished": ex("result = app.model.counts()['unpublished']"),
    }
    summary_ = {k: v for k, v in out.items() if k != "return_only"}
    say(json.dumps(summary_, indent=1))
    say("return-only:", [(g.get("address", g["class"]), g["status"]) for g in gone])
    return out


# -- a client that reads again at every PATH_CHANGED ----------------------------

class Rereader:
    """What Max's ossia client was seen doing: a WebSocket that listens to
    nothing and, at every PATH_CHANGED, a new HTTP connection that reads the
    changed path again. Counts the queries under way together, and the TCP
    connections the server holds, from lsof."""

    def __init__(self):
        import threading
        self.requests, self.in_flight, self.most_in_flight = [], 0, 0
        self.most_connections, self.changed = 0, 0
        self._stop = False
        self._thread = threading.Thread(target=lambda: asyncio.run(self._main()), daemon=True)
        self._watch = threading.Thread(target=self._count, daemon=True)

    def __enter__(self):
        self._thread.start()
        self._watch.start()
        time.sleep(1.0)
        return self

    def __exit__(self, *exc):
        deadline = time.time() + 60
        while self.in_flight and time.time() < deadline:
            time.sleep(0.2)
        self._stop = True
        self._thread.join(10)

    def _count(self):
        import subprocess
        server = p2.pid()
        while not self._stop:
            text = subprocess.run(["lsof", "-nP", "-a", "-p", server, f"-iTCP:{PORT}"],
                                  capture_output=True, text=True).stdout
            self.most_connections = max(self.most_connections, sum(1 for line in text.splitlines() if "->" in line))
            time.sleep(0.3)

    def _fetch(self, path):
        start = time.perf_counter()
        try:
            status, body, _ = http(PORT, path, timeout=30)
            result = (status, len(body))
        except Exception as e:
            result = (repr(e)[:80], 0)
        return path, time.perf_counter() - start, result

    async def _main(self):
        import concurrent.futures
        loop = asyncio.get_running_loop()
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=128)

        async def read(path):
            self.in_flight += 1
            self.most_in_flight = max(self.most_in_flight, self.in_flight)
            try:
                self.requests.append(await loop.run_in_executor(pool, self._fetch, path))
            finally:
                self.in_flight -= 1

        tasks = set()
        async with connect(f"ws://127.0.0.1:{PORT}/", compression=None, max_size=None, ping_interval=None) as ws:
            while not self._stop:
                try:
                    message = await asyncio.wait_for(ws.recv(), 0.3)
                except (TimeoutError, asyncio.TimeoutError):
                    continue
                if isinstance(message, str) and '"PATH_CHANGED"' in message:
                    self.changed += 1
                    task = asyncio.create_task(read(json.loads(message)["DATA"]))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)

    def report(self):
        ok = [r for r in self.requests if r[2][0] == 200]
        return {"path_changed_received": self.changed, "queries": len(self.requests), "answered_200": len(ok),
                "other_answers": sorted({str(r[2][0]) for r in self.requests if r[2][0] != 200}),
                "queries_under_way_at_most": self.most_in_flight,
                "tcp_connections_held_by_the_server_at_most": self.most_connections,
                "seconds_per_query": summary([r[1] for r in ok], 1.0),
                "bytes_at_most": max((r[2][1] for r in ok), default=0)}


# -- the load set --------------------------------------------------------------

def build(tracks=64, devices=8):
    """Build the load set through the address space, over OSC/UDP; the Live
    pointers of its tracks, kept in bench/out/loadset.json for delete()."""
    w = Udp()
    before = ex("result = [t._live_ptr for t in song.tracks]")
    start = time.perf_counter()
    w.send("/live/create_midi_track")
    wait_for(lambda: ex("result = len(song.tracks)") > len(before), 30)
    first = ex(f"result = [i for i, t in enumerate(song.tracks) if t._live_ptr not in {before!r}][0]")
    path = f"/live/tracks/{first}"
    wait_for(lambda: ex(f"result = '{path}/insert_device' in app.model.funcs"), 30)
    for name in DEVICES[:devices]:
        w.send(f"{path}/insert_device", name)
        time.sleep(0.4)
    wait_for(lambda: ex(f"result = len(song.tracks[{first}].devices)") >= devices, 30)
    for i in range(tracks - 1):
        w.send("/live/duplicate_track", first + i)
        wait_for(lambda: ex("result = len(song.tracks)") >= len(before) + i + 2, 60)
    seconds = time.perf_counter() - start
    time.sleep(2)
    created = ex(f"result = [t._live_ptr for t in song.tracks if t._live_ptr not in {before!r}]")
    os.makedirs(os.path.dirname(LOADSET), exist_ok=True)
    with open(LOADSET, "w") as f:
        json.dump({"before": before, "created": created}, f)
    counts = ex("result = [app.model.counts()['containers'], len(app.server.leaves)]")
    return {"tracks": len(created), "seconds": seconds, "containers": counts[0], "leaves": counts[1]}


def delete():
    with open(LOADSET) as f:
        saved = json.load(f)
    created, before = saved["created"], saved["before"]
    w = Udp()
    start = time.perf_counter()
    left = ex(f"result = len([t for t in song.tracks if t._live_ptr in {created!r}])")
    while left:
        index = ex(f"result = max(i for i, t in enumerate(song.tracks) if t._live_ptr in {created!r})")
        w.send("/live/delete_track", index)
        if not wait_for(lambda: ex(f"result = len([t for t in song.tracks if t._live_ptr in {created!r}])") < left, 60):
            raise SystemExit(f"track {index} not deleted")
        left -= 1
    os.remove(LOADSET)
    return {"seconds": time.perf_counter() - start,
            "left_are_the_old_ones": ex("result = [t._live_ptr for t in song.tracks]") == before}


# -- the full tree -------------------------------------------------------------

def tree(a):
    """The full tree, read `--repeat` times: bytes, seconds, and Live's tick
    and the server's meanwhile."""
    runs = []
    for i in range(a.repeat):
        ex("app.reset_stats()")
        time.sleep(1.0)
        status, body, seconds = http(PORT, "/", timeout=600)
        time.sleep(0.5)
        s = ex("result = app.stats()")
        doc = json.loads(body)
        leaves = leaves_of(doc)
        described = sum(len(v.get("DESCRIPTION", "")) for v in leaves.values())
        runs.append({"status": status, "bytes": len(body), "seconds": seconds, "leaves": len(leaves),
                     "description_bytes": described,
                     "leaves_with_description": sum(1 for v in leaves.values() if "DESCRIPTION" in v),
                     "live_tick_period": s["live_tick_period"], "server_tick_interval": s["server_tick_interval"],
                     "pump_duration": s["pump_duration"], "live_reads": s["reads"][-1:],
                     "read_timeouts": s["server"]["read_timeouts"]})
        r = runs[-1]
        say(f"GET / #{i + 1}: {status}, {r['bytes'] / 1e6:.1f} MB, {seconds:.2f} s, {r['leaves']} leaves, "
            f"{described / 1e6:.1f} MB of DESCRIPTION; Live tick ms {fmt(r['live_tick_period'])}; "
            f"server tick ms {fmt(r['server_tick_interval'])}; Live read {r['live_reads']}")
    return {"label": a.label, "runs": runs}


# -- memory --------------------------------------------------------------------

def memory_now(settle=3.0):
    """Live's resident memory, and what Python holds inside Live after a
    collection: allocated blocks, objects tracked by the collector, how many
    are frozen (gc.get_freeze_count(), 0 unless something froze them), the
    instances of this project's classes, and how long a full collection
    takes."""
    time.sleep(settle)
    # another client may be reading the tree: measured when no HTTP answer is under way
    wait_for(lambda: ex("result = app.server.answering == 0 and not app.live._reading"), 60)
    inside = ex("""
import gc, sys, collections, time
if app.server.answering or app.live._reading:
    raise RuntimeError('an HTTP answer is under way')
gc.collect()
start = time.perf_counter()
gc.collect()
full = time.perf_counter() - start
objects = gc.get_objects()
ours = collections.Counter(type(o).__name__ for o in objects
                           if (getattr(type(o), '__module__', '') or '').startswith(('LiveOSCQuery', 'prism_oscquery')))
# the app's measurement buffers fill up to a fixed size: their samples are counted apart
samples = sum(len(d) for d in (app.tick_periods, app.tick_durations, app.pump_durations, app.server.intervals))
samples += 5 * len(app.live.latencies) + 4 * len(app.live.read_times) + len(app.live.listen_times) + len(app.live.poll_cycles)
result = [sys.getallocatedblocks(), len(objects), dict(ours.most_common(12)), gc.get_freeze_count(), full * 1000,
          samples, app.server.stats['reads']]
del objects
""", timeout=120)
    time.sleep(1.0)
    return {"rss_mb": p2.live_process()["rss_mb"], "python_blocks": inside[0], "gc_objects": inside[1],
            "ours": inside[2], "frozen": inside[3], "full_collection_ms": inside[4],
            "python_blocks_without_samples": inside[0] - inside[5], "http_readings": inside[6]}


def _mb(number, unit):
    return float(number) * {"B": 1 / 1048576, "KB": 1 / 1024, "MB": 1, "GB": 1024}[unit]


def regions():
    """From `footprint`, in MB: Live's physical footprint (what Activity
    Monitor shows), the dirty memory of its malloc zones (Live's own objects
    and Python's larger ones) and of untagged VM_ALLOCATE regions, where
    Python keeps its small objects. Resident memory also counts freed pages
    the allocator keeps; the footprint does not."""
    import subprocess
    text = subprocess.run(["footprint", "-p", p2.pid()], capture_output=True, text=True).stdout
    out = {"malloc_dirty_mb": 0.0, "malloc_reclaimable_mb": 0.0}
    for line in text.splitlines():
        parts = line.split()
        if "Footprint:" in line:
            i = parts.index("Footprint:")
            out["footprint_mb"] = _mb(parts[i + 1], parts[i + 2])
        elif len(parts) >= 7 and parts[-1].startswith("MALLOC_"):
            out["malloc_dirty_mb"] += _mb(parts[0], parts[1])
            out["malloc_reclaimable_mb"] += _mb(parts[4], parts[5])     # freed, still resident
        elif line.rstrip().endswith("untagged (VM_ALLOCATE)"):
            out["python_arenas_mb"] = _mb(parts[0], parts[1])
    return out


def memory_quiet(settle=3.0):
    for _ in range(20):
        try:
            return dict(memory_now(settle), **regions())
        except RuntimeError:
            settle = 0.3
    raise SystemExit("the server never stopped answering")


async def listen_all(addresses, chunk=2000):
    """LISTEN on every leaf, wait until Live listens or polls them all, then
    IGNORE every leaf and wait until nothing is listened."""
    loop = asyncio.get_running_loop()
    want = await loop.run_in_executor(None, ex, "result = len(app.model.props)")
    async with connect(f"ws://127.0.0.1:{PORT}/", compression=None, max_size=None, ping_interval=None) as ws:
        async def drain():
            async for _ in ws:
                pass
        task = asyncio.create_task(drain())
        start = time.perf_counter()
        for command in (listen, ignore):
            for i in range(0, len(addresses), chunk):
                for address in addresses[i:i + chunk]:
                    await ws.send(command(address))
                await asyncio.sleep(0.01)
            target = want if command is listen else 0
            while time.perf_counter() - start < 900:
                n = await loop.run_in_executor(None, ex, "result = app.live.listening + app.live.polling")
                if (n >= 0.99 * target) if target else n == 0:
                    break
                await asyncio.sleep(0.5)
            if command is listen:
                listened = n
                await asyncio.sleep(2)
        task.cancel()
    return {"listened": listened, "left": n, "seconds": time.perf_counter() - start}


# -- connections a client leaves ---------------------------------------------------

def _open_connections(server_pid, port, local_port):
    """Whether the server still holds the TCP connection that comes from `local_port`, from lsof."""
    import subprocess
    text = subprocess.run(["lsof", "-nP", "-a", "-p", str(server_pid), f"-iTCP:{port}"],
                          capture_output=True, text=True).stdout
    return any(f":{local_port} " in line or line.rstrip().endswith(f":{local_port}") or f":{local_port} (" in line
               for line in text.splitlines())


def _held(server_pid, port, sock, limit):
    """Seconds until the server no longer holds the connection of `sock`, or None after `limit`."""
    local_port = sock.getsockname()[1]
    start = time.perf_counter()
    while time.perf_counter() - start < limit:
        if not _open_connections(server_pid, port, local_port):
            return time.perf_counter() - start
        time.sleep(0.2)
    return None


def connections(a):
    """What the server does with a connection whose client has gone silent,
    without closing: how long it keeps it. The client's sockets stay open
    and unread; the server's side is watched with lsof."""
    import base64
    import socket
    port, server_pid = a.port, a.pid or int(p2.pid())
    out = {}

    def connect():
        sock = socket.create_connection(("127.0.0.1", port))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
        return sock

    def request(sock, target, extra=""):
        sock.sendall(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{extra}\r\n".encode())

    def case(name, prepare, limit=60):
        sock = connect()
        start = time.perf_counter()
        note = prepare(sock)
        held = _held(server_pid, port, sock, limit)
        total = None if held is None else time.perf_counter() - start
        out[name] = {"closed_by_the_server_after_s": total, "note": note}
        say(f"{name}: the server closed it after "
            f"{'more than %d s' % limit if total is None else '%.1f s' % total}{' (' + note + ')' if note else ''}")
        sock.close()

    case("TCP connection opened, nothing sent", lambda sock: None)

    def answered(sock):
        request(sock, "/?HOST_INFO")
        data = b""
        while b"\r\n\r\n" not in data:
            data += sock.recv(65536)
        return f"answer of {len(data)} bytes read, socket left open"
    case("HTTP query answered and read, never closed", answered)

    def unread(sock):
        request(sock, "/")
        return "full tree asked, nothing read, socket left open"
    case("HTTP query for the full tree, answer never read", unread)

    def websocket(sock):
        key = base64.b64encode(os.urandom(16)).decode()
        request(sock, "/", f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                           "Sec-WebSocket-Version: 13\r\n")
        data = b""
        while b"\r\n\r\n" not in data:
            data += sock.recv(65536)
        return "WebSocket opened (" + data.split(b"\r\n")[0].decode() + "), then silent: no pong, nothing read"
    case("WebSocket opened, client silent", websocket)

    # a slow reader: the full tree read at about 1 MB/s
    sock = connect()
    start = time.perf_counter()
    request(sock, "/")
    got, length, header = 0, None, b""
    try:
        while True:
            data = sock.recv(131072)
            if not data:
                break
            if length is None:
                header += data
                if b"\r\n\r\n" in header:
                    head, _, rest = header.partition(b"\r\n\r\n")
                    length = int([line.split(b":")[1] for line in head.split(b"\r\n")
                                  if line.lower().startswith(b"content-length")][0])
                    got = len(rest)
            else:
                got += len(data)
            if length is not None and got >= length:
                break
            time.sleep(0.125)
    except OSError as e:
        out["slow_reader_error"] = repr(e)
    seconds = time.perf_counter() - start
    out["full tree read at about 1 MB/s"] = {"bytes_expected": length, "bytes_received": got, "seconds": seconds,
                                             "complete": length is not None and got >= length}
    say(f"full tree read at about 1 MB/s: {got} of {length} bytes in {seconds:.1f} s")
    sock.close()
    return out


# -- network change ----------------------------------------------------------------

class Watch:
    """Every half second: this machine's IPv4 addresses, the addresses the
    device is found at over mDNS (a browser of its own, with zeroconf), and
    whether its HTTP server answers on loopback and on each address."""

    def __init__(self):
        from zeroconf import ServiceBrowser, Zeroconf
        self.events, self.found = [], {}
        self.zc = Zeroconf()

        class Listener:
            def add_service(this, zc, kind, name):
                self._resolve(name)

            def update_service(this, zc, kind, name):
                self._resolve(name)

            def remove_service(this, zc, kind, name):
                if name.startswith(p2.DEVICE + "."):
                    self.found = {}
                    self.note("withdrawn")
        self.browser = ServiceBrowser(self.zc, "_oscjson._tcp.local.", Listener())

    def _resolve(self, name):
        if not name.startswith(p2.DEVICE + "."):
            return
        info = self.zc.get_service_info("_oscjson._tcp.local.", name, 3000)
        if info is not None:
            self.found = {a: info.port for a in info.parsed_addresses()}
            self.note("announced", sorted(self.found))

    def note(self, what, detail=None):
        self.events.append((time.time(), what, detail))

    @staticmethod
    def addresses():
        from prism_oscquery.net.announce import interfaces
        return sorted(a for ips in interfaces().values() for a in ips)

    @staticmethod
    def answers(host):
        try:
            return http(PORT, "/?HOST_INFO", timeout=2)[0] == 200 if host == "127.0.0.1" else \
                urllib_answers(host)
        except Exception:
            return False

    def close(self):
        self.zc.close()


def urllib_answers(host):
    import urllib.request
    with urllib.request.urlopen(f"http://{host}:{PORT}/?HOST_INFO", timeout=2) as r:
        return r.status == 200


def network(a):
    """With --simulate, the server is made to read other addresses once, in
    Live, and the bench measures the time until the device is announced
    again; the machine's network is not touched. Without it, the bench
    watches for --seconds while the network changes for real (Wi-Fi off and
    on, another network) and reports, for each change of this machine's
    addresses, when the device was found on the new ones, whether the server
    answered meanwhile, and what Log.txt received. Addresses are not written
    out: they are numbered in order of appearance."""
    import collections
    tail = p2.livectl.LogTail(p2.livectl.live_log())
    watch = Watch()
    names = {}

    def name(address):
        return names.setdefault(address, f"address {len(names) + 1}")

    out = {"changes": [], "loopback_failures": 0, "samples": 0}
    try:
        time.sleep(3)
        if a.simulate:
            runs = []
            for i in range(a.repeat):
                before = ex("result = app.server.stats['announced_again']")
                mark = len(tail.ours())
                start = time.time()
                # the core's announcer watches the interfaces itself since 0.5.0: the simulation
                # gives it one reading with an address that is not there, then the real ones back
                ex("""
announcer = app.server._announcer
real = announcer._interfaces
calls = [0]
def once():
    calls[0] += 1
    found = real()
    if calls[0] == 1:
        found = dict(found, simulated=['198.51.100.1'])
    if calls[0] >= 2:
        announcer._interfaces = real
    return found
announcer._seen = real()
announcer._interfaces = once
""")
                announced = None
                while time.time() - start < 20:
                    lines = [line for line in tail.ours()[mark:] if "announcement: announced" in line]
                    if lines:
                        announced = time.time() - start
                        break
                    time.sleep(0.05)
                time.sleep(4)               # the second reading, which goes back to the real addresses
                again = ex("result = app.server.stats['announced_again']") - before
                logged = [line[line.find("LiveOSCQuery: ") + 14:] for line in tail.ours()[mark:]
                          if "command " not in line]
                runs.append({"announced_after_s": announced, "announcements": again, "log_lines": len(logged),
                             "log": [re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "<address>", x) for x in logged]})
                say(f"simulated change {i + 1}: announced again after "
                    f"{'more than 20 s' if announced is None else '%.2f s' % announced}; {again} announcements "
                    f"(one for the change, one for the way back); {len(logged)} lines in Log.txt")
            out["simulated"] = runs
            out["found_by_mdns"] = bool(watch.found)
            return out
        last = watch.addresses()
        say(f"watching for {a.seconds:.0f} s: {len(last)} address(es) now; change the network")
        start = time.time()
        pending = []
        while time.time() - start < a.seconds:
            now_addresses = watch.addresses()
            out["samples"] += 1
            if not Watch.answers("127.0.0.1"):
                out["loopback_failures"] += 1
            if now_addresses != last:
                change = {"at_s": time.time() - start,
                          "from": [name(x) for x in last], "to": [name(x) for x in now_addresses],
                          "found_on_new_after_s": None, "answered_on_new": None}
                out["changes"].append(change)
                pending.append((time.time(), change, set(now_addresses) - set(last)))
                say(f"addresses changed: {change['from']} -> {change['to']}")
                last = now_addresses
            for t0, change, new in list(pending):
                if not new:
                    pending.remove((t0, change, new))
                    continue
                if set(watch.found) & new and change["found_on_new_after_s"] is None:
                    change["found_on_new_after_s"] = time.time() - t0
                    host = sorted(set(watch.found) & new)[0]
                    change["answered_on_new"] = Watch.answers(host)
                    say(f"found on {name(host)} after {change['found_on_new_after_s']:.2f} s; "
                        f"HTTP there: {change['answered_on_new']}")
                    pending.remove((t0, change, new))
            time.sleep(0.5)
        lines = [line[line.find("LiveOSCQuery: ") + 14:] for line in tail.ours() if "command " not in line]
        out["log_lines"] = len(lines)
        out["log_tracebacks"] = sum(line.count("Traceback") for line in lines)
        out["log"] = [re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "<address>", x) for x in lines][:200]
        say(f"{len(out['changes'])} change(s); loopback failed {out['loopback_failures']} of {out['samples']} times; "
            f"{len(lines)} lines in Log.txt, {out['log_tracebacks']} tracebacks")
        return out
    finally:
        watch.close()


# -- listeners left ------------------------------------------------------------

CAPTURE = """
values = [(n.obj, name, callback) for n in app.model.nodes.values() for name, callback in (n.listening or {}).items()]
structure = [(n.obj, name, callback) for n in app.model.nodes.values() for name, callback in (n.watchers or ())]
app.host._checked = (values, structure)
result = [len(values), len(structure)]
"""

ATTACHED = """
def attached(triples):
    still = unknown = 0
    for obj, name, callback in triples:
        try:
            still += bool(getattr(obj, name + '_has_listener')(callback))
        except Exception:
            unknown += 1
    return [still, unknown]
values, structure = app.host._checked
result = {'value_listeners_attached': attached(values), 'structure_listeners_attached': attached(structure),
          'value_listeners_of_this_app': app.live.listening, 'polled': app.live.polling,
          'structure_listeners_of_this_app': sum(len(n.watchers or ()) for n in app.model.nodes.values())}
"""


def listeners(a):
    """After LISTEN on every leaf then IGNORE of every leaf, after the last
    client disconnects, and after a reload: <property>_has_listener, asked of
    each Live object for each callback the script had added, must say no.
    The triples (object, property, callback) are taken on Live's thread while
    everything is listened, and kept on the control surface, which a reload
    does not replace. Structure listeners stay while the app runs."""
    out = {}
    _, body, _ = http(PORT, "/", timeout=600)
    addresses = sorted(leaves_of(json.loads(body)))
    del body

    async def listen_everything(ws, command=listen, chunk=2000):
        for i in range(0, len(addresses), chunk):
            for address in addresses[i:i + chunk]:
                await ws.send(command(address))
            await asyncio.sleep(0.01)

    async def settle(target):
        loop = asyncio.get_running_loop()
        start = time.perf_counter()
        while time.perf_counter() - start < 900:
            n = await loop.run_in_executor(None, ex, "result = app.live.listening + app.live.polling")
            if (n >= target) if target else n == 0:
                return n
            await asyncio.sleep(0.5)
        return n

    async def run(how):
        loop = asyncio.get_running_loop()
        want = await loop.run_in_executor(None, ex, "result = len(app.model.props)")
        ws = await connect(f"ws://127.0.0.1:{PORT}/", compression=None, max_size=None, ping_interval=None)

        async def drain():
            try:
                async for _ in ws:
                    pass
            except Exception:
                pass
        task = asyncio.create_task(drain())
        await listen_everything(ws)
        listened = await settle(0.99 * want)
        await asyncio.sleep(2)
        captured = await loop.run_in_executor(None, ex, CAPTURE)
        during = await loop.run_in_executor(None, ex, ATTACHED)
        if how == "ignore":
            await listen_everything(ws, ignore)
            await settle(0)
        elif how == "disconnect":
            await ws.close()
            await settle(0)
        elif how == "reload":
            ok, lines = await loop.run_in_executor(None, p2.livectl.reload)
            if not ok:
                raise SystemExit("\n".join(lines))
            await asyncio.sleep(3)
        after = await loop.run_in_executor(None, ex, ATTACHED)
        await loop.run_in_executor(None, ex, "app.host._checked = ([], [])")
        task.cancel()
        try:
            await ws.close()
        except Exception:
            pass
        return {"leaves": len(addresses), "listened_or_polled": listened, "value_listeners_added": captured[0],
                "structure_listeners": captured[1], "while_listened": during, "after": after}

    for how in ("ignore", "disconnect", "reload"):
        r = asyncio.run(run(how))
        out[how] = r
        say(f"{how}: {r['value_listeners_added']} value listeners added for {r['leaves']} leaves "
            f"({r['while_listened']['value_listeners_attached'][0]} attached while listened, "
            f"{r['while_listened']['polled']} properties polled); after: "
            f"{r['after']['value_listeners_attached'][0]} still attached "
            f"({r['after']['value_listeners_attached'][1]} could not be asked); structure listeners of that app: "
            f"{r['structure_listeners']} added, {r['after']['structure_listeners_attached'][0]} attached after; "
            f"the running app has {r['after']['value_listeners_of_this_app']} value listeners and "
            f"{r['after']['structure_listeners_of_this_app']} structure listeners")
        time.sleep(3)
    return out


def memory(a):
    out = {}
    for op in a.ops.split(","):
        cycles = [dict(memory_quiet(), cycle=0)]
        say(f"{op} start: {show(cycles[0])}")
        for i in range(a.cycles):
            start = time.perf_counter()
            detail = None
            if op == "reload":
                for _ in range(a.reloads):
                    ok, lines = p2.livectl.reload()
                    if not ok:
                        raise SystemExit("\n".join(lines))
                    time.sleep(3)           # the announcement, before the next close
            elif op == "listen":
                _, body, _ = http(PORT, "/", timeout=600)
                addresses = sorted(leaves_of(json.loads(body)))
                del body
                detail = asyncio.run(listen_all(addresses))
            elif op == "read":
                _, body, seconds = http(PORT, "/", timeout=600)
                detail = {"bytes": len(body), "seconds": seconds}
                del body
            elif op == "build":
                detail = {"build": build(a.tracks, a.devices)}
                detail["delete"] = delete()
            elif op == "live-build":       # the same tracks made and deleted on Live's thread, no address space
                detail = live_build(a.tracks, a.devices)
            seconds = time.perf_counter() - start
            m = dict(memory_quiet(), cycle=i + 1, seconds=seconds, detail=detail)
            cycles.append(m)
            say(f"{op} cycle {i + 1}: {show(m)} ({m['seconds']:.0f} s) {detail if op != 'build' else ''}")
        out[op] = cycles
    return out


def live_build(tracks, devices):
    """What build() and delete() make Live do, called on Live's thread."""
    before = ex("result = len(song.tracks)")
    ex(f"""
t = song.create_midi_track(-1)
for name in {DEVICES[:devices]!r}:
    t.insert_device(name)
""")
    for i in range(tracks - 1):
        ex(f"song.duplicate_track({before + i})")
    time.sleep(2)
    made = ex("result = len(song.tracks)") - before
    for i in range(made):
        ex(f"song.delete_track({before + made - 1 - i})")
    return {"made": made, "left": ex("result = len(song.tracks)") - before}


# -- polling -------------------------------------------------------------------

def polled_target():
    """A polled property (Live gives no listener for it) that can be set to
    two values on Live's thread: (address, value a, value b)."""
    return ex("""
result = None
for address, p in app.model.props.items():
    if p.observable or not p.settable or p.kind not in ('Toggle', 'Int'):
        continue
    try:
        before = p.get()[0]
        other = (not before) if p.kind == 'Toggle' else before + 1
        p.set([other])
        took = p.get()[0] == other
        p.set([before])
        if took and p.get()[0] == before:
            result = [address, before, other]
            break
    except Exception:
        pass
""")


def polling(a):
    """The delay between a change of a polled property in Live and its
    arrival at a listening client, with 1,000 polled properties listened and
    with all of them. The change is dated on Live's thread, the arrival by the
    client, on the same clock."""
    # a clip gives a polled property that can be set: its view's grid_is_triplet
    made = ex("""
slot = next((s for t in song.tracks if t.has_midi_input for s in t.clip_slots if not s.has_clip), None)
result = False
if not any(s.has_clip for t in song.tracks for s in t.clip_slots) and slot is not None:
    slot.create_clip(4.0)
    result = True""")
    time.sleep(1.5)
    target = polled_target()
    if target is None:
        raise SystemExit("no polled property can be set in this set")
    address, first, second = target
    polled = ex("result = [a for a, p in app.model.props.items() if not p.observable]")
    say(f"target {address} ({first!r} <-> {second!r}); {len(polled)} polled properties in the set")
    out = {"target": address, "polled_in_the_set": len(polled), "runs": {}}

    async def run(count, changes):
        others = [x for x in polled if x != address][:count - 1] + [address]
        loop = asyncio.get_running_loop()
        async with Raw() as c:
            for i in range(0, len(others), 2000):
                await c.listen(*others[i:i + 2000])
                await asyncio.sleep(0.01)
            start = time.perf_counter()
            while time.perf_counter() - start < 600:
                n = await loop.run_in_executor(None, ex, "result = app.live.polling")
                if n >= len(others):
                    break
                await asyncio.sleep(0.5)
            await asyncio.sleep(3 if count <= 1000 else 15)     # one round at least
            await loop.run_in_executor(None, ex, "app.reset_stats()")
            delays, value = [], second
            for i in range(changes):
                await asyncio.sleep(0.35 + 0.037 * (i % 9))     # not in phase with Live's tick
                mark = len(c.received)
                changed = await loop.run_in_executor(
                    None, ex, f"import time\np = app.model.props[{address!r}]\np.set([{value!r}])\nresult = time.time()")
                deadline = time.time() + (5 if count <= 1000 else 60)
                arrived = None
                while time.time() < deadline and arrived is None:
                    for t, x, v in c.received[mark:]:
                        if x == address and v[0] == value:
                            arrived = t
                            break
                    await asyncio.sleep(0.005)
                if arrived is not None:
                    delays.append(arrived - changed)
                value = first if value == second else second
            stats = await loop.run_in_executor(None, ex, "result = app.stats()")
            await loop.run_in_executor(None, ex, f"app.model.props[{address!r}].set([{first!r}])")
        return {"polled_listened": n, "changes": changes, "reported": len(delays), "delay_ms": summary(delays),
                "poll_cycle_ms": stats["poll_cycle"], "live_tick_period": stats["live_tick_period"],
                "live_tick_duration": stats["live_tick_duration"]}

    for label, count, changes in (("1000", 1000, a.changes), ("all", len(polled), max(10, a.changes // 4))):
        if label == "all" and len(polled) <= 1000:
            continue
        r = asyncio.run(run(count, changes))
        out["runs"][label] = r
        say(f"{label} polled properties listened ({r['polled_listened']}): {r['reported']}/{r['changes']} changes "
            f"reported, delay ms {fmt(r['delay_ms'])}; one round of polling ms {fmt(r['poll_cycle_ms'])}; "
            f"Live tick ms {fmt(r['live_tick_period'])}")
        time.sleep(3)
    if made:
        ex("for t in song.tracks:\n    for s in t.clip_slots:\n        if s.has_clip:\n            s.delete_clip()")
    return out


def show(m):
    more = ""
    if "footprint_mb" in m:
        more = (f"footprint {m['footprint_mb']:.0f} MB, Python arenas {m.get('python_arenas_mb', 0):.0f} MB, "
                f"malloc {m.get('malloc_dirty_mb', 0):.0f} MB in use and {m.get('malloc_reclaimable_mb', 0):.0f} MB "
                f"freed but resident, ")
    return (f"RSS {m['rss_mb']:.0f} MB, {more}{m['python_blocks_without_samples']:,} Python blocks, "
            f"{m['gc_objects']:,} tracked objects, {m['frozen']} frozen, full collection "
            f"{m['full_collection_ms']:.0f} ms, {m['http_readings']} readings asked so far, ours {m['ours']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("check", choices=("echo", "functions", "build", "delete", "tree", "memory", "polling",
                                          "listeners", "connections", "network"))
    parser.add_argument("--simulate", action="store_true",
                        help="network: make the server read other addresses once, without touching the network")
    parser.add_argument("--seconds", type=float, default=300, help="network: how long to watch")
    parser.add_argument("--reader", action="store_true",
                        help="build: with a client that reads the changed path again at every PATH_CHANGED")
    parser.add_argument("--port", type=int, default=PORT, help="connections: the device's HTTP port")
    parser.add_argument("--pid", type=int, default=0, help="connections: the server's process, Live's by default")
    parser.add_argument("--tracks", type=int, default=64)
    parser.add_argument("--devices", type=int, default=8)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--label", default="")
    parser.add_argument("--ops", default="reload,listen,read,build")
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--reloads", type=int, default=1, help="reloads per cycle")
    parser.add_argument("--changes", type=int, default=100, help="changes made for the polling delay")
    a = parser.parse_args()
    if a.check == "build" and a.reader:
        with Rereader() as reader:
            result = build(a.tracks, a.devices)
        result["rereading_client"] = reader.report()
        result["server"] = ex("result = [app.server.stats, app.live.counts['reads'], app.live.counts['reads_abandoned']]")
    elif a.check == "build":
        result = build(a.tracks, a.devices)
    elif a.check == "delete":
        result = delete()
    else:
        result = globals()[a.check](a)
    if a.check in ("build", "delete"):
        say(result)
    os.makedirs(os.path.join(ROOT, "bench", "out"), exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(ROOT, "bench", "out", f"phase3-{a.check}{'-' + a.label if a.label else ''}-{stamp}.json")
    with open(path, "w") as f:
        json.dump(result, f, indent=1, default=str)
    say("results:", path)


if __name__ == "__main__":
    main()
