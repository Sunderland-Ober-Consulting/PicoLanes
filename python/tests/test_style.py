"""The Python here keeps one style, and has none of the mistakes a linter sees (the review of
0.17.2, TE6): ruff, as ruff.toml in the root says. `bin\\style.cmd` puts right what it can.
"""

import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Style(unittest.TestCase):
    def ruff(self, *words):
        p = subprocess.run(
            [sys.executable, "-m", "ruff", *words, "--no-cache", "."],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
        )
        if "No module named ruff" in p.stdout:
            self.fail("ruff is needed: python -m pip install -r python/tests/requirements.txt")
        self.assertEqual(p.returncode, 0, "bin\\style.cmd mends what it can:\n" + p.stdout)
        return p.stdout

    def test_the_linter_finds_no_mistake(self):
        self.ruff("check", "--output-format", "concise")

    def test_every_file_is_formatted(self):
        self.assertIn("already formatted", self.ruff("format", "--check"))


if __name__ == "__main__":
    unittest.main()
