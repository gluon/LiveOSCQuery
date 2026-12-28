# LiveOSCQuery 0.4.2

Three corrections, from three reports by [ntworm](https://github.com/ntworm),
who runs it in Live on Windows. Thank you.

## Fixed

- **Undo takes back what a client creates or deletes.** A track, a scene, a clip
  or a device created, deleted or duplicated by a client is now one Undo in
  Live. Before, Live recorded nothing of it, and a deletion could not be undone
  ([#1](https://github.com/gluon/LiveOSCQuery/issues/1)).
- **The device is found on a computer with two addresses on one network**: a card
  with two IPv4 addresses on Windows, or Wi-Fi and Ethernet together
  ([#2](https://github.com/gluon/LiveOSCQuery/issues/2)).
- **The name is announced again when the first try fails**, as it can while Live
  opens a set. One network interface that fails, a VPN for example, no longer
  keeps the others out.
- **`settings.json` is read as Windows saves it**: UTF-8 with a byte order mark,
  or UTF-16. In another encoding, the log says so and the defaults are used
  ([#3](https://github.com/gluon/LiveOSCQuery/issues/3)).

## Checked

- In Live on macOS, 2026-12-28: a track, a scene, a clip and a device created,
  deleted or duplicated by a client, ten functions in all, each taken back by one
  Undo; play, stop, a clip launched and tap tempo add nothing to the undo history.
- Four starts of Live on macOS: found by its name each time, and
  `myliveset.local` opens the app.
- 469 unit tests, outside Live.

## Not explained

- One start of Live, with a build made on the way to this version, did not
  announce the device, and gave no reason. It was not seen again. Since then, the
  script tries again and writes the reason in Live's log: if you meet it, please
  open an issue with those lines.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.4.2/CHANGELOG.md).
