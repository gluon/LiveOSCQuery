# Network change check, phase 3

A check by hand of what `bench/phase3.py network --simulate` checks inside
Live: after the machine's network changes, the server stays reachable, the
device is announced again on the new address in less than 10 s, and Log.txt
keeps one line per event, not a traceback per packet.

Do it at the next real change of network (another Wi-Fi network, a cable
plugged or unplugged, the address renewed), or by turning Wi-Fi off and on
when nothing else needs the network. Turning Wi-Fi off cuts every network
session of the machine.

## Before

- Live 12.4.6 runs, with LiveOSCQuery selected. `python3 tools/live.py log`
  shows `announcement: announced LiveOSCQuery`.
- Three terminals, in this repository.

Terminal 1, the announcement, with a time on every line:

```
dns-sd -B _oscjson._tcp
```

It shows `Add ... LiveOSCQuery` once the device is announced, `Rmv` when the
announcement is withdrawn.

Terminal 2, the server, once a second: `200` when it answers on this machine.

```
while true; do date +%T; curl -s -m 2 -o /dev/null -w "%{http_code}\n" "http://localhost:7120/?HOST_INFO"; sleep 1; done
```

Terminal 3, where Log.txt ends now (keep this shell: the commands after the change use `L` and `n`):

```
L="$(ls -t ~/Library/Preferences/Ableton/Live\ */Log.txt | head -1)"; n=$(wc -l < "$L"); echo "start at line $n"
```

## The change

1. Note the time.
2. Change the network: another Wi-Fi network, or Wi-Fi off, wait 20 s, Wi-Fi on.
3. Wait one minute after the machine has its new address (System Settings,
   Network, or `ipconfig getifaddr en0`).

## Expected

- Terminal 1: within 10 s of the new address, `Add ... LiveOSCQuery` again
  (after a `Rmv` if the old announcement was withdrawn).
- Terminal 2: `200` on every line, before, during and after the change.
- From another machine on the new network, or from this one:
  `dns-sd -L LiveOSCQuery _oscjson._tcp` says it can be reached at port 7120,
  and a client that follows the device by its name connects.
- Terminal 3, the lines added and the tracebacks among them:

```
tail -n +$((n + 1)) "$L" | grep -c "LiveOSCQuery: "
tail -n +$((n + 1)) "$L" | grep "LiveOSCQuery: " | grep -v "command " | cut -d' ' -f4-
tail -n +$((n + 1)) "$L" | grep -c "Traceback"
```

  One line per event: `announcement: interfaces ...` (the core's announcer,
  which reads the interfaces itself every 2 s since prism-oscquery 0.5.0 and
  says what changed), `announcement: withdrawn LiveOSCQuery`,
  `announcement: announced LiveOSCQuery`, and at most one line per socket
  from zeroconf for the address that went away (`zeroconf WARNING: Error with
  socket ...`). No `Traceback`.

## Result

Write down, without any address or machine name: the time of the change and
what it was (Wi-Fi off and on, another network, a cable); the seconds between
the new address and `Add ... LiveOSCQuery`; whether terminal 2 ever showed
anything but `200`; the number of lines added to Log.txt, the lines
themselves, and the number of tracebacks. Record the result in
`docs/phase3.md`, Network change.
