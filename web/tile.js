// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * One address of an OSCQuery device as a control for touch screens: a value
 * to drag, a switch, a list or a button, after what the device says of it.
 *
 *     import { OSCQuery } from "./oscquery.js";
 *     import { Tile } from "./tile.js";
 *     const live = new OSCQuery("localhost:7120");
 *     document.body.append(new Tile(live, "/tracks/1/volume").element);
 *
 * It fills the place its parent gives it, and the shape of that place makes a
 * value a dial, or a fader where it is tall. See README.md, in this folder.
 */
export class Tile {
  #device; #address; #look; #stops = []; #ended = false;
  #now; #moving = false; #waiting = false; #show = () => {};

  /**
   * look: what the page knows better than the device, all of it optional.
   * name, and source: where it comes from, in small; low, high: its bounds; steps: true for whole numbers; choices: [{value, label}];
   * start: where two quick taps put it back; disabled; text: the address of the text to show;
   * unit: written after a number; begin, end: addresses called when a finger takes the value and when it leaves it.
   */
  constructor(device, address, look = {}) {
    style();
    this.#device = device;
    this.#address = address;
    this.element = document.createElement("div");
    this.element.className = "tile";
    for (const part of ["fill", "mark", "name", "value"]) {
      this.element.append(this[`_${part}`] = document.createElement("div"));
      this[`_${part}`].className = part;
    }
    this._name.textContent = this._name.title = look.name ?? address;
    if (look.source) {
      const source = document.createElement("small");
      source.textContent = source.title = look.source;
      this._name.append(source);
    }
    this.#start(look);
  }

  /** Listens no more, and leaves the page. */
  remove() {
    this.#ended = true;
    for (const stop of this.#stops.splice(0)) stop();
    this.element.remove();
  }

  async #start(look) {
    if (look.low === undefined && !look.choices) {      // the device says what it is
      look = { ...lookOfNode(await this.#device.node(this.#address).catch(() => undefined)), ...look };
    }
    if (this.#ended) return;
    this.#look = look;
    this.element.classList.toggle("off", !!look.disabled);
    if (look.pulse) return this.#button();
    if (look.choices?.length === 2) this.#switch();
    else if (look.choices) this.#list();
    else this.#value();
    this.#listen(this.#address, value => { if (!this.#moving) this.#show(value); });
    if (look.text) this.#listen(look.text, text => { this._value.textContent = this.element.ariaValueText = text; });
  }

  #listen(address, call) { this.#stops.push(this.#device.listen(address, call)); }

  #write(value) {                           // at most one message per image
    this.#show(value);
    if (this.#waiting) return;
    this.#waiting = true;
    requestAnimationFrame(() => { this.#waiting = false; this.#device.set(this.#address, this.#now); });
  }

  #bare() { this._fill.remove(); this._mark.remove(); this.element.classList.add("choice"); }

  #role(role) {
    this.element.role = role;
    this.element.tabIndex = 0;
    this.element.ariaLabel = this.#look.name ?? this.#address;
  }

  #touch(call) {
    this.element.onclick = () => { if (!this.#look.disabled) call(); };
    this.element.onkeydown = event => { if (event.key === " " || event.key === "Enter") { event.preventDefault(); this.element.onclick(); } };
  }

  #button() {
    this.#bare();
    this.#role("button");
    this._value.textContent = "\u25b6";
    this.#touch(() => {
      this.element.classList.remove("hit");
      void this.element.offsetWidth;        // the flash starts again
      this.element.classList.add("hit");
      this.#device.set(this.#address);
    });
  }

  #switch() {
    const [off, on] = this.#look.choices;
    this.#bare();
    this.#role("switch");
    this.#show = value => {
      this.#now = value;
      this.element.classList.toggle("on", value === on.value);
      this.element.ariaChecked = value === on.value;
      if (!this.#look.text) this._value.textContent = (value === on.value ? on : off).label;
    };
    this.#touch(() => this.#write((this.#now === on.value ? off : on).value));
  }

  #list() {
    const { choices, text } = this.#look, select = document.createElement("select");
    this.#bare();
    select.ariaLabel = this.#look.name ?? this.#address;
    select.disabled = !!this.#look.disabled;
    select.append(...choices.map(({ label }) => new Option(label)));
    select.onchange = () => this.#write(choices[select.selectedIndex].value);
    this.element.append(select);
    this.#show = value => {
      this.#now = value;
      select.selectedIndex = choices.findIndex(choice => choice.value === value);
      if (!text) this._value.textContent = choices[select.selectedIndex]?.label ?? String(value);
    };
  }

  /** The dial, drawn once; returns what turns it. Its arc goes from `middle`, 0 to 1, to the value, over 270 degrees. */
  #dial(middle) {
    const draw = (name, attributes, parent) => {
      const node = document.createElementNS("http://www.w3.org/2000/svg", name);
      for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
      return parent.appendChild(node);
    };
    const svg = draw("svg", { viewBox: "0 0 100 100", class: "dial", "aria-hidden": "true" }, this.element);
    const ring = { cx: 50, cy: 50, r: 42, pathLength: 360, transform: "rotate(135 50 50)" };
    draw("circle", { ...ring, class: "track", "stroke-dasharray": "270 360" }, svg);
    const arc = draw("circle", { ...ring, class: "arc" }, svg), hand = draw("line", { x1: 50, y1: 34, x2: 50, y2: 8, class: "hand" }, svg);
    return (at, shown) => {
      svg.style.display = shown ? "" : "none";
      arc.setAttribute("stroke-dasharray", `${Math.abs(at - middle) * 270} 360`);
      arc.setAttribute("stroke-dashoffset", -Math.min(at, middle) * 270);
      hand.setAttribute("transform", `rotate(${at * 270 - 135} 50 50)`);
    };
  }

  #value() {
    const { low, high, steps, start, begin, end, disabled, text, unit = "" } = this.#look, element = this.element;
    const bounded = high > low, middle = low < 0 && Math.abs(low + high) < (high - low) / 100 ? 0.5 : 0;     // a pan: filled from its centre
    const dial = this.#dial(middle), digits = steps ? 0 : high - low >= 100 ? 0 : high - low >= 10 ? 1 : 2;
    this.#role("slider");
    if (bounded) Object.assign(element, { ariaValueMin: low, ariaValueMax: high });
    this.#show = value => {
      this.#now = bounded ? Math.min(high, Math.max(low, steps ? Math.round(value) : value)) : value;
      const at = bounded ? (this.#now - low) / (high - low) : 0;
      this._mark.style.bottom = `${at * 100}%`;
      this._mark.hidden = !bounded;
      this._fill.style.bottom = `${Math.min(at, middle) * 100}%`;
      this._fill.style.height = `${Math.abs(at - middle) * 100}%`;
      dial(at, bounded);
      element.ariaValueNow = this.#now;
      if (!text) this._value.textContent = typeof value === "number" ? this.#now.toFixed(digits) + unit : String(value ?? "");
    };
    if (disabled || !bounded) return;
    let from, origin, tapped = 0;
    element.onpointerdown = event => {
      if (this.#moving || this.#now === undefined) return;
      element.setPointerCapture(event.pointerId);
      this.#moving = true;
      from = event.clientY;
      origin = this.#now;
      element.classList.add("held");
      if (begin) this.#device.set(begin);
    };
    element.onpointermove = event => {      // from where the value is: a touch alone changes nothing
      if (this.#moving) this.#write(origin + (from - event.clientY) / Math.max(160, element.clientHeight * 1.2) * (high - low));
    };
    element.onlostpointercapture = event => {
      if (!this.#moving) return;
      const still = Math.abs(event.clientY - from) < 6, time = performance.now();
      if (still && time - tapped < 350 && start !== undefined) this.#write(start);
      tapped = still ? time : 0;
      element.classList.remove("held");
      requestAnimationFrame(() => { this.#moving = false; if (end) this.#device.set(end); });      // after the last value
    };
    element.onkeydown = event => {
      const step = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 10, PageDown: -10 }[event.key];
      if (!step) return;
      event.preventDefault();
      this.#write(this.#now + step * (steps ? 1 : (high - low) / 100));
    };
  }
}

/** What a device says of an address, its node, as the look of a tile. */
export function lookOfNode(node) {
  const { TYPE: type = "", ACCESS: access, RANGE: [range = {}] = [] } = node ?? {};
  const look = { disabled: access === 0 || access === 1 };
  if (/^[TF]$/.test(type)) return { ...look, choices: [{ value: false, label: "Off" }, { value: true, label: "On" }] };
  if (range.VALS) return { ...look, choices: range.VALS.map(value => ({ value, label: String(value) })) };
  return { ...look, low: range.MIN, high: range.MAX, steps: type === "i", pulse: /^[IN]$/.test(type) };
}

let styled = false;

function style() {
  if (styled) return;
  styled = true;
  const sheet = new CSSStyleSheet();        // no <style> element: a strict Content-Security-Policy refuses those
  sheet.replaceSync(`
    .tile { position: relative; min-width: 0; min-height: 0; overflow: hidden; display: flex; flex-direction: column; box-sizing: border-box;
            justify-content: space-between; padding: 10px 20px 10px 10px; background: var(--tile, #17171a); color: #f0efec;
            touch-action: none; cursor: ns-resize; text-align: left; -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; }
    .tile > * { position: relative; }
    .tile > .fill { position: absolute; left: 0; right: 0; background: var(--color, #9b9a97); opacity: .32; }
    .tile > .mark { position: absolute; right: 0; width: 14px; height: 4px; margin-bottom: -2px; background: var(--color, #9b9a97); }
    .tile > .name, .tile > .value { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .tile > .name { flex: none; color: #9b9a97; }
    .tile > .name > small { display: block; overflow: hidden; text-overflow: ellipsis; font-size: 11px; opacity: .75; }
    .tile > .value { font-size: clamp(17px, 2.6vmin, 30px); font-weight: 600; font-variant-numeric: tabular-nums; min-height: 1.25em; }
    .tile.held > .name, .tile.on > .name { color: inherit; }
    .tile.on { background: var(--color, #9b9a97); color: #000; }
    .tile.choice { cursor: pointer; touch-action: manipulation; }
    .tile > select { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
    .tile:focus-visible, .tile.choice:focus-within { outline: 2px solid #f0efec; outline-offset: -2px; }
    .tile.off { opacity: .4; }
    .tile { container-type: size; }
    .tile > .dial { position: absolute; pointer-events: none; overflow: visible; }
    .dial > * { fill: none; stroke-width: 9; stroke: #35353b; }
    .dial > .arc { stroke: var(--color, #9b9a97); }
    .dial > .hand { stroke: #f0efec; stroke-width: 7; }
    /* a dial, or a fader where the place is tall; its parent may say which, by the class as-dial or as-fader */
    .tile > .fill, .tile > .mark, .as-fader > .tile > .dial { display: none; }
    .as-fader > .tile > .fill, .as-fader > .tile > .mark { display: block; }
    @container (aspect-ratio < 1/2) {
      :not(.as-dial) > .tile > .dial { display: none; }
      :not(.as-dial) > .tile > .fill, :not(.as-dial) > .tile > .mark { display: block; }
    }
    /* cqw and cqh measure the inside of the padding. The dial is between the name and the value... */
    .tile > .dial { --size: min(100cqh - 64px, 100cqw + 4px); width: var(--size); height: var(--size); left: calc(50% - var(--size) / 2); top: calc(50% - var(--size) / 2 + 6px); }
    @container (max-height: 110px) {
      :not(.as-fader) > .tile:has(> .dial) > .name > small { display: none; }
      .tile > .dial { --size: min(100cqh - 34px, 100cqw + 4px); top: calc(50% - var(--size) / 2 + 2px); }
    }
    /* ...and beside them where the place is wide */
    @container (aspect-ratio > 13/10) {
      .tile > .dial { --size: min(100cqh, 40cqw); left: auto; right: 10px; top: calc(50% - var(--size) / 2); }
      :not(.as-fader) > .tile:has(> .dial) > :is(.name, .value) { max-width: calc(100cqw + 4px - min(100cqh, 40cqw)); }
      :not(.as-fader) > .tile:has(> .dial) > .name > small { display: block; }
    }
    @container (aspect-ratio > 13/10) and (max-width: 140px) {
      .tile > .dial { --size: min(100cqh, 32cqw); }
      :not(.as-fader) > .tile:has(> .dial) > :is(.name, .value) { max-width: calc(100cqw + 4px - min(100cqh, 32cqw)); }
      .tile:has(> .dial) > .value { font-size: 14px !important; }
    }
    @container (max-width: 110px) { .tile > .value { font-size: 14px; } }
    @container (max-width: 72px) { .tile > .value { font-size: 12px; margin-right: -14px; } .tile > .name { font-size: 11px; margin-right: -14px; } }
    .tile.hit { animation: tile-hit .3s ease-out; }
    @keyframes tile-hit { from { background: var(--color, #f0efec); } }`);
  document.adoptedStyleSheets.push(sheet);
}
