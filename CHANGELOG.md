# Changelog

Every notable change of LiveOSCQuery. Format:
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions:
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- In the app, a device that is not Live has its own surface in this browser, under
  its name and its address. A surface made before for such a device is still in
  the list **Surfaces**, to open once (`web/surface.js`).

### Fixed

- In the app, a second OSCQuery device that is not Live opened with the surface of
  the first one (`web/surface.js`).
- In the app, a surface kept in the set by a later version, which this one cannot
  read, was erased at the next change. It is given back as it came, and so are the
  blocks this version does not know. A set whose surfaces are in another form is
  left as it is, and the surface is kept in the browser (`web/layout.js`).
- In the app, when another device than Live does not answer, the message no longer
  says to open Live.
- A Looper cleared, halved, doubled or exported to a clip by a client is called in
  an undo step of its own, as the other functions that change the set
  (`app/live.py`). Not tried in Live yet.
- Three tests failed or never ended on Windows, for reasons of their own. Reported,
  as the Looper, by @ntworm.

## [0.5.2] - 2027-01-01

### Added

- An example for TouchDesigner, `examples/touchdesigner/live_on_screen.py`:
  everything Live tells on one picture, one bar for each value of each track, and
  the way back: a bar that is dragged, a clip or a part of the song that is clicked
  moves Live. It follows the set over the WebSocket: a track that comes or goes is
  drawn at once.

- An example for TouchDesigner, `examples/touchdesigner/live_channels.py`: the
  values of Live one chooses, by their names, become CHOP channels, and a channel
  given back moves Live, by its name or by a parameter of the component where one
  drops a CHOP. Nothing goes in the set.

- An example for Processing, `examples/processing/live_board`: the song, the clips
  and the faders on one board. Its tab `LiveSet.pde` connects any sketch to Live,
  with no library.

### Changed

- The bundled OSCQuery library is prism-oscquery 0.8.0, the tree of its tag
  `v0.8.0` (`19d54d7`), from 0.7.3. Its Python client, listening to everything, no
  longer sends a `LISTEN` for each function of Live, which has no value to send.
  The library can let clients listen to the calls of a function (`LISTEN_CALLS`):
  this device does not offer it, and does not declare it.
- What changes in one tick of the server leaves in the order it changed, the
  values Live reports and its answers to what clients write together; of two
  values of an address, the last one, in its own place. The answers left first
  until now (`app/server.py`).
- The README is short: what it does, the install, the app, the tools it works
  with. The rest has its own pages in `docs/`, which the release holds too:
  install and troubleshooting, the app, settings, connecting, what is exposed,
  performance, limits and what was tested, deviations and extensions.

### Fixed

- A value that a client wrote was lost for the others when its track, or another
  object of a list, moved in the same tick: they kept the value before it, until
  the next change. It now reaches them at the new address (`app/server.py`).

## [0.5.1] - 2026-12-30

### Changed

- The bundled OSCQuery library is prism-oscquery 0.7.3, the tree of its tag
  `v0.7.3` (`4ca17b8`), from 0.6.4. Its Python client no longer misses a track
  added or deleted while it connects, and its `call()` sends every call of a
  function. Nothing changes for the other clients.
- In the app, a clip that Live records into is red in the clips, with a dot
  (`web/blocks.js`).

### Fixed

- In the app, the name of a locator of a few narrow letters, such as "Rise", was
  not written on the ruler of the arrangement (`web/timeline.js`).
- A value could stay wrong after a track moved while a client read the tree: with
  a track inserted and the last one deleted meanwhile, `/live/tracks/2/name` kept
  the name of the deleted track, for every client, as long as one listened to it.
  What Live answers to a reading is now taken where each object is by then, and
  never over what a listener said since (`app/server.py`). At least since 0.5.0.
- A device deleted in Live while a client read the tree stopped Live's side of the
  script, with `pump failed` and `tick failed` in the log, until that reading was
  given up: the tree did not follow the set meanwhile (`app/schema.py`).

## [0.5.0] - 2026-12-30

### Added

- The app has a page **Arrangement**: the locators as large buttons, the clips of
  each track in their colours along the time, the playhead and the loop. A
  locator is gone to as Live quantizes it, the ruler at once; a finger slides the
  view, two zoom; a clip that is touched opens in Live and in Steps; **Back**
  lights up when the Session has taken over. It is a block, to add to a surface
  made before (`web/timeline.js`, `web/blocks.js`).
- `<track>/arrangement`: the clips of a track in the arrangement, in one value, as
  a JSON string: name, start, end, colour, muted, MIDI or audio. Read only,
  and followed, looked at twice a second (`app/arrangement.py`).
- The arrangement is written too. `<track>/duplicate_clip_to_arrangement` copies a
  clip there, from its address and a time; `<track>/create_audio_clip` puts an
  audio file of the computer there; `<scene>/duplicate_to_arrangement` copies a
  whole scene, at a time or after the last clip, its loops repeated to the length
  of the longest, with a locator of its name. In the app, **Add scenes**, on the
  page Arrangement: a scene that is touched is added at the end, and **All, in
  order** adds them all, in one Undo.

### Fixed

The first four come from three reports by [ntworm](https://github.com/ntworm), from Windows.

- What a client creates, deletes, duplicates or edits by calling one of Live's
  functions (`/live/create_midi_track`, `/live/delete_track`...) is taken back by
  one Undo: each such call has an undo step of its own. Without one, Live
  recorded nothing of it, called from the script's timer
  ([#1](https://github.com/gluon/LiveOSCQuery/issues/1)).
- The device is announced when two addresses of the computer are on one network:
  a card with two IPv4 addresses on Windows, or Wi-Fi and Ethernet together. The
  second address took the first for another device of the same name, and the
  device was not found by its name (`app/announcing.py`,
  [#2](https://github.com/gluon/LiveOSCQuery/issues/2)).
- The device's name and the short name are announced again when the first try
  fails, as it can while Live opens a set: it was tried once, and the name was
  missing until the interfaces changed. One interface that fails, a VPN for
  example, no longer keeps the others from being announced, and the log says why.
- `settings.json` is read in UTF-8 with a byte order mark and in UTF-16, as
  Windows' editors and PowerShell save it. In another encoding, the defaults are
  used and the log says why; the script stopped
  ([#3](https://github.com/gluon/LiveOSCQuery/issues/3)).
- In the app, the page Steps took a MIDI clip for an audio clip when it was opened
  from another page two seconds or more before Steps was: the choice reached a
  page at rest, which listens to nothing. It waits for the page to be back.
- What the app writes is sent in the order of the touches: the first write to an
  address asks for its type, and Play, touched within some 40 ms of it, went
  first (`web/oscquery.js`).

## [0.4.1] - 2026-12-28

### Added

- **`myliveset.local`**, typed in a browser of the network, opens the app: a
  host name announced over mDNS, and port 80, which answers only the way to
  `/app/` on the HTTP port (`app/shortname.py`). If another computer has the
  name, this one is `myliveset-2.local`; if another program holds port 80, the
  address is `myliveset.local:7120/app/`. Live's status bar and the page
  Phone / Tablet give the one that works. `"short_name"` in the settings changes
  it, and `""` turns it off, port 80 included; there is none with
  `"network": "this machine"` nor without the app.

## [0.4.0] - 2026-12-28

### Added

- The app: **Macro**, one control that moves several, each over its own part of
  its range, in either direction; one Undo in Live for a move of all
  (`web/macro.js`).
- `examples/touchdesigner`: Ableton Live in TouchDesigner, a component made of
  its own OSC operators, with nothing to add to the set. Live's values come out
  as CHOP channels, and channels go in to move Live. A track deleted takes its
  channels away without a break in the others. Tried in TouchDesigner
  2022.35280 and 2025.33230 (`docs/checks/touchdesigner.md`).
- `docs/coming-from-tdableton.md`: the components of TDAbleton and
  LiveOSCQuery's addresses side by side, and what it does that LiveOSCQuery
  does not.
- The app: **XY pad**, one finger on two axes, each of which moves one address or
  several, as a macro does (`web/xy.js`).
- The app: the name of a track, above its clips and on its strip of the mixer,
  selects it in Live; the one selected is lit, and the block Device follows.
- The app: the tempo in the bar is dragged up and down, or typed.
- `Open the app.html`, in the script's folder: a double click opens the app in
  the browser. Live's status bar gives its address 3 s after the script
  starts, and the log too.

### Changed

- The app: a page is there at once. The other pages are drawn once the first
  one is there, and stay drawn, listening to nothing two seconds after one
  leaves them; the mixer asks for its strips together, on the WebSocket. On a
  simulated set, the page Mixer took 146 ms and 36 requests over HTTP each
  time, and takes 7 ms and none.
- The app: **Edit a clip** in Clips, that was Open, says that it waits for a
  clip, says it when the slot is empty, and goes to the page that has Steps.
- The button Tablet is **Phone / Tablet**, and its page has one QR code and what
  to do with it; the addresses by number are under "It does not open?".
- The app on a phone held upright: Undo, the tempo and Play are beside Play and
  Edit, the pages under them.
- `web/oscquery.js`: `get()` reads on the WebSocket when it is connected.
- The app: a cross deletes, wherever something can be deleted: a control, a
  page, a surface in the list, that asks once more. A page that is not empty
  can be deleted, and Undo edit brings it back.
- An app installed on an iPhone or an iPad is answered: the origin
  `capacitor://localhost`, which no page in a browser can have.

### Fixed

- A gesture written by a client reaches the other listeners: each value Live
  holds is sent to them, even while a newer write of the same address is on
  its way. Measured in Live, 60 writes a second: the listeners received 2 to
  6 values a second with 0.3.0, 49.8 to 56.2 now (`docs/checks/fader.md`).
  The client that writes still receives none of its own values, so its fader
  does not go back; two clients writing one address follow the same rule,
  each for its own writes. A UDP subscriber that writes receives each value
  back, as before, now about 50 a second during a drag.
- The writer of a volume in dB no longer receives its own values: Live holds
  it to the thousandth, and the difference was taken for a bound.
- While clients write, the pump releases the GIL for 0.6 ms instead of 0.2:
  sending every value takes the server longer, and without it Live held 36
  to 41 of 60 writes a second; 50 to 56 with it.

## [0.3.0] - 2026-12-27

### Added

- `web/oscquery.js`, an OSCQuery client for browsers in one file, with no
  dependency: it listens, reads and writes with the types the device states,
  connects again by itself, and follows an address when tracks are added or
  moved. First values are read on the WebSocket, many at once. In the
  repository, not in the release archive.
- `web/check.html`: a page that watches the connection from a tablet to Live.
- `docs/web-app.md`: the scope of a control app served by the script.
- `examples/web/device.html`: the device selected in Live as a page of controls
  for a tablet, with `web/oscquery.js`.
- `web/pads.js`: a grid of lit pads for touch screens, that knows nothing of
  what it controls.
- On the WebSocket, `<path>?DESCRIPTION&FULL_PATH` is answered for a container
  too: the names of hundreds of tracks and devices are read at once.
- `web/surface.html`: a surface to compose from what a set holds, or any other
  OSCQuery device. It is saved at each change, and finds its tracks, devices and
  parameters again by name. It begins with everything there: the clips, the steps
  of the open clip, the mixer and the selected device, as blocks to place and size.
- `web/tile.js`: any OSCQuery address as a control for touch screens, after
  what the device says of it: a dial, a fader where its place is tall, a switch,
  a list or a button. `web/live.js`: what the pages know of Live.
- `examples/web/grid.html`: launch clips and scenes, and draw the steps of the
  MIDI clip open in Live, on such a grid, under eight parameters of the device
  selected in Live.
- `examples/python/mutate_clip.py`: writes a pattern in the MIDI clip open in
  Live, then changes it while it plays.
- `examples/README.md`: a diagram of what each example sends, how a patch hears
  Live over plain OSC, and pictures of the mixer and of two Max patches.
- The app under `/app/`, on the HTTP port: a fixed list of files read into
  memory when the script starts, no path from a client reaching the disk;
  `/app` redirects to `/app/`, and nothing of the tree may be under `/app`.
  Opened on this computer, `http://localhost:7120/app/tablet` shows the
  addresses to open on a tablet and their QR codes, drawn by the script. Every answer of the
  app carries a `Content-Security-Policy` that allows its own files only, and
  no `Access-Control-Allow-Origin`. The setting `"app": false` turns it off
  alone; with `"network": "this machine"` no tablet reaches it.
- `HOST_INFO` carries the version of the script, `LIVEOSCQUERY_VERSION`.
- `/live/scale_intervals` and a clip's `scale_intervals`: the scale chosen in
  Live, a JSON array of half steps, followed. Up to now it answered 404.

- `/live/surfaces`: the surfaces of `web/surface.html`, kept in the set with
  `Song.set_data`, whole, blocks included, a JSON object as text, read only by
  a `GET` of the address; each write is sent to the other clients.
  `web/surface.js` keeps the surfaces there when the device has it, so that a
  surface made on the computer is on the tablet, and in the browser otherwise.
  `tests/test_surfaces_in_set.py`. Live does not count a change of surface
  alone as a change of the set: it closes the set without a question, and
  Cmd-S writes nothing (Live 12.4.16). So each browser also keeps a copy of
  the last surface it showed for the file of a set (`/live/file_path`), and
  brings it back when the set has an older one, or none, saying so; when the
  set had one, Undo edit brings it back.
- The app is the surface: `/app/` opens `web/surface.html`, on the computer as
  on a tablet, with its blocks (`web/blocks.js`, served). The button Tablet in
  its top bar opens `/app/tablet`.

### Changed

- A gesture is one Undo: a parameter's `begin_gesture` opens an undo step in
  Live, closed at the last `end_gesture` (gestures at once share it), so
  that what is written meanwhile is taken back by one Undo. A gesture with
  no write for 5 s is ended by the script, which calls `end_gesture` in
  Live. The step is closed too before any other function is called, before
  a clip's notes are written, and when the script unloads; the next write of
  a gesture still open opens it again. Writes without a gesture are applied
  as before. In Live, 50 writes of a volume in a
  gesture: 1 Undo, three times out of three (`docs/checks/undo.md`).
  `begin_gesture`, `end_gesture`, `begin_undo_step` and `end_undo_step` are
  still Live's functions; what another client writes during a gesture
  enters the same step.

- An origin that is the very host and port of the request's `Host` is
  answered, once that `Host` is: the app opened by the device's `.local`
  name loads and opens its WebSocket. The `Host` is now checked before the
  origin, so a page under a foreign name that sends its own origin is still
  refused. Every HTTP answer carries `X-Content-Type-Options: nosniff`.

- The address page is at `/app/tablet`, no longer at `/app/`. It gives the
  device's `.local` name first, then this computer's addresses on the local
  network; the addresses of virtual interfaces (VPN, virtual machines,
  containers, link-local) are left out. On Windows, where the Python of Live
  reads addresses without their interface's name, the address of the default
  route is kept alone.
- The grid, the steps block and `examples/python/mutate_clip.py` take the
  scale from `/live/scale_intervals`: none holds a table of scales any more.
  `mutate_clip.py` uses a minor scale when the scale is off.

### Fixed

- `examples/web/mixer.html`: with a mouse, a fader could stop following in the
  middle of a move, the browser taking it for a drag and drop.
- On Windows, a value sent over UDP after several clients had closed at once
  could be lost, with a line in the log: the send is done again as many times
  as needed, up to 16.
- While the script started, a client that came between the opening of the
  sockets and the first tree found no address, and a `LISTEN` it sent was
  refused: its first value never came. The device now answers 503, with
  `Retry-After: 1`, until the first tree is built; `web/oscquery.js` tries
  again by itself. That was why `tests/test_fake_live.py` and
  `tests/test_web_client.py` failed now and then. `tests/test_starting.py`.
- `web/oscquery.js` asked again over HTTP the description of an address the
  device had just said, on the WebSocket, it does not have: each one ended
  in a 404. It is no longer asked.

## [0.2.0] - 2026-12-25

### Added

- LISTEN over UDP, for a client with no WebSocket: `/oscquery/listen
  <address> <port>` on the OSC port subscribes the sender's IP address and
  that port to an address; the value held is sent at once, then each change,
  as OSC, to that IP address only. A subscription not renewed within 60 s
  expires; `/oscquery/ignore` ends it. Each destination is counted as a
  client, so that a property keeps one Live listener whoever listens; a
  subscriber receives the effect of its own writes. 64 destinations and 4,096
  addresses at most; one message a datagram, no bundle; a value over 9,216 bytes (the
  most macOS sends in one datagram) not sent and logged. The values leave from
  a port of their own, not from the OSC port: on Windows, with the Python of
  Live 12.4.17 (3.11.6), a send to a port closed since would end the reading
  of the socket it left from. Declared as `UDP_LISTEN`. `tests/test_udp_listen.py`, and `tests/test_fake_live.py`
  over real sockets against `tools/fake_live.py`, whose set is now
  `tools/fake_set.py`: tracks, clips with notes, the views.
- A MIDI clip's notes: `<clip>/notes`, a JSON string `{"notes": [...]}` with
  the fields of Max's `get_notes_extended`, read only by a `GET` of that
  address, never with the tree (published without its value); written
  whole, all or nothing, in one undo step of Live, `note_id` ignored; a
  document refused, or notes Live refuses, leave the clip as it was, and the
  log says why. `<clip>/add_note` (pitch,
  start time, duration, velocity, mute) adds one note. MIDI clips only.
  `tests/test_notes.py`.

- References to objects, the selection first: a property that holds another
  object of the tree is a string leaf holding that object's address,
  `/live/tracks/3`, empty when it holds nothing (`/live/view/selected_track`,
  `selected_scene`, `detail_clip`, `highlighted_clip_slot`, `selected_chain`,
  `selected_parameter`, a track's `view/selected_device`, a clip's `groove`).
  Followed with Live's listener, written with an address where Live lets it
  be set; read again after each change of the tree, so that an object that
  moved is sent at its new address. `tests/test_selection.py`.

- A device parameter's text: `<parameter>/value_text`, the value as Live
  shows it (`1.20 kHz`, `str_for_value`), follows the value;
  `<parameter>/value_items`, the names of a quantized parameter's values as
  a JSON array. Both read by a `GET` of their address only, never with the
  tree. `tests/test_value_text.py`.

- A function that takes a Live object takes its address, `TYPE` `s`:
  `/live/view/select_device`, a clip slot's `duplicate_clip_to`, a track's
  `delete_clip`, a clip's `clear_envelope` and `create_automation_envelope`,
  a clip view's `select_envelope_parameter`, a Looper's
  `export_to_clip_slot`, a Wavetable's `add_parameter_to_modulation_matrix`.
  `tests/test_object_arguments.py`.
- A function takes its optional arguments if they are sent, in Live's order
  (ClipSlot `fire` record length, launch quantization, force legato,
  from the overload Live documents); not sent, Live's defaults apply as
  before.

- `docs/coming-from-abletonosc.md`: AbletonOSC's addresses and
  LiveOSCQuery's side by side, and what AbletonOSC does that LiveOSCQuery
  does not. No compatibility with its ports or addresses.

- Three patches for Max with its own objects only, no package:
  `examples/max/live_native_mixer.maxpat`, `live_selected_device.maxpat` and
  `live_clip_notes.maxpat`.

### Changed

- A message to a Live function is a call, taken before the core keeps the
  last value of each address in a frame: two calls of one function in a
  frame are two calls (four `add_note` in one bundle add four notes). A
  call Live refuses is said in the log by Live's side, as before.
- On a fake set of 64 tracks, 16 slots and 8 clips a track
  (`tools/measure_tree.py`, outside Live), the tree of `GET /` goes from
  24,304,797 to 26,301,225 bytes (+8.2 %) and from 171,220 to 186,075
  leaves, of which 12,672 are read on demand only; its read time stays
  within the noise of the measure (median 1.08 s before, 0.83 to 1.07 s
  after).

## [0.1.4] - 2026-12-24

### Added

- `examples/`, in the repository: `web/mixer.html`, a mixer in one web page
  (faders, meters, mute, solo, transport, tempo), `max/live_control.maxpat`, a
  patch for the `ossia` package (tempo, volume, mute, transport, scenes), and
  `python/fade_out.py`, a fade with Python alone. `tests/test_examples.py`. The release zip does not
  hold them.

### Security

- A page served under a domain name that leads to this computer, on the
  device's port, is refused. Up to 0.1.3 it read the set over HTTP: its
  browser sends no `Origin` with a request to its own site, so it passed for
  a native client (seen in Chromium on 0.1.2; its WebSocket was refused).
  The `Host` header is now checked too, on HTTP and on the WebSocket: no
  `Host`, an IP address (an IPv6 one in brackets), `localhost`, a name in
  `.local`, this machine's name, or a host of `allowed_origins` is answered,
  port, case and a final dot aside; any other is answered 403, with a line
  `host refused: <host>` in Live's log, once a minute per host at most, as
  `origin refused`. A native client that reaches the device by a domain name
  needs that name in `allowed_origins`. `tests/test_host.py`, whose refusals
  over HTTP fail on 0.1.3; in Chromium, a page under such a name reads the
  tempo on 0.1.3 and gets 403 on 0.1.4.

### Fixed

- On a Live whose Python is older than 3.11, as Live 12.0.5's 3.7, the script
  failed with an error that could not be read there. `__init__.py` now writes
  one line, in Live's log and in its status bar, `needs Live 12.1 or later,
  this Live has Python 3.7`, without a traceback, and does not import `app/`.
  The file stays readable by Python 3.7. `tests/test_python_version.py`; also
  run by Python 3.7.9, outside Live.

## [0.1.3] - 2026-12-24

### Known issue

- A page served under a domain name made to lead to this computer, on the
  device's port, can still read the set over HTTP: its browser sends no
  `Origin` with such a request, so it passes for a native client. Its
  WebSocket is refused, so it changes nothing. This is so since 0.1.0, and
  the entry of 0.1.2 below, which says that such a page is refused, holds for
  the WebSocket only. The next version checks the `Host` header.

### Fixed

- The script did not start in Live on Windows: Live's Python there has
  neither `ctypes` nor `_ctypes` (Live 12.4.17), and `app/paths.py` failed on
  `import ctypes`, so nothing was served. When `ctypes` cannot be imported,
  `ifaddr` is now a small package of this project, `app/without_ctypes/ifaddr`,
  which reads the machine's addresses through
  `socket.gethostbyname_ex(socket.gethostname())` at each call, one interface
  per address, named after it; the interface's own name and the network
  prefix are not known this way. macOS keeps the path through the vendored
  `ctypes`, unchanged, and `vendor/` is not modified. Tested outside Live with
  `ctypes` and `_ctypes` refused: the app starts, answers over HTTP, the
  WebSocket and OSC, and is announced (`tests/test_without_ctypes.py`,
  failing on 0.1.2). In Live 12.4.17 on Windows, Python 3.11.6, 2026-12-24,
  from the archive built at `d61e17b`: loaded in 402 ms without a traceback,
  the line `ifaddr: this Python has no ctypes`, `/live/tempo` read over HTTP
  on the PC; from a Mac of the same network, found by name over mDNS, the
  tempo read over HTTP and written over OSC on UDP, seen in Live and read
  back. Not yet checked there: a value changed in Live received over the
  WebSocket, `settings.json`, the OSCQuery Inspector
  (`docs/checks/windows.md`).
- A failure of `ifaddr` or of the mDNS announcement no longer stops the
  server. An `ifaddr` that cannot be imported is logged at start, and the
  announcer's failures are logged as `announcement missing: <why>; ... HTTP,
  WebSocket and OSC still answer at this machine's address, port 7120`, in
  place of the core's text written for TouchDesigner. The diagnosis line no
  longer fails on an `ifaddr` module without `__spec__`.

### Changed

- The README asks for Live 12.1 or later, no longer Live 12: Live 12.0.5 has
  Python 3.7, and the script needs 3.11.

## [0.1.2] - 2026-12-24

### Security

- Web pages from other origins are refused. Up to 0.1.1 the device answered
  any page: a page open in a browser, on this computer or on another that
  reaches it, could read the set over HTTP (`Access-Control-Allow-Origin: *`)
  and, over the WebSocket, change values and call Live's functions. A
  request without an `Origin` header (a native client) is answered as
  before; one from `localhost`, `127.0.0.1`, `[::1]` or the device's own IP
  address too; any other origin, `null` included, is answered 403 on HTTP
  and on the WebSocket, with a line in Live's log (`origin refused:`, once a
  minute per origin at most). The origin's host is compared, not the `Host`
  header: a domain name pointing to 127.0.0.1 is refused.
  `tests/test_origin.py`, failing on 0.1.1.

### Added

- `allowed_origins` in `settings.json`, empty by default: the web origins
  whose pages may connect besides this computer's.

- `CONTRIBUTING.md`: what a report should hold, and how a change is agreed
  before a pull request.
- `CODE_OF_CONDUCT.md`: the Contributor Covenant 2.1.
- `THIRD-PARTY.md`: the vendored packages, each with its license and its
  copyright holder. It is in the release archive.

### Fixed

- A container's `DESCRIPTION` follows the Live object's name: a track renamed
  Drums no longer keeps `1-MIDI`, under `/live` and in the schema. A listener
  on each name gives the new `DESCRIPTION` in the next change of the tree,
  without reading the tree again, and the clients connected receive it as
  `ATTRIBUTES_CHANGED`. Device parameters keep the name they were published
  with. `tests/test_description.py`, failing on 0.1.1.

### Changed

- `LICENSE` is `LICENSE.md` and holds the MIT text alone, so that GitHub
  recognises it. The license itself does not change.

## [0.1.1] - 2026-12-23

### Added

- Each Python file of the repository, the shell scripts of `tools/` and the
  JavaScript of `tools/step4/` begin with an SPDX header:
  `SPDX-FileCopyrightText: 2026 Julien Bayle` and
  `SPDX-License-Identifier: MIT`, after the `#!` line where there is one.
  `vendor/` and `tests/spec/`, copies of other code, keep their copyright as
  it is.
- `tests/test_udp_buffer.py`: LiveServer's UDP socket has the receive buffer
  the core asks for, read back from the socket.
- Windows, outside Live: the unit suite and `app/` against
  `tools/fake_live.py` run on Windows 11 with Python 3.11
  (`docs/checks/windows.md`). Not yet run in Live on Windows.

### Changed

- The core is prism-oscquery 0.6.4, the tree of its tag `v0.6.4`
  (`d74f40f`), byte for byte. It changes the server alone. The checks in
  Live of 0.1.1 ran on the tree of its branch before the tag (`01984e2`,
  version `0.6.4.dev0`), which differs from the tag by the version alone.
- `GET` of a container writes its JSON with less work per leaf: one string
  per leaf, a list per container joined once, a string value written without
  making the core's leaf, and one pass over the leaves to find the values to
  read again. The whole tree of a set of 1,353,546 leaves: 12.2 to 12.7 s
  before, 9.8 to 10.3 s after, in Live on 2026-12-22; still about 10 s.
- `tools/offline_auto.py` needs a bench lock only when one is asked:
  `LIVEOSCQUERY_LOCK`, the lock's directory, and `LIVEOSCQUERY_LOCK_RUN`,
  the command that takes it. Unset, the run needs no lock.
- The documentation, the tests and the tools are written for a public
  reader: no private paths, machine names or internal references. The
  README's Status says what works, what it is tested on and what is not.

### Fixed

- A preset recall of thousands of values over UDP lost some of them: the
  device's UDP socket had the system's receive buffer (786,896 bytes on
  macOS), and the system dropped what did not fit while Live's thread was
  busy (4,835 values sent, about 600 lost, 2026-12-21). Core 0.6.4 asks for
  8 MiB, the most macOS gives without a setting. Proven outside Live by the
  core's test (4,835 of 4,835), then in Live on 2026-12-23: 4,814 of 4,814
  values on each of two recalls.
- A preset recall renamed the tracks: Live reads a track's automatic name
  with its number or letter (`1-707 Core Kit`, `A-Reverb`), and the recall
  wrote it back, which made it the track's own name (a return track then
  showed `A A-Reverb`). A write of `name` that would give Live the name it
  holds is no longer passed to Live, at Live's address and at the schema's
  `/tracks/N/name` (2026-12-23, `tests/test_recall_writes.py`). The first fix
  checked Live's address only: in a second recall in Live the return tracks
  kept their automatic names, the tracks did not, renamed through the
  schema's address. Not yet seen in Live with both.
- Writes handed to Live's side and neither applied nor refused (36, then 51
  in a recall in Live, 2026-12-23), through two exits that said nothing. A
  write queued for an object Live replaced in place, as a Simpler's sample,
  was dropped as if its address had gone: it now reaches the new object. A
  write whose address left the tree, or no longer names a property, is
  refused with its line in Live's log, as Live's own refusals are, and
  counted in `refused`. In a second recall in Live (2026-12-23, `df184ae`),
  every one of the 4,814 writes was applied or refused with its line, at each
  of two recalls, and neither of the two new refusals appeared: the writes the
  first exit dropped now reach the objects Live replaced.
- The tests that ran only on macOS: the log filter's test uses the
  platform's errno, the settings path is checked as Windows has it, and the
  checks of `tools/offline_auto.py`, which drives Live on macOS, are skipped
  elsewhere.

## [0.1.0] - 2026-12-21

The first release: Live's object model as an OSCQuery server from a MIDI
Remote Script, discoverable by name, in both directions. macOS, MIT.

### Added

- The server frames of the OSCQuery specification `spec/v1.3.0`
  replayed against `LiveServer` with a stand-in for Live
  (`tests/test_live_frames.py`, `tools/spec_frames.py`,
  `docs/checks/spec-frames.md`): 39 pass, 2 fail (an impulse is a Live
  function), 4 not applicable, 4 manual; four faults put in on purpose are
  each caught.
- The common schema checked against the DAW servers' schema 1.0.0 with
  their own checker (`reaper/v1.2.1`,
  `tools/schema_vs_daw.py`, `docs/checks/schema-daw.md`): six differences,
  three of them now added to the list in `docs/schema.md` (the −70 dB
  floor, a guid without a value until it is read, no guid with
  `track_guid` off), and two more decided on 2026-12-20: `/live` stays
  beside the schema, and a device whose parameter 0 is not "Device On"
  has no `enabled` and that parameter only under `/live` (one more test).
  Against their schema 1.1.0 (not merged), whose checker skips `/live`,
  the same six differences.
- Windows, written for and not yet tested in Live: the settings file in
  `%APPDATA%\LiveOSCQuery\settings.json` (`settings_path`, 3 tests), the
  install steps in the README, and the checks of a first run in Live
  (`docs/checks/windows.md`).
- A common address schema, the same whatever the DAW, served at the root beside Live's
  object model: `/transport/play`, `stop`, `record`, `position` (seconds),
  `tempo`, `loop`; `/tracks/<n>/name`, `guid`, `volume` (dB), `pan`, `mute`,
  `solo`, `arm`, `sends/<m>/volume`, `fx/<k>/name`, `enabled`, `params/<p>`
  (0 to 1); `/master/volume`, `pan`, `fx/<k>/…`. Indices from 1. Each is an
  alias of a property of Live's object model, converted where the units
  differ: a write on either changes the same property, and both report it.
  `docs/schema.md` is the table and says where it departs from the schema;
  `tests/test_schema.py`, 30 tests.
- `/tracks/<n>/guid`, a track's identity stored in the set the first time a
  client reads it by its own address (`GET ?VALUE`), never on a `LISTEN` or
  a reading of the tree, and the setting `track_guid` to turn it off. The
  guid lasts across sessions only if the set is saved after a change Live
  counts: Live 12.4.16 does not count a guid stored alone, and Cmd-S then
  writes nothing (2026-11-25, `docs/track-identity.md`).
- `/tracks/<n>/guid_from_file`, read only: `true` when the track's guid was
  read from the set as it was opened, `false` when it has none yet or was
  stored in this session, so a client knows whether its guid may be gone
  next time. Not part of the schema (`docs/decisions.md`, 2026-11-26).
- A track's and a send's `volume` in the schema go from -70 dB, the floor
  Live 12.4.16 reports at a fader's minimum, to 12 dB. Anything at or below
  -70 (Live's -inf included) is served as -70, and a write at or below -70
  sets the fader to its minimum.
- `UNIT` on a leaf that has one.

- Settings without editing Python, in
  `~/Library/Application Support/LiveOSCQuery/settings.json`: the device name,
  the two ports, and `network`, `"all"` or `"this machine"`. A file that
  cannot be read or a value it does not take is logged and its default used.
  README, Settings.
- The version, defined once in `app/settings.py`, is the line
  `LiveOSCQuery 0.1.0` in Live's log when the script starts, and `version` in
  `tools/live.py stats`.
- `tools/package.py` builds `dist/LiveOSCQuery-<version>.zip` from the files
  committed at HEAD: one `LiveOSCQuery/` folder with the entry point, `app/`,
  the vendored packages and their licences, `LICENSE`, `README.md` and
  `CHANGELOG.md`, and nothing of development. The same commit gives the same
  bytes. `tests/test_package.py` lists it and imports the unpacked app with
  its own packages only. `docs/checks/install.md`: the check by hand of the
  archive and of the settings in Live.
- The README's install from the release archive, the macOS firewall,
  updating, uninstalling, and a troubleshooting table by the lines of Live's
  log. The development documentation moves to `docs/DEVELOPMENT.md`.
- The bundled OSCQuery library moves to prism-oscquery 0.6.3 (MIT), by way of
  0.5.0, 0.5.1, 0.5.3, 0.6.0, 0.6.1 and 0.6.2. Since 0.5.0 the server takes the listeners
  (`on_listen()`), the writes (`on_write(defer=True)` and `applied()`) and the
  echo rule from its extension points; about 300 lines, four method overrides
  and two tables written here for 0.4.0 are gone, and the echo rule of phase 3
  is now the library's own.
- A reading of a container carries an `ETag`, and the device answers 304 to a
  client that still holds the tree. Max's client reads a container again at
  every change of the structure, and 304 answers it without the tree.
- An HTTP reply is no longer cut after 10 s whatever its reader reads, only
  after seconds in which the reader took nothing: a full tree of a large set
  can be read to the end.
- `PATH_RENAMED` and `PATH_CHANGED` are declared by the core, which also
  announces the device again by itself when the machine's addresses change.
- `tools/count_published.py`: what the device publishes, counted as a client
  sees it. `tools/check_cold_start.sh`: cold starts of Live with the tree
  counted before and after a rebuild. `tools/check_discovery.py`: found by
  name over mDNS, connected, `LISTEN`, one value change.
- `tools/step4_max_auto.py` and `tools/step4/step4.maxpat`: point 4's step 4
  with nobody in Max. A new Max opens the patch, which connects to
  `LiveOSCQuery` by name with `ossia.client`, follows `/tempo` with
  `ossia.remote`, writes 101 then 133 and writes every value it receives to a
  file; the script then sets the tempo from Live's side and checks the file.
  It quits nothing. `tests/test_step4_auto.py`.
- `tests/test_core_internals.py`: every internal of the core this project
  touches, each pinned so that a core update names the work instead of
  breaking inside Live. What the core is asked for so the detours can go:
  `docs/core-requests.md`.

### Changed

- The phase 1 bench's criterion "no freeze and no exception" leaves out a
  WebSocket of the bench's own clients lost without a closing frame (1006),
  and lists it; every other error line still counts (decided 2026-12-21,
  `tests/test_phase1_warnings.py`).

- Live's object model is served under `/live`: `/tempo` is now
  `/live/tempo`, `/tracks/0/...` is `/live/tracks/0/...`. The benches, the
  tools, the Max patch of step 4 and the checks by hand follow.
- A structure change sends one `PATH_CHANGED` per tree, `/live` and the
  schema's.
- Since prism-oscquery 0.5.1, a network error of zeroconf saying an address of
  this machine went away is written to Log.txt as zeroconf's message followed
  by `(an address of this machine went away; announced again on those that
  remain)`, the core's text, in place of the exception's type and text this
  project appended. It was already one line, and still is.
- With prism-oscquery 0.5.3, a WebSocket writer of the device told to close
  sends what is still queued for 0.25 s at most, then drops the rest and
  writes one line to Log.txt saying how many frames it did not send. A request
  this project queues from Live's thread (a value Live holds, a write applied,
  a tree batch) that the server's loop has not run when its thread ends is
  dropped, where it held what it carried until a full collection of Python's
  garbage collector.
- With prism-oscquery 0.6.0:
  - a WebSocket the device closes carries a code and a reason instead of
    1000: 1011 for a client silent 15 s, 1013 for one with more than 65,536
    frames waiting. A client that took any close for a normal end now sees
    1011 or 1013;
  - `<address>?VALUE&FULL_PATH` sent as text on the WebSocket is answered on
    it, from what the device holds, without reading Live; it stores no guid;
  - an HTTP query with several attributes gives every one the node has, not
    the first alone, and its keys are read in any case (`?host_info`). A
    query that asks `VALUE` has Live read the value first wherever `VALUE`
    stands in it;
  - a client's write of a number that is not finite, or beyond 32 bits for an
    int leaf, is refused, and its writer gets the value the device holds;
  - Log.txt says how each WebSocket ended: `WebSocket <address> closed by the
    client: 1000` (`INFO`), or `lost without a closing frame (1006)` (a
    `WARNING`), before `client <address> disconnected`. README,
    Troubleshooting.
- With prism-oscquery 0.6.1, the device answers its HTTP queries and its
  other clients while it answers a client that reads each value again
  behind its `LISTEN`, or reads many frames of one client. On 0.6.0 they
  waited until it was done: seconds in Live on a large set, where the phase
  1 bench's `GET /` got no answer in 5 s (2026-12-11). Outside Live, Live's
  GIL emulated, 31,487 leaves: `GET /` 0.52 to 0.58 s, against 0.41 s on
  0.5.1 and 3.7 to 4.3 s on 0.6.0. `tests/test_core_061.py`.
- The bundled Python client (prism-oscquery 0.6.3), used by the benches and
  `tools/`: it reads each value again behind its `LISTEN`, so it holds the
  value of the moment it listened. Up to 256 leaves it reads them one by one,
  32 at most waiting for their answer at once; past 256, one reading behind
  the last `LISTEN`, then one HTTP reading of the container that holds them
  (with the tree's `ETag` when it is the root). In Live, 2026-12-16, two such
  clients listening to every leaf read them in 1.6 and 2.7 s, against 54.6 s
  with the client of 0.6.1, which made the writes of another client wait
  behind 256 readings: 79 and 100 ms late at the median in the first 4 s,
  against 1,795 ms (`docs/checks/offline.md`, Run so far). Its step's
  timeout counts only the device's silence, not the reading and decoding of
  a large tree, and an announcement of the device on another interface no
  longer restarts an attempt the device answered (0.6.3): on the 64-track
  set in Live, 2026-12-19, 367,421 leaves, it connected at its first attempt
  in 10.6 to 11.6 s, where the clients of 0.6.2 and 0.5.3 timed out at 5 s
  and connected on the late reply in 13.3 to 13.6 s
  (`docs/checks/before-0.1.0.md`, section 2b). It keeps a device that answers its pings late while
  values come; it sends a write equal to the value last received; it refuses
  a value its OSC type cannot carry (`ValueError`, or a write logged and not
  sent).
- A property Live refuses to set is published read-only, so that a client is
  not offered a write Live throws away: `is_showing_chains` where the track
  holds no rack able to show its chains, `name` on the main track. The guard
  is read when the address is published.
- A scene's `tempo` carries the range Live takes, 20 to 999, as the song's
  tempo does. A scene with no tempo of its own still publishes the -1 Live
  reports, and `tempo_enabled` says which.
- A value Live reports is no longer bounded to the leaf's `RANGE`: a `RANGE`
  says what a client may write, and a client's write is bounded to it, but
  what Live reports reaches a client as Live reports it.
- A string Live takes only certain values of carries them as `RANGE` `VALS`
  (`scale_name`), published only when the object model table was built in the
  Live that is running.
- An attribute the device does not know is answered 400, as the proposal says,
  where 0.4.0 answered 204.
- The versions tested are Live 12.4.16 and its Python 3.11.6. The figures of
  phases 1 to 3 in the README were measured in it on prism-oscquery 0.5.3,
  2026-11-21, and not yet again on 0.6.3; those of 0.4.0, in Live 12.4.6,
  stay in `docs/` and say so.

### Fixed

- `tools/step4_max_client.sh` tells to make an `ossia.client` sent
  `connect LiveOSCQuery` and an `ossia.remote /tempo`, and no other `ossia`
  object.
- The README's Max quick start names `ossia.client` with `connect
  LiveOSCQuery` and `ossia.remote`. It named an `ossia.device` set to follow
  the device, which in Max is a device of its own: one named `LiveOSCQuery`
  announces a second device under that name.
- An argument whose class Live qualifies, as Live 12.4.16 writes its
  signatures (`(Device.Device)device`), is read. It was skipped: in the object
  model table built in 12.4.16, 10 functions that take a Live object were
  published as taking nothing (`Track.delete_clip`, `Song.View.select_device`,
  `Clip.clear_envelope`, ...), to be called without the object they need, and
  3 were read as taking a number only and left out for want of a description
  (`Song.move_device`). The table's arguments are read again from its
  signatures.
- `back_to_arranger` stays writable: Live takes a write of 0, which goes back
  to the Arranger playback. It had been reported as a property Live refuses.
- `scale_name`, once published with its names (a table built in the Live that
  is running, as 12.4.16's is), is read as the name Live reports. It was read
  as a number and failed: a change in Live never reached a listening client,
  a client's write had no answer, and the properties bench of phase 2 stopped
  on it. The HTTP reading was not affected.
