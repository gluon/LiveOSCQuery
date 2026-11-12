# Example: a device

[`examples/server.py`](../../examples/server.py) publishes five parameters under
`/synth`, one of which moves by itself, and prints what clients write.

```
python examples/server.py
```

```
serving python_synth: HTTP and WebSocket on 7110, OSC on 7111
from a client: /synth/cutoff (300.0,)
from a client: /synth/cutoff (450.0,)
```

The second and third lines appear once a client writes, for instance
[`client.py`](client.md) in another terminal. Ctrl-C stops it.

| Parameter | Declared with | Published as |
|---|---|---|
| `/synth/cutoff` | `add_float(..., 1000.0, min=20.0, max=20000.0, clip="both", description="Cutoff in Hz")` | `f`, `RANGE` 20 to 20000, `CLIPMODE` both |
| `/synth/on` | `add_bool(..., True)` | `T` |
| `/synth/wave` | `add_menu(..., ("sine", "saw", "square"), "saw")` | `s`, `RANGE` `VALS` |
| `/synth/trigger` | `add_pulse(...)` | `I` |
| `/synth/lfo` | `add_float(..., 0.0, min=-1.0, max=1.0, readonly=True)` | `f`, `ACCESS` 1; set to a sine 20 times per second |

## Options

| Option | Default | Meaning |
|---|---|---|
| `--name` | `python_synth` | the device name, announced over mDNS |
| `--http-port` | 7110 | HTTP and WebSocket; 0 takes a free port |
| `--osc-port` | 7111 | OSC over UDP; 0 takes a free port |
| `--listen` | every interface | `localhost`, an interface or one of its addresses |
| `--no-announce` | | do not announce the device over mDNS |
| `--seconds` | 0, until Ctrl-C | stop after this time |

## What a client gets

```
curl 'http://127.0.0.1:7110/?HOST_INFO'
curl 'http://127.0.0.1:7110/synth/cutoff'
```

Any OSCQuery client follows it: Max with ossia-prism and PRISM's TouchDesigner
component are those checked, by the cross bench described in the README, Tests.

## Test

`test_the_examples_run_against_each_other` in `tests/test_net_examples.py` runs it
on free ports of this machine, not announced, against `client.py`.
