LiveOSCQuery 0.5.0: the arrangement. The app shows it, with its locators as
large buttons, and any client can write it, a clip or a whole scene at a time.
Undo now takes back what a client creates or deletes. Update from any version.
macOS and Windows, Live 12.1 or later, MIT.

## Install, or update

Download `LiveOSCQuery-0.5.0.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

A surface made before does not have the new page: in the app, Edit, then add
**Arrangement** from the list, or make a new surface with **All**.

## Added

- **Arrangement**, in the app: touch a locator and Live goes there, on the bar.
  Every track's clips in their colours, the playhead, the loop. A finger slides
  the view, two zoom; a clip that is touched opens in Live and in Steps.
- **Add scenes**: touch a scene, and its clips are copied at the end of the
  arrangement, with a locator of its name. **All, in order** builds the whole
  arrangement from the Session, in one Undo.
- For Max, TouchDesigner, Python and the others: `<track>/arrangement` gives the
  clips of a track in one value, and follows them. Three functions write:
  `<scene>/duplicate_to_arrangement`, `<track>/duplicate_clip_to_arrangement`,
  `<track>/create_audio_clip`
  ([how to use them](https://github.com/gluon/LiveOSCQuery/blob/v0.5.0/README.md)).

## Fixed

Three reports by [ntworm](https://github.com/ntworm), who runs it in Live on
Windows. Thank you.

- **Undo takes back what a client creates or deletes**: a track, a scene, a clip
  or a device. Before, Live recorded nothing of it, and a deletion could not be
  undone ([#1](https://github.com/gluon/LiveOSCQuery/issues/1)).
- **The device is found on a computer with two addresses on one network**: a card
  with two IPv4 addresses on Windows, or Wi-Fi and Ethernet together
  ([#2](https://github.com/gluon/LiveOSCQuery/issues/2)).
- **`settings.json` is read as Windows saves it**: UTF-8 with a byte order mark,
  or UTF-16. In another encoding, the log says so and the defaults are used
  ([#3](https://github.com/gluon/LiveOSCQuery/issues/3)).

And two more:

- The name is announced again when the first try fails, as it can while Live
  opens a set. One network interface that fails, a VPN for example, no longer
  keeps the others out.
- In the app, Steps no longer takes a MIDI clip for an audio clip.

## Checked

In Live 12.4.16 on macOS, 2026-12-28 and 2026-12-29:

- Ten functions that create, delete or duplicate, each taken back by one Undo;
  play, stop, a clip launched and tap tempo add nothing to the undo history.
- A scene copied into the arrangement 60 times, all the scenes 40 times, and 20
  times with a group in the set: clips, locators and position right, and one Undo
  for each, every time.
- With 500 clips and the page Arrangement open while Live plays: 1.8 ms of work a
  tick instead of 0.1, and Live's CPU the same.
- Four starts of Live: found by its name each time, and `myliveset.local` opens
  the app.

And 493 unit tests, outside Live. The last correction, that what the app writes is
sent in the order of the touches, was checked there only.

## Not tried

- 0.5.0 in Live on Windows, the three corrections above included.
- The arrangement moved and zoomed with fingers, in Live.

## Not explained

- One start of Live, with a build made on the way to this version, did not
  announce the device, and gave no reason. It was not seen again. Since then, the
  script tries again and writes the reason in Live's log: if you meet it, please
  open an issue with those lines.

The full list of changes is in
[CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.5.0/CHANGELOG.md).
