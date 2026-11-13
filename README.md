# LiveOSCQuery

A Python MIDI Remote Script that exposes Ableton Live's object model as an OSCQuery server: discoverable by name over mDNS, readable and writable in both directions.

- Design and acceptance criteria: [docs/DESIGN.md](docs/DESIGN.md)
- Decisions: [docs/decisions.md](docs/decisions.md)

## Status

- Phase 1, feasibility (tempo only): proven in Live 12.4.6 from the core's Python client, 2026-11-12, with the server inside Live: [docs/phase1.md](docs/phase1.md). The TouchDesigner check is written, not run: [docs/checks/touchdesigner.md](docs/checks/touchdesigner.md).
- Phase 2, full object model: the six steps tested; the load set of 64 tracks of 8 devices built, read and listened to: [docs/phase2.md](docs/phase2.md). Open: prism-oscquery's client cannot follow a device of more than 65,536 leaves.
- Phase 3, hardening: in progress (echo, functions, tree size, stall, memory, polling); criteria in [docs/DESIGN.md](docs/DESIGN.md).
- Backlog: run the TouchDesigner check; choose the license; publish.

## Layout

- `__init__.py`: the entry point Live loads; it runs `app/` and reloads it on command.
- `app/`: the server (`server.py`, a subclass of the core's), Live's side (`live.py`), the app (`main.py`).
- `tools/live.py`: reload the app in Live, run code on Live's thread, read its measurements and log lines.
- `tools/fake_live.py`: the app outside Live, against a fake song.
- `bench/phase1.py`, `bench/phase2.py`: the acceptance benches, from the core's Python client.
- `app/introspect.py`, `app/lom_table.json`: the object model table, built inside Live; `app/lom.py`: the adapter that reads it.

## Development

```
ln -s "$PWD" ~/Music/Ableton/User\ Library/Remote\ Scripts/LiveOSCQuery
python3.11 -m venv .venv
python3 tools/live.py reload
.venv/bin/python bench/phase1.py
```

The bench and the tools use the vendored packages; the venv needs nothing installed.

## Deviations and extensions

Against the OSCQuery proposal at `e3d8e3b` (line numbers of its `README.md`):

- l. 64 and l. 71: an attribute the server does not know is answered 204, as l. 64 says, where l. 71 says 400 (the core).
- l. 158 to 167: followed. A structure change gives one `PATH_REMOVED`, `PATH_RENAMED` or `PATH_ADDED` per container, not per method, then one `PATH_CHANGED` with the highest common path of the batch (l. 160). The core's `ATTRIBUTES_CHANGED` after `PATH_ADDED` is not sent for these containers.
- l. 96 to 101: Live functions are methods with `ACCESS` 2 and no `VALUE`; `?VALUE` on them is 204. A function without required argument has `TYPE` `I`; one with arguments has the `TYPE` of their values. Writing calls it.
- l. 103: numbers have a `RANGE` only where Live gives one (a device parameter's value, the tempo).
- l. 107: a container's `DESCRIPTION` is the Live object's name when it has one, read when the container is published; a method's is Live's docstring.
- Not published: properties whose values have no OSC type here (references to other objects, vectors of strings, routing objects), and functions with object arguments or arguments of several types (counted in `tools/live.py stats`, `tree.unpublished`).

Extensions served, from the core, declared in `HOST_INFO`: `PEERS` and `CLIENT_NAME`, `PRISM_CONNECTIONS` and `PRISM_NAME`, `ATTRIBUTES_CHANGED`, `OSC_STREAMING` with `START_OSC_STREAMING`. See the core's README, Extensions.

## Third-party code

Copied unmodified under `vendor/`, each with its own license:

- `vendor/prism-oscquery`: OSCQuery core, prism-oscquery 0.4.0 (MIT, Copyright CNRS).
- `vendor/websockets`: websockets 17.4 (BSD-3-Clause), pure Python, built with `BUILD_EXTENSION=no`.
- `vendor/zeroconf`: zeroconf 0.154.0 (LGPL-2.1-or-later), pure Python, built with `SKIP_CYTHON=1`.
- `vendor/ifaddr`: ifaddr 0.2.0 (MIT).
- `vendor/cpython-ctypes`: the `ctypes` package of CPython 3.11.14 (PSF-2.0), used only by a Python that lacks it, as Live's does.

The versions are those prism-oscquery 0.4.0 was tested with. The sdists' SHA-256: websockets-17.4.tar.gz `09d3939b70df0c8ad2da145ebd50978bccaee1d565e838b0e7921a34d38571eb`, zeroconf-0.154.0.tar.gz `830315497af9bbd75924c2218cd3b64f0bde0e808ee316aabb5d9288836c0c43`, ifaddr-0.2.0-py3-none-any.whl `085e0305cfe6f16ab12d72e2024030f5d52674afad6911bb1eee207177b8a748`.

## License

Not chosen yet. Required before the repository goes public.
