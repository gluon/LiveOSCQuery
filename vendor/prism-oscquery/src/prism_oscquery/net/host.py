# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""What the server and the client share: one thread, one asyncio loop, a tick.

The core (Server, Session) is not thread safe and needs a regular tick, as
TouchDesigner gives it with its frames. Here a thread of its own owns it and
calls _step() RATE times per second; 10 ticks of the core's crossing window are
167 ms at the default 60. A tick that comes late is not caught up. Everything
the public API asks from another thread goes through a queue drained in the
tick, and callbacks run on that thread.
"""

from __future__ import annotations

import asyncio
import collections
import concurrent.futures
import importlib.util
import logging
import queue
import threading
import time

RATE = 60.0
MAX_QUEUED = 65536          # frames waiting for one WebSocket peer; past it, the peer is closed
CLOSE_WAIT = 5.0            # seconds close() waits for the thread
CLOSE_FLUSH = 0.25          # seconds a writer told to close keeps sending its queue; the rest is dropped
PING = object()             # queued in the place of a frame
log = logging.getLogger("prism_oscquery")


def zeroconf_installed() -> bool:
    return importlib.util.find_spec("zeroconf") is not None


def flat(values) -> tuple:
    """set("/a", 1.0), set("/a", 1.0, 2.0) and set("/a", (1.0, 2.0))."""
    if len(values) == 1 and isinstance(values[0], (tuple, list)):
        return tuple(values[0])
    return tuple(values)


class Outgoing:
    """The frames for one WebSocket peer, in order, written by a task of their
    own so that a tick never waits for a peer. Past `limit` frames waiting
    (MAX_QUEUED unless given; None: no limit) the peer is closed: a server
    does not keep encoding for a client that does not read.

    websockets' send() waits only when the socket's buffer is full, which a
    peer on this machine almost never makes it: the writer sends its queue
    whole, and the loop runs once it is empty. It does not let the loop run
    in between: on a machine whose cores are busy, each time this thread
    gives up the GIL it may wait long to get it back, and a writer that let
    the loop run every 64 frames (0.5.2) sent half as fast in TouchDesigner.
    Told to close, by close() or by `stopping()` (the host's close(), read
    from the writer itself, which the loop may not reach while the queue
    goes), it sends what is queued for CLOSE_FLUSH seconds at most, drops the
    rest (counted in `dropped`) and lets the loop run."""

    def __init__(self, ws, on_pong, limit=..., stopping=None):
        self.ws, self.on_pong, self.limit = ws, on_pong, limit
        self.stopping = stopping or (lambda: False)
        self.items = collections.deque()
        self.wake = asyncio.Event()
        self.overflowed = self.closing = False
        self.dropped = 0
        self._pings = 0

    def put(self, item) -> None:
        limit = MAX_QUEUED if self.limit is ... else self.limit
        if limit is not None and len(self.items) >= limit:
            self.overflowed = True
        else:
            self.items.append(item)
        self.wake.set()

    def close(self) -> None:
        self.closing = True
        self.wake.set()

    async def run(self) -> None:
        try:
            while True:
                await self.wake.wait()
                self.wake.clear()
                until = None
                while self.items and not self.overflowed:
                    if self.closing or self.stopping():
                        until = until or time.monotonic() + CLOSE_FLUSH
                        if time.monotonic() >= until:
                            self.dropped += len(self.items)
                            log.info("WebSocket closing: %d frames not sent", len(self.items))
                            self.items.clear()
                            break
                    item = self.items.popleft()
                    if item is PING:
                        await self._ping()
                    else:
                        await self.ws.send(item)
                if self.overflowed or self.closing:
                    await self.ws.close()
                    return
        except Exception:           # the peer went: its reader reports it
            return

    async def _ping(self) -> None:
        self._pings += 1            # websockets refuses two pings with the same data
        waiter = await self.ws.ping(b"oscquery%d" % self._pings)
        waiter.add_done_callback(self._ponged)

    def _ponged(self, waiter) -> None:
        if not waiter.cancelled() and waiter.exception() is None:
            self.on_pong()


class Host:
    def __init__(self, rate: float = RATE):
        if rate <= 0:
            raise ValueError("rate must be above 0")
        self.rate = float(rate)
        self.inbox = queue.SimpleQueue()    # filled by the mDNS threads
        self._ops = queue.SimpleQueue()     # what other threads ask of the owner
        self._thread: threading.Thread | None = None
        self._closing = False
        self._stop = threading.Event()      # close() asked: read by the writers (Outgoing.stopping), which hold no host
        self._change = []                   # (address or None, callback)
        self._tasks = set()

    # -- public ----------------------------------------------------------------

    def start(self):
        """Open the sockets; raises what prevents it. Returns the object."""
        if self._thread is not None:
            raise RuntimeError("already started")
        ready = concurrent.futures.Future()
        self._closing = False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(ready,), daemon=True,
                                        name=f"oscquery {type(self).__name__}")
        self._thread.start()
        try:
            ready.result()
        except BaseException:
            self._thread.join(CLOSE_WAIT)
            self._thread = None
            raise
        return self

    def close(self) -> None:
        """Stop, close the sockets, withdraw the announcement. No callback runs
        once it has returned, unless it is called from one."""
        thread, self._closing = self._thread, True
        self._stop.set()
        if thread is None or thread is threading.current_thread():
            return
        thread.join(CLOSE_WAIT)
        self._thread = None

    def on_change(self, address, callback=None) -> None:
        """callback(address, values), for values that came from the other side;
        values is a tuple, empty for a pulse. on_change(callback) is called for
        every address, on_change(address, callback) for that one. It runs on
        the thread of this object: it should not wait."""
        if callback is None:
            address, callback = None, address
        self._change.append((address, callback))

    @property
    def owner(self) -> threading.Thread | None:
        """The thread that owns the core."""
        return self._thread

    def __enter__(self):
        return self.start() if self._thread is None else self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- the thread ------------------------------------------------------------

    def _run(self, ready) -> None:
        try:
            asyncio.run(self._main(ready))
        except BaseException as e:
            if not ready.done():
                ready.set_exception(e)
        finally:
            self._forget()

    def _forget(self) -> None:
        """What other threads asked and the loop, ended, will not do: dropped.
        A request (listen() and the others) holds the object; left in the
        queue, it would hold it until a full collection."""
        while True:
            try:
                self._ops.get_nowait()
            except queue.Empty:
                return

    async def _main(self, ready) -> None:
        self._loop = asyncio.get_running_loop()
        try:
            await self._open()
            self._drain()
            ready.set_result(None)
            period, next_at = 1.0 / self.rate, time.monotonic()
            while not self._closing:
                try:
                    self._step(time.monotonic())
                except Exception:
                    log.exception("tick failed")
                next_at = max(next_at + period, time.monotonic())
                await asyncio.sleep(next_at - time.monotonic())
        finally:
            await self._shutdown()

    def _drain(self) -> None:
        while True:
            try:
                op = self._ops.get_nowait()
            except queue.Empty:
                return
            try:
                op()
            except Exception:
                log.exception("request failed")

    def _ask(self, op):
        """The result of op() on the owner's thread, or at once if none runs."""
        if self._thread is None or self._thread is threading.current_thread():
            return op()
        result = concurrent.futures.Future()

        def run():
            try:
                result.set_result(op())
            except Exception as e:
                result.set_exception(e)
        self._ops.put(run)
        return result.result(CLOSE_WAIT)

    def _spawn(self, coroutine) -> asyncio.Task:
        task = self._loop.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _emit(self, callback, *args) -> None:
        try:
            callback(*args)
        except Exception:
            log.exception("callback failed")

    def _changed(self, address, values) -> None:
        for wanted, callback in list(self._change):
            if wanted is None or wanted == address:
                self._emit(callback, address, values)

    async def _open(self) -> None:
        raise NotImplementedError

    async def _shutdown(self) -> None:
        raise NotImplementedError

    def _step(self, now: float) -> None:
        raise NotImplementedError
