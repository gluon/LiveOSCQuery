#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Drive LiveOSCQuery inside Live, for development.

    python3 tools/live.py reload            reload app/ and wait for the result in Log.txt
    python3 tools/live.py exec "result = song.tempo"
                                            run code on Live's thread, print the answer
    python3 tools/live.py stats             what the app measured (latencies, ticks)
    python3 tools/live.py log [N]           the last N lines LiveOSCQuery wrote to Log.txt

Live's log is the most recently written ~/Library/Preferences/Ableton/Live */Log.txt,
or --log. --dir is the folder where the app looks for .reload and .command
(this repository by default; tools/fake_live.py takes one of its own).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIX = "LiveOSCQuery: "


def vendor_paths():
    """The vendored packages, first on sys.path, as the app has them in Live."""
    for p in reversed(("prism-oscquery/src", "websockets", "zeroconf", "ifaddr")):
        path = os.path.join(ROOT, "vendor", p)
        if path not in sys.path:
            sys.path.insert(0, path)


def live_log():
    logs = glob.glob(os.path.expanduser("~/Library/Preferences/Ableton/Live */Log.txt"))
    if not logs:
        raise SystemExit("no Live Log.txt found; give --log")
    return max(logs, key=os.path.getmtime)


class LogTail:
    """The lines appended to a log since this object was made."""

    def __init__(self, path):
        self.path = path
        self.offset = os.path.getsize(path)

    def lines(self):
        with open(self.path, "rb") as f:
            f.seek(self.offset)
            data = f.read()
        return data.decode("utf-8", "replace").splitlines()

    def ours(self):
        """Our entries, continuation lines (a traceback) attached."""
        out = []
        for line in self.lines():
            if PREFIX in line:
                out.append(line)
            elif out and not line[:4].isdigit():
                out[-1] += "\n" + line
        return out

    def wait_for(self, needle, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            found = [line for line in self.ours() if needle in line]
            if found:
                return found
            time.sleep(0.05)
        return []


def reload(folder=ROOT, log=None, timeout=30.0):
    """Reload app/ in Live; (ok, Log.txt lines of the reload)."""
    tail = LogTail(log or live_log())
    token = uuid.uuid4().hex[:12]
    with open(os.path.join(folder, ".reload"), "w", encoding="utf-8") as f:
        f.write(token + "\n")
    found = tail.wait_for(f"reload {token}: ", timeout)
    if not found:
        return False, [f"no answer in {timeout:g} s"]
    time.sleep(0.3)         # what the app logs right after starting
    return any("started" in line for line in found), tail.ours()


def execute(code, folder=ROOT, timeout=10.0):
    """Run `code` on Live's thread; the app's answer as a dict."""
    ident = uuid.uuid4().hex[:12]
    out = os.path.join(folder, ".command.out")
    temporary = os.path.join(folder, ".command.tmp")
    with open(temporary, "w", encoding="utf-8") as f:
        json.dump({"id": ident, "code": code}, f)
    os.replace(temporary, os.path.join(folder, ".command"))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with open(out, encoding="utf-8") as f:
                answer = json.load(f)
            if answer.get("id") == ident:
                return answer
        except (OSError, ValueError):
            pass
        time.sleep(0.02)
    return {"id": ident, "ok": False, "error": f"no answer in {timeout:g} s"}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("reload", "exec", "stats", "log"))
    parser.add_argument("argument", nargs="?")
    parser.add_argument("--dir", default=ROOT, help="where the app looks for .reload and .command")
    parser.add_argument("--log", help="Live's Log.txt")
    parser.add_argument("--timeout", type=float, default=30.0)
    a = parser.parse_args()
    if a.command == "reload":
        ok, lines = reload(a.dir, a.log, a.timeout)
        print("\n".join(lines))
        return 0 if ok else 1
    if a.command in ("exec", "stats"):
        code = a.argument if a.command == "exec" else "result = app.stats()"
        answer = execute(code or "", a.dir, a.timeout)
        if a.command == "stats" and answer.get("ok"):
            print(json.dumps(answer["result"], indent=2))
        else:
            print(json.dumps(answer, indent=2))
        return 0 if answer.get("ok") else 1
    n = int(a.argument or 40)
    with open(a.log or live_log(), encoding="utf-8", errors="replace") as f:
        lines = [line.rstrip("\n") for line in f if PREFIX in line]
    print("\n".join(lines[-n:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
