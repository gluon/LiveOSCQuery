# Coming from TDAbleton

[TDAbleton](https://docs.derivative.ca/TDAbleton) links TouchDesigner and
Ableton Live, and comes with TouchDesigner. This page maps its components to
LiveOSCQuery's addresses, from Derivative's documentation as read on
2026-12-27, and says what TDAbleton does that LiveOSCQuery does not. The two
have not been run side by side, and no speed was compared.

In TouchDesigner, the component of
[examples/touchdesigner](../examples/README.md#what-you-choose-in-live-as-channels-in-touchdesigner)
lists the set by its names. What you choose there is a CHOP channel, both ways.

## How the two differ

| | TDAbleton | LiveOSCQuery |
| :- | :- | :- |
| In Live | a control surface, and Max for Live devices for MIDI, for levels inside a chain, for mapping and for all that racks do | a control surface alone: no device in the set |
| Who can use it | TouchDesigner | any program that speaks OSC or OSCQuery, several at once |
| What a program has to know | the menus of its components | nothing: the tree gives every address, its type and its range |
| Tracks | by name in the menus; two tracks or devices with the same name confuse it, and it offers to rename them | by number: names can repeat. The component of the examples lists them by name, and follows a track that is moved or renamed |
| Undo | each value written adds an undo step in Live, unless it goes through a rack device | `begin_gesture` and `end_gesture` around a move make it one Undo |
| Versions | Live 11.1.5 or later | Live 12.1 or later |

## Correspondence

`<t>` is a track, `<s>` a scene, `<d>` a device, `<p>` a parameter: from 1 in
the schema (`/tracks/1`), from 0 under `/live`.

| TDAbleton | LiveOSCQuery |
| :- | :- |
| abletonSong: tempo, play, loop, position | `/transport/tempo`, `/transport/play`, `/transport/loop`, `/live/current_song_time` in beats |
| abletonSong: `FireScene`, `StopAllClips` | `/live/scenes/<s>/fire`, `/live/stop_all_clips` |
| abletonTrack: volume, pan, mute, solo, sends | `/tracks/<t>/volume` in dB, `/tracks/<t>/pan`, `mute`, `solo`; the sends under `/live/tracks/<t>/mixer_device/sends` |
| abletonTrack: meters | `/live/tracks/<t>/output_meter_level`, `output_meter_left`, `output_meter_right` |
| abletonTrack: `FireClipSlot`, `StopAllClips` | `/live/tracks/<t>/clip_slots/<s>/fire`, `/live/tracks/<t>/stop_all_clips` |
| abletonClipSlot: a clip, its notes | `/live/tracks/<t>/clip_slots/<s>/clip` and its `notes`, read and written whole as JSON |
| abletonParameter, abletonDeviceParameters | `/tracks/<t>/fx/<d>/params/<p>` from 0 to 1, or `/live/tracks/<t>/devices/<d>/parameters/<p>/value` in Live's units, with `value_text`, the text Live shows |
| abletonChain, abletonRack: chains and macros | the chains under `/live/tracks/<t>/devices/<d>/chains`; a rack's macros are its parameters |
| abletonValueListener: any property of Live | its address: every property of Live's object model that can be read is in the tree |

## What TDAbleton does that LiveOSCQuery does not

- **MIDI**: the notes and controllers that go through a track, received and
  sent (abletonMIDI, with a Max for Live device).
- **Sound**: levels measured inside a chain, before the mixer, and by
  frequency (abletonLevel, with a Max for Live device). Here, the meters of
  Live's mixer only.
- **Mapping** through Live's own mapping (abletonMapper).
- **It installs itself** from TouchDesigner.
- It runs on Live 11.
