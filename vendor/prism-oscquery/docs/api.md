# API reference

Version 0.5.3. Two layers:

- `prism_oscquery.net`: `OscQueryServer` and `OscQueryClient`, on real sockets.
  This is the API for a Python program.
- `prism_oscquery`: the core, without I/O, threads or TouchDesigner, for a host
  that drives its own tick (see [The core](#the-core)).

```python
from prism_oscquery.net import OscQueryServer, OscQueryClient
```

Both classes share how they run: one thread and one asyncio loop per object,
which alone touch the core, a tick `rate` times per second, methods callable
from any thread, callbacks on the object's thread. See the README, How it runs.

## OscQueryServer

```python
OscQueryServer(name, http_port=7110, osc_port=7111, listen="", announce=True, interface="", rate=60.0,
               http_idle_timeout=30.0, proposal_only=False)
```

A device that publishes parameters over OSCQuery.

| Argument | Default | Meaning |
|---|---|---|
| `name` | | the device name, in `HOST_INFO` and in the mDNS announcement. `ValueError` if it is empty, contains a dot or is longer than 63 bytes |
| `http_port` | 7110 | HTTP and WebSocket, on one port; 0 takes a free one |
| `osc_port` | 7111 | OSC over UDP; 0 takes a free one |
| `listen` | `""` | where it listens: `""` every interface, `"localhost"` this machine only, an interface name or one of its addresses |
| `announce` | `True` | announce over mDNS (`_oscjson._tcp`), with the `mdns` extra. Without `zeroconf` it logs `not announced` and serves anyway |
| `interface` | `""` | the interface to announce on, when `listen` is empty |
| `rate` | 60.0 | ticks per second |
| `http_idle_timeout` | 30.0 | seconds an HTTP reply waits for a reader that takes nothing, then is cut; a reply takes as long as its reader needs otherwise (0.5.0). A connection must still send its request, and a WebSocket open, within 10 s |
| `proposal_only` | `False` | speak the OSCQuery proposal and nothing else (0.5.0): `HOST_INFO` declares no extension outside it, the server sends none (no `ATTRIBUTES_CHANGED`: what it said goes into the `PATH_CHANGED`) and serves none (`?PEERS` and `?PRISM_CONNECTIONS` are 400; `CLIENT_NAME`, `PRISM_NAME` and `START_OSC_STREAMING` are ignored). `False` is the behaviour of 0.4.0 |

A reading of the tree carries an `ETag`; a request whose `If-None-Match` is the
tree's current one is answered 304, without the tree (0.5.0). The tree is
written a slice of 4,000 leaves at a time, the server's tick running between
two slices.

| Attribute | Meaning |
|---|---|
| `http_port`, `osc_port` | the ports, the real ones once started |
| `announced` | the name it is announced under, once it is; `None` before |

### Parameters

Each `add_*` takes an OSC address: any depth, case kept, none of `#*,?[]{}` or
spaces. A leaf cannot also be the container of another leaf: `ValueError`
`"/a conflicts with /a/b"`, and the same for an address added twice. The check
costs the depth of the address, not the size of the tree: 342,992 leaves are
declared in 3.8 s (0.5.0; each call compared its address with every leaf
before). Parameters may be added, removed and renamed while it serves; only
what changed is published, at the next tick: `PATH_REMOVED`, `PATH_RENAMED`,
`PATH_ADDED` with `ATTRIBUTES_CHANGED`, then one `PATH_CHANGED` at the highest
path common to all the tick changed (0.5.0).

| Method | Defaults | Publishes |
|---|---|---|
| `add_float(address, value=0.0, min=0.0, max=1.0, clip="none", readonly=False, description="")` | | `f`; a sequence of 2 to 4 values makes `ff` to `ffff`, `min` and `max` then a number or a sequence |
| `add_int(address, value=0, min=0, max=100, clip="none", readonly=False, description="")` | | `i` to `iiii` |
| `add_bool(address, value=False, readonly=False, description="")` | | `T` or `F`, its value |
| `add_string(address, value="", readonly=False, description="")` | | `s` |
| `add_menu(address, names, value=None, readonly=False, description="")` | `value` the first name | `s` with `RANGE` `VALS`; `ValueError` without names or for a value not among them |
| `add_rgb(address, value=(0.0, 0.0, 0.0), readonly=False, description="")` | | `fff`, `EXTENDED_TYPE` `color.rgb.r`, `.g`, `.b` |
| `add_rgba(address, value=(0.0, 0.0, 0.0, 1.0), readonly=False, description="")` | | `ffff`, `EXTENDED_TYPE` `color.rgb.r`, `.g`, `.b`, `.a` |
| `add_pulse(address, description="")` | | `I`, an impulse without value |
| `remove(path)` | | a leaf, or a container with every leaf below it (0.5.0): one `PATH_REMOVED` for `path`. `KeyError` for a path that is neither |
| `rename(old, new)` | | move a leaf or a container, with everything below it, its values and its listeners: one `PATH_RENAMED` with `OLD` and `NEW`; the clients that listened to the old addresses get the values of the new ones without a new `LISTEN` (proposal, l. 165). `KeyError` for an `old` that is not there, `ValueError` for a `new` that is not an OSC address, is taken, or is inside `old` (0.5.0) |
| `describe(path, text)` | | the `DESCRIPTION` of a container, written before its `CONTENTS`; `KeyError` for a path that is not a container (0.5.0) |
| `with batch():` | | the `add_*()`, `remove()`, `rename()` and `describe()` made inside it are published together, at the first tick after it ends: one set of commands, one `PATH_CHANGED` (0.5.0) |

`clip` is `"none"`, `"low"`, `"high"` or `"both"`: which of `min` and `max`
bound the values, published as `CLIPMODE`. The range is published in any case.
`readonly=True` publishes `ACCESS` 1 and refuses clients' writes;
`writeonly=True` (every `add_*` but `add_pulse`, 0.5.0) publishes `ACCESS` 2,
no `VALUE`, `?VALUE` answered 204, and `set()` on it raises `ValueError`;
otherwise `ACCESS` 3. `description` is published as `DESCRIPTION`, the address when it is
empty. Every leaf is `CRITICAL`.

### Values

| Method | Meaning |
|---|---|
| `set(address, *values, after=None)` | set a value, from any thread: `set("/a", 1.0)`, `set("/v", 1.0, 2.0)` or `set("/v", (1.0, 2.0))`. Bounded as `clip` says, an int rounded. `KeyError` for an unknown address, `ValueError` for a value that does not fit (wrong count, a menu name not among the names, a pulse, a write-only leaf). It reaches every client that listens, at the next tick; only the values set since the last tick are compared (0.5.0). `after`: the `number` of the last write the host had applied when it read the value (`on_write(defer=True)`); a value read before a newer write is dropped (0.5.0) |
| `pulse(address)` | fire a pulse; `ValueError` if the address is not one |
| `get(address)` | the values as a tuple, or `None` for a pulse or an unknown address. A `set()` shows here from the next tick |

### What clients write

| Method | Meaning |
|---|---|
| `on_write(callback, defer=False)` | `callback(write)`, a `Write`, for each value a client writes (0.5.0). Without `defer`, after the value is applied, as `on_change()`. With `defer=True`, the value is neither applied nor sent: the host applies it when it can, by its own rule, then calls `applied()` |
| `applied(write, *values)` | the host applied `write` and holds `values`, from any thread: they go to the clients that listen, the writer excepted if it got what it wrote, the writer too if they differ (a bound, a refusal). A write older than the last one handed for its address is dropped: a newer one is on its way (0.5.0) |

`Write` (`prism_oscquery.net.server.Write`, a dataclass): `address`; `values`,
bounded as its `CLIPMODE` says; `client`, who wrote it; `arrived`, when it was
received (`time.monotonic()`); `number`, its rank among the writes handed to
the host, for `set(after=)`.

### Who follows it

| Method | Meaning |
|---|---|
| `on_listen(callback)` | `callback(address, listening, count, why)` when the first client starts listening to a leaf (`True`, 1) and when the last one stops (`False`, 0), whatever the way: `why` is `"LISTEN"`, `"IGNORE"`, `"disconnected"`, `"dropped"` (silence), `"removed"`, `"added"` (listened to before it existed) or `"reset"` (0.5.0) |
| `listeners(address)` | how many clients listen to `address` now (0.5.0) |
| `listen_counts()` | address to how many clients listen to it (0.5.0) |
| `peers()` | the answer of `?PEERS`, as a dict: `CLIENTS` and `SENDERS` (README, Extensions) |
| `connections()` | the answer of `?PRISM_CONNECTIONS`, the earlier format |

From another thread, the last four wait for the server's next tick, at most 5 s;
from a callback, they answer at once. `on_listen` and `on_write` run on the
server's thread: they should not wait. [`examples/async_host.py`](examples/async_host.md)
uses all of them.

### Running

| Method | Meaning |
|---|---|
| `start()` | open the sockets and start the thread; returns the server. Raises what prevents it, `OSError` for a port taken. `RuntimeError` if already started |
| `close()` | stop, close the clients and the sockets, withdraw the announcement; waits up to 5 s for the thread. No callback runs once it has returned, unless it is called from one |
| `with server:` | `start()`, then `close()` |
| `owner` | the thread that owns the core, `None` when stopped |

## OscQueryClient

```python
OscQueryClient(host=None, port=None, device=None, name="python", interface="", rate=60.0, listen="all")
```

Follows one device: reads its tree, listens to every leaf, writes values, and
reconnects by itself. Give `host` and `port`, or `device`; anything else is
`ValueError("give host and port, or device")`.

| Argument | Default | Meaning |
|---|---|---|
| `host`, `port` | | the device's HTTP address |
| `device` | | the device's name, found over mDNS (the `mdns` extra) and followed when it comes back at another address. `start()` raises `RuntimeError` naming `prism-oscquery[mdns]` without `zeroconf` |
| `name` | `"python"` | what the device shows for this client: `CLIENT_NAME`, or `PRISM_NAME` on a device that declares `PRISM_CONNECTIONS` only. Sent on each connection |
| `interface` | `""` | where to look for `device`, and the address of the UDP socket: `""` every interface, `"localhost"`, an interface name or one of its addresses |
| `rate` | 60.0 | ticks per second |
| `listen` | `"all"` | what it listens to: `"all"` the device's parameters, `"none"`, or a set of addresses; an address chosen before it exists is listened to when it appears (0.5.0) |

| Attribute | Meaning |
|---|---|
| `state` | `"idle"`, `"fetching"`, `"opening"`, `"connected"` or `"waiting"` (for the next attempt) |
| `status` | `(state, message)`, the message as `on_status` gives it |
| `parameters` | the device's parameters, address to [`ParSpec`](#parspec), a copy |
| `udp_port` | the local UDP port, once started |
| `session` | the core's client session (see [Writing over UDP](#writing-over-udp)) |

| Method | Meaning |
|---|---|
| `wait_connected(timeout=None)` | `True` once connected, `False` after `timeout` seconds |
| `get(address)` | the last values known, as a tuple, or `None` |
| `set(address, *values)` | write a value, from any thread, in the same forms as the server's `set()`. Bounded as the device's `CLIPMODE` says; a write to a read-only leaf, or one that does not fit, is refused and logged |
| `pulse(address)` | fire a pulse of the device |
| `listen(*addresses)`, `ignore(*addresses)` | receive the values of these addresses too, or stop, from any thread (0.5.0). `IGNORE` goes in batches, as `LISTEN` (0.5.2) |
| `start()`, `close()`, `with client:` | as for the server. `close()` is not held by what the client still has to send: frames still waiting 0.25 s after it are dropped, and its thread ends, about 0.1 s after the call on this machine, 1.5 s at most in the tests (0.5.2); what the device sends meanwhile is read and dropped, so that its closing frame is not left behind it (0.5.3) |

A host name is reached at its first IPv4 address; an IPv6 address given as such
stays IPv6 (0.5.0). `LISTEN` goes 1,024 addresses at a time, while fewer than
4,096 frames wait for the WebSocket, so that a device of 340,000 leaves is
listened to in a few seconds (0.5.0); `IGNORE` too, in the same batches of
1,024 per tick at most, `IGNORE` first (0.5.2). A frame that waits for the
WebSocket is written by a task that sends the queue whole, as in 0.5.1, and
stops by itself when `close()` is called (0.5.3; 0.5.2 let the loop run every
64 frames, which halved `LISTEN` on a busy machine). A step of the connection fails after 5 s
without a byte from the device, not 5 s in all (0.5.0). A large tree is
decoded on a thread of its own, a node at a time, with the garbage collector
paused meanwhile (0.5.0; README, Limits).

On each reconnection the client reads the whole tree again, unless the device
answers its `ETag` with 304, and keeps the parameters whose type did not change.
A `PATH_CHANGED` reads the path it names, one reading at a time; an
`ATTRIBUTES_CHANGED` that carries the node is applied without reading it, one
without the node reads it in the same queue; a `PATH_RENAMED` is applied
without reading anything, the values kept (0.5.0). The delay between two attempts doubles,
up to a cap, and is reset by a success. The client pings the device every 5 s; a
device that answered a ping before and then stays silent for 15 s is taken as
gone. A device that never answers pings is kept.

### Writing over UDP

A client writes on the WebSocket. To write over UDP instead, set
`client.session.write_udp = True` before `start()`: values then go to the
device's `OSC_IP` and `OSC_PORT`, and the client declares its UDP port with
`START_OSC_STREAMING` to a device that declares `OSC_STREAMING`, so that the
device does not send it back its own writes.

## Callbacks

| Method | Called with |
|---|---|
| `on_change(callback)` | `callback(address, values)` for every value that came from the other side: a client's write on a server, a device's value on a client. `values` is a tuple, `()` for a pulse. Every pulse is a call of its own, in the order received: never compared with the previous one, nor merged with another of the same tick (a client reports the device's pulses since 0.5.1; up to 4,096 per tick, beyond, dropped and counted in `session.stats["pulses_dropped"]`) |
| `on_change(address, callback)` | the same, for that address only |
| `on_tree(callback)` (client) | `callback(parameters)`, the new `parameters`, when the device's parameters change |
| `on_status(callback)` (client) | `callback(state, message)` at each change of state |

They run on the object's thread, one at a time: they should not wait, and may
call `set()` of another object, which is how `examples/bridge.py` works. A
value set locally does not call `on_change`.

## ParSpec

What a client knows of a parameter, in `client.parameters`. A frozen dataclass of
`prism_oscquery.params`.

| Field | Meaning |
|---|---|
| `address` | the OSC address |
| `style` | `"Float"`, `"Int"`, `"Toggle"`, `"Str"`, `"Menu"`, `"Pulse"`, `"RGB"` or `"RGBA"` |
| `size` | the number of components, 1 to 4 |
| `typetags` | the device's `TYPE` |
| `mins`, `maxs` | one bound per component, from `RANGE` |
| `bounded` | `MIN` and `MAX` both present |
| `menu` | the names of a menu, else `None` |
| `readonly` | `ACCESS` 1 |
| `clipmodes` | one `CLIPMODE` per component; absent means `"none"` |
| `access` | `ACCESS` as served |
| `units` | `UNIT` as served |

A leaf with no equivalent (README, Limits) is not in `parameters`; the log says
`skipped <address>: <reason>`.

## Logging

Everything goes to the logger `prism_oscquery`: a skipped leaf and a server not
announced for lack of `zeroconf` at WARNING, the rest at INFO (states,
connections, refused writes, the announcement, pings).

python-zeroconf logs on its own logger, `zeroconf`. When an address of the
machine goes away (Wi-Fi off), it can no longer send from it and logs, once
per socket, a line such as `Error with socket 4 (('192.0.2.10', 5353))):
[Errno 49] Can't assign requested address (an address of this machine went
away; announced again on those that remain)`. Nothing is wrong: the server is
announced again on the addresses that remain. A filter that the server and
the client add to the logger `zeroconf` makes those lines, and those of a
network gone (`ENETDOWN`, `ENETUNREACH`, `EHOSTUNREACH`), one line without
the traceback (0.5.1); any other error of zeroconf keeps its traceback.

```python
import logging
logging.basicConfig(level=logging.INFO)
```

## The core

`prism_oscquery.server.Server` and `prism_oscquery.session.Session` are the server
and the client without I/O: the host gives them what arrives (HTTP requests,
WebSocket frames, datagrams, the time) and carries out the actions they return.
This is how PRISM's TouchDesigner component uses them, from its frames, with its
own sockets. They import the standard library only, and importing
`prism_oscquery` loads no network module. Their methods are documented in their
docstrings; a Python program uses `prism_oscquery.net` instead.

Since 0.5.1, `Session.flush_in()` returns, after `SetValues`, a
`Pulsed(addresses)`: the device's pulses received since the last call, every
one, in the order received. A host reports each address as a pulse of its
own; a host that does not handle `Pulsed` loses them, as before 0.5.1.
