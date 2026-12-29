# A control app for Live: scope

Status: decided by Julien Bayle on 2026-12-25, but for the app's name.

**What 0.3.0 serves.** The app is the surface, `web/surface.html`, at `/app/`,
on the computer as on a tablet: its pages hold the clips, the steps, the mixer
and the device as blocks (`web/blocks.js`), and it is changed in its Edit mode.
After 0.4.2 it has the arrangement too, with its locators. The button Phone / Tablet
in its top bar opens `/app/tablet`, the addresses to open on
a tablet and their QR codes, the `.local` name first, then the addresses of
the local network, virtual interfaces left out. The surfaces are kept in the
set, at `/live/surfaces`, blocks included. The pages of `examples/web/` stay
examples, outside the app. Until the first tree is built, the device answers
503 with `Retry-After: 1`, the app included. The rest of this page is the scope as
decided before the code.

## The goal

Open an address on a tablet and control the Live set that is open: mixer,
clips and scenes, devices, transport. Free, MIT, with no companion program on
the computer: LiveOSCQuery itself serves the app. Every device describes
itself, from what Live says of its parameters, so that a plug-in or a Max for
Live device nobody made a template for has its controls too.

First a web app, then iOS and Android from the same code.

**Order.** The known defects and 0.2.0 came first: 0.2.0 was released on
2026-12-25, before any line of the app.

## What exists already

- `examples/web/mixer.html` (0.1.4): faders, meters, mute, solo, transport and
  tempo, one file, no library. It was used against Live on macOS, on
  the same computer. It has not been used on a tablet yet.
- Other apps do part of this. [touchAble Pro](https://apps.apple.com/app/id1205967746)
  is paid and needs its server on the computer.
  [Grip](https://apps.apple.com/us/app/apple-store/id6758132290) is free and
  needs Grip Desktop. [7III Tap](https://apps.apple.com/app/id6499097273)
  says it needs no extra software. "No companion program" is therefore not
  unique; open source, nothing to install on the tablet, and devices that
  describe themselves are, as far as this search went (App Store pages and a
  web search, not a full survey).

## The first version

| | In | Not in the first version |
| :- | :- | :- |
| Transport | play, stop, session record, tempo, tap, metronome, undo, redo | arrangement view, locators |
| Mixer | volume, pan, sends, mute, solo, arm, meters, colours, returns, main | crossfader, routing |
| Clips and scenes | a grid that scrolls, clip names and colours, playing and triggered states, launch, stop, scene launch, stop all | creating, moving, recording options, waveforms |
| Devices | the device selected in Live, or one picked in the app; its parameters with name, text value, list of values, on/off; pages of 8 | hand-made templates, rack chains, drum pads |
| Everywhere | multitouch, reconnection by itself, tablet and phone | browser, user layouts, piano roll |

The piano roll stays out even though 0.2.0 reads and writes a clip's notes: it
is an editor, a project of its own.

## How the script serves the app

### The address

The OSCQuery server gives every path a meaning: `GET /live/tempo` is an
address of the tree. The app must not take one.

**Decided: the same port, under `/app/`.** `/app/` is answered before the
tree is looked at, is never in the tree, and nothing in the tree may be named
`app`. `HOST_INFO`, the tree, `LISTEN` and every existing client are
unchanged. The page and the data have the same origin, one port goes through
the firewall, and the address to type is `http://192.0.2.10:7120/app/`.

| Alternative | Why not |
| :- | :- |
| A port of its own, 7122 | nothing to reserve in the tree; but a second port to configure, to find taken, and to explain |
| `/index.html?HTML`, as [VDMX does](https://docs.vidvox.net/vdmx/vdmx_oscquery) | precedent in OSCQuery; but hard to type, and one file only |
| `/` answers the app to a browser and JSON to the others, by `Accept` | the shortest address; but one path with two answers, and reading the tree in a browser is lost. Could be added later as a redirect |

### The files

The files are read into memory when the script starts, from a fixed list made
at packaging. A request is looked up in that list; no path given by a client
ever reaches the disk, so there is no path to escape from. A budget is set for
the total, 300 KB proposed (the release zip is 1.3 MB). The first load is a
few files, sent once.

Python runs inside Live: serving must not be felt. To measure in Live before
release: the tick of Live and the audio while three tablets load the app.

### Security

Two defects were fixed before this: any web page could use the device
(0.1.2), and a page under a domain name leading to the computer could read it
(0.1.4). Serving a page ourselves must reopen neither. What stays and what is
added:

1. **The `Origin` and `Host` checks stay as they are for every page**, and
   `/app/` goes through them too.
2. **One rule is added.** Opened by name, `http://liveoscquery-<computer>.local:7120/app/`,
   the page loads but its WebSocket is refused today: `Host` accepts a `.local`
   name, `Origin` does not (checked in the code of 0.2.0). Proposed: an `Origin`
   is accepted if it is the very host and port of the request's `Host` header,
   once that `Host` has been accepted. A foreign domain name still fails at
   `Host`, so the 0.1.4 hole stays closed. The tests of both defects are
   extended to the new rule and must fail without it.
3. **A name in a set is text, never HTML.** The page now has the device's own
   origin, so a track named `<script>` in a set received from someone else
   would act with its rights. No `innerHTML` from a value, a test with hostile
   names, and a `Content-Security-Policy` that allows the app's own files
   only, no inline script, no frame.
4. **No `Access-Control-Allow-Origin`** on the app's files, and
   `X-Content-Type-Options: nosniff` on every answer.
5. **`"network": "this machine"` also closes the app**, and a setting turns
   the app off alone.

**What this changes for the user, said plainly:** LiveOSCQuery has no
authentication. Until now one needed an OSC tool to control Live; with the
app, anyone on the same Wi-Fi with a browser and the address can. See
decision 2.

## One code for the web, iOS and Android

**Decided: plain JavaScript modules, no framework, no build step**, then
[Capacitor](https://capacitorjs.com) around the same files for the stores.

- The file served is the file in the repository: readable, no compiled output
  to trust or to commit, no npm for whoever installs the script.
- Three layers from the first day: `web/oscquery.js` (connection, OSC, tree,
  subscriptions; knows nothing of Live), `web/live.js` (what a track, a clip
  and a device are), `web/ui/` (what is seen).
- The folder is `web/`: `app/` is already the script's Python.

| Alternative | For | Against |
| :- | :- | :- |
| TypeScript, Svelte or Preact, Vite | types, components, easier to grow | a build, dependencies to follow, output to ship in the zip |
| React Native, Flutter | closer to native controls | a second app beside the web one: the opposite of one code |
| Tauri 2 | small, desktop too | its mobile side is younger than Capacitor's |
| Swift and Kotlin | the best feel | three codes |

If plain JavaScript becomes painful (the device view is where it would show),
moving to TypeScript with a build is possible without changing the layers.

### What a browser on a tablet refuses us

The page is served over plain `http`, on a local address. Browsers then
withhold what they reserve to
[secure contexts](https://developer.mozilla.org/docs/Web/Security/Secure_Contexts/features_restricted_to_secure_contexts):

- **Keeping the screen on** (Screen Wake Lock). On the web the user sets the
  tablet's auto-lock to "never"; the app says so. The store apps do it
  themselves.
- **Service workers.** No use without Live, which has no meaning here anyway.
- **A risk to check first:** a developer
  [reports](https://developer.apple.com/forums/thread/811063) that on iPadOS 26
  a local web app's unencrypted WebSocket closes after about a second, on one
  server and not on another, with no answer from Apple on the page read. If it
  happens here, the web version on iPad is in question. This is why step 1
  below exists.

`https` with a certificate made by the script is not proposed: every browser
would show a warning to every user.

### What the stores ask

- **iOS**: the local network permission, `_oscjson._tcp` declared to find Live
  by itself, an exception for unencrypted local connections, and the origin
  `capacitor://localhost`, which LiveOSCQuery answers since 0.4.0.
- **Android**: `ACCESS_LOCAL_NETWORK` asked at run time once the app targets
  [Android 17](https://developer.android.com/privacy-and-security/local-network-permission),
  unencrypted local traffic allowed, the shell served over `http://localhost`,
  which LiveOSCQuery accepts.
- **Apple's review** refuses repackaged websites (guideline 4.2), and has
  refused apps that need another one installed (4.2.3). Finding Live by itself
  and a **demonstration set built in the app**, usable with no computer, answer
  both, and let anyone try it.
- **Google Play**: a personal account created after 13 November 2023 must run a
  [closed test](https://support.google.com/googleplay/android-developer/answer/14151465)
  with 12 testers for 14 days first.
- **Versions**: a store app meets scripts older and newer than itself. The
  script must publish its version, and the app say plainly "update
  LiveOSCQuery".

## What LiveOSCQuery needs that it does not have

| # | Need | Today |
| :- | :- | :- |
| 1 | Serve `/app/` | nothing is served but the tree |
| 2 | Accept its own origin by `.local` name; `capacitor://localhost` | done: the first in 0.3.0, the second in 0.4.0 |
| 3 | Publish its version to clients | in Live's log only, to confirm |
| 4 | Show the address to open | not shown. Proposed: `http://localhost:7120/app/` opened on the computer shows the address and a QR code for the tablet |
| 5 | One Undo for one gesture | on `void/undo`, not released: a parameter's `begin_gesture` opens an undo step held by the script, closed at the last `end_gesture`, or by the script after 5 s with no write. In Live, 50 writes of a volume in a gesture: 1 Undo, three runs of three; without a gesture, as before, 3 to 13 ([checks/undo.md](checks/undo.md)). The app sends `begin_gesture` when a finger lands and `end_gesture` when it lifts. Limit: what another client writes during a gesture enters the same step |
| 6 | A device's main parameters first | parameters come in Live's order. To look at: the banks Live defines for its own controllers |
| 7 | An access code (decision 2), before step 5 | none |

**Already there:** reading many values on the WebSocket without one HTTP
request each, colours, names, `playing_slot_index` and `fired_slot_index` to
follow a grid without one listener per clip, `value_text`, `value_items` and
the selection (0.2.0).

**Measured** on 0.2.0, outside Live, on a fake set of 64 tracks, client on the
same machine: the names, colours and states of an 8 by 8 grid, 192 requests,
0.65 s; four values of 64 tracks, 256 requests, 0.92 s. Acceptable to open, too
slow to scroll: the app reads on the WebSocket and keeps what it has read. To
measure again in Live and over Wi-Fi.

## Decisions

| # | Question | Decided 2026-12-25 | What depends on it |
| :- | :- | :- | :- |
| 1 | Where is the app served? | `/app/` on port 7120 | step 2, and the address everyone will type |
| 2 | Must a tablet give a code? | yes for the public release: a code carried by the QR code, or typed once. It stops a passer-by with a browser, not a native OSC client | how open Live is on a shared Wi-Fi |
| 3 | Is the app served without asking? | yes, with a setting to turn it off | the "nothing to do" promise |
| 4 | Plain JavaScript, or TypeScript with a build? | plain JavaScript | everything written from step 2 |
| 5 | One repository or two? | the web app here, in `web/`; the store shells in a second one | releases: the script and its app always match |
| 6 | Its name | **open**, to choose before step 6. "Live" and "Ableton" are Ableton's: the name should stand without them, with "for Ableton Live" as a description | stores, icon, page |
| 7 | Free on the stores too? | yes | |
| 8 | Which tablet decides? | the author's iPad first, then a phone, then one Android tablet | what "works" means |

## Steps, each one delivered by itself

| Step | Delivered | Done when |
| :- | :- | :- |
| 0. Defects and 0.2.0 | LiveOSCQuery 0.2.0 | released on 2026-12-25; what is not tried is listed in the README, Status |
| 1. The tablet answers | a page of measurements, no new code: today's mixer on the iPad | 30 minutes connected in Safari and from the home screen, with the round trip measured and the feel of a fader judged by Julien Bayle. If the WebSocket falls, the order of the next steps is discussed again |
| 2. The script serves the app | LiveOSCQuery 0.3.0, with the mixer at `/app/` | an iPad opens the address with nothing else running, by IP and by name; the tests of the two security defects pass, extended; a hostile track name shows as text |
| 3. Clips and scenes | a release | on a real set, a clip launched on the tablet plays, one launched in Live lights up on the tablet, and scrolling 64 tracks stays fluid |
| 4. Devices | a release | selecting any device in Live, a plug-in and a Max for Live device included, shows its parameters with Live's own text; one gesture is one Undo, or the limit is written |
| 5. Ready for a stage | the first public version of the app | two hours with a real set, Wi-Fi cut and back, Live restarted, three tablets, no fault heard in the audio; the code of decision 2 |
| 6. iOS | a TestFlight build, then the App Store | finds Live by itself; the built-in demonstration works with no computer |
| 7. Android | a closed test, then Google Play | the same |

Steps 3 and 4 can be swapped. Nothing after step 2 is needed for step 2 to be
useful.
