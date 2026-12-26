# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The app the device serves under /app/ (app/webapp.py).

A fixed list of files, read into memory when the script starts: no path a
client gives reaches the disk. /app/ is answered before the tree, and the
tree has nothing under /app. Every answer of the app carries its
Content-Security-Policy and nosniff, and no Access-Control-Allow-Origin.
Opened on this computer, /app/ shows the address to open on a tablet and
its QR code. The setting "app": false turns it off alone.

    .venv/bin/python -m unittest tests.test_app
"""

import builtins
import http.client
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live  # noqa: E402
import package  # noqa: E402

live.vendor_paths()

from prism_oscquery.net.host import log  # noqa: E402

from app import settings, webapp  # noqa: E402
from app.server import LiveServer  # noqa: E402

TEMPO = ("/live/tempo", "Float", False, False, 1, 20.0, 999.0, "", 120.0, None)


def device(app=True, leaves=(TEMPO,), added=("/live",), name="test", listen="localhost", interfaces=None):
    files = webapp.Files(ROOT) if app else None
    s = LiveServer(name, queue.SimpleQueue(), http_port=0, osc_port=0, listen=listen, announce=False, app=files)
    s._apply_tree({"generation": 1, "removed": [], "renamed": [], "added": list(added), "leaves": list(leaves),
                   "descriptions": {"/live": "Song"}, "changed": "/"})
    return s


def get(s, path, **headers):
    c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=10)
    c.putrequest("GET", path, skip_host="Host" in headers, skip_accept_encoding=True)
    for k, v in headers.items():
        c.putheader(k.replace("_", "-"), v)
    c.endheaders()
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, dict(r.getheaders()), body


def read(path):
    with open(os.path.join(ROOT, *path.split("/")), encoding="utf-8") as f:
        return f.read()


def source(name):
    with open(os.path.join(ROOT, *webapp.FILES[name].split("/")), "rb") as f:
        return f.read()


class Served(unittest.TestCase):
    def test_app_redirects_to_app_slash(self):
        s = device()
        with s.start():
            status, headers, _ = get(s, "/app")
            self.assertEqual((status, headers["Location"]), (301, "/app/"))
            self.assertEqual(get(s, "/app?x=1")[1]["Location"], "/app/?x=1")

    def test_each_file_of_the_list_as_it_is(self):
        s = device()
        with s.start():
            for name in webapp.FILES:
                status, headers, body = get(s, f"/app/{name}")
                self.assertEqual((status, body), (200, source(name)), name)
                self.assertEqual(headers["Content-Type"], webapp.kind(name), name)
                self.assertIn(headers["Content-Type"].split(";")[0], ("text/javascript", "text/css"))

    def test_each_mode_its_page_with_the_bar(self):
        s = device()
        with s.start():
            for mode, path in webapp.PAGES.items():
                status, headers, body = get(s, f"/app/{mode}")
                text, page = body.decode(), read(path)
                self.assertEqual((status, headers["Content-Type"]), (200, "text/html; charset=utf-8"), mode)
                self.assertEqual(text.count('<nav id="modes"'), 1)
                self.assertIn(f'<a href="{mode}" aria-current="page">', text)
                self.assertEqual(re.findall(r'<a href="(\w+)"', text)[:5], [m for m, _ in webapp.MODES])
                self.assertIn('<script type="module" src="app.js"></script>', text)
                self.assertIn(page[page.index("<body>") + 7:], text)       # the page itself, whole
                self.assertLess(text.index("</head>"), text.index('<nav id="modes"'))

    def test_app_slash_opens_the_mode_used_last(self):
        s = device()
        with s.start():
            status, _, body = get(s, "/app/")
            self.assertEqual(status, 200)
            self.assertIn(b'<script type="module" src="app.js"></script>', body)
            self.assertEqual(get(s, "/app/index.html")[2], body)
            self.assertEqual(get(s, "/app/grid.html")[0], 404)

    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_the_memory_of_the_mode(self):
        """web/app.js, run in Node with a browser's location and localStorage."""
        code = """
            const kept = new Map(), went = [];
            const run = async (path, n) => {
              globalThis.location = { pathname: path, search: "", replace: to => went.push(to) };
              Object.defineProperty(globalThis, "localStorage", { configurable: true,      // Node 24 has one of its own
                value: { getItem: k => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v) } });
              await import(`data:text/javascript,${encodeURIComponent(process.argv[1])}//${n}`);    // a module, run each time
            };
            await run("/app/", 1);              // the first time
            await run("/app/mixer", 2);
            await run("/app/", 3);
            await run("/app/tablet", 4);
            await run("/app/", 5);
            await run("/app/nothing", 6);
            console.log(JSON.stringify(went));
        """
        done = subprocess.run(["node", "--input-type=module", "-e", code, read("web/app.js")],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), ["grid", "mixer", "tablet", "tablet"])

    def test_nothing_is_written_in_the_pages(self):
        """No script, style or handler in the HTML, nor HTML made from a value in the code:
        the Content-Security-Policy refuses the first, a name in a set must stay text."""
        for path in webapp.PAGES.values():
            page = read(path)
            self.assertEqual(len(re.findall(r"<script[^>]*>", page)), 1, path)
            self.assertRegex(page, r'<script type="module" src="\w+\.js"></script>')
            self.assertNotRegex(page, r"<style|\sstyle=|\son\w+=", path)
        for name, path in webapp.FILES.items():
            if name.endswith(".js"):
                self.assertNotRegex(read(path), r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function", path)

    def test_the_security_headers_on_every_answer_of_the_app(self):
        s = device()
        with s.start():
            for path in ("/app/", "/app/oscquery.js", "/app/app.css", "/app/nothing", "/app"):
                status, headers, _ = get(s, path)
                self.assertEqual(headers["X-Content-Type-Options"], "nosniff", path)
                self.assertNotIn("Access-Control-Allow-Origin", headers, path)
                csp = headers["Content-Security-Policy"]
                for part in ("default-src 'none'", "script-src 'self'", "style-src 'self'",
                             "frame-ancestors 'none'", "form-action 'none'"):
                    self.assertIn(part, csp, path)
                self.assertNotIn("unsafe", csp)

    def test_nosniff_on_the_tree_s_answers_too(self):
        s = device()
        with s.start():
            for path in ("/live/tempo?VALUE", "/live", "/?HOST_INFO", "/nothing"):
                self.assertEqual(get(s, path)[1].get("X-Content-Type-Options"), "nosniff", path)

    def test_the_websocket_s_origin_in_the_policy_only_for_a_plain_host(self):
        self.assertIn("connect-src 'self' ws://studio.local:7120;", webapp.policy("Studio.local:7120"))
        self.assertIn("connect-src 'self' ws://[::1]:7120;", webapp.policy("[::1]:7120"))
        for host in ("a;b.local", "x.local script-src *", "a b.local", "", None):
            self.assertIn("connect-src 'self';", webapp.policy(host), host)

    def test_an_etag_and_304(self):
        s = device()
        with s.start():
            _, headers, _ = get(s, "/app/oscquery.js")
            status, _, body = get(s, "/app/oscquery.js", If_None_Match=headers["ETag"])
            self.assertEqual((status, body), (304, b""))


class Disk(unittest.TestCase):
    def test_no_path_from_a_client_reaches_the_disk(self):
        s = device()
        opened = []
        real = builtins.open

        def watch(path, *args, **kwargs):
            opened.append(path)
            return real(path, *args, **kwargs)
        with s.start(), mock.patch("builtins.open", watch):
            for path in ("/app/../app/settings.py", "/app/%2e%2e/app/settings.py", "/app//etc/passwd",
                         "/app/web/oscquery.js", "/app/check.html", "/app/README.md", "/app/..%2fREADME.md",
                         "/app/oscquery.js/", "/app/OSCQUERY.JS", "/app/%00"):
                self.assertEqual(get(s, path)[0], 404, path)
            self.assertEqual(get(s, "/app/oscquery.js")[0], 200)
        self.assertEqual(opened, [])

    def test_only_the_files_of_the_list_are_read(self):
        opened = []
        real = builtins.open

        def watch(path, *args, **kwargs):
            opened.append(os.path.relpath(path, ROOT).replace(os.sep, "/"))
            return real(path, *args, **kwargs)
        with mock.patch("builtins.open", watch):
            webapp.Files(ROOT)
        self.assertEqual(sorted(opened), sorted([*webapp.FILES.values(), *webapp.PAGES.values()]))

    def test_a_missing_file_is_logged_and_not_served(self):
        said = []
        files = webapp.Files(ROOT, {"a.js": "web/oscquery.js", "b.js": "web/none.js"}, log=said.append)
        self.assertIsNotNone(files.get("a.js"))
        self.assertIsNone(files.get("b.js"))
        self.assertEqual(said, ["app: 1 file(s) missing from the script's folder, not served: web/none.js"])

    def test_the_budget(self):
        files = webapp.Files(ROOT)
        self.assertLessEqual(files.size, webapp.BUDGET)
        said = []
        webapp.Files(ROOT, budget=10, log=said.append)
        self.assertTrue(said and "over the budget of 10" in said[0])

    def test_the_release_holds_the_files_of_the_list(self):
        listed = [*webapp.FILES.values(), *webapp.PAGES.values()]
        with mock.patch.object(package, "git", return_value="\0".join(listed) + "\0web/check.html\0web/README.md"):
            self.assertEqual(sorted(package.files()), sorted(listed))


class Tree(unittest.TestCase):
    def test_nothing_of_the_tree_under_app(self):
        leaves = (TEMPO, ("/app/x", "Float", False, False, 1, 0.0, 1.0, "", 1.0, None),
                  ("/app", "Float", False, False, 1, 0.0, 1.0, "", 1.0, None))
        with self.assertLogs(log, "WARNING") as said:
            s = device(leaves=leaves, added=("/live", "/app"))
        self.assertIn("addresses under /app, which is the app's: left out", said.output[0])
        self.assertNotIn("/app/x", s.core.leaves)
        self.assertNotIn("/app", s.core.leaves)
        with s.start():
            self.assertEqual(get(s, "/app/x?VALUE")[0], 404)
            status, _, body = get(s, "/")
            self.assertNotIn(b'"app"', body)
            self.assertEqual(get(s, "/live/tempo?VALUE")[2], b'{"VALUE": [120.0]}')


class Address(unittest.TestCase):
    def test_on_this_computer_the_address_and_its_qr_code(self):
        s = device(listen="")
        with s.start(), mock.patch("app.webapp.lan_addresses", return_value=["192.0.2.10"]):
            s.announced = "test"
            for host in ("localhost", f"127.0.0.1:{s.http_port}", "[::1]"):
                status, headers, body = get(s, "/app/tablet", Host=host)
                text = body.decode()
                self.assertEqual(status, 200)
                self.assertEqual(headers["Cache-Control"], "no-store")
                ip = text.index(f'<a href="http://192.0.2.10:{s.http_port}/app/">')
                name = re.search(rf'<a href="http://test-[a-z0-9-]+\.local:{s.http_port}/app/">', text)
                self.assertLess(name.start(), ip)           # the name first
                self.assertEqual(text.count("<svg"), 2)
                self.assertIn('<a href="tablet" aria-current="page">', text)
                self.assertIn(f"<span class=\"version\">{settings.VERSION}</span>", text)
                self.assertEqual(re.findall(r"<script[^>]*>", text), ['<script type="module" src="app.js">'])
                self.assertNotIn("style=", text)

    def test_on_a_tablet_no_address(self):
        s = device(listen="")
        with s.start(), mock.patch("app.webapp.lan_addresses", return_value=["192.0.2.10"]):
            status, _, body = get(s, "/app/tablet", Host=f"192.0.2.10:{s.http_port}")
            self.assertEqual(status, 200)
            self.assertNotIn(b"<svg", body)
            self.assertNotIn(b"192.0.2.10", body)
            self.assertIn(f"http://localhost:{s.http_port}/app/tablet".encode(), body)

    def test_network_this_machine_shows_no_address(self):
        s = device(listen="localhost")
        with s.start():
            body = get(s, "/app/tablet", Host="localhost")[2].decode()
            self.assertIn('"network": "this machine"', body.replace("&quot;", '"'))
            self.assertNotIn("<svg", body)

    def test_the_device_s_name_is_text(self):
        s = device(name='<img src=x onerror=alert(1)>')
        with s.start():
            for host in ("localhost", "192.0.2.10"):
                body = get(s, "/app/tablet", Host=host)[2].decode()
                self.assertNotIn("<img", body)
                self.assertIn("&lt;img src=x onerror=alert(1)&gt;", body)


class Adapter:
    def __init__(self, name, nice_name, *ips):
        self.name, self.nice_name = name, nice_name
        self.ips = [mock.Mock(ip=ip, network_prefix=24) for ip in ips]


class LanAddresses(unittest.TestCase):
    def test_a_mac_its_network_only(self):
        adapters = [Adapter("lo0", "lo0", "127.0.0.1", ("::1", 0, 0)), Adapter("en0", "en0", "192.0.2.10", "169.254.3.4"),
                    Adapter("utun5", "utun5", "198.51.100.65"), Adapter("bridge100", "bridge100", "10.211.55.2"),
                    Adapter("bridge101", "bridge101", "10.37.129.2"), Adapter("en7", "en7", "203.0.113.4")]
        self.assertEqual(webapp.lan_addresses(adapters, route="198.51.100.65"), ["192.0.2.10", "203.0.113.4"])

    def test_windows_by_the_descriptions(self):
        adapters = [Adapter("{1}", "Intel(R) Wi-Fi 6 AX201 160MHz", "192.0.2.10"),
                    Adapter("{2}", "Hyper-V Virtual Ethernet Adapter", "172.28.16.1"),
                    Adapter("{3}", "VMware Virtual Ethernet Adapter for VMnet8", "192.168.56.1"),
                    Adapter("{4}", "VirtualBox Host-Only Ethernet Adapter", "192.168.57.1"),
                    Adapter("{5}", "WireGuard Tunnel", "10.6.0.2"),
                    Adapter("{6}", "Realtek PCIe GbE Family Controller", "198.51.100.7")]
        self.assertEqual(webapp.lan_addresses(adapters), ["192.0.2.10", "198.51.100.7"])

    def test_live_on_windows_names_nothing_the_route_s_address_is_kept(self):
        from app.without_ctypes import ifaddr
        unnamed = [ifaddr.Adapter(ip, ip, [ifaddr.IP(ip, 32, ip)]) for ip in ("127.0.0.1", "172.28.16.1", "192.0.2.10")]
        self.assertEqual(webapp.lan_addresses(unnamed, route="192.0.2.10"), ["192.0.2.10"])
        self.assertEqual(webapp.lan_addresses(unnamed, route="203.0.113.9"), [])

    def test_the_route_is_asked_to_the_system_without_sending(self):
        with mock.patch("socket.socket") as made:
            made.return_value.getsockname.return_value = ("192.0.2.10", 50000)
            self.assertEqual(webapp.route_address(), "192.0.2.10")
            made.return_value.send.assert_not_called()
            made.return_value.sendto.assert_not_called()
            made.return_value.close.assert_called_once()


class Off(unittest.TestCase):
    def test_the_setting_turns_the_app_off_alone(self):
        s = device(app=False)
        with s.start():
            for path in ("/app", "/app/", "/app/oscquery.js"):
                status, headers, body = get(s, path)
                self.assertEqual(status, 404, path)
                self.assertIn(b"turned off", body)
            self.assertEqual(get(s, "/live/tempo?VALUE")[2], b'{"VALUE": [120.0]}')

    def test_the_setting(self):
        self.assertIs(settings.DEFAULTS["app"], True)
        self.assertIs(settings.CHECKS["app"](False), False)
        self.assertIsNone(settings.CHECKS["app"]("no"))
        self.assertEqual(settings.options(dict(settings.DEFAULTS, app=False))["app"], False)


class Version(unittest.TestCase):
    def test_host_info_says_the_version(self):
        s = device()
        with s.start():
            body = get(s, "/?HOST_INFO")[2].decode()
        self.assertIn(f'"LIVEOSCQUERY_VERSION": "{settings.VERSION}"', body)
        self.assertTrue(re.fullmatch(r"\d+\.\d+\.\d+", settings.VERSION))


if __name__ == "__main__":
    unittest.main()
