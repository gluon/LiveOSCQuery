// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * A grid of lit pads for touch screens, in one file, with no dependency.
 *
 *     import { Pads } from "./pads.js";
 *     const pads = new Pads(document.getElementById("pads"), { press: (column, row) => console.log(column, row) });
 *     pads.size(8, 8);
 *     pads.show(0, 0, { color: "#ff5a36", level: 1, text: "Kick" });
 *
 * It fills its element and knows nothing of what it controls. Columns count
 * from the left and rows from the top, from 0. See README.md, in this folder.
 */
export class Pads {
  #element; #pads = []; #columns = 0; #fingers = new Map();

  /**
   * press(column, row, first): a pad is touched; `first` is true, or false for
   * the next pads of a finger that slides, with `slide: true`.
   */
  constructor(element, { press = () => {}, slide = false } = {}) {
    style();
    this.#element = element;
    element.classList.add("pads");
    const at = target => this.#pads.indexOf(target?.closest?.(".pad"));
    const touch = (i, first) => {
      const pad = this.#pads[i];
      if (pad.disabled) return;
      pad.classList.remove("hit");
      void pad.offsetWidth;                 // the flash starts again
      pad.classList.add("hit");
      press(i % this.#columns, Math.floor(i / this.#columns), first);
    };
    element.addEventListener("pointerdown", event => {
      const i = at(event.target);
      if (i < 0 || event.button) return;
      event.target.releasePointerCapture?.(event.pointerId);
      this.#fingers.set(event.pointerId, i);
      touch(i, true);
    });
    if (slide) element.addEventListener("pointermove", event => {
      if (!this.#fingers.has(event.pointerId)) return;
      const i = at(document.elementFromPoint(event.clientX, event.clientY));
      if (i < 0 || i === this.#fingers.get(event.pointerId)) return;
      this.#fingers.set(event.pointerId, i);
      touch(i, false);
    });
    for (const end of ["pointerup", "pointercancel"]) addEventListener(end, event => this.#fingers.delete(event.pointerId));
    element.addEventListener("keydown", event => {
      const i = at(event.target);
      if (i < 0) return;
      const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -this.#columns, ArrowDown: this.#columns }[event.key];
      if (step) { event.preventDefault(); this.#pads[i + step]?.focus(); }
      else if ((event.key === " " || event.key === "Enter") && !event.repeat) { event.preventDefault(); touch(i, true); }
    });
  }

  get columns() { return this.#columns; }
  get rows() { return this.#pads.length / this.#columns || 0; }

  /** How many pads. They are all dark again, also when the size stays the same. */
  size(columns, rows) {
    this.#columns = columns;
    this.#fingers.clear();
    this.#element.style.gridTemplate = `repeat(${rows}, minmax(0, 1fr)) / repeat(${columns}, minmax(0, 1fr))`;
    while (this.#pads.length > columns * rows) this.#pads.pop().remove();
    while (this.#pads.length < columns * rows) {
      const pad = document.createElement("button");
      pad.className = "pad";
      pad.append(document.createElement("i"), document.createElement("span"));
      this.#pads.push(pad);
      this.#element.append(pad);
    }
    for (let i = 0; i < this.#pads.length; i++) this.show(i % columns, Math.floor(i / columns));
  }

  /**
   * How a pad looks, whole: what is left out is off.
   * color: "#rrggbb"; level: how lit, 0 to 1; progress: a bar that fills it, 0 to 1;
   * text; blink: true while something is awaited; label: for screen readers, if not the text;
   * disabled: true for a pad with nothing behind it.
   */
  show(column, row, { color = "#808080", level = 0, progress = 0, text = "", blink = false, label = text, disabled = false } = {}) {
    if (column < 0 || column >= this.#columns) return;
    const pad = this.#pads[row * this.#columns + column];
    if (!pad) return;
    const [bar, words] = pad.children, bright = [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16));
    pad.style.setProperty("--color", color);
    pad.style.setProperty("--level", `${Math.round(level * 100)}%`);
    pad.classList.toggle("dark", level * (bright[0] * 0.3 + bright[1] * 0.59 + bright[2] * 0.11) > 110);
    pad.classList.toggle("blink", blink);
    bar.style.transform = `scaleX(${Math.min(1, Math.max(0, progress))})`;
    if (words.textContent !== text) words.textContent = text;
    pad.ariaLabel = label || `column ${column + 1}, row ${row + 1}`;
    pad.disabled = disabled;
  }
}

let styled = false;

function style() {
  if (styled) return;
  styled = true;
  const sheet = new CSSStyleSheet();        // no <style> element: a strict Content-Security-Policy refuses those
  sheet.replaceSync(`
    .pads { display: grid; gap: 4px; min-width: 0; min-height: 0; touch-action: none; -webkit-user-select: none; user-select: none; }
    .pad { position: relative; min-width: 0; min-height: 0; margin: 0; padding: 6px 8px; border: 0; border-radius: 0; overflow: hidden;
           font: inherit; color: #f0efec; text-align: left; cursor: pointer; touch-action: none; -webkit-touch-callout: none;
           background: color-mix(in srgb, var(--color) var(--level), var(--pad, #1d1d21)); }
    .pad.dark { color: #000; }
    .pad:disabled { cursor: default; background: var(--pad-off, #111113); }
    .pad:focus-visible { outline: 2px solid #f0efec; outline-offset: -2px; }
    .pad > i { position: absolute; inset: 0; transform-origin: left; background: #fff; opacity: .28; pointer-events: none; }
    .pad > span { position: absolute; inset: 6px 8px; overflow: hidden; overflow-wrap: anywhere; pointer-events: none; }
    .pad.hit { animation: pad-hit .25s ease-out; }
    .pad.blink { animation: pad-blink var(--beat, .5s) steps(2, jump-none) infinite; }
    @keyframes pad-hit { from { filter: brightness(2.2); } }
    @keyframes pad-blink { from { filter: brightness(1.15); } to { filter: brightness(.45); } }
    @media (prefers-reduced-motion: reduce) { .pad.hit { animation: none; } }`);
  document.adoptedStyleSheets.push(sheet);
}
