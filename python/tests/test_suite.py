"""Tests of what says whether a run of the tests as a job of Lanes passed (suite.py)."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import suite


class Verdict(unittest.TestCase):
    def verdict(self, code, notes, found=("a", "b", "c"), words=()):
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
                        code, list(found), folder, list(words), 1.0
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


if __name__ == "__main__":
    unittest.main()
