# LiveOSCQuery 0.4.1

Type `myliveset.local` in a browser, on the computer that runs Live or on a
phone or a tablet of the same network, and the app opens.

## Added

- **`myliveset.local`**: a name announced on the network, and port 80, which
  answers only the way to the app.
- If another computer has the name, this one is `myliveset-2.local`. If another
  program holds port 80, the port is typed too: `myliveset.local:7120/app/`.
- [Several Lives on one network](https://github.com/gluon/LiveOSCQuery/blob/v0.4.1/README.md#several-lives-on-one-network):
  how to give each its own name.
- `"short_name"` in the settings changes the name, and `""` turns it off, port 80
  included.

## Checked

- In Live on macOS, 2026-12-28: the name opens the app, from the same computer
  and from a phone, comes back when the script is chosen again, and
  port 80 is free once Live is closed.
- 459 unit tests, outside Live.

## Not tried

- The short name with Live on Windows, and with two computers on one network.

## Known limits

- Some phones and networks do not find names in `.local`. The button **Phone /
  Tablet** of the app gives the addresses by number, each with its QR code.
- No authentication: any device on the network can control Live, the app
  included, unless `network` is `"this machine"`.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.4.1/CHANGELOG.md).
