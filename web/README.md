# An OSCQuery client for browsers

[`oscquery.js`](oscquery.js): one file, no dependency, nothing to build. It
reads the addresses of an OSCQuery device, listens to values and writes them,
from a web page. MIT, by Julien Bayle.

It knows nothing of Ableton Live: any OSCQuery device will do that serves its
WebSocket on the port of its HTTP, or says where in `HOST_INFO`. It is tested
with LiveOSCQuery, and was tried with a libossia device.

```html
<!doctype html>
<meta charset="utf-8">
<input id="fader" type="range" min="-70" max="6" step="0.1">
<script type="module">
  import { OSCQuery } from "./oscquery.js";

  const live = new OSCQuery("localhost:7120");
  const fader = document.getElementById("fader");

  live.listen("/tracks/1/volume", dB => { fader.value = dB; });
  fader.oninput = () => live.set("/tracks/1/volume", fader.valueAsNumber);
</script>
```

Save it beside `oscquery.js`, serve the folder with `python3 -m http.server
8000`, and open <http://localhost:8000/>: the volume of the first track, in
both directions. LiveOSCQuery refuses a page opened as a file, and one served
by another site: that keeps the sites you visit away from your set.

## What it does

| | |
| :- | :- |
| `new OSCQuery("192.0.2.10:7120")` | connects, and connects again by itself, every 2 s until the device answers. With no address: the host that serves the page. `{ retry: 500 }` as second argument changes the delay, in ms. `{ linger: 20000 }` goes on listening to an address for that time once the page has stopped, so that it has its value at once when shown again |
| `await device.ready` | once connected |
| `device.connected`, `device.info` | whether it is, and what the device says of itself (`HOST_INFO`) |
| `device.listen(address, (value, address) => …)` | the value of now, then each change. Returns the function that stops it. It can be called before the connection, and lasts through the next ones |
| `await device.get(address)` | the value of now; an array if the address has several, `undefined` if it has none or does not exist |
| `await device.description(address)` | what the device says it is: with LiveOSCQuery, the name of the track, the device or the parameter, as it is now. Hundreds at once are quick, on the WebSocket |
| `await device.node(address)` | the description: `TYPE`, `RANGE`, `ACCESS`, `CONTENTS`… `node("/")` is the whole tree, which can be large; `node(address, "RANGE")` is one attribute |
| `await device.set(address, value, …)` | writes, with the type the device states: `set("/tracks/1/mute", 1)` sends a bool. With no value, for an address that is only triggered. `false` if nothing was sent, the device being away |
| `device.close()` | disconnects, for good |

Events, with `addEventListener`: `open`, `close`, and `change` when the
device's addresses change, a track added for instance. `event.detail` is then
the list of the paths concerned. The listeners below them are asked for again
before the event, so an address always gives the value of what it names now.

## Worth knowing

- **A browser cannot look for devices** on the network (no mDNS), nor use UDP.
  The page needs the device's address, and everything goes through HTTP and
  the WebSocket.
- **You do not hear your own writes**: LiveOSCQuery sends a change to every
  client but the one that made it. Show the value yourself when you write it,
  as an `<input>` does.
- **A fader sends many writes.** One per image is enough: keep the last value
  and write it in a `requestAnimationFrame`, as
  [the web mixer](../examples/web/mixer.html) does.
- **Values are read on the WebSocket** (`<address>?VALUE&FULL_PATH`), by `get()` and
  for the first value of `listen()`, which
  is much faster than HTTP when there are many. A device that does not answer
  there is read over HTTP.
- **A page served over `https` cannot reach a device**, which speaks plain
  `http`: browsers refuse it. Serve the page over `http` on your network.
- Two functions are exported for other uses: `encode(address, type, values)`
  and `decode(bytes, (address, values) => …)`, OSC 1.0 messages and bundles.
- Written: `f d i h s S r T F I N`, and several values for an address of type
  `ff`. Read: these, plus `c t m b` and arrays.

## A surface of one's own

[`surface.html`](surface.html) is a page to compose: take what you want from a
set, place it, play it. The script serves it as its app, at `/app/`; to change
it and try it, serve the repository from its root, then open it:

```bash
python3 -m http.server 8000
```

<http://localhost:8000/web/surface.html>, or, on a tablet or a phone of the same
network, `http://<address of that computer>:8000/web/surface.html`.

<img src="../docs/img/app.png" width="800" alt="The surface on its page Clips: a row of dials for the device selected in Live, then the clips of eight tracks in their colours, the scenes on the right and a stop pad under each track. In the bar, Play and Edit, the pages Clips, Steps, Mixer and Device, Undo, the tempo, the transport and Phone / Tablet.">

- The first time, it is ready to play on: pages for the **Clips**, the **Steps**
  of the clip open in Live, the **Arrangement**, the **Mixer** and the **Device** selected in Live.
  They follow the set, whatever its size. Another OSCQuery device gets each of
  its values.
- **Play** and **Edit**, on the left, are the two modes. Edit opens the list of the set: tracks, devices, racks, clips, scenes,
  transport. `+` adds one thing, **Add all** what the list shows, and the filter
  narrows it. An address can be typed there too.

<img src="img/surface-edit.png" width="800" alt="The surface in Edit: on the left, a panel with Add and Surfaces, a filter, the four blocks, the transport and the tracks of the set, each with a plus. On the right, the page Device on its grid, with a corner to size it.">

- Clips, Steps, Arrangement, Device and Mixer are **blocks**, placed and sized as any other
  control: each shows what fits, and has arrows to go to the rest. In Clips,
  **Edit a clip** then a clip opens it in Live, and in Steps. An empty pad does what
  Live's empty slot does, so it **records if the track is armed**. The name of a
  track, above its clips or on its strip, selects it in Live.
- **Arrangement**: a locator, as a button or on its flag, is gone to as Live
  quantizes it, and blinks until then; the ruler is gone to at once, at the bar.
  A finger that slides moves the view, two zoom, as do **−** and **+**, and the
  wheel, with Ctrl to zoom. The view goes with the playhead, a screen at a time,
  unless one has moved it elsewhere. A clip that is touched opens in Live and in
  Steps; a muted one is dark. **Back** lights up when the Session has taken over,
  and gives the tracks back to the arrangement. **Add scenes** puts the scenes in
  place of the locators: one that is touched is copied after the last clip, with a
  locator of its name unless Live plays, and **All, in order** copies them all, in
  one Undo. The bars are counted with the time
  signature of now: a set whose signature changes on the way shows other bars than
  Live. A surface made before this block existed does not have it: in Edit, add it
  from the list.
- The **tempo**, in the bar, is dragged up and down, or typed after a click.
- **Grab from Live**: each parameter you click in Live comes to the surface.
- **Macro** is one control for several. Add one, or press **Make a macro** on a
  control: while it is chosen, the list says "Adding to Macro", and what you add
  or grab from Live goes in it, until **Done**. Each has its own part of its
  range, from and to, in %: from 100 to 0 goes the other way. A switch or a list
  changes on the way. The macro shows where its first value is, and follows it. A
  move of all is one Undo in Live.
- **XY pad** is for one finger: left to right moves what is on X, upwards what is
  on Y. It is filled as a macro is, the first thing on X, the second on Y, and
  each can change axis with its button **X** or **Y**; several can share one. The
  point goes under the finger as soon as it touches, unlike a fader, that waits for
  a move, and stays where the finger leaves it.
- A cross deletes: a control, a page, or what is in a macro or a pad, which **Undo edit**
  brings back; a surface in the list, at a second press.
- Drag a control to move it, its corner to size it: a value is a dial, and a fader when it is at
  least twice as many cells high as wide.
- It is saved at each change, in the set, at `/live/surfaces`: every browser that
  opens the set has the same surfaces, and a change made in one is in the others
  at once (when two write at the same time, the last one wins), blocks included.
  Live does not count a change of surface alone as a change of the set: it
  closes the set without a question, and Cmd-S writes nothing. So
  each browser also has a copy of the last surface it showed for the file of that
  set: when the file has an older one, or none, the copy comes back, and the page
  says so. The page says where they are kept, under
  the list. With a device that has no `/live/surfaces` (a script older than
  0.3.0, another device), each browser keeps its own, and the surface comes back
  with the set it was made for. **Surfaces** makes a new one, holds several, and writes one to a
  file to take it to another machine.

The pages that are not shown are drawn ahead, to be there at once, and listen to
nothing two seconds after one leaves them.

On a phone, the same surface shows fewer tracks at once, and the arrows go to the
others:

<img src="../docs/img/app-phone.png" width="720" alt="Three pages on a phone held upright: Clips with three tracks and their scenes, Mixer with five tracks, Device with dials two by two.">

A control keeps the names of the track, the device and the parameter it is bound
to, not their numbers only. Tracks can be added, moved or renamed while the set
is open, and the surface follows. In a set where a name is not found, the control
says so and does nothing. Two tracks of the same name cannot be told apart: the
nearest to the old place is taken.

It works with any other OSCQuery device, `surface.html?host=192.0.2.10:9000`,
from its tree.

| File | |
| :- | :- |
| [`layout.js`](layout.js) | a surface as data: pages, places, and addresses found again by name |
| [`browse.js`](browse.js) | what a device has to offer, one list at a time |
| [`blocks.js`](blocks.js) | the clips, the steps, the arrangement, the device and the mixer of Live |
| [`timeline.js`](timeline.js) | rows of coloured spans along the time, see [A timeline](#a-timeline) |
| [`macro.js`](macro.js) | one control that moves several addresses |
| [`xy.js`](xy.js) | a pad for one finger, with several addresses on each axis |
| [`surface.js`](surface.js) | the page itself |

## An address as a control

[`tile.js`](tile.js) makes of one address a value to drag, a switch, a list or
a button, after what the device says of it: its type, its range, the values it
takes, whether it can be written. Any OSCQuery device.

```html
<main id="controls" style="display: grid; grid: 160px / repeat(4, 1fr); gap: 4px"></main>
<script type="module">
  import { OSCQuery } from "./oscquery.js";
  import { Tile } from "./tile.js";

  const live = new OSCQuery("localhost:7120");
  for (const address of ["/tracks/1/volume", "/tracks/1/pan", "/tracks/1/mute", "/transport/tempo"])
    document.getElementById("controls").append(new Tile(live, address).element);
</script>
```

`new Tile(device, address, look)` gives an `element` to place, and `remove()`.
A value is a dial where its place is square or wide, and a fader where it is
tall; the class `as-dial` or `as-fader` on its parent chooses. Both are dragged
up and down.

`look` is what the page knows better than the device, all of it optional:
`name`, `source` (where it comes from, in small), `low` and `high`, `steps` (whole numbers), `choices`
(`[{ value, label }]`), `start` (where two quick taps put it back), `disabled`,
`text` (the address of the text to show) and `begin`, `end` (addresses called
when a finger takes the value and when it leaves it). `--color`, in CSS, is its
colour.

[`live.js`](live.js) holds what the pages know of Ableton Live: the
parameters of a device as such looks, the pads of a Drum Rack, the scale of the
set.

## A grid of pads

[`pads.js`](pads.js): lit pads that fill an element, for touch screens. One
file, no dependency, and it knows nothing of what the pads control: a page says
how each one looks, and what a touch does.

```html
<main id="pads" style="height: 90vh"></main>
<script type="module">
  import { OSCQuery } from "./oscquery.js";
  import { Pads } from "./pads.js";

  const live = new OSCQuery("localhost:7120"), muted = [];
  const pads = new Pads(document.getElementById("pads"), { press: track => paint(track, !muted[track], true) });

  function paint(track, mute, write) {
    muted[track] = mute;
    pads.show(track, 0, { color: "#ff5a36", level: mute ? 0.2 : 1, text: `Track ${track + 1}` });
    if (write) live.set(`/tracks/${track + 1}/mute`, mute);
  }

  pads.size(4, 1);
  for (let i = 0; i < 4; i++) live.listen(`/tracks/${i + 1}/mute`, mute => paint(i, mute));
</script>
```

| | |
| :- | :- |
| `new Pads(element, { press, slide })` | `press(column, row, first)` is called when a pad is touched, by any number of fingers, the mouse or the keyboard. With `slide: true`, a finger that slides touches each pad it reaches, with `first` false |
| `pads.size(columns, rows)` | how many pads; they are all dark again |
| `pads.show(column, row, look)` | the whole look of a pad: `color` (`"#rrggbb"`), `level` (how lit, 0 to 1), `text`, `progress` (a bar, 0 to 1), `blink`, `label` (for screen readers), `disabled` |

Columns count from the left and rows from the top, from 0. `--beat`, in CSS, is
the time of a blink. [The grid page](../examples/web/grid.html) is made of it.

## A timeline

[`timeline.js`](timeline.js): rows of coloured spans, marks, a loop and a playhead,
drawn in a canvas, for touch screens. One file, no dependency, and it knows
nothing of Live.

```js
import { Timeline } from "./timeline.js";

const line = new Timeline(document.getElementById("line"), { seek: beat => line.at(beat, { go: true }) });
line.set({ bar: 4, end: 64, marks: [{ time: 0, name: "Intro" }, { time: 16, name: "Verse" }],
           rows: [{ color: "#ff5a36", spans: [{ from: 0, to: 16, name: "Loop" }] }] });
line.at(8);
```

| | |
| :- | :- |
| `new Timeline(element, { seek, mark, open })` | `seek(beat)`: the ruler is touched, at a bar, or at a beat where the bars are wide; `mark(n)`: a mark is; `open(row, n)`: a span is, or an empty place of a row, `n` being -1 |
| `line.set({ rows, marks, loop, bar, end })` | what is shown, or a part of it, in beats. A span can have its own `color`, be `dim`, or `chosen`; `marks` are sorted by time; `loop` is `{ from, to, on }` |
| `line.at(beat, { go })` | the playhead; with `go: true` the view goes there even if one had moved it away |
| `line.zoom(by, around)` | nearer above 1, farther below |

## Does the connection hold?

[`check.html`](check.html) watches it by itself, from the device that opens it:
how often it falls, in use and silent, and how long an answer takes. Meant for
a tablet left alone for half an hour. In the repository:

```sh
python3 -m http.server 8000
```

then `http://<the computer's address>:8000/web/check.html` on the tablet.

## Tests

`python3 -m unittest tests.test_web_client`, with Node 22 or later: the file
against LiveOSCQuery on a fake set, over real sockets, with a track inserted,
the device quit and started again, and an old answer that arrives after a
newer value. Tried on 2026-12-25 in Chromium 159, and in Node with a libossia
device (its sources of 2026-12-24, through the Java bindings): read, listened,
written. `check.html` in Safari 27.2 on macOS, 2026-12-25: 21 minutes, no
fall, an answer in 21 ms at the median
([../docs/checks/undo.md](../docs/checks/undo.md)). Not tried in Firefox nor
on a tablet.
