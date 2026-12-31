# Development

For working on LiveOSCQuery in this repository; a user needs only the README.

Link the repository in place of the release folder, then:

```
ln -s "$PWD" ~/Music/Ableton/User\ Library/Remote\ Scripts/LiveOSCQuery
python3.11 -m venv .venv
python3 tools/live.py reload
.venv/bin/python -m unittest discover tests
.venv/bin/python bench/phase1.py
```

The bench and the tools use the vendored packages; the venv needs nothing
installed. `tools/live.py reload` reloads `app/` inside Live without
restarting it; a change to `__init__.py` or to `vendor/` needs a restart of
Live, since a reload imports `app/` again and nothing else.

| | |
| :- | :- |
| `__init__.py` | the entry point Live loads; runs `app/` and reloads it on command |
| `app/` | the server (`server.py`, a subclass of the core's), Live's side (`live.py`), the app (`main.py`) |
| `app/introspect.py`, `app/lom_table.json` | the object model table, built by introspection inside Live; `app/lom.py` reads it |
| `app/descriptions.py` | the functions not published, and the descriptions of those with arguments |
| `app/settings.py` | the version, and the settings file the README documents |
| `tools/package.py` | builds the release archive from HEAD; `--list` says what it holds |
| `tools/diagrams.sh` | renders the diagrams of `docs/diagrams/` to `docs/img/` |
| `tools/listen.py` | a client that only listens, for the checks by hand |
| `tools/offline_auto.py` | `checks/offline.md` run by itself in Live 12, someone at the Mac; `--dry-run` first |
| `tools/live.py` | reload the app, run code on Live's thread, read its measurements and log lines |
| `tools/fake_live.py` | the app outside Live, against a fake song |
| `tools/count_published.py` | what the device publishes, counted as a client sees it |
| `tools/demo_set.py` | builds a demonstration set in a new set open in Live, by OSCQuery writes alone (`--plan` prints it) |
| `tools/check_cold_start.sh` | cold starts of Live, with the tree counted before and after a rebuild |
| `tools/check_discovery.py` | found by name, connected, `LISTEN`, one value change |
| `bench/phase1.py`, `phase2.py`, `phase3.py` | the acceptance benches, from the core's Python client |
| `tests/` | unit tests without Live |
| `acceptance.md`, `checks/` | the checks by hand before a release, in Live |
| `decisions.md` | one line per decision, its reason and who decided |
| `../PITFALLS.md` | the traps met here, each with what made it invisible |

## The diagrams

The six diagrams of the README's pages and of `docs/schema.md` are images made from
sources kept here, one HTML page per diagram in `docs/diagrams/`, all sharing
`docs/diagrams/style.css`. Each box names in an HTML comment the module it
stands for. One command renders them all:

```
tools/diagrams.sh                  # every diagram
tools/diagrams.sh tree install     # only these
```

Each page gives `docs/img/<name>.png` and `docs/img/<name>-dark.png`, at
twice the page's size: the dark one with the page's `prefers-color-scheme:
dark` colours. The documents show them with `<picture>`, the dark one when
the reader's system is dark. It needs node and Playwright with its Chromium,
installed globally (`npm install -g playwright`, then `npx playwright install
chromium`).
A change to a diagram is a change to its HTML, then `tools/diagrams.sh`, then
a look at both images, and the three are committed together.

The release archive holds the README, its pages (`docs/install.md` and the seven
others `tools/package.py` lists) and the PNGs of `docs/img/`, so that they read
whole in the unpacked folder too; the HTML sources and
the rest of `docs/` stay out (`tools/package.py`, `tests/test_package.py`).

## A release

```
git status --short                       # nothing: the archive is HEAD
.venv/bin/python -m unittest discover tests
python3 tools/package.py                 # dist/LiveOSCQuery-<version>.zip and its sha256
```

Then the checks by hand of [acceptance.md](acceptance.md), section 11 being
[checks/install.md](checks/install.md). Making the repository public and
publishing the release is Julien Bayle's.
