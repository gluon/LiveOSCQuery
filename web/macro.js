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

/** Several addresses moved as one, from a place between 0 and 1: what a macro is, and each axis of a pad. */
export class Targets {
  #live; #moved; #first; #sent = new Map(); #held = false;

  constructor(live, targets) {
    this.#live = live;
    this.#moved = targets.filter(({ look }) => movable(look));
    const ranged = this.#moved.filter(({ from, to }) => from !== to);
    this.#first = ranged.find(({ look }) => !look.choices && !look.steps) ?? ranged[0];
  }

  get size() { return this.#moved.length; }

  /** Calls with the place of its first address, now and at each change; returns what stops it. */
  listen(call) {
    if (this.#first) return this.#live.listen(this.#first.address, value => call(placeOf(this.#first, value)));
    call(0);
    return () => {};
  }

  begin() { this.#hold(true); }
  end() { this.#hold(false); }
  #hold(held) {
    this.#held = held;
    this.#sent.clear();
    for (const { look } of this.#moved) { const call = held ? look.begin : look.end; if (call) this.#live.set(call); }
  }

  move(at) {
    if (!this.#held) this.#sent.clear();
    for (const target of this.#moved) {
      const value = valueAt(target, at);
      if (this.#sent.get(target) === value) continue;     // a switch is not written at each image
      this.#sent.set(target, value);
      this.#live.set(target.address, value);
    }
  }
}

export class Macro {
  #tile;

  constructor(live, targets, look = {}) {
    const all = new Targets(live, targets), device = {      // what the tile takes for its device
      listen: (_, call) => all.listen(at => call(at * 100)),
      set: (address, percent) => address === "begin" ? all.begin() : address === "end" ? all.end() : all.move(percent / 100),
    };
    this.#tile = new Tile(device, "macro", { low: 0, high: 100, unit: " %", begin: "begin", end: "end", disabled: !all.size, ...look });
    this.element = this.#tile.element;
  }

  remove() { this.#tile.remove(); }
}
