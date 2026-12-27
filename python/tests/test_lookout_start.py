"""Lookout's starter, `lookout/start.py`: which Warden its build runs under."""

import importlib.util
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
START = os.path.join(HERE, "..", "..", "lookout", "start.py")


class Build(unittest.TestCase):
    def built_under(self, *args):
        """Start Lookout with these words, its build made to fail: the WARDEN_PIPE its job had."""
        spec = importlib.util.spec_from_file_location("lookout_start", START)
        start = importlib.util.module_from_spec(spec)
        env = {k: v for k, v in os.environ.items() if k != "WARDEN_PIPE"}
        with (
            mock.patch.object(sys, "argv", ["start.py"] + list(args)),
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch("subprocess.run") as run,
            mock.patch("subprocess.Popen") as popen,
        ):
            run.return_value.returncode = 1
            with mock.patch("sys.stderr"):
                try:
                    spec.loader.exec_module(start)
                    start.PASSED = os.path.join(HERE, "no such file")
                    self.assertEqual(start.main(), 1)
                except SystemExit as e:  # one that starts as it is imported
                    self.assertEqual(e.code, 1)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(popen.call_count, 0)
        return (run.call_args[1].get("env") or env).get("WARDEN_PIPE")

    def test_a_trial_s_lookout_is_built_under_the_trial_s_warden(self):
        # It was built under the machine's, by this checkout's Drover (review of 0.21.2, LK-5).
        name = "\\\\.\\pipe\\warden.trial-x"
        self.assertEqual(self.built_under("--light", "--pipe", name), name)

    def test_with_no_pipe_named_it_is_built_under_the_usual_one(self):
        self.assertIsNone(self.built_under("--dark"))
        self.assertIsNone(self.built_under("--pipe"))  # no name follows: Lookout passes it over


if __name__ == "__main__":
    unittest.main()
