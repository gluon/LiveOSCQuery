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
   Expected: the tree loads; the status bar shows `live` and a node count.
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

## Known limits

- Reading the full tree of a very large set takes seconds. A reply is cut only after seconds in which its reader took nothing, not after 10 s whatever it reads (since 0.5.0).
- When a client listens to everything on a large set, properties that Live does not notify can take several seconds to report.
- Reloading the script on a large set freezes Live for a few seconds.
- Building and deleting many tracks makes Live's own memory grow until the set is closed.
- No authentication: anyone on the network can control Live.
- Some clients do not follow structure changes; refresh them.

## Record

| Section | Result | Seen, if different |
| :- | :- | :- |
| 0. Ready | | |
| 1. TouchDesigner | | |
| 2. What is published | | |
| 3. A living structure | | |
| 4. Preset recall | | |
| 5. Off and on | | |
| 6. A large real set | | |
| 7. Max with ossia | Step 1: 2026-12-21, 0.6.3, `281ef04`, by `tools/step4_max_auto.py`, nobody at the Mac: passed, found by name, listened, wrote, followed Live ([checks/max.md](checks/max.md)) | Step 2, the large set: not run, Live did not quit before it |
| 7b. Common schema | | |
| 8. Another machine | | |
| 9. Restart Live | | |
| 10. Network change | 2026-12-21, 0.6.3, `281ef04`, Wi-Fi off 20 s and on, by script, nobody at the Mac: passed ([phase3.md](phase3.md), Network change) | |
| 11. Release archive | 2026-12-15, 0.6.1, `a126002`, by `tools/offline_auto.py`: archive installed and loaded, each setting read; the phase 1 bench against it ran to its summary, 4 of 8 criteria proven | F: changes late and lost for about 53 s after two clients that listen to everything connect ([checks/offline.md](checks/offline.md), Run so far). On 0.6.0, 2026-12-11, `ba7766b`: the same but for F, not finished |
