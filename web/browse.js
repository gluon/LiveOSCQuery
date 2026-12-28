// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * What a device has to offer, one list at a time, so that a large set is never
 * read whole. browse(live) is the first list; each entry is
 *
 *     {label, hint, open: () => entries, item: {address, name, source, w, h}}
 *
 * with `open` for what holds more, and `item` for what a surface can show.
 * Ableton Live is shown as Live shows it, any other OSCQuery device by its tree.
 */
import { SIZES, block, macro, pad } from "./layout.js";
import { hex, parametersOf } from "./live.js";

const get = (live, address) => live.get(address).catch(() => undefined);

/** Live describes what has no name by its kind: it is then counted, as Live does. */
const named = (name, kind, n) => name && name !== kind ? name : `${kind} ${n + 1}`;

export async function browse(live, names) {
  const entries = await (await get(live, "/live/tempo") === undefined ? tree(live, "/") : set(live, names));
  entries.splice(entries.filter(({ item }) => item?.block).length, 0, { label: "Macro", hint: "one control for several", item: macro() },
    { label: "XY pad", hint: "one finger, two axes", item: pad() });     // after the blocks
  return entries;
}

/** Every value of another device, as controls: what a first surface holds. Undefined for Live, which has blocks. */
export async function everything(live, most = 480) {
  if (await get(live, "/live/tempo") !== undefined) return undefined;
  const found = [], walk = async entries => {
    for (const { item, open } of entries) {
      if (found.length >= most) return;
      if (item) found.push(item); else if (open) await walk(open());
    }
  };
  await walk(await tree(live, "/"));
  return found;
}

/** The colour of the track an address of Live goes through; undefined without one. */
export async function colorOf(live, address) {
  const track = /^\/live\/(tracks|return_tracks)\/\d+|^\/live\/master_track/.exec(address)?.[0];
  const rgb = track && await get(live, `${track}/color`);
  return rgb === undefined ? undefined : hex(rgb);
}

async function set(live, names) {
  const [tracks, returns, scenes] = await Promise.all(["tracks", "return_tracks", "scenes"].map(kind => names.in(`/live/${kind}`)));
  const leaf = (address, name, more) => ({ label: name, item: { address: `/live/${address}`, name, source: "", w: 2, h: 1, ...more } });
  return [
    ...Object.keys(SIZES).map(kind => block(kind)).map(item => ({ label: item.name, hint: "block", item })),
    { label: "Transport", open: () => [
      leaf("is_playing", "Play"), leaf("tempo", "Tempo"), leaf("metronome", "Metronome"), leaf("tap_tempo", "Tap tempo"),
      leaf("stop_all_clips", "Stop all clips"), leaf("undo", "Undo"), leaf("redo", "Redo"), leaf("session_record", "Session record"),
      leaf("record_mode", "Record"), leaf("loop", "Loop"), leaf("capture_midi", "Capture MIDI"), leaf("back_to_arranger", "Back to arrangement")] },
    ...tracks.map(([n, name]) => ({ label: name, hint: "track", open: () => track(live, names, `/live/tracks/${n}`, name, scenes) })),
    ...returns.map(([n, name]) => ({ label: name, hint: "return", open: () => track(live, names, `/live/return_tracks/${n}`, name) })),
    { label: "Main", hint: "track", open: () => track(live, names, "/live/master_track", "Main") },
    { label: "Scenes", open: () => scenes.map(([n, name]) => ({ label: named(name, "Scene", n), hint: "launch",
      item: { address: `/live/scenes/${n}/fire`, name: named(name, "Scene", n), source: "Scene", button: true, w: 2, h: 1 } })) },
  ];
}

async function track(live, names, at, name, scenes) {
  const own = (leaf, label, more) => ({ label, item: { address: `${at}/${leaf}`, name: label, source: name, w: 1, h: 1, ...more } });
  const [sends, devices, returns, mute, arm] = await Promise.all([
    names.in(`${at}/mixer_device/sends`), names.in(`${at}/devices`), names.in("/live/return_tracks"),
    get(live, `${at}/mute`), get(live, `${at}/arm`)]);
  return [
    own("mixer_device/volume/value", "Volume", { h: 4 }), own("mixer_device/panning/value", "Pan"),
    ...sends.map(([n]) => own(`mixer_device/sends/${n}/value`, `Send ${returns[n]?.[1] ?? n + 1}`)),
    ...(mute === undefined ? [] : [own("mute", "Mute"), own("solo", "Solo")]), ...(arm === undefined ? [] : [own("arm", "Arm")]),
    ...(scenes ? [own("stop_all_clips", "Stop clips", { button: true })] : []),
    ...(scenes ? [{ label: "Clips", open: () => clips(live, at, name, scenes) }] : []),
    ...devices.map(([n, label]) => ({ label, hint: "device", open: () => device(live, names, `${at}/devices/${n}`, `${name}, ${label}`) })),
  ];
}

async function clips(live, at, name, scenes) {
  const all = await Promise.all(scenes.map(async ([n]) => {
    if (!await get(live, `${at}/clip_slots/${n}/has_clip`)) return undefined;
    const label = named(await live.description(`${at}/clip_slots/${n}/clip`).catch(() => ""), "Clip", n);
    return { label, hint: "launch", item: { address: `${at}/clip_slots/${n}/fire`, name: label, source: name, button: true, w: 2, h: 1 } };
  }));
  return all.filter(Boolean);
}

async function device(live, names, at, source) {
  const [parameters, chains] = await Promise.all([parametersOf(live, at).catch(() => []), names.in(`${at}/chains`)]);
  return [
    ...chains.map(([n, name]) => ({ label: name, hint: "chain", open: async () => {
      const devices = await names.in(`${at}/chains/${n}/devices`);
      return [["volume", "Volume", 4], ["panning", "Pan", 1]].map(([leaf, label, h]) => ({ label, item: {
        address: `${at}/chains/${n}/mixer_device/${leaf}/value`, name: label, source: `${source}, ${name}`, w: 1, h } }))
        .concat(devices.map(([m, label]) => ({ label, hint: "device", open: () => device(live, names, `${at}/chains/${n}/devices/${m}`, `${source}, ${label}`) })));
    } })),
    ...parameters.map(({ address, look }) => ({ label: look.name, item: { address, name: look.name, source, w: 2, h: 1 } })),
  ];
}

/** Any other device: its tree, read once. */
async function tree(live, path) {
  const inside = node => Object.entries(node.CONTENTS ?? {}).map(([name, child]) => ({
    label: name, hint: child.CONTENTS ? "" : child.DESCRIPTION ?? "",
    open: child.CONTENTS && (() => inside(child)),
    item: child.TYPE === undefined || child.ACCESS === 0 ? undefined
      : { address: child.FULL_PATH, name, source: child.FULL_PATH.split("/").slice(1, -1).join(" "), w: 2, h: 1 } }));
  return inside(await live.node(path) ?? {});
}
