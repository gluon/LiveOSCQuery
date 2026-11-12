# Example: who follows a device

[`examples/peers.py`](../../examples/peers.py) reads the `?PEERS` of a device and
prints who follows it and what each one listens to. It uses `urllib` and `json`
only, nothing of this package: any HTTP client can do the same.

With [`server.py`](server.md) running and [`client.py`](client.md) following it
under the name `my_script`:

```
python examples/client.py --host 127.0.0.1 --port 7110 --name my_script
python examples/peers.py --host 127.0.0.1 --port 7110
```

```
python_synth: 1 client, 0 other UDP senders
  my_script, 127.0.0.1:63954, listens to 5: /synth/cutoff, /synth/lfo, /synth/on, /synth/trigger, /synth/wave; 2 packets received
```

The same by hand:

```
curl 'http://127.0.0.1:7110/?HOST_INFO'
curl 'http://127.0.0.1:7110/?PEERS'
```

## What it reads

It asks `?HOST_INFO` first, and asks `?PEERS` only of a device that declares
`PEERS` in its `EXTENSIONS`, as the proposal says to do with any optional part.
Otherwise it says so on stderr and exits with 1:

```
plain does not declare PEERS in its EXTENSIONS
```

Each client is a line: the name it gave (`CLIENT_NAME`, or `PRISM_NAME`), where
it connects from, the addresses it listens to, the UDP ports it declared if it
did, and the OSC packets the device received from it. Each UDP source that is no
client is a line too. A field the device could not fill is left out of `?PEERS`;
the example then writes `(no name)` or `address unknown`. The keys are in the
README, Extensions.

## Options

| Option | Default | Meaning |
|---|---|---|
| `--host` | `127.0.0.1` | the device's host |
| `--port` | 7110 | the device's HTTP port |
| `--timeout` | 3.0 | seconds to wait for each answer |

## Test

In `tests/test_net_examples.py`: `test_peers_shows_who_follows_a_device_and_what_each_one_listens_to`
runs `server.py` and `client.py --name smoke_client`, then this example, and
finds the client's name and the five addresses it listens to;
`test_peers_says_so_when_a_device_does_not_declare_peers` runs it against an HTTP
server that does not declare `PEERS`.
