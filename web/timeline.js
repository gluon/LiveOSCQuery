// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * A timeline for touch screens, in one file, with no dependency: rows of coloured spans, marks, a loop, a playhead.
 *
 *     import { Timeline } from "./timeline.js";
 *     const line = new Timeline(document.getElementById("line"), { seek: beat => console.log(beat) });
 *     line.set({ bar: 4, end: 64, rows: [{ color: "#ff5a36", spans: [{ from: 0, to: 16, name: "Intro" }] }] });
 *     line.at(8);
 *
 * It fills its element and knows nothing of what it shows. Times are in beats. A finger that slides moves the view,
 * two fingers zoom, a tap on the ruler is a place to go to, a tap on a span opens it. See README.md, in this folder.
 */

export const FLAGS = 20, RULER = 44;        // the marks, then the bars, in px

/** The bars between two numbers of the ruler, for them to stay `room` px apart. */
export function every(pixelsPerBar, room = 44) {
  let bars = 1;
  while (bars * pixelsPerBar < room) bars *= 2;
  return bars;
}

/** The view {from, to} inside a line that ends at `end`, never narrower than `least`. */
export function within({ from, to }, end, least) {
  const width = Math.min(end, Math.max(least, to - from)), start = Math.min(Math.max(0, from), end - width);
  return { from: start, to: start + width };
}

/** Where `position` is among marks sorted by time: which one it follows (-1 before the first), and how far to the next, 0 to 1. */
export function section(marks, position, end) {
  let n = -1;
  while (n + 1 < marks.length && marks[n + 1].time <= position + 1e-3) n++;
  if (n < 0) return { n, progress: 0 };
  const from = marks[n].time, to = Math.max(marks[n + 1]?.time ?? end, from);
  return { n, progress: to > from ? Math.min(1, (position - from) / (to - from)) : 0 };
}

/** The place of a time as Live writes it, bar and beat from 1: "17.1". */
export const written = (beats, bar, beat = 1) => {
  const n = Math.floor(beats / bar + 1e-6);
  return `${n + 1}.${Math.floor((beats - n * bar) / beat + 1e-6) + 1}`;
};

const light = color => { const [r, g, b] = [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16)); return r * 0.3 + g * 0.59 + b * 0.11 > 110; };

export class Timeline {
  #element; #canvas; #head; #frame = 0; #fingers = new Map(); #tapped = false; #flags = [];
  #is = { rows: [], marks: [], loop: null, bar: 4, end: 64 }; #position = 0; #following = true; #whole = true;
  view = { from: 0, to: 64 };

  /** seek(beat): the ruler is touched; mark(n): a mark is; open(row, n): a span is; row is touched where nothing is: n is -1. */
  constructor(element, { seek = () => {}, mark = () => {}, open = () => {} } = {}) {
    style();
    this.#element = element;
    element.classList.add("timeline");
    this.#canvas = document.createElement("canvas");
    this.#head = document.createElement("i");
    element.append(this.#canvas, this.#head);
    const where = event => { const box = element.getBoundingClientRect(); return { x: event.clientX - box.left, y: event.clientY - box.top }; };
    element.addEventListener("pointerdown", event => {
      if (event.button) return;
      element.setPointerCapture(event.pointerId);
      this.#tapped = !this.#fingers.size;
      this.#fingers.set(event.pointerId, { ...where(event), first: where(event) });
    });
    element.addEventListener("pointermove", event => {
      const finger = this.#fingers.get(event.pointerId);
      if (!finger) return;
      const now = where(event);
      if (this.#tapped && Math.hypot(now.x - finger.first.x, now.y - finger.first.y) < 8) return;     // not a move yet
      const other = [...this.#fingers.values()].find(one => one !== finger), { from, to } = this.view, beat = (to - from) / this.width;
      this.#tapped = false;
      if (!other) this.#move({ from: from - (now.x - finger.x) * beat, to: to - (now.x - finger.x) * beat });
      else {                                // the beat under each finger stays under it
        const a = from + finger.x * beat, b = from + other.x * beat, apart = now.x - other.x;
        if (Math.abs(apart) > 24 && Math.sign(apart) === Math.sign(finger.x - other.x)) {
          const by = (a - b) / apart, start = b - other.x * by;
          this.#move({ from: start, to: start + this.width * by });
        }
      }
      Object.assign(finger, now);
    });
    element.addEventListener("pointerup", event => {
      const finger = this.#fingers.get(event.pointerId);
      if (!finger || !this.#tapped) return;
      const { x, y } = finger.first, beat = this.#beat(x);
      if (y < FLAGS) {
        const n = this.#flags.findLastIndex(flag => flag && x >= flag.from - 8 && x <= flag.to + 8);
        if (n >= 0) return mark(n);
      }
      if (y < RULER) { this.#following = true; return seek(this.snap(beat)); }
      const row = Math.floor((y - RULER) / this.#height);
      if (row < this.#is.rows.length) open(row, (this.#is.rows[row].spans ?? []).findIndex(({ from, to }) => beat >= from && beat < to));
    });
    element.addEventListener("lostpointercapture", event => { this.#fingers.delete(event.pointerId); this.#tapped = false; });
    element.addEventListener("wheel", event => {
      event.preventDefault();
      if (event.ctrlKey || event.metaKey) return this.zoom(Math.exp(-event.deltaY / 200), this.#beat(where(event).x));
      const by = (Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY) * (this.view.to - this.view.from) / this.width;
      this.#move({ from: this.view.from + by, to: this.view.to + by });
    }, { passive: false });
  }

  get width() { return this.#element.clientWidth || 1; }
  get #height() { return (this.#element.clientHeight - RULER) / (this.#is.rows.length || 1); }
  #beat(x) { return this.view.from + x * (this.view.to - this.view.from) / this.width; }
  #x(beat) { return (beat - this.view.from) * this.width / (this.view.to - this.view.from); }

  /** The start of the bar a finger is on, or of the beat where the bars are wide. */
  snap(beat) {
    const { bar } = this.#is, unit = bar * this.width / (this.view.to - this.view.from) > 160 ? 1 : bar;
    return Math.max(0, Math.floor(beat / unit + 1e-6) * unit);
  }

  /**
   * What is shown, or a part of it: rows ([{color, spans: [{from, to, name, color, dim, chosen}]}]), marks ([{time, name}],
   * sorted), loop ({from, to, on}, or null), bar (its length in beats), end (where the line ends, in beats).
   */
  set(what) {
    Object.assign(this.#is, what);
    if ("end" in what || "bar" in what) this.view = within(this.#whole ? { from: 0, to: this.#is.end } : this.view, this.#is.end, this.#least);
    this.draw();
  }

  get #least() { return 2 * this.#is.bar; }

  /** Whether all is shown, and whether it can be nearer. */
  get whole() { return this.#whole; }
  get nearest() { return this.view.to - this.view.from <= this.#least + 1e-6; }

  #move(view, by = true) {
    this.view = within(view, this.#is.end, this.#least);
    this.#whole = this.view.to - this.view.from >= this.#is.end - 1e-6;
    if (by) this.#following = this.#position >= this.view.from && this.#position <= this.view.to;     // it waits where one looks
    this.draw();
  }

  /** Nearer (above 1) or farther, around a beat: the playhead if it is in the view, else the middle. */
  zoom(by, around) {
    const { from, to } = this.view, seen = this.#position >= from && this.#position <= to;
    around ??= seen ? this.#position : (from + to) / 2;
    this.#move({ from: around - (around - from) / by, to: around + (to - around) / by });
  }

  /** The playhead. The view goes with it, a screen at a time, unless one has moved it away. */
  at(position, { go = false } = {}) {
    this.#position = position;
    const { from, to } = this.view, inside = position >= from && position < to;
    if (go || inside) this.#following = true;
    if (!inside && this.#following && !this.#fingers.size) {
      const start = position - (to - from) * 0.05;
      return this.#move({ from: start, to: start + to - from }, false);
    }
    this.#place();
  }

  #place() {
    const x = this.#x(this.#position);
    this.#head.hidden = x < -1 || x > this.width;
    this.#head.style.transform = `translateX(${Math.round(x)}px)`;
  }

  draw() { this.#frame ||= requestAnimationFrame(() => { this.#frame = 0; this.#paint(); }); }

  #paint() {
    const canvas = this.#canvas, { clientWidth: width, clientHeight: height } = this.#element, scale = globalThis.devicePixelRatio || 1;
    if (!width || !height) return;
    if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale))
      Object.assign(canvas, { width: Math.round(width * scale), height: Math.round(height * scale) });
    const draw = canvas.getContext("2d"), { rows, marks, loop, bar, end } = this.#is, { from, to } = this.view, tall = this.#height;
    const box = (color, x, y, w, h) => { draw.fillStyle = color; draw.fillRect(x, y, w, h); };
    const text = (words, x, y, room, color) => {
      if (room < 14 || !words) return;
      draw.save();
      draw.beginPath();
      draw.rect(x, y - 12, room, 24);
      draw.clip();
      draw.fillStyle = color;
      draw.fillText(words, x, y);
      draw.restore();
    };
    draw.setTransform(scale, 0, 0, scale, 0, 0);
    draw.textBaseline = "middle";
    draw.font = "12px system-ui, sans-serif";
    box("#0a0a0b", 0, 0, width, height);
    box("#17171a", 0, 0, width, RULER - 2);
    rows.forEach((row, i) => box("#111113", 0, RULER + i * tall, width, tall - 2));
    const step = every(bar * width / (to - from)) * bar;
    for (let beat = Math.floor(from / step) * step; beat < to; beat += step) {
      const x = Math.round(this.#x(beat));
      box("#26262b", x, FLAGS, 1, height - FLAGS);
      text(String(Math.round(beat / bar) + 1), x + 4, (FLAGS + RULER) / 2, step * width / (to - from) - 4, "#9b9a97");
    }
    if (loop && loop.to > loop.from) {
      const x = this.#x(loop.from), w = this.#x(loop.to) - x;
      box(loop.on ? "#e8d44d" : "#45454b", x, RULER - 6, w, 4);
      if (loop.on) { box("rgb(232 212 77 / .07)", x, RULER, w, height - RULER); }
    }
    rows.forEach(({ spans = [], color: own = "#808080" }, i) => {
      const y = RULER + i * tall, h = tall - 2;
      for (const { from: start, to: stop, name, color = own, dim, chosen } of spans) {
        if (stop <= from || start >= to) continue;
        const x = Math.max(-2, this.#x(start)), w = Math.max(2, Math.min(width + 2, this.#x(stop)) - x - 1);
        draw.globalAlpha = dim ? 0.3 : 1;
        box(color, x, y, w, h);
        draw.globalAlpha = 1;
        text(name, Math.max(0, x) + 5, y + Math.min(h / 2, 14), w - 8, dim ? "#9b9a97" : light(color) ? "#000" : "#f0efec");
        if (chosen) { draw.strokeStyle = "#fff"; draw.lineWidth = 2; draw.strokeRect(x + 1, y + 1, w - 2, h - 2); }
      }
    });
    this.#flags = marks.map(({ time, name }, n) => {
      const x = Math.round(this.#x(time)), next = marks[n + 1] ? this.#x(marks[n + 1].time) : width;
      if (x < -200 || x > width) return null;
      const long = draw.measureText(name).width, room = Math.min(next - x - 4, long + 10);
      box("rgb(240 239 236 / .45)", x, 0, 1, height);
      draw.fillStyle = "#f0efec";
      draw.beginPath();
      draw.moveTo(x, 4);
      draw.lineTo(x + 8, FLAGS / 2);
      draw.lineTo(x, FLAGS - 4);
      draw.fill();
      if (room > Math.min(34, long)) text(name, x + 11, FLAGS / 2, Math.max(14, room - 4), "#f0efec");
      return { from: x, to: x + Math.max(12, room) };
    });
    if (end < to + 1e-6) box("#45454b", Math.min(width - 1, Math.round(this.#x(end))), RULER, 1, height - RULER);
    this.#place();
  }

  remove() { cancelAnimationFrame(this.#frame); this.#canvas.remove(); this.#head.remove(); }
}

let styled = false;

function style() {
  if (styled) return;
  styled = true;
  const sheet = new CSSStyleSheet();        // no <style> element: a strict Content-Security-Policy refuses those
  sheet.replaceSync(`
    .timeline { position: relative; overflow: hidden; min-width: 0; min-height: 0; touch-action: none; cursor: pointer; -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; }
    .timeline > canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
    .timeline > i { position: absolute; top: 0; bottom: 0; left: 0; width: 2px; background: #ff5a36; pointer-events: none; }
    .timeline > i[hidden] { display: none; }`);
  document.adoptedStyleSheets.push(sheet);
}
