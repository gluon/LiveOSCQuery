# What this project asks of prism-oscquery

Requests to the core, to be sent to prism-oscquery. Nothing here is patched
into `vendor/`, which stays the released tree of its tag.

Written against prism-oscquery 0.5.0, and still open in 0.5.1, which changes
nothing they concern. Each row says what this project does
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
