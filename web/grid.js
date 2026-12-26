// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * The set under your fingers, on a grid of pads: launch clips and scenes, then
 * draw the steps of the MIDI clip open in Live while it plays. Above them, the
 * device selected in Live, eight parameters at a time. The page is grid.html.
 */
import { OSCQuery } from "./oscquery.js";
import { Pads } from "./pads.js";
import { Tile } from "./tile.js";
import { deviceHost, drumPads, hex, intervals, lookOf, noteName, parametersOf } from "./live.js";

const $ = id => document.getElementById(id);
const say = text => { $("message").textContent = text; $("message").hidden = !text; $("main").hidden = !!text; };

// The computer that runs Live: the one that serves this page, or ?host=192.0.2.10
const HOST = deviceHost();
const live = new OSCQuery(HOST, { linger: 20000 });    // from one view to the other and back, at once
const OPENED = "/live/view/detail_clip";    // the clip open in Live
const room = () => ({ width: document.body.clientWidth, height: document.body.clientHeight - ($("strip").hidden ? 0 : $("strip").offsetHeight) });

let view, stops = [], builds = 0;           // what the pads show, and what it listens to
const listen = (address, call) => stops.push(live.listen(address, call));
const press = {};                           // what a touch does, for each group of pads: set by the view
const make = (id, slide) => new Pads($(id), { slide, press: (x, y, first) => press[id]?.(x, y, first) });
const [pads, side, foot, corner] = [make("pads", true), make("side"), make("foot"), make("corner")];

function clear() {
  for (const stop of stops.splice(0)) stop();
  for (const id in press) delete press[id];
  return ++builds;
}

function arrows(now) {                      // {left, right, up, down}: what each does, or nothing
  for (const id of ["left", "right", "up", "down"]) {
    $(id).disabled = !now[id];
    $(id).onclick = now[id] || null;
  }
}

// ---- Clips: the tracks from left to right, the scenes from top to bottom, as in Live

const clips = {
  track: 0, scene: 0,                       // the first ones shown
  known: new Map(),                         // which tracks and scenes there are, until Live changes them
  async build() {
    const mine = clear(), { width, height } = room();
    const columns = Math.max(3, Math.min(8, Math.floor((width - 100) / 88))), rows = Math.max(3, Math.min(8, Math.floor((height - 116) / 60)));
    $("main").className = "clips";
    $("title").textContent = "";
    $("open").hidden = false;
    const exists = address => {
      if (!this.known.has(address)) this.known.set(address, live.get(`${address}/name`).then(name => name !== undefined, () => false));
      return this.known.get(address);
    };
    const count = (kind, first, n) => Promise.all(Array.from({ length: n + 1 }, (_, i) => exists(`/live/${kind}/${first + i}`)));
    const [tracks, scenes] = await Promise.all([count("tracks", this.track, columns), count("scenes", this.scene, rows)]);
    if (mine !== builds) return;
    if (!tracks[0] && this.track) { this.track = Math.max(0, this.track - columns); return this.build(); }
    if (!scenes[0] && this.scene) { this.scene = Math.max(0, this.scene - rows); return this.build(); }
    const go = (what, by) => () => { this[what] = Math.max(0, this[what] + by); this.build(); };
    arrows({ left: this.track && go("track", -columns), right: tracks[columns] && go("track", columns),
             up: this.scene && go("scene", -rows), down: scenes[rows] && go("scene", rows) });
    say("");
    pads.size(columns, rows);
    side.size(1, rows);
    foot.size(columns, 1);
    corner.size(1, 1);
    corner.show(0, 0, { text: "Stop all" });
    for (let x = 0; x < columns; x++) {
      if (tracks[x]) this.column(x, `/live/tracks/${this.track + x}`, rows, scenes);
      else {
        foot.show(x, 0, { disabled: true });
        for (let y = 0; y < rows; y++) pads.show(x, y, { disabled: true });
      }
    }
    for (let y = 0; y < rows; y++) if (scenes[y]) this.scenePad(y); else side.show(0, y, { disabled: true });
    press.pads = async (x, y, first) => {
      if (!first) return;                   // a finger that slides launches nothing more
      const slot = `/live/tracks/${this.track + x}/clip_slots/${this.scene + y}`;
      if ($("open").ariaPressed !== "true") return live.set(`${slot}/fire`);
      $("open").ariaPressed = false;
      await live.set(OPENED, `${slot}/clip`);
      for (let i = 0; i < 20 && await live.get(OPENED) !== `${slot}/clip`; i++) await new Promise(done => setTimeout(done, 50));
      if (mine === builds) show(steps);     // an empty slot: Live keeps the clip it had
    };
    press.side = (x, y) => live.set(`/live/scenes/${this.scene + y}/fire`);
    press.foot = x => live.set(`/live/tracks/${this.track + x}/stop_all_clips`);
    press.corner = () => live.set("/live/stop_all_clips");
  },
  column(x, track, rows, scenes) {          // a track: its clips, and its stop pad with its name and its level
    const slots = [], state = { playing: -1, fired: -1, name: "", color: "#808080", level: 0 };
    const paint = y => {
      const slot = slots[y], n = this.scene + y;
      if (!slot) return;
      const playing = slot.has && n === state.playing;
      pads.show(x, y, slot.has
        ? { color: slot.color, level: playing ? 1 : 0.42, text: slot.name, blink: n === state.fired, progress: playing ? slot.progress : 0,
            label: `${slot.name || "clip"}, ${state.name}${playing ? ", playing" : ""}` }
        : { label: `empty, ${state.name}`, blink: n === state.fired });
    };
    const paintFoot = () => foot.show(x, 0, { color: state.color, level: 0.3, text: `\u25a0 ${state.name}`, progress: state.level,
                                              blink: state.fired === -2, label: `stop ${state.name}` });
    for (let y = 0; y < rows; y++) {
      if (!scenes[y]) { pads.show(x, y, { disabled: true }); continue; }
      const at = `${track}/clip_slots/${this.scene + y}`, slot = slots[y] = { has: false, color: "#808080", name: "", progress: 0, stops: [] };
      const end = () => { for (const stop of slot.stops.splice(0)) stop(); };
      stops.push(end);
      listen(`${at}/has_clip`, has => {
        if (has === slot.has) return;
        slot.has = has;
        end();
        if (has) slot.stops.push(live.listen(`${at}/clip/color`, rgb => { slot.color = hex(rgb); paint(y); }),
                                 live.listen(`${at}/clip/name`, name => { slot.name = name; paint(y); }));
        this.follow(slot, at, false);
        follow(y);
        paint(y);
      });
      paint(y);
    }
    const follow = y => { if (slots[y]) this.follow(slots[y], `${track}/clip_slots/${this.scene + y}`,
                                                    slots[y].has && state.playing === this.scene + y, () => paint(y)); };
    listen(`${track}/playing_slot_index`, n => {
      const before = state.playing;
      state.playing = n;
      for (const y of [before - this.scene, n - this.scene]) { follow(y); paint(y); }
    });
    listen(`${track}/fired_slot_index`, n => {
      const before = state.fired;
      state.fired = n;
      paint(before - this.scene);
      paint(n - this.scene);
      paintFoot();
    });
    listen(`${track}/name`, name => { state.name = name; paintFoot(); });
    listen(`${track}/color`, rgb => { state.color = hex(rgb); paintFoot(); });
    listen(`${track}/output_meter_level`, level => { state.level = level; paintFoot(); });
  },
  follow(slot, at, on, paint) {             // where a clip that plays is, in its loop
    if (on === !!slot.end) return;
    if (!on) { slot.end(); slot.end = null; slot.progress = 0; return; }
    let start = 0, end = 0;
    const own = [live.listen(`${at}/clip/loop_start`, v => { start = v; }), live.listen(`${at}/clip/loop_end`, v => { end = v; }),
                 live.listen(`${at}/clip/playing_position`, v => { slot.progress = end > start ? (v - start) / (end - start) : 0; paint(); })];
    slot.end = () => { for (const stop of own) stop(); };
    slot.stops.push(() => { slot.end?.(); slot.end = null; });
  },
  scenePad(y) {
    const at = `/live/scenes/${this.scene + y}`, state = { name: "", fired: false };
    const paint = () => side.show(0, y, { level: 0.25, text: `\u25b6 ${state.name || this.scene + y + 1}`, blink: state.fired,
                                          label: `scene ${state.name || this.scene + y + 1}` });
    listen(`${at}/name`, name => { state.name = name; paint(); });
    listen(`${at}/is_triggered`, on => { state.fired = on; paint(); });
  },
};

// ---- Steps: the notes of the clip open in Live, a sixteenth per column, a pitch or a drum pad per row

const STEP = 0.25;

const steps = {
  clip: "", page: 0, low: null,             // the clip, the group of columns shown, the pitch of the row at the bottom
  drums: new Map(),                         // track -> the pads of its Drum Rack, until Live changes them
  drumsOf(clip) {
    const track = clip.replace(/\/clip_slots\/.*/, "");
    if (!this.drums.has(track)) this.drums.set(track, drumPads(live, track).catch(() => new Map()));
    return this.drums.get(track);
  },
  async build(clip) {
    const mine = clear(), { width, height } = room();
    $("open").hidden = true;
    clip ??= await live.get(OPENED).catch(() => "") ?? "";
    if (mine !== builds) return;
    listen(OPENED, address => { if (address !== clip) this.build(address); });
    if (clip !== this.clip) Object.assign(this, { clip, page: 0, low: null });
    const read = name => live.get(`${clip}/${name}`).catch(() => undefined);
    const first = address => new Promise(done => {      // its first value; the listeners below rebuild all if it changes
      listen(address, done);
      setTimeout(done, 1000);
    });
    const [midi, start, end, scaled, root, scale, text, drums] = clip ? await Promise.all([
      ...["is_midi_clip", "loop_start", "loop_end"].map(name => first(`${clip}/${name}`)),
      ...["scale_mode", "root_note", "scale_intervals"].map(name => first(`/live/${name}`)), read("notes"), this.drumsOf(clip)]) : [];
    if (mine !== builds) return;
    $("title").textContent = "";
    if (!midi) {
      arrows({});
      return say(clip ? "The clip open in Live is an audio clip: open a MIDI clip." :
        "Open a MIDI clip in Live: double-click it, or an empty slot of a MIDI track. Here, touch Open in Clips, then the clip.");
    }
    say("");
    const columns = width < 760 ? 8 : 16, most = Math.max(5, Math.min(12, Math.floor((height - 116) / 52)));
    const pages = Math.max(1, Math.ceil((end - start) / STEP / columns - 1e-6));
    this.page = Math.min(this.page, pages - 1);
    const origin = start + this.page * columns * STEP, s = { notes: parse(text), color: "#808080", now: -1, at: 0 };
    const inside = !drums.size && scaled && intervals(scale), used = p => s.notes.some(n => n.pitch === p);
    // the pads of a Drum Rack, or the scale of the set; and what the clip plays outside them
    const pitches = Array.from({ length: 128 }, (_, p) => p)
      .filter(p => used(p) || (drums.size ? drums.has(p) : !inside || inside.includes((p - root + 120) % 12)));
    const rows = Math.min(most, pitches.length);        // a rack of a few pads: larger ones
    const named = p => drums.get(p) ?? noteName(p);
    this.low ??= s.notes.length ? Math.min(...s.notes.map(n => n.pitch)) : drums.size ? 0 : 36 + (inside ? root : 0);
    let bottom = Math.min(Math.max(0, pitches.findIndex(p => p >= this.low)), pitches.length - rows);
    const pitch = y => pitches[bottom + rows - 1 - y];
    const go = (what, by) => () => {
      if (what === "page") this.page += by;
      else this.low = pitches[Math.min(Math.max(0, bottom + by), pitches.length - rows)];
      this.build(clip);
    };
    arrows({ left: this.page && go("page", -1), right: this.page < pages - 1 && go("page", 1),
             up: bottom < pitches.length - rows && go("low", rows - 1), down: bottom && go("low", 1 - rows) });
    $("main").className = "steps";
    pads.size(columns, rows);
    side.size(1, rows);
    foot.size(Math.min(pages, 16), 1);
    corner.size(1, 1);
    corner.show(0, 0, { disabled: true });
    for (let y = 0; y < rows; y++) side.show(0, y, { level: drums.size ? (drums.has(pitch(y)) ? 0.25 : 0) : (pitch(y) - (inside ? root : 0) + 120) % 12 ? 0 : 0.35,
                                                     text: named(pitch(y)) });

    const cell = (x, y) => {                // the notes that start in a pad
      const from = origin + x * STEP, p = pitch(y);
      return s.notes.filter(n => n.pitch === p && n.start_time >= from - 1e-3 && n.start_time < from + STEP - 1e-3);
    };
    const paint = x => {
      const from = origin + x * STEP, off = from > end - 1e-3;
      for (let y = 0; y < rows; y++) {
        const here = cell(x, y)[0], p = pitch(y), now = x === s.now;
        const held = !here && s.notes.some(n => n.pitch === p && n.start_time < from && n.start_time + n.duration > from + 1e-3);
        const name = `${named(p)}, step ${this.page * columns + x + 1}`;
        pads.show(x, y, off ? { disabled: true }
          : here ? { color: now ? "#ffffff" : s.color, level: now ? 1 : here.mute ? 0.2 : 0.35 + 0.65 * here.velocity / 127, label: `${name}, on` }
          : held ? { color: s.color, level: 0.22, label: name }
          : { color: "#ffffff", level: now ? 0.2 : x % 4 ? 0 : 0.05, label: name });
      }
    };
    const paintAll = () => { for (let x = 0; x < columns; x++) paint(x); };
    const paintFoot = () => {
      for (let i = 0; i < foot.columns; i++) {
        const played = s.at / (columns * STEP) - i;
        foot.show(i, 0, { color: s.color, level: i === this.page ? 0.7 : 0.2, text: String(i + 1), label: `steps, part ${i + 1}`,
                          progress: played >= 0 && played < 1 ? played : 0 });
      }
    };
    let own = 0;                            // while one draws, Live's answers are a step behind: they wait
    const write = () => {
      live.set(`${clip}/notes`, JSON.stringify({ notes: s.notes }));
      clearTimeout(own);
      own = setTimeout(async () => {
        own = 0;
        const now = await read("notes");
        if (mine === builds && !own && now !== undefined) { s.notes = parse(now); paintAll(); }
      }, 400);
    };
    stops.push(() => clearTimeout(own));
    listen(`${clip}/notes`, text => { if (!own) { s.notes = parse(text); paintAll(); } });
    listen(`${clip}/color`, rgb => { s.color = hex(rgb); paintAll(); paintFoot(); });
    listen(`${clip}/name`, name => { $("title").textContent = name; });
    listen(`${clip}/playing_position`, position => {
      s.at = position - start;
      const now = position > 0 || $("play").ariaPressed === "true" ? Math.floor((position - origin) / STEP + 1e-3) : -1, before = s.now;
      paintFoot();
      if (now === before) return;
      s.now = now;
      if (before >= 0 && before < columns) paint(before);
      if (now >= 0 && now < columns) paint(now);
    });
    for (const [name, value] of [["loop_start", start], ["loop_end", end]])
      listen(`${clip}/${name}`, v => { if (v !== value) this.build(clip); });
    for (const [name, value] of [["scale_mode", scaled], ["root_note", root], ["scale_intervals", scale]])
      listen(`/live/${name}`, v => { if (v !== value) this.build(clip); });
    let adding = true;
    press.pads = (x, y, begins) => {        // a finger that slides goes on as it began: it adds, or it takes away
      const here = cell(x, y);
      if (begins) adding = !here.length;
      if (adding === !!here.length) return;
      if (adding) s.notes.push({ pitch: pitch(y), start_time: origin + x * STEP, duration: STEP, velocity: 100 });
      else s.notes = s.notes.filter(n => !here.includes(n));
      paintAll();
      write();
    };
    press.foot = x => { this.page = x; this.build(clip); };
    paintAll();
    paintFoot();
  },
};

const parse = text => { try { return JSON.parse(text).notes; } catch { return []; } };

// ---- The device selected in Live, above the pads

const strip = {
  track: "", device: "", parameters: [], bank: 0, tiles: [], stops: [], own: [], builds: 0,
  start() {
    live.listen("/live/view/selected_track", track => {
      for (const stop of this.stops.splice(0)) stop();
      this.track = track;
      this.show("");
      if (!track) return;
      this.stops.push(live.listen(`${track}/view/selected_device`, device => this.show(device)),
                      live.listen(`${track}/color`, rgb => $("strip").style.setProperty("--color", hex(rgb))));
    });
  },
  async show(device, again = false) {
    if (device === this.device && !again) return;
    const mine = ++this.builds, kept = device === this.device ? this.bank : 0;
    this.device = device;
    for (const stop of this.own.splice(0)) stop();
    const [name, parameters] = device ? await Promise.all([live.get(`${device}/name`), parametersOf(live, device)]).catch(() => [""]) : [""];
    if (mine !== this.builds) return;       // another one was clicked meanwhile
    Object.assign(this, { name, parameters: (parameters ?? []).slice(1), bank: kept });      // the first one is the device's on and off
    if (device) this.own.push(live.listen(`${device}/name`, text => { this.name = text; this.title(); }));
    this.turn();
  },
  title() {
    const size = this.size, banks = Math.ceil(this.parameters.length / size);
    $("bank").textContent = this.device ? `${this.name}${banks > 1 ? ` ${this.bank + 1}/${banks}` : ""}` : "no device";
    $("bank").ariaLabel = banks > 1 ? `${this.name}, next parameters, ${this.bank + 1} of ${banks}` : $("bank").textContent;
  },
  get size() { const width = document.body.clientWidth; return width < 600 ? 3 : width < 1000 ? 4 : 8; },
  async turn() {
    const mine = this.builds, size = this.size;
    $("strip").style.setProperty("--tiles", size);
    this.bank = this.bank * size < this.parameters.length ? this.bank : 0;
    const bank = this.bank, shown = this.parameters.slice(bank * size, (bank + 1) * size);
    this.title();
    const looks = await Promise.all(shown.map(parameter => lookOf(live, parameter)));
    if (mine !== this.builds || bank !== this.bank || size !== this.size) return;
    for (const tile of this.tiles.splice(0)) tile.remove();
    if ($("strip").hidden) return;          // nothing is listened to that is not shown
    this.tiles = shown.map(({ address }, i) => new Tile(live, address, looks[i]));
    $("bank").before(...this.tiles.map(tile => tile.element));
  },
};

// ---- The header, and the connection

function show(next) {
  view = next;
  $("clips").ariaPressed = view === clips;
  $("steps").ariaPressed = view === steps;
  $("open").ariaPressed = false;
  if (live.connected) view.build();
}

$("clips").onclick = () => show(clips);
$("steps").onclick = () => show(steps);
$("open").onclick = () => { $("open").ariaPressed = $("open").ariaPressed !== "true"; };
$("device").onclick = () => {
  $("strip").hidden = !$("strip").hidden;
  $("device").ariaPressed = !$("strip").hidden;
  strip.turn();
  view?.build();
};
$("bank").onclick = () => { strip.bank++; strip.turn(); };
if (document.body.clientHeight < 640) { $("strip").hidden = true; $("device").ariaPressed = false; }
strip.start();
$("undo").onclick = () => live.set("/live/undo");
$("play").onclick = () => {
  const on = $("play").ariaPressed !== "true";
  $("play").ariaPressed = on;             // no echo comes back for one's own write
  live.set(on ? "/live/start_playing" : "/live/stop_playing");
};
live.listen("/live/is_playing", on => { $("play").ariaPressed = on; });
live.listen("/live/tempo", bpm => {
  $("tempo").textContent = bpm.toFixed(2);
  document.documentElement.style.setProperty("--beat", `${60 / bpm}s`);
});
live.addEventListener("open", () => {
  clips.known.clear();
  steps.drums.clear();
  if (strip.device) strip.show(strip.device, true);
  show(view ?? clips);
});     // also when Live starts again, with another set perhaps
const lost = () => { if (!live.connected) { clear(); say(`LiveOSCQuery does not answer on ${HOST}. Open Live, with LiveOSCQuery ` +
                                                         "chosen as a control surface. This page connects by itself."); } };
live.addEventListener("close", lost);
setTimeout(lost, 3000);
live.addEventListener("change", ({ detail }) => {   // tracks or scenes added, removed or moved, devices too
  const device = strip.device;
  if (device && detail.some(path => device.startsWith(path) || path.startsWith(device))) strip.show(device, true);
  if (detail.some(path => /\/devices|^\/(live(\/tracks(\/\d+)?)?)?$/.test(path))) {
    steps.drums.clear();
    if (view === steps) steps.build();
  }
  if (!detail.some(path => /^\/(live(\/(tracks|scenes)(\/\d+)?)?)?$/.test(path))) return;
  clips.known.clear();
  if (view === clips) clips.build();
});
let size = "", timer;
new ResizeObserver(([{ contentRect: r }]) => {
  const now = `${r.width} ${r.height}`;
  if (size && now !== size && live.connected) { clearTimeout(timer); timer = setTimeout(() => { strip.turn(); view?.build(); }, 150); }
  size = now;
}).observe(document.body);
