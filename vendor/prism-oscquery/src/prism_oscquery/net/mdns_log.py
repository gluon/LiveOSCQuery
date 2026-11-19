# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""One line instead of a traceback when python-zeroconf cannot send because
an address or a network of this machine went away.

When Wi-Fi goes off, the socket zeroconf bound to the address of that
interface can no longer send (Errno 49 on macOS, "Can't assign requested
address"). asyncio hands the error to zeroconf, which logs it on its logger
`zeroconf` at WARNING with the whole traceback, once per socket. Nothing is
wrong: the announcement follows the interfaces (announce.py) and is made
again on the addresses that remain.

The filter, on the logger `zeroconf`, rewrites only those records: an
OSError whose errno says an address or a network is gone. The record keeps
its level and its message and loses its traceback; one line says what
happened. Any other error, of zeroconf or not, is logged as zeroconf logs it.
"""

import errno
import logging

GONE = frozenset(e for e in (getattr(errno, name, None) for name in (
    "EADDRNOTAVAIL", "ENETDOWN", "ENETUNREACH", "EHOSTUNREACH")) if e is not None)
LOGGER = "zeroconf"


class GoneAddressFilter(logging.Filter):
    """An address or a network gone: one line, no traceback."""

    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info[1] if isinstance(record.exc_info, tuple) else None
        if isinstance(exc, OSError) and exc.errno in GONE:
            message = record.getMessage()
            record.msg = "%s (an address of this machine went away; announced again on those that remain)"
            record.args = (message,)
            record.exc_info, record.exc_text = None, None
        return True


def quiet_gone_addresses() -> None:
    """Install the filter on the logger `zeroconf`, once per process."""
    logger = logging.getLogger(LOGGER)
    if not any(isinstance(f, GoneAddressFilter) for f in logger.filters):
        logger.addFilter(GoneAddressFilter())
