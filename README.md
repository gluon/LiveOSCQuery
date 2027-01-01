# LiveOSCQuery

<img src="docs/img/banner.png" width="900" alt="An Ableton Live set linked to Max, TouchDesigner, Chataigne, ossia score, VDMX, Python and any browser, with the mixer of the set on a phone.">

[![Release](https://img.shields.io/github/v/release/gluon/LiveOSCQuery)](https://github.com/gluon/LiveOSCQuery/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/gluon/LiveOSCQuery/total)](https://github.com/gluon/LiveOSCQuery/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE.md)
[![Ableton Live 12.1 or later](https://img.shields.io/badge/Ableton_Live-12.1%2B-black)](docs/install.md)
[![macOS and Windows](https://img.shields.io/badge/macOS_%7C_Windows-lightgrey)](docs/limits.md)
[![OSCQuery](https://img.shields.io/badge/protocol-OSCQuery-blueviolet)](https://github.com/Vidvox/OSCQueryProposal)
[![Contributor Covenant 2.1](https://img.shields.io/badge/Contributor_Covenant-2.1-4baaaa)](https://github.com/gluon/LiveOSCQuery/blob/main/CODE_OF_CONDUCT.md)

**Your whole Ableton Live set, open to every other program, in both directions.**
Tracks, clips, devices, parameters, scenes, the arrangement: each has an
address that Max, TouchDesigner, Chataigne, ossia score, VDMX, a Python script
or a web page can read, follow and change.

- **Nothing in your set.** One script in Live's folder, and that is all: no device
  on the tracks, nothing to map. Free and open source.
- **Both ways, and only what is asked for.** Live sends nothing until a program
  chooses a value. That value then follows Live, and moves it.
- **Nothing to configure.** Programs find Live on the network by its name and
  read the list of every address, with its type and its range.
- **It follows the set.** A track you create appears, a track you delete goes.
- **Several sets at once.** Two computers that run Live [have two
  names](docs/settings.md#several-lives-on-one-network), and one program plays both.
- **An app for a phone or a tablet comes with it.** Type `myliveset.local` in a
  browser: clips, steps, mixer, device, arrangement. Nothing to install there.

[<img src="docs/img/film.png" width="640" alt="Watch the film: a Live set, and its mixer in the browser of a phone.">](https://youtu.be/0WvMTiwXfIM)

[![Watch on YouTube](https://img.shields.io/badge/Watch_on_YouTube-1_min_49-red?style=for-the-badge&logo=youtube&logoColor=white&labelColor=red)](https://youtu.be/0WvMTiwXfIM)

From the install to the phone.

**Four short films, one for each place**: the arrangement, the studio, the class,
the gallery. [Watch them](https://structure-void.com/tools/liveoscquery/#films), or
follow the [playlist](https://www.youtube.com/playlist?list=PLCa_cSFuylRU).

## How to install

You need Ableton Live 12.1 or later, on macOS or Windows.

1. **Download** `LiveOSCQuery-<version>.zip` from the
   [latest release](https://github.com/gluon/LiveOSCQuery/releases/latest) and unzip it.
2. **Quit Live**, and move the folder `LiveOSCQuery`, whole, into Live's Remote Scripts folder:
   - macOS: `~/Music/Ableton/User Library/Remote Scripts/`
   - Windows: `%USERPROFILE%\Documents\Ableton\User Library\Remote Scripts\`

   Create `Remote Scripts` if it is not there.
3. **Start Live.** In Settings, **Link, Tempo & MIDI**, choose **LiveOSCQuery**
   in a free **Control Surface** row. Leave Input and Output on None.
4. **Allow** incoming connections if macOS or Windows asks.
5. **Open** `myliveset.local` in a browser. Your clips are there: it works.
   If the name does not open: `localhost:7120/app/`, on the computer that runs Live.

A step fails, or you update from an older version:
[Install, update, uninstall](docs/install.md), with
[troubleshooting](docs/install.md#troubleshooting).

## The app

<img src="docs/img/app.png" width="800" alt="The app on its page Clips: a row of dials for the device selected in Live, then the clips of eight tracks in their colours, the scenes on the right and a stop pad under each track.">

Its pages are yours to arrange, and are kept in the set. The button **Phone /
Tablet** shows a QR code to open it on another screen. More, with the
arrangement, macros and the XY pad: [The app](docs/app.md).

## Connect your tools

| With | How | Follows Live |
| :- | :- | :- |
| Max | [patches](examples/README.md#patches-for-max-nothing-to-install) made with Max's own objects, or the [`ossia` package](docs/clients.md#max) | yes |
| TouchDesigner | [a component](examples/README.md#what-you-choose-in-live-as-channels-in-touchdesigner), one file: type a name, it is a channel, both ways | yes |
| Chataigne | its OSCQuery module, address `127.0.0.1`, port 7120 | yes |
| ossia score | Add device, OSCQuery, host `ws://127.0.0.1:7120` | yes |
| VDMX | its OSCQuery Browser, found by name | writes only, in the browser |
| Processing | [a board](examples/README.md#a-board-in-processing), and its connection to copy into your sketch | yes |
| Python | [the client in this repository](docs/clients.md#python), or [two short scripts](examples/README.md#a-fade-in-python) | yes |
| A web page | [`web/oscquery.js`](web/README.md), or [three pages to start from](examples/README.md) | yes |
| Any OSC tool | plain OSC on port 7121, and [LISTEN over UDP](docs/clients.md#a-plain-osc-client-listen-over-udp) | yes |

What was tried, with which version: [Tested versions](docs/limits.md#tested-versions).
To see every address, open the
[OSCQuery Inspector](https://github.com/gluon/oscq-inspector). Or, from a terminal:

```bash
curl -s "http://localhost:7120/live/tempo?VALUE"
oscsend localhost 7121 /live/tempo f 124
oscsend localhost 7121 /live/scenes/0/fire
```

Live's own objects are under `/live`, counted from 0. Beside them, simpler
addresses in usual units: `/transport/tempo`, `/tracks/1/volume` in dB, counted
from 1.

## Good to know

- **Whoever is on your network can control the set.** On a network you do not
  trust, set [`"network": "this machine"`](docs/settings.md). Web pages from
  elsewhere are refused.
- **On Windows**, the script is tested in Live 12.4.17; the app is
  [not tried there yet](docs/limits.md#not-tested-or-not-passing-yet). Tell us if it works.
- **Two computers with Live**: give each [its own name](docs/settings.md#several-lives-on-one-network).
- **Very large sets**: read the part you need, not everything ([limits](docs/limits.md)).

## Documentation

| | |
| :- | :- |
| [Install, update, uninstall](docs/install.md) | every step, Windows, troubleshooting |
| [The app](docs/app.md) | pages, arrangement, macros, phone and tablet |
| [Settings](docs/settings.md) | name, ports, who may connect, several Lives |
| [Examples](examples/README.md) | Max, TouchDesigner, Processing, Python, web pages |
| [Connecting to Live](docs/clients.md) | how it works, Python, Max, plain OSC |
| [What is exposed](docs/addresses.md) | the addresses: clips, notes, arrangement, scale, selection |
| [The common schema](docs/schema.md) | `/transport`, `/tracks`, `/master` |
| [Limits, and what was tested](docs/limits.md) | before a large set or a show |
| [Performance](docs/performance.md) | figures measured in Live |
| [Deviations and extensions](docs/protocol.md) | against the OSCQuery proposal |
| Coming from [AbletonOSC](docs/coming-from-abletonosc.md), from [TDAbleton](docs/coming-from-tdableton.md) | addresses side by side |
| [Changelog](CHANGELOG.md) | what each version brings |

## Contributing

Questions and reports are welcome in the
[issues](https://github.com/gluon/LiveOSCQuery/issues), a setup that works too.
Before a pull request, read
[CONTRIBUTING.md](https://github.com/gluon/LiveOSCQuery/blob/main/CONTRIBUTING.md);
to work on the code, [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## License

Version 0.5.2. MIT, Copyright (c) 2026 Julien Bayle
([Structure Void](https://structure-void.com)), see [LICENSE.md](LICENSE.md).
The packages under `vendor/` keep their own licenses: [THIRD-PARTY.md](THIRD-PARTY.md).
