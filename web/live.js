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
