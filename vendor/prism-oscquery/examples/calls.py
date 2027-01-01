# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A function that is listened to: a bowl that two players strike. Each sees the
strikes of the other, and those of the host, not its own.

    python calls.py
    python calls.py --http-port 7110 --osc-port 7111

The host judges the strikes: one harder than 1 is refused, and nobody sees it.
"""

import argparse
import time

from prism_oscquery.net import OscQueryClient, OscQueryServer


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--http-port", type=int, default=0, help="HTTP and WebSocket; 0 takes a free port")
    parser.add_argument("--osc-port", type=int, default=0, help="OSC over UDP; 0 takes a free port")
    args = parser.parse_args()

    server = OscQueryServer("bowl", http_port=args.http_port, osc_port=args.osc_port, listen="localhost",
                            announce=False)
    server.add_call("/bol/strike", "fff", "x, y, velocity", listen=True)

    def strike(call):
        x, y, velocity = call.args          # the server does not check them: a real host would
        if velocity > 1.0:
            server.refuse_call(call)
        elif server.accept_call(call):      # accept first, apply then
            print(f"the bowl sounds: {velocity:g} at {x:g} {y:g}", flush=True)

    server.on_call(strike, judge=True)
    with server:
        players = []
        for name in ("ana", "bo"):
            player = OscQueryClient(host="127.0.0.1", port=server.http_port, name=name)
            player.on_call(lambda call, name=name: print(f"{name} sees a strike: {call.args[2]:g}", flush=True))
            players.append(player.start())
            player.wait_connected(5)
        while server.listeners("/bol/strike") < 2:
            time.sleep(0.01)
        ana, bo = players
        ana.call("/bol/strike", 0.25, 0.5, 0.5)
        ana.call("/bol/strike", 0.25, 0.5, 0.5)     # the same strike again: a second one
        bo.call("/bol/strike", 0.5, 0.5, 2.0)       # too hard
        time.sleep(0.2)
        server.call("/bol/strike", 0.5, 0.5, 0.75)  # the host strikes: both see it
        time.sleep(0.2)
        print(f"strikes refused: {server.calls_refused}", flush=True)
        for player in players:
            player.close()


if __name__ == "__main__":
    main()
