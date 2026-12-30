"""Tests of what chooses the tests to run for what has changed (impact.py; the owner,
2026-12-27: "Use it daily")."""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import impact

M = """import os

LIMIT = 3


def f(x):
    if x > LIMIT:
        return "big"
    return "small"


def g():
    return os.sep
"""
BIG, SMALL, G = "test_m.T.test_big", "test_m.T.test_small", "test_m.T.test_g"
SPAWNS = "test_m.T.test_a_drover_of_its_own"


def _writable(remove, path, _):
    """Git's objects are read-only on Windows: made writable, and removed."""
    os.chmod(path, stat.S_IWRITE)
    remove(path)


class Recording(unittest.TestCase):
    def test_it_notes_the_functions_and_lines_of_its_root_once_each(self):
        with tempfile.TemporaryDirectory() as top:
            root = os.path.join(top, "python")
            os.mkdir(root)
            with open(os.path.join(root, "probe_mod.py"), "w") as f:
                f.write("def twice(x):\n    y = x + 1\n    return y * 2\n")
            sys.path.insert(0, root)
            self.addCleanup(sys.path.remove, root)
            self.addCleanup(sys.modules.pop, "probe_mod", None)
            import probe_mod

            # Not the run's own tool, which a run with --record holds in this process.
            r = impact.Recorder(root, tool=4)
            self.addCleanup(r.close)
            r.begin()
            probe_mod.twice(1)
            probe_mod.twice(2)
            # A process of our code, which it cannot see into: noted by what its command says.
            subprocess.run([sys.executable, "-c", "pass", "-m", "warden"], check=True)
            got = r.end()
        self.assertEqual(got["ran"], ["python/probe_mod.py:twice"])
        self.assertEqual(got["lines"], {"python/probe_mod.py": [[2, 3]]})
        self.assertEqual(got["spawned"], ["warden"])

    def test_the_map_keeps_who_ran_each_line_by_a_shared_set(self):
        notes = [
            {"test": "a", "ran": ["p.py:f"], "lines": {"p.py": [[1, 2]]}},
            {"test": "b", "ran": ["p.py:f"], "lines": {"p.py": [[2, 2]]}},
            {"test": "c", "result": "skip"},  # no record: not in the map
        ]
        m = impact.build(notes, "abc")
        self.assertEqual(sorted(m["tests"]), ["a", "b"])
        chooser = impact.Chooser(m)
        self.assertEqual(chooser.of_line("p.py", 1), {"a"})
        self.assertEqual(chooser.of_line("p.py", 2), {"a", "b"})
        self.assertEqual(chooser.of_line("p.py", 3), set())


class Choosing(unittest.TestCase):
    """A repository of one module and a map made by hand: who ran which lines of it."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, onexc=_writable)
        patch = mock.patch.object(impact, "ROOT", self.dir)
        patch.start()
        self.addCleanup(patch.stop)
        self.git("init", "-q")
        self.write(M)
        self.base = self.commit("base")
        path = "python/drover/m.py"
        notes = [
            {"test": BIG, "ran": [path + ":f"], "lines": {path: [[7, 8]]}},
            {"test": SMALL, "ran": [path + ":f"], "lines": {path: [[7, 7], [9, 9]]}},
            {"test": G, "ran": [path + ":g"], "lines": {path: [[13, 13]]}},
            {"test": SPAWNS, "ran": [], "lines": {}, "spawned": ["drover"]},
        ]
        self.map = impact.build(notes, self.base)
        self.found = [BIG, SMALL, G, SPAWNS]

    def git(self, *words):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false"]
            + list(words),
            cwd=self.dir,
            check=True,
            stdout=subprocess.PIPE,
            text=True,
        ).stdout.strip()

    def write(self, text, path="python/drover/m.py"):
        full = os.path.join(self.dir, *path.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", newline="\n") as f:
            f.write(text)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def chosen(self):
        tests, whys = impact.select(self.map, self.found)
        return tests if tests is None else set(tests)

    def test_a_changed_line_picks_the_tests_that_ran_it_and_those_that_start_its_package(self):
        self.write(M.replace('return "big"', 'return "BIG"'))
        self.assertEqual(self.chosen(), {BIG, SPAWNS})

    def test_a_comment_put_in_picks_nothing(self):
        self.write(M.replace("def f(x):\n", "def f(x):\n    # why\n"))
        self.assertEqual(self.chosen(), set())

    def test_lines_put_in_pick_the_tests_that_ran_the_lines_either_side(self):
        self.write(M.replace('    return "small"', '    x = 0\n    return "small"'))
        self.assertEqual(self.chosen(), {BIG, SMALL, SPAWNS})

    def test_a_statement_in_a_comment_s_place_picks_the_tests_either_side(self):
        noted = M.replace('    return "small"', '    # nothing more\n    return "small"')
        self.write(noted)
        self.map["commit"] = self.commit("a comment")
        path = "python/drover/m.py"
        self.map["lines"][path]["10"] = self.map["lines"][path].pop("9")
        for new in ("    x = 0\n", "    # x is dropped\n    x = 0\n"):
            self.write(noted.replace("    # nothing more\n", new))
            self.assertEqual(self.chosen(), {BIG, SMALL, SPAWNS}, new)

    def test_a_changed_line_that_no_test_ran_is_named(self):
        self.map["lines"]["python/drover/m.py"].pop("13")
        self.write(M.replace("return os.sep", "return os.linesep"))
        tests, whys = impact.select(self.map, self.found)
        self.assertEqual(tests, [SPAWNS])
        self.assertIn("line 13 (g), which no test ran", " ".join(whys))

    def test_a_function_run_only_at_import_picks_what_uses_its_result(self):
        self.write(M.replace("LIMIT = 3\n", "def _limit():\n    return 3\n\n\nLIMIT = _limit()\n"))
        base = self.commit("a function for the constant")
        path = "python/drover/m.py"
        notes = [
            {"test": BIG, "ran": [path + ":f"], "lines": {path: [[11, 12]]}},
            {"test": G, "ran": [path + ":g"], "lines": {path: [[17, 17]]}},
        ]
        self.map, self.found = impact.build(notes, base), [BIG, G]
        with open(os.path.join(self.dir, *path.split("/"))) as f:
            source = f.read()
        self.write(source.replace("return 3", "return 4"))
        self.assertEqual(self.chosen(), {BIG})
        self.write(source.replace("    return 3", "    os.getpid()\n    return 3"))
        self.assertEqual(self.chosen(), {BIG})

    def test_a_constant_picks_the_tests_that_ran_a_function_using_it(self):
        self.write(M.replace("LIMIT = 3", "LIMIT = 4"))
        self.assertEqual(self.chosen(), {BIG, SMALL, SPAWNS})

    def test_an_import_picks_only_what_uses_it_in_its_own_file(self):
        self.write(M.replace("import os\n", "import os\nimport sys\n"))
        self.assertEqual(self.chosen(), {SPAWNS})
        self.write(M.replace("import os\n", "import os.path as os\n"))
        self.assertEqual(self.chosen(), {G, SPAWNS})

    def test_a_test_the_map_does_not_know_is_run(self):
        self.found.append("test_m.T.test_new")
        self.write(M.replace('return "big"', 'return "BIG"'))
        self.assertEqual(self.chosen(), {BIG, SPAWNS, "test_m.T.test_new"})

    def test_a_change_to_what_runs_the_tests_runs_them_all(self):
        self.write("x = 1\n", "python/tests/lanes.py")
        self.assertIsNone(self.chosen())

    def test_a_map_of_another_line_of_history_runs_them_all(self):
        self.git("checkout", "-q", "--orphan", "other")
        self.write("y = 1\n")
        self.commit("other")
        self.assertIsNone(self.chosen())

    def test_a_line_is_followed_to_where_it_is_at_the_map_s_commit(self):
        later = M.replace("import os\n", "import os\nimport re\nimport sys\n")
        self.write(later)
        moved = self.commit("two lines above")
        at = impact.translator(self.base, moved, "python/drover/m.py")
        self.assertEqual((at(1), at(8)), (1, 10))
        at = impact.translator(moved, self.base, "python/drover/m.py")
        self.assertEqual((at(10), at(2)), (8, None))
        # A change after a commit beyond the map's is judged at the map's lines.
        self.write(later.replace('return "big"', 'return "BIG"'))
        self.assertEqual(self.chosen(), {BIG, SPAWNS})


if __name__ == "__main__":
    unittest.main()
