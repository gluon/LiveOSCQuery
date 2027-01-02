// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * A surface one makes: take what one wants from a set, place it, play it. It is
 * saved at each change, and comes back with the set it was made for.
 */
import { OSCQuery } from "./oscquery.js";
import { Tile, lookOfNode } from "./tile.js";
import { Held, deviceHost, lookOf, parameterAt } from "./live.js";
import { BLOCKS } from "./blocks.js";
import { browse, colorOf, everything } from "./browse.js";
import { Macro, movable } from "./macro.js";
import { XY } from "./xy.js";
import { COLUMNS, ROWS, Names, add, blank, copy, find, fits, fromSet, macro, namesIn, nextAxis, parse, ready, toSet, writable } from "./layout.js";

const $ = id => document.getElementById(id);
const make = (tag, className, text) => Object.assign(document.createElement(tag), { className: className ?? "", textContent: text ?? "" });

// Served by the device itself, or by another server; surface.html?host=192.0.2.10:7120 for another device
const HOST = deviceHost();
const live = new OSCQuery(HOST, { linger: 5000 });
$("tablet").hidden = !location.pathname.startsWith("/app/");   // the addresses for a tablet: served by the device only

let timer;
function say(text, stays = false) {
  clearTimeout(timer);
  $("message").textContent = text;
  $("message").hidden = !text;
  if (text && !stays) timer = setTimeout(() => { $("message").hidden = true; }, 4000);
}

// ---- What is saved: in the set, where the device keeps surfaces (/live/surfaces, LiveOSCQuery 0.3.0),
// so that they go from one browser to another with it; else in this browser. Which one goes with which
// set is this browser's

const SET = "/live/surfaces";
const local = {
  read(key, otherwise) { try { return JSON.parse(localStorage.getItem(`liveoscquery.${key}`)) ?? otherwise; } catch { return otherwise; } },
  write(key, value) {
    try { localStorage.setItem(`liveoscquery.${key}`, JSON.stringify(value)); }
    catch { say("This browser refuses to keep the surface: save it as a file.", true); }
  },
  remove(key) { try { localStorage.removeItem(`liveoscquery.${key}`); } catch { /* nothing was kept */ } },
};
let inSet = null, written = "";             // the set's surfaces, as fromSet() gives them, null when kept here; what was last sent

function send() {
  written = toSet(inSet);
  live.set(SET, written);
}

const store = {
  get list() { return inSet ? inSet.surfaces.map(({ id, name }) => ({ id, name })) : local.read("surfaces", []); },   // [{id, name}]
  load(id) {
    const found = inSet ? inSet.surfaces.find(one => one.id === id) : local.read(`surface.${id}`);
    try { return found && parse(JSON.stringify(found)); } catch { return undefined; }
  },
  save(surface) {
    surface.at = Math.max(Date.now(), (surface.at ?? 0) + 1);     // later than what it was made from, whatever the clock of each machine
    local.write("sets", { ...local.read("sets", {}), [setName]: surface.id, ...(otherName ? { [otherName]: surface.id } : {}) });
    if (inSet) {
      inSet.surfaces = [structuredClone(surface), ...inSet.surfaces.filter(({ id }) => id !== surface.id)];
      copyHere(surface);
      return send();
    }
    local.write(`surface.${surface.id}`, surface);
    local.write("surfaces", [{ id: surface.id, name: surface.name }, ...this.list.filter(({ id }) => id !== surface.id)]);
  },
  forget(id) {
    if (inSet) {
      inSet.surfaces = inSet.surfaces.filter(one => one.id !== id);
      return send();
    }
    local.remove(`surface.${id}`);
    local.write("surfaces", this.list.filter(one => one.id !== id));
  },
};

/** What this browser keeps under a key, if it is a surface. */
function stored(key) {
  try { return parse(JSON.stringify(local.read(key))); } catch { return undefined; }
}

/**
 * A copy of the last surface shown, for the file of this set. Live does not count a change of surface alone as a
 * change of the set, and closes it without a question: the file is then older than what one had on the screen.
 */
function copyHere(surface) { if (setFile) local.write(`file.${setFile}`, surface); }

/** Another browser changed the set's surfaces: the one shown here follows, unless it is being moved, or is a later one. */
function heard(text) {
  if (text === written || !inSet) return;
  written = text;
  if (!writable(text)) { inSet = null; surfaces(); return; }
  inSet = fromSet(text);
  const now = store.load(surface.id);
  if (now && (now.at ?? 0) >= (surface.at ?? 0) && JSON.stringify(now) !== JSON.stringify(surface) && !document.querySelector(".moving")) {
    surface = now;
    copyHere(surface);
    page = Math.min(page, surface.pages.length - 1);
    chosen = null;
    draw();
    inspect();
  }
  surfaces();
}

// setName: what this browser files its surfaces under, the name of the set; for a device that is not Live, its name and
// its address. otherName: its name alone, for the day its address changes; "" for Live
let isLive = false, setName = "", otherName = "", setFile = "", surface = blank("Surface"), page = 0, editing = false, chosen = null, history = [];

/** One change to the surface: kept, shown, and undone by "Undo edit". */
function change(what, { bindAgain = true } = {}) {
  history.push(JSON.stringify(surface));
  if (history.length > 100) history.shift();
  what();
  store.save(surface);
  bindAgain ? draw() : header();
}

function open(next, { keep = true } = {}) {
  surface = next;
  page = 0;
  chosen = null;
  history = [];
  strict = true;
  if (keep) store.save(surface);
  draw();
}

/** A cross that deletes: at once where "Undo edit" brings it back, else at a second press. */
function cross(label, act, twice = false) {
  const button = make("button", "cross", "\u00d7");
  button.ariaLabel = `Delete ${label}`;
  let timer;
  button.onclick = () => {
    if (!twice || timer) { clearTimeout(timer); return act(); }
    button.textContent = "Sure?";
    button.classList.add("sure");
    timer = setTimeout(() => { timer = undefined; button.textContent = "\u00d7"; button.classList.remove("sure"); }, 3000);
  };
  return button;
}

// ---- The page: each control where it is, bound to its address in the set as it is now

let draws = 0, strict = true;               // strict: this set was just opened, see find() in layout.js
const shown = new Map();                    // item -> {element, tile, key, held}: one that has not changed stays, under the finger that holds it

function drop(item) {
  const { element, tile, rest } = shown.get(item);
  clearTimeout(rest);
  tile?.remove();
  element.remove();
  shown.delete(item);
}
/** The page one plays is there; the others that were drawn wait, hidden, and listen to nothing after a while. */
function reveal() {
  const items = surface.pages[page].items, all = new Set(surface.pages.flatMap(({ items }) => items));
  for (const [item, one] of [...shown]) {
    const here = items.includes(item);
    if (!here && (editing || !all.has(item))) { drop(item); continue; }
    one.element.classList.toggle("away", !here);
    clearTimeout(one.rest);
    if (here) one.held.resume(); else one.rest = setTimeout(() => one.held.pause(), 2000);
  }
}

let warming;
/** The other pages are drawn too, one after the other, once this one is there: to go to one takes no time. */
function warm() {
  clearTimeout(warming);
  const mine = draws;
  warming = setTimeout(async () => {
    if (editing || !live.connected || document.hidden) return;
    const next = surface.pages.slice(0, 8).findIndex(({ items }, i) => i !== page && items.some(item => !shown.has(item)));
    if (next < 0) return;
    await fill(next, () => mine === draws);
    if (mine === draws) warm();
  }, 700);
}

const clear = () => { for (const item of [...shown.keys()]) drop(item); };

async function draw() {
  const mine = ++draws, items = surface.pages[page].items;
  header();
  if (!live.connected) return;
  $("empty")?.remove();
  reveal();
  if (!await fill(page, () => mine === draws)) return;      // drawn again meanwhile
  strict = false;
  if (!items.length) $("page").append(Object.assign(make("p", "", editing
    ? "Add controls from the list, or press Grab from Live and click parameters in Live."
    : "This page is empty. Press Edit to add controls."), { id: "empty" }));
  if (!editing) warm();
}

/** Draws what is new or changed in one page, shown or not; false if it is not wanted any more. */
async function fill(number, wanted) {
  const items = surface.pages[number].items, names = new Names(live), renamed = !strict;
  const bound = await Promise.all(items.map(item => bind(item, names, renamed)));
  if (!wanted()) return false;
  let moved = false;
  items.forEach((item, i) => {
    const { at, look, targets } = bound[i], key = JSON.stringify([at?.address, look, item.name, item.source, targets]);
    targets?.forEach(({ now }, i) => {
      if (!now || now.address === item.macro[i].address && JSON.stringify(now.names) === JSON.stringify(item.macro[i].names)) return;
      Object.assign(item.macro[i], now);
      moved = true;
    });
    if (at && !item.block && !item.macro && (at.address !== item.address || JSON.stringify(at.names) !== JSON.stringify(item.names))) {
      Object.assign(item, at);
      moved = true;
    }
    if (shown.has(item) && shown.get(item).key !== key) drop(item);
    if (!shown.has(item)) {
      const element = make("div", "item"), held = new Held(live);
      const tile = item.block ? new BLOCKS[item.block](held) : item.macro ? item.macro.length ? new (item.pad ? XY : Macro)(held, targets, look) : null : at && new Tile(held, at.address, look);
      element.item = item;
      if (item.macro) element.classList.add("macro");
      if (tile) element.append(tile.element);
      else if (item.macro) {
        element.append(make("div", "empty", "Put controls in it: + in the list, or Grab from Live."));
        element.firstChild.prepend(make("b", "", item.name));
      } else {
        element.append(make("div", "lost", item.name));
        element.firstChild.append(make("small", "", `not in this set: ${item.source || item.address}`));
      }
      if (look?.color) element.style.setProperty("--color", look.color);
      element.append(cross(item.name, () => { choose(item); remove(); }), make("div", "size"));
      $("page").append(element);
      const one = { element, tile, key, held };
      shown.set(item, one);
      if (number !== page) {
        element.classList.add("away");
        one.rest = setTimeout(() => held.pause(), 2000);
      }
    }
    const { element } = shown.get(item);
    element.classList.toggle("chosen", item === chosen);
    placeOf(element, item);
  });
  if (moved) store.save(surface);           // the numbers of the set as it is now
  return true;
}

async function bind(item, names, renamed) {
  if (item.block) return { at: { address: item.block } };
  if (item.macro) {
    const targets = await Promise.all(item.macro.map(async target => {
      const now = await find(target, names, renamed).catch(() => undefined);
      return { now, address: now?.address, look: now && await whatIs(now.address), from: target.from, to: target.to, axis: target.axis };
    }));
    const there = targets.filter(({ look }) => movable(look)), all = targets.length;
    const color = item.color ?? (there[0] && await colorOf(live, there[0].address));
    const source = there.length < all ? `${there.length} of ${all} in this set` : `${all} control${all > 1 ? "s" : ""}`;
    return { at: { address: "" }, targets, look: { name: item.name, source, color } };
  }
  const at = await find(item, names, renamed).catch(() => undefined);
  if (!at) return {};
  const [parameter, color] = await Promise.all([parameterAt(live, at.address), item.color ?? colorOf(live, at.address)]);
  const look = parameter ? await lookOf(live, parameter) : item.button ? { pulse: true, low: 0 } : {};
  return { at, look: { ...look, name: item.name, source: item.source, color } };
}

/** What a macro has to know of an address. */
async function whatIs(address) {
  const parameter = await parameterAt(live, address);
  return parameter ? lookOf(live, parameter) : lookOfNode(await live.node(address).catch(() => undefined));
}

function placeOf(element, { x, y, w, h }) {
  element.style.gridArea = `${y + 1} / ${x + 1} / span ${h} / span ${w}`;
  element.classList.toggle("as-fader", h >= 2 * w);     // by its cells: the same in Play and in Edit, whose page is narrower
  element.classList.toggle("as-dial", h < 2 * w);
}

function header() {
  $("title").textContent = surface.name;
  $("undo").hidden = !editing;
  $("undo").disabled = !history.length;
  $("pages").replaceChildren(...surface.pages.map(({ name }, i) => {
    const button = make("button", "", name);
    button.ariaPressed = i === page;
    button.onclick = () => { page = i; chosen = null; draw(); inspect(); surfaces(); };
    return button;
  }));
  if (editing) {
    const more = make("button", "", "+");
    more.ariaLabel = "Add a page";
    more.onclick = () => { change(() => { page = surface.pages.push({ name: String(surface.pages.length + 1), items: [] }) - 1; chosen = null; }); inspect(); };
    $("pages").append(more);
    if (surface.pages.length > 1) {
      const { name, items } = surface.pages[page];
      $("pages").children[page].after(cross(`the page ${name}`, () => {
        change(() => { surface.pages.splice(page, 1); page = Math.max(0, page - 1); chosen = null; });
        inspect();
        if (items.length) say(`Page ${name} deleted. Undo edit brings it back.`);
      }));
    }
  }
  $("pages").hidden = !editing && surface.pages.length < 2;
}

// ---- Placing: drag a control to move it, its corner to size it

$("page").addEventListener("pointerdown", event => {
  if (!editing || event.button || event.target.classList.contains("cross")) return;
  const element = event.target.closest(".item"), item = element?.item;
  choose(item ?? null);
  if (!item) return;
  event.preventDefault();
  const sizing = event.target.classList.contains("size"), box = $("page").getBoundingClientRect(), from = { ...item };
  const items = surface.pages[page].items, cell = { w: (box.width + 4) / COLUMNS, h: (box.height + 4) / ROWS };
  let to = from;
  element.setPointerCapture(event.pointerId);
  element.onpointermove = move => {
    const dx = Math.round((move.clientX - event.clientX) / cell.w), dy = Math.round((move.clientY - event.clientY) / cell.h);
    const next = sizing ? { ...from, w: Math.max(1, from.w + dx), h: Math.max(1, from.h + dy) } : { ...from, x: from.x + dx, y: from.y + dy };
    if (!fits(items, next, item)) return;   // it stays at the last free place
    element.classList.add("moving");
    placeOf(element, to = next);
  };
  element.onlostpointercapture = () => {
    element.onpointermove = element.onlostpointercapture = null;
    element.classList.remove("moving");
    const { x, y, w, h } = to;
    if (x !== from.x || y !== from.y || w !== from.w || h !== from.h) change(() => Object.assign(item, { x, y, w, h }), { bindAgain: false });
  };
});

addEventListener("keydown", event => {
  if (!editing || !chosen || event.target.matches("input")) return;
  const by = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
  if (event.key === "Delete" || event.key === "Backspace") remove();
  else if (by) {
    const next = { ...chosen, x: chosen.x + by[0], y: chosen.y + by[1] };
    if (fits(surface.pages[page].items, next, chosen)) change(() => Object.assign(chosen, { x: next.x, y: next.y }));
  } else return;
  event.preventDefault();
});

// ---- The control that is chosen: its name, its colour

const COLORS = ["#ff5a36", "#f2a33a", "#e8d44d", "#35c26b", "#3ab5c9", "#6b8cff", "#c77dff", "#f0efec"];

function choose(item) {
  if (item === chosen) return;
  chosen = item;
  for (const element of document.querySelectorAll(".item")) element.classList.toggle("chosen", element.item === chosen);
  inspect();
  mark();
}

const kind = item => item.pad ? "pad" : "macro";

/** Which way of a pad moves this, X or Y: a press changes it. */
function axisOf(target) {
  const button = make("button", "axis", target.axis === "y" ? "Y" : "X");
  button.ariaLabel = `${target.name}, axis ${button.textContent}: change it`;
  button.onclick = () => { change(() => { if (target.axis === "y") delete target.axis; else target.axis = "y"; }); inspect(); };
  return button;
}

function inspect() {
  const into = chosen?.macro;
  $("chosen").hidden = !chosen;
  $("into").hidden = !into;
  $("adding").classList.toggle("into", !!into);
  $("grab").textContent = into ? `Grab into ${kind(chosen)}` : "Grab from Live";
  if (into) $("intoName").textContent = `Adding to ${chosen.name}`;
  if (!chosen) return;
  $("itemName").value = chosen.name;
  $("itemAddress").textContent = chosen.address ?? (into ? !into.length ? chosen.pad ? "One finger moves what you put on X, left to right, and on Y, upwards." : "One control that moves several."
    : chosen.pad ? "X: left to right. Y: upwards. Press the letter to change it." : "Moves these together, each from and to a part of its range." : "a part of Live");
  $("itemMacro").hidden = !chosen.address || !!chosen.button;
  $("targets").hidden = !chosen.macro;
  $("targets").replaceChildren(...(chosen.macro ?? []).map(target => {
    const li = make("li"), name = make("span", "", target.name);
    name.title = target.source;
    name.append(make("small", "", target.source));
    li.append(name, ...(chosen.pad ? [axisOf(target)] : []), ...["from", "to"].map((end, i) => {
      const input = Object.assign(make("input"), { type: "number", min: 0, max: 100, step: 1, value: Math.round(target[end] * 100), inputMode: "numeric" });
      input.ariaLabel = `${target.name}, ${end}, %`;
      input.onchange = () => {
        const value = Math.min(100, Math.max(0, Number(input.value) || 0));
        input.value = value;
        change(() => { target[end] = value / 100; });
      };
      const cell = make("label", "", i ? "to %" : "from %");
      cell.append(input);
      return cell;
    }), cross(target.name, () => { change(() => { chosen.macro = chosen.macro.filter(one => one !== target); }); inspect(); mark(); }));
    return li;
  }));
  $("colors").hidden = !!chosen.block;
  $("colors").replaceChildren(...[undefined, ...COLORS].map(color => {
    const button = make("button", "", color ? "" : "Auto");
    if (color) button.style.background = color;
    button.ariaLabel = color ?? "the colour of the track";
    button.ariaPressed = chosen.color === color;
    button.onclick = () => { change(() => { if (color) chosen.color = color; else delete chosen.color; }); inspect(); };
    return button;
  }));
}

const remove = () => {
  change(() => { surface.pages[page].items = surface.pages[page].items.filter(item => item !== chosen); chosen = null; });
  inspect();
};
$("itemName").onchange = () => { change(() => { chosen.name = $("itemName").value; }); inspect(); };
$("intoDone").onclick = () => { grab(false); say(""); choose(null); };
$("itemMacro").onclick = async () => {     // the control becomes a macro that holds it
  const item = chosen, { address, names, name, source, x, y } = item;
  if (!movable(await whatIs(address))) return say(`${name} has no range: a macro cannot move it.`);
  change(() => {
    const items = surface.pages[page].items, bigger = { x, y, w: Math.max(2, item.w), h: Math.max(2, item.h) };
    const made = { ...macro(), macro: [{ address, names, name, source, from: 0, to: 1 }], x, y, w: item.w, h: item.h, ...(fits(items, bigger, item) ? bigger : {}) };
    if (item.color) made.color = item.color;
    items[items.indexOf(item)] = made;
    chosen = made;
  });
  inspect();
  mark();
};
$("itemCopy").onclick = () => {
  const twin = structuredClone(chosen);
  change(() => { page = add(surface, page, twin); chosen = surface.pages[page].items.at(-1); });
  inspect();
};

// ---- Adding: from the list, or by touching parameters in Live

const has = address => chosen?.macro ? chosen.macro.some(target => target.address === address) : surface.pages.some(({ items }) => items.some(item => item.address === address));

const lasting = (items, names = new Names(live)) => Promise.all(items.map(async item =>
  item.block || item.macro ? structuredClone(item) : { ...item, names: await namesIn(item.address, names) }));

async function take(items) {
  const taken = await lasting(items);
  if (!taken.length) return;
  if (chosen?.macro && !taken.some(item => item.block || item.macro)) return takeIn(chosen, taken);
  change(() => { for (const item of taken) page = add(surface, page, item); });
  if (taken[0].macro) choose(surface.pages[page].items.at(-1));
  mark();
  if (taken[0].macro) return say("Now put controls in it: + in the list, or Grab from Live.");
  say(taken.length === 1 ? `${taken[0].name} added` : `${taken.length} controls added`);
}

async function takeIn(into, items) {
  const can = await Promise.all(items.map(async item => !item.button && movable(await whatIs(item.address))));
  const good = items.filter((_, i) => can[i]).slice(0, 64 - into.macro.length), one = items.length === 1 ? items[0].name : "";
  if (!good.length) return say(`${one || "None of these"} ${one ? "has" : "have"} no range: a ${kind(into)} cannot move ${one ? "it" : "them"}.`);
  change(() => {
    for (const { address, names, name, source } of good)
      into.macro.push({ address, names, name, source, from: 0, to: 1, ...(into.pad ? nextAxis(into.macro) : {}) });
  });
  inspect();
  mark();
  say(`${one || `${good.length} controls`} in ${into.name}`);
}

let trail = [];                             // the lists opened, from the first: [{label, entries}]

async function enter(label, entries) {
  const list = { label, entries: [] };
  trail.push(list);
  $("filter").value = "";
  rows("reading");
  try { list.entries = await entries(); } catch { say("Live did not answer."); }
  if (trail.at(-1) === list) rows();
}

function rows(waiting = "") {
  const { label, entries } = trail.at(-1) ?? { label: "", entries: [] }, wanted = $("filter").value.trim().toLowerCase();
  $("back").hidden = trail.length < 2;
  $("where").textContent = label;
  const some = entries.filter(entry => entry.label.toLowerCase().includes(wanted));
  const items = some.filter(({ item, open }) => item && !item.block && !item.macro && !open).map(({ item }) => item);
  $("all").hidden = items.length < 2;
  $("all").textContent = `Add ${wanted ? "these" : "all"} (${items.length})`;
  $("all").onclick = () => take(items.filter(({ address }) => !has(address)));
  $("list").replaceChildren(...some.map(entry => {
    const li = make("li"), main = make("button", "", entry.label);
    if (entry.hint) main.append(make("small", "", `  ${entry.hint}`));
    main.onclick = () => entry.open ? enter(entry.label, entry.open) : take([entry.item]);
    li.append(main);
    if (entry.open) main.append(make("small", "", "  \u25b6"));
    if (entry.item) {
      const plus = make("button", "", "+");
      plus.ariaLabel = `Add ${entry.label}`;
      plus.onclick = () => take([entry.item]);
      li.address = entry.item.address;      // none for a block, that can be there twice
      if (li.address && !entry.item.button) li.dataset.value = "";
      li.append(plus);
    }
    return li;
  }));
  if (waiting || !some.length) $("list").append(make("li", "", waiting || (wanted ? "nothing here by that name" : "nothing here")));
  mark();
}

function mark() {
  for (const li of $("list").children) {
    if (!li.address) continue;
    const done = has(li.address);
    li.classList.toggle("done", done);
    li.lastChild.textContent = done ? "\u2713" : "+";
  }
}

$("back").onclick = () => { trail.pop(); $("filter").value = ""; rows(); };
$("filter").oninput = () => rows();
$("filter").onkeydown = async event => {    // an address, typed or pasted
  const address = $("filter").value.trim();
  if (event.key !== "Enter" || !address.startsWith("/")) return;
  const node = await live.node(address).catch(() => undefined);
  if (node?.TYPE === undefined) return say(`${address} is not the address of a value.`);
  const parts = address.split("/").filter(Boolean);
  $("filter").value = "";
  take([{ address, name: parts.at(-1) === "value" ? parts.at(-2) : parts.at(-1), source: parts.slice(0, -1).join(" "), w: 2, h: 1 }]);
};

let stopGrab;
function grab(on) {
  stopGrab?.();
  stopGrab = undefined;
  $("grab").ariaPressed = on;
  if (!on) return;
  let first = true;                         // the one that was already selected is not wanted
  stopGrab = live.listen("/live/view/selected_parameter", async at => {
    const skip = first;
    first = false;
    if (skip || !at || has(`${at}/value`)) return;
    const names = new Names(live), found = await namesIn(at, names), parts = Object.entries(found).sort(([a], [b]) => a - b).map(([, name]) => name);
    const name = found[at.split("/").length - 1] ? parts.pop() : await names.of(at) ?? "Parameter";
    if (stopGrab) take([{ address: `${at}/value`, name, source: parts.join(", "), w: 2, h: 1 }]);
  });
  say("Click a parameter in Live: it comes here.", true);
}
$("grab").onclick = () => { grab($("grab").ariaPressed !== "true"); if (!stopGrab) say(""); };

// ---- Surfaces: new, open, to and from a file

function surfaces() {
  $("surfaceName").value = surface.name;
  $("kept").textContent = inSet ? "Kept in the Live set, for every browser that opens it." : "Kept in this browser.";
  $("pageName").value = surface.pages[page].name;
  const list = store.list;
  if (!list.some(({ id }) => id === surface.id)) list.unshift({ id: surface.id, name: surface.name });   // not kept yet
  $("saved").replaceChildren(...list.map(({ id, name }) => {
    const li = make("li"), button = make("button", "", name);
    button.ariaPressed = id === surface.id;
    button.onclick = () => { const next = store.load(id); if (next) open(next); surfaces(); inspect(); };
    li.append(button, cross(name, () => forget(id), true));
    return li;
  }));
}
$("surfaceName").onchange = () => { change(() => { surface.name = $("surfaceName").value || "Surface"; }, { bindAgain: false }); surfaces(); };
$("pageName").onchange = () => { change(() => { surface.pages[page].name = $("pageName").value || String(page + 1); }, { bindAgain: false }); surfaces(); };
$("ready").onclick = async ({ target }) => {
  const { kind } = target.dataset;
  if (!kind) return;
  open(await start(kind, kind === "empty" ? "New surface" : target.textContent));
  surfaces();
  inspect();
};

/** A surface to begin with: ready made for Live; for another device, "all" is each of its values. */
async function start(kind, name) {
  const items = kind === "all" ? await everything(live) : undefined;
  if (!items) return ready(kind, name);
  const next = blank(name);
  let at = 0;
  for (const item of await lasting(items)) at = add(next, at, item);
  return next;
}
$("surfaceCopy").onclick = () => { open(copy(surface, `${surface.name} copy`)); surfaces(); inspect(); };
function forget(id) {
  store.forget(id);
  if (id === surface.id) open(store.list.map(({ id }) => store.load(id)).find(Boolean) ?? ready(isLive ? "all" : "empty", "Surface"));
  surfaces();
  inspect();
}
$("export").onclick = () => {
  const link = make("a"), url = URL.createObjectURL(new Blob([JSON.stringify(surface, null, 1)], { type: "application/json" }));
  link.href = url;
  link.download = `${surface.name.replace(/[^\p{L}\p{N} ._-]/gu, "") || "surface"}.surface.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
};
$("import").onclick = () => $("file").click();
$("file").onchange = async () => {
  const [file] = $("file").files;
  $("file").value = "";
  if (!file) return;
  try { open(parse(await file.text())); surfaces(); inspect(); say(`${surface.name} opened`); }
  catch { say(`${file.name} is not a surface.`); }
};

// ---- Play or edit, and the connection

function edit(on) {
  editing = on;
  document.body.classList.toggle("editing", on);
  $("edit").ariaPressed = on;
  $("play").ariaPressed = !on;
  $("panel").hidden = !on;
  $("grab").hidden = !on;
  if (!on) { grab(false); say(""); }
  chosen = null;
  inspect();
  draw();
  if (on && !trail.length && live.connected) enter("Set", () => browse(live, new Names(live)));
}
$("play").onclick = () => { if (editing) edit(false); };
$("edit").onclick = () => { if (!editing) edit(true); };
$("undo").onclick = () => {
  if (!history.length) return;
  say("");
  surface = JSON.parse(history.pop());
  page = Math.min(page, surface.pages.length - 1);
  chosen = null;
  store.save(surface);
  draw();
  inspect();
  mark();
  surfaces();
};
for (const [tab, section] of [["tabAdd", "adding"], ["tabSurfaces", "surfaces"]]) $(tab).onclick = () => {
  for (const [t, s] of [["tabAdd", "adding"], ["tabSurfaces", "surfaces"]]) { $(t).ariaPressed = t === tab; $(s).hidden = s !== section; }
  surfaces();
};

let stopSet;
live.addEventListener("open", async () => { // also when Live opens another set
  say("");
  setName = await live.get("/live/name").catch(() => "") || "";
  setFile = await live.get("/live/file_path").catch(() => "") || "";
  stopSet?.();
  stopSet = inSet = null;
  if (await live.node(SET).catch(() => undefined)) {
    written = await live.get(SET).catch(() => "") ?? "";
    if (writable(written)) inSet = fromSet(written);
    stopSet = live.listen(SET, heard);
  }
  const mine = inSet && setFile ? stored(`file.${setFile}`) : undefined, theirs = mine && store.load(mine.id);
  const newer = mine && (theirs ? (mine.at ?? 0) > (theirs.at ?? 0) : !inSet.surfaces.length);
  let answered = true;
  isLive = await live.get("/live/tempo").catch(() => { answered = false; }) !== undefined;
  otherName = answered && !isLive && !inSet && !setName ? `device ${live.info.NAME ?? ""}` : "";
  if (otherName) setName = `${otherName} at ${HOST}`;
  const sets = local.read("sets", {}), last = sets[setName] ?? (otherName ? sets[otherName] : store.list[0]?.id);   // never the surface of another device
  // a surface made for this set before it kept any: shown, and kept in the set at its first change
  const next = last && (store.load(last) ?? (inSet && !inSet.surfaces.length ? stored(`surface.${last}`) : undefined));
  $("transport").hidden = !isLive;
  strict = true;
  trail = [];
  if (newer) {
    open(mine);
    if (theirs) history = [JSON.stringify(theirs)];
    header();
    say("The set was closed before this surface was saved in it: here is the one of this browser." + (theirs ? " Undo edit brings back the one of the set." : ""));
  } else if (next && next.id !== surface.id) open(next, { keep: false });
  else if (!next && !surface.pages.some(({ items }) => items.length)) open(await start("all", isLive ? "Live" : "Surface"));   // the first time: everything
  else draw();
  if (editing) enter("Set", () => browse(live, new Names(live)));
});
live.listen("/live/is_playing", on => { $("playLive").ariaPressed = on; });

// The tempo: dragged up and down, a beat per minute at a time, or typed. One undo step for a drag
{
  const field = $("tempo"), LOW = 20, HIGH = 999;
  let tempo = 120, from = null, moved = false, frame = 0;
  const show = () => { if (document.activeElement !== field) field.value = tempo.toFixed(2); };
  const write = bpm => {
    if (!Number.isFinite(bpm)) return;
    tempo = Math.min(HIGH, Math.max(LOW, bpm));
    show();
    frame ||= requestAnimationFrame(() => { frame = 0; live.set("/live/tempo", tempo); });
  };
  live.listen("/live/tempo", bpm => { if (!from) { tempo = bpm; show(); } });
  field.onmousedown = event => { if (document.activeElement !== field) event.preventDefault(); };
  field.onpointerdown = event => {
    moved = false;
    if (event.button || document.activeElement === field) return;
    from = { y: event.clientY, tempo };
    field.setPointerCapture(event.pointerId);
  };
  field.onpointermove = event => {
    if (!from) return;
    const by = Math.trunc((from.y - event.clientY) / 5);
    if (!moved && !by) return;
    if (!moved) live.set("/live/begin_undo_step");
    moved = true;
    if (from.tempo + by !== tempo) write(from.tempo + by);
  };
  field.onlostpointercapture = () => {
    if (from && moved) {
      if (frame) { cancelAnimationFrame(frame); frame = 0; live.set("/live/tempo", tempo); }
      live.set("/live/end_undo_step");
    }
    from = null;
  };
  field.onclick = () => { if (!moved && document.activeElement !== field) { field.focus(); field.select(); } };
  field.onchange = () => write(parseFloat(field.value.replace(",", ".")));
  field.onblur = show;
  field.onkeydown = event => {
    const by = { ArrowUp: 1, ArrowDown: -1 }[event.key];
    if (event.key === "Enter") field.blur();
    else if (event.key === "Escape") { field.value = tempo.toFixed(2); field.blur(); }
    else if (by) { event.preventDefault(); write(tempo + by); field.value = tempo.toFixed(2); }
  };
}
$("page").addEventListener("clipopen", ({ detail: { has, midi } }) => {      // from the block Clips
  if (!has) return say("This slot is empty: touch a clip.");
  if (!midi) return say("Audio clip: it is open in Live. Steps shows MIDI clips.");
  const steps = surface.pages.map(({ items }) => items.some(({ block }) => block === "steps")), to = steps[page] ? page : steps.indexOf(true);
  say("");
  if (to < 0) return say("The clip is open in Live. Add the block Steps to this surface to edit it here.");
  if (to === page) return;
  page = to;
  draw();
  surfaces();
});
$("undoLive").onclick = () => live.set("/live/undo");
$("playLive").onclick = () => {
  const on = $("playLive").ariaPressed !== "true";
  $("playLive").ariaPressed = on;           // no echo comes back for one's own write
  live.set(on ? "/live/start_playing" : "/live/stop_playing");
};
const forLive = !new URLSearchParams(location.search).has("host");     // else the address is of any OSCQuery device
const lost = () => {
  if (live.connected) return;
  draws++;
  clear();
  $("empty")?.remove();
  say(`Nothing answers on ${HOST}. ${isLive || forLive ? "Open Live, with LiveOSCQuery." : "Check that it is running, on this network."} ` +
      "This page connects by itself.", true);
};
live.addEventListener("close", lost);
setTimeout(lost, 3000);
let again;
live.addEventListener("change", () => {     // the set changed: each control goes on with what it was bound to
  clearTimeout(again);
  again = setTimeout(() => {
    draw();
    if (editing && trail.length) { trail = []; enter("Set", () => browse(live, new Names(live))); }
  }, 300);
});
edit(false);
