# API reference

Version 0.4.0. Two layers:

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
OscQueryServer(name, http_port=7110, osc_port=7111, listen="", announce=True, interface="", rate=60.0)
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

| Attribute | Meaning |
|---|---|
| `http_port`, `osc_port` | the ports, the real ones once started |
| `announced` | the name it is announced under, once it is; `None` before |

### Parameters

Each `add_*` takes an OSC address: any depth, case kept, none of `#*,?[]{}` or
spaces. A leaf cannot also be the container of another leaf: `ValueError`
`"/a conflicts with /a/b"`, and the same for an address added twice. Parameters
may be added and removed while it serves; clients get `PATH_ADDED` and
`PATH_REMOVED` at the next tick.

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
| `remove(address)` | | `KeyError` for an unknown address |

`clip` is `"none"`, `"low"`, `"high"` or `"both"`: which of `min` and `max`
bound the values, published as `CLIPMODE`. The range is published in any case.
`readonly=True` publishes `ACCESS` 1 and refuses clients' writes; otherwise
`ACCESS` 3. `description` is published as `DESCRIPTION`, the address when it is
empty. Every leaf is `CRITICAL`.

### Values

| Method | Meaning |
|---|---|
| `set(address, *values)` | set a value, from any thread: `set("/a", 1.0)`, `set("/v", 1.0, 2.0)` or `set("/v", (1.0, 2.0))`. Bounded as `clip` says, an int rounded. `KeyError` for an unknown address, `ValueError` for a value that does not fit (wrong count, a menu name not among the names, a pulse). It reaches every client that listens, at the next tick |
| `pulse(address)` | fire a pulse; `ValueError` if the address is not one |
| `get(address)` | the values as a tuple, or `None` for a pulse or an unknown address. A `set()` shows here from the next tick |

### Who follows it

| Method | Meaning |
|---|---|
| `peers()` | the answer of `?PEERS`, as a dict: `CLIENTS` and `SENDERS` (README, Extensions) |
| `connections()` | the answer of `?PRISM_CONNECTIONS`, the earlier format |

From another thread, both wait for the server's next tick, at most 5 s; from a
callback, they answer at once.

### Running

| Method | Meaning |
|---|---|
| `start()` | open the sockets and start the thread; returns the server. Raises what prevents it, `OSError` for a port taken. `RuntimeError` if already started |
| `close()` | stop, close the clients and the sockets, withdraw the announcement; waits up to 5 s for the thread. No callback runs once it has returned, unless it is called from one |
| `with server:` | `start()`, then `close()` |
| `owner` | the thread that owns the core, `None` when stopped |

## OscQueryClient

```python
OscQueryClient(host=None, port=None, device=None, name="python", interface="", rate=60.0)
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
| `start()`, `close()`, `with client:` | as for the server |

On each reconnection the client reads the whole tree again and keeps the
parameters whose type did not change. The delay between two attempts doubles,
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
| `on_change(callback)` | `callback(address, values)` for every value that came from the other side: a client's write on a server, a device's value on a client. `values` is a tuple, `()` for a pulse |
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
