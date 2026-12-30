// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * Parts of Ableton Live to place on a surface: its clips, its arrangement, the steps of the
 * clip that is open, the device that is selected, its mixer. Each fills the place it
 * is given, shows what fits there, and has arrows to go to the rest.
 *
 *     const block = new BLOCKS.clips(live);
 *     place.append(block.element);
 */
import { Pads } from "./pads.js";
import { Tile } from "./tile.js";
import { Timeline, section, written } from "./timeline.js";
import { chosen, drumPads, follow, hex, intervals, lookOf, mixerParameter, noteName, parametersOf, put } from "./live.js";

const OPENED = "/live/view/detail_clip";    // the clip open in Live
const SELECTED = "/live/view/selected_track";
const make = (tag, className = "", text = "") => Object.assign(document.createElement(tag), { className, textContent: text });
const between = (low, high, value) => Math.max(low, Math.min(high, Math.floor(value)));

/** What the blocks share: a bar with a title and arrows, what they listen to, and being made again when their size changes. */
class Block {
  #stops = []; #size = ""; #timer; #change;
  builds = 0;

  constructor(live) {
    style();
    this.live = live;
    this.element = make("div", "block");
    this.bar = make("div", "bar");
    this.title = make("span", "title");
    this.body = make("div", "body");
    this.arrows = Object.fromEntries([["left", "\u25c0"], ["right", "\u25b6"], ["up", "\u25b2"], ["down", "\u25bc"]].map(([name, sign]) => {
      const button = make("button", "", sign);
      button.ariaLabel = name;
      return [name, button];
    }));
    this.bar.append(this.title, ...Object.values(this.arrows));
    this.element.append(this.bar, this.body);
    this.#change = ({ detail }) => this.changed(detail);
    live.addEventListener("change", this.#change);
    this.observer = new ResizeObserver(([{ contentRect: { width, height } }]) => {
      const size = `${Math.round(width)} ${Math.round(height)}`;
      if (size === this.#size || !width || !height) return;
      const first = !this.#size;
      this.#size = size;
      clearTimeout(this.#timer);
      if (first) this.build(); else this.#timer = setTimeout(() => this.build(), 150);
    });
    this.observer.observe(this.body);
  }

  get room() { return { width: this.body.clientWidth, height: this.body.clientHeight }; }

  listen(address, call) {
    const stop = this.live.listen(address, call);
    this.#stops.push(stop);
    return stop;
  }

  /** listen(), for a choice this page can make too: the selected track, the open clip. */
  follow(address, call) { this.#stops.push(follow(this.live, address, call)); }

  /** Listens to nothing more; gives the number of this build, for what comes back late to know that it is late. */
  clear() {
    for (const stop of this.#stops.splice(0)) stop();
    return ++this.builds;
  }

  onclear(call) { this.#stops.push(call); }

  /** {left, right, up, down}: what each arrow does; the others are not shown. */
  go(now) {
    for (const [name, button] of Object.entries(this.arrows)) {
      button.hidden = !(name in now);
      button.disabled = !now[name];
      button.onclick = now[name] || null;
    }
  }

  remove() {
    clearTimeout(this.#timer);
    this.clear();
    this.observer.disconnect();
    this.live.removeEventListener("change", this.#change);
    this.element.remove();
  }

  changed() {}
  build() {}
}

const SET = /^\/(live(\/(tracks|scenes)(\/\d+)?)?)?$/, DEVICES = /\/devices|^\/(live(\/tracks(\/\d+)?)?)?$/;

/** Four groups of pads: the main one, one beside it, one under it, and the corner. */
class PadBlock extends Block {
  constructor(live) {
    super(live);
    this.press = {};
    for (const name of ["pads", "side", "foot", "corner"]) {
      const element = make("div", name);
      this.body.append(element);
      this[name] = new Pads(element, { slide: name === "pads", press: (x, y, first) => this.press[name]?.(x, y, first) });
    }
  }

  clear() { this.press = {}; return super.clear(); }
}

const RECORDS = "#ff3b30";                 // a clip that Live records into

/** The clips: tracks from left to right, scenes from top to bottom, as in Live. Touching the name of a track selects it. */
class Clips extends PadBlock {
  track = 0; scene = 0; #known = new Map();

  constructor(live) {
    super(live);
    this.element.classList.add("clips");
    this.title.textContent = "Clips";
    this.opens = make("button", "opens", "Edit a clip");
    this.opens.onclick = () => this.#opening(this.opens.ariaPressed !== "true");
    this.title.after(this.opens);
    this.#opening(false);
    const head = make("div", "head");
    this.body.append(head);
    this.head = new Pads(head, { press: x => this.press.head?.(x) });
  }

  #opening(on) {                            // the next clip touched is opened, not launched
    this.opens.ariaPressed = on;
    this.opens.textContent = on ? "Cancel" : "Edit a clip";
    this.title.textContent = on ? "Touch the clip to edit" : "Clips";
    this.element.classList.toggle("opening", on);
  }

  changed(paths) {
    if (!paths.some(path => SET.test(path))) return;
    this.#known.clear();
    this.build();
  }

  #exists(address) {
    if (!this.#known.has(address)) this.#known.set(address, this.live.description(address).then(name => name !== undefined, () => false));
    return this.#known.get(address);
  }

  async build() {
    const mine = this.clear(), { width, height } = this.room, { live, pads, side, foot, corner } = this;
    const columns = between(1, 16, (width - 76) / 84), heads = height > 200, rows = between(1, 16, (height - (heads ? 84 : 44)) / 48);
    this.element.classList.toggle("headless", !heads);
    const count = (kind, first, n) => Promise.all(Array.from({ length: n + 1 }, (_, i) => this.#exists(`/live/${kind}/${first + i}`)));
    const [tracks, scenes] = await Promise.all([count("tracks", this.track, columns), count("scenes", this.scene, rows)]);
    if (mine !== this.builds) return;
    if (!tracks[0] && this.track) { this.track = Math.max(0, this.track - columns); return this.build(); }
    if (!scenes[0] && this.scene) { this.scene = Math.max(0, this.scene - rows); return this.build(); }
    const go = (what, by) => () => { this[what] = Math.max(0, this[what] + by); this.build(); };
    this.go({ left: this.track && go("track", -columns), right: tracks[columns] && go("track", columns),
              up: this.scene && go("scene", -rows), down: scenes[rows] && go("scene", rows) });
    this.listen("/live/tempo", bpm => this.element.style.setProperty("--beat", `${60 / bpm}s`));
    pads.size(columns, rows);
    side.size(1, rows);
    foot.size(columns, 1);
    this.head.size(columns, 1);
    corner.size(1, 1);
    corner.show(0, 0, { text: "Stop all" });
    for (let x = 0; x < columns; x++) {
      if (tracks[x]) this.#column(x, `/live/tracks/${this.track + x}`, rows, scenes);
      else {
        foot.show(x, 0, { disabled: true });
        this.head.show(x, 0, { disabled: true });
        for (let y = 0; y < rows; y++) pads.show(x, y, { disabled: true });
      }
    }
    for (let y = 0; y < rows; y++) if (scenes[y]) this.#scenePad(y); else side.show(0, y, { disabled: true });
    this.press.pads = async (x, y, first) => {
      if (!first) return;                   // a finger that slides launches nothing more
      const slot = `/live/tracks/${this.track + x}/clip_slots/${this.scene + y}`;
      if (this.opens.ariaPressed !== "true") return live.set(`${slot}/fire`);
      const [has, midi] = await Promise.all([`${slot}/has_clip`, `${slot}/clip/is_midi_clip`].map(at => live.get(at).catch(() => false)));
      if (has) {
        this.#opening(false);
        put(live, OPENED, `${slot}/clip`);
      }
      this.element.dispatchEvent(new CustomEvent("clipopen", { bubbles: true, detail: { has: !!has, midi: !!midi } }));
    };
    this.press.head = x => put(live, SELECTED, `/live/tracks/${this.track + x}`);
    this.press.side = (x, y) => live.set(`/live/scenes/${this.scene + y}/fire`);
    this.press.foot = x => live.set(`/live/tracks/${this.track + x}/stop_all_clips`);
    this.press.corner = () => live.set("/live/stop_all_clips");
  }

  #column(x, track, rows, scenes) {         // a track: its clips, and its stop pad with its name and its level
    const { live, pads, foot, scene } = this, slots = [], state = { playing: -1, fired: -1, name: "", color: "#808080", level: 0, selected: false };
    const paint = y => {
      const slot = slots[y], n = scene + y;
      if (!slot) return;
      const playing = slot.has && n === state.playing;
      pads.show(x, y, slot.has
        ? { color: slot.records ? RECORDS : slot.color, level: playing ? 1 : 0.42, text: slot.records ? `\u25cf ${slot.name || "Rec"}` : slot.name,
            blink: n === state.fired, progress: playing && !slot.records ? slot.progress : 0,
            label: `${slot.name || "clip"}, ${state.name}${slot.records ? ", recording" : playing ? ", playing" : ""}` }
        : { label: `empty, ${state.name}`, blink: n === state.fired });
    };
    const paintFoot = () => foot.show(x, 0, { color: state.color, level: 0.3, text: this.element.classList.contains("headless") ? `\u25a0 ${state.name}` : "\u25a0", progress: state.level,
                                              blink: state.fired === -2, label: `stop ${state.name}` });
    const paintHead = () => this.head.show(x, 0, { color: state.color, level: state.selected ? 1 : 0.35, text: state.name,
                                                  label: `select ${state.name}${state.selected ? ", selected" : ""}` });
    const quiet = slot => { for (const stop of slot.follows.splice(0)) stop(); slot.progress = 0; slot.records = false; };
    const follow = y => {                   // where the clip that plays is, in its loop
      const slot = slots[y], at = `${track}/clip_slots/${scene + y}/clip`;
      if (!slot) return;
      quiet(slot);
      if (!slot.has || state.playing !== scene + y) return;
      let start = 0, end = 0;
      slot.follows.push(live.listen(`${at}/loop_start`, v => { start = v; }), live.listen(`${at}/loop_end`, v => { end = v; }),
                        live.listen(`${at}/is_recording`, on => { slot.records = !!on; paint(y); }),
                        live.listen(`${at}/playing_position`, v => { slot.progress = end > start ? (v - start) / (end - start) : 0; paint(y); }));
    };
    for (let y = 0; y < rows; y++) {
      if (!scenes[y]) { pads.show(x, y, { disabled: true }); continue; }
      const at = `${track}/clip_slots/${scene + y}`, slot = slots[y] = { has: false, color: "#808080", name: "", progress: 0, records: false, own: [], follows: [] };
      const end = () => { for (const stop of slot.own.splice(0)) stop(); quiet(slot); };
      this.onclear(end);
      this.listen(`${at}/has_clip`, has => {
        if (has === slot.has) return;
        slot.has = has;
        end();
        if (has) slot.own.push(live.listen(`${at}/clip/color`, rgb => { slot.color = hex(rgb); paint(y); }),
                               live.listen(`${at}/clip/name`, name => { slot.name = name; paint(y); }));
        follow(y);
        paint(y);
      });
      paint(y);
    }
    this.listen(`${track}/playing_slot_index`, n => {
      const before = state.playing;
      state.playing = n;
      for (const y of [before - scene, n - scene]) { follow(y); paint(y); }
    });
    this.listen(`${track}/fired_slot_index`, n => {
      const before = state.fired;
      state.fired = n;
      paint(before - scene);
      paint(n - scene);
      paintFoot();
    });
    this.listen(`${track}/name`, name => { state.name = name; paintFoot(); paintHead(); });
    this.follow(SELECTED, at => { state.selected = at === track; paintHead(); });
    this.listen(`${track}/color`, rgb => { state.color = hex(rgb); paintFoot(); paintHead(); });
    this.listen(`${track}/output_meter_level`, level => { state.level = level; paintFoot(); });
  }

  #scenePad(y) {
    const n = this.scene + y, at = `/live/scenes/${n}`, state = { name: "", fired: false };
    const paint = () => this.side.show(0, y, { level: 0.25, text: `\u25b6 ${state.name || n + 1}`, blink: state.fired, label: `scene ${state.name || n + 1}` });
    this.listen(`${at}/name`, name => { state.name = name; paint(); });
    this.listen(`${at}/is_triggered`, on => { state.fired = on; paint(); });
  }
}

/**
 * The arrangement: the locators as large buttons, then the tracks along the time. Touching a locator goes there, as Live
 * quantizes it; the ruler, at once. A finger that slides moves the view, two zoom. Touching a clip opens it in Live.
 * Add scenes: the scenes take the place of the locators, and one that is touched is written after the last clip.
 */
class Arrangement extends Block {
  track = 0; #heard = []; #marks = []; #times = []; #waits = -1; #clock = null; #frame = 0;

  constructor(live) {
    super(live);
    this.element.classList.add("arrangement");
    const button = (name, sign, act) => {
      const made = Object.assign(make("button", "", sign), { ariaLabel: name, onclick: act });
      this.arrows.left.before(made);
      return made;
    };
    this.adds = button("Add scenes", "Add scenes", () => this.#compose(this.adds.ariaPressed !== "true"));
    this.adds.ariaPressed = false;
    this.loop = button("Loop", "Loop", () => put(live, "/live/loop", this.loop.ariaPressed !== "true"));
    this.out = button("Farther", "\u2212", () => { this.line.zoom(1 / 2); this.#bounds(); });
    this.in = button("Nearer", "+", () => { this.line.zoom(2); this.#bounds(); });
    const parts = Object.fromEntries(["marks", "scenes", "corner", "side", "line"].map(name => [name, make("div", name)]));
    this.body.append(...Object.values(parts));
    this.marks = parts.marks;
    this.scenes = parts.scenes;
    this.corner = new Pads(parts.corner, { press: () => {       // what the Session took over goes back to the arrangement
      live.set("/live/back_to_arranger", false);
      this.#back(false);
    } });
    this.side = new Pads(parts.side, { press: (x, y) => this.shown[y] && put(live, SELECTED, this.shown[y]) });
    this.line = new Timeline(parts.line, {
      seek: beat => {
        live.set("/live/current_song_time", beat);
        if (!this.#clock?.playing) live.set("/live/start_time", beat);      // where Play starts from
        this.#moved(beat, true);
      },
      mark: n => this.#jump(n),
      open: (row, n) => {
        if (n >= 0) put(live, OPENED, `${this.shown[row]}/arrangement_clips/${n}`);
        put(live, SELECTED, this.shown[row]);
      } });
    parts.line.addEventListener("pointerup", () => this.#bounds());
    this.shown = [];
  }

  changed(paths) {
    if (paths.some(path => /^\/(live(\/(tracks|cue_points)(\/\d+)?)?)?$/.test(path))) this.build();
    if (this.adds.ariaPressed === "true" && paths.some(path => /^\/(live(\/scenes(\/\d+)?)?)?$/.test(path))) this.#compose(true);
  }

  async #compose(on) {
    const { live } = this;
    this.adds.ariaPressed = on;
    this.adds.textContent = on ? "Done" : "Add scenes";
    this.element.classList.toggle("composing", on);
    for (const stop of this.#heard.splice(0)) stop();
    if (!on) return this.scenes.replaceChildren();
    const turn = this.#heard, all = await this.#all("scenes"), full = new Set();
    if (this.adds.ariaPressed !== "true" || turn.length) return;        // another one was faster
    const hear = (address, call) => turn.push(live.listen(address, call));
    const add = async (button, scenes) => {
      button.disabled = true;               // one touch, one time: a long scene takes a moment
      if (scenes.length > 1) await live.set("/live/begin_undo_step");
      for (const at of scenes) await live.set(`${at}/duplicate_to_arrangement`);
      if (scenes.length > 1) await live.set("/live/end_undo_step");
      this.line.zoom(1e-6);                 // what was added is at the end
      this.#bounds();
      setTimeout(shown, 400);
    };
    const made = scenes => {
      const button = make("button");
      button.append(make("i"), make("span"));
      Object.assign(button, { disabled: true, onclick: () => add(button, scenes()) });
      return button;
    };
    const named = (button, text, label) => { button.lastChild.textContent = text; button.ariaLabel = label; };
    const every = made(() => all.filter(at => full.has(at))), each = all.map(at => made(() => [at]));
    const shown = () => { every.disabled = !full.size; each.forEach((button, i) => { button.disabled = !full.has(all[i]); }); };
    named(every, "All, in order", "add all the scenes to the arrangement, in order");
    each.forEach((button, i) => {
      hear(`${all[i]}/name`, text => { const name = text || `Scene ${i + 1}`; named(button, name, `add ${name} to the arrangement`); });
      hear(`${all[i]}/color`, rgb => { button.style.borderLeft = `6px solid ${hex(rgb)}`; });
      hear(`${all[i]}/is_empty`, empty => { full[empty ? "delete" : "add"](all[i]); shown(); });     // a clip can come while it is shown
    });
    this.scenes.replaceChildren(every, ...each);
  }

  #bounds() { this.out.disabled = this.line.whole; this.in.disabled = this.line.nearest; }

  #back(on) { this.corner.show(0, 0, on ? { color: "#ff5a36", level: 1, text: "Back", label: "back to the arrangement" } : { disabled: true }); }

  #jump(n) {
    const { at } = this.#times[n];
    this.live.set(`${at}/jump`);
    this.#waits = n;                        // it blinks until Live is there
    this.#paint();
  }

  async #all(kind) {                        // the numbered things of the set, by their addresses
    const found = [];
    for (let there = true; there;) {
      const some = Array.from({ length: 32 }, (_, i) => `/live/${kind}/${found.length + i}`);
      const known = await Promise.all(some.map(at => this.live.description(at).then(name => name !== undefined, () => false)));
      found.push(...some.filter((_, i) => known[i]));
      there = known.at(-1);
    }
    return found;
  }

  async build() {
    const mine = this.clear(), { height } = this.room, { live, line, side } = this;
    const [all, cues] = await Promise.all([this.#all("tracks"), this.#all("cue_points")]);
    const groups = await Promise.all(all.map(at => live.get(`${at}/is_foldable`).catch(() => false)));    // a group has no clip of its own
    if (mine !== this.builds) return;
    const tracks = all.filter((_, i) => !groups[i]), most = between(1, 24, (height - (cues.length ? 100 : 48)) / 34);
    this.track = Math.max(0, Math.min(this.track, tracks.length - most));
    const go = by => () => { this.track += by; this.build(); };
    if (tracks.length > most) this.go({ up: this.track && go(-most), down: this.track + most < tracks.length && go(most) }); else this.go({});
    this.shown = tracks.slice(this.track, this.track + most);
    this.element.classList.toggle("unmarked", !cues.length);
    this.corner.size(1, 1);
    this.#back(false);
    side.size(1, Math.max(1, this.shown.length));

    const rows = this.shown.map(() => ({ color: "#808080", spans: [] })), s = { opened: "", num: 4, den: 4, loop: { from: 0, to: 0, on: false }, last: 0 };
    const show = () => line.set({ rows });
    this.shown.forEach((at, y) => {
      const own = { name: "", selected: false };
      const paint = () => side.show(0, y, { color: rows[y].color, level: own.selected ? 1 : 0.35, text: own.name, label: `select ${own.name}` });
      this.listen(`${at}/name`, name => { own.name = name; paint(); });
      this.listen(`${at}/color`, rgb => { rows[y].color = hex(rgb); paint(); show(); });
      this.follow(SELECTED, now => { own.selected = now === at; paint(); });
      this.listen(`${at}/arrangement`, text => {
        rows[y].spans = spans(text).map((span, n) => ({ ...span, chosen: s.opened === `${at}/arrangement_clips/${n}` }));
        show();
        ends();
      });
    });
    this.follow(OPENED, now => {
      s.opened = now;
      rows.forEach(({ spans }, y) => spans.forEach((span, n) => { span.chosen = now === `${this.shown[y]}/arrangement_clips/${n}`; }));
      show();
    });
    const bar = () => s.num * 4 / s.den;
    const ends = () => {                    // a little after the last thing there is, at a bar
      const last = Math.max(s.last, ...rows.flatMap(({ spans }) => spans.map(({ to }) => to)), ...this.#times.map(({ time }) => time + bar()));
      this.end = Math.max(8, Math.ceil(last / bar() - 1e-6)) * bar();
      line.set({ end: this.end, bar: bar() });
      this.#bounds();
    };
    this.listen("/live/last_event_time", beats => { s.last = beats; ends(); });
    this.listen("/live/signature_numerator", n => { s.num = n; ends(); this.#title(bar(), 4 / s.den); });
    this.listen("/live/signature_denominator", n => { s.den = n; ends(); this.#title(bar(), 4 / s.den); });
    const looped = () => { line.set({ loop: { ...s.loop } }); this.loop.ariaPressed = s.loop.on; };
    let length = 0;
    this.follow("/live/loop", on => { s.loop.on = !!on; looped(); });
    this.listen("/live/loop_start", beats => { s.loop.from = beats; s.loop.to = beats + length; looped(); });
    this.listen("/live/loop_length", beats => { length = beats; s.loop.to = s.loop.from + beats; looped(); });
    this.listen("/live/back_to_arranger", on => this.#back(!!on));

    this.#marks = cues.map((at, n) => {
      const button = make("button"), one = { at, time: 0, name: "", button };
      button.append(make("i"), make("span"));
      this.listen(`${at}/time`, time => { one.time = time; sorted(); });
      this.listen(`${at}/name`, name => { one.name = name; button.lastChild.textContent = name; button.ariaLabel = `go to ${name}`; sorted(); });
      return one;
    });
    const sorted = () => {                  // Live gives them in the order they were made
      this.#times = [...this.#marks].sort((a, b) => a.time - b.time);
      this.#times.forEach(({ button }, n) => { button.onclick = () => this.#jump(n); });
      if (this.#times.some(({ button }, n) => this.marks.children[n] !== button)) this.marks.replaceChildren(...this.#times.map(({ button }) => button));
      line.set({ marks: this.#times.map(({ time, name }) => ({ time, name })) });
      ends();
      this.#paint();
    };
    this.#waits = -1;
    this.marks.replaceChildren();
    if (cues.length) sorted(); else { this.#times = []; line.set({ marks: [] }); }

    const clock = this.#clock = { heard: performance.now(), position: this.#clock?.position ?? 0, playing: false, bpm: 120, bar: bar(), beat: 1 };
    this.listen("/live/tempo", bpm => { clock.bpm = bpm; this.element.style.setProperty("--beat", `${60 / bpm}s`); });
    this.listen("/live/is_playing", on => { clock.playing = !!on; this.#run(); });
    this.listen("/live/current_song_time", beats => this.#moved(beats));
    this.onclear(() => { cancelAnimationFrame(this.#frame); this.#frame = 0; });
    line.draw();
    this.#paint();
  }

  #title(bar, beat) { Object.assign(this.#clock ?? {}, { bar, beat }); this.#paint(); }

  #moved(beats, go = false) {
    const clock = this.#clock;
    if (!clock) return;
    Object.assign(clock, { position: beats, heard: performance.now() });
    this.line.at(beats, { go });
    this.#paint();
    this.#run();
  }

  /** Between two positions Live tells, the playhead goes on at the tempo: for a quarter of a second, then it waits for the next. */
  #run() {
    if (this.#frame || !this.#clock.playing) return;
    const next = () => {
      this.#frame = 0;
      const { position, heard, bpm, playing } = this.#clock, since = performance.now() - heard;
      if (!playing || since > 250) return;
      this.line.at(position + since * bpm / 60000);
      this.#frame = requestAnimationFrame(next);
    };
    this.#frame = requestAnimationFrame(next);
  }

  #paint() {                                // the title, and the locator one is after
    const { position, bar, beat, playing } = this.#clock ?? { position: 0, bar: 4, beat: 1 };
    const { n, progress } = section(this.#times, position, this.end ?? 0), title = `Arrangement  ${written(position, bar, beat)}`;
    if (this.title.textContent !== title) this.title.textContent = title;
    if (this.#waits >= 0 && (n === this.#waits && progress < 0.5 || !playing)) this.#waits = -1;
    this.#times.forEach(({ button }, i) => {
      if (i === n && button.ariaCurrent !== "true") {       // in sight, without moving the page
        const { marks } = this;
        if (button.offsetLeft < marks.scrollLeft || button.offsetLeft + button.offsetWidth > marks.scrollLeft + marks.clientWidth) marks.scrollLeft = button.offsetLeft - 40;
      }
      button.ariaCurrent = i === n;
      button.classList.toggle("blink", i === this.#waits);
      button.firstChild.style.transform = `scaleX(${i === n ? progress : 0})`;
    });
  }

  remove() { for (const stop of this.#heard.splice(0)) stop(); super.remove(); this.line.remove(); }
}

const spans = text => {
  try {
    return JSON.parse(text).clips.map(({ name, start_time, end_time, color, muted }) => ({ from: start_time, to: end_time, name, color: hex(color), dim: !!muted }));
  } catch { return []; }
};

const STEP = 0.25;                          // a sixteenth, in beats
const parse = text => { try { return JSON.parse(text).notes; } catch { return []; } };

/** The notes of the clip open in Live: a sixteenth per column, a pitch or a drum pad per row. */
class Steps extends PadBlock {
  clip = ""; page = 0; low = null; #drums = new Map();

  constructor(live) {
    super(live);
    this.element.classList.add("steps");
    this.note = make("p", "note");
    this.body.append(this.note);
  }

  changed(paths) {
    if (!paths.some(path => DEVICES.test(path))) return;
    this.#drums.clear();
    this.build();
  }

  #drumsOf(clip) {
    const track = clip.replace(/\/(clip_slots|arrangement_clips)\/.*/, "");
    if (!this.#drums.has(track)) this.#drums.set(track, drumPads(this.live, track).catch(() => new Map()));
    return this.#drums.get(track);
  }

  async build(clip) {
    const mine = this.clear(), { width, height } = this.room, { live, pads, side, foot, corner } = this;
    clip ??= await chosen(live, OPENED).catch(() => "") ?? "";
    if (mine !== this.builds) return;
    this.follow(OPENED, address => { if (address !== clip) this.build(address); });
    if (clip !== this.clip) Object.assign(this, { clip, page: 0, low: null });
    const read = name => live.get(`${clip}/${name}`).catch(() => undefined);
    const first = address => new Promise(done => {      // its first value; the listeners below build again if it changes
      this.listen(address, done);
      setTimeout(() => live.get(address).then(done, () => done()), 1000);     // a page one left listens to nothing, and can ask
    });
    const [midi, start, end, scaled, root, scale, text, drums] = clip ? await Promise.all([
      ...["is_midi_clip", "loop_start", "loop_end"].map(name => first(`${clip}/${name}`)),
      ...["scale_mode", "root_note", "scale_intervals"].map(name => first(`/live/${name}`)), read("notes"), this.#drumsOf(clip)]) : [];
    if (mine !== this.builds) return;
    this.element.classList.toggle("none", !midi);
    this.title.textContent = "Steps";
    if (clip && midi === undefined) {       // not an audio clip: no answer yet
      this.go({});
      this.note.textContent = "Waiting for the clip\u2026";
      return this.listen(`${clip}/is_midi_clip`, () => this.build(clip));
    }
    if (!midi) {
      this.go({});
      this.note.textContent = clip ? "The clip open in Live is an audio clip: open a MIDI clip."
        : "Open a MIDI clip in Live, or an empty slot of a MIDI track. From Clips: touch Edit a clip, then the clip.";
      return;
    }
    const columns = width < 600 ? 8 : 16, most = between(3, 16, (height - 44) / 44);
    const pages = Math.max(1, Math.ceil((end - start) / STEP / columns - 1e-6));
    this.page = Math.min(this.page, pages - 1);
    const origin = start + this.page * columns * STEP, s = { notes: parse(text), color: "#808080", now: -1, at: 0, playing: false };
    const inside = !drums.size && scaled && intervals(scale), used = p => s.notes.some(n => n.pitch === p);
    // the pads of a Drum Rack, or the scale of the set; and what the clip plays outside them
    const pitches = Array.from({ length: 128 }, (_, p) => p)
      .filter(p => used(p) || (drums.size ? drums.has(p) : !inside || inside.includes((p - root + 120) % 12)));
    const rows = Math.min(most, pitches.length), named = p => drums.get(p) ?? noteName(p);
    this.low ??= s.notes.length ? Math.min(...s.notes.map(n => n.pitch)) : drums.size ? 0 : 36 + (inside ? root : 0);
    const bottom = Math.min(Math.max(0, pitches.findIndex(p => p >= this.low)), pitches.length - rows), pitch = y => pitches[bottom + rows - 1 - y];
    const go = (what, by) => () => {
      if (what === "page") this.page += by;
      else this.low = pitches[Math.min(Math.max(0, bottom + by), pitches.length - rows)];
      this.build(clip);
    };
    this.go({ left: this.page && go("page", -1), right: this.page < pages - 1 && go("page", 1),
              up: bottom < pitches.length - rows && go("low", rows - 1), down: bottom && go("low", 1 - rows) });
    pads.size(columns, rows);
    side.size(1, rows);
    foot.size(Math.min(pages, 16), 1);
    corner.size(1, 1);
    corner.show(0, 0, { disabled: true });
    for (let y = 0; y < rows; y++) side.show(0, y, { text: named(pitch(y)),
      level: drums.size ? (drums.has(pitch(y)) ? 0.25 : 0) : (pitch(y) - (inside ? root : 0) + 120) % 12 ? 0 : 0.35 });

    const cell = (x, y) => {                // the notes that start in a pad
      const from = origin + x * STEP, p = pitch(y);
      return s.notes.filter(n => n.pitch === p && n.start_time >= from - 1e-3 && n.start_time < from + STEP - 1e-3);
    };
    const paint = x => {
      const from = origin + x * STEP, off = from > end - 1e-3;
      for (let y = 0; y < rows; y++) {
        const here = cell(x, y)[0], p = pitch(y), now = x === s.now, label = `${named(p)}, step ${this.page * columns + x + 1}`;
        const held = !here && s.notes.some(n => n.pitch === p && n.start_time < from && n.start_time + n.duration > from + 1e-3);
        pads.show(x, y, off ? { disabled: true }
          : here ? { color: now ? "#ffffff" : s.color, level: now ? 1 : here.mute ? 0.2 : 0.35 + 0.65 * here.velocity / 127, label: `${label}, on` }
          : held ? { color: s.color, level: 0.22, label }
          : { color: "#ffffff", level: now ? 0.2 : x % 4 ? 0 : 0.05, label });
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
        if (mine === this.builds && !own && now !== undefined) { s.notes = parse(now); paintAll(); }
      }, 400);
    };
    this.onclear(() => clearTimeout(own));
    this.listen("/live/is_playing", on => { s.playing = on; });
    this.listen(`${clip}/notes`, text => { if (!own) { s.notes = parse(text); paintAll(); } });
    this.listen(`${clip}/color`, rgb => { s.color = hex(rgb); paintAll(); paintFoot(); });
    this.listen(`${clip}/name`, name => { this.title.textContent = name || "Steps"; });
    this.listen(`${clip}/playing_position`, position => {
      s.at = position - start;
      const now = position > 0 || s.playing ? Math.floor((position - origin) / STEP + 1e-3) : -1, before = s.now;
      paintFoot();
      if (now === before) return;
      s.now = now;
      if (before >= 0 && before < columns) paint(before);
      if (now >= 0 && now < columns) paint(now);
    });
    for (const [name, value] of [["loop_start", start], ["loop_end", end]]) this.listen(`${clip}/${name}`, v => { if (v !== value) this.build(clip); });
    for (const [name, value] of [["scale_mode", scaled], ["root_note", root], ["scale_intervals", scale]])
      this.listen(`/live/${name}`, v => { if (v !== value) this.build(clip); });
    let adding = true;
    this.press.pads = (x, y, begins) => {   // a finger that slides goes on as it began: it adds, or it takes away
      const here = cell(x, y);
      if (begins) adding = !here.length;
      if (adding === !!here.length) return;
      if (adding) s.notes.push({ pitch: pitch(y), start_time: origin + x * STEP, duration: STEP, velocity: 100 });
      else s.notes = s.notes.filter(n => !here.includes(n));
      paintAll();
      write();
    };
    this.press.foot = x => { this.page = x; this.build(clip); };
    paintAll();
    paintFoot();
  }
}

/** Tiles in rows; the ones that are not shown are not listened to. */
class TileBlock extends Block {
  #tiles = [];
  tile(address, look, parent = this.body) {
    const tile = new Tile(this.live, address, look);
    this.#tiles.push(tile);
    parent.append(tile.element);
    return tile;
  }
  clear() {
    for (const tile of this.#tiles.splice(0)) tile.remove();
    this.body.replaceChildren();
    return super.clear();
  }
}

/** The device selected in Live: as many of its parameters as fit, and the next ones with the arrows. */
class Device extends TileBlock {
  device = ""; bank = 0;

  constructor(live) {
    super(live);
    this.element.classList.add("device");
    this.body.classList.add("as-dial");
  }

  changed(paths) { if (this.device && paths.some(path => this.device.startsWith(path) || path.startsWith(this.device))) this.build(); }

  async build(track) {
    const mine = this.clear(), { live } = this, { width, height } = this.room;
    const late = () => mine !== this.builds;
    track ??= await chosen(live, SELECTED).catch(() => "") ?? "";
    const device = track && await live.get(`${track}/view/selected_device`).catch(() => "") || "";
    if (late()) return;
    this.follow(SELECTED, now => { if (now !== track) this.build(now); });
    if (track) this.listen(`${track}/view/selected_device`, now => { if (now !== device) this.build(track); });
    if (track) this.listen(`${track}/color`, rgb => this.element.style.setProperty("--color", hex(rgb)));
    if (device !== this.device) Object.assign(this, { device, bank: 0 });
    this.title.textContent = "Device";
    this.go({});
    if (!device) return this.body.append(make("p", "note", "Click a device in Live."));
    const parameters = (await parametersOf(live, device).catch(() => [])).slice(1);
    const most = { columns: between(1, 12, width / 120), rows: between(1, 12, height / 72) };
    let columns = most.columns, rows = most.rows, best = Infinity;
    for (let c = 1; c <= most.columns; c++) {           // all of them if they fit, each about square, with few places left empty
      const r = Math.max(1, Math.ceil(parameters.length / c)), left = 1 - parameters.length / (c * r);
      const shape = Math.abs(Math.log(width / c / (height / r) / 1.2)) + 1.5 * left;
      if (r <= most.rows && shape < best) [columns, rows, best] = [c, r, shape];
    }
    const size = columns * rows, banks = Math.max(1, Math.ceil(parameters.length / size));
    this.bank = Math.min(this.bank, banks - 1);
    const shown = parameters.slice(this.bank * size, (this.bank + 1) * size), looks = await Promise.all(shown.map(parameter => lookOf(live, parameter)));
    if (late()) return;
    const go = by => () => { this.bank += by; this.build(); };
    if (banks > 1) this.go({ left: this.bank && go(-1), right: this.bank < banks - 1 && go(1) });
    this.body.style.gridTemplate = `repeat(${rows}, minmax(0, 1fr)) / repeat(${columns}, minmax(0, 1fr))`;
    shown.forEach(({ address }, i) => this.tile(address, looks[i]));
    let names = ["", ""];
    const title = () => { this.title.textContent = `${names.filter(Boolean).join(", ")}${banks > 1 ? `  ${this.bank + 1}/${banks}` : ""}`; };
    this.listen(`${track}/name`, name => { names[0] = name; title(); });
    this.listen(`${device}/name`, name => { names[1] = name; title(); });
  }
}

/** The mixer: as many tracks as fit, then the returns and the main track. Touching the name of one selects it. */
class Mixer extends TileBlock {
  track = 0;

  constructor(live) {
    super(live);
    this.element.classList.add("mixer");
    this.title.textContent = "Mixer";
  }

  changed(paths) { if (paths.some(path => /^\/(live(\/(tracks|return_tracks)(\/\d+)?)?)?$/.test(path))) this.build(); }

  async #strips() {                         // every strip of the set, by its address
    const is = address => this.live.description(address).then(name => name !== undefined, () => false);
    const all = async (kind, step) => {
      const found = [];
      for (let there = true; there;) {
        const some = Array.from({ length: step }, (_, i) => `/live/${kind}/${found.length + i}`), known = await Promise.all(some.map(is));
        found.push(...some.filter((_, i) => known[i]));
        there = known.at(-1);
      }
      return found;
    };
    const main = "/live/master_track", [tracks, returns, has] = await Promise.all([all("tracks", 32), all("return_tracks", 13), is(main)]);
    return [...tracks, ...returns, ...has ? [main] : []];
  }

  async build() {
    const mine = this.clear(), { live } = this, { width, height } = this.room, strips = await this.#strips();
    if (mine !== this.builds) return;
    const columns = between(1, 24, width / 76);
    this.track = Math.max(0, Math.min(this.track, strips.length - columns));
    const go = by => () => { this.track += by; this.build(); };
    if (strips.length > columns) this.go({ left: this.track && go(-columns), right: this.track + columns < strips.length && go(columns) }); else this.go({});
    this.body.style.gridTemplate = `minmax(0, 1fr) / repeat(${columns}, minmax(0, 1fr))`;
    for (const at of strips.slice(this.track, this.track + columns)) {
      const strip = make("div", "strip"), name = make("button", "name"), main = at === "/live/master_track";
      strip.append(name);
      this.body.append(strip);
      name.onclick = () => put(live, SELECTED, at);
      this.follow(SELECTED, now => { name.ariaPressed = now === at; });
      this.listen(`${at}/name`, text => { name.textContent = name.title = text; });
      this.listen(`${at}/color`, rgb => strip.style.setProperty("--color", hex(rgb)));
      this.#fill(strip, at, main, height).catch(() => {});
    }
  }

  async #fill(strip, at, main, height) {
    const mine = this.builds, mixer = `${at}/mixer_device`, volume = make("div", "volume as-fader"), pan = make("div", "pan as-dial"), switches = make("div", "switches");
    if (height > 250) strip.append(pan);
    strip.append(volume, switches);
    const place = async (leaf, name, parent) => {
      const { address, look } = mixerParameter(mixer, leaf, name), enabled = await this.live.get(`${mixer}/${leaf}/is_enabled`).catch(() => undefined);
      if (mine === this.builds) this.tile(address, { ...look, disabled: enabled === false }, parent);
    };
    const all = [place("volume", "", volume)];
    if (height > 250) all.push(place("panning", "Pan", pan));
    const signs = main ? [] : [["mute", "Mute"], ["solo", "Solo"], ...(at.startsWith("/live/tracks/") ? [["arm", "Arm"]] : [])];
    all.push(...signs.slice(0, height > 340 ? 3 : height > 180 ? 1 : 0).map(async ([leaf, sign]) => {
      const place = make("div");
      switches.append(place);               // in this order, whichever answers first
      if (await this.live.get(`${at}/${leaf}`).catch(() => undefined) === undefined) place.remove();    // a track that cannot be armed
      else if (mine === this.builds) this.tile(`${at}/${leaf}`, { name: sign, choices: [{ value: false, label: "" }, { value: true, label: "" }] }, place);
    }));
    await Promise.all(all);
  }
}

export const BLOCKS = { clips: Clips, arrangement: Arrangement, steps: Steps, device: Device, mixer: Mixer };

let styled = false;

function style() {
  if (styled) return;
  styled = true;
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(`
    .block { min-width: 0; min-height: 0; display: flex; flex-direction: column; gap: 4px; overflow: hidden; }
    .block > .bar { flex: none; display: flex; gap: 4px; align-items: center; height: 36px; background: #111113; }
    .block > .bar > .title { flex: 1; min-width: 0; padding: 0 10px; font-weight: 600; white-space: pre; overflow: hidden; text-overflow: ellipsis; }
    .block > .bar > button { flex: none; min-height: 36px; height: 36px; min-width: 44px; padding: 0 10px; border: 0; border-radius: 0; background: #1d1d21; color: inherit; font: inherit; cursor: pointer; touch-action: manipulation; }
    .block > .bar > button:disabled { color: #45454b; cursor: default; }
    .block > .bar > button[aria-pressed=true] { background: #f0efec; color: #000; }
    .block > .body { flex: 1; min-height: 0; min-width: 0; display: grid; gap: 4px; }
    .block .note { grid-area: 1 / 1 / -1 / -1; margin: auto; padding: 12px; max-width: 30em; text-align: center; color: #9b9a97; }
    .block.clips > .body { grid-template: "head ." 36px "pads side" minmax(0, 1fr) "foot corner" 40px / minmax(0, 1fr) 72px; }
    .block.clips.headless > .body { grid-template: "pads side" minmax(0, 1fr) "foot corner" 40px / minmax(0, 1fr) 72px; }
    .block.clips.headless .head { display: none; } .block .body > .head { grid-area: head; }
    .block .head .pad > span { white-space: nowrap; text-overflow: ellipsis; }
    .block.opening > .bar { background: #ff5a36; color: #000; } .block.opening > .bar > .opens { color: #000; }
    .block.opening > .bar > button:not(.opens) { display: none; }
    .block.steps > .body { grid-template: "side pads" minmax(0, 1fr) "corner foot" 40px / 72px minmax(0, 1fr); }
    .block.steps:not(.none) .note, .block.steps.none .pads { display: none; }
    .block .pads.pads { min-width: 0; }
    .block .body > .pads:nth-child(1) { grid-area: pads; } .block .body > .side { grid-area: side; }
    .block .body > .foot { grid-area: foot; } .block .body > .corner { grid-area: corner; }
    .block .foot .pad > span { white-space: nowrap; text-overflow: ellipsis; }
    .block.arrangement > .body { grid-template: "corner marks" 48px "side line" minmax(0, 1fr) / 72px minmax(0, 1fr); }
    .block.arrangement.unmarked > .body { grid-template-rows: 0 minmax(0, 1fr); row-gap: 0; } .block.arrangement.unmarked .marks, .block.arrangement:not(.composing) .scenes, .block.arrangement.composing .marks { display: none; }
    .block.arrangement.composing > .body { grid-template-rows: 48px minmax(0, 1fr); row-gap: 4px; }
    .block.arrangement .title { font-variant-numeric: tabular-nums; }
    .block .body > :is(.marks, .scenes) { grid-area: marks; display: flex; gap: 4px; min-width: 0; overflow-x: auto; scrollbar-width: none; overscroll-behavior-x: contain; position: relative; }
    .block :is(.marks, .scenes) > button { position: relative; flex: 1 0 104px; min-width: 0; padding: 0 10px; border: 0; border-radius: 0; overflow: hidden; background: #26262b; color: #f0efec; font: inherit; font-weight: 600; text-align: left; cursor: pointer; touch-action: pan-x; -webkit-touch-callout: none; }
    .block :is(.marks, .scenes) > button > i { position: absolute; inset: 0; transform-origin: left; background: #000; opacity: .16; pointer-events: none; }
    .block :is(.marks, .scenes) > button > span { position: relative; display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .block .scenes > button:disabled { opacity: .35; cursor: default; }
    .block .marks > button[aria-current=true] { background: #f0efec; color: #000; }
    .block .marks > button.blink { animation: pad-blink var(--beat, .5s) steps(2, jump-none) infinite; }
    .block .body > .line { grid-area: line; } .block.arrangement .side { padding-top: 44px; gap: 2px; }
    .block.arrangement .side .pad { padding: 0 6px; } .block.arrangement .side .pad > span { inset: 5px 6px; font-size: 12px; white-space: nowrap; text-overflow: ellipsis; }
    .block.mixer .strip { min-width: 0; min-height: 0; display: flex; flex-direction: column; gap: 2px; }
    .block.mixer .strip > .name { flex: none; min-width: 0; min-height: 36px; padding: 0 6px; border: 0; border-radius: 0; font: inherit; font-size: 13px; text-align: left; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: pointer; touch-action: manipulation; color: #f0efec; background: color-mix(in srgb, var(--color, #9b9a97) 35%, #1d1d21); }
    .block.mixer .strip > .name[aria-pressed=true] { color: #000; background: var(--color, #9b9a97); font-weight: 600; }
    .block.mixer .volume { flex: 1; min-height: 0; display: grid; } .block.mixer .pan { flex: none; height: 76px; display: grid; }
    .block.mixer .switches { flex: none; display: grid; gap: 2px; } .block.mixer .switches > div { display: grid; height: 38px; }
    .block.mixer .switches .tile { padding: 10px 6px; }`);
  document.adoptedStyleSheets.push(sheet);
}
