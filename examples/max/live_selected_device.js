// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT
//
// The first 8 parameters of the device selected in Live, for live_selected_device.maxpat.
// Inlet: what udpreceive hears, "start", "renew" and "dial <0 to 7> <0. to 1.>".
// Outlet 0: OSC messages for udpsend. Outlet 1: <0 to 7> name|text|position <value>.

autowatch = 1;
inlets = 1;
outlets = 2;

var PORT = jsarguments[1] || 9002;      // the port of the patch's udpreceive
var TRACK = "/live/view/selected_track";
var heard = {};                         // address -> what to do with its value
var alive = {};                         // the addresses Live has answered: the ones to renew
var selected = "", device = "";          // the addresses of the track and the device shown
var low = [], high = [], held = [];

function listen(address, action) {
	heard[address] = action;
	outlet(0, "/oscquery/listen", address, PORT);
}

function ignore(address) {
	if (!(address in heard)) return;
	delete heard[address];
	delete alive[address];
	outlet(0, "/oscquery/ignore", address, PORT);
}

function ask(address, action) {         // a value read once
	listen(address, function (value) { ignore(address); action(value); });
}

function start() {
	forget(function () { return true; });
	selected = device = "";
	listen(TRACK, track);
}

function renew() {                      // a subscription lasts 60 s
	if (!alive[TRACK]) return start();  // Live was not there, or has restarted
	alive = {};
	for (var address in heard) outlet(0, "/oscquery/listen", address, PORT);
}

function forget(which) {
	for (var address in heard) if (which(address)) ignore(address);
}

function track(address) {               // the track selected in Live, by its address
	if (address === selected) return;   // each renewal gives it again
	selected = address;
	forget(function (a) { return a !== TRACK; });
	show_device("");
	if (address) listen(address + "/view/selected_device", show_device);
}

function show_device(address) {
	if (address === device) return;
	device = address;
	forget(function (a) { return a.indexOf("/parameters/") >= 0; });
	for (var i = 0; i < 8; i++) {
		outlet(1, i, "name", "-");
		outlet(1, i, "text", "-");
		outlet(1, i, "position", 0);
		held[i] = "";
		if (address) parameter(i, address + "/parameters/" + (i + 1));      // 0 is the device's on/off
	}
}

function parameter(i, address) {
	ask(address + "/name", function (name) {        // no answer: the device has fewer parameters
		held[i] = address;
		show(i, "name", name);
		ask(address + "/min", function (v) { low[i] = v; });
		ask(address + "/max", function (v) {
			high[i] = v;
			listen(address + "/value", function (value) {
				outlet(1, i, "position", (value - low[i]) / (high[i] - low[i]));
			});
		});
		listen(address + "/value_text", function (text) { show(i, "text", text); });
	});
}

function show(i, what, text) {          // a message box quotes a text with spaces, and a word that reads as a number
	outlet(1, i, what, String(text).replace(/ /g, "\u00a0"));               // so no-break spaces, one word
}

function dial(i, position) {
	if (held[i]) outlet(0, held[i] + "/value", low[i] + position * (high[i] - low[i]) + 0.0);
}

function anything(value) {              // an OSC message: its address, then its value
	var action = heard[messagename];
	if (!action) return;
	alive[messagename] = true;
	action(value === undefined ? "" : value);
}
