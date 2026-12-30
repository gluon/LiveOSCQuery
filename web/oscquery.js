// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * An OSCQuery client for browsers, in one file, with no dependency.
 *
 *     import { OSCQuery } from "./oscquery.js";
 *     const device = new OSCQuery("192.0.2.10:7120");
 *     device.listen("/tracks/1/volume", dB => console.log(dB));   // now, then at each change
 *     device.set("/tracks/1/volume", -6);
 *
 * It reads over HTTP, and listens and writes over the WebSocket: a browser has
 * no UDP and cannot look for devices on the network, so it needs an address.
 * It connects again by itself. See README.md, in this folder.
 */
export class OSCQuery extends EventTarget {
  #http; #socket; #timer; #closed = false;
  #listeners = new Map();                   // address -> {calls: Set, heard: how many values came on the socket}
  #sending = null;                          // the last set() that is not sent yet
  #types = new Map();                       // address -> promise of its TYPE, "" if it has none
  #changed = new Set(); #changeTimer;       // the paths whose listeners are to be asked for again
  #reading = 0; #waiting = [];              // HTTP requests under way, and those that wait for one to end
  #asked = new Map(); #answers = true;      // questions on the WebSocket: address -> those who wait; whether the device answers
  #batch = null; #batches = [];             // questions sent together, and those whose last answer is awaited
  #containers = false;                      // whether the device answers for its containers there, the root first
  #root; #rooted = () => {};                // resolves once that is known: at the root's answer, or after 200 ms
  #linger; #written = new Map();            // what this client wrote in the last second: address -> {value, timer}

  /** What the device says of itself (HOST_INFO), once connected. */
  info = {};

  /**
   * @param {string} [host] "address:port", or a URL; the host that serves the page when left out
   * retry: ms between two attempts to connect. linger: ms an address is still listened to once nobody
   * wants it, so that a page that shows it again has its value at once.
   */
  constructor(host = globalThis.location?.host, { retry = 2000, linger = 0 } = {}) {
    super();
    if (!host) throw new TypeError("OSCQuery: the device's address is needed, such as 192.0.2.10:7120");
    this.#http = new URL(/^https?:\/\//.test(host) ? host : `http://${host}`).origin;
    this.retry = retry;
    this.#linger = linger;
    this.#connect();
  }

  /** True while the WebSocket is open. */
  get connected() { return this.#socket?.readyState === 1; }

  /** Resolves when connected: at once if it already is. */
  get ready() {
    return this.connected ? Promise.resolve(this)
      : new Promise(done => this.addEventListener("open", () => done(this), { once: true }));
  }

  /** The description of an address: TYPE, RANGE, ACCESS, CONTENTS... undefined if the device has none. */
  async node(address, attribute = "") {
    const path = address.split("/").map(encodeURIComponent).join("/");
    if (this.#reading >= 6) await new Promise(turn => this.#waiting.push(turn));
    else this.#reading++;
    try {
      const answer = await fetch(this.#http + path + (attribute && `?${attribute}`));
      if (answer.status === 404 || answer.status === 204) return undefined;
      if (!answer.ok) throw new Error(`OSCQuery: ${answer.status} for ${address}`);
      return await answer.json();
    } finally {                             // its place goes to the next one waiting
      const next = this.#waiting.shift();
      if (next) next(); else this.#reading--;
    }
  }

  /** The value of an address now: an array if it has several, undefined if it has none. */
  async get(address) { return single((await this.#ask(address, "VALUE"))?.VALUE); }

  /**
   * What the device says an address is, a text; undefined if there is no such address. LiveOSCQuery gives the name
   * of the track, the device or the parameter, as it is now. Hundreds at once are quick, where the device answers
   * for its containers on the WebSocket.
   */
  async description(address) {
    if (this.connected) await this.#root;
    return (await (this.#containers ? this.#ask(address, "DESCRIPTION") : this.node(address, "DESCRIPTION")))?.DESCRIPTION;
  }

  /**
   * Calls `call(value, address)` with the value of now, then with each change,
   * also after a reconnection. Returns the function that stops it.
   */
  listen(address, call) {
    let entry = this.#listeners.get(address);
    if (!entry) this.#listeners.set(address, entry = { calls: new Set(), heard: 0 });
    entry.calls.add(call);
    if (this.connected) {
      if (entry.last) queueMicrotask(() => { if (entry.last) this.#tell(entry, entry.last[0], address, [call]); });
      else if (entry.calls.size === 1) this.#subscribe(address);
      else this.#read(address, [call]);
    }
    return () => {
      if (!entry.calls.delete(call) || entry.calls.size) return;
      const end = () => {
        if (entry.calls.size || this.#listeners.get(address) !== entry) return;
        this.#listeners.delete(address);
        this.#command("IGNORE", address);
      };
      clearTimeout(entry.end);
      if (this.#linger) entry.end = setTimeout(end, this.#linger); else end();
    };
  }

  /**
   * Writes one or several values, with the types the device states. Nothing to
   * give for an address that is only triggered. Resolves to false, with
   * nothing sent, when the device is not connected. What is written is sent in
   * the order of the calls: one to an address whose type is not known yet asks
   * for it, and the next ones wait, half a second at most.
   */
  set(address, ...values) {
    const sending = this.#set(this.#sending, address, values), over = () => { if (this.#sending === sending) this.#sending = null; };
    this.#sending = sending;
    sending.then(over, over);
    return sending;
  }

  async #set(before, address, values) {
    if (!this.#types.has(address)) {
      const asked = this.#ask(address, "TYPE").then(n => n?.TYPE ?? "");
      this.#types.set(address, asked);
      asked.catch(() => this.#types.delete(address));
    }
    const type = await this.#types.get(address);
    if (before) await Promise.race([before.catch(() => {}), new Promise(done => setTimeout(done, 500))]);
    const message = encode(address, type, values);
    if (!this.connected) return false;
    this.#socket.send(message);
    if (!values.length) return true;
    decode(message, (_, written) => {       // no echo comes back for one's own write: it is the value held now
      this.#forget(address);
      const value = single(written), timer = setTimeout(() => this.#written.delete(address), 1000);
      this.#written.set(address, { value, timer });
      const entry = this.#listeners.get(address);
      if (entry) { entry.heard++; entry.last = [value]; }
    });
    return true;
  }

  /** Disconnects, for good. */
  close() {
    this.#closed = true;
    clearTimeout(this.#timer);
    clearTimeout(this.#changeTimer);
    for (const address of this.#written.keys()) this.#forget(address);
    this.#socket?.close();
  }

  async #connect() {
    const again = () => { if (!this.#closed) this.#timer = setTimeout(() => this.#connect(), this.retry); };
    try {
      this.info = await this.node("/", "HOST_INFO") ?? {};
    } catch { return again(); }
    if (this.#closed) return;
    const url = new URL(this.#http.replace("http", "ws"));
    if (this.info.WS_IP) url.hostname = this.info.WS_IP;
    if (this.info.WS_PORT) url.port = this.info.WS_PORT;
    const socket = this.#socket = new WebSocket(url);
    let opened = false;
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      opened = true;
      this.#answers = true;
      this.#root = new Promise(done => { this.#rooted = done; setTimeout(done, 200); });
      socket.send("/?ACCESS&FULL_PATH");
      this.#types.clear();
      for (const address of this.#listeners.keys()) this.#subscribe(address);
      this.dispatchEvent(new Event("open"));
    };
    socket.onmessage = ({ data }) => typeof data === "string" ? this.#text(data) : this.#values(data);
    socket.onclose = () => {
      this.#rooted();
      this.#batches = [];
      this.#batch = null;
      this.#containers = false;
      for (const entry of this.#listeners.values()) entry.last = null;
      if (opened) this.dispatchEvent(new Event("close"));
      again();
    };
  }

  #forget(address) {
    clearTimeout(this.#written.get(address)?.timer);
    this.#written.delete(address);
  }

  #command(COMMAND, DATA) { if (this.connected) this.#socket.send(JSON.stringify({ COMMAND, DATA })); }

  #subscribe(address) {
    this.#listeners.get(address).last = null;
    this.#command("LISTEN", address);
    this.#read(address);
  }

  /**
   * One attribute, asked on the WebSocket: many at once cost little there, where HTTP makes a connection
   * for each. An address that is not answered is asked over HTTP, and so is everything if the device answers none.
   */
  async #ask(address, attribute) {
    if (!this.connected || !this.#answers) return this.node(address, attribute);
    const answer = await new Promise(done => {
      const waiting = this.#asked.get(address) ?? [], one = { attribute, done };
      this.#asked.set(address, [...waiting, one]);
      one.give = nothing => {               // null: the device has no answer; undefined: none came in time
        clearTimeout(one.timer);
        const all = this.#asked.get(address) ?? [], left = all.filter(each => each !== one);
        if (left.length === all.length) return;
        if (left.length) this.#asked.set(address, left); else this.#asked.delete(address);
        done(nothing);
      };
      one.timer = setTimeout(() => one.give(), 500);
      if (this.#containers && !this.#batch) {       // the root is asked last: its answer says that no other one will come
        const batch = this.#batch = [];
        queueMicrotask(() => {
          this.#batch = null;
          if (!this.connected) return;
          this.#batches.push(batch);
          this.#socket.send("/?ACCESS&FULL_PATH");
        });
      }
      this.#batch?.push(one);
      this.#socket.send(`${address.split("/").map(encodeURIComponent).join("/")}?${attribute}&FULL_PATH`);
    });
    if (answer && attribute in answer) { this.#answers = "yes"; return answer; }
    if (answer === null && attribute === "DESCRIPTION") return undefined;     // no such address: HTTP would say 404
    const node = await this.node(address, attribute);
    if (!answer && node && attribute in node && this.#answers !== "yes") this.#answers = false;
    return node;
  }

  async #read(address, calls) {             // the value of now, unless a newer one came meanwhile
    const entry = this.#listeners.get(address), heard = entry.heard;
    // a device may answer what it held before one's own write, and never correct it
    const value = this.#written.has(address) ? this.#written.get(address).value
      : single((await this.#ask(address, "VALUE").catch(() => undefined))?.VALUE);
    if (value === undefined || entry.heard !== heard) return;
    entry.last = [value];
    this.#tell(entry, value, address, calls);
  }

  #tell(entry, value, address, calls = entry.calls) {
    for (const call of [...calls]) {
      if (!entry.calls.has(call)) continue; // stopped meanwhile
      try { call(value, address); } catch (error) { (globalThis.reportError ?? console.error)(error); }
    }
  }

  #values(data) {
    try {
      decode(new Uint8Array(data), (address, values) => {
        const entry = this.#listeners.get(address);
        if (!entry) return;
        entry.heard++;
        this.#forget(address);
        entry.last = [single(values)];
        this.#tell(entry, entry.last[0], address);
      });
    } catch (error) { console.warn("OSCQuery: a message that cannot be read", error); }
  }

  #text(text) {
    let command, data, node;
    try { ({ COMMAND: command, DATA: data } = node = JSON.parse(text)); } catch { return; }
    if (command === undefined && this.#asked.has(node?.FULL_PATH)) {
      const waiting = this.#asked.get(node.FULL_PATH), one = waiting.find(each => each.attribute in node) ?? waiting[0];
      clearTimeout(one.timer);
      if (waiting.length > 1) this.#asked.set(node.FULL_PATH, waiting.filter(each => each !== one));
      else this.#asked.delete(node.FULL_PATH);
      return one.done(node);
    }
    if (command === undefined && node?.FULL_PATH === "/") {
      if (!this.#containers) { this.#containers = true; this.#rooted(); return; }
      for (const one of this.#batches.shift() ?? []) one.give(null);
      return;
    }
    if (!/^(PATH_|ATTRIBUTES_CHANGED)/.test(command)) return;
    const paths = (command === "PATH_RENAMED" ? [data?.OLD, data?.NEW] : [data?.FULL_PATH ?? data])
      .filter(path => typeof path === "string");
    this.#types.clear();
    for (const address of this.#written.keys()) this.#forget(address);
    for (const path of paths) this.#changed.add(path);
    clearTimeout(this.#changeTimer);        // an address may name something else now: asked again, once settled
    this.#changeTimer = setTimeout(() => {
      const changed = [...this.#changed];
      this.#changed.clear();
      for (const address of this.#listeners.keys())
        if (changed.some(path => path === "/" || address === path || address.startsWith(`${path}/`))) this.#subscribe(address);
      this.dispatchEvent(new CustomEvent("change", { detail: changed }));
    }, 100);
  }
}

const single = values => Array.isArray(values) && values.length < 2 ? values[0] : values;

// ---- OSC 1.0: an address, the types, the arguments, each padded to 4 bytes

const pad = text => {
  const bytes = new TextEncoder().encode(text);
  return [...bytes, ...new Uint8Array(4 - bytes.length % 4)];
};

const number = (method, size, value) => {
  const view = new DataView(new ArrayBuffer(size));
  view[method](0, value);
  return new Uint8Array(view.buffer);
};

const colour = value => Array.from({ length: 4 }, (_, i) => parseInt(String(value).slice(1 + 2 * i, 3 + 2 * i) || "ff", 16));

/** One OSC message. `type` is a TYPE of OSCQuery; for "" the types are those of the values. */
export function encode(address, type, values) {
  values = values.flat(Infinity);
  let tags = "";
  const data = [];
  const stated = [...type.replace(/[^a-zA-Z]/g, "")], wanted = stated.filter(tag => !"IN".includes(tag));
  if (!values.length && !/^[TFIN]*$/.test(stated.join("")))
    throw new TypeError(`OSCQuery: ${address} takes a value of type ${type}`);
  const types = values.length ? values.map((value, i) => wanted[i] ?? guess(value)) : stated;
  types.forEach((tag, i) => {
    const value = values[i];
    if (tag === "T" || tag === "F") tag = value === undefined || value && value !== "false" ? "T" : "F";
    else if (tag === "i") data.push(...number("setInt32", 4, Math.round(value)));
    else if (tag === "f") data.push(...number("setFloat32", 4, value));
    else if (tag === "d") data.push(...number("setFloat64", 8, value));
    else if (tag === "h") data.push(...number("setBigInt64", 8, BigInt(typeof value === "bigint" ? value : Math.round(value))));
    else if (tag === "s" || tag === "S") data.push(...pad(String(value)));
    else if (tag === "r") data.push(...colour(value));
    else if (tag !== "I" && tag !== "N") throw new TypeError(`OSCQuery: ${address} is of type ${tag}, which this client does not write`);
    tags += tag;
  });
  return new Uint8Array([...pad(address), ...pad(`,${tags}`), ...data]);
}

const guess = value => typeof value === "boolean" ? "T" : typeof value === "string" ? "s" : typeof value === "bigint" ? "h" : "f";

/** Calls `hear(address, values)` for each message of a packet, those of its bundles included. */
export function decode(bytes, hear) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let at = 0;
  const skip = size => { at += size; return at - size; };
  const text = () => {
    const end = bytes.indexOf(0, at);
    if (end < 0) throw new RangeError("a text with no end");
    const found = new TextDecoder().decode(bytes.subarray(at, end));
    at = end + 4 - end % 4;
    return found;
  };
  const address = text();
  if (address === "#bundle") {
    for (at += 8; at < bytes.length;) {     // after its time, each element with its size
      const size = view.getInt32(skip(4));
      decode(bytes.subarray(at, skip(size) + size), hear);
    }
    return;
  }
  const read = {
    i: () => view.getInt32(skip(4)), f: () => view.getFloat32(skip(4)), d: () => view.getFloat64(skip(8)),
    h: () => { const v = view.getBigInt64(skip(8)); return Number.isSafeInteger(Number(v)) ? Number(v) : v; },
    s: text, S: text, T: () => true, F: () => false, N: () => null, I: () => Infinity,
    r: () => `#${[...bytes.subarray(at, skip(4) + 4)].map(b => b.toString(16).padStart(2, "0")).join("")}`.toUpperCase(),
    c: () => String.fromCodePoint(view.getInt32(skip(4))), t: () => view.getBigUint64(skip(8)), m: () => bytes.slice(at, skip(4) + 4),
    b: () => { const size = view.getInt32(skip(4)); return bytes.slice(at, skip(size + (4 - size % 4) % 4) + size); },
  };
  const values = [], open = [values];
  for (const tag of text().slice(1)) {
    if (tag === "[") { const inner = []; open.at(-1).push(inner); open.push(inner); }
    else if (tag === "]") open.pop();
    else if (read[tag]) open.at(-1).push(read[tag]());
    else throw new TypeError(`type ${tag} of ${address}`);
  }
  hear(address, values);
}
