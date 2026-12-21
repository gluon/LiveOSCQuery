#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Count what the device publishes, as a client sees it.

    python3 tools/count_published.py [--host 127.0.0.1] [--port 7120] [--json]

Reads the whole tree over HTTP and counts the leaves: a property is a leaf
with ACCESS 1 or 3, a function a leaf with ACCESS 2 (proposal, l. 96 to 101).
Containers are counted too. Nothing is written, nothing is listened to: one
GET, so that a cold start is not disturbed by the measurement.

Exit status 0 with the counts, 1 if the device did not answer.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

TIMEOUT = 60.0          # a full Live set takes longer than a default timeout


def counts(tree: dict) -> dict:
    """containers, properties, functions and leaves of a node and all below it."""
    out = {"containers": 0, "properties": 0, "functions": 0, "leaves": 0}
    stack = [tree]
    while stack:
        node = stack.pop()
        contents = node.get("CONTENTS")
        if contents is not None:
            out["containers"] += 1
            stack.extend(contents.values())
            continue
        out["leaves"] += 1
        out["functions" if node.get("ACCESS") == 2 else "properties"] += 1
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=7120)
    p.add_argument("--path", default="/", help="the container to count, the whole tree by default")
    p.add_argument("--timeout", type=float, default=TIMEOUT)
    p.add_argument("--json", action="store_true", help="the counts as JSON, nothing else")
    a = p.parse_args()
    url = f"http://{a.host}:{a.port}{a.path}"
    try:
        with urllib.request.urlopen(url, timeout=a.timeout) as answer:
            body = answer.read()
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        print(f"no answer from {url}: {e!r}", file=sys.stderr)
        return 1
    try:
        tree = json.loads(body)
    except ValueError as e:
        print(f"{url} answered {len(body)} bytes that are not JSON: {e}", file=sys.stderr)
        return 1
    got = counts(tree)
    got["bytes"] = len(body)
    if a.json:
        print(json.dumps(got, separators=(",", ":")))
    else:
        print(f"{got['containers']} containers, {got['properties']} properties, "
              f"{got['functions']} functions, {got['bytes']} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
