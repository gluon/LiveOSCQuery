LiveOSCQuery 0.1.3 runs in Ableton Live on Windows, where earlier versions do
not start. Update if you use Windows, or if you still run 0.1.1 or 0.1.0.
On macOS, nothing changes for a set that works with 0.1.2. macOS and Windows,
Live 12.1 or later, MIT.

## Install, or update

Download `LiveOSCQuery-0.1.3.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

## Fixed

- **Windows.** Live's Python on Windows has no `ctypes`, and the script
  stopped on it: `load: failed`, `No module named 'ctypes'` in Live's log. It
  now reads the computer's addresses another way there.
- A failure of the mDNS announcement no longer stops the server. A line in
  Live's log, `announcement missing: ...`, gives the reason, and clients still
  connect by address and port.

## Changed

- Live 12.1 or later is required, and the README says so. Live 12.0 has an
  older Python, on which the script cannot run.

## Known issue

A web page served under a domain name made to lead to your computer, on
LiveOSCQuery's port, can still read the set over HTTP. It cannot change it: its
WebSocket is refused. This is so in every version up to this one, and the notes
of 0.1.2 were wrong to say that such a page is refused. The next version closes
it.

## Checked

- In Live 12.4.17 on Windows, 2026-12-24: the script loads and serves. From a
  Mac of the same network, it is found by its name, the tempo is read over HTTP
  and written over OSC, and Live follows.
- 243 unit tests outside Live. Those of a Python without `ctypes` fail on 0.1.2.
- Not checked on Windows yet: a value changed in Live received by a client over
  the WebSocket, the settings file, the OSCQuery Inspector.

## Known limits

- The whole tree of a very large set takes about 10 s to read. On it,
  a working build of Max's `ossia` package, ossia-prism
  2.1.0+prism.23 with Max 9.2.1, refused a tree of 268.8 MB on 2026-12-21;
  the `ossia` package of Max's Package Manager was not tried on a tree of
  that size.
- No authentication: any native client on the network can control Live, unless
  `network` is `"this machine"`.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.1.3/CHANGELOG.md).
