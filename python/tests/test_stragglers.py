"""A job of a test that outlives its test: it must not start a Warden on the test's pipe, which
nobody would stop (owner, 2026-12-20). From the python/ folder:

    python -m unittest tests.test_stragglers

Kept apart from test_warden.py, which holds the guard, so that it can be run against the
test_warden.py of before.
"""

import os
import shutil
import subprocess
import sys
import threading
import unittest

# Warden runs only on Windows (the owner, 2026-12-26): off it this module is one skip, before it
# imports what has no other platform.
if sys.platform != "win32":
    raise unittest.SkipTest("Warden runs only on Windows")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import test_warden  # noqa: E402
from warden.server import ask_state  # noqa: E402


class Stragglers(unittest.TestCase):
    def test_a_job_that_outlives_its_failed_test_starts_no_warden(self):
        gate = threading.Event()
        seen = {}

        class Inner(test_warden.WardenCase):
            def test_fails_with_a_job_still_to_come(inner):
                def late():
                    gate.wait(30)
                    seen["got"] = inner.job("late", [inner.stamp("u", 0.1)])

                thread = threading.Thread(target=late, name="late-job", daemon=True)
                thread.start()
                seen["thread"], seen["pipe"], seen["dir"] = thread, inner.pipe, inner.dir
                inner.fail("the test fails while its job is still to come")

        result = unittest.TestResult()
        Inner("test_fails_with_a_job_still_to_come").run(result)
        self.assertEqual(len(result.failures), 1, result.errors)
        pipe = seen["pipe"]
        self.addCleanup(shutil.rmtree, seen["dir"], True)
        self.addCleanup(self.stop_any, pipe)

        gate.set()  # the test has ended, and its Warden with it: the job comes now
        seen["thread"].join(60)
        self.assertFalse(seen["thread"].is_alive(), "the late job did not end")
        code, record, said = seen["got"]
        self.assertIsNone(ask_state(pipe, 1.0), "a Warden was started on an ended test's pipe")
        self.assertEqual(code, 3, said)
        self.assertTrue(any(pipe in s for s in said), said)

    @staticmethod
    def stop_any(pipe):
        """A Warden that was started there, on the code before, is stopped as any trial is."""
        if ask_state(pipe, 1.0) is None:
            return
        subprocess.run(
            [sys.executable, "-m", "warden", "--pipe", pipe, "--stop"],
            cwd=os.path.dirname(HERE),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            timeout=60,
        )


if __name__ == "__main__":
    unittest.main()
