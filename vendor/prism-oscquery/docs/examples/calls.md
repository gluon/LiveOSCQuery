# Example: a function that is listened to

[`examples/calls.py`](../../examples/calls.py) publishes `/bol/strike`, a
function of three floats, with `listen=True`. Two clients of the same program,
`ana` and `bo`, strike the bowl and listen to it.

```
python examples/calls.py
```

```
the bowl sounds: 0.5 at 0.25 0.5
the bowl sounds: 0.5 at 0.25 0.5
bo sees a strike: 0.5
bo sees a strike: 0.5
ana sees a strike: 0.75
bo sees a strike: 0.75
strikes refused: 1
```

- `ana` strikes twice alike: two strikes for `bo`, and none back to `ana`.
- `bo` strikes too hard: the host refuses it, `ana` sees nothing, and `bo` is
  not told.
- The host strikes with `server.call()`: both see it. `on_call()` of the server
  is not called for it.

A host that takes every call leaves out `judge=True`, `accept_call()` and
`refuse_call()`: the calls then leave as they are received. The rules are in the
[API](../api.md#a-function-that-is-listened-to).

## Options

| Option | Default | Meaning |
|---|---|---|
| `--http-port` | 0 | HTTP and WebSocket; 0 takes a free port |
| `--osc-port` | 0 | OSC over UDP; 0 takes a free port |

## Test

`test_two_players_see_the_strikes_of_each_other` in `tests/test_net_examples.py`
runs it and reads what it prints.
