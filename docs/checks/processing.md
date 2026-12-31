# Processing

`examples/processing/live_score`, run with Processing 4.3 (its own Java 17.0.8)
on Linux, 2026-12-31, against LiveOSCQuery 0.5.1 serving a simulated set that
plays: 8 tracks, 168 parameters, 6 locators, about 800 changes a second.

- [x] Compiles and runs with nothing installed in Processing.
- [x] The set read in 0.6 s; 55 to 60 frames a second.
- [x] From Live: volumes, pans, device parameters, meters, clips that start,
      the position and its locators.
- [x] To Live: a parameter dragged, between `begin_gesture` and `end_gesture`,
      the same value on both sides at the end; a clip launched; a jump to a
      locator; play.
- [x] A track renamed during a drag: the drag goes on. Three tracks deleted, then
      back: the sketch has them 0.2 s later.
- [ ] In Live, on macOS and on Windows: not tried.
- [ ] Live closed, then opened again: not tried.
