# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The OSCQuery server: prism-oscquery's server, with what Live needs.

prism_oscquery.net.OscQueryServer serves the address space on its own thread.
This subclass adds what the core does not do, without changing it:

- The transitions of each address between nobody listening and somebody go to
  Live's thread, so that a Live listener exists only while a client listens.
  The core counts the clients (on_listen(), listen_counts()); this adds the
  transitions of the addresses it publishes itself, which the core never sees
  added or removed.
- Every value a client writes goes to Live's thread through a queue
  (on_write(defer=True)), with the time it arrived and its number.
- Once Live has applied a write, the core's applied() sends the value Live
  holds to the clients that listen, and to the writer only if it differs from
  what it wrote (a bound, a refusal). The echo rule this project wrote in
  phase 3 is the core's own since 0.5.0.
- A value Live holds goes to every client that listens, even while a newer
  write of the address is on its way to Live, except to a WebSocket client
  that has a write of the address on its way: a client that drags a value
  does not see it jump back, and the others follow the whole gesture. Two
  clients writing one address at once are each held to that rule. The answer
  to the writer about a bound or a refusal is for its last write only. What
  Live's listener reports for a write before Live's answer to that write is
  not sent: the answer carries the value, once. A UDP destination or sender
  has no write on its way: it hears every value, its own writes included.
- An HTTP query that needs a value (the tree, a node, ?VALUE) waits for the
  value Live reads at its next tick, for the addresses that no Live listener
  keeps up to date.
- The tree comes from Live's object model in batches (app/lom.py): leaves
  inserted in bulk, containers removed, renamed and added, with one
  PATH_REMOVED, PATH_RENAMED or PATH_ADDED per container (l. 161 to 167) and
  one PATH_CHANGED with the highest common path of the batch (l. 158 to 160).
  A rename carries the clients' LISTEN to the new addresses (l. 165).
- Live functions are leaves with ACCESS 2, without VALUE; the core answers
  ?VALUE on them 204 (l. 96 to 101). Containers carry the Live name in
  DESCRIPTION, in the core's own table.
- A request that names its origin (a web page's, in the Origin header) is
  answered only from this computer's pages, from the address the device is
  served at, or from an origin the settings open (allowed_origins); or from
  an app installed on an iPhone or an iPad (INSTALLED_APP), an origin no page
  in a browser can have; any other, "null" included, is answered 403, on HTTP as on the WebSocket, and
  logged. Native clients send no Origin and are served as before. An origin
  that is the very host and port of the request's Host header is answered
  too, once that Host is (below): the app opened by the device's .local
  name, http://liveoscquery-studio.local:7120/app/, loads its files and opens
  its WebSocket. A foreign name still fails at Host.
- The Host header is checked too, on HTTP as on the WebSocket: a page
  served under a domain name that leads to this computer sends no Origin
  with a GET of its own origin, but its Host is that name. Answered: no
  Host, an IP address, localhost, a name in .local, this machine's name, the
  hosts of allowed_origins; any other is answered 403 and logged. Host is
  checked before Origin.
- The app (app/webapp.py) is answered under /app/, after both checks and
  before the tree; /app and every address below it are left out of the tree.
  Every HTTP answer carries X-Content-Type-Options: nosniff.
- HOST_INFO carries the version of the script, LIVEOSCQUERY_VERSION.
- A client with no WebSocket subscribes over UDP: /oscquery/listen (address,
  port) on the OSC port, renewed within UDP_EXPIRY seconds, and the values
  come in OSC to the sender's IP address on that port. Each destination is a
  client of the core, as a WebSocket client is: Live's listener is the same
  one, and a renamed address carries the subscription. This project's
  extension, declared as UDP_LISTEN.
- A leaf read on demand (lazy: a clip's notes) is in the tree without its
  VALUE, never read with a container, and read in Live when its own address
  is asked for.
- A message to a function is a call, taken before the core's frame: two
  calls of one function in a frame are two calls, where the core keeps the
  last value of an address.
- Only the values that changed are compared at each tick, not all of them.
- A container's JSON is written from each leaf's ready members, a slice of
  leaves at a time, never as one json.dumps of the whole tree: one long call
  would hold the GIL, and Live's thread with it.
- A leaf is the number of its shape in a table (Leaves), not an object: the
  garbage collector, whose full collections hold the GIL and Live with it, has
  one table to walk instead of a million objects on a large set. The core's
  Leaf is made when the core looks an address up.

The core announces the device again by itself when the machine's addresses
change (0.5.0), and counts the listeners of each address; what this file added
for both in 0.4.0 is gone.

The tree does not go through the core's change() or batch(): both take a Leaf
object per leaf, which phase 3 removed after measuring what the garbage
collector then costs Live. restructure() below writes the core's tables
instead, which is why the internals listed in tests/test_core_internals.py
are touched; that test fails if the core moves one of them.

Everything here runs on the server's thread, except from_live(),
applied_write(), set_fresh() and apply_tree(), callable from any thread.
"""

from __future__ import annotations

import asyncio
import collections
import ipaddress
import json
import socket
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, unquote, urlsplit

from prism_oscquery.net import OscQueryServer
from prism_oscquery.net import announce as announce_mod
from prism_oscquery.net.host import flat, log, zeroconf_installed
from prism_oscquery.osc import IMPULSE, OscError, decode_packet, encode_bundle, encode_message
from prism_oscquery.params import ParSpec
from prism_oscquery.publish import Leaf, json_value
from prism_oscquery.server import ATTRIBUTES, Listening, Pulse, Reply, SendBinary, SendText, Server, SetValues, _command
from websockets.datastructures import Headers
from websockets.http11 import Response
from prism_oscquery.tree import ACCESS_BI, ACCESS_GET, ACCESS_SET

from . import webapp
from .announcing import DeviceName
from .schema import GUID
from .settings import VERSION

READ_TIMEOUT = 1.0          # seconds an HTTP query waits for Live's values, per 20,000 of them
READ_LIMIT = 15.0           # at most; the core no longer cuts a reply at 10 s (http_idle_timeout)
SLICE = 4000                # leaves handled between two pauses that let the server's tick run
SAMPLES = 4096              # tick intervals kept for the statistics
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
INSTALLED_APP = "capacitor://localhost"     # the origin of an app installed on an iPhone or an iPad (Capacitor)
REFUSAL_EVERY = 60.0        # seconds between two log lines for the same refused origin or host
UDP_LISTEN, UDP_IGNORE = "/oscquery/listen", "/oscquery/ignore"
UDP_REFUSALS = 16      # refusals of earlier sends passed over before a value is given up, one per client closed
UDP_EXPIRY = 60.0           # seconds a subscription over UDP lasts unless the same message renews it
UDP_DESTINATIONS = 64       # destinations (IP address and port) subscribed over UDP at once
UDP_SUBSCRIPTIONS = 4096    # addresses subscribed over UDP at once, every destination together
UDP_MAX = 9216              # bytes of the largest datagram sent: macOS's default net.inet.udp.maxdgram
ON_ITS_WAY = 2.0            # seconds a write handed to Live counts as on its way when Live never answers it


def normal_origin(origin):
    """An origin as "scheme://host[:port]", in lower case, or None if it is
    not one (a path, no host, "null")."""
    text = origin.strip().lower()
    try:
        parts = urlsplit(text)
        parts.port                              # raises on a port that is not a number
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.path not in ("", "/") \
            or parts.query or parts.fragment or parts.username is not None:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def _ip(text):
    try:
        ip = ipaddress.ip_address(text.split("%")[0])
    except ValueError:
        return None
    return ip.ipv4_mapped or ip if ip.version == 6 else ip


def origin_allowed(origins, served, allowed=(), host=None):
    """Whether a request carrying these Origin headers is answered. None or
    no header: a native client, answered. One origin: answered if its host
    is localhost, 127.0.0.1 or [::1], or the IP address the request reached
    (`served`), or if it is one of `allowed`; or if it is http:// and the very
    host and port of `host`, the request's Host header, which the caller has
    accepted (host_allowed()) before; or if it is INSTALLED_APP, which only
    an installed program sends, and such a program could send no Origin at
    all. Otherwise the origin's host is compared, never the Host header: a domain name that points to 127.0.0.1
    does not pass."""
    if not origins:
        return True
    if len(origins) > 1:
        return False
    if origins[0].strip().lower() == INSTALLED_APP:
        return True
    origin = normal_origin(origins[0])
    if origin is None:
        return False
    if origin in allowed:
        return True
    parts = urlsplit(origin)
    if host is not None and parts.scheme == "http" and host_and_port(host) == (parts.hostname.rstrip("."),
                                                                                  parts.port or 80):
        return True
    if parts.hostname in LOCAL_HOSTS:
        return True
    ip, here = _ip(parts.hostname), _ip(served or "")
    return ip is not None and ip == here


def host_name(value):
    """The host of a Host header, in lower case, without its port or its final
    dot; an IPv6 address without its brackets. None if it is not one."""
    text = value.strip().lower()
    if text.startswith("["):
        end = text.find("]")
        if end < 0 or (text[end + 1:] and not (text[end + 1] == ":" and text[end + 2:].isdigit())):
            return None
        return text[1:end] or None
    if text.count(":") == 1:
        text, _, port = text.partition(":")
        if not port.isdigit():
            return None
    return text.rstrip(".") or None


def host_and_port(value):
    """(host, port) of a Host header, as host_name() gives the host, the
    port 80 when it names none; None if it is not one."""
    host = host_name(value)
    if host is None:
        return None
    text = value.strip()
    if text.startswith("["):
        port = text[text.find("]") + 2:]
    else:
        port = text.partition(":")[2] if text.count(":") == 1 else ""
    return host, int(port) if port.isdigit() else 80


def sealed(response):
    """An HTTP answer with X-Content-Type-Options: nosniff, whoever wrote it."""
    if response is not None and "X-Content-Type-Options" not in response.headers:
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def machine_names():
    """This machine's name as the system gives it, and its first label."""
    name = socket.gethostname().strip().lower().rstrip(".")
    return {name, name.split(".")[0]} - {""}


def host_allowed(hosts, allowed=()):
    """Whether a request carrying these Host headers is answered. None, no
    header or an empty one: answered. One host: answered if it is an IP
    address (an IPv6 one in brackets), localhost, a name in .local, this
    machine's name (machine_names()), or one of `allowed`; port, case and final
    dot aside. A page served under a domain name that leads to this computer
    sends no Origin with a GET of its own origin, but its Host is that name."""
    hosts = [h for h in hosts or () if h.strip()]
    if not hosts:
        return True
    if len(hosts) > 1:
        return False
    host = host_name(hosts[0])
    if host is None:
        return False
    if _ip(host) is not None or host == "localhost" or host.endswith(".local") or host in allowed:
        return True
    return host in machine_names()


def _headers(headers, name):
    """Every value of a header, from websockets' Headers or from a dict."""
    if hasattr(headers, "get_all"):
        return headers.get_all(name)
    return [headers[k] for k in headers if k.lower() == name.lower()]


def udp_client(host, port):
    """The name of a destination subscribed over UDP, as the core counts its clients."""
    return f"udp:[{host}]:{port}" if ":" in host else f"udp:{host}:{port}"


def bundle_elements(data):
    """The packets of an OSC bundle, as they are encoded; [data] for a message."""
    if not data.startswith(b"#bundle\0"):
        return [data]
    out, pos = [], 16
    while pos + 4 <= len(data):
        size = int.from_bytes(data[pos:pos + 4], "big")
        pos += 4
        out.append(data[pos:pos + size])
        pos += size
    return out


def _port(value):
    """A UDP port from an OSC argument: an int, or a float that is a whole number."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and not isinstance(value, bool) and 0 < value < 65536:
        return value
    return None


class Shape:
    """What the leaves of one kind share: the leaf of a property or of a
    function, without its address and value. One object for all of them; a
    leaf is the number of its shape."""

    __slots__ = ("kind", "readonly", "function", "size", "lo", "hi", "description", "values", "unit", "lazy", "tail")

    def __init__(self, kind, readonly, function, size, lo, hi, description, values=None, unit="", lazy=False):
        self.kind, self.readonly, self.function, self.size = kind, readonly, function, size
        self.lo, self.hi, self.description, self.values, self.unit = lo, hi, description, values, unit
        self.lazy = lazy            # read on demand: never with the tree, never with its VALUE in it
        members = self.leaf("/x").attributes(None)
        del members["FULL_PATH"]
        if kind == "Toggle":
            del members["TYPE"]
        # a Menu keeps its RANGE, the values Live takes, in the tail: it never changes
        self.tail = json.dumps(members, separators=(",", ":"))[1:-1]    # JSON members but FULL_PATH, VALUE

    def leaf(self, address):
        """The core's leaf at `address`."""
        kind, size = self.kind, self.size
        if kind == "Pulse":
            typetags, size = "I", 1
        elif kind == "Toggle":
            typetags = "T"
        elif kind in ("Str", "Menu"):
            typetags = "s"
        elif kind.startswith("Args:"):      # a function whose arguments are of several types
            typetags, size = kind[5:], len(kind) - 5
        else:
            typetags = ("i" if kind == "Int" else "f") * size
        numeric = kind in ("Int", "Float")
        bounded = numeric and self.lo is not None and self.hi is not None
        if bounded:
            cast = int if kind == "Int" else float
            mins, maxs, clips = (cast(self.lo),) * size, (cast(self.hi),) * size, ("both",) * size
        else:
            mins, maxs, clips = (), (), ("none",) * size if numeric else ()
        spec = ParSpec(address, kind, size if numeric else 1, typetags, mins, maxs, self.values, self.readonly,
                       bounded, "", clips,
                       ACCESS_SET if self.function else (ACCESS_GET if self.readonly else ACCESS_BI))
        # ACCESS 2 and no VALUE come from the spec: the core's Leaf.attributes() reads spec.access (0.5.0)
        return LiveLeaf(address, "", address.rsplit("/", 1)[-1], kind, spec, self.description, unit=self.unit)

    def coerce(self, value):
        """A value read in Live, as the leaf holds it: typed, never bounded.

        A RANGE says what a client may write, and the core bounds a client's
        write to it; a value Live reports is published as Live reports it. A
        scene with no tempo of its own reads -1 where the range is 20 to 999,
        and -1 is what a client must see."""
        kind = self.kind
        if kind == "Toggle":
            return (bool(value),)
        if kind in ("Str", "Menu"):
            return (str(value),)
        value = float(value)
        if kind == "Int":
            value = int(round(value))
        return (value,)


class Leaves(dict):
    """The leaves of the device: address -> number of its shape. The core
    reads it as its table of leaves: looking an address up gives the core's
    Leaf, made on the way and kept for the addresses in use. A tree of
    hundreds of thousands of leaves is then one table of numbers, which the
    garbage collector walks in milliseconds, not an object or more per leaf."""

    KEPT = 4096

    def __init__(self):
        super().__init__()
        self.shapes = []            # number -> Shape
        self.numbers = {}           # (kind, readonly, function, size, lo, hi, description, values, unit, lazy) -> number
        self.made = {}              # address -> Leaf, for the addresses looked up lately

    def number(self, kind, readonly, function, size, lo, hi, description, values=None, unit="", lazy=False):
        key = (kind, readonly, function, size, lo, hi, description, values, unit, lazy)
        number = self.numbers.get(key)
        if number is None:
            number = self.numbers[key] = len(self.shapes)
            self.shapes.append(Shape(*key))
        return number

    def shape(self, address):
        number = dict.get(self, address)
        return None if number is None else self.shapes[number]

    def is_function(self, address):
        number = dict.get(self, address)
        return number is not None and self.shapes[number].function

    def get(self, address, default=None):
        leaf = self.made.get(address)
        if leaf is None:
            number = dict.get(self, address)
            if number is None:
                return default
            if len(self.made) >= self.KEPT:
                self.made.clear()
            leaf = self.made[address] = self.shapes[number].leaf(address)
        return leaf

    def __getitem__(self, address):
        leaf = self.get(address)
        if leaf is None:
            raise KeyError(address)
        return leaf

    def changed(self):
        """Addresses left or moved: the leaves kept may be stale."""
        self.made.clear()


@dataclass(frozen=True)
class LiveLeaf(Leaf):
    """A leaf with no DESCRIPTION when it has none, and its UNIT when it has
    one (the schema's volume in gain.db: proposal, l. 115)."""

    unit: str = ""

    def attributes(self, values=None) -> dict:
        node = super().attributes(values)
        if not self.description:
            del node["DESCRIPTION"]
        if self.unit:
            node["UNIT"] = [self.unit]
        return node


def value_json(shape, values):
    """The JSON members that follow a leaf's tail: VALUE, and TYPE for a toggle."""
    kind = shape.kind
    if kind == "Toggle":
        if values is None:
            return ',"TYPE":"F"'
        return ',"TYPE":"T","VALUE":[true]' if values[0] else ',"TYPE":"F","VALUE":[false]'
    if values is None or shape.function:
        return ""
    if len(values) == 1:
        if kind == "Float":
            text = repr(float(values[0]))
            if text[-1] in "fn":            # inf, nan: as json.dumps writes them
                text = json.dumps(float(values[0]))
            return ',"VALUE":[' + text + ']'
        if kind == "Int":
            return ',"VALUE":[' + str(int(values[0])) + ']'
        if kind in ("Str", "Menu"):
            # as json_value() and json.dumps() write it, without making the core's Leaf for each
            return ',"VALUE":[' + json.dumps(str(values[0])) + ']'
    return ',"VALUE":' + json.dumps(json_value(shape.leaf("/x"), values), separators=(",", ":"))


def _under(address, root):
    return address == root or address.startswith(root.rstrip("/") + "/")


class Ticket:
    """A reading asked of Live: `answer(values)` gives it back; `abandoned`
    is set when nobody waits for it any more."""

    abandoned = False
    answer = None


class Mover:
    """Addresses after the renames of a batch: containers of the same lists,
    found by their parent's path and their own segment."""

    def __init__(self, renames):
        self.mapping = dict(renames)
        self.parents = sorted({old.rsplit("/", 1)[0] for old, _ in renames}, key=len, reverse=True)

    def __call__(self, address):
        for parent in self.parents:
            if address.startswith(parent + "/"):
                end = address.find("/", len(parent) + 1)
                root = address if end < 0 else address[:end]
                new = self.mapping.get(root)
                if new is not None:
                    return new + address[len(root):]
        return address


def _moved(address, batches):
    """Where the object at `address` is after `batches`, (removed, Mover)
    each; None once it left Live."""
    for removed, move in batches:
        if any(_under(address, r) for r in removed):
            return None
        if move is not None:
            address = move(address)
    return address


@dataclass
class CountingServer(Server):
    """The core's server, taking its tree in batches instead of through
    change(), which would need a Leaf object per leaf.

    The core counts the listeners itself (self.listeners) and holds the
    containers' DESCRIPTION itself (self.descriptions) since 0.5.0; both are
    the core's, written here only where the tree changes."""

    leaves: dict = field(default_factory=Leaves)    # address -> number of its shape; see Leaves
    bounded: set = field(default_factory=set)       # addresses whose incoming value this tick was clamped
    calls: list = field(default_factory=list)       # (address, args, origin, arrived) of the functions called

    def _ws_query(self, client, text):
        """The core's, which answers for leaves only, and what a container says of itself: a page reads the
        names of a set's tracks and devices, hundreds of them, without a connection for each."""
        uri, _, query = text.partition("#")[0].partition("?")
        path = "/" + unquote(uri).strip("/")
        asked = [k.upper() for k in query.split("&") if k and "=" not in k]
        if (self.proposal_only or client not in self.clients or not asked or path in self.leaves
                or not {"DESCRIPTION", "ACCESS", "FULL_PATH"}.issuperset(asked) or path != "/" and path not in self.descriptions):
            return super()._ws_query(client, text)
        node = {"FULL_PATH": path, "ACCESS": 0, "DESCRIPTION": self.descriptions.get(path)}
        return [SendText(client, json.dumps({k: node[k] for k in asked if node[k] is not None}))]

    def _receive(self, data, origin, udp, now=None):
        """The core's, with the messages to a function taken first as calls,
        each one kept: the core keeps the last value of an address in a
        frame, which would make two calls in a frame one. The other messages
        go to the core as they came, in a bundle of their own."""
        leaves = self.leaves
        elements = bundle_elements(data)
        if len(elements) == 1 and not elements[0].startswith(b"/"):
            return super()._receive(data, origin, udp, now)
        kept, taken = [], False
        for element in elements:
            nul = element.find(b"\0")
            try:
                address = element[:nul].decode("utf-8") if nul > 0 else ""
            except UnicodeDecodeError:
                address = ""
            if address and leaves.is_function(address):
                try:
                    message = decode_packet(element)[0]
                except (OscError, IndexError):
                    kept.append(element)            # the core says why it cannot read it
                    continue
                self.calls.append((address, tuple(a for a in message.args if a is not IMPULSE), origin, now))
                self.stats["received"] += 1
                self.stats["received_udp" if udp else "received_ws"] += 1
                taken = True
            else:
                kept.append(element)
        if not taken:
            return super()._receive(data, origin, udp, now)
        if not kept:
            return []
        return super()._receive(kept[0] if len(kept) == 1 else encode_bundle(kept), origin, udp, now)

    def host_info(self):
        """The core's, and the version of this script, for a client that
        must know which one it talks to (an app older or newer than it)."""
        info = super().host_info()
        info["LIVEOSCQUERY_VERSION"] = VERSION
        return info

    def extensions(self):
        """The core's without LISTEN_CALLS (attributes()), and UDP_LISTEN: this
        project's, as the core's own are its own."""
        found = tuple(e for e in super().extensions() if e != "LISTEN_CALLS")
        return found if self.proposal_only else found + ("UDP_LISTEN",)

    def attributes(self):
        """The core's, without LISTEN_CALLS (0.8.0): a call of a function of
        Live goes to Live and to no client, so the device does not say that
        calls can be listened to, neither here nor in the tree."""
        return tuple(a for a in super().attributes() if a != "LISTEN_CALLS")

    def flush_in(self, now=None):
        """The core's, noting which values it had to bound. With
        defer_writes the core neither applies nor answers a write, and the
        Written action it gives does not say whether the value was clamped;
        a client that writes outside the published RANGE must still be told
        the bound it got (proposal, l. 149)."""
        self.bounded = {a for a, entry in self._in.items() if not entry[2]}
        return super().flush_in(now)

    # -- the tree ----------------------------------------------------------------

    def frame_values(self, values, places=None):
        """As the core's, without making a Leaf per value: a value that
        differs from the one known is kept, and sent if a client listens.
        `places`: address -> its place() among what leaves in this frame."""
        places = places or {}
        leaves, known, refs, out = self.leaves, self.values, self.listeners, self._out
        for address, v in values.items():
            if not dict.__contains__(leaves, address) or leaves.is_function(address):
                continue
            if v == known.get(address):
                continue
            known[address] = v
            if address in refs:
                out[address] = (v, None, places.get(address, -1))

    def restructure(self, removed, renames, leaves, values, added, changed, descriptions):
        """Apply a batch of app/lom.py to the core's state and queue its
        commands for every client. `leaves` maps each new address to the
        number of its shape, `values` each new address that has one to it.
        Returns the Listening actions of the addresses whose listeners went
        with the objects and of those listened to before they existed, as the
        core's change() returns them."""
        texts, actions = [], []
        if removed:
            gone = [a for a in self.leaves if any(_under(a, r) for r in removed)]
            for a in gone:
                del self.leaves[a]
                for d in (self.values, self._in, self._out, self._absorb, self._crossings):
                    d.pop(a, None)
                self._unheld.discard(a)
            for paths in self.clients.values():
                for p in [p for p in paths if any(_under(p, r) for r in removed)]:
                    paths.discard(p)
            for p in [p for p in self.listeners if any(_under(p, r) for r in removed)]:
                del self.listeners[p]           # Live dropped those listeners with the objects
                actions.append(Listening(p, False, 0, "removed"))
            for p in [p for p in self.descriptions if any(_under(p, r) for r in removed)]:
                del self.descriptions[p]
            texts += [_command("PATH_REMOVED", r) for r in removed]
        if renames:
            move = Mover(renames)
            moved = [(move(a), number) for a, number in dict.items(self.leaves)]
            dict.clear(self.leaves)
            dict.update(self.leaves, moved)
            for name in ("values", "listeners", "descriptions"):
                setattr(self, name, {move(a): v for a, v in getattr(self, name).items()})
            for client in self.clients:
                self.clients[client] = {move(p) for p in self.clients[client]}
            self._in = {a: v for a, v in self._in.items() if move(a) == a}
            # its listeners follow a leaf that moved: what was to leave goes to them from its new address (0.8.0)
            self._out = {move(a): v for a, v in self._out.items()}
            self._sent = {}
            # as the core's _rename(): what waited on a moved leaf is dropped, not moved (0.6.0)
            self._crossings = {a: c for a, c in self._crossings.items() if move(a) == a}
            self._unheld = {a for a in self._unheld if move(a) == a}
            up = sorted([r for r in renames if _index(r[1]) > _index(r[0])], key=lambda r: _index(r[0]), reverse=True)
            down = sorted([r for r in renames if _index(r[1]) <= _index(r[0])], key=lambda r: _index(r[0]))
            texts += [json.dumps({"COMMAND": "PATH_RENAMED", "DATA": {"OLD": old, "NEW": new}}) for old, new in up + down]
        dict.update(self.leaves, leaves)
        self.values.update(values)
        self.leaves.changed()
        # a container renamed in Live: its new DESCRIPTION, as the core says a description (ATTRIBUTES_CHANGED)
        renamed = [(p, d) for p, d in descriptions.items() if p in self.descriptions and self.descriptions[p] != d]
        self.descriptions.update(descriptions)
        if not self.proposal_only:
            texts += [_command("ATTRIBUTES_CHANGED", {"FULL_PATH": p, "DESCRIPTION": d}) for p, d in renamed]
        self._fast = {}
        if removed or renames or leaves:
            # the core keeps the JSON of a leaf asked for by its address, and since 0.7.0 no longer looks
            # whether the leaf is the same: the next track may be at this address now
            self._json.clear()
            self._json_values.clear()
        if removed or renames or leaves or descriptions:
            # etag() names the state of the tree through it: a reader holding an older tree
            # must not be answered 304. frame_values() and applied() raise it for the values
            self._generation += 1
        texts += [_command("PATH_ADDED", a) for a in added]
        for path in [changed] if isinstance(changed, str) else changed or ():
            texts.append(_command("PATH_CHANGED", path))
        if self.clients:
            self._texts += texts
        for address in leaves:                  # listened to before it existed
            count = self.listeners.get(address)
            if count:
                actions.append(Listening(address, True, count, "added"))
        return actions


def missing(detail, port):
    """The line saying why the device is not announced, and that it still
    answers. The core's text for an ImportError is written for TouchDesigner."""
    if str(detail).startswith("zeroconf is not installed"):
        detail = "zeroconf or ifaddr could not be imported"
    return (f"{detail}; the device is not found by its name, and HTTP, WebSocket and OSC "
            f"still answer at this machine's address, port {port}")


def _served(connection):
    """The IP address a request reached on this computer."""
    address = getattr(connection, "local_address", None)
    return address[0] if address else None


def _index(path):
    try:
        return int(path.rsplit("/", 1)[1])
    except (IndexError, ValueError):
        return -1


class LiveServer(OscQueryServer):
    """The device. `to_live` is the queue Live's thread drains at its tick,
    each item stamped with the generation of the tree the server had:

        ("listen", address, on, count, why, generation)
        ("write", write, generation)             a core Write; Live calls applied_write()
        ("call", address, values, arrived, forwarded, generation)    a Live function
        ("read", addresses, ticket, generation)    ticket.answer(values, numbers) on Live's thread
    """

    def __init__(self, name, to_live, allowed_origins=(), app=None, **options):
        # "*": the core has a rule of its own for web pages since 0.7.0, and it does not know the origins of
        # settings.json. This server's comes first, for every request, and is the narrower one (_checked())
        super().__init__(name, allowed_origins=("*",), **options)
        self.to_live = to_live
        self.app = app              # webapp.Files, or None: the app is not served
        self.short_url = None       # http://myliveset.local, once announced (app/shortname.py)
        self.allowed_origins = frozenset(filter(None, map(normal_origin, allowed_origins)))
        self.allowed_hosts = frozenset(urlsplit(o).hostname.rstrip(".") for o in self.allowed_origins)
        self._refused = {}          # (kind, value) -> [requests refused since its last log line, time of that line]
        self.core = CountingServer(name=name, osc_port=self.osc_port)
        self.on_listen(self._listening)
        self.on_write(self._wrote, defer=True)      # defer=True sets core.defer_writes: Live applies the writes
        self._tree_changed = False
        self.generation = 0
        self._forwarded = {}        # address -> number of the last write sent to Live
        self._bounded = {}          # address -> number of the last write the core had to clamp
        self._answered = {}         # address -> number of the last write Live answered
        self._on_its_way = {}       # address -> {WebSocket client: (number of its last write handed, when)}
        self._fresh = set()         # addresses Live keeps up to date: a listener or polling
        self._reads = {}            # target of an HTTP query -> the reading of its values under way
        self._waiting = set()       # futures of the readings waiting for Live
        self._crossed = []          # one list per reading under way: (removed, Mover) of each batch since it was asked
        self.answering = 0          # HTTP queries being answered
        # address -> (values, place among what leaves) set since the last tick (the core's _dirty is its own)
        self._set_since = {}
        self._last_step = None
        self.intervals = collections.deque(maxlen=SAMPLES)     # seconds between two ticks
        self.tree_times = collections.deque(maxlen=SAMPLES)    # (leaves added, seconds) per batch
        self._udp_subs = {}         # (host, port) -> {address: when it expires}, subscribed over UDP
        self._udp_clients = {}      # udp_client() -> (host, port)
        self._udp_from = None        # the socket the values subscribed over UDP leave from
        self._udp_check = 0.0       # when expiries are looked at next
        self._udp_said = {}         # what was logged about UDP -> when, once per REFUSAL_EVERY
        self.stats = dict.fromkeys(("forwarded", "calls", "stale", "corrections", "reads", "read_timeouts",
                                    "announced_again", "udp_sent", "udp_too_large", "passed_on"), 0)

    def _start_announcing(self, interface):
        """The core's, with an announcer that knows its own second address (app/announcing.py)."""
        if not zeroconf_installed():
            return super()._start_announcing(interface)
        self._announcer = DeviceName(self.inbox)
        self._announcer.announce(self.name, self.http_port, interface)

    @property
    def leaves(self):
        return self.core.leaves

    # -- from any thread -------------------------------------------------------

    def from_live(self, address, values, number=0):
        """The value Live holds for `address`, read after the write `number`
        was applied (0: no write yet). A value read before a newer write is
        on its way to Live is dropped."""
        self._ops.put(lambda: self._from_live(address, values, number))

    def applied_write(self, write, values):
        """Live applied `write` and holds `values`: the core sends them to the
        clients that listen, and to the writer only if they differ from what
        it wrote."""
        self._ops.put(lambda: self._applied_write(write, values))

    def set_fresh(self, address, fresh):
        """Live keeps `address` up to date, or stops."""
        self._ops.put(lambda: (self._fresh.add if fresh else self._fresh.discard)(address))

    def apply_tree(self, batch):
        """A batch of app/lom.py."""
        self._ops.put(lambda: self._apply_tree(batch))

    def listen_counts(self):
        return self._ask(lambda: dict(self.core.listeners))

    # -- the tick --------------------------------------------------------------

    def _publish(self):
        """The tree comes from apply_tree(), not from add_*()."""
        self._tree_changed = False

    def _set_local(self, address, values, after=None):
        """A value set from another thread. `after`: the number of the last
        write applied when it was read; older than the write on its way to
        Live, it is dropped (the core's set(after=) rule)."""
        if after is not None and after < self._forwarded.get(address, 0):
            self.stats["stale"] += 1
            return
        if address in self.core.leaves:
            self._changed_now(address, values)

    def _changed_now(self, address, values):
        """A value of Live, to compare with the one known at the next tick,
        and to send in the order it came (the core's place())."""
        self._values[address] = values
        self._set_since[address] = values, self.core.place()

    def _listening(self, address, on, count, why):
        self.to_live.put(("listen", address, on, count, why, self.generation))

    def _wrote(self, write):
        """A value a client wrote, handed over by the core instead of applied
        (on_write(defer=True)): Live applies it at its tick and answers with
        applied_write()."""
        if write.address not in self.core.leaves:
            return
        self._forwarded[write.address] = write.number
        if self._websocket(write.client):
            when = write.arrived if write.arrived is not None else time.monotonic()     # the core's clock
            self._on_its_way.setdefault(write.address, {})[write.client] = (write.number, when)
        if write.address in self.core.bounded:
            self._bounded[write.address] = write.number
        self.stats["forwarded"] += 1
        # time.monotonic(), the clock the core stamps Write.arrived with
        self.to_live.put(("write", write, time.monotonic(), self.generation))

    def _called(self, address, args=(), arrived=None):
        """A call of a Live function, with the arguments sent: it goes to Live,
        nothing comes back."""
        if address not in self.core.leaves:
            return
        self.stats["calls"] += 1
        self.to_live.put(("call", address, tuple(args), arrived, time.monotonic(), self.generation))

    def _step(self, now):
        """The core's tick, as OscQueryServer._step, with only the values set
        since the last tick compared. The writes of the tick leave through the
        Written actions of flush_in(), which _do() hands to _wrote()."""
        if self._last_step is not None:
            self.intervals.append(now - self._last_step)
        self._last_step = now
        self._announce_events()
        if self._udp_clients:
            self._udp_expire(now)
            for client in self._udp_clients:
                self.core.ws_pong(client, now)      # a destination answers no ping: its renewals count
        self._do(self.core.tick(now))
        self._do(self.core.flush_in(now))
        if self.core.calls:
            calls, self.core.calls = self.core.calls, []
            for address, args, origin, arrived in calls:
                self._called(address, args, arrived)
        self._drain()
        if self._set_since:
            since, self._set_since = self._set_since, {}
            self.core.frame_values({a: v for a, (v, _) in since.items()}, {a: n for a, (_, n) in since.items()})
        self._do(self._flush_out(now))

    def _announce_events(self):
        """The core's, counting the times it announced the device again: it
        watches the machine's addresses itself since 0.5.0."""
        while not self.inbox.empty():
            kind, detail = self.inbox.get_nowait()
            if kind == "announced":
                self.announced = detail
            elif kind == "interfaces":
                self.stats["announced_again"] += 1
            if kind == "error":
                log.warning("announcement missing: %s", missing(detail, self.http_port))
                continue
            log.info("announcement: %s %s", kind, detail)

    def _do(self, actions):
        for a in actions:
            if isinstance(a, SetValues):
                for address, values in a.updates:
                    values = tuple(values)
                    if address in self.core.leaves and self._values.get(address) != values:
                        self._values[address] = values
                        self._changed(address, values)
            elif isinstance(a, Pulse):
                self._called(a.address)             # a Live function, not a parameter that fires
            elif isinstance(a, SendBinary) and a.client in self._udp_clients:
                self._send_subscribed(a.client, a.data)
            else:
                super()._do([a])

    def _from_live(self, address, values, number):
        if self._answered.get(address, 0) < number <= self._forwarded.get(address, 0):
            # Live's listener reports the write `number` before Live answers it (LiveSide._write
            # reads after the setter): the answer carries the value to the listeners, once
            self.stats["stale"] += 1
            return
        shape = self.core.leaves.shape(address)
        if shape is None or shape.function:
            return
        try:
            values = shape.coerce(flat(values)[0])
        except (ValueError, TypeError, IndexError):
            return
        if values == self.core.values.get(address):
            values = self.core.values[address]      # one tuple for both tables, not two equal ones
        self._changed_now(address, values)

    def _applied_write(self, write, values):
        """Live applied a write: the core decides who hears the value it
        holds, the writer only if it differs from what it wrote."""
        mine = self._answered_write(write)
        shape = self.core.leaves.shape(write.address)
        if shape is None or shape.function:
            return
        try:
            values = shape.coerce(flat(values)[0])
        except (ValueError, TypeError, IndexError):
            return
        if mine:
            # the writer has a newer write on its way: the others hear this value, the writer
            # does not (_flush_out), nor any answer about it; its last write's answer is its own
            self.stats["passed_on"] += 1
            self._values[write.address] = values
            self.core.frame_values({write.address: values}, {write.address: self.core.place()})
            return
        bounded = self._bounded.pop(write.address, None) == write.number
        if values != write.values:
            self.stats["corrections"] += 1
        self._values[write.address] = values
        self._do(self.core.applied(write.address, values, write.client, write.values))
        if bounded and values == write.values:
            # the core bounded the write and applied() saw nothing to tell: the writer asked for
            # a value outside the RANGE and must read the bound it got, whether it listens or not
            self.core._reply(write.client, write.address)
            self.stats["corrections"] += 1

    def _websocket(self, client):
        """A WebSocket client: not a destination subscribed over UDP, nor a
        UDP sender of its own (("udp", peer), as the core names it)."""
        return client is not None and client not in self._udp_clients \
            and not (isinstance(client, tuple) and client[:1] == ("udp",))

    def _answered_write(self, write):
        """Live answered `write`: every write of its address handed before it
        is done, applied or coalesced away. Whether its writer still has a
        newer write of the address on its way."""
        address = write.address
        if write.number > self._answered.get(address, 0):
            self._answered[address] = write.number
        waiting = self._on_its_way.get(address)
        if not waiting:
            return False
        for client in [c for c, (number, _) in waiting.items() if number <= write.number]:
            del waiting[client]
        if not waiting:
            del self._on_its_way[address]
            return False
        return write.client in waiting

    def _flush_out(self, now):
        """The core's flush_out(), a WebSocket client with a write of an
        address on its way to Live left out of that address's values for this
        frame. A write Live never answers (its address left the tree) stops
        counting after ON_ITS_WAY seconds."""
        held = []
        for address in list(self._on_its_way):
            waiting = self._on_its_way[address]
            for client, (_, when) in list(waiting.items()):
                if now - when > ON_ITS_WAY:
                    del waiting[client]
                    continue
                paths = self.core.clients.get(client)
                if paths is not None and address in paths:
                    paths.discard(address)
                    held.append((paths, address))
            if not waiting:
                del self._on_its_way[address]
        try:
            return self.core.flush_out()
        finally:
            for paths, address in held:
                paths.add(address)

    def _apply_tree(self, batch):
        start = time.perf_counter()
        table = self.core.leaves
        leaves, values = {}, {}
        if any(_under(a, webapp.PREFIX) for a in batch["added"]) or \
                any(_under(leaf[0], webapp.PREFIX) for leaf in batch["leaves"]):
            log.warning("the tree has addresses under %s, which is the app's: left out", webapp.PREFIX)
            batch = dict(batch, added=[a for a in batch["added"] if not _under(a, webapp.PREFIX)],
                         leaves=[leaf for leaf in batch["leaves"] if not _under(leaf[0], webapp.PREFIX)])
        for address, kind, readonly, function, size, lo, hi, description, value, allowed, *rest in batch["leaves"]:
            number = leaves[address] = table.number(kind, readonly, function, size, lo, hi, description, allowed,
                                                    rest[0] if rest else "", len(rest) > 1 and rest[1])
            if value is not None and not function:
                try:
                    values[address] = table.shapes[number].coerce(value)
                except (ValueError, TypeError):
                    pass
        removed, renames = batch["removed"], batch["renamed"]
        move = Mover(renames) if renames else None
        if removed or renames:
            for batches in self._crossed:
                batches.append((removed, move))
        if removed:
            for d in (self._values, self._forwarded, self._answered, self._on_its_way):
                for a in [a for a in d if any(_under(a, r) for r in removed)]:
                    del d[a]
            self._fresh = {a for a in self._fresh if not any(_under(a, r) for r in removed)}
            self._set_since = {a: v for a, v in self._set_since.items() if not any(_under(a, r) for r in removed)}
        if renames:
            self._values = {move(a): v for a, v in self._values.items()}
            self._forwarded = {move(a): v for a, v in self._forwarded.items()}
            self._answered = {move(a): v for a, v in self._answered.items()}
            self._on_its_way = {move(a): v for a, v in self._on_its_way.items()}
            self._fresh = {move(a) for a in self._fresh}
            self._set_since = {move(a): v for a, v in self._set_since.items()}
        self._values.update(values)
        self._do(self.core.restructure(removed, renames, leaves, values, batch["added"],
                                       batch["changed"] if self.generation else None, batch["descriptions"]))
        if self._udp_subs and (removed or renames):
            self._udp_follow(removed, renames)
        self.generation = batch["generation"]
        self.tree_times.append((len(leaves), time.perf_counter() - start))


    # -- LISTEN over UDP -------------------------------------------------------

    async def _open(self):
        """The core's, and a socket of its own to send from. On Windows, a send
        to a port nobody holds makes the next read of the same socket fail,
        and asyncio before Python 3.11.9 (Live 12.4.17 has 3.11.6) then stops
        reading: from the OSC port, one client that closes would end every
        write over UDP. Nothing reads this one."""
        await super()._open()
        self._udp_from = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._udp_from.bind((self._udp.get_extra_info("sockname")[0], 0))

    def _datagram(self, data, peer):
        """A datagram on the OSC port. /oscquery/listen and /oscquery/ignore
        are taken here and never reach the core; the other messages of the
        packet go to the core as they came."""
        data = bytes(data)
        if data.startswith(b"/oscquery/") or (data.startswith(b"#bundle\0") and b"/oscquery/" in data):
            data = self._udp_commands(data, peer)
            if data is None:
                return
        super()._datagram(data, peer)

    def _udp_commands(self, data, peer):
        """Take the commands of a packet; the rest of it, or None."""
        try:
            messages = decode_packet(data)
        except OscError:
            return data                 # the core says why it cannot read it
        rest = []
        for m in messages:
            if m.address in (UDP_LISTEN, UDP_IGNORE):
                self._udp_asked(m, peer)
            elif m.address.startswith("/oscquery/"):
                self._udp_say(("unknown", m.address), f"UDP {m.address} from {peer[0]} ignored: "
                              f"{UDP_LISTEN} and {UDP_IGNORE} are the commands")
            else:
                rest.append(encode_message(m.address, m.args, m.typetags))
        if not rest:
            return None
        return rest[0] if len(rest) == 1 else encode_bundle(rest)

    def _udp_asked(self, message, peer):
        host, args = peer[0], message.args
        port = _port(args[1]) if len(args) == 2 else peer[1] if len(args) == 1 else None
        if not args or not isinstance(args[0], str) or port is None:
            self._udp_say(("args", host, message.address), f"UDP {message.address} from {host} ignored: it "
                          f"takes an address and a port, got {message.typetags or 'nothing'}")
            return
        if self.listen in LOCAL_HOSTS and not (_ip(host) and _ip(host).is_loopback):
            # "network": "this machine": the socket only hears this machine; said again here
            self._udp_say(("network", host), f"UDP {message.address} from {host} refused: "
                          f"settings.json network is \"this machine\"")
            return
        address = "/" + args[0].strip("/")
        if message.address == UDP_LISTEN:
            self._udp_listen(host, port, address, time.monotonic())
        else:
            self._udp_ignore(host, port, address, UDP_IGNORE)

    def _udp_listen(self, host, port, address, now):
        """Subscribe (host, port) to `address`, or renew it; the value held
        is sent at once, and every change after it."""
        key = (host, port)
        shape = self.core.leaves.shape(address)
        if shape is None or shape.function or shape.kind == "Pulse":
            self._udp_say(("address", host, address), f"UDP listen {address} from {host}:{port} refused: "
                          f"no value at this address")
            return
        subs = self._udp_subs.get(key)
        if subs is None and len(self._udp_subs) >= UDP_DESTINATIONS:
            self._udp_say(("destinations",), f"UDP listen {address} from {host}:{port} refused: "
                          f"{UDP_DESTINATIONS} destinations already listen over UDP")
            return
        if (subs is None or address not in subs) and \
                sum(map(len, self._udp_subs.values())) >= UDP_SUBSCRIPTIONS:
            self._udp_say(("subscriptions",), f"UDP listen {address} from {host}:{port} refused: "
                          f"{UDP_SUBSCRIPTIONS} addresses already listened to over UDP")
            return
        client = udp_client(host, port)
        if subs is None:
            subs = self._udp_subs[key] = {}
            self._udp_clients[client] = key
            self._do(self.core.ws_open(client, now, host, port))
        if address not in subs:
            self._do(self.core.ws_text(client, json.dumps({"COMMAND": "LISTEN", "DATA": address}), now))
        subs[address] = now + UDP_EXPIRY
        self._udp_first(client, address)

    def _udp_first(self, client, address):
        """The value held at `address`, to `client` at the next tick; read in
        Live first when no Live listener keeps it up to date."""
        if not self._not_fresh(address):
            self.core._reply(client, address)
            return

        async def read():
            await self._read(address, [address])
            if client in self._udp_clients:
                self.core._reply(client, address)
        self._spawn(read())

    def _udp_ignore(self, host, port, address, why):
        subs = self._udp_subs.get((host, port))
        if not subs or address not in subs:
            return
        del subs[address]
        client = udp_client(host, port)
        self._do(self.core.ws_text(client, json.dumps({"COMMAND": "IGNORE", "DATA": address}), time.monotonic()))
        if not subs:
            self._udp_drop((host, port))

    def _udp_drop(self, key):
        client = udp_client(*key)
        self._udp_subs.pop(key, None)
        self._udp_clients.pop(client, None)
        self._do(self.core.ws_close(client))   # Live's listeners nobody else wants go with it

    def _udp_expire(self, now):
        if now < self._udp_check:
            return
        self._udp_check = now + 1.0
        for key, subs in list(self._udp_subs.items()):
            late = [a for a, end in subs.items() if end <= now]
            for address in late:
                self._udp_ignore(*key, address, "expired")
            if late:
                log.info("UDP listen %s:%d: %d address(es) not renewed in %.0f s, ignored", key[0], key[1],
                         len(late), UDP_EXPIRY)

    def _udp_follow(self, removed, renames):
        """The subscriptions after a batch of the tree: what left Live is
        dropped, what moved keeps its expiry at its new address, as the core
        moves its own listeners."""
        move = Mover(renames) if renames else None
        for key, subs in list(self._udp_subs.items()):
            kept = {}
            for address, end in subs.items():
                if removed and any(_under(address, r) for r in removed):
                    continue
                kept[move(address) if move else address] = end
            if kept:
                self._udp_subs[key] = kept
            else:
                self._udp_drop(key)

    def _send_subscribed(self, client, data):
        """What the core sends a destination subscribed over UDP: one message a
        datagram, never a bundle, which many simple OSC receivers do not read;
        a value longer than UDP_MAX left out and said."""
        host, port = self._udp_clients[client]
        for packet in bundle_elements(data):
            if len(packet) > UDP_MAX:
                self.stats["udp_too_large"] += 1
                address = packet[:packet.find(b"\0")].decode("utf-8", "replace")
                self._udp_say(("large", client, address), f"UDP value of {address} to {host}:{port} not sent: "
                              f"{len(packet)} bytes, more than the {UDP_MAX} a datagram holds; read it over HTTP")
                continue
            try:
                for left in range(UDP_REFUSALS, -1, -1):
                    try:
                        self._udp_from.sendto(packet, (host, port))
                        break
                    except ConnectionResetError:    # Windows: an earlier send, to a closed port; this one did not go
                        if not left:
                            raise
                self.stats["udp_sent"] += 1
            except OSError as e:
                self._udp_say(("send", client), f"UDP to {host}:{port} failed: {e!r}")

    def _udp_say(self, key, message):
        """A log line about UDP, once per key and REFUSAL_EVERY seconds."""
        now = time.monotonic()
        last = self._udp_said.get(key)
        if last is not None and now - last < REFUSAL_EVERY:
            return
        if len(self._udp_said) > 256:
            self._udp_said.clear()
        self._udp_said[key] = now
        log.warning("%s", message)

    def udp_listeners(self):
        """(host, port) -> addresses subscribed over UDP, from any thread."""
        return self._ask(lambda: {k: sorted(v) for k, v in self._udp_subs.items()})

    # -- HTTP ------------------------------------------------------------------

    async def _http(self, connection, request):
        return sealed(await self._checked(connection, request))

    async def _checked(self, connection, request):
        hosts = _headers(request.headers, "Host")
        if not host_allowed(hosts, self.allowed_hosts):
            return self._refuse(connection, request, "host", hosts)
        host = next((h for h in hosts if h.strip()), None)
        origins = _headers(request.headers, "Origin")
        if not origin_allowed(origins, _served(connection), self.allowed_origins, host):
            return self._refuse(connection, request, "origin", origins)
        if not self.generation:
            # the sockets open before the first tree is applied, on this thread: a client let in now
            # would find no address, and a LISTEN refused would never give its value
            body = b"503 Service Unavailable: the device is reading the set, try again in a second\n"
            return Response(503, "Service Unavailable", Headers([
                ("Content-Length", str(len(body))), ("Connection", "close"), ("Retry-After", "1"),
                ("Content-Type", "text/plain")]), body)
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return None
        uri, _, query = request.path.partition("#")[0].partition("?")
        path = unquote(uri)
        if path == webapp.PREFIX or path.startswith(webapp.PREFIX + "/"):
            return self._app_answer(request, path, query, host)
        self.answering += 1
        try:
            return await self._http_answer(connection, request)
        finally:
            self.answering -= 1

    def _refuse(self, connection, request, kind, values):
        """403 to a request from an origin, or for a host, that is not
        allowed, logged once per value and minute at most: a page that keeps
        trying does not fill Live's log."""
        value = " ".join(values)
        now = time.monotonic()
        seen = self._refused.get((kind, value))
        if seen is None or now - seen[1] >= REFUSAL_EVERY:
            if len(self._refused) > 256:
                self._refused.clear()
            what = "WebSocket" if request.headers.get("Upgrade", "").lower() == "websocket" else f"HTTP {request.path}"
            more = f", {seen[0]} more refused since the last line" if seen and seen[0] else ""
            peer = getattr(connection, "remote_address", None)
            log.warning("%s refused: %s, %s from %s%s; settings.json allowed_origins opens %s",
                        kind, value, what, peer[0] if peer else "?", more,
                        "an origin" if kind == "origin" else "a host")
            self._refused[(kind, value)] = [0, now]
        else:
            seen[0] += 1
        body = f"403 Forbidden: this {kind} is not allowed\n".encode()
        return Response(403, "Forbidden", Headers([("Content-Length", str(len(body))), ("Connection", "close"),
                                                   ("Content-Type", "text/plain")]), body)

    def _app_answer(self, request, path, query, host):
        """The app's answer to `path`, /app or below it, in memory only."""
        if self.app is None:
            return self._app_response(404, b"404 Not Found: the app is turned off in settings.json\n",
                                      "text/plain; charset=utf-8", host)
        if path == webapp.PREFIX:
            where = webapp.PREFIX + "/" + ("?" + query if query else "")
            return self._app_response(301, b"", "", host, [("Location", where)])
        name = path[len(webapp.PREFIX) + 1:] or "index.html"
        if name == "tablet":
            here = host_name(host or "") in webapp.LOCAL
            interfaces = ()
            if here and not self.listen:
                try:
                    interfaces = webapp.lan_addresses()
                except Exception:           # no ifaddr: no address to show
                    interfaces = ()
            named = announce_mod.host_name(self.announced) if self.announced else None
            urls = webapp.address_urls(self.http_port, interfaces, named, self.short_url) if here else []
            body = webapp.tablet_page(self.name, VERSION, urls, bool(self.listen), here, self.http_port)
            return self._app_response(200, body.encode(), webapp.kind("index.html"), host,
                                      [("Cache-Control", "no-store")])
        found = self.app.get(name)
        if found is None:
            return self._app_response(404, b"404 Not Found\n", "text/plain; charset=utf-8", host)
        data, kind, tag = found
        if request.headers.get("If-None-Match") == tag:
            return self._app_response(304, b"", "", host, [("ETag", tag), ("Cache-Control", "no-cache")])
        return self._app_response(200, data, kind, host, [("ETag", tag), ("Cache-Control", "no-cache")])

    @staticmethod
    def _app_response(code, body, kind, host, more=()):
        reasons = {200: "OK", 301: "Moved Permanently", 304: "Not Modified", 404: "Not Found"}
        headers = Headers([("Content-Length", str(len(body))), ("Connection", "close"),
                           ("Content-Security-Policy", webapp.policy(host)), ("X-Content-Type-Options", "nosniff"),
                           ("Referrer-Policy", "no-referrer")] + list(more))
        if kind:
            headers["Content-Type"] = kind
        return Response(code, reasons[code], headers, body)

    async def _http_answer(self, connection, request):
        # an answer is cut only after http_idle_timeout seconds in which its reader took nothing,
        # not after 10 s whatever it reads: a full tree of a large set takes longer than that
        self._unbound(connection)
        addresses = self._not_fresh(request.path)
        if addresses:
            await self._read(request.path.partition("#")[0], addresses)
        uri, _, query = request.path.partition("#")[0].partition("?")
        path = unquote(uri or "/")
        path = "/" + path.strip("/") if path.strip("/") else "/"
        if not query and path not in self.core.leaves:
            tag = self.core.etag()
            if request.headers.get("If-None-Match") == tag:
                return self._response(Reply(304, "Not Modified", content_type=""), b"", tag)
            try:
                body = await self._container(path)
            except Exception:
                log.exception("HTTP %s", request.path)
                body = None
            if body is not None:
                headers = Headers([("Content-Length", str(len(body))), ("Connection", "close"),
                                   ("Access-Control-Allow-Origin", "*"), ("Content-Type", "application/json"),
                                   ("ETag", tag)])
                return Response(200, "OK", headers, body)
        return await super()._http(connection, request)

    async def _container(self, path):
        """The JSON of the container at `path` with everything below it, as
        the core's node() gives it, or None if there is nothing there."""
        core = self.core
        values, descriptions = core.values, core.descriptions
        prefix = "/" if path == "/" else path + "/"
        whole = path == "/"
        leaves, shapes, number_of = core.leaves, core.leaves.shapes, dict.get
        # a snapshot of (address, number): the tree may change between two slices, and once it has,
        # each address is looked up again, as it was before 0.1.1 for every address
        items = list(dict.items(leaves))
        generation = self.generation
        groups = {}                             # container -> the JSON of each of its leaves
        for start in range(0, len(items), SLICE):
            moved = self.generation != generation
            for address, number in items[start:start + SLICE]:
                if moved:
                    number = number_of(leaves, address)
                    if number is None:
                        continue
                if not whole and not address.startswith(prefix):
                    continue
                shape = shapes[number]
                cut = address.rfind("/")
                # one f-string: one new string per leaf, where + made seven
                value = value_json(shape, None if shape.lazy else values.get(address))
                text = f'"{address[cut + 1:]}":{{"FULL_PATH":"{address}",{shape.tail}{value}}}'
                parent = address[:cut] or "/"
                group = groups.get(parent)
                # a list per container, joined once: adding to one string copied it again for each leaf
                if group is None:
                    groups[parent] = [text]
                else:
                    group.append(text)
            await asyncio.sleep(0)
        if not groups and not whole:
            return None
        below = {}                              # container -> the containers right below it
        known = {path}
        for parent in groups:
            while parent not in known:
                known.add(parent)
                up = parent[:parent.rfind("/")] or "/"
                below.setdefault(up, []).append(parent)
                parent = up
        out = []

        def write(container):
            out.append('{"FULL_PATH":"' + container + '","ACCESS":0,')
            description = descriptions.get(container)
            if description:
                out.append('"DESCRIPTION":' + json.dumps(description) + ",")
            out.append('"CONTENTS":{')
            group = groups.get(container)
            if group:
                out.append(",".join(group))
            for i, child in enumerate(below.get(container, ())):
                if group or i:
                    out.append(",")
                out.append('"' + child[child.rfind("/") + 1:] + '":')
                write(child)
            out.append("}}")
        write(path)
        await asyncio.sleep(0)
        # encoded piece by piece, then joined once: one copy of the whole made with the GIL held, not two
        pieces = []
        for start in range(0, len(out), SLICE):
            pieces.append("".join(out[start:start + SLICE]).encode())
            await asyncio.sleep(0)
        return b"".join(pieces)

    def _not_fresh(self, target):
        """The addresses whose value this query returns and Live does not keep
        up to date."""
        uri, _, query = target.partition("#")[0].partition("?")
        keys = [k.upper() for k, _ in parse_qsl(query, keep_blank_values=True)]
        if any(k in ("HOST_INFO", "PEERS", "PRISM_CONNECTIONS") for k in keys):
            return []
        attributes = [k for k in keys if k in ATTRIBUTES]
        if keys and "VALUE" not in attributes:
            return []       # since 0.6.0 the core answers every attribute asked, VALUE among them in any place
        path = unquote(uri or "/")
        path = "/" + path.strip("/") if path.strip("/") else "/"
        leaves = self.core.leaves
        readable = [not shape.function and shape.kind != "Pulse" for shape in leaves.shapes]
        fresh = self._fresh
        if path in leaves:
            return [path] if path not in fresh and readable[dict.get(leaves, path)] else []
        # a leaf read on demand is read by its own address only, never with a container
        readable = [r and not shape.lazy for r, shape in zip(readable, leaves.shapes)]
        # a guid is stored in the set when a client asks for it: by its own address, not
        # by reading a container, so that browsing the tree changes nothing in the set.
        # One pass over (address, number), the pattern tried only on what ends in /guid
        prefix = "/" if path == "/" else path + "/"
        return [a for a, n in dict.items(leaves)
                if readable[n] and a not in fresh and a.startswith(prefix)
                and not (a.endswith("/guid") and GUID.match(a))]

    async def _read(self, target, addresses):
        """Have Live read `addresses` and take their values. Queries for the
        same target that arrive meanwhile wait for the same reading; a
        reading nobody waits for any more is dropped on Live's side."""
        if self._closing:
            return                  # Live's thread waits in close(): it cannot answer
        reading = self._reads.get(target)
        if reading is None:
            reading = self._reads[target] = asyncio.ensure_future(self._reading(target, addresses))
            reading.add_done_callback(lambda _: self._reads.pop(target, None))
        try:
            await asyncio.shield(reading)
        except Exception:
            log.exception("reading %s", target)

    async def _reading(self, target, addresses):
        crossed = []
        self._crossed.append(crossed)
        try:
            await self._read_in_live(addresses, crossed)
        finally:
            self._crossed = [c for c in self._crossed if c is not crossed]

    async def _read_in_live(self, addresses, crossed):
        """Live's values of `addresses`, taken where each object is now:
        `crossed` holds the batches of the tree applied since they were asked."""
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        ticket = Ticket()

        def answer(values, numbers):        # on Live's thread
            def settle():
                if not future.done():
                    future.set_result((values, numbers))
            try:
                loop.call_soon_threadsafe(settle)
            except RuntimeError:    # the loop is closed: the server stopped
                pass

        ticket.answer = answer
        self._waiting.add(future)
        self.stats["reads"] += 1
        addresses = tuple(addresses)
        self.to_live.put(("read", addresses, ticket, self.generation))
        try:
            values = await asyncio.wait_for(future, min(READ_LIMIT, READ_TIMEOUT * (len(addresses) // 20000 + 1)))
        except TimeoutError:
            ticket.abandoned = True
            self.stats["read_timeouts"] += 1
            log.warning("no value from Live in time for %d address(es): answered with the last known",
                        len(addresses))
            return
        finally:
            self._waiting.discard(future)
        # values in the order of the addresses, None where Live gave none; bare values, compared
        # with what is held before any tuple is made: a reading that changes nothing allocates nothing
        values, numbers = values
        held, leaves, forwarded = self._values, self.core.leaves, self._forwarded
        shapes, number_of = leaves.shapes, dict.get
        for start in range(0, len(values), SLICE):
            fresh = {}
            for i in range(start, min(start + SLICE, len(values))):
                value = values[i]
                if value is None:
                    continue
                address = _moved(addresses[i], crossed) if crossed else addresses[i]
                if address is None or address in self._fresh:
                    continue            # it left Live; or a listener added since then says what Live holds
                current = held.get(address)
                if current is not None and len(current) == 1 and current[0] == value \
                        and type(current[0]) is type(value):
                    continue
                number = number_of(leaves, address)
                if number is None or numbers.get(i, 0) < forwarded.get(address, 0):
                    continue
                try:
                    fresh[address] = held[address] = shapes[number].coerce(value)
                except (ValueError, TypeError):
                    continue
            if fresh:
                self.core.frame_values(fresh)
            await asyncio.sleep(0)

    async def _shutdown(self):
        for future in list(self._waiting):      # Live's thread is closing this server: it will not answer
            if not future.done():
                future.set_result({})
        if self._udp_from is not None:
            self._udp_from.close()
        await super()._shutdown()
