"""Tests of Drover's clocks (drover/waits.py) and its count of lanes, by plain calls with the
time given: no process is started and nothing waits. From the python/ folder:

    python -m unittest tests.test_waits
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from drover import run  # noqa: E402
from drover.waits import End, Say, Silence, Stuck, WaitClock  # noqa: E402

INF = float("inf")


def clock(limit=1800.0, named=False, warden=True):
    c = WaitClock(limit, named, 60.0, run.SPARED, warden=warden)
    c.start(0.0)
    return c


class Wait(unittest.TestCase):

    def test_a_job_that_waits_with_nothing_running_is_ended_past_its_limit(self):
        c = clock()
        self.assertNotIsInstance(c.look(1800.0, False, "dev, held by t:a"), End)
        out = c.look(1800.5, False, "dev, held by t:a")
        self.assertIsInstance(out, End)
        self.assertEqual(out.text, "the job waited 1800 s with nothing running, past its wait "
                         "limit of 1800 s: it was waiting for dev, held by t:a")

    def test_a_unit_that_runs_sets_the_clock_back(self):
        c = clock()
        c.look(1000.0, False, "x")
        self.assertIsNone(c.look(1001.0, True, None))
        self.assertIsNone(c.since)
        # The next wait begins at its first look.
        self.assertIsNone(c.look(2000.0, False, "x"))
        self.assertNotIsInstance(c.look(3799.0, False, "x"), End)
        self.assertIsInstance(c.look(3801.0, False, "x"), End)

    def test_what_the_job_waits_for_is_said_after_a_minute_and_again_when_it_changes(self):
        c = clock()
        self.assertIsNone(c.look(59.0, False, "dev, held by t:a"))
        said = c.look(60.0, False, "dev, held by t:a")
        self.assertIsInstance(said, Say)
        self.assertEqual(said.text, "drover: waiting for dev, held by t:a (60 s so far; the "
                         "wait limit is 1800 s)")
        self.assertIsNone(c.look(61.0, False, "dev, held by t:a"))
        self.assertIsInstance(c.look(62.0, False, "Warden's go"), Say)

    def test_a_job_with_no_limit_says_so_and_is_never_ended(self):
        c = clock(limit=INF, named=True)
        self.assertIn("the job has no wait limit", c.look(60.0, False, "x").text)
        self.assertIsNone(c.look(10.0 ** 9, False, "x"))

    def test_the_default_limit_leaves_out_a_wait_for_lanes_alone(self):
        c = clock()
        c.told(("lanes", None), 0.0)
        said = c.look(60.0, False, "free lanes")
        self.assertIn("the default wait limit leaves this wait out", said.text)
        self.assertIsNone(c.look(5000.0, False, "free lanes"))
        self.assertEqual(c.counted(5000.0), (0.0, True))
        # Then a wait for a resource: counted from the word that says so.
        c.told(("dev", "t:a"), 5000.0)
        self.assertNotIsInstance(c.look(6799.0, False, "dev, held by t:a"), End)
        out = c.look(6801.0, False, "dev, held by t:a")
        self.assertIsInstance(out, End)
        self.assertIn("(and 5000 s more for free lanes or system load, which the default limit "
                      "leaves out)", out.text)

    def test_timing_lanes_and_system_load_are_left_out_too(self):
        for what in (run.TIMING_LANES, run.LOAD):
            c = clock()
            c.told((what, "t:a"), 0.0)
            self.assertNotIsInstance(c.look(4000.0, False, what), End)

    def test_a_limit_the_job_file_names_covers_every_wait(self):
        c = clock(limit=10.0, named=True)
        c.told(("lanes", None), 0.0)
        self.assertIsInstance(c.look(10.5, False, "free lanes"), End)

    def test_a_job_that_has_its_block_has_every_wait_counted(self):
        c = clock()
        c.block = True
        c.told(("lanes", None), 0.0)
        self.assertIsInstance(c.look(1801.0, False, "free lanes"), End)

    def test_a_run_alone_leaves_out_nothing(self):
        c = clock(warden=False)
        c.told(("lanes", None), 0.0)
        self.assertIsInstance(c.look(1801.0, False, "free lanes"), End)

    def test_a_wait_is_counted_up_to_the_word_that_ends_it(self):
        # A wait that the default limit leaves out, and `welcome` 0.3 s after the clock was
        # last looked at: those 0.3 s were counted against the limit (found 2026-12-11).
        c = clock()
        c.told((run.LOAD, "t:a"), 0.0)
        c.told(None, 0.3)
        counted, spared = c.counted(0.3)
        self.assertEqual((c.waits, spared), (None, False))
        self.assertAlmostEqual(c.spared, 0.3)
        self.assertAlmostEqual(counted, 0.0)

    def test_held_seconds_are_not_the_job_s_waiting(self):
        c = clock()
        c.look(100.0, False, "x")
        c.hold(1000.0)
        self.assertIsNone(c.look(2700.0, False, "x"))
        self.assertIsInstance(c.look(2801.0, False, "x"), End)

    def test_a_job_that_waits_to_begin(self):
        c = clock(limit=2.0, named=True)
        self.assertIsNone(c.over_before(2.0, "Warden's welcome"))
        self.assertEqual(c.over_before(2.5, "Warden's welcome").text,
                         "the job waited 2 s to begin, past its wait limit of 2 s: it was "
                         "waiting for Warden's welcome")


class WardenSilence(unittest.TestCase):

    def setUp(self):
        self.s = Silence(5.0, 10.0, 300.0, 2.0)
        self.s.start(0.0)

    def walk(self, until, step=1.0, heard=False):
        """Look every `step` seconds up to `until`; returns every Pulse."""
        out, t = [], self.s.tick
        while t + step <= until + 1e-9:
            t += step
            if heard:
                self.s.heard_at(t)
            out.append(self.s.look(t))
        return out

    def test_a_ping_every_five_seconds(self):
        pings = [p.ping for p in self.walk(20.0, heard=True) if p.ping]
        self.assertEqual(pings, ["p1", "p2", "p3", "p4"])
        self.assertEqual(self.s.next_ping(), 25.0)

    def test_silence_is_said_after_ten_seconds_once_and_held_from_the_wait(self):
        pulses = self.walk(12.0)
        said = [(i + 1, p.say) for i, p in enumerate(pulses) if p.say]
        self.assertEqual(len(said), 1)
        self.assertEqual(said[0][0], 11)
        self.assertTrue(said[0][1].startswith("drover: Warden has answered nothing for 11 s."))
        self.assertEqual(pulses[10].hold, 11.0)     # the silence so far
        self.assertEqual(pulses[11].hold, 1.0)      # and each step of it from there
        self.assertEqual(self.s.heard_at(12.5).text, "drover: Warden answers again, after 12 s")
        self.assertIsNone(self.s.heard_at(13.0))

    def test_the_job_is_ended_after_five_minutes_of_silence(self):
        pulses = self.walk(301.0)
        ends = [p for p in pulses if p.end]
        self.assertEqual(len(ends), 1)
        self.assertEqual(ends[0].end, "Warden answered nothing for 301 s, with its pipe whole: "
                         "past the 300 s that a silent Warden is waited for")

    def test_a_gap_in_drover_s_own_clock_begins_the_count_anew(self):
        self.walk(8.0)
        out = self.s.look(400.0)
        self.assertEqual((out.gap, out.hold, out.end, out.say), (392.0, 392.0, None, None))
        self.assertEqual(out.ping, "p2")
        self.assertIsNone(self.s.look(401.0).say)


class StuckWord(unittest.TestCase):

    def test_stuck_after_a_second_once_and_unstuck_when_over(self):
        s = Stuck(1.0)
        self.assertIsNone(s.look(0.0, True))
        self.assertIsNone(s.look(0.9, True))
        self.assertEqual(s.look(1.0, True), "stuck")
        self.assertIsNone(s.look(5.0, True))
        self.assertEqual(s.look(5.5, False), "unstuck")
        self.assertIsNone(s.look(6.0, False))

    def test_a_short_idle_moment_says_nothing(self):
        s = Stuck(1.0)
        s.look(0.0, True)
        self.assertIsNone(s.look(0.5, False))
        self.assertIsNone(s.look(1.2, True))
        self.assertEqual(s.look(2.2, True), "stuck")


class Ledger(unittest.TestCase):

    def test_a_count_kept_by_hand_that_differs_is_a_fault(self):
        r = run.Runner.__new__(run.Runner)
        r.builds = [type("Build", (), {"out": 2})()]
        r.flight = {"a/x": type("Unit", (), {"w": 3})()}
        r._ledger = 5
        r._check_ledger()
        r._ledger = 4
        with self.assertRaises(AssertionError):
            r._check_ledger()


if __name__ == "__main__":
    unittest.main()
