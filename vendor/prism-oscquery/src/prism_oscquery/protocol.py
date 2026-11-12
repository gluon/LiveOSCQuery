# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""OSCQuery HTTP endpoints and WebSocket JSON commands.

The HTTP and WebSocket host always comes from discovery or from the user: a
server may publish WS_IP 127.0.0.1 while being reached over the network, so
WS_IP is not used. OSC_IP says where the OSC server is, if it is elsewhere
(see Session.osc_host), unless it is a loopback address published by a device
that is not on this machine, for the same reason.
PATH_ADDED carries either the new node's address (as libossia sends it) or
the node itself; both are accepted.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from urllib.parse import quote

from .tree import HostInfo


def http_url(host: str, port: int, path: str = "/", query: str | None = None) -> str:
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    url = f"http://{host}:{port}{quote(path)}"
    return f"{url}?{query}" if query else url


def ws_url(host: str, http_port: int, info: HostInfo | None) -> str:
    """WebSocket on the discovered host; WS_PORT if published, else the HTTP port."""
    port = info.ws_port if info and info.ws_port else http_port
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"ws://{host}:{port}"


def listen(path: str) -> str:
    return json.dumps({"COMMAND": "LISTEN", "DATA": path})


def ignore(path: str) -> str:
    return json.dumps({"COMMAND": "IGNORE", "DATA": path})


def client_name(name: str) -> str:
    """The name a client gives to a server that declares CLIENT_NAME."""
    return json.dumps({"COMMAND": "CLIENT_NAME", "DATA": name})


def prism_name(name: str) -> str:
    """The name a client gives to a server that declares PRISM_CONNECTIONS."""
    return json.dumps({"COMMAND": "PRISM_NAME", "DATA": name})


def start_osc_streaming(port: int) -> str:
    """The UDP port of a client, which it both sends from and receives on.
    libossia reads LOCAL_SENDER_PORT only when LOCAL_SERVER_PORT is there and
    is not 0, and then sends its non critical values to that port."""
    return json.dumps({"COMMAND": "START_OSC_STREAMING",
                       "DATA": {"LOCAL_SERVER_PORT": int(port), "LOCAL_SENDER_PORT": int(port)}})


@dataclass(frozen=True)
class Command:
    kind: str
    path: str | None = None
    node: dict | None = None
    old: str | None = None
    new: str | None = None
    attributes: dict = field(default_factory=dict)
    raw: object = None


def parse_command(text: str) -> Command:
    """Read one WebSocket text frame. Unknown or malformed frames come back
    with kind UNKNOWN rather than raising."""
    try:
        doc = json.loads(text)
    except ValueError:
        return Command("UNKNOWN", raw=text)
    if not isinstance(doc, dict) or not isinstance(doc.get("COMMAND"), str):
        return Command("UNKNOWN", raw=doc)
    kind, data = doc["COMMAND"], doc.get("DATA")
    if kind == "PATH_ADDED":
        if isinstance(data, str):
            return Command(kind, path=data, raw=doc)
        if isinstance(data, dict) and isinstance(data.get("FULL_PATH"), str):
            return Command(kind, path=data["FULL_PATH"], node=data, raw=doc)
    elif kind in ("PATH_REMOVED", "PATH_CHANGED") and isinstance(data, str):
        return Command(kind, path=data, raw=doc)
    elif kind == "PATH_RENAMED" and isinstance(data, dict):
        return Command(kind, old=data.get("OLD"), new=data.get("NEW"), raw=doc)
    elif kind in ("ATTRIBUTES_CHANGED", "PATH_CHANGED") and isinstance(data, dict):
        attrs = {k: v for k, v in data.items() if k != "FULL_PATH"}
        return Command(kind, path=data.get("FULL_PATH"), node=data, attributes=attrs, raw=doc)
    return Command("UNKNOWN", raw=doc)
