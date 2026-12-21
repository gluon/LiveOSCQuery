# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Commands for development, run on Live's thread: python3 tools/live.py exec.

tools/live.py writes .command, JSON {"id", "code"}, at the root of this
folder. At its next tick the app runs the code with `app`, `song` and `Live`
in its namespace, and writes .command.out, JSON {"id", "ok", "result",
"stdout", "error", "ms"}: `result` is what the code assigned to the name
result. Only a change of .command runs it: the command present when the app
starts is not run again.
"""

import contextlib
import io
import json
import os
import time
import traceback


def _stamp(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


class Commands:
    def __init__(self, app, folder):
        self.app = app
        self.path = os.path.join(folder, ".command")
        self.out = os.path.join(folder, ".command.out")
        self.stamp = _stamp(self.path)

    def poll(self):
        stamp = _stamp(self.path)
        if stamp == self.stamp:
            return
        self.stamp = stamp
        try:
            with open(self.path, encoding="utf-8") as f:
                command = json.load(f)
        except (OSError, ValueError) as e:
            self.app.log(f"command unreadable: {e}")
            return
        self.run(command.get("id"), command.get("code", ""))

    def run(self, ident, code):
        try:
            import Live
        except ImportError:
            Live = None
        names = {"app": self.app, "song": self.app.song(), "Live": Live, "result": None}
        stdout = io.StringIO()
        start = time.perf_counter()
        error = None
        try:
            with contextlib.redirect_stdout(stdout):
                exec(code, names)
        except Exception:
            error = traceback.format_exc()
        ms = (time.perf_counter() - start) * 1000
        result = names.get("result")
        try:
            json.dumps(result)
        except (TypeError, ValueError):
            result = repr(result)
        answer = {"id": ident, "ok": error is None, "result": result, "stdout": stdout.getvalue(),
                  "error": error, "ms": ms}
        temporary = self.out + ".tmp"
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(answer, f)
        os.replace(temporary, self.out)
        self.app.log(f"command {ident}: {'ok' if error is None else 'failed'} in {ms:.1f} ms")
