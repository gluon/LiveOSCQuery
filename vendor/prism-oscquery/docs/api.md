# API reference

Version 0.8.0, 2027-01-01. Two layers:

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
               http_idle_timeout=30.0, proposal_only=False, udp_receive_buffer=8388608,
               allowed_origins=())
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
| `calls_queue` | 16 MiB | bytes that may wait for a client before the calls of others are left out for it (0.8.0), see [A function that is listened to](#a-function-that-is-listened-to) |
| `http_idle_timeout` | 30.0 | seconds an HTTP reply waits for a reader that takes nothing, then is cut; a reply takes as long as its reader needs otherwise (0.5.0). A connection must still send its request, and a WebSocket open, within 10 s |
| `proposal_only` | `False` | speak the OSCQuery proposal and nothing else (0.5.0): `HOST_INFO` declares no extension outside it, the server sends none (no `ATTRIBUTES_CHANGED`: what it said goes into the `PATH_CHANGED`) and serves none (`?PEERS` and `?PRISM_CONNECTIONS` are 400; `CLIENT_NAME`, `PRISM_NAME` and `START_OSC_STREAMING` are ignored). `False` is the behaviour of 0.4.0 |
| `udp_receive_buffer` | 8388608 | bytes of datagrams the system keeps while the server's thread is busy (0.6.4); past them it drops the next ones and tells nobody. 0 leaves the system's default. The default is the most macOS gives without a change of `kern.ipc.maxsockbuf`: about 43,000 values of one float, against 4,100 with the system's own. A system that gives less is logged at level INFO; on Linux, `net.core.rmem_max` is the limit: 212,992 as installed, which keeps about 440 such values (220 without this option), so a burst of thousands needs it raised. Windows gives what is asked. The memory is taken only by datagrams that wait |
| `allowed_origins` | `()` | the origins of the web pages answered besides those of this machine and of its local network (0.7.0): `"http://example.org:8080"`, `"null"` for a page opened from a file, `"*"` for every page, as before 0.7.0. `ValueError` for anything else |

A browser lets the page of any site open a WebSocket to `127.0.0.1` or to an
address of the local network, and what comes on it is written (0.7.0). A request
is therefore answered 403, over HTTP as over the WebSocket, when its `Origin` is
that of another site. Answered: a program that is not a browser, which sends no
`Origin`; a page served from this machine, from a private or link-local address,
from a name in `.local`, `.internal` or `.home.arpa` or without a dot, or from
the address the request reached; the page of an application (`file://`,
`app://`). A page whose origin is `null`, opened from a file in most browsers but
also a frame any site can make, reads over HTTP and opens no WebSocket. Over
HTTP, a `Host` that is a name of the Internet is refused, unless it is this
machine's: a site whose name was made to lead here sends no `Origin` when it
reads. This machine's short name under any other domain is answered to a
program and refused to a browser, as a site can guess it; a browser is told by
its `Accept-Language`, or by a `User-Agent` that starts with `Mozilla/`. A
program that sends either is taken for one: it reaches the server by its
address, its name in `.local`, or an origin of `allowed_origins`. Each page
refused gets one line in the log. The rule,
without a socket, for a host with its own web server:
`prism_oscquery.weborigin.WebOrigins(allowed, machine).refused(origins, hosts,
websocket, reached, browser)`, with `browser` from
`weborigin.from_browser(accept_languages, user_agents)`; without it the request
is taken for a browser's.

A reading of the tree carries an `ETag`; a request whose `If-None-Match` is the
tree's current one is answered 304, without the tree (0.5.0). The tree is
written a slice of 4,000 leaves at a time, the server's tick running between
two slices.

A text frame `<address>?VALUE&FULL_PATH` on the WebSocket, or other attributes
of a leaf, is answered on that WebSocket with one object of the attributes
asked, behind what the client sent before (a `LISTEN` first): the reading a
client makes after its `LISTEN` (0.6.0). A path that is not a leaf is answered
nothing; so is any such query with `proposal_only`.

| Attribute | Meaning |
|---|---|
| `http_port`, `osc_port` | the ports, the real ones once started |
| `udp_receive_buffer` | the receive buffer the system gave, once started (Linux tells twice what was asked) |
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
| `add_call(address, typetags="", description="", listen=False)` | | a function (0.7.0): `ACCESS` 2, no `VALUE`, and `typetags` (`i`, `f`, `s`, `T`, `F`, `N`, `I`) as its `TYPE`, `I` when empty. Every message to it is a call, given to `on_call()`. `listen=True` (0.8.0): its calls go to the clients that listen to it, see [A function that is listened to](#a-function-that-is-listened-to) |
| `remove(path)` | | a leaf, or a container with every leaf below it (0.5.0): one `PATH_REMOVED` for `path`. `KeyError` for a path that is neither |
| `rename(old, new)` | | move a leaf or a container, with everything below it, its values and its listeners: one `PATH_RENAMED` with `OLD` and `NEW`; the clients that listened to the old addresses get the values of the new ones without a new `LISTEN` (proposal, l. 165). `KeyError` for an `old` that is not there, `ValueError` for a `new` that is not an OSC address, is taken, or is inside `old` (0.5.0) |
| `describe(path, text)` | | the `DESCRIPTION` of a container, written before its `CONTENTS`; `KeyError` for a path that is not a container (0.5.0) |
| `with batch():` | | the `add_*()`, `remove()`, `rename()` and `describe()` made inside it are published together, at the first tick after it ends: one set of commands, one `PATH_CHANGED` (0.5.0) |

`clip` is `"none"`, `"low"`, `"high"` or `"both"`: which of `min` and `max`
bound the values, published as `CLIPMODE`. The range is published in any case.
`readonly=True` publishes `ACCESS` 1 and refuses clients' writes;
`writeonly=True` (every `add_*` but `add_pulse`, 0.5.0) publishes `ACCESS` 2,
no `VALUE`, `?VALUE` answered 204, its value never sent to a client that listens to it, nor back to
its writer (0.6.0), and `set()` on it raises `ValueError`;
otherwise `ACCESS` 3. `description` is published as `DESCRIPTION`, the address when it is
empty. Every leaf is `CRITICAL`.

### Values

| Method | Meaning |
|---|---|
| `set(address, *values, after=None, bound=True)` | set a value, from any thread: `set("/a", 1.0)`, `set("/v", 1.0, 2.0)` or `set("/v", (1.0, 2.0))`. Bounded as `clip` says, an int rounded. `KeyError` for an unknown address, `ValueError` for a value that does not fit (wrong count, a menu name not among the names, a pulse, a write-only leaf; NaN or an infinity, 0.6.0, which a client's write is refused for too; a float beyond 32 bits once bounded, 0.7.0). It reaches every client that listens, at the next tick; only the values set since the last tick are compared (0.5.0). `after`: the `number` of the last write the host had applied when it read the value (`on_write(defer=True)`); a value read before a newer write is dropped (0.5.0), also when it comes once that write is applied (0.7.0). `bound=False` (0.7.0): the value the host really holds, published as it is outside the range declared, an int still rounded |
| `pulse(address)` | fire a pulse; `ValueError` if the address is not one |
| `call(address, *args)` | call a function added with `listen=True` (0.8.0), from any thread: every client that listens to it gets it, `on_call()` does not. The arguments take the types published, those beyond them the type of their value. `KeyError` for an unknown address, `ValueError` for anything else that cannot be called so |
| `get(address)` | the values as a tuple, or `None` for a pulse or an unknown address. A `set()` shows here from the next tick |

### What clients write

| Method | Meaning |
|---|---|
| `on_write(callback, defer=False)` | `callback(write)`, a `Write`, for each value a client writes (0.5.0). Without `defer`, after the value is applied, as `on_change()`. With `defer=True`, the value is neither applied nor sent: the host applies it when it can, by its own rule, then calls `applied()` |
| `applied(write, *values, bound=True)` | the host applied `write` and holds `values`, from any thread: they go to the clients that listen, the writer excepted if it got what it wrote, the writer too if they differ (a bound, a refusal), if `CLIPMODE` bounded what it wrote (0.7.0), or if its write crossed a different value the server had just sent it (0.6.0). `bound` as for `set()` (0.7.0). A write older than the last one handed for its address is dropped: a newer one is on its way (0.5.0) |
| `on_call(callback, judge=False)` | `callback(call)`, a `Call`, for each message to a function (`add_call()`), in the order received, at the tick (0.7.0). `judge=True` (0.8.0): each call, of every function, waits for `accept_call()` or `refuse_call()` |
| `accept_call(call)`, `refuse_call(call)` | the host's answer to a call it judges, from any thread, at once (0.8.0). `False` when it is too late, and then the call is refused: see [A function that is listened to](#a-function-that-is-listened-to) |

`set()`, `set(after=)` and `applied()` also take a leaf that a host put in the
core itself (`server.core.leaves`, by `Server.change()` or `Server.reindex()`)
rather than with `add_*()`: the leaf is looked up there when `add_*()` did not
declare it, and the value is bounded as that leaf says (0.6.0; before, a
`KeyError`). An address neither holds is still a `KeyError`.

`Write` (`prism_oscquery.net.server.Write`, a dataclass): `address`; `values`,
bounded as its `CLIPMODE` says; `client`, who wrote it; `arrived`, when it was
received (`time.monotonic()`); `number`, its rank among the writes handed to
the host, for `set(after=)`; `as_written`, `True` when `values` are those the
client sent, `False` when `CLIPMODE` bounded them (0.6.0): a host that applies
the write later knows the writer is to be told the bound, which `applied()`
does when it holds the bounded value. The core's `Written` carries the same
field.

`Call` (`prism_oscquery.net.server.Call`, a dataclass, 0.7.0): `address`;
`args`, a tuple, as the client sent them: they are not checked against the
`TYPE` published, the host does it. An impulse carries no value and is left
out, so a client that fires an impulse calls with `()`; `client` and `arrived`
as for `Write`. A parameter keeps the last value of a tick; a function gets
every message, four in one bundle as four calls. Past 4,096 waiting for a tick
they are refused, and counted in `calls_refused` (0.8.0) and in
`server.core.stats["dropped"]`. `number` is 0, or the call's own when it waits
for an answer (0.8.0).

### A function that is listened to

Since 0.8.0 (rule R20 of the PRISM specification). When someone strikes on one
screen, the others show the impact:

```python
server.add_call("/bol/strike", "fff", "x, y, velocity", listen=True)
```

The server declares `LISTEN_CALLS` in its `EXTENSIONS`, and each function says
in the tree whether its calls can be listened to, `"LISTEN_CALLS": true` or
`false`. A client that sent `LISTEN` for it gets every call of the others and
those the host makes with `call()`, one by one, in one order for all, with the
arguments as they were sent; its author does not get it back. A call is no
value: nothing of it is in the tree, and a client that listens afterwards does
not get it. With `proposal_only`, nothing of this is declared nor sent.

Without a judge, a call is accepted as it is received, and leaves at the next
tick, 17 ms at most. A tick takes 4,096 calls at most, all functions and all
clients together: past them a call is refused, and counted in `calls_refused`. A host that wants to refuse some judges them all:

```python
def strike(call):
    if engine.busy():
        server.refuse_call(call)
    elif server.accept_call(call):      # accept first, apply then
        engine.strike(*call.args)

server.on_call(strike, judge=True)
```

- Nothing leaves before the answer, which may come later, from another thread
  and in another order: the calls leave in the order they were accepted, those
  of `call()` in their place.
- A call waits 5 s for its answer, from when it was received; 4,096 wait at
  most. Past either it is refused, and `accept_call()` returns `False`.
- A refused call goes to nobody, and its author is not told. The host does not
  change the arguments of a call: it refuses it, and makes its own.

| Attribute | Meaning |
|---|---|
| `calls_refused` | the calls refused since the start: by the host, for want of an answer, or because 4,096 waited |
| `calls_lost` | the calls left out since the start for clients that read too slowly, one for each client that missed one. `?PEERS` and `peers()` give the count of each client, `CALLS_LOST` |

A client reads too slowly when `calls_queue` bytes (16 MiB) wait to leave for
it: the calls that do not fit are left out for that client, the others keep
their order, and the log says it once. What the network loses over UDP is not
seen.

### Clients that have UDP only

A program that knows OSC over UDP and nothing else cannot send `LISTEN`. The
host subscribes it (0.7.0):

```python
client = server.udp_open("192.0.2.20", 9000)
server.udp_listen(client, "/filter/cutoff")
```

| Method | Meaning |
|---|---|
| `udp_open(host, port)` | a client the values go to over UDP; returns it, the same for the same destination. `ValueError` for anything but an IPv4 address and a port, `RuntimeError` when the server does not run |
| `udp_listen(client, address)` | it gets the value held, then every change; again for an address it listens to, the value held once more. `KeyError` for a client that is not open |
| `udp_ignore(client, address)` | it gets it no more |
| `udp_close(client)` | it gets nothing more; nothing if it is not open. `close()` closes them all |
| `on_datagram(callback)` | `callback(data, peer)` for each datagram of the OSC port before it is read, `peer` being `(host, port)`: it returns `None` to leave it, `True` when the host took it, or the bytes to read instead (a bundle without the messages the host took) |

The values of a tick come in one bundle, in the order they changed, or in
several under 1,400 bytes when they do not fit one; one value alone comes as a
message (0.8.0; before, one message a datagram, never a bundle: the program
must now read bundles). No command of the tree is sent; a value longer than
9,216 bytes is not sent, and is logged once. It counts among the listeners: `on_listen()` tells it, `?PEERS`
shows it with its `IP` and `OSC_PORT`, without `PORT`. `rename()` keeps its
subscriptions. UDP does not say that a program left: it is never pinged nor
closed for its silence, the host closes it. The values leave from another port
than `osc_port`.

This package reads no command on the OSC port: the proposal has none. A host
that wants some takes them with `on_datagram()`, and answers for them: that
port has no authentication, so it should send only to the address that asked,
bound how many destinations it holds, and let them expire.

### Who follows it

| Method | Meaning |
|---|---|
| `on_listen(callback)` | `callback(address, listening, count, why)` when the first client starts listening to a leaf (`True`, 1) and when the last one stops (`False`, 0), whatever the way: `why` is `"LISTEN"`, `"IGNORE"`, `"disconnected"`, `"dropped"` (silence), `"removed"`, `"added"` (listened to before it existed) or `"reset"` (0.5.0) |
| `listeners(address)` | how many clients listen to `address` now (0.5.0) |
| `listen_counts()` | address to how many clients listen to it (0.5.0) |
| `peers()` | the answer of `?PEERS`, as a dict: `CLIENTS` and `SENDERS` (README, Extensions) |
| `connections()` | the answer of `?PRISM_CONNECTIONS`, the earlier format |
| `closes` | the last 64 WebSocket closes, oldest first, as [`Closed`](#closed) with `client` set (`host:port`); each is logged, at `WARNING` unless the client said goodbye (1000 or 1001) (0.6.0) |

From another thread, the last four wait for the server's next tick, at most 5 s;
from a callback, they answer at once. `on_listen` and `on_write` run on the
server's thread: they should not wait. [`examples/async_host.py`](examples/async_host.md)
uses all of them.

### Running

| Method | Meaning |
|---|---|
| `start()` | open the sockets and start the thread; returns the server. Raises what prevents it, `OSError` for a port taken. `RuntimeError` if already started |
| `close()` | stop, close the clients and the sockets, withdraw the announcement; waits up to 5 s for the thread. No callback runs once it has returned, unless it is called from one |
| `after(callback)` | `callback()` on the server's thread once every request made before it from the same thread (`set()`, `pulse()`, `applied()`) has entered the core (0.6.0). Nothing runs once closed |
| `with server:` | `start()`, then `close()` |
| `owner` | the thread that owns the core, `None` when stopped |

## OscQueryClient

```python
OscQueryClient(host=None, port=None, device=None, name="python", interface="", rate=60.0, listen="all",
               read_after_listen=True)
```

Follows one device: reads its tree, listens to every leaf, writes values, and
reconnects by itself. Give `host` and `port`, or `device`; anything else is
`ValueError("give host and port, or device")`.

| Argument | Default | Meaning |
|---|---|---|
| `host`, `port` | | the device's HTTP address |
| `device` | | the device's name, found over mDNS (the `mdns` extra) and followed when it comes back at another address. `start()` raises `RuntimeError` naming `prism-oscquery[mdns]` without `zeroconf` |
| `name` | `"python"` | what the device shows for this client: `CLIENT_NAME`, or `PRISM_NAME` on a device that declares `PRISM_CONNECTIONS` only. Sent on each connection |
| `interface` | `""` | where to look for `device`, and the address of the UDP socket: `""` every interface, `"localhost"`, an interface name or one of its addresses; the interfaces are read again at each device found (0.6.0), so a change of network is followed |
| `rate` | 60.0 | ticks per second |
| `listen` | `"all"` | what it listens to: `"all"` the device's parameters, `"none"`, or a set of addresses; an address chosen before it exists is listened to when it appears (0.5.0) |
| `read_after_listen` | `True` | read each value again behind its `LISTEN`, so that a value the device changed before the `LISTEN` reached it is not left stale (0.6.0, see below). `False`: nothing follows `LISTEN`, as before 0.6.0 |

| Attribute | Meaning |
|---|---|
| `state` | `"idle"`, `"fetching"`, `"opening"`, `"connected"` or `"waiting"` (for the next attempt) |
| `status` | `(state, message)`, the message as `on_status` gives it |
| `last_close` | why the last WebSocket closed, a [`Closed`](#closed), or `None`; the `waiting` status that follows says it too (0.6.0) |
| `parameters` | the device's parameters, address to [`ParSpec`](#parspec), a copy |
| `udp_port` | the local UDP port, once started |
| `session` | the core's client session (see [Writing over UDP](#writing-over-udp)) |

| Method | Meaning |
|---|---|
| `wait_connected(timeout=None)` | `True` once connected, `False` after `timeout` seconds |
| `get(address)` | the last values known, as a tuple, or `None` |
| `set(address, *values)` | write a value, from any thread, in the same forms as the server's `set()`. Bounded as the device's `CLIPMODE` says; a write to a read-only leaf, or one that does not fit, is refused and logged, and `get()` keeps the device's value (0.6.0); so is NaN or an infinity, never sent (0.6.0). A write equal to the value last known of a leaf the client listens to is not sent; one to a leaf it does not listen to always is (0.6.0): the device may have changed it since. A parameter, whatever the leaf: for a function of the device, `call()` |
| `call(address, *args)` | call a function of the device, from any thread (0.7.1): every call leaves, in the order made, two alike and several in one tick included. See [Calling a function](#calling-a-function) |
| `on_call(callback)` | `callback(call)`, a `Call`, for each call that another client or the device makes of a function this client listens to (0.8.0): see [Listening to a function](#listening-to-a-function) |
| `pulse(address)` | fire a pulse of the device |
| `listen(*addresses)`, `ignore(*addresses)` | receive the values of these addresses too, or stop, from any thread (0.5.0). `IGNORE` goes in batches, as `LISTEN` (0.5.2) |
| `after(callback)` | `callback()` on the client's thread once every request made before it from the same thread (`set()`, `pulse()`, `listen()`, `ignore()`) has entered the session: a write is then on its way to the device (0.6.0). What `on_change()` reports before it was applied before those requests and may be older than a write among them; what it reports after comes from a session that holds them. A host that applies values on its own thread drops, for an address it wrote, what came before the mark. Nothing runs once closed |
| `start()`, `close()`, `with client:` | as for the server. `close()` is not held by what the client still has to send: frames still waiting 0.25 s after it are dropped, and its thread ends, about 0.1 s after the call on this machine, 1.5 s at most in the tests (0.5.2); what the device sends meanwhile is read and dropped, so that its closing frame is not left behind it (0.5.3); a reading over HTTP is ended, its reply under way or not, and so is the decoding of a tree (0.7.2). A connection being opened is not ended: see [Limits](../README.md#limits) |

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
paused meanwhile (0.5.0; README, Limits), and let go a node at a time once
applied, the client's loop running between two batches (0.6.0).

### Calling a function

A function is a leaf published with `ACCESS` 2 and no `VALUE`, as the server's
`add_call()` does. Every call of it leaves, in the order made, where a parameter
sends the last value of a tick, and not its own last write again:

```python
client.call("/bol/strike", 0.5, 3)
client.call("/bol/strike", 0.5, 3)      # a second strike
```

- The arguments take the types of the `TYPE` published: `1` for an `f` leaves as
  a float. Those beyond it leave as the type of their Python value, since a
  device may publish only the arguments it needs. Without argument, a function
  of `TYPE` `I` or `N` gets an impulse.
- A function of mixed types, such as `fis`, has no equivalent among the
  parameters: it is not in `parameters`, the log says `skipped`, and it is
  called all the same.
- Refused and logged, never sent: an address that is no function (`set()` writes
  a parameter, `pulse()` fires an impulse of `ACCESS` 3), fewer arguments than
  the `TYPE` has, a number that is not finite or that its OSC type does not
  hold. As for `set()`, a `CLIPMODE` bounds an argument.
- `set()` does not call: it writes a parameter, whatever the leaf, as in 0.7.0.
  Of two alike the second is not sent, of several in one tick the last one is,
  a function of `TYPE` `I` or `N` gets an impulse without the values given, and
  one of mixed types gets nothing. The tree does not tell a function from a
  parameter published with `writeonly=True`, `ACCESS` 2 and no `VALUE` both, so
  the program chooses. The first `set()` of such an address is said in the log,
  once per address and at level INFO, with the name of `call()`.
- A leaf of `ACCESS` 2 that has a `VALUE` is a parameter: `call()` refuses it.
- A device made with this package keeps 4,096 calls at most between two of its
  ticks, and drops the others.

### Listening to a function

```python
client.on_call(lambda call: print(call.address, call.args))
client.listen("/bol/strike")            # or listen="all", the default
```

`LISTEN` goes for a function only where the device says that its calls can be
listened to: `LISTEN_CALLS` in its `EXTENSIONS`, and `true` on the node. Every
call received is given once, in order, two alike included, whatever the types
of its arguments; it is not given to `on_change()`, and `get()` does not hold
it. `call.client` is `None`: the device does not say who called. A client does
not see its own calls come back, nor whether one was refused. Past 65,536
waiting for a tick they are dropped, counted in
`client.session.stats["calls_dropped"]`, and logged.

For a leaf of `ACCESS` 2 without `VALUE`, on a device that does not declare it,
no `LISTEN` goes any more (0.8.0): nothing would come.

### For a host of the core

`Session.call(address, args)`, `Session.is_function(address)`
and `Leaf.function`. `Session.user_change()` is unchanged: it writes a parameter.

### Reading after LISTEN

A device sends nothing for a leaf nobody listens to: a value it changed between
the reading of the tree and the moment the `LISTEN` reached it was never sent,
and stayed stale on the client until the device changed it again (0.6.0 fixes
it). With `read_after_listen`, each `LISTEN` of a leaf that has a value (not a
pulse, not `ACCESS` 2) is followed on the same WebSocket by
`<address>?VALUE&FULL_PATH`, which the device answers once it has applied the
`LISTEN`, as libossia's server does. At most 32 readings wait for their
answer at once (`Session.listen_reads_ws`; 256 in 0.6.1); the others are held
and go in order as answers come, ahead of the next `LISTEN`: a write of this
client, and the values of the device, wait behind them. The answer is matched
to its reading by its `FULL_PATH`, never by its rank, and dropped when a value
of that leaf came first or when this client wrote it since the reading: both
are newer. A device that answers nothing on the WebSocket within 1 s of the
first reading (a server with `proposal_only`, which has no such query) is read
over HTTP, `?VALUE`, eight readings at a time; a reading left unanswered for
5 s is asked over HTTP once.

Past 256 leaves listened to at once (`Session.listen_reads_each`, 0.6.2), they
are read together instead, so that the readings of a large tree hold neither
the writes nor the values: one reading on the WebSocket behind the last
`LISTEN`, whose answer says that all are applied, then one `GET` of the
smallest container that holds them, with the tree's ETag when that is `/` (a
device unchanged since answers 304). A leaf whose value came meanwhile, or that
this client wrote, keeps it; 1,024 values at most are applied per tick. Leaves
fewer than one in eight of their container are read one by one, and so are
those of a container that could not be read twice.
`Session.listen_reads_left()` is how many values are still to come or to apply.

On each reconnection the client reads the whole tree again, unless the device
answers its `ETag` with 304, and keeps the parameters whose type did not change.
Once connected, and its `LISTEN` gone, it reads the tree once more, with the
`ETag`: what the device published, removed or renamed between the first reading
and the opening of the WebSocket was announced to nobody (0.7.3). `on_tree()` is
called again only if the leaves changed.
A `PATH_CHANGED` reads the path it names, one reading at a time; an
`ATTRIBUTES_CHANGED` that carries the node is applied without reading it, one
without the node reads it in the same queue; a `PATH_RENAMED` is applied
without reading anything, the values kept (0.5.0). The delay between two attempts doubles,
up to a cap, and is reset by a success. The client pings the device every 5 s and
any frame from the device counts as an answer (D-0113, R16): a device that
sends nothing for 15 s, neither a pong nor a value, is taken as gone, whether
it ever answered a ping or not. A busy device whose pongs come late is kept
while its values come, and so is one that never answers pings.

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

### Closed

`prism_oscquery.net.Closed(by, code, reason, client, at)`: why a WebSocket
closed (0.6.0). `by` is the side that sent the first closing frame,
`"device"` or `"client"`, or `""` when none came: the connection was lost
(`code` 1006). `code` and `reason` are that frame's; `at` is
`time.monotonic()`. `str()` gives `closed by the device: 1013 (65537 frames
waiting)`, `closed by the client: 1000` or `lost without a closing frame
(1006)`. The sides close with a reason of their own:

| Who | Code | Reason |
|---|---|---|
| device | 1013 | `<n> frames waiting`: more than 65,536 frames wait for that client |
| device | 1011 | `answered nothing for <n> s`: no frame and no pong for 15 s |
| client | 1011 | `nothing came from the device in 15 s` |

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
`skipped <address>: <reason>`. If it is a function, `call()` still calls it
(0.7.1).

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

`Server.reindex(added=(), removed=(), renamed=())` (0.6.0) is for a host that
keeps its own table of leaves and writes `Server.leaves` and `Server.values`
itself, without a `Leaf` made by `change()` for each one: `leaves` may be any
mapping whose `get()` and `[]` give a `Leaf`, made on demand. The host says what
it changed, in the order `change()` takes it (`removed` paths, a leaf or a
container and all below it, then `renamed` (old, new) paths, then `added`
leaves, or leaves changed in place); the index of the containers that
`tree_json()` and `node()` read, and the JSON kept of each leaf, follow, and
`etag()` changes, so that a client holding an older tree is not answered 304.
Nothing is queued for the clients: the commands are the host's. Without
arguments, the index is made again from every key of `leaves`.

Since 0.7.0, a reading of the tree keeps the JSON of each leaf and the values
it was written from, not the `Leaf`: a table that makes its `Leaf` on demand
gets no object per leaf from it. A leaf replaced in `Server.leaves` without
`reindex(added=[address])` is served from the JSON kept.

With `defer_writes`, `Server.applied(address, values, origin, written,
as_written=True)` takes the `as_written` of the `Written` (0.7.0): `False`, the
writer is told the value held. A leaf whose `call` is true is a function
(0.7.0): `flush_in()` returns a `Called(address, args, origin, arrived, number)` for
each message to it, whatever its `kind`. `ws_open(client, now, host,
osc_port=)` opens a client the host sends to over UDP (0.7.0): no `Ping`, and
no `CloseWs` for its silence.

`Session(read_after_listen=False)`: the core's session sends nothing after a
`LISTEN` unless the host asks for it (0.6.0); its readings over HTTP are
`Fetch` actions of purpose `"listened"`, and `"values"` for a container (0.6.2,
with an `etag` when it is `/`: the body of a 304 is `NOT_MODIFIED`), handed
back to `on_fetch()` as the others. The tree read once more after the connection
(`Session.confirming(attempt)`) may be handed back as `SAME_LEAVES` when
`same_leaves(doc, session.tree)`, a generator that lets the host's loop run
between two pieces, returns `True` (0.7.3).

A step of the connection (reading `HOST_INFO` and the tree, opening the
WebSocket) times out after `Session.timeout` seconds (5) without anything from
the device. A host calls `Session.progress(now, attempt)` when the headers of a
reply come, as its bytes arrive, when it is read and once it is applied, and
holds the step while it decodes it: `held = Session.hold(now, attempt)`, then
`Session.release(held, now)` (0.6.3); the step does not time out in between.
Once the device has answered in an attempt, `Session.announced()` at another
address keeps that address for the next attempt instead of starting one
(0.6.3).

Since 0.6.0, a value of the device that does not suit the type of its leaf (a
string for a float leaf, a number no int32 holds for an int leaf) is ignored
by `Session`, wherever it comes from (a value, the answer to a reading, the
`VALUE` of the tree), counted in `Session.stats["mistyped"]` and returned once
per address as a `Log`; `prism_oscquery.values.fits(spec, args)` says whether a
value suits a `ParSpec`. `Server` refuses a number that is not finite, and for
an int leaf a number 32 bits do not hold, as it refuses a write to a read-only
leaf (`Server.stats["refused"]`), and remembers the last `MAX_LOGGED` (1,024)
lines it logged once. A value of the host itself that is not finite, or that
32 bits do not hold (for an int leaf; for a float leaf too since 0.7.0), given to `frame_values()`, `update()`,
`change()` or `applied()`, is ignored: the leaf keeps the value it had,
`Server.stats["host_ignored"]` counts each time the value of a leaf becomes
one, and it is returned once per address as a `Log`.
A host that writes `Server.values` itself (`reindex()`) answers for what it
puts there.

Since 0.5.1, `Session.flush_in()` returns, after `SetValues`, a
`Pulsed(addresses)`: the device's pulses received since the last call, every
one, in the order received. A host reports each address as a pulse of its
own; a host that does not handle `Pulsed` loses them, as before 0.5.1.
