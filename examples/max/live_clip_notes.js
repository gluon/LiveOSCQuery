// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT
//
// Reads and rewrites the notes of the clip shown in Live, for live_clip_notes.maxpat.
// Inlet: what udpreceive hears, "renew", "transpose <semitones>", "reverse", "pattern", "clear".
// Outlet 0: OSC messages for udpsend. Outlet 1: a line to show.

autowatch = 1;
inlets = 1;
outlets = 2;

var PORT = jsarguments[1] || 9003;      // the port of the patch's udpreceive
var CLIP = "/live/view/detail_clip";
var LIMIT = 9000;                       // bytes: the most one datagram holds on macOS, less its address
var clip = "";

function say(text) {                    // no-break spaces: a message box quotes a text with spaces
	outlet(1, String(text).replace(/ /g, "\u00a0"));
}

function renew() {                      // a subscription lasts 60 s
	outlet(0, "/oscquery/listen", CLIP, PORT);
}

function anything(value) {
	if (messagename !== CLIP) return;
	clip = value || "";
	say(clip || "no clip shown in Live");
}

// The notes are read over HTTP, which has no size limit, changed, and written back as one message:
// Live replaces them all, in one undo step.
function edit(change) {
	if (!clip) return say("no clip shown in Live");
	var request = new XMLHttpRequest();
	request.open("GET", "http://127.0.0.1:7120" + clip + "/notes?VALUE");
	request.onreadystatechange = function () {
		if (this.readyState !== 4) return;
		var body;
		try {
			body = JSON.parse(this.responseText || this._getResponseKey("body"));
			body = JSON.parse(body.VALUE[0]).notes;
		} catch (e) {
			return say("no notes at this address: is it a MIDI clip?");
		}
		write(change(body));
	};
	request.send();
}

function write(notes) {
	var text = JSON.stringify({ notes: notes.map(short) });
	if (text.length > LIMIT) return say(notes.length + " notes: too many for one message");
	outlet(0, clip + "/notes", text);
	say(notes.length + " notes written");
}

function short(note) {                  // what Live fills in by itself is left out
	var out = { pitch: note.pitch, start_time: round(note.start_time), duration: round(note.duration),
		velocity: round(note.velocity) };
	if (note.mute) out.mute = 1;
	if (note.probability < 1) out.probability = round(note.probability);
	if (note.velocity_deviation) out.velocity_deviation = round(note.velocity_deviation);
	if (note.release_velocity !== undefined && note.release_velocity !== 64) out.release_velocity = round(note.release_velocity);
	return out;
}

function round(x) { return Math.round(x * 1e6) / 1e6; }

function transpose(semitones) {
	edit(function (notes) {
		var fits = notes.every(function (n) { return n.pitch + semitones >= 0 && n.pitch + semitones <= 127; });
		if (fits) notes.forEach(function (n) { n.pitch += semitones; });
		return notes;
	});
}

function reverse() {
	edit(function (notes) {
		if (!notes.length) return notes;
		var from = Math.min.apply(null, notes.map(function (n) { return n.start_time; }));
		var to = Math.max.apply(null, notes.map(function (n) { return n.start_time + n.duration; }));
		notes.forEach(function (n) { n.start_time = from + to - n.start_time - n.duration; });
		return notes;
	});
}

function pattern() {                    // one bar of sixteenths, in a minor pentatonic
	if (!clip) return say("no clip shown in Live");
	var scale = [0, 3, 5, 7, 10, 12, 15, 17], notes = [];
	for (var i = 0; i < 16; i++)
		if (Math.random() < 0.7)
			notes.push({ pitch: 48 + scale[Math.floor(Math.random() * scale.length)], start_time: i / 4,
				duration: 0.2, velocity: 60 + Math.floor(Math.random() * 60) });
	write(notes);
}

function clear() {
	if (clip) write([]);
}
