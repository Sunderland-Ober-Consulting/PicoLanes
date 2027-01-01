"""What Drover decides over time, on a set clock (the review of 0.17.2, TE4, its second
stage; the owner, 2026-12-14: "Go on with TE4's second stage, Drover's clock"). Each test runs
Drover's own runner and its talk with Warden on a `SetClock`, against a scripted Warden and
plain processes that run by a plan (`drover_virtual.py`): no pipe, no process, no sleep.

The constants are Drover's own: a set clock costs nothing for a wait of 1800 s."""

import ast
import os
import re
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import lanebase  # noqa: E402
from drover import SPEC, alone, inside, report, tries  # noqa: E402
from drover import run as running  # noqa: E402
from drover import start as drover_start  # noqa: E402
from drover.builds import Follower  # noqa: E402
from drover.start import Copy as RealCopy  # noqa: E402
from drover_virtual import Copy, Plan, Script, Virtual, Warden  # noqa: E402

PING_EVERY, SILENT_SAY, SILENT_END = running.PING_EVERY, running.SILENT_SAY, running.SILENT_END
WAIT_LIMIT, WAIT_SAY = running.WAIT_LIMIT, running.WAIT_SAY


class Case(unittest.TestCase):
    def setUp(self):
        self.v = Virtual()
        self.addCleanup(self.v.close)

    def one(self, secs, **header):
        """A job of one plain process `u` that runs `secs` seconds."""
        return self.v.job(["u"], **header), {"u": Plan(secs)}

    def result_of(self, out, key="u"):
        for u in out.record["units"]:
            if u["key"] == key or u.get("name") == key:
                return u["result"]
        raise KeyError(key)


class Silence(Case):
    """Drover's pings, and a Warden that is silent with its pipe whole (design-server 8.1).
    From `test_warden.Silence`, which ran them against a stand-in Warden on a pipe."""

    def test_drover_pings_with_a_unit_running_and_a_warden_that_answers_is_not_silent(self):
        job, plans = self.one(4 * PING_EVERY + 1)
        out = self.v.run(job, plans)
        self.assertEqual(out.code, 0, out.said)
        pings = out.warden.sent("ping")
        self.assertEqual(
            [round(t, 6) for t, _ in pings], [PING_EVERY * i for i in range(1, 5)], pings
        )
        keys = [m["key"] for _, m in pings]
        self.assertEqual(len(set(keys)), len(keys))
        self.assertFalse(out.lines("answered nothing"), out.said)

    def test_a_job_under_a_silent_warden_is_ended_when_the_silence_has_lasted(self):
        job, plans = self.one(1.0)
        out = self.v.run(job, plans, script=lambda c, w: w.quiet_after_welcome())
        self.assertEqual(out.code, 3, out.said)
        said = out.lines("Warden has answered nothing for")
        self.assertEqual(len(said), 1, out.said)
        # Said once it has been silent for SILENT_SAY, within a look of the loop.
        self.assertGreater(said[0][0], SILENT_SAY)
        self.assertLess(said[0][0], SILENT_SAY + 1.01)
        self.assertIn("with its pipe whole", out.record["stopped"])
        self.assertEqual(out.record["units"][0]["result"], None)  # no `go` came: never ran
        broken = out.lines("BROKEN")
        self.assertTrue(broken, out.said)
        self.assertGreater(broken[0][0], SILENT_END)
        self.assertLess(broken[0][0], SILENT_END + 1.01)
        self.assertEqual(out.launcher.started, [])

    def test_a_unit_that_runs_goes_on_under_a_silent_warden_and_the_job_ends_well(self):
        job, plans = self.one(60.0)
        out = self.v.run(job, plans, script=lambda c, w: w.quiet_after_welcome(start=1.0))
        self.assertEqual((out.code, out.record["units"][0]["result"]), (0, "pass"), out.said)
        self.assertEqual(len(out.lines("Warden has answered nothing for")), 1, out.said)
        self.assertAlmostEqual(out.said[-1][0], 60.0, delta=0.1)

    def test_the_wait_clock_stands_still_while_warden_is_silent(self):
        # The job may wait 30 s. Warden is silent for 100 s and then lets its unit start.
        job, plans = self.one(1.0, version="0.7", limits={"wait": 30.0})
        out = self.v.run(job, plans, script=lambda c, w: w.quiet_after_welcome(100.0))
        self.assertEqual((out.code, out.record["units"][0]["result"]), (0, "pass"), out.said)
        again = out.lines("Warden answers again")
        self.assertEqual(len(again), 1, out.said)
        self.assertAlmostEqual(again[0][0], 100.0, delta=0.01)
        self.assertEqual([round(t, 6) for t, _ in out.launcher.started], [100.0])

    def test_the_wait_clock_runs_again_once_warden_answers(self):
        # The same, but Warden then says nothing more of the unit: the wait counts again from
        # its answer, and only from then.
        job, plans = self.one(1.0, version="0.7", limits={"wait": 30.0})

        def script(clock, w):
            w.quiet_after_welcome(100.0)
            w.grant = False

        out = self.v.run(job, plans, script=script)
        self.assertEqual(out.code, report.WAITED, out.said)
        waited = out.lines("WAITED")
        self.assertTrue(waited, out.said)
        self.assertGreaterEqual(waited[0][0], 130.0)
        self.assertLess(waited[0][0], 131.1)

    def test_a_gap_in_drovers_own_clock_is_not_taken_for_wardens_silence(self):
        # Drover itself stands still for 100 s, as if stopped in a debugger, 5 s into the
        # silence. Its count of Warden's silence begins anew when it wakes.
        job, plans = self.one(1.0)

        def script(clock, w):
            w.quiet_after_welcome()
            clock.at(5.0, lambda: clock.step(100.0))

        out = self.v.run(job, plans, script=script)
        self.assertEqual(out.code, 3, out.said)
        silent = out.lines("Warden has answered nothing for")[0][0]
        self.assertGreater(silent, 105.0 + SILENT_SAY, out.said)
        self.assertLess(silent, 105.0 + SILENT_SAY + 1.01, out.said)

    def test_the_same_stand_still_without_the_gap_rule_is_taken_for_silence(self):
        # The other side of the last test: Drover that stands still again and again, each
        # time for less than CLOCK_GAP between two looks, takes it all for Warden's silence.
        job, plans = self.one(1.0)

        def script(clock, w):
            def stand():
                clock.step(0.5)
                clock.after(0.5, stand)

            w.quiet_after_welcome()
            clock.at(0.5, stand)

        out = self.v.run(job, plans, script=script)
        self.assertEqual(out.code, 3, out.said)
        silent = out.lines("Warden has answered nothing for")[0][0]
        self.assertLess(silent, SILENT_SAY + 2.01, out.said)

    def test_a_lost_warden_ends_the_job_with_exit_code_3(self):
        job, plans = self.one(60.0)
        out = self.v.run(job, plans, script=lambda c, w: c.at(10.0, w.lose))
        self.assertEqual(out.code, report.NO_WARDEN, out.said)
        self.assertTrue(out.lines("BROKEN: Warden was lost"), out.said)
        self.assertAlmostEqual(out.said[-1][0], 10.0, delta=0.1)


class Width(Case):
    """`--width N` under Warden, by what its `welcome` says (topics/width-cap.md)."""

    def test_at_most_n_lanes_and_the_budget_as_it_changes(self):
        job, plans = self.one(20.0)
        out = self.v.run(
            job,
            plans,
            fixed=3,
            warden={"budget": 3, "welcome": {"width": 3, "lanes": 8}},
            script=lambda c, w: (
                c.at(5.0, lambda: w.say(t="budget", n=2)),
                c.at(10.0, lambda: w.say(t="budget", n=6)),
            ),
        )
        self.assertEqual(out.code, 0, out.said)
        self.assertTrue(out.lines("under Warden as J-1, with at most 3 of 8 lanes"), out.said)
        self.assertTrue(out.lines("budget is now 2 lanes, was 8"), out.said)
        self.assertTrue(out.lines("budget is now 6 lanes, was 2"), out.said)
        self.assertEqual(out.record["width"], 3)

    def test_a_warden_from_before_gives_a_block(self):
        job, plans = self.one(1.0)
        out = self.v.run(job, plans, fixed=3, warden={"budget": 3, "welcome": {"block": 3}})
        self.assertEqual(out.code, 0, out.said)
        self.assertTrue(out.lines("at a fixed width of 3: it starts when that many"), out.said)


class WaitLimit(Case):
    """The wait limit (job-file.md section 9), as Drover keeps it by Warden's word: what it
    says, when it ends the job, and what the default leaves out. From the `Resources` tests of
    `test_warden.py`, which keep the real Warden's word for what a job waits for."""

    def held(self, what, holder=None, **header):
        """A job of one unit that Warden never grants, saying it waits for `what`."""
        job, plans = self.one(1.0, **header)
        return job, plans, {"grant": False, "waiting": (what, holder)}

    def test_a_job_whose_units_only_wait_is_ended_at_the_default_wait_limit(self):
        job, plans, warden = self.held("dev", "t:a")
        out = self.v.run(job, plans, warden=warden)
        self.assertEqual(out.code, report.WAITED, out.said)
        self.assertIn("it was waiting for dev, held by t:a", out.record["stopped"])
        self.assertIn("past its wait limit of %g s" % WAIT_LIMIT, out.record["stopped"])
        self.assertEqual(out.record["units"][0]["result"], None)
        # Early in the wait it said what it waited for, once, after WAIT_SAY.
        early = out.lines("drover: waiting for dev, held by t:a")
        self.assertEqual(len(early), 1, out.said)
        self.assertGreaterEqual(early[0][0], WAIT_SAY)
        self.assertLess(early[0][0], WAIT_SAY + 1.01)
        waited = out.lines("WAITED")
        self.assertGreater(waited[0][0], WAIT_LIMIT)
        self.assertLess(waited[0][0], WAIT_LIMIT + 1.01)

    def test_a_named_wait_limit_ends_the_job_at_its_own_time(self):
        job, plans, warden = self.held("dev", "t:a", version="0.7", limits={"wait": 2.0})
        out = self.v.run(job, plans, warden=warden)
        self.assertEqual(out.code, report.WAITED, out.said)
        self.assertIn("past its wait limit of 2 s", out.record["stopped"])
        self.assertLess(out.lines("WAITED")[0][0], 3.01)

    def test_a_wait_before_the_run_counts(self):
        # For a Warden that was stopping (`arrive.py`; the review of 0.21.2, DS-4).
        job, plans, warden = self.held("dev", "t:a", version="0.7", limits={"wait": 60.0})
        out = self.v.run(job, plans, warden=warden, since=-50.0)
        self.assertEqual(out.code, report.WAITED, out.said)
        self.assertGreater(out.lines("WAITED")[0][0], 10.0)
        self.assertLess(out.lines("WAITED")[0][0], 11.01)

    def test_the_default_wait_limit_leaves_out_a_wait_for_lanes_alone(self):
        job, plans, warden = self.held(lanebase.LANES)
        out = self.v.run(job, plans, warden=warden, script=lambda c, w: c.at(3 * WAIT_LIMIT, w.go))
        self.assertEqual((out.code, out.record["counts"]["pass"]), (0, 1), out.said)
        said = out.lines("drover: waiting for free lanes")
        self.assertEqual(len(said), 1, out.said)
        self.assertIn("the default wait limit leaves this wait out", said[0][1])
        self.assertEqual([round(t, 6) for t, _ in out.launcher.started], [3 * WAIT_LIMIT])

    def test_a_wait_for_lanes_that_the_brake_holds_says_so_and_is_left_out(self):
        # The review of 0.29.0, DE-1's rest (the owner, 2026-12-27, "Say it"): Warden's `why`
        # for a wait of a job that has begun was not said.
        why = "held back by the brake while the machine is busy, until fewer than 13 processors are"
        job, plans = self.one(1.0)
        warden = {"grant": False, "waiting": (lanebase.LANES, None, why)}
        out = self.v.run(job, plans, warden=warden, script=lambda c, w: c.at(3 * WAIT_LIMIT, w.go))
        self.assertEqual((out.code, out.record["counts"]["pass"]), (0, 1), out.said)
        said = out.lines("drover: waiting for free lanes: " + why)
        self.assertEqual(len(said), 1, out.said)

    def test_the_default_wait_limit_leaves_out_a_wait_for_timing_lanes_and_system_load(self):
        for what in (lanebase.TIMING_LANES, lanebase.LOAD):
            with self.subTest(what):
                job, plans, warden = self.held(what, "t:a")
                out = self.v.run(
                    job, plans, warden=warden, script=lambda c, w: c.at(2 * WAIT_LIMIT, w.go)
                )
                self.assertEqual(out.code, 0, out.said)

    def test_a_wait_limit_the_job_file_names_covers_every_wait(self):
        for what in (lanebase.LANES, lanebase.TIMING_LANES, lanebase.LOAD):
            with self.subTest(what):
                job, plans, warden = self.held(what, None, version="0.7", limits={"wait": 100.0})
                out = self.v.run(job, plans, warden=warden)
                self.assertEqual(out.code, report.WAITED, out.said)
                self.assertIn("past its wait limit of 100 s", out.record["stopped"])

    def test_a_job_with_no_wait_limit_waits_on(self):
        job, plans, warden = self.held("dev", "t:a", version="0.7", limits={"wait": None})
        out = self.v.run(
            job,
            plans,
            warden=warden,
            script=lambda c, w: c.at(10 * WAIT_LIMIT, w.go),
            limit=20 * WAIT_LIMIT,
        )
        self.assertEqual(out.code, 0, out.said)
        self.assertIn("the job has no wait limit", out.lines("drover: waiting for dev")[0][1])

    def test_a_wait_for_lanes_after_one_for_a_resource_counts_only_the_resource(self):
        # 20 s for dev, then lanes alone for three times the limit: the default covers the
        # 20 s and leaves the rest out.
        job, plans, warden = self.held("dev", "t:hold", version="0.7")

        def script(clock, w):
            clock.at(20.0, lambda: w.say(t="waiting", **{"for": lanebase.LANES, "holder": None}))
            clock.at(3 * WAIT_LIMIT, w.go)

        out = self.v.run(job, plans, warden=warden, script=script, limit=4 * WAIT_LIMIT)
        self.assertEqual(out.code, 0, out.said)

    def test_a_wait_for_a_resource_after_one_for_lanes_is_counted_from_its_own_start(self):
        # Lanes for twice the limit, then dev: the job is ended a whole limit after dev.
        job, plans, warden = self.held(lanebase.LANES, None, version="0.7")

        def script(clock, w):
            clock.at(2 * WAIT_LIMIT, lambda: w.say(t="waiting", **{"for": "dev", "holder": "t:a"}))

        out = self.v.run(job, plans, warden=warden, script=script, limit=4 * WAIT_LIMIT)
        self.assertEqual(out.code, report.WAITED, out.said)
        t = out.lines("WAITED")[0][0]
        self.assertGreater(t, 3 * WAIT_LIMIT)
        self.assertLess(t, 3 * WAIT_LIMIT + 1.01)
        self.assertIn("for free lanes or system load", out.record["stopped"])

    def test_a_job_that_waits_to_begin_is_ended_at_its_wait_limit(self):
        job, plans = self.one(1.0, version="0.7", limits={"wait": 100.0})
        out = self.v.run(job, plans, warden={"welcome_at": None, "waiting": ("tree", "t:a")})
        self.assertEqual(out.code, report.WAITED, out.said)
        self.assertTrue(
            any(
                "waited" in s and "to begin" in s and "past its wait limit of 100 s" in s
                for s in out.texts()
            ),
            out.said,
        )
        self.assertLess(out.said[-1][0], 101.1)
        self.assertEqual(out.launcher.started, [])

    def test_a_running_unit_sets_the_wait_back(self):
        # Two units one after the other, each waited for 0.9 of the limit: neither wait is
        # over it, though together they are.
        job = self.v.job(
            [
                "a",
                {"name": "b", "plain": True, "after": ["a"], "run": [sys.executable, "-c", "pass"]},
            ],
            version="0.7",
            limits={"wait": 100.0},
        )
        plans = {"a": Plan(10.0), "b": Plan(10.0)}

        def script(clock, w):
            w.grant = False
            clock.at(90.0, w.go)
            clock.at(190.0, w.go)

        out = self.v.run(job, plans, warden={"waiting": ("dev", "t:x")}, script=script)
        self.assertEqual((out.code, out.record["counts"]["pass"]), (0, 2), out.said)


class Stuck(Case):
    """The cycle check's word: `stuck` once nothing of the job has run and nothing of it could
    start but by a grant, for STUCK_AFTER, and `unstuck` when that is over."""

    def test_stuck_is_said_after_its_time_and_unstuck_at_the_grant(self):
        job, plans = self.one(5.0)
        out = self.v.run(job, plans, warden={"grant": False}, script=lambda c, w: c.at(50.0, w.go))
        self.assertEqual(out.code, 0, out.said)
        stuck, unstuck = out.warden.sent("stuck"), out.warden.sent("unstuck")
        self.assertEqual(len(stuck), 1, out.warden.got)
        self.assertGreaterEqual(stuck[0][0], running.STUCK_AFTER)
        self.assertLess(stuck[0][0], running.STUCK_AFTER + 1.01)
        self.assertEqual(len(unstuck), 1, out.warden.got)
        self.assertAlmostEqual(unstuck[0][0], 50.0, delta=0.01)

    def test_a_running_unit_is_never_stuck(self):
        # `a` is granted at once and `b` only 50 s later: the job was never idle.
        job = self.v.job(["a", "b"])
        plans = {"a": Plan(100.0), "b": Plan(1.0)}

        def script(clock, w):
            w.grant = False
            clock.at(0.5, lambda: w.go(w.offered[0]))
            clock.at(50.0, w.go)

        out = self.v.run(job, plans, script=script)
        self.assertEqual(out.code, 0, out.said)
        self.assertEqual([t for t, _ in out.warden.sent("stuck")], [], out.warden.got)


class Stop(Case):
    """A stop on request through Warden (job-file.md section 10)."""

    def test_a_stop_lets_what_runs_finish_and_starts_nothing_more(self):
        job = self.v.job(
            [
                "a",
                {"name": "b", "plain": True, "after": ["a"], "run": [sys.executable, "-c", "pass"]},
            ]
        )
        plans = {"a": Plan(100.0), "b": Plan(1.0)}
        out = self.v.run(job, plans, script=lambda c, w: c.at(10.0, lambda: w.say(t="stop")))
        self.assertEqual(out.code, report.STOPPED, out.said)
        self.assertEqual([n for _, n in out.launcher.started], ["a"])
        self.assertAlmostEqual(out.said[-1][0], 100.0, delta=0.1)
        self.assertEqual(len(out.warden.sent("stopping")), 1, out.warden.got)

    def test_a_stop_now_ends_the_job_at_once(self):
        job, plans = self.one(100.0)
        out = self.v.run(
            job, plans, script=lambda c, w: c.at(10.0, lambda: w.say(t="stop", now=True))
        )
        self.assertEqual(out.code, report.STOPPED, out.said)
        self.assertAlmostEqual(out.said[-1][0], 10.0, delta=0.1)


class Droverish(Case):
    """Copies that speak Droverish, on the set clock (`Script`; the review of 0.29.0, SW-3). Each
    test had a twin on real processes in test_drover.Run, of the same name, kept from 0.29.3 to
    0.29.5 to compare the two."""

    def run_alone(self, script, **kw):
        job = self.v.job([{"name": "p", "run": [sys.executable, "-c", "pass"]}])
        return self.v.run(job, {"p": script}, warden=False, **kw)

    def results(self, out):
        return {u["name"]: u["result"] for u in out.record["units"]}

    def test_a_copy_that_exits_by_itself_is_replaced(self):
        # Each copy serves one unit and exits with code 0; a unit named to it as it left is run
        # again in the next copy, and is not counted as a failure.
        out = self.run_alone(Script(["a", "b", "c"], exits_after=1))
        self.assertEqual((out.code, out.record["errors"]), (0, []), out.said)
        self.assertEqual(self.results(out), {"p/a": "pass", "p/b": "pass", "p/c": "pass"})
        self.assertGreaterEqual(len(out.launcher.copies), 3)

    def test_a_copy_that_exits_by_itself_costs_no_try_under_repeat(self):
        # The review of 0.29.0, DV-1: the copies that left as a unit was named to them were
        # counted across its tries, and the second, a try later, made it `error`.
        out = self.run_alone(Script(["a", "b", "c"], exits_after=1), repeat=3)
        self.assertEqual((out.code, out.record["errors"]), (0, []), out.said)
        self.assertEqual(self.results(out), {"p/a": "pass", "p/b": "pass", "p/c": "pass"})
        self.assertEqual([u["repeat"]["pass"] for u in out.record["units"]], [3, 3, 3])
        # The race was run: some unit was named to a copy that was leaving.
        named = sum(1 for c in out.launcher.copies for _, m in c.got if "run" in m)
        self.assertGreater(named, 9)

    def test_repeat_runs_an_all_unit_once(self):
        # spec/running.md section 1: an "all" unit runs once, after everything. In 0.26.0 it ran
        # N times.
        units = ["a", "b", {"name": "record", "after": "all"}]
        for only in (None, ["p/b", "p/record"]):
            with self.subTest(only=only):
                out = self.run_alone(Script(units), only=only, repeat=3)
                self.assertEqual(out.code, 0, out.said)
                record = {u["name"]: u for u in out.record["units"]}["p/record"]
                self.assertEqual((record["result"], record["tries"]), ("pass", 1))
                self.assertIsNone(record["repeat"])
                runs = sorted(
                    (t, m["run"]) for c in out.launcher.copies for t, m in c.got if "run" in m
                )
                self.assertEqual(runs[-1][1], "record", runs)  # after every other try
                self.assertEqual([n for _, n in runs].count("record"), 1)


class Mistaken(Case):
    """Small findings of the review of 0.17.2, left until 2026-12-31."""

    PASS = [sys.executable, "-c", "pass"]

    def test_a_unit_ended_with_its_neighbour_is_charged_with_no_death(self):
        # RU13: `a` reached its limit and `b` was ended beside it; the one real crash after that
        # made `b` an error "for the second time". Two units each time, so that a crash is not
        # `b`'s alone.
        units = [{"name": "a", "wall": 2}, "b", "c"]
        secs = {"a": 60.0, "default": 20.0}

        def crash(clock, warden):
            copies = self.v.launcher.copies
            clock.at(5.0, lambda: [c._exit(7) for c in copies if c.code is None])

        job = self.v.job([{"name": "p", "run": self.PASS}])
        plans = {"p": Script(units, secs=secs, slots=3)}
        out = self.v.run(job, plans, warden=False, script=crash)
        results = {u["name"]: u["result"] for u in out.record["units"]}
        self.assertEqual(results, {"p/a": "error", "p/b": "pass", "p/c": "pass"}, out.said)

    def test_a_run_alone_makes_one_lock_for_a_resource(self):
        # FA-11: one was made at every take, and each left a handle open until the run ended.
        made = []

        class Free:
            def __init__(self, label):
                made.append(label)

            def take(self):
                return True

            def give(self):
                pass

        wants = {"defaults": {"needs": ["dev"]}, "plain": True, "run": self.PASS}
        names = ["a", "b", "c", "d"]
        job = self.v.job(
            [dict(wants, name=n) for n in names],
            resources=[{"name": "dev", "scope": "machine"}],
        )
        with mock.patch.object(alone, "Lock", Free):
            out = self.v.run(job, {}, warden=False)
        self.assertEqual(out.code, 0, out.said)
        self.assertEqual(made, ["res::dev"])

    def test_a_plain_process_that_lists_units_is_warned_of(self):
        # SP-12: it passed with nothing run and nothing said.
        lines = ['@drover {"units": [{"name": "a"}, {"name": "b"}]}']
        lines.append('@drover {"listed": true, "v": "0.1"}')
        job = self.v.job([{"name": "p", "plain": True, "run": self.PASS}])
        out = self.v.run(job, {"p": Plan(out=lines)}, warden=False)
        self.assertEqual([u["name"] for u in out.record["units"]], ["p"], out.said)
        self.assertEqual((out.code, out.record["errors"]), (0, []))
        (said,) = out.record["warnings"]
        self.assertIn("process p: it lists units", said)

    def test_names_that_differ_only_in_case_have_a_log_each(self):
        # SP-12: they wrote one file, and one log was lost; `lanes` wrote over Drover's own.
        names = ["a", "A", "x:y", "x_y", "lanes"]
        job = self.v.job([{"name": n, "plain": True, "run": self.PASS} for n in names])
        logs = {}
        real = drover_start.Launcher._open_log

        def opened(launcher, copy):
            real(launcher, copy)
            logs[copy.proc.name] = os.path.basename(copy.log.name).lower()

        with mock.patch.object(drover_start.Launcher, "_open_log", opened):
            out = self.v.run(job, {}, warden=False)
        self.assertEqual(out.code, 0, out.said)
        self.assertEqual(len(set(logs.values())), len(names), logs)
        self.assertNotIn("lanes.log", logs.values())


class AloneByWardensRules(Case):
    """A run alone, whose starts Warden's rules decide in this process (drover/inside.py;
    topics/alone-dispatch.md)."""

    PASS = [sys.executable, "-c", "pass"]

    def plain(self, name, **more):
        return dict({"name": name, "plain": True, "run": self.PASS}, **more)

    def started(self, out):
        return {name: t for t, name in out.launcher.started}

    def test_a_wide_unit_does_not_wait_for_every_narrow_one(self):
        # It began at 22 s or later up to release 0.34.3: no lanes were kept for it.
        narrow = [self.plain("n%02d" % i) for i in range(60)]
        wide = self.plain("wide", defaults={"w": 3})
        plans = {"n%02d" % i: Plan(0.5 + i * 7 % 20 / 10) for i in range(60)}
        job = self.v.job(narrow[:4] + [wide] + narrow[4:])
        out = self.v.run(job, dict(plans, wide=Plan(5.0)), warden=False, width=4)
        self.assertEqual(out.code, 0, out.said)
        self.assertLess(self.started(out)["wide"], 10)

    def test_a_unit_wider_than_the_run_runs_by_itself_and_is_said(self):
        # The owner, 2026-12-31: "Run it, and say so". It ran so without a word.
        wide = self.plain("wide", defaults={"w": 6, "retry": 1})
        procs = [self.plain("a"), wide, self.plain("b")]
        plans = {"a": Plan(1.0), "b": Plan(1.0), "wide": Plan(2.0)}
        out = self.v.run(self.v.job(procs), plans, warden=False, width=4)
        self.assertEqual(out.code, 0, out.said)
        self.assertEqual(
            out.record["warnings"], ["wide wants 6 lanes and the run has 4: it runs by itself"]
        )
        at = self.started(out)
        for other in ("a", "b"):
            self.assertTrue(
                at[other] + 1.0 <= at["wide"] or at[other] >= at["wide"] + 2.0, (other, at)
            )
        # One that fits is no matter to speak of.
        out = self.v.run(self.v.job(procs), plans, warden=False, width=6)
        self.assertEqual((out.code, out.record["warnings"]), (0, []), out.said)

    def test_a_timing_unit_above_the_limit_of_timing_lanes_is_said(self):
        procs = [self.plain("t", priority="timing", defaults={"w": 3})]
        with mock.patch.object(alone, "TIMING", 2):
            out = self.v.run(self.v.job(procs, version="0.17"), {}, warden=False, width=4)
        self.assertEqual(out.code, 0, out.said)
        self.assertEqual(
            out.record["warnings"],
            ["t wants 3 lanes for `timing` and there are 2: no other such unit runs then"],
        )

    def test_a_resource_another_run_holds_is_waited_for_and_the_rest_goes_on(self):
        free = []

        class Lock:
            def __init__(self, label):
                self.held = 0

            def take(self):
                self.held += bool(free)
                return bool(free)

            def give(self):
                self.held -= 1

        locks = []
        make = lambda label: locks.append(Lock(label)) or locks[-1]  # noqa: E731
        procs = [
            self.plain("a", defaults={"needs": ["dev"]}),
            self.plain("b", defaults={"needs": [{"name": "dev", "mode": "shared"}]}),
            self.plain("c"),
        ]
        job = self.v.job(procs, resources=[{"name": "dev", "scope": "machine", "count": 2}])
        with mock.patch.object(alone, "Lock", make):
            out = self.v.run(
                job, {}, warden=False, script=lambda c, w: c.at(20.0, lambda: free.append(1))
            )
        self.assertEqual(out.code, 0, out.said)
        at = self.started(out)
        self.assertLess(at["c"], 1.0)
        self.assertGreaterEqual(min(at["a"], at["b"]), 20.0)
        self.assertLess(max(at["a"], at["b"]), 23.0)
        self.assertEqual([lock.held for lock in locks], [0])  # and free for the other again

    def test_it_waits_at_most_its_wait_limit_for_another_run_and_says_for_what(self):
        class Lock:
            def __init__(self, label):
                pass

            def take(self):
                return False

        job = self.v.job(
            [self.plain("a", defaults={"needs": ["dev"]})],
            resources=[{"name": "dev", "scope": "machine"}],
            limits={"wait": 100},
            version="0.7",
        )
        with mock.patch.object(alone, "Lock", Lock):
            out = self.v.run(job, {}, warden=False)
        self.assertEqual(out.code, 4, out.said)
        self.assertTrue([s for s in out.texts() if "dev, held by another job" in s], out.said)

    def with_service(self, procs, plans, width=4, **service):
        """Run `procs`, of which some use the service `s`, on the set clock. Returns the result, and
        the units in flight at each moment that changed them."""

        class Local:
            def __init__(self, decl, logdir):
                self.decl = decl

            def start(self):
                return None

            def end(self, kill):
                pass

        flights, real = [], inside.Inside.dispatch

        def looked(way):
            real(way)
            now = set(way.run.flight)
            if not flights or flights[-1] != now:
                flights.append(now)

        service = dict({"name": "s", "run": self.PASS, "lanes": 2}, **service)
        with (
            mock.patch.object(alone, "Local", Local),
            mock.patch.object(inside.Inside, "dispatch", looked),
        ):
            job = self.v.job(procs, services=[service], version=SPEC)
            return self.v.run(job, plans, warden=False, width=width), flights

    def test_a_service_s_lanes_count_only_while_a_unit_uses_it(self):
        # The owner, 2026-12-31: "Yes, as Warden does". They came off the width for the whole run.
        plans = {"n%d" % i: Plan(1.0) for i in range(8)}
        after = ["n0", "n1", "n2", "n3"]
        procs = [self.plain("n%d" % i) for i in range(4)]
        procs += [self.plain("user", uses=["s"], after=after)]
        procs += [self.plain("n%d" % i, after=after) for i in range(4, 8)]
        plans["user"] = Plan(3.0)
        out, flights = self.with_service(procs, plans)
        self.assertEqual(out.code, 0, out.said)
        self.assertEqual(max(len(f) for f in flights if "user" not in f), 4, flights)
        self.assertEqual(max(len(f) for f in flights if "user" in f), 2, flights)
        # `user` last, as the first of four others ends: it waits for the service's two lanes
        # too. Where the service says `start` it does not, and the lanes stand above the width.
        procs.append(procs.pop(4))
        most = {}
        for busy in ("wait", "start"):
            out, flights = self.with_service(procs, dict(plans, n4=Plan(0.5)), busy=busy)
            self.assertEqual(out.code, 0, out.said)
            most[busy] = max(len(f) for f in flights if "user" in f)
        self.assertLessEqual(most["wait"], 2)
        self.assertEqual(most["start"], 4)

    def test_a_wide_unit_beside_a_service_s_lanes_runs_by_itself_or_the_job_is_refused(self):
        wide = self.plain("wide", uses=["s"], defaults={"w": 9})
        procs = [self.plain("a"), wide, self.plain("b")]
        out, flights = self.with_service(procs, {"wide": Plan(2.0)})
        self.assertEqual(out.code, 0, out.said)
        self.assertIn({"wide"}, flights)
        self.assertFalse([f for f in flights if "wide" in f and len(f) > 1], flights)
        out, _ = self.with_service(procs, {}, width=2)
        self.assertEqual(out.code, 2)
        self.assertTrue([s for s in out.texts() if "leaves no lane for a unit" in s], out.said)
        out, _ = self.with_service(procs, {"wide": Plan(2.0)}, width=2, busy="start")
        self.assertEqual(out.code, 0, out.said)

    def test_random_jobs_keep_to_the_width_and_the_counts_and_end_as_with_lanes_for_all(self):
        import random

        class Free:
            def __init__(self, label):
                pass

            def take(self):
                return True

            def give(self):
                pass

        real = inside.Inside.dispatch
        faults = []

        def looked(way):
            real(way)
            r = way.run
            if r.used > r.width and len(r.flight) > 1:
                faults.append("%d of %d lanes: %s" % (r.used, r.width, sorted(r.flight)))
            for name, spec in r.job.resources.items():
                modes = [m for u in r.flight.values() for n, m in u.reqs if n == name]
                places = modes.count("place")
                if places > spec["count"] or places and len(modes) > places:
                    faults.append("%s: %s" % (name, modes))

        for patch in (
            mock.patch.object(alone, "Lock", Free),
            mock.patch.object(alone, "TIMING", 2),
            mock.patch.object(inside.Inside, "dispatch", looked),
        ):
            self.enterContext(patch)
        for seed in range(40):
            ends = []
            for lanes in (None, 200):  # its own width, and more than all its units want at once
                width, header, plans = self.random_job(random.Random(seed))
                out = self.v.run(self.v.job(**header), plans, warden=False, width=lanes or width)
                units = [(u["name"], u["result"], u["tries"]) for u in out.record["units"]]
                ends.append((out.code, out.record["errors"], sorted(units)))
            with self.subTest(seed=seed):
                self.assertEqual(ends[0], ends[1])
                self.assertEqual(faults, [])

    def random_job(self, rnd):
        """(width, the job's header and processes, the plans)."""
        width, plans, procs = rnd.choice((1, 2, 3, 4, 8)), {}, []
        resources = [
            {"name": "r%d" % i, "count": rnd.choice((1, 1, 2)), "scope": scope}
            for i, scope in enumerate(("job", "machine", "project")[: rnd.randint(0, 3)])
        ]

        def needs():
            some = [r["name"] for r in resources if rnd.random() < 0.3]
            return [{"name": n, "mode": "shared"} if rnd.random() < 0.4 else n for n in some]

        def secs():
            return round(rnd.uniform(0.05, 6.0), 2)

        for i in range(rnd.randint(2, 12)):
            name, more = "p%d" % i, {}
            if rnd.random() < 0.7:
                more["defaults"] = {"needs": needs(), "retry": rnd.choice((0, 0, 1))}
                kind = rnd.random()
                if kind < 0.3:
                    more["defaults"]["w"] = rnd.randint(1, width + 2)  # some above the width
                elif kind < 0.5:
                    least = rnd.randint(1, width + 1)
                    more["width"] = [least, least + rnd.randint(0, 3)]
                if rnd.random() < 0.15:
                    more["backstop"] = rnd.randint(1, 3)
                if rnd.random() < 0.15:
                    more["priority"] = "timing"
                procs.append(self.plain(name, **more))
                plans[name] = Plan(secs(), code=[rnd.choice((0, 0, 1)), 0])
            else:
                units = [
                    {
                        "name": "u%d" % k,
                        "needs": needs(),
                        "w": rnd.choice((1, 1, 1, rnd.randint(1, width + 1))),
                        "exclusive": rnd.random() < 0.1,
                    }
                    for k in range(rnd.randint(1, 10))
                ]
                procs.append({"name": name, "run": self.PASS, "copies": rnd.randint(1, 4)})
                times = {u["name"]: secs() for u in units}
                plans[name] = Script(units, secs=times, slots=rnd.choice((None, 2, 3)))
            if i and rnd.random() < 0.25:
                procs[-1]["after"] = ["p%d" % rnd.randrange(i)]
        header = {"processes": procs, "resources": resources, "version": SPEC}
        return width, header, plans


class BesideBuilds(Case):
    """A unit that cannot start before a build of its job has ended, which keeps its unit's own
    lanes to its end, and the lanes that the builds could use meanwhile (the owner, 2027-01-01,
    "Mend it"; topics/linux.md section 5)."""

    PASS = [sys.executable, "-c", "pass"]

    def setUp(self):
        super().setUp()
        self.widths = []  # (t, process, the width it is told), of the builds

        def write(copy, msg):
            if "width" in msg and not copy.stdin_closed:
                self.widths.append((copy.clock.now(), copy.proc.name, msg["width"]))
                copy._post("out", self.held(msg["width"]))
            return not copy.stdin_closed

        self.enterContext(mock.patch.object(Copy, "write", write))

    @staticmethod
    def held(n):
        return b'@drover {"held":%d,"width":%d}\n' % (n, n)

    def jobs(self, *wides):
        """Two builds, which follow the lanes and hold every one they are told of, `b0` for 20 s
        and `b1` for 40 s, and plain units `wide` of so many lanes, 2 s each."""
        procs = [
            {"name": n, "plain": True, "run": self.PASS, "width": [1, 12], "follows": True}
            for n in ("b0", "b1")
        ]
        first = self.held(1).decode().strip()
        plans = {"b0": Plan(20.0, out=[first]), "b1": Plan(40.0, out=[first])}
        for i, w in enumerate(wides):
            name = "wide%d" % i
            procs.append({"name": name, "plain": True, "run": self.PASS, "defaults": {"w": w}})
            plans[name] = Plan(2.0)
        return self.v.job(procs, version=SPEC), plans

    def lanes_at(self, t):
        """The lanes the two builds have at `t`."""
        told = {"b0": 1, "b1": 1}
        told.update({name: n for at, name, n in self.widths if at <= t})
        return sum(told.values())

    def test_a_unit_that_cannot_fit_beside_the_builds_leaves_them_the_lanes_alone(self):
        # Two of the four lanes stood idle until a build ended.
        job, plans = self.jobs(3)
        out = self.v.run(job, plans, warden=False, width=4)
        self.assertEqual(out.code, 0, out.said)
        self.assertEqual([self.lanes_at(t) for t in (3, 8, 12, 19)], [4] * 4, self.widths)
        # It has its turn as the first of them ends, and not at the end of the other.
        at = dict((name, t) for t, name in out.launcher.started)["wide0"]
        self.assertTrue(20.0 <= at < 22.0, at)

    def test_one_that_fits_beside_them_still_comes_first(self):
        job, plans = self.jobs(3, 2)
        out = self.v.run(job, plans, warden=False, width=4)
        self.assertEqual(out.code, 0, out.said)
        at = dict((name, t) for t, name in out.launcher.started)
        self.assertLess(at["wide1"], 2.0, at)
        self.assertTrue(20.0 <= at["wide0"] < 22.0, at)

    def offers(self, *wides, **kw):
        """{unit: [(t, "offer" or "withdraw")]} of what Drover tells a Warden of 12 lanes, which
        grants the two builds and nothing else, and the result. The job is stopped at 30 s."""
        job, plans = self.jobs(*wides)

        def script(clock, warden):
            clock.at(1.0, lambda: [warden.go(k) for k in list(names) if names[k] in plans])
            clock.at(30.0, lambda: warden.say(t="stop", now=True))

        names, heard, real = {}, {}, Warden.send

        def send(warden, m):
            t = warden.clock.now()
            for u in m["units"] if m["t"] == "offer" else ():
                if "unit" in u:
                    if u["unit"].startswith("b"):
                        names[u["k"]] = u["unit"]
                    heard.setdefault(u["unit"], []).append((t, "offer"))
                    ks[u["k"]] = u["unit"]
            for k in m["k"] if m["t"] == "withdraw" else ():
                if k in ks:
                    heard[ks[k]].append((t, "withdraw"))
            real(warden, m)

        ks = {}
        with mock.patch.object(Warden, "send", send):
            self.v.run(job, plans, warden={"budget": 12, "grant": False}, script=script, **kw)
        return heard

    def test_under_warden_it_is_not_on_offer_while_it_cannot_fit(self):
        # Beside two builds 12 lanes have room for 10, and for 12 with the two that Warden lends.
        with mock.patch.object(lanebase, "overdraft", lambda: 2):
            heard = self.offers(12, 11, 9)
        self.assertEqual([what for _, what in heard["wide0"]], ["offer"], heard)
        self.assertEqual([what for _, what in heard["wide2"]], ["offer"], heard)
        with mock.patch.object(lanebase, "overdraft", lambda: 0):
            heard = self.offers(12, 11, 9)
        whats = {name: [what for _, what in said] for name, said in heard.items()}
        self.assertEqual(whats["wide2"], ["offer"], heard)
        self.assertEqual(whats["wide0"], ["offer", "withdraw"], heard)
        # Once one build has ended, the one of 11 fits beside the other.
        self.assertEqual(whats["wide1"], ["offer", "withdraw", "offer"], heard)
        self.assertGreaterEqual(heard["wide1"][-1][0], 21.0)

    def test_one_above_the_whole_budget_is_offered_for_warden_to_refuse(self):
        with mock.patch.object(lanebase, "overdraft", lambda: 2):
            heard = self.offers(15)
        self.assertEqual([what for _, what in heard["wide0"]], ["offer"], heard)


class Lines(Case):
    """What `try` refuses of a line that decides no unit's result, a run warns of, its exit code
    unchanged (the review of 0.29.0, SW-1; the owner, 2026-12-27, "Warn"). Up to 0.29.2 it
    passed over each without a word, kept a progress value as given, and took a second `listed`
    again."""

    def run_alone(self, script):
        job = self.v.job([{"name": "p", "run": [sys.executable, "-c", "pass"]}])
        return self.v.run(job, {"p": script}, warden=False)

    def warned(self, script, *texts):
        out = self.run_alone(script)
        self.assertEqual((out.code, out.record["errors"]), (0, []), out.said)
        self.assertEqual({u["name"]: u["result"] for u in out.record["units"]}, {"p/a": "pass"})
        for text in texts:
            self.assertIn(text, out.record["warnings"])
            self.assertIn("warning: " + text, out.texts())
        self.assertEqual(len(out.record["warnings"]), len(texts), out.record["warnings"])
        return out

    def test_a_log_line_with_no_text_or_for_a_unit_not_running(self):
        self.warned(
            Script(["a"], says={"a": [{"log": "a"}, {"log": "zzz", "text": "from nobody"}]}),
            "process p: a `log` line for a has no `text` (ignored)",
            "process p: a `log` line for 'zzz', which is not running there (ignored)",
        )

    def test_a_progress_line_whose_values_are_not_numbers_is_not_kept(self):
        line = {"progress": "a", "n": "3", "of": 10}
        out = self.warned(
            Script(["a"], says={"a": [{"progress": "a", "n": 1, "of": 10}, line]}),
            "process p: unit a: `progress` needs `n`, and `of` if given, as numbers not below "
            '0: {"progress": "a", "n": "3", "of": 10} (ignored)',
        )
        self.assertEqual(out.runner.units["p/a"].progress, (1, 10))
        # A `cpu` that is not seconds, said once for the process; a line for a unit that is not
        # running.
        cpu = [{"progress": "a", "n": 2, "cpu": -1}, {"progress": "a", "cpu": "1"}]
        out = self.warned(
            Script(["a"], says={"a": cpu}, then=[{"progress": "a", "n": 0}]),
            "process p: a `progress` line for 'a', which is not running there (ignored)",
            "process p: unit a: `cpu` in a `progress` line must be a number of seconds not "
            'below 0: {"progress": "a", "n": 2, "cpu": -1} (ignored)',
        )
        self.assertIsNone(out.runner.units["p/a"].progress)

    def test_an_unknown_line_is_warned_of_once_and_ready_is_not(self):
        self.warned(
            Script(["a"], then=[{"ready": ["a"]}, {"what": 1}], says={"a": [{"what": 2}]}),
            'process p: unknown protocol line (ignored): {"what": 1}',
        )

    def test_a_list_line_after_listed_is_not_taken(self):
        # Taken again, the second `listed` refused the process for its version.
        out = self.warned(
            Script(["a"], then=[{"units": [{"name": "b"}]}, {"listed": True, "v": "0.30"}]),
            "process p: a list line after `listed` (ignored)",
        )
        self.assertNotIn("p/b", out.runner.units)


class AskedPorts(Case):
    """Ports that a process asks for as it runs (spec/droverish.md section 4d): from Warden, and in
    a run alone picked by Drover itself."""

    def go(self, process, **kw):
        job = self.v.job([{"name": "p", "run": [sys.executable, "-c", "pass"]}])
        out = self.v.run(job, {"p": process}, **kw)
        self.assertEqual((out.code, out.record["errors"]), (0, []), out.said)
        return out

    @staticmethod
    def answers(out):
        return {m["id"]: m for c in out.launcher.copies for _, m in c.got if "ports" in m}

    SAYS = {
        "a": [{"ports": 6, "id": "a", "unit": "a"}, {"ports": 1, "id": "kept"}],
        "b": [{"ports": 2, "id": 7, "unit": "b"}],
    }

    def test_warden_gives_them_until_the_unit_is_done_or_the_copy_over(self):
        welcome = {"welcome": {"more_ports": True}}
        out = self.go(Script(["a", "b"], secs=2.0, says=self.SAYS), warden=welcome)
        self.assertEqual(
            self.answers(out),
            {
                "a": {"ports": list(range(7700, 7706)), "id": "a"},
                "kept": {"ports": [7706], "id": "kept"},
                7: {"ports": [7707, 7708], "id": 7},
            },
        )
        back = [m["ports"] for _, m in out.warden.sent("ports_back")]
        self.assertEqual(back, [list(range(7700, 7706)), [7707, 7708], [7706]])
        self.assertEqual(out.runner.ports_held(), [])
        self.assertEqual(out.record["warnings"], [])

    def test_a_warden_from_before_gives_none_and_is_not_asked(self):
        out = self.go(Script(["a"], says=self.SAYS))
        self.assertEqual(out.warden.sent("ports"), [])
        for answer in self.answers(out).values():
            self.assertIsNone(answer["ports"])
            self.assertIn("of a release that gives none", answer["why"])

    def test_alone_no_two_that_run_have_the_same(self):
        out = self.go(Script(["a", "b"], secs=2.0, slots=2, says=self.SAYS), warden=False)
        got = [port for m in self.answers(out).values() for port in m["ports"]]
        self.assertEqual((len(got), len(set(got))), (9, 9), got)
        self.assertEqual(out.runner.ports_held(), [])

    def test_ports_that_come_once_the_unit_is_done_go_back(self):
        # The process asked, and did not wait: the answer is for nobody.
        def late(clock, warden):
            warden.on_ports = lambda msg: clock.after(
                1.0, lambda: warden.post({"t": "ports", "a": msg["a"], "ports": [7700]})
            )

        says = {"a": [{"ports": 1, "id": 1, "unit": "a"}]}
        welcome = {"welcome": {"more_ports": True}}
        script = Script(["a", "b"], secs={"a": 0.5, "b": 3.0}, says=says)
        out = self.go(script, warden=welcome, script=late)
        self.assertEqual(
            self.answers(out), {1: {"ports": None, "id": 1, "why": "the unit is over"}}
        )
        self.assertEqual([m["ports"] for _, m in out.warden.sent("ports_back")], [[7700]])

    def test_those_of_a_unit_cut_short_are_kept_until_its_copy_is_over(self):
        # `a` is ended at its limit, and its process is given 20 s to leave, of which it takes 5.
        job = self.v.job(
            [{"name": "p", "leave": 20, "run": [sys.executable, "-c", "pass"]}], version="0.19"
        )
        says = {"a": [{"ports": 2, "id": 1, "unit": "a"}]}
        script = Script([{"name": "a", "wall": 3}], secs=60.0, leaves=5.0, says=says)
        out = self.v.run(job, {"p": script}, warden={"welcome": {"more_ports": True}})
        self.assertEqual(out.record["units"][0]["result"], "error", out.said)
        ((asked, _),) = out.warden.sent("ports")
        ((back, msg),) = out.warden.sent("ports_back")
        self.assertEqual(msg["ports"], [7700, 7701])
        self.assertGreaterEqual(back - asked, 7.9)

    def test_a_line_that_cannot_be_granted_is_answered_and_warned_of(self):
        says = {"a": [{"ports": 0, "id": 1}, {"ports": 1, "id": 2, "unit": "b"}, {"ports": 1}]}
        out = self.go(Script(["a", "b"], says=says), warden=False)
        got = self.answers(out)
        self.assertEqual(sorted(got), [1, 2])  # one with no `id` cannot be
        self.assertIn("a whole number from 1 to 32, not 0", got[1]["why"])
        self.assertEqual(got[2]["why"], "unit b is not running there")
        self.assertEqual(len(out.record["warnings"]), 2, out.record["warnings"])

    @unittest.skipUnless(sys.platform == "win32", "a WSL process is started from Windows only")
    def test_a_process_inside_wsl_is_given_none(self):
        job = self.v.job([{"name": "p", "host": "wsl", "run": ["true"]}])
        out = self.v.run(job, {"p": Script(["a"], says=self.SAYS)}, warden=False)
        self.assertEqual(
            {m["why"] for m in self.answers(out).values()},
            {"a process inside WSL is given no port"},
        )


class ReadyIndex(Case):
    """The index of ready units, kept by hand as units change state (RU12, DR-5), against the
    plain rule worked out afresh over every unit, after every pass that brings it up to date
    (the review of 0.29.0, SW-2): random namespaces of one or two processes, units whose `after`
    names others, names none listed, says "all" or says nothing, and random results. 0.27.1's
    fault, a namespace whose only units say "all", raised `KeyError` here."""

    RUNS = 150

    def rule(self, r, u):
        """`Runner.unit_after`, with the count of what an "all" unit waits for made afresh."""
        after = u.spec.after
        if not after:
            return "go"
        space = u.owner.space
        listing = any(
            d.state == "pending" or (d.state == "running" and not d.listed)
            for d in r.spaces.get(space, [])
            if not d.plain
        )
        if after == "all":
            before = [
                v
                for v in r.units.values()
                if v.counted
                and v.owner.space == space
                and v.state != "done"
                and v.spec.after != "all"
            ]
            return "wait" if listing or before else "go"
        for name in running.follows(after, None):
            other = r.units.get("%s/%s" % (space, name))
            if other is None:
                return "wait" if listing else "unlisted"
            if not other.final:
                return "wait"
            if not other.good:
                return "failed"
        return "go"

    def compare(self, r):
        listed = [u for u in r.units.values() if u.counted]
        ready = {u.key for u in listed if u.state == "wait" and self.rule(r, u) == "go"}
        self.assertEqual(set(r.ready_keys), ready)
        left = [u for u in listed if u.state == "wait" and self.rule(r, u) not in ("go", "wait")]
        self.assertEqual(left, [], "not made final: they are not to be run")
        for space in r.spaces:
            mine = [u for u in listed if u.owner.space == space]
            open_ = [u for u in mine if u.state != "done"]
            self.assertEqual(r.open_units.get(space, 0), len(open_), space)
            waiting = [u for u in mine if u.state == "wait"]
            self.assertEqual(r.waiting_units.get(space, 0), len(waiting), space)
            before = [u for u in open_ if u.spec.after != "all"]
            self.assertEqual(r.before_all.get(space, 0), len(before), space)
        classes = {}
        for key in r.ready_keys:
            c = r.units[key].rclass
            classes[c] = classes.get(c, 0) + 1
        self.assertEqual({c: n for c, n in r.ready_classes.items() if n}, classes)

    def scenario(self, rnd):
        processes, plans = [], {}
        for s in range(rnd.randint(1, 3)):
            space = "s%d" % s
            names = ["u%d" % i for i in range(rnd.randint(1, 6))]
            for p in range(rnd.randint(1, 2)):
                mine = names[p::2] if p else names[::2] or names
                units = []
                for name in mine:
                    after = rnd.choice(["none", "none", "name", "all", "unlisted"])
                    if after == "name":
                        units.append({"name": name, "after": [rnd.choice(names)]})
                    elif after == "all":
                        units.append({"name": name, "after": "all"})
                    elif after == "unlisted":
                        units.append({"name": name, "after": ["nobody"]})
                    else:
                        units.append({"name": name})
                pname = "%s-p%d" % (space, p)
                processes.append(
                    {"name": pname, "namespace": space, "run": [sys.executable, "-c", "pass"]}
                )
                plans[pname] = Script(
                    units,
                    secs={u["name"]: rnd.choice([0.1, 0.3, 1.0]) for u in units},
                    results={u["name"]: rnd.choice(["pass", "pass", "fail"]) for u in units},
                    slots=rnd.choice([None, 2]),
                )
        return processes, plans

    def test_the_index_is_what_the_rule_says_after_every_pass(self):
        import random
        from unittest import mock

        test, real = self, running.Runner._ready_again

        def checked(r):
            real(r)
            test.compare(r)

        with mock.patch.object(running.Runner, "_ready_again", checked):
            for seed in range(self.RUNS):
                with self.subTest(seed=seed):
                    processes, plans = self.scenario(random.Random(seed))
                    out = self.v.run(self.v.job(processes, version="0.13"), plans, warden=False)
                    # Units whose `after`s make a cycle wait until the wait limit.
                    self.assertIn(out.code, (0, 1, 2, report.WAITED), out.said)


class Repeat(Case):
    """`--repeat N` (spec/running.md section 1) through Warden."""

    def test_a_unit_refused_after_a_try_that_passed_is_not_a_pass(self):
        # The review of 0.29.0, DV-2: a unit that Warden refuses once a try has passed was made
        # final with that try's result, and one pass of three was PASS.
        def script(clock, w):
            offers = []

            def on_offer(msg):
                for u in msg.get("units") or []:
                    offers.append(u["k"])
                    if len(offers) == 1:
                        w.say(t="go", k=u["k"])
                    else:
                        w.say(t="no", k=u["k"], why="cycle", cycle=["t:other holds r"])

            w.on_offer = on_offer

        job, plans = self.one(1.0)
        out = self.v.run(job, plans, script=script, repeat=3)
        self.assertNotEqual(out.code, 0, out.said)
        (u,) = out.record["units"]
        self.assertIsNone(u["result"], u)
        self.assertEqual(u["repeat"]["pass"], 1, u)
        said = [s for _, s in out.said]
        self.assertIn("repeat: u ran 1 of 3", said)
        self.assertNotIn("repeat: 3 tries each, no failures", said)

    def stopped_in_try_2(self, code):
        """A unit of 10 s under `repeat` 5, its tries ending with `code`, and a stop at 15 s."""
        job = self.v.job(["u"])
        out = self.v.run(
            job,
            {"u": Plan(10.0, code=code)},
            script=lambda c, w: c.at(15.0, lambda: w.say(t="stop")),
            repeat=5,
        )
        self.assertEqual(out.code, report.STOPPED, out.said)
        (u,) = out.record["units"]
        self.assertEqual(u["tries"], 2, u)
        self.assertIn("repeat: u ran 2 of 5", [s for _, s in out.said])
        return out, u

    def test_a_unit_in_flight_at_a_stop_is_not_a_pass(self):
        # The review of 0.33.0, DV-1: its try passed after the stop, and 2 tries of 5 were a pass.
        out, u = self.stopped_in_try_2(0)
        self.assertEqual((u["result"], u["why"]), (None, running.NOT_STARTED), u)
        self.assertEqual(u["repeat"]["pass"], 2, u)
        self.assertEqual(out.record["counts"]["pass"], 0)
        self.assertEqual(
            len(out.lines(" 0 pass, 0 fail, 0 error, 0 skip, 1 not run;")), 1, out.said
        )

    def test_a_unit_in_flight_at_a_stop_keeps_the_try_that_failed(self):
        out, u = self.stopped_in_try_2([1, 0])
        self.assertEqual((u["result"], u["flaky"]), ("fail", True), u)
        self.assertEqual(out.record["counts"]["fail"], 1)
        self.assertEqual(len(out.lines("fail  u  (")), 1, out.said)


class Selection(Case):
    """`--only` and what it brings (job-file.md section 9)."""

    def test_a_followed_process_is_brought_whole_though_the_patterns_pick_some_of_it(self):
        # The review of 0.29.0, DV-3 (the owner, 2026-12-27, "Code to spec"): a process that the
        # patterns picked was not brought, so its units they did not pick counted as passed, and
        # what follows it ran after a part of it.
        job = self.v.job(
            [
                {"name": "unit", "namespace": "u", "run": [sys.executable]},
                {"name": "integration", "after": ["unit"], "run": [sys.executable]},
            ]
        )

        def run(**kw):
            plans = {"unit": Script(["fast", "slow"]), "integration": Script(["i"])}
            out = self.v.run(job, plans, warden=False, only=["u/fast*", "integration/*"], **kw)
            self.assertEqual((out.code, out.record["errors"]), (0, []), out.said)
            return {u["name"]: u for u in out.record["units"]}

        got = run()
        self.assertEqual(
            {k: (u["result"], u["tries"]) for k, u in got.items()},
            {"u/fast": ("pass", 1), "u/slow": ("pass", 1), "integration/i": ("pass", 1)},
        )
        # Under --repeat what the patterns picked runs N times, and what is brought once.
        got = run(repeat=2)
        self.assertEqual(
            {k: u["tries"] for k, u in got.items()},
            {"u/fast": 2, "u/slow": 1, "integration/i": 2},
        )


class Retry(Case):
    """A unit's `retry` (droverish.md section 3)."""

    def test_a_plain_process_s_log_keeps_every_try_each_after_the_first_marked(self):
        # The review of 0.29.0, DV-5: each try opened the log anew, and the failed try's output
        # was lost to the one that passed (the owner, 2026-12-27, "Append, marked").
        job = self.v.job(
            [{"name": "u", "plain": True, "run": [sys.executable], "defaults": {"retry": 2}}]
        )
        plan = Plan(0.5, code=[1, 3, 0], out=["start {start}"])
        out = self.v.run(job, {"u": plan})
        self.assertEqual(out.code, 0, out.said)
        (u,) = out.record["units"]
        self.assertEqual((u["result"], u["tries"], u["flaky"]), ("pass", 3, True))
        with open(os.path.join(out.runner.logdir, "u.log"), encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(
            lines,
            [
                "start 1",
                "@ try 2 of 3 (the try before: fail)",
                "start 2",
                "@ try 3 of 3 (the try before: fail)",
                "start 3",
            ],
        )

    def test_a_failure_after_a_stop_is_final_and_said(self):
        # A stop starts nothing more, but a unit with `retry` left that then failed was said to
        # run again, and no line named it (the owner, 2026-12-29).
        job = self.v.job(
            [{"name": "u", "plain": True, "run": [sys.executable], "defaults": {"retry": 1}}]
        )
        out = self.v.run(
            job,
            {"u": Plan(10.0, code=1, out=["the reason"])},
            script=lambda c, w: c.at(5.0, lambda: w.say(t="stop")),
        )
        self.assertEqual(out.code, report.STOPPED, out.said)
        self.assertEqual(len(out.lines("fail  u  (10.0 s)")), 1, out.said)
        self.assertEqual(len(out.lines("| the reason")), 1, out.said)
        (u,) = out.record["units"]
        self.assertEqual((u["result"], u["why"], u["tries"]), ("fail", None, 1))


class Ending(Case):
    """What a run says at its end, and its exit code (spec/running.md section 2): written before
    the report left `Runner` (the review of 0.29.0, the factoring plan's step 6)."""

    def last(self, out, n):
        """The last `n` lines said, without the result's path, whose place is held."""
        said = [s for _, s in out.said]
        return ["result:" if s.startswith("result: ") else s for s in said[-n:]]

    def plain(self, name, **kw):
        return dict({"name": name, "plain": True, "run": [sys.executable]}, **kw)

    def test_the_exit_code_and_the_verdict(self):
        stop = {"script": lambda c, w: c.at(5.0, lambda: w.say(t="stop"))}

        def stop_and_lose(c, w):
            c.at(5.0, lambda: w.say(t="stop"))
            c.at(6.0, w.lose)

        broken = "BROKEN: the job did not run as its file says"
        cases = (
            (0, "PASS", 0, {}),
            (1, "FAIL", 1, {}),
            (2, broken, 0, {"only": ["zz"]}),
            (3, "BROKEN: Warden was lost, and the job with it", 0, {"script": stop_and_lose}),
            (4, "WAITED: the job was ended at its wait limit", 0, {"warden": {"grant": False}}),
            (5, "STOPPED: the job was stopped on request", 0, stop),
            (5, "STOPPED: the job was stopped on request", 1, stop),
        )
        for code, verdict, exits, kw in cases:
            with self.subTest(verdict=verdict, exits=exits):
                job = self.v.job(["u"], version="0.7", limits={"wait": 60})
                if "warden" in kw:
                    kw["warden"]["waiting"] = ("r", "t:other")
                out = self.v.run(job, {"u": Plan(10.0, code=exits)}, **kw)
                self.assertEqual((out.code, self.last(out, 1)), (code, [verdict]), out.said)

    def test_which_end_from_outside_counts(self):
        # A lost Warden before the wait limit, and that before a stop, wherever it is asked.
        lost, waited, stopped = report.NO_WARDEN, report.WAITED, report.STOPPED
        self.assertEqual((lost, waited, stopped), (3, 4, 5))  # spec/running.md section 2
        self.assertEqual(report.ended_code(True, True, 2), lost)
        self.assertEqual(report.ended_code(False, True, 1), waited)
        self.assertEqual(report.ended_code(False, False, 1), stopped)
        self.assertIsNone(report.ended_code(False, False, 0))

    def test_whether_a_unit_runs_again(self):
        def again(result, n, retry=0, repeat=0, limit=None, ran=True, stopping=False):
            u = SimpleNamespace(
                tries=n, repeat=repeat, limit=limit, spec=SimpleNamespace(retry=retry)
            )
            return tries.again(u, result, ran, stopping)

        self.assertFalse(again("fail", 1))
        self.assertTrue(again("fail", 1, retry=1))
        self.assertTrue(again("error", 2, retry=2))
        self.assertFalse(again("fail", 2, retry=1))
        self.assertFalse(again("pass", 1, retry=1))
        self.assertFalse(again("fail", 1, retry=1, stopping=True))
        self.assertFalse(again("error", 1, retry=1, limit="cpu"))  # one that reached a limit
        self.assertTrue(again("pass", 1, repeat=2))
        self.assertTrue(again("error", 1, repeat=2, limit="cpu"))
        self.assertFalse(again("pass", 2, repeat=2))
        self.assertFalse(again("fail", 1, repeat=2, ran=False))
        self.assertFalse(again("fail", 1, repeat=2, stopping=True))

    def test_what_was_not_run_is_said_by_its_reason(self):
        after = [self.plain("n%d" % i, after=["bad"]) for i in range(5)]
        job = self.v.job([self.plain("bad")] + after + [self.plain("out")])
        out = self.v.run(job, {"bad": Plan(2.0, code=3)}, warden=False, exclude=["out"])
        why = {u["name"]: u["why"] for u in out.record["units"]}["n0"]
        self.assertEqual(
            self.last(out, 4),
            [
                "not run: 5 (%s): n0, n1, n2, n3, ..." % why,
                "7 units: 0 pass, 1 fail, 0 error, 0 skip, 5 not run; 2.0 s wall, width 3",
                "result:",
                "FAIL",
            ],
        )

    def test_a_unit_cut_short_after_a_try_that_failed_is_counted_and_said(self):
        # The review of 0.33.0, DV-6: ended in its second try, or before it, the unit's result
        # was `fail` and no count had it, nor did any line name it.
        job = self.v.job([self.plain(n, defaults={"retry": 1}) for n in "ab"])

        def plans():
            return {"a": Plan(10.0, code=1, out=["the reason"]), "b": Plan(1.0)}

        def now(c, w):
            c.at(15.0, lambda: w.say(t="stop", now=True))

        def lose(c, w):
            c.at(15.0, w.lose)

        def lose_between(c, w):  # the second try is offered, and never granted
            w.grant = False
            c.at(0.5, w.go)
            c.at(15.0, w.lose)

        for script, code, n in (
            (now, report.STOPPED, 2),
            (lose, report.NO_WARDEN, 2),
            (lose_between, report.NO_WARDEN, 1),
        ):
            with self.subTest(script=script.__name__):
                out = self.v.run(job, plans(), script=script)
                self.assertEqual(out.code, code, out.said)
                a = out.record["units"][0]
                self.assertEqual((a["result"], a["tries"]), ("fail", n), a)
                self.assertIn("the reason", a["out"])
                counts = out.record["counts"]
                self.assertEqual((counts["pass"], counts["fail"]), (1, 1), counts)
                self.assertEqual(len(out.lines("fail  a  (")), 1, out.said)
                said = out.lines("2 units: 1 pass, 1 fail, 0 error, 0 skip, 0 not run;")
                self.assertEqual(len(said), 1, out.said)

    def test_the_failed_try_s_output_is_kept_when_the_next_is_cut_short(self):
        # A Droverish process's unit begins each try with no output: the line that says it
        # failed is to show what the try that failed printed, and its word.
        u = SimpleNamespace(result="fail", msg="m", at="f:1", out="first", repeat=0, worst=None)
        tries.failed_once(u)
        u.out = "second, cut"
        tries.cut_short(u)
        self.assertEqual((u.result, u.msg, u.at, u.out), ("fail", "m", "f:1", "first"))

    def ended_in_a_swap(self, comes):
        """A job whose one unit ends at 10 s, while Warden is replaced since 9 s, and the link to
        the next that comes at `comes` seconds, or None."""
        from drover.session import Session

        made = []

        leave = Session.leave

        def script(clock, w):
            def left(session):
                leave(session)
                if comes is not None:
                    made.append(Warden(clock))
                    clock.at(comes, lambda: session.run.q.put(("moved", None, made[-1])))

            for name, what in (("leave", left), ("_seek", staticmethod(lambda q, pipe: None))):
                patch = mock.patch.object(Session, name, what)
                patch.start()
                self.addCleanup(patch.stop)
            clock.at(9.0, lambda: w.say(t="moving"))

        job, plans = self.one(10.0)
        out = self.v.run(job, plans, script=script)
        self.assertEqual((out.code, out.record["units"][0]["result"]), (0, "pass"), out.said)
        return out, made

    def test_a_job_that_ends_in_a_swap_says_its_last_done_to_the_next_warden(self):
        # The review of 0.33.0, DV-5: the job left before the next Warden's welcome, and the
        # history had no result for its last unit.
        out, (link,) = self.ended_in_a_swap(12.0)
        self.assertEqual([m["t"] for _, m in link.got], ["hello", "done", "bye"])
        ((at, done),) = link.sent("done")
        self.assertEqual((done["result"], done["wall"]), ("pass", 10.0))
        self.assertAlmostEqual(at, 12.0, delta=0.1)
        self.assertTrue(link.closed)

    def test_a_job_that_ends_in_a_swap_waits_a_few_seconds_at_most(self):
        for comes in (None, 40.0):
            with self.subTest(comes=comes):
                out, _ = self.ended_in_a_swap(comes)
                self.assertAlmostEqual(out.said[-1][0], 15.0, delta=0.1)

    def test_a_pass_on_a_later_try_is_named_flaky(self):
        job = self.v.job([self.plain(n, defaults={"retry": 1}) for n in "ab"])
        plans = {"a": Plan(1.0, code=[1, 0]), "b": Plan(1.0, code=1)}
        out = self.v.run(job, plans, warden=False)
        self.assertEqual([u["flaky"] for u in out.record["units"]], [True, False])
        self.assertEqual(self.last(out, 4)[0], "flaky (passed on a later try): a", out.said)
        self.assertEqual(out.lines("retry "), [])  # said with --verbose alone

    def test_under_repeat_the_worst_try_is_the_result(self):
        # The worst of the tries, the last of those alike, with that try's word and output.
        results = {"w": ["fail", "error", "pass"], "s": ["pass", "skip", "pass"], "p": "pass"}
        job = self.v.job([{"name": "t", "run": [sys.executable]}])
        out = self.v.run(job, {"t": Script(["w", "s", "p"], results=results)}, repeat=3)
        got = {u["name"]: (u["result"], u["flaky"], u["tries"]) for u in out.record["units"]}
        self.assertEqual(
            got,
            {"t/w": ("error", True, 3), "t/s": ("skip", False, 3), "t/p": ("pass", False, 3)},
        )
        self.assertEqual(out.lines("repeat: ")[0][1], "repeat: t/w failed 2 of 3")
        self.assertEqual(len(out.lines("repeat: ")), 1, out.said)


class Progress(Case):
    """`--progress SECONDS`: a line every so many seconds of how far the run is, and of the unit
    that has run longest (spec/running.md section 1; the owner, 2026-12-28, "Yes, build it", at
    PELoader's request: a run alone on a CI runner was silent for half an hour)."""

    LINE = (
        r"^progress: \d+ s; %d of 3 done \(%d pass, %d fail, 0 error, 0 skip\); "
        r"%d/3 lanes; longest running: long \((\d+) s\)$"
    )

    def test_a_line_every_n_seconds_alone_and_under_warden(self):
        for warden in (False, True):
            with self.subTest(warden=warden):
                job = self.v.job(["long", "short", "bad"])
                plans = {"long": Plan(25.0), "short": Plan(4.0), "bad": Plan(12.0, code=1)}
                out = self.v.run(job, plans, warden=warden, progress=10.0)
                self.assertEqual(out.code, 1, out.said)
                said = out.lines("progress: ")
                self.assertEqual(len(said), 2, out.said)  # 10 s and 20 s in; the run ends at 25
                (t1, first), (t2, second) = said
                self.assertAlmostEqual(t2 - t1, 10.0, delta=0.01)
                self.assertRegex(first, self.LINE % (1, 1, 0, 2))
                self.assertRegex(second, self.LINE % (2, 1, 1, 1))
                ages = [int(re.search(r"long \((\d+) s\)", s).group(1)) for _, s in said]
                self.assertEqual(ages[1] - ages[0], 10, said)

    def test_none_without_it(self):
        job, plans = self.one(25.0)
        out = self.v.run(job, plans, warden=False)
        self.assertEqual(out.lines("progress"), [], out.said)


class Desktops(Case):
    """`"desktop": true` (job-file.md section 6i): a lease for each copy, before its units are
    offered, and back as the copy ends."""

    def go(self, plans, slots=(1,), copies=1, budget=3, script=None, version="0.43", **warden):
        processes = [
            dict(
                {"name": name, "desktop": True, "run": [sys.executable, "-c", "pass"]},
                **({"copies": copies} if isinstance(plan, Script) else {"plain": True}),
            )
            for name, plan in plans.items()
        ]

        def begin(clock, link):
            link.slots = list(slots)
            if script:
                script(clock, link)

        welcome = {"leases": True} if version == "0.43" else {}
        welcome = warden.pop("welcome", welcome)
        return self.v.run(
            self.v.job(processes, version=version),
            plans,
            warden=dict(warden, budget=budget, welcome=welcome),
            script=begin,
        )

    def results(self, out):
        return {u["name"]: u["result"] for u in out.record["units"]}

    @unittest.skipUnless(sys.platform == "win32", "a desktop is a thing of Windows'")
    def test_a_unit_is_offered_once_its_process_has_a_desktop(self):
        out = self.go({"a": Plan(5.0), "b": Plan(1.0)})
        self.assertEqual(out.code, 0, out.said)
        offers = [(t, u["unit"]) for t, m in out.warden.sent("offer") for u in m["units"]]
        self.assertEqual([name for _, name in offers], ["a", "b"])
        self.assertGreaterEqual(offers[1][0], 5.0)  # there is one slot, and `a` had it
        self.assertEqual([c.desktop for c in out.launcher.copies], ["d1", "d1"])
        self.assertEqual(out.warden.slots, [1])  # given back
        self.assertEqual(out.warden.sent("lease")[0][1]["tag"], "t:a/a")

    @unittest.skipUnless(sys.platform == "win32", "a desktop is a thing of Windows'")
    def test_each_copy_has_its_own_and_one_that_takes_another_s_place_a_new_lease(self):
        script = Script(["u%d" % n for n in range(6)], secs=2.0, exits_after=2)
        out = self.go({"p": script}, slots=(1, 2), copies=2)
        self.assertEqual(out.code, 0, out.said)
        copies = out.launcher.copies
        self.assertGreater(len(copies), 2)
        self.assertEqual({c.desktop for c in copies}, {"d1", "d2"})
        self.assertEqual(sorted(out.warden.slots), [1, 2])
        self.assertEqual(out.warden.leased, {})

    @unittest.skipUnless(sys.platform == "win32", "a desktop is a thing of Windows'")
    def test_no_more_are_asked_for_than_could_run(self):
        # None gets a lane: two have a desktop and wait, and the other four ask for none.
        def stop(clock, link):
            clock.at(5.0, lambda: link.say(t="stop"))

        plans = {"p%d" % n: Plan(1.0) for n in range(6)}
        out = self.go(plans, slots=range(1, 9), budget=2, grant=False, script=stop)
        self.assertEqual(out.code, 5, out.said)
        self.assertEqual(len(out.warden.sent("lease")), 2)
        self.assertEqual(out.warden.leased, {})

    @unittest.skipUnless(sys.platform == "win32", "a desktop is a thing of Windows'")
    def test_one_that_cannot_be_had_is_an_error_of_the_process(self):
        def none(code):
            def script(clock, link):
                link.on_lease = lambda m: link.say(t="no", k=m["k"], code=code, why="no such luck")

            return script

        for plans, name in (({"a": Plan(1.0)}, "a"), ({"p": Script(["u"])}, None)):
            for code, asked in (("desktop", 1), ("broker", 2)):  # it may have been lost: once more
                with self.subTest(name=name, code=code):
                    out = self.go(plans, script=none(code))
                    self.assertNotEqual(out.code, 0)
                    self.assertEqual(out.launcher.copies, [])
                    self.assertEqual(len(out.warden.sent("lease")), asked)
                    self.assertIn("has no desktop: no such luck", "\n".join(map(str, out.said)))

    @unittest.skipUnless(sys.platform == "win32", "a desktop is a thing of Windows'")
    def test_an_older_warden_gives_none_and_an_older_file_asks_for_none(self):
        out = self.go({"a": Plan(1.0)}, welcome={})
        self.assertEqual(self.results(out), {"a": "error"})
        self.assertEqual(out.warden.sent("lease"), [])
        self.assertIn("a release before 0.43", "\n".join(map(str, out.said)))
        out = self.go({"a": Plan(1.0)}, version="0.42")
        self.assertEqual(self.results(out), {"a": "pass"})
        self.assertEqual((out.warden.sent("lease"), out.launcher.copies[0].lease), ([], None))
        self.assertIn("`desktop` is not acted on", out.record["warnings"][0])

    @unittest.skipUnless(sys.platform == "win32", "a desktop is a thing of Windows'")
    def test_one_that_is_had_and_not_used_goes_back(self):
        # `a` has its desktop and waits for a lane as the job is stopped.
        def stop(clock, link):
            clock.at(5.0, lambda: link.say(t="stop"))

        out = self.go({"a": Plan(1.0)}, grant=False, script=stop)
        self.assertEqual(out.code, 5, out.said)
        self.assertEqual(out.launcher.copies, [])
        self.assertEqual((out.warden.slots, out.warden.leased), ([1], {}))

    @unittest.skipUnless(sys.platform == "win32", "a desktop is a thing of Windows'")
    def test_a_broker_that_goes_is_warned_of_and_the_copy_goes_on(self):
        def lose(clock, link):
            clock.at(2.0, lambda: link.say(t="unleased", lease=next(iter(link.leased))))

        out = self.go({"a": Plan(5.0)}, script=lose)
        self.assertEqual(self.results(out), {"a": "pass"})
        self.assertIn("the lease of d1", out.record["warnings"][0])
        self.assertEqual(out.warden.sent("release"), [])


class Port(Case):
    """What a module of Drover's reaches of another is public, and every attribute of a unit, a
    process and a copy is made with it (the review of 0.29.0, SW-4 and SW-8)."""

    def test_no_module_reaches_a_private_name_of_another_s(self):
        folder = os.path.dirname(running.__file__)
        found, seen = [], 0
        for name in sorted(n for n in os.listdir(folder) if n.endswith(".py")):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            private = [
                n
                for n in ast.walk(tree)
                if isinstance(n, ast.Attribute) and re.match("_[a-z]", n.attr)
            ]
            seen += len(private)
            # A module's own: what it names on `self`, or defines.
            own = {
                n.attr
                for n in private
                if isinstance(n.value, ast.Name) and n.value.id in ("self", "cls")
            } | {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
            for node in private:
                of = node.value.id if isinstance(node.value, ast.Name) else None
                if of in ("self", "cls", "os"):  # (`os._exit`)
                    continue
                if node.attr not in own or of in ("r", "run", "runner", "policy"):
                    found.append("%s:%d: %s" % (name, node.lineno, ast.unparse(node)))
        self.assertEqual(found, [])
        self.assertGreater(seen, 100)

    def test_no_attribute_is_put_on_a_unit_a_process_or_a_copy_later(self):
        def names(x):
            return set(vars(x))

        plain = {"plain": True, "run": [sys.executable, "-c", "pass"]}
        job = self.v.job(
            [
                dict(plain, name="a", defaults={"retry": 1}),
                {"name": "p", "after": ["a"], "run": [sys.executable, "-c", "pass"]},
            ]
        )
        plans = {"a": Plan(1.0, code=[1, 0]), "p": Script(["x", "y"], results={"x": "fail"})}
        for kw in ({}, {"warden": False}, {"only": ["p/x"]}, {"repeat": 2}):
            with self.subTest(**kw):
                r = self.v.run(job, dict(plans), **kw).runner
                proc = r.by_name["p"]
                fresh = running.Proc(proc.spec)
                self.assertEqual(set().union(*map(names, r.procs)), names(fresh))
                units = list(r.units.values()) + [r.by_name["a"].unit]
                self.assertEqual(len(units), 3)
                like = running.Unit("k", units[0].spec, fresh)
                self.assertEqual(set().union(*map(names, units)), names(like))
                real = names(RealCopy(proc, 1))
                self.assertEqual(real, set().union(*map(names, r.launcher.copies)) & real)
                virtual = names(self.v.launcher.copies[-1]) - real
                self.assertEqual(
                    virtual - {"clock", "q", "plan", "stdin_closed", "over_at", "planned"},
                    {"rate", "spent", "spent_at", "script", "named", "quitting", "got"},
                )


class CpuCase(Case):
    def proc(self, name, plain=True, **kw):
        return dict({"name": name, "plain": plain, "run": [sys.executable, "-c", "pass"]}, **kw)

    def go(self, procs, plans, warden=False, script=None, width=3, **header):
        header.setdefault("version", SPEC)
        job = self.v.job(procs, **header)
        out = self.v.run(job, plans, warden=warden, script=script, width=width)
        out.units = {u["name"]: u for u in out.record["units"]}
        # Every meter is closed at the end, and none is left on its copy.
        self.assertFalse([c for c in out.launcher.copies if c.meter is not None])
        return out


class CpuTime(CpuCase):
    """What Drover decides by CPU time: a unit's limit and the job's, what a unit is said to have
    used, and what is warned of where it cannot be known (the review of 0.29.0, the factoring
    plan's step 4). That the time is measured right is for test_drover.py and test_posix.py."""

    def test_a_plain_process_is_ended_at_its_limit_with_no_second_try(self):
        limit = {"cpu": 2, "retry": 1}
        out = self.go(
            [self.proc("a", defaults=limit), self.proc("idle", defaults=limit)],
            {"a": Plan(60.0, cpu=1.0), "idle": Plan(5.0, cpu=0.0)},
        )
        a = out.units["a"]
        self.assertEqual((out.code, a["result"], a["tries"]), (1, "error", 1), out.said)
        self.assertEqual(a["msg"], "it reached its CPU limit of 2 s and was ended")
        self.assertGreater(a["cpu"], 2.0)
        self.assertLess(a["cpu"], 2.11)  # looked at every 0.05 s near its limit
        self.assertEqual((out.units["idle"]["result"], out.units["idle"]["cpu"]), ("pass", 0.0))
        self.assertAlmostEqual(out.record["cpu"], a["cpu"], places=3)
        self.assertEqual(out.record["warnings"], [])

    def test_a_unit_that_ends_over_its_limit_between_two_looks_is_an_error(self):
        out = self.go([self.proc("a", defaults={"cpu": 2})], {"a": Plan(0.03, cpu=100.0)})
        a = out.units["a"]
        self.assertEqual((out.code, a["result"], a["cpu"]), (1, "error", 3.0), out.said)
        self.assertEqual(a["msg"], "it used 3.000 s of CPU time, over its CPU limit of 2 s")

    FAR = (
        "%s: used far more processors than its lanes: %.1f s of CPU time in %.1f s, on %s lane(s); "
        "it is to claim what it uses (`%s`), or to use less"
    )

    def test_a_unit_far_beyond_its_lanes_is_warned_of(self):
        # The owner, 2027-01-01: a tool of one lane had used nine processors, and nothing said so.
        for warden in (True, False):
            with self.subTest(warden=warden):
                out = self.go([self.proc("a")], {"a": Plan(10.0, cpu=3.0)}, warden=warden)
                self.assertEqual((out.code, out.units["a"]["cpu"]), (0, 30.0), out.said)
                self.assertEqual(
                    out.record["warnings"], [self.FAR % ("a", 30.0, 10.0, "1", "width")]
                )

    def test_one_a_little_beyond_or_short_or_as_wide_as_it_says_is_not(self):
        out = self.go(
            [self.proc("a"), self.proc("b"), self.proc("c", width=[2, 2])],
            {"a": Plan(10.0, cpu=1.4), "b": Plan(1.0, cpu=4.0), "c": Plan(10.0, cpu=2.5)},
            width=4,
        )
        self.assertEqual((out.code, out.record["warnings"]), (0, []), out.said)

    def test_of_a_process_s_units_the_worst_is_named_once(self):
        units = [{"name": "a"}, {"name": "b"}, {"name": "c"}]
        script = Script(units, secs=10.0, cpu={"a": 2.0, "b": 4.0, "c": 1.0})
        out = self.go([self.proc("p", plain=False)], {"p": script})
        said = self.FAR % ("process p: 2 unit(s), the most p/b", 40.0, 10.0, "1", "w")
        self.assertEqual((out.code, out.record["warnings"]), (0, [said]), out.said)

    def test_the_lanes_a_build_is_lent_count_for_as_long_as_it_has_them(self):
        now = [10.0]
        build = Follower(1, 8)
        build.timed(lambda: now[0], 10.0)
        for at, out in ((12.0, 3), (16.0, 1), (20.0, 0)):
            now[0] = at
            build.out = out
        now[0] = 30.0
        self.assertEqual(build.count(), 3 * 4.0 + 1 * 4.0)

    def test_past_both_its_limits_at_one_look_it_is_the_wall_limit(self):
        out = self.go(
            [self.proc("a", defaults={"cpu": 2, "wall": 2})],
            {"a": Plan(60.0, cpu=1.0)},
            script=lambda clock, warden: clock.at(1.0, lambda: clock.step(5.0)),
        )
        a = out.units["a"]
        self.assertEqual(a["msg"], "it reached its wall limit of 2 s and was ended")
        self.assertEqual(a["cpu"], 6.0)

    def test_a_limit_is_a_try_s_and_the_record_has_every_try(self):
        out = self.go(
            [self.proc("a", defaults={"cpu": 2, "retry": 1})],
            {"a": Plan(1.5, code=[1, 0], cpu=1.0)},
            warden=True,
        )
        a = out.units["a"]
        self.assertEqual((out.code, a["result"], a["tries"], a["cpu"]), (0, "pass", 2, 3.0))
        said = [m.get("cpu") for _, m in out.warden.sent("done")]
        self.assertEqual(said, [1.5, 1.5], out.warden.got)

    def test_the_peaks_of_a_plain_process_s_memory_are_the_largest_of_its_tries(self):
        # The owner, 2027-01-01, "Build it": of a listed unit they are not known, since its
        # process's are of every unit it ran.
        out = self.go(
            [
                self.proc("a", defaults={"retry": 2}),
                self.proc("b"),
                self.proc("p", plain=False),
            ],
            {
                "a": Plan(1.0, code=[1, 1, 0], cpu=1.0, peaks=[(50, 60), None, (40, 90)]),
                "b": Plan(1.0, cpu=1.0),
                "p": Script(["u"], cpu=1.0),
            },
        )
        self.assertEqual((out.code, out.units["a"]["tries"]), (0, 3), out.said)
        got = {k: (u["peak_process"], u["peak_tree"]) for k, u in out.units.items()}
        self.assertEqual(got, {"a": (50, 90), "b": (None, None), "p/u": (None, None)})

    def test_warden_is_told_what_the_units_that_run_have_used(self):
        # The owner, 2026-12-30: `status` gave no CPU time for a job of one long unit.
        units = [{"name": "b"}, {"name": "c"}]
        script = Script(units, secs=7.0, cpu=0.5)
        out = self.go(
            [self.proc("a"), self.proc("p", plain=False)],
            {"a": Plan(12.0, cpu=1.0), "p": script},
            warden=True,
        )
        self.assertEqual(out.code, 0, out.said)
        of = {k: u for _, m in out.warden.sent("offer") for k, u in self.offered(m)}
        said = [{of[k]: secs for k, secs in m.get("cpu") or ()} for _, m in out.warden.sent("ping")]
        # At 5 and 10 s: `c` came after `b` in one copy, and its time is its own.
        self.assertEqual(said, [{"a": 5.0, "p/b": 2.5}, {"a": 10.0, "p/c": 1.5}])

    @staticmethod
    def offered(m):
        return [(u["k"], u["unit"]) for u in m["units"] if "unit" in u]

    def test_a_listed_unit_s_time_is_its_own_and_not_its_copy_s(self):
        units = [{"name": "a", "cpu": 2}, {"name": "b", "cpu": 2}, {"name": "c", "cpu": 2}]
        secs = {"a": 1.0, "b": 1.5, "c": 60.0}
        out = self.go([self.proc("p", plain=False)], {"p": Script(units, secs=secs, cpu=1.0)})
        self.assertEqual(out.launcher.started, [(0.0, "p")])
        got = {n: (u["result"], u["cpu"]) for n, u in out.units.items()}
        self.assertEqual((got["p/a"], got["p/b"]), (("pass", 1.0), ("pass", 1.5)))
        self.assertEqual(got["p/c"][0], "error")
        self.assertLess(got["p/c"][1], 2.11)

    def test_of_several_at_once_it_is_what_the_process_reports(self):
        # `b` runs in the copy that is ended for `a`: it is run again, and the time of its void
        # try is not its own.
        units = [{"name": "a", "cpu": 2}, {"name": "b", "cpu": 2}]
        script = Script(
            units, secs={"a": 60.0, "b": 3.0}, slots=2, cpu={"a": 1.0, "b": 0.5}, reports=0.5
        )
        out = self.go([self.proc("p", plain=False)], {"p": script})
        a, b = out.units["p/a"], out.units["p/b"]
        self.assertEqual(a["msg"], "it reached its CPU limit of 2 s and was ended", out.said)
        self.assertEqual((a["result"], a["cpu"]), ("error", 2.5))
        self.assertEqual((b["result"], b["tries"], b["cpu"]), ("pass", 1, 1.5))
        self.assertEqual(out.record["warnings"], [])

    def test_several_at_once_unreported_have_no_limit_and_that_is_said_once(self):
        units = [{"name": "a", "cpu": 2}, {"name": "b", "cpu": 2}]
        script = Script(units, secs=5.0, slots=2, cpu=1.0, v="0.3")
        out = self.go([self.proc("p", plain=False)], {"p": script}, version="0.3")
        self.assertEqual(out.code, 0, out.said)
        self.assertEqual([u["cpu"] for u in out.units.values()], [None, None])
        self.assertEqual(
            out.record["warnings"],
            [
                "process p: `cpu` limits of its units are not enforced: it runs several units at "
                "once and does not report their CPU time as they run; a process that speaks "
                "version 0.4 does"
            ],
        )

    def test_the_job_s_limit_is_over_every_copy(self):
        out = self.go(
            [self.proc("a"), self.proc("b")],
            {"a": Plan(60.0, cpu=1.0), "b": Plan(0.5, cpu=1.0)},
            limits={"cpu": 2},
        )
        self.assertEqual(
            (out.code, out.record["stopped"]), (2, "the job reached its CPU limit of 2 s")
        )
        self.assertGreater(out.record["cpu"], 2.0)
        self.assertLess(out.record["cpu"], 2.11)

    def test_a_job_that_ends_over_its_limit_between_two_looks_is_stopped(self):
        # The loop looks once more after a unit's end, as a rule: here it never looks.
        with mock.patch.object(running.Runner, "_limits", lambda runner: None):
            out = self.go([self.proc("a")], {"a": Plan(0.03, cpu=100.0)}, limits={"cpu": 2})
        self.assertEqual(
            (out.code, out.record["stopped"]),
            (2, "the job used 3.000 s of CPU time, over its CPU limit of 2 s"),
        )
        self.assertEqual(out.units["a"]["result"], "pass")

    def test_a_limit_with_no_meter_is_said_once_and_not_kept(self):
        out = self.go(
            [self.proc("a", defaults={"cpu": 2, "retry": 1})], {"a": Plan(5.0, code=[1, 0])}
        )
        self.assertEqual((out.code, out.units["a"]["cpu"], out.record["cpu"]), (0, None, None))
        self.assertEqual(
            out.record["warnings"],
            [
                "process a: `cpu` limits of its units are not enforced: its CPU time could not be "
                "measured"
            ],
        )

    def test_a_process_with_no_meter_is_said_once_to_be_outside_the_job_s_limit(self):
        # It was left out without a word, where one inside WSL was warned of (2026-12-28).
        out = self.go(
            [self.proc("a", defaults={"retry": 1}), self.proc("b")],
            {"a": Plan(5.0, code=[1, 0]), "b": Plan(1.0, cpu=1.0)},
            limits={"cpu": 2},
        )
        self.assertEqual((out.code, out.record["cpu"]), (0, 1.0), out.said)
        self.assertEqual(
            out.record["warnings"],
            ["`limits.cpu` does not count process a: CPU time could not be measured"],
        )


@unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
class CpuTimeInsideWsl(CpuCase):
    """The same where the time is read inside WSL, by a shell that answers later (wslcpu.py)."""

    NOT_KEPT = (
        "process %s: `cpu` limits of its units are not enforced: CPU time could not be measured "
        "inside WSL"
    )
    NOT_COUNTED = (
        "`limits.cpu` does not count process %s: CPU time could not be measured inside WSL"
    )

    def proc(self, name, plain=True, **kw):
        return super().proc(name, plain, host="wsl", **kw)

    def slow(self, delay=0.3):
        """The shell answers `delay` seconds after it is asked; None: not at all."""

        def script(clock, warden):
            self.v.launcher.reader.delay = delay

        return script

    def test_a_unit_is_ended_at_its_limit_by_answers_that_come_late(self):
        out = self.go(
            [self.proc("a", defaults={"cpu": 2})], {"a": Plan(60.0, cpu=1.0)}, script=self.slow()
        )
        a = out.units["a"]
        self.assertEqual((out.code, a["result"]), (1, "error"), out.said)
        self.assertEqual(a["msg"], "it reached its CPU limit of 2 s and was ended")
        self.assertGreater(a["cpu"], 2.0)
        self.assertLess(a["cpu"], 2.5)

    def test_a_mask_of_drover_s_does_not_put_off_the_next_look(self):
        # The review of 0.33.0, DV-8: with a mask of 2 of 16 processors the limit was looked at
        # after 4 s, when a unit on all 16, which the mask does not hold, had used 64.
        with mock.patch.multiple(lanebase, PROCESSORS=2, MACHINE=16):
            out = self.go([self.proc("a", defaults={"cpu": 8})], {"a": Plan(60.0, cpu=16.0)})
        a = out.units["a"]
        self.assertEqual((out.code, a["result"]), (1, "error"), out.said)
        self.assertEqual(a["msg"], "it reached its CPU limit of 8 s and was ended")
        self.assertLess(a["cpu"], 10.0)

    def test_a_unit_s_end_waits_for_the_time_it_used(self):
        plans = {True: Plan(0.03, cpu=100.0), False: Script(["u"], secs=0.03, cpu=100.0)}
        for plain, plan in plans.items():
            with self.subTest(plain=plain):
                out = self.go(
                    [self.proc("a", plain, defaults={"cpu": 2})], {"a": plan}, script=self.slow()
                )
                u = out.units["a" if plain else "a/u"]
                self.assertEqual((out.code, u["result"], u["cpu"]), (1, "error", 3.0), out.said)
                # Its `done`, or its exit, is taken in only after the look that the answer wakes.
                self.assertEqual(u["msg"], "it reached its CPU limit of 2 s and was ended")

    def test_an_answer_that_does_not_come_is_given_up(self):
        out = self.go([self.proc("a")], {"a": Plan(1.0, cpu=1.0)}, script=self.slow(None))
        self.assertEqual((out.code, out.units["a"]["cpu"]), (0, None), out.said)
        self.assertEqual(out.launcher.reader.asks, [1.0])
        self.assertAlmostEqual(out.said[-1][0], 1.0 + 5.0, delta=0.01)  # wslcpu.FIRST_WAIT

    def test_warden_is_told_no_time_of_a_unit_that_runs_there(self):
        # With no limit nothing is read before the end, and an old one would mislead.
        out = self.go([self.proc("a")], {"a": Plan(6.0, cpu=1.0)}, warden=True)
        self.assertEqual(out.code, 0, out.said)
        self.assertEqual([m.get("cpu") for _, m in out.warden.sent("ping")], [None])
        self.assertEqual([m["cpu"] for _, m in out.warden.sent("done")], [6.0])

    def test_with_no_limit_it_is_read_at_the_end_alone(self):
        out = self.go([self.proc("a")], {"a": Plan(5.0, cpu=1.0)}, script=self.slow())
        self.assertEqual((out.code, out.units["a"]["cpu"], out.record["cpu"]), (0, 5.0, 5.0))
        self.assertEqual(out.launcher.reader.asks, [5.0])

    def test_the_job_s_limit_counts_it(self):
        out = self.go(
            [self.proc("a"), CpuCase.proc(self, "b")],
            {"a": Plan(60.0, cpu=1.0), "b": Plan(60.0, cpu=1.0)},
            script=self.slow(),
            limits={"cpu": 2},
        )
        self.assertEqual(
            (out.code, out.record["stopped"]), (2, "the job reached its CPU limit of 2 s")
        )
        self.assertLess(out.record["cpu"], 3.0)

    def test_a_shell_that_ends_leaves_the_unit_unlimited_and_says_so(self):
        def script(clock, warden):
            clock.at(1.0, self.v.launcher.reader.end)

        out = self.go(
            [self.proc("a", defaults={"cpu": 2})],
            {"a": Plan(5.0, cpu=1.0)},
            script=script,
            limits={"cpu": 2},
        )
        self.assertEqual((out.code, out.units["a"]["result"]), (0, "pass"), out.said)
        self.assertEqual(out.units["a"]["cpu"], None)
        self.assertEqual(out.record["warnings"], [self.NOT_KEPT % "a", self.NOT_COUNTED % "a"])

    def test_a_copy_with_no_cgroup_has_no_limit_and_its_why_is_said(self):
        why = "/sys/fs/cgroup is read-only"
        plans = {
            True: Plan(5.0, cpu=1.0, no_group=why),
            False: Script(["u"], secs=5.0, slots=2, cpu=1.0, reports=0.5, no_group=why),
        }
        for plain, plan in plans.items():
            with self.subTest(plain=plain):
                out = self.go(
                    [self.proc("a", plain, defaults={"cpu": 2})], {"a": plan}, limits={"cpu": 2}
                )
                self.assertEqual(out.code, 0, out.said)
                self.assertEqual(
                    sorted(out.record["warnings"]),
                    sorted(
                        [
                            self.NOT_COUNTED % "a" + ": " + why,
                            self.NOT_KEPT % "a" + ", where it has no cgroup: " + why,
                        ]
                    ),
                )


if __name__ == "__main__":
    unittest.main()
