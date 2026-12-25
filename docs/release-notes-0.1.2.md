A security fix: LiveOSCQuery 0.1.2 refuses web pages from other origins,
which 0.1.1 answered. Update from 0.1.1 or 0.1.0. macOS, MIT.

## Install, or update

Download `LiveOSCQuery-0.1.2.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

## Security

- Up to 0.1.1 the device answered any web page. While Live ran with
  LiveOSCQuery selected, a page open in a browser, on this computer or on
  another that reaches it, could read the set over HTTP
  (`Access-Control-Allow-Origin: *`) and, over the WebSocket, change values
  and call Live's functions. 0.1.2 looks at the `Origin` header a browser
  sends with a page's requests:
  - no `Origin` (Max, TouchDesigner, the OSCQuery Inspector, a Python
    script): answered as before;
  - a page of this computer (`localhost`, `127.0.0.1`, `[::1]`) or of the
    device's own IP address: answered;
  - an origin listed in the new setting `allowed_origins`: answered;
  - any other origin, `null` included: 403, on HTTP and on the WebSocket,
    with a line `origin refused: <origin>` in Live's log, once a minute per
    origin at most.

  The origin's host is compared, never the `Host` header: a domain name that
  points to 127.0.0.1 is refused.

## Added

- `allowed_origins` in `settings.json`, empty by default: web origins whose
  pages may connect besides this computer's, as `"https://example.org"`.
- `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1) and
  `THIRD-PARTY.md`, the vendored packages with their licenses.

## Fixed

- A container's `DESCRIPTION` follows the Live object's name: a track renamed
  Drums no longer keeps `1-MIDI`, under `/live` and in the schema. The
  clients connected receive the new name as `ATTRIBUTES_CHANGED`. Device
  parameters keep the name they were published with.

## Changed

- `LICENSE` is `LICENSE.md`, the MIT text alone, so that GitHub recognises
  it. The license does not change.

## Checked

- 228 unit tests outside Live. Those of the origin
  ([tests/test_origin.py](https://github.com/gluon/LiveOSCQuery/blob/v0.1.2/tests/test_origin.py))
  and of `DESCRIPTION`
  ([tests/test_description.py](https://github.com/gluon/LiveOSCQuery/blob/v0.1.2/tests/test_description.py))
  fail on 0.1.1: 11 of 13.
- In Live 12.4.16 on macOS 15.7.7, 2026-12-23: the OSCQuery Inspector
  reconnected to 0.1.2 by itself, with no origin refused. A demonstration
  set of eight tracks was built on a new set through OSCQuery writes alone,
  97 values written and read back, and a renamed track's `DESCRIPTION`
  followed its name.
- Not checked: a real web page in a browser (the tests send the `Origin`
  header a browser sends); Windows in Live; the cost of the name listeners
  on a very large set.

## Known limits

- The whole tree of a very large set takes about 10 s to read. On it,
  a working build of Max's `ossia` package, ossia-prism
  2.1.0+prism.23 with Max 9.2.1, refused a tree of 268.8 MB on 2026-12-21;
  the `ossia` package of Max's Package Manager was not tried on a tree of
  that size.
- A recall much larger than a few thousand values can still fill the UDP
  buffer: send it over the WebSocket, or pace it.
- Windows: not yet run in Live.
- No authentication: any native client on the network can control Live,
  unless `network` is `"this machine"`.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.1.2/CHANGELOG.md).
