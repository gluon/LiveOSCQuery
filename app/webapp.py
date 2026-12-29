# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The app the device serves under /app/, on its own port.

/app/ is answered before the tree is looked at, and never from it: no
address of the tree may be /app or below it (app/server.py leaves such an
address out). /app answers a redirection to /app/.

The files are a fixed list, FILES, read into memory when the script starts,
from the script's folder; tools/package.py puts the same list in the
release. A request is looked up in that list by its name: no path a client
gives ever reaches the disk. The total is held to BUDGET.

Every answer of the app carries a Content-Security-Policy that allows the
app's own files only (no script or style written in the page, no frame, no
form sent elsewhere), X-Content-Type-Options: nosniff, and no
Access-Control-Allow-Origin. The Origin and Host checks of app/server.py
come first, as for every request.

The app is the surface, web/surface.html, served at /app/ (PAGES): its
pages hold the clips, the steps, the mixer and the device (web/blocks.js).
The button Phone / Tablet in its top bar opens /app/tablet, written here at each
request.

Tablet, opened on this computer (localhost, 127.0.0.1, [::1]), shows the
address to open on a tablet and its QR code, drawn by app/qr.py: by the name
the device is announced under first, then by this machine's addresses on the
local network (lan_addresses). When the settings keep the device to this
computer ("network": "this machine"), it says so and shows no address.
Opened from another machine, it shows no address either.

The app is served unless the settings turn it off ("app": false); /app and
/app/ are then answered 404.
"""

from __future__ import annotations

import hashlib
import html
import os
import re
import socket

from . import qr

PREFIX = "/app"
BUDGET = 300 * 1024         # bytes of every file of the app together

# the name it is served under, below /app/ -> its path in the script's folder
FILES = {
    "app.css": "web/app.css",
    "oscquery.js": "web/oscquery.js",
    "live.js": "web/live.js",
    "pads.js": "web/pads.js",
    "tile.js": "web/tile.js",
    "blocks.js": "web/blocks.js",
    "timeline.js": "web/timeline.js",
    "macro.js": "web/macro.js",
    "xy.js": "web/xy.js",
    "browse.js": "web/browse.js",
    "layout.js": "web/layout.js",
    "surface.css": "web/surface.css",
    "surface.js": "web/surface.js",
}

# the pages, as FILES: /app/ itself is the surface
PAGES = {
    "index.html": "web/surface.html",
}

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".json": "application/json", ".webmanifest": "application/manifest+json"}

LOCAL = ("localhost", "127.0.0.1", "::1")

# what a Host header may be to be written into the policy as the WebSocket's origin
PLAIN_HOST = re.compile(r"^(?:[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?|\[[0-9a-f:.]+\])(?::[0-9]{1,5})?$")

def policy(host=None):
    """The Content-Security-Policy of the app's answers. `host`, the request's
    Host header, already accepted, names the WebSocket's origin when it is a
    plain host and port: 'self' covers ws: only in the browsers of the last
    few years."""
    connect = "'self'"
    if host and PLAIN_HOST.match(host.strip().lower()):
        connect += f" ws://{host.strip().lower()}"
    return ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            f"connect-src {connect}; font-src 'self'; manifest-src 'self'; base-uri 'none'; "
            "form-action 'none'; frame-ancestors 'none'")


def kind(name):
    return TYPES.get(os.path.splitext(name)[1].lower(), "application/octet-stream")


def _entry(data, name):
    return data, kind(name), '"' + hashlib.sha256(data).hexdigest()[:16] + '"'


class Files:
    """The app's files, in memory: name -> (bytes, Content-Type, ETag); /app/
    itself is kept under "index.html"."""

    def __init__(self, folder, files=FILES, pages=PAGES, budget=BUDGET, log=print):
        self.files, self.missing, self.size = {}, [], 0
        for name, path in [*files.items(), *pages.items()]:
            try:
                with open(os.path.join(folder, *path.split("/")), "rb") as f:
                    data = f.read()
            except OSError:
                self.missing.append(path)
                continue
            self.size += len(data)
            self.files[name] = _entry(data, name)
        if self.missing:
            log(f"app: {len(self.missing)} file(s) missing from the script's folder, not served: "
                f"{', '.join(self.missing)}")
        if self.size > budget:
            log(f"app: its files weigh {self.size} bytes, over the budget of {budget}")

    def get(self, name):
        return self.files.get(name)


# Interfaces a tablet does not reach this computer by: tunnels, bridges and
# adapters of virtual machines, by their names on macOS (en0 is kept) and
# their descriptions on Windows.
VIRTUAL = re.compile(r"^(utun|ipsec|ppp|gif|stf|awdl|llw|anpi|bridge|vmenet|vnic|vboxnet|vmnet|feth|tap|tun|wg|zt|"
                     r"docker|veth|virbr)\d*$|virtual|vmware|hyper-v|vethernet|parallels|tap-windows|wintun|wireguard|"
                     r"tailscale|zerotier|vpn|loopback|bluetooth|host-only|npcap", re.I)


def route_address():
    """The address this computer reaches other networks by, None if it has no
    route: a UDP socket connected sends nothing, the system only chooses."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def lan_addresses(adapters=None, route=None):
    """This computer's IPv4 addresses on its local network: loopback,
    link-local and virtual interfaces (VIRTUAL) left out. Live's Python on
    Windows names no interface (app/without_ctypes): of its addresses, the
    one of the route is kept."""
    if adapters is None:
        import ifaddr
        adapters = ifaddr.get_adapters()
    found, unnamed = [], []
    for adapter in adapters:
        for ip in adapter.ips:
            if not isinstance(ip.ip, str) or ip.ip.startswith(("127.", "169.254.")) or ip.ip in found:
                continue
            if adapter.nice_name == ip.ip:
                unnamed.append(ip.ip)
            elif not (VIRTUAL.search(adapter.name) or VIRTUAL.search(adapter.nice_name)):
                found.append(ip.ip)
    if unnamed:
        route = route_address() if route is None else route
        if route in unnamed and route not in found:
            found.append(route)
    return found


def address_urls(port, ips, name, short=None):
    """The addresses a tablet opens: by the name announced first, which stays
    when the network gives the computer another address, then by IP address,
    which needs no name to be found."""
    urls = [short] if short else [f"http://{name.rstrip('.')}:{port}{PREFIX}/"] if name else []
    return urls + [f"http://{ip}:{port}{PREFIX}/" for ip in ips]


def page(title, version, body):
    e = html.escape
    return (f'<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            f'<title>{e(title)}</title>\n<link rel="stylesheet" href="app.css">\n</head>\n<body class="sheet">\n'
            f'<nav><a href="./">Back to the surface</a></nav>\n<main>\n{body}</main>\n'
            f'<footer>{e(title)} <span class="version">{e(version)}</span></footer>\n</body>\n</html>\n')


def tablet_page(title, version, urls, this_machine, here, port):
    """Tablet: where a tablet opens the app. The addresses are shown on this
    computer only (`here`), and none when the settings keep the device to it."""
    e = html.escape
    head = "<h1>On a phone or a tablet</h1>\n"
    if not here:
        body = head + (f"<p>The addresses to open are shown on the computer that runs Live, at "
                f"http://localhost:{int(port)}{PREFIX}/tablet.</p>\n")
    elif this_machine:
        body = head + ('<p>The settings keep the device to this computer ("network": "this machine"): '
                'a tablet cannot open the app. Set "network" to "all" in settings.json to open it.</p>\n')
    elif not urls:
        body = head + "<p>No network address was found on this computer: a tablet cannot open the app.</p>\n"
    else:
        link = lambda url: f'<a href="{e(url)}">{e(url.removeprefix("http://"))}</a>'
        body = (f'<div class="open">\n<figure>{qr.svg(urls[0])}</figure>\n<div>\n{head}<ol>\n'
                '<li>Join the same network as this computer.</li>\n'
                '<li>Point the camera at the code, and open the link.</li>\n'
                '<li>For the full screen, add the page to the Home Screen, from the Share menu.</li>\n</ol>\n'
                f'<p class="address">or type {link(urls[0])}</p>\n')
        if urls[1:]:
            body += '<details>\n<summary>It does not open?</summary>\n<p>Some devices do not find a computer by its name. Try its address:</p>\n'
            for url in urls[1:]:
                body += f'<figure>{qr.svg(url)}<figcaption>{link(url)}</figcaption></figure>\n'
            body += '</details>\n'
        body += ('<p class="note">Anyone on this network with the address can control Live: '
                 'LiveOSCQuery asks no code.</p>\n</div>\n</div>\n')
    return page(title, version, body)
