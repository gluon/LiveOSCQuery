"""Log records of every thread, written to Live's Log.txt on Live's thread.

The server, zeroconf and websockets log from their own threads, and Live's
log is only written from Live's thread here: a record from another thread
waits in a queue until the next tick. Their loggers stop propagating to
Live's root logger while the app runs.
"""

import logging
import queue
import threading

LEVELS = {"prism_oscquery": logging.INFO, "LiveOSCQuery": logging.INFO,
          "zeroconf": logging.WARNING, "websockets": logging.WARNING, "asyncio": logging.WARNING}


class Bridge(logging.Handler):
    def __init__(self, write):
        super().__init__(logging.DEBUG)
        self.write = write
        self.live_thread = threading.get_ident()
        self.pending = queue.SimpleQueue()
        self.setFormatter(logging.Formatter("%(name)s %(levelname)s: %(message)s"))
        self._saved = {}

    def emit(self, record):
        try:
            message = self.format(record)
        except Exception:
            message = str(record.msg)
        if threading.get_ident() == self.live_thread:
            self.drain()
            self.write(message)
        else:
            self.pending.put(message)

    def drain(self):
        """Write what other threads logged; on Live's thread only."""
        while True:
            try:
                message = self.pending.get_nowait()
            except queue.Empty:
                return
            self.write(message)

    def install(self):
        for name, level in LEVELS.items():
            logger = logging.getLogger(name)
            self._saved[name] = (logger.level, logger.propagate)
            logger.setLevel(level)
            logger.propagate = False
            logger.addHandler(self)
        return self

    def uninstall(self):
        for name, (level, propagate) in self._saved.items():
            logger = logging.getLogger(name)
            logger.removeHandler(self)
            logger.setLevel(level)
            logger.propagate = propagate
        self._saved = {}
