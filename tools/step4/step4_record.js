// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT
// step4_record.js: every message it receives, one line each, appended to
// received.txt beside the patch: "<milliseconds since 1970> <message>".
// tools/step4_max_auto.py reads that file. Written for Max's js object (ES5).

autowatch = 0;
inlets = 1;
outlets = 0;

var owner = this.patcher;
var target = null;

function where() {
    if (target === null) {
        var p = owner.filepath;     // the patch's own path, as Max writes it
        target = p.substring(0, p.lastIndexOf("/") + 1) + "received.txt";
    }
    return target;
}

function record(words) {
    var f = new File(where(), "write", "TEXT");
    if (!f.isopen) {
        post("step4_record: cannot open " + where() + "\n");
        return;
    }
    f.position = f.eof;
    f.writeline(new Date().getTime() + " " + words);
    f.close();
}

function anything() {
    record([messagename].concat(arrayfromargs(arguments)).join(" "));
}

function bang() {
    record("bang");
}

function msg_int(v) {
    record("int " + v);
}

function msg_float(v) {
    record("float " + v);
}
