# LiveOSCQuery

LiveOSCQuery lets other programs see and control an Ableton Live set: Max,
TouchDesigner (not tested yet), a Python script, or any tool that speaks
[OSCQuery](https://github.com/Vidvox/OSCQueryProposal). OSC is a simple
message format many creative tools use to send values to each other, such as
`/live/tempo 128`. OSCQuery adds what plain OSC lacks. A program finds Live
on the network by its name, `LiveOSCQuery`, without typing an address. It
reads the list of every address it can control, each with its type and
range. It then asks to receive only the values it cares about. LiveOSCQuery
runs inside Live as a control surface script, so there is nothing else to
start. It follows the set as it changes: a track you create appears among
the addresses, a track you delete disappears.

By Julien Bayle ([Structure Void](https://structure-void.com)). Version 0.1.0,
macOS, MIT. Tested in Ableton Live 12.4.16.

## How to install

You need macOS and Ableton Live 12. It is tested in Live 12.4.16 on macOS
15.7.7; earlier versions of Live 12 and Windows are not tested. You do not
need to install Python or anything with `pip`: Live runs the script with its
own Python, and every package the script needs is in its folder.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/install-dark.png">
  <img src="docs/img/install.png" width="760" alt="The install in seven steps: download the zip, unzip it to one folder named LiveOSCQuery, quit Live, move the folder into ~/Music/Ableton/User Library/Remote Scripts, start Live and pick LiveOSCQuery as a Control Surface, allow incoming connections if macOS asks, and check that localhost:7120/?HOST_INFO answers.">
</picture>

1. **Download** `LiveOSCQuery-<version>.zip` from the
   [Releases](https://github.com/gluon/LiveOSCQuery/releases) page.
   No release is published yet. Until 0.1.0 is, build the same archive from
   a clone of this repository with `python3 tools/package.py`, which writes
   `dist/LiveOSCQuery-<version>.zip` ([docs/DEVELOPMENT.md](docs/DEVELOPMENT.md),
   A release).
2. **Unzip it** (double-click it in the Finder). It holds one folder,
   `LiveOSCQuery`, with `__init__.py`, `app`, `vendor`, `docs` (this
   README's images), `LICENSE`, `README.md` and `CHANGELOG.md` inside. Keep
   the folder whole and keep its name: `vendor` holds the packages the
   script needs, which Live's Python does not ship.
3. **Quit Live.**
4. **Move the folder** into Live's Remote Scripts folder, so that this file
   exists:

   ```
   ~/Music/Ableton/User Library/Remote Scripts/LiveOSCQuery/__init__.py
   ```

   Create `Remote Scripts` if it is not there. From the Terminal, if the
   folder was unzipped in Downloads:

   ```bash
   mkdir -p ~/Music/Ableton/User\ Library/Remote\ Scripts
   mv ~/Downloads/LiveOSCQuery ~/Music/Ableton/User\ Library/Remote\ Scripts/
   ```

   If you moved your User Library elsewhere in Live's settings, use the
   `Remote Scripts` folder inside it.
5. **Start Live and enable the script.** Open **Settings** (**Preferences**
   in some versions), then **Link, Tempo & MIDI**. In a free **Control
   Surface** row, choose **LiveOSCQuery**. Leave its **Input** and
   **Output** on **None**: the script uses no MIDI port.
6. **The macOS firewall.** If the firewall is on, macOS asks once whether
   Live may accept incoming network connections, the first time the script
   serves. Allow it, or no other machine reaches Live; programs on the same
   Mac work either way. The answer is kept in System Settings, Network,
   Firewall, Options, under Ableton Live.
7. **Check that it works.** In the Terminal:

   ```bash
   curl -s "http://localhost:7120/?HOST_INFO"
   ```

   The answer is one line of JSON that starts with
   `{"NAME": "LiveOSCQuery", "OSC_TRANSPORT": "UDP", ...` and ends with
   `"OSC_PORT": 7121}`. Then read the set's tempo:

   ```bash
   curl -s "http://localhost:7120/live/tempo?VALUE"
   ```

   The answer is `{"VALUE": [120.0]}`, with your set's tempo. Last, check
   that Live is found by its name (press ctrl-C after a few seconds):

   ```bash
   dns-sd -B _oscjson._tcp
   ```

   Expect a line with `Add` and `LiveOSCQuery`. You can also open the
   [OSCQuery Inspector](https://github.com/gluon/oscq-inspector):
   `LiveOSCQuery` appears in its list of devices.

The script also writes what it does in Live's log,
`~/Library/Preferences/Ableton/Live <version>/Log.txt`, each line starting
with `LiveOSCQuery: `. After step 5, its first lines include:

```
LiveOSCQuery: settings: no file at ~/Library/Application Support/LiveOSCQuery/settings.json, defaults used
LiveOSCQuery: LiveOSCQuery 0.1.0
LiveOSCQuery: serving LiveOSCQuery: HTTP and WebSocket on port 7120, OSC over UDP on port 7121, started in ... ms
LiveOSCQuery: load: started in ... ms
LiveOSCQuery: prism_oscquery INFO: announcement: announced LiveOSCQuery
```

| | |
| :- | :- |
| Name, announced over mDNS (`_oscjson._tcp`) | `LiveOSCQuery` |
| HTTP and WebSocket | port 7120 |
| OSC over UDP | port 7121 |

The ports avoid 11000 and 11001 (AbletonOSC) and 7110 and 7111 (the defaults
of the library this is built on). The name and the ports can be changed:
see [Settings](#settings).

### On Windows

**Not tested yet.** The script has run only in Live on macOS. The steps below
are what Windows should need; [docs/checks/windows.md](docs/checks/windows.md)
lists the checks that will prove them. Until they pass, report what you see.

1. **Download and unzip** `LiveOSCQuery-<version>.zip` as in steps 1 and 2:
   right-click it, **Extract All**. Keep the one folder `LiveOSCQuery` whole.
2. **Quit Live.**
3. **Move the folder** into Live's Remote Scripts folder, so that this file
   exists:

   ```
   %USERPROFILE%\Documents\Ableton\User Library\Remote Scripts\LiveOSCQuery\__init__.py
   ```

   Create `Remote Scripts` if it is not there. From PowerShell, if the folder
   was extracted in Downloads:

   ```powershell
   New-Item -ItemType Directory -Force "$env:USERPROFILE\Documents\Ableton\User Library\Remote Scripts"
   Move-Item "$env:USERPROFILE\Downloads\LiveOSCQuery" "$env:USERPROFILE\Documents\Ableton\User Library\Remote Scripts\"
   ```

   If you moved your User Library elsewhere in Live's settings, use the
   `Remote Scripts` folder inside it.
4. **Start Live and enable the script**, as in step 5 above.
5. **The Windows firewall.** The first time the script serves, Windows may
   ask whether Live may communicate on networks. Allow it for the networks
   you use, or no other machine reaches Live; programs on the same PC work
   either way.
6. **Check that it works.** In PowerShell:

   ```powershell
   curl.exe -s "http://localhost:7120/?HOST_INFO"
   curl.exe -s "http://localhost:7120/live/tempo?VALUE"
   ```

   The answers are the ones of step 7 above. The OSCQuery Inspector, on the
   same PC or another machine, should list `LiveOSCQuery`.

Live's log on Windows is
`%APPDATA%\Ableton\Live <version>\Preferences\Log.txt`, and the settings file
`%APPDATA%\LiveOSCQuery\settings.json`.

## Updating

1. Quit Live.
2. Delete the `LiveOSCQuery` folder from Remote Scripts.
3. Put the new release's `LiveOSCQuery` folder in its place, as in step 4 of
   the install.
4. Start Live. If the Control Surface row is empty, choose LiveOSCQuery
   again.

Your settings are outside the script's folder and are kept.

## Uninstalling

1. In Live's Settings, Link, Tempo & MIDI, set the LiveOSCQuery row to
   **None**.
2. Quit Live.
3. Delete the `LiveOSCQuery` folder from Remote Scripts.
4. If you wrote settings, delete `~/Library/Application Support/LiveOSCQuery`
   too (on Windows, `%APPDATA%\LiveOSCQuery`).

## Troubleshooting

Start with what the script wrote in Live's log:

```bash
grep "LiveOSCQuery: " ~/Library/Preferences/Ableton/Live\ */Log.txt | tail -20
```

| What you see | What it means, what to do |
| :- | :- |
| LiveOSCQuery is not in the Control Surface list | the folder is not where Live looks, or not under that name. It must be `~/Music/Ableton/User Library/Remote Scripts/LiveOSCQuery`, holding `__init__.py`. Restart Live after moving it |
| No `LiveOSCQuery:` line at all | the script is not selected: choose it in a Control Surface row (step 5) |
| `load: failed` and a traceback | the folder is incomplete or from another version: put the release's folder back whole |
| `server not started (attempt N), retrying every 2 s` | a port is taken, by another program or another Live. `lsof -nP -i :7120 -i :7121` says which. Quit it, or set other ports in the [settings](#settings) |
| `curl` answers nothing | no server on that port: read the log for one of the lines above; if you changed `http_port`, use that port |
| `settings: ...` other than `no file` or `read` | the settings file has a fault: the line says which, and the default is used for it |
| Served, but not found by name from another machine | the firewall refused Live (step 6), the settings say `"this machine"`, or the two machines are not on the same network: mDNS does not cross routers. `curl -s "http://<this Mac's address>:7120/?HOST_INFO"` from that machine tells which |
| Found once, lost after a change of network (Wi-Fi, cable, address) | the device is announced again on the new address, `announcement: announced LiveOSCQuery` in the log (in under 5 s in a simulation inside Live; a real change is not checked yet). A client that follows the name finds it again; one that typed the old address does not |
| `WebSocket <address> lost without a closing frame (1006)`, a `WARNING` | a client went without closing its connection: it quit, crashed, lost the network, or moved to another address of this Mac. Nothing to do on Live's side; a client that closes properly gives `closed by the client: 1000`, an `INFO` |
| `client <address> answered nothing for N s: dropped` | the device closed a client silent for 15 s (code 1011): a client that is frozen, or behind a network that went away. It may connect again |
| Two Lives on one network | each needs its own `name` in its [settings](#settings), or a client cannot tell which one it follows |

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/how-it-works-dark.png">
  <img src="docs/img/how-it-works.png" width="880" alt="Inside Ableton Live, the LiveOSCQuery script reads and writes your set, and its OSCQuery server listens on ports 7120 and 7121. Clients such as Max, TouchDesigner, the OSCQuery Inspector or any OSCQuery client read the tree over HTTP, get live changes over a WebSocket, and write over OSC. The server announces itself over mDNS, so clients find it by its name, LiveOSCQuery, with no address to type.">
</picture>

- **One component.** The server runs inside Live, in the control surface
  script. No helper program, no driver, nothing else to start.
- **The tree.** Every object, property and function of Live's Python API is
  an address, under `/live`: `/live/tempo`,
  `/live/tracks/0/mixer_device/volume/value`, `/live/scenes/3/fire`. Beside
  it, at the root, a common schema that does not depend on Live's object
  model: `/transport/tempo`, `/tracks/1/volume` in dB, `/tracks/1/fx/1/params/2`
  from 0 to 1 (below, [What is exposed](#what-is-exposed)).
- **What a client does.** It finds the device by its name over mDNS. It
  reads the tree over HTTP (`GET /`), as JSON: every address with its type,
  its range and its value. It sends `LISTEN` on the WebSocket for the
  addresses it wants, and from then on receives each change of those, and
  of nothing else. It writes a value as an OSC message, over UDP to port
  7121 or on the WebSocket; writing a function's address calls it.
- **Live's side.** A listener is added in Live only while a client listens to
  that property, and removed when the last one stops. A property Live cannot
  watch is read again at Live's tick instead. A write is applied on Live's
  own thread.

## Settings

The name, the ports and who may connect are set in one file, outside the
script's folder, so that installing a new release keeps them:

```
~/Library/Application Support/LiveOSCQuery/settings.json
```

```json
{
  "name": "LiveOSCQuery",
  "http_port": 7120,
  "osc_port": 7121,
  "network": "all",
  "track_guid": true
}
```

| Key | Default | What it takes |
| :- | :- | :- |
| `name` | `LiveOSCQuery` | the name announced over mDNS and in `HOST_INFO`: 1 to 63 bytes, no dot. Two Lives on one network need two names |
| `http_port` | `7120` | HTTP and WebSocket: a whole number from 1024 to 65535 |
| `osc_port` | `7121` | OSC over UDP: the same, not the HTTP port |
| `network` | `all` | `"all"`: any machine on the network connects and finds the device by name. `"this machine"`: only clients on this Mac |
| `track_guid` | `true` | `true`: a track's identity, `/tracks/<n>/guid`, is stored in the set the first time a client reads it by its own address (`GET /tracks/<n>/guid?VALUE`); reading the tree or a `LISTEN` stores nothing. Live saves it only with a change it counts: a guid alone is lost at close. `/tracks/<n>/guid_from_file` reads `true` when the guid was read from the saved set. `false`: nothing is stored, and neither address is served |

There is no file until you write one, and every key may be left out: a key
left out keeps its default. The file is read when the script starts: when Live
starts, or when you set the LiveOSCQuery row to None and back to LiveOSCQuery.
What was read is the first `settings:` line in Live's log. A file that is not
JSON, a key it does not know or a value it does not take is said in the log,
and the default is used for it: the script starts in every case.

## What is exposed

Two trees, side by side: the common schema at the root, Live's object model
under `/live`. A schema address has no value of its own: it is another name
for one property of `/live`, converted where the units differ.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/tree-dark.png">
  <img src="docs/img/tree.png" width="900" alt="The common schema and Live's own objects side by side: /transport/tempo is the same value as /live/tempo, and /tracks/1/volume is the same value, in dB, as /live/tracks/0/mixer_device/volume/display_value. /tracks/1/guid has its own value, saved with the set. Tracks count from 1 in the schema and from 0 under /live.">
</picture>

A write on `/transport/tempo` changes Live's tempo, and a client listening
to `/live/tempo` receives it, and the other way round.

**`/live`: Live's object model**, complete, starting at the song. `GET /live`
gives it as OSCQuery JSON, values included; `GET /live/tracks/0` one subtree;
`GET /live/tempo?VALUE` one value.
Live's names are not addresses: a track is `/live/tracks/0` by index, and its
name is in `DESCRIPTION`.

**At the root: a common schema**, the same addresses whatever the DAW
(`/transport`, `/tracks/<n>`, `/master`, indices from 1). Each of its leaves points to a
property of `/live`, converted where the units differ: the volume in dB, a
device parameter from 0 to 1, the position in seconds. A write on either
address changes the same property in Live, and both report the change. The
table, and where Live differs from the schema, is in
[docs/schema.md](docs/schema.md).

| Address | What |
| :- | :- |
| `/transport/play`, `stop`, `record`, `position`, `tempo`, `loop` | the transport, in the schema |
| `/tracks/1/name`, `guid`, `guid_from_file`, `volume`, `pan`, `mute`, `solo`, `arm` | the first track, in the schema; `/tracks/1/sends/1/volume`, `/tracks/1/fx/1/params/1`, … below it |
| `/master/volume`, `/master/pan`, `/master/fx/1/…` | the main track, in the schema |
| `/live/tempo`, `/live/is_playing`, `/live/metronome`, `/live/loop`, … | the song's properties, read/write where Live allows it |
| `/live/start_playing`, `/live/stop_playing`, `/live/undo`, `/live/create_midi_track`, `/live/delete_track`, … | Live's functions, written to call them (`ACCESS` 2, no value) |
| `/live/tracks/0`, `/live/tracks/1`, … | the tracks, in Live's order |
| `/live/return_tracks/0`, … | the return tracks |
| `/live/master_track` | the main track |
| `/live/scenes/0`, … | the scenes |
| `/live/view`, `/live/groove_pool` | the song's view and its groove pool |

Below a track of `/live`: its properties (`arm`, `mute`, `solo`, `color`,
`name`, the routings), its functions, and `/live/tracks/0/clip_slots/0/…`,
`/live/tracks/0/devices/0/…`, `/live/tracks/0/mixer_device/…`. A device's
parameters are `/live/tracks/0/devices/0/parameters/0/value`, with the `RANGE`
Live gives them; a
rack goes on into `chains`, and a drum rack into its pads.

The shape of a leaf:

| In the node | Meaning |
| :- | :- |
| `ACCESS` 1, 2, 3 | read-only, write-only (a Live function), read/write |
| `TYPE` | `f`, `i`, `s`, `T`/`F` (a bool), `I` (a function without argument) |
| `RANGE` | where Live states one: a device parameter's value, the song's tempo and a scene's tempo (20 to 999); in the schema, its ranges (docs/schema.md). A write is bounded to it |
| `UNIT` | in the schema: `gain.db` on a volume, `time.second` on the position, `time.bpm` on the tempo |
| `DESCRIPTION` | the Live object's name on a container; on a function with required arguments, what its arguments are and their units; on a parameter of the schema, its name |
| `CLIPMODE` | `both` where there is a range |

A property Live refuses to set is published read-only, so that a client is not
offered a write Live throws away: `is_showing_chains` on a track that holds no
rack able to show its chains, `name` on the main track. A value Live reports
outside a range is published as Live reports it: a scene with no tempo of its
own reads -1 where the range is 20 to 999, and `tempo_enabled` says which.

To see the whole thing, point the [OSCQuery
Inspector](https://github.com/gluon/oscq-inspector) at the device, or:

```bash
curl -s http://127.0.0.1:7120/ | python3 -m json.tool | less
```

## Connecting to it

### The OSCQuery Inspector

Start the [OSCQuery Inspector](https://github.com/gluon/oscq-inspector):
`LiveOSCQuery` appears in its list of devices, found over mDNS. Open it to
browse the tree, read values and write them. This is the quickest check that
the device works.

### Python

With prism-oscquery 0.6.4 (MIT), the OSCQuery library bundled under
`vendor/prism-oscquery`:

```python
from prism_oscquery.net import OscQueryClient

live = OscQueryClient(device="LiveOSCQuery", name="my-client", listen="none")
live.start()
live.wait_connected(20)                 # found by name over mDNS, no address typed

live.listen("/live/tempo")              # only what you ask for is sent to you
live.on_change("/live/tempo", lambda address, values: print("tempo is now", values[0]))

live.set("/live/tempo", 124.0)          # write
live.pulse("/live/start_playing")       # call a Live function without argument
live.set("/tracks/1/volume", -6.0)      # the schema: the first track's volume, in dB

print(live.get("/live/tempo"))          # the value this client holds: (124.0,)
live.close()
```

The callback fires when **somebody else** changes the tempo, or when Live
holds a value different from the one you wrote (a bound, a refusal). It does
not fire on your own write: the device sends a writer no echo of its own value
(see Deviations below). `get()` gives the value this client holds: since 0.6.0
the client reads each value again right after its `LISTEN`, so it holds the
value of that moment, not the one read with the tree.

To run it with the copy bundled in the release, put its packages first on
`sys.path` (Python 3.11 or later, which the bundled packages require):

```python
import sys
folder = "/path/to/LiveOSCQuery"          # the folder of the release zip
for p in ("vendor/prism-oscquery/src", "vendor/websockets", "vendor/zeroconf", "vendor/ifaddr"):
    sys.path.insert(0, f"{folder}/{p}")
```

Or install prism-oscquery 0.6.3 with its `mdns` extra from its own project.

Without a client library, the device speaks plain HTTP and OSC:

```bash
curl -s "http://127.0.0.1:7120/live/tempo?VALUE"   # {"VALUE": [124.0]}
oscsend 127.0.0.1 7121 /transport/tempo f 128.0    # a write over OSC on the schema (oscsend comes with liblo)
```

### Max

With the `ossia` objects of the Max `ossia` package: an `ossia.client` with
`connect LiveOSCQuery`, then `ossia.remote` objects on the addresses you want.
Not an `ossia.device`: that object is a device of its own, and one named
`LiveOSCQuery` announces a second device under the same name. Checked with
`ossia.remote /tempo`, 2026-11-22, when the object model was served at the
root; the same address is now `/live/tempo`, or `/transport/tempo` in the
schema: [docs/checks/max.md](docs/checks/max.md).

### Any OSCQuery client

The device is an ordinary OSCQuery server: a client that browses
`_oscjson._tcp` finds it by name, `GET /` gives it the tree, the WebSocket on
the same port carries `LISTEN` and the values, and writes go over OSC to port
7121. The extensions it declares in `HOST_INFO` are listed under Deviations
and extensions; a client that uses none of them loses nothing but those.

## Performance

Measured inside Live 12.4.16, on an Apple M1 Max, macOS 15.7.7, on mains
power, with the bundled library at 0.6.3 as server and client: the device
served from the Remote Script and a **Python client** on the same machine,
no other client connected, 2026-12-20, every bench of
`docs/checks/before-0.1.0.md`, section 2, passed (the JSON of each in
`bench/out/`, stamped `20261220`). The method, the earlier figures and what
was not proven are in `docs/phase1.md`, `docs/phase2.md` and
`docs/phase3.md`. The previous series, on 0.5.3 on 2026-11-21, was taken
before the common schema was served beside the object model: the tree holds
more leaves now, so a full reading and `LISTEN` on everything cost more.

The saved base set of the benches, a default set with an instrument rack, a
drum kit, five audio effects and a clip, 31,487 leaves, 31,265 of them under
`/live` (`docs/phase1.md`, `docs/phase3.md`):

| | |
| :- | -: |
| Found by name and connected | 1.37 s |
| A client's write to the value set in Live | 8.3 ms p50, 21.4 ms p95, 31.5 ms at most |
| Live's own tick while the device is served | 100.1 ms p50, 112.0 ms at most |
| The server's tick | 19.4 ms p50, 32.7 ms p95 |
| `GET /`, the whole tree | 5.6 MB in 0.34 to 0.36 s |

The median of a write's way into Live was 1.1 to 2.0 ms on the runs of
2026-11-21 to 2026-12-18; on this run, 8.3 ms, all of it before the write
leaves the server's tick (6.8 ms at the median), the 95th percentile and the
maximum unchanged. One run: not explained.

The base set plus 64 tracks of 8 devices, 25,975 containers and 368,962
leaves (`docs/phase2.md`):

| | |
| :- | -: |
| `GET /`, the whole tree | 54.5 MB in 3.47 s, then 3.44 s |
| Live's tick during that read | 100 ms p50, 116 ms at most |
| `LISTEN` on every leaf, from the Python client | connected in 11.9 s, everything listened 30.1 s from the start: 128,875 Live listeners, 140,617 properties polled |
| Live's CPU, before, then everything listened | 102 %, then 105 % |
| Every Live listener removed after the client closed | 6.3 s |

On 0.5.3: `GET /` 48.5 MB in 2.94 s on 346,276 leaves; connected in 11.3 s,
everything listened in 24.5 s; the listeners removed in 3.4 s.

Not proven on 0.6.3: a second listening client receiving every change of a
client's drag (94 values for 300 writes at 60 Hz, none out of order, the last
one the last written; 99 on 0.5.3); a client that reads `/tracks` again at
every structure change while the 64 tracks are built (80 readings of 144 not
answered within its 30 s; 38 of 72 on 0.5.3). Not measured on the 64-track
set in this run: one round of polling, the listeners left after a client
goes, and 10 reads in a row under Live's 150 ms. On 0.4.0, in Live 12.4.6, a
round of polling 139,758 properties of that set took 9.1 s.

## Limits

- **Tested on macOS only.** Windows is written for (the settings file, the
  install above) but not tested: the path through `ctypes` and `ifaddr`,
  which the mDNS announcement needs, is proven only inside Live on macOS
  ([docs/checks/windows.md](docs/checks/windows.md)).
- **One Live set at a time**, the one open in the Live that runs the script.
- **Reading the whole tree of a large set is expensive.** On the 64-track set
  above, `GET /` is 54 MB and takes about 3.5 s. Read the subtree you need
  (`GET /live/tracks/0`), not the root, and keep the tree you read: a reading
  carries an `ETag`, and the device answers 304 to a client that still holds
  it.
- **`LISTEN` on everything of a large set costs seconds and memory**, and some
  properties Live cannot observe are then polled at Live's tick, round robin:
  one round over 139,758 properties took about 9 s on 0.4.0. Listen to what
  you need.
- **A property Live cannot observe is polled, not pushed**, and only while a
  client listens to it. Its changes arrive at the speed of the round, not at
  once.
- **A client does not receive the value Live reports for its own write**,
  unless Live holds a different value (a bound, a refusal). Every other
  listening client receives every change. This is a deliberate deviation from
  the proposal, below.
- **Functions that only return a value are not published**, since OSCQuery has
  no return value: their addresses answer 404. The list is below.
- **Optional arguments are not published**: a function is called with Live's
  defaults, listed below.
- **Writability is decided when an address is published.** A track that gains
  a rack keeps a read-only `is_showing_chains` until its subtree is published
  again; Live gives nothing to watch for it.
- **The names of an enumerated property** (`scale_name`) are published only
  when `app/lom_table.json` was built in the Live that is running.
- **Thousands of writes at once over UDP were lost on 0.1.0.** A preset
  recall of 4,835 values sent in about 5 s to port 7121 lost about 600 on the
  way, dropped by the system when the device's receive buffer was full (core
  0.6.3, 786,896 bytes on macOS). Since the core 0.6.4 the device's UDP socket
  asks for 8 MiB, the most macOS gives without a setting, about 43,000 values
  of one float waiting; the same 4,835 values then arrive whole, in the
  core's own test, outside Live. Not yet replayed in Live: until it is, for a
  recall of thousands of values, send the OSC messages over the WebSocket
  (binary frames, on port 7120), where the system does not drop them, or pace
  them over UDP. A recall over the WebSocket was not measured.
- **The whole tree of a very large set takes about 10 s to read.** On a set
  of 26 tracks and 127 Max for Live devices (1,353,546 leaves), `GET /` is
  268.8 MB and took 12.5 to 13.1 s on 0.1.0, 9.8 to 10.3 s since 0.1.1
  (2026-12-22, three reads, no client): about 3 s for Live to read again the
  1.05 million values it does not keep up to date, about 4 s to write the
  JSON, the rest to send it. Those values are read again on purpose: a `GET`
  serves fresh values, never stale ones to save time. The OSCQuery Inspector
  and libossia's client now count the server's silence, not the whole read,
  so 10 s no longer cuts them (not measured here); Max's ossia client refuses
  a tree over 256 MiB.

## Tested versions

| | |
| :- | :- |
| Ableton Live | 12.4.16 (its Python 3.11.6). The figures above were measured in it, on 0.5.3; those of 0.4.0, in `docs/`, in 12.4.6 |
| macOS | 15.7.7, Apple M1 Max |
| Clients | a Python client, the bundled prism-oscquery: the figures above come from its 0.5.3 client, those of 0.4.0 in `docs/` from its 0.4.0 client. The OSCQuery Inspector: found, connected and worked, by hand, 2026-11-17. A Max client with the `ossia` objects, on 0.5.3, 2026-11-22: found by name, connected, listened to `/tempo`, wrote it and followed a change made in Live, in a run with nobody in Max; not checked on the load set ([docs/checks/max.md](docs/checks/max.md)) |

Windows and Linux are not tested.

## Deviations and extensions

Against the OSCQuery proposal at `e3d8e3b` (line numbers of its `README.md`):

- l. 149, echo: a client does not receive the value Live reports for its own write. It receives the value Live holds only when that value differs from what it wrote (a bound, a refusal), whether it listens or not. Every other listening client receives every change. The proposal sends a written value to every listening client, the writer included. This is the core's own rule since prism-oscquery 0.5.0 (`applied()`), no longer written here.
- l. 158 to 167: followed. A structure change gives one `PATH_REMOVED`, `PATH_RENAMED` or `PATH_ADDED` per container, not per method, then one `PATH_CHANGED` with the highest common path of the batch (l. 160). The core's `ATTRIBUTES_CHANGED` after `PATH_ADDED` is not sent for these containers.
- l. 96 to 101: Live functions are methods with `ACCESS` 2 and no `VALUE`; `?VALUE` on them is 204. A function without required argument has `TYPE` `I`; one with required arguments has the `TYPE` of their values. Writing calls it.
- l. 103: numbers have a `RANGE` only where Live gives one (a device parameter's value, the song's tempo, a scene's tempo). A `RANGE` says what a client may write, and a write is bounded to it; a value Live reports is published as Live reports it, even outside the range (a scene with no tempo of its own reads -1). A string Live takes only certain values of carries them as `RANGE` `VALS` (`scale_name`), when the object model table was built in the Live that is running.
- l. 107, `DESCRIPTION`: a container carries the Live object's name when it has one, read when the container is published. A function with required arguments carries a description written in this project, which names its arguments and their units (`app/descriptions.py`). Properties and functions without required argument carry none. Live's docstrings are not published; they stay in `app/lom_table.json`.

Not published:

- Functions that only return a value, since OSCQuery has no return value; their addresses answer 404. Clip: `get_all_notes_extended`, `get_selected_notes`, `get_selected_notes_extended`, `beat_to_sample_time`, `sample_to_beat_time`, `seconds_to_sample_time`, `note_number_to_name`. Sample: `beat_to_sample_time`, `sample_to_beat_time`, `gain_display_string`. DeviceParameter: `str_for_value`. SimplerDevice: `guess_playback_length`. Song: `get_beats_loop_length`, `get_beats_loop_start`, `get_current_beats_song_time`, `get_current_smpte_song_time`, `is_cue_point_selected`. WavetableDevice: `get_modulation_target_parameter_name`, `get_modulation_value`. MaxDevice: `get_bank_count`, `get_bank_name`, `get_bank_parameters`. PluginDevice: `get_parameter_names`.
- Optional arguments: a function is called with Live's defaults for them.

  | Function | With Live's default |
  | :- | :- |
  | Song `create_audio_track`, `create_midi_track` | the track is added after the selected track |
  | Song `capture_midi` | into Session or Arrangement, whichever is shown |
  | Song `capture_and_insert_scene` | every playing clip |
  | Song and Track `stop_all_clips` | quantized |
  | Song `trigger_session_record` | no fixed record length |
  | Track, Chain and DrumChain `insert_device` | the device is added at the end |
  | RackDevice `insert_chain` | the chain is added at the end |
  | Clip `duplicate_region` | notes of every pitch, not transposed |
  | Scene `fire` | no forced legato; the scene may be selected on launch |
  | Scene `fire_as_selected` | no forced legato |

- Properties whose values have no OSC type here (references to other objects, vectors of strings, routing objects), and functions with object arguments or arguments of several types (counted in `tools/live.py stats`, `tree.unpublished`).

Extensions served, declared in `HOST_INFO`: `PEERS` and `CLIENT_NAME`, `ATTRIBUTES_CHANGED`, `OSC_STREAMING` with `START_OSC_STREAMING`, and the bundled library's own. They come from that library, which documents each of them in `vendor/prism-oscquery/README.md`, Extensions. A client that uses none of them loses nothing but those.

## Status

- Core: prism-oscquery 0.6.4 (MIT), bundled under `vendor/prism-oscquery`
  since 2026-12-22, before its tag: the tree of its branch `prism/0.6.4` at
  `01984e2`, version `0.6.4.dev0`, to be taken again at the tag `v0.6.4`.
  It changes the server alone: its UDP socket asks for a receive buffer of
  8 MiB (`udp_receive_buffer`) and logs it when the system gives less. Not
  yet run in Live. Before it, 0.6.3 from 2026-12-19, whose server is that of 0.6.1 and 0.6.2, run in Live as
  the device on 0.6.2 (session 2, 2026-12-18) and on 0.6.3 (the 64-track
  set, 2026-12-19, and every bench, 2026-12-20); 0.6.2 and 0.6.3 change the
  client. 0.6.3's client connects to the 64-track set at its first attempt,
  where 0.6.2's timed out and connected late ([docs/checks/before-0.1.0.md](docs/checks/before-0.1.0.md),
  sections 2 and 2b). On 0.6.1, for
  about 53 s after two clients listening to every leaf connect, changes
  arrived late (about 0.7 s) and some were replaced on the way by later ones;
  the clients of 0.6.2, against the device on 0.6.1 in Live on 2026-12-16,
  read every leaf in 1.6 to 2.7 s and the late changes were gone, none lost
  ([docs/checks/offline.md](docs/checks/offline.md), Run so far). A client
  listening to every leaf no longer holds the device's HTTP replies, as it
  did on 0.6.0. On 0.6.0 the phase 1 bench against
  `tools/fake_live.py` proved the same 4 of its 8 criteria as on 0.5.3
  (the other 4 are not proven against the fake on either core). The server takes the
  listeners, the writes and the echo rule from its extension points; the tree
  goes through the core's own tables, not `change()`, which would need an
  object per leaf. Since 0.6.0 the core offers what [docs/core-requests.md](docs/core-requests.md)
  asked for; this project does not use it yet.
- Phase 1, feasibility (tempo only): proven in Live 12.4.6 from the core's
  Python client, 2026-11-12, with the server inside Live, and again in Live
  12.4.16 on 0.5.3, 2026-11-21: [docs/phase1.md](docs/phase1.md).
- Phase 2, full object model: the six steps tested; the load set of 64 tracks
  of 8 devices built, read and listened to; structure, properties and load
  again in Live 12.4.16 on 0.5.3, 2026-11-21: [docs/phase2.md](docs/phase2.md).
- Phase 3, hardening: proven in Live 12.4.6, 2026-11-13, but for what
  [docs/phase3.md](docs/phase3.md) lists as not proven. Run again in Live
  12.4.16 on 0.5.3, 2026-11-21: the echo to a second client and the client
  that reads `/tracks` again are not proven there, and four checks of the
  64-track set ran on the base set; its last section says which.
- Cold start, 2026-11-17: an incomplete tree until the control surface was
  reselected **did not reproduce** with 0.5.0, 6 runs of 6 and a check by hand
  in the Inspector. Nothing was changed to correct it; the build-before-load
  race is still there. Again with 0.5.3 in Live 12.4.16, 2026-11-21: not
  reproduced, 6 runs of 6: [docs/cold-start.md](docs/cold-start.md).
- Properties Live refuses, 2026-11-17: measured, decided and tested:
  [docs/properties-refused.md](docs/properties-refused.md).
- Phase 4, publication of 0.1.0 (macOS, MIT): in progress; criteria in
  [docs/DESIGN.md](docs/DESIGN.md), the checks by hand before a release in
  [docs/acceptance.md](docs/acceptance.md). What is left before it is
  published, checks by hand and work not done, one list:
  [docs/release-notes-0.1.0.md](docs/release-notes-0.1.0.md), Not ready yet.
  In short (2026-12-15): the archive, the settings and the schema passed in
  Live on 0.6.1. Left: the phase 1 to 3 benches on 0.6.2, which also say
  whether the late changes above are gone with the device on 0.6.2, Max on a large set, the Inspector checks and a real
  network change. TouchDesigner is not tested yet and blocks nothing. The checks
  in order: [docs/checks/before-0.1.0.md](docs/checks/before-0.1.0.md).
  Done: the phase 1, 2 and 3 benches on 0.5.3 in Live 12.4.16, 2026-11-21,
  their figures above; `app/lom_table.json` rebuilt in 12.4.16, 2026-11-19;
  a Max client on 0.5.3 and the base set, found by name, 2026-11-22
  ([docs/checks/max.md](docs/checks/max.md)).

## Development

The linked install, reload, the tools, the benches and the tests:
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Third-party code

Copied unmodified under `vendor/`, each with its own license:

- `vendor/prism-oscquery`: prism-oscquery 0.6.4 (MIT), the tree of its branch `prism/0.6.4` at `01984e2` (version `0.6.4.dev0`), before its tag `v0.6.4`.
- `vendor/websockets`: websockets 17.4 (BSD-3-Clause), pure Python, built with `BUILD_EXTENSION=no`.
- `vendor/zeroconf`: zeroconf 0.154.0 (LGPL-2.1-or-later), pure Python, built with `SKIP_CYTHON=1`.
- `vendor/ifaddr`: ifaddr 0.2.0 (MIT).
- `vendor/cpython-ctypes`: the `ctypes` package of CPython 3.11.14 (PSF-2.0), used only by a Python that lacks it, as Live's does.

The versions satisfy what prism-oscquery 0.6.4 requires, as 0.6.0 to 0.6.3 did: websockets 17 or later, zeroconf 0.151.5 or later, ifaddr 0.2 or later. The sdists' SHA-256: websockets-17.4.tar.gz `09d3939b70df0c8ad2da145ebd50978bccaee1d565e838b0e7921a34d38571eb`, zeroconf-0.154.0.tar.gz `830315497af9bbd75924c2218cd3b64f0bde0e808ee316aabb5d9288836c0c43`, ifaddr-0.2.0-py3-none-any.whl `085e0305cfe6f16ab12d72e2024030f5d52674afad6911bb1eee207177b8a748`.

## License

MIT, Copyright (c) 2026 Julien Bayle, see [LICENSE](LICENSE). The vendored packages keep their own licenses (above).
