# Demo: a device and a client that see each other move

Two scripts, two terminals. `demo_server.py` is a device, `prism-demo`, with a
tone and a colour; `demo_client.py` finds it by its name, shows its values and
plays with them. What moves on one side shows on the other: the client sweeps
the frequency and the hue, and you hear the tone and see the window change; the
device moves `/lfo/value` by itself, and you see it move in the client.

| Parameter | Type | Range | What it does |
|---|---|---|---|
| `/tone/frequency` | float | 55 to 1760 Hz, bounded | the pitch of the tone; 440 at the start |
| `/tone/gain` | float | 0 to 1, bounded | its level; 0.2 at the start |
| `/tone/on` | bool | | the tone sounds; off at the start, on with `--sound` |
| `/color/hue` | float | 0 to 1, bounded | the colour of the window, once around the colour wheel |
| `/lfo/value` | float, read-only | -1 to 1 | a slow sine, 8 s a turn, moved by the device itself |

## Install

Python 3.11 or later. The scripts are in this folder of the repository: clone
it (signed in to the lab's GitLab, see the main README, Installation), and
work in this folder.

```
git clone https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery.git
cd prism-oscquery/examples/demo
python3 -m venv .venv
```

Download the wheel of the
[0.5.0 Release](https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.5.0),
[`prism_oscquery-0.5.0-py3-none-any.whl`](https://gitlab.prism.cnrs.fr/-/project/180/uploads/b6b9e441c8e8c8ede8f1164f76409e8b/prism_oscquery-0.5.0-py3-none-any.whl)
(signed in, in a browser), into this folder, check it against the Release's
`SHA256SUMS` (`shasum -a 256 prism_oscquery-0.5.0-py3-none-any.whl` gives
`ad45934c398e1d6469720b954014aa10b5958479a84ab43b159410946b254c19`; the
wheel of a later Release works the same way, with its own name and checksum),
then:

```
.venv/bin/python -m pip install "./prism_oscquery-0.5.0-py3-none-any.whl[mdns]" numpy sounddevice
```

Each extra is optional, and the demo runs without it:

| Extra | Gives | Without it |
|---|---|---|
| `[mdns]` (zeroconf) | the device announced by its name, the client finding it by its name | the client takes `--host` and `--port` |
| `numpy` and `sounddevice` | the tone, on the default audio output | the device says `audio: off` and runs silent |
| `tkinter` (in the standard library of most Pythons) | the window, with `--window` | the device says `window: off` |

Without any: `.venv/bin/python -m pip install ./prism_oscquery-0.5.0-py3-none-any.whl`.

## Run

In a first terminal, the device, with the tone on from the start:

```
.venv/bin/python demo_server.py --sound --window
```

Without `--sound` it starts silent, and the client's space key turns the tone
on and off.

In a second terminal, the client, which finds it by its name and sweeps:

```
.venv/bin/python demo_client.py --sweep
```

Without the `mdns` extra, or on another machine than the device's, give its
address instead: `demo_client.py --host 127.0.0.1 --port 7110 --sweep`
(the device's IP address from another machine).

Each panel takes the whole terminal while it runs, redrawn from the top as
`top` does, and leaves its last frame there when it stops. The device's
terminal, while the client sweeps:

```
prism-demo: HTTP and WebSocket on port 7110, OSC on 7111, announced as prism-demo
audio: on   window: on

/color/hue             0.10  [##......................]
/lfo/value            -0.33  [########................]
/tone/frequency      253.21  [###.....................]
/tone/gain             0.20  [#####...................]
/tone/on                on

last write from a client: /color/hue 0.10
log: announcement: announced prism-demo
Ctrl-C stops
```

The client's:

```
prism-demo, by its name over mDNS: connected: prism-demo: 5 parameters
sweep: on   keys: f F frequency   g G gain   h H hue   space on/off   s sweep   q quit

/color/hue             0.01  [........................]
/lfo/value            -0.09  [###########.............]
/tone/frequency      220.21  [##......................]
/tone/gain             0.20  [#####...................]
/tone/on                on

log: connected: prism-demo: 5 parameters
```

The sweep takes the frequency from 220 Hz up two octaves and back, and the
hue once around the wheel, in 10 s. Keys, in the client's terminal, without
Enter:

| Key | Does |
|---|---|
| `f`, `F` | frequency down, up a semitone |
| `g`, `G` | gain down, up 0.05 |
| `h`, `H` | hue back, forward 0.05 |
| space | tone on or off |
| `s` | sweep on or off |
| `q` | quit |

Ctrl-C stops either script; closing the window stops the device.

Any OSCQuery client can watch the device too, for example the
[OSCQuery Inspector](https://github.com/gluon/oscq-inspector).

## Options

`demo_server.py`:

| Option | Default | Meaning |
|---|---|---|
| `--name` | `prism-demo` | the device's name |
| `--http-port` | 7110 | HTTP and WebSocket; 0 takes a free port |
| `--osc-port` | 7111 | OSC over UDP; 0 takes a free port |
| `--listen` | every interface | `localhost`, an interface or one of its addresses |
| `--no-announce` | | do not announce the device over mDNS |
| `--sound` | | start with the tone on; off by default |
| `--no-audio` | | no audio output, even with numpy and sounddevice |
| `--window` | | open the window (tkinter) |
| `--seconds` | 0, until Ctrl-C | stop after this time |

`demo_client.py`:

| Option | Default | Meaning |
|---|---|---|
| `--device` | `prism-demo` | the device's name, found over mDNS |
| `--host`, `--port` | | the device's address, instead of its name |
| `--name` | `demo-client` | the name the device shows for this client in `?PEERS` |
| `--sweep` | | sweep from the start |
| `--seconds` | 0, until `q` or Ctrl-C | stop after this time |

When the output is not a terminal (a file, a pipe), each script prints its
whole panel once per second instead of updating it in place.

## How it is made

Only the public API (`docs/api.md`): `OscQueryServer` with `add_float()`,
`add_bool()`, `set()`, `get()` and `on_change()`; `OscQueryClient` with
`parameters`, `get()`, `set()` and `on_status()`. The device moves
`/lfo/value` with `set()` 30 times a second; the panel, the tone and the window
read the values with `get()`. The client writes with `set()`, and draws the
parameters the device publishes, bars from their `RANGE`. Each script is one
file, with its own copy of the panel's code.

## Test

`tests/test_demo.py` starts the device and the client in one process, on this
machine, not announced, with none of the extras: a write of the client (the
sweep, two keys) reaches the device, and a move of `/lfo/value` reaches the
client.

## Limits

Tested on macOS 15 (arm64) with Python 3.11 and 3.14. Not tested on Windows or
Linux; the keys use `termios` on Linux and `msvcrt` on Windows, untested.
