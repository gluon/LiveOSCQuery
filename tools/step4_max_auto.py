#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Point 4, step 4, automated: a Max client against Live, with nobody in Max.

    .venv/bin/python tools/step4_max_auto.py --dry-run
    .venv/bin/python tools/step4_max_auto.py [--seconds 180]

It quits nothing. It copies tools/step4/step4.maxpat and its recorder into a
folder of its own under bench/out, opens that patch in a new Max (`open -n`,
beside any Max already running), and watches the device:

  1. connected  a client connects during the run, and ?PEERS shows it under
                the new Max's name (`max_client_<pid>`).
  2. listened   ?PEERS shows that client listening to /live/tempo. Log.txt shows
                `listener added /live/tempo` only when no client listened before;
                the JSON reports whether it did.
  3. wrote      Live applies the patch's two writes, 101 then 133, from that
                client's address.
  4. followed   this script sets Live's tempo to 144 from Live's side (a
                command on Live's thread, not a client), and the patch records
                144 in its received.txt within 10 s. The patch never sends 144.

Then it sets the tempo back to the value it found and turns tracing off. The
new Max is left open, with its patch. Max and ossia package versions go into
the run's JSON, not into the documentation.

Exit status 0 when the four steps passed, 1 otherwise, 2 when it could not
start.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

PATCH_DIR = os.path.join(ROOT, "tools", "step4")
PATCH_FILES = ("step4.maxpat", "step4_record.js")
ADDRESS = "/live/tempo"
WRITES = (101.0, 133.0)     # what step4.maxpat writes, in that order
LIVE_VALUE = 144.0          # what this script sets from Live's side
FOLLOW_TIMEOUT = 10.0

WRITE = re.compile(r"LiveOSCQuery: write (\S+) (\S+) from ([0-9.]+):(\d+): ")
REPEATED = re.compile(r"Last message repeated (\d+) time")
CONNECTED = re.compile(r"LiveOSCQuery: prism_oscquery INFO: client ([0-9.]+):(\d+) connected")
LISTENER = re.compile(r"LiveOSCQuery: listener added (\S+) ")
FAILURE = re.compile(r"LiveOSCQuery: .*(failed|Traceback)")


def say(text=""):
    print(time.strftime("%H:%M:%S"), " ", text, flush=True)


# --- what the device and the patch wrote, read without side effects ---------

def log_events(lines):
    """Connections, listeners, writes and failures in Log.txt lines.

    A write Live folded into `Last message repeated N time(s): ...` counts N.
    """
    out = {"connected": [], "listeners": [], "writes": [], "failures": 0}
    for line in lines:
        m = CONNECTED.search(line)
        if m:
            out["connected"].append((m.group(1), int(m.group(2))))
        m = LISTENER.search(line)
        if m:
            out["listeners"].append(m.group(1))
        m = WRITE.search(line)
        if m:
            try:
                value = float(m.group(2))
            except ValueError:
                value = None
            r = REPEATED.search(line)
            out["writes"].append({"address": m.group(1), "value": value,
                                  "from": (m.group(3), int(m.group(4))),
                                  "count": int(r.group(1)) if r else 1})
        if FAILURE.search(line):
            out["failures"] += 1
    return out


def read_record(text):
    """received.txt: [(milliseconds, word, [arguments])]; bad lines skipped."""
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        out.append((int(parts[0]), parts[1], parts[2:]))
    return out


def values_after(record, since_ms):
    """The values ossia.remote gave out at or after `since_ms`."""
    out = []
    for ms, word, args in record:
        if word == "value" and ms >= since_ms and args:
            try:
                out.append(float(args[0]))
            except ValueError:
                pass
    return out


def find_client(peers, pid, known):
    """The client of the new Max in ?PEERS: by name, else the one not there before."""
    clients = (peers or {}).get("CLIENTS", [])
    named = [c for c in clients if c.get("NAME") == f"max_client_{pid}"]
    if named:
        return named[0], "name"
    new = [c for c in clients if (c.get("IP"), c.get("PORT")) not in known]
    return (new[0], "new") if len(new) == 1 else (None, None)


def in_order(seen, wanted):
    """True when `wanted` appears in `seen` in that order, other values between."""
    i = 0
    for v in seen:
        if i < len(wanted) and v == wanted[i]:
            i += 1
    return i == len(wanted)


def verdict(events, client, record, changed_ms):
    """The four steps, each True or False, for one client."""
    endpoint = (client["IP"], client["PORT"]) if client else None
    mine = [w for w in events["writes"] if w["from"] == endpoint and w["address"] == ADDRESS]
    written = [w["value"] for w in mine]
    steps = {
        "connected": endpoint is not None and endpoint in events["connected"],
        # ?PEERS says who listens; Log.txt says `listener added` only for the
        # first client to listen, so it is reported, not required
        "listened": bool(client) and ADDRESS in client.get("LISTEN", []),
        "wrote": in_order(written, WRITES),
        "followed": changed_ms is not None and LIVE_VALUE in values_after(record, changed_ms),
    }
    steps["listener_added_in_log"] = ADDRESS in events["listeners"]
    steps["writes_applied"] = sum(w["count"] for w in mine)
    steps["failures_in_log"] = events["failures"]
    return steps


# --- the machine ------------------------------------------------------------

def http_json(url, timeout=10):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError):
        return None


def max_pids():
    r = subprocess.run(["pgrep", "-x", "Max"], capture_output=True, text=True)
    return {int(p) for p in r.stdout.split()}


def versions(max_app):
    out = {}
    try:
        with open(os.path.join(max_app, "Contents", "Info.plist"), "rb") as f:
            out["max"] = plistlib.load(f).get("CFBundleShortVersionString")
    except OSError:
        out["max"] = None
    for info in glob.glob(os.path.expanduser("~/Documents/Max */Packages/*/package-info.json")):
        folder = os.path.dirname(info)
        if glob.glob(os.path.join(folder, "externals", "ossia.client.mxo")):
            try:
                with open(info, encoding="utf-8") as f:
                    package = json.load(f)
                out.setdefault("ossia_packages", []).append(
                    {"name": package.get("name"), "version": package.get("version"), "folder": folder})
            except (OSError, ValueError):
                pass
    return out


FOLDER = live.ROOT     # the app's folder for .command: --dir


def live_command(code):
    answer = live.execute(code, folder=FOLDER)
    return answer.get("result") if answer.get("ok") else None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="check everything, open no Max, change nothing in Live")
    parser.add_argument("--seconds", type=float, default=180.0, help="how long to wait for connect, listen and writes")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7120)
    parser.add_argument("--max", default="/Applications/Max.app")
    parser.add_argument("--out", default=os.path.join(ROOT, "bench", "out"))
    parser.add_argument("--dir", default=ROOT,
                        help="the app's folder for .command (tools/live.py --dir): the unpacked archive's when "
                             "it is installed in place of the development link")
    a = parser.parse_args()
    global FOLDER
    FOLDER = a.dir
    base = f"http://{a.host}:{a.port}"

    peers = http_json(base + "/?PEERS")
    if peers is None:
        say(f"STOPPED: the device does not answer at {base}; start Live with LiveOSCQuery selected")
        return 2
    tempo = http_json(base + ADDRESS + "?VALUE")
    tempo = float(tempo["VALUE"][0]) if tempo and tempo.get("VALUE") else None
    if tempo is None:
        say(f"STOPPED: {ADDRESS}?VALUE gave nothing")
        return 2
    if not os.path.isdir(a.max):
        say(f"STOPPED: no Max at {a.max}")
        return 2
    missing = [f for f in PATCH_FILES if not os.path.isfile(os.path.join(PATCH_DIR, f))]
    if missing:
        say(f"STOPPED: missing {', '.join(missing)} in {PATCH_DIR}")
        return 2
    log = live.live_log()
    found = versions(a.max)
    running = sorted(max_pids())
    known = {(c.get("IP"), c.get("PORT")) for c in peers.get("CLIENTS", [])}

    say(f"device {base}, Live's log {log}")
    say(f"Live's tempo {tempo:g}; clients connected now: {len(known)}")
    packages = ", ".join(f"{p['name']} {p['version']}" for p in found.get("ossia_packages", []))
    say(f"Max {found.get('max')}; ossia packages: {packages or 'none found'}")
    if running:
        say(f"Max already running, pid {', '.join(map(str, running))}: left alone; a new Max opens beside it")
    if a.dry_run:
        say(f"dry run: would open {os.path.join(PATCH_DIR, PATCH_FILES[0])} in a new Max, "
            f"wait {a.seconds:g} s for connect, listen and the writes {WRITES[0]:g} and {WRITES[1]:g}, "
            f"set the tempo to {LIVE_VALUE:g} from Live, then back to {tempo:g}")
        say("dry run done: Max untouched, Live untouched")
        return 0

    stamp = time.strftime("%Y%m%d-%H%M%S")
    run = os.path.join(a.out, f"step4-auto-{stamp}")
    os.makedirs(run)
    for f in PATCH_FILES:
        shutil.copy(os.path.join(PATCH_DIR, f), run)
    received = os.path.join(run, "received.txt")
    tail = live.LogTail(log)
    if live_command('app.reset_stats(); app.live.trace = True\nresult = "tracing writes"') is None:
        say("note: tracing could not be turned on; writes will not be logged one by one")

    started = time.time()
    subprocess.run(["open", "-n", "-a", a.max, os.path.join(run, PATCH_FILES[0])], check=False)
    say(f"opened a new Max on {run}/{PATCH_FILES[0]}")
    pid = None
    client = how = None
    changed_ms = None
    steps = {}
    deadline = time.monotonic() + a.seconds
    while time.monotonic() < deadline:
        if pid is None:
            new = max_pids() - set(running)
            if new:
                pid = min(new)
                say(f"  new Max, pid {pid}")
        events = log_events(tail.ours())
        current = http_json(base + "/?PEERS", timeout=5)
        if pid is not None:
            client, how = find_client(current, pid, known)
        record = read_record(open(received, encoding="utf-8").read()) if os.path.exists(received) else []
        steps = verdict(events, client, record, changed_ms)
        if changed_ms is None and steps["connected"] and steps["listened"] and steps["wrote"]:
            say(f"  connected as {client.get('NAME')} {client['IP']}:{client['PORT']} (found by {how}), "
                f"listening, {steps['writes_applied']} write(s) applied")
            time.sleep(0.5)
            changed_ms = int(time.time() * 1000)
            done = live_command(f"song.tempo = {LIVE_VALUE!r}\nresult = song.tempo")
            say(f"  tempo set from Live's side: {done}")
            deadline = time.monotonic() + FOLLOW_TIMEOUT
        if steps.get("followed"):
            break
        time.sleep(0.5)

    restored = live_command(f"song.tempo = {tempo!r}\nresult = song.tempo") if changed_ms else None
    live_command('app.live.trace = False\nresult = "tracing off"')
    record_text = open(received, encoding="utf-8").read() if os.path.exists(received) else ""
    events = log_events(tail.ours())
    final_peers = http_json(base + "/?PEERS", timeout=5)
    result = {
        "when": stamp, "seconds": round(time.time() - started, 1), "versions": found,
        "max_already_running": running, "max_pid": pid,
        "client": client, "client_found_by": how,
        "tempo_before": tempo, "writes_expected": list(WRITES), "live_value": LIVE_VALUE,
        "tempo_restored": restored, "changed_ms": changed_ms,
        "steps": steps, "received_lines": len(read_record(record_text)),
        "writes_seen": events["writes"], "peers_end": final_peers,
    }
    with open(os.path.join(run, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
        f.write("\n")

    ok = all(steps.get(k) for k in ("connected", "listened", "wrote", "followed")) and not steps.get("failures_in_log")
    say()
    say(("PASSED" if ok else "NOT PASSED") + ": " + " ".join(
        f"{k}={int(bool(steps.get(k)))}" for k in ("connected", "listened", "wrote", "followed"))
        + f" failures={steps.get('failures_in_log', 0)} writes_applied={steps.get('writes_applied', 0)}")
    say(f"tempo set back to {restored}" if restored is not None else "tempo not changed from Live's side")
    say(f"the new Max (pid {pid}) is left open")
    say(f"figures: {run}/result.json, the patch's record: {received}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
