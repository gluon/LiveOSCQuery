// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT
// The tests of web/layout.js and web/browse.js, run by test_surface.py. Prints the addresses browse.js gives.
import assert from "node:assert/strict";
import { macro, pad, nextAxis, COLUMNS, ROWS, SIZES, Names, add, blank, block, find, fits, fromSet, namesIn, parse, ready, spot, toSet, writable } from "../web/layout.js";
import { Targets, movable, placeOf, valueAt } from "../web/macro.js";
import { browse, colorOf, everything } from "../web/browse.js";
import { Held, chosen, follow, put } from "../web/live.js";
import { every, section, within, written } from "../web/timeline.js";

// a set as a client sees it: names and values by address
const device = (name, ...parameters) => ({ name, parameters: parameters.map(p => ({ name: p, value: 0, min: 0, max: 1 })) });
const track = (name, ...devices) => ({ name, color: 0x94c5b8, mute: false, arm: false, devices, mixer_device: { sends: [{ value: 0 }] },
                                       clip_slots: [{ has_clip: true, clip: { name: "Loop" } }, { has_clip: false }] });
const at = (set, address) => address.split("/").slice(2).reduce((o, part) => o?.[part], set);
const client = set => ({
  asked: 0,
  async get(address) { this.asked++; const v = at(set, address); return typeof v === "object" ? undefined : v; },
  async description(address) { const v = at(set, address); return v && (v.name || { scenes: "Scene", sends: "Send", clip_slots: "ClipSlot" }[address.split("/").at(-2)]); },
  async node(address) {
    const o = at(set, address), wrap = v => v && typeof v === "object"
      ? { CONTENTS: Object.fromEntries(Object.entries(v).map(([k, x]) => [k, wrap(x)])) } : { VALUE: [v] };
    return o === undefined ? undefined : wrap(o);
  },
});
const rack = { ...device("Rack", "Device On", "Macro 1"), chains: [{ name: "Deep", devices: [device("Reverb", "Device On", "Decay")] }] };
const set = () => ({ tempo: 120, tracks: [track("Drums", rack), track("Bass", device("Auto Filter", "Device On", "Frequency", "Resonance")), track("Lead")],
                     return_tracks: [{ name: "A Reverb", devices: [], mute: false, mixer_device: { sends: [] } }],
                     master_track: { name: "Main", devices: [], mixer_device: { sends: [] } }, scenes: [{ name: "Intro" }, { name: "" }] });

// places
const surface = blank("Test"), one = { address: "/a", names: {}, name: "a", source: "" };
for (let i = 0; i < 48; i++) assert.equal(add(surface, 0, { ...one, w: 2, h: 1 }), 0);
assert.equal(spot(surface.pages[0].items, 1, 1), undefined, "full");
assert.equal(add(surface, 0, one), 1, "the next page is made");
const { items } = surface.pages[0];
for (const item of items) assert.ok(fits(items, item, item));
assert.ok(!fits(items, { x: 0, y: 0, w: 1, h: 1 }) && !fits([], { x: COLUMNS - 1, y: 0, w: 2, h: 1 }) && !fits([], { x: 0, y: ROWS, w: 1, h: 1 }));

// a file: what is not known is left out, what does not fit too
const read = parse(JSON.stringify({ ...surface, more: 1, pages: [{ name: "x", items: [
  { ...one, x: 0, y: 0, w: 2, h: 1, color: "url(x)", other: 1 }, { ...one, x: 1, y: 0, w: 2, h: 1 }, { ...one, address: "no", x: 4, y: 0, w: 1, h: 1 }] }] }));
assert.deepEqual(read.pages, [{ name: "x", items: [{ ...one, x: 0, y: 0, w: 2, h: 1 }] }]);
assert.equal(read.id, surface.id);
assert.deepEqual(parse(JSON.stringify(surface)), surface);
assert.equal(parse(JSON.stringify({ ...surface, at: 1766800000000 })).at, 1766800000000);      // when it was changed: the later one wins
assert.equal("at" in parse(JSON.stringify({ ...surface, at: "1" })), false);
for (const bad of ["", "[]", "{}", '{"format":2,"pages":[]}']) assert.throws(() => parse(bad));

// a timeline: the bars that are numbered, the view kept inside the line, and the part one is in
{
  assert.deepEqual([100, 30, 10, 1].map(px => every(px)), [1, 2, 8, 64]);
  assert.deepEqual(within({ from: -8, to: 24 }, 64, 8), { from: 0, to: 32 });
  assert.deepEqual(within({ from: 50, to: 82 }, 64, 8), { from: 32, to: 64 });
  assert.deepEqual(within({ from: 10, to: 11 }, 64, 8), { from: 10, to: 18 });
  assert.deepEqual(within({ from: -100, to: 900 }, 64, 8), { from: 0, to: 64 });
  const marks = [{ time: 16 }, { time: 32 }];
  assert.deepEqual([0, 16, 24, 40, 99].map(at => section(marks, at, 48)), [{ n: -1, progress: 0 }, { n: 0, progress: 0 }, { n: 0, progress: 0.5 }, { n: 1, progress: 0.5 }, { n: 1, progress: 1 }]);
  assert.deepEqual(section([], 4, 48), { n: -1, progress: 0 });
  assert.deepEqual([[0, 4], [63.5, 4], [64, 4], [7, 3.5, 0.5], [3.25, 3.5, 0.5]].map(at => written(...at)), ["1.1", "16.4", "17.1", "3.1", "1.7"]);
}

// a macro: its targets as any control, each with its part of its range
{
  const target = { address: "/a", names: { 3: "Bass" }, name: "a", source: "b", from: 1, to: 0.25 }, made = { ...blank("x"), pages: [{ name: "1", items: [{ ...macro(), macro: [target], x: 0, y: 0 }] }] };
  assert.deepEqual(parse(JSON.stringify(made)), made);
  const [item] = parse(JSON.stringify({ format: 1, pages: [{ items: [{ macro: [{ address: "/a", from: -3, to: "x" }, { address: "no" }, null], x: 0, y: 0, w: 1, h: 1 }] }] })).pages[0].items;
  assert.deepEqual(item.macro, [{ address: "/a", names: {}, name: "", source: "", from: 0, to: 1 }]);

  const dial = { look: { low: -10, high: 10 }, from: 0.5, to: 1 }, back = { look: { low: 0, high: 127, steps: true }, from: 1, to: 0 };
  assert.deepEqual([0, 0.5, 1].map(at => valueAt(dial, at)), [0, 5, 10]);
  assert.deepEqual([0, 0.5, 1].map(at => valueAt(back, at)), [127, 64, 0]);
  const list = { look: { choices: ["a", "b", "c"].map((label, i) => ({ label, value: i + 5 })) }, from: 0, to: 1 };
  assert.deepEqual([0, 0.2, 0.3, 1].map(at => valueAt(list, at)), [5, 5, 6, 7]);
  for (const one of [dial, back, list]) for (const at of [0, 1]) assert.equal(placeOf(one, valueAt(one, at)), at);
  assert.equal(placeOf(dial, -10), 0, "below its part");
  assert.deepEqual([undefined, {}, { low: 0, high: 0 }, { low: 0, high: 1, disabled: true }, { pulse: true, low: 0, high: 1 }, { low: 0, high: 1 }].map(movable), [false, false, false, false, false, true]);
}

// a pad: a macro with two axes, that a macro does not have
{
  const on = (name, more) => ({ address: `/${name}`, names: {}, name, source: "", from: 0, to: 1, ...more });
  const made = { ...blank("x"), pages: [{ name: "1", items: [{ ...pad(), macro: [on("a"), on("b", { axis: "y" })], x: 0, y: 0 }] }] };
  assert.deepEqual(parse(JSON.stringify(made)), made);
  const [item, not] = parse(JSON.stringify({ format: 1, pages: [{ items: [{ macro: [on("a", { axis: "z" })], pad: 1, x: 0, y: 0, w: 1, h: 1 },
    { macro: [on("a", { axis: "y" })], x: 1, y: 0, w: 1, h: 1 }] }] })).pages[0].items;
  assert.ok(!("pad" in item) && !("axis" in item.macro[0]) && !("axis" in not.macro[0]));
  const filled = [];
  for (let i = 0; i < 4; i++) filled.push(nextAxis(filled));
  assert.deepEqual(filled, [{}, { axis: "y" }, {}, { axis: "y" }]);
}

// what a macro and each axis of a pad write: once for a value that stays, and their gesture around it
{
  const said = [], live = { set: (...what) => said.push(what), listen: (address, call) => { call(address === "/a" ? 5 : 1); return () => said.push(["stop", address]); } };
  const all = new Targets(live, [{ address: "/s", look: { choices: [{ value: false }, { value: true }] }, from: 0, to: 1 },
    { address: "/a", look: { low: 0, high: 10, begin: "/b", end: "/e" }, from: 0, to: 1 }, { address: "/gone", look: undefined, from: 0, to: 1 }]);
  assert.equal(all.size, 2);
  let place;
  all.listen(at => { place = at; })();
  assert.equal(place, 0.5, "the first with a range, not the switch");
  all.begin(); all.move(0.1); all.move(0.2); all.end();
  assert.deepEqual(said, [["stop", "/a"], ["/b"], ["/s", false], ["/a", 1], ["/a", 2], ["/e"]]);
  new Targets(live, []).listen(at => { place = at; });
  assert.equal(place, 0, "an axis with nothing on it");
}

// the surfaces that are ready: each page holds what it is given, and a file gives them back
for (const kind of ["all", "grid", "mixer", "empty"]) {
  const made = ready(kind, "x");
  for (const { items } of made.pages) for (const item of items) assert.ok(fits(items, item, item), kind);
  assert.deepEqual(parse(JSON.stringify(made)), made);
}
assert.deepEqual(ready("all", "x").pages.map(({ name }) => name), ["Clips", "Steps", "Arrangement", "Mixer", "Device"]);
for (const kind of Object.keys(SIZES)) assert.equal(add(blank("x"), 0, block(kind)), 0, "fits an empty page");

// the set keeps the whole surface, blocks included (/live/surfaces), and nothing but surfaces
{
  const all = ready("all", "Live"), mine = blank("Mine");
  add(mine, 0, { ...one, w: 2, h: 1 });
  add(mine, 0, block("mixer"));
  const kept = fromSet(JSON.stringify({ format: 1, surfaces: [all, mine, 7, { pages: "no" }, null] }));
  assert.deepEqual(kept, { format: 1, surfaces: [all, mine], unread: [{ pages: "no" }] });
  assert.equal(kept.surfaces[0].pages.flatMap(({ items }) => items).filter(item => item.block).length, 7);
  assert.deepEqual(fromSet(""), { format: 1, surfaces: [], unread: [] });
  assert.deepEqual(fromSet("not json"), { format: 1, surfaces: [], unread: [] });
  assert.equal(fromSet(JSON.stringify({ surfaces: Array(150).fill(mine) })).surfaces.length, 100);
  // what a later version of the app made is given back whole, though it is not shown
  const later = { format: 2, id: "x", layers: [1] }, wheel = { block: "wheel", x: 0, y: 0, w: 1, h: 1, speed: 3 };
  const mixed = { ...mine, pages: [{ name: "1", items: [{ ...one, x: 2, y: 0, w: 1, h: 1 }, wheel] }] };
  const back = JSON.parse(toSet(fromSet(JSON.stringify({ format: 1, surfaces: [later, mixed] }))));
  assert.deepEqual(back, { format: 1, surfaces: [{ ...mixed, pages: [{ name: "1", items: [mixed.pages[0].items[0]], later: [wheel] }] }, later] });
  assert.deepEqual(fromSet(JSON.stringify(back)).surfaces[0].pages[0].later, [wheel], "again");
  assert.equal(JSON.parse(toSet(fromSet(JSON.stringify({ surfaces: Array(150).fill(mine) })))).surfaces.length, 150);
  assert.deepEqual(["", "{}", "not json", '{"format":1}', '{"format":2}'].map(writable), [true, true, true, true, false]);
}
assert.equal(parse(JSON.stringify({ format: 1, pages: [{ items: [{ block: "constructor", x: 0, y: 0, w: 1, h: 1 }] }] })).pages[0].items.length, 0);

// addresses that last
const cutoff = "/live/tracks/1/devices/0/parameters/1/value", before = set(), names = await namesIn(cutoff, new Names(client(before)));
assert.deepEqual(names, { 3: "Bass", 5: "Auto Filter", 7: "Frequency" });
const where = async (change, renamed) => { const now = set(); change(now); return (await find({ address: cutoff, names }, new Names(client(now)), renamed)); };
assert.equal((await where(() => {})).address, cutoff);
assert.equal((await where(s => s.tracks.unshift(track("New")))).address, "/live/tracks/2/devices/0/parameters/1/value", "a track added before");
assert.equal((await where(s => s.tracks[1].devices.unshift(device("EQ", "Device On")))).address, "/live/tracks/1/devices/1/parameters/1/value", "a device added before");
assert.equal(await where(s => { s.tracks[1].name = "Sub"; }), undefined, "another set: not this track");
assert.deepEqual(await where(s => { s.tracks[1].name = "Sub"; }, true), { address: cutoff, names: { ...names, 3: "Sub" } }, "renamed while open");
assert.equal(await where(s => s.tracks.splice(1), true), undefined, "deleted");
assert.equal((await where(s => { for (let i = 0; i < 20; i++) s.tracks.unshift(track(`T${i}`)); })).address, "/live/tracks/21/devices/0/parameters/1/value", "far");
assert.equal((await where(s => { s.tracks[1].name = "x"; s.tracks.push(track("Bass", device("Auto Filter", "Device On", "Frequency"))); })).address,
             "/live/tracks/3/devices/0/parameters/1/value", "by its name, elsewhere");

// what a set has to offer
const live = client(set()), known = new Names(live), top = await browse(live, known), found = new Set();
assert.deepEqual(top.map(e => e.label), ["Clips", "Steps", "Arrangement", "Device", "Mixer", "Macro", "XY pad", "Transport", "Drums", "Bass", "Lead", "A Reverb", "Main", "Scenes"]);
const walk = async entries => { for (const e of entries) { if (e.item?.address) found.add(e.item.address); if (e.open) await walk(await e.open()); } };
await walk(top);
for (const address of [cutoff, "/live/tracks/0/devices/0/chains/0/devices/0/parameters/1/value", "/live/tracks/0/clip_slots/0/fire", "/live/scenes/1/fire",
                       "/live/master_track/mixer_device/volume/value", "/live/return_tracks/0/mute"]) assert.ok(found.has(address), address);
assert.ok(!found.has("/live/tracks/0/clip_slots/1/fire") && !found.has("/live/master_track/mute") && !found.has("/live/return_tracks/0/arm"));
assert.equal(await colorOf(live, cutoff), "#94c5b8");
assert.equal(await colorOf(live, "/live/tempo"), undefined);

// any other device, by its tree
const other = { async get() { return undefined; }, async description() { return undefined; }, async node() { return { CONTENTS: { synth: { CONTENTS: {
  cutoff: { FULL_PATH: "/synth/cutoff", TYPE: "f", ACCESS: 3, DESCRIPTION: "Hz" }, hidden: { FULL_PATH: "/synth/hidden", TYPE: "f", ACCESS: 0 } } } } }; } };
const [anyMacro, anyPad, synth] = await browse(other, new Names(other));
assert.deepEqual(anyMacro.item.macro, [], "a macro, for any device");
assert.ok(anyPad.item.pad);
assert.deepEqual((await synth.open()).map(e => e.item?.address), ["/synth/cutoff", undefined]);

assert.deepEqual((await everything(other)).map(({ address }) => address), ["/synth/cutoff"]);
assert.equal(await everything(live), undefined, "Live has blocks");

console.log(JSON.stringify([...found]));

// a control of a page one left: it listens to nothing, and goes on where it was
{
  const device = new class extends EventTarget {
    held = { "/a": 1, "/b": 1 }; calls = new Map(); writes = [];
    async get(address) { return this.held[address]; }
    set(address, value) { this.writes.push([address, value]); }
    listen(address, call) {
      const calls = this.calls.get(address) ?? this.calls.set(address, new Set()).get(address);
      calls.add(call);
      call(this.held[address]);
      return () => calls.delete(call);
    }
    live(address, value) { this.held[address] = value; for (const call of this.calls.get(address) ?? []) call(value); }
  }(), held = new Held(device), heard = [], count = () => [...device.calls.values()].reduce((n, calls) => n + calls.size, 0);
  const stop = held.listen("/a", value => heard.push(value));
  held.pause();
  device.live("/a", 2);
  const late = held.listen("/b", value => heard.push(`b${value}`));
  assert.equal(count(), 0);
  assert.deepEqual(heard, [1]);
  held.resume();
  held.resume();
  assert.equal(count(), 2);
  assert.deepEqual(heard, [1, 2, "b1"]);
  held.pause();
  stop();
  late();
  held.resume();
  assert.equal(count(), 0);

  // the device sends a client none of its own writes: the rest of the page follows a choice all the same
  const seen = [], end = follow(held, "/a", value => seen.push(value));
  put(held, "/a", 5);
  assert.deepEqual(device.writes, [["/a", 5]]);
  assert.deepEqual(seen, [2, 5]);
  assert.equal(await chosen(device, "/a"), 5, "before Live has it");
  device.live("/a", 3);                     // late: from before the write
  assert.deepEqual(seen, [2, 5]);
  await new Promise(done => setTimeout(done, 700));
  assert.deepEqual(seen, [2, 5, 3], "Live kept something else");
  device.live("/a", 4);
  end();
  put(device, "/a", 6);
  assert.deepEqual(seen, [2, 5, 3, 4]);

  // a choice made while the page is away waits for it to be back: what it would start to read then has no answer
  const away = [];
  device.live("/a", 6);
  await new Promise(done => setTimeout(done, 700));
  follow(held, "/a", value => away.push(value));
  held.pause();
  put(device, "/a", 7);
  device.held["/a"] = 7;
  assert.deepEqual(away, [6]);
  held.resume();
  assert.deepEqual(away, [6, 7]);
}
