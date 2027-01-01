# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Everything Ableton Live tells, on a TouchDesigner screen, and the way back,
through LiveOSCQuery.

Drop this file in a TouchDesigner network, right-click the Text DAT it
becomes, Run Script. It builds a component, `live_screen`, 1280 x 720. Live
needs LiveOSCQuery 0.5.0 chosen as a control surface, and nothing else.

One part of the circle for each track, in its colour. From the centre: its
clips, then one bar for each value it has, the mixer and all the parameters of
its devices. A value that moves in Live runs out from the centre. The time is
apart, on a line under the circle: the song, its locators and the playhead.
Drag a bar, click a clip or a part of the song: Live does it, in orange.

    out      the picture
    section  a Table DAT: the section of the song that plays, its number, how far in it

From any script, with any address of LiveOSCQuery:

    screen = op('live_screen/logic').module
    screen.write('/live/tracks/0/mixer_device/volume/value', 0.5)
    screen.write('/live/tracks/0/clip_slots/0/fire')
    screen.jump('Drop')         # a locator, by its name or its number, 0 for the first one
"""

LOGIC = r'''# What comes from Live, what goes to it, and what is drawn.
import base64
import json
import math
import os
import queue
import socket
import struct
import threading
import time
import unicodedata

import cv2
import numpy as np

WIDTH, HEIGHT = 1280, 720
MIDDLE = 915, 322                               # the centre of the circle, from the upper left corner
LEFT = 540                                      # the width of the words, on the left
CORE, CLIPS, BARS = 78, (88, 136), (146, 282)   # its rings, in pixels from the centre
SONG = 40, 1240, 664, 696                       # the line of the song: left, right, top, bottom
SCENES, RINGS, COLUMNS = 8, 6, 260              # at most: clips of a track, rings of bars, bars around
TRACKS, DEVICES, PARAMETERS, MARKS = 64, 16, 256, 128       # at most: tracks, devices of a track, their parameters, locators
WHITE, GREY, DARK, ORANGE = (240, 239, 236), (141, 140, 137), (10, 10, 11), (245, 167, 66)
NOTHING = {"parts": [], "marks": [], "end": 32.0, "bar": 4.0}

state = {"run": 0, "link": None, "seen": 0.0, "news": None}      # news: what the thread that listens to Live has heard


# --- OSC and the WebSocket: Python's own library is enough

def padded(text):
    data = text.encode()
    return data + bytes(4 - len(data) % 4)


def packet(address, value=None):
    """One OSC message; without a value, what an address that is only triggered takes."""
    if value is None:
        return padded(address) + padded(",I")
    if isinstance(value, bool):
        return padded(address) + padded(",T" if value else ",F")
    if isinstance(value, str):
        return padded(address) + padded(",s") + padded(value)
    return padded(address) + (padded(",i") + struct.pack(">i", value) if isinstance(value, int)
                              else padded(",f") + struct.pack(">f", value))


def messages(data):
    """Each (address, first value) of an OSC packet, those of its bundles included."""
    if data.startswith(b"#bundle"):
        at = 16
        while at < len(data):
            size = struct.unpack_from(">i", data, at)[0]
            yield from messages(data[at + 4:at + 4 + size])
            at += 4 + size
        return

    def text(at):
        end = data.index(b"\0", at)
        return data[at:end].decode(), end + 4 - end % 4

    address, at = text(0)
    tags, at = text(at)
    tag = tags[1:2]
    if tag in ("T", "F"):
        yield address, tag == "T"
    elif tag == "s":
        yield address, text(at)[0]
    elif tag in ("i", "f", "d", "h"):
        yield address, struct.unpack_from(">" + tag.replace("h", "q"), data, at)[0]


class Link:
    """A WebSocket to LiveOSCQuery."""

    def __init__(self, host, port):
        self.socket = socket.create_connection((host, port), timeout=3)
        self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.lock, self.data, self.kind, self.parts = threading.Lock(), b"", 0, b""
        key = base64.b64encode(os.urandom(16)).decode()
        try:
            self.socket.sendall(("GET / HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                                 "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (host, port, key)).encode())
            while b"\r\n\r\n" not in self.data:
                self.more()
            head, self.data = self.data.split(b"\r\n\r\n", 1)
            if b" 101 " not in head.split(b"\r\n")[0]:        # LiveOSCQuery is still reading the set
                raise OSError(head[:80])
        except OSError:
            self.socket.close()
            raise

    def more(self):
        data = self.socket.recv(1 << 16)
        if not data:
            raise OSError("closed")
        self.data += data

    def send(self, data, kind=None):
        kind = kind or (1 if isinstance(data, str) else 2)
        data = data.encode() if isinstance(data, str) else data
        size, mask = len(data), os.urandom(4)
        head = bytes([128 | kind]) + (bytes([128 | size]) if size < 126 else
                                      b"\xfe" + struct.pack(">H", size) if size < 65536 else b"\xff" + struct.pack(">Q", size))
        if size:
            data = (np.frombuffer(data, np.uint8) ^ np.resize(np.frombuffer(mask, np.uint8), size)).tobytes()
        with self.lock:
            self.socket.sendall(head + mask + data)

    def receive(self, wait):
        """The next text or packet, None when none came in this time."""
        end = time.monotonic() + wait
        while True:
            size, at = (self.data[1] & 127, 2) if len(self.data) > 1 else (0, 1 << 60)
            if size > 125:
                form, at = (">H", 4) if size == 126 else (">Q", 10)
                size = struct.unpack_from(form, self.data, 2)[0] if len(self.data) >= at else 1 << 60
            if len(self.data) < at + size:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self.socket.settimeout(left)
                try:
                    self.more()
                except socket.timeout:
                    return None
                finally:
                    self.socket.settimeout(3)
                continue
            first, body, self.data = self.data[0], self.data[at:at + size], self.data[at + size:]
            kind = first & 15
            if kind == 8:
                raise OSError("closed")
            if kind == 9:
                self.send(body, 10)
            elif kind < 3:
                self.kind, self.parts = kind or self.kind, self.parts + body
                if first & 128:
                    whole, self.parts = self.parts, b""
                    return whole.decode() if self.kind == 1 else whole


# --- reading Live, in a thread: a first time, then each part of the set that changes

def leaf(node):
    return (node or {}).get("VALUE", [None])[0]


class Reader:
    def __init__(self, link, news):
        self.news = news
        self.link, self.parts, self.values, self.listened = link, {}, {}, {}
        self.dirty, self.quiet = {"/"}, 0.0     # what changed, and when it was said
        self.told = {}                          # what Live told since the last question: newer than its answer

    def ask(self, addresses, what="VALUE"):
        """What LiveOSCQuery answers for each address; those it does not have are not in it. Many at once
        cost little on the WebSocket, where HTTP would take a tick of Live for each."""
        answers, addresses = {}, list(addresses)
        for at in range(0, len(addresses), 200):
            for address in addresses[at:at + 200]:
                self.link.send("%s?%s&FULL_PATH" % (address, what))
            self.link.send("/?ACCESS&FULL_PATH")            # asked last: its answer says that no other one will come
            late = time.monotonic() + 10
            while True:
                node = self.hear(0.5)
                if node and node.get("FULL_PATH") == "/":
                    break
                if node:
                    answers[node["FULL_PATH"]] = node
                if time.monotonic() > late:
                    raise OSError("no answer")
        return answers

    def hear(self, wait):
        """Waits for one message. Gives back an answer; keeps what Live tells."""
        got = self.link.receive(wait)
        if got is None:
            return None
        if isinstance(got, bytes):
            for address, value in messages(got):
                if address.endswith("/value_text"):
                    self.news.put(("text", address, value))
                    continue
                self.values[address] = self.told[address] = value
                self.news.put(("value", address, value))
                if address.rsplit("/", 1)[1] in ("name", "color", "time", "last_event_time"):
                    self.change(address)
            return None
        node = json.loads(got)
        if "COMMAND" not in node:
            if node.get("FULL_PATH", "").endswith("/value_text"):
                self.news.put(("text", node["FULL_PATH"], leaf(node)))
            return node
        data = node.get("DATA")
        for path in ([data.get("OLD"), data.get("NEW"), data.get("FULL_PATH")] if isinstance(data, dict) else [data]):
            if node["COMMAND"].startswith("PATH_") and isinstance(path, str):
                self.change(path)
        return None

    def change(self, path):
        self.dirty.add(path)
        self.quiet = time.monotonic()

    def read(self):
        """Reads again what changed: one track when only it did, else everything."""
        dirty, self.dirty = self.dirty, set()
        owners = {"/".join(path.split("/")[:4]) for path in dirty}
        if not owners <= set(self.parts) | {"/live/cue_points", "/live/last_event_time"} \
                or any(path in self.parts for path in dirty):       # a track came, went or has a new place
            owners = None
        before, self.told = set(self.listened), {}
        if owners is None or owners & set(self.parts):
            self.tracks([part for part in self.parts if owners and part in owners])
        if owners is None or not owners <= set(self.parts):
            self.song()
        wanted = {address for part in self.parts.values() for address in part["follow"]} | self.of_song
        for address in before - wanted:
            self.link.send(json.dumps({"COMMAND": "IGNORE", "DATA": address}))
        for address in wanted:                  # said again: after a change an address may be another thing
            if address not in before or owners is None or "/".join(address.split("/")[:4]) in owners:
                self.link.send(json.dumps({"COMMAND": "LISTEN", "DATA": address}))
        self.listened = dict.fromkeys(wanted)
        self.values.update(self.told)
        self.told = {}                          # the new ones, once more: they may have moved before they were listened to
        self.values.update((address, leaf(node)) for address, node in self.ask(wanted - before).items())
        self.values.update(self.told)
        song = dict(self.of, parts=list(self.parts.values()))
        self.news.put(("song", song, {address: self.values.get(address) for address in wanted}))

    def tracks(self, only):
        again = only
        if not only:
            again, n = [], 0
            while n < TRACKS:
                names = ["/live/tracks/%d" % i for i in range(n, n + 16)]
                got = self.ask(name + "/name" for name in names)
                again += [name for name in names if name + "/name" in got]
                n = n + 16 if len(got) == 16 else TRACKS
            others = ["/live/return_tracks/%d" % i for i in range(12)] + ["/live/master_track"]
            got = self.ask(name + "/name" for name in others)
            again += [name for name in others if name + "/name" in got]
        leaves = "name", "color", "mute", "solo", "arm", "playing_slot_index", "fired_slot_index", "output_meter_level"
        slot = "clip_slots/%d/clip/"
        got = self.ask([at + "/" + name for at in again for name in leaves]
                       + [at + "/devices/%d/name" % i for at in again for i in range(DEVICES)]
                       + [at + "/" + slot % i + name for at in again for i in range(SCENES) for name in ("name", "color")]
)
        bars = self.parameters([at + "/mixer_device/" + name for at in again for name in ("volume", "panning")]
                               + [at + "/mixer_device/sends/%d" % i for at in again for i in range(12)])
        devices = [address[:-4] + "parameters/%d" for address in got if "/devices/" in address]
        for n in range(0, PARAMETERS, 32):      # 32 of each device, then the next ones of those that have more
            more = self.parameters([device % i for device in devices for i in range(n, n + 32)])
            devices = [device for device in devices if device % (n + 31) in more]
            bars.update(more)
            if not devices:
                break
        parts = {}
        for at in again:
            here = {address[len(at) + 1:]: node for address, node in got.items() if address.startswith(at + "/")}
            part = parts[at] = {"at": at, "name": leaf(here["name"]) or "", "color": leaf(here.get("color")) or 0x8d8c89,
                                "bars": [], "clips": {}, "follow": []}
            follow = {at + "/" + name: leaf(here[name]) for name in leaves if name in here}
            for i in range(SCENES):
                if slot % i + "name" in here:
                    part["clips"][i] = {"name": leaf(here[slot % i + "name"]) or "Clip", "color": leaf(here.get(slot % i + "color")) or part["color"]}
                    follow.update((at + "/" + slot % i + name, leaf(here[slot % i + name])) for name in ("name", "color") if slot % i + name in here)
            for where, bar in bars.items():
                if where.startswith(at + "/"):
                    part["bars"].append(bar)
                    follow[bar["at"]] = bar.pop("value")
            for name in ("mute", "solo", "arm"):
                if name in here:
                    part["bars"].append({"at": at + "/" + name, "of": None, "name": name.title(), "low": 0, "high": 1, "steps": True})
            part["follow"] = list(follow)
            self.values.update(follow)
        self.parts = {**self.parts, **parts} if only else parts

    def parameters(self, places):
        """The parameters of Live at these places, in this order, each with its range and its value."""
        values = self.ask([at + "/value" for at in places], "VALUE&RANGE")
        there = [at for at in places if values.get(at + "/value", {}).get("RANGE")]
        about = self.ask(at + name for at in there for name in ("/name", "/is_quantized"))
        found = {}
        for at in there:
            node = values[at + "/value"]
            low, high = node["RANGE"][0].get("MIN"), node["RANGE"][0].get("MAX")
            if low is not None and high is not None and high > low:
                found[at] = {"at": at + "/value", "of": at, "name": leaf(about.get(at + "/name")) or "", "low": low, "high": high,
                             "steps": bool(leaf(about.get(at + "/is_quantized"))), "value": leaf(node)}
        return found

    def song(self):
        names = "current_song_time", "is_playing", "tempo", "last_event_time", "signature_numerator", "signature_denominator"
        got = self.ask(["/live/%s" % name for name in names] + ["/live/cue_points/%d/%s" % (i, name)
                                                                      for i in range(MARKS) for name in ("name", "time")])
        values = {address: leaf(node) for address, node in got.items()}
        marks = [{"n": i, "name": values.get("/live/cue_points/%d/name" % i, ""), "time": values["/live/cue_points/%d/time" % i]}
                 for i in range(MARKS) if "/live/cue_points/%d/time" % i in values]
        marks.sort(key=lambda mark: mark["time"])           # Live gives them in the order they were made
        bar = 4.0 * values.get("/live/signature_numerator", 4) / values.get("/live/signature_denominator", 4)
        last = max([values.get("/live/last_event_time") or 0, 8 * bar] + [mark["time"] + bar for mark in marks])
        self.of = {"marks": marks, "bar": bar, "end": math.ceil(last / bar) * bar}
        self.of_song = set(values)
        self.values.update(values)


def listening(run, news, host, port):
    link, here = None, lambda: state["run"] == run and time.monotonic() - state["seen"] < 5     # no frame: the component is gone
    while here():
        try:
            link = Link(host, port)
            reader = Reader(link, news)
            while here():
                if reader.dirty and time.monotonic() - reader.quiet > 0.05:
                    reader.read()
                    state["link"] = link
                reader.hear(0.05)
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error):
            pass                                # Live is closed, or its set changed under the reading: again
        state["link"] = None
        if link is not None:
            link.socket.close()
        if here():
            news.put(("song", None, {}))
            time.sleep(1)
    if state["run"] == run:
        state["run"] = 0                        # begins again with the next frame


def start():
    """Begin to listen to Live, at the address of the parameters."""
    state["runs"] = state["run"] = state.get("runs", 0) + 1
    state["news"], state["seen"] = queue.Queue(), time.monotonic()
    empty()
    p = parent().par
    threading.Thread(target=listening, args=(state["run"], state["news"], p.Address.eval(), int(p.Httpport)), daemon=True).start()


# --- the way back

def write(address, value=None):
    """Give any address of Live a value, or trigger it."""
    link = state["link"]
    if link is None:
        return False
    try:
        link.send(packet(address, value))
    except OSError:
        return False
    if value is not None:
        state["values"][address] = value        # LiveOSCQuery does not send one's own writes back
    moved(address, value, True)
    return True


def jump(where):
    """Go to a locator, by its name or its number in the song."""
    marks = state["song"]["marks"]
    if isinstance(where, str):
        where = next((i for i, mark in enumerate(marks) if mark["name"] == where), -1)
    if 0 <= where < len(marks):
        write("/live/cue_points/%d/jump" % marks[where]["n"])


def under(u, v):
    """What is at a place of the picture, 0 to 1 from its lower left corner: its kind, which one, and how far along it."""
    left, right, top, bottom = SONG
    if left <= u * WIDTH < right and top - 4 <= (1 - v) * HEIGHT < bottom + 4:
        return "song", section(state["song"], (u * WIDTH - left) / (right - left) * state["song"]["end"])[0], 0.0
    x, y = u * WIDTH - MIDDLE[0], v * HEIGHT - (HEIGHT - MIDDLE[1])
    far, turn = math.hypot(x, y), math.atan2(x, y) / (2 * math.pi) % 1
    if far < CORE:
        return "core", None, 0.0
    column = int(turn * state["around"])
    part = int(state["table"][1, column, 0])
    if part < 0:
        return None, None, 0.0
    if CLIPS[0] <= far < CLIPS[1]:
        return "clip", (part, int((far - CLIPS[0]) / (CLIPS[1] - CLIPS[0]) * SCENES)), 0.0
    if BARS[0] <= far < BARS[1]:
        ring, along = divmod((far - BARS[0]) / (BARS[1] - BARS[0]) * state["rings"], 1)
        return "bar", state["places"].get((int(ring), column)), along
    return None, None, 0.0


def hand(down, u, v):
    """The mouse, at each frame."""
    held = state["held"]
    if down and held is None:
        kind, which, along = under(u, v)
        state["held"] = which if kind == "bar" and which else {}
        if kind == "core":
            write("/live/stop_playing" if state["values"].get("/live/is_playing") else "/live/start_playing")
        elif kind == "song":
            jump(which)
        elif kind == "clip" and which[1] in state["song"]["parts"][which[0]]["clips"]:
            write("%s/clip_slots/%d/fire" % (state["song"]["parts"][which[0]]["at"], which[1]))
        elif kind == "bar" and which:
            if which["of"] is None:             # on or off
                write(which["at"], not state["values"].get(which["at"]))
            else:
                write(which["of"] + "/begin_gesture")
    elif down and held and held["of"]:
        x, y = u * WIDTH - MIDDLE[0], v * HEIGHT - (HEIGHT - MIDDLE[1])
        ring = state["cells"][held["at"]][0]
        along = (math.hypot(x, y) - BARS[0]) / (BARS[1] - BARS[0]) * state["rings"] - ring
        value = held["low"] + min(1.0, max(0.0, (along - 0.06) / 0.88)) * (held["high"] - held["low"])
        value = float(round(value)) if held["steps"] else value
        if value != state["values"].get(held["at"]):
            write(held["at"], value)
    elif not down and held is not None:
        if held and held["of"]:
            write(held["of"] + "/end_gesture")
        state["held"] = None


# --- what is known, and where it is in the picture

def empty():
    state.update(song=None, values={}, note="", around=COLUMNS, rings=1, cells={}, places={}, bars={}, held=None, log=[], now=None,
                 text="", wrote=-1.0, stale=True, labels=None, words=None, beat=0.0, heard=0.0, section=None,
                 count=0, rate=0, since=0.0, level=0.0, shown=None)
    state["table"] = np.zeros((20, 512, 4), np.float32)
    state["ages"] = np.full((2, RINGS, 512), -1e9)          # when each bar moved: in Live, from here
    state["began"] = np.full((2, 512), -1e9)                # when its trait left, once for a long move
    state["flow"] = np.zeros((2, 512), np.float32)          # the ring it goes to


def rgb(color):
    return color >> 16 & 255, color >> 8 & 255, color & 255


def section(song, beat):
    """The locator one is after: its place among the locators, -1 before the first, and how far to the next, 0 to 1."""
    marks, n = song["marks"], -1
    while n + 1 < len(marks) and marks[n + 1]["time"] <= beat + 1e-3:
        n += 1
    if n < 0:
        return -1, 0.0
    start = marks[n]["time"]
    stop = marks[n + 1]["time"] if n + 1 < len(marks) else song["end"]
    return n, min(1.0, max(0.0, (beat - start) / max(1e-6, stop - start)))


def arrange(counts):
    """How many rings, and how many columns for each track, for these numbers of bars: as few rings as fit."""
    for rings in range(1, RINGS + 1):
        wide = [max(3, math.ceil(count / rings)) for count in counts]
        if sum(wide) + len(wide) <= COLUMNS or rings == RINGS:
            break
    while sum(wide) + len(wide) > COLUMNS and max(wide) > 3:        # too many: the longest ones lose their last bars
        wide[wide.index(max(wide))] -= 1
    return rings, wide


def place(song):
    """Puts each track, each clip and each bar at its place in the numbers the shader reads."""
    table, parts = state["table"], song["parts"]
    table[:] = 0
    table[1, :, 0] = table[12:18, :, 0] = -1
    rings, wide = arrange([len(part["bars"]) for part in parts])
    state["rings"], state["around"] = rings, max(1, sum(wide) + len(wide))
    state["cells"], state["places"], state["bars"] = {}, {}, {}
    column = 0
    for p, (part, width) in enumerate(zip(parts, wide)):
        part["turn"] = (column + width / 2) / state["around"]
        table[1, column:column + width] = p, column, column + width, 0
        table[3, p, :3] = np.array(rgb(part["color"])) / 255
        for i, bar in enumerate(part["bars"][:width * rings]):
            at = i // width if rings > 1 else 0, column + i % width
            state["cells"][bar["at"]], state["places"][at], state["bars"][bar["at"]] = at, bar, (part, bar)
            table[12 + at[0], at[1], 1] = min(1.0, max(0.0, -bar["low"] / (bar["high"] - bar["low"])))
            fill(bar["at"])
        for i, clip in part["clips"].items():
            table[4 + i, p, :3] = np.array(rgb(clip["color"])) / 255
        column += width + 1
    for i, mark in enumerate(song["marks"]):
        after = song["marks"][i + 1]["time"] if i + 1 < len(song["marks"]) else song["end"]
        table[18, i] = mark["time"] / song["end"], after / song["end"], 0, 0


def fill(address):
    ring, column = state["cells"][address]
    bar, value = state["bars"][address][1], state["values"].get(address)
    state["table"][12 + ring, column, 0] = min(1.0, max(0.0, (float(value or 0) - bar["low"]) / (bar["high"] - bar["low"])))


def run(address, way):
    """Sends a trait along a bar: 0 out of Live, 1 back to it."""
    now, (ring, column) = state["seconds"], state["cells"][address]
    if now - state["ages"][way, :, column].max() > 0.5:
        state["began"][way, column] = now
    state["ages"][way, ring, column], state["flow"][way, column] = now, ring


def moved(address, value, back=False):
    """Something moved, in Live or from here: its bar, its trait, its line."""
    now = state["seconds"]
    if address in state["cells"]:
        fill(address)
        run(address, int(back))
        part, bar = state["bars"][address]
        color, shown = part["color"], state["now"]
        if shown is None or back or shown["at"] == address or now - shown["when"] > 0.7:    # one at a time, long enough to be read
            if shown is None or shown["at"] != address:
                state["text"] = ""
            state["now"] = {"at": address, "part": part["name"], "name": bar["name"], "color": color, "back": back, "of": bar["of"], "when": now}
    elif address.endswith("_gesture") or address.endswith("output_meter_level") or address == "/live/current_song_time":
        return                                  # they would fill the list
    else:
        color = 0xf0efec
    for line in state["log"]:
        if line["at"] == address and line["back"] == back:
            line["value"] = value
            break
    else:
        state["log"] = [{"at": address, "value": value, "back": back, "color": color}] + state["log"][:9]
    state["stale"] = True


# --- the words

def plain(text):
    """What the fonts of OpenCV can write."""
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()


def words(picture, text, x, y, size, color, room=None, thick=1, center=False):
    """Text whose line starts at (x, y), cut to a width. The pictures of words are drawn twice as large."""
    text, size, thick = plain(text), size * 2, thick * 2
    wide = lambda: cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, size, thick)[0][0] / 2
    while room is not None and text and wide() > room:
        text = text[:-1]
    x = x - wide() / 2 if center else x
    cv2.putText(picture, text, (int(x * 2), int(y * 2)), cv2.FONT_HERSHEY_DUPLEX, size, tuple(color) + (255,), thick, cv2.LINE_AA)


def sheet(width, height):
    return np.zeros((height * 2, width * 2, 4), np.uint8)


def smaller(picture):
    return cv2.resize(picture, (picture.shape[1] // 2, picture.shape[0] // 2), interpolation=cv2.INTER_AREA)


def arrow(picture, x, y, back, color):
    side = -1 if back else 1                    # out of Live, or into it
    points = np.array([(x + 5 - 5 * side, y - 5), (x + 5 - 5 * side, y + 5), (x + 5 + 5 * side, y)]) * 2
    cv2.fillPoly(picture, [points.astype(np.int32)], tuple(color) + (255,), cv2.LINE_AA)


def number(value):
    return "" if value is None else ("on" if value else "off") if isinstance(value, bool) else \
        "%.3f" % value if isinstance(value, float) else str(value)


def draw_labels(song):
    """The names of the tracks, around the circle."""
    picture = sheet(WIDTH, HEIGHT)
    last = -1.0
    for part in song["parts"]:
        turn, far = part["turn"], BARS[1] + 12
        if turn - last < 0.018:                 # no room for its name
            continue
        last, side = turn, math.sin(2 * math.pi * turn)
        x, y = MIDDLE[0] + far * side, MIDDLE[1] - far * math.cos(2 * math.pi * turn)
        name, room = plain(part["name"]), WIDTH - 6 - x if side > 0.3 else x - LEFT if side < -0.3 else 160
        while name and cv2.getTextSize(name, cv2.FONT_HERSHEY_DUPLEX, 0.4, 1)[0][0] > room:
            name = name[:-1]
        wide = cv2.getTextSize(name, cv2.FONT_HERSHEY_DUPLEX, 0.4, 1)[0][0]
        words(picture, name, x if side > 0.3 else x - wide if side < -0.3 else x - wide / 2, y + 5, 0.4, rgb(part["color"]))
    return smaller(picture)


def draw_song(song):
    """The words of the line of the song: where it is, above, and the names of its locators, in it."""
    left, right, top, bottom = SONG
    up, n = top - 26, state["section"]
    line = sheet(WIDTH, HEIGHT - up)
    if not song["parts"]:
        return line
    beat, marks = max(0.0, state["beat"]), song["marks"]
    here = marks[n]["name"] + "   " if n is not None and n >= 0 else ""
    words(line, "SONG", left, 16, 0.42, GREY)
    words(line, "%sbar %d . %d" % (here, beat // song["bar"] + 1, beat % song["bar"] + 1), left + 52, 16, 0.42, WHITE, 400)
    for i, mark in enumerate(marks):
        x = left + mark["time"] / song["end"] * (right - left)
        after = left + (marks[i + 1]["time"] if i + 1 < len(marks) else song["end"]) / song["end"] * (right - left)
        if after - x > 24:
            words(line, mark["name"], x + 8, (top + bottom) / 2 - up + 5, 0.42, WHITE if i == n else (190, 189, 186), after - x - 12)
    return line


def draw_words(song):
    """What moved, on the left, and the song, in the middle of the circle."""
    left, now = sheet(LEFT, HEIGHT), state["now"]
    words(left, "ABLETON LIVE", 40, 56, 0.5, GREY)
    if state["note"]:
        words(left, state["note"], 40, 120, 0.5, WHITE, 490)
    elif now is None:
        words(left, "Move anything in Live.", 40, 130, 0.9, WHITE, 490)
    else:
        color = ORANGE if now["back"] else rgb(now["color"])
        arrow(left, 40, 88, now["back"], color)
        words(left, "from TouchDesigner to Live" if now["back"] else "from Live to TouchDesigner", 62, 93, 0.5, color)
        words(left, now["name"], 38, 148, 1.5, WHITE, 490, 2)
        words(left, now["part"], 40, 182, 0.6, GREY, 490)
        words(left, state["text"] or number(state["values"].get(now["at"])), 38, 244, 1.5, color, 490, 2)
    for i, line in enumerate(state["log"]):
        fade, y = 1 - i / 14, 296 + i * 25
        color = [int(c * fade) for c in (ORANGE if line["back"] else rgb(line["color"]))]
        arrow(left, 40, y - 5, line["back"], color)
        words(left, line["at"], 62, y, 0.42, [int(c * fade) for c in WHITE], 372)
        words(left, number(line["value"]), 442, y, 0.42, color, 90)
    if song["parts"]:
        words(left, "%d values followed, %d a second" % (state["count"], state["rate"]), 40, 566, 0.5, WHITE, 490)
        words(left, "Drag a bar, click a clip or the song: Live does it.", 40, 590, 0.5, GREY, 490)
    core = sheet(2 * CORE, 2 * CORE)
    if song["parts"]:
        words(core, "Live", CORE, CORE + 2, 0.7, WHITE, 132, 1, True)
        words(core, "playing" if state["values"].get("/live/is_playing") else "stopped", CORE, CORE + 26, 0.45, GREY, 120, 1, True)
    whole = state["labels"].copy()
    whole[:, :LEFT] = smaller(left)
    top, side = MIDDLE[1] - CORE, MIDDLE[0] - CORE
    whole[top:top + 2 * CORE, side:side + 2 * CORE] = smaller(core)
    whole[SONG[2] - 26:] = smaller(draw_song(song))
    return whole[::-1].copy()                   # TouchDesigner has its first row at the bottom


# --- each frame of TouchDesigner

def tell(song, n, far):
    """The table `section`: its first row says what the columns are."""
    table = op("section")
    row = [song["marks"][n]["name"], n, round(far, 3)] if n >= 0 else ["", -1, 0]
    if table.numRows != 2:
        table.clear()
        table.appendRow(["name", "number", "progress"])
        table.appendRow(row)
    else:
        for column, cell in enumerate(row):
            table[1, column] = cell


def hear():
    """Takes what the thread has heard since the last frame."""
    while not state["news"].empty():
        kind, what, value = state["news"].get()
        if kind == "value":
            state["rate_of"] = state.get("rate_of", 0) + 1
            if what == "/live/current_song_time":
                state["heard"] = state["seconds"]
            if state["values"].get(what) != value:
                state["values"][what] = value
                moved(what, value)
        elif kind == "text":
            if what == state["shown"]:
                state["text"], state["stale"] = value or "", True
        else:
            p, old = parent().par, state["song"]
            state["note"] = "" if what else "No answer at %s:%d: is LiveOSCQuery on?" % (p.Address.eval(), int(p.Httpport))
            state["song"], state["values"], state["count"] = what or NOTHING, value, len(value)
            if not what:
                state["log"], state["now"], state["shown"] = [], None, None
            state["ages"][:] = state["began"][:] = -1e9
            place(state["song"])
            state["labels"], state["held"], state["stale"] = draw_labels(state["song"]), None, True
            before = {part["at"]: (part["name"], len(part["bars"]), len(part["clips"])) for part in (old or NOTHING)["parts"]}
            for part in state["song"]["parts"]:             # a track that is new, or has something new, comes out of the centre
                if before.get(part["at"]) != (part["name"], len(part["bars"]), len(part["clips"])):
                    for bar in part["bars"]:
                        if bar["at"] in state["cells"]:
                            run(bar["at"], 0)


def spell():
    """Follows the value of what moved last as Live writes it: 1.20 kHz, -6.0 dB."""
    link, now = state["link"], state["now"]
    wanted = now["of"] + "/value_text" if now and now["of"] else None
    if link is None or wanted == state["shown"]:
        return
    try:
        if state["shown"]:
            link.send(json.dumps({"COMMAND": "IGNORE", "DATA": state["shown"]}))
        if wanted:
            link.send(json.dumps({"COMMAND": "LISTEN", "DATA": wanted}))
            link.send(wanted + "?VALUE&FULL_PATH")
        state["shown"] = wanted
    except OSError:
        pass


def frame(seconds):
    state["seconds"], state["seen"] = seconds, time.monotonic()
    if not state["run"]:
        start()
    hear()
    if state["song"] is None:
        state["song"], state["note"], state["labels"] = NOTHING, "Looking for Live.", np.zeros((HEIGHT, WIDTH, 4), np.uint8)
        place(NOTHING)
    song, values, table = state["song"], state["values"], state["table"]
    panel = parent().panel
    hand(panel.lselect.val > 0, panel.u.val, panel.v.val)

    playing = bool(values.get("/live/is_playing"))
    late = min(0.25, max(0.0, seconds - state["heard"])) if playing else 0.0    # Live tells about ten times a second
    beat = (values.get("/live/current_song_time") or 0.0) + late * (values.get("/live/tempo") or 120.0) / 60
    n, far = section(song, beat)
    if (n, int(beat)) != (state["section"], int(state["beat"])):
        state["stale"] = True
    state["beat"], state["section"] = beat, n
    level = 0.0
    for p, part in enumerate(song["parts"]):
        loud = float(values.get(part["at"] + "/output_meter_level") or 0.0)
        level, table[3, p, 3] = max(level, loud), loud
        plays, fired = values.get(part["at"] + "/playing_slot_index"), values.get(part["at"] + "/fired_slot_index")
        for i in part["clips"]:
            table[4 + i, p, 3] = 3 if i == fired else 2 if i == plays else 1
    state["level"] += (level - state["level"]) * (0.6 if level > state["level"] else 0.15)
    table[0, 0] = state["around"], state["rings"], state["level"], seconds % 1000
    table[0, 1] = beat / song["end"], len(song["marks"]), n, float(playing)
    ages = np.minimum(seconds - state["ages"], 100)
    table[12:18, :, 2], table[12:18, :, 3] = ages[0], ages[1]
    table[2, :, 0], table[2, :, 1] = ages[0].min(axis=0), ages[1].min(axis=0)
    table[2, :, 2], table[2, :, 3] = state["flow"]
    table[19, :, 0], table[19, :, 1] = np.minimum(seconds - state["began"], 100)

    if not 0 <= seconds - state["since"] < 1:
        rate = state.get("rate_of", 0)
        state["stale"] = state["stale"] or rate != state["rate"]
        state["since"], state["rate"], state["rate_of"] = seconds, rate, 0
    spell()
    if state["stale"] and not 0 <= seconds - state["wrote"] < 0.06:
        state["wrote"], state["stale"] = seconds, False
        state["words"] = draw_words(song)
        op("words").cook(force=True)
    op("numbers").cook(force=True)
    tell(song, n, far)
'''

SHADER = '''// The circle. Input 0: the numbers, 1: the words.
out vec4 fragColor;
const vec2 SIZE = vec2(1280.0, 720.0), MIDDLE = vec2(915.0, 398.0);               // from the lower left corner
const float CORE = 78.0, TURN = 6.2831853;
const vec2 CLIPS = vec2(88.0, 136.0), BARS = vec2(146.0, 282.0);
const vec4 SONG = vec4(40.0, 1240.0, 24.0, 56.0);                       // left, right, bottom, top
const vec3 ORANGE = vec3(0.961, 0.655, 0.259), RED = vec3(1.0, 0.353, 0.212);

vec4 number(int x, int y) { return texelFetch(sTD2DInputs[0], ivec2(x, y), 0); }
float inside(float x, float low, float high) { return clamp(x - low + 0.5, 0.0, 1.0) * clamp(high - x + 0.5, 0.0, 1.0); }

// what runs between the centre and a bar: `way` is 1 out of Live, -1 back to it
float trait(float far, float to, float age, float began, float time, float way)
{
    float lit = exp(-age * 3.5) * step(age, 2.0), head = way > 0.0 ? began / 0.18 : 1.0 - began / 0.18;
    float gone = way > 0.0 ? step(far, mix(CORE, to, head)) : step(mix(CORE, to, head), far);
    float dash = smoothstep(0.3, 0.6, abs(fract((far - way * time * 150.0) / 15.0) - 0.5) * 2.0);
    return far > CORE && far < to ? lit * gone * dash : 0.0;
}

void main()
{
    vec2 at = vUV.st * SIZE - MIDDLE;
    float far = length(at), turn = fract(atan(at.x, at.y) / TURN);
    vec4 whole = number(0, 0), song = number(1, 0);
    vec3 color = vec3(0.039, 0.039, 0.043);

    float ring = abs(far - (CORE - 4.0 + 3.0 * whole.z));                 // the centre: Live, as loud as it plays
    color += vec3(0.94) * exp(-ring * (1.6 - whole.z)) * (0.25 + 0.75 * whole.z);

    float across = turn * whole.x;
    int column = int(across);
    vec4 own = number(column, 1);
    if (own.x >= 0.0 && far > CORE && far < BARS.y + 2.0) {
        vec4 track = number(int(own.x), 3), flow = number(column, 2), began = number(column, 19);
        float pixel = TURN * far / whole.x;                               // the width of a column here
        float side = min(fract(across), 1.0 - fract(across)) * pixel;   // from its edges
        if (far >= CLIPS.x && far < CLIPS.y) {
            float along = (far - CLIPS.x) / (CLIPS.y - CLIPS.x) * 8.0;
            vec4 clip = number(int(own.x), 4 + int(along));
            float edge = min(across - own.y, own.z - across) * pixel;
            float cell = inside(fract(along) * 6.0, 0.5, 5.0) * clamp(edge, 0.0, 1.0);
            float lit = clip.w > 2.5 ? step(0.5, fract(whole.w * 4.0)) : clip.w > 1.5 ? 1.0 + 0.5 * track.w : 0.5;
            color = mix(color, clip.w > 0.5 ? clip.rgb * lit : vec3(0.075), cell);
        }
        if (far >= BARS.x && far < BARS.y) {
            float along = (far - BARS.x) / (BARS.y - BARS.x) * whole.y, tall = (BARS.y - BARS.x) / whole.y;
            vec4 bar = number(column, 12 + int(along));
            if (bar.x >= 0.0) {
                float here = (fract(along) - 0.06) / 0.88;
                float body = clamp(side - min(1.0, pixel * 0.12) + 0.5, 0.0, 1.0) * inside(here * tall, 0.0, tall);
                float full = inside(here * tall, min(bar.x, bar.y) * tall - 1.0, max(bar.x, bar.y) * tall + 1.0);
                float told = exp(-bar.z * 2.5), gave = exp(-bar.w * 2.5);
                vec3 lit = track.rgb * 0.62;
                lit = mix(lit, mix(track.rgb, vec3(1.0), 0.55), told);
                lit = mix(lit, ORANGE, gave);
                color = mix(color, mix(vec3(0.085) + 0.10 * lit * max(told, gave), lit, full), body);
            }
        }
        float middle = clamp(min(3.4, pixel * 0.35) + 0.5 - abs(fract(across) - 0.5) * pixel, 0.0, 1.0), tall = (BARS.y - BARS.x) / whole.y;
        color = mix(color, mix(track.rgb, vec3(1.0), 0.4), middle * trait(far, BARS.x + flow.z * tall, flow.x, began.x, whole.w, 1.0));
        color = mix(color, ORANGE, middle * trait(far, BARS.x + flow.w * tall, flow.y, began.y, whole.w, -1.0));
    }

    vec2 pixel = vUV.st * SIZE;                                          // the song, a line of its own, and its locators
    float when = (pixel.x - SONG.x) / (SONG.y - SONG.x);
    if (when >= 0.0 && when < 1.0 && pixel.y > SONG.z && pixel.y < SONG.w) {
        color = vec3(when < song.x ? 0.15 : 0.085);
        for (int i = 0; i < min(int(song.y), 128); i++) {
            vec4 part = number(i, 18);
            if (when >= part.x && when < part.y) {
                color = vec3((float(i) == song.z ? 0.30 : 0.15) + (when < song.x ? 0.07 : 0.0));
                color *= step(2.0, (when - part.x) * (SONG.y - SONG.x));
            }
        }
    }
    if (pixel.y > SONG.z - 5.0 && pixel.y < SONG.w + 5.0)
        color = mix(color, RED, clamp(1.7 - abs(pixel.x - mix(SONG.x, SONG.y, song.x)), 0.0, 1.0));
    vec4 word = texture(sTD2DInputs[1], vUV.st);
    fragColor = TDOutputSwizzle(vec4(mix(color, word.rgb / max(word.a, 0.001), word.a), 1.0));
}
'''

PICTURE = '''def onCook(scriptOp):
    picture = op("logic").module.state.get("%s")
    if picture is not None:
        scriptOp.copyNumpyArray(picture)
'''

FRAME = '''def onStart():
    return


def onFrameStart(frame):
    op("logic").module.frame(absTime.seconds)
'''

CHANGED = '''def onValueChange(par, prev):
    op("logic").module.start()


def onPulse(par):
    if par.name == "Window":
        parent().openViewer()
    else:
        op("logic").module.start()
'''


def build(where, name="live_screen"):
    old = where.op(name)
    if old:
        old.destroy()
    comp = where.create(containerCOMP, name)
    comp.par.w, comp.par.h = 1280, 720
    page = comp.appendCustomPage("LiveOSCQuery")
    page.appendStr("Address", label="Address of Live's computer")
    page.appendInt("Httpport", label="Port")
    page.appendPulse("Window", label="Open in a window, to touch it")
    page.appendPulse("Refresh", label="Connect again")
    comp.par.Address, comp.par.Httpport = "127.0.0.1", 7120

    def add(kind, title, x, y, text=None):
        node = comp.create(kind, title)
        node.nodeX, node.nodeY = x, y
        if text is not None:
            node.text = text
        return node

    add(textDAT, "logic", 0, 300, LOGIC)
    add(tableDAT, "section", 200, 300)
    draw = add(glslTOP, "draw", 400, -100)
    for i, (title, key) in enumerate((("numbers", "table"), ("words", "words"))):
        script = add(textDAT, title + "_script", 0, -100 - 150 * i, PICTURE % key)
        picture = add(scriptTOP, title, 200, -100 - 150 * i)
        picture.par.callbacks = script.name
        draw.inputConnectors[i].connect(picture)
    add(textDAT, "shader", 400, 0, SHADER)
    draw.par.pixeldat = "shader"
    draw.par.outputresolution = "custom"
    draw.par.resolutionw, draw.par.resolutionh = 1280, 720
    draw.par.format = "rgba8fixed"
    add(outTOP, "out", 600, -100).inputConnectors[0].connect(draw)
    comp.par.top = "./out"                # inside the component: "out" alone would be beside it

    changed = add(parameterexecuteDAT, "changed", 400, 150, CHANGED)
    changed.par.op = ".."
    changed.par.pars = "Address Httpport Window Refresh"
    changed.par.valuechange = changed.par.onpulse = True
    clock = add(executeDAT, "clock", 600, 300, FRAME)
    clock.par.framestart = True
    return comp


if "me" in globals():           # run in TouchDesigner, not read by a test
    made = build(me.parent())
    made.nodeX, made.nodeY = me.nodeX + 200, me.nodeY
