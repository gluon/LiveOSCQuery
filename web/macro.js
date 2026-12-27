// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * One control that moves several addresses, each over its own part of its range.
 *
 *     new Macro(live, [{ address, look, from: 0, to: 0.6 }, { address, look, from: 1, to: 0 }], { name: "Tension" })
 *
 * `look` is what tile.js wants to know of an address. `from` and `to` are parts of its range, 0 to 1: where it is
 * when the macro is at 0 % and at 100 %, the one above the other as one likes. A macro keeps no value: it shows
 * where its first address is, so that it is right when the page opens, and follows what is moved in Live.
 */
import { Tile } from "./tile.js";

/** Whether a macro can move this: a value between two bounds, a switch or a list. */
export const movable = look => !!look && !look.disabled && !look.pulse && (look.choices ? look.choices.length > 1 : look.high > look.low);

/** The value of a target when the macro is at `at`, 0 to 1. */
export function valueAt({ look, from, to }, at) {
  const part = from + (to - from) * at;
  if (look.choices) return look.choices[Math.round(part * (look.choices.length - 1))].value;
  const value = look.low + (look.high - look.low) * part;
  return look.steps ? Math.round(value) : value;
}

/** Where the macro is, 0 to 1, when a target has this value. */
export function placeOf({ look, from, to }, value) {
  const { choices, low, high } = look;
  const part = choices ? choices.findIndex(choice => choice.value === value) / (choices.length - 1) : (value - low) / (high - low);
  return Math.min(1, Math.max(0, (part - from) / (to - from)));
}

export class Macro {
  #tile;

  constructor(live, targets, look = {}) {
    const moved = targets.filter(({ look }) => movable(look)), ranged = moved.filter(({ from, to }) => from !== to);
    const first = ranged.find(({ look }) => !look.choices && !look.steps) ?? ranged[0], sent = new Map();
    let held = false;
    const all = what => { for (const { look } of moved) if (look[what]) live.set(look[what]); };
    const device = {                        // what the tile takes for its device
      listen: (_, call) => {
        if (first) return live.listen(first.address, value => call(placeOf(first, value) * 100));
        call(0);
        return () => {};
      },
      set: (address, percent) => {
        if (address === "begin" || address === "end") { held = address === "begin"; sent.clear(); return all(address); }
        if (!held) sent.clear();
        for (const target of moved) {
          const value = valueAt(target, percent / 100);
          if (sent.get(target) === value) continue;     // a switch is not written at each image
          sent.set(target, value);
          live.set(target.address, value);
        }
      },
    };
    this.#tile = new Tile(device, "macro", { low: 0, high: 100, unit: " %", begin: "begin", end: "end", disabled: !moved.length, ...look });
    this.element = this.#tile.element;
  }

  remove() { this.#tile.remove(); }
}
