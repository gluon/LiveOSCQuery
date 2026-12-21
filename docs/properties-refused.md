# Properties published as writable that Live refuses

What the traces of 2026-11-16 measured, what Live's own API says about each,
and what is still to decide. Source: two traces of 2026-11-16, kept outside this repository, one of the
whole tree on Live's default set and one on a set with a drum rack on track 1.
Live's API as introspected in `app/lom_table.json` (built in Live 12.4.6).

A write in those traces is one value per address, then a read 2 s later;
"refused" means Live held its old value.

## Measured

| Address | before | written | after | Live's API says |
| :- | :- | :- | :- | :- |
| `/tracks/*/is_showing_chains`, `/master_track/…`, `/return_tracks/*/…` | false | true | false | `set=True`, and `can_show_chains` (read-only): "True, if this Track contains a rack instrument device that is capable of showing its chains" |
| `/master_track/name` | "Main" | "LOSCQ" | "Main" | `Track.name` `set=True`; no flag says a track cannot be renamed |
| `/scale_name` | "Major" | "LOSCQ" | "Major" | `set=True`, and the docstring lists the 35 names that can be saved with a set |
| `/back_to_arranger`, `/tracks/*/back_to_arranger`, `/master_track/…`, `/return_tracks/*/…` | false | true | false | `set=True`. Track: "Setting a value 0 will go back to the Arranger playback"; Song: "Get/Set if triggering a Clip in the Session, disabled the playback of Clips in the Arranger" |
| `/scenes/*/tempo` | -1.0 | -0.75 | -1.0 | `set=True`, `observe=True`: "Returns -1 if the scene has no tempo property" |
| `/scenes/*/tempo_enabled` | false | true | false | `set=True`, `observe=True`: "When disabled, the scene will use the song's tempo, and the tempo value returned will be -1" |
| `/tracks/2/arm`, `/tracks/3/arm` | false | true | false | `set=True`, and `can_be_armed` (read-only): "Not all tracks can be armed" |

## What the measurement settles

- **`can_show_chains` is the guard of `is_showing_chains`.** Both cases are
  measured: in the default set it is false on every track and the master, and
  every write of `is_showing_chains` was refused; in the point 9 base set
  `/tracks/1/can_show_chains` is true, the track holding the drum rack. Live's
  log says it in words: `write /master_track/is_showing_chains True failed:
  RuntimeError('Track Instrument does not have any chains')`.
- **`arm` is not guarded by `can_be_armed` here.** `can_be_armed` is true on
  tracks 0 to 3, yet only tracks 2 and 3 refused the write; tracks 0 and 1
  took it. So the refusal has another cause, not named: Live may arm one track
  at a time, or the bench's batch of 40 writes may have armed and disarmed in
  turn. `arm` is absent from `/master_track` and `/return_tracks/*` already,
  where reading it raises. **Not proven, not to be changed on this evidence.**
- **`scenes/*/tempo` reported nothing back because nothing changed**, not
  because it has no listener: `Scene.tempo` is `observe=True`, and the bench
  counted those 8 addresses among the observable ones it checked
  (`observable_checked` 380, `reported_back_observable` 372). The write it
  tried, -0.75, is not a tempo Live accepts. So what is missing is the range,
  not a listener.

## Decided and done, 2026-11-17

Arbitrated by Julien Bayle: the recommended option of each, `arm` left as it
is. Tests in `tests/test_refused.py`, each one shown to fail when its fix is
broken.

| Property | Decided | What it does |
| :- | :- | :- |
| `is_showing_chains` | guard on `can_show_chains` | published read-only where Live holds no rack that can show its chains; writable where it does |
| `/master_track/name` | read-only there only | every other track stays renameable |
| `back_to_arranger` | 1A, stays writable | Live's own doc: writing 0 goes back to the Arranger playback; only `true` is meaningless, and Live refusing it is its semantics |
| `/scenes/*/tempo` | 3A, `RANGE` 20 to 999 | the range Live takes, as for the song's tempo. Disabling stays `tempo_enabled = false`, and a disabled scene still publishes the -1 Live reports |
| `scale_name` | 2A, the names as its `RANGE`, dormant | published as a leaf whose `RANGE` carries `VALS` **only when `app/lom_table.json` was built in the Live that is running**. The table is from 12.4.6, Live is 12.4.7, so today it stays a plain string; it becomes a menu by itself once the table is rebuilt. Since the table was rebuilt in 12.4.16 (2026-11-19), it is a menu there, read as the name Live reports since `0ad753e` |
| `arm` | left as it is | the cause of its refusal is not named: `can_be_armed` is true on the tracks that refused it |

Two things the fixes carry with them:

- **A value Live reports is no longer bounded to the leaf's `RANGE`.**
  `Shape.coerce` typed and clamped; it now only types. A `RANGE` says what a
  client may write, and the core bounds a client's write to it, but a value
  Live reports has to reach a client as Live reports it: a disabled scene
  reads -1 where the range is 20 to 999, and clamping published 20, a tempo
  the scene does not have.
- **A guard is read when the property is published.** `can_show_chains` is
  read-only and not observable, so a track that gains a rack keeps a
  read-only `is_showing_chains` until its subtree is published again. Live
  gives nothing to watch for it.

## What was decided from (kept for the record)

Three of the four properties the brief asks to stop publishing as writable are
writable in Live, under a constraint. Making them read-only would remove real
control, so each is a choice rather than a correction.

### 1. `back_to_arranger`

- **1A, keep it writable (recommended).** Live's own doc: writing 0 goes back
  to Arranger playback, on a track and on grouped tracks. Writing true is
  meaningless, and Live refusing it is its semantics, not a defect. Listed as
  a property whose only accepted value is false.
- 1B, publish it as a function (ACCESS 2, no VALUE), "go back to the
  Arranger": closer to what it does, but it loses the value, which Live
  documents as an indicator ("Indicates if it's possible to go back").
- 1C, read-only, as the brief asks: the control goes.

### 2. `scale_name`

- **2A, publish it with its 35 values (recommended).** A leaf whose `RANGE`
  carries `VALS`, the names from Live's docstring, which the core already
  serves (its Menu kind). A client then sees what it may write, and an invalid
  name cannot be sent.
- 2B, read-only, as the brief asks: choosing a scale over OSCQuery goes.
- 2C, leave it a free string: today's behaviour, where any name is accepted
  and silently refused.

The names come from a docstring introspected in Live 12.4.6. Before 2A is
published the table has to be rebuilt in 12.4.7 (`app/introspect.py`, inside
Live) in case the list moved.

### 3. `/scenes/*/tempo`

Live reports -1 when the scene has no tempo, and `tempo_enabled` is the bool
that turns it on.

- **3A, `RANGE` 20 to 999, `CLIPMODE` both (recommended).** The same range as
  the song's tempo, which Live refuses outside. Disabling stays
  `tempo_enabled = false`. A disabled scene still reads -1, which is outside
  the published range: that is what Live reports, and it is listed.
- 3B, `RANGE` -1 to 999: the extremes Live accepts, with a hole, since
  anything between -1 and 20 is refused.
- 3C, no range: today's behaviour, which let the bench write -0.75.

### 4. `/master_track/name`

No API flag says a track cannot be renamed; the master track simply refuses.
The guard is the object's role, which this project knows, since the master
track is published at `/master_track`. Read-only there, writable on every
other track. No alternative worth listing unless the rename is wanted as a
function.

## A mechanism to change first, for 3A

`app/lom.py` keeps one ranged property per node (`ranged`, a single tuple
checked by name in `_batch`). Song has one, `tempo`, and DeviceParameter one,
`value`, so it holds today. Scene adds one, `tempo`, which still fits. A
second range on a class already holding one, for instance `Song.root_note`
("a number between 0 and 11"), needs `ranged` to become a mapping first.
