#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Write a pattern in the MIDI clip open in Live, then change it while it plays.

    python3 mutate_clip.py                       # two steps change every two loops, until ctrl-C
    python3 mutate_clip.py --change 5 --every 1  # restless
    python3 mutate_clip.py --pitches 36 38 42 46 # these notes only
    python3 mutate_clip.py --seed 7              # the same pattern and the same changes again

Double-click a MIDI clip in Live to open it, and launch it. The notes follow
the scale of the set when it is on in Live, C minor when it is not; on a track
with a Drum Rack, they are its pads. The notes of the clip are replaced: each
change is one Undo in Live.

Python alone, nothing to install: values are read over HTTP, the notes are
written as one OSC message over UDP.
"""

import argparse
import copy
import json
import random
import socket
import time
import urllib.error
import urllib.request

STEP = 0.25                 # a sixteenth, in beats
AHEAD = 0.2                 # seconds: a change is written that long before the loop starts again
LARGEST = 9000              # bytes: the most one datagram holds on macOS, less its address
LETTERS = "C C# D D# E F F# G G# A A# B".split()
SCALES = {
    "Major": (0, 2, 4, 5, 7, 9, 11), "Minor": (0, 2, 3, 5, 7, 8, 10), "Dorian": (0, 2, 3, 5, 7, 9, 10),
    "Mixolydian": (0, 2, 4, 5, 7, 9, 10), "Lydian": (0, 2, 4, 6, 7, 9, 11), "Phrygian": (0, 1, 3, 5, 7, 8, 10),
    "Locrian": (0, 1, 3, 5, 6, 8, 10), "Whole Tone": (0, 2, 4, 6, 8, 10), "Minor Blues": (0, 3, 5, 6, 7, 10),
    "Minor Pentatonic": (0, 3, 5, 7, 10), "Major Pentatonic": (0, 2, 4, 7, 9),
    "Harmonic Minor": (0, 2, 3, 5, 7, 8, 11), "Melodic Minor": (0, 2, 3, 5, 7, 9, 11),
}


def note_name(pitch):
    """As Live writes it: 60 is C3."""
    return f"{LETTERS[pitch % 12]}{pitch // 12 - 2}"


class Live:
    def __init__(self, host):
        self.host, self.udp = host, socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def read(self, address):
        """The value at an address, or None if Live has nothing there."""
        try:
            with urllib.request.urlopen(f"http://{self.host}:7120{address}?VALUE", timeout=5) as answer:
                return json.load(answer)["VALUE"][0]
        except urllib.error.HTTPError:
            return None
        except OSError as e:
            raise SystemExit(f"LiveOSCQuery does not answer on {self.host}: {e}")

    def pads(self, track):
        """The pads that hold a sound in the first Drum Rack of a track, {MIDI note: name}."""
        for i in range(8):
            at = f"{track}/devices/{i}"
            can = self.read(at + "/can_have_drum_pads")
            if can is None:
                break
            if can:
                with urllib.request.urlopen(f"http://{self.host}:7120{at}/drum_pads", timeout=10) as answer:
                    pads = [p["CONTENTS"] for p in json.load(answer).get("CONTENTS", {}).values()]
                pads = {p["note"]["VALUE"][0]: p["name"]["VALUE"][0] for p in pads}
                return {n: name for n, name in sorted(pads.items()) if name != note_name(n)}    # an empty pad has its note's
        return {}

    def write(self, address, text):
        """One string, as an OSC message: address, type tag, value, each padded to 4 bytes."""
        pad = lambda b: b + b"\0" * (4 - len(b) % 4)  # noqa: E731
        self.udp.sendto(pad(address.encode()) + pad(b",s") + pad(text.encode()), (self.host, 7121))


# ---- The pattern: one entry per sixteenth, None for a rest

def note(pitches):
    """A step: a place in the list of pitches, how hard, how long, how many hits, how often."""
    return {"place": min(random.randrange(pitches), random.randrange(pitches)),             # rather low
            "velocity": random.choice((55, 70, 85, 110)), "length": random.choice((0.4, 0.4, 0.8, 1.0)),
            "hits": 1, "chance": 1.0}


def invent(steps, pitches):
    odds = (0.9, 0.3, 0.55, 0.4)                    # a beat, then its three other sixteenths
    return [note(pitches) if random.random() < odds[i % 4] else None for i in range(steps)]


def change(pattern, pitches):
    """One step of the pattern, changed in one way."""
    i, j = random.randrange(len(pattern)), random.randrange(len(pattern))
    step = pattern[i]
    if step is None:
        if random.random() < 0.5:
            pattern[i] = note(pitches)
        else:
            pattern[i], pattern[j] = pattern[j], None       # another one moves here
        return
    what = random.choice(("place", "place", "velocity", "hits", "chance", "rest"))
    if what == "rest":
        pattern[i] = None
    elif what == "place":
        step["place"] = (step["place"] + random.choice((-2, -1, 1, 2))) % pitches
    elif what == "velocity":
        step["velocity"] = random.choice((45, 70, 95, 120))
    elif what == "hits":
        step["hits"] = random.choice((1, 2, 3, 4))
    else:
        step["chance"] = random.choice((1.0, 0.75, 0.5))    # Live draws it each time the note comes


def notes(pattern, pitches, start):
    """The pattern as LiveOSCQuery takes it; what is left out is Live's default."""
    out = []
    for i, step in enumerate(pattern):
        for hit in range(step["hits"] if step else 0):
            one = STEP / step["hits"]
            n = {"pitch": pitches[step["place"]], "start_time": round(start + i * STEP + hit * one, 4),
                 "duration": round(one * step["length"], 4),
                 "velocity": round(step["velocity"] * (1 - 0.15 * hit))}
            if step["chance"] < 1:
                n["probability"] = step["chance"]
            out.append(n)
    return out


def drawing(pattern):
    """`O` a loud step, `o` a soft one, `2` to `4` its hits, `?` a step Live may skip, `.` a rest."""
    signs = ["." if s is None else str(s["hits"]) if s["hits"] > 1 else "?" if s["chance"] < 1 else
             "O" if s["velocity"] > 80 else "o" for s in pattern]
    return " ".join("".join(signs[i:i + 4]) for i in range(0, len(signs), 4))


# ---- In time with Live

def pitches_of(live, low):
    """Two octaves of the scale of the set, from the first root at or above `low`."""
    root, name = 0, "Minor"
    if live.read("/live/scale_mode"):
        root, name = live.read("/live/root_note"), live.read("/live/scale_name")
        if name not in SCALES:
            print(f"the scale {name} is not in this program: Minor is used")
            name = "Minor"
    first = low + (root - low) % 12
    return [p for p in (first + o * 12 + i for o in (0, 1) for i in SCALES[name]) if p <= 127], f"{LETTERS[root]} {name}"


def wait_for_the_end(live, clip):
    """Until just before the clip's loop starts again."""
    told = False
    while not live.read(clip + "/is_playing"):
        if not told:
            print("launch the clip in Live: it changes while it plays")
            told = True
        if live.read(clip + "/name") is None:
            raise SystemExit("the clip is gone")
        time.sleep(0.25)
    end, start = live.read(clip + "/loop_end"), live.read(clip + "/loop_start")
    position, tempo = live.read(clip + "/playing_position"), live.read("/live/tempo")
    if None in (end, start, position, tempo):
        raise SystemExit("the clip is gone")
    left = (end - position) * 60 / tempo - AHEAD
    if left < 0:                                    # too late for this time round: the next one
        left += (end - start) * 60 / tempo
    time.sleep(max(0, left))


def main():
    parser = argparse.ArgumentParser(description="Write a pattern in the MIDI clip open in Live, "
                                                 "then change it while it plays.")
    parser.add_argument("--change", type=int, default=2, metavar="STEPS", help="how many steps change each time (2)")
    parser.add_argument("--every", type=int, default=2, metavar="LOOPS", help="loops between two changes (2)")
    parser.add_argument("--home", type=int, default=8, metavar="CHANGES",
                        help="the first pattern comes back after that many changes (8); 0: never")
    parser.add_argument("--low", type=int, default=36, metavar="PITCH", help="the lowest MIDI note of the melody (36)")
    parser.add_argument("--pitches", type=int, nargs="+", metavar="PITCH", help="these MIDI notes only")
    parser.add_argument("--seed", type=int, help="a number: the same one gives the same music")
    parser.add_argument("--times", type=int, help="stop after that many changes; none: until ctrl-C")
    parser.add_argument("--host", default="127.0.0.1", help="the computer that runs Live")
    a = parser.parse_args()
    if min(a.change, a.every) < 1 or not all(0 <= p <= 127 for p in [a.low, *(a.pitches or [])]):
        parser.error("--change and --every are 1 or more, a pitch is 0 to 127")

    live = Live(a.host)
    clip = live.read("/live/view/detail_clip")
    if not clip or not live.read(clip + "/is_midi_clip"):
        raise SystemExit("no MIDI clip is open: double-click one in Live, or an empty slot of a MIDI track")
    start, end = live.read(clip + "/loop_start"), live.read(clip + "/loop_end")
    steps = int((end - start) / STEP)
    if not 1 <= steps <= 64:
        raise SystemExit(f"the loop of this clip is {end - start:g} beats long: 16 at most here")

    seed = random.randrange(10000) if a.seed is None else a.seed
    random.seed(seed)
    if a.pitches:
        pitches, scale = a.pitches, "the pitches given"
    elif pads := live.pads(clip.partition("/clip_slots/")[0]):
        pitches, scale = list(pads), "pads " + ", ".join(pads.values())
    else:
        pitches, scale = pitches_of(live, a.low)
    print(f"{clip}, {steps} steps, {scale}, seed {seed}")

    def write(pattern, name):
        text = json.dumps({"notes": notes(pattern, pitches, start)}, separators=(",", ":"))
        if len(text) > LARGEST:
            return False
        live.write(clip + "/notes", text)
        print(f"{name:>5}  {drawing(pattern)}", flush=True)
        return True

    first = pattern = invent(steps, len(pitches))
    write(first, "first")
    time.sleep(0.3)
    if len(json.loads(live.read(clip + "/notes"))["notes"]) != len(notes(first, pitches, start)):
        raise SystemExit("Live did not take the notes: LiveOSCQuery says why in Live's Log.txt")
    done = 0
    try:
        while a.times is None or done < a.times:
            for loop in range(a.every):
                wait_for_the_end(live, clip)
                if loop < a.every - 1:
                    time.sleep(2 * AHEAD)           # past the start of the loop
            if a.home and (done + 1) % a.home == 0:
                after = first
            else:
                after = copy.deepcopy(pattern)
                for _ in range(a.change):
                    change(after, len(pitches))
            if write(after, done + 1):              # too many notes for one message: not this one
                pattern, done = after, done + 1
            time.sleep(2 * AHEAD)
    except KeyboardInterrupt:
        print()
    print(f"the clip keeps the last pattern; {done + 1} Undo in Live bring back the notes it had")


if __name__ == "__main__":
    main()
