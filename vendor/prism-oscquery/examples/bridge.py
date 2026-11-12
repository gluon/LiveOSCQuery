# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Bridge two OSCQuery devices: a parameter of one follows a parameter of the other.

    python bridge.py --source 127.0.0.1:7110/synth/lfo --target 127.0.0.1:7120/synth/cutoff --rescale
    python bridge.py --source python_synth/synth/lfo --target other_synth/synth/cutoff   (needs prism-oscquery[mdns])

Each side is HOST:PORT or the name of a device found over mDNS, followed by
the address. Every value the source sends is written to the target, as it is,
or with --rescale moved from the source's range to the target's.
"""

import argparse
import re
import time

from prism_oscquery.net import OscQueryClient


def side(text):
    """HOST:PORT/address or NAME/address -> (where, the client's keyword arguments, address)."""
    device, slash, address = text.partition("/")
    if not device or not slash or not address:
        raise argparse.ArgumentTypeError(f"{text!r}: expected HOST:PORT/address or NAME/address")
    found = re.fullmatch(r"(.+):(\d+)", device)
    where = {"host": found.group(1), "port": int(found.group(2))} if found else {"device": device}
    return device, where, "/" + address


def rescale(values, source, target):
    """Values from the source's range to the target's, component by component.
    Unchanged unless both parameters have a range and as many components."""
    if not (source.bounded and target.bounded) or source.size != target.size or len(values) != target.size:
        return values
    out = []
    for value, lo, hi, to_lo, to_hi in zip(values, source.mins, source.maxs, target.mins, target.maxs):
        moved = to_lo + (value - lo) / (hi - lo) * (to_hi - to_lo) if hi != lo else to_lo
        out.append(round(moved) if target.style == "Int" else moved)
    return tuple(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=side, required=True, help="the parameter followed: HOST:PORT/address or NAME/address")
    parser.add_argument("--target", type=side, required=True, help="the parameter written: HOST:PORT/address or NAME/address")
    parser.add_argument("--rescale", action="store_true", help="move each value from the source's range to the target's")
    parser.add_argument("--name", default="python_bridge", help="the name both devices show for this bridge")
    parser.add_argument("--seconds", type=float, default=0.0, help="stop after this time; 0 runs until Ctrl-C")
    args = parser.parse_args()
    (source_label, source_at, source_address), (target_label, target_at, target_address) = args.source, args.target

    source = OscQueryClient(**source_at, name=args.name)
    target = OscQueryClient(**target_at, name=args.name)
    for label, client in (("source", source), ("target", target)):
        client.on_status(lambda state, message, label=label: print(f"{label} {state}: {message}", flush=True))

    def follow(address, values):
        """Runs on the source's thread; target.set() may be called from any thread."""
        source_spec = source.parameters.get(source_address)
        target_spec = target.parameters.get(target_address)
        if target.state != "connected" or source_spec is None or target_spec is None:
            return
        target.set(target_address, *(rescale(values, source_spec, target_spec) if args.rescale else values))

    source.on_change(source_address, follow)

    with source, target:
        if not (source.wait_connected(10) and target.wait_connected(10)):
            print("a device is not there yet: still trying", flush=True)
        for label, client, address in (("source", source, source_address), ("target", target, target_address)):
            if client.state == "connected" and address not in client.parameters:
                print(f"the {label} has no parameter {address}", flush=True)
        if target_address in target.parameters and target.parameters[target_address].readonly:
            print(f"{target_address} is read-only on the target: its writes are refused", flush=True)
        print(f"{source_address} of {source_label} -> {target_address} of {target_label}", flush=True)
        start = time.monotonic()
        try:
            while not args.seconds or time.monotonic() - start < args.seconds:
                time.sleep(0.1)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
