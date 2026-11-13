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
"""

from __future__ import annotations

import collections
import queue
import time

SAMPLES = 4096
READ_BUDGET = 0.004         # seconds of reading per tick
LISTEN_BUDGET = 0.004       # seconds of adding and removing listeners per tick
POLL_BUDGET = 0.004         # seconds of polling per Live tick, round robin over what is polled
LOG_LINES = 64              # listener lines logged one by one per tick; the rest summed up when done


def _fmt(values):
    return " ".join(f"{v:g}" if isinstance(v, float) else str(v) for v in values)


class LiveSide:
    def __init__(self, model, server, log, inbox):
        self.model, self.server, self.log, self.inbox = model, server, log, inbox
        model.on_remove = self._removed
        self.listeners = {}         # Prop -> callback added to Live
        self.polled = {}            # Prop -> last value read, for what Live cannot observe
        self.trace = False          # log every write applied
        self.latencies = collections.deque(maxlen=SAMPLES)   # (arrived, forwarded, dequeued, applied)
        self.read_times = collections.deque(maxlen=SAMPLES)  # (addresses, seconds, ticks)
        self.listen_times = collections.deque(maxlen=SAMPLES)  # seconds to add one listener
        self.tree_times = collections.deque(maxlen=SAMPLES)  # (containers added, seconds) per batch
        self.counts = dict.fromkeys(("writes", "calls", "coalesced", "failed", "reads", "reports",
                                     "listeners_added", "listeners_removed", "stale_addresses", "reads_abandoned"), 0)
        self._reading = collections.deque()     # [addresses, position, values, answer, started, ticks]
        self._listens = collections.deque()     # (address, on, count, why), waiting for their turn
        self._logged = 0
        self._quiet = 0                         # listener changes not logged since the queue was last empty
        self._listens_started = None
        self._burst_quiet = False
        self._poll_iter = None
        self._poll_started = 0.0
        self.poll_cycles = collections.deque(maxlen=SAMPLES)    # seconds to poll everything once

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
            address = self.model.translate(item[1], generation)
            if address is None:
                self.counts["stale_addresses"] += 1
                continue
            if kind == "listen":
                listens.append((address,) + item[2:-1])
            elif kind == "write" and address in self.model.funcs:
                calls.append((address,) + item[2:-1])      # every call counts: never coalesced
            elif kind == "write":
                if writes.pop(address, None) is not None:
                    self.counts["coalesced"] += 1
                writes[address] = (address,) + item[2:-1]
        if listens and not self._listens:
            self._listens_started = time.perf_counter()
            # a big burst is summed up, not listed; functions and containers do not count
            self._burst_quiet = sum(1 for e in listens if e[0] in self.model.props) > LOG_LINES
        self._listens.extend(listens)
        if self._listens:
            self._listen_some()
        for args in writes.values():
            self._write(*args)
        for args in calls:
            self._write(*args)
        if self._reading:
            self._read()
        if poll:
            self._poll()
        batch = self.model.update()
        if batch is not None:
            self.tree_times.append((len(batch["descriptions"]), 0.0))
            self.server.apply_tree(batch)
        if self._logged > LOG_LINES and not self._burst_quiet:
            self._quiet += self._logged - LOG_LINES
        if self._quiet and not self._listens:
            self.log(f"{self._quiet} listener changes (listeners added or removed, polling started or "
                     f"stopped) not listed one by one, done in {time.perf_counter() - self._listens_started:.2f} s")
            self._quiet = 0

    def _listen_some(self):
        deadline = time.perf_counter() + LISTEN_BUDGET
        n = 0
        while self._listens:
            self._listen(*self._listens.popleft())
            n += 1
            if n % 64 == 0 and time.perf_counter() >= deadline:
                break

    def disconnect(self):
        for prop in list(self.listeners) + list(self.polled):
            self._stop(prop, "the script disconnects", quiet=len(self.listeners) > LOG_LINES)
        self.model.disconnect()

    # -- listening -------------------------------------------------------------

    def _say(self, message):
        self._logged += 1
        if self._logged <= LOG_LINES and not self._burst_quiet:
            self.log(message)
        elif self._burst_quiet:
            self._quiet += 1

    def _listen(self, address, on, count, why):
        prop = self.model.props.get(address)
        if prop is None:
            return                  # a container, a function, or an address Live has no property for
        if on and prop not in self.listeners and prop not in self.polled:
            if prop.observable:
                start = time.perf_counter()
                callback = self.listeners[prop] = lambda prop=prop: self._report(prop)
                try:
                    prop.add_listener(callback)
                except Exception as e:
                    del self.listeners[prop]
                    self._say(f"listener on {prop.address} not added: {e!r}")
                    return
                self.listen_times.append(time.perf_counter() - start)
                self.counts["listeners_added"] += 1
                what = "listener added"
            else:
                self.polled[prop] = None
                what = "polling started"
            self._say(f"{what} {prop.address} ({prop.where}): {why}, {count} client(s) listening")
            self._report(prop)
            self.server.set_fresh(prop.address, True)
        elif not on:
            self._stop(prop, f"{why}, no client listening")

    def _stop(self, prop, why, quiet=False):
        if prop in self.listeners:
            callback = self.listeners.pop(prop)
            try:
                prop.remove_listener(callback)
            except Exception:
                pass                # the object is gone, with its listeners
            self.counts["listeners_removed"] += 1
            what = "listener removed"
        elif prop in self.polled:
            del self.polled[prop]
            what = "polling stopped"
        else:
            return
        if not quiet:
            self._say(f"{what} {prop.address} ({prop.where}): {why}")
        self.server.set_fresh(prop.address, False)

    def _removed(self, prop):
        """A property that leaves the model with its object."""
        self._stop(prop, "removed from Live", quiet=True)

    def _report(self, prop, writer=None):
        self.counts["reports"] += 1
        try:
            values = prop.get()
        except Exception:
            return
        self.server.from_live(prop.address, values, prop.applied, writer)

    def _poll(self):
        if not self.polled:
            self._poll_iter = None
            return
        now = time.perf_counter()
        if self._poll_iter is None:
            self._poll_iter, self._poll_started = iter(list(self.polled)), now
        deadline = now + POLL_BUDGET
        n = 0
        for prop in self._poll_iter:
            last = self.polled.get(prop, self)
            if last is self:
                continue            # no longer polled
            try:
                value = prop.read()
            except Exception:
                continue
            if value != last or type(value) is not type(last):
                self.polled[prop] = value
                self._report(prop)
            n += 1
            if n % 64 == 0 and time.perf_counter() >= deadline:
                return
        self._poll_iter = None
        self.poll_cycles.append(time.perf_counter() - self._poll_started)

    # -- writing and reading ---------------------------------------------------

    def _write(self, address, values, number, writer, arrived, forwarded):
        dequeued = time.perf_counter()
        func = self.model.funcs.get(address)
        if func is not None:
            try:
                func.call(values)
                self.counts["calls"] += 1
                if self.trace:
                    self.log(f"call {func.where} {_fmt(values)} from {writer}")
            except Exception as e:
                self.counts["failed"] += 1
                self.log(f"call {address} {_fmt(values)} failed: {e!r}")
            return
        prop = self.model.props.get(address)
        if prop is None:
            return
        prop.applied = number           # before set(): a listener reports this write
        try:
            prop.set(values)
        except Exception as e:
            self.counts["failed"] += 1
            self.log(f"write {address} {_fmt(values)} failed: {e!r}")
        applied = time.perf_counter()
        self.counts["writes"] += 1
        self.latencies.append((arrived, forwarded, dequeued, applied))
        if self.trace:
            try:
                now = _fmt(prop.get())
            except Exception as e:
                now = repr(e)
            self.log(f"write {address} {_fmt(values)} from {writer}: {prop.where} = {now}")
        self._report(prop, writer)

    def _read(self):
        deadline = time.perf_counter() + READ_BUDGET
        while self._reading and time.perf_counter() < deadline:
            job = self._reading[0]
            addresses, position, values, ticket, started, ticks, generation, numbers = job
            if ticket.abandoned:
                self._reading.popleft()
                self.counts["reads_abandoned"] += 1
                continue
            job[5] += 1
            while position < len(addresses):
                address = self.model.translate(addresses[position], generation)
                prop = self.model.props.get(address) if address is not None else None
                value = None
                if prop is not None:
                    try:
                        value = prop.read()
                        if prop.applied:
                            numbers[position] = prop.applied
                    except Exception:
                        pass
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
