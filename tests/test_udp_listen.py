# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""LISTEN over UDP (docs/decisions.md, 2026-12-24): /oscquery/listen (address,
port) on the OSC port subscribes the sender's IP address and that port to an
address; the value held goes at once, then each change, until the
subscription is ignored or not renewed for 60 s. A destination is a client of
the core, as a WebSocket client is: one Live listener whoever listens.

The device is app/server.py's LiveServer with Live's side on tests/test_schema.py's
fake set; the socket it sends from is a recorder, so that what leaves it is
read datagram by datagram. tests/test_fake_live.py does the same over real
sockets against tools/fake_live.py.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_schema as fake  # noqa: E402

from prism_oscquery.net.host import log  # noqa: E402
from prism_oscquery.osc import decode_packet, encode_bundle, encode_message  # noqa: E402

import app.server as server_module  # noqa: E402

VOLUME = "/live/tracks/0/mixer_device/volume/value"
NAME = "/live/tracks/0/name"
ME = ("198.51.100.7", 5000)         # the sender
THERE = ("198.51.100.7", 9000)      # where it asks the values to go


class Recorder:
    """The socket the values leave from: every datagram sent, with its destination."""

    def __init__(self):
        self.sent = []

    def sendto(self, data, address):
        self.sent.append((data, address))

    def close(self):
        pass


class Clock:
    """The server module's clock: the set's own time, so that expiries follow it."""

    def __init__(self, owner):
        self.owner = owner

    def monotonic(self):
        return self.owner.now

    def perf_counter(self):
        import time
        return time.perf_counter()


class Udp(fake.Set):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.server._udp_from = self.udp = Recorder()
        self.server._spawn = self._spawn
        self.spawned = []
        self.clock = mock.patch.object(server_module, "time", Clock(self))
        self.clock.start()

    def stop(self):
        self.clock.stop()

    def _spawn(self, coroutine):
        """No loop runs here: a reading of Live's values is run by settle()."""
        self.spawned.append(coroutine)

    def datagram(self, data, peer=ME):
        self.server._datagram(data, peer)
        self.settle()

    def subscribe(self, address, port=THERE[1], peer=ME, command="/oscquery/listen"):
        self.datagram(encode_message(command, [address, port]), peer)

    def settle(self):
        import asyncio
        for _ in range(3):
            super().settle()
            while self.spawned:
                coroutine = self.spawned.pop(0)
                loop = asyncio.new_event_loop()
                try:
                    task = loop.create_task(coroutine)
                    for _ in range(200):
                        loop.run_until_complete(asyncio.sleep(0))
                        self.live.tick()
                        if task.done():
                            break
                finally:
                    loop.close()
            super().settle()

    def at(self, seconds):
        """Time passes for the server: its clock and the core's."""
        self.now += seconds
        self.server._step(self.now)
        self.live.tick()
        self.server._step(self.now)

    def got(self, to=THERE):
        """(address, args) of every message sent to `to`, taken."""
        got = [(m.address, tuple(m.args)) for data, where in self.udp.sent if where == to
               for m in decode_packet(data)]
        self.udp.sent = [(d, w) for d, w in self.udp.sent if w != to]
        return got

    def heard(self, obj, name="value"):
        return len(obj.heard.get(name, ()))


class Subscribe(unittest.TestCase):
    def setUp(self):
        self.s = Udp()
        self.addCleanup(self.s.stop)
        self.volume = self.s.song.tracks[0].mixer_device.volume

    def test_the_value_held_goes_at_once_then_each_change(self):
        self.s.subscribe(VOLUME)
        got = self.s.got()
        self.assertEqual([a for a, _ in got], [VOLUME])
        self.assertAlmostEqual(got[0][1][0], 0.85, places=5)
        self.volume.value = 0.5
        self.s.settle()
        self.assertEqual(self.s.got(), [(VOLUME, (0.5,))])
        self.assertEqual(self.s.got(ME), [], "to the port asked, never to the one it sent from")

    def test_without_a_port_the_values_go_back_to_the_sender(self):
        self.s.datagram(encode_message("/oscquery/listen", [VOLUME]))
        self.assertEqual([a for a, _ in self.s.got(ME)], [VOLUME])

    def test_one_live_listener_whoever_listens(self):
        self.s.connect("ws")
        fake.Set.listen(self.s, "ws", VOLUME)             # a WebSocket client
        self.s.subscribe(VOLUME)
        self.s.subscribe(VOLUME, port=9001)
        self.assertEqual(self.s.heard(self.volume), 1)
        self.s.got()
        self.volume.value = 0.25
        self.s.settle()
        self.assertEqual(fake.values_of(self.s.take("ws"), VOLUME), [0.25])
        self.assertEqual(self.s.got(), [(VOLUME, (0.25,))])
        self.assertEqual(self.s.got(("198.51.100.7", 9001))[-1], (VOLUME, (0.25,)))
        fake.Set.listen(self.s, "ws", VOLUME, command="IGNORE")
        self.assertEqual(self.s.heard(self.volume), 1, "the UDP destinations still listen")

    def test_ignore_removes_the_live_listener(self):
        self.s.subscribe(VOLUME)
        self.assertEqual(self.s.heard(self.volume), 1)
        self.s.subscribe(VOLUME, command="/oscquery/ignore")
        self.assertEqual(self.s.heard(self.volume), 0)
        self.assertEqual(self.s.server._udp_subs, {})
        self.assertNotIn("udp:198.51.100.7:9000", self.s.server.core.clients)
        self.s.got()
        self.volume.value = 0.4
        self.s.settle()
        self.assertEqual(self.s.got(), [])

    def test_a_subscription_not_renewed_expires(self):
        self.s.subscribe(VOLUME)
        self.s.at(50)
        self.s.subscribe(VOLUME)                        # the same message renews it
        self.s.at(30)
        self.assertEqual(self.s.heard(self.volume), 1, "renewed 30 s ago")
        with self.assertLogs(log, "INFO") as said:
            self.s.at(31)
        self.assertEqual(self.s.heard(self.volume), 0, "61 s without renewal")
        self.assertIn("1 address(es) not renewed in 60 s", "\n".join(said.output))
        self.assertEqual(self.s.server._udp_subs, {})

    def test_a_destination_answers_no_ping_and_is_not_dropped(self):
        self.s.subscribe(VOLUME)
        for _ in range(5):
            self.s.at(10)
        self.assertIn("udp:198.51.100.7:9000", self.s.server.core.clients)
        self.assertEqual(self.s.heard(self.volume), 1)

    def test_its_own_writes_come_back_to_it(self):
        """A UDP write has no client: the core does not know it is the
        subscriber's, and sends it the value Live holds after it."""
        self.s.subscribe(VOLUME)
        self.s.got()
        self.s.datagram(encode_message(VOLUME, [0.3], "f"), peer=THERE)
        self.assertEqual(len(self.s.got()), 1)
        self.assertAlmostEqual(self.volume.value, 0.3, places=6)

    def test_a_schema_address_is_listened_to_as_well(self):
        self.s.subscribe("/tracks/1/volume")
        got = self.s.got()
        self.assertEqual(got[0][0], "/tracks/1/volume")
        self.assertAlmostEqual(got[0][1][0], 0.0, places=4)
        self.volume.value = 0.75
        self.s.settle()
        self.assertAlmostEqual(self.s.got()[0][1][0], -4.0, places=3)

    def test_commands_in_a_bundle_with_values(self):
        data = encode_bundle([encode_message("/oscquery/listen", [VOLUME, 9000]),
                              encode_message("/live/tempo", [140.0], "f")])
        self.s.datagram(data)
        self.assertEqual(self.s.song.tempo, 140.0)
        self.assertEqual([a for a, _ in self.s.got()], [VOLUME])


class Refused(unittest.TestCase):
    def setUp(self):
        self.s = Udp()
        self.addCleanup(self.s.stop)

    def said(self, *args, **kw):
        with self.assertLogs(log, "WARNING") as said:
            self.s.subscribe(*args, **kw)
        return "\n".join(said.output)

    def test_an_address_with_no_value(self):
        self.assertIn("no value at this address", self.said("/live/tracks/0"))
        self.assertIn("no value at this address", self.said("/live/nothing/here"))
        self.assertEqual(self.s.server._udp_subs, {})

    def test_a_bad_port(self):
        with self.assertLogs(log, "WARNING") as said:
            self.s.datagram(encode_message("/oscquery/listen", [VOLUME, "9000"]))
        self.assertIn("takes an address and a port", said.output[0])

    def test_an_unknown_command(self):
        with self.assertLogs(log, "WARNING") as said:
            self.s.datagram(encode_message("/oscquery/subscribe", [VOLUME]))
        self.assertIn("/oscquery/listen and /oscquery/ignore are the commands", said.output[0])

    def test_destinations_are_bounded(self):
        with mock.patch.object(server_module, "UDP_DESTINATIONS", 3):
            for port in (9000, 9001, 9002):
                self.s.subscribe(VOLUME, port=port)
            self.assertIn("3 destinations already listen over UDP", self.said(VOLUME, port=9003))
            self.s.subscribe(NAME, port=9000)       # a destination subscribed adds an address
        self.assertEqual(len(self.s.server._udp_subs), 3)
        self.assertEqual(self.s.server._udp_subs[THERE].keys(), {VOLUME, NAME})

    def test_subscriptions_are_bounded(self):
        with mock.patch.object(server_module, "UDP_SUBSCRIPTIONS", 2):
            self.s.subscribe(VOLUME)
            self.s.subscribe(NAME)
            self.assertIn("2 addresses already listened to over UDP", self.said("/live/tempo"))
            self.s.subscribe(VOLUME)                # a renewal is no new subscription
        self.assertEqual(self.s.server._udp_subs[THERE].keys(), {VOLUME, NAME})

    def test_network_this_machine(self):
        self.s.server.listen = "localhost"
        self.assertIn('network is "this machine"', self.said(VOLUME))
        self.s.subscribe(VOLUME, peer=("127.0.0.1", 5000))
        self.assertEqual(list(self.s.server._udp_subs), [("127.0.0.1", 9000)])


class Tree(unittest.TestCase):
    """The subscription follows its object, as a WebSocket client's LISTEN does."""

    def setUp(self):
        self.s = Udp()
        self.addCleanup(self.s.stop)
        self.s.subscribe(VOLUME)
        self.s.got()

    def test_a_moved_object_is_sent_at_its_new_address(self):
        song = self.s.song
        song.tracks = [fake.track(song, "New")] + song.tracks
        self.s.settle()
        moved = "/live/tracks/1/mixer_device/volume/value"
        self.assertEqual(list(self.s.server._udp_subs[THERE]), [moved])
        song.tracks[1].mixer_device.volume.value = 0.6
        self.s.settle()
        got = self.s.got()
        self.assertEqual([a for a, _ in got], [moved])
        self.assertAlmostEqual(got[0][1][0], 0.6, places=6)

    def test_a_removed_object_ends_the_subscription(self):
        song = self.s.song
        volume = song.tracks[0].mixer_device.volume
        song.tracks = song.tracks[1:]
        self.s.settle()
        self.assertEqual(self.s.server._udp_subs, {})
        self.assertEqual(self.s.heard(volume), 0)
        self.assertNotIn("udp:198.51.100.7:9000", self.s.server.core.clients)


class Datagrams(unittest.TestCase):
    def setUp(self):
        self.s = Udp()
        self.addCleanup(self.s.stop)

    def test_values_of_one_tick_are_one_plain_message_each(self):
        track = self.s.song.tracks[0]
        names = ("name", "mute", "solo", "arm")
        for name in names:
            self.s.subscribe(f"/live/tracks/0/{name}")
        self.s.udp.sent = []
        track.name = "x" * 300
        track.mute = True
        track.solo = True
        track.arm = True
        self.s.settle()
        sent = [bytes(d) for d, where in self.s.udp.sent if where == THERE]
        self.assertEqual(len(sent), 4)
        self.assertTrue(all(d.startswith(b"/live/tracks/0/") for d in sent), "no bundle")
        self.assertEqual({a for a, _ in self.s.got()}, {f"/live/tracks/0/{n}" for n in names})

    def test_a_send_that_reports_an_earlier_one_is_done_again(self):
        """Windows: the refusal of a closed port comes back at the next send,
        whoever it is for; several clients closed, several refusals."""
        self.s.subscribe(NAME)
        self.s.got()
        sendto, calls = self.s.udp.sendto, []

        def failing(data, address):
            calls.append(address)
            if len(calls) <= 5:
                raise ConnectionResetError(10054, "an earlier send was refused")
            sendto(data, address)
        self.s.udp.sendto = failing
        self.s.song.tracks[0].name = "kept"
        self.s.settle()
        self.assertEqual(self.s.got(), [(NAME, ("kept",))])

    def test_a_value_larger_than_a_datagram_is_not_sent_and_said(self):
        self.s.subscribe(NAME)
        self.s.got()
        with self.assertLogs(log, "WARNING") as said:
            self.s.song.tracks[0].name = "x" * 10000
            self.s.settle()
        self.assertEqual(self.s.got(), [])
        self.assertIn(f"UDP value of {NAME} to 198.51.100.7:9000 not sent", said.output[0])
        self.assertIn("read it over HTTP", said.output[0])
        self.s.song.tracks[0].name = "short"
        self.s.settle()
        self.assertEqual(self.s.got(), [(NAME, ("short",))])


class Declared(unittest.TestCase):
    def test_host_info_declares_the_extension(self):
        s = Udp()
        self.addCleanup(s.stop)
        self.assertTrue(s.server.core.host_info()["EXTENSIONS"]["UDP_LISTEN"])
        s.server.core.proposal_only = True
        self.assertNotIn("UDP_LISTEN", s.server.core.host_info()["EXTENSIONS"])

    def test_the_client_names(self):
        self.assertEqual(server_module.udp_client("192.0.2.1", 9000), "udp:192.0.2.1:9000")
        self.assertEqual(server_module.udp_client("::1", 9000), "udp:[::1]:9000")

    def test_ports(self):
        self.assertEqual(server_module._port(9000), 9000)
        self.assertEqual(server_module._port(9000.0), 9000)
        for bad in (0, 65536, 9000.5, True, "9000", None):
            self.assertIsNone(server_module._port(bad))


if __name__ == "__main__":
    unittest.main()
