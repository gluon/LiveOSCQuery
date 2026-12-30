LiveOSCQuery 0.5.1 corrects two defects of 0.5.0, met when a track or a device is
added, moved or deleted while a client connects. In the app, a clip that Live
records into is now red. Update from any version. macOS and Windows, Live 12.1 or
later, MIT.

## Install, or update

Download `LiveOSCQuery-0.5.1.zip` below and follow the README's Install. To
update, quit Live and replace the `LiveOSCQuery` folder in the Remote Scripts
folder with the new one, whole. The settings file lives outside that folder
and is kept.

## Fixed

- **A value could stay wrong for every client** when a track moved while one of them
  was reading the set: `/live/tracks/2/name` kept the name of a deleted track, as
  long as somebody listened to it.
- **The script could stop following the set for a while** when a device was deleted
  while a client was reading it, with `pump failed` and `tick failed` in Live's log.
- In the app, the name of a locator of a few narrow letters, such as "Rise", was
  missing on the ruler of the arrangement.

## Changed

- **In the app, a clip that Live records into is red**, with a dot: you see that you
  are recording, and into which clip.
- The bundled OSCQuery library is prism-oscquery 0.7.3. A Python client made with it
  no longer misses a track added or deleted while it connects.

## Checked

In Live 12.4.16 on macOS, 2026-12-30:

- A track added, then deleted, while a client connects: right 20 times out of 20.
- A track deleted in the middle: the 415 leaves of the one that takes its place, each
  read by its own address, all right.
- A preset recall over UDP, 4,835 values, twice: none lost.
- The red clip, from the start of a take to its end.
- Web pages allowed in `settings.json`, values out of range, four notes added in one
  bundle, LISTEN over UDP on a track that moves.

And 508 unit tests, outside Live.

## Not tried

- 0.5.1 in Live on Windows.

## Known

- `/tracks/N/volume` announces 12 dB at most in the common schema, where Live stops at
  6: a client that asks for more is told 6.

The full list of changes is in
[CHANGELOG.md](https://github.com/gluon/LiveOSCQuery/blob/v0.5.1/CHANGELOG.md).
