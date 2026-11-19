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

[Unreleased]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/compare/v0.5.1...main
[0.5.1]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.5.1
[0.5.0]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.5.0
[0.4.0]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.4.0
