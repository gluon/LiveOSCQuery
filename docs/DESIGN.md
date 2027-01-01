# LiveOSCQuery design

> **Note, 2026-11-17, updated 2026-11-21, 2026-12-03, 2026-12-17, 2026-12-19, 2026-12-22, 2026-12-30 and 2027-01-01.** The text below is the design as it
> was written, and is kept as it was. One thing it states has since changed: the
> bundled OSCQuery library is prism-oscquery 0.8.0, not 0.4.0, and since 0.5.0
> the server takes the listeners, the writes and the echo rule from its
> extension points. What changed with it is in [../CHANGELOG.md](../CHANGELOG.md).
>
> Phase 4 was written on 2026-11-13, before the decisions of 2026-11-17 in
> [decisions.md](decisions.md), which change three of its criteria as they
> read below: the Live tested is 12.4.16, not 12.4.6; the README names only
> clients a public reader can get, so no TouchDesigner component is named
> there; the bundled library is named by name, version and licence; the root
> license file is `LICENSE.md`, and `THIRD-PARTY.md` lists each vendored
> package with its license and its copyright holder. The
> library itself is 0.8.0, not 0.4.0.

## Goal

A Python MIDI Remote Script for Ableton Live that exposes Live's whole object model (song, transport, tracks, mixer, devices, parameters, clip slots, clips, scenes) as an OSCQuery server, discoverable by name over mDNS, readable and writable in both directions.

Two principles:

1. A client can see everything. The address space follows Live's object model at all times: a track or a clip that is created becomes reachable with everything it contains, and disappears when it is deleted. Clients can set properties and call Live functions.
2. A client only receives what it asked for with `LISTEN`.

## Reference

The OSCQuery proposal, [Vidvox/OSCQueryProposal](https://github.com/Vidvox/OSCQueryProposal) at commit `e3d8e3b` (2018-08-31). Line numbers below refer to its `README.md`. Any divergence is a deviation, recorded with the line it departs from.

## Building blocks

- `vendor/prism-oscquery`: the OSCQuery core, prism-oscquery 0.4.0, pure Python, copied unmodified from its tag. It is never modified here: what it lacks is written in this project. Its README holds a line-by-line conformance table against `e3d8e3b`, the first thing to read.
- `vendor/zeroconf` and `vendor/ifaddr`: pure-Python copies (zeroconf built with `SKIP_CYTHON=1`, same version as the one the core is tested with), licenses alongside. Live ships no package manager, so the script can only import what its own folder holds.
- Target: Live 12.4.6, embedded Python 3.11.

What the core does today, from its conformance table: values go only to listening clients, once per tick with the last value; `LISTEN` on a container delivers only that address; a broken connection forgets the client; `IGNORE` stops the values; mDNS announcement with its `mdns` extra, withdrawn at close; `PATH_ADDED` and `PATH_REMOVED` sent, batched per tick; `PATH_CHANGED` and `PATH_RENAMED` not sent; a UDP write from a sender port the client announced is not echoed to it.

## Runtime model

- The Live API is touched from Live's main thread only.
- Network I/O (HTTP, WebSocket, mDNS) runs on its own threads and hands work over through a queue that the script drains on Live's tick.
- No write into Live from inside a listener callback: every write goes through the queue.
- An HTTP query that needs a value goes through the queue and is answered with the value read on the tick.
- `disconnect()` stops the server, its threads and the mDNS announcement. The script can be reloaded twice in a row without restarting Live; the port opens again and the name is announced again.
- Hot reload by command, so the script can be iterated on without restarting Live.
- Ports avoid 11000 and 11001 (AbletonOSC defaults).

Fallback, only if phase 1 proves (freeze, crash or measurement) that the server cannot live inside Live: a driver process, started and stopped with the script, carries the full OSCQuery server on the same core and exposes itself as a conforming OSCQuery server. The Remote Script then keeps only Live API access and talks to the driver over loopback, forwarding `LISTEN` and `IGNORE` so that reference counts still drive Live listeners. The proof that triggered the fallback goes into `docs/decisions.md`. A driver needs its own Python 3.11 or later; Live's embedded Python cannot run outside Live.

## Address space

- Live objects are containers (l. 22, l. 80). Their properties are methods with `TYPE`, and `ACCESS` from the object model's get and set flags (l. 96).
- Live functions are write-only methods, `ACCESS` 2, and `?VALUE` answers 204 (l. 98, l. 101). Writing calls the function. Results show in the address space: a created track arrives as `PATH_ADDED`.
- A function with no required argument is a trigger, `TYPE` `I`. A function with required arguments has their types, and a `DESCRIPTION` written in this project that names them and their units. A Live object is given by its address, `TYPE` `s` (since 0.2.0). Optional arguments are not in `TYPE`: they are taken if sent, else Live's defaults apply (since 0.2.0; before, they were never taken). Functions that only return a value are not published, since OSCQuery has no return value (the list is in `docs/decisions.md`).
- Methods carry no Live docstring; containers carry the Live object's name.
- Paths use indices (`/tracks/0/...`). Live names go in `DESCRIPTION` (l. 107): they may contain characters an OSC address does not allow, and they are not unique.
- Structure changes:
  - `PATH_CHANGED` on every structural change, coalesced to the highest common path (l. 158 to 160). The core does not send it: this project does.
  - One `PATH_ADDED` or `PATH_REMOVED` per container (l. 166, l. 167), not one per leaf.
  - Reordering as `PATH_RENAMED`, so that `LISTEN` follows the moved object (l. 161 to 165). The core does not send it: this project does.
- The object model table (classes; properties with get, set and observe; functions; child lists) is built by introspection inside Live, a property being observable when `add_<property>_listener` exists. It is committed, and one generic adapter reads it.
- Core extensions that are not in the proposal (`ATTRIBUTES_CHANGED`, `PEERS`, `CLIENT_NAME`, `PRISM_CONNECTIONS`): switched off if the core allows it without modification, otherwise declared and listed as extensions.

## Values

- `LISTEN` is strict (l. 149 to 153): only clients that listen to an address receive its values; a client that sent no `LISTEN` receives none.
- One reference count per address, across all clients: the first `LISTEN` adds the Live listener; the last `IGNORE`, or the disconnection of the last listening client, removes it.
- Properties without a Live listener are polled on the tick, only while someone listens to them.
- Echo: a client does not receive the value Live reports for its own write. If the value Live holds once that client's last write is applied differs from what it wrote (a bound, a refusal), that value is sent to it. Every other listening client receives every change. A listed deviation from l. 149, which sends a written value to every listening client, the writer included.

## Install

Copy or link the script folder as `~/Music/Ableton/User Library/Remote Scripts/LiveOSCQuery`, check that Live loads it, restart Live (a new script only appears after a restart), select LiveOSCQuery in Preferences, Link / Tempo / MIDI, Control Surface, and allow incoming connections in the macOS firewall.

## Milestones and acceptance

Tests run from the core's Python client, in a local virtual environment.

### Phase 1, feasibility (tempo only)

Done when, from the core's Python client: Live is discovered by its mDNS name with no IP typed; the address space is readable; `LISTEN /tempo` then a write changes the tempo in Live; a second client that listens to `/tempo` receives every change; a client without `LISTEN` receives nothing; Live's `Log.txt` shows the tempo listener added on the first `LISTEN` and removed on the last `IGNORE` or disconnection; no freeze and no exception. The latency from reception to tempo change is measured. A written TouchDesigner check covers discovery by name, tempo, and echo while dragging the tempo.

### Phase 2, full object model

Starts only once every phase 1 criterion is proven. Steps, each tested and committed: song and transport; tracks, returns, master, mixer; devices, parameters, racks and chains; clip slots and clips; scenes; the rest of the table. Then a load bench: a set of 64 tracks with 8 devices each, built through the address space itself.

Done when, from the core's Python client: a track created through the address space appears with all its content (`PATH_ADDED`) and disappears when deleted (`PATH_REMOVED`); every written property changes Live; every listened property reports back; every deviation from the proposal is listed; on the 64-track set, the time to read the full tree and the cost of the listeners are measured and reported.

### Phase 3, hardening

Starts from `main` at `6bd1c6b`. Done when, in Live 12.4.6, from the core's Python client, or from a raw WebSocket client where the core's client cannot follow the set:

- Echo: a client that drags `/tempo` at 60 Hz while listening to it receives no value older than its last write; a second listening client receives every change, in order; a write of 1200 brings 999 back to the writer.
- Functions: the functions that only return a value answer 404; every published function with required arguments has a `DESCRIPTION` written in this project, and a test fails if one is missing; no method carries a Live docstring.
- Tree size: the full tree of the load set (64 tracks of 8 devices) is measured before and after the change of `DESCRIPTION`, in bytes and in seconds.
- Stall: during a full read of the load set, Live's tick stays at or under 150 ms.
- Memory: four operations, three cycles each, with Live's resident memory recorded after each cycle: reloading the app; `LISTEN` on every leaf then `IGNORE`; a full read; building then deleting the load set. Growth caused by the script is fixed, flat over the cycles; growth caused by Live is identified, with its proof, and documented.
- Polling: the delay between a change in Live and its report is measured for a polled property, with 1,000 polled properties listened and with all of them; with 1,000, at most 300 ms at p95.
- Network change: after the machine's network changes (an interface cut then restored, an IP address that changes), the server stays reachable, is announced again on the new address in less than 10 s, and Log.txt keeps one line per event, not a traceback per packet.
- The phase 1 and phase 2 benches pass again on the final code.
- The README lists the deviations (echo, functions not published, optional arguments with Live's defaults) and the status.

A threshold that cannot be met is reported with its measurement and a proposal, never lowered.

### Phase 4, publication of 0.1.0

Starts from `main` at `f989717`. The repository stays private: Julien Bayle switches it to public and publishes the release himself, after his checks by hand. Done when:

- Install from the README alone, for someone who has never seen the project: requirements (macOS; Live 12.4.6 tested, earlier versions of Live 12 not tested; Windows not tested); download; the exact folder, `~/Music/Ableton/User Library/Remote Scripts/LiveOSCQuery`; restarting Live; choosing LiveOSCQuery as a control surface, input and output set to None; the macOS firewall prompt; checking that it works (a client that finds `LiveOSCQuery` by name, or `http://localhost:7120/?HOST_INFO` in a browser); updating; uninstalling; troubleshooting (where Log.txt is and which lines to look for, a port in use, the firewall, a network change, two Lives on one network).
- Settings without editing Python, in one documented file that an update does not overwrite: the device name, the ports, and network access. Network access is open to the network by default; a setting accepts only this machine. Each setting is proven in Live.
- A README written for users first: what the tool does; install; a quick start with each client actually tested (TouchDesigner, Max with ossia), no client named as working unless it was tested; how the address space is built (paths by index, Live names in `DESCRIPTION`, properties, functions as triggers or with arguments, what is not published, structure changes, the echo rule); the limits (time to read a large set, polling delay when everything is listened to, Live frozen about 3.7 s when the script reloads on a large set, Live's own memory growth when building and deleting, no authentication: anyone on the network can control Live, clients that do not follow structure changes); the deviations from the proposal.
- Development documentation moves to `docs/DEVELOPMENT.md`: the linked install, reload, tools, benches, `python -m unittest discover tests`.
- `LICENSE`: MIT, Copyright (c) 2026 Julien Bayle. The third-party section credits prism-oscquery (version, author, MIT) and lists each vendored package with its license file.
- `CHANGELOG.md` with 0.1.0. The version is defined once in the code and written to Log.txt at load.
- A packaging command builds `LiveOSCQuery-0.1.0.zip`, which unpacks to a `LiveOSCQuery/` folder holding only what Live needs at run time, plus `LICENSE`, `README.md`, `CHANGELOG.md` and the vendored licenses: no `bench/`, `tools/`, `tests/`, development documents or development command files. A test lists the archive and fails on anything else.
- `docs/checks/install.md`, a check by hand: quit Live, replace the development link with the unpacked archive, restart Live, select LiveOSCQuery, run the phase 1 bench against the installed copy, then restore the link.
- The writer's late own values seen in the properties bench are traced to their source (this server or the core's client); fixed if the cause is in this project, documented otherwise.
- `docs/checks/touchdesigner.md` describes the full address space, not the tempo alone.
- The whole history passes the grep for machine identifiers and assistance traces.

## Prior art

- [ideoforms/AbletonOSC](https://github.com/ideoforms/AbletonOSC): no threads, a non-blocking socket polled on a 100 ms tick, hot reload.
- [ahujasid/ableton-mcp](https://github.com/ahujasid/ableton-mcp): a TCP server with threads inside a Remote Script.
