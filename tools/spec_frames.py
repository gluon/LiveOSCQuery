#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Replay the server frames of the OSCQuery specification against LiveServer.

    .venv/bin/python tools/spec_frames.py                 # every server frame, one line each
    .venv/bin/python tools/spec_frames.py r06 r11         # the frames whose id starts so
    .venv/bin/python tools/spec_frames.py --tsv out.tsv   # also one tab separated line per frame

The frames are the pinned copy in tests/spec/ (tests/spec/SPEC); the runner
is the core's, in vendor/prism-oscquery/tests/spec/; the adapter and what
stands in for Live are in tests/live_frames.py, which says what each is.
Client frames are not replayed: this project is a server.

Exit code: 0 if every result is the one tests/spec/known_gaps.json expects
(a frame not listed there must pass or be not applicable or manual), 1 if not.
It opens sockets on the loopback and runs for about two minutes: on a Mac
shared with other measurements, under its bench lock.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import live_frames  # noqa: E402

KNOWN = os.path.join(live_frames.SPEC, "known_gaps.json")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("only", nargs="*", help="replay only the frames whose id starts with one of these")
    p.add_argument("--tsv", help="append one line per frame: id, kind, result, expected, detail")
    p.add_argument("--mutant", choices=sorted(live_frames.MUTANTS),
                   help="put this fault in the code first (tests/live_frames.py): some frame must fail")
    a = p.parse_args(argv)
    if a.mutant:
        what, apply = live_frames.MUTANTS[a.mutant]
        print(f"mutant {a.mutant}: {what}")
        apply()
    known = json.load(open(KNOWN, encoding="utf-8")) if os.path.exists(KNOWN) else {}
    counts, unexpected = {}, []
    start = time.monotonic()
    lines = []
    for path in live_frames.frames("server"):
        name = os.path.basename(path)[:-5]
        if a.only and not any(name.startswith(o) for o in a.only):
            continue
        t = time.monotonic()
        try:
            frame, result = live_frames.run(path)
            status, text, kind = result.status, str(result), frame.get("kind", "rule")
        except Exception as e:      # the adapter or the runner broke: a failure, said as such
            status, text, kind = "fail", f"fail: {e!r}", "?"
        gap = known.get(f"server/{name}")
        expected = "fail" if gap else "pass"
        ok = status == "fail" if gap else status in ("pass", "not applicable", "manual")
        if not ok:
            unexpected.append(name)
        counts[status] = counts.get(status, 0) + 1
        print(f"{'  ' if ok else '!!'} {name:<45} {kind:<11} {text}  ({time.monotonic() - t:.1f} s)", flush=True)
        lines.append("\t".join((f"server/{name}", kind, status, expected, text.replace("\t", " "))))
    print(f"{sum(counts.values())} frames in {time.monotonic() - start:.0f} s: "
          + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
    if unexpected:
        print("not as tests/spec/known_gaps.json expects: " + " ".join(unexpected))
    if a.tsv:
        with open(a.tsv, "a", encoding="utf-8") as f:
            f.write("".join(line + "\n" for line in lines))
    return 1 if unexpected else 0


if __name__ == "__main__":
    sys.exit(main())
