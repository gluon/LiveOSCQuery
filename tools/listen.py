#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""LISTEN to addresses of a running device for a while; print what arrives.
It writes nothing: no value, no GET of a leaf.

    python3 tools/listen.py --all --seconds 5             every leaf, as a client that listens to everything
    python3 tools/listen.py --all --match '/guid$'        every track's guid, and nothing else
    python3 tools/listen.py /tracks/1/guid /live/tempo    these addresses

--all and --match read the tree with one GET of the root, a container: that
reading stores no guid (docs/schema.md, The track's identity). Then a LISTEN
for each address, over one WebSocket, and every value received is printed
with its time, until --seconds have passed. The last line sums it up: the
addresses listened to, the values received, and the guids among them.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live  # noqa: E402

live.vendor_paths()
from prism_oscquery.osc import decode_packet  # noqa: E402
from websockets.sync.client import connect  # noqa: E402


def leaves(node):
    """The addresses of the leaves under a node of the tree, in order."""
    if "TYPE" in node and "FULL_PATH" in node:
        yield node["FULL_PATH"]
    for child in (node.get("CONTENTS") or {}).values():
        yield from leaves(child)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("addresses", nargs="*")
    p.add_argument("--all", action="store_true", help="every leaf of the tree")
    p.add_argument("--match", help="only the leaves whose address matches this regular expression (implies --all)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=7120)
    p.add_argument("--seconds", type=float, default=5.0)
    p.add_argument("--quiet", action="store_true", help="the last line only")
    a = p.parse_args()

    addresses = list(a.addresses)
    if a.all or a.match:
        with urllib.request.urlopen(f"http://{a.host}:{a.port}/", timeout=120) as r:
            tree = json.load(r)
        found = list(leaves(tree))
        if a.match:
            found = [x for x in found if re.search(a.match, x)]
        addresses += [x for x in found if x not in addresses]
    if not addresses:
        raise SystemExit("no address to listen to")

    received, guids = {}, {}
    start = time.monotonic()
    with connect(f"ws://{a.host}:{a.port}/", max_size=None, open_timeout=10) as ws:
        for address in addresses:
            ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": address}))
        while (left := a.seconds - (time.monotonic() - start)) > 0:
            try:
                frame = ws.recv(timeout=left)
            except TimeoutError:
                break
            if isinstance(frame, str):
                if not a.quiet:
                    print(f"{time.monotonic() - start:7.3f}  text  {frame[:200]}")
                continue
            for m in decode_packet(frame):
                received[m.address] = received.get(m.address, 0) + 1
                if m.address.endswith("/guid"):
                    guids[m.address] = m.args
                if not a.quiet:
                    print(f"{time.monotonic() - start:7.3f}  {m.address}  {list(m.args)}")
    print(f"listened to {len(addresses)} address(es) for {a.seconds:g} s; "
          f"received {sum(received.values())} value(s) on {len(received)} address(es); "
          f"guids received: {len(guids)}" + "".join(f"\n  {k} {list(v)}" for k, v in sorted(guids.items())))


if __name__ == "__main__":
    main()
