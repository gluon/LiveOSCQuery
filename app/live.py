# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Live's side: what the server asks of Live, done on Live's thread only.

At each tick, LiveSide drains what the server's thread asked for, in this
order: listeners added or removed, then the writes and function calls, then
the readings, then the structure Live changed. Writes are coalesced: of
several writes to one address in a tick, only the last is applied, as the
core applies only the last value of a tick. A reading of many values is
spread over ticks, READ_BUDGET seconds at a time, so that Live's thread is
never held long. Nothing is written into Live from a listener callback: a
listener only reads, or marks the structure to read again.

Addresses come stamped with the generation of the tree the server had; the
model translates them to the current tree.

A gesture holds an undo step of Live: a parameter's begin_gesture opens one,
so that what is written meanwhile is taken back by one Undo, and the step is
closed when the last gesture open ends (several at once share it). Writes
without a gesture are applied as before. begin_gesture and end_gesture still
reach Live. The step is closed too before any other function is called
(undo among them), before a clip's notes are written (they have a step of
their own), when the script disconnects, and when the parameters of every
gesture open have left the tree. A write of a gesture still open opens the
step again: the rest of a gesture cut by a function or by notes is
written in a step of its own, not with no step. A gesture with no write for GESTURE_IDLE
seconds is ended by the script, with end_gesture in Live: a client that went
away does not leave the step open. A client's own begin_undo_step and
end_undo_step are functions as any other.

A function that changes the content of the set (EDITS: create_midi_track,
delete_track, duplicate_clip_to...) is called in an undo step of its own, unless
a client's own step is open: from the script's timer, Live records none of it
without one.

A scene is copied into the arrangement at a next tick (arrangement.Copies).
What a client calls after it, and that depends on it, waits: _held.

What is listened or polled is kept on the model's nodes, by property name:
a node that moves in the tree carries it along, and nothing is kept per
address.

An address of the schema (app/schema.py) is an alias of a property: it shares
the property's Live listener with the object model's address, which stays
while a client listens to either (Node.wanted), and every value read of the
property goes to both, converted for the schema. A value the schema wrote is
answered as it was written when Live reads it back that close (Node.written):
a dB written comes back as the dB written, not as Live's float32 of it.
"""

from __future__ import annotations

import collections
import functools
import queue
import re
import time

from . import arrangement, schema
from .lom import Extra, Func, observed, read

SAMPLES = 4096
READ_BUDGET = 0.004         # seconds of reading per tick
LISTEN_BUDGET = 0.004       # seconds of adding and removing listeners per tick
POLL_BUDGET = 0.004         # seconds of polling per Live tick, round robin over what is polled
LOG_LINES = 64              # listener lines logged one by one per tick; the rest summed up when done
GESTURE_IDLE = 5.0          # seconds with no write after which the script ends a gesture
CLIENT_STEP = 60.0          # seconds after which a client that did not end its undo step is taken for gone
GESTURES = ("begin_gesture", "end_gesture")
# Live's functions that change the content of the set: each is called in an undo step of its own.
# Called from the script's timer without one, Live does not record them, and no Undo takes them back
EDITS = re.compile(r"(add|apply|clear|copy|create|delete|duplicate|insert|recall|remove|replace)_"
                   r"|(capture_and_insert_scene|capture_midi|clear|crop|double_length|export_to_clip_slot|half_length|move_device|move_slice|move_warp_marker|quantize"
                   r"|quantize_pitch|randomize_macros|store_variation|reset_slices|reverse|set_modulation_value|set_notes"
                   r"|set_or_delete_cue|warp_as|warp_double|warp_half)$")

POSITION_TAKES = 0.15       # seconds in which a position that was written may still read as it was

COPY = "duplicate_to_arrangement"       # a scene's: done at a next tick, in an undo step of its own

# Live's functions that play from the position, or take it elsewhere.
PLAYS = re.compile(r"(start_playing|continue_playing|play_selection|fire|fire_as_selected|jump|jump_by|jump_to_next_cue"
                   r"|jump_to_prev_cue|scrub_by)$")

STEPS_OF_UNDO = {"begin_undo_step", "end_undo_step", "undo", "redo"}


def _fmt(values):
    text = " ".join(f"{v:g}" if isinstance(v, float) else str(v) for v in values)
    return text if len(text) <= 120 else f"{text[:100]}... ({len(text)} characters)"


_UNREAD = object()


class LiveSide:
    def __init__(self, model, server, log, inbox):
        self.model, self.server, self.log, self.inbox = model, server, log, inbox
        model.on_remove = self._removed
        self.listening = 0          # properties with a listener added to Live
        self.polling = 0            # properties polled, for what Live cannot observe
        self.polled_nodes = set()   # the nodes that have some
        self.trace = False          # log every write applied
        self.latencies = collections.deque(maxlen=SAMPLES)   # (arrived, forwarded, dequeued, applied)
        self.read_times = collections.deque(maxlen=SAMPLES)  # (addresses, seconds, ticks)
        self.listen_times = collections.deque(maxlen=SAMPLES)  # seconds to add one listener
        self.tree_times = collections.deque(maxlen=SAMPLES)  # (containers added, seconds) per batch
        self.counts = dict.fromkeys(("writes", "calls", "coalesced", "failed", "reads", "reports",
                                     "listeners_added", "listeners_removed", "stale_addresses", "reads_abandoned"), 0)
        self._reading = collections.deque()     # readings under way, see tick()
        self._listens = collections.deque()     # (address, on, count, why), waiting for their turn
        self._logged = 0
        self._quiet = 0                         # listener changes not logged since the queue was last empty
        self._listens_started = None
        self._burst_quiet = False
        self._poll_iter = None
        self._poll_started = 0.0
        self._read_at = {}                      # (node, name) -> when an Extra with `every` was last polled
        self.poll_cycles = collections.deque(maxlen=SAMPLES)    # seconds to poll everything once
        self._aliases = {}                      # (node, path, name) -> the schema's aliases of the property
        self._gestures = {}                     # parameter's node -> [begin_gesture calls open, last write]
        self._client_step = None                # when a client called begin_undo_step, if it has not ended it
        self._step = False                      # an undo step of Live opened for the gestures
        self.clock = time.monotonic
        self._copies = arrangement.Copies(log, lambda: self.clock())
        self._position = (0.0, -POSITION_TAKES) # the last position a client wrote, and when
        self._waiting = collections.deque()     # the arguments of the _call and the _write that wait for them

    @property
    def listeners(self):
        """The addresses with a Live listener."""
        return [f"{n.base}/{name}" for n in self.model.nodes.values() if n.listening for name in n.listening]

    @property
    def polled(self):
        """The addresses polled."""
        return [f"{n.base}/{name}" for n in self.polled_nodes for name in n.polled or ()]

    def tick(self, poll=True):
        """poll: Live's own tick (update_display), not the pump: properties
        Live cannot observe are polled at Live's pace."""
        self._logged = 0
        listens, writes, calls = [], {}, []
        while True:
            try:
                item = self.inbox.get_nowait()
            except queue.Empty:
                break
            kind, generation = item[0], item[-1]
            if kind == "read":
                # addresses, position, their values in order (None: not read), ticket, start, ticks,
                # generation, {position: number of the last write applied}
                self._reading.append([item[1], 0, [], item[2], time.perf_counter(), 0, generation, {}])
                continue
            # a write is a core Write, which carries its own address; the others name theirs
            raw = item[1].address if kind == "write" else item[1]
            address = self.model.translate(raw, generation)
            if address is None:
                self.counts["stale_addresses"] += 1
                if kind == "write":
                    # handed over, never applied: refused with its line, as Live's own refusals
                    self.counts["writes"] += 1
                    self.counts["failed"] += 1
                    self.log(f"write {raw} {_fmt(item[1].values)} failed: the address left Live's tree "
                             f"before the write was applied")
                continue
            if kind == "listen":
                listens.append((address,) + item[2:-1])
            elif kind == "call":
                calls.append((address,) + item[2:-1])      # every call counts: never coalesced
            elif kind == "write" and self.model.find_func(address) is not None:
                calls.append((address, item[1].values, item[1].arrived, item[2]))
            elif kind == "write":
                if writes.pop(address, None) is not None:
                    self.counts["coalesced"] += 1
                writes[address] = (address, item[1], item[2])
        if listens and not self._listens:
            self._listens_started = time.perf_counter()
            # a big burst is summed up, not listed; functions and containers do not count
            self._burst_quiet = sum(1 for e in listens if self.model.find(e[0]) is not None) > LOG_LINES
        self._listens.extend(listens)
        if self._listens:
            self._listen_some()
        if calls:
            # a gesture begun in this tick holds the writes of this tick, applied before the calls
            begun = [c for c in calls if c[0].endswith("/begin_gesture")]
            if begun:
                calls = [c for c in calls if not c[0].endswith("/begin_gesture")]
                for args in begun:
                    self._call(*args)
        copies = any(c[0].endswith("/" + COPY) for c in calls)
        plays = [writes.pop(address) for address in list(writes) if copies and self._plays(address)]
        for args in writes.values():
            self._write(*args)
        for args in calls:
            self._call(*args)
        for args in plays:                      # after the scenes to copy, that they wait for
            self._write(*args)
        self._copy()
        if self._gestures:
            self._idle_gestures()
        if self._reading:
            self._read()
        if poll:
            self._poll()
        batch = self.model.update()
        if batch is not None:
            self.tree_times.append((len(batch["descriptions"]), 0.0))
            self.server.apply_tree(batch)
            self._references()
        if self._logged > LOG_LINES and not self._burst_quiet:
            self._quiet += self._logged - LOG_LINES
        if self._quiet and not self._listens:
            self.log(f"{self._quiet} listener changes (listeners added or removed, polling started or "
                     f"stopped) not listed one by one, done in {time.perf_counter() - self._listens_started:.2f} s")
            self._quiet = 0

    def _references(self):
        """Every reference read again after a batch: an object that moved or
        left changes the address it holds, and Live tells no listener of it."""
        for node, name, kind in self.model.references():
            try:
                self._send(node, name, read(node, name, kind))
            except Exception:
                continue

    def _listen_some(self):
        deadline = time.perf_counter() + LISTEN_BUDGET
        n = 0
        while self._listens:
            self._listen(*self._listens.popleft())
            n += 1
            if n % 64 == 0 and time.perf_counter() >= deadline:
                break

    def disconnect(self):
        for node in list(self._gestures):
            self._end_gesture(node, "the script disconnects")
        self._close_step()
        if self._copies.busy:
            self._copies.stop(self.model.song())
        quiet = self.listening + self.polling > LOG_LINES
        for node in [n for n in self.model.nodes.values() if n.listening or n.polled]:
            self._removed(node, "the script disconnects", quiet)
        self.model.disconnect()

    # -- listening -------------------------------------------------------------

    def _say(self, message):
        self._logged += 1
        if self._logged <= LOG_LINES and not self._burst_quiet:
            self.log(message)
        elif self._burst_quiet:
            self._quiet += 1

    def aliases(self, node, name):
        """The schema's aliases of a property, kept while the node keeps its path."""
        key = (node, node.path, name)
        found = self._aliases.get(key)
        if found is None:
            if len(self._aliases) > 65536:
                self._aliases.clear()
            found = self._aliases[key] = schema.aliases(node, name)
        return found

    def _addresses(self, node, name):
        return [f"{node.base}/{name}"] + [a.address for a in self.aliases(node, name)]

    def _listen(self, address, on, count, why):
        found = self.model.resolve(address)
        if found is None:
            self._listen_guid(address, on)
            return                  # a container, a function, or an address Live has no property for
        node, name, (kind, _, observable), alias = found
        token = "lom" if alias is None else alias.key
        wanted = node.wanted.get(name) if node.wanted else None
        if not on:
            if wanted is not None:
                wanted.discard(token)
                if wanted:          # the other address of the property is still listened to
                    return
                del node.wanted[name]
                if not node.wanted:
                    node.wanted = None
            self._stop(node, name, f"{why}, no client listening")
            return
        if node.wanted is None:
            node.wanted = {}
        node.wanted.setdefault(name, set()).add(token)
        if (node.listening and name in node.listening) or (node.polled and name in node.polled):
            self._report(node, name, kind)      # the address that joins gets the value now
            return
        if observable:
            start = time.perf_counter()
            callback = functools.partial(self._report, node, name, kind)
            try:
                getattr(node.obj, f"add_{observed(node, name)}_listener")(callback)
            except Exception as e:
                self._say(f"listener on {address} not added: {e!r}")
                return
            if node.listening is None:
                node.listening = {}
            node.listening[name] = callback
            self.listening += 1
            self.listen_times.append(time.perf_counter() - start)
            self.counts["listeners_added"] += 1
            what = "listener added"
        else:
            if node.polled is None:
                node.polled = {}
            node.polled[name] = _UNREAD
            self.polled_nodes.add(node)
            self.polling += 1
            what = "polling started"
        self._say(f"{what} {address} ({node.cls.split('.')[-1]}.{name}): {why}, {count} client(s) listening")
        value = self._report(node, name, kind)
        if not observable and node.polled:
            node.polled[name] = value
        for each in self._addresses(node, name):
            self.server.set_fresh(each, True)

    def _listen_guid(self, address, on):
        """/tracks/<n>/guid: a LISTEN never stores a guid, so that a client
        listening to every leaf changes nothing in the set. A guid stored
        already is kept fresh: it does not change. One not stored yet is left
        unread, so that a GET ?VALUE still reaches Live and stores it; the
        listeners get it then, as any change of value. guid_from_file does not
        change for a track: it is kept fresh."""
        guids = self.model.guids
        node = schema.track_of_guid(self.model, address)
        if guids is None or node is None:
            return
        if not on:
            self.server.set_fresh(address, False)
            return
        guids.seen(node)
        if schema.FROM_FILE.match(address) or guids.value(node) is not None:
            self.server.set_fresh(address, True)

    def _stop(self, node, name, why, quiet=False):
        if node.listening and name in node.listening:
            callback = node.listening.pop(name)
            if not node.listening:
                node.listening = None
            try:
                getattr(node.obj, f"remove_{observed(node, name)}_listener")(callback)
            except Exception:
                pass                # the object is gone, with its listeners
            self.listening -= 1
            self.counts["listeners_removed"] += 1
            what = "listener removed"
        elif node.polled and name in node.polled:
            del node.polled[name]
            if not node.polled:
                node.polled = None
                self.polled_nodes.discard(node)
            self._read_at.pop((node, name), None)
            self.polling -= 1
            what = "polling stopped"
        else:
            return
        address = f"{node.base}/{name}"
        if not quiet:
            self._say(f"{what} {address} ({node.cls.split('.')[-1]}.{name}): {why}")
        if node.wanted:
            node.wanted.pop(name, None)
            if not node.wanted:
                node.wanted = None
        for each in self._addresses(node, name):
            self.server.set_fresh(each, False)

    def _removed(self, node, why="removed from Live", quiet=True):
        """What is listened or polled on a node that leaves the model, and its
        gesture: the step closes if it held the last one."""
        for name in list(node.listening or ()) + list(node.polled or ()):
            self._stop(node, name, why, quiet)
        if self._gestures.pop(node, None) is not None and not self._gestures:
            self._close_step()

    # -- gestures and their undo step ----------------------------------------------

    def _open_step(self):
        if self._step:
            return
        try:
            self.model.song().begin_undo_step()
            self._step = True
        except Exception as e:
            self.log(f"begin_undo_step failed: {e!r}")

    def _close_step(self):
        if not self._step:
            return
        self._step = False
        try:
            self.model.song().end_undo_step()
        except Exception as e:
            self.log(f"end_undo_step failed: {e!r}")

    def _gesture(self, node, name):
        """After Live took a parameter's begin_gesture or end_gesture."""
        if name == "begin_gesture":
            self._open_step()
            gesture = self._gestures.setdefault(node, [0, 0.0])
            gesture[0] += 1
            gesture[1] = self.clock()
            return
        gesture = self._gestures.get(node)
        if gesture is None:
            return
        gesture[0] -= 1
        if gesture[0] <= 0:
            del self._gestures[node]
            if not self._gestures:
                self._close_step()

    def _end_gesture(self, node, why):
        """The script ends a gesture left open: end_gesture in Live, once for
        each begin_gesture it took."""
        count = self._gestures.pop(node)[0]
        try:
            for _ in range(count):
                node.obj.end_gesture()
        except Exception as e:
            self.log(f"end_gesture of {node.base} failed: {e!r}")
        self.log(f"gesture on {node.base} ended by the script: {why}")

    def _idle_gestures(self):
        now = self.clock()
        for node, (_, last) in list(self._gestures.items()):
            if now - last >= GESTURE_IDLE:
                self._end_gesture(node, f"no write in {GESTURE_IDLE:g} s")
        if not self._gestures:
            self._close_step()

    def _report(self, node, name, kind):
        """Read a property and give its value to the server; the value. The
        answer to a client's write goes through applied_write(), in _write()."""
        self.counts["reports"] += 1
        try:
            value = read(node, name, kind)
        except Exception:
            return _UNREAD
        self._send(node, name, value)
        return value

    def _send(self, node, name, value):
        """A value read of a property, to its address and to its aliases."""
        number = node.applied.get(name, 0) if node.applied else 0
        self.server.from_live(f"{node.base}/{name}", (value,), number)
        for alias in self.aliases(node, name):
            shown = self._shown(node, name, alias, value)
            if shown is not None:
                self.server.from_live(alias.address, (shown,), number)

    @staticmethod
    def _shown(node, name, alias, value):
        """The schema's value of a property's value, None if it cannot be
        converted; the value the schema wrote when this is it, read back."""
        try:
            shown = alias.conv.read(node, value)
        except Exception:
            return None
        written = node.written.get(name, {}).get(alias.key) if node.written else None
        if written is not None and schema.close(shown, written):
            return written
        return shown

    def _poll(self):
        if not self.polled_nodes:
            self._poll_iter = None
            return
        now = time.perf_counter()
        if self._poll_iter is None:
            self._poll_iter, self._poll_started = self._polled_now(), now
        deadline = now + POLL_BUDGET
        n = 0
        for node, name in self._poll_iter:
            polled = node.polled
            if not polled or name not in polled:
                continue            # no longer polled
            last = polled[name]
            kind = node.props[name][0]
            every = kind.every if kind.__class__ is Extra else 0.0
            if every:
                if now - self._read_at.get((node, name), -every) < every:
                    continue
                self._read_at[(node, name)] = now
            try:
                value = read(node, name, kind)
            except Exception:
                continue
            if value != last or type(value) is not type(last):
                polled[name] = value
                self.counts["reports"] += 1
                self._send(node, name, value)
            n += 1
            if (every or n % 64 == 0) and time.perf_counter() >= deadline:
                return
        self._poll_iter = None
        self.poll_cycles.append(time.perf_counter() - self._poll_started)

    def _polled_now(self):
        for node in list(self.polled_nodes):
            for name in list(node.polled or ()):
                yield node, name

    # -- writing and reading ---------------------------------------------------

    def _call(self, address, values, arrived, forwarded):
        """A Live function: nothing is read back, a function has no value."""
        found = self.model.find_func(address)
        if found is None:
            return
        func = Func(*found)
        if self._held(func.name):
            self._waiting.append((address, values, arrived, forwarded))
            return
        gesture = func.name in GESTURES and func.node.cls.endswith("DeviceParameter")
        if not gesture:
            self._close_step()
        if func.name in ("begin_undo_step", "end_undo_step"):
            self._client_step = self.clock() if func.name == "begin_undo_step" else None
        edits = not gesture and not self._in_client_step() and EDITS.match(func.name) is not None and func.name != COPY
        try:
            if edits:
                self._open_step()
            try:
                done = func.call(values, self.model)
                if done.__class__ is arrangement.Section:
                    song, (position, at) = self.model.song(), self._position
                    self._copies.add(done._replace(address=address),        # written a moment ago, it is not read yet
                                     position if self.clock() - at < POSITION_TAKES else song.current_song_time)
            finally:
                if edits:
                    self._close_step()
            self.counts["calls"] += 1
            if gesture:
                self._gesture(func.node, func.name)
            if self.trace:
                self.log(f"call {func.where} {_fmt(values)}")
        except Exception as e:
            self.counts["failed"] += 1
            self.log(f"call {address} {_fmt(values)} failed: {e!r}")

    def _plays(self, address):
        """Whether a write starts or stops Live: is_playing, or its aliases of the schema."""
        found = self.model.resolve(address)
        return found is not None and found[0].cls == "Song.Song" and found[1] == "is_playing"

    def _in_client_step(self):
        return self._client_step is not None and self.clock() - self._client_step < CLIENT_STEP

    def _held(self, name):
        """Whether a call waits for the scenes being copied: it edits the set,
        opens, ends or undoes a step, or plays from the position, that is not
        back yet; and any call after one that waits, for them to stay in
        order."""
        return self._copies.busy and (bool(self._waiting) or name in STEPS_OF_UNDO or PLAYS.match(name) is not None
                                      or name != COPY and EDITS.match(name) is not None)

    def _copy(self):
        """The scenes to copy; then what waited for them."""
        while self._copies.busy:
            song = self.model.song()
            try:
                if not self._copies.go(song, own=not self._in_client_step()):
                    return
            except Exception as e:
                self.log(f"a scene could not be copied: {e!r}")
                try:
                    self._copies.stop(song)
                except Exception as e:
                    self.log(f"end_undo_step failed: {e!r}")
            while self._waiting and not self._copies.busy:
                args = self._waiting.popleft()
                (self._call if len(args) == 4 else self._write)(*args)

    def _write(self, address, write, forwarded):
        """Apply a client's write, then tell the server the value Live holds:
        the core sends it to the writer only if it differs from what it wrote.
        A write on an alias of the schema is converted, and answered in the
        schema's units. The stamps are time.monotonic(), as the core's
        Write.arrived is."""
        dequeued = time.monotonic()
        found = self.model.resolve(address)
        if found is None:
            self.counts["writes"] += 1
            self.counts["failed"] += 1
            self.log(f"write {address} {_fmt(write.values)} failed: no such property in Live's tree")
            return
        node, name, (kind, _, _), alias = found
        if node.cls == "Song.Song" and name == "current_song_time":
            self._position = float(write.values[0]), self.clock()
            if self._copies.busy:
                self._copies.home = self._position[0]           # where a client wants it, now
        if self._copies.busy and node.cls == "Song.Song" and name == "is_playing":
            self._waiting.append((address, write, forwarded))
            return
        if name == "notes" and self._step:
            self._close_step()                  # the notes are written in an undo step of their own
        gesture = self._gestures.get(node)
        if gesture is not None:
            gesture[1] = self.clock()
            self._open_step()                   # again, if another function closed it during the gesture
        if node.applied is None:
            node.applied = {}
        node.applied[name] = write.number   # before the setter: a listener reports this write
        wanted = write.values[0]
        try:
            if alias is None:
                target = wanted
            else:
                target = alias.conv.write(node, wanted)
                if node.written is None:
                    node.written = {}
                node.written.setdefault(name, {})[alias.key] = wanted   # before the setter too
            if target is schema.NOTHING:
                pass
            elif name == "name" and getattr(node.obj, name, None) == target:
                # the name Live reads, at Live's address or the schema's: an automatic name holds
                # the track's number or letter (1-707 Core Kit, A-Reverb), and set back it would
                # become the track's own
                pass
            elif alias is not None and alias.conv is schema.DB and schema.DB.silence(wanted):
                node.obj.value = node.obj.min           # silence: the parameter at its minimum
            elif kind.__class__ is Extra:
                kind.write(node, target)
            else:
                setattr(node.obj, name, target)
        except Exception as e:
            self.counts["failed"] += 1
            self.log(f"write {address} {_fmt(write.values)} failed: {e!r}")
        applied = time.monotonic()
        self.counts["writes"] += 1
        self.latencies.append((write.arrived, forwarded, dequeued, applied))
        self.counts["reports"] += 1
        try:
            value = read(node, name, kind)
        except Exception:
            return
        shown = value if alias is None else self._shown(node, name, alias, value)
        if shown is None:
            return
        if self.trace:
            self.log(f"write {address} {_fmt(write.values)} from {write.client}: "
                     f"{node.cls.split('.')[-1]}.{name} = {_fmt((value,))}")
        self.server.applied_write(write, (shown,))

    def _read(self):
        deadline = time.perf_counter() + READ_BUDGET
        nodes, translate = self.model.nodes, self.model.translate
        live = schema.LIVE + "/"
        while self._reading and time.perf_counter() < deadline:
            job = self._reading[0]
            addresses, position, values, ticket, started, ticks, generation, numbers = job
            if ticket.abandoned:
                self._reading.popleft()
                self.counts["reads_abandoned"] += 1
                continue
            job[5] += 1
            while position < len(addresses):
                address = translate(addresses[position], generation)
                value = None
                if address is not None and not address.startswith(live):
                    value = self._read_schema(address, position, numbers)
                elif address is not None:
                    cut = address.rfind("/")
                    node = nodes.get(address[:cut] or "/")
                    if node is not None:
                        name = address[cut + 1:]
                        spec = node.props.get(name)
                        if spec is not None:
                            try:
                                value = read(node, name, spec[0])
                                if node.applied and name in node.applied:
                                    numbers[position] = node.applied[name]
                            except Exception:
                                value = None
                values.append(value)
                position += 1
                if position % 256 == 0 and time.perf_counter() >= deadline:
                    break
            job[1] = position
            if position < len(addresses):
                return
            self._reading.popleft()
            self.counts["reads"] += 1
            self.read_times.append((len(addresses), time.perf_counter() - started, job[5]))
            ticket.answer(values, numbers)

    def _read_schema(self, address, position, numbers):
        """The value of an address of the schema, read in Live, or None. A
        guid read here is asked for by its own address: it is stored if the
        track has none (a reading of a container leaves the guids out)."""
        found = self.model.resolve(address)
        if found is None:
            node = schema.track_of_guid(self.model, address)
            if node is None or self.model.guids is None:
                return None
            try:
                if schema.FROM_FILE.match(address):
                    return self.model.guids.from_file(node)
                return self.model.guids.ensure(node)
            except Exception:
                return None
        node, name, spec, alias = found
        try:
            value = read(node, name, spec[0])
        except Exception:
            return None
        if node.applied and name in node.applied:
            numbers[position] = node.applied[name]
        return self._shown(node, name, alias, value)
