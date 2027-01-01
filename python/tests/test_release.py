"""Tests of the release's one home and of the check before a tag (release.py)."""

import ast
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import release  # noqa: E402


class Places(unittest.TestCase):
    """Every text that names the release or the version of the text says what lanebase says."""

    def copy(self):
        """The files of PLACES and SPEAKS, in a folder of their own."""
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        for path in {p for p, _ in release.PLACES} | {release.SPEAKS}:
            to = os.path.join(root, *path.split("/"))
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copyfile(os.path.join(release.ROOT, *path.split("/")), to)
        return root

    def test_every_place_says_the_release_of_lanebase(self):
        self.assertEqual(release.problems(), [])

    def test_the_package_s_versions_are_the_home_s(self):
        import drover
        import lanebase
        import warden

        self.assertEqual((lanebase.VERSION, lanebase.SPEC), release.home())
        self.assertEqual((drover.VERSION, warden.VERSION), (lanebase.VERSION,) * 2)
        self.assertEqual(drover.SPEAKS[-1], lanebase.SPEC)

    def test_the_monitor_and_watch_know_the_same_versions(self):
        from drover import monitor
        from warden import watch

        self.assertEqual(monitor.KNOWS, watch.SPEAKS)
        self.assertEqual(monitor.VERSION, monitor.KNOWS[-1])

    def test_a_place_that_says_another_release_is_found(self):
        root = self.copy()
        release_, spec = release.home(root)
        text = release.read(root, "spec/README.md")
        line = "| Part | At %s (release %s) |" % (spec, release_)
        release.write(
            root,
            "spec/README.md",
            # Never this release: a fixed patch number was this one's at 0.21.9.
            text.replace(line, "| Part | At %s (release %s0) |" % (spec, release_)),
        )
        wrong = release.problems(root)
        self.assertEqual(len(wrong), 1, wrong)
        self.assertIn("spec/README.md", wrong[0])

    def test_a_place_that_is_gone_or_doubled_is_found(self):
        root = self.copy()
        text = release.read(root, "README.md")
        release.write(root, "README.md", text.replace("**Release ", "**The release ", 1))
        self.assertIn("stands 0 times", " ".join(release.problems(root)))
        text = release.read(root, "STATUS.md")
        r, s = release.home(root)
        line = next(t for p, t in release.PLACES if p == "STATUS.md")
        line = release.fill(line, r, s)
        release.write(root, "STATUS.md", text + "\n" + line + "\n")
        self.assertIn("stands 2 times", " ".join(release.problems(root)))

    def test_bump_moves_every_place_and_keeps_the_line_ends(self):
        root = self.copy()
        old, _ = release.home(root)
        ends = {p: release.read(root, p).count("\r\n") for p, _ in release.PLACES}
        speaks = release.read(root, release.SPEAKS)
        major, minor, patch = (int(n) for n in old.split("."))
        release.bump(root, "%d.%d.%d" % (major, minor, patch + 1))
        self.assertEqual(release.problems(root), [])
        self.assertEqual(release.home(root), ("%d.%d.%d" % (major, minor, patch + 1), _))
        self.assertEqual(release.read(root, release.SPEAKS), speaks)  # no new version of the text
        release.bump(root, "%d.%d.0" % (major, minor + 1))
        self.assertEqual(release.problems(root), [])
        self.assertEqual(
            release.home(root), ("%d.%d.0" % (major, minor + 1), "%d.%d" % (major, minor + 1))
        )
        after = re.search(r"SPEAKS = (\([^)]*\))", release.read(root, release.SPEAKS)).group(1)
        before = re.search(r"SPEAKS = (\([^)]*\))", speaks).group(1)
        self.assertEqual(
            ast.literal_eval(after),
            ast.literal_eval(before) + ("%d.%d" % (major, minor + 1),),
        )
        self.assertEqual({p: release.read(root, p).count("\r\n") for p, _ in release.PLACES}, ends)

    def test_bump_refuses_a_bad_number_and_places_that_disagree(self):
        root = self.copy()
        with self.assertRaises(ValueError):
            release.bump(root, "1.2")
        text = release.read(root, "README.md")
        release.write(root, "README.md", text.replace("**Release ", "**The release ", 1))
        with self.assertRaises(ValueError):
            release.bump(root, "9.9.9")


class Judge(unittest.TestCase):
    """How a step of the check is judged."""

    def judge(self, code=0, output="tests: ...\nPASS\n", run=None, skips=(), kind="suite"):
        return release.judge(
            {"kind": kind}, code, output, run or tempfile.gettempdir(), list(skips)
        )

    def test_a_clean_step_passes(self):
        self.assertTrue(self.judge()["passed"])

    def test_the_allowed_skip_passes_and_another_does_not(self):
        allowed = sorted(release.ALLOWED)[0]
        self.assertTrue(self.judge(skips=[allowed])["passed"])
        got = self.judge(skips=[allowed, "test_drover.Run.test_processes_inside_wsl"])
        self.assertFalse(got["passed"])
        self.assertIn("test_processes_inside_wsl", got["wrong"][0])

    def test_a_skip_of_the_linux_only_module_passes_and_of_another_does_not(self):
        self.assertTrue(
            self.judge(skips=["test_posix.Locks.test_drover_s_lock_is_a_file_lock_here"])["passed"]
        )
        got = self.judge(skips=["test_posixy.A.test_b", "test_drover.Posix.test_c"])
        self.assertFalse(got["passed"])
        self.assertIn("test_posixy.A.test_b", got["wrong"][0])

    def test_a_resource_warning_anywhere_fails(self):
        run = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, run, True)
        self.assertTrue(self.judge(run=run)["passed"])
        os.makedirs(os.path.join(run, "logs"))
        with open(os.path.join(run, "logs", "a.log"), "w") as f:
            f.write("x.py:1: ResourceWarning: unclosed file\n")
        got = self.judge(run=run)
        self.assertEqual((got["passed"], got["warnings"]), (False, 1))
        self.assertFalse(self.judge(output="ResourceWarning: x\nPASS\n")["passed"])

    def test_a_run_that_does_not_end_with_pass_fails(self):
        self.assertFalse(self.judge(output="PASS, for the part that was run\n")["passed"])
        self.assertFalse(self.judge(code=1, output="FAIL\n")["passed"])
        self.assertFalse(self.judge(code=3)["passed"])

    def test_the_quick_steps_come_before_the_whole_runs_and_none_is_lost(self):
        names = [s["name"] for s in release.STEPS]
        self.assertEqual(names[:4], ["linux", "sim", "node", "lookout"])
        self.assertEqual(names[4:], ["tests-1", "tests-2", "plain", "skew"])

    def test_the_linux_step_is_judged_as_a_run_of_the_tests(self):
        # The review of 0.29.0, SW-6 (owner, 2026-12-27, "A step in release-check"): no step held
        # a release to Linux.
        self.assertEqual(
            [s["name"] for s in release.STEPS if s["kind"] == "linux"], ["linux"], release.STEPS
        )
        self.assertTrue(self.judge(kind="linux")["passed"])
        done = "PASS, for the part that was run\n"
        self.assertFalse(self.judge(kind="linux", output=done)["passed"])
        self.assertFalse(self.judge(kind="linux", output="ResourceWarning: x\nPASS\n")["passed"])
        self.assertFalse(self.judge(kind="linux", code=127, output="no WSL\n")["passed"])
        # Its folder is inside WSL: not knowing it here is no fault.
        self.assertTrue(release.judge({"kind": "linux"}, 0, "PASS\n", None, [])["passed"], "folder")
        script = release.linux_script("0123abc")
        self.assertIn("git reset -q --hard 0123abc", script)
        self.assertIn("WARDEN_PYTHON=%s bin/tests" % release.LINUX_PYTHON, script)
        self.assertTrue(script.startswith("set -e; cd %s;" % release.LINUX_CLONE))

    def test_the_plain_run_s_skips_are_read_from_unittest_s_lines(self):
        run = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, run, True)
        with open(os.path.join(run, "plain.log"), "w") as f:
            f.write(
                "test_a (test_drover.Run.test_a) ... ok\n"
                "test_b (test_drover.Run.test_b) ... skipped 'starts WSL'\n"
                "test_c (test_warden.X.test_c) ... skipped 'no ninja'\n"
            )
        self.assertEqual(
            release.skips_of_plain(run), ["test_drover.Run.test_b", "test_warden.X.test_c"]
        )

    def test_the_plain_run_is_due_unless_it_passed_with_the_same_key(self):
        passed = {"tree": "t1", "plain_key": "k", "steps": [{"name": "plain", "passed": True}]}
        failed = {"tree": "t2", "plain_key": "k", "steps": [{"name": "plain", "passed": False}]}
        self.assertEqual(release.plain_due("k", [failed, passed]), "t1")
        self.assertIsNone(release.plain_due("k2", [passed]))
        self.assertIsNone(release.plain_due("k", [failed]))

    def test_the_plain_key_moves_with_the_bootstrap_s_windows_line_and_not_its_linux_one(self):
        def key(windows, linux, job="b1"):
            text = "windows %s c1\nlinux %s c2\n" % (windows, linux)
            return release.plain_key(lambda verb, ref: text if verb == "show" else job + ref)

        first = key("spec-1", "spec-2")
        self.assertEqual(key("spec-1", "spec-3"), first)
        self.assertNotEqual(key("spec-0", "spec-2"), first)
        self.assertNotEqual(key("spec-1", "spec-2", job="b2"), first)

    def test_a_tag_s_summary_names_each_step(self):
        rec = {
            "tree": "a" * 40,
            "began": "b",
            "ended": "e",
            "steps": [
                {
                    "name": "tests-1",
                    "passed": True,
                    "wall": 300,
                    "tests": 449,
                    "skips": ["test_drover.Run.test_x"],
                    "warnings": 0,
                    "run": os.path.join("r", "20261214-1"),
                },
                {"name": "plain", "passed": True, "not_due": "c" * 40},
            ],
        }
        lines = release.summary(rec)
        self.assertIn("aaaaaaaaaaaa", lines[0])
        self.assertEqual(
            lines[1],
            "- tests-1: PASS; 300 s; 449 tests; skipped as allowed: test_x; "
            "0 ResourceWarning; 20261214-1",
        )
        self.assertIn("not due", lines[2])

    def test_the_check_s_own_lines_in_runs_csv_leave_the_tree_clean(self):
        # The check's runs add their lines to runs.csv, which the session commits after it: the
        # tree is clean for the check and the tag with that one change, and with no other (the
        # owner, 2026-12-28, "Ignore runs.csv there"). git's first line loses its leading space.
        said = {}
        real = release.git
        self.addCleanup(setattr, release, "git", real)
        release.git = lambda *words: said["out"]
        said["out"] = "M python/tests/runs.csv"
        self.assertEqual(release.dirty(), "")
        said["out"] = ""
        self.assertEqual(release.dirty(), "")
        said["out"] = "M python/tests/runs.csv\n M README.md\n?? x.txt"
        self.assertEqual(release.dirty(), " M README.md\n?? x.txt")
        said["out"] = "M README.md"
        self.assertEqual(release.dirty(), "M README.md")


if __name__ == "__main__":
    unittest.main()
