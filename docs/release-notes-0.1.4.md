LiveOSCQuery 0.1.4 closes a security flaw of every earlier version, and comes
with the first examples. Update from any version. macOS and Windows, Live 12.1
or later, MIT.

## Install, or update

Download `LiveOSCQuery-0.1.4.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

## Security

A web page served under a domain name made to lead to your computer, on
LiveOSCQuery's port, could read the set over HTTP. It is now refused.

If a native client of yours reaches Live by a domain name of your own, rather
than by its name in the list, an IP address, `localhost` or a `.local` name,
add that name to `allowed_origins` in the settings, as
`"http://studio.example.org"`.

## Examples

In the repository, under
[examples](https://github.com/gluon/LiveOSCQuery/blob/v0.1.4/examples/README.md):

- a mixer in one web page: faders, meters, mute, solo, transport and tempo,
  following what you do in Live;
- a patch for Max, with the `ossia` package: tempo, volume, mute, transport, and
  scenes to launch;
- a fade in Python, with nothing to install.

## Fixed

- In Live 12.0, whose Python is too old for the script, Live's log and status
  bar now say so in one line: `needs Live 12.1 or later`.

## Checked

- In Chromium, outside Live: a page under such a domain name reads the tempo on
  0.1.3 and is refused on 0.1.4; pages of the same computer work as before.
- The web mixer in Live on macOS, with 0.1.3, 2026-12-24: faders followed both
  ways.
- The unit tests, outside Live, and the message for Live 12.0 under Python 3.7.9.

## Known limits

- The whole tree of a very large set takes about 10 s to read. On it,
  a working build of Max's `ossia` package, ossia-prism
  2.1.0+prism.23 with Max 9.2.1, refused a tree of 268.8 MB on 2026-12-21;
  the `ossia` package of Max's Package Manager was not tried on a tree of
  that size.
- No authentication: any native client on the network can control Live, unless
  `network` is `"this machine"`.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.1.4/CHANGELOG.md).
