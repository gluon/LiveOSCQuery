# Install, update, uninstall

The short version is in the [README](../README.md#how-to-install). This page has every step, Windows, and what to do when it does not start.

## How to install

You need macOS or Windows and Ableton Live 12.1 or later. It is tested in
Live 12.4.16 on macOS 15.7.7 and in Live 12.4.17 on Windows; the versions
between 12.1 and those are not tested. Live 12.0 cannot run it: its Python is
3.7 (seen in Live 12.0.5), and the script needs 3.11. You do not need to
install Python or anything with `pip`: Live runs the script with its own
Python, and every package the script needs is in its folder.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/install-dark.png">
  <img src="img/install.png" width="760" alt="The install in seven steps: download the zip, unzip it to one folder named LiveOSCQuery, quit Live, move the folder into ~/Music/Ableton/User Library/Remote Scripts, start Live and pick LiveOSCQuery as a Control Surface, allow incoming connections if macOS asks, and open the app at localhost:7120/app/.">
</picture>

1. **Download** `LiveOSCQuery-<version>.zip` from the
   [Releases](https://github.com/gluon/LiveOSCQuery/releases) page.
   The same archive can be built from a clone of this repository with
   `python3 tools/package.py`, which writes `dist/LiveOSCQuery-<version>.zip`
   ([docs/DEVELOPMENT.md](DEVELOPMENT.md), A release).
2. **Unzip it** (double-click it in the Finder). It holds one folder,
   `LiveOSCQuery`, with `__init__.py`, `Open the app.html`, `app`, `web`,
   `vendor`, `docs` (the README's pages and images), `LICENSE.md`, `THIRD-PARTY.md`, `README.md` and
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
LiveOSCQuery: LiveOSCQuery 0.5.2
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
see [Settings](settings.md).

### On Windows

**Tested in Live 12.4.17** on 2026-12-24, with 0.1.3: the script loads and
serves, and from a Mac of the same network it is found by name, read over
HTTP and written over OSC. Not yet checked on Windows: a value changed in
Live received by a client over the WebSocket, `settings.json`, and the
OSCQuery Inspector connected to a Live on Windows
([docs/checks/windows.md](checks/windows.md)). 0.2.0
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

**Update to the latest version.** Before 0.1.3 it does not start in Live on
Windows. 0.1.1 and 0.1.0 let any web page open in a browser read the set and
change it, and 0.1.2 and 0.1.3 still let a page read it, if it is served under
a domain name that leads to this computer. 0.1.4 refuses both ([Settings](settings.md), **Web
pages**).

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
| `server not started (attempt N), retrying every 2 s` | a port is taken, by another program or another Live. `lsof -nP -i :7120 -i :7121` says which. Quit it, or set other ports in the [settings](settings.md) |
| `curl` answers nothing | no server on that port: read the log for one of the lines above; if you changed `http_port`, use that port |
| `settings: ...` other than `no file` or `read` | the settings file has a fault: the line says which, and the default is used for it |
| Served, but not found by name from another machine | the firewall refused Live (step 6), the settings say `"this machine"`, or the two machines are not on the same network: mDNS does not cross routers. `curl -s "http://<this Mac's address>:7120/?HOST_INFO"` from that machine tells which |
| Found once, lost after a change of network (Wi-Fi, cable, address) | the device is announced again on the new address, `announcement: announced LiveOSCQuery` in the log (in under 5 s in a simulation inside Live; a real change is not checked yet). A client that follows the name finds it again; one that typed the old address does not |
| `WebSocket <address> lost without a closing frame (1006)`, a `WARNING` | a client went without closing its connection: it quit, crashed, lost the network, or moved to another address of this Mac. Nothing to do on Live's side; a client that closes properly gives `closed by the client: 1000`, an `INFO` |
| `client <address> answered nothing for N s: dropped` | the device closed a client silent for 15 s (code 1011): a client that is frozen, or behind a network that went away. It may connect again |
| `announcement missing: ...` | the device is not announced over mDNS, for the reason the line gives, and is not found by its name. It still answers over HTTP, the WebSocket and OSC: connect a client to this computer's address and port 7120 |
| `origin refused: ...` or `host refused: ...` | a web page, or a client that used a domain name, was refused ([Settings](settings.md), **Web pages**). If it is yours, add its origin, or `"http://<that name>"`, to `allowed_origins` |
| `needs Live 12.1 or later, this Live has Python 3.7` | this Live's Python is too old for the script: Live 12.0 has Python 3.7, and the script needs Live 12.1 or later |
| `short address: port 80 not to be had` | another program of this computer has port 80, a web server for example. The app opens at `myliveset.local:7120/app/` |
| Two Lives on one network | each needs its own `name` in its [settings](settings.md), or a client cannot tell which one it follows. [Several Lives on one network](settings.md#several-lives-on-one-network) |
