#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""One core client connecting to the device, and everything it did, said.

    .venv/bin/python bench/connect_probe.py --device LiveOSCQuery --wait 180
    .venv/bin/python bench/connect_probe.py --host 127.0.0.1 --port 7120 --core /path/to/prism-oscquery/src

--core puts another prism-oscquery first (its src/ folder): a client of
another version against the same device, in a process of its own. Without
it, vendor/'s. The client listens to everything, as the load bench's does.
Before it starts, the device names mDNS lists for _oscjson._tcp are taken
from dns-sd for --mdns seconds, and where the device resolves to (macOS's
own resolver, not the client's).

The lines (bench/clientwatch.py) go to --log as they come; the summary, as
JSON, to stdout. Exit 0 when connected within --wait, 2 when not.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def dns_sd(args, seconds):
    """What dns-sd printed in `seconds` (it runs until stopped)."""
    try:
        p = subprocess.run(["dns-sd", *args], capture_output=True, text=True, timeout=seconds)
        out = p.stdout
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
    except FileNotFoundError:
        return None
    return out


def browse(seconds, device=None):
    """The instances dns-sd lists for _oscjson._tcp in `seconds`, and where
    `device` resolves to."""
    if seconds <= 0:
        return None
    out = {"listed": [line.strip() for line in (dns_sd(["-B", "_oscjson._tcp", "local."], seconds) or "").splitlines()
                      if "_oscjson._tcp." in line]}
    if device:
        out["resolved"] = [line.strip() for line in (dns_sd(["-L", device, "_oscjson._tcp", "local."], seconds)
                                                      or "").splitlines() if "can be reached" in line]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--device")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--core", help="a prism-oscquery src/ folder, put first")
    parser.add_argument("--wait", type=float, default=180.0, help="seconds to wait for the connection")
    parser.add_argument("--step-timeout", type=float, default=None, help="the session's timeout (the core's: 5)")
    parser.add_argument("--after", type=float, default=5.0, help="seconds kept connected, listening")
    parser.add_argument("--mdns", type=float, default=4.0, help="seconds of dns-sd -B first (0: none)")
    parser.add_argument("--name", default="probe")
    parser.add_argument("--log", help="the lines, as they come")
    a = parser.parse_args()
    if bool(a.device) == bool(a.host):
        parser.error("give --device, or --host and --port")

    if a.core:
        # the core's src/ first, then the packages vendored beside it (vendor/<name>/<name>), if any
        core = os.path.abspath(a.core)
        vendor = os.path.dirname(os.path.dirname(core))
        for name in ("ifaddr", "zeroconf", "websockets"):
            if os.path.isdir(os.path.join(vendor, name, name)):
                sys.path.insert(0, os.path.join(vendor, name))
        sys.path.insert(0, core)
    else:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import live as livectl
        livectl.vendor_paths()
    sys.path.insert(0, os.path.join(ROOT, "bench"))
    import prism_oscquery
    from prism_oscquery.net import OscQueryClient
    from prism_oscquery.net import client as client_module
    from clientwatch import Watch

    out = {"core": prism_oscquery.__version__, "core_file": prism_oscquery.__file__,
           "target": a.device or f"{a.host}:{a.port}", "mdns_before": browse(a.mdns, a.device)}
    if a.device:
        client = OscQueryClient(device=a.device, name=a.name)
    else:
        client = OscQueryClient(host=a.host, port=a.port, name=a.name)
    if a.step_timeout is not None:
        client.session.timeout = a.step_timeout
    watch = Watch(client, a.log, client_module)
    start = time.perf_counter()
    client.start()
    ok = client.wait_connected(a.wait)
    out["connected"] = ok
    out["connect_s"] = round(time.perf_counter() - start, 2)
    if ok:
        time.sleep(a.after)
        out["parameters"] = len(client.parameters)
        out["stats"] = dict(client.session.stats)
    out["watch"] = watch.summary(last=60)
    client.close()
    watch.close()
    print(json.dumps(out, indent=1, default=str), flush=True)
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
