# A track's identity across sessions: facts and options

Decided on 2026-11-26 by Julien Bayle: **option A, with the read-only leaf**
(`/tracks/<n>/guid_from_file`, `docs/decisions.md`). B is rejected. C only if
A proves not enough in use. This note keeps the facts and the options as
they were weighed.

## What LiveOSCQuery did when this was written

`/tracks/<n>/guid` is stored on the track with `Track.set_data`
(`liveoscquery.guid`) the first time a client reads that address by itself, with `GET ?VALUE` or a
`GET` of the node, whose JSON carries the value (`app/schema.py`,
`Guids.ensure`; the second seen on 2026-12-21). Nothing else stores it:
not loading a set, not reading the tree, not a `LISTEN`.

## What Live did

Live 12.4.16, macOS 15.7.7, 2026-11-25. The run is `tools/offline_auto.py`
at commit c97372d, with copies of the phase 3 base set. Its file is
`bench/out/offline-auto-20261125-164715/result.json`. That file was rebuilt
from the run's printed lines, as its `written_by` field says.

| Check | The set before Cmd-S | Cmd-S wrote the file (mtime) | Guid before → after reopen | Result |
| :- | :- | :- | :- | :- |
| SAVE.1 | a guid stored, nothing else changed | no (17:43:59 → 17:43:59) | `281dc27f…` → none | FAIL |
| SAVE.2 | a guid stored, then track 2 renamed through OSCQuery (`/tracks/2/name`) | no (17:43:59 → 17:43:59) | `caf8eeda…` → none | FAIL |
| D.3 | track 1 duplicated through OSCQuery | yes (17:43:59 → 17:08:16) | `fe45f565…`, `5ea1a1a2…` → both the same | PASS |

What these show:

- A guid stored with `Track.set_data` is saved with the set and read again
  at reopening when Live writes the file (D.3).
- Live does not count a `set_data` as a change: after SAVE.1, Cmd-S wrote
  nothing, and the guid was gone at reopening.
- Live did not count a rename made through the API either: in SAVE.2, Cmd-S
  wrote nothing, and both the rename and the guid were gone at reopening.
  Track 2 read "2-707 Core Kit" again.
- Live does count a duplicate made through the API. It also copies the stored
  guid with the track, and LiveOSCQuery gives the copy a new one when that
  copy's guid is read (D.3).
- Reading the whole tree and listening to its 31,483 leaves stored no guid,
  and no save dialog appeared (D.1).

What these do not show:

- **Cmd-S was a keystroke sent to Live.** D.3 shows that the same keystroke
  saves a set Live counts as changed. SAVE.1 and SAVE.2 cannot tell "nothing
  to save" from "a keystroke that went elsewhere". The unchanged mtime is the
  only proof. On 2026-12-20 (0.6.3) macOS refused the keystroke and Julien
  Bayle pressed Cmd-S by hand in Live's window each time: SAVE.1 and SAVE.2
  wrote nothing again, and D.3, the same gesture on the same set after the
  duplicate, wrote it ([checks/offline.md](checks/offline.md), Run so far).
  The same result in every run since 2026-11-25, by keystroke and by hand:
  Live does not count a rename through the API. Not seen directly: whether
  Live marks the set as changed after such a rename.
- **"Live did not ask to save on close" proves little.** Each set was closed
  by opening another one with `open -a`, and Live showed no save dialog in any
  of these runs. No run closed a set that Live counted as changed and still
  unsaved, so it is unknown whether `open -a` ever shows that dialog.
- **Which changes Live counts** is known for two only: a rename through the
  API (not counted) and a duplicate through the API (counted). A change made
  by hand, a value written through the API (volume, device on), and a device
  added are not measured.

## Options

### A. Keep `Track.set_data` as it is, and say when the guid lasts

Here the guid lasts across sessions only if the set is saved later after a
change that Live counts. A client could be told where its guid came from,
for example by a read-only leaf beside it: read from the set at load, or
stored in this session. That leaf would not be part of schema 1.0.0.

- **Cost:** no code, or one leaf. A set that is opened, used and closed
  without a counted change gets a new guid in every session, and a binding
  made on the old one breaks silently. A client cannot rely on the guid
  alone.
- **To prove in Live:** which changes Live counts, by hand and through the
  API: a fader moved by hand, a volume written through OSCQuery, a device
  added, a clip launched. Then, for each, that Cmd-S writes the file and the
  guid is the same at reopening, as in D.3.

### B. Make Live count the guid as a change

Store the guid inside an undo step (`Song.begin_undo_step` and
`Song.end_undo_step`, both in `app/lom_table.json`), or together with
another change that Live counts.

- **Cost:** it reverses the reason of the 2026-11-25 row in
  `docs/decisions.md`. The first `GET` of a guid would make Live treat a set
  nobody changed as changed, so Live would ask to save it and the user's undo
  history would gain a step they did not make. Cmd-Z might remove the guid.
  It changes LiveOSCQuery's behaviour, which has not been done.
- **To prove in Live:**
  - that a `set_data` inside an undo step marks the set as changed at all
    (not known);
  - that Cmd-S then writes the file and the guid is the same at reopening;
  - what Cmd-Z does to the guid;
  - whether Live asks to save on quit, and whether `open -a` shows that
    dialog.

### C. Keep the guids outside the set

Keep them in a file in `~/Library/Application Support/LiveOSCQuery/`, beside
`settings.json`. The file is keyed by the set's `Song.file_path`, which is in
the table of 12.4.16. In it, each track is matched to its guid by what Live
saves for it anyway: name, kind (audio, MIDI, group), position, group parent.

- **Cost:** the most code of the three. Nothing is written into the set, so
  Live never sees a change.
  - A set that is moved, renamed, saved under another name or opened on
    another machine loses its guids.
  - A new set that has never been saved has no path.
  - A track renamed and moved between two sessions may no longer be matched.
  - Two tracks with the same name and kind are told apart only by position.
- **To prove in Live:**
  - what `Song.file_path` reads for a saved set, a set never saved, and after
    Save As;
  - whether a listener on it reports the change;
  - that it reads the same path at reopening;
  - that the matching finds every track of the base set and the large set
    again after save and reopen.

A and C can be combined: the guid from the set when Live saved it, and the
outside file when it did not.
