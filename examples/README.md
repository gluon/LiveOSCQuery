# Examples

Small programs that read and control an Ableton Live set through LiveOSCQuery.
Each is one file to open and change. They need Live open with LiveOSCQuery
chosen as a control surface: see [How to install](../README.md#how-to-install).

They work on any set. To see them on one with names, colours and devices,
build the demonstration set first: in Live, **File > New Live Set**, then, from
the root of the repository:

```bash
python3 tools/demo_set.py
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/overview-dark.png">
  <img src="img/overview.png" width="880" alt="Four ways to talk to LiveOSCQuery, inside Ableton Live. The web mixer reads the first values over HTTP, then uses a WebSocket both ways. Three patches made with Max alone write over OSC to port 7121 and hear each change on ports 9001 to 9003. A patch with the ossia package finds Live by its name and reads the tree over OSCQuery. The Python script reads the fader over HTTP and writes it over OSC.">
</picture>

## The web pages: in the app

Since 0.3.0 the mixer, the device and the grid below are pages of the
[app](../README.md#the-app) the script serves: on the computer that runs Live,
open <http://localhost:7120/app/tablet> for the address to open on a tablet,
and use the bar at the top to go from one page to the other. Nothing to serve.

Their files are in [`web/`](../web/), and the old addresses,
`examples/web/mixer.html`, `device.html` and `grid.html`, lead there. To
change a page and try it without reloading the script, serve the repository
from its root:

```bash
python3 -m http.server 8000
```

- **On the computer that runs Live**, open
  <http://localhost:8000/web/mixer.html>, `device.html` or `grid.html`.
- **On a tablet or a phone of the same network**, open
  `http://<address of that computer>:8000/web/mixer.html`. Use its IP address,
  not its name: LiveOSCQuery answers a page served from its own address, and
  refuses the others unless [`allowed_origins`](../README.md#settings) opens
  them.
- **Not by a double-click on the file**: a browser gives such a page no
  origin, and LiveOSCQuery refuses it.

While it runs, that command serves the folder to your whole network. Stop it
with ctrl-C.

## A mixer in a web page

[`web/mixer.html`](../web/mixer.html), at `/app/mixer`: a fader, mute, solo
and a meter for each track, in the colour of the track, and play, stop and
tempo. It follows what you do in Live, and the tracks you add, move or delete.

<img src="img/mixer.png" width="880" alt="The mixer page in a browser, on the left, beside the Live set it controls, on the right. The tracks Drums, Perc, Bass, Pad and Lead have the same names, colours and levels in both, and Lead is muted in both.">

The page on the left, Live on the right, on the demonstration set (the page
before 0.3.0).

## The selected device in a web page

[`web/device.html`](../web/device.html), at `/app/device`: click a device in Live, and its
parameters are under your fingers, on a tablet, a phone or a second screen.
Any device: Live's own, a plug-in, Max for Live. Each parameter has the name
and the text Live shows, and the page takes the colour of the track.

- **Drag** a parameter up or down. Several fingers move several parameters.
- **Tap twice** to put a parameter back to its default.
- **Tap** an on/off to switch it, a list to choose from it.
- **Hold** keeps the device on the page while you click elsewhere in Live.
- The arrows change track, the names beside them change device, in Live too.

A device with more parameters than the screen holds gets pages. In a rack, the
names are those of the track's own devices: click one inside a chain in Live
to have it on the page.

## The set on a grid of pads

[`web/grid.html`](../web/grid.html), at `/app/grid`. For a tablet first, with
several fingers.

Above the pads, the device selected in Live, eight parameters at a time, fewer
on a narrow screen: drag one up or down, tap twice for its default. The cell on the right goes to the
next ones, and **Device**, in the bar, hides them.

**Clips** is the Session view: the clips with their names and colours, a bar
that fills each clip as it plays, the scenes on the right, and under each track
its stop pad with its level.

- A touch launches a clip; a pad blinks until Live starts it.
- An empty pad does what Live's empty slot does: it stops the track, or
  **records if the track is armed**.
- **Open**, then a clip, opens the clip in Live, and in Steps here.

**Steps** is the MIDI clip open in Live: a sixteenth per column, a pitch per
row, brighter when louder. A touch adds or takes away a note, a finger that
slides goes on, and the column being played is lit.

- On a track with a Drum Rack, the rows are its pads, with their names.
  Elsewhere they follow the scale of the set when it is on in Live's control
  bar.
- The bottom row is the parts of the clip; the arrows change part and octave.
- Notes drawn in Live, or by [`mutate_clip.py`](python/mutate_clip.py), show
  at once. Each touch is one Undo.

The grid is [`web/pads.js`](../web/README.md#a-grid-of-pads) and the parameters
[`web/tile.js`](../web/README.md#an-address-as-a-control). Neither knows
anything of Live: use them for yours.

## Patches for Max, nothing to install

These use Max's own objects only. `udpsend` writes to Live; to hear Live, a
patch sends `/oscquery/listen <address> <port>`, and `udpreceive` gets the
value at once, then each change. A subscription lasts 60 seconds, so each patch
asks again every 20. They need LiveOSCQuery 0.2.0.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/plain-osc-dark.png">
  <img src="img/plain-osc.png" width="720" alt="A patch sends /oscquery/listen /tracks/1/volume 9001 to port 7121. LiveOSCQuery answers the value at once, -6, then each change, -4.5. The patch sends the same message again every 20 seconds: a subscription lasts 60 seconds.">
</picture>

- [`max/live_native_mixer.maxpat`](max/live_native_mixer.maxpat): tempo,
  volume and mute of four tracks, transport, scenes. The one to read first.
- [`max/live_selected_device.maxpat`](max/live_selected_device.maxpat): eight
  dials on the device selected in Live, with the names of its parameters and
  the text Live shows (`1.20 kHz`).
- [`max/live_clip_notes.maxpat`](max/live_clip_notes.maxpat): transposes,
  reverses or replaces the notes of the MIDI clip shown in Live, in one undo
  step.

The device you click in Live is the one the dials move:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/selected-device-dark.png">
  <img src="img/selected-device.png" width="820" alt="In Live, you click the Reverb. In Max, eight dials take its parameters, with their names and the text Live shows: Predelay 2.50 ms, Input Freq 830 Hz. Turning a dial moves the parameter in Live.">
</picture>

The notes of a clip go to Max and back:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/clip-notes-dark.png">
  <img src="img/clip-notes.png" width="820" alt="The notes of the clip shown in Live, read by Max, then the same clip after transpose 1: every note a semitone up. One Undo in Live takes it back.">
</picture>

Keep the two `.js` files beside their patches. For Live on another computer,
change `127.0.0.1` in `udpsend`, and in `live_clip_notes.js`.

## A patch for Max with the ossia package

[`max/live_control.maxpat`](max/live_control.maxpat): the tempo, the volume and
mute of track 1, play, stop, and four scenes to launch. The numbers follow
what you do in Live.

It needs the `ossia` package, from Max's Package Manager. In return,
`ossia.client` finds `LiveOSCQuery` by its name, with no address to type, and
an `ossia.remote` holds an address by itself. Open the patch with Live already
running. The [OSCQuery Inspector](https://github.com/gluon/oscq-inspector)
shows every address of your set.

`ossia.client` reads the whole tree when it connects: a very large set takes
time. A work build of the ossia package, with Max 9.2.1, refused a tree of
268.8 MB on 2026-12-21; the package from the Package Manager was not tried on
a tree of that size.

## A fade in Python

[`python/fade_out.py`](python/fade_out.py): fades a track out and brings it
back, with Python alone and nothing to install.

```bash
python3 examples/python/fade_out.py        # list the tracks
python3 examples/python/fade_out.py 1      # fade track 1
```

## A clip that changes by itself, in Python

[`python/mutate_clip.py`](python/mutate_clip.py): writes a pattern in the MIDI
clip open in Live, then changes a few steps of it just before its loop starts
again, for as long as it runs. Python alone, nothing to install.

In Live, double-click an empty slot of a MIDI track, launch the clip, then:

```bash
python3 examples/python/mutate_clip.py
```

It draws each pattern as it writes it: `O` a loud step, `o` a soft one, `2` to
`4` a step of several hits, `?` one that Live plays some of the time, `.` a
rest.

```text
/live/tracks/0/clip_slots/0/clip, 16 steps, D Dorian, seed 7
first  o.oo o..o OOoo O.oO
    3  o.Oo o..o .Ooo O.oO
    6  o.oo oO.4 .Oo3 O.oO
```

- The notes follow the scale of the set when it is on in Live's control bar.
  On a track with a Drum Rack, they are its pads.
- `--change 5 --every 1` changes more, more often; `--home 8`, the default,
  brings the first pattern back every eight changes.
- `--pitches 36 38 42 46` plays these notes only.
- `--seed 7` gives the same music each time; the seed of each run is printed.
- ctrl-C stops it, and the clip keeps the last pattern. It replaces the notes
  of the clip: each change is one Undo in Live, the last line says how many.

The loop of the clip is four bars of 4/4 at most. It needs LiveOSCQuery 0.2.0.
