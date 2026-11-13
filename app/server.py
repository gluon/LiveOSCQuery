"""The OSCQuery server: prism-oscquery's server, with what Live needs.

prism_oscquery.net.OscQueryServer serves the address space on its own thread.
This subclass adds what the core does not do, without changing it:

- Per address, the number of clients that listen to it. Its transitions
  (first LISTEN; last IGNORE, disconnection or drop) go to Live's thread, so
  that a Live listener exists only while a client listens.
- Every value a client writes goes to Live's thread through a queue, with the
  time it arrived and a number per address. A value Live reports for an
  address while a newer write of it is still on its way to Live is stale and
  dropped: a client that drags a value does not see it jump back.
- A client does not receive the value Live reports for its own write. If the
  value Live holds once that write is applied differs from what was written (a
  bound, a refusal), that value is sent to the writer, and to every listening
  client. A deviation from l. 149, which sends a written value to every
  listening client, the writer included; the core leaves the writer out too.
- An HTTP query that needs a value (the tree, a node, ?VALUE) waits for the
  value Live reads at its next tick, for the addresses that no Live listener
  keeps up to date.
- The tree comes from Live's object model in batches (app/lom.py): leaves
  inserted in bulk, containers removed, renamed and added, with one
  PATH_REMOVED, PATH_RENAMED or PATH_ADDED per container (l. 161 to 167) and
  one PATH_CHANGED with the highest common path of the batch (l. 158 to 160).
  A rename carries the clients' LISTEN to the new addresses (l. 165).
- Live functions are leaves with ACCESS 2, without VALUE; ?VALUE on them is
  answered 204 (l. 96 to 101). Containers carry the Live name in DESCRIPTION.
- Only the values that changed are compared at each tick, not all of them.
- A container's JSON is written from each leaf's ready members, a slice of
  leaves at a time, never as one json.dumps of the whole tree: one long call
  would hold the GIL, and Live's thread with it.
- After each batch that adds leaves, gc.freeze() takes everything alive out of
  the garbage collector's sight: a full collection over a large tree holds the
  GIL for hundreds of milliseconds. The app undoes it when it disconnects
  (gc.unfreeze(), then one collection).

It relies on internals of prism-oscquery 0.4.0: Server._in, _pulses_in, _out,
_absorb, _fast, _sent, _texts and _reply(), and the order of
OscQueryServer._step(). Everything here runs on the server's thread, except
from_live(), set_fresh() and apply_tree(), callable from any thread.
"""

from __future__ import annotations

import asyncio
import collections
import dataclasses
import gc
import json
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, unquote

from prism_oscquery.net import OscQueryServer
from prism_oscquery.net.host import flat, log
from prism_oscquery.params import ParSpec
from prism_oscquery.publish import Leaf, json_value
from prism_oscquery.server import ATTRIBUTES, Reply, Server, SetValues, _command
from websockets.datastructures import Headers
from websockets.http11 import Response
from prism_oscquery.tree import ACCESS_BI, ACCESS_GET, ACCESS_SET

READ_TIMEOUT = 1.0          # seconds an HTTP query waits for Live's values, per 20,000 of them
READ_LIMIT = 5.0            # at most: websockets closes a connection whose answer takes over 10 s
SLICE = 4000                # leaves handled between two pauses that let the server's tick run
SAMPLES = 4096              # tick intervals kept for the statistics


_TAILS = {}                 # shape of a leaf -> its JSON members, shared by the leaves of that shape


@dataclass(frozen=True)
class LiveLeaf(Leaf):
    """A leaf with no DESCRIPTION when it has none, and its JSON ready: `tail`
    holds its members but FULL_PATH, VALUE and, for a toggle, TYPE, which
    follows the value."""

    tail: str = ""

    def attributes(self, values=None) -> dict:
        node = super().attributes(values)
        if not self.description:
            del node["DESCRIPTION"]
        return node


@dataclass(frozen=True)
class FunctionLeaf(LiveLeaf):
    """A Live function: written, never read (ACCESS 2, no VALUE)."""

    def attributes(self, values=None) -> dict:
        node = super().attributes(None)
        node["ACCESS"] = ACCESS_SET
        return node


def make_leaf(address, kind, readonly, function, size, lo, hi, description):
    if kind == "Pulse":
        typetags, size = "I", 1
    elif kind == "Toggle":
        typetags = "T"
    elif kind == "Str":
        typetags = "s"
    else:
        typetags = ("i" if kind == "Int" else "f") * size
    numeric = kind in ("Int", "Float")
    bounded = numeric and lo is not None and hi is not None
    if bounded:
        cast = int if kind == "Int" else float
        mins, maxs, clips = (cast(lo),) * size, (cast(hi),) * size, ("both",) * size
    else:
        mins, maxs, clips = (), (), ("none",) * size if numeric else ()
    spec = ParSpec(address, kind, size if numeric else 1, typetags, mins, maxs, None, readonly, bounded, "",
                   clips, ACCESS_SET if function else (ACCESS_GET if readonly else ACCESS_BI))
    cls = FunctionLeaf if function else LiveLeaf
    shape = (kind, readonly, function, size, lo, hi, description)
    tail = _TAILS.get(shape)
    if tail is None:
        members = cls(address, "", "", kind, spec, description).attributes(None)
        del members["FULL_PATH"]
        if kind == "Toggle":
            del members["TYPE"]
        tail = _TAILS[shape] = json.dumps(members, separators=(",", ":"))[1:-1]
    return cls(address, "", address.rsplit("/", 1)[-1], kind, spec, description, tail)


def value_json(leaf, values):
    """The JSON members that follow a leaf's tail: VALUE, and TYPE for a toggle."""
    kind = leaf.kind
    if kind == "Toggle":
        if values is None:
            return ',"TYPE":"F"'
        return ',"TYPE":"T","VALUE":[true]' if values[0] else ',"TYPE":"F","VALUE":[false]'
    if values is None:
        return ""
    if len(values) == 1:
        if kind == "Float":
            text = repr(float(values[0]))
            if text[-1] in "fn":            # inf, nan: as json.dumps writes them
                text = json.dumps(float(values[0]))
            return ',"VALUE":[' + text + ']'
        if kind == "Int":
            return ',"VALUE":[' + str(int(values[0])) + ']'
    return ',"VALUE":' + json.dumps(json_value(leaf, values), separators=(",", ":"))


def _listen_path(text):
    """("LISTEN" or "IGNORE", path) for such a command, as the core reads it, else None."""
    try:
        doc = json.loads(text)
    except ValueError:
        return None
    if not isinstance(doc, dict) or doc.get("COMMAND") not in ("LISTEN", "IGNORE"):
        return None
    data = doc.get("DATA")
    if not isinstance(data, str):
        return None
    return doc["COMMAND"], "/" + data.strip("/") if data.strip("/") else "/"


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


@dataclass
class CountingServer(Server):
    """The core's server, counting the clients that listen to each address,
    noting when each written value arrived, and taking its tree in batches."""

    listening: object = None        # callback(address, on, count, why) at each 0 <-> 1 transition
    refs: dict = field(default_factory=dict)        # address -> clients that listen to it
    arrivals: dict = field(default_factory=dict)    # address -> perf_counter() of its last write
    descriptions: dict = field(default_factory=dict)    # container path -> Live name

    def _count(self, path, delta, why):
        n = self.refs.get(path, 0) + delta
        if n > 0:
            self.refs[path] = n
        else:
            self.refs.pop(path, None)
        if self.listening is not None and ((delta > 0 and n == 1) or n == 0):
            self.listening(path, n > 0, n, why)

    def ws_text(self, client, text, now=None):
        command = _listen_path(text)
        had = command is not None and command[1] in self.clients.get(client, ())
        actions = super().ws_text(client, text, now)
        if command is not None:
            has = command[1] in self.clients.get(client, ())
            if has and not had:
                self._count(command[1], 1, "LISTEN")
            elif had and not has:
                self._count(command[1], -1, "IGNORE")
        return actions

    def ws_close(self, client):
        paths = self.clients.get(client)
        actions = super().ws_close(client)
        if paths is not None and client not in self.clients:
            for path in paths:
                self._count(path, -1, "disconnection")
        return actions

    def tick(self, now):
        before = dict(self.clients)
        actions = super().tick(now)
        for client, paths in before.items():
            if client not in self.clients:
                for path in paths:
                    self._count(path, -1, "client dropped for silence")
        return actions

    def reset(self):
        for paths in self.clients.values():
            for path in paths:
                self._count(path, -1, "reset")
        super().reset()

    def _receive(self, data, origin, udp):
        before = dict(self._in)
        actions = super()._receive(data, origin, udp)
        now = time.perf_counter()
        for address, entry in self._in.items():
            if before.get(address) is not entry:
                self.arrivals[address] = now
        return actions

    # -- HTTP --------------------------------------------------------------------

    def node(self, path):
        node = super().node(path)
        if node is not None and "CONTENTS" in node and self.descriptions:
            stack = [node]
            while stack:
                n = stack.pop()
                description = self.descriptions.get(n["FULL_PATH"])
                if description:
                    n["DESCRIPTION"] = description
                stack.extend(c for c in n["CONTENTS"].values() if "CONTENTS" in c)
        return node

    def http(self, uri, query, now=None):
        keys = [k.upper() for k in query]
        if keys and keys[0] == "VALUE":
            path = unquote((uri or "/").partition("#")[0])
            path = "/" + path.strip("/") if path.strip("/") else "/"
            if isinstance(self.leaves.get(path), FunctionLeaf):
                return Reply(204, "No Content", content_type="")
        return super().http(uri, query, now)

    # -- the tree ----------------------------------------------------------------

    def restructure(self, removed, renames, leaves, added, changed, descriptions):
        """Apply a batch of app/lom.py to the core's state and queue its
        commands for every client. `leaves` maps each new address to (Leaf,
        values or None)."""
        texts = []
        if removed:
            gone = [a for a in self.leaves if any(_under(a, r) for r in removed)]
            for a in gone:
                del self.leaves[a]
                for d in (self.values, self._in, self._out, self._absorb, self.arrivals):
                    d.pop(a, None)
            for paths in self.clients.values():
                for p in [p for p in paths if any(_under(p, r) for r in removed)]:
                    paths.discard(p)
                    self.refs.pop(p, None)      # Live dropped those listeners with the objects
            for p in [p for p in self.descriptions if any(_under(p, r) for r in removed)]:
                del self.descriptions[p]
            texts += [_command("PATH_REMOVED", r) for r in removed]
        if renames:
            move = Mover(renames)
            moved = {}
            for a, leaf in self.leaves.items():
                new = move(a)
                if new != a:
                    leaf = dataclasses.replace(leaf, address=new, spec=dataclasses.replace(leaf.spec, address=new))
                moved[new] = leaf
            self.leaves = moved
            for name in ("values", "refs", "descriptions", "arrivals"):
                setattr(self, name, {move(a): v for a, v in getattr(self, name).items()})
            for client in self.clients:
                self.clients[client] = {move(p) for p in self.clients[client]}
            self._in = {a: v for a, v in self._in.items() if move(a) == a}
            self._out = {a: v for a, v in self._out.items() if move(a) == a}
            self._sent = {}
            up = sorted([r for r in renames if _index(r[1]) > _index(r[0])], key=lambda r: _index(r[0]), reverse=True)
            down = sorted([r for r in renames if _index(r[1]) <= _index(r[0])], key=lambda r: _index(r[0]))
            texts += [json.dumps({"COMMAND": "PATH_RENAMED", "DATA": {"OLD": old, "NEW": new}}) for old, new in up + down]
        for address, (leaf, values) in leaves.items():
            self.leaves[address] = leaf
            if values is not None:
                self.values[address] = values
        self.descriptions.update(descriptions)
        self._fast = {}
        texts += [_command("PATH_ADDED", a) for a in added]
        if changed is not None:
            texts.append(_command("PATH_CHANGED", changed))
        if self.clients:
            self._texts += texts
        waiting = [(a, self.refs[a]) for a in leaves if a in self.refs]
        for address, count in waiting:      # listened to before it existed
            if self.listening is not None:
                self.listening(address, True, count, "LISTEN before the address existed")


def _index(path):
    try:
        return int(path.rsplit("/", 1)[1])
    except (IndexError, ValueError):
        return -1


class LiveServer(OscQueryServer):
    """The device. `to_live` is the queue Live's thread drains at its tick,
    each item stamped with the generation of the tree the server had:

        ("listen", address, on, count, why, generation)
        ("write", address, values, number, writer, arrived, forwarded, generation)
        ("read", addresses, ticket, generation)    ticket.answer(values, numbers) on Live's thread
    """

    def __init__(self, name, to_live, **options):
        super().__init__(name, **options)
        self.to_live = to_live
        self.core = CountingServer(name=name, osc_port=self.osc_port, listening=self._listening)
        self._tree_changed = False
        self.generation = 0
        self._number = 0
        self._forwarded = {}        # address -> number of the last write sent to Live
        self._fresh = set()         # addresses Live keeps up to date: a listener or polling
        self._reads = {}            # target of an HTTP query -> the reading of its values under way
        self._waiting = set()       # futures of the readings waiting for Live
        self.answering = 0          # HTTP queries being answered
        self._dirty = {}            # address -> values set since the last tick
        self._last_step = None
        self.intervals = collections.deque(maxlen=SAMPLES)     # seconds between two ticks
        self.tree_times = collections.deque(maxlen=SAMPLES)    # (leaves added, seconds) per batch
        self.stats = dict.fromkeys(("forwarded", "calls", "stale", "corrections", "reads", "read_timeouts"), 0)

    @property
    def leaves(self):
        return self.core.leaves

    # -- from any thread -------------------------------------------------------

    def from_live(self, address, values, number=0, writer=None):
        """The value Live holds for `address`, read after the write `number`
        was applied (0: no write yet); `writer` gets it if it listens."""
        self._ops.put(lambda: self._from_live(address, values, number, writer))

    def set_fresh(self, address, fresh):
        """Live keeps `address` up to date, or stops."""
        self._ops.put(lambda: (self._fresh.add if fresh else self._fresh.discard)(address))

    def apply_tree(self, batch):
        """A batch of app/lom.py."""
        self._ops.put(lambda: self._apply_tree(batch))

    def listen_counts(self):
        return dict(self.core.refs)

    # -- the tick --------------------------------------------------------------

    def _publish(self):
        """The tree comes from apply_tree(), not from add_*()."""
        self._tree_changed = False

    def _set_local(self, address, values):
        if address in self.core.leaves:
            self._values[address] = self._dirty[address] = values

    def _listening(self, address, on, count, why):
        self.to_live.put(("listen", address, on, count, why, self.generation))

    def _step(self, now):
        """The core's tick, as OscQueryServer._step, with the writes of the
        tick forwarded to Live between flush_in() and the local changes, and
        only the values set since the last tick compared."""
        if self._last_step is not None:
            self.intervals.append(now - self._last_step)
        self._last_step = now
        self._announce_events()
        self._do(self.core.tick(now))
        written, pulses = dict(self.core._in), list(self.core._pulses_in)
        self._do(self.core.flush_in(now))
        self._forward(written, pulses)
        self._drain()
        if self._dirty:
            dirty, self._dirty = self._dirty, {}
            self.core.frame_values(dirty)
        self._do(self.core.flush_out())

    def _do(self, actions):
        for a in actions:
            if isinstance(a, SetValues):
                for address, values in a.updates:
                    values = tuple(values)
                    if address in self.core.leaves and self._values.get(address) != values:
                        self._values[address] = values
                        self._changed(address, values)
            else:
                super()._do([a])

    def _forward(self, written, pulses):
        """Each value a client wrote in this tick, as the core applied it
        (bounded), changed or not: Live may hold another value than the one
        the core last knew. Pulses call functions."""
        forwarded = time.perf_counter()
        for address, entry in written.items():
            if address not in self.core.leaves or address not in self.core.values:
                continue
            self._number += 1
            self._forwarded[address] = self._number
            self.stats["forwarded"] += 1
            self.to_live.put(("write", address, tuple(self.core.values[address]), self._number, entry[1],
                              self.core.arrivals.pop(address, None), forwarded, self.generation))
        for address, origin in pulses:
            if isinstance(self.core.leaves.get(address), FunctionLeaf):
                self.stats["calls"] += 1
                self.to_live.put(("write", address, (), 0, origin, self.core.arrivals.pop(address, None),
                                  forwarded, self.generation))

    def _from_live(self, address, values, number, writer):
        if number < self._forwarded.get(address, 0):
            self.stats["stale"] += 1
            return
        leaf = self.core.leaves.get(address)
        if leaf is None or isinstance(leaf, FunctionLeaf):
            return
        try:
            values = self._coerce(leaf, flat(values))
        except ValueError:
            return
        if writer is not None and values != self.core.values.get(address) and writer in self.core.clients:
            # Live holds another value than the one written (a bound, a refusal): the writer is
            # told, whether it listens or not, as the core tells it of a write it bounds
            self.core._reply(writer, address)
            self.stats["corrections"] += 1
        if values == self.core.values.get(address):
            values = self.core.values[address]      # one tuple for both tables, not two equal ones
        self._values[address] = self._dirty[address] = values

    def _apply_tree(self, batch):
        collecting = gc.isenabled()
        gc.disable()                # no collection over a tree half made: it would hold the GIL
        try:
            self._apply(batch)
        finally:
            if batch["leaves"]:
                # The tree lives as long as the objects it describes: the garbage collector need
                # not walk it. A full collection over the load set's tree held the GIL, and Live,
                # 455 ms.
                gc.freeze()
            if collecting:
                gc.enable()

    def _apply(self, batch):
        start = time.perf_counter()
        leaves = {}
        for address, kind, readonly, function, size, lo, hi, description, value in batch["leaves"]:
            leaf = make_leaf(address, kind, readonly, function, size, lo, hi, description)
            values = None
            if value is not None and not function:
                try:
                    values = self._coerce(leaf, flat(value))
                except (ValueError, TypeError):
                    values = None
            leaves[address] = (leaf, values)
        removed, renames = batch["removed"], batch["renamed"]
        if removed:
            for d in (self._values, self._forwarded):
                for a in [a for a in d if any(_under(a, r) for r in removed)]:
                    del d[a]
            self._fresh = {a for a in self._fresh if not any(_under(a, r) for r in removed)}
            self._dirty = {a: v for a, v in self._dirty.items() if not any(_under(a, r) for r in removed)}
        if renames:
            move = Mover(renames)
            self._values = {move(a): v for a, v in self._values.items()}
            self._forwarded = {move(a): v for a, v in self._forwarded.items()}
            self._fresh = {move(a) for a in self._fresh}
            self._dirty = {move(a): v for a, v in self._dirty.items()}
        for address, (leaf, values) in leaves.items():
            if values is not None:
                self._values[address] = values
        self.core.restructure(removed, renames, leaves, batch["added"], batch["changed"] if self.generation else None,
                              batch["descriptions"])
        self.generation = batch["generation"]
        self.tree_times.append((len(leaves), time.perf_counter() - start))

    # -- HTTP ------------------------------------------------------------------

    async def _http(self, connection, request):
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return None
        self.answering += 1
        try:
            return await self._answer(connection, request)
        finally:
            self.answering -= 1

    async def _answer(self, connection, request):
        addresses = self._not_fresh(request.path)
        if addresses:
            await self._read(request.path.partition("#")[0], addresses)
        uri, _, query = request.path.partition("#")[0].partition("?")
        path = unquote(uri or "/")
        path = "/" + path.strip("/") if path.strip("/") else "/"
        if not query and path not in self.core.leaves:
            try:
                body = await self._container(path)
            except Exception:
                log.exception("HTTP %s", request.path)
                body = None
            if body is not None:
                headers = Headers([("Content-Length", str(len(body))), ("Connection", "close"),
                                   ("Access-Control-Allow-Origin", "*"), ("Content-Type", "application/json")])
                return Response(200, "OK", headers, body)
        return super()._http(connection, request)

    async def _container(self, path):
        """The JSON of the container at `path` with everything below it, as
        the core's node() gives it, or None if there is nothing there."""
        core = self.core
        values, descriptions = core.values, core.descriptions
        prefix = "/" if path == "/" else path + "/"
        whole = path == "/"
        leaves = core.leaves
        addresses = list(leaves)                # a snapshot: the tree may change between two slices
        groups = {}                             # container -> the JSON of its leaves
        for start in range(0, len(addresses), SLICE):
            for address in addresses[start:start + SLICE]:
                leaf = leaves.get(address)
                if leaf is None or (not whole and not address.startswith(prefix)):
                    continue
                cut = address.rfind("/")
                text = ('"' + address[cut + 1:] + '":{"FULL_PATH":"' + address + '",' + leaf.tail
                        + value_json(leaf, values.get(address)) + "}")
                parent = address[:cut] or "/"
                group = groups.get(parent)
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
        return "".join(out).encode()

    def _not_fresh(self, target):
        """The addresses whose value this query returns and Live does not keep
        up to date."""
        uri, _, query = target.partition("#")[0].partition("?")
        keys = [k.upper() for k, _ in parse_qsl(query, keep_blank_values=True)]
        if any(k in ("HOST_INFO", "PEERS", "PRISM_CONNECTIONS") for k in keys):
            return []
        attributes = [k for k in keys if k in ATTRIBUTES]
        if keys and (not attributes or attributes[0] != "VALUE"):
            return []
        path = unquote(uri or "/")
        path = "/" + path.strip("/") if path.strip("/") else "/"
        leaves = self.core.leaves
        if path in leaves:
            candidates = [path]
        else:
            prefix = "/" if path == "/" else path + "/"
            candidates = [a for a in leaves if a.startswith(prefix)]
        return [a for a in candidates if a not in self._fresh and leaves[a].kind != "Pulse"
                and not isinstance(leaves[a], FunctionLeaf)]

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
        for start in range(0, len(values), SLICE):
            fresh = {}
            for i in range(start, min(start + SLICE, len(values))):
                value = values[i]
                if value is None:
                    continue
                address = addresses[i]
                current = held.get(address)
                if current is not None and len(current) == 1 and current[0] == value \
                        and type(current[0]) is type(value):
                    continue
                leaf = leaves.get(address)
                if leaf is None or numbers.get(i, 0) < forwarded.get(address, 0):
                    continue
                try:
                    fresh[address] = held[address] = self._coerce(leaf, (value,))
                except ValueError:
                    continue
            if fresh:
                self.core.frame_values(fresh)
            await asyncio.sleep(0)

    async def _shutdown(self):
        for future in list(self._waiting):      # Live's thread is closing this server: it will not answer
            if not future.done():
                future.set_result({})
        await super()._shutdown()
