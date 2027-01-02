// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * A surface as data: pages of controls on a grid, each bound to an address.
 * Nothing here draws, and nothing knows Ableton Live but by its addresses.
 *
 *     {format: 1, id, name, pages: [{name, items: [{address, names, name, source, color, button, x, y, w, h}]}]}
 *
 * An item with `block` in place of `address` is a part of Live, see blocks.js. One with `macro`, a list of
 * {address, names, name, source, from, to}, moves them all, see macro.js. With `pad: true` too, it is a pad for one
 * finger, see xy.js: each of them may have `axis: "y"`, and is on x without it.
 *
 * `names` is what makes a surface last. An address counts: /live/tracks/3 is
 * another track once one is added before it. So each control also keeps the
 * name of every numbered thing its address goes through, and finds them again
 * by name when the numbers have changed.
 */

export const COLUMNS = 12, ROWS = 8;

const id = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), b => b.toString(16).padStart(2, "0")).join("");

export const blank = name => ({ format: 1, id: id(), name, pages: [{ name: "1", items: [] }] });
export const copy = (surface, name) => ({ ...structuredClone(surface), id: id(), name });

/** The blocks, and the size each is given when it is added. */
export const SIZES = { clips: { w: 12, h: 6 }, steps: { w: 12, h: 6 }, arrangement: { w: 12, h: 8 }, device: { w: 12, h: 2 }, mixer: { w: 12, h: 8 } };
const NAMES = { clips: "Clips", steps: "Steps", arrangement: "Arrangement", device: "Device", mixer: "Mixer" };
export const block = (kind, place = {}) => ({ block: kind, name: NAMES[kind], ...SIZES[kind], x: 0, y: 0, ...place });

/** A control for several addresses, none yet. */
export const macro = () => ({ macro: [], name: "Macro", w: 2, h: 2 });

/** The same for one finger, with two axes. */
export const pad = () => ({ macro: [], pad: true, name: "XY pad", w: 4, h: 4 });

/** The axis of the next thing added to a pad: x first, then y, then the one that has fewer. */
export const nextAxis = targets => { const ups = targets.filter(({ axis }) => axis === "y").length; return ups < targets.length - ups ? { axis: "y" } : {}; };

/** Surfaces ready to play on, whatever the set: "grid", "mixer", "all", or "empty". */
export function ready(kind, name) {
  const page = (name, ...items) => ({ name, items }), under = kind => page(NAMES[kind], block("device"), block(kind, { y: 2 }));
  const pages = { grid: [under("clips"), under("steps")], mixer: [page("Mixer", block("mixer"))], empty: [page("1")] };
  pages.all = [...pages.grid, page("Arrangement", block("arrangement")), ...pages.mixer, page("Device", block("device", { h: 8 }))];
  return { ...blank(name), pages: pages[kind] };
}

/** The surfaces a set keeps, from the text of /live/surfaces, {format: 1, surfaces: [...]}: whole, blocks
 * included, as parse() reads each, and 100 at most. What a later version of the app made and this one cannot
 * read is in `unread`, as it came, for toSet() to give it back: a set is not to lose it here. */
export function fromSet(text) {
  let from = {};
  try { from = text ? JSON.parse(text) : {}; } catch { /* none */ }
  const surfaces = [], unread = [];
  for (const one of Array.isArray(from?.surfaces) ? from.surfaces : []) {
    let read;
    try { if (surfaces.length < 100) read = parse(JSON.stringify(one)); } catch { /* not one this version reads */ }
    if (read) surfaces.push(read);
    else if (one && typeof one === "object") unread.push(one);
  }
  return { format: 1, surfaces, unread };
}

/** The text of /live/surfaces for what fromSet() gave, once changed. */
export const toSet = ({ surfaces, unread }) => JSON.stringify({ format: 1, surfaces: [...surfaces, ...unread] });

/** Whether this version can write the surfaces of a set: a later one may have put them in another form, to be left as it is. */
export function writable(text) {
  try { return !text || (JSON.parse(text)?.format ?? 1) === 1; } catch { return true; }
}

/** Whether `place` ({x, y, w, h}) is inside the page and on none of `items`, `but` apart. */
export const fits = (items, { x, y, w, h }, but) => x >= 0 && y >= 0 && w >= 1 && h >= 1 && x + w <= COLUMNS && y + h <= ROWS &&
  !items.some(o => o !== but && x < o.x + o.w && o.x < x + w && y < o.y + o.h && o.y < y + h);

/** The first free place of that size, from the top left; undefined if the page is full. */
export function spot(items, w, h) {
  for (let y = 0; y + h <= ROWS; y++)
    for (let x = 0; x + w <= COLUMNS; x++) if (fits(items, { x, y, w, h })) return { x, y, w, h };
}

/** Adds a control to a page, or to the next one with room, made if there is none. Gives the page's index. */
export function add(surface, page, item) {
  const { w = 2, h = 1 } = item;
  for (let i = page; ; i++) {
    surface.pages[i] ??= { name: String(i + 1), items: [] };
    const place = spot(surface.pages[i].items, w, h);
    if (!place) continue;
    surface.pages[i].items.push({ ...item, ...place });
    return i;
  }
}

/** A surface read from a file: only what is known is kept, so that a file can hold nothing else. Throws if it is not one. */
export function parse(text) {
  const from = JSON.parse(text);
  if (from?.format !== 1 || !Array.isArray(from.pages)) throw new Error("not a surface");
  const text_ = (v, most = 200) => typeof v === "string" ? v.slice(0, most) : undefined;
  const surface = { ...blank(text_(from.name) || "Surface"), pages: [] };
  if (/^[0-9a-f]{16}$/.test(from.id)) surface.id = from.id;
  if (Number.isSafeInteger(from.at)) surface.at = from.at;        // when it was last changed, ms
  for (const page of from.pages.slice(0, 100)) {
    const items = [], later = [];           // later: the blocks of a later version, not shown here, kept as they came
    for (const o of [page?.items, page?.later].filter(Array.isArray).flat()) {
      if (typeof o?.block === "string" && !Object.hasOwn(SIZES, o.block)) { if (later.length < 100) later.push(o); continue; }
      const place = { x: o?.x, y: o?.y, w: o?.w, h: o?.h };
      if (!Object.values(place).every(Number.isInteger) || !fits(items, place)) continue;
      if (Object.hasOwn(SIZES, o.block)) {
        items.push({ block: o.block, name: text_(o.name) || NAMES[o.block], ...place });
        continue;
      }
      const bound = o => {
        if (!text_(o?.address, 2000)?.startsWith("/")) return undefined;
        const names = {};
        for (const [at, name] of Object.entries(o.names ?? {})) if (/^\d+$/.test(at) && typeof name === "string") names[at] = name.slice(0, 200);
        return { address: text_(o.address, 2000), names, name: text_(o.name) ?? "", source: text_(o.source) ?? "" };
      };
      const part = (value, other) => Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : other;
      const item = Array.isArray(o.macro)
        ? { macro: o.macro.slice(0, 64).map(t => ({ ...bound(t), from: part(t?.from, 0), to: part(t?.to, 1), ...(o.pad === true && t?.axis === "y" ? { axis: "y" } : {}) })).filter(t => t.address), ...(o.pad === true ? { pad: true } : {}), name: text_(o.name) ?? "", ...place }
        : { ...bound(o), ...place };
      if (!item.macro && !item.address) continue;
      if (/^#[0-9a-f]{6}$/i.test(o.color)) item.color = o.color;
      if (o.button === true) item.button = true;
      items.push(item);
    }
    surface.pages.push({ name: text_(page?.name, 40) || String(surface.pages.length + 1), items, ...(later.length ? { later } : {}) });
  }
  if (!surface.pages.length) surface.pages.push({ name: "1", items: [] });
  return surface;
}

// ---- Addresses that last

/** The names of things, by their DESCRIPTION, asked once each while one goes through many addresses. */
export class Names {
  #live; #known = new Map(); #lists = new Map();
  constructor(live) { this.#live = live; }

  of(address) {
    if (!this.#known.has(address)) this.#known.set(address, this.#live.description(address).catch(() => undefined));
    return this.#known.get(address);
  }

  /** [[number, name]] of the numbered things of a container. Some count from 0, some from 1. */
  in(container) {
    if (!this.#lists.has(container)) this.#lists.set(container, this.#all(container));
    return this.#lists.get(container);
  }

  async #all(container) {
    const found = [];
    for (let from = 0; ; from += 8) {
      const some = await Promise.all(Array.from({ length: 8 }, (_, i) => this.of(`${container}/${from + i}`)));
      some.forEach((name, i) => { if (name !== undefined) found.push([from + i, name]); });
      if (some.at(-1) === undefined) return found;
    }
  }
}

/** The name of each numbered thing an address goes through: {place in the address: name}. */
export async function namesIn(address, names) {
  const parts = address.split("/"), found = {};
  await Promise.all(parts.map(async (part, i) => {
    const name = /^\d+$/.test(part) ? await names.of(parts.slice(0, i + 1).join("/")) : undefined;
    if (name !== undefined) found[i] = name;
  }));
  return found;
}

/**
 * Where a control's address is now: {address, names}, or undefined if what it was bound to is not there.
 * `renamed`: a thing that still has its number while its name is nowhere else has been renamed; to use while
 * a set stays open. In a set that was just opened, it is something else, and the control stays unbound.
 */
export async function find({ address, names: kept }, names, renamed = false) {
  const parts = address.split("/"), now = {};
  for (const [at, name] of Object.entries(kept ?? {}).map(([i, name]) => [Number(i), name]).sort(([a], [b]) => a - b)) {
    const container = parts.slice(0, at).join("/"), here = await names.of(`${container}/${parts[at]}`);
    now[at] = name;
    if (here === name) continue;
    const number = Number(parts[at]), same = (await names.in(container)).filter(([, other]) => other === name)
      .sort(([a], [b]) => Math.abs(a - number) - Math.abs(b - number));
    if (same.length) parts[at] = String(same[0][0]);
    else if (renamed && here !== undefined) now[at] = here;
    else return undefined;
  }
  return { address: parts.join("/"), names: now };
}
