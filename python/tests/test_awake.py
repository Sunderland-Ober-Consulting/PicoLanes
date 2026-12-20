"""lanebase.awake: the clock that leaves out the time the machine slept (owner, 2026-12-13)."""

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lanebase import awake


class Slept:
    """The machine sleeps `seconds`, `after` seconds from the start: from then on, every clock
    that counts a sleep (`time.perf_counter`, `time.monotonic`, `time.time`) is that much ahead,
    in this process, until the end of the `with`. The process itself never stops, so the test
    goes on at once."""

    def __init__(self, seconds, after=0.0):
        self.seconds, self.after = seconds, after
        self.kept = (time.perf_counter, time.monotonic, time.time)
        self.timer = None

    def sleep(self):
        s, (pc, mono, wall) = self.seconds, self.kept
        # The counter last: whoever finds the gap by it reads the machine's clock after it.
        time.time = lambda: wall() + s
        time.monotonic = lambda: mono() + s
        time.perf_counter = lambda: pc() + s

    def __enter__(self):
        if self.after:
            self.timer = threading.Timer(self.after, self.sleep)
            self.timer.start()
        else:
            self.sleep()
        return self

    def __exit__(self, *exc):
        if self.timer is not None:
            self.timer.cancel()
            self.timer.join()
        time.perf_counter, time.monotonic, time.time = self.kept
        # The clock steps back as it is put right: let the looking thread see it, so that the
        # next test begins on a clock that only goes on.
        time.sleep(awake.LOOK * 3)
        return False


class Awake(unittest.TestCase):
    def test_it_goes_with_the_performance_counter_until_a_gap(self):
        # now() lies between two readings of the counter, less what it left out: a test put
        # off between the calls, as on a full machine, does not move it.
        b0 = time.perf_counter()
        a = awake.now()
        b1 = time.perf_counter()
        self.assertLessEqual(a, b1 + 0.05)
        self.assertGreaterEqual(a, b0 - 0.05 - awake.lost())

    def test_a_sleep_is_left_out(self):
        before, lost = awake.now(), awake.lost()
        with Slept(600):
            time.sleep(1.0)
            spent = awake.now() - before
            # The look that finds the gap counts nothing: up to LOOK of real time goes with it.
            self.assertLess(spent, 1.5)
            self.assertGreater(spent, 1.0 - 2 * awake.LOOK)
            self.assertGreaterEqual(awake.lost() - lost, 600)

    def test_a_sleep_seen_first_by_a_caller_is_left_out_too(self):
        before = awake.now()
        with Slept(600):
            self.assertLess(awake.now() - before, 1.0)

    def test_steps_no_longer_than_the_gap_all_count(self):
        before = awake.now()
        time.sleep(1.0)
        self.assertGreater(awake.now() - before, 0.95)

    def test_the_clock_set_right_again_does_not_go_back(self):
        with Slept(600):
            during = awake.now()
        self.assertGreaterEqual(awake.now(), during)

    def test_a_span_says_whether_it_spanned_a_sleep(self):
        before = awake.now()
        self.assertFalse(awake.slept_since(before))
        with Slept(600):
            time.sleep(0.6)
        after = awake.now()
        self.assertTrue(awake.slept_since(before))
        self.assertFalse(awake.slept_since(after))

    def test_a_gap_says_when_it_was_by_the_machines_clock(self):
        before, t0 = awake.now(), time.time()
        with Slept(600):
            time.sleep(0.6)
            (gap,) = [g for g in awake.gaps() if g[0] > before]
            t1 = time.time()
        self.assertGreaterEqual(gap[2] - gap[1], 600)
        self.assertGreaterEqual(gap[1], t0 - 2 * awake.LOOK)
        self.assertLessEqual(gap[2], t1 + 0.05)

    @unittest.skipUnless(os.name == "nt", "a thread's priority is Windows'")
    def test_the_looking_thread_runs_time_critical(self):
        # Above every thread short of the real-time class (owner, 2026-12-13).
        awake.now()
        deadline = time.time() + 5
        while awake.priority is None and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(awake.priority, awake.TIME_CRITICAL)

    def test_it_never_goes_back_across_threads(self):
        seen, stop = [], threading.Event()

        def look():
            while not stop.is_set():
                seen.append(awake.now())

        t = threading.Thread(target=look)
        t.start()
        with Slept(600, after=0.1):
            time.sleep(0.4)
        stop.set()
        t.join()
        self.assertEqual(seen, sorted(seen))


if __name__ == "__main__":
    unittest.main()
