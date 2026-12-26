// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * A mixer for the open Live set: a strip for each track, with its fader, its
 * meter, mute and solo, and the transport above. The page is mixer.html.
 */
import { OSCQuery } from "./oscquery.js";
import { deviceHost, hex } from "./live.js";

const $ = id => document.getElementById(id);
const make = (tag, className, text) => Object.assign(document.createElement(tag), { className: className ?? "", textContent: text ?? "" });

// The computer that runs Live: the one that serves this page, or ?host=192.0.2.10
const HOST = deviceHost();
const live = new OSCQuery(HOST);

let stops = [], builds = 0;
const listen = (address, call) => stops.push(live.listen(address, call));

async function build() {
  const mine = ++builds;                    // a later change of the set replaces this build
  const tracks = Object.keys((await live.node("/tracks").catch(() => undefined))?.CONTENTS ?? {})
    .filter(n => /^\d+$/.test(n)).map(Number).sort((a, b) => a - b);
  if (mine !== builds) return;
  for (const stop of stops.splice(0)) stop();
  $("message").hidden = true;
  $("status").textContent = `${tracks.length} tracks`;
  $("mixer").replaceChildren(...tracks.map(strip));
}

function strip(n) {
  const track = `/tracks/${n}`;             // the common schema: tracks from 1, volume in dB
  const at = `/live/tracks/${n - 1}`;       // Live's object model: tracks from 0
  const position = `${at}/mixer_device/volume/value`;      // the fader itself, 0 to 1
  const element = make("section", "strip"), name = make("div", "name"), db = make("div", "db");
  const fader = make("div", "fader"), level = make("div", "level"), handle = make("div", "handle");
  const switches = make("div", "switches"), mute = make("button", "", "M"), solo = make("button", "", "S");
  for (const [k, v] of [["role", "slider"], ["tabindex", "0"], ["aria-orientation", "vertical"], ["aria-valuemin", "0"], ["aria-valuemax", "100"]])
    fader.setAttribute(k, v);
  fader.append(level, handle);
  switches.append(mute, solo);
  element.append(name, fader, db, switches);
  let value = 0, held = false, waiting = false;

  const show = v => {
    value = v;
    handle.style.bottom = `${v * 100}%`;
    fader.ariaValueNow = Math.round(v * 100);
  };
  const move = v => {                       // by hand: at most one message per image
    show(Math.min(1, Math.max(0, v)));
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => { waiting = false; live.set(position, value); });
  };
  const drag = event => {
    const box = fader.getBoundingClientRect();
    move((box.bottom - event.clientY) / box.height);
  };
  fader.onpointerdown = event => { held = true; fader.setPointerCapture(event.pointerId); drag(event); };
  fader.onpointermove = event => { if (held) drag(event); };
  fader.onlostpointercapture = () => { held = false; };
  fader.onkeydown = event => {
    const step = { ArrowUp: 0.01, ArrowDown: -0.01, PageUp: 0.1, PageDown: -0.1 }[event.key];
    if (step) { event.preventDefault(); move(value + step); }
  };
  for (const [button, address] of [[mute, `${track}/mute`], [solo, `${track}/solo`]]) {
    button.ariaPressed = false;
    button.onclick = () => {
      const on = button.ariaPressed !== "true";
      button.ariaPressed = on;              // the device sends a client no echo of its own write
      live.set(address, on);
    };
    listen(address, on => { button.ariaPressed = !!on; });
  }
  listen(`${track}/name`, text => {
    name.textContent = name.title = text;
    fader.ariaLabel = `${text} volume`;
    mute.ariaLabel = `Mute ${text}`;
    solo.ariaLabel = `Solo ${text}`;
  });
  listen(position, v => { if (!held) show(v); });
  listen(`${track}/volume`, dB => { db.textContent = dB <= -70 ? "-inf" : `${dB.toFixed(1)} dB`; });
  listen(`${at}/output_meter_level`, v => { level.style.transform = `scaleY(${v})`; });
  listen(`${at}/color`, rgb => element.style.setProperty("--color", hex(rgb)));
  return element;
}

$("play").onclick = () => { $("play").ariaPressed = true; live.set("/transport/play", true); };
$("stop").onclick = () => { $("play").ariaPressed = false; live.set("/transport/stop", true); };
$("tempo").onchange = event => { if (event.target.checkValidity() && event.target.value) live.set("/transport/tempo", +event.target.value); };
live.listen("/transport/play", on => { $("play").ariaPressed = !!on; });
live.listen("/transport/tempo", bpm => { if (document.activeElement !== $("tempo")) $("tempo").value = +bpm.toFixed(2); });

live.addEventListener("open", build);       // also when Live starts again, with another set perhaps
const lost = () => {
  if (live.connected) return;
  $("status").textContent = "not connected";
  builds++;
  for (const stop of stops.splice(0)) stop();
  $("mixer").replaceChildren();
  $("message").hidden = false;
  $("message").textContent = location.protocol === "file:"
    ? "This page was opened as a file, which LiveOSCQuery refuses. Serve the folder of the repository with " +
      "“python3 -m http.server 8000”, then open http://localhost:8000/web/mixer.html."
    : `LiveOSCQuery does not answer on ${HOST}. Open Live, with LiveOSCQuery chosen as a control surface. ` +
      "This page connects by itself.";
};
live.addEventListener("close", lost);
setTimeout(lost, 3000);
let timer;
live.addEventListener("change", ({ detail }) => {   // a track added, deleted or moved
  if (!detail.some(path => /^\/((live\/)?tracks(\/\d+)?)?$/.test(path) || path === "/live")) return;
  clearTimeout(timer);
  timer = setTimeout(build, 200);
});
