# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Large tree bench: an OSCQuery device the size of a Live set, without Live.

The tree is that of libossia's large tree bench (tests/Network/
LargeTreeCommon.hpp): /tracks/<t> with 20 leaves, 8 devices of 4 leaves, each
with 48 parameters of 13 leaves, so 5,044 leaves and 402 containers per track.
The default, 68 tracks, is 342,992 leaves; --leaves sets the count, up to
368,280 and beyond (the last track is cut where the count is reached).

Scenarios, each a number of the defects found on a large device:

    build       the cost of declaring the tree: add_*() at growing sizes,
                the first publication, a republication after one change, the
                comparison of every value at each tick
    serialize   a host thread ticking every 100 ms, and the server's own tick,
                while a client reads the whole tree, --reads times
    slow        a client that reads the whole tree at --rate bytes per second
    mdns        whether the device is announced again after its interfaces
                change (a recording announcer: nothing goes on the network)
    connect     OscQueryClient following the device, for --duration seconds,
                with a step timeout of 5 s, then of --long-timeout seconds
    stall       a host thread ticking every 100 ms in the client's process: while
                the client reads the whole tree at its connection, while it reads
                /tracks again with the tree held (a change of the structure under
                /tracks: PATH_CHANGED /tracks), then while it
                stays connected for --stall-duration seconds, the server changing
                --churn values per second; every gap over 150 ms and every full
                collection of the garbage collector
    changes     a connected client, then --changes changes of the structure
                under /tracks, one every --interval seconds, each ending with
                PATH_CHANGED /tracks: how many readings of the tree, how many at
                once (the client's MAX_QUEUED raised, see --client-max-queued)

The server of `connect` and `changes` runs in a process of its own, so that
the client and the server do not share a GIL. Everything is on 127.0.0.1.

    python benches/large_tree.py                   # every scenario
    python benches/large_tree.py serialize slow --leaves 368280 --json out.json

The device is declared with add_*(), linear since 0.5.0 (before it, each call
compared its address with every leaf: hours at this size, see `build`; the
bench then set the table of leaves aside during each call). The PATH_CHANGED of
`changes` and `stall` is the server's own since 0.5.0: a batch() that adds a leaf
to two tracks ends with PATH_CHANGED /tracks. A version that emits none (0.4.0
to the lots before it) gets the command queued in its core, as a host would
have done; the JSON says which ("path_changed": "emitted" or "injected").
"""

from __future__ import annotations

import argparse
import contextlib
import gc
import http.client
import json
import logging
import os
import platform
import resource
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, os.pardir, "src"))

from prism_oscquery import __version__                     # noqa: E402
from prism_oscquery import server as core_mod              # noqa: E402
from prism_oscquery.net import OscQueryClient, OscQueryServer  # noqa: E402
from prism_oscquery.net import announce as announce_mod   # noqa: E402
from prism_oscquery.net import client as client_mod       # noqa: E402
from prism_oscquery.net import host as host_mod           # noqa: E402
from prism_oscquery.net import server as server_mod       # noqa: E402

EMITS_PATH_CHANGED = "PATH_CHANGED" in getattr(core_mod, "EXTENSIONS", ())     # since 0.5.0

# -- the tree -------------------------------------------------------------------

# name, OSC type, value ("%" is the index of the owner), range or None
PARAMETER = (
    ("value", "f", 0.5, (0.0, 1.0)), ("min", "f", 0.0, None), ("max", "f", 1.0, None),
    ("default_value", "f", 0.5, (0.0, 1.0)), ("is_enabled", "T", True, None),
    ("is_quantized", "F", False, None), ("automation_state", "i", 0, (0, 2)), ("state", "i", 0, (0, 2)),
    ("name", "s", "Parameter %", None), ("original_name", "s", "Parameter %", None),
    ("display_value", "s", "0.50", None), ("value_items", "s", "", None), ("short_value_items", "s", "", None),
)
DEVICE = (
    ("name", "s", "Device %", None), ("class_name", "s", "MidiPitcher", None),
    ("is_active", "T", True, None), ("type", "i", 1, (0, 4)),
)
TRACK = (
    ("name", "s", "Track %", None), ("color", "i", 16149507, None), ("mute", "F", False, None),
    ("solo", "F", False, None), ("arm", "F", False, None), ("volume", "f", 0.85, (0.0, 1.0)),
    ("panning", "f", 0.0, (-1.0, 1.0)), ("send_a", "f", 0.0, (0.0, 1.0)), ("send_b", "f", 0.0, (0.0, 1.0)),
    ("is_foldable", "F", False, None), ("fold_state", "i", 0, (0, 1)), ("is_visible", "T", True, None),
    ("has_midi_input", "T", True, None), ("has_audio_output", "T", True, None),
    ("output_meter_level", "f", 0.0, (0.0, 1.0)), ("playing_slot_index", "i", -1, None),
    ("fired_slot_index", "i", -1, None), ("input_routing", "s", "All Ins", None),
    ("output_routing", "s", "Master", None), ("current_monitoring_state", "i", 1, (0, 2)),
)
DEVICES, PARAMETERS = 8, 48
PER_TRACK = len(TRACK) + DEVICES * (len(DEVICE) + PARAMETERS * len(PARAMETER))     # 5,044
CONTAINERS_PER_TRACK = 2 + DEVICES * (2 + PARAMETERS)                               # 402
DEFAULT_LEAVES = 68 * PER_TRACK                                                     # 342,992
INT_RANGE = (-(2 ** 31), 2 ** 31 - 1)       # an int leaf without a range in the reference tree


def leaves(count: int = DEFAULT_LEAVES):
    """(address, type, value, range) of the first `count` leaves of the tree."""
    n = 0

    def owned(prefix, table, index):
        for name, kind, value, bounds in table:
            if isinstance(value, str):
                value = value.replace("%", str(index))
            yield f"{prefix}/{name}", kind, value, bounds

    track = 0
    while True:
        tp = f"/tracks/{track}"
        groups = [owned(tp, TRACK, track)]
        for d in range(DEVICES):
            dp = f"{tp}/devices/{d}"
            groups.append(owned(dp, DEVICE, d))
            groups += [owned(f"{dp}/parameters/{p}", PARAMETER, p) for p in range(PARAMETERS)]
        for group in groups:
            for item in group:
                if n >= count:
                    return
                n += 1
                yield item
        track += 1


def declare(server: OscQueryServer, item) -> None:
    """One leaf through the public add_*()."""
    address, kind, value, bounds = item
    if kind == "f":
        lo, hi = bounds or (0.0, 1.0)
        server.add_float(address, value, lo, hi)
    elif kind == "i":
        lo, hi = bounds or INT_RANGE
        server.add_int(address, value, lo, hi)
    elif kind in ("T", "F"):
        server.add_bool(address, value)
    else:
        server.add_string(address, value)


def declare_all(server: OscQueryServer, count: int) -> float:
    """Every leaf through add_*(); seconds taken."""
    start = time.perf_counter()
    for item in leaves(count):
        declare(server, item)
    return time.perf_counter() - start


# -- instruments ------------------------------------------------------------------

class BenchServer(OscQueryServer):
    """OscQueryServer, counting what the scenarios need. Nothing it does
    changes what the server answers."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.steps = []             # (start, seconds) of each tick
        self.tree_reads = []        # (start, seconds) of each HTTP reading without a query
        self.queries = 0            # HTTP requests with a query
        self.ws_opened = 0
        self.listens = 0
        self.ws_queries = 0         # queries on the WebSocket: the readings after LISTEN

    def _step(self, now):
        start = time.perf_counter()
        super()._step(now)
        self.steps.append((start, time.perf_counter() - start))

    async def _http(self, connection, request):
        start = time.perf_counter()
        reply = super()._http(connection, request)
        if hasattr(reply, "__await__"):         # from 0.5.0, a coroutine
            reply = await reply
        if reply is not None:
            if "?" in request.path:
                self.queries += 1
            else:
                self.tree_reads.append((start, time.perf_counter() - start))
        return reply

    async def _client(self, ws):
        self.ws_opened += 1
        await super()._client(ws)

    def _open_core(self):
        received = self.core.ws_text

        def ws_text(client, text, now=None):
            if '"LISTEN"' in text:
                self.listens += 1
            elif text.startswith("/"):
                self.ws_queries += 1
            return received(client, text, now)
        self.core.ws_text = ws_text
        super()._open_core()


class Ticker(threading.Thread):
    """A host thread that wants to run every `period` seconds, as Live's or
    TouchDesigner's would: the time between two of its ticks."""

    def __init__(self, period=0.1):
        super().__init__(daemon=True, name="bench host")
        self.period, self.ticks, self.running = period, [], True

    def run(self):
        next_at = time.perf_counter()
        while self.running:
            next_at += self.period
            delay = next_at - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            self.ticks.append(time.perf_counter())
            next_at = max(next_at, time.perf_counter() - self.period)

    def gaps(self, start=None, end=None):
        return _gaps(list(self.ticks), start, end)


def _gaps(t, start, end):
    """Time between two ticks, for the gaps that end between start and end."""
    return [b - a for a, b in zip(t, t[1:]) if (start is None or b >= start) and (end is None or b <= end)]


def gaps_of(steps, start=None, end=None):
    return _gaps([s for s, _ in steps], start, end)


def ms(x):
    return round(x * 1000, 1)


def summary(values):
    if not values:
        return None
    v = sorted(values)
    return {"n": len(v), "p50_ms": ms(v[len(v) // 2]), "p95_ms": ms(v[min(len(v) - 1, int(len(v) * 0.95))]),
            "max_ms": ms(v[-1])}


def read_all(port, path="/", timeout=600.0):
    """(seconds, bytes, status) of one complete GET."""
    start = time.perf_counter()
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        c.request("GET", path)
        r = c.getresponse()
        body = r.read()
        return time.perf_counter() - start, len(body), r.status
    finally:
        c.close()


def started_server(count, **kwargs):
    server = BenchServer("bench", http_port=0, osc_port=0, listen="localhost", announce=False, **kwargs)
    declared = declare_all(server, count)
    start = time.perf_counter()
    server.start()
    return server, declared, time.perf_counter() - start


def rss_mb():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1 if sys.platform == "darwin" else 1 / 1024) / 1e6, 1)


# -- scenarios -----------------------------------------------------------------------

def scenario_build(args):
    """add_*() at growing sizes, then the core's publication at full size."""
    out = {"add": []}
    for n in args.build_sizes:
        server = OscQueryServer("bench", announce=False)
        start = time.perf_counter()
        for item in leaves(n):
            declare(server, item)
        seconds = time.perf_counter() - start
        out["add"].append({"leaves": n, "seconds": round(seconds, 2), "us_per_leaf": round(seconds / n * 1e6, 1)})
    a, b = out["add"][-2], out["add"][-1]
    exponent = __import__("math").log(b["seconds"] / a["seconds"]) / __import__("math").log(b["leaves"] / a["leaves"])
    out["add_exponent"] = round(exponent, 2)
    server = OscQueryServer("bench", announce=False)
    out["add_all_s"] = round(declare_all(server, args.leaves), 2)
    pars, values = list(server._pars.values()), dict(server._values)
    core = core_mod.Server(name="bench")
    start = time.perf_counter()
    core.update(pars, values)
    out["first_publication_s"] = round(time.perf_counter() - start, 2)
    core._texts = []
    server.add_float("/added", 0.0)
    pars, values = list(server._pars.values()), dict(server._values)
    start = time.perf_counter()
    core.update(pars, values)
    out["republication_one_leaf_added_s"] = round(time.perf_counter() - start, 2)
    start = time.perf_counter()
    for _ in range(10):
        core.frame_values(dict(values))
    out["frame_values_per_tick_ms"] = ms((time.perf_counter() - start) / 10)
    # the path of OscQueryServer since 0.5.0: Server.change() with what changed only
    if hasattr(core_mod.Server, "change"):
        added = dict(server._leaves)
        one = {"/added": added.pop("/added")}
        incremental = core_mod.Server(name="bench")
        start = time.perf_counter()
        incremental.change(added, (), values)
        out["change_first_publication_s"] = round(time.perf_counter() - start, 2)
        start = time.perf_counter()
        incremental.change(one, (), values)
        out["change_one_leaf_added_ms"] = ms(time.perf_counter() - start)
        start = time.perf_counter()
        incremental.change({}, ["/added"], {})
        out["change_one_leaf_removed_ms"] = ms(time.perf_counter() - start)
    return out


def scenario_serialize(args):
    """Ticks of a host thread and of the server while the tree is read."""
    server, declared, start_s = started_server(args.leaves)
    ticker = Ticker(0.1)
    ticker.start()
    try:
        time.sleep(3.0)
        idle_from = time.perf_counter()
        time.sleep(5.0)
        idle_to = time.perf_counter()
        reads = []
        for _ in range(args.reads):
            t0 = time.perf_counter()
            seconds, size, status = read_all(server.http_port)
            t1 = time.perf_counter()
            reads.append({"seconds": round(seconds, 2), "bytes": size, "status": status,
                          "host_max_gap_ms": ms(max(ticker.gaps(t0, t1 + 0.2) or [0])),
                          "server_max_gap_ms": ms(max(gaps_of(server.steps, t0, t1 + 0.2) or [0]))})
            time.sleep(0.5)
        served = [s for _, s in server.tree_reads]
    finally:
        ticker.running = False
        server.close()
    return {"leaves": args.leaves, "declare_s": round(declared, 2), "start_s": round(start_s, 2),
            "idle_host_gaps": summary(ticker.gaps(idle_from, idle_to)),
            "idle_server_ticks": summary(gaps_of(server.steps, idle_from, idle_to)),
            "idle_server_step": summary([d for s, d in server.steps if idle_from <= s <= idle_to]),
            "reads": reads, "answer_on_server_thread": summary(served),
            "bytes": reads[0]["bytes"] if reads else None, "peak_rss_mb": rss_mb()}


def scenario_slow(args):
    """A reader at args.rate bytes per second: what it gets before the server
    closes the connection, if it does."""
    server, _, _ = started_server(args.leaves)
    try:
        full = read_all(server.http_port)
        s = socket.create_connection(("127.0.0.1", server.http_port))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
        s.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        chunk, received, start = 65536, 0, time.perf_counter()
        header = b""
        body_from = None
        while True:
            data = s.recv(chunk)
            if not data:
                break
            if body_from is None:
                header += data
                if b"\r\n\r\n" in header:
                    body_from = len(header) - header.index(b"\r\n\r\n") - 4
                    received = body_from
                continue
            received += len(data)
            due = start + received / args.rate
            delay = due - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
        elapsed = time.perf_counter() - start
        s.close()
    finally:
        server.close()
    return {"leaves": args.leaves, "rate_bytes_s": args.rate, "body_bytes": full[1],
            "received_bytes": received, "complete": received >= full[1], "closed_after_s": round(elapsed, 1),
            "fast_reader_s": round(full[0], 2)}


def scenario_mdns(args):
    """Interfaces that change 2 s after the start: is the device announced
    again within 10 s? A recording announcer stands for zeroconf."""
    state = {"ips": {"en0": ["192.0.2.10"]}}
    announced = []

    class Recording(announce_mod.Announcer):
        def __init__(self, inbox, *a, **k):
            super().__init__(inbox, interfaces_of=lambda: dict(state["ips"]))

        def _announce(self, name, port, interface):
            self._seen = self._interfaces()     # what the real one notes, for its watch (0.5.0)
            announced.append((time.monotonic(), self._seen))
            self._registered = []
            self.inbox.put(("announced", name))

    real, real_installed = announce_mod.Announcer, server_mod.zeroconf_installed
    announce_mod.Announcer, server_mod.zeroconf_installed = Recording, lambda: True
    try:
        server = OscQueryServer("bench", http_port=0, osc_port=0, listen="", announce=True)
        server.add_float("/a", 0.5)
        server.start()
        start = time.monotonic()
        time.sleep(2.0)
        state["ips"] = {"en0": ["198.51.100.10"]}
        changed = time.monotonic()
        time.sleep(10.0)
        server.close()
    finally:
        announce_mod.Announcer, server_mod.zeroconf_installed = real, real_installed
    after = [t for t, _ in announced if t > changed]
    return {"announcements": len(announced), "first_s": round(announced[0][0] - start, 2) if announced else None,
            "again_after_change": bool(after),
            "again_after_s": round(after[0] - changed, 2) if after else None}


# The server of `connect` and `changes`, in a process of its own.

def serve(args):
    # LARGE_TREE_LOG=1: the server's log lines on stderr, with the time since its start
    logging.basicConfig(level=logging.INFO if os.environ.get("LARGE_TREE_LOG") else logging.WARNING,
                        format="server %(relativeCreated)8.0f ms %(message)s")
    server, declared, start_s = started_server(args.leaves)
    print(json.dumps({"port": server.http_port, "declare_s": round(declared, 2), "start_s": round(start_s, 2)}),
          flush=True)
    churn = {"rate": 0.0, "thread": None}       # values set per second, by a thread of the host
    structure = {"n": 0}
    for line in sys.stdin:
        command, _, rest = line.strip().partition(" ")
        if command == "structure":
            # a change of the structure under /tracks: since 0.5.0, a batch() adding a leaf to two
            # tracks, which the server ends with PATH_CHANGED /tracks; a version that emits no
            # PATH_CHANGED gets the command queued in its core, as a host would have done
            if EMITS_PATH_CHANGED:
                structure["n"] += 1
                with server.batch():
                    for track in (0, 1):
                        server.add_float(f"/tracks/{track}/bench_{structure['n']}", 0.0)
            else:
                text = json.dumps({"COMMAND": "PATH_CHANGED", "DATA": "/tracks"})
                server._ops.put(lambda text=text: server.core._texts.append(text))
            print(json.dumps({"ok": True, "path_changed": "emitted" if EMITS_PATH_CHANGED else "injected"}),
                  flush=True)
        elif command == "churn":
            churn["rate"] = float(rest or 0)
            if churn["thread"] is None:
                floats = [a for a, kind, _, _ in leaves(args.leaves) if kind == "f"]

                def run():
                    i, next_at = 0, time.perf_counter()
                    while churn["rate"] > 0:
                        server.set(floats[i % len(floats)], (i % 100) / 100)
                        i += 1
                        next_at += 1 / churn["rate"]
                        delay = next_at - time.perf_counter()
                        if delay > 0:
                            time.sleep(delay)
                churn["thread"] = threading.Thread(target=run, daemon=True)
                churn["thread"].start()
            print(json.dumps({"ok": True}), flush=True)
        elif command == "stats":
            print(json.dumps({"ws_opened": server.ws_opened, "listens": server.listens,
                              "ws_queries": server.ws_queries,
                              "tree_reads": len(server.tree_reads), "queries": server.queries,
                              "clients": len(server.core.clients),
                              "listened": sum(len(p) for p in server.core.clients.values()),
                              "server_ticks": summary(gaps_of(server.steps))}), flush=True)
        elif command == "quit":
            break
    server.close()


class ServerProcess:
    def __init__(self, args):
        self.p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve", "--leaves", str(args.leaves)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.info = json.loads(self.p.stdout.readline())

    def ask(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def close(self):
        with contextlib.suppress(Exception):
            self.p.stdin.write("quit\n")
            self.p.stdin.flush()
        try:
            self.p.wait(30)
        except subprocess.TimeoutExpired:
            self.p.kill()


class ClientWatch(logging.Handler):
    """The client's log lines that tell what happened to its WebSocket."""

    def __init__(self):
        super().__init__()
        self.closed = []

    def emit(self, record):
        message = record.getMessage()
        if message.startswith("WebSocket closed"):
            self.closed.append(message)


@contextlib.contextmanager
def counted_http():
    """Every HTTP reading of the client: how many, how many at once."""
    real = client_mod.http_fetch if hasattr(client_mod, "http_fetch") else client_mod.http_get
    state = {"active": 0, "max": 0, "tree": 0, "other": 0, "lock": threading.Lock(), "spans": [], "targets": []}

    def counted(host, port, target, timeout, *more):
        with state["lock"]:
            state["active"] += 1
            state["max"] = max(state["max"], state["active"])
            state["tree" if "?" not in target else "other"] += 1
            state["targets"].append(target)
        start = time.monotonic()
        try:
            return real(host, port, target, timeout, *more)
        finally:
            with state["lock"]:
                state["active"] -= 1
                if "?" not in target:
                    state["spans"].append((start, time.monotonic()))
    name = "http_fetch" if hasattr(client_mod, "http_fetch") else "http_get"
    setattr(client_mod, name, counted)
    try:
        yield state
    finally:
        setattr(client_mod, name, real)


def follow(port, timeout, duration, changes=0, interval=0.0, server=None):
    """Follow the device for `duration` seconds after the start."""
    watch = ClientWatch()
    log = logging.getLogger("prism_oscquery")
    log.addHandler(watch)
    log.setLevel(logging.INFO)
    statuses = []
    with counted_http() as http:
        client = OscQueryClient(host="127.0.0.1", port=port, name="bench")
        client.session.timeout = timeout
        t0 = time.monotonic()
        client.on_status(lambda state, message: statuses.append((round(time.monotonic() - t0, 2), state)))
        client.start()
        sent = []
        try:
            if changes:
                client.wait_connected(duration)
                http_before, targets_before = http["tree"], len(http["targets"])
                time.sleep(1.0)
                for _ in range(changes):
                    sent.append(server.ask("structure"))
                    time.sleep(interval)
            remaining = duration - (time.monotonic() - t0)
            if remaining > 0:
                time.sleep(remaining)
            state = client.state
            parameters = len(client.parameters)
            closed = list(watch.closed)         # before the client's own close() below
            stats = server.ask("stats")
        finally:
            client.close()
            log.removeHandler(watch)
    connected = [t for t, s in statuses if s == "connected"]
    out = {"timeout_s": timeout, "duration_s": duration, "state_at_end": state, "parameters": parameters,
           "first_connected_s": connected[0] if connected else None, "connections": len(connected),
           "attempts": sum(1 for _, s in statuses if s == "fetching"),
           "ws_closed": len(closed), "ws_closed_codes": sorted(set(c.split(",")[0] for c in closed)),
           "tree_reads": http["tree"], "max_readings_at_once": http["max"], "server": stats}
    if changes:
        out["path_changed_sent"] = changes
        out["path_changed"] = sent[0]["path_changed"] if sent else None
        out["tree_reads_after_connection"] = http["tree"] - http_before
        after = http["targets"][targets_before:]
        out["root_reads_after_connection"] = after.count("/")
        out["tracks_reads_after_connection"] = after.count("/tracks")
        out["other_reads_after_connection"] = sum(1 for t in after if "?" not in t and t not in ("/", "/tracks"))
        out["paths_read_after_connection"] = sorted(set(t for t in after if "?" not in t))
    return out


def scenario_connect(args):
    out = []
    for timeout in (5.0, args.long_timeout):
        server = ServerProcess(args)
        try:
            result = follow(server.info["port"], timeout, args.duration, server=server)
            result["server"].update(server.info)
            out.append(result)
        finally:
            server.close()
    return out


def scenario_changes(args):
    """With --client-max-queued, the client's own queue holds every LISTEN, so
    that point 1 (the client closing its connection) does not hide point 2."""
    server = ServerProcess(args)
    queued = host_mod.MAX_QUEUED
    if args.client_max_queued:
        host_mod.MAX_QUEUED = args.client_max_queued
    try:
        result = follow(server.info["port"], args.long_timeout, args.duration, args.changes, args.interval, server)
        result["client_max_queued"] = host_mod.MAX_QUEUED
    finally:
        host_mod.MAX_QUEUED = queued
        server.close()
    return result


class Collections:
    """The collections of the garbage collector of this process: (generation,
    seconds, when it ended)."""

    def __init__(self):
        self.done, self._start = [], None
        gc.callbacks.append(self)

    def __call__(self, phase, info):
        if phase == "start":
            self._start = time.perf_counter()
        elif self._start is not None:
            self.done.append((info["generation"], time.perf_counter() - self._start, time.perf_counter()))

    def close(self):
        gc.callbacks.remove(self)

    def full(self, start, end):
        return [(round(t - start, 1), ms(d)) for g, d, t in self.done if g == 2 and start <= t <= end]


def scenario_stall(args):
    """The client's process, seen from a host thread: the reading of the whole
    tree at the connection, then --stall-duration seconds connected."""
    server = ServerProcess(args)
    host, collections = Ticker(0.1), Collections()
    counting = counted_http()
    http = counting.__enter__()
    host.start()
    try:
        time.sleep(1.0)
        start = time.perf_counter()
        trees = []
        client = OscQueryClient(host="127.0.0.1", port=server.info["port"], name="stall")
        client.on_tree(lambda parameters: trees.append(time.perf_counter()))
        client.start()
        assert client.wait_connected(300), client.status
        listened = lambda: server.ask("stats")["listened"] >= args.leaves      # noqa: E731
        while not listened() and time.perf_counter() - start < 300:
            time.sleep(0.5)
        settled = time.perf_counter() + 2.0
        while time.perf_counter() < settled:
            time.sleep(0.1)
        connected = time.perf_counter()
        gaps = host.gaps(start, connected)
        out = {"leaves": args.leaves, "connection": {
            "until_listened_s": round(connected - 2.0 - start, 1),
            "host_max_gap_ms": ms(max(gaps)), "host_gaps_over_150_ms": [ms(g) for g in gaps if g > 0.150],
            "full_collections": collections.full(start, connected)}}
        # the worst case: a reading of /tracks, nearly the whole tree, while the tree is held
        # the two leaves added come first, with their nodes (PATH_ADDED, ATTRIBUTES_CHANGED): applied
        # is the tree given after the reading of /tracks has ended
        reads, asked = len(http["spans"]), time.perf_counter()
        how = server.ask("structure")["path_changed"]
        while len(http["spans"]) == reads and time.perf_counter() - asked < 120:
            time.sleep(0.05)
        n = len(trees)
        while len(trees) == n and time.perf_counter() - asked < 120:
            time.sleep(0.05)
        applied = time.perf_counter()
        time.sleep(1.0)
        gaps = host.gaps(asked, applied + 1.0)
        out["reading_while_held"] = {"path_changed": how, "until_applied_s": round(applied - asked, 1), "host_max_gap_ms": ms(max(gaps)),
                                     "host_gaps_over_150_ms": [ms(g) for g in gaps if g > 0.150],
                                     "full_collections": collections.full(asked, applied + 1.0)}
        connected = time.perf_counter()
        server.ask(f"churn {args.churn}")
        end = connected + args.stall_duration
        while time.perf_counter() < end:
            time.sleep(1.0)
        ticks = [t for t in host.ticks if connected <= t <= end]
        over = [(round(b - connected, 1), ms(b - a)) for a, b in zip(ticks, ticks[1:]) if b - a > 0.150]
        out["connected"] = {"seconds": args.stall_duration, "churn_per_s": args.churn,
                            "host_max_gap_ms": ms(max(b - a for a, b in zip(ticks, ticks[1:]))),
                            "host_gaps_over_150_ms": over, "full_collections": collections.full(connected, end),
                            "state_at_end": client.state}
        server.ask("churn 0")
        client.close()
    finally:
        counting.__exit__(None, None, None)
        host.running = False
        collections.close()
        server.close()
    return out


def scenario_listen_reads(args):
    """The connection to the whole tree, the reading after LISTEN off then on,
    --passes times each, alternated: until the server has applied every LISTEN,
    until the client holds every answer, and the gaps of a host thread."""
    out = []
    for n in range(args.passes * 2):
        on = n % 2 == 1
        server = ServerProcess(args)
        host = Ticker(0.1)
        host.start()
        try:
            time.sleep(1.0)
            client = OscQueryClient(host="127.0.0.1", port=server.info["port"], name="reads", read_after_listen=on)
            start = time.perf_counter()
            client.start()
            assert client.wait_connected(300), client.status
            connected = time.perf_counter()
            while server.ask("stats")["listened"] < args.leaves and time.perf_counter() - start < 900:
                time.sleep(0.25)
            listened = time.perf_counter()
            s = client.session
            while on and (s._lr_waiting or s._lr_http or s._lr_reading or s._lr_held) and time.perf_counter() - start < 900:
                time.sleep(0.25)
            answered = time.perf_counter()
            stats = server.ask("stats")
            gaps = host.gaps(connected, answered)
            out.append({"read_after_listen": on, "connected_s": round(connected - start, 1),
                        "listened_s": round(listened - connected, 1), "answered_s": round(answered - connected, 1),
                        "mode": s._lr_mode, "listens": stats["listens"], "ws_queries": stats["ws_queries"],
                        "http_queries": stats["queries"], "host_max_gap_ms": ms(max(gaps)) if gaps else None,
                        "host_gaps_over_150_ms": len([g for g in gaps if g > 0.150]),
                        "server_ticks": stats["server_ticks"], "load": round(os.getloadavg()[0], 1)})
            print(f"listen_reads: {json.dumps(out[-1])}", file=sys.stderr, flush=True)
            client.close()
        finally:
            host.running = False
            server.close()
    return out


SCENARIOS = {"build": scenario_build, "serialize": scenario_serialize, "slow": scenario_slow,
             "mdns": scenario_mdns, "connect": scenario_connect, "changes": scenario_changes,
             "stall": scenario_stall, "listen_reads": scenario_listen_reads}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("scenarios", nargs="*", help=f"among {', '.join(SCENARIOS)}, or serve; all by default")
    parser.add_argument("--leaves", type=int, default=DEFAULT_LEAVES)
    parser.add_argument("--reads", type=int, default=10)
    parser.add_argument("--rate", type=float, default=1e6, help="bytes per second of the slow reader")
    parser.add_argument("--duration", type=float, default=120.0, help="seconds a client follows the device")
    parser.add_argument("--long-timeout", type=float, default=300.0)
    parser.add_argument("--changes", type=int, default=8)
    parser.add_argument("--stall-duration", type=float, default=600.0, help="seconds connected in `stall`")
    parser.add_argument("--churn", type=float, default=1000.0, help="values the server sets per second in `stall`")
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--passes", type=int, default=2, help="passes of each side in `listen_reads`")
    parser.add_argument("--client-max-queued", type=int, default=1 << 22,
                        help="the client's MAX_QUEUED in `changes` (0: as the package has it)")
    parser.add_argument("--build-sizes", type=int, nargs="+", default=[10000, 40000, 160000])
    parser.add_argument("--json", help="write the results there")
    args = parser.parse_args(argv)
    if args.scenarios == ["serve"]:
        return serve(args)
    unknown = [s for s in args.scenarios if s not in SCENARIOS]
    if unknown:
        parser.error(f"unknown scenario {unknown[0]}")
    results = {"version": __version__, "python": platform.python_version(), "machine": platform.machine(),
               "system": platform.system(), "leaves": args.leaves,
               "containers": -(-args.leaves // PER_TRACK) * CONTAINERS_PER_TRACK + 2,      # the root and /tracks
               "max_queued": host_mod.MAX_QUEUED, "step_timeout": client_mod.Session().timeout}
    for name in args.scenarios or list(SCENARIOS):
        start = time.perf_counter()
        print(f"{name}...", file=sys.stderr, flush=True)
        results[name] = SCENARIOS[name](args)
        print(f"{name}: {time.perf_counter() - start:.0f} s {json.dumps(results[name])}", file=sys.stderr, flush=True)
    text = json.dumps(results, indent=2)
    if args.json:
        with open(args.json, "w") as f:
            f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
