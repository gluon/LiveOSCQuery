# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The arrangement of Ableton Live on a TouchDesigner screen, through
LiveOSCQuery: a room whose people write the name of the section that plays,
and under it the clips of every track, in their colours, with the playhead.

Drop this file in a TouchDesigner network, right-click the Text DAT it
becomes, Run Script. It builds a component, `live_screen`, 1280 x 720. Live
needs LiveOSCQuery 0.5.0 chosen as a control surface, and locators in its
arrangement.

A click on a part of the song goes to its locator, when Live says: on the bar,
if that is Live's quantization.

    out      the picture
    section  a Table DAT: the section that plays, its number, how far in it

From any script:

    screen = op('live_screen/logic').module
    screen.jump('Drop')         # or its number, 0 for the first one
"""

LOGIC = r'''# What is read from Live, and what is drawn.
import http.client
import json
import queue
import threading
import time
import unicodedata

import cv2
import numpy as np

RENEW = 20                      # seconds: a subscription lasts 60 s in LiveOSCQuery
WIDTH, HEIGHT = 1280, 720
LINE = 300                      # the height of the song, at the bottom; the room is above
LEFT, TOP = 112, 46             # in the song: the names of the tracks, the locators
CELL = 20                       # one person of the room, in pixels
DARK = (11, 10, 10)
NOTHING = {"tracks": [], "marks": [], "end": 32.0, "bar": 4.0}

found = queue.Queue()           # the songs, from the thread that reads them
state = {"song": NOTHING, "run": 0, "asked": None, "beat": 0.0, "heard": 0.0, "told": None,
         "section": None, "note": "", "since": -10.0, "past": np.zeros(256, np.float32), "word": None, "layer": None}


# --- reading Live, in a thread: with Live closed, an answer can take a while

class Reader:
    def __init__(self, host, port):
        self.host, self.port, self.link, self.known = host, port, None, {}

    def get(self, address, query="?VALUE"):
        """The answer, or None where there is no such address."""
        if self.link is None:
            self.link = http.client.HTTPConnection(self.host, self.port, timeout=3)
        self.link.request("GET", address + query)
        answer = self.link.getresponse()
        body = answer.read()
        if answer.status == 404:
            return None
        if answer.status != 200:                # 503: LiveOSCQuery is still reading the set
            raise OSError(answer.status)
        got = json.loads(body)
        return got["VALUE"][0] if query else got

    def song(self, again):
        """The tracks with their clips, the locators, where it ends. The names and the colours of
        the tracks are read when `again` says so: the clips and the locators each time."""
        if again or not self.known:
            self.known, n = {}, 0
            while True:
                at = "/live/tracks/%d" % n
                name = self.get(at + "/name")
                if name is None:
                    break
                if not self.get(at + "/is_foldable"):       # a group has no clip of its own
                    self.known[n] = name, self.get(at + "/color")
                n += 1
        tracks = []
        for n, (name, color) in self.known.items():
            text = self.get("/live/tracks/%d/arrangement" % n)
            if text is not None:
                tracks.append({"n": n, "name": name, "color": color, "clips": json.loads(text)["clips"]})
        marks = []
        for n, cue in ((self.get("/live/cue_points", "") or {}).get("CONTENTS") or {}).items():
            leaf = cue["CONTENTS"]
            marks.append({"n": int(n), "name": leaf["name"]["VALUE"][0], "time": leaf["time"]["VALUE"][0]})
        marks.sort(key=lambda mark: mark["time"])           # Live gives them in the order they were made
        bar = 4.0 * self.get("/live/signature_numerator") / self.get("/live/signature_denominator")
        last = max([clip["end_time"] for track in tracks for clip in track["clips"]]
                   + [mark["time"] + bar for mark in marks] + [8 * bar])
        return {"tracks": tracks, "marks": marks, "bar": bar, "end": float(-(-last // bar) * bar)}


def reading(run, host, port, every):
    reader, turn = Reader(host, port), 0
    while state["run"] == run:
        try:
            found.put((run, reader.song(turn % 5 == 0)))
            turn += 1
        except (OSError, ValueError, KeyError, TypeError, IndexError, http.client.HTTPException):
            found.put((run, None))              # Live does not answer, or the set changed under the reading
            if reader.link is not None:
                reader.link.close()
            reader.link, reader.known, turn = None, {}, 0
        time.sleep(every)


def start():
    """Begin to read Live, at the address of the parameters."""
    p = parent().par
    state["run"] += 1
    state["asked"] = None
    threading.Thread(target=reading, args=(state["run"], p.Address.eval(), int(p.Httpport), max(0.2, float(p.Every))),
                     daemon=True).start()


# --- the song

def rgb(color):
    return color >> 16 & 255, color >> 8 & 255, color & 255


def plain(text):
    """What the fonts of OpenCV can write."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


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


def tint(song, n):
    """The colour of a section: the liveliest one of its clips."""
    if n < 0:
        return 240, 239, 236
    at = song["marks"][n]["time"] + 1e-3
    colors = [rgb(clip["color"]) for track in song["tracks"] for clip in track["clips"]
              if clip["start_time"] <= at < clip["end_time"] and not clip["muted"]]
    return max(colors, key=lambda c: (max(c) - min(c), sum(c)), default=(240, 239, 236))


def send(address, *values):
    op("send").sendOSC(address, list(values))


def jump(where):
    """Go to a locator, by its name or its number in the song."""
    marks = state["song"]["marks"]
    if isinstance(where, str):
        where = next((i for i, mark in enumerate(marks) if mark["name"] == where), -1)
    if 0 <= where < len(marks):
        send("/live/cue_points/%d/jump" % marks[where]["n"])


def click(u, v):
    """A place of the picture, 0 to 1 from its lower left corner."""
    x, y = u * WIDTH, v * HEIGHT
    if y < LINE and x >= LEFT:
        jump(section(state["song"], (x - LEFT) / (WIDTH - LEFT) * state["song"]["end"])[0])


# --- the pictures

def words(picture, text, x, y, size, color, room=None, thick=1):
    """Text whose line starts at (x, y), cut to a width."""
    text = plain(text)
    while room is not None and text and cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, size, thick)[0][0] > room:
        text = text[:-1]
    cv2.putText(picture, text, (int(x), int(y)), cv2.FONT_HERSHEY_DUPLEX, size, color + (255,), thick, cv2.LINE_AA)


def draw_song(song, note=""):
    """The lower part of the picture, without what moves; `note` is said where the locators would be."""
    picture = np.zeros((LINE, WIDTH, 4), np.uint8)
    picture[:] = DARK[::-1] + (255,)
    long, tracks = WIDTH - LEFT, song["tracks"]
    tall = (LINE - TOP) / max(1, len(tracks))
    place = lambda beat: LEFT + int(round(beat / song["end"] * long))
    for i, track in enumerate(tracks):
        y0, y1 = int(TOP + i * tall), int(TOP + (i + 1) * tall) - 2
        own = rgb(track["color"])
        cv2.rectangle(picture, (0, y0), (LEFT - 5, y1), tuple(c * 2 // 5 for c in own) + (255,), -1)
        cv2.rectangle(picture, (LEFT, y0), (WIDTH, y1), (18, 18, 20, 255), -1)
        if tall >= 15:
            words(picture, track["name"], 8, (y0 + y1) / 2 + 5, 0.42, (240, 239, 236), LEFT - 20)
        for clip in track["clips"]:
            x0, x1 = place(clip["start_time"]), max(place(clip["start_time"]) + 1, place(clip["end_time"]) - 2)
            color = rgb(clip["color"])
            if clip["muted"]:
                color = tuple(c * 3 // 10 for c in color)
            cv2.rectangle(picture, (x0, y0), (x1, y1), color + (255,), -1)
            if tall >= 15:
                dark = color[0] * .3 + color[1] * .59 + color[2] * .11 > 110
                words(picture, clip["name"], x0 + 5, (y0 + y1) / 2 + 5, 0.38, (0, 0, 0) if dark else (240, 239, 236), x1 - x0 - 8)
    if note:
        words(picture, note, LEFT + 8, 30, 0.55, (240, 239, 236))
    marks = song["marks"]
    for i, mark in enumerate(marks):
        x = place(mark["time"])
        after = place(marks[i + 1]["time"]) if i + 1 < len(marks) else WIDTH
        cv2.line(picture, (x, 12), (x, LINE), (150, 149, 146, 255), 1)
        words(picture, mark["name"], x + 8, 30, 0.55, (240, 239, 236), after - x - 12)
    return picture[::-1].copy()                 # TouchDesigner has its first row at the bottom


def draw_word(text):
    """A name, white on black, as large as it can be: the room is lit by it."""
    high = HEIGHT - LINE
    picture, text = np.zeros((high, WIDTH, 4), np.uint8), plain(text).upper()
    if text:
        size, thick = 8.0, 40
        wide, tall = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, size, thick)[0]
        by = min(WIDTH * 0.84 / wide, high * 0.60 / tall)
        size, thick = size * by, max(8, int(min(thick * by, 30)))
        wide, tall = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, size, thick)[0]
        spot = int((WIDTH - wide) / 2), int((high + tall) / 2)
        cv2.putText(picture, text, spot, cv2.FONT_HERSHEY_DUPLEX, size, (255, 255, 255, 255), thick, cv2.LINE_AA)
    return picture[::-1].copy()


def numbers(now, levels, playing):
    """What moves, for the shader: a picture of 256 x 4 numbers.

    row 0   0: the beat, the end, the number of tracks, playing   1: the section's start, end, age in seconds, how far
            2: the section's colour
    row 1   for each track: its level, 0 to 1, then the start and the end of its clip that plays
    row 2   for each picture before this one: the level of Live"""
    song, beat = state["song"], state["beat"]
    table = np.zeros((4, 256, 4), np.float32)
    n, far = section(song, beat)
    marks = song["marks"]
    table[0, 0] = beat, song["end"], len(song["tracks"]), float(playing)
    table[0, 1, 2] = 100.0                      # no section: nothing has just begun
    if n >= 0:
        stop = marks[n + 1]["time"] if n + 1 < len(marks) else song["end"]
        table[0, 1] = marks[n]["time"], stop, now - state["since"], far
    table[0, 2, :3] = np.array(tint(song, n)) / 255
    for i, track in enumerate(song["tracks"][:256]):
        clip = next((c for c in track["clips"] if c["start_time"] <= beat + 1e-3 < c["end_time"] and not c["muted"]), None)
        table[1, i, 0] = levels.get(track["n"], 0.0)
        if clip:
            table[1, i, 1:3] = clip["start_time"], clip["end_time"]
    table[2, :, 0] = state["past"]
    return table


# --- each frame of TouchDesigner

def value(name, default=0.0):
    channel = op("receive")[name]
    return default if channel is None else float(channel.eval())


def follow(song):
    port = int(parent().par.Receiveport)
    for address in ["/live/current_song_time", "/live/is_playing", "/live/tempo"] \
            + ["/live/tracks/%d/output_meter_level" % track["n"] for track in song["tracks"]]:
        send("/oscquery/listen", address, port)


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


def frame(seconds):
    if not state["run"]:
        start()
    while not found.empty():
        run, song = found.get()
        if run != state["run"]:
            continue
        p = parent().par
        note = "Live does not answer at %s:%d. Is LiveOSCQuery chosen in its settings?" % (p.Address.eval(), int(p.Httpport)) \
            if song is None else "" if song["marks"] else "No locator in this set: press Set, above Live's arrangement."
        song = song or NOTHING
        if song != state["song"] or note != state["note"]:
            state["song"], state["note"], state["layer"], state["section"] = song, note, None, None
            state["asked"] = None               # a track that came has a level to follow
    song = state["song"]
    if song["tracks"] and (state["asked"] is None or not 0 <= seconds - state["asked"] < RENEW):
        state["asked"] = seconds
        follow(song)

    playing, told = value("live/is_playing") > 0.5, value("live/current_song_time")
    if told != state["told"]:
        state["told"], state["heard"] = told, seconds
    late = min(0.25, max(0.0, seconds - state["heard"])) if playing else 0.0    # Live tells about ten times a second
    state["beat"] = told + late * value("live/tempo", 120.0) / 60
    levels = {track["n"]: value("live/tracks/%d/output_meter_level" % track["n"]) for track in song["tracks"]}
    state["past"] = np.roll(state["past"], 1)
    state["past"][0] = max(levels.values(), default=0.0) if playing else 0.0

    n, far = section(song, state["beat"])
    if state["layer"] is None:
        state["layer"] = draw_song(song, state["note"])
        op("song").cook(force=True)
    if state["section"] != n:
        if state["section"] is not None:
            state["since"] = seconds
        state["section"] = n
        state["word"] = draw_word(song["marks"][n]["name"] if n >= 0 else "Live")
        op("word").cook(force=True)
    state["numbers"] = numbers(seconds, levels, playing)
    op("numbers").cook(force=True)
    tell(song, n, far)
'''

SHADER = '''// The room and the song. Input 0: the numbers, 1: the song, 2: the word.
out vec4 fragColor;
const vec2 SIZE = vec2(1280.0, 720.0);
const float LINE = 300.0, LEFT = 112.0, TOP = 46.0, CELL = 20.0;

vec4 number(int x, int y) { return texelFetch(sTD2DInputs[0], ivec2(x, y), 0); }

void main()
{
    vec2 at = vUV.st * SIZE;
    vec4 now = number(0, 0), part = number(1, 0);
    vec3 tint = number(2, 0).rgb, color = vec3(0.039, 0.039, 0.043);
    float flash = exp(-part.z * 5.0);

    if (at.y >= LINE) {                     // the room: one square for each person
        vec2 room = at - vec2(0.0, LINE), cell = floor(room / CELL), middle = (cell + 0.5) * CELL;
        float word = texture(sTD2DInputs[2], middle / vec2(SIZE.x, SIZE.y - LINE)).r;
        float far = length(middle - vec2(SIZE.x * 0.5, SIZE.y - LINE + 40.0));      // from the stage, at the top
        float wave = number(int(min(far / 11.0, 255.0)), 2).r;                      // the sound goes through them
        float lit = smoothstep(0.35, 0.65, word);
        float big = 6.0 + lit * 1.6 + flash * 1.6;
        vec2 off = abs(room - middle);
        if (max(off.x, off.y * 1.15) < big) {
            vec3 seat = mix(vec3(0.17), mix(vec3(0.17), tint, 0.62), wave * wave * (1.0 - far / 1500.0));
            vec3 light = mix(tint, vec3(1.0), flash) * (0.80 + 0.20 * number(0, 2).r);
            color = mix(seat + flash * 0.35, light, lit);
        }
    } else {                                // the song
        vec2 px = at / vec2(SIZE.x, LINE);
        color = texture(sTD2DInputs[1], px).rgb;
        float lanes = max(now.z, 1.0), down = LINE - TOP - at.y, beat = (at.x - LEFT) / (SIZE.x - LEFT) * now.y;
        if (at.x >= LEFT - 1.0) {
            bool here = part.y > 0.0 && beat >= part.x && beat < part.y;
            if (down >= 0.0) {
                vec4 lane = number(int(clamp(floor(down / (LINE - TOP) * lanes), 0.0, 255.0)), 1);
                bool plays = lane.z > 0.0 && beat >= lane.y && beat < lane.z;
                color *= plays ? 0.72 + 0.5 * lane.x : here ? 0.50 : 0.38;
            } else if (here && at.y < LINE - 8.0) {     // how far one is in the section, behind its name
                color = max(color, tint * (beat < now.x ? 0.55 : 0.22));
            }
            float head = abs(at.x - (LEFT + now.x / max(now.y, 1.0) * (SIZE.x - LEFT)));
            if (head < 1.6) color = vec3(1.0, 0.353, 0.212);
        }
    }
    fragColor = TDOutputSwizzle(vec4(color, 1.0));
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

CLICK = '''def onOffToOn(panelValue):
    panel = parent().panel
    op("logic").module.click(panel.u.val, panel.v.val)
'''

CHANGED = '''def onValueChange(par, prev):
    op("logic").module.start()


def onPulse(par):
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
    page.appendInt("Oscport", label="OSC port")
    page.appendInt("Httpport", label="HTTP port")
    page.appendInt("Receiveport", label="Port to receive on")
    page.appendFloat("Every", label="Read the song every (seconds)")
    page.appendPulse("Refresh", label="Read the song again")
    for par, value in (("Address", "127.0.0.1"), ("Oscport", 7121), ("Httpport", 7120), ("Receiveport", 9011), ("Every", 1.0)):
        setattr(comp.par, par, value)

    def add(kind, title, x, y, text=None):
        node = comp.create(kind, title)
        node.nodeX, node.nodeY = x, y
        if text is not None:
            node.text = text
        return node

    add(textDAT, "logic", 0, 300, LOGIC)
    add(tableDAT, "section", 200, 300)
    send = add(oscoutDAT, "send", 400, 300)
    send.par.address.expr = "parent().par.Address"
    send.par.port.expr = "parent().par.Oscport"
    receive = add(oscinCHOP, "receive", 0, 150)
    receive.par.port.expr = "parent().par.Receiveport"

    draw = add(glslTOP, "draw", 400, -100)
    for i, (title, key) in enumerate((("numbers", "numbers"), ("song", "layer"), ("word", "word"))):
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

    click = add(panelexecuteDAT, "click", 200, 150, CLICK)
    click.par.panels = ".."
    click.par.panelvalue = "lselect"
    click.par.offtoon = True
    changed = add(parameterexecuteDAT, "changed", 400, 150, CHANGED)
    changed.par.op = ".."
    changed.par.pars = "Address Httpport Every Refresh"
    changed.par.valuechange = changed.par.onpulse = True
    clock = add(executeDAT, "clock", 600, 300, FRAME)
    clock.par.framestart = True
    return comp


if "me" in globals():           # run in TouchDesigner, not read by a test
    made = build(me.parent())
    made.nodeX, made.nodeY = me.nodeX + 200, me.nodeY
