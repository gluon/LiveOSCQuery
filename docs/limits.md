# Limits, and what was tested

What to know before a large set or a show, and what was checked in Live, by hand, with which version.

## Limits

- **Windows: tested in Live 12.4.17, not yet in full.** The script loads,
  serves, is found by name and is read and written from another machine;
  not yet checked on Windows: a value changed in Live received by a client
  over the WebSocket, `settings.json`, and the OSCQuery Inspector connected
  to a Live on Windows
  ([docs/checks/windows.md](checks/windows.md)). Of the changes of
  0.2.0, only LISTEN over UDP is tried in Live there. Live's Python on
  Windows has no `ctypes`: the addresses to announce on are read through
  `socket` there, and the interfaces in the log are named after their
  address. An announcement that fails does not stop the server: it answers
  by address and port.
- **One Live set at a time**, the one open in the Live that runs the script.
- **Reading the whole tree of a large set is expensive.** On the 64-track set
  of [Performance](performance.md), `GET /` is 54 MB and takes about 3.5 s. Read the subtree you need
  (`GET /live/tracks/0`), not the root, and keep the tree you read: a reading
  carries an `ETag`, and the device answers 304 to a client that still holds
  it.
- **`LISTEN` on everything of a large set costs seconds and memory**, and some
  properties Live cannot observe are then polled at Live's tick, round robin:
  one round over 139,758 properties took about 9 s on 0.4.0. Listen to what
  you need.
- **A property Live cannot observe is polled, not pushed**, and only while a
  client listens to it. Its changes arrive at the speed of the round, not at
  once.
- **A client does not receive the value Live reports for its own write**,
  unless Live holds a different value (a bound, a refusal). Every other
  listening client receives every change. This is a deliberate deviation from
  the proposal: [Deviations and extensions](protocol.md).
- **Functions that only return a value are not published**, since OSCQuery has
  no return value: their addresses answer 404. The list is in
  [Deviations and extensions](protocol.md).
- **Optional arguments are not in the tree**: `TYPE` names the required ones.
  A function takes its optional arguments if they are sent, in Live's order,
  else Live's defaults apply, listed there too.
- **Writability is decided when an address is published.** A track that gains
  a rack keeps a read-only `is_showing_chains` until its subtree is published
  again; Live gives nothing to watch for it.
- **The names of an enumerated property** (`scale_name`) are published only
  when `app/lom_table.json` was built in the Live that is running.
- **Thousands of writes at once over UDP were lost on 0.1.0.** A preset
  recall of 4,835 values sent in about 5 s to port 7121 lost about 600 on the
  way, dropped by the system when the device's receive buffer was full (core
  0.6.3, 786,896 bytes on macOS). Since the core 0.6.4 the device's UDP socket
  asks for 8 MiB, the most macOS gives without a setting, about 43,000 values
  of one float waiting; the same 4,835 values then arrive whole, in the
  core's own test, outside Live, and in Live a recall of 4,814 values from
  the OSCQuery Inspector arrived whole, twice (0.1.1, 2026-12-23). A recall
  much larger than that can still fill the buffer: send it over the WebSocket
  (binary frames, on port 7120), where the system does not drop it, or pace
  it over UDP. A recall over the WebSocket was not measured.
- **The whole tree of a very large set takes about 10 s to read.** On a set
  of 26 tracks and 127 Max for Live devices (1,353,546 leaves), `GET /` is
  268.8 MB and took 12.5 to 13.1 s on 0.1.0, 9.8 to 10.3 s since 0.1.1
  (2026-12-22, three reads, no client): about 3 s for Live to read again the
  1.05 million values it does not keep up to date, about 4 s to write the
  JSON, the rest to send it. Those values are read again on purpose: a `GET`
  serves fresh values, never stale ones to save time. The OSCQuery Inspector
  and libossia's client now count the server's silence, not the whole read,
  so 10 s no longer cuts them (not measured here). On 2026-12-21, Max 9.2.1
  with a work build of the ossia package found the device by name, then refused this tree: "the body is larger than
  268435456 bytes" ([docs/checks/max.md](checks/max.md)). The `ossia`
  package of Max's Package Manager was not tried on a tree of this size.

## What works

Checked by hand in Live (the record:
[docs/acceptance.md](acceptance.md)):

- Live's whole object model published under `/live`, and the common DAW
  schema beside it at the root, both read and written by HTTP, the
  WebSocket and OSC over UDP.
- Found by name over mDNS by the OSCQuery Inspector and by Max's `ossia`
  objects; a client that listens follows changes made in Live, with no echo
  to the client that wrote them.
- Tracks added or deleted in Live appear and go without a
  reconnection; the device follows Live off and on, a restart of Live and a
  network change.
- With 0.2.0: LISTEN over UDP, a clip's notes read, written and taken back by
  one Undo, the selection followed and set, a parameter's text, and functions
  given a Live object by its address, on macOS
  ([docs/checks/0.2.0.md](checks/0.2.0.md)). The three patches for Max
  with its own objects, in both directions.
- With 0.3.0, the app in Live on macOS, on the computer and on two phones,
  an Android one and an iPhone: two clips launched with two fingers, two
  dials moved at once, notes drawn in Steps, and the app back after the
  phone's screen was locked. A surface changed alone, the set closed without
  saving and opened again: the browser's copy came back. Three browser tabs
  loading the app at once changed Live's CPU from 7.5 % to 7.8 % on average.
- With 0.4.0, a parameter moved by one client followed by the others, measured
  in Live ([docs/checks/fader.md](checks/fader.md)), and the TouchDesigner
  component ([docs/checks/touchdesigner.md](checks/touchdesigner.md)).
- With 0.4.1, in Live on macOS: `myliveset.local` opens the app, from the same
  computer and from a phone, comes back when the script is chosen
  again, and port 80 is free once Live is closed.
- With 0.5.0, in Live on macOS: what a client creates, deletes or duplicates is
  taken back by one Undo, for ten of Live's functions, and playing or launching
  adds nothing to the undo history. The page Arrangement: locators, ruler, loop,
  zoom, Back, a clip opened in Live and in Steps. A scene copied into the
  arrangement 60 times, all the scenes 40 times, and 20 times with a group in the
  set: clips, locators and position right, and one Undo for each, every time. With
  500 clips and the page open while Live plays, 1.8 ms of work a tick instead of
  0.1, and Live's CPU the same.
- With 0.5.1, in Live on macOS: a track added, then deleted, while a client
  connects, 20 times out of 20; a track deleted, and each of the 415 leaves of the
  one that takes its place read right by its own address; a clip red in the app while
  Live records into it. A preset recall over UDP again: 4,835 values sent twice, none lost.
- With 0.5.2, in Live on macOS: a preset recall over UDP, about 4,850 values sent
  nine times, none lost, in the time 0.5.1 takes; three values written in one
  bundle reach another client in one bundle, in the order written; 24 values each
  written just before their track moved, all received by another client.
- The release archive installs and loads; each setting of `settings.json` is
  read.
- On Windows, in Live 12.4.17 with 0.1.3: the script loads and serves, and
  from a Mac of the same network it is found by name over mDNS, its tempo
  read over HTTP and written over OSC on UDP, the change seen in Live. With
  0.2.0, LISTEN over UDP, also after a client that listened closed
  ([docs/checks/windows.md](checks/windows.md)).
- A preset recall from the OSCQuery Inspector over UDP: 4,814 values
  captured, then written back twice, each write applied or refused by Live
  with its line in the log, none lost (0.1.1,
  [docs/checks/recall-0.1.1.md](checks/recall-0.1.1.md)).

## What it is tested on

Ableton Live 12.4.16 on macOS 15.7.7 (Apple M1
Max), with the bundled Python client, the OSCQuery Inspector and Max 9 with
the `ossia` package; Ableton Live 12.4.17 on Windows, with clients on a Mac
of the same network. About 500 unit tests run outside Live, against a
stand-in for it. The figures of [Performance](performance.md) were measured
in Live.

## Not tested, or not passing yet

- Windows: not yet checked there: a value changed in Live received by a client
  over the WebSocket, `settings.json`, the OSCQuery Inspector connected
  to a Live on Windows
  ([docs/checks/windows.md](checks/windows.md)), the app, and what is
  new since 0.4.0. Linux has no Live.
- In the app, the arrangement moved and zoomed with fingers, in Live: tried in a
  browser's emulation only.
- The app on a tablet for 30 minutes without a break: not tried.
- The short name of 0.4.1, `myliveset.local`: not tried with Live on Windows, nor
  with two computers on one network (in a test on one machine, the second name is
  `myliveset-2`). Its message in Live's status bar was not seen: Live's own
  notice of an update was there.
- On Windows 11, outside Live, `myliveset.local` was reported to take 7 to 10 s to
  be found. The address by number, which the button **Phone / Tablet** gives, does
  not wait.
- From another machine, only a Mac reading and writing a Live on Windows
  over HTTP and OSC is checked. TouchDesigner was tried on the Mac that runs
  Live, not from another machine.
- A large set: the whole tree of a set of 1.35 million leaves is read in
  about 10 s. A work build of the ossia package refused it; the package of
  Max's Package Manager was not tried on it ([Limits](#limits)).
- The changes of 0.2.0 other than LISTEN over UDP, in Live on Windows: a
  clip's notes, the selection, a parameter's text, functions given a Live
  object.
- Which version of the `ossia` package the Max checks of 2026-11-22 and
  2026-12-24 used: not established. "Max 9 with the `ossia` package" above
  rests on them and on the work build of 2026-12-21.
- A recall keeping the tracks' automatic names: fixed in 0.1.1 for a write
  at the schema's `/tracks/N/name` too, tested outside Live and not yet seen
  in Live (it was seen for the return tracks).

## Tested versions

| | |
| :- | :- |
| Ableton Live | 12.4.16 (its Python 3.11.6). The figures of [Performance](performance.md) were measured in it, on 0.5.3; those of 0.4.0, in `docs/`, in 12.4.6 |
| macOS | 15.7.7, Apple M1 Max |
| Clients | a Python client, the bundled prism-oscquery: the figures of Performance come from its 0.5.3 client, those of 0.4.0 in `docs/` from its 0.4.0 client. The OSCQuery Inspector: found, connected and worked, by hand, 2026-11-17. A Max client with the `ossia` objects, on 0.5.3, 2026-11-22: found by name, connected, listened to `/tempo`, wrote it and followed a change made in Live, in a run with nobody in Max; not checked on the load set ([docs/checks/max.md](checks/max.md)) |
| Chataigne | 1.10.4, on 0.3.0 in Live 12.4.16, 2026-12-27: found by name, connected by the address typed (`127.0.0.1`, port 7120), took the OSC port 7121 from `HOST_INFO` by itself, read the whole tree, wrote `/tracks/1/volume` (-20, Live showed -20.0 dB) and followed it, through `LISTEN`, when it was moved in Live (-6, then 0). It connected again by itself after another set was opened |
| ossia score | 3.9.1, on 0.3.0 in Live 12.4.16, 2026-12-27: found by name in its Add device list. With the host it fills, `http://127.0.0.1:7120`, it read the tree and wrote `/tracks/1/volume` (-20, Live showed -20.0 dB), but kept no WebSocket and did not follow a change made in Live. With the host typed as `ws://127.0.0.1:7120`, it kept a WebSocket, listened to the addresses open in its Device Explorer and followed the volume when it was moved in Live (-6, then 0) |
| VDMX | VDMX5 1.0.14, on 0.3.0 in Live 12.4.16, 2026-12-27: found by name in its OSCQuery Browser, read the tree and wrote `/tracks/1/volume` with the browser's slider (Live showed -45.556 dB). It did not follow: the browser sends no `LISTEN`, and its slider stayed put when the volume was moved in Live. A VDMX control bound to the address was not tried |
| TouchDesigner | 2022.35280 and 2025.33230 on macOS, the component of [examples/touchdesigner](../examples/README.md#ableton-live-in-touchdesigner), on a work build after 0.3.0 in Live 12.4.16, 2026-12-27. In 2022.35280: built with no error, with the channels named as written; volume, pan, mute, solo, meters, tempo, play and position received; a channel `tracks/1/volume` going in moved Live; fire, scene, play and stop; a track added, then deleted, followed with no break in the other channels; still following after 2 minutes, and again after Live was closed and opened. In 2025.33230: built, received, moved Live and fired a clip ([docs/checks/touchdesigner.md](checks/touchdesigner.md)) |
| Windows | Ableton Live 12.4.17 (its Python 3.11.6), 0.1.3, 2026-12-24: loaded, served, found by name and read and written from a Mac of the same network ([docs/checks/windows.md](checks/windows.md)) |

For Chataigne, ossia score and VDMX, the volume was moved in Live through its API, not by hand on the fader, and each app was driven through its own interface on a copy of a set.

Linux has no Live.
