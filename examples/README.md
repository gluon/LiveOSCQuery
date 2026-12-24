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

## A mixer in a web page

[`web/mixer.html`](web/mixer.html): faders, mute, solo, meters, play, stop and
tempo, in one HTML file, with no library. It follows what you do in Live, and
the tracks you add, move or delete.

```bash
python3 -m http.server 8000 --directory examples/web
```

- **On the computer that runs Live**, open <http://localhost:8000/mixer.html>.
- **On a tablet or a phone of the same network**, open
  `http://<address of that computer>:8000/mixer.html`. Use its IP address, not
  its name: LiveOSCQuery answers a page served from its own address, and
  refuses the others unless [`allowed_origins`](../README.md#settings) opens
  them.
- **Not by a double-click on the file**: a browser gives such a page no
  origin, and LiveOSCQuery refuses it.

While it runs, that command serves the folder to your whole network. Stop it
with ctrl-C.

## A patch for Max

[`max/live_control.maxpat`](max/live_control.maxpat): the tempo, the volume and
mute of track 1, play, stop, and four scenes to launch. The numbers follow
what you do in Live.

It needs the `ossia` package, from Max's Package Manager. Open the patch with
Live already running: `ossia.client` finds `LiveOSCQuery` by its name, with no
address to type. To control something else, change the address in an
`ossia.remote`; the [OSCQuery Inspector](https://github.com/gluon/oscq-inspector)
shows every address of your set.

`ossia.client` reads the whole tree when it connects: a very large set takes
time, and a tree over 256 MiB is refused.

## A fade in Python

[`python/fade_out.py`](python/fade_out.py): fades a track out and brings it
back, with Python alone and nothing to install.

```bash
python3 examples/python/fade_out.py        # list the tracks
python3 examples/python/fade_out.py 1      # fade track 1
```
