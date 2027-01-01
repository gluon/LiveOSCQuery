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

| | |
| :- | :- |
| [A mixer](#a-mixer-in-a-web-page) | web page |
| [The selected device](#the-selected-device-in-a-web-page) | web page |
| [Clips and steps, on a grid of pads](#the-set-on-a-grid-of-pads) | web page |
| [Mixer, selected device, clip notes](#patches-for-max-nothing-to-install) | Max, nothing to install |
| [Tempo, track 1, scenes](#a-patch-for-max-with-the-ossia-package) | Max, with the ossia package |
| [What you choose in Live, as channels, both ways](#what-you-choose-in-live-as-channels-in-touchdesigner) | TouchDesigner, nothing to install |
| [The mixer of Live, as channels](#ableton-live-in-touchdesigner) | TouchDesigner, nothing to install |
| [Everything Live tells, on a TouchDesigner screen](#everything-live-tells-on-a-touchdesigner-screen) | TouchDesigner, nothing to install |
| [A board: song, clips, faders](#a-board-in-processing) | Processing, nothing to install |
| [A fade](#a-fade-in-python) | Python |
| [A clip that changes by itself](#a-clip-that-changes-by-itself-in-python) | Python |

## A mixer in a web page

[`web/mixer.html`](web/mixer.html): faders, mute, solo, meters, play, stop and
tempo, in one HTML file, with no library. It follows what you do in Live, and
the tracks you add, move or delete.

<img src="img/mixer.png" width="880" alt="The mixer page in a browser, on the left, beside the Live set it controls, on the right. The tracks Drums, Perc, Bass, Pad and Lead have the same names, colours and levels in both, and Lead is muted in both.">

The page on the left, Live on the right, on the demonstration set.

```bash
python3 -m http.server 8000 --directory examples/web
```

- **On the computer that runs Live**, open <http://localhost:8000/mixer.html>.
- **On a tablet or a phone of the same network**, open
  `http://<address of that computer>:8000/mixer.html`. Use its IP address, not
  its name: LiveOSCQuery answers a page served from its own address, and
  refuses the others unless [`allowed_origins`](../docs/settings.md) opens
  them.
- **Not by a double-click on the file**: a browser gives such a page no
  origin, and LiveOSCQuery refuses it.

While it runs, that command serves the folder to your whole network. Stop it
with ctrl-C.

## The selected device in a web page

[`web/device.html`](web/device.html): click a device in Live, and its
parameters are under your fingers, on a tablet, a phone or a second screen.
Any device: Live's own, a plug-in, Max for Live. Each parameter has the name
and the text Live shows, and the page takes the colour of the track.

<img src="img/device.png" width="800" alt="The device page on an Auto Filter of the track Drums: dials for Frequency at 1.45 kHz, Resonance at 25 %, the envelope and the LFO, and LFO Sync lit as a switch. The bar holds the devices of the track, an on/off and Hold.">

It uses [`web/oscquery.js`](../web/oscquery.js), so serve the whole repository,
from its root:

```bash
python3 -m http.server 8000
```

Then open <http://localhost:8000/examples/web/device.html>, or, on a tablet or a
phone of the same network,
`http://<address of that computer>:8000/examples/web/device.html`. The three
points above hold here too.

- **Drag** a parameter up or down. Several fingers move several parameters.
- **Tap twice** to put a parameter back to its default.
- **Tap** an on/off to switch it, a list to choose from it.
- **Hold** keeps the device on the page while you click elsewhere in Live.
- The arrows change track, the names beside them change device, in Live too.

A device with more parameters than the screen holds gets pages. In a rack, the
names are those of the track's own devices: click one inside a chain in Live
to have it on the page.

## The set on a grid of pads

[`web/grid.html`](web/grid.html), served as the page above, at
`/examples/web/grid.html`. For a tablet first, with several fingers.

Above the pads, the device selected in Live, eight parameters at a time, fewer
on a narrow screen: drag one up or down, tap twice for its default. The cell on the right goes to the
next ones, and **Device**, in the bar, hides them.

**Clips** is the Session view: the clips with their names and colours, a bar
that fills each clip as it plays, the scenes on the right, and under each track
its stop pad with its level.

<img src="img/grid-clips.png" width="800" alt="The page on Clips: eight tracks in their colours, one clip a pad with its name, the five that play are brighter with a bar that fills, the scenes from Intro to Drop 2 on the right, a stop pad under each track.">

- A touch launches a clip; a pad blinks until Live starts it.
- An empty pad does what Live's empty slot does: it stops the track, or
  **records if the track is armed**.
- **Open**, then a clip, opens the clip in Live, and in Steps here.

**Steps** is the MIDI clip open in Live: a sixteenth per column, a pitch per
row, brighter when louder. A touch adds or takes away a note, a finger that
slides goes on, and the column being played is lit.

<img src="img/grid-steps.png" width="800" alt="The page on Steps, with a drum clip: one row for each pad of the Drum Rack, from Kick to Ride, a column for each sixteenth, louder notes brighter, and one column lit where the clip plays. Above, eight parameters of the Auto Filter.">

- On a track with a Drum Rack, the rows are its pads, with their names.
  Elsewhere they follow the scale of the set when it is on in Live's control
  bar.
- The bottom row is the parts of the clip; the arrows change part and octave.
- Notes drawn in Live, or by [`mutate_clip.py`](python/mutate_clip.py), show
  at once. Each touch is one Undo.

The [app](../docs/app.md) the script serves has the same clips and steps,
with the mixer and the device, as blocks to place as you want.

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

## What you choose in Live, as channels in TouchDesigner

[`touchdesigner/live_channels.py`](touchdesigner/live_channels.py): the set is
in a window, by its names. Type a few letters, press Enter, and the value is a
CHOP channel. Nothing goes in the Live set: no device to add, nothing to map, and
Live sends what you chose and nothing else.

<img src="img/live_channels.png" width="880" alt="The window of the component, three times. First the set: the song, the scenes, then the tracks by name, Bass open with its volume and its level chosen, its clips, and the parameters of its Auto Filter. Then freq typed, and the sixteen parameters that have these letters. Then the six channels chosen, among them bass/volume at 0.850 and drums/auto_filter/frequency at 2000, each with its value.">

1. Drop the file in a network. It becomes a Text DAT.
2. Right-click it, **Run Script**. The component `live_channels` appears, and its
   window opens.
3. **Type**, `bass freq`, then Enter for the first one or a click for another. Or
   open a track and click. Or press **Grab** and move a knob in Live: it comes.

**From Live**: the output has one channel for each thing chosen, with a name one
can read, `drums/auto_filter/frequency`. The values are in the units of Live, or
from 0 to 1, as you choose in its parameters. The song gives its beat and its bar
from 0 to 1, its position, its section and its tempo.

**To Live**, three ways:

- **its page Channels**: each thing chosen is a parameter there. Drop a CHOP on it,
  write an expression, or turn it by hand. When nothing drives it, it follows Live;
- **its input**: a channel with the same name moves Live each time it changes.
  Wiring it does not make a fader jump;
- **its window**: in the tab **Channels**, drag a channel from left to right.

A clip and a scene start when their channel goes above 0.5. A whole move is one Undo
in Live, whether a hand or an LFO makes it.

**When the set changes**, the channels stay. A track you move or rename in Live
keeps its channel. A track you delete leaves its channel with its last value, so
that nothing breaks after it, and takes it back with an Undo. What you chose is
saved with the project, and found again by its names.

**Two Lives**: copy the component, and type the address of the second computer in
the copy. Each has its own set, in the same network.

From a script:

```python
live = op('live_channels/logic').module
live.give('drums/volume', 0.5)
live.choose('/live/tracks/0/mixer_device/volume/value')
live.write('/live/scenes/0/fire')       # any address of LiveOSCQuery
```

At most: 64 tracks with 16 devices each, 256 parameters a device, 64 clips a
track. The devices inside a rack are not in the list, its macros are.

If you use TDAbleton: [what replaces what, and what it does that this does
not](../docs/coming-from-tdableton.md).

## Ableton Live in TouchDesigner

[`touchdesigner/live_touchdesigner.py`](touchdesigner/live_touchdesigner.py)
builds a smaller component, `live`, out of TouchDesigner's own OSC operators: the
mixer of every track, with no choice to make, and the other addresses typed. Read it
to build your own. Nothing goes in the Live set.

1. Drop the file in a network. It becomes a Text DAT.
2. Right-click it, **Run Script**. The component `live` appears beside it.

<img src="img/touchdesigner.png" width="880" alt="In TouchDesigner 2025, the Text DAT live_touchdesigner, a Constant CHOP volume_in holding a channel tracks/1/volume at -18 wired into the component live, and a Null CHOP after it listing what Live sends: the song position, the meters, tracks/1/volume at -18, tracks/2/volume at -12, tracks/3/mute at 1, transport/play at 1, transport/tempo at 120. On the right, the component's parameters: Live's address 127.0.0.1, the OSC port 7121, the HTTP port 7120, the port to receive on 9010, 32 tracks at most.">

- **Its output** holds the values of Live, one channel each, named by its
  address: the volume in dB, pan, mute, solo and meter of each track, the
  tempo, the position in beats. `tracks/1/volume` is the volume of track 1.
- **Its input** moves Live: a channel named `tracks/1/volume` is written to Live
  each time it changes. An LFO, a sensor, an analysis, whatever a CHOP gives.
  The value a channel holds when you wire it is not sent, only its changes
  after: wiring a cable does not make a fader jump.
- **Other addresses to follow**, in its parameters: any address of the set,
  `/tracks/1/fx/1/params/2` for the second parameter of the first device. The
  [OSCQuery Inspector](https://github.com/gluon/oscq-inspector) shows them all.
- The table `live/tracks` has the names of the tracks.
- From a script:

```python
live = op('live/logic').module
live.write('/tracks/1/volume', -6)      # dB
live.fire(1, 2)                         # track 1, scene 2
live.scene(3)
```

The tracks are read again every 20 seconds, and with **Read the tracks again**.
Only the addresses followed come out: when a track is deleted, its channels
go at the next reading, and those of the other tracks go on without a break.
For Live on another computer, type its address in the component's parameters.
A value written comes back on the output, as every value of Live does.

## Everything Live tells, on a TouchDesigner screen

[`touchdesigner/live_on_screen.py`](touchdesigner/live_on_screen.py) builds a
component, `live_screen`: a picture of the whole set, and a hand on it.

<img src="img/live_on_screen.png" width="880" alt="A circle with one part for each of eight tracks, in its colour: its clips near the centre, then one bar for each value it has, and dashed lines from the centre to those that move. On the left, the value that moved last, Track Volume of Pad at 0.84, and the list of the addresses. Under it, the song as a line, with its locators and the playhead.">

1. Drop the file in a network. It becomes a Text DAT.
2. Right-click it, **Run Script**. The component `live_screen` appears beside it.
3. To touch it, press **Open in a window** in its parameters, or make its viewer
   active with the small button at its lower right.

One part of the circle for each track, in its colour. From the centre:

- **its clips**, the one that plays bright: a click launches it;
- **one bar for each value**: volume, pan, sends, every parameter of every device,
  then mute, solo and arm. Drag a bar, Live moves.

Time is not in the circle. It has **a line of its own, under it**: the song from left
to right, its locators and the playhead. A click goes to the locator.

A value that moves in Live runs out from the centre, in the colour of its track. A
value given from here runs back in, orange. On the left, each address with its
value, and the way it went. A track added, deleted, renamed or moved is drawn at
once: LiveOSCQuery says so on the WebSocket, nothing is asked again and again.

Any address can be written, from any script, a CHOP Execute DAT for instance:

```python
screen = op('live_screen/logic').module
screen.write('/live/tracks/0/mixer_device/volume/value', 0.5)
screen.write('/live/tracks/0/clip_slots/0/fire')
screen.jump('Drop')                     # a locator, by its name
```

`live_screen/out` is the picture. The table `live_screen/section` has the name of the
section of the song that plays, its number, and how far in it one is, 0 to 1.

At most: 64 tracks with 16 devices each and 256 parameters a device, 8 scenes. With
more bars than the circle holds, the last ones of the longest tracks are followed
and not drawn. The devices inside a rack are not shown, its macros are.

## A board in Processing

[`processing/live_board`](processing/live_board): open `live_board.pde` in
[Processing](https://processing.org) 4, press Run. The song at the top, with its
clips and its locators; the clips of each track, that fill as they play; a fader
with its sound, mute and solo.

<img src="img/processing.png" width="880" alt="The board on eight tracks, from Drums to FX. At the top, the clips of the arrangement and the locators from Intro to Outro. Under it, a column for each track: its clips, those that play partly filled, its fader and its level.">

On a simulated set. Click a clip and it plays, click it again and the track stops.
Click the song and Live goes there. Drag a fader: one Undo in Live for the whole
move. The space bar plays and stops.

For a sketch of your own, copy `LiveSet.pde` beside it: it needs no library.

```java
LiveSet live = new LiveSet("127.0.0.1", 7120);

void draw() {
  background(0);
  circle(width / 2, height / 2, 400 * live.number("/live/tracks/0/output_meter_level", 0));
}

void mousePressed() {
  live.write("/live/scenes/0/fire");
}
```

`write` takes any address. What is followed is in three lists at the top of the
file: add yours. For Live on another computer, change `ADDRESS`. Tried in Live on
macOS, not on Windows yet ([docs/checks/processing.md](../docs/checks/processing.md)).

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
