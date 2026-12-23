# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A burst of values over UDP while the server's thread is held: a preset
recalled in LiveOSCQuery, 4,835 values, of which about 600 were lost in the
receive buffer the system gives by default (2026-12-21)."""

import socket
import subprocess
import sys
import threading
import time

import pytest

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryServer       # noqa: E402
from prism_oscquery.net import server as net_server  # noqa: E402
from prism_oscquery.osc import encode_message       # noqa: E402

PRESET = 4835
ROOM = 8 << 20      # bytes: what the test asks of the system, whatever the server asks


def given_to(size=None):
    """The receive buffer this system gives a plain socket that asks for `size`, read back; its default with None."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        if size:
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, size)
            except OSError:
                return None         # refused, not reduced
        return s.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)


def ceiling():
    """The largest receive buffer this system gives, as it says it: None where it says nothing (Windows,
    a container that does not see net.core)."""
    try:
        if sys.platform == "darwin":
            return int(subprocess.run(["sysctl", "-n", "kern.ipc.maxsockbuf"], capture_output=True, check=True).stdout)
        if sys.platform == "linux":
            with open("/proc/sys/net/core/rmem_max") as f:
                return int(f.read())
    except OSError:
        pass
    return None


def kept(datagrams, size=None):
    """How many of `datagrams` a plain socket that reads nothing keeps, with a buffer of `size` asked."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as r, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        if size:
            r.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, size)
        r.bind(("127.0.0.1", 0))
        for data in datagrams:
            s.sendto(data, r.getsockname())
        r.settimeout(0.5)
        n = 0
        try:
            while True:
                r.recv(65536)
                n += 1
        except TimeoutError:
            return n


def test_a_preset_recalled_while_the_server_is_busy_arrives_whole():
    """The whole preset where the system gives the room; elsewhere (Linux as installed), as many values as a
    plain socket keeps with the same request, which is still more than it keeps without."""
    addresses = [f"/live/tracks/{i // 100:02d}/devices/1/parameters/{i % 100:02d}/value" for i in range(PRESET)]
    datagrams = [encode_message(a, (0.5,)) for a in addresses]
    default, room = kept(datagrams), kept(datagrams, ROOM)
    burst = PRESET if room == PRESET else room * 9 // 10
    print(f"{sys.platform}: of {PRESET} values, {default} kept with the default buffer, {room} with {ROOM} asked; "
          f"{burst} sent to the server")
    assert burst > default
    addresses = addresses[:burst]
    server = OscQueryServer("burst", http_port=0, osc_port=0, listen="localhost", announce=False)
    with server.batch():
        for address in addresses:
            server.add_float(address, 0.0)
    server.start()
    held, release = threading.Event(), threading.Event()
    try:
        server._ops.put(lambda: (held.set(), release.wait(20)))     # the host's work, on the server's thread
        assert held.wait(10)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            for address in addresses:
                s.sendto(encode_message(address, (0.5,)), ("127.0.0.1", server.osc_port))
        release.set()
        arrived, before, end = 0, -1, time.monotonic() + 20
        while arrived < burst and arrived != before and time.monotonic() < end:
            before = arrived
            time.sleep(1.0)
            arrived = sum(server.get(a) == (0.5,) for a in addresses)
        assert arrived == burst, f"{burst - arrived} values of {burst} lost"
    finally:
        release.set()
        server.close()


def asked(size, caplog):
    """A server that asks for `size`: its attribute, what getsockopt says of its own socket, its line in the log."""
    caplog.clear()
    options = {} if size is None else {"udp_receive_buffer": size}
    server = OscQueryServer("buffer", http_port=0, osc_port=0, listen="localhost", announce=False, **options)
    server.start()
    try:
        real = server._udp.get_extra_info("socket").getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        lines = [r.getMessage() for r in caplog.records if "receive buffer" in r.getMessage()]
        return server.udp_receive_buffer, real, lines
    finally:
        server.close()


def test_the_buffer_the_system_gives_is_read_back_and_logged_when_it_is_less(caplog):
    """On real sockets: the default asked, then more than the system's ceiling, then the most an int says."""
    caplog.set_level("INFO", logger="prism_oscquery")
    most = ceiling()
    print(f"{sys.platform}: ceiling {most}, default {given_to()}")
    for size in (None, 2 * max(most or 0, ROOM), 2 ** 31 - 1):
        attribute, real, lines = asked(size, caplog)
        wanted = size or ROOM
        print(f"{sys.platform}: asked {wanted}, getsockopt {real}, udp_receive_buffer {attribute}, log {lines}")
        assert attribute == real
        plain = given_to(wanted)
        assert plain is None or real == plain
        room = real // 2 if sys.platform == "linux" else real       # Linux tells twice what it gives
        if room < wanted:
            assert len(lines) == 1 and str(real) in lines[0] and f"{wanted} asked" in lines[0]
        else:
            assert lines == []
        if most is not None:
            assert room <= most
            assert (room < wanted) == (wanted > most)


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux tells twice what it gives")
def test_a_reduction_that_getsockopt_hides_on_linux_is_logged(caplog):
    """Asked between what the system gives and twice that: what getsockopt tells is above what was asked."""
    caplog.set_level("INFO", logger="prism_oscquery")
    size = given_to(2 ** 31 - 1) * 3 // 4
    attribute, real, lines = asked(size, caplog)
    print(f"linux: asked {size}, getsockopt {real}, udp_receive_buffer {attribute}, log {lines}")
    assert attribute == real > size > real // 2
    assert len(lines) == 1 and f"{size} asked" in lines[0]


def test_a_small_buffer_and_the_default_of_the_system_are_kept(caplog):
    caplog.set_level("INFO", logger="prism_oscquery")
    assert asked(0, caplog) == (given_to(), given_to(), [])
    assert asked(65536, caplog) == (given_to(65536), given_to(65536), [])


def test_a_negative_receive_buffer_is_refused():
    with pytest.raises(ValueError, match="udp_receive_buffer"):
        OscQueryServer("buffer", udp_receive_buffer=-1)


class Capped:
    """A socket of a system that refuses more than `most`, as some do with ENOBUFS."""

    def __init__(self, given, most):
        self.given, self.most, self.asked = given, most, []

    def getsockopt(self, *_):
        return self.given

    def setsockopt(self, _level, _option, size):
        self.asked.append(size)
        if size > self.most:
            raise OSError(55, "No buffer space available")
        self.given = size


def test_a_system_that_refuses_the_size_is_asked_less_and_the_log_says_so(caplog, monkeypatch):
    caplog.set_level("INFO", logger="prism_oscquery")
    monkeypatch.setattr(net_server.sys, "platform", "darwin")
    sock = Capped(786896, 3 << 20)
    assert net_server._receive_buffer(sock, 8 << 20) == 2 << 20
    assert sock.asked == [8 << 20, 4 << 20, 2 << 20]
    assert "2097152 bytes, 8388608 asked" in caplog.text


def test_a_system_that_refuses_every_size_keeps_its_own():
    sock = Capped(786896, 0)
    assert net_server._receive_buffer(sock, 8 << 20) == 786896
    assert sock.asked == [8 << 20, 4 << 20, 2 << 20, 1 << 20]


def test_what_linux_tells_is_twice_what_it_gives(caplog, monkeypatch):
    """net.core.rmem_max at 4 MiB: getsockopt says 8 MiB, what was asked, and the socket has half of it."""
    caplog.set_level("INFO", logger="prism_oscquery")
    monkeypatch.setattr(net_server.sys, "platform", "linux")

    class Doubled(Capped):
        def setsockopt(self, _level, _option, size):
            self.given = 2 * min(size, self.most)

    assert net_server._receive_buffer(Doubled(212992, 4 << 20), 8 << 20) == 8 << 20
    assert "8388608 asked" in caplog.text


def test_a_size_beyond_an_int_is_asked_less():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        assert net_server._receive_buffer(sock, 1 << 40) >= given_to()
    finally:
        sock.close()
