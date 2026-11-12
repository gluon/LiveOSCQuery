# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Is a port free, before a DAT opens it.

The Web Server DAT and the UDP In DAT share their port with any socket
that allows it: two Web Server DATs on one port both listen without an
error, and the first one answers every request. A probe that binds the
port without SO_REUSEPORT fails as soon as anything else holds it. The TCP
probe sets SO_REUSEADDR so that connections of a server just stopped,
waiting in TIME_WAIT, do not count as a holder. Both the wildcard address
and 127.0.0.1 are tried: a socket bound to one of them alone is found by
the other.
"""

import socket


def taken(port, kind):
    """None if `port` is free for `kind` ("tcp" or "udp"), else why not."""
    for host in ("", "127.0.0.1"):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM if kind == "tcp" else socket.SOCK_DGRAM)
        try:
            if kind == "tcp":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, int(port)))
        except OSError as e:
            return f"{kind.upper()} port {port} is taken ({e.strerror or e})"
        finally:
            s.close()
    return None
