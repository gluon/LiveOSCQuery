# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The script starts on a Python without ctypes, and without ifaddr at all.

Live's Python on Windows has neither ctypes nor _ctypes (Live 12.4.17): the
ifaddr of vendor/ cannot be imported there, and up to 0.1.2 app/paths.py
failed on `import ctypes`, so nothing started. Here the app runs in a
process of its own, against tools/fake_live.py's song, with those modules
refused by an import hook placed before any import of the app:

- without ctypes and _ctypes, ifaddr is the package of app/without_ctypes,
  the device answers over HTTP, the WebSocket and OSC, and it is announced;
- with an ifaddr whose get_adapters() raises, or no ifaddr at all, the
  server starts all the same and the log says that the announcement is
  missing.

This does not prove Windows: Live's Python there misses other modules too.

    .venv/bin/python -m unittest tests.test_without_ctypes
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402

live.vendor_paths()

from prism_oscquery.osc import decode_packet, encode_message  # noqa: E402
from websockets.sync.client import connect  # noqa: E402

CHILD = r"""
import importlib.abc, os, signal, sys, time, types
root, mode, name, http_port, osc_port, log_path = sys.argv[1:7]

class Refuse(importlib.abc.MetaPathFinder):
    def __init__(self, names):
        self.names = names
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in self.names:
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        return None

refused = {"no-ctypes": {"ctypes", "_ctypes"}, "no-ifaddr": {"ctypes", "_ctypes", "ifaddr"}}.get(mode, set())
for loaded in [n for n in sys.modules if n.split(".")[0] in refused]:
    del sys.modules[loaded]
sys.meta_path.insert(0, Refuse(refused))
try:
    import ctypes
    print("ctypes:", "importable", flush=True)
except ImportError:
    print("ctypes:", "refused", flush=True)

sys.path.insert(0, root)
sys.path.insert(0, os.path.join(root, "tools"))
import fake_live
import app as app_package
from app import paths
if mode == "raising":
    # an ifaddr that zeroconf and the core import, whose adapters cannot be read
    broken = types.ModuleType("ifaddr")
    def get_adapters(include_unconfigured=False):
        raise OSError("the adapters cannot be read")
    broken.get_adapters, broken.Adapter, broken.IP = get_adapters, object, object
    sys.modules["ifaddr"] = broken
print("without ctypes:", getattr(paths, "without_ctypes", lambda: None)(), flush=True)
host = fake_live.Host(log_path)
app = app_package.create(host, name=name, http_port=int(http_port), osc_port=int(osc_port))
stop = []
signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
end = time.monotonic() + 60
while not stop and time.monotonic() < end:
    app.tick()
    time.sleep(0.05)
app.disconnect()
"""


def free_port(kind):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Child:
    """The app in a process of its own, ctypes, _ctypes or ifaddr refused."""

    def __init__(self, mode):
        self.dir = tempfile.TemporaryDirectory()
        self.name = f"LiveOSCQuery-test-{os.getpid()}-{mode}"
        self.http, self.osc = free_port(socket.SOCK_STREAM), free_port(socket.SOCK_DGRAM)
        self.log_path = os.path.join(self.dir.name, "Log.txt")
        self.out = None
        open(self.log_path, "w").close()
        self.process = subprocess.Popen(
            [sys.executable, "-I", "-c", CHILD, ROOT, mode, self.name, str(self.http), str(self.osc),
             self.log_path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def log(self):
        with open(self.log_path, encoding="utf-8") as f:
            return f.read()

    def wait_for(self, text, seconds=15.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if text in self.log():
                return True
            if self.process.poll() is not None:
                break
            time.sleep(0.1)
        return text in self.log()

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.http}{path}", timeout=5) as r:
            return r.status, json.loads(r.read())

    def close(self):
        if self.out is not None:
            return self.out
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.out = self.process.stdout.read()
        self.process.stdout.close()
        self.dir.cleanup()
        return self.out


class WithoutCtypes(unittest.TestCase):
    def start(self, mode):
        child = Child(mode)
        self.addCleanup(child.close)
        started = child.wait_for("serving ")
        self.assertTrue(started, child.log() + (child.close() if child.process.poll() is not None else ""))
        return child

    def first_answer(self, child, path):
        """The port opens just before the tree is published (app/main.py): a 404 of that moment is asked again,
        and so is the 503 of a set that is being read (tests/test_starting.py)."""
        end = time.monotonic() + 5
        while True:
            try:
                return child.get(path)
            except urllib.error.HTTPError as e:
                if e.code not in (404, 503) or time.monotonic() > end:
                    raise
            time.sleep(0.02)

    def assert_answers(self, child):
        """HTTP, then a WebSocket LISTEN that receives the value an OSC write sets."""
        self.assertEqual(self.first_answer(child, "/live/tempo?VALUE"), (200, {"VALUE": [120.0]}))
        with connect(f"ws://127.0.0.1:{child.http}", open_timeout=5) as ws:
            ws.send(json.dumps({"COMMAND": "LISTEN", "DATA": "/live/tempo"}))
            time.sleep(0.3)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                udp.sendto(encode_message("/live/tempo", [133.0]), ("127.0.0.1", child.osc))
            end, seen = time.monotonic() + 5, None
            while time.monotonic() < end and seen is None:
                frame = ws.recv(timeout=max(0.1, end - time.monotonic()))
                if isinstance(frame, bytes):
                    for m in decode_packet(frame):
                        if m.address == "/live/tempo":
                            seen = m.args[0]
        self.assertAlmostEqual(seen, 133.0, places=3)
        self.assertEqual(child.get("/live/tempo?VALUE"), (200, {"VALUE": [133.0]}))

    def test_without_ctypes_it_starts_answers_and_is_announced(self):
        child = self.start("no-ctypes")
        self.assert_answers(child)
        self.assertTrue(child.wait_for(f"announcement: announced {child.name}"), child.log())
        log = child.log()
        self.assertIn("ifaddr: this Python has no ctypes", log)
        self.assertIn(os.path.join("app", "without_ctypes", "ifaddr"), log)    # the diagnosis line
        self.assertNotIn("announcement missing", log)
        out = child.close()
        self.assertIn("ctypes: refused", out)
        self.assertIn("without ctypes: True", out)

    def test_an_ifaddr_that_raises_does_not_stop_the_server(self):
        child = self.start("raising")
        self.assert_answers(child)
        self.assertTrue(child.wait_for("announcement missing: announcement failed (OSError: the adapters cannot be read;"),
                        child.log())
        self.assertIn(f"still answer at this machine's address, port {child.http}", child.log())

    def test_without_ifaddr_at_all_the_server_starts_and_says_so(self):
        child = self.start("no-ifaddr")
        self.assert_answers(child)
        log = child.log()
        self.assertIn("announcement missing: ifaddr could not be imported (ModuleNotFoundError", log)
        self.assertTrue(child.wait_for("announcement missing: zeroconf or ifaddr could not be imported"), log)
        self.assertNotIn("tdPyEnvManager", child.log())


class Package(unittest.TestCase):
    """app/without_ctypes/ifaddr, read as zeroconf and the core read ifaddr."""

    def setUp(self):
        import importlib.util
        path = os.path.join(ROOT, "app", "without_ctypes", "ifaddr", "__init__.py")
        spec = importlib.util.spec_from_file_location("socket_ifaddr", path)
        self.ifaddr = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.ifaddr)

    def test_one_adapter_per_address_named_after_it_read_at_each_call(self):
        from unittest import mock
        with mock.patch.object(socket, "gethostbyname_ex",
                               return_value=("pc", [], ["192.0.2.10", "198.51.100.4", "192.0.2.10"])):
            adapters = self.ifaddr.get_adapters()
        self.assertEqual([(a.name, a.nice_name, [(ip.ip, ip.is_IPv4, ip.is_IPv6) for ip in a.ips])
                          for a in adapters],
                         [("127.0.0.1", "127.0.0.1", [("127.0.0.1", True, False)]),
                          ("192.0.2.10", "192.0.2.10", [("192.0.2.10", True, False)]),
                          ("198.51.100.4", "198.51.100.4", [("198.51.100.4", True, False)])])
        with mock.patch.object(socket, "gethostbyname_ex", return_value=("pc", [], ["203.0.113.7"])):
            self.assertEqual([a.nice_name for a in self.ifaddr.get_adapters()], ["127.0.0.1", "203.0.113.7"])

    def test_a_name_that_does_not_resolve_leaves_loopback(self):
        from unittest import mock
        with mock.patch.object(socket, "gethostbyname_ex", side_effect=socket.gaierror(8, "not known")):
            self.assertEqual([a.nice_name for a in self.ifaddr.get_adapters()], ["127.0.0.1"])

    def test_the_core_reads_its_interfaces_from_it(self):
        from unittest import mock
        from prism_oscquery.net import announce
        with mock.patch.dict(sys.modules, {"ifaddr": self.ifaddr}), \
                mock.patch.object(socket, "gethostbyname_ex", return_value=("pc", [], ["192.0.2.10"])):
            self.assertEqual(announce.interfaces(), {"192.0.2.10": ["192.0.2.10"]})


if __name__ == "__main__":
    unittest.main()
