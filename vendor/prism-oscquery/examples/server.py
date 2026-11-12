# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""A small OSCQuery device: five parameters, one of them moving by itself.

    python server.py
    python server.py --name synth --http-port 7110 --osc-port 7111 --seconds 30
"""

import argparse
import math
import time

from prism_oscquery.net import OscQueryServer


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default="python_synth")
    parser.add_argument("--http-port", type=int, default=7110, help="HTTP and WebSocket; 0 takes a free port")
    parser.add_argument("--osc-port", type=int, default=7111, help="OSC over UDP; 0 takes a free port")
    parser.add_argument("--listen", default="", help="empty, localhost, an interface or one of its addresses")
    parser.add_argument("--no-announce", action="store_true", help="do not announce the device over mDNS")
    parser.add_argument("--seconds", type=float, default=0.0, help="stop after this time; 0 runs until Ctrl-C")
    args = parser.parse_args()

    server = OscQueryServer(args.name, http_port=args.http_port, osc_port=args.osc_port, listen=args.listen,
                            announce=not args.no_announce)
    server.add_float("/synth/cutoff", 1000.0, min=20.0, max=20000.0, clip="both", description="Cutoff in Hz")
    server.add_bool("/synth/on", True)
    server.add_menu("/synth/wave", ("sine", "saw", "square"), "saw")
    server.add_pulse("/synth/trigger")
    server.add_float("/synth/lfo", 0.0, min=-1.0, max=1.0, readonly=True, description="Moves by itself")
    server.on_change(lambda address, values: print(f"from a client: {address} {values}", flush=True))

    with server:
        print(f"serving {args.name}: HTTP and WebSocket on {server.http_port}, OSC on {server.osc_port}", flush=True)
        start = time.monotonic()
        try:
            while not args.seconds or time.monotonic() - start < args.seconds:
                server.set("/synth/lfo", math.sin(time.monotonic() - start))
                time.sleep(0.05)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
