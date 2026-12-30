# LiveOSCQuery

LiveOSCQuery lets other programs see and control an Ableton Live set: Max,
TouchDesigner, Chataigne, ossia score, VDMX, a Python script, a web browser, or
any tool that speaks
[OSCQuery](https://github.com/Vidvox/OSCQueryProposal). OSC is a simple
message format many creative tools use to send values to each other, such as
`/live/tempo 128`. OSCQuery adds what plain OSC lacks. A program finds Live
on the network by its name, `LiveOSCQuery`, without typing an address. It
reads the list of every address it can control, each with its type and
range. It then asks to receive only the values it cares about. LiveOSCQuery
runs inside Live as a control surface script, so there is nothing else to
start. It follows the set as it changes: a track you create appears among
the addresses, a track you delete disappears.

On a tablet or a phone, open the [app](#the-app) the script serves: clips,
steps, mixer and device, on pages you arrange. Or start from an
[example](examples/README.md): web pages, patches for Max, Python scripts.

[<img src="docs/img/film.png" width="640" alt="The film: a Live set, and its mixer in the browser of a phone.">](https://youtu.be/0WvMTiwXfIM)

The browser is one way in: [the film](https://youtu.be/0WvMTiwXfIM) (1 min 49)
goes from the install to the phone in the hall. The app in it is 0.3.0, filmed
on a simulated set.

By Julien Bayle ([Structure Void](https://structure-void.com)). Version 0.5.1,
macOS and Windows, MIT. Tested in Ableton Live 12.4.16 on macOS and 12.4.17
on Windows.

**Update to the latest version.** Before 0.1.3 it does not start in Live on
Windows. 0.1.1 and 0.1.0 let any web page open in a browser read the set and
change it, and 0.1.2 and 0.1.3 still let a page read it, if it is served under
a domain name that leads to this computer. 0.1.4 refuses both (Settings, **Web
pages**).

## How to install

You need macOS or Windows and Ableton Live 12.1 or later. It is tested in
Live 12.4.16 on macOS 15.7.7 and in Live 12.4.17 on Windows; the versions
between 12.1 and those are not tested. Live 12.0 cannot run it: its Python is
3.7 (seen in Live 12.0.5), and the script needs 3.11. You do not need to
install Python or anything with `pip`: Live runs the script with its own
Python, and every package the script needs is in its folder.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/install-dark.png">
  <img src="docs/img/install.png" width="760" alt="The install in seven steps: download the zip, unzip it to one folder named LiveOSCQuery, quit Live, move the folder into ~/Music/Ableton/User Library/Remote Scripts, start Live and pick LiveOSCQuery as a Control Surface, allow incoming connections if macOS asks, and open the app at localhost:7120/app/.">
</picture>

1. **Download** `LiveOSCQuery-<version>.zip` from the
   [Releases](https://github.com/gluon/LiveOSCQuery/releases) page.
   The same archive can be built from a clone of this repository with
   `python3 tools/package.py`, which writes `dist/LiveOSCQuery-<version>.zip`
   ([docs/DEVELOPMENT.md](docs/DEVELOPMENT.md), A release).
2. **Unzip it** (double-click it in the Finder). It holds one folder,
   `LiveOSCQuery`, with `__init__.py`, `Open the app.html`, `app`, `web`,
   `vendor`, `docs` (this README's images), `LICENSE.md`, `THIRD-PARTY.md`, `README.md` and
   `CHANGELOG.md` inside. Keep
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
7. **Open the app.** Type `myliveset.local` in a browser, on this computer, a
   phone or a tablet of the same network. The clips of your set are there: it
   works. The script also writes the address in Live's status bar a few seconds
   after it starts, where a message of Live's own may hide it. If the name does not open, on this computer go to
   <http://localhost:7120/app/>, or double-click `Open the app.html` in the
   `LiveOSCQuery` folder; its button **Phone / Tablet** shows a QR code for a
   phone or a tablet.

   Without the app, from the Terminal:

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
LiveOSCQuery: LiveOSCQuery 0.5.1
LiveOSCQuery: serving LiveOSCQuery: HTTP and WebSocket on port 7120, OSC over UDP on port 7121, started in ... ms
LiveOSCQuery: app: http://localhost:7120/app/
LiveOSCQuery: short address: http://myliveset.local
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

**Tested in Live 12.4.17** on 2026-12-24, with 0.1.3: the script loads and
serves, and from a Mac of the same network it is found by name, read over
HTTP and written over OSC. Not yet checked on Windows: a value changed in
Live received by a client over the WebSocket, `settings.json`, and the
OSCQuery Inspector connected to a Live on Windows
([docs/checks/windows.md](docs/checks/windows.md)). 0.2.0
loads and serves there too (2026-12-25): LISTEN over UDP answers and follows,
and writes over UDP still arrive after a client that listened closed. Its
other changes were tried in Live on macOS only. The app of 0.3.0 was not
tried on Windows, nor was 0.4.0.

Live's Python on Windows has no `ctypes`, which the bundled `ifaddr` needs
to list the network interfaces, and up to 0.1.2 the script did not start
there. Since 0.1.3 it reads the machine's addresses through `socket`
instead, and Live's log says so with the line `ifaddr: this Python has no
ctypes`. The interfaces are then named after their address.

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
6. **Open the app**, as in step 7 above. Without it, from PowerShell:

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
| `announcement missing: ...` | the device is not announced over mDNS, for the reason the line gives, and is not found by its name. It still answers over HTTP, the WebSocket and OSC: connect a client to this computer's address and port 7120 |
| `origin refused: ...` or `host refused: ...` | a web page, or a client that used a domain name, was refused ([Settings](#settings), **Web pages**). If it is yours, add its origin, or `"http://<that name>"`, to `allowed_origins` |
| `needs Live 12.1 or later, this Live has Python 3.7` | this Live's Python is too old for the script: Live 12.0 has Python 3.7, and the script needs Live 12.1 or later |
| `short address: port 80 not to be had` | another program of this computer has port 80, a web server for example. The app opens at `myliveset.local:7120/app/` |
| Two Lives on one network | each needs its own `name` in its [settings](#settings), or a client cannot tell which one it follows. [Several Lives on one network](#several-lives-on-one-network) |

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/how-it-works-dark.png">
  <img src="docs/img/how-it-works.png" width="880" alt="Inside Ableton Live, the LiveOSCQuery script reads and writes your set, and its OSCQuery server listens on ports 7120 and 7121. Clients such as Max, TouchDesigner, Chataigne, ossia score, a web browser or any OSCQuery client read the tree over HTTP, get live changes over a WebSocket, and write over OSC. The server announces itself over mDNS, so clients find it by its name, LiveOSCQuery, with no address to type.">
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
  7121 or on the WebSocket; writing a function's address calls it. A client
  with no WebSocket, a plain OSC tool, subscribes over UDP instead
  ([LISTEN over UDP](#a-plain-osc-client-listen-over-udp)).
- **Live's side.** A listener is added in Live only while a client listens to
  that property, and removed when the last one stops. A property Live cannot
  watch is read again at Live's tick instead. A write is applied on Live's
  own thread.

## The app

The script serves a control app for a tablet or this computer, on the HTTP
port, at `/app/`: nothing to install on either side. The app is the surface
of [`web/surface.html`](web/README.md#a-surface-of-ones-own): its pages hold
the clips and scenes, the steps of the MIDI clip open in Live, the mixer and
the device selected in Live, as blocks, beside any control taken from the
set. **Edit** changes them: add, move, size, take away.

<img src="docs/img/app.png" width="800" alt="The app on its page Clips: a row of dials for the device selected in Live, then the clips of eight tracks in their colours, the scenes on the right and a stop pad under each track. In the bar, Play and Edit, the pages Clips, Steps, Mixer and Device, Undo, the tempo, the transport and Phone / Tablet.">

The name of a track, above its clips or on its strip of the mixer, selects it
in Live, and the dials follow. The tempo in the bar is dragged up and down, or
typed. **Edit a clip**, then a clip, opens it in Live and in Steps.

The page **Arrangement** has the locators as large buttons: touch one, and Live
goes there, at its launch quantization while it plays. Under them, each track's
clips along the time: a finger slides the view, two zoom, the ruler is a place to
go to at once, and a clip that is touched opens in Live and in Steps. **Back**
lights up when clips launched in the Session have taken over the arrangement.
**Add scenes** builds one from the Session: each scene that is touched is copied
after the last clip, with a locator of its name, and **All, in order** copies them
all. One Undo takes back what one touch has added.

<img src="docs/img/app-arrangement.png" width="800" alt="The page Arrangement: eight locators as buttons, from Intro to Outro, the one that plays in white; under them a ruler with the bars and the loop, and the clips of eight tracks in their colours, with the playhead.">

Two of its controls move more than one address: a **Macro**, one dial for
several parameters, each over its own part of its range, in either direction,
and an **XY pad**, one finger on two axes. A whole move is one Undo in Live.

<img src="docs/img/app-pad.png" width="800" alt="A page made in Edit: an XY pad named Filter at X 62 %, Y 66 %, two macros named Build and Space, a dial, five volumes, and the clips of the set.">

It fits a phone too:

<img src="docs/img/app-phone.png" width="720" alt="Three pages on a phone held upright: Clips with three tracks and their scenes, Mixer with five tracks, Device with dials two by two.">

The button **Phone / Tablet**, in the bar at the top, opens `/app/tablet`. On the
computer that runs Live, it shows the address to open on a phone or a tablet
and its QR code, by its short name (`http://myliveset.local`); under "It does not open?",
by this computer's addresses on the local network, each with its own code;
virtual interfaces (VPN, virtual machines, containers) are left out. Opened
from another machine, that page names no address.

The surfaces are kept in the set, at `/live/surfaces`, whole, blocks
included: a surface made on the computer is on the tablet that opens the same
set, and a change on one is on the others at once. Live does not count a
change of surface alone as a change of the set: it closes the set without a
question, and Cmd-S writes nothing (Live 12.4.16). So each browser also keeps
a copy of the last surface it showed for the file of a set: when the set comes
back with an older one, or none, the copy comes back, and the page says so.
With a script older than 0.3.0, a surface is kept in the browser. A surface
with an XY pad needs 0.4.0: the app of 0.3.0 saves it back without its axes. An app
older than the page Arrangement leaves that block out.

The files of the app are read into memory when the script starts, and no
path from a client reaches the disk. Every answer of the app carries a
`Content-Security-Policy` that allows its own files only: no script or style
is written in a page, and a name read from the set (a track, a clip, a
device) is shown as text. `"app": false` in the settings turns it off alone;
with `"network": "this machine"`, no tablet reaches it.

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
  "track_guid": true,
  "allowed_origins": [],
  "app": true,
  "short_name": "myliveset"
}
```

| Key | Default | What it takes |
| :- | :- | :- |
| `name` | `LiveOSCQuery` | the name announced over mDNS and in `HOST_INFO`: 1 to 63 bytes, no dot. Two Lives on one network [need two names](#several-lives-on-one-network) |
| `http_port` | `7120` | HTTP and WebSocket: a whole number from 1024 to 65535 |
| `osc_port` | `7121` | OSC over UDP: the same, not the HTTP port |
| `network` | `all` | `"all"`: any machine on the network connects and finds the device by name. `"this machine"`: only clients on this Mac |
| `track_guid` | `true` | `true`: a track's identity, `/tracks/<n>/guid`, is stored in the set the first time a client reads it by its own address (`GET /tracks/<n>/guid?VALUE`); reading the tree or a `LISTEN` stores nothing. Live saves it only with a change it counts: a guid alone is lost at close. `/tracks/<n>/guid_from_file` reads `true` when the guid was read from the saved set. `false`: nothing is stored, and neither address is served |
| `allowed_origins` | `[]` | web pages that may connect besides this computer's, each as its origin: `"https://example.org"`, `"http://studio.local:8080"` (a scheme, a host, a port at most). Each one's host is also a name a client may reach the device by (the `Host` header) |
| `app` | `true` | `true`: the app is served at `http://<this computer>:7120/app/`. `false`: `/app/` answers 404, and the rest is served as before |
| `short_name` | `myliveset` | what one types in a browser of the network to open the app, `myliveset.local`: 1 to 60 small letters, digits and hyphens. If another computer has the name, this one [adds `-2`](#several-lives-on-one-network). It takes port 80, for that alone; if another program has it, the port is typed too: `myliveset.local:7120/app/`. `""`: no short name, and port 80 is left alone |

**Web pages.** A native client (Max, TouchDesigner, the OSCQuery Inspector, a
Python script) sends no origin and is always answered. A web page's browser
sends the page's origin; the device answers it over HTTP and the WebSocket
only if it is a page of this computer (`localhost`, `127.0.0.1`, `[::1]`),
a page served at the device's own IP address, or one of `allowed_origins`,
or a page whose origin is the very name and port the request was sent to,
once that name is answered (below): the app opened at
`http://liveoscquery-<computer>.local:7120/app/`; or an app installed on an
iPhone or an iPad (`capacitor://localhost`, which no page in a browser can
send). Any other origin, `null` included, is answered 403, and the first refusal of
each origin in a minute is a line in Live's log: `origin refused: <origin>`.

The device also checks the name a request was sent to, the `Host` header,
on HTTP and the WebSocket: a page served under a domain name that leads to
this computer sends no origin with a request to its own site, but the name
is in its `Host`. A request is answered if it has no `Host`, or if its host
is an IP address (an IPv6 one in brackets), `localhost`, a name in `.local`,
this computer's own name, or the host of one of `allowed_origins`; port,
case and a final dot do not count. Any other host is answered 403, and the
first refusal of each in a minute is a line in Live's log: `host refused:
<host>`. A native client that reaches the device by a domain name of yours
needs that name in `allowed_origins`, as `"http://studio.example.org"`.

Save it as UTF-8 (UTF-16 is read too). There is no file until you write one, and every key may be left out: a key
left out keeps its default. The file is read when the script starts: when Live
starts, or when you set the LiveOSCQuery row to None and back to LiveOSCQuery.
What was read is the first `settings:` line in Live's log. A file that is not
JSON, a key it does not know or a value it does not take is said in the log,
and the default is used for it: the script starts in every case.

### Several Lives on one network

A class, a duo, a studio with two computers: each Live serves its own set, and
nothing is shared between them.

With no settings, the first Live to start is `myliveset.local`, the next
`myliveset-2.local`, then `-3`. The order is the one of the day, so the same
computer may not have the same name tomorrow. The other programs (Max,
TouchDesigner, the OSCQuery Inspector) find a device by its `name`, and a name
already on the network is not announced twice: the second Live is served, but
not found by them.

So give each computer its own two names, once, in its `settings.json`:

```json
{
  "name": "Live Studio",
  "short_name": "studio"
}
```

```json
{
  "name": "Live Stage",
  "short_name": "stage"
}
```

Then `studio.local` opens the app of the first and `stage.local` the one of the
second, from any browser of the network, and each is listed under its name in
the other programs. Choose LiveOSCQuery again in Live's settings, or restart
Live, for the file to be read.

- **Which Live is it?** The address in the browser says it: `studio.local:7120`.
- **Two Lives open on one computer**: only the first is served. The other waits
  for the ports, and is served when the first one closes.
- **Names in `.local` stay on the local network**: they do not go through a
  router, and nobody reaches Live by them from the Internet.
- **No code is asked.** Whoever is on the network and knows the name can control
  that Live. In a venue or a school, use a network of your own, or
  `"network": "this machine"` when no phone nor other computer has to reach it.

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
| `/live/start_playing`, `/live/stop_playing`, `/live/undo`, `/live/create_midi_track`, `/live/delete_track`, … | Live's functions, written to call them (`ACCESS` 2, no value). One that creates, deletes or edits is one Undo in Live |
| `/live/tracks/0`, `/live/tracks/1`, … | the tracks, in Live's order |
| `/live/return_tracks/0`, … | the return tracks |
| `/live/master_track` | the main track |
| `/live/scenes/0`, … | the scenes |
| `/live/view`, `/live/groove_pool` | the song's view and its groove pool |

**A MIDI clip's notes**, at `/live/tracks/0/clip_slots/0/clip/notes`: one
JSON string, `{"notes": [...]}`, each note with the fields of Max's
`get_notes_extended` (`note_id`, `pitch`, `start_time`, `duration`,
`velocity`, `mute`, `probability`, `velocity_deviation`,
`release_velocity`). It is read only by a `GET` of that address, never with
the tree: the tree shows the leaf without its value. Writing it replaces
every note of the clip, all or nothing, in one undo step in Live; `note_id`
is ignored, Live gives the notes new ones, and only `pitch`, `start_time`
and `duration` are required. A document that is not JSON, or a note out of
its range, changes nothing and is said in Live's log. For tools without
JSON, `/live/tracks/0/clip_slots/0/clip/add_note` takes `pitch start_time
duration velocity mute` and adds one note. A large clip is read over HTTP
and written over the WebSocket: over UDP, a datagram holds 9,216 bytes at
most from a Mac, about 58 notes (measured: 60 notes make 9,352 bytes).

```bash
curl -s "http://127.0.0.1:7120/live/tracks/0/clip_slots/0/clip/notes?VALUE"
oscsend 127.0.0.1 7121 /live/tracks/0/clip_slots/0/clip/add_note fffff 60 0 1 100 0
```

**A device parameter's text**: `/live/tracks/0/devices/0/parameters/3/value_text`
is the value as Live shows it, `1.20 kHz`, and follows the value: a client
that listens to it receives the new text at each change. `value_items`, on a
quantized parameter only, is the names of its values as a JSON array,
`["Low", "High", "Band", "Notch"]`. Both are read only by a `GET` of their
address, never with the tree, and are read only.

```bash
curl -s "http://127.0.0.1:7120/live/tracks/0/devices/0/parameters/3/value_text?VALUE"
```

**The arrangement**: `/live/tracks/0/arrangement` is every clip of a track in the
arrangement, as a JSON string, `{"clips": [{"name": "Verse", "start_time": 32.0,
"end_time": 96.0, "color": 3847625, "muted": 0, "is_midi_clip": 1}, ...]}`, in
beats. The clip at place 2 is the object `/live/tracks/0/arrangement_clips/2`,
with all its properties. Read only, by a `GET` of this address, never with the
tree; a client that listens to it receives the new text about half a second
after a change. A group, a return and the main track have none. The locators are
`/live/cue_points/<n>`: `name`, `time`, and `jump`, that goes there, at the launch
quantization while Live plays. Live numbers them in the order they were made: sort
them by `time`.

```bash
curl -s "http://127.0.0.1:7120/live/tracks/0/arrangement?VALUE"
oscsend 127.0.0.1 7121 /live/cue_points/2/jump
```

Three functions write it, times in beats: `/live/tracks/0/duplicate_clip_to_arrangement`
takes the address of a clip, of the Session or not, and a time;
`/live/tracks/2/create_audio_clip`, on an audio track, the absolute path of a file of the
computer that runs Live, and a time; `/live/scenes/0/duplicate_to_arrangement` copies a
scene, and takes nothing, or a time (below 0: after the last clip), then a length (0:
the longest clip of the scene, in whole bars). Clips that loop are repeated to that
length. A locator with the scene's name is made at its start; none while Live plays,
since Live makes one only at the position that plays. The copy is made about a tenth of a
second after the call, and what is sent next, an edit, an Undo or Play, waits for it. What a copy falls on is replaced, as in
Live. Between `/live/begin_undo_step` and `/live/end_undo_step`, several are one Undo.

```bash
oscsend 127.0.0.1 7121 /live/tracks/0/duplicate_clip_to_arrangement sf /live/tracks/0/clip_slots/0/clip 32
oscsend 127.0.0.1 7121 /live/scenes/0/duplicate_to_arrangement
oscsend 127.0.0.1 7121 /live/scenes/1/duplicate_to_arrangement ff 64 32
```

**The scale**: `/live/scale_intervals` is the scale chosen in Live, as half
steps from the root in a JSON array, `[0, 2, 4, 5, 7, 9, 11]` for Major; a
clip has its own, `<clip>/scale_intervals`. Read only, read with the tree,
and followed: a client that listens to it receives the new scale at each
change. With `root_note` and `scale_name`, a client needs no table of
scales of its own.

```bash
curl -s "http://127.0.0.1:7120/live/scale_intervals?VALUE"
```

**The selection, and every reference to another object**, is the address
of that object: `/live/view/selected_track` reads `/live/tracks/3`, an empty
string when nothing is selected. `selected_scene`, `detail_clip`,
`highlighted_clip_slot`, `selected_chain`, `selected_parameter` under
`/live/view`, and `/live/tracks/0/view/selected_device`, likewise. A client
that listens receives the new address when the selection changes in Live,
and also when the selected object moves (a track inserted before it); write
an address to select its object, where Live lets it be set
(`selected_parameter` and a track's `selected_device` are read only: select a
device with `select_device`). An address that names no object of the tree
changes nothing and is said in Live's log; so is an object of the tree that
Live does not publish here, which reads as an empty string.

```bash
oscsend 127.0.0.1 7121 /live/view/selected_track s /live/tracks/2
```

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

[`examples/`](examples/README.md), in the repository, holds small programs to
open and change: a mixer, the selected device and a grid of clips and steps in
web pages, patches for Max, a fade and a clip that changes by itself in Python.

To write a web page of your own, [`web/oscquery.js`](web/README.md) is an
OSCQuery client in one file, with no dependency.

### The OSCQuery Inspector

Start the [OSCQuery Inspector](https://github.com/gluon/oscq-inspector):
`LiveOSCQuery` appears in its list of devices, found over mDNS. Open it to
browse the tree, read values and write them. This is the quickest check that
the device works.

### Python

With prism-oscquery 0.7.3 (MIT), the OSCQuery library bundled under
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

To run it with the copy bundled in the release, or in a clone of this
repository, put its packages first on `sys.path` (Python 3.11 or later, which
the bundled packages require):

```python
import sys
folder = "/path/to/LiveOSCQuery"          # the folder of the release zip, or the clone
for p in ("vendor/prism-oscquery/src", "vendor/websockets", "vendor/zeroconf", "vendor/ifaddr"):
    sys.path.insert(0, f"{folder}/{p}")
```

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

### A plain OSC client: LISTEN over UDP

A tool that sends and receives OSC over UDP, with no WebSocket (a Max patch
with `udpsend` and `udpreceive`, a controller app, a script), subscribes to
an address by sending, to port 7121:

```
/oscquery/listen  <address> <port>
/oscquery/ignore  <address> <port>
```

`<address>` is any address that holds a value, `/live/tempo` or
`/tracks/1/volume`; `<port>` is the UDP port the tool receives on (left out,
the port it sent from). The device sends the value it holds at once, then
each change, as OSC messages to the IP address the command came from, never
to another one, on that port. A subscription lasts 60 s: send the same
`/oscquery/listen` again within that time to keep it, which also sends the
value held again. `/oscquery/ignore` ends it at once.

```bash
oscsend 127.0.0.1 7121 /oscquery/listen si /live/tracks/0/mixer_device/volume/value 9000
oscdump 9000        # the volume now, then each change (oscsend and oscdump come with liblo)
```

- **Its own writes come back to it.** A value written over UDP carries no
  client: the device cannot tell it comes from the subscriber, and sends the
  subscriber the value Live holds after its write, as to every other
  listener: during a drag, each value Live holds, about 50 a second for 60
  written ([docs/checks/fader.md](docs/checks/fader.md)). A WebSocket client
  gets no such echo.
- **One Live listener**, as for the WebSocket clients: a property listened
  to by a WebSocket client and by two UDP subscribers has one listener in
  Live, removed when the last of them stops or its subscription expires, or
  when the object leaves Live.
- **An object that moves keeps its subscription.** A track inserted before
  it renumbers it: its values then come with their new address
  (`/live/tracks/1/...`), which is the one to renew.
- **Bounded**: 64 destinations (IP address and port) and 4,096 addresses at
  once; past them, a subscription is refused, with a line in Live's log.
  With `"network": "this machine"` only this computer can subscribe.
- **Datagrams**: each value is one plain OSC message in its own datagram,
  never a bundle, so that the simplest OSC receiver reads it. A value longer
  than 9,216 bytes is not sent, with a line in Live's log: that is the most macOS sends in one
  datagram by default (`net.inet.udp.maxdgram`, measured: 9,217 bytes give
  `Message too long`). Read such a value over HTTP. The same limit applies to
  what a client sends from a Mac.

`/oscquery/listen` is this project's, declared as `UDP_LISTEN` in
`HOST_INFO`; it is not in the OSCQuery proposal.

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

- **Windows: tested in Live 12.4.17, not yet in full.** The script loads,
  serves, is found by name and is read and written from another machine;
  not yet checked on Windows: a value changed in Live received by a client
  over the WebSocket, `settings.json`, and the OSCQuery Inspector connected
  to a Live on Windows
  ([docs/checks/windows.md](docs/checks/windows.md)). Of the changes of
  0.2.0, only LISTEN over UDP is tried in Live there. Live's Python on
  Windows has no `ctypes`: the addresses to announce on are read through
  `socket` there, and the interfaces in the log are named after their
  address. An announcement that fails does not stop the server: it answers
  by address and port.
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
- **Optional arguments are not in the tree**: `TYPE` names the required ones.
  A function takes its optional arguments if they are sent, in Live's order,
  else Live's defaults apply, listed below.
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
  core's own test, outside Live, and in Live a recall of 4,814 values from
  the OSCQuery Inspector arrived whole, twice (0.1.1, 2026-12-23). A recall
  much larger than that can still fill the buffer: send it over the WebSocket
  (binary frames, on port 7120), where the system does not drop it, or pace
  it over UDP. A recall over the WebSocket was not measured.
- **The whole tree of a very large set takes about 10 s to read.** On a set
  of 26 tracks and 127 Max for Live devices (1,353,546 leaves), `GET /` is
  268.8 MB and took 12.5 to 13.1 s on 0.1.0, 9.8 to 10.3 s since 0.1.1
  (2026-12-22, three reads, no client): about 3 s for Live to read again the
  1.05 million values it does not keep up to date, about 4 s to write the
  JSON, the rest to send it. Those values are read again on purpose: a `GET`
  serves fresh values, never stale ones to save time. The OSCQuery Inspector
  and libossia's client now count the server's silence, not the whole read,
  so 10 s no longer cuts them (not measured here). On 2026-12-21, Max 9.2.1
  with a work build of the ossia package found the device by name, then refused this tree: "the body is larger than
  268435456 bytes" ([docs/checks/max.md](docs/checks/max.md)). The `ossia`
  package of Max's Package Manager was not tried on a tree of this size.

## Tested versions

| | |
| :- | :- |
| Ableton Live | 12.4.16 (its Python 3.11.6). The figures above were measured in it, on 0.5.3; those of 0.4.0, in `docs/`, in 12.4.6 |
| macOS | 15.7.7, Apple M1 Max |
| Clients | a Python client, the bundled prism-oscquery: the figures above come from its 0.5.3 client, those of 0.4.0 in `docs/` from its 0.4.0 client. The OSCQuery Inspector: found, connected and worked, by hand, 2026-11-17. A Max client with the `ossia` objects, on 0.5.3, 2026-11-22: found by name, connected, listened to `/tempo`, wrote it and followed a change made in Live, in a run with nobody in Max; not checked on the load set ([docs/checks/max.md](docs/checks/max.md)) |
| Chataigne | 1.10.4, on 0.3.0 in Live 12.4.16, 2026-12-27: found by name, connected by the address typed (`127.0.0.1`, port 7120), took the OSC port 7121 from `HOST_INFO` by itself, read the whole tree, wrote `/tracks/1/volume` (-20, Live showed -20.0 dB) and followed it, through `LISTEN`, when it was moved in Live (-6, then 0). It connected again by itself after another set was opened |
| ossia score | 3.9.1, on 0.3.0 in Live 12.4.16, 2026-12-27: found by name in its Add device list. With the host it fills, `http://127.0.0.1:7120`, it read the tree and wrote `/tracks/1/volume` (-20, Live showed -20.0 dB), but kept no WebSocket and did not follow a change made in Live. With the host typed as `ws://127.0.0.1:7120`, it kept a WebSocket, listened to the addresses open in its Device Explorer and followed the volume when it was moved in Live (-6, then 0) |
| VDMX | VDMX5 1.0.14, on 0.3.0 in Live 12.4.16, 2026-12-27: found by name in its OSCQuery Browser, read the tree and wrote `/tracks/1/volume` with the browser's slider (Live showed -45.556 dB). It did not follow: the browser sends no `LISTEN`, and its slider stayed put when the volume was moved in Live. A VDMX control bound to the address was not tried |
| TouchDesigner | 2022.35280 and 2025.33230 on macOS, the component of [examples/touchdesigner](examples/README.md#ableton-live-in-touchdesigner), on a work build after 0.3.0 in Live 12.4.16, 2026-12-27. In 2022.35280: built with no error, with the channels named as written; volume, pan, mute, solo, meters, tempo, play and position received; a channel `tracks/1/volume` going in moved Live; fire, scene, play and stop; a track added, then deleted, followed with no break in the other channels; still following after 2 minutes, and again after Live was closed and opened. In 2025.33230: built, received, moved Live and fired a clip ([docs/checks/touchdesigner.md](docs/checks/touchdesigner.md)) |
| Windows | Ableton Live 12.4.17 (its Python 3.11.6), 0.1.3, 2026-12-24: loaded, served, found by name and read and written from a Mac of the same network ([docs/checks/windows.md](docs/checks/windows.md)) |

For Chataigne, ossia score and VDMX, the volume was moved in Live through its API, not by hand on the fader, and each app was driven through its own interface on a copy of a set.

Linux has no Live.

## Deviations and extensions

Against the OSCQuery proposal at `e3d8e3b` (line numbers of its `README.md`):

- l. 149, echo: a client does not receive the value Live reports for its own write. It receives the value Live holds only when that value differs from what it wrote (a bound, a refusal), for its last write of that address, whether it listens or not. Every other listening client receives every change, during a gesture too. The proposal sends a written value to every listening client, the writer included. This is the core's own rule since prism-oscquery 0.5.0 (`applied()`), no longer written here.
- l. 158 to 167: followed. A structure change gives one `PATH_REMOVED`, `PATH_RENAMED` or `PATH_ADDED` per container, not per method, then one `PATH_CHANGED` with the highest common path of the batch (l. 160). The core's `ATTRIBUTES_CHANGED` after `PATH_ADDED` is not sent for these containers.
- l. 96 to 101: Live functions are methods with `ACCESS` 2 and no `VALUE`; `?VALUE` on them is 204. A function without required argument has `TYPE` `I`; one with required arguments has the `TYPE` of their values. Writing calls it.
- l. 103: numbers have a `RANGE` only where Live gives one (a device parameter's value, the song's tempo, a scene's tempo). A `RANGE` says what a client may write, and a write is bounded to it; a value Live reports is published as Live reports it, even outside the range (a scene with no tempo of its own reads -1). A string Live takes only certain values of carries them as `RANGE` `VALS` (`scale_name`), when the object model table was built in the Live that is running.
- l. 107, `DESCRIPTION`: a container carries the Live object's name when it has one, under `/live` and in the schema. It follows the name: an object renamed in Live gets its new `DESCRIPTION`, and the clients connected receive it as `ATTRIBUTES_CHANGED`. A device parameter keeps the name read when it was published (a rack's renamed macro), since a listener on every parameter's name would cost a large set too much. A function with required arguments carries a description written in this project, which names its arguments and their units (`app/descriptions.py`). Properties and functions without required argument carry none. Live's docstrings are not published; they stay in `app/lom_table.json`.

Not published:

- Functions that only return a value, since OSCQuery has no return value; their addresses answer 404. Clip: `automation_envelope`, `get_all_notes_extended`, `get_selected_notes`, `get_selected_notes_extended`, `beat_to_sample_time`, `sample_to_beat_time`, `seconds_to_sample_time`, `note_number_to_name`. Sample: `beat_to_sample_time`, `sample_to_beat_time`, `gain_display_string`. DeviceParameter: `str_for_value`. SimplerDevice: `guess_playback_length`. Song: `get_beats_loop_length`, `get_beats_loop_start`, `get_current_beats_song_time`, `get_current_smpte_song_time`, `is_cue_point_selected`. WavetableDevice: `get_modulation_target_parameter_name`, `get_modulation_value`, `is_parameter_modulatable`. MaxDevice: `get_bank_count`, `get_bank_name`, `get_bank_parameters`, `get_value_item_icons`. PluginDevice: `get_parameter_names`.
- Optional arguments are not in `TYPE`: a function takes them if they are
  sent after the required ones, in Live's order, of the types Live's
  signature gives (ClipSlot `fire`: record length in beats, launch
  quantization, force legato; Song.View `select_device`: whether to appoint
  the device). A call with more arguments than the function takes, or fewer
  than it requires, is said in Live's log. Not sent, Live's defaults apply:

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
  | Song.View `select_device` | the device is appointed to the control surface |

- Properties whose values have no OSC type here (vectors of strings, routing objects), and functions with arguments of several types, such as Song `move_device` (a device, a target, an index), but for the two that write the arrangement (counted in `tools/live.py stats`, `tree.unpublished`). A reference to another object is published as that object's address (What is exposed).

A function that takes a Live object takes its address, a string: `select_device`
under `/live/view`, `duplicate_clip_to` on a clip slot, `delete_clip` on a
track, `clear_envelope` and `create_automation_envelope` on a clip,
`select_envelope_parameter` on a clip's view, `export_to_clip_slot` on a
Looper, `add_parameter_to_modulation_matrix` on a Wavetable. Its `TYPE` is
`s`. An address that names no object of the tree, or an object of a kind
Live refuses there, is said in Live's log.

```bash
oscsend 127.0.0.1 7121 /live/view/select_device s /live/tracks/1/devices/0
oscsend 127.0.0.1 7121 /live/tracks/0/clip_slots/0/duplicate_clip_to s /live/tracks/0/clip_slots/1
```

Coming from AbletonOSC: its addresses and LiveOSCQuery's side by side, and
what it does that LiveOSCQuery does not, in
[docs/coming-from-abletonosc.md](docs/coming-from-abletonosc.md). The same for
TDAbleton, in [docs/coming-from-tdableton.md](docs/coming-from-tdableton.md).

Extensions of this project, declared in `HOST_INFO`: `UDP_LISTEN`, a
subscription over UDP with `/oscquery/listen` and `/oscquery/ignore` on the
OSC port ([LISTEN over UDP](#a-plain-osc-client-listen-over-udp)).

Extensions served, declared in `HOST_INFO`: `PEERS` and `CLIENT_NAME`, `ATTRIBUTES_CHANGED`, `OSC_STREAMING` with `START_OSC_STREAMING`, and the bundled library's own. They come from that library, which documents each of them in `vendor/prism-oscquery/README.md`, Extensions. A client that uses none of them loses nothing but those.

## Status

LiveOSCQuery 0.5.1 was released on 2026-12-30, the same day as 0.5.0: a value no
longer stays wrong after a track moves while a client connects, and a clip that Live
records into is red in the app. 0.5.0: the arrangement, read and
written, and its page in the app; one Undo takes back what a client creates or
deletes; the device is found on a card with two addresses. 0.4.1, on 2026-12-28, opens the app at `myliveset.local`. 0.4.0, the
same day: what one client moves reaches the others about 50 times a second
instead of 2 to 6, the app has a macro and an XY pad and changes page at once,
and TouchDesigner has its component. 0.3.0, on 2026-12-27, serves an app for a tablet or a phone, under `/app/`, with its
surfaces kept in the set, and publishes the scale chosen in Live. 0.2.0 was released on 2026-12-25: it adds LISTEN over UDP for
clients with no WebSocket, a MIDI clip's notes, the selection as addresses, a
parameter's text, Live objects given as arguments by their address
([docs/checks/0.2.0.md](docs/checks/0.2.0.md) is how to try each change in
Live). 0.1.4 was released on 2026-12-24, the same day as 0.1.3 and 0.1.2,
after 0.1.1 on 2026-12-23 and 0.1.0 on 2026-12-21. 0.1.3 is the first
version that runs in Live on Windows. 0.1.4 checks the `Host` header, so that
a page served under a domain name that leads to this computer is refused, and
says in one line that Live 12.0 is too old.

**What works**, checked by hand in Live (the record:
[docs/acceptance.md](docs/acceptance.md)):

- Live's whole object model published under `/live`, and the common DAW
  schema beside it at the root, both read and written by HTTP, the
  WebSocket and OSC over UDP.
- Found by name over mDNS by the OSCQuery Inspector and by Max's `ossia`
  objects; a client that listens follows changes made in Live, with no echo
  to the client that wrote them.
- Tracks added or deleted in Live appear and go without a
  reconnection; the device follows Live off and on, a restart of Live and a
  network change.
- With 0.2.0: LISTEN over UDP, a clip's notes read, written and taken back by
  one Undo, the selection followed and set, a parameter's text, and functions
  given a Live object by its address, on macOS
  ([docs/checks/0.2.0.md](docs/checks/0.2.0.md)). The three patches for Max
  with its own objects, in both directions.
- With 0.3.0, the app in Live on macOS, on the computer and on two phones,
  an Android one and an iPhone: two clips launched with two fingers, two
  dials moved at once, notes drawn in Steps, and the app back after the
  phone's screen was locked. A surface changed alone, the set closed without
  saving and opened again: the browser's copy came back. Three browser tabs
  loading the app at once changed Live's CPU from 7.5 % to 7.8 % on average.
- With 0.4.0, a parameter moved by one client followed by the others, measured
  in Live ([docs/checks/fader.md](docs/checks/fader.md)), and the TouchDesigner
  component ([docs/checks/touchdesigner.md](docs/checks/touchdesigner.md)).
- With 0.4.1, in Live on macOS: `myliveset.local` opens the app, from the same
  computer and from a phone, comes back when the script is chosen
  again, and port 80 is free once Live is closed.
- With 0.5.0, in Live on macOS: what a client creates, deletes or duplicates is
  taken back by one Undo, for ten of Live's functions, and playing or launching
  adds nothing to the undo history. The page Arrangement: locators, ruler, loop,
  zoom, Back, a clip opened in Live and in Steps. A scene copied into the
  arrangement 60 times, all the scenes 40 times, and 20 times with a group in the
  set: clips, locators and position right, and one Undo for each, every time. With
  500 clips and the page open while Live plays, 1.8 ms of work a tick instead of
  0.1, and Live's CPU the same.
- With 0.5.1, in Live on macOS: a track added, then deleted, while a client
  connects, 20 times out of 20; a track deleted, and each of the 415 leaves of the
  one that takes its place read right by its own address; a clip red in the app while
  Live records into it. A preset recall over UDP again: 4,835 values sent twice, none lost.
- The release archive installs and loads; each setting of `settings.json` is
  read.
- On Windows, in Live 12.4.17 with 0.1.3: the script loads and serves, and
  from a Mac of the same network it is found by name over mDNS, its tempo
  read over HTTP and written over OSC on UDP, the change seen in Live. With
  0.2.0, LISTEN over UDP, also after a client that listened closed
  ([docs/checks/windows.md](docs/checks/windows.md)).
- A preset recall from the OSCQuery Inspector over UDP: 4,814 values
  captured, then written back twice, each write applied or refused by Live
  with its line in the log, none lost (0.1.1,
  [docs/checks/recall-0.1.1.md](docs/checks/recall-0.1.1.md)).

**What it is tested on**: Ableton Live 12.4.16 on macOS 15.7.7 (Apple M1
Max), with the bundled Python client, the OSCQuery Inspector and Max 9 with
the `ossia` package; Ableton Live 12.4.17 on Windows, with clients on a Mac
of the same network. About 490 unit tests run outside Live, against a
stand-in for it. The figures of [Performance](#performance) were measured
in Live.

**What is not tested, or does not pass yet**:

- Windows: not yet checked there: a value changed in Live received by a client
  over the WebSocket, `settings.json`, the OSCQuery Inspector connected
  to a Live on Windows
  ([docs/checks/windows.md](docs/checks/windows.md)), the app, and what is
  new since 0.4.0. Linux has no Live.
- In the app, the arrangement moved and zoomed with fingers, in Live: tried in a
  browser's emulation only.
- The app on a tablet for 30 minutes without a break: not tried.
- The short name of 0.4.1, `myliveset.local`: not tried with Live on Windows, nor
  with two computers on one network (in a test on one machine, the second name is
  `myliveset-2`). Its message in Live's status bar was not seen: Live's own
  notice of an update was there.
- From another machine, only a Mac reading and writing a Live on Windows
  over HTTP and OSC is checked. TouchDesigner was tried on the Mac that runs
  Live, not from another machine.
- A large set: the whole tree of a set of 1.35 million leaves is read in
  about 10 s. A work build of the ossia package refused it; the package of
  Max's Package Manager was not tried on it ([Limits](#limits)).
- The changes of 0.2.0 other than LISTEN over UDP, in Live on Windows: a
  clip's notes, the selection, a parameter's text, functions given a Live
  object.
- Which version of the `ossia` package the Max checks of 2026-11-22 and
  2026-12-24 used: not established. "Max 9 with the `ossia` package" above
  rests on them and on the work build of 2026-12-21.
- A recall keeping the tracks' automatic names: fixed in 0.1.1 for a write
  at the schema's `/tracks/N/name` too, tested outside Live and not yet seen
  in Live (it was seen for the return tracks).

The core is prism-oscquery 0.7.3 (MIT), bundled under
`vendor/prism-oscquery` from its tag `v0.7.3`. The history of each phase, with its figures, is in
[docs/phase1.md](docs/phase1.md), [docs/phase2.md](docs/phase2.md),
[docs/phase3.md](docs/phase3.md) and [CHANGELOG.md](CHANGELOG.md).

## Development

The linked install, reload, the tools, the benches and the tests:
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Contributing

Reports and questions are welcome as
[issues](https://github.com/gluon/LiveOSCQuery/issues). Before a pull request,
read [CONTRIBUTING.md](https://github.com/gluon/LiveOSCQuery/blob/main/CONTRIBUTING.md):
the change is agreed in an issue first. The project has a
[code of conduct](https://github.com/gluon/LiveOSCQuery/blob/main/CODE_OF_CONDUCT.md).

## Third-party code

Copied unmodified under `vendor/`, each with its own license:

- `vendor/prism-oscquery`: prism-oscquery 0.7.3 (MIT), the tree of its tag `v0.7.3` (`4ca17b8`).
- `vendor/websockets`: websockets 17.4 (BSD-3-Clause), pure Python, built with `BUILD_EXTENSION=no`.
- `vendor/zeroconf`: zeroconf 0.154.0 (LGPL-2.1-or-later), pure Python, built with `SKIP_CYTHON=1`.
- `vendor/ifaddr`: ifaddr 0.2.0 (MIT).
- `vendor/cpython-ctypes`: the `ctypes` package of CPython 3.11.14 (PSF-2.0), used only by a Python that lacks it, as Live's does.

The versions satisfy what prism-oscquery 0.7.3 requires, as 0.6.0 to 0.6.4 did: websockets 17 or later, zeroconf 0.151.5 or later, ifaddr 0.2 or later. The sdists' SHA-256: websockets-17.4.tar.gz `09d3939b70df0c8ad2da145ebd50978bccaee1d565e838b0e7921a34d38571eb`, zeroconf-0.154.0.tar.gz `830315497af9bbd75924c2218cd3b64f0bde0e808ee316aabb5d9288836c0c43`, ifaddr-0.2.0-py3-none-any.whl `085e0305cfe6f16ab12d72e2024030f5d52674afad6911bb1eee207177b8a748`.

## License

MIT, Copyright (c) 2026 Julien Bayle, see [LICENSE.md](LICENSE.md). The vendored packages keep their own licenses: [THIRD-PARTY.md](THIRD-PARTY.md).
