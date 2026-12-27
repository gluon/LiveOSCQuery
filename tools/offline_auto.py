#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""docs/checks/offline.md, automated as far as it goes: the release archive in
Live 12, and every check OSCQuery itself can drive.

    .venv/bin/python tools/offline_auto.py --dry-run     # what the run needs; changes nothing
    .venv/bin/python tools/offline_auto.py --yes         # the run, someone at the Mac
    .venv/bin/python tools/offline_auto.py --restore     # puts back what an interrupted run left

Run only when someone is at the Mac to answer Live's and macOS's dialogs:
the script answers none, clicks nothing in Live, and asks in the terminal
what only that person can see.

An optional bench lock, for a Mac shared with other measurements: set
LIVEOSCQUERY_LOCK to the lock's directory, whose file `owner` holds
key=value lines, `pid` (the process that took the lock, above this run) and
`host` among them, and LIVEOSCQUERY_LOCK_RUN to the command that takes the
lock and runs what follows it. The run then refuses to start unless the lock
is held for it; it never takes or gives back the lock itself. Unset, the run
needs no lock.

The run, in order:

  A. Builds the archive from HEAD (tools/package.py), moves what is in Remote
     Scripts under the name LiveOSCQuery (the development link) and the
     settings file into the run's folder, unzips the archive in its place,
     copies the base set of the benches twice into the run's folder, starts
     Live 12 on the first copy and waits for LiveOSCQuery to serve. Checks
     the first log lines, HOST_INFO, and the name over mDNS on this Mac.
  D. The track's guid, on the set as it was opened: reading the whole tree
     and listening to every leaf write nothing; a LISTEN on a guid sends
     nothing until a GET of it stores it. Then two save tests, each a NOTE
     line with the guid before and after and whether Live kept it (`kept`),
     never a FAIL: option A accepts that Live keeps neither (1A, 2026-12-09):
       SAVE.1  the guid alone, the set otherwise untouched: Cmd-S (does it
               write the file? its mtime before and after), close (did Live
               ask to save? the person at the Mac says), reopen: is the guid still there?
       SAVE.2  on a fresh copy, the guid plus one real change (track 2
               renamed through OSCQuery): Cmd-S, close, reopen: the same guid?
     The guid after a reopen is read from what the track stores, before any
     GET, since a GET would store a new one. LiveOSCQuery is not changed to
     force a save: the run reports what Live does. Last, on the copy saved
     with a change, a duplicated track is given a new guid, kept after a
     save. Cmd-S goes to Live through System Events; if macOS refuses it, the
     person at the Mac presses it. A set closes when the second copy opens.
     /tracks/<n>/guid_from_file (read only, decided 2026-11-26), checked
     beside each of these, its own lines GF.*: on the set as it opened (GF.1),
     false for a guid stored in this session (GF.2), after each reopen true
     exactly on the tracks that hold a guid of their own (GF.SAVE.1,
     GF.SAVE.2), and on the duplicate's set: false before and after Cmd-S,
     true on both tracks once saved with that change and reopened (GF.3).
  B. The settings, each written then read by a reload of the script (the
     .reload file, no dialog): name and ports, this machine only, a file it
     does not take, track_guid off, no file.
  C. The schema beside /live, written through OSCQuery: both trees read the
     same; one client listening to both addresses gets a change on each; a
     write of -6 dB on /tracks/1/volume, read back on display_value, with no
     echo to the writer; the fader's minimum; a device parameter from 0 to 1;
     enabled; play and stop; the tempo written over OSC on UDP 7121.
  F. The phase 1 bench, bench/phase1.py, against the installed copy, as
     checks/install.md, step 5, runs it by hand: one line per criterion; its
     output in the run's folder, phase1.txt, its JSON in bench/out/.
  E. Quits the Live it started (answer Don't Save: the set is a copy),
     puts Remote Scripts and the settings back (a bench lock is given back
     by its own command once the script ends), writes
     bench/out/offline-auto-<stamp>/result.json.

What stays manual, and why:

  - Every dialog: Live's (save changes, a crash report, its authorization),
    macOS's firewall prompt, and macOS asking to let the terminal control
    Live (System Events) the first time Cmd-S is sent. A script must not
    answer them; the person at the Mac does.
  - Whether Live asked to save when a set closes: Live gives no script a
    way to know whether its set counts as changed, and its dialog is not
    readable from here. The script asks, yes or no.

Questions go through files, not the terminal: the script writes
bench/out/offline-auto-question.json and waits (30 minutes at most, then
stops and restores) for bench/out/offline-auto-answer-<n>.txt, holding
the answer: y, n, or done.
  - Choosing LiveOSCQuery as a control surface, if Live's settings lost it:
    Live keeps the choice by name, so the archive under the same name is
    expected to be picked up; if it is not served in 3 minutes the script
    asks for it to be chosen, and waits.
  - Saving, if macOS refuses the keystroke: the script then asks for a press of
    Cmd-S in Live, and sees the file change.
  - What the screen shows (the fader at -6.0 dB): the script reads what
    Live's API gives (display_value, str_for_value), not the screen.
  - Max on the large set: tools/step4_max_auto.py --dir, on its own; another
    machine and a network change: outside the offline sheet.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402
import package  # noqa: E402

live.vendor_paths()
from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402

HOME = os.path.expanduser("~")
LIVE_APP = "/Applications/Ableton Live 12 Suite.app"
REMOTE = os.path.join(HOME, "Music", "Ableton", "User Library", "Remote Scripts")
TARGET = os.path.join(REMOTE, package.FOLDER)
SETTINGS = os.path.join(HOME, "Library", "Application Support", "LiveOSCQuery", "settings.json")
LOCK = os.environ.get("LIVEOSCQUERY_LOCK", "")             # the bench lock's directory; "" for none
LOCK_RUN = os.environ.get("LIVEOSCQUERY_LOCK_RUN", "")     # the command that takes it and runs a command
BASE_SET = os.path.join(HOME, "Music", "Ableton", "LiveOSCQuery-benches", "phase3-base-set Project")
OUT = os.path.join(ROOT, "bench", "out")
STATE = os.path.join(OUT, "offline-auto-state.json")
PORTS = (7120, 7121, 7220, 7221)
GUID = re.compile(r"^[0-9a-f]{32}$")
LISTED = ["CHANGELOG.md", "LICENSE.md", "Open the app.html", "README.md", "THIRD-PARTY.md", "__init__.py", "app", "docs",
          "vendor", "web"]


def lock_field(name):
    """A field of the bench lock's owner file (key=value lines), or ""."""
    try:
        for line in read_text(os.path.join(LOCK, "owner")).splitlines():
            if line.startswith(name + "="):
                return line[len(name) + 1:].strip()
    except OSError:
        pass
    return ""


def ancestors(pid=None):
    """The pids above this process, its parent first, up to but not including pid 1."""
    found, pid = [], os.getppid() if pid is None else pid
    while pid and pid > 1 and pid not in found:
        found.append(pid)
        out = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        pid = int(out) if out.isdigit() else 0
    return found


def held_for_us():
    """True when no bench lock is asked, or when it is held, on this machine, by a process above this run."""
    if not LOCK:
        return True
    if not os.path.isdir(LOCK):
        return False
    pid, host = lock_field("pid"), lock_field("host") or lock_field("hote")
    here = subprocess.run(["hostname"], capture_output=True, text=True).stdout.strip()
    return pid.isdigit() and host == here and int(pid) in ancestors()


def run_command(args="--yes"):
    """How to start the run: through the bench lock's command when one is set."""
    command = f".venv/bin/python tools/offline_auto.py {args}"
    return f"{LOCK_RUN} {command}" if LOCK_RUN else command


def say(text=""):
    print(time.strftime("%H:%M:%S"), " ", text, flush=True)


# Questions go through files, not the terminal: the script writes
# QUESTION and waits for ANSWER with its number, which holds the reply.
QUESTION = os.path.join(ROOT, "bench", "out", "offline-auto-question.json")
ANSWER = os.path.join(ROOT, "bench", "out", "offline-auto-answer-{n}.txt")
WAIT = 30 * 60              # seconds an answer may take before the run stops and restores
_asked = [0]


def channel(text, choices, wait=None):
    """Ask `text`; the answer, one of `choices`, read from ANSWER."""
    _asked[0] += 1
    n = _asked[0]
    path = ANSWER.format(n=n)
    if os.path.exists(path):
        os.remove(path)
    with open(QUESTION, "w", encoding="utf-8") as f:
        json.dump({"n": n, "question": text, "choices": choices, "answer_file": path}, f)
    say(f"QUESTION {n}: {text} [{'/'.join(choices)}]")
    end = time.monotonic() + (WAIT if wait is None else wait)
    while time.monotonic() < end:
        if os.path.exists(path):
            answer = read_text(path).strip().lower()
            os.remove(path)
            if answer in choices:
                if os.path.exists(QUESTION):
                    os.remove(QUESTION)
                say(f"ANSWER {n}: {answer}")
                return answer
            say(f"ANSWER {n} not understood: {answer!r}; expected one of {choices}")
        time.sleep(0.3)
    if os.path.exists(QUESTION):
        os.remove(QUESTION)
    raise RuntimeError(f"no answer to question {n} in {(WAIT if wait is None else wait) / 60:g} minutes")


def ask(question):
    """A yes or no question: True for yes."""
    return channel(question, ["y", "n"]) == "y"


def wait_enter(text):
    """Something the person at the Mac does, then says done."""
    channel(text, ["done"])


# --- pure helpers, tested in tests/test_offline_auto.py ----------------------

def bound(lsof_text, port):
    """The local addresses `lsof -nP -iTCP:<port> -sTCP:LISTEN` shows listening."""
    found = re.findall(r"TCP (\S+):%d \(LISTEN\)" % port, lsof_text)
    return sorted(set(found))


def live_processes(ps_text, app=LIVE_APP):
    """The pids of Live 12, from `ps -axo pid=,command=`."""
    binary = os.path.join(app, "Contents", "MacOS", "Live")
    return [int(line.split(None, 1)[0]) for line in ps_text.splitlines()
            if line.strip() and line.split(None, 1)[1:] and line.split(None, 1)[1].startswith(binary)]


def any_live(ps_text):
    """Any Ableton Live running, of any version: it would hold the ports or the log."""
    return [line.strip() for line in ps_text.splitlines() if re.search(r"Ableton Live [^/]*\.app/Contents/MacOS/Live", line)]


def find_log():
    """Live 12's Log.txt: tools/live.py would take the newest of any version, Live 13 Beta's included."""
    logs = glob.glob(os.path.join(HOME, "Library", "Preferences", "Ableton", "Live 12*", "Log.txt"))
    return max(logs, key=os.path.getmtime) if logs else None


def read_text(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        return f.read()


def is_guid(value):
    return isinstance(value, str) and bool(GUID.match(value))


# --- the device, through OSCQuery ---------------------------------------------

def http(path, port=7120, timeout=10):
    """(status, body as text), (None, reason) when nothing answers."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except (urllib.error.URLError, OSError) as e:
        return None, str(e)


def get_json(path, port=7120, timeout=30):
    status, body = http(path, port, timeout)
    if status != 200:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


def value(address, port=7120):
    doc = get_json(f"{address}?VALUE", port)
    return doc.get("VALUE", [None])[0] if isinstance(doc, dict) and doc.get("VALUE") else None


def from_file(n, port=7120):
    """/tracks/<n>/guid_from_file: True, False, or None when it is not served. Reading it stores nothing."""
    return value(f"/tracks/{n}/guid_from_file", port)


SUMMARY = re.compile(r"^(PROVEN|NOT PROVEN) +(\S.*)$")


def bench_summary(out):
    """[(status, criterion)] from the summary bench/phase1.py prints at its end."""
    return [(m[1], m[2].strip()) for m in map(SUMMARY.match, out.splitlines()) if m]


def from_file_agrees(stored_by_track, flags):
    """guid_from_file tells the truth about a set just opened: True on a track that holds a
    guid of its own, False on one that holds none or another track's (a copy's)."""
    expected, seen = [], set()
    for g in stored_by_track:
        expected.append(bool(g) and g not in seen)
        if g:
            seen.add(g)
    return list(flags) == expected, expected


def leaves(node):
    if "TYPE" in node and "FULL_PATH" in node:
        yield node["FULL_PATH"]
    for child in (node.get("CONTENTS") or {}).values():
        yield from leaves(child)


def tag_of(v):
    if isinstance(v, bool):
        return "T" if v else "F"
    return "i" if isinstance(v, int) else ("s" if isinstance(v, str) else "f")


class Client:
    """One WebSocket client: LISTEN, writes as OSC packets on the WebSocket, and what it receives.
    A context manager, as websockets 17 wants its connections: with Client() as c: ..."""

    def __init__(self, port=7120):
        self.port = port
        self.ws = None
        self._connect = None

    def __enter__(self):
        from websockets.sync.client import connect
        self._connect = connect(f"ws://127.0.0.1:{self.port}/", max_size=None, open_timeout=10)
        self.ws = self._connect.__enter__()
        return self

    def __exit__(self, *exc):
        return self._connect.__exit__(*exc)

    def listen(self, *addresses):
        for a in addresses:
            self.ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": a}))

    def write(self, address, v):
        self.ws.send(encode_message(address, (v,), tag_of(v)))

    def collect(self, seconds):
        got, end = [], time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            try:
                frame = self.ws.recv(timeout=left)
            except TimeoutError:
                break
            if isinstance(frame, bytes):
                got += [(m.address, tuple(m.args)) for m in decode_packet(frame)]
        return got


def udp_write(address, v, port=7121):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(encode_message(address, (v,), tag_of(v)), ("127.0.0.1", port))


def values_of(got, address):
    return [args[0] for a, args in got if a == address]


def dns_sd(seconds=4.0):
    p = subprocess.Popen(["dns-sd", "-B", "_oscjson._tcp"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    time.sleep(seconds)
    p.terminate()
    out, _ = p.communicate(timeout=5)
    return out


# --- the run ----------------------------------------------------------------

class Run:
    def __init__(self, a):
        self.a = a
        self.stamp = time.strftime("%Y%m%d-%H%M%S")
        self.dir = os.path.join(OUT, f"offline-auto-{self.stamp}")
        self.results = []
        self.state = {"dir": self.dir}
        self.log_path = None
        self.tail = None
        self.pid = None
        self.sets = []
        self.current = None

    # results
    def check(self, ident, what, ok, seen, expected=None):
        self.results.append({"id": ident, "what": what, "ok": ok, "seen": seen, "expected": expected})
        mark = {True: "PASS", False: "FAIL", None: "NOTE"}[ok]
        say(f"{mark}  {ident} {what}: {seen}" + (f"  (expected {expected})" if ok is False and expected is not None else ""))

    def save_state(self):
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1)

    # Live's side, where OSCQuery cannot see
    def lx(self, code, timeout=15.0):
        answer = live.execute(code, folder=TARGET, timeout=timeout)
        if not answer.get("ok"):
            raise RuntimeError(f"command on Live's thread failed: {answer.get('error')}")
        return answer.get("result")

    def stored(self):
        return self.lx('result = [t.get_data("liveoscquery.guid", None) for t in song.tracks]')

    def written(self):
        return self.lx("result = app.model.guids.written if app.model.guids else None")

    def ours(self):
        return self.tail.ours() if self.tail else []

    def tracebacks(self):
        return sum("Traceback" in line for line in self.ours())

    # Live itself
    def serving(self, port=7120, name="LiveOSCQuery", timeout=180.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            info = get_json("/?HOST_INFO", port, timeout=3)
            if info and info.get("NAME") == name:
                return info
            time.sleep(0.5)
        return None

    def start_live(self, set_path):
        say(f"starting Live 12 on {os.path.basename(set_path)}; answer its dialogs if it shows any")
        subprocess.run(["open", "-a", LIVE_APP, set_path], check=True)
        end = time.monotonic() + 60
        while time.monotonic() < end and not self.pid:
            pids = live_processes(subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout)
            self.pid = pids[0] if pids else None
            time.sleep(0.5)
        self.state["live_pid"] = self.pid
        self.save_state()
        if not self.pid:
            raise RuntimeError("Live 12 did not start")
        info = self.serving()
        while info is None:
            wait_enter("LiveOSCQuery does not serve: in Live, Settings, Link, Tempo & MIDI, choose LiveOSCQuery "
                       "in a Control Surface row, then say done")
            info = self.serving(timeout=60)
        return info

    def open_set(self, set_path, question=False):
        """Open `set_path` in the running Live: the open set closes. With `question`, the person at the Mac says
        whether Live asked to save the set it closed (True or False); else None."""
        mark = live.LogTail(self.log_path)
        closing = self.current
        say(f"opening {os.path.basename(set_path)}: if Live asks to save "
            f"{os.path.basename(closing) if closing else 'the set it closes'}, click Don't Save")
        subprocess.run(["open", "-a", LIVE_APP, set_path], check=True)
        found = mark.wait_for("tree:", 120.0)
        if not found:
            wait_enter(f"Is {os.path.basename(set_path)} open in Live? Say done once it is")
        self.current = set_path
        asked = ask(f"When {os.path.basename(closing)} closed, did Live ask whether to save it?") if question else None
        if self.serving(timeout=60) is None:
            raise RuntimeError("LiveOSCQuery does not serve after the set was opened")
        time.sleep(1.0)
        return asked

    def save(self, als):
        """Cmd-S to Live, then up to 10 s for the file to change. Facts, never an error: a set Live
        does not count as changed may not be written, and that is what is measured."""
        before = os.path.getmtime(als)
        script = [f'tell application "{os.path.basename(LIVE_APP)[:-4]}" to activate',
                  'delay 0.5', 'tell application "System Events" to keystroke "s" using command down']
        r = subprocess.run(["osascript"] + sum((["-e", line] for line in script), []), capture_output=True, text=True)
        by = "keystroke"
        if r.returncode != 0:
            say(f"macOS refused the keystroke: {r.stderr.strip()[:120]}")
            wait_enter(f"Click Live's window ({os.path.basename(als)} is open) and press Cmd-S once, then say done")
            by = "by hand"
        end = time.monotonic() + 10
        while time.monotonic() < end and os.path.getmtime(als) == before:
            time.sleep(0.3)
        after = os.path.getmtime(als)
        stamp = lambda t: time.strftime("%H:%M:%S", time.localtime(t))  # noqa: E731
        return {"cmd_s_by": by, "file_written": after != before,
                "mtime_before": stamp(before), "mtime_after": stamp(after)}

    def quit_live(self):
        if not self.pid:
            return True
        say("quitting the Live this script started: answer Don't Save if it asks (the set is a copy)")
        subprocess.run(["osascript", "-e", f'tell application "{os.path.basename(LIVE_APP)[:-4]}" to quit'],
                       capture_output=True, text=True)
        end = time.monotonic() + 180
        while time.monotonic() < end:
            if subprocess.run(["kill", "-0", str(self.pid)], capture_output=True).returncode != 0:
                self.pid = None
                self.state["live_pid"] = None
                self.save_state()
                return True
            time.sleep(0.5)
        return False

    # A. install
    def install(self):
        os.makedirs(os.path.join(self.dir, "backup"), exist_ok=True)
        target, paths = package.build(self.dir)
        digest = hashlib.sha256(read_text(target, "rb")).hexdigest()
        self.check("A.1", "archive built from HEAD", True,
                   f"{os.path.basename(target)}, {len(paths)} files, sha256 {digest[:16]}…")
        # A bench lock, if one is asked, is held for this run (checked by preflight): never taken nor given back here.
        if not held_for_us():
            raise RuntimeError("the bench lock (LIVEOSCQUERY_LOCK) is not held for this run")
        self.state.update(lock=False, installed=False, target_backup=None, settings_backup=None, live_pid=None)
        self.save_state()
        if os.path.lexists(TARGET):
            backup = os.path.join(self.dir, "backup", package.FOLDER)
            shutil.move(TARGET, backup)
            self.state["target_backup"] = backup
        if os.path.lexists(SETTINGS):
            backup = os.path.join(self.dir, "backup", "settings.json")
            shutil.move(SETTINGS, backup)
            self.state["settings_backup"] = backup
        self.state["installed"] = True
        self.save_state()
        with zipfile.ZipFile(target) as z:
            z.extractall(REMOTE)
        listing = sorted(os.listdir(TARGET))
        self.check("A.2", "installed folder", listing == LISTED, " ".join(listing), " ".join(LISTED))
        for name in ("guid-check", "other", "change"):
            dest = os.path.join(self.dir, f"{name} Project")
            shutil.copytree(BASE_SET, dest, ignore=shutil.ignore_patterns("Backup", "test.als"))
            als = os.path.join(dest, f"{name}.als")
            os.rename(os.path.join(dest, "phase3-base-set.als"), als)
            self.sets.append(als)
        self.log_path = find_log()
        self.tail = live.LogTail(self.log_path)
        info = self.start_live(self.sets[0])
        self.current = self.sets[0]
        self.check("A.3", "HOST_INFO", info.get("OSC_PORT") == 7121, {k: info.get(k) for k in ("NAME", "OSC_PORT")})
        lines = self.ours()
        version = package.version()
        for needle in ("settings: no file at ~/Library/Application Support/LiveOSCQuery/settings.json, defaults used",
                       f"LiveOSCQuery: LiveOSCQuery {version}",
                       "serving LiveOSCQuery: HTTP and WebSocket on port 7120, OSC over UDP on port 7121"):
            self.check("A.4", "log line", any(needle in line for line in lines), needle)
        diagnosis = [line for line in lines if "diagnosis:" in line]
        self.check("A.5", "packages from the installed folder",
                   bool(diagnosis) and "Remote Scripts/LiveOSCQuery/vendor" in diagnosis[-1],
                   diagnosis[-1][-160:] if diagnosis else "no diagnosis line")
        shown = dns_sd()
        self.check("A.6", "found by name over mDNS on this Mac", None,
                   "Add ... LiveOSCQuery" if re.search(r"Add .*LiveOSCQuery", shown) else "not seen by dns-sd")

    # D. the guid
    def guid(self):
        first = self.stored()
        self.check("D.0", "what the tracks store when the set opens", None, first)
        before = self.written()
        status, body = http("/", timeout=120)
        tree = json.loads(body) if status == 200 else {}
        everything = list(leaves(tree))
        with Client() as c:
            c.listen(*everything)
            got = c.collect(6.0)
        guids_seen = [a for a, _ in got if a.endswith("/guid")]
        self.check("D.1", "GET / and LISTEN on every leaf write no guid",
                   status == 200 and not guids_seen and self.written() == before and self.stored() == first,
                   f"{len(everything)} leaves listened, guid values received {len(guids_seen)}, "
                   f"guids written {self.written() - before}")
        flags = [from_file(n) for n in range(1, len(first or []) + 1)]
        agrees, expected = from_file_agrees(first or [], flags)
        self.check("GF.1", "guid_from_file on the set as it opened, and reading it writes nothing",
                   agrees and self.written() == before and self.stored() == first,
                   {"stored": first, "guid_from_file": flags}, expected)
        asked = self.open_set(self.sets[1], question=True)
        self.check("D.1", "Live asked to save the set after reading and listening", asked is False,
                   "asked" if asked else "not asked", "not asked")
        self.open_set(self.sets[0])

        with Client() as c:
            c.listen("/tracks/1/guid")
            early = values_of(c.collect(3.0), "/tracks/1/guid")
            g1 = value("/tracks/1/guid")
            late = values_of(c.collect(3.0), "/tracks/1/guid")
        self.check("D.2", "LISTEN sends nothing before the GET", early == [], early, [])
        self.check("D.2", "GET ?VALUE gives a guid", is_guid(g1), g1)
        self.check("D.2", "the listener receives it once stored", late == [g1], late, [g1])
        self.check("D.2", "stored in track 1", (self.stored() or [None])[0] == g1, self.stored())
        self.check("GF.2", "a guid stored in this session: guid_from_file false", from_file(1) is False,
                   from_file(1), False)
        self.save_alone(g1)
        self.save_with_change()
        self.duplicate()

    def kept(self, als, ident, what, guid_before, extra, note=False):
        """Close `als` (Live asked to save it? the person at the Mac says), open it again, and read what track 1 stores,
        on Live's side and before any GET: a GET of a guid not stored would store a new one.
        With note, what Live kept is recorded (`kept`) and nothing passes or fails on it."""
        asked = self.open_set(self.sets[1], question=True)
        self.open_set(als)
        stored = self.stored() or [None]
        guid_after = stored[0]
        flags = [from_file(n) for n in range(1, len(stored) + 1)]       # stores nothing: after stored()
        facts = dict(extra, guid_before=guid_before, guid_after=guid_after, kept=guid_after == guid_before,
                     asked_to_save_on_close=asked)
        self.check(ident, what, None if note else facts["kept"], facts)
        agrees, expected = from_file_agrees(stored, flags)
        self.check(f"GF.{ident}", "after reopen, guid_from_file says what the set holds", agrees,
                   {"stored": stored, "guid_from_file": flags}, expected)
        return facts

    # SAVE.1 and SAVE.2 measure what Live keeps; option A accepts that it keeps neither a guid
    # alone nor a rename through the API (docs/track-identity.md). Notes since 2026-12-09 (1A):
    # they say what Live did and fail nothing. GF.SAVE.1 and GF.SAVE.2 stay checks.
    def save_alone(self, g1):
        """SAVE.1: the guid alone, the set otherwise untouched, then Cmd-S, close, reopen."""
        facts = self.save(self.sets[0])
        self.check("SAVE.1", "Cmd-S wrote the file, guid alone", None, facts)
        self.kept(self.sets[0], "SAVE.1", "guid alone, set otherwise untouched: the same guid after reopen?",
                  g1, facts, note=True)

    def save_with_change(self):
        """SAVE.2: on a fresh copy, the guid plus one real change (a track's name, through
        OSCQuery), then Cmd-S, close, reopen."""
        self.open_set(self.sets[2])
        g = value("/tracks/1/guid")
        name = "LiveOSCQuery save test"
        with Client() as c:
            c.write("/tracks/2/name", name)
            time.sleep(0.8)
        changed = value("/tracks/2/name")
        facts = self.save(self.sets[2])
        facts.update(change="/tracks/2/name", name_before_save=changed)
        self.check("SAVE.2", "Cmd-S wrote the file, guid plus one change", None, facts)
        facts = self.kept(self.sets[2], "SAVE.2", "guid plus one real change: the same guid after reopen?", g,
                          facts, note=True)
        after = value("/tracks/2/name")
        self.check("SAVE.2", "the change itself kept after reopen?", None,
                   {"kept": after == name, "after": after, "written": name})

    def duplicate(self):
        """D.3, on the copy saved with a change: a duplicated track is given a new guid."""
        first = self.stored()
        g1 = value("/tracks/1/guid")
        with Client() as c:
            c.write("/live/duplicate_track", 0)
            time.sleep(0.5)
        end = time.monotonic() + 15
        g2, copied = None, None
        while time.monotonic() < end and not is_guid(g2):
            time.sleep(0.5)
            copied = self.stored()
            g2 = value("/tracks/2/guid") if len(copied or []) > len(first or []) else None
        self.check("D.3", "what the copy stored before it was read", None,
                   f"track 2 held {'track 1’s guid: Live copies the data' if copied and copied[1] == g1 else copied[1] if copied else None}")
        g1b = value("/tracks/1/guid")
        self.check("D.3", "the duplicate is given a new guid", is_guid(g2) and g2 != g1 and g1b == g1,
                   f"track 1 {g1b}, track 2 {g2}")
        before_save = [from_file(1), from_file(2)]
        facts = self.save(self.sets[2])
        after_save = [from_file(1), from_file(2)]
        self.check("GF.3", "track 1 and its copy, before Cmd-S", None, before_save,
                   "[False, False] if track 1's guid was stored in this session")
        self.check("GF.3", "after Cmd-S, before reopen: still false (known only when a set opens)",
                   after_save == before_save, after_save, before_save)
        self.open_set(self.sets[1])
        self.open_set(self.sets[2])
        kept = (self.stored() or [None, None])[:2]
        self.check("D.3", "both kept after save and reopen", kept == [g1, g2], dict(facts, stored=kept), [g1, g2])
        reopened = [from_file(1), from_file(2)]
        self.check("GF.3", "saved with a change Live counts, reopened: guid_from_file true on both",
                   reopened == [True, True] if kept == [g1, g2] else None, reopened, [True, True])

    # B. the settings
    def setting(self, text, needle):
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        if text is None:
            if os.path.exists(SETTINGS):
                os.remove(SETTINGS)
        else:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                f.write(text)
        ok, lines = live.reload(TARGET, self.log_path, 60.0)
        time.sleep(1.5)
        found = [line for line in lines if needle in line]
        return ok, lines, found

    def settings(self):
        ok, lines, found = self.setting('{"name": "LiveOSCQuery-check", "http_port": 7220, "osc_port": 7221}\n',
                                        "read: name 'LiveOSCQuery-check', http_port 7220, osc_port 7221")
        info = self.serving(7220, "LiveOSCQuery-check", 30)
        self.check("B.1", "name and ports", bool(found) and info is not None and info.get("OSC_PORT") == 7221
                   and http("/?HOST_INFO", 7120, 3)[0] is None, info and {k: info.get(k) for k in ("NAME", "OSC_PORT")})
        self.check("B.1", "the new name over mDNS on this Mac", None,
                   "seen" if "LiveOSCQuery-check" in dns_sd() else "not seen by dns-sd")
        ok, lines, found = self.setting('{"network": "this machine"}\n', "read: network 'this machine'")
        self.serving(timeout=30)
        listening = bound(subprocess.run(["lsof", "-nP", "-iTCP:7120", "-sTCP:LISTEN"],
                                         capture_output=True, text=True).stdout, 7120)
        self.check("B.2", "this machine only", bool(found) and listening and "*" not in listening, listening)
        ok, lines, found = self.setting('{"name": "a.b", "http_port": 80, "colour": 1\n', "is not JSON")
        info = self.serving(timeout=30)
        self.check("B.3", "a file that is not JSON", bool(found) and info is not None, found[:1])
        ok, lines, _ = self.setting('{"name": "a.b", "http_port": 80, "colour": 1}\n', "settings:")
        said = [line for line in lines if "settings:" in line]
        keys = all(any(k in line for line in said) for k in ("'colour'", "name =", "http_port ="))
        self.check("B.3", "each value it does not take, said", keys and self.serving(timeout=30) is not None,
                   [line.split("LiveOSCQuery: ")[-1][:90] for line in said])
        ok, lines, found = self.setting('{"track_guid": false}\n', "read: track_guid False")
        self.serving(timeout=30)
        status, _ = http("/tracks/1/guid?VALUE")
        status_f, _ = http("/tracks/1/guid_from_file?VALUE")
        contents = (get_json("/tracks/1") or {}).get("CONTENTS", {})
        self.check("B.4", "track_guid off", bool(found) and status != 200 and status_f != 200
                   and "guid" not in contents and "guid_from_file" not in contents,
                   f"GET status {status} and {status_f}; in /tracks/1: guid {'guid' in contents}, "
                   f"guid_from_file {'guid_from_file' in contents}")
        ok, lines, found = self.setting(None, "settings: no file at")
        self.check("B.5", "no file: defaults", bool(found) and self.serving(timeout=30) is not None, found[:1])

    # F. the phase 1 bench against the installed copy
    def bench(self):
        """checks/install.md, step 5: bench/phase1.py on the installed archive, as it is run by
        hand; one line per criterion, its output kept in the run's folder, its JSON in bench/out/."""
        os.makedirs(self.dir, exist_ok=True)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "bench", "phase1.py"), "--dir", TARGET,
                            "--log", self.log_path], capture_output=True, text=True, timeout=900)
        with open(os.path.join(self.dir, "phase1.txt"), "w", encoding="utf-8") as f:
            f.write(r.stdout + r.stderr)
        summary = bench_summary(r.stdout)
        for status, criterion in summary:
            self.check("F", criterion, status == "PROVEN", status, "PROVEN")
        if not summary:
            self.check("F", "the phase 1 bench ran to its summary", False, (r.stdout + r.stderr)[-300:])

    # C. the schema beside /live
    def schema(self):
        pairs = [("/transport/tempo", "/live/tempo"),
                 ("/tracks/1/volume", "/live/tracks/0/mixer_device/volume/display_value")]
        for mine, lom in pairs:
            a, b = value(mine), value(lom)
            self.check("C.1", f"{mine} reads as {lom}", a is not None and b is not None and abs(a - b) < 1e-3, [a, b])
        vol, disp = "/tracks/1/volume", "/live/tracks/0/mixer_device/volume/display_value"
        with Client() as x, Client() as w:
            self.writes(x, w, vol, disp)


    def writes(self, x, w, vol, disp):
        """C.2 to C.8: x listens to both volume addresses, w writes."""
        x.listen(vol, disp)
        w.listen(vol)
        x.collect(1.0), w.collect(1.0)
        w.write("/live/tracks/0/mixer_device/volume/value", 0.5)
        got = x.collect(2.0)
        a, b = values_of(got, vol), values_of(got, disp)
        self.check("C.2", "one listener, both addresses", bool(a) and bool(b) and abs(a[-1] - b[-1]) < 1e-3, [a, b])
        w.collect(1.0)
        w.write(vol, -6.0)
        echo = values_of(w.collect(2.0), vol)
        seen = x.collect(0.5)
        shown = self.lx("v = song.tracks[0].mixer_device.volume\n"
                        "result = [v.value, v.display_value, v.str_for_value(v.value)]")
        self.check("C.3", "-6 dB written, read in Live", abs(shown[1] - -6.0) < 0.05, shown, "display_value -6.0")
        self.check("C.3", "no echo to the writer", echo == [], echo, [])
        self.check("C.3", "the other client hears it", values_of(seen, disp) != [] or values_of(got, disp) != [],
                   values_of(seen, disp))
        w.write(vol, -70.0)
        time.sleep(1.0)
        low = self.lx("v = song.tracks[0].mixer_device.volume\nresult = [v.value, v.min, v.display_value]")
        status, body = http(f"{disp}?VALUE")
        self.check("C.4", "-70 sets the fader to its minimum", abs(low[0] - low[1]) < 1e-6 and value(vol) == -70.0,
                   f"value {low[0]} min {low[1]}; /tracks/1/volume {value(vol)}; display_value served as {body}")
        w.write(vol, 0.0)
        time.sleep(0.5)
        param = "/tracks/1/fx/1/params/1"
        node = get_json("/live/tracks/0/devices/0/parameters/1/value") or {}
        rng = (node.get("RANGE") or [{}])[0]
        w.write(param, 0.5)
        time.sleep(1.0)
        got_value = value("/live/tracks/0/devices/0/parameters/1/value")
        lo, hi = rng.get("MIN"), rng.get("MAX")
        self.check("C.5", "a device parameter, 0.5 is halfway",
                   None if lo is None else abs(got_value - (lo + 0.5 * (hi - lo))) <= max(1.0, (hi - lo) / 100),
                   f"range {lo} to {hi}, value {got_value}")
        enabled = "/live/tracks/0/devices/0/parameters/0/value"
        w.write("/tracks/1/fx/1/enabled", False)
        time.sleep(0.8)
        off = value(enabled)
        w.write("/tracks/1/fx/1/enabled", True)
        time.sleep(0.8)
        on = value(enabled)
        self.check("C.6", "enabled is Device On", off is not None and on is not None and off < on, [off, on])
        w.write("/transport/play", True)
        time.sleep(1.0)
        playing = value("/live/is_playing")
        w.write("/transport/stop", True)
        time.sleep(1.0)
        stopped = value("/live/is_playing")
        w.write("/transport/stop", False)
        time.sleep(0.8)
        still = value("/live/is_playing")
        self.check("C.7", "play, stop, and stop false does nothing", [playing, stopped, still] == [True, False, False],
                   [playing, stopped, still], [True, False, False])
        tempo = value("/live/tempo")
        udp_write("/transport/tempo", 133.0)
        time.sleep(1.0)
        self.check("C.8", "/transport/tempo written over OSC, UDP 7121", value("/live/tempo") == 133.0,
                   value("/live/tempo"), 133.0)
        w.write("/live/tempo", tempo)

    def write_result(self, failed):
        verdict = "PASSED" if not failed and all(r["ok"] is not False for r in self.results) else "NOT PASSED"
        out = {"stamp": self.stamp, "commit": package.git("rev-parse", "--short", "HEAD").strip(),
               "verdict": verdict, "stopped": failed, "results": self.results}
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, "result.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1, default=str)
        return verdict

    # the whole run
    def run(self):
        sections = [("A", self.install), ("D", self.guid), ("B", self.settings), ("C", self.schema),
                    ("F", self.bench)]
        failed = None
        try:
            for name, step in sections:
                say(f"--- {name}")
                step()
        except Exception as e:
            failed = f"{type(e).__name__}: {e}"
            say(f"STOPPED: {failed}")
        finally:
            if self.tail:
                self.check("E.1", "no traceback in LiveOSCQuery's lines", self.tracebacks() == 0, self.tracebacks())
            self.write_result(failed)           # before anything that may wait on an answer
            quit_ok = self.quit_live()
            if not quit_ok:
                try:
                    wait_enter("Live did not quit: quit it (Don't Save), then say done")
                    quit_ok = self.quit_live()
                except RuntimeError as e:
                    say(str(e))
            if quit_ok:
                restore(self.state)
            else:
                say("Live still runs: nothing put back; quit Live, then run --restore "
                    "(a bench lock is given back by its own command when this script ends)")
        verdict = self.write_result(failed)
        say(f"{verdict}: {sum(r['ok'] is True for r in self.results)} passed, "
            f"{sum(r['ok'] is False for r in self.results)} failed, {sum(r['ok'] is None for r in self.results)} noted")
        say(f"figures: {os.path.relpath(self.dir, ROOT)}/result.json")
        return 0 if verdict == "PASSED" else 1


def restore(state):
    """Put back what a run moved, from its state; safe to call twice."""
    done = []
    if state.get("installed"):
        if os.path.lexists(TARGET) and not os.path.islink(TARGET):
            shutil.rmtree(TARGET)
        backup = state.get("target_backup")
        if backup and os.path.lexists(backup) and not os.path.lexists(TARGET):
            shutil.move(backup, TARGET)
            done.append(f"Remote Scripts/LiveOSCQuery back: {os.readlink(TARGET) if os.path.islink(TARGET) else 'a folder'}")
        if os.path.exists(SETTINGS):
            os.remove(SETTINGS)
        backup = state.get("settings_backup")
        if backup and os.path.exists(backup):
            shutil.move(backup, SETTINGS)
            done.append("settings.json back")
        state["installed"] = False
    if state.get("lock") and os.path.isdir(LOCK):
        shutil.rmtree(LOCK)
        state["lock"] = False
        done.append("bench lock given back")
    if os.path.exists(STATE):
        os.remove(STATE)
    if os.path.exists(QUESTION):
        os.remove(QUESTION)
    for line in done:
        say(line)


def preflight(dry_run=False):
    """(problems, facts): what would stop a run, and what was found. Changes nothing.

    A run needs the bench lock held for it, when one is asked (LIVEOSCQUERY_LOCK);
    a dry run, outside the lock, only says how to start the run."""
    problems, facts = [], {}
    ps = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    if not os.path.isfile(os.path.join(LIVE_APP, "Contents", "MacOS", "Live")):
        problems.append(f"no Live 12 at {LIVE_APP}")
    running = any_live(ps)
    if running:
        problems.append("a Live is running: this script quits only the Live it starts; quit it first")
    facts["live_running"] = running
    if not LOCK:
        facts["lock"] = "none asked (LIVEOSCQUERY_LOCK unset)"
    elif held_for_us():
        facts["lock"] = f"held for this run ({lock_field('motif')})"
    elif os.path.exists(LOCK):
        owner = (f"{lock_field('session')}: {lock_field('motif')}" if lock_field("session")
                 else read_text(os.path.join(LOCK, "owner")).strip() if os.path.exists(os.path.join(LOCK, "owner"))
                 else "no owner file")
        problems.append(f"the bench lock is held by another: {owner}")
    elif dry_run:
        facts["lock"] = f"free; the run goes through the lock's command: {run_command()}"
    else:
        problems.append(f"not started by the command that takes the bench lock: {run_command()}")
    if os.path.exists(STATE):
        problems.append(f"an earlier run did not finish: {STATE}; run --restore")
    for port in PORTS:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                problems.append(f"port {port} is taken")
    changed = package.changed(package.files())
    if changed:
        problems.append(f"files of the archive changed and not committed: {', '.join(changed[:5])}")
    facts["archive_files"] = len(package.files())
    if not os.path.isfile(os.path.join(BASE_SET, "phase3-base-set.als")):
        problems.append(f"no base set at {BASE_SET}")
    facts["remote_scripts"] = (f"link to {os.readlink(TARGET)}" if os.path.islink(TARGET)
                               else "a folder" if os.path.isdir(TARGET) else "nothing")
    facts["settings"] = "present" if os.path.exists(SETTINGS) else "none"
    facts["log"] = find_log()
    if not facts["log"]:
        problems.append("no Live 12 Log.txt")
    for tool in ("osascript", "lsof", "dns-sd", "open"):
        if not shutil.which(tool):
            problems.append(f"no {tool}")
    try:
        from websockets.sync.client import connect  # noqa: F401
    except ImportError as e:
        problems.append(f"the vendored websockets does not import: {e}")
    return problems, facts


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="check what the run needs; start nothing, change nothing")
    p.add_argument("--restore", action="store_true", help="put back what an interrupted run left")
    p.add_argument("--yes", action="store_true", help="someone is at the Mac: do not ask before starting")
    a = p.parse_args()
    a.answer = None

    if a.restore:
        if not os.path.exists(STATE):
            say("nothing to restore")
            return 0
        state = json.loads(read_text(STATE))
        pid = state.get("live_pid")
        if pid and subprocess.run(["kill", "-0", str(pid)], capture_output=True).returncode == 0:
            say(f"the Live this script started (pid {pid}) still runs: quit it first")
            return 1
        restore(state)
        return 0

    problems, facts = preflight(dry_run=a.dry_run)
    for k, v in facts.items():
        say(f"{k}: {v}")
    if a.dry_run:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            if not package.changed(package.files()):
                target, paths = package.build(tmp)
                say(f"archive: {os.path.basename(target)}, {len(paths)} files (built in a temporary folder, removed)")
        say("the run would: A install and start Live 12 on a copy of the base set; D the guid; B the settings; "
            "C the schema beside /live; F the phase 1 bench on the installed copy; "
            "E quit that Live and put everything back")
        for problem in problems:
            say(f"PROBLEM: {problem}")
        say("dry run: READY" if not problems else "dry run: NOT READY")
        return 0 if not problems else 1
    if problems:
        for problem in problems:
            say(f"STOPPED: {problem}")
        return 1
    if not a.yes:
        say("start with --yes, once Julien Bayle is at the Mac and has said so")
        return 1
    return Run(a).run()


if __name__ == "__main__":
    sys.exit(main())
