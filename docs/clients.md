# Connecting to Live

From Max, TouchDesigner, Python or anything that speaks OSCQuery or plain OSC. Programs to open and change are in [examples/](../examples/README.md).

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/how-it-works-dark.png">
  <img src="img/how-it-works.png" width="880" alt="Inside Ableton Live, the LiveOSCQuery script reads and writes your set, and its OSCQuery server listens on ports 7120 and 7121. Clients such as Max, TouchDesigner, Chataigne, ossia score, a web browser or any OSCQuery client read the tree over HTTP, get live changes over a WebSocket, and write over OSC. The server announces itself over mDNS, so clients find it by its name, LiveOSCQuery, with no address to type.">
</picture>

- **One component.** The server runs inside Live, in the control surface
  script. No helper program, no driver, nothing else to start.
- **The tree.** Every object, property and function of Live's Python API is
  an address, under `/live`: `/live/tempo`,
  `/live/tracks/0/mixer_device/volume/value`, `/live/scenes/3/fire`. Beside
  it, at the root, a common schema that does not depend on Live's object
  model: `/transport/tempo`, `/tracks/1/volume` in dB, `/tracks/1/fx/1/params/2`
  from 0 to 1 ([What is exposed](addresses.md)).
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

## Where to start

[`examples/`](../examples/README.md), in the repository, holds small programs to
open and change: a mixer, the selected device and a grid of clips and steps in
web pages, patches for Max, a fade and a clip that changes by itself in Python.

To write a web page of your own, [`web/oscquery.js`](../web/README.md) is an
OSCQuery client in one file, with no dependency.

## The OSCQuery Inspector

Start the [OSCQuery Inspector](https://github.com/gluon/oscq-inspector):
`LiveOSCQuery` appears in its list of devices, found over mDNS. Open it to
browse the tree, read values and write them. This is the quickest check that
the device works.

## Python

With prism-oscquery 0.8.0 (MIT), the OSCQuery library bundled under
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
(see [Deviations](protocol.md)). `get()` gives the value this client holds: since 0.6.0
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

## Max

With the `ossia` objects of the Max `ossia` package: an `ossia.client` with
`connect LiveOSCQuery`, then `ossia.remote` objects on the addresses you want.
Not an `ossia.device`: that object is a device of its own, and one named
`LiveOSCQuery` announces a second device under the same name. Checked with
`ossia.remote /tempo`, 2026-11-22, when the object model was served at the
root; the same address is now `/live/tempo`, or `/transport/tempo` in the
schema: [docs/checks/max.md](checks/max.md).

## Any OSCQuery client

The device is an ordinary OSCQuery server: a client that browses
`_oscjson._tcp` finds it by name, `GET /` gives it the tree, the WebSocket on
the same port carries `LISTEN` and the values, and writes go over OSC to port
7121. The extensions it declares in `HOST_INFO` are listed under [Deviations
and extensions](protocol.md); a client that uses none of them loses nothing but those.

## A plain OSC client: LISTEN over UDP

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
  written ([docs/checks/fader.md](checks/fader.md)). A WebSocket client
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
