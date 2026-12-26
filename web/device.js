// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * The device selected in Live, under your fingers: click one in Live, and the
 * page takes its parameters. Any device: Live's own, a plug-in, Max for Live.
 * The page is device.html.
 */
import { OSCQuery } from "./oscquery.js";
import { Tile } from "./tile.js";
import { deviceHost, hex, lookOf, parametersOf } from "./live.js";

const $ = id => document.getElementById(id);
const say = text => { $("message").textContent = text; $("message").hidden = !text; $("tiles").hidden = !!text; };

// The computer that runs Live: the one that serves this page, or ?host=192.0.2.10
const HOST = deviceHost();
const live = new OSCQuery(HOST);
const SELECTED = "/live/view/selected_track";

let track = "", device = "";                // the addresses of what is shown
let parameters = [], page = 0, size = 0;    // of the device, but for its on/off, which is the first in Live
let held = false;                           // Hold: the selection of Live is no longer followed
let trackStops = [], deviceStops = [], tileStops = [], builds = 0, turns = 0;
const stop = stops => { for (const end of stops.splice(0)) end(); };

// ---- What is selected in Live

function showTrack(address) {
  if (held || address === track) return;
  track = address;
  stop(trackStops);
  $("trackName").textContent = "";
  showDevice("");
  if (!track) return say("Select a track in Live.");
  trackStops.push(
    live.listen(`${track}/name`, name => { $("trackName").textContent = name; }),
    live.listen(`${track}/color`, rgb => document.documentElement.style.setProperty("--color", hex(rgb))),
    live.listen(`${track}/view/selected_device`, address => { if (!held) showDevice(address); }));
  neighbours();
}

async function neighbours() {               // the arrows, through the tracks that are not returns nor the main one
  const mine = track, place = track.match(/^\/live\/tracks\/(\d+)$/)?.[1];
  for (const [button, n] of [["before", place - 1], ["after", +place + 1]]) {
    const there = place !== undefined && n >= 0 && await live.get(`/live/tracks/${n}/name`).catch(() => undefined) !== undefined;
    if (mine !== track) return;
    $(button).disabled = !there;
    $(button).onclick = () => {
      release();
      live.set(SELECTED, `/live/tracks/${n}`);
      showTrack(`/live/tracks/${n}`);       // no echo comes back for one's own write
    };
  }
}

async function showDevice(address, again = false) {
  if (address === device && !again) return;
  const mine = ++builds, kept = address === device ? page : 0;
  device = address;
  stop(deviceStops);
  stop(tileStops);
  const [names, all = []] = await Promise.all([deviceNames(track), address ? parametersOf(live, address) : []]).catch(() => []);
  if (mine !== builds) return;              // another one was clicked meanwhile
  $("devices").replaceChildren(...(names ?? []).map((name, i) => {
    const button = document.createElement("button"), at = `${track}/devices/${i}`;
    button.textContent = button.title = name;
    button.ariaPressed = at === address;
    button.onclick = () => { release(); live.set("/live/view/select_device", at); };
    return button;
  }));
  $("devices").querySelector("[aria-pressed=true]")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  const power = all.shift();
  $("power").disabled = !power;
  $("power").ariaPressed = false;
  if (power) {
    deviceStops.push(live.listen(power.address, on => { $("power").ariaPressed = on > 0; }));
    $("power").onclick = () => {
      const on = $("power").ariaPressed !== "true";
      $("power").ariaPressed = on;
      live.set(power.address, on ? power.look.high : power.look.low);
    };
  }
  parameters = all;
  page = kept;
  size = 0;
  say(!address ? "Click a device in Live." : all.length ? "" : "This device has no parameter.");
  lay();
}

async function deviceNames(track) {         // by eight, and not the container: a whole rack is a lot to read
  const names = [];
  while (track && names.length % 8 === 0) {
    const more = await Promise.all(Array.from({ length: 8 }, (_, i) => live.get(`${track}/devices/${names.length + i}/name`)));
    names.push(...more.filter(name => name !== undefined));
    if (more[0] === undefined) break;
  }
  return names;
}

// ---- The tiles: as many as fit, the rest on other pages

function lay() {
  const box = $("tiles").getBoundingClientRect();
  if (!box.width) return;
  const columns = Math.min(8, Math.max(2, Math.floor(box.width / 165))), rows = Math.max(1, Math.floor(box.height / 125));
  if (columns * rows === size) return;
  size = columns * rows;
  const pages = Math.ceil(parameters.length / size) || 1;
  page = Math.min(page, pages - 1);
  const shown = Math.min(rows, Math.ceil(parameters.length / columns));
  $("tiles").style.gridTemplate = `repeat(${pages > 1 ? rows : Math.max(shown, Math.min(rows, 2))}, minmax(0, 1fr)) / repeat(${columns}, minmax(0, 1fr))`;
  $("pages").replaceChildren(...(pages > 1 ? Array.from({ length: pages }, (_, i) => {
    const button = document.createElement("button");
    button.textContent = i + 1;
    button.ariaLabel = `Page ${i + 1} of ${pages}`;
    button.onclick = () => { page = i; turn(); };
    return button;
  }) : []));
  $("status").textContent = parameters.length ? `${parameters.length} parameters` : "";
  turn();
}

function turn() {                           // only the parameters in view are listened to
  stop(tileStops);
  [...$("pages").children].forEach((button, i) => { button.ariaPressed = i === page; });
  const shown = parameters.slice(page * size, (page + 1) * size), mine = ++turns;
  Promise.all(shown.map(parameter => lookOf(live, parameter))).then(looks => {
    if (mine !== turns) return;             // turned again meanwhile
    const tiles = shown.map(({ address }, i) => new Tile(live, address, looks[i]));
    tileStops.push(...tiles.map(tile => () => tile.remove()));
    $("tiles").replaceChildren(...tiles.map(tile => tile.element));
  });
}

// ---- Hold, and the connection

function release() {
  held = false;
  $("hold").ariaPressed = false;
}

$("hold").onclick = async () => {
  held = !held;
  $("hold").ariaPressed = held;
  if (held || !live.connected) return;
  showTrack(await live.get(SELECTED) ?? "");
  if (track) showDevice(await live.get(`${track}/view/selected_device`) ?? "");
};

live.listen(SELECTED, showTrack);
live.addEventListener("open", async () => {         // also when Live starts again, with another set perhaps
  release();
  track = device = "";
  say("Select a track in Live.");
  showTrack(await live.get(SELECTED) ?? "");
});
const lost = () => { if (!live.connected) say(`LiveOSCQuery does not answer on ${HOST}. Open Live, with LiveOSCQuery ` +
                                              "chosen as a control surface. This page connects by itself."); };
live.addEventListener("close", lost);
setTimeout(lost, 3000);
live.addEventListener("change", ({ detail }) => {   // devices added, removed or moved: the same address may be another one
  if (detail.some(path => path === "/" || path.startsWith("/live/tracks"))) neighbours();
  if (track && detail.some(path => `${track}/devices`.startsWith(path) || path.startsWith(`${track}/devices`))) showDevice(device, true);
});
new ResizeObserver(() => lay()).observe($("tiles"));
