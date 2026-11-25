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
| `tools/live.py` | reload the app, run code on Live's thread, read its measurements and log lines |
| `tools/fake_live.py` | the app outside Live, against a fake song |
| `tools/count_published.py` | what the device publishes, counted as a client sees it |
| `tools/check_cold_start.sh` | cold starts of Live, with the tree counted before and after a rebuild |
| `tools/check_discovery.py` | found by name, connected, `LISTEN`, one value change |
| `bench/phase1.py`, `phase2.py`, `phase3.py` | the acceptance benches, from the core's Python client |
| `tests/` | unit tests without Live |
| `acceptance.md`, `checks/` | the checks by hand before a release, in Live |
| `decisions.md` | one line per decision, its reason and who decided |
| `../PITFALLS.md` | the traps met here, each with what made it invisible |

## A release

```
git status --short                       # nothing: the archive is HEAD
.venv/bin/python -m unittest discover tests
python3 tools/package.py                 # dist/LiveOSCQuery-<version>.zip and its sha256
```

Then the checks by hand of [acceptance.md](acceptance.md), section 11 being
[checks/install.md](checks/install.md). Making the repository public and
publishing the release is Julien Bayle's.
