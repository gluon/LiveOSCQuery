# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Follow an OSCQuery device: print what changes, and write one parameter.

    python client.py --host 127.0.0.1 --port 7110
    python client.py --device python_synth        (needs prism-oscquery[mdns])
"""

import argparse
import time

from prism_oscquery.net import OscQueryClient


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--device", help="name of the device, found over mDNS")
    parser.add_argument("--interface", default="", help="where to look for it: empty for every interface, "
                        "localhost, an interface or one of its addresses")
    parser.add_argument("--name", default="python_client", help="the name the device shows for this client")
    parser.add_argument("--write", default="/synth/cutoff", help="the address written once per second")
    parser.add_argument("--seconds", type=float, default=0.0, help="stop after this time; 0 runs until Ctrl-C")
    args = parser.parse_args()

    client = OscQueryClient(host=args.host, port=args.port, device=args.device, name=args.name, interface=args.interface)
    client.on_status(lambda state, message: print(f"{state}: {message}", flush=True))
    client.on_change(lambda address, values: print(f"from the device: {address} {values}", flush=True))

    with client:
        if not client.wait_connected(10):
            print("no device yet: still trying", flush=True)
        for address, spec in sorted(client.parameters.items()):
            print(f"{address} {spec.style} {client.get(address)}", flush=True)
        start, value = time.monotonic(), 200.0
        try:
            while not args.seconds or time.monotonic() - start < args.seconds:
                if client.state == "connected":
                    value = value * 1.5 if value < 15000.0 else 200.0
                    client.set(args.write, value)
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
