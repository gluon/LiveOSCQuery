# A preset recall in Live, on 0.1.1: the sheet of the run

Written 2026-12-22, for Julien Bayle at the Mac and one operator at the
terminal. It replays acceptance section 4, which did not pass on 0.1.0
(2026-12-21, core 0.6.3): of 4,835 values the OSCQuery Inspector captured and
recalled over UDP, 4,205 then 4,248 reached Live, and the Mac counted 724
more UDP datagrams "dropped due to full socket buffers" during the second
recall. Core 0.6.4 asks for a receive buffer of 8 MiB where the socket had
786,896 bytes; outside Live, its own test gets 4,835 values of 4,835.

This run proves it in Live, or not. Record the result in
[../acceptance.md](../acceptance.md), Record, row 4, with the commit.

## What passes

All four, on each of two recalls:

1. The system's count of UDP datagrams "dropped due to full socket buffers"
   does not change.
2. The device receives as many writes on the first recall as on the second
   (`received` below), and as many as the preset holds, less those the core
   refuses before Live (a read-only leaf, counted by neither).
3. The tempo, track 1's mute and track 1's volume come back.
4. No function is called (`calls` unchanged) and the number of tracks does
   not change.

Writes Live refuses (a disabled parameter, a routing it does not offer) are
counted in `refused`, with the functions that fail, and logged one by one; they do not fail the run, as on
0.1.0 (166 to 200 per recall).

## Before Julien Bayle comes

The operator, under the lock as a measure, with Julien Bayle first in the
queue (about 45 min):

```bash
bash ~/DATA/WORK/_REPOS/prism-ir/scripts/verrou.sh executer "LiveOSCQuery" 45 "LiveOSCQuery 0.1.1: preset recall in Live, Julien Bayle at the Mac" --jb -- sleep 2700
```

1. Point Live's Remote Script at the clone of `void/0.1.1` (`W` below), Live
   closed, then note where it pointed before:
   ```bash
   W=<the clone of void/0.1.1>
   readlink ~/Music/Ableton/User\ Library/Remote\ Scripts/LiveOSCQuery
   ln -sfn "$W" ~/Music/Ableton/User\ Library/Remote\ Scripts/LiveOSCQuery
   ```
   A change in `vendor/` needs Live to start again: a reload is not enough.
2. Open the same set as on 2026-12-21, a copy of the User Library's
   `Untitled.als` template (`s4small.als`), with
   `open -a "Ableton Live 12 Suite" <the copy>`.
3. Check the core and the buffer in Live:
   ```bash
   "$W/.venv/bin/python" "$W/tools/live.py" exec "import prism_oscquery as q; result = [q.__version__, app.server.udp_receive_buffer]"
   ```
   Expected: `["0.6.4.dev0", 8388608]` (or `0.6.4` once the tag is taken).
   Live's log has no line `UDP receive buffer: ... the system gives no more`.

## The counts

One line, before and after each recall (`n` is the line of Live's log where
the run starts: `n=$(wc -l < "$L")`, with
`L=~/Library/Preferences/Ableton/Live\ 12.4.16/Log.txt`):

```bash
netstat -s -p udp | grep "full socket buffers"
"$W/.venv/bin/python" "$W/tools/live.py" exec "s = app.stats(); result = [s['server']['forwarded'], s['live']['writes'], s['live']['failed'], s['live']['coalesced'], s['live']['calls'], len(song.tracks)]"
```

The second line gives `[received, tried, refused, coalesced, calls, tracks]`:
`received`, the writes the device handed to Live; `tried`, those Live's side
applied or tried; `refused`, those Live refused.

## The run, Julien Bayle at the Mac

One action at a time; the operator answers each with the counts.

1. Start the OSCQuery Inspector; connect to `LiveOSCQuery`. **Pin no node**:
   with a node pinned, a capture holds the pinned nodes only.
2. Capture preset 01. Note the number of values it shows (4,835 on
   2026-12-21, on this set).
3. Operator: the counts (A).
4. In Live: change the tempo, mute track 1, move track 1's volume fader.
5. Operator: the counts (B). `calls` and `tracks` are the reference.
6. Recall preset 01. Wait 15 s.
7. Operator: the counts (C). Look: tempo, track 1's mute and volume.
8. Change the same three again in Live, then recall preset 01 a second time.
   Wait 15 s.
9. Operator: the counts (D). Look again.

The run passes if, from B to C and from C to D (each pair around one
recall; the changes made by hand in Live do not go through the device):
`udp_drops` unchanged; `received` grows by the same number both
times, the number of values the preset holds less the core's refusals;
`calls` and `tracks` unchanged; the three values back.

## After

1. Quit Live (no save), point the link back where it was:
   ```bash
   ln -sfn <where it pointed> ~/Music/Ableton/User\ Library/Remote\ Scripts/LiveOSCQuery
   ```
2. Record the four lines of counts, the Inspector's count and the commit in
   [../acceptance.md](../acceptance.md), row 4; release the lock.

## Not covered

- A recall over the WebSocket, and a recall paced by the client.
- Linux: Live does not run on it. The core's buffer there is capped by
  `net.core.rmem_max` (212,992 bytes as installed), not by the core.
- Windows: the system gives the 8 MiB asked; the recall itself is not run
  there, Live on Windows not being at hand.
