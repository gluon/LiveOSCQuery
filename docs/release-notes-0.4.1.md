# LiveOSCQuery 0.4.1

Type `myliveset.local` in a browser, on the computer that runs Live or on a
phone or a tablet of the same network, and the app opens.

## Added

- **`myliveset.local`**: a name announced on the network, and port 80, which
  answers only the way to the app.
- If another computer has the name, this one is `myliveset-2.local`. If another
  program holds port 80, the port is typed too: `myliveset.local:7120/app/`.
- `"short_name"` in the settings changes the name, and `""` turns it off, port 80
  included.

## Checked

- In Live on macOS, 2026-12-28, from the same computer: the name is found and
  leads to the app's address, comes back when the script is chosen again, and
  port 80 is free once Live is closed.
- 459 unit tests, outside Live.

## Not tried

- The short name from a phone, a tablet or another computer, and with Live on
  Windows.

## Known limits

- Some phones and networks do not find names in `.local`. The button **Phone /
  Tablet** of the app gives the addresses by number, each with its QR code.
- No authentication: any device on the network can control Live, the app
  included, unless `network` is `"this machine"`.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.4.1/CHANGELOG.md).
