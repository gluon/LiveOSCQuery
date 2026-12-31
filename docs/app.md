# The app

The script serves a control app for a tablet or this computer, on the HTTP
port, at `/app/`: nothing to install on either side. The app is the surface
of [`web/surface.html`](../web/README.md#a-surface-of-ones-own): its pages hold
the clips and scenes, the steps of the MIDI clip open in Live, the mixer and
the device selected in Live, as blocks, beside any control taken from the
set. **Edit** changes them: add, move, size, take away.

<img src="img/app.png" width="800" alt="The app on its page Clips: a row of dials for the device selected in Live, then the clips of eight tracks in their colours, the scenes on the right and a stop pad under each track. In the bar, Play and Edit, the pages Clips, Steps, Mixer and Device, Undo, the tempo, the transport and Phone / Tablet.">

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

<img src="img/app-arrangement.png" width="800" alt="The page Arrangement: eight locators as buttons, from Intro to Outro, the one that plays in white; under them a ruler with the bars and the loop, and the clips of eight tracks in their colours, with the playhead.">

Two of its controls move more than one address: a **Macro**, one dial for
several parameters, each over its own part of its range, in either direction,
and an **XY pad**, one finger on two axes. A whole move is one Undo in Live.

<img src="img/app-pad.png" width="800" alt="A page made in Edit: an XY pad named Filter at X 62 %, Y 66 %, two macros named Build and Space, a dial, five volumes, and the clips of the set.">

It fits a phone too:

<img src="img/app-phone.png" width="720" alt="Three pages on a phone held upright: Clips with three tracks and their scenes, Mixer with five tracks, Device with dials two by two.">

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
