# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Ableton Live in TouchDesigner, through LiveOSCQuery.

Drop this file in a TouchDesigner network, right-click the Text DAT it
becomes, Run Script. It builds a component, `live`, out of TouchDesigner's own
OSC operators. Live needs LiveOSCQuery chosen as a control surface, and
nothing else: no device to add to the set.

    out  the values of Live, one channel each, named by its address:
         tracks/1/volume, live/tracks/0/output_meter_level, transport/tempo
    in   the values to give Live: a channel with one of these names is written
         to Live each time it changes

From any script:

    live = op('live/logic').module
    live.write('/tracks/1/volume', -6)      # dB
    live.fire(1, 2)                         # track 1, scene 2
    live.scene(3)
"""

LOGIC = '''# What the component sends to LiveOSCQuery, and when.
import json
import queue
import threading
import urllib.error
import urllib.request

RENEW = 20          # seconds: a subscription lasts 60 s in LiveOSCQuery
RETRY = 2           # seconds, while Live does not answer
TRACK = ("/tracks/{n}/volume", "/tracks/{n}/pan", "/tracks/{n}/mute", "/tracks/{n}/solo",
         "/live/tracks/{i}/output_meter_level")
SONG = ("/transport/tempo", "/transport/play", "/live/current_song_time",
        "/live/master_track/output_meter_level")

found = queue.Queue()           # the names of the tracks, from the thread that reads them
state = {"at": None, "every": RETRY, "reading": False, "following": set()}


def send(address, *values):
    op("send").sendOSC(address, list(values))


def write(address, value):
    """Give an address of Live a value."""
    send(address, value)


def fire(track, scene):
    """Launch a clip: track 1, scene 1 is the first one."""
    send("/live/tracks/%d/clip_slots/%d/fire" % (track - 1, scene - 1))


def scene(number):
    send("/live/scenes/%d/fire" % (number - 1))


def play():
    send("/live/start_playing")


def stop():
    send("/live/stop_playing")


def read_names(host, port, most):
    """The names of the tracks, in Live's order. In a thread: with Live closed
    or on another computer, the answer can take a while."""
    names = []
    try:
        while len(names) < most:
            url = "http://%s:%d/tracks/%d/name?VALUE" % (host, port, len(names) + 1)
            with urllib.request.urlopen(url, timeout=2) as answer:
                names.append(json.loads(answer.read())["VALUE"][0])
    except urllib.error.HTTPError as error:
        if error.code != 404:   # 404: there is no such track, the list is complete
            names = None        # 503: LiveOSCQuery is still reading the set
    except (OSError, ValueError, KeyError, IndexError):
        names = None            # Live does not answer
    found.put(names)


def refresh():
    """Read the tracks again, then follow them."""
    if state["reading"]:
        return
    state["reading"] = True
    p = parent().par
    threading.Thread(target=read_names, args=(p.Address.eval(), int(p.Httpport), int(p.Tracks)),
                     daemon=True).start()


def follow(names):
    port = int(parent().par.Receiveport)
    wanted = set(SONG) | set(parent().par.Follow.eval().split())
    for i in range(len(names)):
        wanted |= {address.format(n=i + 1, i=i) for address in TRACK}
    for address in sorted(state["following"] - wanted):
        send("/oscquery/ignore", address, port)
    for address in sorted(wanted):
        send("/oscquery/listen", address, port)
    # Only the channels followed go out: a track deleted, its channels go,
    # and those of the other tracks are not interrupted.
    op("select").par.channames = " ".join(sorted(address.lstrip("/") for address in wanted))
    state["following"] = wanted


def frame(seconds):
    """At each frame: nothing, but every RENEW seconds, or RETRY."""
    if state["at"] is None or seconds < state["at"] or seconds - state["at"] >= state["every"]:
        state["at"] = seconds
        refresh()
    while not found.empty():
        names = found.get()
        state["reading"], state["every"] = False, RETRY if names is None else RENEW
        table = op("tracks")
        table.clear()
        table.appendRow(["track", "name"])
        for n, name in enumerate(names or [], 1):
            table.appendRow([n, name])
        if names is not None:
            follow(names)


def channel(name, value):
    """A channel of the input changed."""
    write("/" + name.lstrip("/"), value)
'''

FRAME = '''def onStart():
    return


def onFrameStart(frame):
    op("logic").module.frame(absTime.seconds)
'''

CHANNEL = '''def onValueChange(channel, sampleIndex, val, prev):
    op("logic").module.channel(channel.name, val)
'''

PULSE = '''def onPulse(par):
    op("logic").module.refresh()
'''


def build(where, name="live"):
    old = where.op(name)
    if old:
        old.destroy()
    comp = where.create(baseCOMP, name)
    page = comp.appendCustomPage("LiveOSCQuery")
    page.appendStr("Address", label="Address of Live's computer")
    page.appendInt("Oscport", label="OSC port")
    page.appendInt("Httpport", label="HTTP port")
    page.appendInt("Receiveport", label="Port to receive on")
    page.appendInt("Tracks", label="Tracks at most")
    page.appendStr("Follow", label="Other addresses to follow")
    page.appendPulse("Refresh", label="Read the tracks again")
    for par, value in (("Address", "127.0.0.1"), ("Oscport", 7121), ("Httpport", 7120),
                       ("Receiveport", 9010), ("Tracks", 32), ("Follow", "")):
        setattr(comp.par, par, value)

    def add(kind, title, x, y, text=None):
        node = comp.create(kind, title)
        node.nodeX, node.nodeY = x, y
        if text is not None:
            node.text = text
        return node

    add(textDAT, "logic", 0, 300, LOGIC)
    add(tableDAT, "tracks", 200, 300)

    send = add(oscoutDAT, "send", 400, 300)
    send.par.address.expr = "parent().par.Address"
    send.par.port.expr = "parent().par.Oscport"

    receive = add(oscinCHOP, "receive", 0, 100)
    receive.par.port.expr = "parent().par.Receiveport"
    select = add(selectCHOP, "select", 200, 100)
    select.inputConnectors[0].connect(receive)
    add(outCHOP, "out", 400, 100).inputConnectors[0].connect(select)

    add(inCHOP, "in", 0, -100)
    changes = add(chopexecuteDAT, "changes", 200, -100, CHANNEL)
    changes.par.chop = "in"
    changes.par.valuechange = True
    changes.par.offtoon = changes.par.ontooff = changes.par.whileon = changes.par.whileoff = False

    pulse = add(parameterexecuteDAT, "pulse", 400, -100, PULSE)
    pulse.par.op = ".."
    pulse.par.pars = "Refresh"
    pulse.par.onpulse = True
    pulse.par.valuechange = False

    clock = add(executeDAT, "clock", 600, 300, FRAME)
    clock.par.framestart = True
    return comp


if "me" in globals():           # run in TouchDesigner, not read by a test
    made = build(me.parent())
    made.nodeX, made.nodeY = me.nodeX + 200, me.nodeY
