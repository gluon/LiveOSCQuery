# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Who follows an OSCQuery device, and what each one listens to: its ?PEERS.

    python peers.py --host 127.0.0.1 --port 7110

Plain HTTP, with urllib and json only: it asks ?HOST_INFO first, then ?PEERS
of a device that declares PEERS in its EXTENSIONS. Exit code 1 when the device
does not declare it.
"""

import argparse
import json
import sys
import urllib.request


def get(host, port, query, timeout):
    with urllib.request.urlopen(f"http://{host}:{port}/?{query}", timeout=timeout) as answer:
        return json.loads(answer.read())


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7110, help="the HTTP port of the device")
    parser.add_argument("--timeout", type=float, default=3.0, help="seconds to wait for each answer")
    args = parser.parse_args()

    info = get(args.host, args.port, "HOST_INFO", args.timeout)
    name = info.get("NAME") or f"{args.host}:{args.port}"
    if not info.get("EXTENSIONS", {}).get("PEERS"):
        print(f"{name} does not declare PEERS in its EXTENSIONS", file=sys.stderr)
        return 1
    peers = get(args.host, args.port, "PEERS", args.timeout)
    clients, senders = peers.get("CLIENTS", []), peers.get("SENDERS", [])
    print(f"{name}: {plural(len(clients), 'client')}, {plural(len(senders), 'other UDP sender')}")
    for client in clients:
        who = client.get("NAME", "(no name)")
        where = f"{client['IP']}:{client['PORT']}" if "IP" in client and "PORT" in client else "address unknown"
        listen = client.get("LISTEN", [])
        line = f"  {who}, {where}, listens to {len(listen)}: {', '.join(listen) or 'nothing'}"
        if "OSC_PORT" in client or "SENDER_PORT" in client:
            line += f"; UDP: receives on {client.get('OSC_PORT', '?')}, sends from {client.get('SENDER_PORT', '?')}"
        print(line + f"; {plural(client.get('PACKETS', 0), 'packet')} received")
    for sender in senders:
        line = f"  UDP from {sender['IP']}:{sender['PORT']}, {plural(sender.get('PACKETS', 0), 'packet')}"
        if "LAST_MS" in sender:
            line += f", the last {sender['LAST_MS']} ms ago"
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
