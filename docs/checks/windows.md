# Windows: the first run in Live

Written 2026-12-20. The script first ran in Live on Windows on 2026-12-24,
with 0.1.3: [In Live, 2026-12-24: 0.1.3](#in-live-2026-12-24-013) says what
passed and what is still to check. This sheet is what a run checks, in
order. Note each result, with the commit and the versions of Windows and
Live, in [../acceptance.md](../acceptance.md), Record.

## What could differ from macOS

| Part | macOS, proven | Windows |
| :- | :- | :- |
| Install folder | `~/Music/Ableton/User Library/Remote Scripts` | `%USERPROFILE%\Documents\Ableton\User Library\Remote Scripts` (loaded from there, 2026-12-24) |
| Live's log | `~/Library/Preferences/Ableton/Live <version>/Log.txt` | `%APPDATA%\Ableton\Live <version>\Preferences\Log.txt` |
| Settings file | `~/Library/Application Support/LiveOSCQuery/settings.json` | `%APPDATA%\LiveOSCQuery\settings.json` (`app/settings.py`, `settings_path`): not yet checked in Live |
| `ctypes` | Live's Python registers `_ctypes` as `ctypes`; the vendored CPython package is put over it (`app/paths.py`) | absent, with `_ctypes`, in Live 12.4.17 (seen in Live, see below): the vendored package cannot serve |
| `ifaddr` | the vendored `ifaddr`, `_posix.py` | since 0.1.3, `app/without_ctypes/ifaddr`, through `socket`: one interface per address, named after it |
| mDNS | announced and found by name (`dns-sd -B`) | announced, and found by name from a Mac of the same network (`dns-sd -L`), 2026-12-24 |
| Firewall | asked once, kept in System Settings | asked once per network type |

## Outside Live, 2026-12-22

On Windows 11 (x64), Python 3.11.15, a PC of the network, from a clean
checkout of `void/0.1.1` at `cc7f037`:

- The unit suite: 206 tests OK, 6 skipped: the 5 checks of
  `tools/offline_auto.py`, which drives Live on macOS, and the macOS buffer
  limit of `tests/test_udp_buffer.py`. The first run, on the same code
  before the tests were corrected, had 4 failures and 4 errors, all in tests
  written for macOS (the errno of an address gone, the settings path, `ps`,
  symbolic links); the tests were corrected, not the app.
- `app/` against `tools/fake_live.py` (Live's API stood in for): the
  settings file under `%APPDATA%\LiveOSCQuery\`, with the line
  `settings: no file at ...\AppData\Roaming\LiveOSCQuery\settings.json,
  defaults used`; `ctypes` from the Python that runs it; serving within 20 s;
  `HOST_INFO`; the tempo read over HTTP, written over OSC on UDP and read
  back; a tempo of 5 bounded to 20 by the range; announced over mDNS; no
  traceback. 10 checks of 10.

Not covered by that run: Live itself, its own Python on Windows, the install
folder, the firewall prompt and a client on another machine. Live and a
client on another machine were covered on 2026-12-24, below.

## In Live, 2026-12-24: no ctypes

Seen by Julien Bayle in Live 12.4.17 on Windows, Python 3.11.6, with 0.1.2:

- `import ctypes as present` in `app/paths.py` raised `ModuleNotFoundError`:
  the load failed and nothing started.
- `ctypes` and `_ctypes` are both absent, and `vendor/cpython-ctypes` needs
  `_ctypes`: it cannot serve on Windows.
- With an `ifaddr` that read the addresses through
  `socket.gethostbyname_ex(socket.gethostname())`, websockets, zeroconf and
  the core's `prism_oscquery.net` imported, and an `OscQueryServer` answered
  over HTTP in Live. `gethostbyname_ex` gave the machine's three IPv4
  addresses.
- Also absent: `_hashlib`, `_bz2`, `_lzma`, `_asyncio`, `_uuid`, `_bisect`,
  `_heapq`, `_datetime`, `_opcode`. None stopped those imports.

What 0.1.3 does with it, tested outside Live, then in Live (below):

- When `import ctypes` fails, `app/paths.py` puts `app/without_ctypes` first
  on `sys.path` and imports `ifaddr` from it: a real package, so that
  `importlib.util.find_spec("ifaddr")` in the diagnosis line finds it.
  Its `get_adapters()` reads the addresses again at each call, as the core
  compares them every 2 s to announce the device again, and gives one
  adapter per address, named after it: the interface's name and the network
  prefix are not known this way. 127.0.0.1 is always one of them.
- No setting of LiveOSCQuery takes an interface's name: `network` is `"all"`
  or `"this machine"`. On Windows the interfaces in the log lines
  `announcement: interfaces ...` are addresses, not names.
- A failure to import `ifaddr`, or of the announcement, is a line
  `announcement missing: ...` in the log, and the server answers all the
  same, by address and port.
- `tests/test_without_ctypes.py` runs the app in a process of its own, on
  macOS, with `ctypes` and `_ctypes` refused before any import: it starts,
  answers over HTTP, the WebSocket and OSC, and is announced; with an
  `ifaddr` that raises, or none at all, it starts and logs the line. Those
  tests fail on 0.1.2.

In the checks below, step 3 now expects the line `ifaddr: this Python has
no ctypes`, and the diagnosis line `ctypes: not importable
(ModuleNotFoundError(...))`, `ifaddr: ...\app\without_ctypes\ifaddr`.

## In Live, 2026-12-24: 0.1.3

Run by Julien Bayle in Live 12.4.17 on Windows, Python 3.11.6, with the
archive built from `d61e17b` (`python3 tools/package.py`).

Proven:

- The script loaded in 402 ms, with no traceback; the tree had 179
  containers, 1831 properties and 611 functions.
- Live's log had the line `ifaddr: this Python has no ctypes`, and the
  diagnosis line gave `ifaddr` from `app\without_ctypes\ifaddr`.
- On the PC itself, `/live/tempo` read over HTTP.
- From a Mac of the same network: the device found by its name over mDNS
  (`dns-sd -L`); `/live/tempo` read over HTTP; the tempo written over OSC on
  UDP, 120, then 128, then 120, each change seen in Live and read back.

Not proven yet:

- A value changed in Live received by a client over the WebSocket.
- `settings.json` on Windows (check 6 below).
- The OSCQuery Inspector connected to a Live on Windows (check 5 below).

| Check below | 2026-12-24, 0.1.3 |
| :- | :- |
| 1. Install from the archive | passed: loaded from the Remote Scripts folder |
| 2. Log lines | passed: no traceback |
| 3. `ctypes` | passed: `ifaddr: this Python has no ctypes`, `app\without_ctypes\ifaddr` |
| 4. HTTP | passed for `/live/tempo` |
| 5. Found by name | found by name from a Mac with `dns-sd -L`, read over HTTP and written over OSC; the OSCQuery Inspector not checked |
| 6. Settings | not checked |
| 7. The phase 1 bench | not run |

## Outside Live, 2026-12-25: 0.2.0, a LISTEN client that closes

On the Windows 11 build machine of the network (10.0.26200, x64), with
Python 3.11.6, the version of Live 12.4.17's Python (`3.11.6 (main, Oct 2
2023, 23:36:41) [MSC v.1929 64 bit (AMD64)]`, a standalone build installed
for the run and removed after it), from the sources of `78e2ea1`:

- `tests/test_fake_live.py`: 4 tests OK; its
  `test_a_listener_that_closed_does_not_end_the_writes` 3 more times, OK each
  time. `tests/test_udp_listen.py`: 23 tests OK.
- The same test with `app/server.py` of `e7392a9`, the assertion on the
  port the values leave from taken out: it fails 3 times in 3. After the
  client closed, no value of the four written reached the other client.
- A PowerShell script, no Python, against `tools/fake_live.py` run by that
  Python: a client listens to the first track's volume over UDP, closes, the
  volume changes, then a tempo is written over OSC from another socket. With
  `app/server.py` of `e7392a9`: the value came from the OSC port, and the
  tempo did not arrive; Live's side logged nothing about it. With `78e2ea1`:
  the value came from another port, and the tempo arrived, 120 to 123.

## In Live, 2026-12-25: 0.2.0

Julien Bayle at the PC, Live 12.4.17, Python 3.11.6 (`Windows-10-10.0.26300-SP0`
in the log), a new set, the script's files of `c0a9f8a` downloaded from GitHub
and copied to Remote Scripts by PowerShell. Passed for what was tried:

- `LiveOSCQuery 0.2.0`, 179 containers, 1,996 properties, 651 functions, built
  in 27 ms, `load: started in 1304 ms`, `announced LiveOSCQuery`.
- A PowerShell client on the same PC, no Python, run twice with the same
  result: `/oscquery/listen` on the first track's volume answered at once,
  then after a write by another socket, both from port 52487, not 7121. The
  client closed, the volume written 5 times 0.3 s apart, then the tempo: read
  over HTTP, the tempo had gone from 120 to 123 and the volume was the last
  written, 0.6.

Not tried in Live on Windows: a clip's notes, the selection, a parameter's
text, a function given a Live object, a value received over the WebSocket,
`settings.json`, the OSCQuery Inspector.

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
