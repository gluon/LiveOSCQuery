# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""LiveServer's UDP socket keeps what a preset recall sends while Live's thread is busy.

On 2026-12-21, a recall of 4,835 values over UDP lost about 600 in Live: the
socket had the system's receive buffer (786,896 bytes on macOS) and the system
dropped what did not fit. prism-oscquery 0.6.4 asks for 8 MiB
(udp_receive_buffer) and tells what the system gave. LiveServer takes the
core's default; this checks it on the real socket.

    .venv/bin/python -m unittest tests.test_udp_buffer
"""

import os
import socket
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_frames  # noqa: E402

from prism_oscquery.net.server import UDP_RECEIVE_BUFFER  # noqa: E402

from app.server import LiveServer  # noqa: E402


def _macos_most():
    """kern.ipc.maxsockbuf, the most a socket buffer may hold on macOS."""
    out = subprocess.run(["sysctl", "-n", "kern.ipc.maxsockbuf"], capture_output=True, text=True, timeout=10)
    return int(out.stdout.strip())


class ReceiveBuffer(unittest.TestCase):
    def setUp(self):
        self.adapter = live_frames.LiveServerAdapter()
        self.adapter.start({})
        self.server = self.adapter.server

    def tearDown(self):
        self.adapter.stop()

    def test_the_server_asks_for_the_core_default(self):
        self.assertEqual(UDP_RECEIVE_BUFFER, 8 << 20)
        self.assertIsInstance(self.server, LiveServer)

    def test_the_attribute_is_what_the_socket_has(self):
        sock = self.server._udp.get_extra_info("socket")
        self.assertEqual(self.server.udp_receive_buffer, sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF))

    @unittest.skipUnless(sys.platform == "darwin", "macOS: kern.ipc.maxsockbuf")
    def test_macos_gives_8_mib_or_its_most(self):
        self.assertEqual(self.server.udp_receive_buffer, min(UDP_RECEIVE_BUFFER, _macos_most()))
        self.assertGreater(self.server.udp_receive_buffer, 786896)


if __name__ == "__main__":
    unittest.main()
