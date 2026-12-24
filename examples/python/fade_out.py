#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Fade a track of the open Live set out, then bring it back.

    python3 fade_out.py                  # list the tracks
    python3 fade_out.py 1                # fade track 1 out in 4 seconds, and back
    python3 fade_out.py 1 --host 192.0.2.10      # Live runs on another computer

Python alone, nothing to install: a value is read over HTTP, and written as
an OSC message over UDP.
"""

import argparse
import json
import socket
import struct
import time
import urllib.error
import urllib.request


def read(host, address):
    """The value at an address, or None if Live has nothing there."""
    try:
        with urllib.request.urlopen(f"http://{host}:7120{address}?VALUE", timeout=5) as answer:
            return json.load(answer)["VALUE"][0]
    except urllib.error.HTTPError:
        return None


def write(udp, host, address, value):
    """One float, as an OSC message: address, type tag, value, each padded to 4 bytes."""
    text = address.encode()
    text += b"\0" * (4 - len(text) % 4)
    udp.sendto(text + b",f\0\0" + struct.pack(">f", value), (host, 7121))


def main():
    parser = argparse.ArgumentParser(description="Fade a track of the open Live set out, then bring it back.")
    parser.add_argument("track", nargs="?", type=int, help="its number, from 1; none: list the tracks")
    parser.add_argument("--host", default="127.0.0.1", help="the computer that runs Live")
    parser.add_argument("--seconds", type=float, default=4.0, help="how long each fade lasts")
    a = parser.parse_args()

    if a.track is None:
        n = 1
        while (name := read(a.host, f"/tracks/{n}/name")) is not None:
            print(f"{n:3}  {read(a.host, f'/tracks/{n}/volume'):6.1f} dB  {name}")
            n += 1
        return

    # The fader's own position, 0 to 1, moves as a hand would move it. /tracks/<n>/volume is the same
    # fader in dB. Live's object model counts its tracks from 0.
    fader = f"/live/tracks/{a.track - 1}/mixer_device/volume/value"
    start = read(a.host, fader)
    if start is None:
        raise SystemExit(f"there is no track {a.track} in this set")
    steps = max(1, int(a.seconds * 50))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        try:
            for i in list(range(steps, -1, -1)) + list(range(steps + 1)):
                write(udp, a.host, fader, start * i / steps)
                time.sleep(a.seconds / steps)
        finally:
            write(udp, a.host, fader, start)        # ctrl-C too leaves the fader where it was


if __name__ == "__main__":
    main()
