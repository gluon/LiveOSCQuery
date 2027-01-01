# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The values of Ableton Live you choose, as CHOP channels in TouchDesigner, and
the way back, through LiveOSCQuery.

Drop this file in a TouchDesigner network, right-click the Text DAT it becomes,
Run Script. It builds a component, `live_channels`, and opens its window: the
song, the scenes, the tracks, their clips and their devices, by their names.
Type a few letters, or open a track, and click what you want: it is a channel.
Live sends that and nothing else. Or press Grab, and move a knob in Live: it
comes. Live needs LiveOSCQuery chosen as a control surface, and nothing in the
set: no device to add, nothing to map.

Both ways. Each thing chosen is also a parameter of the component, on its page
Channels: it follows Live, and it moves Live when you turn it, or when a CHOP is
dropped on it.

    out     one channel for each thing chosen: drums/volume, song/beat,
            bass/auto_filter/frequency
    in      a channel with one of these names moves Live each time it changes
    chosen  a Table DAT: what is chosen. It is saved with the project, and found
            again by its names the next time

For a second Live, on another computer: copy the component, and give the copy
its address.

From any script:

    live = op('live_channels/logic').module
    live.give('drums/volume', 0.5)
    live.choose('/live/tracks/0/mixer_device/volume/value')
    live.write('/live/scenes/0/fire')       # any address of LiveOSCQuery
"""

LOGIC = r'''# What is chosen, what comes from Live, what goes to it, and the window.
import base64
import json
import os
import queue
import re
import socket
import struct
import threading
import time
import unicodedata

import cv2
import numpy as np

WIDTH, HEIGHT = 480, 720                        # the window
TOP, ROW, FOOT = 118, 24, 34                    # its heading, one of its lines, its last words
TRACKS, DEVICES, PARAMETERS, SLOTS, SENDS, MARKS = 64, 16, 256, 64, 12, 128      # at most
WHITE, GREY, DARK, ORANGE = (240, 239, 236), (141, 140, 137), (10, 10, 11), (245, 167, 66)
SONG = (("beat", "Beat, 0 to 1"), ("bar", "Bar, 0 to 1"), ("position", "Position, in beats"), ("section", "Section, its number"),
        ("progress", "Section, 0 to 1"), ("tempo", "Tempo"), ("play", "Play"))
TIME = ("/live/current_song_time", "/live/is_playing", "/live/tempo", "/live/signature_numerator", "/live/signature_denominator")
COLUMNS = ("channel", "address", "track", "device", "value")
NOTHING = {"tracks": [], "scenes": [], "marks": [], "end": 32.0}

state = {"run": 0, "link": None, "seen": 0.0, "news": None, "asks": None}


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


# --- reading Live, in a thread: names only, then the values that are chosen

def leaf(node):
    return (node or {}).get("VALUE", [None])[0]


def shift(path, old, new):
    """A path, once the object at `old` is at `new`."""
    return new + path[len(old):] if path == old or path.startswith(old + "/") else path


class Reader:
    def __init__(self, link, news):
        self.link, self.news, self.listened = link, news, set()
        self.dirty, self.quiet = True, 0.0      # the names have to be read, and when that was said
        self.told = set()                       # the addresses whose value Live told since the last question

    def ask(self, addresses, what="VALUE"):
        """What LiveOSCQuery answers for each address; those it does not have are not in it."""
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
        """Waits for one message. Gives back an answer; passes on what Live tells."""
        got = self.link.receive(wait)
        if got is None:
            return None
        if isinstance(got, bytes):
            for address, value in messages(got):
                self.told.add(address)
                self.news.put(("value", address, value))
                if address.rsplit("/", 1)[1] in ("name", "color", "time"):
                    self.change()
            return None
        node = json.loads(got)
        command, data = node.get("COMMAND"), node.get("DATA")
        if command is None:
            return node
        if command == "PATH_RENAMED" and isinstance(data, dict):
            self.listened = {shift(path, data["OLD"], data["NEW"]) for path in self.listened}
            self.news.put(("moved", data["OLD"], data["NEW"]))
            self.change()
        elif command == "PATH_REMOVED":
            self.listened = {path for path in self.listened if path != data and not path.startswith(data + "/")}
            self.news.put(("gone", data, None))
            self.change()
        elif command in ("PATH_ADDED", "PATH_CHANGED"):
            self.change()
        return None

    def change(self):
        self.dirty, self.quiet = True, time.monotonic()

    def read(self):
        """The names in the set."""
        self.dirty = False
        found, n = [], 0
        while n < TRACKS:
            names = ["/live/tracks/%d" % i for i in range(n, n + 16)]
            got = self.ask(name + "/name" for name in names)
            found += [name for name in names if name + "/name" in got]
            n = n + 16 if len(got) == 16 else TRACKS
        found += ["/live/return_tracks/%d" % i for i in range(SENDS)] + ["/live/master_track"]
        got = self.ask([at + what for at in found for what in ("/name", "/color")] + [at + "/devices/%d/name" % i for at in found for i in range(DEVICES)]
                       + ["/live/scenes/%d/name" % i for i in range(SLOTS)]
                       + ["/live/cue_points/%d/%s" % (i, what) for i in range(MARKS) for what in ("name", "time")] + ["/live/last_event_time"])
        if self.dirty:                          # the set changed under the reading: again
            return False
        tracks = [{"at": at, "name": leaf(got[at + "/name"]) or "", "color": leaf(got.get(at + "/color")) or 0x8d8c89,
                   "devices": [{"at": at + "/devices/%d" % i, "name": leaf(got[at + "/devices/%d/name" % i]) or "Device"}
                               for i in range(DEVICES) if at + "/devices/%d/name" % i in got]}
                  for at in found if at + "/name" in got]
        scenes = [{"at": "/live/scenes/%d" % i, "name": leaf(got["/live/scenes/%d/name" % i]) or ""}
                  for i in range(SLOTS) if "/live/scenes/%d/name" % i in got]
        marks = sorted((leaf(got["/live/cue_points/%d/time" % i]), leaf(got.get("/live/cue_points/%d/name" % i)) or "")
                       for i in range(MARKS) if "/live/cue_points/%d/time" % i in got)
        end = max([leaf(got.get("/live/last_event_time")) or 0, 32.0] + [mark[0] + 4 for mark in marks])
        self.news.put(("set", {"tracks": tracks, "scenes": scenes, "marks": marks, "end": end}, None))
        return True

    def inside(self, places):
        """What can be chosen in these devices and in these tracks."""
        found = {at: [] for at in places}
        devices = [at for at in places if "/devices/" in at]
        for n in range(0, PARAMETERS, 32):      # 32 of each device, then the next ones of those that have more
            got = self.ask("%s/parameters/%d/name" % (at, i) for at in devices for i in range(n, n + 32))
            for at in devices:
                found[at] += [thing("%s/parameters/%d/value" % (at, i), leaf(got["%s/parameters/%d/name" % (at, i)]) or "Value")
                              for i in range(n, n + 32) if "%s/parameters/%d/name" % (at, i) in got]
            devices = [at for at in devices if "%s/parameters/%d/name" % (at, n + 31) in got]
            if not devices:
                break
        own = (("/mixer_device/volume/value", "Volume"), ("/mixer_device/panning/value", "Pan"), ("/output_meter_level", "Level"),
               ("/mute", "Mute"), ("/solo", "Solo"), ("/arm", "Arm"))
        tracks = [at for at in places if "/devices/" not in at]
        send, slot = "%s/mixer_device/sends/%d", "%s/clip_slots/%d"
        got = self.ask([at + what for at in tracks for what, _ in own] + [send % (at, i) + "/name" for at in tracks for i in range(SENDS)]
                       + [slot % (at, i) + "/clip/name" for at in tracks for i in range(SLOTS)])
        for at in tracks:
            found[at] = [thing(at + what, label) for what, label in own if at + what in got] \
                + [thing(send % (at, i) + "/value", "Send " + (leaf(got[send % (at, i) + "/name"]) or "")) for i in range(SENDS) if send % (at, i) + "/name" in got] \
                + [thing(slot % (at, i), "Clip " + (leaf(got[slot % (at, i) + "/clip/name"]) or str(i + 1)))
                   for i in range(SLOTS) if slot % (at, i) + "/clip/name" in got]
        return found

    def about(self, address):
        """The names of a parameter that Live gives by its address: its track, its device, itself."""
        parts = address.split("/")
        track = "/live/master_track" if parts[2] == "master_track" else "/".join(parts[:4])
        device = address[:address.index("/devices/")] + "/devices/" + address.split("/devices/")[1].split("/")[0] if "/devices/" in address else ""
        got = self.ask([track + "/name", address + "/name"] + ([device + "/name"] if device else []))
        name = leaf(got.get(address + "/name")) or "Value"
        name = {"Track Volume": "Volume", "Track Panning": "Pan"}.get(name, "Send " + name if "/sends/" in address else name)
        return dict(thing(address + "/value", name), track=leaf(got.get(track + "/name")) or "", device=leaf(got.get(device + "/name")) or "")

    def follow(self, wanted, again):
        """Listens to these addresses and to no other."""
        for address in self.listened - wanted:
            self.link.send(json.dumps({"COMMAND": "IGNORE", "DATA": address}))
        new = wanted if again else wanted - self.listened
        for address in new:
            self.link.send(json.dumps({"COMMAND": "LISTEN", "DATA": address}))
        self.listened, self.told = set(wanted), set()
        for address, node in self.ask(new, "VALUE&RANGE").items():
            span = (node.get("RANGE") or [None])[0] or {}
            self.news.put(("range", address, (span.get("MIN"), span.get("MAX"))))
            if address not in self.told:        # else it moved since: what Live told is newer than the answer
                self.news.put(("value", address, leaf(node)))


def listening(run, news, asks, host, port):
    link, here = None, lambda: state["run"] == run and time.monotonic() - state["seen"] < 5     # no frame: the component is gone
    while here():
        try:
            link = Link(host, port)
            reader = Reader(link, news)
            while not asks.empty():             # asked of a Live that is no longer there
                asks.get()
            while here():
                if reader.dirty and time.monotonic() - reader.quiet > 0.05:
                    if reader.read():
                        state["link"] = link
                while state["link"] is link and not reader.dirty and not asks.empty():
                    what, at, more = asks.get()
                    if what == "inside":
                        things = reader.inside(at)
                        for place in () if reader.dirty else things:    # else it is asked again, once the names are read
                            news.put(("inside", place, things[place]))
                    elif what == "about":
                        one = reader.about(at)
                        if not reader.dirty:
                            news.put(("about", at, one))
                    else:
                        reader.follow(at, more)
                reader.hear(0.02)
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error):
            pass                                # Live is closed, or its set changed under the reading: again
        state["link"] = None
        if link is not None:
            link.socket.close()
        if here():
            news.put(("lost", None, None))
            time.sleep(1)
    if state["run"] == run:
        state["run"] = 0                        # begins again with the next frame


def start():
    """Begin to listen to Live, at the address of the parameters, with what the table `chosen` says."""
    state["runs"] = state["run"] = state.get("runs", 0) + 1
    state["news"], state["asks"], state["seen"] = queue.Queue(), queue.Queue(), time.monotonic()
    empty()
    p = parent().par
    threading.Thread(target=listening, args=(state["run"], state["news"], state["asks"], p.Address.eval(), int(p.Httpport)), daemon=True).start()


# --- what is chosen

def thing(at, label, track="", device=""):
    """Something that can be chosen: the address of its value, or song/beat, or that of a clip or of a scene."""
    return {"at": at, "label": label, "track": track, "device": device, "channel": "", "low": 0.0, "high": 1.0, "value": 0.0, "lost": False, "new": False,
            "par": None, "turned": None}


def plain(text):
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()


def channel_name(one):
    """drums/auto_filter/frequency"""
    parts = [(one["track"], "track"), (one["device"], "device"), (one["label"], "value")]
    if one["at"].startswith("song/"):
        parts = [(one["at"][5:], "value")]
    parts = [re.sub("[^a-z0-9]+", "_", plain(text).lower()).strip("_") or other for text, other in parts if text]
    name = "/".join((["song"] if one["at"].startswith("song/") else ["scene"] if one["at"].startswith("/live/scenes/") else []) + parts)
    name = "track_" + name if name[:1].isdigit() else name
    taken, n, free = {other["channel"] for other in state["chosen"]}, 2, name
    while free in taken:
        free, n = "%s_%d" % (name, n), n + 1
    return free


def add(one):
    if all(other["at"] != one["at"] for other in state["chosen"]):
        one = dict(one)
        one["channel"] = one["channel"] or channel_name(one)
        state["chosen"].append(one)


def choose(address, on=True):
    """Make a channel of a value of Live, or take it away."""
    here = next((one for one in state["chosen"] if one["at"] == address), None)
    if on and here is None:
        known = next((one for things in state["inside"].values() for one in things if one["at"] == address), None)
        if known:
            add(known)
        elif address.endswith("/value"):
            state["asks"].put(("about", address[:-6], None))    # its names, then it is added
            return
        else:
            add(thing(address, address.rsplit("/", 1)[1]))
    elif not on and here is not None:
        state["chosen"].remove(here)
    changed()


def changed(again=False):
    """Writes what is chosen in the table, and listens to that only."""
    table = op("chosen")
    table.clear()
    table.appendRow(COLUMNS)
    for one in state["chosen"]:
        table.appendRow([one["channel"], one["at"], one["track"], one["device"], one["label"]])
    parameters()
    wanted = {at + what for at in [track["at"] for track in state["set"]["tracks"]] for what in ("/name", "/color")}
    for one in state["chosen"]:
        if not one["lost"]:
            wanted.update(source(one["at"]))
    if {"song/section", "song/progress"} & {one["at"] for one in state["chosen"]}:
        wanted.update("/live/cue_points/%d/time" % i for i in range(len(state["set"]["marks"])))
    if state["grab"]:
        wanted.add("/live/view/selected_parameter")
    if state["link"]:
        state["asks"].put(("follow", wanted, again))
    state["stale"] = True


def source(at):
    """The addresses to listen to for something that is chosen."""
    if at.startswith("song/"):
        return {"song/tempo": ["/live/tempo"], "song/play": ["/live/is_playing"]}.get(at, TIME)
    if at.startswith("/live/scenes/"):
        return [at + "/is_triggered"]
    if "/clip_slots/" in at:
        return [at.split("/clip_slots/")[0] + "/playing_slot_index"]
    return [at]


def found_again():
    """What was chosen in another session, or was lost: at the place where its names are now."""
    for one in state["chosen"]:
        if not one["track"] or not (one["lost"] or one["new"]):
            continue
        tracks = state["set"]["tracks"]
        here = [track for track in tracks if one["at"].startswith(track["at"] + "/") and track["name"] == one["track"]]
        track = next(iter(here + [track for track in tracks if track["name"] == one["track"]]), None)
        one["lost"] = track is None
        if track is None:
            continue
        rest = one["at"].split("/", 3)[3] if one["at"].startswith("/live/master_track/") else one["at"].split("/", 4)[4]
        if one["device"]:
            n, rest = rest.split("/", 2)[1:]
            there = [device for device in track["devices"] if device["name"] == one["device"]]
            device = next((device for device in there if device["at"].endswith("/devices/" + n)), there[0] if there else None)
            one["lost"] = device is None
            one["at"] = device["at"] + "/" + rest if device else one["at"]
        else:
            one["at"] = track["at"] + "/" + rest
        one["new"] = False


# --- the values

def scaled():
    return parent().par.Scale.eval() == "unit"


def value_of(one):
    """What its channel says."""
    at, values = one["at"], state["values"]
    if at.startswith("song/"):
        return state["time"][at[5:]]
    got = None if one["lost"] else values.get(source(at)[0])
    if got is None or isinstance(got, str):
        return one["value"]                     # the last one known: a channel never leaves by itself
    if "/clip_slots/" in at:
        return float(got == int(at.rsplit("/", 1)[1]))
    got = float(got)
    return (got - one["low"]) / (one["high"] - one["low"]) if scaled() and one["high"] > one["low"] else got


def song_time(seconds):
    """Where the song is. Live tells it about ten times a second: between two, it is counted."""
    values, marks = state["values"], state["set"]["marks"]
    playing, tempo = bool(values.get("/live/is_playing")), float(values.get("/live/tempo") or 120.0)
    late = min(0.25, max(0.0, seconds - state["heard"])) if playing else 0.0
    beat = max(0.0, float(values.get("/live/current_song_time") or 0.0) + late * tempo / 60)
    if playing and 0 < state["time"]["position"] - beat < 0.1:
        beat = state["time"]["position"]        # never back by a hair
    bar = 4.0 * (values.get("/live/signature_numerator") or 4) / (values.get("/live/signature_denominator") or 4)
    n = sum(1 for mark in marks if mark[0] <= beat + 1e-3) - 1
    stop = marks[n + 1][0] if n + 1 < len(marks) else state["set"]["end"]
    far = (beat - marks[n][0]) / max(1e-6, stop - marks[n][0]) if n >= 0 else 0.0
    state["time"] = {"beat": beat % 1, "bar": beat % bar / bar, "position": beat, "section": float(n), "progress": min(1.0, far), "tempo": tempo,
                     "play": float(playing)}


def given(at):
    """Whether Live can be given a value there."""
    return at.endswith(("/value", "/mute", "/solo", "/arm")) or "/clip_slots/" in at or at.startswith("/live/scenes/") or at in ("song/tempo", "song/play")


def parameters():
    """On the page Channels of the component, one parameter for each thing chosen that Live can be given."""
    comp, wanted = parent(), {}
    for one in state["chosen"]:
        if given(one["at"]):
            name = re.sub("[^a-z0-9]", "", one["channel"]).capitalize()     # what TouchDesigner takes as a name
            name = name + "v" if name[-1].isdigit() else name
            while name in wanted:
                name += "x"
            wanted[name] = one
    try:
        page = next((page for page in comp.customPages if page.name == "Channels"), None)
        here = {par.name: par for par in page.pars} if page else {}
        for name, par in here.items():
            if name not in wanted:
                par.destroy()
        if wanted and page is None:
            page = comp.appendCustomPage("Channels")
        for name, one in wanted.items():
            if one["par"] is None:
                one["par"] = here.get(name) or page.appendFloat(name, label=one["channel"])[0]
                one["turned"] = one["par"].eval() if name in here else None
            low, high = (0.0, 1.0) if scaled() else (one["low"], one["high"])
            if (one["par"].normMin, one["par"].normMax) != (low, high):
                one["par"].normMin, one["par"].normMax = low, high
    except Exception as error:                  # the channels go on without them
        debug("live_channels: no parameters,", error)


def turn(one):
    """Its parameter follows Live, and Live follows its parameter: the hand, a CHOP, an expression."""
    par = one["par"]
    if par is None:
        return
    told = float(par.eval())
    if one["turned"] is not None and abs(told - one["turned"]) > 1e-6 * max(1.0, abs(told)):
        give(one["channel"], told)
    elif par.mode == ParMode.CONSTANT and told != one["value"] and source(one["at"])[0] in state["values"]:
        par.val = one["value"]
        told = float(par.eval())
    one["turned"] = told


def channels():
    """The channels of the output, each with its value."""
    return [(one["channel"], one["value"]) for one in state["chosen"]]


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
    return True


def give(channel, value):
    """Move in Live what a channel stands for. A clip and a scene start above 0.5."""
    one = next((one for one in state["chosen"] if one["channel"] == channel), None)
    if one is None or one["lost"]:
        return False
    at, on = one["at"], value > 0.5
    if "/clip_slots/" in at:
        return write(at + ("/fire" if on else "/stop"))
    if at.startswith("/live/scenes/"):
        return on and write(at + "/fire")
    if at.startswith("song/"):
        return write("/live/tempo", float(value)) if at == "song/tempo" else \
            write("/live/start_playing" if on else "/live/stop_playing") if at == "song/play" else False
    if at.endswith(("/mute", "/solo", "/arm")):
        return write(at, bool(on))
    if not at.endswith("/value"):
        return False                            # a level is only read
    value = one["low"] + value * (one["high"] - one["low"]) if scaled() else value
    if at not in state["moves"]:
        write(at[:-5] + "begin_gesture")        # until it rests: one Undo in Live for the whole move
    state["moves"][at] = time.monotonic()
    return write(at, float(min(one["high"], max(one["low"], value))))


# --- the window

def empty():
    state.update(set=NOTHING, values={}, inside={}, open=set(), waits=set(), chosen=[], moves={}, grab=False, find="", skip=True, page="set", top=0, held=None,
                 picture=np.zeros((HEIGHT, WIDTH, 4), np.uint8), stale=True, drawn=-1.0, heard=0.0, note="Looking for Live.", first=True, rows=[],
                 time=dict.fromkeys([name for name, _ in SONG], 0.0))
    state["inside"]["song"] = [thing("song/" + name, label) for name, label in SONG]
    table = op("chosen")
    for row in range(1, table.numRows):
        channel, at, track, device, label = (str(table[row, column]) for column in range(5))
        if at and channel and all(channel != one["channel"] for one in state["chosen"]):
            state["chosen"].append(dict(thing(at, label, track, device), channel=channel, new=True))


def rows():
    """The lines of the window: what each one is, how far in it starts, its words, its colour."""
    if state["page"] == "chosen":
        return [("chosen", one, 0, one["channel"], ORANGE if one["lost"] else WHITE) for one in state["chosen"]]
    lines, live = [], state["set"]
    if state["find"]:
        asked = plain(state["find"]).lower().split()
        places = ["song", "scenes"] + [at for track in live["tracks"] for at in [track["at"]] + [device["at"] for device in track["devices"]]]
        for at in places:
            for one in state["inside"].get(at, ()):
                text = "  ".join(part for part in ("Scene" if at == "scenes" else one["track"], one["device"], one["label"]) if part)
                if all(word in plain(text + " " + one["at"]).lower() for word in asked):
                    lines.append(("thing", one, 0, text, WHITE))
        return lines + ([("wait", None, 0, "Reading the set...", GREY)] if any(at not in state["inside"] for at in places[2:]) else [])

    def group(at, name, deep, color):
        lines.append(("group", at, deep, name, color))
        if at in state["open"]:
            lines.extend(("thing", one, deep + 1, one["label"], WHITE) for one in state["inside"].get(at, ()))
            if at not in state["inside"]:
                lines.append(("wait", None, deep + 1, "...", GREY))
        return at in state["open"]

    group("song", "Song", 0, WHITE)
    if live["scenes"]:
        group("scenes", "Scenes", 0, WHITE)
    for track in live["tracks"]:
        color = track["color"]
        if group(track["at"], track["name"], 0, (color >> 16 & 255, color >> 8 & 255, color & 255)):
            for device in track["devices"]:
                group(device["at"], device["name"], 1, WHITE)
    return lines


def press(line, x):
    """A click on a line."""
    kind, what = line[0], line[1]
    if kind == "chosen":
        if x > WIDTH - 40:
            choose(what["at"], False)
        elif "/clip_slots/" in what["at"] or what["at"].startswith("/live/scenes/") or what["at"].endswith(("/mute", "/solo", "/arm", "/play")):
            give(what["channel"], float(what["value"] < 0.5))
    elif kind == "thing":
        choose(what["at"], all(one["at"] != what["at"] for one in state["chosen"]))
    elif kind == "group":
        whole = "/devices/" in what or what in ("song", "scenes")
        if whole and x > WIDTH - 40:            # all of it, or nothing of it
            if what not in state["inside"]:
                state["waits"].add(what)
                look(what)
                return
            every(what)
            return
        state["open"] ^= {what}
        look(what)
    state["stale"] = True


def every(at):
    here, there = [one["at"] for one in state["chosen"]], state["inside"][at]
    if all(one["at"] in here for one in there):
        gone = {one["at"] for one in there}
        state["chosen"] = [one for one in state["chosen"] if one["at"] not in gone]
    else:
        for one in there:
            add(one)
    changed()


def look(*places):
    """Asks what is in these tracks and devices, when it is not known."""
    places = [at for at in places if at.startswith("/") and at not in state["inside"]]
    if places and state["link"]:
        state["asks"].put(("inside", places, None))


def find(text):
    """The list becomes what has these letters, in its names or in its address."""
    state["find"], state["top"], state["stale"] = text, 0, True
    if text:
        state["page"] = "set"
        look(*[at for track in state["set"]["tracks"] for at in [track["at"]] + [device["at"] for device in track["devices"]]])


def key(name, character):
    """A key pressed in the window."""
    if name == "backspace":
        find(state["find"][:-1])
    elif name in ("esc", "escape"):
        find("")
    elif name in ("enter", "return"):
        first = next((line for line in rows() if line[0] == "thing" and line[1]["at"] not in {one["at"] for one in state["chosen"]}), None)
        if state["find"] and first:
            choose(first[1]["at"])
    elif name == "space" or len(character) == 1 and character.isprintable():
        find((state["find"] + (" " if name == "space" else character.lower())).lstrip()[:40])


def grab(on):
    """While it is on, each parameter selected or moved in Live is chosen."""
    state["grab"], state["skip"] = on, True     # the one already selected is not wanted
    changed()


def scroll(lines):
    most = max(0, len(state["rows"]) * ROW - (HEIGHT - TOP - FOOT))
    top = min(most, max(0, state["top"] + lines * ROW))
    if top != state["top"]:
        state["top"], state["stale"] = top, True


def hand(down, u, v):
    """The mouse, at each frame: a click, or the list dragged."""
    x, y, held = u * WIDTH, (1 - v) * HEIGHT, state["held"]
    if down and held is None:
        n = int((y - TOP + state["top"]) / ROW)
        line = state["rows"][n] if TOP <= y < HEIGHT - FOOT and n < len(state["rows"]) else None
        state["held"] = {"x": x, "y": y, "top": state["top"], "moved": "", "line": line, "fader": line[1] if line and line[0] == "chosen" and x < WIDTH - 40 else None}
    elif down and held["y"] > TOP:
        if not held["moved"] and max(abs(x - held["x"]), abs(y - held["y"])) > 5:
            held["moved"] = "fader" if held["fader"] and abs(x - held["x"]) > abs(y - held["y"]) else "list"
        if held["moved"] == "fader":            # a channel dragged from left to right moves Live
            one, far = held["fader"], min(1.0, max(0.0, (x - 8) / (WIDTH - 48)))
            if one["at"].endswith("/value"):
                give(one["channel"], far if scaled() else one["low"] + far * (one["high"] - one["low"]))
        elif held["moved"]:
            state["top"] = held["top"]
            state["stale"] = True
            scroll((held["y"] - y) / ROW)
    elif not down and held is not None:
        state["held"] = None
        x, y = held["x"], held["y"]
        if held["moved"]:
            return
        if 78 <= y < TOP - 8:
            n = int((x - 16) / ((WIDTH - 32) / 3))
            if n == 2:
                grab(not state["grab"])
            elif 0 <= n < 2:
                state["page"], state["top"], state["find"] = ("set", "chosen")[n], 0, ""
        elif held["line"]:
            press(held["line"], x)              # the line that was under the mouse when it went down
        state["stale"] = True


def words(picture, text, x, y, size, color, room=None, right=False):
    text = plain(text)
    wide = lambda: cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, size * 2, 2)[0][0] / 2
    while room is not None and text and wide() > room:
        text = text[:-1]
    x = x - wide() if right else x
    cv2.putText(picture, text, (int(x * 2), int(y * 2)), cv2.FONT_HERSHEY_DUPLEX, size * 2, tuple(color) + (255,), 2, cv2.LINE_AA)


def box(picture, left, top, right, bottom, color):
    cv2.rectangle(picture, (int(left * 2), int(top * 2)), (int(right * 2) - 1, int(bottom * 2) - 1), tuple(color) + (255,), -1)


def draw():
    """The window. TouchDesigner has its first row at the bottom."""
    picture = np.zeros((HEIGHT * 2, WIDTH * 2, 4), np.uint8)
    picture[:] = DARK + (255,)
    lines = state["rows"] = rows()
    scroll(0)
    here = {one["at"]: one for one in state["chosen"]}
    for n in range(int(state["top"] // ROW), min(len(lines), int((state["top"] + HEIGHT - TOP - FOOT) // ROW) + 1)):
        kind, what, deep, text, color = lines[n]
        y, left = TOP + n * ROW - state["top"], 18 + 18 * deep
        middle = y + 17
        if kind == "group":
            box(picture, 8, y + 1, WIDTH - 8, y + ROW - 1, (26, 26, 28) if deep == 0 else (18, 18, 20))
            points = [(left, middle - 9), (left + 8, middle - 9), (left + 4, middle - 2)] if what in state["open"] else \
                [(left, middle - 10), (left, middle - 1), (left + 6, middle - 5.5)]
            cv2.fillPoly(picture, [(np.array(points) * 2).astype(np.int32)], tuple(color) + (255,), cv2.LINE_AA)
            words(picture, text, left + 16, middle, 0.45, color, WIDTH - 90 - left)
            inside = state["inside"].get(what, ())
            count = sum(one["at"] in here for one in inside) if what in state["inside"] else \
                sum(at.startswith(what + "/") and ("/devices/" in what or "/devices/" not in at) for at in here)
            if "/devices/" in what or what in ("song", "scenes"):
                words(picture, "none" if inside and count == len(inside) else "all", WIDTH - 16, middle, 0.38, GREY, right=True)
            if count:
                words(picture, str(count), WIDTH - 52, middle, 0.38, ORANGE, right=True)
        elif kind == "thing":
            one = here.get(what["at"])
            box(picture, left, middle - 10, left + 11, middle + 1, ORANGE if one else (70, 70, 72))
            if not one:
                box(picture, left + 1, middle - 9, left + 10, middle, DARK)
            words(picture, text, left + 20, middle, 0.42, WHITE if one else (190, 189, 186), WIDTH - 110 - left)
            if one:
                words(picture, "%.3f" % one["value"], WIDTH - 16, middle, 0.42, ORANGE, right=True)
        elif kind == "chosen":
            span = what["high"] - what["low"]
            far = what["value"] if scaled() or not what["at"].endswith("/value") else (what["value"] - what["low"]) / span if span > 0 else 0
            box(picture, 8, y + 1, WIDTH - 40, y + ROW - 1, (22, 22, 24))
            box(picture, 8, y + 1, 8 + (WIDTH - 48) * min(1.0, max(0.0, far)), y + ROW - 1, (62, 46, 26))
            words(picture, text, 16, middle, 0.42, color, WIDTH - 150)
            words(picture, "not in the set" if what["lost"] else "%.3f" % what["value"], WIDTH - 48, middle, 0.42, color if what["lost"] else ORANGE, right=True)
            for a, b in ((0, 8), (8, 0)):
                cv2.line(picture, (int((WIDTH - 28) * 2), int((middle - 9 + a) * 2)), (int((WIDTH - 20) * 2), int((middle - 9 + b) * 2)), GREY + (255,), 3, cv2.LINE_AA)
        else:
            words(picture, text, left + 20, middle, 0.42, color)
    if not lines:
        words(picture, "Nothing with these letters." if state["find"] else "Nothing chosen yet.", 16, TOP + 24, 0.45, GREY)
    box(picture, 0, 0, WIDTH, TOP, DARK)
    box(picture, 0, HEIGHT - FOOT, WIDTH, HEIGHT, DARK)
    words(picture, "ABLETON LIVE", 16, 28, 0.5, WHITE)
    words(picture, state["note"] or "connected", WIDTH - 16, 28, 0.42, ORANGE if state["note"] else GREY, WIDTH - 180, True)
    box(picture, 16, 42, WIDTH - 20, 70, (26, 26, 28))
    words(picture, state["find"] + "_" if state["find"] else "Type to find: bass freq", 28, 61, 0.45, WHITE if state["find"] else GREY, WIDTH - 60)
    wide = (WIDTH - 32) / 3
    for n, (text, on) in enumerate((("The set", state["page"] == "set"), ("Channels %d" % len(here), state["page"] == "chosen"), ("Grab", state["grab"]))):
        box(picture, 16 + n * wide, 80, 16 + (n + 1) * wide - 4, 108, (ORANGE if n == 2 else WHITE) if on else (38, 38, 40))
        words(picture, text, 28 + n * wide, 99, 0.45, DARK if on else WHITE, wide - 24)
    words(picture, "Move a knob in Live: it comes here." if state["grab"] else "Enter: the first one. Esc: the whole set." if state["find"]
          else "Click what you want: it is a channel." if state["page"] == "set" else "Drag a channel to move Live, or drop a CHOP on its parameter.", 16, HEIGHT - 12, 0.42, ORANGE if state["grab"] else GREY)
    return cv2.resize(picture, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)[::-1].copy()


# --- each frame of TouchDesigner

def hear():
    """Takes what the thread has heard since the last frame."""
    while not state["news"].empty():
        kind, what, more = state["news"].get()
        if kind == "value":
            if what == "/live/current_song_time":
                state["heard"] = state["seconds"]
            elif what == "/live/view/selected_parameter" and state["grab"]:
                if not state["skip"] and more:
                    choose(more + "/value")
                state["skip"] = False
            state["values"][what] = more
        elif kind == "range":
            for one in state["chosen"]:
                if one["at"] == what and more[0] is not None and more[1] is not None:
                    one["low"], one["high"] = float(more[0]), float(more[1])
                    parameters()
        elif kind == "moved":                   # a track or a device has another place: what is chosen goes with it
            state["values"] = {shift(at, what, more): value for at, value in state["values"].items()}
            state["open"] = {shift(at, what, more) for at in state["open"]}
            for one in state["chosen"]:
                one["at"] = one["at"] if one["lost"] else shift(one["at"], what, more)
        elif kind == "gone":                    # its last values too: what comes at this place is another thing
            state["values"] = {at: value for at, value in state["values"].items() if at != what and not at.startswith(what + "/")}
            for one in state["chosen"]:
                one["lost"] = one["lost"] or one["at"].startswith(what + "/") or one["at"] == what
            state["open"] = {at for at in state["open"] if at != what and not at.startswith(what + "/")}
        elif kind == "set":
            state["set"], state["note"] = what, ""
            found_again()
            names = {track["at"]: track["name"] for track in what["tracks"]}
            for one in state["chosen"]:
                at = next((at for at in names if one["at"].startswith(at + "/")), None)
                if at and not one["lost"]:
                    one["track"] = names[at]    # renamed in Live: the channel keeps its name
            state["inside"] = {"song": state["inside"]["song"], "scenes": [thing(scene["at"], scene["name"] or str(i + 1)) for i, scene in enumerate(what["scenes"])]}
            look(*(state["open"] | state["waits"]))
            if state["find"]:
                find(state["find"])
            changed(True)
        elif kind == "inside":
            track = next((track for track in state["set"]["tracks"] if what == track["at"] or what.startswith(track["at"] + "/")), None)
            device = next((device["name"] for device in track["devices"] if device["at"] == what), "") if track else ""
            state["inside"][what] = [dict(one, track=track["name"] if track else "", device=device) for one in more]
            if what in state["waits"]:
                state["waits"].discard(what)
                every(what)
        elif kind == "about":
            add(more)
            changed()
        elif kind == "lost":
            p = parent().par
            state["note"] = "No answer at %s:%d" % (p.Address.eval(), int(p.Httpport))
            state["set"], state["moves"] = NOTHING, {}
            for one in state["chosen"]:
                one["new"] = True               # another set may come back
        state["stale"] = state["stale"] or kind != "value" or state["page"] == "chosen"


def frame(seconds):
    state["seconds"], state["seen"] = seconds, time.monotonic()
    if not state["run"]:
        start()
    hear()
    panel = parent().panel
    hand(panel.lselect.val > 0, panel.u.val, panel.v.val)
    song_time(seconds)
    for one in state["chosen"]:
        value = value_of(one)
        if value != one["value"]:
            one["value"], state["stale"] = value, True
        turn(one)
    for at, when in list(state["moves"].items()):
        if time.monotonic() - when > 0.4:
            del state["moves"][at]
            write(at[:-5] + "end_gesture")
    op("values").cook(force=True)
    if state["stale"] and not 0 <= seconds - state["drawn"] < 0.06:
        state["stale"], state["drawn"] = False, seconds
        state["picture"] = draw()
        op("window").cook(force=True)
'''

CHANNELS = '''def onCook(scriptOp):
    scriptOp.clear()
    scriptOp.numSamples = 1
    for name, value in op("logic").module.channels():
        scriptOp.appendChan(name)[0] = value
'''

PICTURE = '''def onCook(scriptOp):
    picture = op("logic").module.state.get("picture")
    if picture is not None:
        scriptOp.copyNumpyArray(picture)
'''

FRAME = '''def onStart():
    return


def onFrameStart(frame):
    op("logic").module.frame(absTime.seconds)
'''

GIVEN = '''def onValueChange(channel, sampleIndex, val, prev):
    op("logic").module.give(channel.name, val)
'''

WHEEL = '''def onValueChange(panelValue, *prev):
    if panelValue.val:
        op("logic").module.scroll(-3 if panelValue.val > 0 else 3)
'''

KEYS = '''def onKey(dat, key, character, *more):
    if more[9]:                                 # pressed, not released
        op("logic").module.key(key, character)
'''

CHANGED = '''def onValueChange(par, prev):
    if par.name == "Scale":
        op("logic").module.parameters()
    else:
        op("logic").module.start()


def onPulse(par):
    if par.name == "Window":
        parent().openViewer()
    else:
        op("logic").module.start()
'''


def build(where, name="live_channels"):
    old = where.op(name)
    if old:
        old.destroy()
    comp = where.create(containerCOMP, name)
    comp.par.w, comp.par.h = 480, 720
    page = comp.appendCustomPage("LiveOSCQuery")
    page.appendPulse("Window", label="Choose, in a window")
    scale = page.appendMenu("Scale", label="Values")[0]
    scale.menuNames, scale.menuLabels = ["live", "unit"], ["In the units of Live", "0 to 1"]
    page.appendStr("Address", label="Address of Live's computer")
    page.appendInt("Httpport", label="Port")
    page.appendPulse("Refresh", label="Connect again")
    comp.par.Address, comp.par.Httpport = "127.0.0.1", 7120

    def add(kind, title, x, y, text=None, **pars):
        node = comp.create(kind, title)
        node.nodeX, node.nodeY = x, y
        if text is not None:
            node.text = text
        for par, value in pars.items():
            setattr(node.par, par, value)
        return node

    add(textDAT, "logic", 0, 300, LOGIC)
    add(tableDAT, "chosen", 200, 300).clear()

    add(textDAT, "values_script", 0, 100, CHANNELS)
    values = add(scriptCHOP, "values", 200, 100, callbacks="values_script")
    add(outCHOP, "out", 400, 100).inputConnectors[0].connect(values)
    add(inCHOP, "in", 0, -50)
    add(chopexecuteDAT, "given", 200, -50, GIVEN, chop="in", valuechange=True, offtoon=False, ontooff=False, whileon=False, whileoff=False)

    add(textDAT, "window_script", 0, -200, PICTURE)
    add(scriptTOP, "window", 200, -200, callbacks="window_script")
    comp.par.top = "./window"

    add(parameterexecuteDAT, "changed", 400, 300, CHANGED, op="..", pars="Scale Address Httpport Window Refresh", valuechange=True, onpulse=True)
    add(executeDAT, "clock", 600, 300, FRAME, framestart=True)
    add(textDAT, "keys_script", 600, -50, KEYS)
    add(keyboardinDAT, "keys", 600, -200, callbacks="keys_script", panels="..")
    try:                                        # without it, the list is dragged
        comp.par.mousewheel = True
        add(panelexecuteDAT, "wheel", 400, -200, WHEEL, panels="..", panelvalue="wheel", valuechange=True, offtoon=False, ontooff=False)
    except AttributeError as error:
        debug("live_channels: no mouse wheel,", error)
    return comp


if "me" in globals():           # run in TouchDesigner, not read by a test
    made = build(me.parent())
    made.nodeX, made.nodeY = me.nodeX + 200, me.nodeY
    made.openViewer()
