"""Tests of what says whether a run of the tests as a job of PicoLanes passed (suite.py)."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lanes
import suite


class Verdict(unittest.TestCase):
    def verdict(self, code, notes, found=("a", "b", "c"), words=(), **more):
        """What is made of `notes`, {test: result}, with the exit code Drover gave."""
        with tempfile.TemporaryDirectory() as place:
            folder = os.path.join(place, "notes")
            os.mkdir(folder)
            for name, result in notes.items():
                with open(os.path.join(folder, name + ".json"), "w") as f:
                    json.dump({"test": name, "result": result, "msg": "x", "wall": 1.0}, f)
            was, suite.PLACE = suite.PLACE, place
            said = io.StringIO()
            try:
                with contextlib.redirect_stdout(said):
                    return suite.verdict(
                        code, list(found), folder, list(words), 1.0, **more
                    ), said.getvalue()
            finally:
                suite.PLACE = was

    def test_it_passes_when_drover_and_every_note_say_so(self):
        code, said = self.verdict(0, {"a": "pass", "b": "pass", "c": "skip"})
        self.assertEqual((code, said.splitlines()[-1]), (0, "PASS"))

    def test_a_drover_that_says_all_passed_is_not_enough(self):
        good = {"a": "pass", "b": "pass", "c": "pass"}
        for notes, word in (
            (dict(good, b="fail"), "fail  b"),
            (dict(good, b="error"), "error  b"),
            ({"a": "pass", "b": "pass"}, "c was not run"),
            ({}, "a was not run"),
            (dict(good, d="pass"), "d left a note"),
        ):
            code, said = self.verdict(0, notes)
            self.assertEqual((code, said.splitlines()[-1]), (1, "FAIL"), notes)
            self.assertIn(word, said)
            self.assertIn("DROVER SAID THAT ALL PASSED", said)

    def test_a_drover_that_failed_is_not_overruled(self):
        code, said = self.verdict(3, {"a": "pass", "b": "pass", "c": "pass"})
        self.assertEqual((code, said.splitlines()[-1]), (3, "FAIL"))

    def test_a_part_is_said_to_be_one(self):
        code, said = self.verdict(0, {"a": "pass"}, words=["--only", "tests/a"])
        self.assertEqual((code, said.splitlines()[-1]), (0, "PASS, for the part that was run"))
        self.assertEqual(self.verdict(0, {}, words=["--only", "nothing"])[0], 1)

    def test_a_chosen_test_that_left_no_note_is_missed(self):
        code, said = self.verdict(0, {"a": "pass"}, chosen=["a", "b"])
        self.assertEqual((code, said.splitlines()[-1]), (1, "FAIL"))
        self.assertIn("b was not run", said)
        self.assertNotIn("c was not run", said)
        code, said = self.verdict(0, {"a": "pass", "b": "pass"}, chosen=["a", "b"])
        self.assertEqual((code, said.splitlines()[-1]), (0, "PASS, for the part that was run"))

    def test_the_tests_a_stopped_run_did_not_reach_are_counted_and_not_failed(self):
        record = {}
        unrun = {"b": "stopped on request", "c": "stopped on request"}
        code, said = self.verdict(1, {"a": "pass"}, record=record, unrun=unrun)
        self.assertEqual((code, said.splitlines()[-1]), (1, "FAIL"))
        self.assertIn("2 test(s) were not run: stopped on request", said)
        self.assertNotIn("lost", record)
        self.assertEqual(record["unrun"], 2)

    def test_what_was_not_run_is_read_from_drover_s_result(self):
        with tempfile.TemporaryDirectory() as logs:
            self.assertEqual(
                suite.not_run(logs, ["a", "b"]), dict.fromkeys("ab", "Drover left no result.json")
            )
            units = [
                {"name": "tests/a", "result": "pass", "why": None},
                {"name": "tests/b", "result": None, "why": "stopped on request"},
                {"name": "tests/c", "result": None, "why": "not selected"},
                {"name": "tests/d", "result": "error", "why": None},
            ]
            with open(os.path.join(logs, "result.json"), "w") as f:
                json.dump({"units": units}, f)
            self.assertEqual(suite.not_run(logs, ["a", "b", "c", "d"]), {"b": "stopped on request"})


class Judged(unittest.TestCase):
    """A job of one process or a few (`--sim`, `--node`, `--plain`): Drover's word and each
    process's own output, kept in its log."""

    def judged(self, kind, code, logs, results=None):
        """`logs`, {process: its log or None}; `results`, {process: Drover's result}."""
        with tempfile.TemporaryDirectory() as folder:
            units = [{"name": n, "result": (results or {}).get(n, "pass")} for n in logs]
            with open(os.path.join(folder, "result.json"), "w") as f:
                json.dump({"units": units}, f)
            for name, text in logs.items():
                if text is not None:
                    with open(os.path.join(folder, name + ".log"), "w", encoding="utf-8") as f:
                        f.write(text)
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                return suite.judged(kind, code, folder, 1.0), said.getvalue()

    def test_it_passes_when_drover_and_every_process_say_so(self):
        code, said = self.judged(
            "--sim",
            0,
            {"random": "..\nRan 1 test\n\nOK\n", "scenarios": "Ran 9 tests\n\nOK (skipped=1)\n"},
        )
        self.assertEqual((code, said.splitlines()[-1]), (0, "PASS"), said)
        code, said = self.judged("--node", 0, {"tests": "ℹ pass 12\nℹ fail 0\n"})
        self.assertEqual((code, said.splitlines()[-1]), (0, "PASS"), said)

    def test_a_drover_that_says_all_passed_is_not_enough(self):
        for logs, word in (
            ({"plain": "Ran 3 tests\n\nFAILED (failures=1)\n"}, "does not say `OK`"),
            ({"plain": "OK\nResourceWarning: unclosed file\n"}, "ResourceWarning"),
            ({"plain": None}, "left no log"),
            ({}, "no result.json"),
        ):
            code, said = self.judged("--plain", 0, logs)
            self.assertEqual((code, said.splitlines()[-1]), (1, "FAIL"), logs)
            self.assertIn(word, said)
            self.assertIn("DROVER SAID THAT ALL PASSED", said)
        code, said = self.judged("--node", 0, {"tests": "ℹ fail 2\n"})
        self.assertEqual(code, 1)

    def test_a_drover_that_failed_is_not_overruled(self):
        code, said = self.judged(
            "--sim", 1, {"random": "OK\n", "scenarios": "FAILED\n"}, {"scenarios": "fail"}
        )
        self.assertEqual((code, said.splitlines()[-1]), (1, "FAIL"))
        self.assertIn("scenarios: fail", said)


class Shared(unittest.TestCase):
    """Short tests share a process (`lanes.Workers`), and none meets what another left in it."""

    TESTS = """
import os, threading, time, unittest
class T(unittest.TestCase):
    def test_good(self): print("said by good")
    def test_too(self): pass
    def test_variable(self): os.environ["LEFT_BY_A_TEST"] = "1"
    def test_thread(self): threading.Thread(target=time.sleep, args=(60,), daemon=True).start()
    def test_folder(self): os.chdir(os.environ["TEMP"])
    def test_bad(self): self.fail("meant to")
    def test_open(self): open(__file__)
    def test_dies(self): os._exit(7)
    def test_temp(self): print("its folder is " + os.environ["TEMP"])
"""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.dir = folder.name
        with open(os.path.join(self.dir, "made_up.py"), "w") as f:
            f.write(self.TESTS)
        env = dict(lanes.clean(), PYTHONPATH=self.dir)
        patch = mock.patch.object(lanes, "clean", lambda: env)
        patch.start()
        self.addCleanup(patch.stop)
        self.workers = lanes.Workers(self.dir)
        self.addCleanup(self.workers.close)

    def run_one(self, name, short=True):
        """(what Drover is told, the tests that ran in its process before it, what it printed)"""
        name, self.temp = "made_up.T.test_" + name, tempfile.mkdtemp(dir=self.dir)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            got = lanes.run(self.dir, name, self.temp, self.workers, short)
        before = None
        if os.path.exists(os.path.join(self.dir, name + ".json")):
            with open(os.path.join(self.dir, name + ".json")) as f:
                before = [n.rsplit("_", 1)[1] for n in json.load(f).get("after", [])]
        return got, before, said.getvalue()

    def test_short_tests_share_a_process_and_a_long_one_has_its_own(self):
        got, before, said = self.run_one("good")
        self.assertEqual((got["result"], before), ("pass", []), said)
        self.assertIn("| said by good", said)
        got, before, said = self.run_one("temp")  # each has the folder it was given
        self.assertEqual((got["result"], before), ("pass", ["good"]), said)
        self.assertIn("its folder is " + self.temp, said)
        got, before, said = self.run_one("too", short=False)
        self.assertEqual((got["result"], before), ("pass", []), said)
        got, before, said = self.run_one("too")
        self.assertEqual((got["result"], before), ("pass", ["good", "temp"]), said)

    def test_a_process_in_which_something_was_left_runs_no_other_test(self):
        for name, left in (
            ("variable", "the variable LEFT_BY_A_TEST"),
            ("thread", "the thread Thread-"),
            ("folder", "the current folder"),
        ):
            got, _, said = self.run_one(name)
            self.assertEqual(got["result"], "pass", said)
            self.assertIn("left in its process, which ends: " + left, said)
            got, before, said = self.run_one("good")
            self.assertEqual((got["result"], before), ("pass", []), (name, said))

    def test_one_that_does_not_pass_is_said_to_and_ends_its_process(self):
        for name, result, msg in (
            ("bad", "fail", "meant to"),
            ("open", "fail", "a ResourceWarning"),
            ("dies", "error", "it left no note (exit code 7)"),
        ):
            got, _, said = self.run_one(name)
            self.assertEqual(got["result"], result, said)
            self.assertIn(msg, got["msg"])
            got, before, said = self.run_one("good")
            self.assertEqual((got["result"], before), ("pass", []), (name, said))


class Put(unittest.TestCase):
    def test_runs_that_write_one_file_at_once_do_not_meet(self):
        # Two runs started together just after bootstrap.txt moved wrote one `.new` file, and
        # one of them ended with a PermissionError (2026-12-19).
        with tempfile.TemporaryDirectory() as place:
            path, wrong = os.path.join(place, "run.py"), []

            def write():
                try:
                    for _ in range(25):
                        suite.put(path, b"one" * 1000)
                except OSError as e:
                    wrong.append(e)

            threads = [threading.Thread(target=write) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(wrong, [])
            self.assertEqual(os.listdir(place), ["run.py"])

    def test_a_file_another_run_is_reading_is_replaced_once_it_is_closed(self):
        with tempfile.TemporaryDirectory() as place:
            path = os.path.join(place, "run.py")
            suite.put(path, b"one")
            reading = open(path, "rb")
            closing = threading.Thread(target=lambda: (time.sleep(0.2), reading.close()))
            closing.start()
            suite.put(path, b"two")
            closing.join()
            with open(path, "rb") as f:
                self.assertEqual(f.read(), b"two")


class Bootstrap(unittest.TestCase):
    """The release that runs the tests: by its tag and its commit, and its files as git has them.
    In a repository of the test's own."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.place = os.path.join(self.root, "bootstrap")
        for name, value in (("ROOT", self.root), ("HERE", self.root), ("PLACE", self.place)):
            patch = mock.patch.object(suite, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.git("init", "-q")
        self.first = self.commit("one")
        self.git("tag", "-a", "-m", "x", "spec-9.9.9")
        self.say("spec-9.9.9 " + self.first)

    def say(self, text):
        """bootstrap.txt naming `text` for this platform, and another release for the other."""
        other = [p for p in suite.PLATFORMS if p != suite.PLATFORM][0]
        with open(os.path.join(self.root, "bootstrap.txt"), "w") as f:
            f.write("%s %s\n%s spec-0.0.1 %s\n" % (suite.PLATFORM, text, other, "0" * 40))

    def git(self, *words):
        named = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        named += ["-c", "tag.gpgsign=false", "-c", "core.autocrlf=false"]
        return subprocess.run(
            ["git"] + named + list(words),
            cwd=self.root,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        ).stdout.strip()

    def commit(self, text):
        path = os.path.join(self.root, "python", "drover", "run.py")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        self.git("add", "python")
        self.git("commit", "-q", "-m", text)
        return self.git("rev-parse", "HEAD")

    def drover(self):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            return suite.drover(), said.getvalue()

    def test_the_release_is_taken_out_of_git(self):
        (tag, python), said = self.drover()
        self.assertEqual((tag, said), ("spec-9.9.9", ""))
        with open(os.path.join(python, "drover", "run.py")) as f:
            self.assertEqual(f.read(), "one")

    def test_a_tag_that_moved_is_refused(self):
        self.commit("two")
        self.git("tag", "-f", "-a", "-m", "x", "spec-9.9.9")
        with self.assertRaisesRegex(SystemExit, "the tag has moved"):
            self.drover()
        self.assertFalse(os.path.exists(self.place))  # nothing of it is taken

    def test_a_release_git_does_not_have_and_one_with_no_commit_are_refused(self):
        self.say("spec-9.9.8 " + self.first)
        with self.assertRaisesRegex(SystemExit, "no release spec-9.9.8"):
            self.drover()
        self.say("spec-9.9.9")
        with self.assertRaisesRegex(SystemExit, "its tag and its commit|tag and its commit"):
            self.drover()

    def test_a_file_that_is_not_the_release_s_is_removed_and_one_that_differs_is_put_right(self):
        (_, python), _ = self.drover()
        here = os.path.join(python, "drover")
        os.makedirs(os.path.join(here, "__pycache__"))
        paths = {n: os.path.join(here, n) for n in ("json.py", "run.py", "other.new")}
        paths["kept"] = os.path.join(here, "__pycache__", "run.pyc")
        for path in paths.values():
            with open(path, "w") as f:
                f.write("stray")
        _, said = self.drover()
        self.assertFalse(os.path.exists(paths["json.py"]))
        self.assertIn("json.py is not of spec-9.9.9, and is removed", said)
        self.assertEqual(len(said.splitlines()), 1, said)
        with open(paths["run.py"]) as f:
            self.assertEqual(f.read(), "one")
        self.assertTrue(os.path.exists(paths["kept"]))
        self.assertTrue(os.path.exists(paths["other.new"]))  # another run may be writing it


class Platforms(unittest.TestCase):
    """bootstrap.txt names a release for each platform, and a run takes its own (the owner,
    2026-12-26); off Windows it keeps its files in bootstrap/linux and runs no `--skew`."""

    TEXT = "windows spec-1.0.0 %s\nlinux spec-2.0.0 %s\n" % ("a" * 40, "b" * 40)

    def test_each_platform_takes_its_own_line(self):
        self.assertEqual(suite.bootstrap(self.TEXT, "windows"), ("spec-1.0.0", "a" * 40))
        self.assertEqual(suite.bootstrap(self.TEXT, "linux"), ("spec-2.0.0", "b" * 40))

    def test_a_platform_with_no_line_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "names no release for linux"):
            suite.bootstrap(self.TEXT.splitlines()[0], "linux")

    def test_the_old_form_and_a_platform_named_twice_are_refused(self):
        for text in ("spec-1.0.0 " + "a" * 40, self.TEXT + self.TEXT.splitlines()[0]):
            with self.assertRaisesRegex(SystemExit, "a line for each of windows, linux"):
                suite.bootstrap(text, "windows")

    def test_off_windows_a_run_keeps_its_files_in_bootstrap_linux(self):
        place = os.path.relpath(suite.PLACE, suite.ROOT).split(os.sep)
        self.assertEqual(
            place, ["bootstrap"] if sys.platform == "win32" else ["bootstrap", "linux"]
        )

    def test_skew_off_windows_and_node_with_no_node_are_refused_before_anything_runs(self):
        nothing = mock.patch.object(suite, "drover", side_effect=AssertionError("it ran"))
        with nothing, mock.patch.object(suite, "PLATFORM", "linux"):
            with self.assertRaisesRegex(SystemExit, "--skew runs only on Windows"):
                suite.main(["--skew"])
        with nothing, mock.patch.object(suite.shutil, "which", return_value=None):
            with self.assertRaisesRegex(SystemExit, "--node needs node"):
                suite.main(["--node"])


class History(unittest.TestCase):
    """The line that stays of each run."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.place = folder.name
        patch = mock.patch.object(suite, "PLACE", self.place)
        patch.start()
        self.addCleanup(patch.stop)

    def lines(self):
        with open(os.path.join(self.place, "history.jsonl"), encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    def test_a_run_s_line_names_each_test_that_did_not_pass(self):
        notes = os.path.join(self.place, "notes")
        os.mkdir(notes)
        for name, result, msg in (("a", "pass", None), ("b", "fail", "4 != 2\n" + "x" * 999)):
            with open(os.path.join(notes, name + ".json"), "w") as f:
                json.dump({"test": name, "result": result, "msg": msg, "wall": 1.0}, f)
        record = {}
        with contextlib.redirect_stdout(io.StringIO()):
            code = suite.verdict(1, ["a", "b", "c"], notes, [], 1.0, record=record)
        run = os.path.join(self.place, "runs", "20261215-1")
        for n in (1, 2):  # a line is added to those before it
            suite.remember(record, "tests", "spec-9.9.9", [], suite.ROOT, run, code, 1.25)
            self.assertEqual(len(self.lines()), n)
        line = self.lines()[0]
        self.assertEqual(line["failed"], {"b": "4 != 2"})
        self.assertEqual(line["lost"], ["c"])
        self.assertEqual(
            {k: line[k] for k in ("run", "kind", "passed", "of", "ran", "skipped", "under")},
            dict(
                run="20261215-1",
                kind="tests",
                passed=False,
                of=3,
                ran=2,
                skipped=0,
                under="spec-9.9.9",
            ),
        )
        self.assertIn("commit", line)

    def test_a_part_of_another_tree_is_said_to_be_one(self):
        words = ["--only", "tests/a"]
        suite.remember({"ran": 1}, "tests", "t", words, self.place, "runs/r", 0, 1.0)
        (line,) = self.lines()
        self.assertEqual((line["passed"], line["words"], line["tree"]), (True, words, self.place))
        self.assertNotIn("commit", line)

    def test_a_job_s_line_says_what_was_wrong(self):
        record = {}
        with contextlib.redirect_stdout(io.StringIO()):
            suite.judged("--plain", 1, self.place, 1.0, record)
        self.assertEqual(record["ran"], 0)
        self.assertIn("no result.json", record["wrong"][0])


class RunsCsv(unittest.TestCase):
    """Each run's line, kept in runs.csv (the owner, 2026-12-27)."""

    def test_a_line_is_added_under_one_header(self):
        import csv

        with tempfile.TemporaryDirectory() as place:
            path = os.path.join(place, "runs.csv")
            suite.log({"kind": "whole", "passed": 3, "failed": 0, "chosen": [1]}, path)
            suite.log({"kind": "part", "words": "--only tests/x", "failed": 1}, path)
            with open(path, newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual([r["kind"] for r in rows], ["whole", "part"])
        self.assertEqual((rows[0]["passed"], rows[1]["words"]), ("3", "--only tests/x"))
        self.assertEqual(list(rows[0]), list(suite.COLUMNS))

    def test_its_own_change_leaves_the_tree_clean(self):
        # What stands in is git's own output, which `suite.git` strips.
        for said, clean in (
            ("", True),
            (" M python/tests/runs.csv\n", True),
            (" M python/tests/runs.csv\n M python/drover/run.py\n", False),
            (" M python/drover/run.py\n M python/tests/runs.csv\n", False),
            ("?? python/tests/new.py\n", False),
        ):
            got = subprocess.CompletedProcess([], 0, said)
            with mock.patch.object(suite.subprocess, "run", return_value=got):
                self.assertEqual(suite.is_clean(), clean, said)


class Again(unittest.TestCase):
    """What a whole run in which tests failed does next: each again alone, then --changed."""

    def setUp(self):
        self.place = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.place, True)
        patch = mock.patch.object(suite, "PLACE", self.place)
        patch.start()
        self.addCleanup(patch.stop)
        with open(os.path.join(self.place, "impact.json"), "w") as f:
            json.dump({"commit": "0123456789abcdef"}, f)
        self.calls = []

    def runs(self, second, third=None, chosen=(), unrun=()):
        """A stand-in for the runs: the tests that fail the second time and the third, what
        --changed chooses (None for the whole suite), and what the second did not get to."""
        import impact

        patch = mock.patch.object(impact, "select", return_value=(chosen, []))
        patch.start()
        self.addCleanup(patch.stop)

        def run(tag, python, env, words, tree, place, recording=False, changed=False, only=None):
            self.assertEqual(words, [])  # names in a command line can be too many for Windows
            self.calls.append("changed" if changed else only)
            if changed:
                return 1, {"failed_tests": " ".join(third or ()), "chosen": chosen}
            return 1, {"failed_tests": " ".join(second), "chosen": only, "unrun": list(unrun)}

        return run

    def again(self, failed, run):
        line = {"failed_tests": " ".join(failed), "found": ["m.T.a", "m.T.b", "m.T.c"]}
        with contextlib.redirect_stdout(io.StringIO()):
            suite.again("tag", "py", {}, self.place, line, run=run)
        return line

    def test_a_test_that_passes_alone_goes_no_further(self):
        line = self.again(["m.T.a", "m.T.b"], self.runs([]))
        self.assertEqual(self.calls, [["m.T.a", "m.T.b"]])
        self.assertEqual(line["again_failed"], "")
        self.assertNotIn("changed_chose", line)

    def test_a_test_the_second_run_did_not_get_to_is_not_said_to_have_passed(self):
        line = self.again(["m.T.a", "m.T.b"], self.runs([], unrun=["m.T.b"]))
        self.assertEqual(line["again_failed"], "not-run")
        self.assertEqual(len(self.calls), 1)

    def test_one_that_fails_again_is_looked_for_by_changed(self):
        run = self.runs(["m.T.b"], third=["m.T.b"], chosen=["m.T.b", "m.T.c"])
        line = self.again(["m.T.a", "m.T.b"], run)
        self.assertEqual(self.calls[1], "changed")
        self.assertEqual(line["again_failed"], "m.T.b")
        self.assertEqual(line["changed_map"], "0123456789ab")
        self.assertEqual(line["changed_tests"], 2)
        self.assertEqual((line["changed_chose"], line["changed_reproduced"]), ("m.T.b", "m.T.b"))

    def test_one_changed_does_not_choose_is_said_so(self):
        line = self.again(["m.T.b"], self.runs(["m.T.b"], chosen=["m.T.c"]))
        self.assertEqual((line["changed_chose"], line["changed_reproduced"]), ("", ""))

    def test_where_changed_would_run_the_whole_suite_it_is_not_run_a_third_time(self):
        line = self.again(["m.T.b"], self.runs(["m.T.b"], chosen=None))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(line["changed_tests"], "whole")
        self.assertEqual((line["changed_chose"], line["changed_reproduced"]), ("m.T.b", "m.T.b"))


if __name__ == "__main__":
    unittest.main()
