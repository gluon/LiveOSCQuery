// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT
//
// web/oscquery.js against the device over real sockets (tools/fake_live.py),
// in Node, whose fetch and WebSocket are a browser's. Run by
// tests/test_web_client.py, which gives the Python to use and messages encoded
// by the other end's own code:
//
//     node tests/web_client.mjs <python> < messages.json

import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { OSCQuery, decode, encode } from "../web/oscquery.js";

const python = process.argv[2], tools = fileURLToPath(new URL("../tools/", import.meta.url));
const sleep = ms => new Promise(done => setTimeout(done, ms));
const freePort = () => new Promise(done => {
  const server = createServer().listen(0, "127.0.0.1", () => { const { port } = server.address(); server.close(() => done(port)); });
});
async function until(what, test, seconds = 10) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; await sleep(20)) if (test()) return;
  assert.fail(`${what}: not within ${seconds} s`);
}
async function test(name, run) {
  await run();
  console.log(`ok ${name}`);
}

const folder = mkdtempSync(join(tmpdir(), "web-client-")), log = join(folder, "Log.txt");
const http = await freePort(), osc = await freePort();
let live;
async function start() {
  live = spawn(python, [join(tools, "fake_live.py"), "--name", `web-${http}`, "--http-port", http, "--osc-port", osc,
    "--listen", "localhost", "--dir", folder, "--log", log, "--seconds", "120"], { stdio: "ignore" });
}
const stop = () => new Promise(done => { live.once("exit", done); live.kill(); });
const inLive = code => JSON.parse(execFileSync(python, [join(tools, "live.py"), "--dir", folder, "--log", log, "exec", code])).result;

const VOLUME = "/live/tracks/0/mixer_device/volume/value", NAME = "/tracks/1/name";
const devices = [];
const client = () => { const d = new OSCQuery(`127.0.0.1:${http}`, { retry: 200 }); devices.push(d); return d; };

try {
  // ---- OSC, against messages encoded and read by the other end's code

  await test("messages encoded by Python are read, bundles included", () => {
    for (const { hex, messages } of JSON.parse(readFileSync(0, "utf8"))) {
      const got = [];
      decode(new Uint8Array(Buffer.from(hex, "hex")), (address, values) => got.push([address, values]));
      assert.deepEqual(got, messages);
    }
  });

  await test("each type written is read back", () => {
    for (const [type, values, back = values] of [
      ["f", [0.5]], ["d", [0.1]], ["i", [2.6], [3]], ["h", [2 ** 40]], ["s", ["été"]], ["s", ["four"]], ["T", [true]], ["F", [true]],
      ["T", [0], [false]], ["T", [], [true]], ["I", [], [Infinity]], ["N", [], [null]], ["", []], ["r", ["#FF8000C0"]],
      ["ff", [[0.5, 1]], [0.5, 1]], ["", [true, "a", 0.5], [true, "a", 0.5]], ["I", [4]],
    ]) {
      let got;
      const bytes = encode("/a", type, values);
      assert.equal(bytes.length % 4, 0);
      decode(bytes, (_, read) => { got = read; });
      assert.deepEqual(got, back, `${type} ${JSON.stringify(values)}`);
    }
    assert.throws(() => encode("/a", "f", []), /takes a value/);
  });

  // ---- The device

  const a = client(), early = [];
  a.listen(VOLUME, v => early.push(v));     // before the device exists
  start();
  await a.ready;

  await test("it says what it is, and describes an address", async () => {
    assert.equal(a.info.NAME, `web-${http}`);
    const node = await a.node(VOLUME);
    assert.equal(node.TYPE, "f");
    assert.equal(typeof node.RANGE[0].MAX, "number");
    assert.equal(await a.node("/no/such/address"), undefined);
    assert.equal(await a.get("/no/such/address"), undefined);
  });

  await test("a listener set before the connection has the value of now", () => until("the value", () => early.length === 1));

  await test("a write reaches Live and the other client, not the writer", async () => {
    const b = client(), heard = [];
    await b.ready;
    b.listen(VOLUME, (v, address) => heard.push([v, address]));
    await until("b's first value", () => heard.length === 1);
    assert.equal(await a.set(VOLUME, 0.25), true);
    await until("b's second value", () => heard.length === 2);
    assert.deepEqual(heard[1], [0.25, VOLUME]);
    assert.equal(await a.get(VOLUME), 0.25);
    assert.equal(early.length, 1);
    await b.set(VOLUME, 0.5);
    await until("a hears b", () => early.at(-1) === 0.5);
    b.close();
  });

  await test("what is written is sent in the order of the calls, the first write to an address included", async () => {
    const c = client(), sent = [], send = WebSocket.prototype.send;
    await c.ready;
    await c.set("/live/tempo", 111);
    WebSocket.prototype.send = function (data) {
      if (typeof data !== "string") sent.push(new TextDecoder("latin1").decode(data).split("\0")[0]);
      return send.call(this, data);
    };
    try {                                   // the type of the first is asked, the one of the second is known
      await Promise.all([c.set("/live/metronome", true), c.set("/live/tempo", 112), c.set("/live/no/such", 1).catch(() => 0), c.set("/live/tempo", 113)]);
    } finally { WebSocket.prototype.send = send; }
    assert.deepEqual(sent.filter(address => address !== "/live/no/such"), ["/live/metronome", "/live/tempo", "/live/tempo"]);
    await until("the last tempo", () => inLive("result = song.tempo") === 113);
    c.close();
  });

  await test("types come from the device: a bool from 1, a text", async () => {
    await a.set("/live/tracks/0/mute", 1);
    await until("the mute", () => inLive("result = song.tracks[0].mute") === true);
    await a.set(NAME, "Basse é");
    await until("the name", () => inLive("result = song.tracks[0].name") === "Basse é");
  });

  await test("a listener stopped hears nothing more, and the other one still does", async () => {
    const one = [], two = [], stopOne = a.listen(NAME, v => one.push(v));
    a.listen(NAME, v => two.push(v));
    await until("both", () => one.length && two.length);
    stopOne();
    const before = one.length;
    const listened = async () => JSON.stringify(await a.node("/", "PEERS")).split(NAME).length - 1;
    assert.equal(await listened(), 1, "one LISTEN for two calls");
    inLive("song.tracks[0].name = 'Drums'\nresult = 1");
    await until("the second", () => two.at(-1) === "Drums");
    assert.equal(one.length, before);
    const stopThree = a.listen("/tracks/2/name", () => {}), peers = async () => JSON.stringify(await a.node("/", "PEERS"));
    await sleep(200);
    assert.match(await peers(), /tracks.2.name/);
    stopThree();
    await sleep(200);
    assert.doesNotMatch(await peers(), /tracks.2.name/, "the last call stopped: IGNORE");
  });

  await test("an answer older than a change that came meanwhile is dropped", async () => {
    const { fetch } = globalThis, { send } = WebSocket.prototype, heard = [];
    let release;
    WebSocket.prototype.send = function (data) {      // the question on the WebSocket is lost: it is asked over HTTP
      if (!String(data).startsWith("/tracks/2/mute?")) send.call(this, data);
    };
    globalThis.fetch = async (...args) => {
      const answer = await fetch(...args);
      if (String(args[0]).includes("/tracks/2/mute")) await new Promise(done => { release = done; });
      return answer;
    };
    a.listen("/live/tracks/1/mute", () => {});
    a.listen("/tracks/2/mute", v => heard.push(v));
    await until("the answer held", () => release);
    inLive("song.tracks[1].mute = True\nresult = 1");
    await until("the change", () => heard.length === 1);
    release();
    await sleep(100);
    globalThis.fetch = fetch;
    WebSocket.prototype.send = send;
    assert.deepEqual(heard, [true]);
  });

  await test("first values come on the WebSocket, with no HTTP request, and what has none there over HTTP", async () => {
    const c = client(), { fetch } = globalThis, asked = [], heard = new Map(), text = "/live/tracks/0/devices/0/parameters/1/value_text";
    await c.ready;
    globalThis.fetch = (...args) => { asked.push(String(args[0])); return fetch(...args); };
    const names = ["/live/tempo", "/live/tracks/0/name", "/live/tracks/1/name", "/tracks/1/mute", VOLUME];
    for (const address of [...names, text, "/no/such/address"]) c.listen(address, v => heard.set(address, v));
    await until("the values", () => heard.size === names.length + 1);
    await until("the address that is not there asked too", () => asked.length === 2);
    globalThis.fetch = fetch;
    assert.ok(asked.some(url => url.includes(text)) && asked.some(url => url.includes("/no/such/address")), asked.join(" "));
    assert.equal(heard.get("/live/tracks/0/name"), inLive("result = song.tracks[0].name"));
    assert.equal(heard.get(VOLUME), inLive("result = song.tracks[0].mixer_device.volume.value"));
    c.close();
  });

  await test("hundreds of descriptions at once, on the WebSocket, and what is not there is known without waiting", async () => {
    const c = client(), { fetch } = globalThis, asked = [];
    await c.ready;                          // at once: the first questions wait for the device to say that it answers for containers
    globalThis.fetch = (...args) => { asked.push(String(args[0])); return fetch(...args); };
    const inLiveName = inLive("result = song.tracks[0].name"), began = performance.now(), some = await Promise.all(Array.from({ length: 300 }, () => c.description("/live/tracks/0")));
    assert.ok(some.every(name => name === inLiveName), String(some[0]));
    assert.equal(asked.length, 0);
    assert.equal(await c.description("/live/tracks/99"), undefined);
    assert.equal(asked.length, 0, "what is not there is not asked again over HTTP, for a 404");
    globalThis.fetch = fetch;
    assert.ok(performance.now() - began < 450, "no timer waited for");
    c.close();
  });

  await test("a device that answers nothing on the WebSocket is read over HTTP, and asked no more", async () => {
    const c = client(), { send } = WebSocket.prototype, asked = [], heard = [];
    await c.ready;
    WebSocket.prototype.send = function (data) {
      if (String(data).startsWith("/")) asked.push(data); else send.call(this, data);
    };
    c.listen("/live/tempo", v => heard.push(v));
    await until("the value", () => heard.length === 1);
    c.listen("/live/tracks/0/name", v => heard.push(v));
    await until("the next value", () => heard.length === 2, 0.4);
    WebSocket.prototype.send = send;
    assert.equal(asked.length, 1);
    c.close();
  });

  await test("with linger, an address shown again has its value at once, one's own write included", async () => {
    const c = new OSCQuery(`127.0.0.1:${http}`, { retry: 200, linger: 600 }), heard = [];
    devices.push(c);
    await c.ready;
    const stop = c.listen("/live/tempo", v => heard.push(v));
    await until("the value", () => heard.length === 1);
    stop();
    inLive("song.tempo = 97.0\nresult = 1");
    await sleep(200);
    assert.equal(heard.length, 1, "stopped");
    const again = c.listen("/live/tempo", v => heard.push(v));
    await Promise.resolve();
    assert.equal(heard.at(-1), 97);
    await c.set("/live/tempo", 101);
    c.listen("/live/tempo", v => heard.push(["other", v]));
    await until("its own write", () => String(heard.at(-1)) === "other,101");
    again();
    c.close();
  });

  await test("an address listened to right after one's own write has that write", async () => {
    const c = client();
    await c.ready;
    for (const bpm of [80, 90, 100]) {
      const heard = [];
      await c.set("/live/tempo", bpm);
      const stop = c.listen("/live/tempo", v => heard.push(v));
      await until(`${bpm}`, () => heard.at(-1) === bpm);
      stop();
      await sleep(50);
    }
    c.close();
  });

  await test("a track inserted: the listener of an address follows what it now names", async () => {
    const names = [], changes = [];
    a.listen(NAME, v => names.push(v));
    a.addEventListener("change", event => changes.push(...event.detail));
    await until("the name", () => names.at(-1) === "Drums");
    inLive("import fake_set\nsong.tracks = [fake_set.Track(song, 'New')] + song.tracks\nresult = 1");
    await until("the new name", () => names.at(-1) === "New");
    await until("the change said", () => changes.length > 0);
    inLive("song.tracks[0].name = 'Newer'\nresult = 1");
    await until("its next change", () => names.at(-1) === "Newer");
  });

  await test("200 addresses at once: on the WebSocket, or six requests at a time", async () => {
    const { fetch } = globalThis;
    let now = 0, most = 0;
    globalThis.fetch = (...args) => { most = Math.max(most, ++now); return fetch(...args).finally(() => now--); };
    const values = await Promise.all(Array.from({ length: 200 }, () => a.get(VOLUME)));
    assert.equal(most, 0);
    assert.equal(values.filter(v => typeof v === "number").length, 200);
    const nodes = await Promise.all(Array.from({ length: 200 }, () => a.node(VOLUME, "VALUE")));
    globalThis.fetch = fetch;
    assert.equal(most, 6);
    assert.equal(nodes.filter(({ VALUE: [v] }) => typeof v === "number").length, 200);
  });

  await test("Live quit and started again: connected again, listeners kept", async () => {
    let closed = 0;
    a.addEventListener("close", () => closed++);
    await stop();
    await until("closed", () => closed === 1 && !a.connected);
    assert.equal(await a.set(VOLUME, 0.1).catch(() => false), false);
    const before = early.length;
    start();
    await a.ready;
    await until("the value again", () => early.length > before);
    const last = early.length;
    inLive("song.tracks[0].mixer_device.volume.value = 0.125\nresult = 1");
    await until("a change again", () => early.length > last && early.at(-1) === 0.125);
  });

  await test("closed for good", async () => {
    a.close();
    await sleep(600);
    assert.equal(a.connected, false);
  });
} finally {
  for (const device of devices) device.close();
  live?.kill();
  rmSync(folder, { recursive: true, force: true });
}
console.log("all passed");
