# The common schema against the DAW servers' schema

[schema.md](../schema.md) says LiveOSCQuery serves at its root the schema of
the DAW servers, version 1.0.0, and lists where it departs from it. This
check compares the two: what LiveOSCQuery serves, against the schema and the
checker of the DAW servers' own repository.

## Method

- The other side: prism-daw-oscquery, tag `reaper/v1.2.1` (commit `07d736e`,
  REAPER's server 1.2.1), its `schema/schema.json` (version 1.0.0) and
  `schema/README.md`, and its checker, `bench/common/schema_check.py`, the
  one its benches run on every tree REAPER's server serves. Run again
  against its branch `prism/schema-daw-subtree` (commit `f9fec61`, schema
  1.1.0, not merged), whose checker skips a DAW's own subtree at the root
  (`daw_subtrees`: `live`, `reaper`).
- This side: `tools/schema_vs_daw.py`. It serves the tree from the fake set of
  `tests/test_schema.py` (two tracks, each with a send and an EQ Eight, and a
  main track) through `app/server.py`'s `LiveServer`, takes `/live` out
  unless the schema lists it in `daw_subtrees`, and runs the checker,
  three times: every guid stored, no guid
  stored yet, and the setting `track_guid` off. Nothing is opened: no port,
  no network.
- Run on 2026-12-20, branch `void/spec-frames`, on a development machine
  (Linux, Python 3.12.3), not in Live.
- What the checker checks: every node is a container or a leaf of the
  schema; indices count from 1 without gaps; no empty container; each leaf
  has the `TYPE`, `ACCESS`, `RANGE`, `UNIT` and `DESCRIPTION` of the schema
  and a `VALUE`; no attribute outside the OSCQuery proposal. What it does not
  check: that a leaf of the schema is served at all, what a value means,
  structure changes, `HOST_INFO`.

```
.venv/bin/python tools/schema_vs_daw.py ~/path/to/prism-daw-oscquery reaper/v1.2.1
.venv/bin/python tools/schema_vs_daw.py ~/path/to/prism-daw-oscquery f9fec61
```

## Result

| Case | Leaves | Containers | Differences |
| :- | -: | -: | -: |
| every guid stored | 32 | 15 | 10 |
| no guid stored yet | 32 | 15 | 12 |
| `track_guid` off | 28 | 15 | 8 |

Every container, every index, every `TYPE`, `ACCESS` and `UNIT`, the
parameter names in `DESCRIPTION`, and the attributes: as the schema says.
The differences are of six kinds. The counts above are the checker's lines:
the tempo gives two (`MIN` and `MAX`), the position one, the others one per
track, per send or for the main track. The sixth kind gives no line: the
checker does not check that a leaf of the schema is served, so it shows only
in the count of leaves, 28 instead of 32 (no `guid` and no `guid_from_file`
on either track).

| # | Difference | In schema.md's list before this check |
| :- | :- | :- |
| 1 | `/transport/tempo` `RANGE` 20 to 999, the schema 1 to 960 | yes |
| 2 | `/transport/position` has no `RANGE`, the schema 0 to none | yes |
| 3 | `/tracks/<n>/guid_from_file` is not a leaf of the schema | yes |
| 4 | `/tracks/<n>/volume`, `/tracks/<n>/sends/<m>/volume`, `/master/volume`: `RANGE` from −70, the schema from −150; silence served as −70, where the schema serves −150 | no: in the table of aliases only |
| 5 | `/tracks/<n>/guid` without a `VALUE` while no guid is stored | no: described under "The track's identity" only |
| 6 | `/tracks/<n>/guid` not served with `track_guid` off (no line of the checker: 28 leaves instead of 32) | no: described there and in the README's Settings only |

With schema 1.0.0, `/live` was taken out before the checker ran: with it,
the checker reports `/live: no such container in the schema` and every node
below it. With schema 1.1.0 (`f9fec61`, run on 2026-12-20 on a Mac, Python
of the project's `.venv`), `/live` is served and the checker skips it, one
DAW subtree per case; the counts and the six differences are the same, line
for line.

4, 5 and 6 are what LiveOSCQuery does on purpose (the floor Live reports at a
fader's minimum; a guid written into the set only on a client's `GET`;
the setting). They are now in schema.md's list.

## What the checker cannot see

From the two documents, not from the checker:

| What | DAW servers' schema | LiveOSCQuery | In schema.md |
| :- | :- | :- | :- |
| `/tracks/<n>/sends/<m>/pan` | served | not served | yes |
| `<T>/fx/<k>/guid` | served | not served | yes |
| `/tracks` in a set without tracks | served, empty | not served | yes |
| A structure change | `PATH_RENAMED` in an order where no address is taken twice, `moving-<n>` for a cycle | sorted by index, plus `PATH_CHANGED` | yes |
| `HOST_INFO` `EXTENSIONS` | `PEERS`, `CLIENT_NAME`, `PATH_CHANGED` | the core's set, which holds them | yes |
| A known plugin's parameters | read only | read and write | yes |
| `/transport/position` | seconds along the song | seconds at the tempo of now | yes |
| Volume and pan "played" | the fader times its playing envelopes | Live's parameter, which an envelope moves; a listener under a playing envelope not proven | as not proven |
| `/transport/record` | true while recording | Live's `record_mode`, the Arrangement Record button | no: not compared in Live |
| `<T>/fx/<k>/params/<p>` | the DAW's parameters from 1 | Live's own index; Live's parameter 0, "Device On", served as `enabled` | yes |
| `<T>/fx` | the track's FX | the track's own devices, not those in a rack's chains | yes |
| `/live` beside the schema | 1.0.0: not said, the checker refuses it; 1.1.0 (not merged): allowed as `daw_subtrees`, skipped | served | yes, since 2026-12-20 (option A of Julien Bayle) |
| A device whose parameter 0 is not "Device On" | | no `enabled`, that parameter only under `/live`, `params/<p>` from 1 | yes, since 2026-12-20 (option A), tested in `tests/test_schema.py` |

Not checked by this run: a set without tracks, a track that cannot be armed.
The fake set has neither. The DAW servers' own review raised the same points
from the two documents (12 to 18 of its list of 2026-12-20); `/live` and
parameter 0 were decided by Julien Bayle on 2026-12-20.
