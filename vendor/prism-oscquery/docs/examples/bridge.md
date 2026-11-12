# Example: a bridge between two devices

[`examples/bridge.py`](../../examples/bridge.py) follows two devices and writes
every value of a parameter of the first, the source, to a parameter of the
second, the target.

Two devices from [`server.py`](server.md), on two pairs of ports:

```
python examples/server.py --name python_synth
python examples/server.py --name other_synth --http-port 7120 --osc-port 7121
```

The `lfo` of the first drives the `cutoff` of the second, from the range -1 to 1
to the range 20 to 20000:

```
python examples/bridge.py --source 127.0.0.1:7110/synth/lfo --target 127.0.0.1:7120/synth/cutoff --rescale
```

```
source fetching: reading 127.0.0.1:7110
target fetching: reading 127.0.0.1:7120
source opening: WebSocket 127.0.0.1:7110
target opening: WebSocket 127.0.0.1:7120
source connected: python_synth: 5 parameters
target connected: other_synth: 5 parameters
/synth/lfo of 127.0.0.1:7110 -> /synth/cutoff of 127.0.0.1:7120
```

and the second device prints the writes:

```
from a client: /synth/cutoff (18840.02734375,)
from a client: /synth/cutoff (19083.623046875,)
```

A side is `HOST:PORT/address` or, with the `mdns` extra, `NAME/address`:
`--source python_synth/synth/lfo --target other_synth/synth/cutoff`.

## How it works

Two `OscQueryClient`. `source.on_change(address, follow)` calls `follow` on the
source's thread for each value of that address; `follow` calls `target.set()`,
which may be called from any thread. Without `--rescale` the values are written
as they are, and the target bounds them as its `CLIPMODE` says: here every value
of the `lfo` would become 20. With `--rescale` each component is moved from the
source's `RANGE` to the target's; values pass unchanged when either has no range
or they do not have as many components.

The bridge writes only what the source sends, while the target is connected. It
does not write the target's values back to the source.

## Options

| Option | Default | Meaning |
|---|---|---|
| `--source` | | the parameter followed |
| `--target` | | the parameter written |
| `--rescale` | | move each value from the source's range to the target's |
| `--name` | `python_bridge` | the name both devices show for the bridge in `?PEERS` |
| `--seconds` | 0, until Ctrl-C | stop after this time |

## Test

`test_the_bridge_makes_a_parameter_of_one_device_follow_one_of_another` in
`tests/test_net_examples.py` runs two `server.py` on free ports of this machine,
not announced, and the bridge with `--rescale` between them: the target gets at
least three different values, all in its range, and the source gets no write.
