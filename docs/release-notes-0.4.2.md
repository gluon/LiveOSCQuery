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

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.4.2/CHANGELOG.md).
