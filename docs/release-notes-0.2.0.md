LiveOSCQuery 0.2.0 lets a plain OSC client, Max with its own objects for one,
hear Live, and opens a MIDI clip's notes, the selection and a parameter's text.
Update from any version. macOS and Windows, Live 12.1 or later, MIT.

## Install, or update

Download `LiveOSCQuery-0.2.0.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

## Added

- LISTEN over UDP: send `/oscquery/listen <address> <port>` to the OSC port,
  and the value comes back at once, then at each change, as OSC to that port.
  A subscription lasts 60 s unless sent again; `/oscquery/ignore` ends it.
- A MIDI clip's notes: `<clip>/notes`, a JSON document, read over HTTP and
  written whole, in one undo step of Live. A document Live refuses leaves the
  clip as it was. `<clip>/add_note` adds one note.
- The selection as addresses: `/live/view/selected_track` holds
  `/live/tracks/3`, and the same for the selected scene, the clip shown, a
  track's selected device and more. Write an address to select.
- A parameter's text: `<parameter>/value_text` is the value as Live shows it,
  `1.20 kHz`; `<parameter>/value_items` names the values of a parameter
  that has a list of them.
- A function that takes a Live object takes its address:
  `/live/view/select_device /live/tracks/2/devices/0`. A function takes its
  optional arguments: `fire f 4` records 4 beats into an empty slot.
- `docs/coming-from-abletonosc.md`, in the repository: AbletonOSC's addresses
  beside LiveOSCQuery's.

## Examples

In the repository, under
[examples](https://github.com/gluon/LiveOSCQuery/blob/v0.2.0/examples/README.md),
three patches for Max with its own objects, nothing to install:

- a mixer: tempo, volume and mute of four tracks, transport, scenes;
- eight dials on the device selected in Live, with the names of its parameters
  and the text Live shows;
- the notes of the clip shown in Live, transposed, reversed or replaced, one
  Undo in Live taking each change back.

## Changed

- Two calls of one function close together are two calls: four `add_note` in
  one bundle add four notes.

## Checked

- In Live 12.4.16 on macOS, 2026-12-25, on a new set: each change above, as
  [docs/checks/0.2.0.md](https://github.com/gluon/LiveOSCQuery/blob/v0.2.0/docs/checks/0.2.0.md)
  describes it; notes written back unchanged and one Undo bringing them back.
- The three patches in Max 9.2.1 with Live, each in both directions, Max's
  console without an error; a mute changed in Live reaches the patch.
- The whole tree of an everyday set (16 tracks, 49 devices, 64 clips) read in
  0.48 to 0.60 s.
- In Live 12.4.17 on Windows, 2026-12-25: the script loads and serves, LISTEN
  over UDP answers and follows, and the writes over UDP still arrive after a
  client that listened closed.
- The unit tests, outside Live.

## Known limits

- In Live on Windows, only LISTEN over UDP was tried among the changes above:
  not a clip's notes, the selection, a parameter's text nor a function given a
  Live object.
- A stream of writes to one parameter is undone in several steps: 50 writes in
  2 s took 7 to 11 Undos to take back, and 5 to 11 between `begin_gesture` and
  `end_gesture`.
- Over UDP, one message holds 9,216 bytes from macOS: a clip of more than
  about 58 notes is read over HTTP and written over the WebSocket.
- The whole tree of a very large set takes about 10 s to read. On it,
  a work build of the ossia package, with Max 9.2.1, refused a tree of
  268.8 MB on 2026-12-21; the `ossia` package of Max's Package Manager was not
  tried on a tree of that size.
- No authentication: any native client on the network can control Live, unless
  `network` is `"this machine"`.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.2.0/CHANGELOG.md).
