A fix release: a preset recall of thousands of values over UDP now arrives
whole, and a recall of the values just read no longer renames the tracks.
macOS, MIT.

## Install, or update from 0.1.0

Download `LiveOSCQuery-0.1.1.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

## Fixed

- A preset recall of thousands of values over UDP lost some of them: on
  0.1.0, about 600 of 4,835 values sent in about 5 s, dropped by the system
  while the device's receive buffer was full. The bundled core,
  prism-oscquery 0.6.4, asks for a receive buffer of 8 MiB, the most macOS
  gives without a setting. In Live, a recall of 4,814 values from the
  OSCQuery Inspector arrived whole, twice.
- A recall renamed the tracks. Live reads a track's automatic name with its
  number or letter (`1-707 Core Kit`, `A-Reverb`), and writing that name back
  made it the track's own name. A write that would give Live the name it
  already holds is no longer passed to Live, at `/live/.../name` and at the
  schema's `/tracks/N/name`.
- Writes that reached Live's side and were neither applied nor refused. A
  write queued for an object Live replaced in place (a Simpler's sample) now
  reaches the new object. A write whose address left Live's tree is refused,
  with its line in Live's log, as Live's own refusals are.

## Changed

- The core is prism-oscquery 0.6.4, the tree of its tag `v0.6.4`
  (`d74f40f`). It changes the server alone.
- `GET` of a container does less work per leaf: the whole tree of a set of
  1,353,546 leaves is read in 9.8 to 10.3 s, where it took 12.2 to 12.7 s.
- The documentation, the tests and the tools are written for a public
  reader. The README's Status says what works, what it is tested on and what
  is not.

## Added

- An SPDX header in each file of the project's own code (MIT, Julien Bayle).
  The copies under `vendor/` and `tests/spec/` keep their own.
- Windows, outside Live: the unit suite and the app against a stand-in for
  Live run on Windows 11 with Python 3.11. Not yet run in Live on Windows.

## Checked

- In Live 12.4.16 on macOS 15.7.7, 2026-12-23: a preset recall from the
  OSCQuery Inspector, 4,814 values, twice. At each recall the device received
  4,814 writes, and each was applied or refused by Live with its line in the
  log; the tempo, a track's mute and its volume came back; no function was
  called ([docs/checks/recall-0.1.1.md](https://github.com/gluon/LiveOSCQuery/blob/v0.1.1/docs/checks/recall-0.1.1.md),
  [docs/acceptance.md](https://github.com/gluon/LiveOSCQuery/blob/v0.1.1/docs/acceptance.md), section 4). Those checks ran on the
  core's tree just before its tag, which differs from the tag by its version
  alone.
- 214 unit tests outside Live, against a stand-in for it.
- Not yet seen in Live: the track names kept through the schema's
  `/tracks/N/name`, fixed after the last recall in Live and proven by its
  test. The return tracks kept their names in Live.

## Known limits

- The whole tree of a very large set takes about 10 s to read. On it,
  a working build of Max's `ossia` package, ossia-prism
  2.1.0+prism.23 with Max 9.2.1, refused a tree of 268.8 MB on 2026-12-21;
  the `ossia` package of Max's Package Manager was not tried on a tree of
  that size.
- A recall much larger than a few thousand values can still fill the UDP
  buffer: send it over the WebSocket, or pace it.
- Windows: not yet run in Live.
- No authentication: anyone on the network can control Live.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.1.1/CHANGELOG.md).
