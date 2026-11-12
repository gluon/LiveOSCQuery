# Example: following a device

[`examples/client.py`](../../examples/client.py) follows a device, by host and port
or by its name over mDNS, prints its parameters and what changes, and writes one
parameter once per second.

By host and port, with [`server.py`](server.md) running:

```
python examples/client.py --host 127.0.0.1 --port 7110
```

```
fetching: reading 127.0.0.1:7110
from the device: /synth/cutoff (1000.0,)
from the device: /synth/lfo (0.8263116130033461,)
from the device: /synth/on (True,)
from the device: /synth/wave ('saw',)
opening: WebSocket 127.0.0.1:7110
connected: python_synth: 5 parameters
/synth/cutoff Float (1000.0,)
/synth/lfo Float (0.8263116130033461,)
/synth/on Toggle (True,)
/synth/trigger Pulse None
/synth/wave Menu ('saw',)
from the device: /synth/lfo (0.8535167574882507,)
```

The states are those of `on_status`; the five lines after `connected` are
`parameters` and `get()`. It then writes `/synth/cutoff` once per second: 300,
450, 675, times 1.5 each time up to about 17300, then 200, and again;
`server.py` prints each write.

By its name, with the `mdns` extra installed and `server.py` announced:

```
python examples/client.py --device python_synth
```

It waits for the announcement, then goes through the same states. If the device
goes and comes back at another address, it follows it.

## Options

| Option | Default | Meaning |
|---|---|---|
| `--host`, `--port` | | the device's HTTP address |
| `--device` | | the device's name, found over mDNS, instead of `--host` and `--port` |
| `--interface` | every interface | where to look for the device: `localhost`, an interface or one of its addresses |
| `--name` | `python_client` | the name the device shows for this client in `?PEERS` |
| `--write` | `/synth/cutoff` | the address written once per second |
| `--seconds` | 0, until Ctrl-C | stop after this time |

## Test

`test_the_examples_run_against_each_other` runs it by host and port against
`server.py`. `test_the_client_follows_a_device_by_its_name` runs it by name, with
`server.py` announced on loopback only and `--interface localhost`; it announces
over mDNS, so it runs only with `PRISM_MDNS_TESTS=1`. Both are in
`tests/test_net_examples.py`.
