# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""What a client writes reaches the device, with and without bundles.

A writer client sets every one of --leaves floats each tick for --seconds; a
watcher client, in a process of its own, listens to them and records when each
value arrives. A value is the writer's time.monotonic() modulo 1000, which a
float32 holds to 0.1 ms, so that the watcher reads the latency of each value
from writer to device to watcher on one clock. The device is a Python device
in a process of its own, or the one at --host and --port (Max, TouchDesigner),
which must publish /bench/w/0 to /bench/w/<leaves - 1> as floats open to
writing, from 0 to 1000 or wider.

--busy: a thread of the writer's process holds the GIL in C 10 ms of every
16.7 ms, as a host that runs Python from its own C code does between two
frames.

    python benches/writes.py                         # Python device, bundles off then on
    python benches/writes.py --host 127.0.0.1 --port 5678 --no-bundle-only
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from prism_oscquery.net import OscQueryClient, OscQueryServer  # noqa: E402

PREFIX = "/bench/w"


def clock() -> float:
    return time.monotonic() % 1000


def address(i: int) -> str:
    return f"{PREFIX}/{i}"


def device(args) -> None:
    server = OscQueryServer("writes", http_port=0, osc_port=0, listen="localhost", announce=False)
    with server.batch():
        for i in range(args.leaves):
            server.add_float(address(i), 0.0, min=0.0, max=1000.0)
    server.start()
    print(json.dumps({"port": server.http_port}), flush=True)
    sys.stdin.readline()
    server.close()


def watcher(args) -> None:
    """Listens to the leaves; prints the arrivals once told to stop."""
    late, wanted = [], {address(i) for i in range(args.leaves)}
    client = OscQueryClient(host=args.host, port=args.port, name="writes-watcher", listen=sorted(wanted),
                            read_after_listen=False)
    client.on_change(lambda a, v: late.append((clock() - v[0]) % 1000) if a in wanted and v else None)
    client.start()
    assert client.wait_connected(10), client.status
    print(json.dumps({"ready": True}), flush=True)
    sys.stdin.readline()
    count = len(late)
    print(json.dumps({"received": count,
                      "p50_ms": round(statistics.median(late) * 1000, 1) if late else None,
                      "p99_ms": round(sorted(late)[int(count * 0.99)] * 1000, 1) if late else None}), flush=True)
    client.close()


def busy(stop) -> None:
    n = 1_000_000
    start = time.perf_counter()
    sum(range(n))
    n = max(1, int(n * 0.010 / (time.perf_counter() - start)))
    while not stop.is_set():
        start = time.perf_counter()
        sum(range(n))
        time.sleep(max(0.0, 1 / 60 - (time.perf_counter() - start)))


def child(*more) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, os.path.abspath(__file__), *more], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)


def one(args, bundle: bool) -> dict:
    watch = child("watch", "--host", args.host, "--port", str(args.port), "--leaves", str(args.leaves))
    assert json.loads(watch.stdout.readline())["ready"]
    stop = threading.Event()
    if args.busy:
        threading.Thread(target=busy, args=(stop,), daemon=True).start()
    writer = OscQueryClient(host=args.host, port=args.port, name="writes", listen="none", read_after_listen=False)
    writer.session.bundle = bundle
    writer.start()
    try:
        assert writer.wait_connected(10), writer.status
        time.sleep(0.3)
        written, end = 0, time.monotonic() + args.seconds
        while time.monotonic() < end:
            now = clock()
            for i in range(args.leaves):
                writer.set(address(i), now)
            written += args.leaves
            time.sleep(1 / 60)
        time.sleep(1.0)
        stats = dict(writer.session.stats)
    finally:
        stop.set()
        writer.close()
    watch.stdin.write("\n")
    watch.stdin.flush()
    got = json.loads(watch.stdout.readline())
    watch.wait(10)
    return {"bundle": bundle, "busy": args.busy, "written": written, "sent": stats["sent"],
            "frames": stats["packets"], "received_per_s": round(got["received"] / args.seconds), **got,
            "load": round(os.getloadavg()[0], 1)}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("role", nargs="?", default="run", choices=("run", "device", "watch"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="a device already running; 0: a Python one")
    parser.add_argument("--leaves", type=int, default=128)
    parser.add_argument("--seconds", type=float, default=10.0)
    parser.add_argument("--busy", action="store_true")
    parser.add_argument("--no-bundle-only", action="store_true")
    parser.add_argument("--json")
    args = parser.parse_args(argv)
    if args.role == "device":
        return device(args)
    if args.role == "watch":
        return watcher(args)
    own = None
    if not args.port:
        own = child("device", "--leaves", str(args.leaves))
        args.port = json.loads(own.stdout.readline())["port"]
    try:
        out = [one(args, bundle) for bundle in ((False,) if args.no_bundle_only else (False, True))]
    finally:
        if own is not None:
            own.stdin.write("\n")
            own.stdin.flush()
            own.wait(10)
    for line in out:
        print(json.dumps(line))
    if args.json:
        with open(args.json, "w") as f:
            json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
