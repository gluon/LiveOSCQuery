# Install check: the release archive, and the settings

A check by hand, in Live, of what the tests check outside it: that the
archive built by `tools/package.py` runs in Live by itself, and that each
setting of `settings.json` does what the README says. Section 11 of
[../acceptance.md](../acceptance.md). It changes the Remote Scripts folder and
puts it back; it changes no set.

## Before

- Take the bench lock (another job may be using Max, Live or mDNS).
- A commit with nothing changed, the one to release. In this repository:
  ```
  git status --short
  .venv/bin/python -m unittest discover tests
  python3 tools/package.py
  ```
  Expected: nothing from `git status`; the tests `OK`; the archive
  `dist/LiveOSCQuery-<version>.zip`, its number of files and its `sha256`.
  Note both, and the commit, in the record.
- Where Live's Remote Scripts are, and what is there now:
  ```
  R=~/Music/Ableton/User\ Library/Remote\ Scripts
  ls -la "$R" | grep LiveOSCQuery
  ```
  Expected: the development link, `LiveOSCQuery -> <this repository>`. Note
  where it points: it goes back there at the end.
- No settings file yet, or note it and move it aside:
  ```
  S=~/Library/Application\ Support/LiveOSCQuery/settings.json
  ls -la "$S" && mv "$S" "$S.before-check"
  ```

## 1. The archive in place of the link

1. Quit Live.
2. Replace the link with the unpacked archive:
   ```
   L="$(readlink "$R/LiveOSCQuery")"; echo "$L"
   rm "$R/LiveOSCQuery"                      # the link only, not what it points to
   unzip -q dist/LiveOSCQuery-*.zip -d "$R"
   ls "$R/LiveOSCQuery"
   ```
   Expected: `CHANGELOG.md LICENSE.md README.md THIRD-PARTY.md __init__.py app docs vendor`,
   and nothing else; `docs` holds only `img`, the README's images.
3. Start Live on a new set. LiveOSCQuery is still the selected control
   surface: Live keeps the choice by name.
4. Read its first lines:
   ```
   python3 tools/live.py --dir "$R/LiveOSCQuery" log 12
   ```
   Expected, in this order among them: `settings: no file at
   ~/Library/Application Support/LiveOSCQuery/settings.json, defaults used`,
   `LiveOSCQuery <version>` with the archive's version, the `diagnosis:` line
   whose packages are all under `Remote Scripts/LiveOSCQuery/vendor`, `serving
   LiveOSCQuery: HTTP and WebSocket on port 7120, OSC over UDP on port 7121`,
   `announcement: announced LiveOSCQuery`. No `Traceback`.
5. The phase 1 bench against the installed copy:
   ```
   .venv/bin/python bench/phase1.py --dir "$R/LiveOSCQuery"
   ```
   Expected: every criterion passes, as on the development link
   ([../phase1.md](../phase1.md)).

## 2. The settings

Each step writes the file, then makes the script start again: in Live's
settings, set the LiveOSCQuery row to None, then back to LiveOSCQuery. After
each, read `python3 tools/live.py --dir "$R/LiveOSCQuery" log 8`.

1. Name and ports:
   ```
   mkdir -p "$(dirname "$S")"
   printf '{"name": "LiveOSCQuery-check", "http_port": 7220, "osc_port": 7221}\n' > "$S"
   ```
   Expected: `settings: ... read: name 'LiveOSCQuery-check', http_port 7220,
   osc_port 7221`; `serving LiveOSCQuery-check: ... port 7220, ... port
   7221`. `dns-sd -B _oscjson._tcp` (ctrl-C after a few seconds) shows `Add
   ... LiveOSCQuery-check`, and no `LiveOSCQuery`.
   `curl -s http://localhost:7220/?HOST_INFO` gives `"NAME":
   "LiveOSCQuery-check"` and `"OSC_PORT": 7221`.
2. This machine only:
   ```
   printf '{"network": "this machine"}\n' > "$S"
   ```
   Expected: `settings: ... read: network 'this machine'`; `curl -s
   http://localhost:7120/?HOST_INFO` answers. From another machine on the same
   network, `curl -s -m 3 http://<this Mac's address>:7120/?HOST_INFO`
   answers nothing, and that machine does not find `LiveOSCQuery` by name.
   Note what `dns-sd -B _oscjson._tcp` shows on this Mac: the announcement
   follows where the core listens.
3. A file it does not take:
   ```
   printf '{"name": "a.b", "http_port": 80, "colour": 1\n' > "$S"
   ```
   Expected: `settings: ... is not JSON (...), defaults used`; serving on
   7120 and 7121 as `LiveOSCQuery`. Then with the closing brace added: one
   line for `colour`, one for `name`, one for `http_port`, and the defaults
   for those. No `Traceback` in any case.

## 3. Back as it was

1. Quit Live.
2. ```
   rm "$S"; [ -e "$S.before-check" ] && mv "$S.before-check" "$S"
   rm -r "$R/LiveOSCQuery"                   # the unpacked copy
   ln -s "$L" "$R/LiveOSCQuery"
   ls -la "$R" | grep LiveOSCQuery
   ```
   Expected: the link, pointing where it pointed before.
3. Start Live; `python3 tools/live.py log 4` shows `serving LiveOSCQuery`
   from the development folder.
4. Give the bench lock back.

## Result

Write down: the commit, the archive's file count and `sha256`, the Live and
macOS versions, and for each step passed or not, with what was seen instead.
Record section 11 in the table of [../acceptance.md](../acceptance.md).
