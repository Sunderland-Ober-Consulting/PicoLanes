"""The reviewers' scenarios, run.

Each test is a scenario from one of the reviews of the design (A, R and T: the reviews of drafts
5 and 6, in git history), with the figures those reviews quote, and says in its name which. What
a test asserts is what the design promises for that scenario.

    python -m unittest test_scenarios        (from this folder)
"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dispatch import Hold, Settings, Warden
from world import Job, Unit, World


def units(prefix, n, dur, **kw):
    return [Unit("%s%d" % (prefix, i), dur, **kw) for i in range(n)]


def tiny(n=4000):
    """A vitest run as units: files with a median of 0.05 s. They do not end in step."""
    rnd = random.Random(7)
    return Job("tiny", units=[Unit("f%d" % i, 0.02 + 0.06 * rnd.random()) for i in range(n)])


LONG = [("long0", 4800), ("long1", 451), ("long2", 325), ("long3", 271), ("long4", 271)]


class Scenarios(unittest.TestCase):
    def run_world(self, jobs, until=3600, **kw):
        w = World(jobs=jobs, **kw).run(until=until)
        # Whatever else happens: never more than the budget and the overdraft.
        self.assertLessEqual(w.max_used, w.s.budget + w.s.overdraft)
        return w

    # ------------------------------------------------------------ a barrage of short jobs

    def test_short_jobs_that_keep_coming_do_not_shut_a_long_one_out(self):
        """Every 8 s a job of 100 lane-seconds, which alone is more than the machine can do. The
        order "least", the default of releases 0.38.0 to 0.41.0, gave the long one nothing (the
        owner, 2027-01-01; topics/long-jobs.md section 6)."""

        def lanes(**kw):
            short = [Job("s%d" % i, at=1 + 8 * i, units=units("u", 20, 5.0)) for i in range(50)]
            long = Job("long", units=units("l", 800, 10.0), room=24)
            w = self.run_world([long] + short, until=400, settings=Settings(budget=12, **kw))
            return [w.mean_lanes("long", t, t + 68) for t in range(60, 400, 68)]

        self.assertGreater(min(lanes()), 0.9)  # a lane at every time
        self.assertEqual(lanes(order="least")[:2], [0, 0])

    def test_nor_do_jobs_of_one_unit_with_no_boost(self):
        """More of them than lanes, 2.6 a second where 2.4 end. With the boost of 30 that Warden had
        up to release 0.41.0 each was served first for all of its run; and with none, until jobs
        went by how long they have waited, for never having had a lane."""

        def lanes(**kw):
            short = [Job("s%d" % i, at=1 + i / 2.6, units=units("u", 1, 5.0)) for i in range(500)]
            long = Job("long", units=units("l", 400, 10.0), room=24)
            w = self.run_world([long] + short, until=180, settings=Settings(budget=12, **kw))
            return [w.mean_lanes("long", t, t + 40) for t in (60, 100, 140)]

        self.assertGreater(min(lanes()), 0.2)
        self.assertEqual(max(lanes(boost=30.0)), 0)

    # ------------------------------------------------------------ priority `timing`

    def test_work_of_priority_timing_has_so_many_lanes_over_every_job(self):
        """Three jobs of it and one of other work, with three lanes for the first kind: never
        more than three at once, and the rest of the lanes are the other job's, not lost."""
        w = self.run_world(
            [Job(n, units=units(n, 8, 2.0, timing=True)) for n in ("a", "b", "c")]
            + [Job("other", units=units("o", 200, 1.0))],
            until=12,
            settings=Settings(timing=3),
        )
        for t in (1, 3.5, 6.5, 9.5):
            at = w.lanes_at(t)
            self.assertEqual(sum(at.get(n, 0) for n in "abc"), 3, (t, at))
            self.assertEqual(at.get("other", 0), 9, (t, at))
        # And the jobs share them: none is kept out by the other two.
        for n in "abc":
            self.assertGreater(w.mean_lanes(n, 0, 12), 0.6)

    def test_work_behind_a_unit_that_waits_for_a_timing_lane_goes_on(self):
        """One job lists its timing units first. Those that wait hold up nothing behind them."""
        mixed = Job("m", units=units("t", 30, 4.0, timing=True) + units("u", 40, 1.0))
        w = self.run_world([mixed], until=6, settings=Settings(timing=2))
        self.assertEqual(w.lanes_at(1)["m"], 12)

    def test_a_backstop_is_not_among_the_timing_lanes(self):
        d = Warden(Settings(budget=12, timing=2))
        for j in "abc":
            d.hello(j, 0)
            d.offer(j, 0, 1, w=4, backstop=3, timing=True)
        self.assertEqual([m[1] for m in d.dispatch(0)], ["a", "b"])
        self.assertEqual((d.used, d.timing_used), (8, 2))
        d.done("a", 1, 5)
        self.assertEqual([m[1] for m in d.dispatch(5)], ["c"])

    # ------------------------------------------------------------ sharing

    def test_two_jobs_of_small_units_split_evenly(self):
        w = self.run_world(
            [Job("a", units=units("a", 300, 0.3)), Job("b", at=2, units=units("b", 300, 0.3))]
        )
        self.assertEqual(w.mean_lanes("a", 0.5, 2), 12)
        self.assertAlmostEqual(w.mean_lanes("a", 3, 6), 6, delta=0.3)
        self.assertAlmostEqual(w.mean_lanes("b", 3, 6), 6, delta=0.3)

    def test_A3_a_newcomer_with_long_units_does_not_take_the_machine(self):
        for expect in ("dur", None):
            video = Job(
                "video", at=5, units=[Unit("c%d" % i, 60 + i, expect=expect) for i in range(27)]
            )
            w = self.run_world([tiny(20000), video], until=40)
            # The reviewer had video at 12 of 12 within 0.1 s and tiny at none for a minute.
            self.assertLessEqual(max(w.lanes_at(t).get("video", 0) for t in (5.5, 8, 20, 39)), 6)
            self.assertGreaterEqual(w.mean_lanes("tiny", 6, 39), 5.9)

    def test_T11_a_small_job_gets_an_overdraft_lane_by_the_clock(self):
        long = Job("long", units=units("l", 12, 300))
        w = self.run_world([long, Job("test", at=10, units=[Unit("t", 3)])], until=60)
        # Nothing ends, arrives or changes; the lane is owed 5 s after the test asked.
        self.assertAlmostEqual(w.started("test", "t"), 15, delta=0.5)
        self.assertEqual(w.max_used, 13)

    def test_T5_a_batch_beside_one_serial_job_uses_the_other_eleven_lanes(self):
        chain = [Unit("afd%d" % i, 16, needs=["afd"], sensitive=True) for i in range(26)]
        batch = Job("batch", units=chain[:2] + units("ca", 60, 80) + chain[2:])
        serial = Job("serial", units=[Unit("fixpoint", 4800)])
        w = self.run_world([serial, batch], resources={"afd": 1}, until=400)
        # By the letter of draft 6 the batch was held to 6 lanes with 5 idle for 420 s.
        self.assertGreaterEqual(w.mean_lanes("batch", 5, 395), 10.9)

    def test_T5_two_jobs_share_what_serial_jobs_leave(self):
        serial = [Job("s%d" % i, units=[Unit("u", 4800)]) for i in range(4)]
        random.seed(5)
        build = Job("build", build=[[1.5 + random.random() for _ in range(600)]])
        tests = Job("tests", at=10, units=units("t", 3000, 0.3))
        w = self.run_world(serial + [build, tests], until=80)
        self.assertEqual(w.mean_lanes("build", 2, 9), 8)
        # Eight lanes are left by the four serial jobs: four each, not two and six.
        self.assertAlmostEqual(w.mean_lanes("build", 20, 75), 4, delta=0.4)
        self.assertAlmostEqual(w.mean_lanes("tests", 20, 75), 4, delta=0.4)

    # ------------------------------------------------------------ named resources

    def test_R1_units_that_share_a_resource_do_not_pass_ahead(self):
        batch = Job("batch", units=units("ca", 48, 270, needs=[("petest-apart", "shared")]))
        w = self.run_world(
            [tiny(30000), batch, Job("target", at=20, units=[Unit("s", 3)])],
            resources={"petest-apart": 1},
            until=60,
        )
        # The reviewer had the batch at 12 lanes within a second and tiny at none.
        self.assertLessEqual(w.lanes_at(10).get("batch", 0), 6)
        self.assertGreaterEqual(w.mean_lanes("tiny", 1, 19), 5.9)
        self.assertLess(w.started("target", "s"), 20.5)

    def locks_batch(self):
        """The part of a paper job file, of a project of long Python units under WSL, that the
        reviews turn on: ten units that need `afd` and `petest-apart` shared, more that need `afd`
        alone, more that need `petest-apart` shared alone, and `petest`, which wants
        `petest-apart` to itself."""
        both = [
            Unit("ws%d" % i, d, needs=["afd", ("petest-apart", "shared")])
            for i, d in enumerate([25, 10, 12, 44, 1] * 2)
        ]
        afd = [Unit("afd%d" % i, 16, needs=["afd"]) for i in range(16)]
        ca = units("ca", 30, 40, needs=[("petest-apart", "shared")])
        petest = Unit("petest", 451, needs=["petest-apart"])
        return Job("batch", units=afd[:1] + both + ca[:8] + [petest] + afd[1:] + ca[8:])

    def test_R2_T7_stops_do_not_block_each_other(self):
        w = self.run_world([self.locks_batch()], resources={"afd": 1, "petest-apart": 1})
        # The reviewers had the batch end on its wait limit with no test at fault.
        self.assertIsNotNone(w.ended("batch"))
        # Everything but `petest` is 1,630 lane-seconds; petest runs apart for 451 s.
        self.assertLess(w.ended("batch"), 1100)
        ws = [w.ended("batch", "ws%d" % i) for i in range(10)]
        self.assertTrue(all(ws))

    def test_T7_another_job_waits_for_one_holder_of_afd_not_for_a_chain(self):
        target = Job("target", at=40, units=[Unit("s", 22, needs=["afd"])])
        w = self.run_world([self.locks_batch(), target], resources={"afd": 1, "petest-apart": 1})
        # The reviewer had it wait 184 s behind one job's chain of stops.
        self.assertLess(w.started("target", "s"), 40 + 44 + 1)

    def test_R2_two_units_that_each_stop_what_the_other_needs(self):
        # x was last granted r2 and y was last granted r1, so each is ahead of the other in one
        # turn. Then each offers a unit that needs both, while a third job holds both for 15 s:
        # after 10 s each unit stops both resources. The older stop has to win.
        x = Job("x", units=[Unit("x0", 1, needs=["r2"]), Unit("x1", 5, needs=["r1", "r2"])], room=1)
        y = Job("y", units=[Unit("y0", 1, needs=["r1"]), Unit("y1", 5, needs=["r1", "r2"])], room=1)
        h = Job("h", at=0.5, units=[Unit("h0", 15, needs=["r1", "r2"])])
        w = self.run_world([x, y, h], resources={"r1": 1, "r2": 1}, until=300)
        self.assertIsNotNone(w.ended("x"))
        self.assertIsNotNone(w.ended("y"))
        self.assertLess(max(w.ended("x"), w.ended("y")), 0.5 + 15 + 5 + 5 + 2)

    def test_a_stop_is_lifted_while_another_need_is_held_for_a_job_s_whole_run(self):
        # h holds `petest` for its run of 300 s. a's unit needs `afd` and `petest`, so it cannot
        # start before h is over; after 10 s it would stop `afd`. b is behind a in afd's turn
        # once it has had it, and its ten units of 8 s need `afd` alone. The stop cannot help
        # soon, so it is lifted (owner, 2026-12-04): b is not shut out of an idle `afd`.
        h = Job("h", holds=["petest"], units=[Unit("h0", 300)])
        a = Job("a", at=1, units=[Unit("a0", 5, needs=["afd", "petest"])])
        b = Job("b", at=2, units=units("b", 10, 8, needs=["afd"]))
        w = self.run_world([h, a, b], resources={"afd": 1, "petest": 1}, until=600)
        self.assertLess(w.ended("b"), 2 + 10 * 8 + 5)
        # And a's unit runs when h has gone, not before.
        self.assertGreaterEqual(w.started("a", "a0"), 300)
        self.assertLess(w.started("a", "a0"), 302)

    # ------------------------------------------------------------ wide units and tools

    def wide(self, name, at=0):
        return Job(name, at=at, units=[Unit("lifecycle", 49, w=10)] + units("t", 171, 1.1))

    def test_A1_two_wide_units_do_not_deadlock(self):
        video = Job("video", units=units("c", 8, 40), room=4)
        w = self.run_world([video, self.wide("wide1"), self.wide("wide2", at=1)])
        for job in ("wide1", "wide2"):
            self.assertIsNotNone(w.started(job, "lifecycle"), job)
            self.assertIsNotNone(w.ended(job), job)

    def test_R3_a_wide_unit_beside_long_units_does_not_stop_the_machine(self):
        long = Job("long", units=[Unit(n, d) for n, d in LONG])
        mid = Job("mid", units=units("m", 400, 8))
        w = self.run_world([long, mid, self.wide("wide", at=5)], until=240)
        # It cannot fit: seven lanes can come free and two can be overdrawn. Lanes are kept for
        # it at most half the time, and the others go on meanwhile.
        self.assertIsNone(w.started("wide", "lifecycle"))
        self.assertLessEqual(w.kept_time(10, 240), 0.55 * 230)
        self.assertGreaterEqual(w.mean_lanes("mid", 10, 240) + w.mean_lanes("wide", 10, 240), 3)

    def test_T2_two_wide_units_do_not_hold_the_machine_in_turn(self):
        long = Job("long", units=[Unit(n, d, sensitive=(n == "long1")) for n, d in LONG])
        mid = Job("mid", units=units("m", 400, 8))
        w = self.run_world([long, mid, self.wide("t", at=5), self.wide("u", at=6)], until=240)
        self.assertLessEqual(w.kept_time(10, 240), 0.55 * 230)

    def test_T1_a_wide_unit_beside_short_units_gets_its_lanes(self):
        w = self.run_world([tiny(40000), self.wide("wide", at=2)], until=120)
        # The reviewer had every kept lane lent again, and the unit wait for the queue to empty.
        self.assertIsNotNone(w.started("wide", "lifecycle"))
        self.assertLess(w.started("wide", "lifecycle"), 2 + 5 + 4)

    def test_a_wide_unit_beside_units_short_by_the_history_gets_its_lanes(self):
        """As T1, whose units say their times: the bound on what is lent holds for these too."""
        some = [Unit("s%d" % i, 0.5, expect=None, usual=0.5) for i in range(4000)]
        w = self.run_world([Job("s", units=some), self.wide("wide", at=2)], until=60)
        self.assertIsNotNone(w.started("wide", "lifecycle"))
        self.assertLess(w.started("wide", "lifecycle"), 2 + 5 + 4)

    def test_R6_T1_a_tool_beside_short_units_gets_its_share(self):
        tool = Job("ca", at=2, units=[Unit("k32text", None, width=(1, 8), work=240, expect=None)])
        w = self.run_world([tiny(40000), tool], until=60)
        # The reviewers had it at one lane for its whole run.
        self.assertGreaterEqual(w.mean_lanes("ca", 12, 40), 5.5)
        self.assertGreaterEqual(w.mean_lanes("tiny", 12, 40), 5.5)

    def test_T6_a_tool_does_not_take_its_job_s_share_twice(self):
        ca = units("ca", 12, 271)
        batch = Job(
            "batch",
            units=ca[:6] + [Unit("user32", None, width=(1, 8), work=600, expect=None)] + ca[6:],
            room=7,
        )
        video = Job("video", units=[Unit("v%d" % i, 5 + (i * 7) % 25) for i in range(400)])
        w = self.run_world([batch, video], until=200)
        # The reviewer had the batch at 12 and video at none.
        self.assertGreaterEqual(w.mean_lanes("video", 5, 200), 5)
        self.assertLessEqual(max(w.lanes_at(t).get("batch", 0) for t in range(5, 200, 5)), 7)

    # ------------------------------------------------------------ a ninja build

    def build(self, name="build", at=0, phases=None, seed=1):
        random.seed(seed)
        return Job(name, at=at, build=phases or [[1.5 + random.random() for _ in range(200)]])

    def test_R4_a_job_that_arrives_beside_a_build_at_full_width_gets_its_share(self):
        w = self.run_world([self.build(), Job("j", at=6, units=units("j", 800, 0.3))], until=40)
        self.assertAlmostEqual(w.mean_lanes("build", 1, 5.9), 12, delta=0.01)
        # The reviewer had it wait for the whole build. Edges are 1.5 to 2.5 s.
        self.assertAlmostEqual(w.mean_lanes("j", 9, 35), 6, delta=0.3)
        self.assertAlmostEqual(w.mean_lanes("build", 9, 35), 6, delta=0.3)

    def test_R5_a_build_in_a_link_gives_its_lanes_up_and_gets_them_back(self):
        phases = [[1.0] * 24, [20.0], [1.0] * 48]
        w = self.run_world([self.build(phases=phases), Job("t", units=units("t", 1500, 0.3))])
        link = w.runs["build"].build
        # In the link the build needs one lane, and the others are in use, not counted and idle.
        self.assertGreaterEqual(w.mean_lanes("t", 8, 24), 10.9)
        self.assertLessEqual(w.mean_lanes("build", 8, 24), 1.1)
        # After it the build is back at its share within a few edges.
        self.assertGreaterEqual(w.mean_lanes("build", 30, 33), 5)
        # And no loop: about one `go` for each unit and each token, not thousands.
        self.assertLess(w.gos, 1500 + 150)
        self.assertEqual(link.widest, 6)

    def test_a_builds_first_tokens_are_granted_with_its_unit(self):
        # Ninja looks at the semaphore as it starts and then not until an edge ends, so the
        # tokens a build starts with have to be there before it (topics/ninja-build-flake.md).
        # They are offered with the build's unit and named in that unit's `go`.
        d = Warden(Settings(budget=4))
        d.hello("a", 0.0)
        d.hello("b", 0.0)
        for i in range(4):
            d.offer("a", 0.0, i, expect=20)
        self.assertEqual(len(d.dispatch(0.0)), 4)
        d.offer("b", 1.0, "build")
        for i in range(3):
            d.offer("b", 1.0, "t%d" % i, kind="token", build="build", of="build")
        # While the unit waits its tokens are no build: nothing is granted and no level is said.
        self.assertEqual(d.dispatch(1.0), [])
        self.assertEqual(d.jobs["b"].told, {})
        d.done("a", 0, 2.0)
        d.done("a", 1, 2.0)
        d.done("a", 2, 2.0)
        gos = [m for m in d.dispatch(2.0) if m[0] == "go"]
        self.assertEqual(gos, [("go", "b", "build", 1, ["t0", "t1"])])
        self.assertEqual((d.jobs["b"].lanes, d.used), (3, 4))
        # The third stands on offer and comes by itself, in the pass in which the build's
        # level rises with its share (a pass later, before 2026-12-08); the unit's end takes
        # them all.
        d.done("a", 3, 3.0)
        self.assertEqual([m for m in d.dispatch(3.0) if m[0] == "go"], [("go", "b", "t2", 1, [])])
        self.assertEqual(d.dispatch(3.1), [])
        d.void("b", "build", 4.0)
        self.assertEqual((d.jobs["b"].grants, d.jobs["b"].offers, d.used), ({}, [], 0))
        # Withdrawn with its unit, too.
        d.offer("b", 5.0, "again")
        d.offer("b", 5.0, "t9", kind="token", build="build", of="again")
        d.withdraw("b", "again")
        self.assertEqual(d.jobs["b"].offers, [])

    def two_builds(self, tokens_a, tokens_b):
        """A job `j` with two builds, `a` and `b`, each with its unit and some first tokens,
        and a job `k`, on a budget of eight."""
        d = Warden(Settings(budget=8))
        d.hello("j", 0.0)
        d.hello("k", 0.0)
        for b, n in (("a", tokens_a), ("b", tokens_b)):
            d.offer("j", 0.0, b)
            for i in range(n):
                d.offer("j", 0.0, "%s%d" % (b, i + 1), kind="token", build=b, of=b)
        return d

    def test_a_job_with_two_builds_keeps_its_share_when_another_job_arrives(self):
        # Each build's level was the job's share less all the rest of the job, the other
        # build's tokens among it: with 4 and 4 lanes and a share of 4 both were told 0, and
        # the job fell to its two units (topics/following-width.md section 15).
        d = self.two_builds(3, 3)
        d.dispatch(0.0)
        self.assertEqual((d.jobs["j"].lanes, d.jobs["j"].out("a"), d.jobs["j"].out("b")), (8, 3, 3))
        for i in range(8):
            d.offer("k", 1.0, i, expect=100)
        levels = [m for m in d.dispatch(1.0) if m[0] == "level"]
        # The job's share is four lanes: its two units, and one token for each build.
        self.assertEqual(
            sorted(levels), [("level", "j", "a", 1, True), ("level", "j", "b", 1, True)]
        )
        for k in ("a2", "a3", "b2", "b3"):  # Drover brings each build to its level
            d.done("j", k, 2.0)
        msgs = d.dispatch(2.0)
        self.assertEqual([m for m in msgs if m[0] == "level"], [])
        self.assertEqual((d.jobs["j"].lanes, d.jobs["k"].lanes), (4, 4))
        # And not above it: an offer that stands is not granted while the job has its share.
        d.offer("j", 3.0, "a9", kind="token", build="a")
        d.offer("j", 3.0, "b9", kind="token", build="b")
        d.done("k", 0, 3.0)
        d.dispatch(3.0)
        d.dispatch(3.1)
        self.assertEqual((d.jobs["j"].lanes, d.jobs["k"].lanes), (4, 4))

    def test_two_builds_that_are_uneven_are_cut_from_the_larger(self):
        d = self.two_builds(5, 1)
        d.dispatch(0.0)
        self.assertEqual((d.jobs["j"].out("a"), d.jobs["j"].out("b")), (5, 1))
        for i in range(8):
            d.offer("k", 1.0, i, expect=100)
        levels = [m for m in d.dispatch(1.0) if m[0] == "level"]
        self.assertEqual(
            sorted(levels), [("level", "j", "a", 1, True), ("level", "j", "b", 1, True)]
        )

    def test_a_lane_freed_for_a_sibling_build_is_granted_in_the_same_pass(self):
        # A build's level was told after the grants of a pass, so the lane one build gave
        # back for its sibling was granted a pass late (topics/following-width.md section 15).
        d = self.two_builds(2, 0)
        for i in range(4):
            d.offer("k", 0.0, i, expect=100)
        d.dispatch(0.0)
        self.assertEqual((d.jobs["j"].lanes, d.jobs["k"].lanes), (4, 4))
        d.offer("j", 1.0, "b1", kind="token", build="b")
        self.assertEqual([m for m in d.dispatch(1.0) if m[0] == "go"], [])
        self.assertEqual(d.jobs["j"].level, {"a": 2, "b": 0})
        d.done("j", "a2", 2.0)  # the larger gives one back
        msgs = d.dispatch(2.0)
        self.assertIn(("go", "j", "b1", 1, []), msgs)
        # Drover is told the higher level before the token, or it would send the token back.
        self.assertLess(
            msgs.index(("level", "j", "b", 1, False)), msgs.index(("go", "j", "b1", 1, []))
        )
        self.assertEqual(d.dispatch(2.1), [])

    def test_a_build_whose_edges_end_together_gives_back_no_token_too_many(self):
        # Release 0.17.2's fault, here driven through Drover's own Jobserver and Builds: the
        # build was asked for six tokens, and its twelve edges end at 4 s. While Drover had
        # not yet read that its thread got some of them, it counted those as still out and
        # took as well tokens that lay there for a moment before ninja's next look. The build
        # fell to three or four lanes, and the other job had them (topics/ninja-build-flake.md).
        w = self.run_world(
            [self.build(phases=[[4.0] * 120]), Job("j", at=1, units=units("j", 800, 0.3))], until=40
        )
        self.assertEqual(min(w.lanes_at(t / 10).get("build", 0) for t in range(45, 390)), 6)
        self.assertLessEqual(max(w.lanes_at(t / 10).get("j", 0) for t in range(45, 390)), 6)

    def test_T3_a_build_beside_a_queue_reaches_its_share(self):
        w = self.run_world(
            [Job("t", units=units("t", 4000, 0.3)), self.build(at=1, phases=[[5.0] * 80])], until=60
        )
        # The reviewer had it stay at one lane for as long as the queue lasted.
        self.assertAlmostEqual(w.mean_lanes("build", 25, 55), 6, delta=0.3)

    def test_DI11_a_build_that_can_use_no_more_leaves_the_rest_to_another_job_s_build(self):
        # A build that ran two long edges kept the tokens ninja passed over, and counted as
        # wanting while it held any: the other job's build was held to six lanes and four lay
        # idle for as long as both ran (the review of 0.17.2, DI-11). Drover now looks, says
        # that it is sated, and Warden counts it for what it uses (topics/build-wants.md).
        narrow = Job("narrow", build=[[300.0, 300.0]])
        wide = Job("wide", at=1, build=[[1.5] * 1200])
        w = self.run_world([narrow, wide], until=200)
        self.assertLessEqual(w.mean_lanes("narrow", 20, 150), 2.1)
        self.assertGreaterEqual(w.mean_lanes("wide", 20, 150), 9.8)

    def test_a_sated_build_that_has_more_work_again_gets_its_share_back(self):
        # Two long edges, then many short ones: sated in the first phase, wanting in the next.
        phases = [[60.0, 60.0], [1.5] * 600]
        w = self.run_world(
            [Job("a", build=phases), Job("b", at=1, build=[[1.5] * 1200])], until=200
        )
        self.assertLessEqual(w.mean_lanes("a", 20, 55), 2.1)
        self.assertGreaterEqual(w.mean_lanes("b", 20, 55), 9.8)
        self.assertAlmostEqual(w.mean_lanes("a", 80, 150), 6, delta=0.5)
        self.assertAlmostEqual(w.mean_lanes("b", 80, 150), 6, delta=0.5)

    def test_a_build_slow_to_start_that_was_said_sated_with_none_in_use_gets_its_lanes(self):
        # Ninja, slow to start under load, left the tokens of its `go` lying at two looks:
        # Drover said it sated with `uses` 0. Warden gave it the one more lane it asked for and
        # took it back in the same pass, and it ran one edge at a time to its end (found on
        # 2026-12-17). A sated build keeps that lane until Drover says whether it uses it.
        w = self.run_world([Job("a", build=[[0.3] * 600], build_start=2.0)], until=40)
        self.assertAlmostEqual(w.mean_lanes("a", 6, 14), 12, delta=0.5)

    def test_two_builds_of_two_jobs_that_can_both_use_more_share_evenly(self):
        # And two that both want more are not taken for sated: six each.
        a = Job("a", build=[[1.5 + (i % 3) * 0.2 for i in range(600)]])
        b = Job("b", at=1, build=[[1.5 + (i % 4) * 0.2 for i in range(600)]])
        w = self.run_world([a, b], until=60)
        self.assertAlmostEqual(w.mean_lanes("a", 15, 55), 6, delta=0.4)
        self.assertAlmostEqual(w.mean_lanes("b", 15, 55), 6, delta=0.4)
        self.assertLess(w.gos, 600 + 200)

    def test_a_paused_build_narrows_to_one_lane(self):
        w = World(jobs=[self.build()])
        w.at(6, lambda: w.warden.pause("build"))
        w.at(20, lambda: w.warden.pause("build", False))
        w.run(until=40)
        self.assertAlmostEqual(w.mean_lanes("build", 1, 5.9), 12, delta=0.01)
        self.assertLessEqual(w.mean_lanes("build", 10, 19.9), 1.01)
        self.assertGreaterEqual(w.mean_lanes("build", 26, 39), 11)

    def test_a_build_beside_a_wide_unit_yields_for_it(self):
        phases = [[4.0 + (i % 5) for i in range(300)]]
        w = self.run_world([self.build(phases=phases), self.wide("wide", at=3)], until=120)
        # Lanes are kept for the wide unit and the build is asked for what is missing.
        self.assertIsNotNone(w.started("wide", "lifecycle"))
        self.assertLess(w.started("wide", "lifecycle"), 3 + 5 + 12)

    # ------------------------------------------------------------ a job with a width of its own
    # `--width N` is at most N lanes (owner, 2026-12-19; topics/width-cap.md).

    def test_a_job_with_a_width_keeps_to_it_and_the_others_have_the_rest(self):
        capped = Job("capped", at=5, width=4, units=units("c", 40, 2.0))
        w = self.run_world([Job("a", units=units("a", 2000, 0.3)), capped], until=40)
        self.assertLessEqual(w.max_used, 12)
        self.assertLessEqual(max(w.lanes_at(t / 4).get("capped", 0) for t in range(160)), 4)
        self.assertAlmostEqual(w.mean_lanes("capped", 8, 24), 4, delta=0.1)
        self.assertAlmostEqual(w.mean_lanes("a", 8, 24), 8, delta=0.1)
        self.assertGreaterEqual(w.mean_lanes("a", 30, 39), 11.9)

    def test_a_width_sets_no_lane_aside(self):
        capped = Job("capped", width=10, units=[Unit("one", 30.0)])
        w = self.run_world([capped, Job("a", at=1, units=units("a", 2000, 0.3))], until=40)
        self.assertAlmostEqual(w.mean_lanes("a", 2, 29), 11, delta=0.1)

    def test_a_job_with_a_width_stops_nobody_s_starts(self):
        # Units of 20 s and more hold every lane as it comes; what ends is shared at once.
        long = Job(
            "long",
            units=[Unit("l%d" % i, 20.0 + 2 * i) for i in range(12)] + units("more", 12, 5.0),
        )
        w = self.run_world(
            [long, Job("capped", at=2, width=10, units=units("c", 20, 1.0))], until=120
        )
        self.assertLess(w.started("capped", "c0"), 21)  # with the first lane, not the tenth
        self.assertLess(w.started("long", "more0"), 30)
        self.assertLessEqual(w.max_used, 14)  # with what is lent to a new small job

    def test_a_build_with_a_width_stays_within_it_and_leaves_the_rest_of_its_share(self):
        spec = self.build(phases=[[1.0] * 200])
        spec.width = 2
        other = self.build("other", phases=[[1.0] * 2000])
        w = self.run_world([spec, other], until=40)
        self.assertLessEqual(max(w.lanes_at(t / 4).get("build", 0) for t in range(160)), 2)
        self.assertAlmostEqual(w.mean_lanes("build", 3, 39), 2, delta=0.1)
        # An even share of 6 would leave four lanes to nobody.
        self.assertAlmostEqual(w.mean_lanes("other", 3, 39), 10, delta=0.3)

    def test_a_width_over_the_budget_is_bounded_by_the_budget(self):
        w = self.run_world([Job("capped", width=20, units=units("c", 60, 1.0))], until=10)
        self.assertEqual(w.max_used, 12)
        self.assertIsNotNone(w.ended("capped"))

    def test_a_build_gives_lanes_back_for_a_unit_that_its_job_s_width_holds_back(self):
        """Twelve lanes, most of them free: the job's width of 4 is full of its build's lanes.
        The build is asked for them, and no other job's build is."""
        d = Warden(Settings(budget=12))
        for j, width in (("c", 4), ("o", None)):
            d.hello(j, 0.0, width=width)
            d.offer(j, 0.0, 1)
            d.begins(j, "b")
            for k in range(2, 5):
                d.offer(j, 0.0, k, kind="token", build="b", of=1)
        d.dispatch(0.0)
        self.assertEqual((d.jobs["c"].lanes, d.jobs["o"].lanes), (4, 4))
        self.assertFalse(d.jobs["c"].told["b"][1])
        d.offer("c", 1.0, 5)
        self.assertEqual(gos(d.dispatch(1.0)), [])
        self.assertTrue(d.jobs["c"].told["b"][1])
        self.assertFalse(d.jobs["o"].told["b"][1])
        d.done("c", 4, 2.0)
        self.assertEqual(gos(d.dispatch(2.0)), [("c", 5)])

    def test_DI8b_a_job_with_a_width_keeps_no_lanes_from_one_that_holds_what_it_waits_for(self):
        """The one deadlock a block had: it waited for what another job held for its run, and
        that job for the block's lanes."""
        d = Warden(Settings(budget=4))
        d.declare("r")
        d.hello("h", 0.0)
        d.res["r"].places.add(Hold(d.jobs["h"], 0.0))
        d.hello("c", 0.0, width=4)
        d.offer("c", 0.0, 1, needs=["r"])
        d.dispatch(0.0)
        d.offer("h", 1.0, 1, w=3)
        self.assertEqual(gos(d.dispatch(1.0)), [("h", 1)])

    # ------------------------------------------------------------ a budget lowered under a job

    def test_no_lanes_are_kept_for_a_unit_that_no_budget_can_start(self):
        # The budget was lowered to 2 under job a, whose unit of 5 lanes now waits for the
        # budget. It could not start with every lane free, so nothing is kept for it and job
        # b's units, of 20 s each, go on one after the other on both lanes.
        d = Warden(Settings(budget=2))
        d.hello("a", 0.0)
        d.hello("b", 0.0)
        d.offer("a", 0.0, "wide", w=5, expect=10)
        for i in range(8):
            d.offer("b", 0.0, i, expect=20)
        started, running, t = {}, {}, 0.0
        while t < 100:
            for k in [k for k, end in running.items() if end <= t]:
                d.done("b", k, t)
                del running[k]
            for m in d.dispatch(t):
                self.assertEqual((m[0], m[1]), ("go", "b"), m)
                started[m[2]], running[m[2]] = t, t + 20
            self.assertIsNone(d.keep)
            t += 0.25
        self.assertEqual(len(started), 8)
        self.assertLess(max(started.values()), 61)

    # ------------------------------------------------------------ the cycle check (A4, T8)

    def test_A4_two_jobs_that_each_hold_what_the_other_waits_for_do_not_wait_for_ever(self):
        # a holds `x` for its run and its unit needs `y`; b holds `y`, and after a first unit
        # of 2 s its next one needs `x`. Without a cycle check both wait until their wait
        # limits. b's request came last and closed the cycle: its unit is refused, b ends, and
        # a's unit runs.
        a = Job("a", holds=["x"], units=[Unit("a0", 5, needs=["y"])])
        b = Job("b", holds=["y"], room=1, units=[Unit("pre", 2), Unit("b0", 5, needs=["x"])])
        w = self.run_world([a, b], until=120, resources={"x": 1, "y": 1})
        self.assertEqual(len(w.cycles), 1)
        self.assertEqual(w.cycles[0][1], "b")
        self.assertEqual(w.cycles[0][2], [("a", ["x"], ["y"]), ("b", ["y"], ["x"])])
        self.assertEqual((w.runs["a"].refused, w.runs["b"].refused), ([], ["b0"]))
        self.assertIsNone(w.started("b", "b0"))
        self.assertLess(w.started("a", "a0"), 4)
        self.assertIsNotNone(w.ended("a"))

    def test_T8_a_holder_that_can_still_go_on_closes_no_cycle(self):
        # `y` has two places. b holds one for its run and waits for `x`, which a holds while
        # it waits for `y`. The other place of `y` is c's, and c is running: it is not stuck,
        # so nothing is refused; when c ends a gets the place, then b gets `x`.
        a = Job("a", holds=["x"], room=1, units=[Unit("pre", 2), Unit("a0", 5, needs=["y"])])
        b = Job("b", holds=["y"], room=1, units=[Unit("pre", 1), Unit("b0", 5, needs=["x"])])
        c = Job("c", holds=["y"], units=[Unit("c0", 20)])
        w = self.run_world([c, a, b], until=120, resources={"x": 1, "y": 2})
        self.assertEqual(w.cycles, [])
        self.assertAlmostEqual(w.started("a", "a0"), 20, delta=1)
        self.assertAlmostEqual(w.started("b", "b0"), 25, delta=1)

    def test_a_job_that_only_waits_behind_a_cycle_is_not_refused(self):
        # c holds nothing and waits for `x`, behind the cycle of a and b, which b closes after
        # its first unit. c is not in the cycle: b's unit is refused, and c runs once a has
        # ended.
        a = Job("a", holds=["x"], units=[Unit("a0", 5, needs=["y"])])
        b = Job("b", holds=["y"], room=1, units=[Unit("pre", 2), Unit("b0", 5, needs=["x"])])
        c = Job("c", units=[Unit("c0", 5, needs=["x"])])
        w = self.run_world([a, b, c], until=120, resources={"x": 1, "y": 1})
        self.assertEqual([m[1] for m in w.cycles], ["b"])
        self.assertEqual(w.runs["c"].refused, [])
        self.assertIsNotNone(w.started("c", "c0"))

    # ------------------------------------------------------------ a service that holds lanes

    def test_a_services_lanes_count_while_a_unit_uses_it(self):
        # The cache server works on four threads of its own while an LLVM build runs. The
        # build's unit holds one lane and the service four: the other job has seven of twelve,
        # where it had eleven, and has eleven again when the build is over.
        llvm = Job("llvm", units=[Unit("build", 10, uses=["cache"])])
        other = Job("other", at=1, units=units("o", 60, 5))
        w = self.run_world([llvm, other], until=30, services={"cache": (4, "wait")})
        self.assertEqual(w.started("llvm", "build"), 0)
        self.assertEqual(w.mean_lanes("other", 2, 9.5), 7)
        self.assertEqual(w.mean_lanes("other", 11, 20), 12)

    def test_two_units_that_use_one_service_count_its_lanes_once(self):
        llvm = Job("llvm", units=units("build", 2, 10, uses=["cache"]))
        other = Job("other", at=1, units=units("o", 60, 5))
        w = self.run_world([llvm, other], until=30, services={"cache": (4, "wait")})
        self.assertEqual(w.mean_lanes("llvm", 2, 9.5), 2)
        self.assertEqual(w.mean_lanes("other", 2, 9.5), 6)

    def test_what_a_service_leaves_is_shared_evenly(self):
        # Four lanes are the service's and one the build's: the two other jobs share seven.
        llvm = Job("llvm", units=[Unit("build", 30, uses=["cache"])])
        a = Job("a", at=1, units=units("a", 400, 0.3))
        b = Job("b", at=1, units=units("b", 400, 0.3))
        w = self.run_world([llvm, a, b], until=25, services={"cache": (4, "wait")})
        self.assertAlmostEqual(w.mean_lanes("a", 3, 20) + w.mean_lanes("b", 3, 20), 7, delta=0.3)
        # Seven are four and three: a difference of one lane is left.
        self.assertAlmostEqual(w.mean_lanes("a", 3, 20), w.mean_lanes("b", 3, 20), delta=1)

    def _busy(self, busy):
        # Twelve units fill the lanes and end one a second from 2 s on. A unit that uses the
        # service is ready at 0.5 s, and a short unit of a third job at 2.5 s.
        long = Job("long", units=[Unit("l%d" % i, 2 + i) for i in range(12)])
        llvm = Job("llvm", at=0.5, units=[Unit("build", 30, uses=["cache"])])
        short = Job("short", at=2.5, units=[Unit("s", 1)])
        return World(jobs=[long, llvm, short], services={"cache": (4, busy)}).run(until=40)

    def test_a_unit_waits_for_the_lanes_of_a_service_that_says_wait(self):
        w = self._busy("wait")
        # Its own lane and the service's four are free when five units have ended, at 6 s.
        self.assertAlmostEqual(w.started("llvm", "build"), 6, delta=0.3)
        self.assertLessEqual(w.max_used, 12)

    def test_a_unit_starts_at_once_with_a_service_that_says_start(self):
        w = self._busy("start")
        # It starts on the first free lane, and the lanes in use stand above the budget:
        # eleven units, the build and the service's four.
        self.assertAlmostEqual(w.started("llvm", "build"), 2, delta=0.3)
        self.assertEqual(w.max_used, 16)
        # No other unit starts while they do: the short one has a lane at 7 s, when the
        # lanes in use have come below twelve.
        self.assertAlmostEqual(w.started("short", "s"), 7, delta=0.3)

    # ---------------------------------------------------------------- system load

    def _beside_load(self, *jobs):
        d = Warden(Settings(budget=4, timing=2))
        d.declare("load")
        d.declare("desk")
        d.load = ("load", 6)
        for j in jobs:
            d.hello(j, 0.0)
        return d

    @staticmethod
    def _gos(d, now):
        return [m[1:3] for m in d.dispatch(now) if m[0] == "go"]

    def test_timing_work_waits_for_system_load_to_end_and_nothing_more_takes_it(self):
        d = self._beside_load("l", "m", "t")
        d.offer("l", 0.0, 1, needs=[("load", "shared")])
        self.assertEqual((self._gos(d, 0.0), d.budget), ([("l", 1)], 6))
        # A second one that asks for load is there before the timing unit, and would have joined
        # the first; the timing unit arrives in the same pass.
        d.offer("m", 1.0, 1, needs=[("load", "shared")])
        d.offer("t", 1.0, 1, timing=True)
        d.offer("m", 1.0, 2)
        self.assertEqual(self._gos(d, 1.0), [("m", 2)])  # other work goes on
        d.done("l", 1, 5.0)
        self.assertEqual((self._gos(d, 5.0), d.budget), ([("t", 1)], 4))
        # While it runs, load waits; more timing work joins it, also ahead of the older request.
        d.offer("t", 6.0, 2, timing=True)
        self.assertEqual(self._gos(d, 6.0), [("t", 2)])
        self.assertFalse(d.loaded())
        d.done("t", 1, 8.0)
        self.assertEqual(self._gos(d, 8.0), [])
        d.offer("t", 9.0, 3, timing=True)
        d.done("t", 2, 9.0)
        self.assertEqual(self._gos(d, 9.0), [("t", 3)])  # of the two that wait, the timing one
        d.done("t", 3, 10.0)
        self.assertEqual((self._gos(d, 10.0), d.budget), ([("m", 1)], 6))

    def test_timing_work_that_waits_for_lanes_is_still_before_system_load(self):
        d = self._beside_load("a", "l", "t")
        for i in range(4):
            d.offer("a", 0.0, i, expect=20)
        self.assertEqual(len(self._gos(d, 0.0)), 4)
        d.offer("l", 1.0, 1, needs=[("load", "shared")])
        d.offer("t", 1.0, 1, timing=True)
        self.assertEqual(self._gos(d, 1.0), [])
        d.done("a", 0, 2.0)
        self.assertEqual(self._gos(d, 2.0), [("t", 1)])

    def test_timing_work_that_waits_for_a_resource_does_not_keep_system_load_out(self):
        """`l` holds the desk for its run and needs system load; `t` needs the desk. Were `t`
        before it, neither would ever run."""
        d = self._beside_load("l", "t")
        d.res["desk"].places.add(Hold(d.jobs["l"], 0.0))
        d.offer("t", 0.0, 1, timing=True, needs=["desk"])
        d.offer("l", 1.0, 1, needs=[("load", "shared")])
        self.assertEqual(self._gos(d, 1.0), [("l", 1)])

    def _load(self):
        d = Warden(Settings(budget=4))
        d.declare("load")
        d.load = ("load", 6)
        d.hello("a", 0.0)
        for i in range(8):
            d.offer("a", 0.0, i, expect=20)
        self.assertEqual(len(d.dispatch(0.0)), 4)
        return d

    def test_while_system_load_is_held_the_lanes_are_raised_for_every_job(self):
        # One job holds the resource for its run (owner, 2026-12-08): the lanes to share are
        # six, and another job's units have them by the usual order.
        d = self._load()
        self.assertEqual((d.budget, d.free), (4, 0))
        hold = Hold("b", 1.0)
        d.res["load"].shared.add(hold)
        self.assertEqual((d.budget, d.free), (6, 2))
        self.assertEqual(
            [m[:3] for m in d.dispatch(1.0) if m[0] == "go"], [("go", "a", 4), ("go", "a", 5)]
        )
        # Nothing is lent above them: a new small job waits past the time of the overdraft.
        d.hello("c", 2.0)
        d.offer("c", 2.0, "small")
        self.assertEqual([m for m in d.dispatch(2.0 + d.s.overdraft_after + 1) if m[0] == "go"], [])
        self.assertEqual(d.used, 6)
        # When it is let go nothing is ended, and nothing starts until the lanes in use are
        # below the settings' budget again.
        d.res["load"].shared.discard(hold)
        self.assertEqual((d.budget, d.free), (4, -2))
        self.assertEqual([m for m in d.dispatch(9.0) if m[0] == "go"], [])
        d.withdraw("c", "small")  # (at the budget it would be lent a lane, as ever)
        d.done("a", 0, 10.0)
        d.done("a", 1, 10.0)
        self.assertEqual([m for m in d.dispatch(10.0) if m[0] == "go"], [])
        d.done("a", 2, 11.0)
        self.assertEqual(len([m for m in d.dispatch(11.0) if m[0] == "go"]), 1)
        self.assertEqual(d.used, 4)

    def test_a_job_that_holds_system_load_raises_the_lanes_when_it_has_a_unit_on_offer(self):
        # Found by a test's timeline (2026-12-08). A job says `hello` and offers its units a
        # moment later. Its hold raised the lanes at its `hello`: the job that was there had
        # units on offer and took every raised lane, and the one that asked for the load
        # waited for a unit of the other to end. Now its hold raises nothing until it has had
        # a unit on offer, and the raised lanes are shared with that unit in the order.
        d = self._load()
        d.hello("b", 1.0)
        d.res["load"].shared.add(Hold("b", 1.0))
        self.assertEqual((d.budget, d.loaded()), (4, False))
        self.assertEqual([m for m in d.dispatch(1.0) if m[0] == "go"], [])
        d.offer("b", 1.01, "first")
        self.assertEqual((d.budget, d.free), (6, 2))
        gos = [m[:3] for m in d.dispatch(1.01) if m[0] == "go"]
        self.assertEqual(sorted(g[1] for g in gos), ["a", "b"])
        # It stays raised between two units of the job, with nothing of it on offer.
        d.done("b", "first", 2.0)
        self.assertEqual((d.budget, d.loaded()), (6, True))

    def test_a_unit_raises_the_lanes_while_it_runs_and_not_while_it_waits(self):
        d = self._load()
        d.hello("b", 1.0)
        d.offer("b", 1.0, "loaded", needs=[("load", "shared")])
        self.assertEqual(d.budget, 4)  # on offer, with every lane taken
        self.assertEqual(d.dispatch(1.0), [])
        d.done("a", 0, 2.0)
        gos = [m[:3] for m in d.dispatch(2.0) if m[0] == "go"]
        # Its own start raises them, and in the same pass two more units start beside it.
        self.assertEqual(gos[0], ("go", "b", "loaded"))
        self.assertEqual((len(gos), d.budget, d.used), (3, 6, 6))
        d.done("b", "loaded", 3.0)
        self.assertEqual((d.budget, d.free), (4, -1))


def gos(msgs):
    return [m[1:3] for m in msgs if m[0] == "go"]


class Stalls(unittest.TestCase):
    """Work that waited for ever, from section 2 of the review of release 0.17.2
    (topics/review-0.17.2.md); the ids are the review's. Each waited for ever on 0.17.4."""

    @staticmethod
    def loaded(**kw):
        d = Warden(Settings(**kw))
        d.declare("load", 99)
        d.load = ("load", 18)
        return d

    def test_DI1_a_stop_on_system_load_does_not_bar_timing_work_for_ever(self):
        d = self.loaded()
        d.declare("r")
        for j in "AB":
            d.hello(j, 0.0)
        d.offer("B", 0.0, 1, timing=True)
        self.assertEqual(gos(d.dispatch(0.0)), [("B", 1)])
        # A needs r and system load, and waits while timing work runs, long enough to stop.
        d.offer("A", 1.0, 1, needs=[("r", "place"), ("load", "shared")])
        for t in range(1, 15):
            d.dispatch(float(t))
        d.offer("B", 15.0, 2, timing=True)
        self.assertEqual(gos(d.dispatch(15.0)), [("B", 2)])  # timing goes first
        d.done("B", 1, 16.0)
        d.done("B", 2, 17.0)
        self.assertEqual(gos(d.dispatch(17.0)), [("A", 1)])

    def test_AR1_a_timing_unit_that_needs_a_resource_bars_no_other_job_s_timing_unit(self):
        d = self.loaded()
        d.declare("afd")
        for j in "HAB":
            d.hello(j, 0.0)
        d.offer("B", 0.0, 1, timing=True)
        d.dispatch(0.0)
        d.done("B", 1, 1.0)  # B has had timing work: later in the turn
        d.offer("H", 2.0, 1, needs=["afd"])
        self.assertEqual(gos(d.dispatch(2.0)), [("H", 1)])
        d.offer("A", 3.0, 1, timing=True, needs=["afd"])
        for t in range(3, 20):
            d.dispatch(float(t))
        d.offer("B", 20.0, 2, timing=True)
        self.assertEqual(gos(d.dispatch(20.0)), [("B", 2)])

    def test_DI2_a_tool_beside_a_service_that_waits_starts_on_an_empty_machine(self):
        d = Warden(Settings())
        d.service("s", 4, "wait")
        d.hello("A", 0.0)
        d.offer("A", 0.0, 1, kind="tool", width=(1, 12), uses=("s",))
        msgs = [m for m in d.dispatch(0.0) if m[0] == "go"]
        self.assertEqual([m[1:4] for m in msgs], [("A", 1, 8)])

    def test_DI3_a_tool_whose_keeping_lapsed_does_not_stop_lanes_being_kept_for_others(self):
        d = Warden(Settings())
        rnd = random.Random(1)
        ends, k, started = [], 0, {}
        for j in "LTB":
            d.hello(j, 0.0)
        for t10 in range(0, 6000):
            t = t10 / 10
            for e in [e for e in ends if e[0] <= t]:
                d.done(e[1], e[2], t)
                ends.remove(e)
            while len(d.jobs["L"].offers) < 6:
                k += 1
                d.offer("L", t, k)
            if t10 == 100:
                d.offer("T", t, 1, kind="tool", width=(12, 12))
            if t10 == 600:
                d.offer("B", t, 1, w=5)
            for m in d.dispatch(t):
                if m[0] == "go":
                    if m[1] == "L":
                        ends.append((t + rnd.uniform(5, 60), "L", m[2]))
                    else:
                        started[m[1]] = t
                        ends.append((t + 20, m[1], m[2]))
        self.assertIn("B", started)
        self.assertLess(started["B"], 300)

    def test_DI4_a_wide_timing_unit_is_not_starved_by_narrow_ones(self):
        d = self.loaded(timing=4)
        d.hello("N", 0.0)
        d.hello("W", 0.0)
        k, ends, started = 0, [], None
        for t10 in range(0, 3000):
            t = t10 / 10
            for e in [e for e in ends if e[0] <= t]:
                d.done("N", e[1], t)
                ends.remove(e)
            while len(d.jobs["N"].offers) < 4:
                k += 1
                d.offer("N", t, k, timing=True)
            if t10 == 50:
                d.offer("W", t, 1, w=3, timing=True)
            for m in d.dispatch(t):
                if m[0] == "go":
                    if m[1] == "N":
                        ends.append((t + 5 + (m[2] * 7 % 10) / 3, m[2]))
                    else:
                        started = t
        self.assertIsNotNone(started)
        self.assertLess(started, 5 + 5 + 30 + 10)

    def test_DI4_a_wide_unit_that_needs_a_resource_is_not_starved_by_narrow_ones(self):
        """A full machine; another job's stream of one-lane units that need `afd`; a unit of
        three lanes that needs it too. Its job has the turn, so it keeps `afd` while lanes are
        gathered for it."""
        d = Warden(Settings())
        d.declare("afd")
        rnd = random.Random(3)
        for j in "FSW":
            d.hello(j, 0.0)
        k, ends, started = 0, [], None
        for t10 in range(0, 3000):
            t = t10 / 10
            for e in [e for e in ends if e[0] <= t]:
                d.done(e[1], e[2], t)
                ends.remove(e)
            while len(d.jobs["F"].offers) < 12:
                k += 1
                d.offer("F", t, k)
            while len(d.jobs["S"].offers) < 3:
                k += 1
                d.offer("S", t, k, needs=["afd"])
            if t10 == 50:
                d.offer("W", t, "wide", w=3, needs=["afd"])
            for m in d.dispatch(t):
                if m[0] == "go":
                    if m[1] == "W":
                        started = t
                    ends.append((t + rnd.uniform(1, 8), m[1], m[2]))
        self.assertIsNotNone(started)
        self.assertLess(started, 5 + 5 + 30 + 10)

    def behind_a_holder(self, held, expect, w, until):
        """Budget 12. H holds `afd` for `held` seconds, S always has one-lane units of 15 to
        25 s on offer, and from 10 s on W has a unit of `w` lanes that needs `afd`. Returns the
        part of the lanes that stood free while H held it, when W's unit started, and whether
        lanes were kept at each second."""
        d = Warden(Settings(budget=12))
        d.declare("afd")
        rnd = random.Random(5)
        for j in "HSW":
            d.hello(j, 0.0)
        d.offer("H", 0.0, 1, needs=["afd"], expect=expect)
        k, ends, started, free, kept = 0, [], None, 0, {}
        for t10 in range(until * 10):
            t = t10 / 10
            for e in [e for e in ends if e[0] <= t]:
                d.done(e[1], e[2], t)
                ends.remove(e)
            while len(d.jobs["S"].offers) < 12:
                k += 1
                d.offer("S", t, k, expect=20.0)
            if t10 == 100:
                d.offer("W", t, 1, w=w, needs=["afd"], expect=20.0)
            for m in d.dispatch(t):
                if m[0] == "go":
                    if m[1] == "W":
                        started = t
                    ends.append((t + (held if m[1] == "H" else rnd.uniform(15, 25)), m[1], m[2]))
            self.assertLessEqual(d.used, d.s.budget + d.s.overdraft)
            if t < held:
                free += max(0, d.free)
            kept[t] = d.keep is not None
        return free / (12 * held * 10), started, kept

    def test_DS2_lanes_beyond_those_kept_go_on_while_the_resource_is_held(self):
        """Nothing says how long the holder takes. Its lanes are kept for the wide unit, and
        only those: nothing was granted to anybody once they were there, and 31 % stood free."""
        idle, started, kept = self.behind_a_holder(600, None, 2, 700)
        self.assertTrue(any(kept.values()))
        self.assertLess(idle, 0.08)
        self.assertIsNotNone(started)
        self.assertLess(started, 600 + 30 + 5 + 25)

    def test_DS2_no_lanes_are_kept_while_the_holder_has_longer_to_go_than_a_keeping(self):
        idle, started, kept = self.behind_a_holder(600, 600.0, 6, 700)
        self.assertFalse(any(v for t, v in kept.items() if t < 570))
        self.assertLess(idle, 0.04)
        # And they are there when the resource is.
        self.assertIsNotNone(started)
        self.assertLess(started, 601)

    def test_DS2_a_holder_that_ends_before_its_time_leaves_the_wide_unit_its_keeping(self):
        idle, started, _ = self.behind_a_holder(120, 600.0, 6, 300)
        self.assertLess(idle, 0.04)
        self.assertIsNotNone(started)
        self.assertLess(started, 120 + 5 + 30)

    def test_DS2_one_place_of_several_that_comes_soon_is_enough_to_keep_lanes_for(self):
        """Two hold `dev`, of two places: one for long, one that ends soon."""
        for soon, keeps in ((40.0, True), (500.0, False)):
            d = Warden(Settings(budget=12))
            d.declare("dev", 2)
            for j in "HW":
                d.hello(j, 0.0)
            d.offer("H", 0.0, 1, needs=["dev"], expect=600.0)
            d.offer("H", 0.0, 2, needs=["dev"], expect=soon)
            for k in range(3, 13):
                d.offer("H", 0.0, k, expect=600.0)
            d.dispatch(0.0)
            d.offer("W", 12.0, 1, w=4, needs=["dev"])
            for t in (12.0, 18.0):
                d.dispatch(t)
            self.assertEqual(d.keep is not None, keeps, soon)

    def test_DI5_the_cycle_check_sees_a_wait_made_by_a_stop(self):
        """C holds X shared for its run and needs Y; A holds Y for its run and needs X shared;
        B's older request for a place in X stops A's. A waits for C through B's stop."""
        d = Warden(Settings())
        d.declare("X")
        d.declare("Y")
        for j in "CAB":
            d.hello(j, 0.0)
        d.res["X"].shared.add(Hold(d.jobs["C"], 0.0))
        d.res["Y"].places.add(Hold(d.jobs["A"], 0.0))
        d.offer("B", 0.0, 1, needs=["X"])
        d.offer("C", 0.5, 1, needs=["Y"])
        d.offer("A", 1.0, 1, needs=[("X", "shared")])
        self.assertEqual(gos(d.dispatch(1.0)), [])
        d.stuck("C", 2.0)
        d.stuck("A", 3.0)
        found = d.cycle(3.0)
        self.assertIsNotNone(found)
        self.assertEqual((found[0], found[1]), ("A", [1]))

    def test_DI6_a_shared_request_waits_for_one_holder_not_for_another_job_s_chain(self):
        d = Warden(Settings())
        d.declare("snd")
        d.hello("c", 0.0)
        d.hello("s", 0.0)
        for i in range(100):
            d.offer("c", 0.0, i, needs=["snd"])
        self.assertEqual(gos(d.dispatch(0.0)), [("c", 0)])
        d.offer("s", 1.0, 1, needs=[("snd", "shared")])
        self.assertEqual(gos(d.dispatch(1.0)), [])
        d.done("c", 0, 2.0)
        self.assertEqual(gos(d.dispatch(2.0)), [("s", 1)])

    def test_DI8b_a_unit_that_has_its_resources_there_stops_none_of_them(self):
        d = Warden(Settings(budget=2, overdraft=0))
        d.declare("r1")
        d.declare("r2")
        for j in "xhu":
            d.hello(j, 0.0)
        d.offer("x", 0.0, 1)
        d.offer("h", 0.0, 1, needs=["r1", "r2"])
        self.assertEqual(sorted(gos(d.dispatch(0.0))), [("h", 1), ("x", 1)])
        d.offer("u", 0.5, 1, w=2, needs=["r1", "r2"])
        for t in range(1, 12):
            d.dispatch(float(t))
        self.assertTrue(any(s[0].job.id == "u" for s in d._stops(12.0) if s[2] == "several"))
        # h's unit has ended: u has both resources there, and waits for x's lane alone.
        d.done("h", 1, 12.0)
        self.assertEqual(gos(d.dispatch(12.0)), [])
        self.assertEqual([s for s in d._stops(13.0) if s[2] == "several"], [])

    def test_DI9_the_bar_after_a_keeping_is_no_longer_than_the_keeping_was_meant_to_be(self):
        d = Warden(Settings())
        d.hello("a", 0.0)
        d.hello("w", 0.0)
        for i in range(12):
            d.offer("a", 0.0, i)
        d.dispatch(0.0)
        d.offer("w", 1.0, 1, w=5)
        for t in range(1, 10):
            d.dispatch(float(t))
        self.assertIsNotNone(d.keep)
        d.dispatch(4000.0)  # the machine slept
        self.assertLessEqual(d.bar_until, 4000.0 + d.s.keep_for)

    def lent(self, **said):
        """Whether a one-lane unit that says so much of its time is let through on a lane that is
        kept for a unit of five."""
        d = Warden(Settings())
        for job in "alw":
            d.hello(job, 0.0)
        for i in range(12):
            d.offer("a", 0.0, i)
        d.dispatch(0.0)
        d.offer("w", 1.0, 1, w=5)
        for t in range(1, 7):
            d.dispatch(float(t))
        self.assertIsNotNone(d.keep)
        d.done("a", 0, 7.0)
        d.offer("l", 7.0, 1, **said)
        d.dispatch(7.0)
        self.assertEqual(len(d.keep["lent"]), len(d.jobs["l"].grants))
        return bool(d.jobs["l"].grants)

    def test_a_kept_lane_is_lent_by_the_history_where_the_list_says_nothing(self):
        """The owner, 2026-12-30, "Use the history": five lanes stood free for 10 s before a unit
        of six, with 19 units waiting that were short by the history alone."""
        self.assertTrue(self.lent(usual=2.0))
        self.assertFalse(self.lent(usual=2.1))
        self.assertFalse(self.lent())
        self.assertFalse(self.lent(usual=1.0, w=2))
        # The list's word stands where there is one.
        self.assertFalse(self.lent(expect=20.0, usual=1.0))
        self.assertTrue(self.lent(expect=1.0, usual=20.0))

    def test_DI12_a_lost_job_s_lent_lanes_are_not_counted(self):
        d = Warden(Settings())
        d.hello("a", 0.0)
        d.hello("l", 0.0)
        d.hello("w", 0.0)
        for i in range(12):
            d.offer("a", 0.0, i)
        d.dispatch(0.0)
        d.offer("w", 1.0, 1, w=5)
        for t in range(1, 7):
            d.dispatch(float(t))
        self.assertIsNotNone(d.keep)
        d.done("a", 0, 7.0)
        d.offer("l", 7.0, 1, expect=1.0)
        d.dispatch(7.0)
        self.assertEqual(len(d.keep["lent"]), 1)
        d.bye("l")
        self.assertEqual(len(d.keep["lent"]), 0)

    def test_a_unit_that_its_job_s_width_holds_back_holds_up_nobody(self):
        """No lanes are kept for it, it stops no resource, and system load is not kept out by
        it; once its job's other unit has ended it starts."""
        d = self.loaded(budget=4, timing=4)
        d.declare("tree")
        d.hello("c", 0.0, width=3)
        d.hello("n", 0.0)
        d.offer("n", 0.0, 1, needs=[("tree", "shared")])
        d.offer("c", 0.0, 1, w=2)
        self.assertEqual(sorted(gos(d.dispatch(0.0))), [("c", 1), ("n", 1)])
        d.offer("c", 1.0, 2, w=2, needs=["tree"])  # wide, and a place while it is shared
        d.offer("c", 1.0, 3, w=2, timing=True)  # it would go before system load
        for t in range(1, 12):
            self.assertEqual(gos(d.dispatch(float(t))), [])
            self.assertIsNone(d.keep)
        d.offer("n", 12.0, 2, needs=[("tree", "shared")])
        self.assertEqual(gos(d.dispatch(12.0)), [("n", 2)])
        d.done("n", 2, 13.0)
        d.offer("n", 13.0, 3, needs=[("load", "shared")])
        self.assertEqual(gos(d.dispatch(13.0)), [("n", 3)])
        d.done("n", 1, 14.0)
        d.done("n", 3, 14.0)
        d.done("c", 1, 14.0)
        self.assertEqual(gos(d.dispatch(14.0)), [("c", 2)])

    def test_the_cycle_check_sees_a_request_for_load_that_timing_work_keeps_out(self):
        """Found by the random test. L holds system load for its run and needs r2; H holds r2
        for its run and asks for the load; timing work keeps H's request out, and waits for
        L's load."""
        d = self.loaded()
        d.declare("r2")
        for j in "LHT":
            d.hello(j, 0.0)
        d.res["load"].shared.add(Hold(d.jobs["L"], 0.0))
        d.res["r2"].shared.add(Hold(d.jobs["H"], 0.0))
        d.offer("L", 0.0, 1, needs=["r2"])
        d.offer("H", 0.0, 1, needs=[("load", "shared")])
        d.offer("T", 0.0, 1, timing=True)
        self.assertEqual(gos(d.dispatch(0.0)), [])
        d.stuck("T", 1.0)
        d.stuck("L", 1.0)
        d.stuck("H", 2.0)
        found = d.cycle(2.0)
        self.assertIsNotNone(found)
        self.assertEqual(found[0], "H")

    def test_WC3_a_unit_with_a_backstop_starts_once_all_its_lanes_are_free(self):
        """A's twelve units end 3 s apart from t = 23. The wide unit of five lanes started at the
        third of them, with 14 lanes in use of 12; with a backstop it waits for the fifth."""
        for backstop, at, used in ((4, 35.0, 12), (0, 29.0, 14)):
            d = Warden(Settings(budget=12))
            d.hello("A", 0.0)
            d.hello("P", 0.0)
            for k in range(1, 13):
                d.offer("A", 0.0, k)
            d.dispatch(0.0)
            d.offer("P", 1.0, 100, w=5, backstop=backstop, sensitive=True)
            t, got = 1.0, None
            while got is None and t < 60:
                k = (t - 20) / 3
                if k in range(1, 13):
                    d.done("A", int(k), t)
                    d.offer("A", t, 100 + int(k))  # A always has more to run
                if ("P", 100) in gos(d.dispatch(t)):
                    got = (t, d.used)
                t += 0.25
            self.assertEqual(got, (at, used), backstop)

    def test_WC3_a_build_gives_back_all_the_lanes_a_backstop_waits_for(self):
        """The two lanes that may be lent were left out of what the build was to give back."""
        d = Warden(Settings(budget=12))
        d.hello("B", 0.0)
        d.hello("P", 0.0)
        d.offer("B", 0.0, 1, kind="build")
        for k in range(2, 13):
            d.offer("B", 0.0, k, kind="token", build="b1", of=1)
        d.dispatch(0.0)
        d.offer("P", 1.0, 100, w=10, backstop=9)
        t, got = 1.0, None
        while got is None and t < 40:
            msgs = d.dispatch(t)
            for m in msgs:
                if m[0] == "level":  # Drover brings the build to its level
                    out = [k for k, o in d.jobs["B"].grants.items() if o.kind == "token"]
                    for k in out[: max(0, len(out) - m[3])]:
                        d.done("B", k, t)
            if ("P", 100) in gos(msgs):
                got = t
            t += 0.25
        self.assertIsNotNone(got)
        self.assertLess(got, 10)
        self.assertLessEqual(d.used, 12)

    def test_WC3_no_lanes_are_kept_for_a_backstop_that_could_not_start(self):
        """The budget was lowered under it, to less than it wants: it waits, and holds up nobody."""
        d = Warden(Settings(budget=6))
        d.hello("A", 0.0)
        d.hello("P", 0.0)
        for k in range(1, 7):
            d.offer("A", 0.0, k)
        d.dispatch(0.0)
        d.offer("P", 1.0, 100, w=6, backstop=5)
        d.s.budget = 5
        for t in (2.0, 8.0, 9.0):
            d.dispatch(t)
        self.assertIsNone(d.keep)

    def test_DS3_a_waiting_unit_goes_before_a_later_job_s_hold_one_for_each_job(self):
        """Jobs that hold `afd` for their runs of 100 s come 50 s apart, and B's three units of
        20 s, which need it, have waited since the first. Every one of the jobs went before B."""
        d = Warden(Settings(budget=12))
        d.declare("afd")
        d.hello("B", 0.0)
        live, ends, order = {}, [], []
        for t in range(0, 700):
            for e in [e for e in ends if e[0] <= t]:
                ends.remove(e)
                if e[1] == "B":
                    d.done("B", e[2], float(t))
                else:
                    for n, h in live.pop(e[1]):
                        d.res[n].places.discard(h)
                    d.bye(e[1])
            if t % 50 == 0 and t < 250:
                d.want("A%d" % (t // 50 + 1), float(t), [("afd", "place")])
            for job in list(d.admits):
                holds = d.admit(job, float(t))
                if holds is not None:
                    live[job] = holds
                    d.hello(job, float(t))
                    order.append(job)
                    ends.append((t + 100, job, None))
            if t == 1:
                for k in (1, 2, 3):
                    d.offer("B", 1.0, k, needs=["afd"])
            for _, k in gos(d.dispatch(float(t))):
                order.append("B")
                ends.append((t + 20, "B", k))
        # One unit before A2, which A3 waited for too; the next before A4, which came after it.
        self.assertEqual(order, ["A1", "B", "A2", "A3", "B", "A4", "A5", "B"])

    def test_DS3_a_unit_that_could_not_start_keeps_no_job_from_its_hold(self):
        """Its other resource is held, its job is paused, or it came after the job asked."""
        for case in ("other need", "paused", "came later", "waits"):
            d = Warden(Settings(budget=12))
            d.declare("afd")
            d.declare("x")
            for j in "HXB":
                d.hello(j, 0.0)
            d.offer("H", 0.0, 1, needs=["afd"])
            d.offer("X", 0.0, 1, needs=["x"])
            d.dispatch(0.0)
            needs = ["afd", "x"] if case == "other need" else ["afd"]
            if case != "came later":
                d.offer("B", 1.0, 1, needs=needs)
            d.dispatch(1.0)
            d.want("A", 2.0, [("afd", "place")])
            if case == "came later":
                d.offer("B", 3.0, 1, needs=needs)
            d.dispatch(3.0)
            d.jobs["B"].paused = case == "paused"
            d.done("H", 1, 4.0)
            self.assertEqual(d.admit("A", 4.0) is None, case == "waits", case)

    def test_DS3_a_grant_not_used_is_no_unit_that_went_first(self):
        d = Warden(Settings(budget=12))
        d.declare("afd")
        for j in "HB":
            d.hello(j, 0.0)
        d.offer("H", 0.0, 1, needs=["afd"])
        d.dispatch(0.0)
        d.offer("B", 1.0, 1, needs=["afd"])
        d.offer("B", 1.0, 2, needs=["afd"])
        d.dispatch(1.0)
        d.want("A", 2.0, [("afd", "place")])
        d.done("H", 1, 3.0)
        self.assertEqual(gos(d.dispatch(3.0)), [("B", 1)])
        d.void("B", 1, 3.1)  # Drover withdrew it as the grant came
        self.assertIsNone(d.admit("A", 3.2))
        self.assertEqual(gos(d.dispatch(3.2)), [("B", 2)])
        d.done("B", 2, 4.0)
        self.assertIsNotNone(d.admit("A", 4.0))

    def test_WK4_a_unit_its_job_s_width_holds_back_keeps_no_job_from_a_free_resource(self):
        # The review of 0.29.0, WK-4: r stood free for as long as j1 ran.
        for mode in ("place", "shared"):
            with self.subTest(mode=mode):
                d = Warden(Settings(budget=8))
                d.declare("r")
                d.hello("J", 0.0, width=1)
                d.hello("K", 0.0)
                d.offer("K", 0.0, "k1", needs=["r"])
                d.offer("J", 0.0, "j1")
                self.assertEqual(len(gos(d.dispatch(0.0))), 2)
                d.offer("J", 0.5, "j2", needs=["r"])
                self.assertEqual(gos(d.dispatch(0.5)), [])
                d.want("B", 1.0, [("r", mode)])
                self.assertIsNone(d.admit("B", 1.0))
                d.done("K", "k1", 2.0)
                self.assertEqual(gos(d.dispatch(2.0)), [])  # j2: J is at its width
                self.assertIsNotNone(d.admit("B", 2.0))

    def test_DI7_a_job_that_waits_to_hold_a_resource_stops_new_shared_units(self):
        d = Warden(Settings())
        d.declare("gen")
        d.hello("r", 0.0)
        d.offer("r", 0.0, 1, needs=[("gen", "shared")])
        d.dispatch(0.0)
        d.want("w", 1.0, [("gen", "place")])
        self.assertIsNone(d.admit("w", 1.0))
        d.offer("r", 2.0, 2, needs=[("gen", "shared")])
        self.assertEqual(gos(d.dispatch(2.0)), [])  # behind the waiting job
        d.done("r", 1, 3.0)
        self.assertEqual([n for n, _ in d.admit("w", 3.0)], ["gen"])
        self.assertEqual(gos(d.dispatch(3.0)), [])  # w holds it for its run

    def test_DI7_a_job_that_waits_for_two_resources_stops_each_after_a_while(self):
        d = Warden(Settings())
        d.declare("x")
        d.declare("y")
        d.hello("u", 0.0)
        d.offer("u", 0.0, 1, needs=["x"], expect=5.0)
        d.dispatch(0.0)
        d.want("w", 0.5, [("x", "place"), ("y", "place")])
        self.assertIsNone(d.admit("w", 0.5))
        for t in range(1, 12):
            self.assertIsNone(d.admit("w", float(t)))
        # y is free, and the waiting job keeps it from another job's new unit.
        d.hello("o", 12.0)
        d.offer("o", 12.0, 1, needs=["y"])
        self.assertEqual(gos(d.dispatch(12.0)), [])
        d.done("u", 1, 13.0)
        self.assertEqual(sorted(n for n, _ in d.admit("w", 13.0)), ["x", "y"])

    def test_DI13_a_number_offered_again_is_refused(self):
        d = Warden(Settings())
        d.hello("a", 0.0)
        d.offer("a", 0.0, 1)
        d.dispatch(0.0)
        with self.assertRaises(KeyError):
            d.offer("a", 1.0, 1)


class Turns(unittest.TestCase):
    """A unit that waits for a resource is not overtaken without end (found with DS-10 of the
    review of 0.21.2). X's unit waits from 0.1 s; another unit is offered 5 s before each end."""

    def passes(self, offers, count=100, first="X", hello=()):
        """How many of the units that `offers(n)` names, (job, needs), go before X's."""
        d = Warden(Settings())
        d.declare("r1")
        d.declare("r2")
        for j in ("X",) + tuple(hello):
            d.hello(j, 0.0)
        d.offer(first, 0.0, 0, needs=["r1", "r2"], expect=10.0)
        self.assertEqual(gos(d.dispatch(0.0)), [(first, 0)])
        d.offer("X", 0.1, -1, needs=["r2"], expect=1.0)
        self.assertEqual(gos(d.dispatch(0.1)), [])
        holder = (first, 0)
        for n in range(1, count + 1):
            job, needs = offers(n)
            if job not in d.jobs:
                d.hello(job, n * 10.0 - 5)
            d.offer(job, n * 10.0 - 5, n, needs=needs, expect=10.0)
            self.assertEqual(gos(d.dispatch(n * 10.0 - 5)), [])
            d.done(holder[0], holder[1], n * 10.0)
            got = gos(d.dispatch(n * 10.0))
            if ("X", -1) in got:
                return n - 1
            self.assertEqual(len(got), 1)
            holder = got[0]
        return count

    def test_new_jobs_do_not_each_go_before_a_job_that_had_it_once(self):
        self.assertEqual(self.passes(lambda n: ("N%d" % n, ["r2"])), 0)

    def test_one_job_s_shared_units_do_not_keep_out_a_unit_that_waits_for_a_place(self):
        shared = [("r2", "shared")]
        self.assertLessEqual(self.passes(lambda n: ("Y", shared), hello=["Y"]), 1)

    def test_a_unit_of_two_resources_takes_none_that_is_another_s_turn(self):
        both = ["r1", "r2"]
        self.assertEqual(self.passes(lambda n: ("Y", both), first="Y", hello=["Y"]), 0)

    def test_two_units_that_would_each_take_the_other_s_turn_both_go(self):
        d = Warden(Settings())
        d.declare("r1")
        d.declare("r2")
        for j in "abh":
            d.hello(j, 0.0)
        # a had r1 last and b had r2, so each has the turn for the other one.
        d.offer("a", 0.0, 1, needs=["r1"])
        d.offer("b", 0.0, 1, needs=["r2"])
        d.dispatch(0.0)
        d.done("a", 1, 1.0)
        d.done("b", 1, 1.0)
        d.offer("h", 1.0, 1, needs=["r1", "r2"])
        self.assertEqual(gos(d.dispatch(1.0)), [("h", 1)])
        d.offer("b", 2.0, 2, needs=["r1", "r2"])
        d.offer("a", 3.0, 2, needs=["r1", "r2"])
        self.assertEqual(gos(d.dispatch(3.0)), [])
        d.done("h", 1, 4.0)
        self.assertEqual(gos(d.dispatch(4.0)), [("b", 2)])
        d.done("b", 2, 5.0)
        self.assertEqual(gos(d.dispatch(5.0)), [("a", 2)])


class TakenOver(unittest.TestCase):
    """Grants of an earlier Warden, taken as given (topics/replace-under-jobs.md)."""

    def warden(self, budget=4):
        d = Warden(Settings(budget=budget))
        d.declare("r")
        d.hello("a", 0.0)
        d.hello("b", 1.0)
        return d

    def test_a_resource_that_was_held_is_given_once_it_is_let_go(self):
        d = self.warden()
        self.assertEqual(d.take("a", 100.0, 7, 1, 30.0, needs=["r"]), [])
        d.offer("b", 100.0, 1, needs=["r"])
        self.assertEqual(gos(d.dispatch(100.0)), [])
        d.done("a", 7, 101.0)
        self.assertEqual(gos(d.dispatch(101.0)), [("b", 1)])

    def test_lanes_above_the_budget_are_taken_and_nothing_starts_until_enough_has_ended(self):
        d = self.warden(budget=2)
        for k in (1, 2, 3):
            self.assertEqual(d.take("a", 100.0, k, 1, 5.0), [])
        d.offer("b", 100.0, 1)
        self.assertEqual((d.used, gos(d.dispatch(100.0))), (3, []))
        d.done("a", 1, 101.0)
        self.assertEqual(gos(d.dispatch(101.0)), [])
        d.done("a", 2, 102.0)
        self.assertEqual(gos(d.dispatch(102.0)), [("b", 1)])

    def test_a_place_that_two_jobs_say_they_have_is_told(self):
        d = self.warden()
        self.assertEqual(d.take("a", 100.0, 1, 1, 5.0, needs=["r"]), [])
        self.assertEqual(d.take("b", 100.0, 1, 1, 5.0, needs=["r"]), ["r"])
        # Both run, whatever Warden thinks of it: neither is forgotten.
        self.assertEqual(d.used, 2)
        d.done("a", 1, 101.0)
        d.offer("a", 101.0, 2, needs=["r"])
        self.assertEqual(gos(d.dispatch(101.0)), [])

    def test_one_that_is_void_after_all_frees_what_it_had(self):
        d = self.warden()
        d.take("a", 100.0, 1, 2, 5.0, needs=["r"], expect=60.0)
        d.void("a", 1, 100.0)
        self.assertEqual((d.used, d.jobs["a"].charged), (0, 0.0))
        d.offer("b", 100.0, 1, needs=["r"])
        self.assertEqual(gos(d.dispatch(100.0)), [("b", 1)])

    def test_what_a_job_holds_for_its_run_is_its_own_again(self):
        d = self.warden()
        (held,) = d.hold([("r", "place")], d.jobs["a"], 100.0)
        d.offer("b", 100.0, 1, needs=["r"])
        self.assertEqual(gos(d.dispatch(100.0)), [])
        d.res["r"].places.discard(held[1])
        self.assertEqual(gos(d.dispatch(101.0)), [("b", 1)])


if __name__ == "__main__":
    unittest.main()
