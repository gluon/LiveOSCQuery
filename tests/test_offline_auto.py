# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""tools/offline_auto.py, without Live: what it reads from ps and lsof, the
folder it expects, and that it restores what it moved.

    .venv/bin/python -m unittest discover tests
"""

import json
import os
import sys
import tempfile
import threading
import unittest
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import offline_auto as auto  # noqa: E402
import package  # noqa: E402


class Reading(unittest.TestCase):
    def test_bound_reads_lsof(self):
        text = ("COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME\n"
                "Live 501 j 40u IPv4 0x1 0t0 TCP 127.0.0.1:7120 (LISTEN)\n"
                "Live 501 j 41u IPv6 0x2 0t0 TCP [::1]:7120 (LISTEN)\n")
        self.assertEqual(auto.bound(text, 7120), ["127.0.0.1", "[::1]"])
        self.assertEqual(auto.bound("Live 501 j 40u IPv4 0x1 0t0 TCP *:7120 (LISTEN)\n", 7120), ["*"])
        self.assertEqual(auto.bound("", 7120), [])

    @unittest.skipUnless(sys.platform == "darwin", "tools/offline_auto.py drives Live on macOS only")
    def test_only_live_12_is_ours_but_any_live_stops_the_run(self):
        ps = ("  501 /Applications/Ableton Live 12 Suite.app/Contents/MacOS/Live\n"
              "  502 /Applications/Ableton Live 13 Beta.app/Contents/MacOS/Live\n"
              "  503 /Applications/Max.app/Contents/MacOS/Max\n")
        self.assertEqual(auto.live_processes(ps), [501])
        self.assertEqual(len(auto.any_live(ps)), 2)
        self.assertEqual(auto.any_live("  503 /Applications/Max.app/Contents/MacOS/Max\n"), [])

    def test_a_guid_is_32_hexadecimal_characters(self):
        self.assertTrue(auto.is_guid("0123456789abcdef0123456789abcdef"))
        self.assertFalse(auto.is_guid(None))
        self.assertFalse(auto.is_guid("0123"))

    def test_the_expected_folder_is_the_archive_s_top(self):
        tops = sorted({p.split("/")[0] for p in package.files()})
        self.assertEqual(tops, auto.LISTED)

    def test_guid_from_file_is_true_only_on_a_track_holding_a_guid_of_its_own(self):
        g, h = "a" * 32, "b" * 32
        self.assertEqual(auto.from_file_agrees([g, None, h], [True, False, True]), (True, [True, False, True]))
        self.assertEqual(auto.from_file_agrees([g, g], [True, False]), (True, [True, False]))   # a copy's
        self.assertEqual(auto.from_file_agrees([None, None], [False, False]), (True, [False, False]))
        self.assertFalse(auto.from_file_agrees([g, None], [False, False])[0])
        self.assertFalse(auto.from_file_agrees([g], [None])[0], "not served is not false")

    def test_the_bench_summary_gives_one_line_per_criterion(self):
        out = ("[  41.31] results: bench/out/phase1-LiveOSCQuery-20261206.json\n\n"
               "PROVEN      discovered by name\n"
               "NOT PROVEN  second listening client receives every change\n"
               "[   7.42]     PROVEN in a line that is not the summary\n")
        self.assertEqual(auto.bench_summary(out), [("PROVEN", "discovered by name"),
                                                   ("NOT PROVEN", "second listening client receives every change")])
        self.assertEqual(auto.bench_summary("Traceback (most recent call last):\n"), [])

    def test_a_write_carries_the_type_of_its_value(self):
        self.assertEqual([auto.tag_of(v) for v in (True, False, 0, -6.0, "x")], ["T", "F", "i", "f", "s"])


class Connection(unittest.TestCase):
    """websockets 17 warns on a connection opened without `with`; Client opens it with."""

    def setUp(self):
        from websockets.sync.server import serve
        self.heard = []

        def handler(ws):
            for message in ws:
                self.heard.append(message)
        self.server = serve(handler, "127.0.0.1", 0)
        self.port = self.server.socket.getsockname()[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(5)

    def test_a_bare_connect_warns_so_the_check_below_means_something(self):
        from websockets.sync.client import connect
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            ws = connect(f"ws://127.0.0.1:{self.port}/")
            ws.send("x")
            ws.close()
        self.assertTrue(any(issubclass(w.category, DeprecationWarning) for w in caught))

    def test_client_warns_nothing_and_closes_on_leaving(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            with auto.Client(self.port) as c:
                c.listen("/live/tempo")
                c.collect(0.3)
        self.assertEqual([str(w.message) for w in caught if issubclass(w.category, DeprecationWarning)], [])
        self.assertEqual(self.heard, ['{"COMMAND": "LISTEN", "DATA": "/live/tempo"}'])
        from websockets.protocol import State
        self.assertIs(c.ws.state, State.CLOSED)


class Answers(unittest.TestCase):
    """The questions go to a file, the answers come back in one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (auto.QUESTION, auto.ANSWER)
        auto.QUESTION = os.path.join(self.tmp.name, "question.json")
        auto.ANSWER = os.path.join(self.tmp.name, "answer-{n}.txt")

    def tearDown(self):
        auto.QUESTION, auto.ANSWER = self.saved
        self.tmp.cleanup()

    def answer_later(self, *texts):
        def run():
            for text in texts:
                while not os.path.exists(auto.QUESTION):
                    threading.Event().wait(0.05)
                n = json.loads(auto.read_text(auto.QUESTION))["n"]
                with open(auto.ANSWER.format(n=n), "w") as f:
                    f.write(text)
                threading.Event().wait(0.5)
        threading.Thread(target=run, daemon=True).start()

    def test_a_yes_or_no_comes_back_from_the_file(self):
        self.answer_later("n\n")
        self.assertFalse(auto.ask("Did Live ask?"))
        self.assertFalse(os.path.exists(auto.QUESTION))
        self.answer_later("Y")
        self.assertTrue(auto.ask("Again?"))

    def test_an_answer_it_does_not_take_is_asked_for_again(self):
        self.answer_later("maybe", "done")
        self.assertEqual(auto.channel("Press Cmd-S", ["done"]), "done")

    def test_no_answer_stops_after_the_wait(self):
        with self.assertRaises(RuntimeError):
            auto.channel("Anyone?", ["y", "n"], wait=0.5)
        self.assertFalse(os.path.exists(auto.QUESTION))


class Ending(unittest.TestCase):
    """The run of 2026-11-25 16:47: Live did not quit, the question timed out, and result.json
    was never written. Now it is written first, and nothing is put back while Live runs."""

    def test_result_first_and_no_restore_while_live_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            class A:
                answer = None
            run = auto.Run(A())
            run.dir = os.path.join(tmp, "run")
            run.results = [{"id": "SAVE.1", "what": "x", "ok": False, "seen": {}, "expected": None}]
            calls = []
            saved = (auto.restore, auto.wait_enter)
            auto.restore = lambda state: calls.append("restore")
            auto.wait_enter = lambda text: (_ for _ in ()).throw(RuntimeError("no answer"))
            run.quit_live = lambda: calls.append("quit") or False

            def stop():         # nothing real: no lock, no Remote Scripts, no Live
                raise RuntimeError("stopped in a test")
            run.install = run.guid = run.settings = run.schema = stop
            try:
                self.assertEqual(run.run(), 1)
            finally:
                auto.restore, auto.wait_enter = saved
            self.assertNotIn("restore", calls)
            self.assertTrue(os.path.exists(os.path.join(run.dir, "result.json")))


class SaveNotes(unittest.TestCase):
    """Decided 2026-12-09 (1A): SAVE.1 and SAVE.2 measure what Live keeps, a behaviour
    option A accepts (docs/track-identity.md). They are notes, not failures, and still
    say what they measured; a run where Live behaves as on 2026-11-25 can pass."""

    def run_(self):
        class A:
            answer = None
        run = auto.Run(A())
        run.sets = ["a.als", "b.als", "c.als"]
        run.save = lambda als: {"file_written": False}
        run.open_set = lambda als, question=False: False
        run.stored = lambda: [None]
        return run

    def setUp(self):
        self.saved = (auto.from_file, auto.value, auto.Client)
        auto.from_file = lambda n: False

    def tearDown(self):
        auto.from_file, auto.value, auto.Client = self.saved

    def test_a_guid_live_did_not_keep_is_a_note_that_says_so(self):
        run = self.run_()
        run.save_alone("281dc27f57614de7a3c14eb47369abae")
        save = [r for r in run.results if r["id"] == "SAVE.1"]
        self.assertEqual([r["ok"] for r in save], [None, None])
        self.assertIs(save[-1]["seen"]["kept"], False)
        self.assertEqual(save[-1]["seen"]["guid_before"], "281dc27f57614de7a3c14eb47369abae")

    def test_a_rename_live_did_not_keep_is_a_note_too(self):
        class Client:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def write(self, path, v):
                pass
        auto.Client = Client
        names = iter(["LiveOSCQuery save test", "2-707 Core Kit", "2-707 Core Kit"])
        auto.value = lambda path: "caf8eeda4eed404da6aad1f315c52c7d" if path.endswith("guid") else next(names)
        run = self.run_()
        run.save_with_change()
        save = [r for r in run.results if r["id"] == "SAVE.2"]
        self.assertEqual([r["ok"] for r in save], [None, None, None])
        self.assertIs(save[-1]["seen"]["kept"], False)
        self.assertEqual(save[-1]["seen"]["after"], "2-707 Core Kit")


class Restore(unittest.TestCase):
    """restore() on folders standing for Remote Scripts, the settings and the lock."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.saved = (auto.TARGET, auto.SETTINGS, auto.LOCK, auto.STATE)
        auto.TARGET = os.path.join(t, "Remote Scripts", "LiveOSCQuery")
        auto.SETTINGS = os.path.join(t, "Application Support", "settings.json")
        auto.LOCK = os.path.join(t, "bench.lock.d")
        auto.STATE = os.path.join(t, "state.json")
        os.makedirs(os.path.dirname(auto.TARGET))
        os.makedirs(os.path.dirname(auto.SETTINGS))
        os.makedirs(os.path.join(t, "run", "backup"))
        self.repo = os.path.join(t, "repo")
        os.makedirs(self.repo)

    def tearDown(self):
        auto.TARGET, auto.SETTINGS, auto.LOCK, auto.STATE = self.saved
        self.tmp.cleanup()

    @unittest.skipUnless(sys.platform == "darwin", "tools/offline_auto.py drives Live on macOS only")
    def test_the_link_the_settings_and_the_lock_come_back(self):
        t = self.tmp.name
        backup_link = os.path.join(t, "run", "backup", "LiveOSCQuery")
        os.symlink(self.repo, backup_link)                      # the development link, moved aside
        backup_settings = os.path.join(t, "run", "backup", "settings.json")
        with open(backup_settings, "w") as f:
            f.write('{"name": "mine"}\n')
        os.makedirs(os.path.join(auto.TARGET, "app"))           # the unpacked archive
        with open(auto.SETTINGS, "w") as f:
            f.write('{"track_guid": false}\n')                  # a setting the run wrote
        os.mkdir(auto.LOCK)
        state = {"installed": True, "lock": True, "target_backup": backup_link, "settings_backup": backup_settings}
        with open(auto.STATE, "w") as f:
            json.dump(state, f)
        auto.restore(state)
        self.assertTrue(os.path.islink(auto.TARGET))
        self.assertEqual(os.readlink(auto.TARGET), self.repo)
        self.assertEqual(auto.read_text(auto.SETTINGS), '{"name": "mine"}\n')
        self.assertFalse(os.path.exists(auto.LOCK))
        self.assertFalse(os.path.exists(auto.STATE))
        auto.restore(state)                                     # twice: nothing more happens
        self.assertEqual(os.readlink(auto.TARGET), self.repo)

    def test_no_settings_before_means_none_after(self):
        os.makedirs(os.path.join(auto.TARGET, "app"))
        with open(auto.SETTINGS, "w") as f:
            f.write("{}\n")
        auto.restore({"installed": True, "lock": False, "target_backup": None, "settings_backup": None})
        self.assertFalse(os.path.exists(auto.SETTINGS))
        self.assertFalse(os.path.exists(auto.TARGET))



class Lock(unittest.TestCase):
    """An optional bench lock: when one is asked, the run goes on only when a process above it holds it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = auto.LOCK
        auto.LOCK = os.path.join(self.tmp.name, "bench.lock.d")
        self.host = auto.subprocess.run(["hostname"], capture_output=True, text=True).stdout.strip()

    def tearDown(self):
        auto.LOCK = self.saved
        self.tmp.cleanup()

    def owner(self, pid, host=None):
        os.mkdir(auto.LOCK)
        with open(os.path.join(auto.LOCK, "owner"), "w") as f:
            f.write(f"session=bench\nmotif=LiveOSCQuery 0.1.0: offline_auto\npid={pid}\n"
                    f"host={self.host if host is None else host}\n")

    @unittest.skipUnless(sys.platform == "darwin", "tools/offline_auto.py drives Live on macOS only")
    def test_held_by_a_process_above_this_one(self):
        self.owner(os.getppid())
        self.assertTrue(auto.held_for_us())
        self.assertEqual(auto.lock_field("motif"), "LiveOSCQuery 0.1.0: offline_auto")

    def test_not_held_for_us(self):
        self.assertFalse(auto.held_for_us())                    # no lock
        self.owner(os.getppid(), host="another-machine")
        self.assertFalse(auto.held_for_us())                    # another machine's

    @unittest.skipUnless(sys.platform == "darwin", "tools/offline_auto.py drives Live on macOS only")
    def test_held_by_a_process_not_above_this_one(self):
        import subprocess
        other = subprocess.Popen(["sleep", "30"])
        try:
            self.owner(other.pid)
            self.assertFalse(auto.held_for_us())
        finally:
            other.kill()
            other.wait()

    def test_a_lock_written_by_hand_is_not_ours(self):
        os.mkdir(auto.LOCK)
        with open(os.path.join(auto.LOCK, "owner"), "w") as f:
            f.write("LiveOSCQuery tools/offline_auto.py, someone at the Mac, until 23:00\n")
        self.assertFalse(auto.held_for_us())

    @unittest.skipUnless(sys.platform == "darwin", "tools/offline_auto.py drives Live on macOS only")
    def test_pid_1_is_never_an_ancestor(self):
        self.assertNotIn(1, auto.ancestors())
        self.assertIn(os.getppid(), auto.ancestors())

    def test_no_lock_asked_is_held(self):
        auto.LOCK = ""
        self.assertTrue(auto.held_for_us())

    def test_the_command_goes_through_the_lock_s_command_when_one_is_set(self):
        saved = auto.LOCK_RUN
        self.addCleanup(setattr, auto, "LOCK_RUN", saved)
        auto.LOCK_RUN = ""
        self.assertEqual(auto.run_command(), ".venv/bin/python tools/offline_auto.py --yes")
        auto.LOCK_RUN = "bench-lock run 50 --"
        self.assertEqual(auto.run_command(), "bench-lock run 50 -- .venv/bin/python tools/offline_auto.py --yes")


if __name__ == "__main__":
    unittest.main()
