#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Build a demonstration set in Live, through LiveOSCQuery alone.

    python3 tools/demo_set.py                 # on the set open in Live, on this computer
    python3 tools/demo_set.py --plan          # print what it builds, connect to nothing

It starts from a new, unsaved set (File > New Live Set), and only writes to
the OSCQuery tree: it calls Live's functions (duplicate_track, insert_device,
create_clip, ...) and sets their properties, as any client can. It refuses a
set that was saved or holds a device or a clip, and saves nothing. On a new
set it gives the same set each time: at the end it reads back every value it
wrote and fails if one differs. A single run on a new set, in Live 12.4.16
with LiveOSCQuery 0.1.2 on 2026-12-23: 97 values written and read back.

The set: eight tracks named as in a song, Live's own devices on each, two
return tracks, four named scenes, and empty MIDI clips. Colours: one hue per
family of tracks, three neighbouring hues in all, the returns and the main
track in grey.

What Live's API leaves out here: notes (writing them takes objects, which
OSCQuery cannot carry), audio clips (they need a file), and the choice of a
device's preset or sound (insert_device adds the device as the browser
loads it).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
import urllib.request
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

# Live's colour indexes (the 70 colours of its palette), as Live shows them
RHYTHM = 48     # drums, percussion, bass: grey teal
SYNTHS = 50     # pad, lead, arpeggio: grey blue
VOICE = 51      # voices: grey periwinkle
NEUTRAL = 55    # returns: grey
MAIN_RGB = 0x7B7B7B     # the main track takes an RGB colour; Live keeps the nearest of its palette

TEMPO = 124.0
SCENES = ("Intro", "Verse", "Chorus", "Outro")


@dataclass
class Pad:
    name: str
    note: int
    device: str = "Operator"


@dataclass
class Track:
    name: str
    kind: str                       # "midi" or "audio"
    color: int
    devices: list
    pads: list = field(default_factory=list)     # chains of the Drum Rack, first device
    volume: float = 0.85            # Live's fader, 0 to 1; 0.85 is 0 dB
    volume_db: float = None         # instead, in dB through the schema's /tracks/<n>/volume
    pan: float = 0.0
    sends: tuple = (0.0, 0.0)
    clips: dict = field(default_factory=dict)    # scene index -> (name, length in beats)


@dataclass
class Return:
    name: str
    devices: list


TRACKS = [
    Track("Drums", "midi", RHYTHM, ["Drum Rack", "Drum Buss", "Glue Compressor"],
          pads=[Pad("Kick", 36), Pad("Snare", 38), Pad("Clap", 39), Pad("Hat", 42)],
          volume_db=-6.0, clips={1: ("Beat", 4.0), 2: ("Beat Full", 4.0)}),
    Track("Perc", "midi", RHYTHM, ["Drum Rack", "Saturator", "Auto Filter"],
          pads=[Pad("Rim", 37), Pad("Tom", 45), Pad("Ride", 51), Pad("Shaker", 70)],
          volume=0.72, pan=0.2, sends=(0.15, 0.0), clips={2: ("Perc", 4.0), 3: ("Perc Out", 4.0)}),
    Track("Bass", "midi", RHYTHM, ["Analog", "Saturator", "Compressor", "EQ Eight"],
          volume=0.8, clips={1: ("Bass", 8.0), 2: ("Bass Chorus", 8.0)}),
    Track("Pad", "midi", SYNTHS, ["Wavetable", "Chorus-Ensemble", "Auto Filter"],
          volume=0.68, sends=(0.35, 0.0),
          clips={0: ("Pad Intro", 16.0), 1: ("Pad", 16.0), 3: ("Pad Outro", 16.0)}),
    Track("Lead", "midi", SYNTHS, ["Drift", "Echo", "EQ Eight"],
          volume=0.74, pan=-0.1, sends=(0.0, 0.25), clips={2: ("Hook", 8.0)}),
    Track("Arp", "midi", SYNTHS, ["Operator", "Auto Filter", "Delay"],
          volume=0.66, pan=0.3, sends=(0.0, 0.3), clips={0: ("Arp Intro", 8.0), 2: ("Arp", 8.0)}),
    Track("Lead Vox", "audio", VOICE, ["EQ Eight", "Compressor", "Saturator"],
          volume=0.82, sends=(0.25, 0.0)),
    Track("Backing Vox", "audio", VOICE, ["EQ Eight", "Compressor", "Chorus-Ensemble"],
          volume=0.7, pan=-0.25, sends=(0.4, 0.0)),
]

RETURNS = [Return("Reverb", ["Reverb"]), Return("Delay", ["Delay"])]
MAIN = ["Glue Compressor", "Limiter"]


def assign(kinds):
    """(index, Track) for tracks of these kinds in Live: the MIDI tracks take
    the MIDI parts in order, the audio tracks the audio parts."""
    parts = {kind: [t for t in TRACKS if t.kind == kind] for kind in ("midi", "audio")}
    if sorted(kinds) != sorted(t.kind for t in TRACKS):
        raise SystemExit(f"stopped: the tracks are {kinds}, not the kinds the set needs")
    taken = {"midi": 0, "audio": 0}
    out = []
    for i, kind in enumerate(kinds):
        out.append((i, parts[kind][taken[kind]]))
        taken[kind] += 1
    return out


def plan():
    """What the set holds, as lines of text."""
    lines = [f"tempo {TEMPO:g}"]
    for i, t in enumerate(TRACKS):
        level = f"{t.volume_db:g} dB" if t.volume_db is not None else f"fader {t.volume:g}"
        lines.append(f"track {i + 1} {t.name} ({t.kind}, colour {t.color}, {level}): {', '.join(t.devices)}")
        for p in t.pads:
            lines.append(f"  pad {p.note} {p.name}: {p.device}")
        for s, (name, length) in sorted(t.clips.items()):
            lines.append(f"  clip in {SCENES[s]}: {name}, {length:g} beats")
    for r, ret in zip("AB", RETURNS):
        lines.append(f"return {r} {ret.name} (colour {NEUTRAL}): {', '.join(ret.devices)}")
    lines.append(f"main: {', '.join(MAIN)} (colour #{MAIN_RGB:06X})")
    lines.append("scenes: " + ", ".join(SCENES))
    return lines


class Builder:
    def __init__(self, host, port, timeout=20.0, log=print):
        import live
        live.vendor_paths()
        from prism_oscquery.net import OscQueryClient
        self.base = f"http://{host}:{port}"
        self.timeout = timeout
        self.log = log
        # the client says at each new clip that it has no parameter for add_note, which nothing here uses
        logging.getLogger("prism_oscquery").addFilter(lambda record: "/add_note" not in record.getMessage())
        self.client = OscQueryClient(host=host, port=port, name="demo-set", listen="none")
        self.written = []           # (address, value) to read back at the end

    # -- the tree --------------------------------------------------------------

    def start(self):
        self.client.start()
        if not self.client.wait_connected(30):
            raise SystemExit(f"no LiveOSCQuery at {self.base}: {self.client.status[1]}")
        self.until(lambda: "/live/tempo" in self.client.parameters, "the tree")

    def close(self):
        self.client.close()

    def known(self, address):
        return address in self.client.parameters

    def read(self, address):
        with urllib.request.urlopen(f"{self.base}{address}?VALUE", timeout=10) as r:
            return json.load(r)["VALUE"][0]

    def count(self, prefix):
        """How many children prefix/0, prefix/1, ... have a name."""
        pattern = re.compile(re.escape(prefix) + r"/(\d+)/name$")
        return len({m.group(1) for a in self.client.parameters if (m := pattern.match(a))})

    def until(self, predicate, what, timeout=None):
        end = time.monotonic() + (timeout or self.timeout)
        while time.monotonic() < end:
            if predicate():
                return
            time.sleep(0.05)
        raise SystemExit(f"stopped: {what} did not come in {timeout or self.timeout:g} s")

    # -- writes ----------------------------------------------------------------

    def call(self, address, *args):
        """Call a Live function: a write to its address."""
        self.until(lambda: self.known(address), address)
        if args:
            self.client.set(address, *args)
        else:
            self.client.pulse(address)

    def set(self, address, value, reads=None):
        """Set a property and wait until Live holds it; reads: what Live gives back, if not value."""
        expected = value if reads is None else reads
        self.until(lambda: self.known(address), address)
        self.client.set(address, value)
        self.until(lambda: self.same(self.read(address), expected), f"{address} = {expected!r}")
        self.written.append((address, expected))

    @staticmethod
    def same(got, wanted):
        if isinstance(wanted, float):
            return isinstance(got, (int, float)) and abs(got - wanted) < 1e-3
        return got == wanted

    def grow(self, prefix, function, *args):
        """Call a function that adds one child under prefix, wait for it, return its index."""
        before = self.count(prefix)
        self.call(function, *args)
        self.until(lambda: self.count(prefix) == before + 1, f"a new child of {prefix} after {function}")
        return before

    def shrink(self, prefix, function, index):
        before = self.count(prefix)
        self.call(function, index)
        self.until(lambda: self.count(prefix) == before - 1, f"{prefix} {index} gone after {function}")

    def device(self, owner, name):
        index = self.grow(f"{owner}/devices", f"{owner}/insert_device", name)
        got = self.read(f"{owner}/devices/{index}/name")
        if got != name:
            raise SystemExit(f"stopped: {owner}/insert_device {name!r} gave {got!r}")
        return f"{owner}/devices/{index}"

    # -- the set ---------------------------------------------------------------

    def check_new(self):
        """Refuse a set that was saved or holds a device or a clip."""
        if self.read("/live/file_path"):
            raise SystemExit("refused: the set open in Live was saved; open a new set (File > New Live Set)")
        params = self.client.parameters
        busy = sorted({m.group(1) for a in params
                       if (m := re.match(r"(/live/tracks/\d+)/(devices/\d+|clip_slots/\d+/clip)/name$", a))})
        if busy:
            raise SystemExit(f"refused: not a new set, {busy[0]} holds a device or a clip")
        kinds = self.kinds()
        if "midi" not in kinds or "audio" not in kinds:
            raise SystemExit("refused: a new set has a MIDI track and an audio track; this one has not")

    def kinds(self):
        """The kind of each track, as Live serves them now (not as this client last heard)."""
        with urllib.request.urlopen(f"{self.base}/live/tracks", timeout=30) as r:
            tracks = json.load(r)["CONTENTS"]
        return ["midi" if tracks[k]["CONTENTS"]["has_midi_input"]["VALUE"][0] else "audio"
                for k in sorted(tracks, key=int)]

    def tracks(self):
        """Keep the first MIDI and the first audio track, duplicate them to the
        number of each the set needs."""
        kinds = self.kinds()
        keep = {kinds.index("midi"), kinds.index("audio")}
        for i in reversed(range(len(kinds))):
            if i not in keep:
                self.shrink("/live/tracks", "/live/delete_track", i)
        for kind in ("midi", "audio"):
            need = sum(t.kind == kind for t in TRACKS)
            while (kinds := self.kinds()).count(kind) < need:
                self.grow("/live/tracks", "/live/duplicate_track", kinds.index(kind))
        return assign(self.kinds())

    def returns(self):
        while (n := self.count("/live/return_tracks")):
            self.shrink("/live/return_tracks", "/live/delete_return_track", n - 1)
        for i, ret in enumerate(RETURNS):
            self.grow("/live/return_tracks", "/live/create_return_track")
            owner = f"/live/return_tracks/{i}"
            self.set(f"{owner}/name", ret.name, reads=f"{chr(ord('A') + i)}-{ret.name}")   # Live adds the letter
            self.set(f"{owner}/color_index", NEUTRAL)
            for d in ret.devices:
                self.device(owner, d)

    def scenes(self):
        while (n := self.count("/live/scenes")) > len(SCENES):
            self.shrink("/live/scenes", "/live/delete_scene", n - 1)
        while self.count("/live/scenes") < len(SCENES):
            self.grow("/live/scenes", "/live/create_scene", -1)
        for i, name in enumerate(SCENES):
            self.set(f"/live/scenes/{i}/name", name)

    def track(self, i, t):
        owner = f"/live/tracks/{i}"
        self.log(f"track {i + 1}: {t.name}")
        self.set(f"{owner}/name", t.name)
        self.set(f"{owner}/color_index", t.color)
        for d in t.devices:
            path = self.device(owner, d)
            if d == "Drum Rack":
                for p in t.pads:
                    c = self.grow(f"{path}/chains", f"{path}/insert_chain")
                    chain = f"{path}/chains/{c}"
                    self.set(f"{chain}/name", p.name)
                    self.set(f"{chain}/in_note", p.note)
                    self.device(chain, p.device)
        mixer = f"{owner}/mixer_device"
        if t.volume_db is None:
            self.set(f"{mixer}/volume/value", t.volume)
        else:
            self.set(f"/tracks/{i + 1}/volume", t.volume_db)     # the schema: dB, tracks from 1
        self.set(f"{mixer}/panning/value", t.pan)
        for k, amount in enumerate(t.sends):
            self.set(f"{mixer}/sends/{k}/value", amount)
        for s, (name, length) in sorted(t.clips.items()):
            slot = f"{owner}/clip_slots/{s}"
            self.call(f"{slot}/create_clip", length)
            self.until(lambda: self.known(f"{slot}/clip/name"), f"the clip of {slot}")
            self.set(f"{slot}/clip/name", name)
            self.set(f"{slot}/clip/color_index", t.color)

    def build(self):
        self.check_new()
        self.set("/live/tempo", TEMPO)
        self.returns()                  # first: the sends of the tracks are theirs
        self.scenes()
        for i, t in self.tracks():
            self.track(i, t)
        for d in MAIN:
            self.device("/live/master_track", d)
        self.main_colour()

    def main_colour(self):
        # Live keeps the nearest colour of its palette: wait for a change, not for the value
        address = "/live/master_track/color"
        self.until(lambda: self.known(address), address)
        self.client.set(address, MAIN_RGB)
        before = self.read(address)
        self.until(lambda: self.read(address) != before or before == MAIN_RGB, address, 5)

    def verify(self):
        """Every value written, read back from Live."""
        wrong = [(a, v, got) for a, v in self.written if not self.same(got := self.read(a), v)]
        for a, v, got in wrong:
            self.log(f"differs: {a} is {got!r}, written {v!r}")
        return not wrong

    def colours(self):
        """The colours Live shows for the tracks and returns: (name, index, #RRGGBB)."""
        out = []
        for prefix in ("/live/tracks", "/live/return_tracks"):
            for i in range(self.count(prefix)):
                o = f"{prefix}/{i}"
                out.append((self.read(f"{o}/name"), self.read(f"{o}/color_index"), f"#{self.read(f'{o}/color'):06X}"))
        out.append((self.read("/live/master_track/name"), None, f"#{self.read('/live/master_track/color'):06X}"))
        return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7120, help="LiveOSCQuery's HTTP port (default 7120)")
    parser.add_argument("--plan", action="store_true", help="print what the set holds and stop")
    a = parser.parse_args()
    if a.plan:
        print("\n".join(plan()))
        return 0
    b = Builder(a.host, a.port)
    started = time.monotonic()
    b.start()
    try:
        b.build()
        ok = b.verify()
        for name, index, rgb in b.colours():
            print(f"colour: {name}: {'' if index is None else f'index {index}, '}{rgb}")
    finally:
        b.close()
    print(f"{'built' if ok else 'built, with differences'}: {len(b.written)} values written and read back, "
          f"in {time.monotonic() - started:.1f} s")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
