// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * What the pages know of Ableton Live, over an OSCQuery client (oscquery.js):
 * the parameters of a device, the pads of a Drum Rack, the scale of the set.
 */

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
    return new Map(pads.filter(([note, name]) => name && name !== noteName(note)).sort(([a], [b]) => a - b));   // an empty pad has its note's name
  }
  return new Map();
}

const SCALES = {
  "Major": [0, 2, 4, 5, 7, 9, 11], "Minor": [0, 2, 3, 5, 7, 8, 10], "Dorian": [0, 2, 3, 5, 7, 9, 10],
  "Mixolydian": [0, 2, 4, 5, 7, 9, 10], "Lydian": [0, 2, 4, 6, 7, 9, 11], "Phrygian": [0, 1, 3, 5, 7, 8, 10],
  "Locrian": [0, 1, 3, 5, 6, 8, 10], "Whole Tone": [0, 2, 4, 6, 8, 10], "Minor Blues": [0, 3, 5, 6, 7, 10],
  "Minor Pentatonic": [0, 3, 5, 7, 10], "Major Pentatonic": [0, 2, 4, 7, 9],
  "Harmonic Minor": [0, 2, 3, 5, 7, 8, 11], "Melodic Minor": [0, 2, 3, 5, 7, 9, 11],
};

/** The intervals of a scale of Live, from its root; undefined for one that is not known here. */
export const intervals = name => SCALES[name];
