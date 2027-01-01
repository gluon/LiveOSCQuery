LiveOSCQuery 0.5.2 comes with a component for TouchDesigner: choose any value of your
set by its name, it is a channel, both ways, with nothing to add in the set. It takes
the new version of its OSCQuery library, and corrects a value lost for the other
clients when a track moved at the same moment. Update from any version. macOS and Windows, Live 12.1 or later, MIT.

## Install, or update

Download `LiveOSCQuery-0.5.2.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

## Added

- **TouchDesigner: what you choose in Live, as channels**
  ([live_channels.py](https://github.com/gluon/LiveOSCQuery/blob/v0.5.2/examples/README.md#what-you-choose-in-live-as-channels-in-touchdesigner)):
  one file to drop in a network. Type a few letters of a name, press Enter, and the
  value is a CHOP channel. Drop a CHOP on its parameter, and Live moves. No device in
  the set, nothing to map, and only the values you chose are sent.
- **TouchDesigner: the whole set in one picture**
  ([live_on_screen.py](https://github.com/gluon/LiveOSCQuery/blob/v0.5.2/examples/README.md#everything-live-tells-on-a-touchdesigner-screen)),
  each track, its clips and each of its values, and what moves.
- **Processing: a board**
  ([live_board](https://github.com/gluon/LiveOSCQuery/blob/v0.5.2/examples/README.md#a-board-in-processing)):
  the song, the clips and the faders, and a connection to copy into your sketch.

The examples are in the repository, not in the archive below. If you took one of them
before this release, take it again: a value that moved while the example was reading
the set could stay at the one before.

## Fixed

- **A value that a client wrote could be lost for the others** when its track, or
  another object of a list, moved at the same moment: their fader kept the value
  before it. It now reaches them at the new address.

## Changed

- The bundled OSCQuery library is prism-oscquery 0.8.0. A Python client made with it
  that listens to everything no longer asks for Live's functions, which have no value
  to send.
- What changes together is sent in the order it changed.
- The README is short; the rest has its own pages in `docs/`, in the archive too.

## Checked

In Live 12.4.16 on macOS, 2027-01-01:

- A preset recall over UDP, about 4,850 values, nine times: none lost. From the
  first message to the last value applied, 4.9 to 5.0 s for messages sent one a
  millisecond, where 0.5.1 takes 4.9 s, the same day on the same computer.
- Three values written by a client in one bundle reach another in one bundle, in the
  order written.
- 24 values each written just before their track moved: another client received
  them all.

- The two TouchDesigner components and the Processing board, by hand, on the same Mac.
  TouchDesigner 2022.35280, Processing 4.

The test suite passes on macOS, and on Linux.

## Not tried

- 0.5.2 in Live on Windows, and the TouchDesigner components there.
- The loss itself in Live: 0.5.1 did not show it in 56 tries. It takes a write and a
  move in the same tick, which the tests make outside Live.

## Known

- `/tracks/N/volume` announces 12 dB at most in the common schema, where Live stops at
  6: a client that asks for more is told 6.

The full list of changes is in
[CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.5.2/CHANGELOG.md).
