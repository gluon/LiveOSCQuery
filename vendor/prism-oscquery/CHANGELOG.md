# Changelog

Every notable change of prism-oscquery. Format:
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions:
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Up to 0.4.0 this package was developed as the core of the TouchDesigner component
`oscquery` of prism-td-components, and released inside it under the tags
`oscquery/vX.Y.Z`. That history is in the component's
[CHANGELOG](https://gitlab.prism.cnrs.fr/labo/outils/prism-td-components/-/blob/oscquery/v0.4.0/oscquery/CHANGELOG.md).
This repository is the only source of the package since 0.4.0.

## [Unreleased]

## [0.8.0] - 2027-01-01

A function is listened to: when someone strikes on one screen, the others get
the strike (rule R20 of the PRISM specification 1.6.0).

### Added

- Server: `add_call(listen=True)`. Each call goes to every client that listens
  to the function, in one order, two alike included, its author excepted.
  `call()` for the host's own. Every function says `LISTEN_CALLS` in the tree,
  `true` or `false`, and `EXTENSIONS` declares it, except with `proposal_only`.
- Server: a host may judge the calls, `on_call(callback, judge=True)`, then
  `accept_call()` or `refuse_call()`, from any thread. 4,096 wait at most, 5 s
  each; `calls_refused` counts those refused.
- Server: `calls_queue`, 16 MiB: past it, the calls to a client that reads too
  slowly are left out and counted, `calls_lost`, and `CALLS_LOST` in `?PEERS`.
- Client: `on_call()` gives every call received of the functions it listens to.
- `examples/calls.py`.

### Behavior changes

- Server: a program with UDP only (`udp_open()`) gets the values of a tick in
  one bundle, or in several under 1,400 bytes, no longer one message a
  datagram: rule R11. **A program that does not read OSC bundles no longer gets
  the values that change together.**
- Client: no `LISTEN` goes any more for a leaf of `ACCESS` 2 without `VALUE` on a
  device that does not declare `LISTEN_CALLS`, nor on one that says `false`
  (rules R5 and R20): nothing came for it.
- Server: a call past 4,096 in one tick, dropped as before, is also counted in
  `calls_refused`.

### Changed

- `Call.number` and the core's `Called.number`, 0 for a call that is not judged.

### Fixed

- Server: the impulses a client writes in a bundle reached the others after the
  values of that bundle, wherever they were written. What is received or
  changed in a tick now leaves in that order; of two values of a leaf, the last
  one, in its own place. The host's `set()` and `pulse()` too.
- Server: a value set, or a pulse fired, just before or after a `rename()` of
  its leaf, in the same tick, was lost, `get()` included; so was, for the
  others, a value a client wrote in that tick.

## [0.7.3] - 2026-12-30

A leaf that a device publishes while a client connects reaches that client.

### Fixed

- Client: what a device publishes, removes or renames after the client read its
  tree and before the WebSocket is open was announced to nobody: the client
  stayed without that leaf, or with one that was gone, until it connected
  again. It now reads the tree once more, when it is connected and its `LISTEN`
  have gone. At least since 0.5.2. A device that answers `ETag` and did not
  change answers 304; another sends its tree a second time. A tree that differs
  by its values alone rebuilds nothing and calls no `on_tree()`.
- Client: a tree change announced while the whole tree is read (`refresh()` of
  the core, more than 4,096 changes in one tick, the reading above) is no
  longer undone by that tree when it is older: the changes received meanwhile
  are applied again over it.

### Changed

- Core: a host may give `SAME_LEAVES` to `Session.on_fetch()` for the tree read
  again, when `Session.confirming()` says it is that one and `same_leaves()`
  found the leaves unchanged. A host that does not gives the document as before.

## [0.7.2] - 2026-12-30

`OscQueryClient.close()` is no longer held by a reading of the device.

### Fixed

- Client: `close()` ends a reading whose reply is arriving. `http.client`
  forgets the socket of a `Connection: close` reply once its headers came, and
  `close()` then found nothing to end: it waited for the whole body, and facing
  a device that sends slowly it returned after 5 s with its thread still
  running. It happened on every system; on Windows it made `close()` just after
  `ignore()` of a large tree slow on some runs.
- Client: `close()` stops the decoding of a tree under way, between two nodes,
  and what was read is no longer applied to a client that closes.

## [0.7.1] - 2026-12-29

`OscQueryClient.call()` calls a function of a device, and every call leaves.
`set()` writes a parameter, as before.

### Added

- Client: `call(address, *args)` calls a function of the device, a leaf of
  `ACCESS` 2 without `VALUE`. Every call leaves, in the order made, two alike and
  several in one tick included, whatever the types of its arguments, a mix such
  as `fis` too. `set()` on a function sends the last value of a tick, not its own
  last write again, and nothing for a mix: it is unchanged, since a parameter
  published with `writeonly=True` reads the same in the tree. For a host of the
  core: `Session.call()`, `Session.is_function()`, `Leaf.function` and
  `Leaf.has_value`.
- Client: the first `set()` of an address of `ACCESS` 2 without `VALUE` is said
  in the log, once per address, with the name of `call()`.

### Fixed

- Client: the same message sent again and again to a device that never sends it
  back (a pulse, a call) left the time of each in memory until the connection
  ended.

## [0.7.0] - 2026-12-27

A web page of another site no longer reads the tree or writes the parameters of
`OscQueryServer`; functions of the host, and values over UDP to a program
without WebSocket. The TouchDesigner component `prism_oscquery_server` has a web
server of its own: this version does not protect it.

### Added

- Server: `add_call(address, typetags="", description="")` publishes a function
  of the host, and `on_call(callback)` gets a `Call(address, args, client,
  arrived)` for every message to it, in the order received, with the arguments
  sent whatever the `TYPE` published. A write-only parameter gives the host the
  last message of a tick only, and refuses other types: of four calls in one
  bundle, one was handed over. Past 4,096 calls waiting for a tick, they are
  counted (`stats["dropped"]`) and dropped, as pulses are. For a host of the
  core: `Leaf.call`, and the `Called` action of `Server.flush_in()`.
- Server: values sent over UDP to a program that has no WebSocket.
  `udp_open(host, port)` returns a client, `udp_listen(client, address)`,
  `udp_ignore(client, address)` and `udp_close(client)` say what it gets: the
  value held, then every change, one message a datagram, never a bundle, from a
  socket of its own. It counts among the listeners (`on_listen()`, `?PEERS`,
  with its `OSC_PORT`), follows `rename()`, gets no ping, and its silence does
  not close it: the host does. A value longer than 9,216 bytes is not sent, and
  is logged once. The core: `Server.ws_open(osc_port=)`.
- Server: `on_datagram(callback)`, the datagrams of the OSC port before they
  are read: the host may take one, or a part of a bundle. This package reads no
  command there: a subscription asked over UDP is not in the proposal.
- Server: `set(..., bound=False)` and `applied(write, ..., bound=False)`
  publish the value the host really holds, outside the range it declared: a
  parameter at -1 on a range of 0 to 1 was published at 0, and the clients
  showed a value the host did not have. Its type and count are still checked,
  an int rounded, NaN, the infinities and a float beyond 32 bits refused. The
  default bounds as before, and so is every write of a client.
- Server: `OscQueryServer(allowed_origins=)`, the origins of the web pages
  answered besides those of this machine and of its local network; `"*"` for
  every page, as before. `prism_oscquery.weborigin` holds the rule without a
  socket, for a host with its own web server.

### Changed

- Core: a reading of the tree no longer keeps the `Leaf` each JSON was written
  from. For a host whose `Server.leaves` makes its `Leaf` on demand
  (`reindex()`), the first reading left one object per leaf again: on 200,000
  leaves, 410,395 objects for the garbage collector and full collections of
  61 ms; 10,394 objects and 8 ms now. A host that replaces a leaf in `Server.leaves`
  itself must say so with `reindex(added=[address])`, as documented since
  0.6.0: without it, the JSON kept is served, where 0.6 noticed another `Leaf`.

### Fixed

- Server: any page of any site, open in a browser of this machine or of its
  network, could read the tree and write the parameters: a browser lets it open
  a WebSocket to `127.0.0.1`, and nothing looked at its `Origin`. Such a request
  is now answered 403, over HTTP and over the WebSocket, with one line in the
  log. Pages of this machine and of the local network, and pages of applications,
  are answered as before. So is a program that is not a browser, unless the
  `Host` it asks for over HTTP is a name of the Internet other than this
  machine's; the machine's short name is taken under any domain, but not from a
  browser, as a site can guess it. A page whose origin is
  `null` still reads over HTTP and no longer opens a WebSocket;
  `allowed_origins=["null"]` opens it. A host that answers `Origin` itself in a
  subclass of `OscQueryServer` must give its own list to `allowed_origins`.
  `tests/test_web_origin.py`.
- Client, Windows: `close()` while the device had not answered an HTTP reading
  held the host for as long as the reading waits, 4.7 s measured with a device
  that never answers; there, `shutdown()` does not wake a thread that waits on
  a socket. It returns at once now, as on macOS and Linux.
- Client, Windows: a client closed stayed in memory until a full collection of
  Python's garbage collector, held by its own UDP socket: 60 clients opened and
  closed, 60 still there.
- Server: `set()` of a float beyond 32 bits (1e300) on a leaf nothing bounds
  went to the encoder at the tick, which raised: the other values set in that
  tick reached no client. It is now a `ValueError` of `set()`, `applied()` and
  `add_*()`, as NaN is; on a leaf that `CLIPMODE` bounds, the bound is
  published as before. A host of the core that gives one to `frame_values()`,
  `update()`, `change()` or `applied()` has it ignored and counted
  (`stats["host_ignored"]`), as an int beyond 32 bits is.
- Server: a value read by the host before a write, `set(after=)`, was dropped
  only until that write was applied: arriving after `applied()`, it put the
  value from before the write back, on the host's side and on every client. So
  did an older `applied()` that came after a newer one. The number of the last
  write of each address is now kept.
- Server: with `on_write(defer=True)`, a client that wrote outside the `RANGE`
  of a leaf `CLIPMODE` bounds was never told the bound: `applied()` compared
  what the host holds with the value already bounded, found them equal and
  answered nothing, and the client kept showing what it had asked (proposal,
  l. 149). The writer now gets the value held, whether it listens or not, as
  it does without `defer`. `OscQueryServer.applied(write, ...)` needs nothing
  more; a host of the core gives `Server.applied(..., as_written=)` the
  `as_written` of its `Written` (`True` by default, as before).

## [0.6.4] - 2026-12-23

A burst of values written over UDP is kept while the server's thread is busy, up
to the receive buffer the system gives, now asked at 8 MiB.

### Added

- Server: `OscQueryServer(udp_receive_buffer=)`, the receive buffer of the UDP
  socket in bytes, 8,388,608 by default; 0 leaves the system's own. Once
  started, the attribute tells what the system gave, and the log says at level
  INFO when it is less than what was asked; on Linux, where getsockopt tells
  twice what the system gives, the log compares half of it.

### Fixed

- Server: values written over UDP in a burst were lost while the server's
  thread was busy: the socket kept the receive buffer the system gives by
  default, 786,896 bytes on macOS, about 4,100 datagrams of one float. In
  Ableton Live, the recall of a preset of 4,835 values by LiveOSCQuery lost
  about 600 of them, and the system counted 724 datagrams dropped. In the test
  that holds the server's thread while 4,835 values come, 736 were lost, and
  none are now. The default is the most macOS gives as installed: about 43,000
  such datagrams. Windows gives what is asked (1,171 kept by its default, the
  4,835 now). Linux as installed (`net.core.rmem_max` 212,992) gives far less:
  444 kept instead of 222, so such a preset still loses values there until
  that limit is raised. Past the buffer, datagrams are still dropped, as UDP allows.
  In Ableton Live on 2026-12-23, with this code, LiveOSCQuery received the 4,814
  values of a preset at each of two recalls.

## [0.6.3] - 2026-12-19

A client connects to a device whose tree takes longer to read and decode than
one step's timeout, and an announcement of the device on another interface no
longer drops the reading under way.

### Fixed

- Client: the timeout of a step (5 s, `Session.timeout`) counted the host's own
  work on a reply, not only the device's silence. `OscQueryClient` now reports
  progress when the headers of a reply come and when its body is read, and
  holds the step while it decodes the reply (`Session.hold()` and
  `Session.release()`, new); applying it was already reported. On a device of
  368,962 leaves (86.6 MB), whose decoding alone took about 6 s, every attempt
  timed out in 0.6.2 and 0.5.3, and the client connected only by a late reply,
  after 41.2 s and 4 attempts in 0.6.2; with 300 s per step, in 25.8 s at the
  first attempt. `Session.progress()` takes the attempt of the reading: one of
  an earlier attempt counts for nothing.
- Client: an announcement of the device at another address started a new
  attempt even while the device was answering the one under way, whose reply
  was then dropped as that of an earlier attempt. A device announces itself
  once per interface (Ableton Live: three on the Mac where it was found).
  Once the device has answered in an attempt, an announcement elsewhere is
  now kept for the next attempt, if this one fails. An attempt in which the
  device has not answered (a closed port, an interface that does not reach)
  is still replaced at once.

  Not measured in Live yet: the load set of 64 tracks, where a client on 0.6.2
  did not connect in 600 s and one on 0.5.3 did in 11.3 s.

## [0.6.2] - 2026-12-17

A client that listens to a large tree no longer delays the live values while it
reads again what it listens to.

### Fixed

- Client: with the reading after `LISTEN` (`read_after_listen`, the default
  since 0.6.0), the writes of a client and the values of the device waited
  behind up to 256 readings in the same WebSocket (all of them in 0.6.0), as
  long as there were leaves to read: in Ableton Live, two clients that listen
  to 31,487 leaves, a write of one reached the other 420 to 1,095 ms later
  (p50 per 4 s) for about 53 s, against 57 to 78 ms without the reading. Past
  256 leaves listened to at once (`Session.listen_reads_each`), they are now
  read together: one reading on the WebSocket behind the last `LISTEN`, whose
  answer says that all are applied, then one `GET` of the smallest container
  that holds them, with the tree's `ETag` when that is `/`. A leaf whose value
  came meanwhile, or that this client wrote, keeps it. Up to 256 leaves, they
  are still read one by one, at most 32 waiting for their answer at once (256
  in 0.6.1). What the reading is for is kept: a value the device changed
  between the reading of the tree and the `LISTEN`, or while the client was
  away, reaches it.

  Measured outside Live, two clients in one process on a server of 31,487
  leaves whose host thread keeps the GIL 30 ms and gives it 0.2 ms, one write
  every 200 ms, three runs each, alternated; Apple M1 Max, Python 3.11, other
  programs running:

  | | 0.6.1 | 0.6.1, `read_after_listen=False` | 0.6.2 |
  | :- | -: | -: | -: |
  | a write reaches the other client, p50, first 4 s | 421 to 471 ms | 80 to 86 ms | 317 to 445 ms |
  | then, until the readings end | 199 to 310 ms | 64 to 78 ms | 55 to 75 ms |
  | every reading applied, after the connection | 32.6 to 33.9 s | | 4.4 to 5.0 s |
  | leaves changed at the first `LISTEN` left stale, of 303 | 0 | 303 | 0 |
  | writes lost | 0 | 0 | 0 |

  What remains in the first 4 s, about 0.3 to 0.5 s late for 1.5 s, comes at the
  time the device writes its namespace again for each client. With the GIL kept 9.8 ms, two runs
  each: 166 to 192 ms, 37 to 39 ms and 55 to 59 ms in the first 4 s.

  Measured in Ableton Live 12.4.16, two clients that listen to 31,434 leaves,
  the device on 0.6.1 and only the clients changed, one write every 200 ms, one
  run of 0.6.1 and of `read_after_listen=False`, two of 0.6.2:

  | | 0.6.1 | 0.6.2, `read_after_listen=False` | 0.6.2 |
  | :- | -: | -: | -: |
  | a write reaches the other client, p50, first 4 s | 1,795 ms | 82 ms | 100 and 79 ms |
  | the latest, first 4 s | 2,026 ms | 250 ms | 613 and 271 ms |
  | p50 per 4 s after that, while the readings last | 221 to 821 ms | | |
  | p50 per 4 s after that, the readings ended | 69 to 76 ms | 69 to 86 ms | 61 to 77 ms |
  | every reading applied | 54.6 s | | 2.7 and 1.6 s |
  | writes lost | 0 | 0 | 0 |

  A write that did not reach the other client was replaced by a later one of
  the same leaf: 12 of 20 in the first 4 s in 0.6.1, 2 then 0 of 20 in 0.6.2.
  Not measured in Live: a value changed between the reading of the tree and
  the `LISTEN`, and a device on 0.6.2.
- Client: a device that answers no query on the WebSocket had each leaf read
  over HTTP, eight at a time, which took minutes on a large tree: past 256
  leaves, their container is read once.

### Added

- `Session.listen_reads_left()`: how many values read after `LISTEN` are still
  to come or to apply.

### Known limits

- On 342,992 leaves without a GIL constraint, nothing is gained: the last
  changed value comes 24.7 s after the connection of two clients in one
  process, as in 0.6.1 (24.5 to 24.8 s), and on a device unchanged since, one
  client holds every value after 14.0 to 14.1 s, against 9.6 to 9.8 s
  (`benches/large_tree.md`).

## [0.6.1] - 2026-12-12

A device's HTTP queries no longer wait behind the readings that a client
sends after its `LISTEN`.

### Changed

- Client: at most 256 readings after `LISTEN` wait for their answer at once
  (`Session.listen_reads_ws`); the others are held, and each goes as soon as
  an answer frees its place, in the order of their `LISTEN`. 0.6.0 asked one
  per leaf at once, and the device answered 31,487 readings on a tree of
  31,487 leaves while its HTTP queries waited. Measured as the fix of the
  server below, with it, three runs alternated: `GET /` 0.41 to 0.55 s,
  against 0.48 to 0.54 s in 0.5.1, 1.02 to 1.08 s with the fix of the server
  alone and 3.6 to 3.9 s in 0.6.0; every `LISTEN` sent 2.0 s after the client
  started, as in 0.5.1 (1.9 s), against 4.0 to 4.1 s and 5.5 to 6.6 s; every
  reading answered after 10.7 to 13.4 s, against 8.3 to 8.8 s and 8.1 to
  8.7 s. Without the GIL constraint, on 342,992 leaves (the core's bench
  `listen_reads`, two runs each): every `LISTEN` applied 5.6 to 5.7 s after
  the connection, as without the reading, against 8.9 to 9.2 s in 0.6.0;
  every reading answered after 9.6 to 9.8 s, against 9.3 s
  (`benches/large_tree.md`). `test_listen_is_not_slowed_by_busy_cores`
  fails at times here, as in 0.6.0 (D-0124): three runs alternated, 0.6.0
  failed three times (0.66 to 0.80), this version once (0.67), the
  threshold being 0.8; its `LISTEN` per second when quiet are about 15,000,
  against 8,000.

### Fixed

- Server: HTTP queries and other clients waited while the server answered a
  client that reads each value again behind its `LISTEN` (`OscQueryClient`'s
  default since 0.6.0). The server answers one reading per leaf, and both the
  task that writes to a client's WebSocket and the one that reads it ran
  without letting the loop run as long as frames were there. Each now lets it
  run once per 20 ms of work (`TURN`). A client's writer still sends its queue
  whole, which its batches of `LISTEN` bound (0.5.3). Measured on 31,487
  leaves, the server's thread given the GIL as in Ableton Live (about 0.2 ms
  every 10 ms), a client listening to every leaf, `GET /` asked as it
  connects, six to nine runs each, alternated: 0.5.1 0.43 to 0.52 s, 0.6.0 2.9
  to 3.8 s, this fix 0.97 to 1.08 s; without the reading, 0.44 to 0.56 s.

## [0.6.0] - 2026-12-03

A client reads each value again behind its `LISTEN`, keeps a device that answers
its pings late, and says why a WebSocket closed; the server and the client refuse
what OSC cannot carry; the frames of the PRISM OSCQuery specification are
replayed. Two changes can break existing code: see Breaking.

### Breaking

- Client and server: a WebSocket that this package closes carries a code and a
  reason of its own instead of 1000 (D-0113): the server closes with 1013 a
  client with more than 65,536 frames waiting and with 1011 a client silent
  15 s; the client closes with 1011 a device from which nothing came for 15 s.
  A peer that took any close from this package for a normal end, 1000, now
  sees 1011 or 1013. Migration: treat 1011 and 1013 as the end of the
  connection by the other side, reconnect as after a connection lost, and
  read why in the reason, or in `Closed` on this side
  (`OscQueryClient.last_close`, `OscQueryServer.closes`).
- `encode_write`, and every write that goes through it (`set()`, `Write()` of
  the TouchDesigner component, the CHOP input), checks each argument against
  its OSC type (D-0126): `i` an int32, `h` an int64, `f` a finite value that
  float32 holds, `d` a finite double. A value outside is refused: a call to
  `encode_write` raises `ValueError`, where it raised `struct.error`,
  `OverflowError` or `OscError`, and a write of the client is not sent and is
  logged once, `refused <address>: <reason>`, where it raised in the client's
  loop. Migration: code that calls `encode_write` catches `ValueError`; a host
  that may write such values bounds them first (int32, float32), or uses a
  leaf of type `h` or `d`.

### Added

- Tests: `tests/spec/` replays the frames of the PRISM OSCQuery
  specification against `OscQueryServer` and `OscQueryClient`, on real
  sockets on the loopback. A frame is one case of a rule our OSCQuery tools
  share, written as data: a JSON file with HTTP requests and replies,
  WebSocket frames and OSC packets in hexadecimal. `tests/spec/frames/` is a
  copy of `spec/frames` of libossia PRISM, pinned to the commit `SPEC` names
  (the tag `spec/v1.0.0`, version 1.0.0) and checked against `SHA256SUMS`; `tests/spec/update_frames.py` takes
  another one. The frames this package is known to fail would be listed with
  the reason in `tests/spec/known_gaps.json`: none today, see README, "Tests".
  Nothing changes in the package itself.
- Client and server: why a WebSocket closed is kept, as `Closed`: the side
  that sent the first closing frame, its code and reason, or a connection
  lost without one (1006). `OscQueryClient.last_close` holds the last one and
  its `waiting` status says it (`WebSocket closed: closed by the device: 1013
  (65537 frames waiting); retry in 1 s`); `OscQueryServer.closes` holds the
  last 64, with the client's address, each logged (`WARNING` unless the
  client said goodbye). Each side now closes with a code and a reason of its
  own instead of 1000: the server 1013 for a client with more than 65,536
  frames waiting, 1011 for a client silent 15 s; the client 1011 for a device
  from which nothing came for 15 s (D-0113).

- Server: a query on the WebSocket, `<address>?VALUE&FULL_PATH` or other
  attributes of a leaf, is answered on that WebSocket, after the `LISTEN`
  sent before it. Not with `proposal_only`.
- Client and server: `after(callback)`, called on the object's thread once
  every request made before it (`set()`, `listen()`, `ignore()` and the
  others) has entered the core: a host knows when its write is in the
  client's session, without the private `_ops` queue.
- Server: `set()`, `set(after=)` and `applied()` take a leaf a host put in the
  core itself (`core.leaves`) when `add_*()` did not declare it; they raised
  `KeyError` for it.
- Server: `Write.as_written`, and `Written.as_written` in the core: `False`
  when `CLIPMODE` bounded the value the client wrote, so that a host that
  applies writes later (`on_write(defer=True)`) knows the writer is to be
  told the bound. `True` by default for code that builds them.
- Core: `Server.reindex(added, removed, renamed)`, for a host that keeps its
  own table of leaves and writes `Server.leaves` and `Server.values` itself:
  the index of the containers that `tree_json()` and `node()` read and the
  JSON kept of each leaf follow what it says changed, and `etag()` changes.
  Without arguments, the index is made again from every key of `leaves`.
  Nothing is sent to the clients.
- Core: `Session(read_after_listen=)`, off by default, and the `Fetch`
  purpose `"listened"` for its readings over HTTP.
- Bench: `benches/writes.py`, what a client writes with and without bundles,
  through a Python device or one already running (Max, TouchDesigner), read
  by a second client.
- Bench: `benches/large_tree.py listen_reads`, the connection to the whole
  tree with the reading off and on.

### Changed

- Client: any frame from the device counts as an answer to its pings (JB,
  D-0113, A; spec R16). The client still pings every 5 s, without waiting
  for the last pong, but takes a device as gone only after 15 s with no frame
  at all from it, closing with 1011 `nothing came from the device in 15 s`
  (was `the device stopped answering pings`). A busy device whose pongs come
  late behind its backlog is kept while its values come; the TD bench of the
  27th saw the old rule close such a device every 9 to 11 minutes. A device
  that never answers pings is no longer left alone: kept while it sends
  values, closed after 15 s of silence like any other. Its unanswered pings
  are forgotten after 15 s, so they do not pile up.

- Client: a write equal to the last value received from the device, or to the
  value read with the tree, is sent (JB, R2, A). Only the repeat of the
  client's own last write is filtered, for a leaf listened to, and a value
  received makes the next write go. A host that writes back every value it is
  given now sends each one once; the device's echo, if it sends one, is still
  dropped.
- Client: two HTTP connections at most (JB, R9, A): one lane for the tree and
  its nodes, one for the values read, `HOST_INFO` and the rest, each in the
  order asked. The readings after `LISTEN` over HTTP wait their turn there.
- CHOP input (`ChopInput.frame`): a channel is compared with its own last
  reading, never with the value the device holds (D-0108). An input that
  comes back to the value received is sent; the first reading of a channel
  is sent, whatever the device holds; a channel that did not move is not.

### Fixed

- CHOP input (`ChopInput.frame`): a channel that is not finite (NaN, `inf`,
  `-inf`, `1e999`) is refused, on every leaf a CHOP drives (D-0105): reported
  once, counted in `ChopInput.refused` each time it becomes so, and never
  sent. On an int leaf it was rounded and raised `OverflowError`, which
  ended the host's frame (TouchDesigner); NaN on a Toggle was sent as off.

- CHOP input (`ChopInput.frame`): a channel outside what OSC carries for its
  component is refused the same way (D-0121): an integer outside int32
  (`1e10` on an int leaf raised `struct.error` in `encode_write`), a float
  outside float32 (`1e300` on a Float leaf raised `OverflowError`), each
  ending the host's frame. A Pulse whose channel is not finite no longer
  fires: `inf` was above 0.5.

- `encode_write` checks each argument against its OSC type (D-0126): `i` an
  int32, `h` an int64, `f` a finite float32 within its bounds, `d` a finite
  double, and raises `ValueError` naming the type, where `struct` raised
  `struct.error` or `OverflowError`. `Session.user_change` (the path of
  `set()`, of `Write()` in the TD component and of the CHOP input) refuses
  such a write with a log line and sends nothing; a value received that its
  leaf could not send counts as differing from the write held. `encode_message`
  encodes `h` and `d`; the decoder still reads neither, and the client still
  skips `h` and `d` leaves.

- Server: the keys of an HTTP query are read in any case: `?host_info` and
  `?peers` answered 204. `?VALUE&TYPE`
  gives every attribute asked that the node has, as on the WebSocket, not the
  first alone.
- Server: a value written to a write-only leaf is no longer sent to the
  clients that listen to it, nor back to its writer when it was bounded.
- Client: `close()` ends an HTTP reading under way; a device that accepted
  the connection and sent nothing kept the client's thread alive past
  `close()`.
- Client: a discovery limited to an interface reads the interfaces again at
  each device found; after a change of network, every device was outside it
  until the client was made again.
- Client: a value the device changed between the reading of the tree and the
  moment a `LISTEN` reached it was never sent, and stayed stale on the client
  until the device changed it again (the device sends nothing for a leaf
  nobody listens to). `OscQueryClient` now reads each value again behind its
  `LISTEN`, on the same WebSocket (`<address>?VALUE&FULL_PATH`, as libossia's
  server answers it), matched to its reading by `FULL_PATH`; an answer that a
  value of the device or a write of the client overtook is dropped. A device
  that answers nothing on the WebSocket within 1 s is read over HTTP instead.
  `read_after_listen=False` sends nothing after `LISTEN`, as before. On
  342,992 leaves every `LISTEN` is applied 8.8 to 9.3 s after the connection
  instead of 5.6 to 6.1 s, and every answer is in by 9.5 s
  (`benches/large_tree.md`). On idle cores a client sends about half as many
  `LISTEN` per second: 6,164 against 12,277 per second without the reading,
  medians of five alternated pairs of `tests/test_client_contention.py`, 30,000
  leaves (D-0129); the reading is kept on by default. A test on
  20,000 leaves that the device changes once, when the first `LISTEN` reaches
  it: without the reading most leaves stay stale, with it every leaf holds
  its own value.
- Client: at the end of each reading of a large tree, the document decoded,
  then the table of names of the rebuild, were freed at once: one chain of
  deallocations each, the GIL held 65 ms and 21 ms for 342,992 leaves, a host
  thread held as long (probable cause of the frames of 53 to 67 ms seen in
  TouchDesigner). Both are now let go a node, or 4,096 rows, at a time, the
  client's loop running between two batches, before the garbage collector
  runs again. Measured with a thread that wants to run every millisecond in
  the client's process, the device in a process of its own, Apple M1 Max,
  Python 3.11: gaps over 20 ms at the connection, 4 or 5 per reading before,
  33 to 42 ms; 0 to 3 after, 26 ms at most. The one full collection after
  the reading stays (README, Limits).
- Client: a value of the device that had the bytes of a write of the client,
  less than 1 s after that write, was taken for the echo of that write and
  dropped, whenever the echo had not come first: a server that sends nothing
  back to its writer (this one does not) never uses the echo up. A device
  that went to 5 and came back to the 2 the client had written left the
  client on 5, with nothing to read it again; the value by which a server
  settles a crossing, which has the bytes of the client's write, was dropped
  the same way. A value received for an address now ends the wait for the
  echo of every write to it. An echo that comes first is dropped as before.
- Server: with `on_write(defer=True)`, a write that crossed a different
  value the server had just sent to its writer was not sent back to that
  writer once the host had applied it, as it is without `defer`: the writer
  kept showing the server's older value while the device held the write.
  `applied()` now answers the writer of a write that crossed. Whether it
  crossed is decided when the write is handed to the host, so the answer
  does not depend on how long the host takes.
- Server: a client could write NaN or an infinity. On a float leaf without
  bounds the value was applied and the tree then carried the token `NaN`,
  which is not JSON: a strict reader refused the whole tree, for every
  client, until the value changed. On an int leaf the write raised, which
  ended the WebSocket of that client, or lost the whole datagram. A number
  that is not finite is now refused for every leaf, counted in `refused`
  and logged once per address, and its writer gets the value the server
  holds, as for any refused write; the other values of its bundle are
  applied. `OscQueryServer.set()`, `applied()` and `add_*()` raise
  `ValueError` for one.
- Client and server: an OSC string that is not UTF-8 (an address, or an
  argument such as a file path in Latin-1) raised `UnicodeDecodeError`
  instead of `OscError`. On the client it ended the reader of the WebSocket,
  and the client reconnected each time the device sent that value; on the
  server it ended the WebSocket of the client that sent it. It is now an
  undecodable packet like any other: logged, counted by the server
  (`undecodable`), and the connection stays.
- Client: a value of the device that did not suit the type of its leaf (a
  string for a float leaf, NaN or a float beyond 32 bits for an int leaf)
  raised when the values of the tick were applied, and the other values
  received in that tick, already taken out of what waited, were lost. The
  same value as the answer to a reading (`?VALUE`) or as the `VALUE` of the
  tree raised too. Such a value is now ignored, counted
  (`Session.stats["mistyped"]`) and logged once per address; the other
  values are applied, and a leaf whose `VALUE` in the tree does not suit it
  is created without a value.
- Client: a write to a leaf that is not listened to (`listen="none"`, or a
  leaf outside the addresses chosen) was not sent when it equalled the value
  last known of that leaf, the one read with the tree: the device, which
  says nothing of a leaf nobody listens to, may have moved since, and the
  same write could be repeated without ever reaching it. A repeat is now
  filtered only for a leaf the client listens to; every write to another
  leaf is sent.
- Server: renaming a container made the table of the values last sent to
  the clients again for every leaf below it: 4,000 leaves a client listens
  to took 0.5 s with the GIL held, and twice as many four times that. The
  table is kept per client, and a renaming, a client that leaves or one
  dropped for silence now cost what they touch: 0.03 s for the same 4,000
  leaves, 0.16 s for 16,000 (Python 3.12).
- Server: each unknown address received left an entry in the cache of the
  one-pass decoding and one among the lines logged once, and each unknown
  WebSocket command one among those lines, for as long as the server ran: a
  sender that followed an older tree made both grow without end. The cache
  now holds the addresses of leaves only, and the lines logged once are the
  last 1,024 (`MAX_LOGGED`); an older one is logged again if it comes back.
- Client: after a `set()` the client refused (a read-only leaf, a name that
  is not one of a menu's), `get()` gave the value refused, which the device
  never held. It keeps the value of the device.
- Server: a value of the host itself that is not finite, read from one of
  its parameters and given to the core (`Server.frame_values()`, `update()`,
  `change()`, `applied()`), put the token `NaN` in the tree as a client's
  write did, and reading the tree raised for an int leaf; a number 32 bits
  do not hold, given for an int leaf, raised when it was encoded for the
  listeners at the end of the tick. Both are now ignored: the leaf keeps the
  value it had, or has none yet; it is counted in
  `Server.stats["host_ignored"]` each time the value of a leaf becomes one,
  and logged once per address. After `applied()` with such a value the
  writer gets the value the server holds.
- Server: a float that 32 bits do not hold, written to an int leaf that does
  not bound it (`,f 1e12`), was applied, and encoding it for the listeners
  raised at the end of the tick: the values of that tick were lost. It is
  refused as any other write is, counted in `refused`, and its writer gets
  the value the server holds. On a leaf that clamps, it is bounded as
  before.
- Client: `set()` with NaN or an infinity sent it to the device for a float
  leaf, and raised for an int leaf. It is refused and logged, nothing is
  sent, and `get()` keeps the value of the device.

## [0.5.3] - 2026-11-20

LISTEN as fast as in 0.5.1 again, on a busy machine too. No change of API.

### Fixed

- Client: 0.5.2 sent its `LISTEN` half as fast in TouchDesigner while other
  programs ran. Cause: the task that writes to the WebSocket let the loop run
  every 64 frames, so the client's thread gave the GIL up that often; with
  the host's main thread holding it most of each frame and other programs
  busy on the cores, it waited long each time to get it back, and the ticks
  that hand out `LISTEN` ran half as often. Measured in TouchDesigner
  2025.33230 on 342,992 leaves, a follower of `/`, with Ableton Live running
  (about 60 % of a core), five passes of each alternated: 0.5.2 sent 614
  `LISTEN` per second in four passes of five (486 to 519 s for the whole
  tree), 0.5.3 sends 1,225 to 1,633 per second in five of five (238 to
  300 s), as 0.5.1 did. Without other programs, 0.5.2 was fast in three
  passes of three. The writer sends its queue whole again, as in 0.5.1;
  the batches of `LISTEN` and `IGNORE` (1,024 per tick, while fewer than
  4,096 frames wait) bound that queue. `close()` no longer needs the loop to
  run: the writer reads a flag that `close()` sets, then sends for 0.25 s at
  most as in 0.5.2. A test makes the same contention with processes that
  spin on every core: 0.5.2 went 0.68 times as fast with them, 0.5.3 1.01 to
  1.05 times.
- Client: `close()` took about 1.3 s while the device was sending values.
  Once `close()` began the client stopped reading, websockets' queue of
  received frames filled, and the device's closing frame, behind them, was
  read only when the closing handshake gave up after 1 s. What the device
  sends while the client closes is now read and dropped. In TouchDesigner, at
  the reconnection of the bench above: 1.28 to 1.33 s with 0.5.2, 0.09 to
  0.34 s with 0.5.3; outside it, 50 values every millisecond: 1.26 s, 0.25 s.
- Client and server: a request made from another thread (`listen()`,
  `ignore()`, a write) that the loop had not run when its thread ended stayed
  in its queue and held the object until a full collection of Python's
  garbage collector. Such requests are now dropped when the thread ends. In
  TouchDesigner the old client of a reconnection, held 18 to 20 s by such a
  request in five passes of five with the two fixes above alone, is freed
  when its thread ends in five of five.

## [0.5.2] - 2026-11-19

A client closed on a large device ends at once and is freed. No change of API.

### Fixed

- Client: `close()` could return after its 5 s wait with the client's thread
  still running, sending, and holding the whole tree, until a full collection
  of Python's garbage collector freed it. The task that writes to the
  WebSocket sent its whole queue without letting the loop run, because
  websockets' `send()` waits only when the socket's buffer is full, which a
  device on the same machine almost never makes it; the ticks and `close()`
  waited behind it. It now lets the loop run every 64 frames; told to close,
  it sends what is queued for 0.25 s at most, then drops the rest, logs how
  many frames it dropped, and closes. Measured on 342,992 leaves, with a
  thread of the host busy 10 ms of every 16.7 ms, right after ignoring
  337,948 leaves: `close()` took 5.1 s, it takes 0.17 s, and the client is
  freed by then without the garbage collector. The writer of the server,
  the same code, lets its loop run in the same way.
- Client: `ignore()` sent its `IGNORE` all at once, one frame per address
  (337,948 in one tick when a follower's root moves on that device). They now
  go as `LISTEN` does, `IGNORE` first, 1,024 per tick at most and only while
  fewer than 4,096 frames wait for the WebSocket. Many calls in one tick share
  that budget. An address listened to again before its `IGNORE` left keeps
  its `LISTEN` and sends neither. A host that drives the core's `Session`
  itself gets them from `flush_out()`, as it gets `LISTEN`.

## [0.5.1] - 2026-11-18

The pulses of a device reach its clients, a network interface that goes away
no longer writes a traceback, and a demo in two terminals. The API of
`prism_oscquery.net` does not change; the core's `Session` gives one more
action, `Pulsed`, which a host that drives it ignores until it handles it.

### Fixed

- Client: the pulses of the device were never reported. A pulse received was
  kept as a value, one per address and per tick, then skipped when the tick
  applied the values, so `on_change` never saw one. Every pulse received is
  now reported to `on_change`, with `()`, once each and in the order received,
  20 pulses in one tick giving 20 calls. Up to 4,096 pulses per tick
  (`session.max_pending`); beyond, they are dropped and counted in
  `session.stats["pulses_dropped"]`. The test `test_pulses_go_both_ways` only
  checked the client towards the device; it now checks both ways, and
  `test_the_pulses_of_one_tick_of_the_device_all_reach_the_client_in_order`
  checks 20 pulses on two leaves, fired in one tick of the device. A host
  that drives the core itself gets them as a new action of `Session`,
  `Pulsed(addresses)`, after `SetValues`.
- Server and client, mDNS: when an address of the machine goes away (Wi-Fi
  off), python-zeroconf can no longer send from it and logged a WARNING with
  the whole traceback (`[Errno 49] Can't assign requested address` on macOS),
  with no other effect: the server is announced again on the addresses that
  remain. That error, and those of a network gone (`ENETDOWN`, `ENETUNREACH`,
  `EHOSTUNREACH`), are now one line, on the logger `zeroconf`, at the level
  zeroconf gave it, saying the address went away. Any other error keeps its
  traceback. Tested by making a real zeroconf on loopback send to another
  network, which the system refuses with the same error, and by injecting
  each error in zeroconf's own logging (`tests/test_announce_again.py`).

### Added

- `examples/demo/`: a demo in two scripts for two terminals. `demo_server.py`
  is a device, `prism-demo`, with a tone and a colour (`/tone/frequency`,
  `/tone/gain`, `/tone/on`, `/color/hue`) and a value that moves by itself
  (`/lfo/value`); `demo_client.py` finds it by its name, or by `--host` and
  `--port`, and plays with it from the keyboard or with `--sweep`. Both show
  the values live in the terminal. The device starts silent, `--sound` starts
  it with the tone on; the tone sounds with `numpy` and `sounddevice`, the
  window takes the colour with `tkinter` (`--window`); without them the demo
  runs and says so. Each demo is one file, public API only. Tested by
  `tests/test_demo.py`, without any optional dependency.

## [0.5.0] - 2026-11-17

A device the size of a Live set (342,992 leaves, 80.5 MB of tree) followed and
served without stalling either side, the extension points a host needs, and
conformance: `PATH_CHANGED`, `PATH_RENAMED`, the 400 of D-0063. Figures before
and after each change: `benches/large_tree.md`.

### Added

- Server, extension points for a host with its own thread and model:
  `on_listen()` (the first client that listens to a leaf, the last one that
  stops, whatever the way), `listeners()` and `listen_counts()`;
  `on_write(callback, defer=True)`, the `Write` it gives and `applied()`, for
  writes the host applies when it can, the real value back to the writer only
  if it differs; `set(after=)`, which drops a value read before a newer write;
  `remove()` of a container, `rename()` (the listeners follow, l. 165),
  `describe()` of a container, `writeonly=True` leaves (`ACCESS` 2), and
  `batch()`, changes published together.
- Server: `PATH_RENAMED` with `OLD` and `NEW` for each renaming, and one
  `PATH_CHANGED` at the highest common path at the end of every batch of
  changes of the structure (proposal, l. 158 to 165); both declared in
  `EXTENSIONS`.
- Server: an `ETag` on each reading of the tree, 304 to a reader that holds
  it; `http_idle_timeout`, the inactivity after which an HTTP reply is cut.
- Server: announced again over mDNS when the machine's addresses change,
  without a goodbye from an address that is gone.
- Client: `listen=` (`"all"`, `"none"` or addresses), `listen()` and
  `ignore()`; a tree kept across a reconnection when the device answers its
  `ETag` with 304.
- Server: `proposal_only=True`, a server that declares, sends and serves no
  extension outside the OSCQuery proposal (`PEERS`, `CLIENT_NAME`,
  `PRISM_CONNECTIONS`, `PRISM_NAME`, `ATTRIBUTES_CHANGED`, `OSC_STREAMING`);
  `False`, the default, keeps the behaviour of 0.4.0.
- `examples/async_host.py` and its page, a host with a thread and a model of
  its own, served with the public API only.
- `benches/large_tree.py` and `benches/large_tree.md`: the large tree bench.

### Changed

- A request for an attribute outside the OSCQuery proposal and outside what
  the server declares in `EXTENSIONS` is answered 400, as the proposal says
  (l. 71), even beside an attribute it serves (`/f?VALUE&BOGUS`); it was 204
  (D-0063). A node attribute of the proposal the server does not serve
  (`TAGS`, `OVERLOADS`, `HTML`) stays 204, an attribute it serves that the
  node does not have stays `{}`, a path it does not have stays 404. A client
  that asked for an attribute of its own and took the 204 for "not
  supported" gets 400.
- Server: every batch of changes of the structure ends with a `PATH_CHANGED`
  (above). A client that reloads on `PATH_CHANGED` reads the path it names: a
  batch under two tracks names their parent (README, Limits). Its path is
  found from the least and the greatest address, without a loop in Python over
  every path: the first publication of 342,992 leaves no longer pays 0.70 s
  for it.
- Server: `add_*()` checks an address against its containers, not every leaf:
  linear, 342,992 leaves in 3.8 s instead of about 3 hours; only what changed
  is published, and a tick compares only the values set since the last one.
- Server: the tree is written a slice of 4,000 leaves at a time, the tick
  running between two slices; an HTTP reply is no longer cut after 10 s, only
  after `http_idle_timeout` seconds in which its reader took nothing.
- Client: a host name is reached at its first IPv4 address (an IPv6 address
  given as such is kept); `LISTEN` goes 1,024 addresses at a time while fewer
  than 4,096 frames wait, and the client never closes its connection for its
  own frames; a step of the connection fails after its timeout without a
  byte, not after its timeout in all.
- Client: a `PATH_CHANGED` reads the path it names, not the whole tree, one
  reading at a time, a path waiting covering those below it, and a path
  announced while it is read making one more reading after it, never more; a
  `PATH_RENAMED` is applied without reading anything, the values kept.
- Client: a large tree is decoded a node at a time on a thread of its own,
  the garbage collector paused meanwhile, so that its host keeps running; one
  full collection remains after a large reading (README, Limits).
- `tree.Leaf.raw` is no longer filled by `parse_tree()`: it stays, empty. It
  held the JSON node of each leaf, read nowhere, and doubled the objects the
  garbage collector walks on a large tree. Code that read `leaf.raw` gets `{}`.

### Fixed

- Client: on a device of 340,000 leaves it never connected at 5 s per step,
  and at a longer timeout closed its own connection before listening to
  anything; it read the whole tree again at each `PATH_CHANGED`, up to 8
  readings at once; the WebSocket was dropped (1006) while it parsed a large
  tree.
- Client: a leaf added while connected was read again over HTTP on its
  `ATTRIBUTES_CHANGED`, outside the one-reading-at-a-time queue (since 0.4.0;
  16 readings, up to 10 at once, on the large tree bench): the node the
  command carries is applied as it is; a command without the node is read
  through the queue, under a path waiting that covers it.
- Server: a slow reader of a large tree was cut at 10 s; the tree, serialized
  in one call, held the host's thread for 554 to 636 ms.

## [0.4.0] - 2026-11-12

First release as a standalone repository. The package, `src/prism_oscquery`, is
the core released inside the TouchDesigner component under the tag
`oscquery/v0.4.0` on 2026-11-11, unchanged, and keeps its version: what that
version brought, `prism_oscquery.net` among it, is in the
[CHANGELOG of the component](https://gitlab.prism.cnrs.fr/labo/outils/prism-td-components/-/blob/oscquery/v0.4.0/oscquery/CHANGELOG.md#040---2026-11-11).
This release adds the repository, its documentation and two examples.

### Added

- This repository: the README with the conformance table to the OSCQuery
  proposal, the extensions and the functions; `docs/`, the API reference and a
  page per example; this CHANGELOG; the MIT `LICENSE`.
- `examples/bridge.py`: a parameter of one device follows a parameter of another,
  rescaled from one range to the other with `--rescale`.
- `examples/peers.py`: who follows a device and what each one listens to, read
  from `?PEERS` with urllib, from a device that declares `PEERS`.
- `examples/client.py --interface`: where to look for a device found by name.
- A test runs each example. The one that follows a device by its name announces
  it over mDNS on loopback, and runs only with `PRISM_MDNS_TESTS=1`.
- A wheel and an sdist attached to the Release, with their SHA-256.

### Changed

- Installation from this repository:
  `pip install "prism-oscquery[mdns] @ git+https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery.git@v0.4.0"`.
  The `#subdirectory=oscquery` of prism-td-components still installs the package
  at the tags `oscquery/v0.4.0` and earlier; it no longer follows it.
- The examples are in `examples/`, no longer in `examples/python/`.
- Tests: the addresses of `tests/test_peers.py` are in the documentation range
  `192.0.2.0/24`.

[Unreleased]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/compare/v0.6.0...main
[0.6.0]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.6.0
[0.5.3]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.5.3
[0.5.2]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.5.2
[0.5.1]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.5.1
[0.5.0]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.5.0
[0.4.0]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.4.0
