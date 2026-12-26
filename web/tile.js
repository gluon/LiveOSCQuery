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
 * It fills the place its parent gives it. See README.md, in this folder.
 */
export class Tile {
  #device; #address; #look; #stops = []; #ended = false;
  #now; #moving = false; #waiting = false; #show = () => {};

  /**
   * look: what the page knows better than the device, all of it optional.
   * name, and source: where it comes from, in small; low, high: its bounds; steps: true for whole numbers; choices: [{value, label}];
   * start: where two quick taps put it back; disabled; text: the address of the text to show;
   * begin, end: addresses called when a finger takes the value and when it leaves it.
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
      const node = await this.#device.node(this.#address).catch(() => undefined) ?? {}, [range = {}] = node.RANGE ?? [];
      const type = node.TYPE ?? "";
      if (/^[TF]$/.test(type)) look = { choices: [{ value: false, label: "Off" }, { value: true, label: "On" }], ...look };
      else if (range.VALS) look = { choices: range.VALS.map(value => ({ value, label: String(value) })), ...look };
      else look = { low: range.MIN, high: range.MAX, steps: type === "i", pulse: /^[IN]$/.test(type), ...look };
      look = { disabled: node.ACCESS === 0 || node.ACCESS === 1, ...look };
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

  #value() {
    const { low, high, steps, start, begin, end, disabled, text } = this.#look, element = this.element;
    const bounded = high > low, middle = low < 0 && high > 0 ? -low / (high - low) : 0;     // a pan, a gain: filled from its zero
    const digits = steps ? 0 : high - low >= 100 ? 0 : high - low >= 10 ? 1 : 2;
    this.#role("slider");
    if (bounded) Object.assign(element, { ariaValueMin: low, ariaValueMax: high });
    this.#show = value => {
      this.#now = bounded ? Math.min(high, Math.max(low, steps ? Math.round(value) : value)) : value;
      const at = bounded ? (this.#now - low) / (high - low) : 0;
      this._mark.style.bottom = `${at * 100}%`;
      this._mark.hidden = !bounded;
      this._fill.style.bottom = `${Math.min(at, middle) * 100}%`;
      this._fill.style.height = `${Math.abs(at - middle) * 100}%`;
      element.ariaValueNow = this.#now;
      if (!text) this._value.textContent = typeof value === "number" ? this.#now.toFixed(digits) : String(value ?? "");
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
    .tile { container-type: inline-size; }
    @container (max-width: 110px) { .tile > .value { font-size: 14px; } }
    @container (max-width: 72px) { .tile > .value { font-size: 12px; margin-right: -14px; } .tile > .name { font-size: 11px; margin-right: -14px; } }
    .tile.hit { animation: tile-hit .3s ease-out; }
    @keyframes tile-hit { from { background: var(--color, #f0efec); } }`);
  document.adoptedStyleSheets.push(sheet);
}
