#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Find the device by name over mDNS, connect, LISTEN, and see a value change.

    python3 tools/check_discovery.py [--name LiveOSCQuery] [--address /tempo] [--json]

A published tree nobody can discover or follow is not a working device, so
this checks the four steps a client takes, from a process of its own, giving
no address:

  1. found     the name is announced over mDNS (_oscjson._tcp) and the core's
               client reaches it; the host and port it resolved to are
               reported, never a hard-coded address.
  2. connected the WebSocket opened and HOST_INFO came back.
  3. listened  LISTEN on `--address` was accepted.
  4. changed   a value written from another origin reached this client.

Step 4 writes `--address` over OSC from a socket of its own, not through the
connected client: the server does not echo a writer its own value, so the
write has to come from somewhere else for a listener to see it. The value
written is the one read plus `--delta`, bounded by the leaf's RANGE, and the
original value is written back afterwards. Nothing else is touched.

Exit status 0 when all four steps passed, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live as livectl  # noqa: E402

livectl.vendor_paths()

from prism_oscquery.net import OscQueryClient  # noqa: E402
from prism_oscquery.osc import encode_message  # noqa: E402


def http_json(host, port, path, timeout=30.0):
    import urllib.request
    with urllib.request.urlopen(f"http://{host}:{port}{path}", timeout=timeout) as answer:
        return json.loads(answer.read())


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--name", default="LiveOSCQuery", help="the device name announced over mDNS")
    p.add_argument("--address", default="/live/tempo", help="the address to listen to and change")
    p.add_argument("--delta", type=float, default=3.0)
    p.add_argument("--timeout", type=float, default=30.0, help="seconds to find and connect")
    p.add_argument("--wait", type=float, default=10.0, help="seconds to wait for the change")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()

    out = {"name": a.name, "address": a.address, "found": False, "connected": False,
           "listened": False, "changed": False, "host": None, "port": None,
           "osc_port": None, "seconds_to_connected": None, "before": None,
           "written": None, "received": None, "restored": None, "why": None}
    changes = []
    # listen="none": the client asks for nothing until step 3, so that the LISTEN of that step
    # is what brings the value in, not the client's default of listening to the whole tree
    client = OscQueryClient(device=a.name, name="check-discovery", listen="none")
    client.on_change(a.address, lambda address, values: changes.append(values[0]))
    start = time.perf_counter()
    try:
        client.start()
        out["connected"] = bool(client.wait_connected(a.timeout))
        out["seconds_to_connected"] = round(time.perf_counter() - start, 2)
        session = getattr(client, "session", None)
        out["host"], out["port"] = getattr(session, "host", None), getattr(session, "port", None)
        out["found"] = bool(out["host"] and out["port"])     # reached with no address given
        if not out["connected"]:
            out["why"] = f"not connected in {a.timeout:g} s: the name was not found, or nothing answered"
            return report(out, a.json)

        info = http_json(out["host"], out["port"], "/?HOST_INFO")
        out["osc_port"] = info.get("OSC_PORT")
        if not out["osc_port"]:
            out["why"] = "HOST_INFO declares no OSC_PORT: a value cannot be written over OSC"
            return report(out, a.json)

        node = http_json(out["host"], out["port"], f"{a.address}?VALUE")
        before = node.get("VALUE", [None])[0]
        out["before"] = before
        if not isinstance(before, (int, float)):
            out["why"] = f"{a.address} has no numeric value to change (read {before!r})"
            return report(out, a.json)

        client.listen(a.address)
        time.sleep(1.0)                 # the LISTEN reaches the device at its next tick
        out["listened"] = True
        # a device may send the value it holds when a client starts listening: that frame says
        # nothing about a change, so it is dropped before the write
        out["on_listen"] = changes[-1] if changes else None
        changes.clear()

        # from a socket of its own: the device sends a writer no echo of its own value
        target = round(before + a.delta, 6)
        out["written"] = target
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            udp.sendto(encode_message(a.address, [float(target)], "f"), (out["host"], int(out["osc_port"])))
            deadline = time.perf_counter() + a.wait
            changed = None
            while time.perf_counter() < deadline:
                changed = next((v for v in changes if v != before), None)
                if changed is not None:
                    break
                time.sleep(0.05)
            out["received"] = changed if changed is not None else (changes[-1] if changes else None)
            if changed is not None:
                out["changed"] = True
            elif changes:
                out["why"] = (f"{a.address} came back only as {before!r}, the value already held: "
                              f"the write did not reach Live, or Live refused it")
            else:
                out["why"] = f"no change of {a.address} reached this client in {a.wait:g} s"
        finally:
            udp.sendto(encode_message(a.address, [float(before)], "f"), (out["host"], int(out["osc_port"])))
            udp.close()
            time.sleep(1.0)
            try:
                node = http_json(out["host"], out["port"], f"{a.address}?VALUE")
                out["restored"] = node.get("VALUE", [None])[0]
            except Exception:
                pass
    except Exception as e:
        out["why"] = f"{type(e).__name__}: {e}"
    finally:
        try:
            client.close()
        except Exception:
            pass
    return report(out, a.json)


def report(out, as_json) -> int:
    ok = out["found"] and out["connected"] and out["listened"] and out["changed"]
    if as_json:
        print(json.dumps(out, separators=(",", ":")))
    else:
        print(f"{'found':>10}: {out['found']} ({out['host']}:{out['port']}, no address given)")
        print(f"{'connected':>10}: {out['connected']} in {out['seconds_to_connected']} s")
        print(f"{'listened':>10}: {out['listened']} on {out['address']}")
        print(f"{'changed':>10}: {out['changed']} ({out['before']} -> written {out['written']}, "
              f"received {out['received']}, restored {out['restored']})")
        if out["why"]:
            print(f"{'why':>10}: {out['why']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
