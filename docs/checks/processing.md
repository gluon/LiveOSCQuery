# Processing

`examples/processing/live_board`, run with Processing 4.3 (its own Java 17.0.8)
on Linux, 2026-12-31, against LiveOSCQuery 0.5.1 serving a simulated set that
plays: 8 tracks, 6 scenes, an arrangement of 256 beats, 6 locators.

- [x] Compiles and runs with nothing installed in Processing, at 60 frames a second.
- [x] The set read in 0.5 to 0.9 s.
- [x] The song: a click goes to that beat, a name to its locator.
- [x] A clip launched, seen to wait then to play, and stopped.
- [x] A fader dragged, between `begin_gesture` and `end_gesture`: the same value
      on both sides at the end.
- [x] Mute, solo, stop, play.
- [x] A track renamed; three tracks deleted, then back: followed.
- [x] The device closed, then opened: the sketch says so, and connects again.
- [x] In Live, on macOS, 2027-01-01, by hand, on a set of six tracks: the names,
      colours and clips, the clip that plays and how far it is, the volumes in dB,
      the tempo and the position, as Live shows them. Its arrangement was empty.
- [ ] On Windows: not tried.
