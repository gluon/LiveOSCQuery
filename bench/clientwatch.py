# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""What a core client does while it connects, line by line, to a file as it goes.

    watch = Watch(client, path)     # before client.start()
    ...
    watch.summary()                 # the counts and the last lines
    watch.close()

Each line is the time since the Watch was made, a kind, and what happened:
  status     the client's state and its message (fetching, opening, connected,
             waiting and why)
  discovery  every mDNS event the client was given, whatever the name: a
             device announced under another name than the one followed is
             ignored by the client without a word
  http       every HTTP reading: target, seconds, and the bytes or why it failed
  apply      the session taking a reading in (decoding done): purpose, seconds,
             the state after
  log        the core's own lines, from DEBUG up

Written for a client that never connected and said nothing (the load set,
2026-12-18). It works with the clients of prism-oscquery 0.5.3, 0.6.2 and 0.6.3,
which have the same hooks.
"""

from __future__ import annotations

import logging
import threading
import time

LOG_LINES = 2000        # the core's lines kept and written; past them, counted


class _Lines(logging.Handler):
    def __init__(self, watch):
        super().__init__(logging.DEBUG)
        self.watch = watch

    def emit(self, record):
        self.watch.add("log", f"{record.levelname} {record.name}: {record.getMessage()}")


class Watch:
    def __init__(self, client, path=None, client_module=None):
        self.start = time.perf_counter()
        self.lines = []
        self.counts = {}
        self._lock = threading.Lock()
        self._file = open(path, "a", encoding="utf-8") if path else None
        self.client = client
        if client_module is None:
            from prism_oscquery.net import client as client_module
        self._module = client_module
        self._undo = []

        # the core's lines, from DEBUG up
        self._handler = _Lines(self)
        core = logging.getLogger("prism_oscquery")
        self._level = core.level
        core.addHandler(self._handler)
        core.setLevel(logging.DEBUG)

        client.on_status(lambda state, message: self.add("status", f"{state}: {message}"))

        # every mDNS event, before the client keeps only those of its device's name
        inbox = client.inbox
        put = inbox.put

        def put_seen(event, *more, **named):
            self.add("discovery", repr(event))
            return put(event, *more, **named)
        try:
            inbox.put = put_seen
        except AttributeError:          # a SimpleQueue of C: wrapped instead
            client.inbox = _Inbox(inbox, self)

        # every HTTP reading
        fetch_name = "http_fetch" if hasattr(client_module, "http_fetch") else "http_get"
        fetch = getattr(client_module, fetch_name)

        def fetched(host, port, target, timeout, *more, **named):
            t = time.perf_counter()
            self.add("http", f"GET {host}:{port}{target} started, timeout per wait {timeout:g} s")
            try:
                result = fetch(host, port, target, timeout, *more, **named)
            except BaseException as e:
                self.add("http", f"GET {target} raised {type(e).__name__}: {e} after {time.perf_counter() - t:.2f} s")
                raise
            ok, body = result[0], result[1]
            what = f"{len(body)} chars" if ok and isinstance(body, (str, bytes)) else repr(body)[:200]
            self.add("http", f"GET {target} {'ok' if ok else 'FAILED'} in {time.perf_counter() - t:.2f} s: {what}")
            return result
        setattr(client_module, fetch_name, fetched)
        self._undo.append(lambda: setattr(client_module, fetch_name, fetch))

        # the session taking each reading in
        session = client.session
        on_fetch = session.on_fetch

        def applied(purpose, ok, body, now, *more, **named):
            t = time.perf_counter()
            actions = on_fetch(purpose, ok, body, now, *more, **named)
            self.add("apply", f"{purpose} ok={ok} in {time.perf_counter() - t:.2f} s, state {session.state}, "
                              f"{len(actions)} actions: {sorted(set(type(a).__name__ for a in actions))}")
            return actions
        session.on_fetch = applied

    def add(self, kind, text):
        at = time.perf_counter() - self.start
        line = f"{at:9.3f} {kind:9} {text}"
        with self._lock:
            self.counts[kind] = self.counts.get(kind, 0) + 1
            if kind == "log" and self.counts[kind] > LOG_LINES:
                return                  # a line per skipped leaf would slow the client down: counted only
            self.lines.append(line)
            if self._file is not None:
                self._file.write(line + "\n")
                self._file.flush()

    def summary(self, last=200):
        s = self.client.session
        with self._lock:
            return {"state": s.state, "host": s.host, "port": getattr(s, "port", None), "attempt": s.attempt,
                    "step_timeout_s": s.timeout, "counts": dict(self.counts),
                    "statuses": [x for x in self.lines if " status " in x][-40:],
                    "discovery": [x for x in self.lines if " discovery " in x][-40:],
                    "http": [x for x in self.lines if " http " in x][-40:],
                    "apply": [x for x in self.lines if " apply " in x][-40:],
                    "last": self.lines[-last:]}

    def close(self):
        for undo in self._undo:
            undo()
        core = logging.getLogger("prism_oscquery")
        core.removeHandler(self._handler)
        core.setLevel(self._level)
        if self._file is not None:
            self._file.close()
            self._file = None


class _Inbox:
    """A queue that says what is put in it."""

    def __init__(self, inner, watch):
        self._inner, self._watch = inner, watch

    def put(self, event, *more, **named):
        self._watch.add("discovery", repr(event))
        return self._inner.put(event, *more, **named)

    def __getattr__(self, name):
        return getattr(self._inner, name)
