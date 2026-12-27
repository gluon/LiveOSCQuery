// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * A pad for one finger: from left to right it moves some addresses, from bottom to top some others.
 *
 *     new XY(live, [{ address, look, from: 0, to: 1 }, { address, look, from: 0, to: 1, axis: "y" }], { name: "Space" })
 *
 * Its targets are those of a macro, see macro.js; the ones without an axis are on x. The point goes under the
 * finger as soon as it touches, and stays where the finger leaves it. It shows where the first address of each
 * axis is, and follows them.
 */
import { Targets } from "./macro.js";

const within = v => Math.min(1, Math.max(0, v));

export class XY {
  #axes; #stops; #place = { x: 0, y: 0 }; #moving = false; #waiting = false;

  constructor(live, targets, { name = "", source = "" } = {}) {
    style();
    this.#axes = { x: new Targets(live, targets.filter(({ axis }) => axis !== "y")), y: new Targets(live, targets.filter(({ axis }) => axis === "y")) };
    const element = this.element = document.createElement("div");
    element.className = "xy";
    for (const part of ["across", "up", "point", "name", "value"]) {
      element.append(this[`_${part}`] = document.createElement("div"));
      this[`_${part}`].className = part;
    }
    this._name.textContent = this._name.title = name;
    if (source) this._name.append(Object.assign(document.createElement("small"), { textContent: source, title: source }));
    element.classList.toggle("off", !this.#axes.x.size && !this.#axes.y.size);
    Object.assign(element, { role: "slider", tabIndex: 0, ariaLabel: name, ariaValueMin: 0, ariaValueMax: 100, ariaRoleDescription: "pad, two axes" });
    this.#stops = ["x", "y"].map(axis => this.#axes[axis].listen(at => { if (!this.#moving) this.#show({ [axis]: at }); }));
    this.#touch();
  }

  /** Listens no more, and leaves the page. */
  remove() {
    if (this.#moving) this.#each("end");
    for (const stop of this.#stops.splice(0)) stop();
    this.element.remove();
  }

  #each(what) { for (const axis of ["x", "y"]) this.#axes[axis][what](); }

  #show(place) {
    const { x, y } = Object.assign(this.#place, place), percent = v => `${Math.round(v * 100)} %`;
    this._across.style.bottom = this._point.style.bottom = `${y * 100}%`;
    this._up.style.left = this._point.style.left = `${x * 100}%`;
    this._value.textContent = this.element.ariaValueText = `X ${percent(x)}, Y ${percent(y)}`;
    this.element.ariaValueNow = Math.round(x * 100);
  }

  #move(place) {                            // at most one message per address and per image
    this.#show(place);
    if (this.#waiting) return;
    this.#waiting = true;
    requestAnimationFrame(() => { this.#waiting = false; for (const axis of ["x", "y"]) this.#axes[axis].move(this.#place[axis]); });
  }

  #touch() {
    const { element } = this;
    let finger;
    const under = event => {
      const { left, bottom, width, height } = element.getBoundingClientRect();
      this.#move({ x: within((event.clientX - left) / width), y: within((bottom - event.clientY) / height) });
    };
    element.onpointerdown = event => {
      if (this.#moving || event.button) return;       // one finger: a second one is not heard
      finger = event.pointerId;
      element.setPointerCapture(finger);
      this.#moving = true;
      element.classList.add("held");
      this.#each("begin");
      under(event);
    };
    element.onpointermove = event => { if (this.#moving && event.pointerId === finger) under(event); };
    element.onlostpointercapture = event => {
      if (!this.#moving || event.pointerId !== finger) return;
      element.classList.remove("held");
      requestAnimationFrame(() => { this.#moving = false; this.#each("end"); });      // after the last value
    };
    element.onkeydown = event => {
      const [x, y] = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowDown: [0, -1], ArrowUp: [0, 1] }[event.key] ?? [];
      if (x === undefined) return;
      event.preventDefault();
      this.#move({ x: within(this.#place.x + x / 100), y: within(this.#place.y + y / 100) });
    };
  }
}

let styled = false;

function style() {
  if (styled) return;
  styled = true;
  const sheet = new CSSStyleSheet();        // no <style> element: a strict Content-Security-Policy refuses those
  sheet.replaceSync(`
    .xy { position: relative; min-width: 0; min-height: 0; overflow: hidden; box-sizing: border-box; display: flex; flex-direction: column;
          justify-content: space-between; padding: 10px; background: var(--tile, #17171a); color: #f0efec; cursor: crosshair;
          touch-action: none; text-align: left; -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; }
    .xy > * { pointer-events: none; }
    .xy > .across, .xy > .up, .xy > .point { position: absolute; background: var(--color, #9b9a97); }
    .xy > .across { left: 0; right: 0; height: 2px; margin-bottom: -1px; opacity: .45; }
    .xy > .up { top: 0; bottom: 0; width: 2px; margin-left: -1px; opacity: .45; }
    .xy > .point { width: 26px; height: 26px; margin: 0 0 -13px -13px; outline: 2px solid #f0efec; }
    .xy.held > .point { background: #f0efec; }
    .xy.held > .across, .xy.held > .up { opacity: 1; }
    .xy > .name, .xy > .value { position: relative; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .xy > .name { color: #9b9a97; }
    .xy > .name > small { display: block; overflow: hidden; text-overflow: ellipsis; font-size: 11px; opacity: .75; }
    .xy > .value { font-weight: 600; font-variant-numeric: tabular-nums; }
    .xy:focus-visible { outline: 2px solid #f0efec; outline-offset: -2px; }
    .xy.off { opacity: .4; }`);
  document.adoptedStyleSheets.push(sheet);
}
