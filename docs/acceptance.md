# Acceptance

The checks run by hand before a release, in Live, with real clients. Each step gives what to do and what must be seen. A step whose result differs fails: note what was seen instead.

For a run alone, offline, with no network change: [checks/offline.md](checks/offline.md) gathers the steps that need neither.

Record for the run: the commit (`git rev-parse --short HEAD`), the Live version, the macOS version, the date, and the result of each section in the table at the end.

## 0. Ready

Setup: Live 12.4.16, the version tested, running on a new set (File, New Live Set, without saving the current one). LiveOSCQuery selected in Preferences, Link / Tempo / MIDI, Control Surface, with Input and Output set to None. No other OSCQuery client running: quit Max. A terminal in this repository.

1. Reload the script and read its last lines:
   ```
   python3 tools/live.py reload
   python3 tools/live.py log 8
   ```
   Expected: `serving LiveOSCQuery: HTTP and WebSocket on port 7120, OSC over UDP on port 7121`, and `announcement: announced LiveOSCQuery` within a few seconds (run `log 8` again if needed).
2. Browse the announcements, then stop with ctrl-C after a few seconds:
   ```
   dns-sd -B _oscjson._tcp
   ```
   Expected: a line `Add ... LiveOSCQuery`.
3. Open `http://localhost:7120/?HOST_INFO` in a browser.
   Expected: a JSON object with `"NAME": "LiveOSCQuery"` and `"OSC_PORT": 7121`.
4. Keep this shell for the whole run. It notes where Live's log ends now, and logs every write applied in Live:
   ```
   L="$(ls -t ~/Library/Preferences/Ableton/Live\ */Log.txt | head -1)"
   n=$(wc -l < "$L")
   python3 tools/live.py exec "app.reset_stats(); app.live.trace = True"
   ```
   Whenever a step says "no traceback", run:
   ```
   tail -n +$((n + 1)) "$L" | grep -c Traceback
   ```
   Expected: `0`.

Proves: the script loads, serves, and is announced by name.

## 1. TouchDesigner

Setup: TouchDesigner on this Mac, with an OSCQuery client component that browses `_oscjson._tcp` and follows a device by name, whichever one is installed, as in [checks/touchdesigner.md](checks/touchdesigner.md). Note which one in the record.

1. In the component, follow a device found over mDNS. Do not type an address. Choose `LiveOSCQuery`.
   Expected: the component connects and shows the set's address space: `/transport`, `/tracks/1`, `/master`, and `/live` with `/live/tempo`, `/live/tracks/0`, `/live/scenes/0` and the rest.
2. Follow `/live/tempo` in the component. In Live, type 128 in the tempo field.
   Expected: TouchDesigner shows 128 within about 100 ms.
3. In TouchDesigner, type 90.
   Expected: Live shows 90 within about 100 ms.
4. Drag the tempo in TouchDesigner, slowly for about 5 s, then fast, back and forth. Release.
   Expected: the value in TouchDesigner never jumps back to an older one; Live follows the drag; after release, both show the same value.
5. Type 1200 in TouchDesigner.
   Expected: TouchDesigner and Live both show 999.

Proves: discovery by name, values both ways, no echo of the writer's own values, Live's bound sent back to the writer.

## 2. The OSCQuery Inspector: what is published

Setup: the [OSCQuery Inspector](https://github.com/gluon/oscq-inspector) on this Mac, named Void OSCQ up to its 0.2.3. TouchDesigner may stay open.

1. Select `LiveOSCQuery` on the left.
   Expected: the tree loads; the status bar shows the connection's state (`CONNECTED, SILENT` or `LIVE` in the Inspector 0.7.0) and a node count.
2. Look at the root of the tree.
   Expected: none of `get_beats_loop_length`, `get_beats_loop_start`, `get_current_beats_song_time`, `get_current_smpte_song_time`, `is_cue_point_selected`. Functions such as `create_midi_track`, `tap_tempo`, `undo` are there.
3. Select `/live/tracks/0/clip_slots/0/create_clip` and open the JSON tab.
   Expected: `"TYPE": "f"`, `"ACCESS": 2`, and a `DESCRIPTION` that names the argument as a length in beats.
4. Select `/live/tempo` and open the JSON tab.
   Expected: `"TYPE": "f"`, `"ACCESS": 3`, a `RANGE` from 20 to 999, and no `DESCRIPTION`.

Proves: functions that only return a value are not published; functions with arguments carry a description written by the project; methods carry no text from Live.

## 3. The OSCQuery Inspector: a living structure

1. In Live, select the last track, then create a MIDI track (Create, Insert MIDI Track).
   Expected: in the Inspector, without Refresh, a new `/live/tracks/N` appears with its content: `clip_slots`, `devices`, `mixer_device`.
2. Delete that track in Live.
   Expected: it disappears from the tree without Refresh.
3. Click `send` on `/live/create_midi_track`.
   Expected: Live creates a MIDI track after the selected one, and it appears in the tree.
4. On that new track, set `/live/tracks/N/clip_slots/0/create_clip` to 4.
   Expected: a clip of 4 beats in its first slot.
5. Click `send` on `/live/tracks/N/clip_slots/0/fire`, then on `/live/scenes/0/fire`, then on `/live/stop_all_clips`.
   Expected: the clip plays, then the scene launches, then the clips stop.
6. Pin `/live/tracks/1/mute` (right click). In Live, drag track 1 below track 2. Toggle that track's mute in Live.
   Expected: the pinned row follows the moved track and shows the new mute state. If it does not, note it: the server sends the renames (proven by `bench/phase2.py`), so the difference is in the client.
7. Delete the tracks created in this section.
8. No traceback.

Proves: the address space follows Live's structure, and clients call Live functions.

## 4. The OSCQuery Inspector: a preset recall calls no function

1. Capture preset 01.
2. In Live, change the tempo, mute a track, move a volume fader. Then count the function calls applied since the start of the run:
   ```
   tail -n +$((n + 1)) "$L" | grep -c "LiveOSCQuery: call "
   ```
3. Recall preset 01.
   Expected: the three values come back; the number of tracks does not change.
4. Count the function calls again, with the same command.
   Expected: the same count as at step 2; `tail -n +$((n + 1)) "$L" | grep "LiveOSCQuery: write " | tail -n 5` shows the values the recall wrote.

Proves: a client's preset recall writes values and calls nothing.

## 5. Control surface off and on

1. In Preferences, set the LiveOSCQuery row to None.
   Expected: within a few seconds, TouchDesigner and the Inspector lose the device; `dns-sd -B _oscjson._tcp` shows `Rmv ... LiveOSCQuery`.
2. Set the row back to LiveOSCQuery.
   Expected: `Add ... LiveOSCQuery` within 10 s; TouchDesigner reconnects by itself; the Inspector reconnects when the device is clicked.
3. No traceback.

Proves: the script stops cleanly and starts again without restarting Live.

## 6. A large real set

Setup: a copy of one of your large sets, many tracks and devices. Open it without saving the current set.

1. Wait for Live to load it.
   Expected: `python3 tools/live.py log 4` shows a `tree:` line with the new counts; in the Inspector, the device shows the new set (click Refresh if needed).
2. Read the full tree three times:
   ```
   curl -s -o /dev/null -w "%{http_code} %{size_download} %{time_total}\n" http://localhost:7120/
   ```
   Expected: `200`, the size in bytes and the time in seconds; note them. Each read takes less than 10 s.
3. Start playback in Live. While it plays, run the same command three times.
   Expected: no audible dropout, no peak on Live's CPU meter, Live's interface stays responsive.
4. From the Inspector: mute, solo, a volume, a device parameter, fire a clip, fire a scene.
   Expected: each acts in Live at once.
5. No traceback.

Proves: real use on a real set, and audio while the tree is read. Cannot prove: sets larger than the one used.

## 7. Max with ossia

Setup: Max with a patch that holds an ossia OSCQuery client.

1. On a new, small set, connect the client to `LiveOSCQuery`.
   Expected: it connects, shows the tree, and follows values changed in Live. `tools/step4_max_client.sh` watches this part from a terminal and records what the device saw. 2026-11-22 on 0.5.3, on the base set: by hand, listened and wrote, found by name not proven; automated (`tools/step4_max_auto.py`), passed: found by name, listened, wrote, followed Live: [checks/max.md](checks/max.md).
2. On the large set of section 6.
   Expected: note what is seen, then quit Max. On the 0.4.0 core this client read `/tracks` again at every structure change, and a full read of the load set was cut; since 0.5.0 a reading carries an `ETag` and the device answers 304 to a client that still holds the tree. Not checked with Max on 0.5.3 yet.

## 7b. The common schema

Setup: the Inspector, as in section 2. Live on a set with at least one track holding an audio effect.

1. Pin `/tracks/1/volume` and `/live/tracks/0/mixer_device/volume/display_value`. Move track 1's fader in Live.
   Expected: both rows follow, with the same value, in dB.
2. Write -6 on `/tracks/1/volume`.
   Expected: Live's fader shows -6.0 dB; both rows show -6.
3. Pin `/tracks/1/fx/1/params/1`; move that knob in Live, then write 0.5 on it.
   Expected: the row follows from 0 to 1 over the knob's range; at 0.5 the knob is halfway in Live's own value.
4. Write true on `/transport/play`, then true on `/transport/stop`.
   Expected: Live plays, then stops; `/live/is_playing` follows.
5. On a new set, saved once, pin `/tracks/1/guid` (a `LISTEN`).
   Expected: the row shows no value. Close the set: Live does not ask to save. If the Inspector reads a value when it pins (a `GET`), the guid is stored and the row shows it: note it, it is the Inspector's read and not the `LISTEN`.
6. Open it again, pin `/tracks/1/guid`, then read its value by its own address: `curl -s http://localhost:7120/tracks/1/guid?VALUE`.
   Expected: 32 hexadecimal characters, the pinned row shows the same value, and `/tracks/1/guid_from_file` reads false. Duplicate the last track in Live (a change Live counts; a guid alone is not one, [track-identity.md](track-identity.md)), save the set, close it, open it again, read it again: the same value, and `guid_from_file` reads true.
7. Open a set and browse its whole tree in the Inspector, pinning every `/tracks/<n>/guid`, then close the set.
   Expected: Live does not ask to save. If it does, note it: something wrote into the set ([schema.md](schema.md), the track's identity).
8. Duplicate track 1 in Live, then read `/tracks/2/guid`.
   Expected: a value other than track 1's.
9. No traceback.

Proves: the schema's aliases in Live, the dB of `display_value` read and written, the guid stored in the set by a read of its own address, and nothing written by browsing or by a `LISTEN`. The table is [schema.md](schema.md).

## 8. From another machine (optional)

1. On another machine on the same network, open TouchDesigner or the Inspector.
   Expected: `LiveOSCQuery` found by name; the tempo changes Live.

Proves: control over the network, open by default.

## 9. Restart Live

1. Quit Live without saving, then open it.
   Expected: the script starts by itself, `announced LiveOSCQuery` in the log, and TouchDesigner finds the device again with nothing to set.

## 10. A real network change

When the machine changes network, or by turning Wi-Fi off and on when nothing else needs the network: follow [checks/network.md](checks/network.md).

## 11. The release archive

Build the archive with `python3 tools/package.py`, then follow [checks/install.md](checks/install.md): the archive in place of the development link, the phase 1 bench against it, and each setting of `settings.json`.

## 12. Windows

Follow [checks/windows.md](checks/windows.md), in Live on Windows, with a client on another machine of the same network.

## 13. The examples

Follow [examples/README.md](../examples/README.md): run
`examples/python/fade_out.py` against the device, and open
`examples/max/live_control.maxpat` in Max with the ossia package.

Then the three patches with Max's own objects, each in both directions,
Max's console without an error: `live_native_mixer.maxpat` (a mute changed
in Live reaches the toggle: OSC types `T` and `F` through `udpreceive`),
`live_selected_device.maxpat`, `live_clip_notes.maxpat` (one Undo in Live
takes a change back).

## 14. The changes of 0.2.0

Follow [checks/0.2.0.md](checks/0.2.0.md), sections 1 to 5, on a new set.
In section 2, also: read the clip's notes, write them back unchanged, read
them again: identical but for `note_id`; one Undo brings back the notes as
they were. A document Live refuses leaves the clip unchanged.

## Known limits

- Reading the full tree of a very large set takes seconds. A reply is cut only after seconds in which its reader took nothing, not after 10 s whatever it reads (since 0.5.0).
- When a client listens to everything on a large set, properties that Live does not notify can take several seconds to report.
- Reloading the script on a large set freezes Live for a few seconds.
- Building and deleting many tracks makes Live's own memory grow until the set is closed.
- No authentication: anyone on the network can control Live.
- Some clients do not follow structure changes; refresh them.
- Thousands of OSC writes sent at once over UDP were lost on 0.1.0, the device's receive buffer being full. 0.1.1, with core 0.6.4 and a buffer of 8 MiB, took a recall of 4,814 values whole, twice (section 4); a recall much larger can still fill it, and is better sent over the WebSocket, not measured.

## Record

| Section | Result | Seen, if different |
| :- | :- | :- |
| 0. Ready | 2026-12-21, 0.6.3, `0e79fa1`, Julien Bayle at the Mac, Live 12.4.16, macOS 15.7.7: passed. Reloaded in 161 ms, announced 1.9 s after; `Add` on three interfaces; `HOST_INFO` as expected | |
| 1. TouchDesigner | | |
| 2. What is published | 2026-12-21, 0.6.3, `0e79fa1`, Julien Bayle at the Mac: passed | Step 1: the status bar showed `CONNECTED, SILENT`, then `LIVE`, not `live` (Inspector 0.7.0); the step is reworded |
| 3. A living structure | 2026-12-21, 0.6.3, `0e79fa1`, Julien Bayle at the Mac: passed, but for the Inspector at step 6. A track made or deleted in Live, and one made by `create_midi_track`, appeared or went without Refresh; `create_clip` 4 made a 4-beat clip; a clip, a scene and `stop_all_clips` acted | Step 6, the Inspector's side: after the track moved, its pinned row went on writing to the old address (`/live/tracks/1/mute`, Log.txt) and did not show the change made in Live, while its `LISTEN` had moved to `/live/tracks/2/mute`. The device sends the rename (proven by `bench/phase2.py`). After a track was deleted, the Inspector's status bar showed an error on `/live/tracks/3` |
| 4. Preset recall | 2027-01-01, 0.5.2, `0739241`, core 0.8.0, timed the same day on the same Mac as 0.5.1 with core 0.7.3, Live 12.4.16, a fresh copy of the same set each time (28,331 leaves), the same capture of 4,851 values, by script, OSCQuery Inspector 0.7.0: PASSED, its three criteria, at each of nine recalls per version. Every message sent was received, coalesced with none, and applied or refused with its line in Log.txt; the tempo, track 1's mute and volume came back; 0 calls, the names and the number of tracks unchanged, no traceback. From the first message to the last write applied, 0.5.1 then 0.5.2: three recalls from the Inspector, 8.7, 6.0 and 6.0 s, then 6.3, 6.3 and 7.7 s; the same messages sent by script, one a millisecond, 4.86, 4.86 and 4.89 s, then 4.94, 4.99 and 4.98 s; all at once, 2.43, 2.44 and 2.46 s, then 2.79, 2.45 and 2.20 s. The Inspector sends more slowly than the device applies: its sending makes the length of its recall. The 15 and 18 s of 2026-12-30 were not seen again, and stay unexplained. 2026-12-30 at 20:13, on the way to 0.5.1, `6a42b48`, core 0.7.3 (receive buffer 8,388,608 bytes), Live 12.4.16, [checks/recall-0.1.1.md](checks/recall-0.1.1.md) on the same set, OSCQuery Inspector 0.7.0, the capture made by hand, the changes in Live and the counts by script: PASSED, its three criteria. 4,851 values captured. At each of two recalls 4,835 messages reached the OSC port, the device received 4,835 writes, coalesced none, and each was applied or refused with its line in Log.txt (189, then 189). The 16 others were not sent, which the Inspector says itself (`4835 sent, 16 not found on this server`): it sends a value back only where the `TYPE` is the one captured, and a boolean's is `T` or `F` as its value. The tempo, track 1's mute and volume came back to the values captured; 0 calls, 3 tracks, the names unchanged. The last write was handed to Live 15 s, then 18 s after the first, where the queue of the port emptied in 7 s, then 6 s, on 2026-12-23: not explained, and more than the 15 s the sheet waits. 2026-12-23 at 16:12, 0.1.1, `df184ae`, core 0.6.4.dev0 (receive buffer 8,388,608 bytes), [checks/recall-0.1.1.md](checks/recall-0.1.1.md) as reworded in `df184ae`, an operator at the Mac, the capture made by Julien Bayle: PASSED, its three criteria. 4,814 values captured; at each of two recalls the device received 4,814 writes, coalesced none, and each was applied or refused with its line in Log.txt (176, then 238 refused, as many lines; no address left Live's tree). The tempo, track 1's mute and volume came back after each recall; 0 calls and 3 tracks throughout. The machine was no longer reserved for the run, its reservation having ended 43 minutes before the first recall; nobody else reserved it meanwhile. 2026-12-23 at 12:34, 0.1.1, `f1cd5b9`, core 0.6.4.dev0 (receive buffer 8,388,608 bytes, as asked), [checks/recall-0.1.1.md](checks/recall-0.1.1.md), an operator at the Mac, the capture made by Julien Bayle: NOT PASSED as the sheet words it, on its criterion 1 only. Every value came back: the Inspector captured 4,814 writable values, and each of two recalls handed 4,814 writes to Live, none coalesced; no function called (0 calls) and 3 tracks throughout; the tempo, track 1's mute and track 1's volume came back after each recall. The Mac's count of UDP datagrams "dropped due to full socket buffers" rose by 261 during the first recall, by 0 during the second, by 0 during a third. 2026-12-21, 0.6.3, `0e79fa1`, Julien Bayle at the Mac: NOT PASSED. No function called: 5 calls before and after two recalls, as required. The values did not all come back: the tempo did, track 1's mute and volume did not | 2027-01-01: the Inspector sent 4,850 of its 4,851 values, then 4,849: it sends a value back only where the `TYPE` it last read is the one captured. After each recall it showed `no answer ... within the timeout` for about 4,000 values: 0.7.0 asks for all of them again at once and gives up after 10 s; its 0.7.2 reads eight at a time. Eight readers at a time, by script, during a recall: 19,400 reads, all answered, 0.39 s at most. 2026-12-23 at 16:12, `df184ae`: the Mac's count of UDP datagrams "dropped due to full socket buffers" rose by 203 during the first recall, by 0 during the second (an observation, no longer a criterion). A record of every UDP socket of the Mac every 0.25 s puts the 203 in one step of 0.26 s, the one where the recall reached the device. The device's socket held at most 538,196 bytes of its 8,388,608 (6 %), and did not drop them: it received the same 925,704 bytes at both recalls, and the device the same 4,814 writes. No other socket held a datagram at a step of the record; the socket that dropped them is not established. The Inspector sends to an address of the Mac itself: its datagrams go over the loopback interface, not through the VPN tunnel the Mac also runs. The track names are still changed: before the recall `1 707 Core Kit`, `2 170710-Gondolen-IceCubes02`, `3 nonLinearPlayer`, after each recall `1-707 Core Kit`, `2-170710-Gondolen-IceCubes02`, `3-nonLinearPlayer`; the return tracks stayed `A Reverb` and `B Delay`. The capture holds each track's name twice, at `/live/tracks/N/name` and at the schema's `/tracks/N/name`, and the write at the schema's address does not go through the check of `0fccb78`: a defect of the device. Live refused 62 writes to the sample of a drum pad's Simpler at the second recall, none at the first, each logged. After each recall the Inspector showed `Too many open files` again. 2026-12-21: 4,835 values captured; 4,205 then 4,248 writes reached Live, in the capture's order, the rest of track 1 and of the next tracks missing. During the second recall the Mac's count of UDP datagrams "dropped due to full socket buffers" rose by 724. The device's UDP socket keeps the default receive buffer (786,896 bytes, no `SO_RCVBUF`) and is read every 5 ms; the Inspector sent the capture in about 5 s, unpaced. Live refused 166 to 200 writes per recall (disabled parameters, routings it does not offer), each logged, no traceback. With a node pinned, the Inspector captures the pinned nodes only. 2026-12-23 at 12:34: the 261 datagrams were not the device's. The count is the whole system's; the device received all 4,814 values of each recall, and it sends nothing over UDP (its answers go over the WebSocket): they were dropped at another socket of the Mac, which one is not established (the count rose by 3 in the 31 minutes before, Live starting, and by 0 in the 12 after). Live refused 181, then 193 writes (disabled parameters, variation and slice indexes, in-line chain mixers with one chain, routings it does not offer, and the sample of a drum pad of another kind), each logged, no traceback; 36, then 51 writes handed to Live's side were neither applied nor refused. The first recall changed the set: Live reads a track's automatic name with its number or letter (`1-707 Core Kit`, `A-Reverb`), and writing that name back makes it the track's own name, no longer automatic; a return track then shows `A A-Reverb`. A recall of the values just read should change nothing: a defect of the device. After the recalls the Inspector showed `Too many open files` on opening HTTP connections to the device (the error of its own process), then reads of single values that got no answer within its timeout; the device logged nothing in that time |
| 5. Off and on | 2026-12-21, 0.6.3, `0e79fa1`, Julien Bayle at the Mac: passed. Off: `server closed in 269 ms`, the Inspector showed `STALE`, the device gone from `dns-sd -B`, port 7120 closed. On: `Add` on three interfaces 1.6 s after the script served; the Inspector reconnected when clicked. No traceback | The `Rmv` line itself was not seen, `dns-sd` not running at that moment; its absence was checked after |
| 6. A large real set | 2026-12-21, 0.6.3, `0e79fa1`, Julien Bayle at the Mac, a copy of a set of 26 tracks and 127 Max for Live devices, 1,353,546 leaves: NOT PASSED, a gap named for 0.1.0 and treated after (Julien Bayle, 2026-12-21, [decisions.md](decisions.md)) | Step 2: `200`, 268,832,046 bytes, 13.1, 12.5 and 12.5 s with no client, over the 10 s asked; 14.0 to 17.8 s with a Max client reading too. Step 3: 17.6 to 18.5 s during playback; audio not judged, the output was muted; Live's tick 103.6 ms at the median, 741 ms at most. Steps 1 and 4: the Inspector showed no tree, "no answer ... within the timeout", also after Retry; its source gives a request 10 s. Step 5: no traceback in 881 lines |
| 7. Max with ossia | Step 1: 2026-12-21, 0.6.3, `d1849a4`, by `tools/step4_max_auto.py`, nobody at the Mac: passed, found by name, listened, wrote, followed Live ([checks/max.md](checks/max.md)) | Step 2, the large set: 2026-12-21, Julien Bayle at the Mac, NOT PASSED. Max 9.2.1 with a working build of the ossia package, ossia-prism 2.1.0+prism.23 (the package of Max's Package Manager not tried): its client found the device by name, then refused the tree: "the body is larger than 268435456 bytes", the tree being 268.8 MB. 37 connections in 8 min 17 s, 32 full reads of `/`, all `200`, none with `If-None-Match` ([checks/max.md](checks/max.md)) |
| 7b. Common schema | 2026-12-21, 0.6.3, `0e79fa1`, Julien Bayle at the Mac: passed, steps 1 to 9. Both volume rows followed in dB; -6 written showed -6.0 dB in Live; a rack's macro followed from 0 to 1 and 0.5 set it halfway; play and stop acted; a `LISTEN` on a guid stored nothing and Live did not ask to save; the guid read by its address (32 hexadecimal characters, `guid_from_file` false) was the same after a counted change, a save and a reopening, `guid_from_file` true; browsing and pinning every guid stored nothing; a duplicated track got a guid of its own at its first reading, the original kept its own. No traceback | Step 5 was spoiled once by the checker, not by the Inspector: a `curl` of the node `/tracks/1/guid`, without `?VALUE`, stored a guid (the node's JSON carries its value); redone on an untouched copy. Step 6: the copy was not a Live Project folder, so Live saved it as a new project, then that one was reopened |
| 8. Another machine | | |
| 9. Restart Live | 2026-12-21, 0.6.3, `0e79fa1`, Julien Bayle at the Mac: passed. Live quit without saving and opened again: the script started by itself 3 s after Live, announced 8 s later; the Inspector found the device again. No traceback | TouchDesigner not checked |
| 10. Network change | 2026-12-21, 0.6.3, `d1849a4`, Wi-Fi off 20 s and on, by script, nobody at the Mac: passed ([phase3.md](phase3.md), Network change) | |
| 11. Release archive | 2026-12-15, 0.6.1, `9b7c82d`, by `tools/offline_auto.py`: archive installed and loaded, each setting read; the phase 1 bench against it ran to its summary, 4 of 8 criteria proven | F: changes late and lost for about 53 s after two clients that listen to everything connect ([checks/offline.md](checks/offline.md), Run so far). On 0.6.0, 2026-12-11, `cdbd682`: the same but for F, not finished |
| 12. Windows | 2026-12-25, 0.2.0, the files of `c0a9f8a`, Julien Bayle at the PC, Live 12.4.17 on Windows, Python 3.11.6, a new set: passed for what was tried. Loaded in 1,304 ms, 179 containers, 1,996 properties, 651 functions, announced; a PowerShell client: LISTEN over UDP on a volume answered at once and followed a write, from port 52487; the client closed and the volume written 5 times, a tempo written after it arrived (120 to 123) and so did the last volume; the same twice ([checks/windows.md](checks/windows.md)). 2026-12-25, 0.2.0, `78e2ea1`, outside Live, on a Windows 11 build machine with Python 3.11.6, Live 12.4.17's version, nobody at the PC: `tests/test_fake_live.py` OK; with `app/server.py` of `e7392a9`, a LISTEN client that closed ended the writes over UDP (the test failed 3 times in 3, and a tempo written over OSC after it did not arrive); with `78e2ea1`, the writes went on ([checks/windows.md](checks/windows.md)). 2026-12-24, 0.1.3, the archive of `d61e17b`, Julien Bayle at the PC, Live 12.4.17 on Windows, Python 3.11.6: passed in part. Loaded in 402 ms, no traceback, 179 containers, 1831 properties, 611 functions; `ifaddr: this Python has no ctypes` and `app\without_ctypes\ifaddr` in the diagnosis; `/live/tempo` read over HTTP on the PC; from a Mac of the same network, found by name (`dns-sd -L`), `/live/tempo` read over HTTP and written over OSC on UDP (120, 128, 120), seen in Live and read back ([checks/windows.md](checks/windows.md)) | Not checked: a value changed in Live received over the WebSocket, `settings.json`, the OSCQuery Inspector |
| 13. The examples | 2026-12-24, 0.1.4, Julien Bayle at the Mac, in Live on macOS: passed. `fade_out.py` and `live_control.maxpat` work | |
| 13.1 `live_native_mixer` | 2026-12-25, 0.2.0, the archive of `78e2ea1` (the values sent from a socket of their own), Live 12.4.16, macOS 15.7.7, the same set: passed. After the reload the patch listened again by itself; from Live, tempo 104 and the second track muted: `104.` and its toggle on, the other values as in Live; from Max, the second toggle clicked: the second track unmuted in Live. 2026-12-25, 0.2.0, the archive of `2aa8691`, Live 12.4.16, Max 9.2.1, macOS 15.7.7, the patches opened from `examples/max/` of the repository, the set of section 14, driven from this Mac by script and by clicks sent to Max's and Live's windows, nobody at the Mac: passed | Opened locked; Max's console held only `udpreceiver • binding to port 9001`, then 9002 and 9003 for the two other patches, no error throughout. From Live, changed through its API: tempo 97, the first track at -10 dB, the second track muted then unmuted; the patch showed `97.`, `-10.` and its second toggle on then off: `T` and `F` reach the toggle through `udpreceive`. From Max, by clicks: the third toggle muted the third track; 110 typed in the tempo box and -6 in the fourth volume box: Live at 110 and `-6.0 dB`; `/live/start_playing` started the transport, `/live/scenes/2/fire` launched the third scene, `/live/stop_playing` stopped it |
| 13.2 `live_selected_device` | 2026-12-25, 0.2.0, the archive of `2aa8691`, Live 12.4.16, Max 9.2.1, macOS 15.7.7, the patches opened from `examples/max/` of the repository, the set of section 14, driven from this Mac by script and by clicks sent to Max's and Live's windows, nobody at the Mac: passed, once the display fixed (`dd1cdac`) | The Reverb of the sixteenth track selected: the eight names and texts as Live gives them (Predelay `2.50 ms`, In Lo Cut On `Off`, Input Freq `830 Hz` ...). The Auto Filter of the fourth track selected from Live: the dials took Frequency `38.6 Hz`, Resonance, Filter Morph, Filter Type `Low-pass` .... The Frequency dial dragged up in Max: Live's Frequency at its maximum, `20.0 kHz`, and the text came back. Before `dd1cdac`, the message boxes put quotes around each number of a text, `"38.6" Hz`; after it, `2.50 ms`, `830 Hz`, as in Live |
| 13.3 `live_clip_notes` | 2026-12-25, 0.2.0, the archive of `2aa8691`, Live 12.4.16, Max 9.2.1, macOS 15.7.7, the patches opened from `examples/max/` of the repository, the set of section 14, driven from this Mac by script and by clicks sent to Max's and Live's windows, nobody at the Mac: passed, once the display fixed (`dd1cdac`) | The first track's clip shown in Live: the patch showed `/live/tracks/0/clip_slots/0/clip`. `transpose 1`: the 7 notes a semitone up, all else equal, `7 notes written`; one Undo from Live's Edit menu: the clip as read, `note_id` included. `reverse`: the notes mirrored over their span; `pattern`: 13 new notes; two Undos: the clip as read. `transpose -1` after `dd1cdac`: `7 notes written` with no quotes (`"7 notes written"` before), one Undo: the clip as read. Another track selected, so no clip shown: `no clip shown in Live` |
| 14.1 LISTEN over UDP | 2026-12-25, the archive of `08dfacb` (main after 0.2.0), Live 12.4.16, macOS 15.7.7, a new set: passed, the fader moved by hand being the third track's, the first two having none ([checks/undo.md](checks/undo.md)). 2026-12-25, 0.2.0, the archive of `78e2ea1` (the values sent from a socket of their own), Live 12.4.16, macOS 15.7.7, the same set: passed. The listen answered `/tracks/1/volume f -10` at once, from port 58407, not from the OSC port 7121; the fader dragged down: `-12` to `-70`, six values; 60 s with no renewal: `1 address(es) not renewed in 60 s, ignored`; the fader dragged up to +6 dB: nothing received. No `listener added` nor `removed`: `live_native_mixer` listened to the same address. 2026-12-25, 0.2.0, the archive of `c263615`, Live 12.4.16, macOS 15.7.7, a new set never saved, driven from this Mac by script and by clicks sent to Live's window, nobody at the Mac: passed | `oscsend` and `oscdump` replaced by a Python stand-in (liblo not installed). The listen answered `/tracks/1/volume f 0` at once. The fader dragged down: six values, -4 to -70 (Live's -inf dB is served as -70, the minimum of the range). 60 s with no renewal: `1 address(es) not renewed in 60 s, ignored`; the fader dragged up again: nothing received. No `listener added` nor `listener removed`: another client on the network already listened to `/tracks/1/volume`, so Live's listener stayed |
| 14.2 A clip's notes | 2026-12-25, 0.2.0, the archive of `2aa8691` (an empty undo step no longer made when Live refuses the removal), the same set: passed, the 7 notes of the first track's clip written back unchanged, identical but for `note_id`, one Undo from the Edit menu: the clip as read, `note_id` included. 2026-12-25, 0.2.0, the archive of `c263615`, Live 12.4.16, macOS 15.7.7, a new set never saved, driven from this Mac by script and by clicks sent to Live's window, nobody at the Mac: passed | A clip of 3 notes made through Live's API (velocity 100; 80 and muted; 110 with probability 0.5). Read: the three notes, each field as set. Written back unchanged over UDP, read again: identical but for `note_id` (1 to 3 became 4 to 6); one Undo from the Edit menu: the clip as first read, `note_id` 1 to 3 included. With a C5 added: four notes, the C5 seen in the clip editor; one Undo: the three notes back. Not JSON: clip unchanged, the log line as expected. A document Live refuses, a note of velocity 0 (within the document's bounds; Live: `IndexError('Invalid note velocity 0')`): clip unchanged. Four `add_note`: four notes at beat 2. Live accepted a note at `start_time` -1 and one at 1e12 beats, so no refusal by `add_new_notes` itself was produced: the path that puts the old notes back was not run in Live |
| 14.3 The selection | 2026-12-25, 0.2.0, the archive of `c263615`, Live 12.4.16, macOS 15.7.7, a new set never saved, driven from this Mac by script and by clicks sent to Live's window, nobody at the Mac: passed | Subscribed: `"/live/tracks/0"` twice at once, then once more at each renewal. The click on the third track's title, sent through accessibility, did not select it; a click on an empty slot of that track did: `"/live/tracks/2"`. Written `/live/tracks/1`: Live selected the second track, `"/live/tracks/1"` received. Insert MIDI Track with the first track selected: `""` (no track selected during the insert), `"/live/tracks/1"` (the new track), then the click on the third track, the former second: `"/live/tracks/2"`. Its device clicked: `selected_device` read `/live/tracks/2/devices/0` |
| 14.4 A parameter's text | 2026-12-25, 0.2.0, the archive of `c263615`, Live 12.4.16, macOS 15.7.7, a new set never saved, driven from this Mac by script and by clicks sent to Live's window, nobody at the Mac: passed | The Auto Filter on the fourth track, audio, as its first device (the first track, MIDI, holds Drift): `/live/tracks/3/devices/0` in place of `/live/tracks/0/devices/0`. Frequency is parameter 1, Filter Type 4. `value_text`: `10.0 kHz`. The knob dragged: `7.06 kHz`, `4.31 kHz`, `2.23 kHz`, `832 Hz`, `211 Hz`, `38.6 Hz`, the last as the knob showed it. Filter Type's `value_items`: Low-pass, High-pass, Band-pass, Notch, Morph, DJ, Comb, Resampling, Notch+LP, Vowel; their order against Live's menu not seen, the menu not opened. Frequency's `value_items`: `404` |
| 14.5 An object by its address | 2026-12-25, 0.2.0, the archive of `c263615`, Live 12.4.16, macOS 15.7.7, a new set never saved, driven from this Mac by script and by clicks sent to Live's window, nobody at the Mac: passed | The tracks then: 1-Drift, 2-MIDI (inserted in section 3), 3-Drift, so the second track's device was `/live/tracks/2/devices/0`. `select_device`: Live showed 3-Drift's chain, Drift selected, where 4-Audio's Auto Filter was shown. `duplicate_clip_to` the empty slot below: the same clip, its 7 notes, in both slots. A device as the target: nothing changed, `call /live/tracks/0/clip_slots/0/duplicate_clip_to /live/tracks/2/devices/0 failed: ArgumentError('Python argument types in ClipSlot.duplicate_clip_to(ClipSlot, DriftDevice) did not match C++ signature ...`. The first track armed through Live's API, `fire f 4` on its empty third slot: recording, then a clip of 4.0 beats playing |
