LiveOSCQuery 0.3.0 serves an app for a tablet or a phone: clips, steps, mixer
and device, on pages you arrange, kept in the set. Update from any version.
macOS and Windows, Live 12.1 or later, MIT.

## Install, or update

Download `LiveOSCQuery-0.3.0.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

## The app

Open `http://localhost:7120/app/` on the computer that runs Live, or, on a
tablet or a phone of the same network, one of the addresses that
`http://localhost:7120/app/tablet` lists with their QR codes: the device's
`.local` name first, then this computer's addresses on the local network.
Nothing to install on the tablet.

- A surface of blocks to place and size: the clips and scenes, the steps of
  the MIDI clip open in Live, the mixer, the device selected in Live, and any
  parameter of the set, as a dial, a fader, a switch, a list or a button.
  Several pages, several surfaces, multitouch.
- The surfaces are kept in the set, at `/live/surfaces`: a surface made on
  the computer is on the tablet that opens the same set, and a change on one
  is on the others at once.
- Live does not count a change of surface alone as a change of the set: it
  closes the set without a question, and Cmd-S writes nothing. So each
  browser also keeps a copy of the last surface it showed for the file of a
  set, and brings it back when the set comes back without it, saying so.
- The app is a fixed list of files read into memory when the script starts.
  Every answer carries a `Content-Security-Policy` that allows its own files
  only, and a name read from the set is shown as text. `"app": false` in
  `settings.json` turns it off; with `"network": "this machine"` no tablet
  reaches it.

## Added

- `/live/scale_intervals` and a clip's `scale_intervals`: the scale chosen in
  Live, as half steps, followed. The steps block and
  `examples/python/mutate_clip.py` draw in that scale.
- `HOST_INFO` carries the version of the script, `LIVEOSCQUERY_VERSION`.
- On the WebSocket, the descriptions of hundreds of tracks and devices are
  read at once.
- In the repository, not in the archive: `web/oscquery.js`, an OSCQuery
  client for browsers in one file, and new examples under
  [examples](https://github.com/gluon/LiveOSCQuery/blob/v0.3.0/examples/README.md):
  web pages for the device, the clips and the mixer, and a Python script that
  writes a pattern in a clip and changes it while it plays.

## Changed

- A gesture on a parameter is one Undo in Live: what is written between
  `begin_gesture` and `end_gesture` is taken back at once.
- A page opened by the device's `.local` name is answered. The `Host` header
  is checked before the origin, so a page under a foreign name is still
  refused.

## Fixed

- While the script started, a client that came before the first tree found no
  address, and its first value never came. The device now answers 503 with
  `Retry-After: 1` until then.
- On Windows, a value sent over UDP after several clients had closed at once
  could be lost.

## Checked

- In Live 12.4.16 on macOS, 2026-12-26 and 2026-12-27: the app on the
  computer and on two phones, an Android one and an iPhone. Two clips
  launched with two fingers, two dials moved at once, notes drawn in the
  steps block, the app back after the phone's screen was locked.
- The scale chosen in Live, followed by the steps block on a MIDI clip with no
  Drum Rack.
- A surface changed alone, the set closed without saving and opened again:
  the browser's copy came back, and the page said so. A surface changed with
  the tempo, then Cmd-S: the set opened again with no browser open gave that
  surface back.
- Three browser tabs loading the app at once while a clip played: Live's CPU
  from 7.5 % to 7.8 % on average, Live's tick at 1.7 ms (95th percentile).
- The unit tests, outside Live.

## Not tried

- The app on a tablet for 30 minutes without a break.
- The app in Live on Windows, and the other changes of 0.3.0 there, the fix
  of the values sent over UDP included.

## Known limits

- No authentication: any device on the network can control Live, the app
  included, unless `network` is `"this machine"`.
- A surface changed alone is kept in the file only if the set is saved after
  a change Live counts; until then, the copy of the browser that showed it
  brings it back.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.3.0/CHANGELOG.md).
