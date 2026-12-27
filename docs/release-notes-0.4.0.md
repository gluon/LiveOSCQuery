LiveOSCQuery 0.4.0: what one client moves reaches the others about 50 times a
second, where 0.3.0 sent them 2 to 6 values. The app gains a macro and an XY
pad, and TouchDesigner a component of its own. Update from any version.
macOS and Windows, Live 12.1 or later, MIT.

## Install, or update

Download `LiveOSCQuery-0.4.0.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

## Fixed

- While a client moved a parameter, the other clients received only 2 to 6
  values a second. They now receive each value Live holds: 50 to 56 a second
  when a client writes 60, measured in Live
  ([docs/checks/fader.md](https://github.com/gluon/LiveOSCQuery/blob/v0.4.0/docs/checks/fader.md)).
  The WebSocket client that writes still receives none of its own values, so
  its fader does not go back. A client that writes and listens over plain UDP
  receives its own values too, as before, and more of them.
- A client that wrote a volume in dB received some of its own values: Live's
  rounding was taken for a bound.

## Added

- **Macro**, in the app: one control that moves several, each over its own part
  of its range, in either direction.
- **XY pad**, in the app: one finger on two axes, each of which moves one address
  or several.
- In the app, the name of a track selects it in Live, in Clips and in the Mixer,
  and the tempo is dragged or typed in the bar.
- **Open the app.html**, in the folder, opens the app with a double click, and
  Live's status bar gives its address when the script starts.
- **TouchDesigner**: one file builds a component from TouchDesigner's own OSC
  operators. Live's values come out as CHOP channels, and channels go in to move
  Live. Nothing goes in the set
  ([how to use it](https://github.com/gluon/LiveOSCQuery/blob/v0.4.0/examples/README.md#ableton-live-in-touchdesigner)).
  In the repository, not in the archive.
- [Coming from TDAbleton](https://github.com/gluon/LiveOSCQuery/blob/v0.4.0/docs/coming-from-tdableton.md):
  its components beside LiveOSCQuery's addresses, and what it does that this
  does not.

## Changed

- In the app, a page is there at once: the others are drawn ahead, and listen to
  nothing while they are not shown.
- **Edit a clip**, that was Open, says what it waits for, and goes to Steps.
- The button **Phone / Tablet**, that was Tablet, shows one QR code and three
  steps.
- On a phone held upright, the tempo, Undo and Play are in sight.
- In the app, a cross deletes a control, a page or a surface.
- An app installed on an iPhone or an iPad (`capacitor://localhost`) is
  answered. No page in a browser can have that origin.

## Checked

- In Live 12.4.16 on macOS, 2026-12-27: the delay and the rate of a move, seen
  by the client that writes, by a WebSocket listener and by a UDP one.
- The TouchDesigner component in 2022.35280 and 2025.33230 on macOS
  ([the list](https://github.com/gluon/LiveOSCQuery/blob/v0.4.0/docs/checks/touchdesigner.md)).
- Chataigne 1.10.4, ossia score 3.9.1 and VDMX5 1.0.14 with 0.3.0: what each
  does and does not do is in the README, Tested versions.
- 449 unit tests, outside Live.

## Not tried

- The macro and the XY pad in Live: on a simulated set only.
- The names that select a track, the tempo in the bar and the pages drawn ahead,
  in Live: on a simulated set only.
- 0.4.0 in Live on Windows, and TouchDesigner on Windows or from another
  machine than Live's.
- The app on a tablet for 30 minutes without a break.

## Known limits

- No authentication: any device on the network can control Live, the app
  included, unless `network` is `"this machine"`.
- A surface with an XY pad, opened and changed with the app of 0.3.0, loses its
  axes.

The full list of changes is in [CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.4.0/CHANGELOG.md).
