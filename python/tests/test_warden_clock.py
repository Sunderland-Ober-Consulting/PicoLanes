"""Warden's decisions over time, on a set clock (the review of 0.17.2, TE4; the owner,
2026-12-14: "A: Warden first"). Each test drives Warden's own server with messages and moves
its clock (`virtual.py`): no pipe, no process, no sleep. The tests of the real thing that each
of these comes from keep what only processes show (`test_warden.py`).

The constants are Warden's own: a set clock costs nothing for a wait of 300 s."""

import os
import sys
import unittest
from unittest import mock

# Warden runs only on Windows (the owner, 2026-12-26): off it this module is one skip, before it
# imports what has no other platform.
if sys.platform != "win32":
    raise unittest.SkipTest("Warden runs only on Windows")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from lanebase import launchers  # noqa: E402
from virtual import Virtual  # noqa: E402
from warden import answers, connections  # noqa: E402
from warden import server as serving  # noqa: E402
from warden import waits as waiting  # noqa: E402

DEV = [{"name": "dev", "scope": "machine"}]


class Case(unittest.TestCase):
    budget = 4
    kw = {}

    def setUp(self):
        self.w = Virtual(budget=self.budget, **self.kw)
        self.addCleanup(self.w.close)

    def state(self):
        return self.w.state()

    def job_state(self, name):
        for job in self.state()["jobs"]:
            if job["name"].endswith(":" + name):
                return job
        return None

    def granted(self, client):
        return [m["k"] for m in client.all("go")]

    def holder(self, name="a"):
        """A job that has one unit running, which holds `dev`."""
        c, proc = self.w.job(name, resources=DEV)
        self.w.say_to(
            c, t="offer", units=[{"k": 1, "unit": name + "0", "needs": [["dev", "place"]]}]
        )
        self.assertEqual(self.granted(c), [1])
        return c, proc

    def assertFreed(self):
        state = self.state()
        self.assertEqual((state["jobs"], state["used"]), ([], 0))
        # What it held is free for the next job.
        c, _ = self.holder("next")
        self.w.say_to(c, t="done", k=1, result="pass")
        self.w.say_to(c, t="bye")


class SecondHello(Case):
    def test_a_connection_has_one_job(self):
        # The review of 0.17.2, SE10: the first job stood as connected for ever, with what it held.
        c, proc = self.holder()
        job = {"project": "p", "job": "again", "pid": proc.pid}
        self.w.say_to(c, t="hello", v="proto-1", job=job)
        self.assertEqual([j["name"] for j in self.state()["jobs"]], ["p:a"])
        self.assertTrue(self.w.said("has one job"), self.w.lines)
        # Its connection is ended, and it goes the way of any job that lost it.
        self.assertFalse(self.job_state("a")["connected"])
        proc.exited = True
        self.w.run(1.0)
        self.assertFreed()


class KeptLanes(Case):
    """Who is let through on a lane kept for a wide unit, by Warden's own history (the owner,
    2026-12-30: "Use the history"). The rule itself: `sim/test_scenarios.py`."""

    def let_through(self, *walls, **said):
        a, _ = self.w.job("a")
        self.w.say_to(a, t="offer", units=[{"k": k, "unit": "a%d" % k} for k in range(4)])
        self.assertEqual(len(self.granted(a)), 4)
        wide, _ = self.w.job("wide")
        self.w.say_to(wide, t="offer", units=[{"k": 1, "unit": "w", "w": 4}])
        self.w.run(7.0)  # past the time that a wide unit waits before lanes are kept for it
        small, _ = self.w.job("small")
        (job,) = (j for j in self.w.jobs.values() if j.name.endswith(":small"))
        for wall in walls:
            self.w.times.passed(job.key + ("s",), wall)
        self.w.times.passed(job.key + ("another",), 0.5)
        self.w.say_to(a, t="done", k=0, result="pass", wall=7.0)
        self.w.say_to(small, t="offer", units=[dict({"k": 1, "unit": "s"}, **said)])
        self.w.run(0.5)
        self.assertEqual(self.granted(wide), [])
        return self.granted(small) == [1]

    def test_a_unit_that_was_short_before_is(self):
        self.assertTrue(self.let_through(0.5, 0.6, 9.0))  # the middle one of its runs counts

    def test_a_unit_that_was_long_before_is_not(self):
        self.assertFalse(self.let_through(9.0, 9.5, 0.5))

    def test_a_unit_that_never_ran_is_not(self):
        self.assertFalse(self.let_through())

    def test_what_its_list_says_comes_first(self):
        self.assertFalse(self.let_through(0.5, expect=20.0))


class Back(Case):
    """A Warden that has its jobs from another waits for them (`swap.py`)."""

    def expect(self, *names):
        self.w.swap.expect(
            [
                {
                    "id": "J-%d" % (70 + i),
                    "name": "p:" + n,
                    "pid": 700 + i,
                    "began": None,
                    "temp": None,
                }
                for i, n in enumerate(names)
            ]
        )

    def back(self, i, age, grants=(), needs=()):
        c = self.w.connect("c%d" % i)
        self.w.say_to(
            c,
            t="hello",
            v="proto-1",
            moves=True,
            age=age,
            job={"project": "p", "job": "j%d" % i, "pid": 700 + i},
            resources=[{"name": "r", "count": 1, "scope": "machine"}],
            needs=list(needs),
            resume={"id": "J-%d" % (70 + i), "since": age, "grants": list(grants)},
        )
        return c

    def offer(self, c, k, **more):
        self.w.say_to(c, t="offer", units=[dict({"k": k, "unit": "u%d" % k, "w": 1}, **more)])

    def test_nothing_is_granted_until_all_are_back_and_the_oldest_comes_first(self):
        self.expect("a", "b")
        b = self.back(1, age=50.0)
        self.offer(b, 1)
        self.w.run(5)
        self.assertEqual(b.all("go"), [])
        fresh = self.w.connect("fresh")  # nor is a new job let in
        job = {"project": "p", "job": "new", "pid": 900}
        self.w.say_to(fresh, t="hello", v="proto-1", job=job)
        self.assertIsNone(fresh.last("welcome"))
        self.back(0, age=100.0)
        self.assertEqual([m["k"] for m in b.all("go")], [1])
        self.assertTrue(fresh.last("welcome"))
        self.assertEqual([j["id"] for j in self.w.state()["jobs"]], ["J-70", "J-71", "J-1"])

    def test_one_whose_process_has_gone_is_not_waited_for(self):
        self.expect("a", "b")
        b = self.back(1, age=50.0)
        self.offer(b, 1)
        self.w.procs.by_pid[700].exit()
        self.w.run(1)
        self.assertEqual([m["k"] for m in b.all("go")], [1])
        self.assertTrue(self.w.said("J-70 (p:a) has exited and did not come back"), self.w.lines)

    def test_one_that_does_not_come_is_ended_after_the_grace(self):
        self.expect("a", "b")
        b = self.back(1, age=50.0)
        self.offer(b, 1)
        self.w.run(serving.GRACE - 1)
        self.assertEqual(b.all("go"), [])
        self.assertIsNone(self.w.procs.by_pid[700].ended)
        self.w.run(2)
        self.assertEqual(self.w.procs.by_pid[700].ended, serving.ENDED)
        self.assertEqual([m["k"] for m in b.all("go")], [1])

    def test_what_two_say_they_have_is_said_and_neither_is_ended(self):
        self.expect("a", "b")
        g = {"k": 5, "unit": "u5", "w": 1, "got": 1, "ran": 3.0, "needs": [["r", "place"]]}
        a, b = self.back(0, 100.0, [g]), self.back(1, 50.0, [g])
        self.assertTrue(self.w.said("says that u5 has r, which another job has too"), self.w.lines)
        self.assertEqual([j["running"] for j in self.w.state()["jobs"]], [["u5"], ["u5"]])
        self.assertTrue(a.last("welcome") and b.last("welcome"))

    def test_one_that_is_not_waited_for_is_refused(self):
        self.expect("a")
        c = self.back(3, age=1.0)
        self.assertIn("J-73 is not waited for", c.last("no")["why"])
        self.back(0, age=1.0)
        c = self.back(0, age=1.0)  # nor one that has come already
        self.assertIn("J-70 is not waited for", c.last("no")["why"])


@unittest.skipUnless(launchers.WORKS, "launchers are looked for on a 64-bit Windows")
class Launchers(Case):
    """Warden looks for the install manager's launchers for the Drovers that ask."""

    class Keeper:
        def __init__(self):
            self.tell, self.asked = None, 0

        def listen(self, who, tell, fault):
            self.tell = tell
            self.asked += 1

        def unlisten(self, who):
            self.tell = None

    def setUp(self):
        super().setUp()
        self.w.keeper = self.keeper = self.Keeper()

    def test_those_that_ask_are_told_of_each_and_the_looking_ends_with_them(self):
        old, _ = self.w.job("old")
        self.assertIs(old.last("welcome")["launchers"], False)
        self.assertIsNone(self.keeper.tell)
        a, _ = self.w.job("a", launchers=True, moves=True)
        b, _ = self.w.job("b", launchers=True)
        self.assertIs(a.last("welcome")["launchers"], True)
        self.keeper.tell(5, 4)
        self.w.run(1)
        for c in (a, b):
            self.assertEqual(c.all("launcher"), [{"t": "launcher", "pid": 5, "parent": 4}])
        self.assertEqual(old.all("launcher"), [])
        self.w.say_to(a, t="bye")
        self.assertIsNotNone(self.keeper.tell)
        self.assertEqual(self.keeper.asked, 1)  # not for each job
        self.w.say_to(b, t="bye")
        self.assertIsNone(self.keeper.tell)

    def test_moving_is_the_last_word(self):
        a, _ = self.w.job("a", launchers=True, moves=True)
        self.w.say_to(self.w.connect("w2"), t="replace", release="9.0.0", pid=1)
        self.assertEqual(a.got[-1], {"t": "moving"})
        self.keeper.tell(5, 4)
        self.w._drain()
        self.assertEqual(a.got[-1], {"t": "moving"})

    def test_what_is_no_answer_is_refused(self):
        a, _ = self.w.job("a", launchers=1)
        self.assertIn("`launchers` is true or false, not 1", a.got[-1]["why"])


class Grace(Case):
    """A Drover whose connection is gone has `grace` seconds to exit by itself; then its process
    is ended, and what it held is free once it is seen to have exited. From
    `test_warden.Hung`, which keeps the end of the real process and its child."""

    def test_a_lost_job_keeps_what_it_has_and_is_ended_after_the_grace(self):
        c, proc = self.holder()
        self.w.lose(c)
        self.assertTrue(self.w.said("J-1 (p:a) lost its connection; process"), self.w.lines)
        self.w.run(10)
        job = self.job_state("a")
        self.assertEqual((job["connected"], job["lanes"]), (False, 1))
        self.assertEqual(job["ends_in"], serving.GRACE - 10)
        self.w.run(serving.GRACE - 10 - serving.TICK)
        self.assertIsNone(proc.ended)
        self.w.run(serving.TICK)
        self.assertEqual(proc.ended, serving.ENDED)
        self.assertTrue(
            self.w.said(
                "did not exit within 30 s of losing its connection; process 100001 was ended"
            ),
            self.w.lines,
        )
        self.w.run(serving.TICK)
        self.assertFreed()

    def test_a_lost_job_whose_process_exits_is_free_at_the_next_look(self):
        c, proc = self.holder()
        self.w.lose(c)
        self.w.run(5)
        proc.exit()
        self.w.run(serving.TICK)
        self.assertIsNone(proc.ended)
        self.assertTrue(self.w.said("J-1 (p:a) has exited; what it held is free"), self.w.lines)
        self.assertFreed()

    def test_a_lost_job_whose_process_had_exited_is_free_at_once(self):
        c, proc = self.holder()
        proc.exit()
        self.w.lose(c)
        self.assertEqual(self.state()["jobs"], [])
        self.assertIsNone(proc.ended)

    # What a lost job only waited for holds up nobody (the review of 0.21.2, WC-5): nothing
    # more of it can start, and others waited behind it until its process was gone.

    def running(self, name, n, **more):
        """A job with `n` units of one lane running."""
        c, proc = self.w.job(name, **more)
        self.w.say_to(c, t="offer", units=[{"k": k, "unit": "u%d" % k} for k in range(n)])
        self.assertEqual(self.granted(c), list(range(n)))
        return c, proc

    def test_a_drover_from_before_0_22_has_its_width_as_a_bound(self):
        # It sends the same `hello`, takes `budget` for its width, and is sent no `block`.
        self.running("a", 2)
        c, _ = self.w.job("c", width=3)
        self.assertEqual(c.all("welcome")[0]["budget"], 3)
        d, _ = self.w.job("d")
        self.w.say_to(d, t="offer", units=[{"k": 1, "unit": "d1"}])
        self.assertEqual(self.granted(d), [1])  # nobody waits for three lanes to be free
        self.w.say_to(c, t="offer", units=[{"k": k, "unit": "c%d" % k} for k in range(5)])
        self.w.run(1)
        self.assertLessEqual(len(self.granted(c)), 3)
        self.assertEqual(c.all("block"), [])

    def test_a_lost_job_s_request_for_its_run_stops_nobody(self):
        a, _ = self.w.job("a", resources=DEV)
        shared = [["dev", "shared"]]
        self.w.say_to(a, t="offer", units=[{"k": 1, "unit": "a1", "needs": shared}])
        b, _ = self.w.job("b", resources=DEV, needs=[{"name": "dev"}])
        c, _ = self.w.job("c", resources=DEV)
        self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "c1", "needs": shared}])
        self.w.run(5)
        self.assertFalse(self.job_state("b")["welcomed"])
        self.assertEqual(self.granted(c), [])  # `b` is to have it first
        self.w.lose(b)
        self.assertEqual(self.granted(c), [1])

    def test_a_lost_job_s_build_wants_no_more_lanes(self):
        self.w.d.s.budget = 6
        builds = []
        for name, tokens in (("a", 1), ("b", 5)):
            c, _ = self.w.job(name)
            units = [{"k": 0, "unit": "x"}]
            units += [{"k": k, "token": "x", "with": 0} for k in range(1, tokens + 1)]
            self.w.say_to(c, t="offer", units=units)
            builds.append(c)
        self.w.run(1)
        # What `b` may have beside its unit: an even share, three lanes, since a build that runs
        # counts as wanting more; and all that `a` leaves once nothing more of `a` can start.
        b = builds[1]
        self.assertEqual(b.all("level")[-1]["most"], 2)
        self.w.lose(builds[0])
        self.assertEqual(b.all("level")[-1]["most"], 3)
        self.assertEqual(self.job_state("a")["lanes"], 2)


class Used(Case):
    """The CPU time a job's units have used, of those that run too (the owner, 2026-12-30)."""

    def cpu(self):
        return self.job_state("a")["cpu"]

    def test_what_runs_counts_as_its_drover_last_said(self):
        c, _ = self.w.job("a")
        self.w.say_to(c, t="offer", units=[{"k": k, "unit": "u%d" % k} for k in (1, 2, 3)])
        self.assertIsNone(self.cpu())
        self.w.say_to(c, t="ping", key="p1", cpu=[[1, 4.0], [2, 0.5]])
        self.assertEqual(self.cpu(), 4.5)
        # One that ends is counted once, by what its `done` says.
        self.w.say_to(c, t="done", k=1, result="pass", wall=6.0, cpu=5.0)
        self.assertEqual(self.cpu(), 5.5)
        self.w.say_to(c, t="void", k=2)
        self.assertEqual(self.cpu(), 5.0)
        # A `k` that no longer runs is not counted, and a ping with none leaves none.
        self.w.say_to(c, t="ping", key="p2", cpu=[[1, 9.0], [3, 2.0]])
        self.assertEqual(self.cpu(), 7.0)
        self.w.say_to(c, t="ping", key="p3")
        self.assertEqual(self.cpu(), 5.0)
        self.assertEqual([m["key"] for m in c.all("pong")], ["p1", "p2", "p3"])

    def test_a_ping_that_says_it_wrong_is_refused(self):
        from warden import messages

        for bad in ("x", {"1": 2.0}, [[1]], [[1, -1.0]], [["1", 2.0]], [[1, None]]):
            self.assertIn("`cpu`", messages.problem({"t": "ping", "cpu": bad}), bad)
        for good in ({}, {"cpu": None}, {"cpu": []}, {"cpu": [[1, 2.5]]}):
            self.assertIsNone(messages.problem(dict({"t": "ping", "key": "p1"}, **good)))


class Silence(Case):
    """A Drover that has pinged and then sends nothing, its connection whole: shown after
    `SILENCE_SHOWN` (or half its `silence`), ended after `silence` (design-server 8.2). From
    `test_warden.Silent`, which keeps the exit code of the real process."""

    def pinged(self, n=3, every=0.2):
        c, proc = self.holder()
        for i in range(n):
            self.w.say_to(c, t="ping", key=i)
            self.w.run(every)
        return c, proc

    def test_a_drover_that_pinged_and_sends_nothing_is_shown_and_then_ended(self):
        c, proc = self.pinged()
        self.w.run(serving.SILENCE_SHOWN - 1)
        self.assertFalse(self.w.said("has sent nothing for"), self.w.lines)
        self.assertIsNone(self.job_state("a")["silent"])  # shown only once it is said
        self.w.run(1)
        job = self.job_state("a")
        self.assertTrue(job["connected"])
        self.assertGreaterEqual(job["silent"], serving.SILENCE_SHOWN)
        self.assertEqual(job["ends_in"], round(serving.SILENCE - job["silent"], 1))
        self.assertTrue(
            self.w.said("J-1 (p:a) has sent nothing for 60 s, with its connection whole"),
            self.w.lines,
        )
        from drover.link import status_text

        lines = status_text(self.state())
        self.assertTrue(
            any(
                "has sent nothing for" in line and "Warden ends its process in" in line
                for line in lines
            ),
            lines,
        )
        self.w.run(serving.SILENCE - serving.SILENCE_SHOWN - 1)
        self.assertIsNone(proc.ended)
        self.w.run(1)
        self.assertEqual(proc.ended, serving.ENDED)
        self.assertTrue(
            self.w.said(
                "sent nothing for 300 s, with its connection whole; process 100001 was ended"
            ),
            self.w.lines,
        )
        # Its connection ends with its process; what it held is then free.
        self.assertEqual(len(self.state()["jobs"]), 1)
        self.w.lose(c)
        self.assertFreed()

    def test_a_short_silence_is_shown_at_half_of_it(self):
        self.w.silence = 40.0
        c, proc = self.pinged()
        self.w.run(19)
        self.assertFalse(self.w.said("has sent nothing for"), self.w.lines)
        self.w.run(1)
        self.assertTrue(self.w.said("has sent nothing for 20 s"), self.w.lines)
        self.w.run(20)
        self.assertEqual(proc.ended, serving.ENDED)

    def test_a_drover_that_never_pinged_is_not_judged(self):
        # A Drover before release 0.7.1 sends no ping: its silence means nothing.
        c, proc = self.holder()
        self.w.run(3 * serving.SILENCE)
        job = self.job_state("a")
        self.assertEqual((job["silent"], job["ends_in"], job["lanes"]), (None, None, 1))
        self.assertIsNone(proc.ended)
        self.assertFalse(self.w.said("sent nothing"), self.w.lines)

    def test_no_silence_ends_a_drover_when_the_setting_is_null(self):
        self.w.silence = None
        c, proc = self.pinged()
        self.w.run(3 * serving.SILENCE)
        self.assertIsNone(self.job_state("a")["silent"])
        self.assertIsNone(proc.ended)
        self.assertFalse(self.w.said("sent nothing"), self.w.lines)

    def test_a_job_whose_drover_pings_is_not_ended(self):
        # Drover pings every 5 s (`drover/session.py`); any message is a word as well.
        c, proc = self.pinged()
        for i in range(int(3 * serving.SILENCE / 5)):
            self.w.say_to(c, t="ping", key=i)
            self.w.run(5)
        self.assertIsNone(proc.ended)
        self.assertFalse(self.w.said("sent nothing"), self.w.lines)
        self.assertIsNone(self.job_state("a")["silent"])

    def test_a_gap_in_wardens_own_clock_is_nobodys_silence(self):
        # Warden itself does not look for longer than CLOCK_GAP (the machine slept, a debugger,
        # slow file work): that time is left out, and the end comes that much later.
        c, proc = self.pinged()
        self.w.run(100)
        gap = 50.0
        self.assertGreater(gap, serving.CLOCK_GAP)
        self.w.run(gap, step=gap)
        self.assertLess(self.job_state("a")["silent"], 101)
        self.w.run(serving.SILENCE - 100 - 1)
        self.assertIsNone(proc.ended)
        self.w.run(gap)
        self.assertEqual(proc.ended, serving.ENDED)

    def test_a_gap_no_longer_than_the_clock_gap_is_silence(self):
        c, proc = self.pinged()
        self.w.run(100)
        self.w.run(serving.CLOCK_GAP, step=serving.CLOCK_GAP)
        self.assertGreaterEqual(self.job_state("a")["silent"], 100 + serving.CLOCK_GAP)


class Admitted(Case):
    """Jobs that hold something for their whole run are given it in the order they came."""

    WANTS = [{"name": "dev"}]

    def test_a_new_job_does_not_take_what_an_older_one_waits_for(self):
        # The review of 0.21.2, WC-6: what `a` held comes free by a message, and a new job's
        # `hello` is read before Warden's next pass. It had `dev` at once, and `b` waited on.
        for how in ("bye", "done", "lost"):
            with self.subTest(how=how):
                a, proc = self.holder()
                b, _ = self.w.job("b", resources=DEV, needs=self.WANTS)
                self.w.run(5)
                self.assertFalse(self.job_state("b")["welcomed"])
                if how == "lost":
                    proc.exit()
                    self.w._handle(a, None)
                else:
                    self.w._handle(a, {"t": how, "k": 1, "result": "pass"})
                c, _ = self.w.job("c", resources=DEV, needs=self.WANTS)
                got = [self.job_state(n)["welcomed"] for n in "bc"]
                self.assertEqual(got, [True, False])
                # And `c` has it next.
                self.w.say_to(b, t="bye")
                self.assertTrue(self.job_state("c")["welcomed"])
                for client in (c, a) if how == "done" else (c,):
                    self.w.say_to(client, t="bye")

    def test_a_new_job_takes_what_an_older_one_cannot_use_yet(self):
        # `b` waits for `other` as well, which `a` holds: `dev` does not stand idle for it.
        both = DEV + [{"name": "other", "scope": "machine"}]
        self.w.job("a", resources=both, needs=[{"name": "other"}])
        self.w.job("b", resources=both, needs=[{"name": "dev"}, {"name": "other"}])
        self.w.job("c", resources=both, needs=self.WANTS)
        got = [self.job_state(n)["welcomed"] for n in "abc"]
        self.assertEqual(got, [True, False, True])

    def test_a_new_job_that_will_not_wait_is_refused_behind_an_older_one(self):
        a, _ = self.holder()
        self.w.job("b", resources=DEV, needs=self.WANTS)
        self.w._handle(a, {"t": "bye"})
        c, _ = self.w.job("c", resources=DEV, needs=[{"name": "dev", "wait": False}])
        self.assertTrue(self.job_state("b")["welcomed"])
        self.assertEqual([m["why"] for m in c.all("no")], ["busy"])


class Spinner:
    """A spinner's process, as the test has it: the last word it was told, and its end."""

    def __init__(self):
        self.stdin, self.word, self.ended = self, None, False

    def write(self, line):
        self.word = line.decode().strip()

    def flush(self):
        pass

    def close(self):
        pass

    def poll(self):
        return 1 if self.ended else None

    def kill(self):
        self.ended = True

    def wait(self, timeout=None):
        return 1


class Busywork(Case):
    """When Warden starts, rests and ends its spinners (`warden/load.py`). What a real one does
    is in `test_warden.Busywork`."""

    budget = 2
    kw = {"load": 6}

    def setUp(self):
        super().setUp()
        self.started = []
        self.w.spinners._start = self.start

    def start(self):
        self.started.append(Spinner())
        return self.started[-1]

    def words(self):
        return [None if p.ended else p.word for p in self.started]

    def offer(self, client, k):
        needs = [["system-load", "shared"]]
        self.w.say_to(client, t="offer", units=[{"k": k, "unit": "u%d" % k, "needs": needs}])
        self.assertIn(k, self.granted(client))

    def test_units_that_ask_for_the_load_one_after_another_have_the_same_spinners(self):
        # The review of 0.21.2, WC-7: Drover's `done` and its next `offer` are two messages, with a
        # pass between them in which nothing holds the load. Every spinner was ended there, and as
        # many were started for the next unit, on the loop that grants every job's lanes.
        c, _ = self.w.job("a")
        for k in range(1, 6):
            self.offer(c, k)
            self.assertEqual(self.words(), ["spin"] * 5)
            self.w.run(1)
            self.w.say_to(c, t="done", k=k, result="pass")
            # Let go, they rest in the same pass, and the lanes are the settings' again.
            self.assertEqual(self.words(), ["rest"] * 5)
            load = self.state()["load"]
            self.assertEqual((load["held"], load["spinning"]), (False, 0))
            self.assertEqual(self.state()["budget"], 2)
            self.w.run(serving.SPINNERS_KEPT - 1)

    def test_the_spinners_are_ended_a_while_after_the_load(self):
        c, _ = self.w.job("a")
        self.offer(c, 1)
        self.w.say_to(c, t="done", k=1, result="pass")
        self.w.run(serving.SPINNERS_KEPT - 1)
        self.assertEqual(self.words(), ["rest"] * 5)
        self.w.run(1)
        self.assertEqual(self.words(), [None] * 5)
        self.assertEqual(self.w.spinners.procs, [])
        # And the next load has its own, for as long as it is held.
        self.offer(c, 2)
        self.w.run(3 * serving.SPINNERS_KEPT)
        self.assertEqual(self.words(), [None] * 5 + ["spin"] * 5)


class NotReading(Case):
    """A client that reads nothing while a message waits for it: shown after `NOT_READING`,
    its connection closed after `NOT_READING_CLOSE` more, and then it is a job that lost its
    connection (design-server 8.1). From `test_warden.NotReading`, which keeps the real pipe:
    that Warden is not held up by a client that does not read."""

    def test_a_drover_that_does_not_read_is_shown_closed_and_ended(self):
        c, proc = self.w.job("deaf")
        self.w.stop_reading(c)
        self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "u"}])
        self.assertEqual(self.granted(c), [])  # the `go` waits to be read
        self.assertIsNone(self.job_state("deaf")["not_reading"])
        # Another job runs meanwhile.
        n, _ = self.w.job("n")
        self.w.say_to(n, t="offer", units=[{"k": 1, "unit": "n0"}])
        self.assertEqual(self.granted(n), [1])
        self.w.say_to(n, t="done", k=1, result="pass")
        self.w.say_to(n, t="bye")
        self.w.run(connections.NOT_READING - 1)
        self.assertFalse(self.w.said("is not reading"), self.w.lines)
        self.w.run(1)
        self.assertTrue(self.job_state("deaf")["not_reading"])
        self.assertTrue(
            self.w.said("J-1 (p:deaf) is not reading: a message has waited 60 s"), self.w.lines
        )
        self.w.run(connections.NOT_READING_CLOSE - 1)
        self.assertFalse(self.w.said("its connection is closed"), self.w.lines)
        self.w.run(1)
        self.assertTrue(
            self.w.said(
                "J-1 (p:deaf) has not read for 120 s, with 1 message(s) "
                "more waiting for it; its connection is closed"
            ),
            self.w.lines,
        )
        self.assertFalse(self.job_state("deaf")["connected"])
        self.w.run(serving.GRACE)
        self.assertEqual(proc.ended, serving.ENDED)
        self.w.run(serving.TICK)
        self.assertEqual(self.state()["jobs"], [])

    def test_a_client_that_reads_again_is_said_to(self):
        c, proc = self.w.job("slow")
        self.w.stop_reading(c)
        self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "u"}])
        self.w.run(connections.NOT_READING)
        self.assertTrue(self.w.said("is not reading"), self.w.lines)
        self.w.read(c)
        self.assertEqual(self.granted(c), [1])
        self.w.run(serving.TICK)
        self.assertTrue(self.w.said("J-1 (p:slow) reads again"), self.w.lines)
        self.assertIsNone(self.job_state("slow")["not_reading"])
        self.w.run(connections.NOT_READING_CLOSE)
        self.assertTrue(self.job_state("slow")["connected"])


class Cycle(Case):
    """Jobs that each hold for their whole run what another's unit waits for: the units on
    offer of the job whose `stuck` came last are refused (design-server 5). From
    `test_warden.Cycle`, whose jobs are real."""

    budget = 6
    BOTH = [{"name": "x", "scope": "machine"}, {"name": "y", "scope": "machine"}]

    def holder_of(self, name, holds):
        c, proc = self.w.job(
            name, resources=self.BOTH, needs=[{"name": holds, "wait": True, "mode": "exclusive"}]
        )
        return c, proc

    def wants(self, c, name, what):
        self.w.say_to(
            c, t="offer", units=[{"k": 1, "unit": name + "-next", "needs": [[what, "place"]]}]
        )

    def crossed(self):
        """Two jobs, each holding for its run what the other's unit on offer needs."""
        a, _ = self.holder_of("a", "x")
        b, _ = self.holder_of("b", "y")
        self.wants(a, "a", "y")
        self.wants(b, "b", "x")
        return a, b

    def test_two_jobs_that_each_hold_what_the_other_waits_for_one_is_refused(self):
        a, b = self.crossed()
        self.assertEqual((self.granted(a), self.granted(b)), ([], []))
        self.w.say_to(a, t="stuck")
        self.w.run(1)
        self.assertEqual((a.all("no"), b.all("no")), ([], []))
        self.w.say_to(b, t="stuck")
        self.assertEqual(a.all("no"), [])
        no = b.last("no")
        self.assertEqual((no["k"], no["why"]), (1, "cycle"), b.got)
        said = " ".join(no["cycle"])
        self.assertIn("holds x, waits for y", said)
        self.assertIn("holds y, waits for x", said)
        self.assertEqual(len(self.w.said("a cycle of jobs")), 1, self.w.lines)
        # The refused job ends; the other's unit then runs.
        self.w.say_to(b, t="bye")
        self.assertEqual(self.granted(a), [1])

    def test_the_job_whose_stuck_came_last_is_refused_whichever_it_is(self):
        a, b = self.crossed()
        self.w.say_to(b, t="stuck")
        self.w.run(7)
        self.w.say_to(a, t="stuck")
        self.assertEqual((a.last("no") or {}).get("why"), "cycle", a.got)
        self.assertEqual(b.all("no"), [])

    def test_a_job_that_waits_for_a_holder_that_is_running_is_not_refused(self):
        a, _ = self.w.job(
            "a", resources=self.BOTH, needs=[{"name": "x", "wait": True, "mode": "exclusive"}]
        )
        self.w.say_to(a, t="offer", units=[{"k": 1, "unit": "a0"}])
        self.assertEqual(self.granted(a), [1])  # running: it is not stuck
        b, _ = self.holder_of("b", "y")
        self.wants(b, "b", "x")
        self.w.say_to(b, t="stuck")
        self.w.run(60)
        self.assertEqual(b.all("no"), [])
        self.assertFalse(self.w.said("a cycle of jobs"), self.w.lines)


class Monitors(Case):
    """A monitor is sent the state once, then what changed in batches, each `every` seconds
    at most, and nothing while nothing changes (spec/monitor.md). From `test_warden.Watching`,
    which keeps the real pipe and the monitor programs."""

    def watch(self, every):
        m = self.w.connect("monitor")
        self.w.say_to(m, t="watch", v="0.20", every=every)
        self.assertEqual((m.got[0]["t"], m.got[0]["every"]), ("state", every))
        return m

    def events(self, m):
        return [ev for b in m.all("events") for ev in b["events"]]

    def test_a_unit_that_begins_and_ends_inside_one_batch_is_still_said(self):
        m = self.watch(3.0)
        c, _ = self.w.job("s")
        self.w.say_to(c, t="offer", units=[{"k": i, "unit": "s%d" % i} for i in range(1, 5)])
        self.w.run(0.5)
        for k in range(1, 5):
            self.w.say_to(c, t="done", k=k, result="pass", wall=0.5)
        self.w.say_to(c, t="bye")
        self.assertEqual(m.all("events"), [])  # not yet: one batch each 3 s
        self.w.run(3.0)
        self.assertEqual(len(m.all("events")), 1)
        events = self.events(m)
        went = {ev["k"]: ev for ev in events if ev["e"] == "go"}
        done = {ev["k"]: ev for ev in events if ev["e"] == "done"}
        self.assertEqual(sorted(ev["unit"] for ev in went.values()), ["s1", "s2", "s3", "s4"])
        self.assertEqual(set(went), set(done))
        for k, ev in went.items():
            self.assertEqual((len(ev["rows"]), ev["w"]), (1, 1), ev)
            self.assertLessEqual(ev["rows"][0], 4)
            self.assertEqual((done[k]["unit"], done[k]["result"]), (ev["unit"], "pass"))
            self.assertEqual(done[k]["at"] - ev["at"], 0.5)
        gone = [ev for ev in events if ev["e"] == "job" and "gone" in ev]
        self.assertEqual([(ev["gone"], ev["done"]) for ev in gone], [("over", 4)])

    def test_the_batches_come_each_every_seconds_and_not_sooner(self):
        m = self.watch(2.0)
        c, _ = self.w.job("s")
        n = 0
        for i in range(1, 9):
            self.w.say_to(c, t="offer", units=[{"k": i, "unit": "s%d" % i}])
            self.w.run(0.5)
            self.w.say_to(c, t="done", k=i, result="pass", wall=0.5)
            self.w.run(0.5)
            if i % 2 == 0:
                n += 1
            self.assertEqual(len(m.all("events")), n, i)

    def test_nothing_is_sent_while_nothing_changes(self):
        m = self.watch(0.1)
        self.w.run(600)
        self.assertEqual([x["t"] for x in m.got], ["state"])
        # A monitor is no job: the state has none, and Warden holds nothing for it.
        self.assertEqual((self.state()["jobs"], len(self.w.monitors.watchers)), ([], 1))
        self.w.lose(m)
        self.assertEqual(
            (self.w.monitors.watchers, self.w.monitors.said, self.w.monitors.events), ({}, None, [])
        )

    def test_a_young_warden_that_stops_sends_its_monitors_the_last_batch(self):
        # The last batch is due at once, however short a time Warden has been up: its clock
        # begins at 0 (`warden/clock.py`).
        m = self.watch(5.0)
        self.w.run(0.5)
        c, _ = self.w.job("a")
        self.w.monitors.farewell()
        events = self.events(m)
        self.assertEqual([ev["e"] for ev in events][-1], "warden", events)
        self.assertTrue(events[-1]["exiting"])
        self.assertTrue(any(ev["e"] == "job" for ev in events), events)


class Record(Case):
    """What ran, asked of Warden afterwards (spec/monitor.md section 8). From
    `test_warden.Past`, which keeps the real monitor program and Drover's jobs."""

    budget = 3

    def test_the_lanes_in_use_by_job_in_steps(self):
        m = self.w.connect("asks")
        t0 = self.state()["at"]
        a, _ = self.w.job("a")
        b, _ = self.w.job("b")
        self.w.say_to(b, t="offer", units=[{"k": 0, "unit": "b0"}])
        self.w.say_to(a, t="offer", units=[{"k": i, "unit": "a%d" % i} for i in range(3)])
        self.assertEqual((self.granted(a), self.granted(b)), ([0, 1], [0]))
        self.w.run(0.3)
        self.w.say_to(b, t="done", k=0, result="pass", wall=0.3)
        self.w.say_to(b, t="bye")
        self.assertEqual(self.granted(a), [0, 1, 2])
        self.w.run(0.7)
        for k in (0, 1):
            self.w.say_to(a, t="done", k=k, result="pass", wall=1.0)
        self.w.run(0.3)
        self.w.say_to(a, t="done", k=2, result="pass", wall=1.0)
        self.w.say_to(a, t="bye")
        got = self.w.history(m, "lanes", start=t0, step=0.5)
        self.assertEqual(
            (got["t"], got["what"], got["step"], got["services"]), ("history", "lanes", 0.5, [])
        )
        self.assertEqual(sorted(s["name"] for s in got["jobs"]), ["p:a", "p:b"])
        n = got["steps"]
        self.assertEqual(got["budget"], [3] * n)
        units = self.w.history(m, start=t0)["units"]
        self.assertEqual(len(units), 4)
        both = [0.0] * n
        for s in got["jobs"]:
            held = 0.0
            for i, v in enumerate(s["lanes"], s["first"]):
                held += v * min(0.5, got["to"] - (t0 + i * 0.5))
                both[i] += v
            want = sum((r["to"] - r["from"]) * r["w"] for r in units if r["job"] == s["job"])
            self.assertAlmostEqual(held, want, places=6)
        self.assertEqual(max(both), 3.0)
        self.assertAlmostEqual(sum(r["to"] - r["from"] for r in units), 3 * 1.0 + 0.3, places=3)

    def test_what_ended_before_the_time_warden_keeps_is_gone(self):
        self.w.past.keep = 4.0
        m = self.w.connect("asks")
        c, _ = self.w.job("o")
        self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "o0"}])
        self.w.run(0.1)
        self.w.say_to(c, t="done", k=1, result="pass", wall=0.1)
        self.w.say_to(c, t="bye")
        self.assertEqual(len(self.w.history(m, start=0)["units"]), 1)
        self.w.run(3.8)
        self.assertEqual(len(self.w.history(m, start=0)["units"]), 1)
        self.w.run(0.5)
        got = self.w.history(m, start=0)
        self.assertEqual(got["units"], [])
        self.assertEqual(got["since"], self.state()["at"] - 4.0)


class Waits(Case):
    """How long work waited, as Warden hands it to the history (the review of 0.21.2, DS-9). In
    the file: `test_warden.Stored`."""

    budget = 2

    def setUp(self):
        super().setUp()
        self.kept = self.w.store = self.w.past.store = mock.Mock()
        self.addCleanup(setattr, self.w, "store", None)

    def waited(self):
        """unit -> (how long it waited, the resource it was first held up for)."""
        return {
            c.args[1].get("unit") or "+" + c.args[1]["token"]: c.args[3:]
            for c in self.kept.begin.call_args_list
        }

    def test_a_unit_s_wait_and_what_it_was_first_held_up_for(self):
        a, _ = self.holder()
        b, _ = self.w.job("b", resources=DEV)
        units = [{"k": 1, "unit": "b1", "needs": [["dev", "place"]]}]
        self.w.say_to(b, t="offer", units=units + [{"k": k, "unit": "b%d" % k} for k in (2, 3)])
        self.assertEqual(self.granted(b), [2])
        self.w.run(3.0)
        self.w.say_to(b, t="done", k=2, result="pass")
        self.assertEqual(self.granted(b), [2, 3])
        self.w.run(2.0)
        self.w.say_to(a, t="done", k=1, result="pass")
        self.assertEqual(self.granted(b), [2, 3, 1])
        self.assertEqual(
            self.waited(), {"a0": (0, None), "b2": (0, None), "b3": (3.0, None), "b1": (5.0, "dev")}
        )

    def test_a_build_s_further_lane_has_no_wait(self):
        c, _ = self.w.job("a")
        self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "b"}])
        self.w.run(1.0)
        self.w.say_to(c, t="offer", units=[{"k": 2, "token": "b"}])
        self.assertEqual(self.waited(), {"b": (0, None), "+b": (None, None)})

    def test_the_steps_before_a_job_s_first_unit(self):
        self.w.procs.made[100002] = 1234.5
        a, _ = self.w.job("a", resources=DEV, needs=[{"name": "dev"}])
        b, _ = self.w.job("b", resources=DEV, needs=[{"name": "dev"}])
        came = self.kept.job.call_args_list[1]
        self.assertEqual((came.args[0], came.args[-1]), ("J-2", 1234.5))
        self.assertEqual([c.args[0] for c in self.kept.welcomed.call_args_list], ["J-1"])
        self.w.run(4.0)
        self.w.say_to(a, t="bye")
        (_, one), (who, two) = (c.args for c in self.kept.welcomed.call_args_list)
        self.assertEqual(who, "J-2")
        self.assertAlmostEqual(two - one, 4.0, places=2)
        self.w.run(1.0)
        for k in (1, 2):  # its first offer alone is told
            self.w.say_to(b, t="offer", units=[{"k": k, "unit": "b%d" % k}])
        ((who, at),) = (c.args for c in self.kept.offered.call_args_list)
        self.assertEqual(who, "J-2")
        self.assertAlmostEqual(at - two, 1.0, places=2)


class FreeLanes(unittest.TestCase):
    """The lanes that stood free while work waited (`waits.free_lanes`)."""

    def free(self, held, waits, levels=((0.0, 4),), end=10.0):
        return waiting.free_lanes(held, waits, list(levels), end)

    def test_a_unit_that_would_fit_counts_for_its_lanes(self):
        # Three of four lanes held for 10 s; a unit of one lane waits for 4 s of them.
        self.assertEqual(self.free([(3, 0.0, 10.0)], [(1, 2.0, 6.0)]), (4.0, 40.0))
        # Two such units, and one lane free: the lane counts once.
        self.assertEqual(self.free([(3, 0.0, 10.0)], [(1, 2.0, 6.0)] * 2)[0], 4.0)

    def test_a_unit_too_wide_for_what_is_free_does_not(self):
        self.assertEqual(self.free([(3, 0.0, 10.0)], [(2, 2.0, 6.0)])[0], 0.0)

    def test_no_lane_is_free_where_no_warden_ran(self):
        levels = [(0.0, 4), (3.0, None), (5.0, 2)]
        self.assertEqual(self.free([], [(1, 0.0, 10.0)], levels), (3.0 + 5.0, 12.0 + 10.0))

    def test_no_lane_is_free_while_the_brake_holds_it(self):
        # The review of 0.29.0, DE-1's rest (the owner, 2026-12-27, "Say it"): the lanes the
        # brake held counted as the scheduler's waste. A level may say whether it was on.
        levels = [(0.0, 4, False), (2.0, 4, True), (6.0, 4, False)]
        self.assertEqual(self.free([(3, 0.0, 10.0)], [(1, 0.0, 10.0)], levels), (6.0, 40.0))


class CarriesOn(Case):
    """What earlier Wardens left is read late, the file having been locked at the start (the
    review of 0.21.2, WP-6). With a real file: `test_warden.Stored`."""

    def left(self):
        ended = self.w.past.began - 5.0
        rec = {"warden": 1, "job": "J-7", "name": "t:x", "k": 1, "unit": "u", "w": 1, "rows": [1]}
        rec.update({"from": ended - 1.0, "to": ended, "end": "done"})
        walls = [(("t", "x", (), "u"), [float(i) for i in range(20)])]
        return serving.Earlier(walls, 7, ([rec], [(ended - 2.0, 4)], ended - 2.0, {}))

    def test_what_was_left_is_older_than_what_is_here(self):
        name = ("t", "x", (), "u")
        self.w.times.passed(name, 99.0)
        self.w.times.of(name)  # worked out once, and to be worked out again
        self.w._on(None, self.left())
        runs = list(self.w.times.walls[name])
        self.assertEqual(runs, [float(i) for i in range(11, 20)] + [99.0])
        self.assertEqual(self.w.times.of(name)[1], 99.0)
        self.assertEqual([r["job"] for r in self.w.past.closed], ["J-7"])
        self.assertEqual(self.w.past.since, self.w.past.began - 7.0)
        self.assertEqual(self.w.n, 7)

    def test_records_older_than_what_is_kept_are_not_taken(self):
        left = self.left()
        self.w.n = 9  # it has numbered more jobs than the file has
        self.w.run(self.w.past.keep + 10.0, step=60.0)
        since = self.w.past.since
        self.assertGreater(since, self.w.past.began)
        self.w._on(None, left)
        self.assertEqual((self.w.past.closed, self.w.past.since), ([], since))
        self.assertEqual(self.w.n, 9)


class Faults(Case):
    """A fault in what only shows or records ends no job and is counted (the review of 0.17.2,
    SE4). From `test_warden.Shown`, whose job is real."""

    def test_a_fault_in_numbering_the_lanes_is_said_once_and_counted_by_tens(self):
        def faulty():
            raise KeyError("a fault put here by the test")

        self.w._number = faulty
        c, _ = self.w.job("a")
        self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "a1"}])
        self.assertEqual(self.granted(c), [1])
        self.w.run(10 * serving.TICK)  # ten passes and more
        self.assertEqual(
            len(self.w.said("FAULT in the lanes' numbers and the record. No job ends")),
            1,
            self.w.lines,
        )
        self.assertTrue(
            self.w.said("FAULT in the lanes' numbers and the record, 10 times so far"), self.w.lines
        )
        self.w.say_to(c, t="done", k=1, result="pass")
        self.w.say_to(c, t="bye")
        self.assertEqual(self.state()["jobs"], [])

    def broken(self, part, name):
        """`name` of Warden's `past`, `monitors` or `answers` raises from now on."""

        def faulty(*args, **members):
            raise KeyError("a fault put here by the test")

        patch = mock.patch.object(getattr(self.w, part), name, faulty)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_fault_in_recording_a_job_s_course_does_not_end_it(self):
        # The review of 0.21.2, WC-8: one at its `hello` or at a unit's end ended the job.
        for part, name in (
            ("past", "job"),
            ("past", "end"),
            ("monitors", "joined"),
            ("monitors", "emit"),
        ):
            with self.subTest(step=part + "." + name):
                self.broken(part, name)
                c, _ = self.w.job(name)
                self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "a1"}, {"k": 2, "unit": "a2"}])
                self.assertEqual(self.granted(c), [1, 2], self.w.lines)
                self.w.say_to(c, t="done", k=1, result="pass")
                self.w.say_to(c, t="void", k=2)
                self.assertFalse(c.closed, self.w.lines)
                self.assertEqual((len(self.state()["jobs"]), self.state()["used"]), (1, 0))
                self.w.say_to(c, t="bye")
                self.assertTrue(self.w.said("No job ends"))

    def test_a_fault_in_recording_a_job_s_end_does_not_end_warden(self):
        # There no message was at hand to pin it on, and it ended Warden (WC-8 too).
        for part, name in (("past", "gone"), ("past", "went"), ("monitors", "went")):
            with self.subTest(step=part + "." + name):
                self.broken(part, name)
                c, proc = self.holder(name)
                proc.exit()
                self.w.lose(c)
                mock.patch.stopall()
                self.assertFreed()

    def test_a_fault_in_an_answer_worked_out_on_the_thread_does_not_end_warden(self):
        self.broken("answers", "found")
        c, _ = self.w.job("a")
        self.w._handle(self.w.connect("asks"), answers.Found({}, []))
        self.assertEqual(len(self.state()["jobs"]), 1)
        self.assertTrue(self.w.said("FAULT in the answers about the past. No job ends"))


class TriedAgain(Case):
    """A build whose unit is offered again is a new build under the same name: what was said of
    the try before does not hold for it (the review of 0.21.2, WC-4)."""

    budget = 12

    def lanes(self, name="a"):
        return self.job_state(name)["lanes"]

    def first_try(self, c, tokens):
        """The unit 1, `b`, with eleven tokens, that winds down to one of them."""
        self.assertEqual(self.lanes(), 12)
        self.w.say_to(c, t="sated", token="b", uses=1)
        self.assertEqual(c.last("level")["most"], 1)
        for k in tokens:
            self.w.say_to(c, t="done", k=k)
        self.assertEqual(self.lanes(), 1)

    def test_a_ninja_build_tried_again_gets_every_lane(self):
        c, _ = self.w.job("a")

        def offer(k):
            more = [{"k": k + i, "token": "b", "with": k} for i in range(1, 12)]
            self.w.say_to(c, t="offer", units=[{"k": k, "unit": "b"}] + more)

        offer(1)
        self.first_try(c, range(2, 13))
        # As Drover does: the unit is offered again before its end is said.
        offer(21)
        self.w.say_to(c, t="done", k=1, result="fail")
        self.assertEqual(self.lanes(), 12)
        self.w.say_to(c, t="done", k=21, result="pass")
        self.w.say_to(c, t="bye")
        self.assertFreed()

    def test_a_process_that_follows_tried_again_gets_every_lane(self):
        # Its tokens are offered once it runs, and not with its unit.
        c, _ = self.w.job("a")

        def tokens(k):
            self.w.say_to(c, t="offer", units=[{"k": k + i, "token": "b"} for i in range(1, 12)])

        self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "b"}])
        tokens(1)
        self.first_try(c, range(2, 13))
        self.w.say_to(c, t="offer", units=[{"k": 21, "unit": "b"}])
        self.w.say_to(c, t="done", k=1, result="fail")
        tokens(21)
        self.assertEqual(self.lanes(), 12)

    def test_the_new_try_is_told_its_level_though_it_is_the_old_one_s(self):
        # Drover's new build knows no level: one equal to the last said before was not said.
        c, _ = self.w.job("a")
        for n, k in enumerate((1, 11), 1):
            build = [{"k": k, "unit": "b"}, {"k": k + 1, "token": "b", "with": k}]
            self.w.say_to(c, t="offer", units=build)
            said = [(m["most"], m["spare"]) for m in c.all("level")]
            self.assertEqual(said, [(11, False)] * n)
            self.w.say_to(c, t="done", k=k + 1)
            self.w.say_to(c, t="done", k=k, result="fail")

    def test_another_build_of_the_job_keeps_its_word(self):
        c, _ = self.w.job("a")
        self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "b"}, {"k": 2, "unit": "other"}])
        self.w.say_to(c, t="offer", units=[{"k": 3, "token": "b"}, {"k": 4, "token": "other"}])
        for build in ("b", "other"):
            self.w.say_to(c, t="sated", token=build, uses=1)
        self.w.say_to(c, t="done", k=3)
        self.w.say_to(c, t="offer", units=[{"k": 5, "unit": "b"}])
        self.assertEqual([j.sated for j in self.w.d.jobs.values()], [{"other": 1}])


class WhoComesFirst(Case):
    """The order "least": the job with the least left to do is served first, by the times Warden
    knows, and one whose times are in doubt by what it has used (the owner, 2027-01-01;
    topics/long-jobs.md section 5)."""

    budget = 2

    def setUp(self):
        self.kw = {"settings": serving.Settings(budget=2, order="least")}
        super().setUp()

    def known(self, name, secs, n, measured=True):
        """The units of job `name`, `n` of them, have passed before, in each of `secs` seconds."""
        for i in range(n):
            unit = ("p", name, (), "p/u%d" % i)
            for wall in secs:
                self.w.times.passed(unit, wall)
            if measured:
                self.w.times.measured.add(unit)

    def comes(self, name, n, **more):
        """A job of `n` units comes, and has them all on offer."""
        c, _ = self.w.job(name, processes=[{"name": "p", "plain": False, "after": []}])
        units = [dict({"unit": "p/u%d" % i}, **more) for i in range(n)]
        self.w.say_to(c, t="units", process="p", units=units)
        self.w.say_to(c, t="offer", units=[dict(u, k=k) for k, u in enumerate(units, 1)])
        return c

    def full(self):
        """A job that has both lanes. Returns what ends one of its two units."""
        c = self.comes("full", 2)
        self.assertEqual(self.granted(c), [1, 2])
        return lambda k: self.w.say_to(c, t="done", k=k, result="pass", wall=1.0)

    def plan(self, name):
        (job,) = (j for j in self.w.jobs.values() if j.name.endswith(":" + name))
        return job.plan

    def test_the_job_with_the_least_left_has_every_lane_that_comes_free(self):
        for order, small in (("least", [1, 2]), ("even", [1])):
            with self.subTest(order=order):
                self.w.d.s.order = order
                self.known("big-" + order, [50.0], 8)
                self.known("small-" + order, [5.0], 4)
                big = self.comes("big-" + order, 8)
                self.assertEqual(self.granted(big), [1, 2])
                self.w.run(40)  # past what each job is served first for
                little = self.comes("small-" + order, 4)
                for k in (1, 2):
                    self.w.say_to(big, t="done", k=k, result="pass", wall=40.0)
                self.assertEqual(self.granted(little), small)
                for c in (big, little):
                    self.w.say_to(c, t="bye")

    def first(self, *secs, measured=True):
        """Which of two jobs that wait has the first lane: `a`, whose four units took each of
        `secs` seconds before, or `b`, which has 20 lane-seconds left."""
        end = self.full()
        self.known("a", secs, 4, measured)
        self.known("b", [5.0], 4)
        a, b = self.comes("a", 4), self.comes("b", 4)
        end(1)
        got = [n for n, c in (("a", a), ("b", b)) if self.granted(c)]
        self.assertEqual(len(got), 1)
        return got[0]

    def test_a_time_that_is_known_is_gone_by(self):
        self.assertEqual(self.first(1.0, 1.2, 2.0), "a")

    def test_times_far_apart_are_not(self):
        # A name that stands for unlike work: the middle one says 1 s, and it may be a minute.
        self.assertEqual(self.first(1.0, 1.0, 60.0), "b")

    def test_a_unit_whose_cpu_time_was_never_measured_has_no_time_to_go_by(self):
        self.assertEqual(self.first(1.0, 1.2, 2.0, measured=False), "b")

    def test_a_unit_that_never_passed_has_none(self):
        self.assertEqual(self.first(), "b")

    def test_a_run_s_cpu_time_makes_its_name_s_time_known(self):
        c = self.comes("m", 2)
        for k, more in ((1, {"cpu": 0.5}), (2, {})):
            self.w.say_to(c, t="done", k=k, result="pass", wall=3.0, **more)
        sure = [self.w.times.sure(("p", "m", (), "p/u%d" % i)) for i in range(2)]
        self.assertEqual(sure, [3.0, None])

    def test_a_long_job_does_not_wait_for_ever_behind_smaller_ones(self):
        end = self.full()
        self.known("long", [25.0], 4)
        self.known("small", [10.0], 4)
        long = self.comes("long", 4)  # 100 lane-seconds, which count for a third in 10 minutes
        self.w.run(600)
        small = self.comes("small", 4)
        end(1)
        self.assertEqual((self.granted(long), self.granted(small)), ([1], []))

    def test_a_job_has_less_left_as_its_units_run_and_end(self):
        self.known("j", [30.0], 3)
        c = self.comes("j", 3)
        self.assertEqual((self.plan("j").known, self.plan("j").sure), (90.0, True))
        now = self.w.now()
        self.w.d.s.patience = 1e9
        self.w.run(10)
        job = self.w.d.jobs[self.state()["jobs"][0]["id"]]
        self.assertAlmostEqual(self.w.d.rank(job, now + 10), 70.0, places=3)
        self.w.say_to(c, t="done", k=1, result="pass", wall=10.0)
        self.assertAlmostEqual(self.plan("j").known, 60.0)

    def test_units_that_will_not_run_and_processes_that_have_yet_to_list(self):
        self.known("j", [30.0], 2)
        procs = [{"name": n, "plain": False, "after": []} for n in ("p", "late")]
        c, _ = self.w.job("j", processes=procs)
        self.w.say_to(c, t="units", process="p", units=[{"unit": "p/u0"}, {"unit": "p/u1"}])
        plan = self.plan("j")
        self.assertEqual((plan.known, plan.sure), (60.0, False))  # what `late` has is not known
        self.w.say_to(c, t="drop", processes=["late"], why="what it follows failed")
        self.assertTrue(plan.sure)
        self.w.say_to(c, t="drop", units=["p/u1"], why="not run")
        self.assertEqual((plan.known, plan.sure), (30.0, True))

    def test_lanes_that_come_and_go_put_a_unit_s_time_in_doubt(self):
        self.known("w", [5.0], 1)
        w = self.comes("w", 1, width=[1, 2])
        self.assertFalse(self.plan("w").sure)
        self.w.say_to(w, t="done", k=1, result="pass", wall=5.0)
        self.known("t", [5.0], 1)
        c = self.comes("t", 1)
        self.assertTrue(self.plan("t").sure)
        self.w.say_to(c, t="offer", units=[{"k": 9, "token": "p/u0"}])
        self.w.run(0.5)
        self.assertIn(9, self.granted(c))
        self.assertFalse(self.plan("t").sure)


class Expected(Case):
    """Each unit's expected time from its earlier passing runs, and a job's expected end
    (topics/history-store.md). From `test_warden.Expected`, whose jobs are real Drovers."""

    budget = 3
    PROCS = [{"name": n, "plain": True, "after": []} for n in "abc"] + [
        {"name": "late", "plain": True, "after": ["a"]}
    ]

    def run_x(self, seen):
        """The job x: a, b and c at once, then `late` after a; each 0.6 s. `seen(state)` is
        called 0.3 s in, with three units running and `late` held."""
        c, _ = self.w.job("x", processes=self.PROCS)
        for n in "abc":
            self.w.say_to(c, t="units", process=n, units=[{"unit": n}])
        self.w.say_to(c, t="units", process="late", units=[{"unit": "late", "after": ["a"]}])
        t0 = self.state()["at"]
        self.w.say_to(c, t="offer", units=[{"k": k, "unit": n} for k, n in enumerate("abc", 1)])
        self.w.run(0.3)
        state = self.state()
        job = state["jobs"][0]
        self.assertEqual((job["lanes"], job["units"]["held"]), (3, ["late"]))
        seen(state, t0)
        self.w.run(0.3)
        self.w.say_to(c, t="done", k=1, result="pass", wall=0.6)
        self.w.say_to(c, t="offer", units=[{"k": 4, "unit": "late"}])
        for k in (2, 3):
            self.w.say_to(c, t="done", k=k, result="pass", wall=0.6)
        self.w.run(0.6)
        self.w.say_to(c, t="done", k=4, result="pass", wall=0.6)
        self.w.say_to(c, t="bye")

    def test_a_unit_far_past_its_longest_run_is_said_to_be(self):
        # The owner, 2026-12-29: three units that hung held their lanes for 40 minutes, and the
        # status said "expected to end about now".
        from drover.link import status_text

        self.run_x(lambda state, t0: None)
        c, _ = self.w.job("x", processes=self.PROCS)
        for n in "abc":
            self.w.say_to(c, t="units", process=n, units=[{"unit": n}])
        self.w.say_to(c, t="units", process="late", units=[])
        self.w.say_to(c, t="offer", units=[{"k": 1, "unit": "a"}])
        self.w.run(55)
        text = "\n".join(status_text(self.state()))
        self.assertIn("      expected to end about now", text)
        self.assertNotIn("may hang", text)
        self.w.run(7)  # 60 s past the longest run, which is 0.6 s
        text = "\n".join(status_text(self.state()))
        self.assertIn(
            "      running a  (lane 1)\n"
            "        for 62 s, and its longest run on record took 0.6 s: it may hang",
            text,
        )
        self.assertIn("expected to end at no known time: a unit is far past", text)
        self.assertNotIn("about now", text)

    def test_overdue_is_three_times_the_longest_run_and_a_minute_past_it(self):
        from drover.link import overdue

        def job(ran, times):
            return {
                "grants": [{"unit": "u", "for": ran}, {"token": "u"}],
                "units": {"times": times},
            }

        self.assertEqual(overdue(job(299, {"u": [90, 100]})), {})
        self.assertEqual(overdue(job(300, {"u": [90, 100]})), {"u": (300, 100)})
        self.assertEqual(overdue(job(69, {"u": [9, 10]})), {})
        self.assertEqual(overdue(job(70, {"u": [9, 10]})), {"u": (70, 10)})
        # With no passing run on record nothing is known, and an older Warden says no times.
        self.assertEqual(overdue(job(9999, {"u": [10, None]})), {})
        self.assertEqual(overdue(job(9999, {})), {})
        self.assertEqual(overdue({"grants": [{"unit": "u", "for": 9999}], "units": None}), {})

    def test_a_second_run_has_the_times_of_the_first(self):
        from drover.link import status_text

        def first(state, t0):
            job = state["jobs"][0]
            # Nothing has run under this Warden, and no list expects anything.
            self.assertEqual(
                (job["units"]["times"], job["expected"]),
                ({}, {"at": None, "left": 0.0, "unknown": 4}),
            )
            self.assertNotIn("expected to end", "\n".join(status_text(state)))

        def second(state, t0):
            job = state["jobs"][0]
            times = job["units"]["times"]
            self.assertEqual(times, {n: [0.6, 0.6] for n in ("a", "b", "c", "late")})
            ex = job["expected"]
            self.assertEqual((ex["unknown"], ex["left"]), (0, 0.6))
            # To a whole second: a, b and c end 0.6 s after their start, and `late` 0.6 s
            # after a.
            self.assertEqual(ex["at"], round(t0 + 1.2))
            lines = "\n".join(status_text(state))
            self.assertIn("      waiting: late  (about 0.6 s)", lines)
            self.assertRegex(lines, r"(?m)^      expected to end (in about 1 s|about now)$")
            # The end is said to a whole second; one that is here, or past, is now.
            for away, words in (
                (3.4, "in about 3 s"),
                (1.0, "in about 1 s"),
                (0.9, "about now"),
                (-5.0, "about now"),
                (240.0, "in about 4 min"),
            ):
                ex["at"] = state["at"] + away
                self.assertIn("      expected to end " + words, status_text(state))

        self.run_x(first)
        self.assertEqual(
            {k: list(v) for k, v in self.w.times.walls.items()},
            {("p", "x", (), n): [0.6] for n in ("a", "b", "c", "late")},
        )
        self.run_x(second)
        self.assertEqual(
            {k: len(v) for k, v in self.w.times.walls.items()},
            {("p", "x", (), n): 2 for n in ("a", "b", "c", "late")},
        )


class Meter:
    """The machine's processors, as the test sets them: `busy` of 16 are busy from now on."""

    processors = 16

    def __init__(self, clock):
        self.clock, self.busy = clock, 0.0
        self.t, self.idle, self.run = clock.now(), 0.0, 0.0

    def read(self):
        dt, self.t = self.clock.now() - self.t, self.clock.now()
        self.idle += dt * (self.processors - self.busy)
        self.run += dt * self.processors
        return self.idle, self.run


class Brake(Case):
    """The brake (owner, 2026-12-20; `warden/brake.py`): while 14 of 16 processors have been
    busy for 2 s, nothing new is granted, and every free lane is held back; it lets go below 13.
    Off while system load is held. What runs is never stopped."""

    budget = 4
    kw = {"brake": {"at": 14, "below": 13, "after": 2.0}, "load": 6, "sample": True}

    def setUp(self):
        super().setUp()
        self.meter = Meter(self.w.clock)
        self.w.brake.meter = self.meter

    def offer(self, client, *ks, needs=()):
        units = [{"k": k, "unit": "u%d" % k, "needs": [list(n) for n in needs]} for k in ks]
        self.w.say_to(client, t="offer", units=units)

    def brake(self):
        return self.state()["brake"]

    def test_a_busy_machine_holds_back_every_free_lane_and_stops_nothing(self):
        c, _ = self.w.job("a")
        self.offer(c, 1)
        self.assertEqual(self.granted(c), [1])
        self.meter.busy = 15.0
        self.w.run(2.5)
        self.assertEqual(self.brake(), {"at": 14, "below": 13, "after": 2.0, "on": True, "held": 3})
        self.assertTrue(any("the brake is on: 1" in line for line in self.w.lines), self.w.lines)
        self.offer(c, 2, 3)
        self.w.run(5)
        self.assertEqual(self.granted(c), [1])  # the one that ran runs on
        self.w.say_to(c, t="done", k=1, result="pass")
        self.assertEqual(self.brake()["held"], 4)
        self.assertEqual(self.granted(c), [1])
        self.meter.busy = 12.0
        self.w.run(2.5)
        self.assertEqual(self.brake()["on"], False)
        self.assertEqual(self.granted(c), [1, 2, 3])
        self.assertEqual(self.brake()["held"], 0)
        self.assertTrue(any("the brake is off: 1" in line for line in self.w.lines), self.w.lines)

    def test_a_state_right_after_a_reload_that_takes_the_brake_away(self):
        # Before the next pass it was a fault, which cost who asked its connection (the review
        # of 0.33.0, WK-4).
        c, _ = self.w.job("a")
        self.meter.busy = 15.0
        self.w.run(2.5)
        self.offer(c, 1)
        self.assertTrue(self.brake()["on"])
        self.assertIn("held back by the brake", self.job_state("a")["wait"]["why"])
        self.w.settings_path = "warden.json"
        now = dict(serving.DEFAULTS)
        now.update(budget=4, grace=self.w.grace, silence=self.w.silence, brake=None)
        with mock.patch.object(serving, "read_settings", lambda path: (now, [])):
            self.assertTrue(self.w._reload()["ok"])
        self.assertIsNone(self.brake())
        self.w.run(0.5)
        self.assertEqual(self.granted(c), [1])

    def test_a_job_the_brake_holds_back_is_told_so(self):
        # The review of 0.29.0, DE-1's rest (the owner, 2026-12-27, "Say it"): it was told it
        # waited for lanes, with lanes free and nothing of the brake. It still waits for lanes,
        # which every Drover's default wait limit leaves out.
        c, _ = self.w.job("a")
        self.meter.busy = 15.0
        self.w.run(2.5)
        self.offer(c, 1)
        self.w.run(1)
        self.assertEqual(self.granted(c), [])
        why = "held back by the brake while the machine is busy, until fewer than 13 processors are"
        self.assertEqual(
            c.all("waiting")[-1], {"t": "waiting", "for": "lanes", "holder": None, "why": why}
        )
        self.assertEqual(self.state()["jobs"][0]["wait"]["why"], why)
        self.meter.busy = 12.0
        self.w.run(2.5)
        self.assertEqual(self.granted(c), [1])

    def test_a_burst_shorter_than_the_wait_or_below_the_mark_holds_nothing(self):
        c, _ = self.w.job("a")
        self.meter.busy = 16.0
        self.w.run(1.5)
        self.meter.busy = 4.0
        self.w.run(0.5)  # 1.5 s at 16 and 0.5 s at 4: 13 on the average
        self.assertFalse(self.brake()["on"])
        self.meter.busy = 13.9
        self.w.run(10)
        self.assertFalse(self.brake()["on"])
        self.offer(c, 1)
        self.assertEqual(self.granted(c), [1])

    def processes(self, made=1000, **more):
        """A machine whose processes have used, at any moment of the set clock, as much as is said:
        {pid: (processors, parent, name)}, but 0, the idle time."""
        t, runs = self.w.clock.now(), dict(self.busy_by, **more)
        out = {0: (0, t * (16 - sum(x for x, _, _ in runs.values())), 0, "Idle")}
        for pid, (x, parent, name) in runs.items():
            out[pid] = (made + pid, t * x, parent, name)
        return out

    def test_the_brake_s_snapshots_say_what_kept_the_machine_busy(self):
        # The owner, 2026-12-29. Whose a process is, its parents say: a job's Drover, a service, a
        # Claude session. What is not on the table is said apart.
        c, _ = self.w.job("a")
        drover = self.w.jobs["J-1"].pid
        self.busy_by = {
            7: (0.0, 1, "claude.exe"),
            drover: (0.0, 7, "python.exe"),
            drover + 1: (3.0, drover, "node.exe"),
            drover + 2: (2.0, drover, "node.exe"),
            drover + 3: (6.0, 7, "node.exe"),
            drover + 4: (3.0, 1, "vmmemWSL"),
            drover + 5: (0.01, 1, "small.exe"),
        }
        self.w.causes.table = self.processes
        self.w.causes.claude = lambda table: {7: ("id", "stride-10")} if 7 in table else {}
        self.meter.busy = 15.0
        self.w.run(2.5)
        self.assertTrue(self.brake()["on"])
        (one,) = self.w.history(c, "causes")["causes"]
        self.assertEqual((one["processors"], one["busy"], one["unseen"]), (16, 14.01, 0.0))
        self.assertEqual(
            [
                (p["name"], p["n"], p["busy"], p.get("job"), p.get("session"))
                for p in one["processes"]
            ],
            [
                ("node.exe", 1, 6.0, None, "stride-10"),
                ("node.exe", 2, 5.0, "J-1", "stride-10"),
                ("vmmemWSL", 1, 3.0, None, None),
            ],
        )
        self.assertEqual(one["processes"][1]["job_name"], "p:a")
        self.assertEqual(one["processes"][1]["pid"], drover + 1)  # the one that used most
        self.assertEqual(one["others"], 0.01)
        # Another each 10 s while it stays on, and none once it is off.
        self.w.run(20)
        self.assertEqual(len(self.w.history(c, "causes")["causes"]), 3)
        self.meter.busy = 2.0
        self.w.run(30)
        got = self.w.history(c, "causes")["causes"]
        self.assertEqual(len(got), 3)
        at = got[1]["at"]
        self.assertEqual(self.w.history(c, "causes", start=at, end=at)["causes"], got[1:2])

    def test_a_process_that_one_reading_alone_has_is_in_the_snapshot(self):
        # The owner, 2026-12-31: the ends of the 2 s were compared, and what the reading between
        # had was dropped. Its number was given out again since, to another's process.
        c, _ = self.w.job("a")
        drover = self.w.jobs["J-1"].pid
        self.busy_by = {drover: (0.0, 1, "python.exe"), 9000: (0.0, 1, "other.exe")}
        reads = []

        def table():
            reads.append(self.w.clock.now())
            out = self.processes()
            if len(reads) % 2 == 0:  # each second reading has one that is gone by the next
                out[9000] = (10**6, 1.0, drover, "cl.exe")
            else:
                out[9000] = (10**7, 0.0, 1, "other.exe")
            return out

        self.w.causes.table = table
        self.meter.busy = 15.0
        self.w.run(20)
        got = self.w.history(c, "causes")["causes"]
        self.assertTrue(got)
        named = [p for one in got for p in one["processes"] if p["name"] == "cl.exe"]
        self.assertTrue(named, got)
        for p in named:
            self.assertEqual((p["n"], p.get("job")), (1, "J-1"))
            self.assertAlmostEqual(p["busy"], 0.5, delta=0.1)  # a second of CPU time in 2 s

    def test_interrupts_are_a_figure_of_their_own(self):
        # The owner, 2026-12-31. They were among what the ended processes had used.
        c, _ = self.w.job("a")
        self.busy_by = {5: (10.0, 1, "a.exe")}

        def table():  # 4 processors more are busy than its processes say
            out, t = self.processes(), self.w.clock.now()
            out[0] = (0, t * 2.0, 0, "Idle")
            return out

        self.w.causes.table = table
        self.w.causes.interrupts = lambda: 100 + 1.5 * self.w.clock.now()
        self.meter.busy = 15.0
        self.w.run(2.5)
        (one,) = self.w.history(c, "causes")["causes"]
        self.assertEqual((one["busy"], one.get("interrupts"), one["unseen"]), (14.0, 1.5, 2.5))
        # Never more than is left, and not there where Windows does not say.
        self.w.causes.interrupts = lambda: 100 * self.w.clock.now()
        self.w.run(12)
        two = self.w.history(c, "causes")["causes"][-1]
        self.assertEqual((two["interrupts"], two["unseen"]), (4.0, 0.0))
        self.w.causes.interrupts = lambda: None
        self.w.run(12)
        last = self.w.history(c, "causes")["causes"][-1]
        self.assertNotIn("interrupts", last)
        self.assertEqual(last["unseen"], 4.0)

    def test_a_job_s_own_word_names_its_session_where_the_shell_between_has_gone(self):
        # The owner, 2026-12-29 ("Look into it", "Build it"): three of four jobs named none.
        there = {9: ("id-9", "z80js-11")}
        self.w.causes.claude = lambda table: there
        said = {"project": "p", "job": "a", "session": "id-9"}
        c, _ = self.w.job("a", job=dict(said, pid=500))
        d, _ = self.w.job("b", job=dict(said, job="b", pid=600, session="id-unknown"))
        self.busy_by = {501: (8.0, 500, "node.exe"), 601: (6.0, 600, "node.exe")}
        self.busy_by.update({500: (0.0, 400, "python.exe"), 600: (0.0, 400, "python.exe")})
        self.w.causes.table = self.processes
        there = {}  # the session has ended since; its name was noted as the job came
        self.meter.busy = 15.0
        self.w.run(2.5)
        (one,) = self.w.history(c, "causes")["causes"]
        self.assertEqual(
            [(p["busy"], p["job_name"], p.get("session")) for p in one["processes"]],
            [(8.0, "p:a", "z80js-11"), (6.0, "p:b", None)],
        )

    def test_a_brake_that_engages_again_and_again_has_a_snapshot_each_5_s_at_most(self):
        c, _ = self.w.job("a")
        self.busy_by = {5: (15.0, 1, "a.exe")}
        self.w.causes.table = self.processes
        for _ in range(10):  # on for 2 s or so, off for as long
            self.meter.busy = 16.0
            self.w.run(2.25)
            self.meter.busy = 0.0
            self.w.run(1.0)
        ats = [s["at"] for s in self.w.history(c, "causes")["causes"]]
        self.assertGreaterEqual(len(ats), 4)
        self.assertTrue(all(b - a >= 5 for a, b in zip(ats, ats[1:], strict=False)), ats)

    def test_no_table_is_read_while_the_machine_is_far_from_the_mark(self):
        reads = []
        self.w.causes.table = lambda: reads.append(1) or {}
        self.meter.busy = 6.0
        self.w.run(10)
        self.assertEqual(reads, [])
        self.meter.busy = 12.0
        self.w.run(10)
        self.assertGreater(len(reads), 5)
        self.assertLess(len(reads), 12)

    def test_it_lets_go_below_the_lower_mark_only(self):
        c, _ = self.w.job("a")
        self.meter.busy = 14.0
        self.w.run(2.25)
        self.assertTrue(self.brake()["on"])
        self.meter.busy = 13.0  # not below 13
        self.w.run(10)
        self.assertTrue(self.brake()["on"])
        self.offer(c, 1)
        self.assertEqual(self.granted(c), [])
        self.meter.busy = 12.5
        self.w.run(2.25)
        self.assertFalse(self.brake()["on"])
        self.assertEqual(self.granted(c), [1])

    def test_it_is_off_while_system_load_is_held(self):
        c, _ = self.w.job("a")
        self.w.spinners._start = Spinner  # a spinner as the test has it, no process
        self.offer(c, 1, needs=[("system-load", "shared")])
        self.assertEqual(self.granted(c), [1])
        self.meter.busy = 16.0
        self.w.run(5)
        self.assertFalse(self.brake()["on"])
        self.offer(c, 2)
        self.assertEqual(self.granted(c), [1, 2])
        # Let go, its busywork is not counted: a whole wait of 2 s is read anew.
        self.w.say_to(c, t="done", k=1, result="pass")
        self.w.run(1.5)
        self.assertFalse(self.brake()["on"])
        self.w.run(1)
        self.assertTrue(self.brake()["on"])

    def test_a_warden_with_no_brake_says_none(self):
        w = Virtual(budget=2)
        self.addCleanup(w.close)
        self.assertIsNone(w.state()["brake"])
        w.brake.meter = Meter(w.clock)
        w.brake.meter.busy = 16.0
        w.run(5)
        c, _ = w.job("a")
        w.say_to(c, t="offer", units=[{"k": 1, "unit": "u1"}])
        self.assertEqual(self.granted(c), [1])

    def test_the_brake_and_the_load_are_on_record(self):
        # Owner, 2026-12-20: they are kept, so that they can be plotted.
        self.w.job("a")
        self.meter.busy = 15.0
        self.w.run(12)
        machine = self.state()["machine"]
        self.assertEqual((machine["processors"], machine["busy"]), (16, 15.0))
        levels = self.w.past.levels
        self.assertIn((False, 0), [tuple(v[2:4]) for v in levels])
        self.assertTrue(any(v[2] is True and v[3] == 4 for v in levels), levels)  # nothing runs
        self.assertEqual([v[4] for v in levels if v[4] is not None], [15.0])
        got = self.w.past.lanes(self.w.past.since, self.w.clock.at(), 1.0, self.w.clock.at())
        self.assertEqual(max(x for x in got["held"] if x is not None), 4.0)
        self.assertEqual(got["busy"][-3:], [15.0, None, None])  # the sample at 10 s covers 0 to 10

    def test_a_monitor_is_told_when_the_brake_changes(self):
        m = self.w.connect("monitor")
        self.w.say_to(m, t="watch", v="0.22", every=0.25)
        self.assertEqual(m.got[0]["brake"]["on"], False)
        self.meter.busy = 15.0
        self.w.run(2.5)
        said = [e for b in m.all("events") for e in b["events"] if e["e"] == "lanes"]
        self.assertTrue(any(e.get("brake", {}).get("on") for e in said), said)


if __name__ == "__main__":
    unittest.main()
