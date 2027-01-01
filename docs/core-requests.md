# What this project asks of prism-oscquery

Requests to the core, to be sent to prism-oscquery. Nothing here is patched
into `vendor/`, which stays the released tree of its tag.

Written against prism-oscquery 0.5.0, still open in 0.5.3. **prism-oscquery
0.6.0 offers what each of the three asks for** (below, under each); this
project, on 0.6.0 since 2026-12-03, has not dropped its detours yet: doing so
changes the tree and the write paths, and needs the benches in Live. Each row says what this project does
instead today, and what it would drop if the core offered the API. The
internals these detours touch are listed and pinned in
`tests/test_core_internals.py`.

## 1. Publish a tree without a Leaf object per leaf

`Server.change()` and `OscQueryServer.batch()` take `added` as
`address -> Leaf`: one object per leaf. On a full Live set that is the object
per leaf phase 3 removed after measuring, inside Live, what the garbage
collector then costs: with one node and one leaf object per address the
collector tracked 2.3 million objects and a full collection held the GIL, and
Live with it, 455 ms during a read; with a table of shape numbers instead
(`Leaves`, `Shape` in `app/server.py`) it tracks 194,000 and a full collection
takes 31 to 52 ms. So this project writes the core's tables itself
(`CountingServer.restructure()`), which is what most of the list in
`tests/test_core_internals.py` is for.

What would remove the detour: a way to keep the core's container index in
step with a leaves table the host owns. `Server.leaves` may already be any
mapping that answers `get()` and `__getitem__` and makes its `Leaf` on demand,
which is how `tree_json()` and `node()` work here. What is missing is public
upkeep of what is derived from it:

- `Server.reindex(added=(), removed=(), renamed=())`, or a plain
  `Server.reindex()` over the keys of `leaves`: rebuild `_kids` and `_order`
  so that `tree_json()` and `node()` see the containers, and drop `_json`,
  `_json_leaf` and `_json_values` for what left. Today `restructure()` writes
  nothing of this, and `_container()` in `app/server.py` writes the container
  JSON itself, a slice at a time, instead of `tree_json()`.
- the same call, or `Server.touched()`, to raise the generation `etag()` is
  built on. Today `restructure()` raises `_generation` by hand, or a client
  holding an older tree would be answered 304 for ever.

With those two, this project would drop `_container()`, `value_json()` and
`Shape.tail`, and use the core's sliced `tree_json()` with its own JSON cache.

0.6.0: `Server.reindex(added, removed, renamed)`, or without arguments over
every key of `leaves`; it keeps the container index and the JSON kept of each
leaf in step, and raises the generation `etag()` is built on. Not used yet.

## 2. Say whether a write was bounded, in the action that hands it over

`Written`, and the `Write` built from it, carry the value as `flush_in()` took
it, bounded as `CLIPMODE` says, but not whether it had to be bounded. With
`defer_writes` the core neither applies the value nor answers the writer, so a
client that writes outside the published `RANGE` is never told the bound it
got, which the proposal asks for (l. 149) and which this project proved in
phase 1 and checks in `bench/phase2.py`.

Today `CountingServer.flush_in()` wraps the core's to note the addresses whose
incoming value was not taken as written, read from `_in[address][2]`, and
`_applied_write()` tells the writer.

What would remove the detour: `as_written: bool` on `Written` and on `Write`,
or the raw arguments beside the bounded values.

0.6.0: `Written.as_written` and `Write.as_written`, `False` when `CLIPMODE`
bounded the value. Not used yet.

## 3. Let a host that owns its tree use set(after=) and applied()

`OscQueryServer.set(address, *values, after=None)` and
`OscQueryServer.applied(write, *values)` both start at `self._leaves[address]`,
the registry `add_*()` fills. A host that publishes its own tree, as this one
does, has an empty registry: both raise `KeyError`. `tests/test_core_050.py`
pins that, so the day it stops being true this project can drop the detour.

Today the values go through `_set_local(address, values, after)` and the core's
own `Server.applied(address, values, origin, written)`, which do work with a
host-owned leaves table.

What would remove the detour: both methods falling back to `core.leaves` when
the registry does not hold the address, or a variant taking values the host
has already coerced.

0.6.0: both take a leaf the host put in the core itself.
`tests/test_core_060.py` checks the public `set()` on this server; the test
of `tests/test_core_050.py` that pinned the `KeyError` is gone. Not used yet.

## 4. Subscribe over UDP, and send to a client with no WebSocket

Added in 0.2.0, against prism-oscquery 0.6.4. A client with no WebSocket
subscribes with `/oscquery/listen` (address, port) on the OSC port, and the
values go to it over UDP. The core has no command on the OSC port, and no
client that is not a WebSocket: it reads UDP and never sends any.

Today `LiveServer` overrides `OscQueryServer._datagram()` to take
`/oscquery/listen` and `/oscquery/ignore` before the core sees them, opens
each destination as a client of the core with the public `ws_open()`,
`ws_text()` (`LISTEN`, `IGNORE`), `ws_pong()` and `ws_close()`, so that the
core counts its listeners, follows renames and decides what to send, and
sends the core's `SendBinary` actions for those clients through
`OscQueryServer._udp`, the transport the core opens on the OSC port.

What would remove the detour: a client kind of the core whose frames leave
over UDP to a host and port (`udp_open(client, host, port)`), with the
commands on the OSC port and an expiry the host chooses.

0.7.0: `udp_open()`, `udp_listen()`, `udp_ignore()`, `udp_close()` and
`on_datagram()`, the commands and the expiry left to the host. Not used yet.
Since 0.8.0 what `udp_open()` sends leaves in one bundle a tick; this server
sends one plain message a datagram, for the receivers that read no bundle
([clients.md](clients.md)), so it keeps its own sending.

## 5. Take a message to a function as a call, every one of them

Added in 0.2.0, against prism-oscquery 0.6.4. The core keeps the last value
of an address in a frame (`_in`, then `flush_in()`): right for a parameter,
wrong for a function, where two messages are two calls. Four `add_note`
sent in one bundle added one note. The core also checks a message against
the leaf's `TYPE` before handing it over, which a function with optional
arguments or arguments of several types does not fit.

Today `CountingServer` overrides `Server._receive(data, origin, udp, now)`:
the messages to a function leaf are taken out first, decoded with the public
`decode_packet()`, and kept in `calls` with their arguments as sent; the
rest of the packet goes to the core's `_receive()` as it came.

What would remove the detour: a leaf flag, or a kind, "call", whose every
message the core hands to the host as it arrives, with its arguments
undecoded against the `TYPE` (`on_call(callback)`).

0.7.0: `add_call()`, `on_call()`, and `Leaf.call` for a host that makes its own
leaves. Not used yet. 0.8.0 lets other clients listen to the calls
(`LISTEN_CALLS`): not offered here.
