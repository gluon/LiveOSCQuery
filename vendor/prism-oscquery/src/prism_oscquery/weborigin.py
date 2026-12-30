# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Which web pages an OSCQuery server answers.

A browser lets any page of any site open a WebSocket to 127.0.0.1 or to an
address of the local network, and an OSCQuery server writes what comes on its
WebSocket: without this, a page left open in a tab could drive the parameters
of a show.

- No Origin header: a program that is not a browser, answered.
- A page served from this machine, from the local network or from the address
  the request reached, one of the origins allowed, or the page of an
  application (file://, app://...): answered.
- A page of any other site: refused, over HTTP as over the WebSocket.
- "null", a page opened from a file in most browsers, but also a frame any site
  can make: it reads over HTTP, and opens no WebSocket.
- A Host that is a name of the Internet other than this machine's: refused over
  HTTP. A site whose name was made to lead here sends no Origin when it reads,
  but its Host is that name.
- A Host whose first label is this machine's name, under another domain:
  answered to a program, refused to a browser. A site can guess that label and
  make <label>.<its domain> lead here. A browser is told by its Accept-Language
  or by a User-Agent that starts with Mozilla/: a page of Firefox can change its
  User-Agent, and any page empty its Accept-Language, not take it out.

No socket here: a host with its own web server (TouchDesigner's Web Server DAT)
gives the headers it received.
"""

from __future__ import annotations

import ipaddress
import re

_PRIVATE_ENDINGS = (".localhost", ".local", ".internal", ".home.arpa")
_BRACKETS = re.compile(r"\[([^\]]*)\](?::\d*)?")
_NAME = re.compile(r"([^/\\?#@\s:\[\]]*)(?::\d*)?")


def host_of(authority: str) -> str:
    """The host of "host", "host:port" or "[ipv6]:port", in lower case, without
    its final dot; "" when it is none of them."""
    text = authority.strip().lower()
    match = _BRACKETS.fullmatch(text)
    if match:
        return match[1]
    match = _NAME.fullmatch(text)
    return match[1].removesuffix(".") if match else ""


def parse_origin(origin: str) -> tuple[str, str, str] | None:
    """(scheme, host, "scheme://host[:port]") of an Origin header, in lower
    case; None when it is not "scheme://...", as "null" is not."""
    text = origin.strip().lower()
    if text.endswith("/") and not text.endswith("://"):
        text = text[:-1]
    scheme, sep, authority = text.partition("://")
    if not sep or not scheme:
        return None
    return scheme, host_of(authority), text


def _ip(host: str):
    try:
        ip = ipaddress.ip_address(host.partition("%")[0])
    except ValueError:
        return None
    return ip.ipv4_mapped or ip if ip.version == 6 else ip


_LOCAL = tuple(ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10", "0.0.0.0/32",
    "::1/128", "fe80::/10", "fc00::/7", "::/128"))


def is_local_address(host: str) -> bool:
    """An address no site of the Internet can have: this machine's, a private
    network's, a link-local one."""
    ip = _ip(host)
    return ip is not None and any(ip.version == n.version and ip in n for n in _LOCAL)


def is_local_name(host: str) -> bool:
    """A name no site of the Internet can have: localhost, a name without a
    dot, one of .local (mDNS) or of the other endings kept for private
    networks."""
    if not host or ":" in host:
        return False
    return "." not in host or host.endswith(_PRIVATE_ENDINGS)


def from_browser(accept_languages=(), user_agents=()) -> bool:
    """Whether a browser sent the request: each Accept-Language header, even
    empty, and each User-Agent header."""
    return len(accept_languages) > 0 or any(u.strip().startswith("Mozilla/") for u in user_agents)


class WebOrigins:
    """The rule. `allowed`: origins answered besides, "http://example.org:8080";
    "null"; or "*", every page. `machine`: this machine's name; to a program, a
    Host with that first label is its own, whatever the domain."""

    def __init__(self, allowed=(), machine: str = ""):
        if isinstance(allowed, str):
            raise ValueError("allowed_origins is a list of origins, not one")
        self.everything = self.null = False
        self.origins, self.hosts = set(), set()
        self.machine = machine.strip().lower().removesuffix(".")
        for given in allowed:
            text = str(given).strip().lower()
            parts = parse_origin(text)
            if text == "*":
                self.everything = True
            elif text == "null":
                self.null = True
            elif parts and parts[1]:
                self.origins.add(parts[2])
                self.hosts.add(parts[1])
            else:
                raise ValueError(f"{given!r} is not an origin such as \"http://example.org:8080\"")

    def refused(self, origins=(), hosts=(), websocket=False, reached: str = "", browser=True) -> str | None:
        """None when the request is answered; otherwise what it is refused for,
        for the log. `origins`, `hosts`: each Origin and each Host header.
        `reached`: the address of this machine the request came to. `browser`:
        what from_browser() says of the request; one that nobody looked at is
        taken for a browser's."""
        if self.everything:
            return None
        for header in origins:
            text = header.strip()
            if not text:
                continue
            if text.lower() == "null":
                if websocket and not self.null:
                    return "origin null"
                continue
            parts = parse_origin(text)
            if parts is None or not self._origin_allowed(parts, reached):
                return f"origin {text}"
        if not websocket:
            for header in hosts:
                if not self._host_allowed(host_of(header), browser):
                    return f"host {header.strip()}"
        return None

    def _origin_allowed(self, parts, reached) -> bool:
        scheme, host, text = parts
        if scheme not in ("http", "https") or text in self.origins or is_local_name(host) or is_local_address(host):
            return True
        ip = _ip(host)
        return ip is not None and ip == _ip(reached)

    def _host_allowed(self, host, browser) -> bool:
        if not host or is_local_name(host) or _ip(host) is not None or host in self.hosts:
            return True         # none, or nothing a browser would send, or ours
        if not self.machine:
            return False
        return host == self.machine or not browser and host.partition(".")[0] == self.machine.partition(".")[0]
