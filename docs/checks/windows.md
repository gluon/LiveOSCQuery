# Windows: the first run in Live

Written 2026-12-20. Nobody has run the script in Live on Windows yet. This
sheet is what that first run checks, in order, so that the README can drop
"not tested". Note each result, with the commit and the versions of Windows
and Live, in [../acceptance.md](../acceptance.md), Record.

## What could differ from macOS

| Part | macOS, proven | Windows, to prove |
| :- | :- | :- |
| Install folder | `~/Music/Ableton/User Library/Remote Scripts` | `%USERPROFILE%\Documents\Ableton\User Library\Remote Scripts` |
| Live's log | `~/Library/Preferences/Ableton/Live <version>/Log.txt` | `%APPDATA%\Ableton\Live <version>\Preferences\Log.txt` |
| Settings file | `~/Library/Application Support/LiveOSCQuery/settings.json` | `%APPDATA%\LiveOSCQuery\settings.json` (`app/settings.py`, `settings_path`) |
| `ctypes` | Live's Python registers `_ctypes` as `ctypes`; the vendored CPython package is put over it (`app/paths.py`) | whether Live's Python on Windows ships the `ctypes` package, and if not, whether the same fallback works |
| `ifaddr` | `_posix.py` | `_win32.py`, through `ctypes.windll` and `ctypes.wintypes` (vendored) |
| mDNS | announced and found by name (`dns-sd -B`) | announced and found by name from another machine; Windows has no `dns-sd` by default |
| Firewall | asked once, kept in System Settings | asked once per network type |

## The checks

1. **Install from the archive**, as in the README, On Windows. Expected:
   `LiveOSCQuery` in Live's Control Surface list.
2. **Log lines.** In Live's log, the lines of the README's install section,
   with the Windows settings path:
   `settings: no file at ~\AppData\Roaming\LiveOSCQuery\settings.json, defaults used`.
   Look for any `Traceback` or `ERROR` from `LiveOSCQuery: `.
3. **`ctypes`.** The log line of `app/main.py` that lists the modules
   (`ctypes`, `ifaddr`, `zeroconf`) and where each came from.
4. **HTTP.** `curl.exe -s "http://localhost:7120/?HOST_INFO"` and
   `curl.exe -s "http://localhost:7120/live/tempo?VALUE"`: the answers of
   the README.
5. **Found by name.** From the OSCQuery Inspector on another machine of the
   same network: `LiveOSCQuery` listed, connected, tempo read and written.
6. **Settings.** Write `%APPDATA%\LiveOSCQuery\settings.json` with
   `{"http_port": 7130}`, reload the script (choose None, then LiveOSCQuery,
   in the Control Surface row), and check that port 7130 answers.
7. **The phase 1 bench**, from the other machine or from the same PC, as
   in [offline.md](offline.md), if a Python with the core is at hand.

## Not covered

The automated tools (`tools/offline_auto.py`, `tools/live.py`) drive Live
through `osascript` and macOS paths: they do not run on Windows. The checks
above are by hand.
