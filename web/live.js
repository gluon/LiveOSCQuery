// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * What the pages know of Ableton Live, over an OSCQuery client (oscquery.js):
 * the parameters of a device, the pads of a Drum Rack, the scale of the set.
 */

/**
 * The device a page talks to, host and port: `?host=` in the page's address
 * (port 7120 if it names none), else the server of the page when LiveOSCQuery
 * serves it (under /app/), else port 7120 of the computer that serves it.
 */
export function deviceHost(where = location) {
  const asked = new URLSearchParams(where.search).get("host");
  if (asked) return /:\d+$/.test(asked) ? asked : `${asked}:7120`;
  return where.pathname.startsWith("/app/") ? where.host : `${where.hostname || "localhost"}:7120`;
}

const value = (node, name) => node?.CONTENTS?.[name]?.VALUE?.[0];

/** "#rrggbb" for a colour of Live, an integer. */
export const hex = rgb => "#" + (rgb & 0xffffff).toString(16).padStart(6, "0");

/** The name of a MIDI note as Live writes it: 60 is C3. */
export const noteName = pitch => "C C# D D# E F F# G G# A A# B".split(" ")[pitch % 12] + (Math.floor(pitch / 12) - 2);

/**
 * The parameters of the device at `address`, in Live's order, each {address, look} for a Tile (tile.js).
 * The first one is Live's on and off of the device.
 */
export async function parametersOf(live, address) {
  const node = await live.node(`${address}/parameters`);
  return Object.entries(node?.CONTENTS ?? {}).sort(([a], [b]) => a - b)
    .map(([n, parameter]) => described(`${address}/parameters/${n}`, parameter));
}

/** The parameter whose value is at `address`, alone, as parametersOf() gives them; undefined if it is not one. */
export async function parameterAt(live, address) {
  if (!address.endsWith("/value")) return undefined;
  const at = address.slice(0, -"/value".length), node = await live.node(at).catch(() => undefined);
  return value(node, "min") === undefined ? undefined : described(at, node);
}

function described(at, parameter) {
  const low = value(parameter, "min"), high = value(parameter, "max"), steps = value(parameter, "is_quantized");
  return { address: `${at}/value`, quantized: `${at}/value_items`, steps, look: {
    name: value(parameter, "name"), low, high, start: value(parameter, "default_value"), steps,
    disabled: value(parameter, "is_enabled") === false,
    // begin and end: automation is written as by hand, and a move is one step to undo
    text: `${at}/value_text`, begin: `${at}/begin_gesture`, end: `${at}/end_gesture` } };
}

/** The volume or the pan of a track, `at` its mixer_device: Live gives them all the same range, nothing has to be asked. */
export function mixerParameter(at, leaf, name) {
  const pan = leaf === "panning";
  return described(`${at}/${leaf}`, { CONTENTS: Object.fromEntries(Object.entries({ name, min: pan ? -1 : 0, max: 1, default_value: pan ? 0 : 0.85,
    is_quantized: false, is_enabled: true }).map(([key, value]) => [key, { VALUE: [value] }])) });
}

/** The look of a parameter of parametersOf(), with the names of its values if it has some. */
export async function lookOf(live, { quantized, steps, look }) {
  if (!steps) return look;
  const names = await live.get(quantized).then(text => JSON.parse(text)).catch(() => []);
  return names.length < 2 ? look : { ...look, choices: names.map((label, i) => ({ value: look.low + i, label })) };
}

/** The pads that hold a sound in the first Drum Rack of a track: Map of MIDI note -> name. Empty if there is none. */
export async function drumPads(live, track) {
  for (let i = 0; i < 8; i++) {             // a rack stands early in the chain
    const at = `${track}/devices/${i}`, can = await live.get(`${at}/can_have_drum_pads`).catch(() => undefined);
    if (can === undefined) break;
    if (!can) continue;
    const pads = Object.values((await live.node(`${at}/drum_pads`).catch(() => undefined))?.CONTENTS ?? {})
      .map(pad => [value(pad, "note"), value(pad, "name")]);
    // an empty pad has its note's name, as Live writes it: C♯-2, with the sharp sign
    return new Map(pads.filter(([note, name]) => name && name.replace(/♯/g, "#") !== noteName(note)).sort(([a], [b]) => a - b));
  }
  return new Map();
}

/** The intervals of the scale of the set, from its root, as /live/scale_intervals gives them (Live 12); undefined if unknown. */
export function intervals(text) {
  try {
    const steps = JSON.parse(text);
    return Array.isArray(steps) && steps.length && steps.every(Number.isInteger) ? steps : undefined;
  } catch { return undefined; }
}

const puts = new WeakMap();                 // client -> Map of address -> {value, at}
const recent = (live, address) => {
  const put = puts.get(live.device ?? live)?.get(address);
  return put && performance.now() - put.at < 500 ? put.value : undefined;
};
const tell = (live, address, value) => live.dispatchEvent(new CustomEvent("put", { detail: { address, value } }));

/** Writes a choice (the selected track, the open clip) that other parts of the same page follow: the device sends a client none of its own writes. */
export function put(live, address, value) {
  live = live.device ?? live;
  if (!puts.has(live)) puts.set(live, new Map());
  puts.get(live).set(address, { value, at: performance.now() });
  live.set(address, value);
  tell(live, address, value);
  setTimeout(async () => {                  // what Live kept, if it is something else
    if (recent(live, address) !== undefined) return;
    const now = await live.get(address).catch(() => undefined);
    if (now !== undefined && now !== value && puts.get(live).get(address).value === value) tell(live, address, now);
  }, 600);
}

/** The value of such an address now: what this page just wrote, before Live has it. */
export const chosen = async (live, address) => recent(live, address) ?? live.get(address);

/** listen(), and what put() writes; on a page one left, once it is back, as for any value. Returns what stops it. */
export function follow(live, address, call) {
  const stop = live.listen(address, value => { const mine = recent(live, address); if (mine === undefined || mine === value) call(value); });
  const heard = ({ detail }) => { if (detail.address === address && !live.paused) call(detail.value); };
  live.addEventListener("put", heard);
  return () => { stop(); live.removeEventListener("put", heard); };
}

/**
 * The client as one control of a page uses it: pause() stops everything the control listens to, and resume() starts
 * it again. A page that is left stays drawn, at no cost for the device, and is there at once when one comes back.
 */
export class Held {
  #calls = new Set(); #paused = false;
  constructor(device) { this.device = device; }

  listen(address, call) {
    const one = { address, call, stop: this.#paused ? null : this.device.listen(address, call) };
    this.#calls.add(one);
    return () => { one.stop?.(); one.stop = null; this.#calls.delete(one); };
  }

  pause() {
    this.#paused = true;
    for (const one of this.#calls) { one.stop?.(); one.stop = null; }
  }

  resume() {
    if (!this.#paused) return;
    this.#paused = false;
    for (const one of [...this.#calls]) if (this.#calls.has(one)) one.stop ??= this.device.listen(one.address, one.call);
  }

  get paused() { return this.#paused; }
  get connected() { return this.device.connected; }
  get(address) { return this.device.get(address); }
  set(address, ...values) { return this.device.set(address, ...values); }
  node(address, attribute) { return this.device.node(address, attribute); }
  description(address) { return this.device.description(address); }
  addEventListener(...all) { this.device.addEventListener(...all); }
  removeEventListener(...all) { this.device.removeEventListener(...all); }
  dispatchEvent(event) { return this.device.dispatchEvent(event); }
}
