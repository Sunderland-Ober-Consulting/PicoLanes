"""Tests of Warden's first slice, with real runs of Drover. From the python/ folder:

    python -m unittest tests.test_warden

Each test starts a Warden of its own, on a pipe of its own name, so none touches a Warden that
is running on this machine.
"""

import ctypes
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
import zlib
from unittest import mock

# Warden runs only on Windows (the owner, 2026-12-26): off it this module is one skip, before it
# imports what has no other platform.
if sys.platform != "win32":
    raise unittest.SkipTest("Warden runs only on Windows")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import drover.run as _drover_run  # noqa: E402
import lanebase  # noqa: E402
from drover.link import Link  # noqa: E402
from drover.run import run  # noqa: E402
from drover.session import Session  # noqa: E402
from lanebase import launchers  # noqa: E402
from lanebase import ports as portage  # noqa: E402
from lanebase.win import exited as _exited  # noqa: E402
from warden import brake as braking  # noqa: E402
from warden.dispatch import Settings  # noqa: E402
from warden.folders import ROOT_MARK  # noqa: E402
from warden.procs import Processes  # noqa: E402
from warden.server import (  # noqa: E402
    Log,
    Server,
    _close,
    _open_process,
    serve_logged,
)

N = [0]
# This process, in the names of pipes: its number alone comes again, and a Warden that a failed test
# left running kept the name from a later one (the release check of 0.24.1).
ME = "%d-%s" % (os.getpid(), uuid.uuid4().hex[:8])
# The pipes of tests that have ended. A job of a test that failed can run on in a thread of this
# process; finding no Warden on its test's pipe, it started one there, which nobody stopped (six,
# 2026-12-20). Here the start is refused, and the refusal names the pipe (owner, 2026-12-20).
ENDED = set()


def new_pipe(case, tail=""):
    """A pipe for a test's Warden, which no job may start a Warden on once the test has ended."""
    N[0] += 1
    pipe = r"\\.\pipe\warden-test-%s-%d%s" % (ME, N[0], tail)
    case.addCleanup(ENDED.add, pipe)
    return pipe


def _start_for_a_test(pipe=None, start=_drover_run.start_warden):
    if pipe in ENDED:
        print("tests: a job asked for a Warden on %s, whose test has ended" % pipe, file=sys.stderr)
        return "the test of %s has ended, and a job of it starts no Warden" % pipe
    return start(pipe)


_drover_run.start_warden = _start_for_a_test


def text(path):
    with open(path) as f:
        return f.read()


# A unit that notes when it began and ended, as two empty files named for the moment.
STAMP = (
    "import os, sys, time\n"
    "d, name, secs = sys.argv[1], sys.argv[2], float(sys.argv[3])\n"
    "open(os.path.join(d, '%.4f + %s' % (time.time(), name)), 'w').close()\n"
    "time.sleep(secs)\n"
    "open(os.path.join(d, '%.4f - %s' % (time.time(), name)), 'w').close()\n"
)
# As STAMP, but it holds until a file is there, 30 s at most.
HOLD = (
    "import os, sys, time\n"
    "d, name, until = sys.argv[1:]\n"
    "open(os.path.join(d, '%.4f + %s' % (time.time(), name)), 'w').close()\n"
    "end = time.time() + 30\n"
    "while not os.path.exists(until) and time.time() < end: time.sleep(0.02)\n"
)


class Account:
    """What each Drover in this process holds of Warden's, worked out from the messages alone, as
    Warden does, and compared with the Drover's own record (`Session.held`) after each message it
    reads and each pass. What differs is in `wrong`; `seen` counts the comparisons with something
    held, `late` those with a unit held that had ended (its copy leaves), and `first` the tokens
    that a build's own `go` named."""

    def __init__(self, case):
        self.wrong, self.seen, self.late, self.first = [], 0, 0, 0
        send, read, dispatch = Link.send, Session.on_message, Session.dispatch

        def of(link):  # ({a grant's number: its unit's, for a build's first token}, {offers'})
            return link.__dict__.setdefault("account", ({}, {}))

        def sent(link, m):
            grants, firsts = of(link)
            if m.get("t") == "offer":
                firsts.update((o["k"], o["with"]) for o in m["units"] if "with" in o)
            elif m.get("t") == "hello":  # what it holds of another Warden's, if it comes from one
                said = (m.get("resume") or {}).get("grants") or ()
                grants.update((g["k"], g.get("with")) for g in said)
            elif m.get("t") in ("done", "void"):
                grants.pop(m["k"], None)
                for k in [k for k, unit in grants.items() if unit == m["k"]]:
                    del grants[k]
            send(link, m)

        def compare(session, when):
            grants = of(session.link)[0]
            self.seen += bool(grants)
            flying = {u.grant for u in session.run.units.values()}
            flying |= {p.unit.grant for p in session.run.procs if p.plain}
            self.late += any("unit" in g.item and k not in flying for k, g in session.held.items())
            named = {k: g.item["k"] for k, g in session.held.items()}
            if named != {k: k for k in grants}:
                self.wrong.append((when, sorted(grants), sorted(session.held)))

        def got(session, m):
            grants, firsts = of(session.link)
            if m.get("t") == "go":
                for k in [m["k"]] + list(m.get("tokens") or ()):
                    grants[k] = firsts.get(k)
                self.first += len(m.get("tokens") or ())
            read(session, m)
            compare(session, m)

        def passed(session):
            dispatch(session)
            compare(session, "a pass")

        for cls, name, by in (
            (Link, "send", sent),
            (Session, "on_message", got),
            (Session, "dispatch", passed),
        ):
            patch = mock.patch.object(cls, name, by)
            patch.start()
            case.addCleanup(patch.stop)


@unittest.skipUnless(sys.platform == "win32", "Warden's pipe is a named pipe of Windows")
class NotThisProcess(Processes):
    """The jobs' processes, but that the test's own is not ended. A job run inside a test has it for
    its Drover, which does not exit when its connection is gone, as a real one does. One whose
    `bye` was not written in time, on a full machine, had Warden end the test 30 s later, with
    code 3 and no note (2026-12-19). It is taken as exited then."""

    def __init__(self):
        self.mine, self.over = set(), set()

    def open(self, pid):
        handle = super().open(pid)
        if handle and pid == os.getpid():
            self.mine.add(handle)
        return handle

    def end(self, handle, code):
        if handle not in self.mine:
            return super().end(handle, code)
        self.over.add(handle)
        return True

    def exited(self, handle):
        return handle in self.over or super().exited(handle)

    def close(self, handle):
        self.mine.discard(handle)
        self.over.discard(handle)
        super().close(handle)


class WardenCase(unittest.TestCase):
    budget = 3
    grace = 30.0

    def setUp(self):
        self.pipe = new_pipe(self)
        self.dir = tempfile.mkdtemp(prefix="warden-test-")
        self.times = os.path.join(self.dir, "times")
        os.mkdir(self.times)
        self.log = []
        self.account = Account(self)
        self.server = Server(
            self.pipe,
            Settings(budget=self.budget),
            say=self.log.append,
            grace=self.grace,
            root=os.path.join(self.dir, "root"),
            procs=NotThisProcess(),
        )
        self.server.start()
        self.thread = threading.Thread(target=self.server.serve, daemon=True)
        self.thread.start()

    faults = False  # a test that provokes a FAULT or a CRASHED says so

    def tearDown(self):
        # Every test is held to what Warden must leave once its jobs are gone (the review of
        # 0.17.2, TE9): its loop ends, no job, no admission, no place or share of a resource and
        # no lane is left, it never used more than its budget and the overdraft, and it said no
        # FAULT and no CRASHED that the test did not provoke.
        self.doCleanups()  # the test's own first: a connection it closes ends a job
        # A test that stopped Warden itself leaves its account as it was: only what it said, and
        # the most lanes it used, are looked at then.
        serving = self.thread.is_alive()
        mine = []
        deadline = time.time() + 10
        while serving and self.server.jobs and time.time() < deadline:
            for job in list(self.server.jobs.values()):
                # A job whose Drover ran in this test's own process, which does not exit:
                # Warden would wait out its grace and then end this very process. It is
                # taken as exited, and what it held must then be free.
                if not job.connected and job.pid == os.getpid() and job.handle is not None:
                    mine.append(job.handle)
                    job.handle = None
            time.sleep(0.05)
        jobs = sorted(list(self.server.jobs))
        self.server.stop()
        self.thread.join(5)
        for handle in mine:
            _close(handle)
        try:
            log = "\n".join(self.log[-40:])
            self.assertEqual(
                self.account.wrong[:3], [], "a Drover's record of its grants is not what it holds"
            )
            self.assertFalse(self.thread.is_alive(), "Warden's loop did not end\n" + log)
            d = self.server.d
            if serving:
                self.assertEqual(jobs, [], "jobs left under Warden at the test's end\n" + log)
                self.assertEqual(sorted(d.jobs), [], "jobs left in the dispatcher\n" + log)
                self.assertEqual(sorted(d.admits), [], "admissions left\n" + log)
                held = {
                    n: (len(r.places), len(r.shared))
                    for n, r in d.res.items()
                    if r.places or r.shared
                }
                self.assertEqual(held, {}, "resources left held\n" + log)
                self.assertEqual(d.used, 0, "lanes left in use\n" + log)
            most = max(self.budget, d.budget) + d.s.overdraft
            self.assertLessEqual(
                self.server.peak,
                most,
                "more lanes in use at once than the budget and the overdraft\n" + log,
            )
            if not self.faults:
                said = [x for x in self.log if "FAULT" in x or "CRASHED" in x]
                self.assertEqual(said, [], "Warden said a FAULT or a CRASHED")
        finally:
            shutil.rmtree(self.dir, ignore_errors=True)

    def stamp(self, name, secs=0.4, **more):
        return dict(
            {
                "name": name,
                "plain": True,
                "run": [sys.executable, "-c", STAMP, self.times, name, str(secs)],
            },
            **more,
        )

    def unit(self, name, secs=0.4, wait=None, **more):
        """As `stamp`, but its start is the moment its process was made, which load does not
        delay as it does an interpreter's start-up; with `wait` (folder, prefix, n) it holds its
        lane until the notes there show n at once, 30 s at most, and then sleeps
        (fixtures/unit.py, topics/ninja-build-flake.md)."""
        run = [
            sys.executable,
            os.path.join(HERE, "fixtures", "unit.py"),
            self.times,
            name,
            str(secs),
        ]
        if wait:
            run += [wait[0], wait[1], str(wait[2])]
        return dict({"name": name, "plain": True, "run": run}, **more)

    def write(self, name, processes, **header):
        folder = os.path.join(self.dir, name)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "job.json")
        # System load came with version 0.11: a job that asks for it says so (FA-9).
        version = "0.11" if "system-load" in json.dumps([processes, header]) else "0.2"
        job = dict(
            {"project": "t", "job": name, "version": version, "processes": processes}, **header
        )
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        return path

    def job(self, name, processes, width=None, replace=None, **header):
        """Run a job under this test's Warden; returns (exit code, record, what it said)."""
        path = self.write(name, processes, **header)
        said = []
        logs = os.path.join(self.dir, name, "logs")
        code = run(path, width=width, logs=logs, say=said.append, warden=self.pipe, replace=replace)
        record = None
        if os.path.exists(os.path.join(logs, "result.json")):
            with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
                record = json.load(f)
        return code, record, said

    def lock_byte(self, path):
        """The lock file at `path`, open, locked as a tool of a project's own does it (spec/
        job-file.md section 6); None if it is held."""
        import msvcrt

        os.makedirs(os.path.dirname(path), exist_ok=True)
        f = open(path, "a+b")
        os.lseek(f.fileno(), 1 << 30, os.SEEK_SET)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            f.close()
            return None
        return f

    def together(self, *jobs):
        """Run several jobs at once; returns their results in order."""
        out = [None] * len(jobs)

        def one(i, args, header):
            out[i] = self.job(*args, **header)

        threads = [
            threading.Thread(
                target=one, args=(i, j[:2], j[2] if len(j) > 2 else {}), name="job-%s" % j[0]
            )
            for i, j in enumerate(jobs)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        stuck = [t.name for t in threads if t.is_alive()]
        self.assertEqual(stuck, [], "jobs still running after 120 s")
        return out

    def spans(self):
        """{unit: (began, ended)} from the files the units left."""
        marks = {}
        for f in os.listdir(self.times):
            when, sign, name = f.split(" ", 2)
            marks.setdefault(name, {})[sign] = float(when)
        return {n: (m["+"], m["-"]) for n, m in marks.items() if "-" in m}

    def most_at_once(self, names=None):
        events = []
        for n, (a, b) in self.spans().items():
            if names is None or n in names:
                events += [(a, 1), (b, -1)]
        most = now = 0
        for _, d in sorted(events):
            now += d
            most = max(most, now)
        return most

    def state(self):
        # 30 s, not the 5 s a watcher waits: a stall of the machine of about 10 s left a test
        # with no answer (2026-12-18).
        link = Link.connect(self.pipe)
        try:
            return link.ask({"t": "watch", "once": True}, timeout=30.0)
        finally:
            link.close()


class Lanes(WardenCase):
    def test_two_jobs_share_one_budget(self):
        a, b = self.together(
            ("a", [self.stamp("a%d" % i) for i in range(6)]),
            ("b", [self.stamp("b%d" % i) for i in range(6)]),
        )
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        self.assertEqual(a[1]["counts"]["pass"] + b[1]["counts"]["pass"], 12)
        # Never more than the budget at once, by Warden's count and by the units' own clocks.
        self.assertEqual(self.server.peak, 3)
        self.assertLessEqual(self.most_at_once(), 3)
        # Both jobs ran at the same time: neither waited for the other to end.
        spans = self.spans()
        first_b = min(v[0] for n, v in spans.items() if n.startswith("b"))
        last_a = max(v[1] for n, v in spans.items() if n.startswith("a"))
        self.assertLess(first_b, last_a)
        self.assertEqual(self.state()["jobs"], [])

    def test_a_job_file_s_order_and_results_hold_under_warden(self):
        py = [sys.executable, "-c"]
        code, rec, said = self.job(
            "o",
            [
                self.stamp("first", 0.1),
                {
                    "name": "bad",
                    "run": py + ["import sys; sys.exit(3)"],
                    "plain": True,
                    "after": ["first"],
                },
                self.stamp("never", 0.1, after=["bad"]),
                self.stamp("anyway", 0.1, after=[{"name": "bad", "ended": True}]),
                self.stamp("last", 0.1, after="all"),
            ],
        )
        got = {u["name"]: u["result"] for u in rec["units"]}
        self.assertEqual(
            (code, got),
            (1, {"first": "pass", "bad": "fail", "never": None, "anyway": "pass", "last": "pass"}),
            said,
        )

    def test_a_process_with_slots(self):
        fx = [sys.executable, os.path.join(HERE, "fixtures", "runfx.py")]
        code, rec, said = self.job(
            "s", [{"name": "p", "run": fx + ["locks"]}], resources=[{"name": "one"}]
        )
        self.assertEqual((code, rec["counts"]["pass"]), (0, 5), said)
        # A unit ended at its limit costs its copy: the others are run again, and Warden's
        # count comes back to nothing.
        code, rec, said = self.job("l", [{"name": "p", "run": fx + ["limit"]}])
        got = {u["name"]: u["result"] for u in rec["units"]}
        self.assertEqual(
            (code, got), (1, {"p/hang": "error", "p/beside": "pass", "p/second-try": "pass"}), said
        )
        self.assertEqual((self.state()["used"], self.state()["jobs"]), (0, []))

    def test_a_pass_stops_looking_at_units_once_no_copy_has_a_place(self):
        # Drover looked at every unit that waited, in every pass, for a copy to take it: its
        # work grew with the units listed, and 4,000 units of 10 ms went at 112 a second where
        # 1,000 went at 336 (the review of 0.17.2, RU12). Counted, not timed: a pass stops
        # once no copy has a place, so the looks go with the places and not with the units. The
        # job allows more copies than its lanes ever need, as a real one does: one more could
        # always be started, and the pass must stop all the same.
        from unittest import mock

        from drover.run import Runner

        fx = [sys.executable, os.path.join(HERE, "fixtures", "runfx.py")]
        count = mock.patch.object(Runner, "fits", autospec=True, side_effect=Runner.fits)
        with count as seen:
            code, rec, said = self.job("m", [{"name": "p", "copies": 8, "run": fx + ["many"]}])
        self.assertEqual((code, rec["counts"]["pass"]), (0, 300), said)
        self.assertLess(seen.call_count, 3000)

    def test_the_pass_that_offers_stops_once_no_ready_unit_could_be_placed(self):
        # The pass took every ready unit in turn, in every pass, though no copy had a place
        # for any (RU12). Counted, not timed: by the units it takes from the job's units by
        # name, which it does for each ready unit it looks at.
        from unittest import mock

        from drover.run import Runner

        class Counting(dict):
            taken = 0

            def __getitem__(self, key):
                Counting.taken += 1
                return dict.__getitem__(self, key)

        made = Runner.__init__

        def counted(runner, *args, **kw):
            made(runner, *args, **kw)
            runner.units = Counting()

        fx = [sys.executable, os.path.join(HERE, "fixtures", "runfx.py")]
        with mock.patch.object(Runner, "__init__", counted):
            code, rec, said = self.job("m", [{"name": "p", "copies": 8, "run": fx + ["many"]}])
        self.assertEqual((code, rec["counts"]["pass"]), (0, 300), said)
        self.assertLess(Counting.taken, 6000)

    def test_a_unit_wider_than_the_budget_is_refused(self):
        code, rec, said = self.job(
            "w", [self.stamp("wide", 0.1, defaults={"w": 9}), self.stamp("fine", 0.1)]
        )
        got = {u["name"]: (u["result"], u["why"]) for u in rec["units"]}
        self.assertEqual(got["fine"], ("pass", None))
        self.assertIn("above the budget of 3", got["wide"][1])
        self.assertEqual(code, 1)

    def test_a_tool_gets_a_width_within_the_budget(self):
        code, rec, said = self.job(
            "t",
            [
                {
                    "name": "tool",
                    "plain": True,
                    "width": [2, 8],
                    "run": [
                        sys.executable,
                        "-c",
                        "import sys; sys.exit(0 if sys.argv[1] == '3' else 9)",
                        "{n}",
                    ],
                }
            ],
        )
        self.assertEqual(code, 0, said)

    def test_a_plain_process_finds_its_width_in_the_environment(self):
        want = "import os, sys; sys.exit(0 if os.environ.get('DROVER_WIDTH') == sys.argv[1] else 9)"
        code, rec, said = self.job(
            "t",
            [
                {
                    "name": "tool",
                    "plain": True,
                    "width": [2, 8],
                    "run": [sys.executable, "-c", want, "3"],
                },
                {
                    "name": "one",
                    "plain": True,
                    "after": ["tool"],
                    "env": {"DROVER_WIDTH": "7"},
                    "run": [sys.executable, "-c", want, "1"],
                },
            ],
        )
        self.assertEqual(code, 0, said)
        self.assertEqual(
            {u["name"]: u["result"] for u in rec["units"]}, {"tool": "pass", "one": "pass"}
        )

    def test_a_sleep_of_the_machine_is_no_part_of_a_job_s_or_a_grant_s_age(self):
        # The machine sleeps ten minutes while a unit runs: Warden showed the job and its grant
        # ten minutes older as it woke (owner, 2026-12-13: sleep and hibernation are left out of
        # every duration).
        from test_awake import Slept

        out = {}
        with Slept(600, after=1.0):
            t = threading.Thread(
                target=lambda: out.update(r=self.job("a", [self.stamp("a0", 3.0)]))
            )
            t.start()
            time.sleep(1.8)
            jobs = self.state()["jobs"]
            t.join(60)
        self.assertEqual(out["r"][0], 0, out["r"][2])
        self.assertEqual(len(jobs), 1, jobs)
        self.assertLess(jobs[0]["for"], 60, jobs)
        self.assertTrue(jobs[0]["grants"], jobs)
        self.assertLess(jobs[0]["grants"][0]["for"], 60, jobs)
        self.assertLess(out["r"][1]["wall"], 60)


class Ports(WardenCase):
    """A port for each copy of a process that asks, from Warden's range, held for the job's run
    and never by two jobs at once (job-file.md section 6g; owner, 2026-12-13)."""

    budget = 4

    def test_two_jobs_at_once_never_share_a_port(self):
        hold = (
            "import os, sys, time; open(sys.argv[1], 'w').write(os.environ['DROVER_PORT']); "
            "time.sleep(1.5)"
        )

        def job(name):
            return (
                name,
                [
                    {
                        "name": "p%d" % i,
                        "plain": True,
                        "port": True,
                        "run": [
                            sys.executable,
                            "-c",
                            hold,
                            os.path.join(self.times, "%s-%d" % (name, i)),
                        ],
                    }
                    for i in range(2)
                ],
                {"version": "0.18"},
            )

        a, b = self.together(job("a"), job("b"))
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        got = {}
        for f in os.listdir(self.times):
            with open(os.path.join(self.times, f)) as fh:
                got[f] = int(fh.read())
        self.assertEqual(len(got), 4)
        self.assertEqual(len(set(got.values())), 4, got)
        self.assertTrue(all(self.server.span[0] <= x <= self.server.span[1] for x in got.values()))
        # Given back with each job's end, which Warden may take a moment after the job's
        # Drover has returned: a full run saw them still held (2026-12-18).
        deadline = time.time() + 10
        while self.server.ports and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.server.ports, {})

    def test_a_job_that_wants_more_ports_than_are_free_is_refused(self):
        self.server.span = (7790, 7790)
        code, rec, said = self.job(
            "many",
            [
                {"name": "p%d" % i, "plain": True, "port": True, "run": [sys.executable, "-V"]}
                for i in range(2)
            ],
            version="0.18",
        )
        self.assertNotEqual(code, 0)
        self.assertIn("fewer are free in 7790-7790", " ".join(said))
        self.assertEqual(self.server.ports, {})

    def test_a_job_refused_for_its_ports_leaves_free_what_its_header_held(self):
        # The review of 0.21.2, WC-1: its holds for its run were granted before its ports were
        # found wanting, and stayed until Warden's restart; the next job was refused as busy.
        self.server.span = (7790, 7790)
        res = [{"name": "one", "scope": "project"}]
        code, rec, said = self.job(
            "many",
            [
                {"name": "p%d" % i, "plain": True, "port": True, "run": [sys.executable, "-V"]}
                for i in range(2)
            ],
            version="0.18",
            resources=res,
            needs=[{"name": "one"}],
        )
        self.assertNotEqual(code, 0)
        self.assertIn("fewer are free in 7790-7790", " ".join(said))
        code, rec, said = self.job(
            "next", [self.stamp("n0", 0.1)], resources=res, needs=[{"name": "one", "wait": False}]
        )
        self.assertEqual(code, 0, said)


ASKS = """import json, os, sys, time
sys.path.insert(0, %r)
from drover.process import NoPorts, serve
out, secs, n = sys.argv[1], float(sys.argv[2]), int(sys.argv[3])
def run(name, unit):
    try:
        got = unit.ports(n)
    except NoPorts as e:
        return "skip", str(e)
    with open(os.path.join(out, name + ".part"), "w") as f:
        json.dump(got, f)
    os.replace(os.path.join(out, name + ".part"), os.path.join(out, name))
    until = time.time() + 30
    while secs < 0 and not os.path.exists(os.path.join(out, "go")) and time.time() < until:
        time.sleep(0.02)
    time.sleep(max(0.0, secs))
sys.exit(serve(sys.argv[4:], run))
""" % os.path.dirname(HERE)


def asks(out, secs, n, *units):
    """A process whose units each ask for `n` ports, write them to `out`, and run `secs`; below 0,
    until a file `go` is there."""
    return {"name": "asks", "run": [sys.executable, "-c", ASKS, out, str(secs), str(n), *units]}


class AskedPorts(WardenCase):
    """Ports that a process asks for as it runs (spec/droverish.md section 4d): never by two jobs at
    once, and given back as the unit is done, before the job is."""

    budget = 4

    def read(self, name):
        with open(os.path.join(self.times, name)) as f:
            return json.load(f)

    def test_a_message_that_warden_cannot_use_is_told_so(self):
        from warden.messages import problem

        self.assertIsNone(problem({"t": "ports", "a": 1, "n": 32}))
        self.assertIsNone(problem({"t": "ports_back", "ports": [7700]}))
        for wrong in (
            {"t": "ports", "n": 1},
            {"t": "ports", "a": 1, "n": 0},
            {"t": "ports", "a": 1, "n": 33},
            {"t": "ports", "a": 1, "n": "6"},
            {"t": "ports_back"},
            {"t": "ports_back", "ports": 7700},
            {"t": "ports_back", "ports": ["7700"]},
        ):
            self.assertIsNotNone(problem(wrong), wrong)

    def test_two_jobs_that_ask_at_once_share_none(self):
        a, b = self.together(
            ("a", [asks(self.times, 1.5, 6, "a1")], {}), ("b", [asks(self.times, 1.5, 6, "b1")], {})
        )
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        got = self.read("a1") + self.read("b1")
        self.assertEqual((len(got), len(set(got))), (12, 12), got)
        first, last = self.server.span
        self.assertTrue(all(first <= port <= last for port in got), got)

    def test_a_unit_s_are_free_for_the_job_s_next_and_too_many_are_refused_with_the_reason(self):
        # Four are all there are: the second unit has the first's.
        self.server.span = (7790, 7793)
        code, rec, said = self.job("one", [asks(self.times, 0.0, 4, "a", "b")])
        self.assertEqual(code, 0, said)
        self.assertEqual(sorted(self.read("a")), [7790, 7791, 7792, 7793])
        self.assertEqual(sorted(self.read("b")), [7790, 7791, 7792, 7793])
        code, rec, said = self.job("five", [asks(self.times, 0.0, 5, "c")])
        self.assertEqual(code, 0, said)
        self.assertEqual(rec["units"][0]["result"], "skip")
        self.assertIn("fewer are free in 7790-7793", rec["units"][0]["msg"])
        deadline = time.time() + 10
        while self.server.ports and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.server.ports, {})


class PortFree(unittest.TestCase):
    """A port something listens on is not given, whichever addresses it listens on (the review of
    0.21.2, WP-2)."""

    def listen(self, family, host, v6only=None):
        s = socket.socket(family, socket.SOCK_STREAM)
        self.addCleanup(s.close)
        if v6only is not None:
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, v6only)
        s.bind((host, 0))
        s.listen(1)
        return s.getsockname()[1]

    def test_a_port_listened_on_is_not_free(self):
        for family, host, v6only in (
            (socket.AF_INET, "127.0.0.1", None),
            (socket.AF_INET, "0.0.0.0", None),
            (socket.AF_INET6, "::1", 1),
            (socket.AF_INET6, "::", 1),
            (socket.AF_INET6, "::", 0),  # for both families, as Node listens with no host given
        ):
            with self.subTest(host=host, v6only=v6only):
                self.assertFalse(portage.free(self.listen(family, host, v6only)))

    def test_without_ipv6_a_port_is_still_found(self):
        real = socket.socket

        class NoAddress(real):
            def bind(self, address):
                if self.family == socket.AF_INET6:
                    raise OSError(None, "no such address", None, 10049)
                super().bind(address)

        def no_family(family, kind):
            if family == socket.AF_INET6:
                raise OSError(None, "no such family", None, 10047)
            return real(family, kind)

        for without in (NoAddress, no_family):
            with self.subTest(without=without.__name__):
                with mock.patch.object(portage.socket, "socket", without):
                    self.assertIsNotNone(portage.pick(1))


class Leave(WardenCase):
    """A process that says `leave` (job-file.md section 6h): what its units held stays granted
    until it has left (owner, 2026-12-13: "Held until it has left")."""

    budget = 2

    def test_a_unit_run_again_waits_for_the_lanes_the_leaving_copy_kept(self):
        # Two lanes in all: `hang` reaches its limit while `beside` runs beside it in one copy.
        # The copy takes a second more to leave, and `beside` is granted again only once it has.
        fx = os.path.join(HERE, "fixtures", "leave.py")
        code, rec, said = self.job(
            "leave",
            [{"name": "p", "run": [sys.executable, fx, "slots", self.times], "leave": 5}],
            version="0.19",
        )
        self.assertEqual(code, 1, said)
        self.assertEqual(
            {u["name"]: u["result"] for u in rec["units"]}, {"p/hang": "error", "p/beside": "pass"}
        )
        noted = {}
        for name in ("beside", "cleaned"):
            with open(os.path.join(self.times, name)) as f:
                noted[name] = [float(x.split()[1]) for x in f.read().splitlines()]
        self.assertEqual(len(noted["beside"]), 2, noted)
        self.assertGreaterEqual(noted["beside"][1], noted["cleaned"][0])
        self.assertEqual((rec["errors"], rec["warnings"]), ([], []))
        # Drover's record had them all the while, the units being over (`Account`).
        self.assertGreater(self.account.late, 0)


class Stop(WardenCase):
    """A stop on request, under Warden (the owner, 2026-12-13): what runs finishes, nothing
    more is offered, and Warden is left with nothing of the job."""

    budget = 1

    def test_a_stop_takes_back_the_offers_and_lets_the_unit_that_runs_finish(self):
        work = (
            "import os, sys, time\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from drover.process import serve\n"
            "def work(n, u):\n"
            "    open(os.path.join(sys.argv[2], n), 'w').close()\n"
            "    time.sleep(2 if n == 'a' else 0.1)\n"
            "serve(['a', 'b', 'c'], work)\n"
        )
        path = self.write(
            "stop",
            [{"name": "p", "run": [sys.executable, "-c", work, os.path.dirname(HERE), self.times]}],
        )
        r, w = os.pipe()

        def write():
            end = time.time() + 30
            while not os.path.exists(os.path.join(self.times, "a")) and time.time() < end:
                time.sleep(0.05)
            os.write(w, b"stop\n")

        writer = threading.Thread(target=write, daemon=True)
        writer.start()
        said = []
        logs = os.path.join(self.dir, "stop", "logs")
        try:
            code = run(path, logs=logs, say=said.append, warden=self.pipe, stop_input=r)
        finally:
            writer.join(10)
            # The write end first: its end lets Drover's reader go. Closing a descriptor that a
            # thread is reading waits for that read on Windows.
            os.close(w)
            os.close(r)
        self.assertEqual(code, 5, said)
        with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
            rec = json.load(f)
        self.assertEqual(
            {u["name"]: u["result"] for u in rec["units"]},
            {"p/a": "pass", "p/b": None, "p/c": None},
        )
        self.assertEqual(sorted(os.listdir(self.times)), ["a"])
        end = time.time() + 5
        while self.server.jobs and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(self.server.jobs, {})


class StopThroughWarden(WardenCase):
    """`drover stop JOB` (the owner, 2026-12-13: "Both, input first"; "Repeat, or --now";
    "J-number or a unique name"; "Yes, from either way"): Warden passes the stop to the job's
    Drover, which stops as for a `stop` line on its standard input, and says that it stops."""

    budget = 1

    def ask(self, msg):
        from lanebase import ask

        return ask(self.pipe, msg)

    def until(self, test, secs=30):
        end = time.time() + secs
        while not test() and time.time() < end:
            time.sleep(0.05)
        return test()

    def start(self, name, processes, **header):
        out = {}
        t = threading.Thread(
            target=lambda: out.update(r=self.job(name, processes, **header)),
            name="job-%s" % name,
            daemon=True,
        )
        t.start()
        return t, out

    def entries(self, name):
        return [j for j in self.state()["jobs"] if j["name"] == "t:" + name]

    def ident(self, name):
        """The number Warden gave the job named t:NAME, once its `hello` is in."""
        self.assertTrue(self.until(lambda: self.entries(name)), self.log)
        return self.entries(name)[0]["id"]

    def started(self, unit):
        self.assertTrue(
            self.until(lambda: any(f.endswith(" + " + unit) for f in os.listdir(self.times))),
            self.log,
        )

    def test_drover_stop_lets_what_runs_finish_and_starts_nothing_more(self):
        t, out = self.start(
            "viaw",
            [
                self.stamp("a", 2.0),
                self.stamp("b", 0.1, after=["a"]),
                self.stamp("c", 0.1, after=["a"]),
            ],
        )
        self.started("a")
        ident = self.ident("viaw")
        env = dict(os.environ, WARDEN_PIPE=self.pipe, PYTHONPATH=os.path.dirname(HERE))
        cli = subprocess.run(
            [sys.executable, "-m", "drover", "stop", ident],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=60,
        )
        self.assertEqual(cli.returncode, 0, cli.stdout)
        self.assertIn("%s (t:viaw) is asked to stop: nothing more starts" % ident, cli.stdout)
        t.join(60)
        code, rec, said = out["r"]
        self.assertEqual(code, 5, said)
        self.assertEqual(
            {u["name"]: u["result"] for u in rec["units"]}, {"a": "pass", "b": None, "c": None}
        )
        self.assertEqual(sorted(self.spans()), ["a"])
        self.assertTrue(
            any("stop asked through Warden: nothing more is started" in s for s in said), said
        )
        self.assertTrue(
            any("a stop of %s (t:viaw) is asked" % ident in s for s in self.log), self.log
        )
        self.assertTrue(
            any(
                "%s (t:viaw) is stopping on request, letting what runs finish" % ident in s
                for s in self.log
            ),
            self.log,
        )

    def test_a_second_stop_ends_the_job_at_once_and_the_state_says_it_stops(self):
        t, out = self.start("twice", [self.stamp("a", 30.0), self.stamp("b", 0.1, after=["a"])])
        self.started("a")
        ident = self.ident("twice")
        got = self.ask({"t": "stop", "job": ident})
        self.assertEqual((got["t"], got["job"], got["now"]), ("passed", ident, False), got)
        self.assertTrue(
            self.until(lambda: self.entries("twice")[0]["stopping"] == "graceful"), self.state()
        )
        began = time.time()
        got = self.ask({"t": "stop", "job": ident[2:]})  # by its bare number
        self.assertEqual((got["t"], got["stopping"]), ("passed", "graceful"), got)
        t.join(60)
        self.assertLess(time.time() - began, 20)
        code, rec, said = out["r"]
        self.assertEqual(code, 5, said)
        self.assertTrue(
            any("stop asked again through Warden: the job is ended at once" in s for s in said),
            said,
        )
        self.assertTrue(
            any("%s (t:twice) is stopping on request, at once" % ident in s for s in self.log),
            self.log,
        )

    def test_now_ends_the_job_at_once_in_one_go_by_its_name(self):
        t, out = self.start("now", [self.stamp("a", 30.0)])
        self.started("a")
        began = time.time()
        got = self.ask({"t": "stop", "job": "t:now", "now": True})
        self.assertEqual((got["t"], got["name"], got["now"]), ("passed", "t:now", True), got)
        t.join(60)
        self.assertLess(time.time() - began, 20)
        code, rec, said = out["r"]
        self.assertEqual(code, 5, said)
        self.assertTrue(
            any("stop at once asked through Warden: the job is ended at once" in s for s in said),
            said,
        )

    def test_a_stop_before_the_job_began_ends_it_with_code_5(self):
        res = {"resources": [{"name": "dev", "scope": "machine"}], "needs": [{"name": "dev"}]}
        hold, held = self.start("hold", [self.stamp("h", 30.0)], **res)
        self.started("h")
        late, waited = self.start("late", [self.stamp("l", 0.1)], **res)
        ident = self.ident("late")
        self.assertFalse(self.entries("late")[0]["welcomed"])
        got = self.ask({"t": "stop", "job": ident})
        self.assertEqual(got["t"], "passed", got)
        late.join(30)
        code, _, said = waited["r"]
        self.assertEqual(code, 5, said)
        self.assertTrue(any("stopped on request before the job began" in s for s in said), said)
        self.assertNotIn("l", self.spans())
        self.assertEqual(self.ask({"t": "stop", "job": "t:hold", "now": True})["t"], "passed")
        hold.join(60)
        self.assertEqual(held["r"][0], 5, held["r"][2])

    def test_a_stop_line_before_the_job_began_ends_it_with_code_5(self):
        # It was read only once the job began (found with DS-4 of the review of 0.21.2).
        res = {"resources": [{"name": "dev", "scope": "machine"}], "needs": [{"name": "dev"}]}
        hold, held = self.start("hold", [self.stamp("h", 6.0)], **res)
        self.started("h")
        path = self.write("late", [self.stamp("l", 0.1)], **res)
        logs = os.path.join(self.dir, "late", "logs")
        r, w = os.pipe()
        said = []

        def say(text):
            said.append(text)
            if "waiting: dev is held by" in text:
                os.write(w, b"stop\n")

        try:
            code = run(path, logs=logs, say=say, warden=self.pipe, stop_input=r)
        finally:
            os.close(w)  # first: its end lets Drover's reader go
            os.close(r)
        self.assertEqual(code, 5, said)
        self.assertIn("stopped on request before the job began", said[-1])
        self.assertFalse(os.path.exists(os.path.join(logs, "result.json")))
        hold.join(60)
        self.assertEqual(held["r"][0], 0, held["r"][2])

    def test_a_stop_names_one_job_and_one_whose_drover_takes_it(self):
        self.faults = True  # it provokes one
        from lanebase import PROTOCOL

        one, a = self.start("one", [self.stamp("a", 30.0)], job="dup")
        two, b = self.start("two", [self.stamp("b", 30.0)], job="dup")
        self.assertTrue(self.until(lambda: len(self.entries("dup")) == 2), self.state())
        ids = sorted(j["id"] for j in self.entries("dup"))
        got = self.ask({"t": "stop", "job": "t:dup"})
        self.assertEqual(got["t"], "no", got)
        self.assertIn(
            "2 jobs are named t:dup: %s; name one by its number" % ", ".join(ids), got["why"]
        )
        for asked in ("t:nothing", "J-999", "999"):
            got = self.ask({"t": "stop", "job": asked})
            self.assertEqual(
                (got["t"], got["why"]), ("no", "no job under this Warden is %s" % asked), got
            )
        # A message that names no job is refused, as any message that is wrong.
        self.assertIsNone(self.ask({"t": "stop", "job": " "}))
        # A Drover of a release before: its `hello` says nothing of `stop`.
        link = Link.connect(self.pipe)
        try:
            welcome = link.ask({"t": "hello", "v": PROTOCOL, "job": {"project": "t", "job": "old"}})
            self.assertIn(welcome and welcome["t"], ("welcome", "waiting"), welcome)
            got = self.ask({"t": "stop", "job": "t:old"})
            self.assertEqual(got["t"], "no", got)
            self.assertIn("runs under a Drover of a release before 0.20.0", got["why"])
        finally:
            link.close()
        # Each by its number, the lower case of `J-` too.
        for ident in ids:
            got = self.ask({"t": "stop", "job": ident.lower(), "now": True})
            self.assertEqual((got["t"], got["job"]), ("passed", ident), got)
        one.join(60)
        two.join(60)
        self.assertEqual((a["r"][0], b["r"][0]), (5, 5), (a["r"][2], b["r"][2]))


class Resources(WardenCase):
    budget = 6

    def test_a_machine_resource_is_one_at_a_time_across_jobs(self):
        res = {"resources": [{"name": "dev", "scope": "machine"}]}
        need = {"defaults": {"needs": ["dev"]}}
        a, b = self.together(
            (
                "a",
                [self.stamp("a%d" % i, 0.3, **need) for i in range(3)] + [self.stamp("free-a")],
                res,
            ),
            (
                "b",
                [self.stamp("b%d" % i, 0.3, **need) for i in range(3)] + [self.stamp("free-b")],
                res,
            ),
        )
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        holders = {n for n in self.spans() if not n.startswith("free")}
        self.assertEqual(len(holders), 6)
        self.assertEqual(self.most_at_once(holders), 1)

    def test_a_unit_that_waits_for_a_resource_keeps_no_copy_from_the_units_behind_it(self):
        # Four units that need the job's one resource are listed ahead of four that need
        # nothing; a copy runs one unit at a time. The copy that is idle while the second
        # of the four waits for the resource runs the units behind it.
        fx = [sys.executable, os.path.join(HERE, "fixtures", "runfx.py")]
        code, rec, said = self.job(
            "r",
            [{"name": "p", "run": fx + ["behind"], "copies": 4}],
            resources=[{"name": "one"}],
            env={"DROVER_TEST_TIMES": self.times},
        )
        self.assertEqual((code, rec["counts"]["pass"]), (0, 8), said)
        spans = self.spans()
        longs = [n for n in spans if n.startswith("long")]
        self.assertEqual(self.most_at_once(longs), 1)
        last_short = max(v[1] for n, v in spans.items() if n.startswith("short"))
        self.assertLess(last_short, spans["long3"][0], sorted(spans.items(), key=lambda s: s[1]))

    def test_a_job_s_own_resource_is_its_own(self):
        res = {"resources": [{"name": "dev"}]}  # scope job: not shared

        def unit(name):
            # It holds its place until both have run at once (fixtures/unit.py), however far
            # apart a full machine starts them.
            return {
                "name": name,
                "plain": True,
                "defaults": {"needs": ["dev"]},
                "run": [
                    sys.executable,
                    os.path.join(HERE, "fixtures", "unit.py"),
                    self.times,
                    name,
                    "0.1",
                    self.times,
                    "",
                    "2",
                ],
            }

        self.together(("a", [unit("a0")], res), ("b", [unit("b0")], res))
        self.assertEqual(self.most_at_once(), 2)

    def test_the_smaller_count_is_in_force(self):
        need = {"defaults": {"needs": ["pool"]}}
        self.together(
            (
                "a",
                [self.stamp("a%d" % i, 0.3, **need) for i in range(3)],
                {"resources": [{"name": "pool", "scope": "project", "count": 3}]},
            ),
            (
                "b",
                [self.stamp("b%d" % i, 0.3, **need) for i in range(3)],
                {"resources": [{"name": "pool", "scope": "project", "count": 2}]},
            ),
        )
        self.assertLessEqual(self.most_at_once(), 3)
        # While both jobs were connected, two at most.
        spans = self.spans()
        both_from = max(min(v[0] for n, v in spans.items() if n[0] == j) for j in "ab")
        both_to = min(max(v[1] for n, v in spans.items() if n[0] == j) for j in "ab")
        mid = [n for n, v in spans.items() if v[0] >= both_from and v[1] <= both_to]
        self.assertLessEqual(self.most_at_once(set(mid)), 2)

    def test_a_tree_is_held_by_one_job_and_the_next_waits(self):
        tree = os.path.join(self.dir, "tree")
        os.mkdir(tree)
        needs = {"needs": [{"tree": tree}]}
        a, b = self.together(
            ("a", [self.stamp("a0", 0.5), self.stamp("a1", 0.5)], needs),
            ("b", [self.stamp("b0", 0.5), self.stamp("b1", 0.5)], needs),
        )
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        spans = self.spans()
        first = "a" if spans["a0"][0] < spans["b0"][0] else "b"
        second = "b" if first == "a" else "a"
        self.assertLess(
            max(spans[first + "0"][1], spans[first + "1"][1]),
            min(spans[second + "0"][0], spans[second + "1"][0]),
        )
        self.assertTrue(any("waiting" in s for s in (a[2] + b[2])), (a[2], b[2]))

    def test_a_tree_s_lock_file_goes_from_job_to_job_and_shuts_out_who_has_no_warden(self):
        # The owner, 2026-12-30, "Approve, build it" (topics/tree-lock-file.md).
        tree = os.path.join(self.dir, "tree")
        os.mkdir(tree)
        path = os.path.join(tree, "build", "x.lock")
        header = {"version": "0.34", "needs": [{"tree": tree, "lock": "build/x.lock"}]}
        # Each finds the lock free as it is given the tree, the one before having had both.
        done = self.together(*[(n, [self.stamp(n + "0", 0.2)], header) for n in ("a", "b", "c")])
        for code, rec, said in done:
            self.assertEqual((code, rec and rec["warnings"]), (0, []), said)
        self.assertEqual(self.most_at_once(), 1)
        # A tool has it: the job is refused, and leaves the tree to the next one.
        f = self.lock_byte(path)
        self.assertTrue(f)
        try:
            code, rec, said = self.job("d", [self.stamp("d0", 0.1)], **header)
            self.assertEqual((code, rec), (2, None), said)
            self.assertIn("build/x.lock is held by another program", said[-1])
            code, _, said = self.job("e", [self.stamp("e0", 0.1)], needs=[{"tree": tree}])
            self.assertEqual(code, 0, said)
        finally:
            f.close()
        self.assertNotIn("d0", self.spans())

    def test_jobs_hold_a_tree_shared_together(self):
        tree = os.path.join(self.dir, "tree")
        os.mkdir(tree)
        header = {"version": "0.6", "needs": [{"tree": tree, "mode": "shared"}]}
        # Each holds its lane until both have run at once, however far apart a full machine
        # starts them (fixtures/unit.py).
        both = (self.times, "", 2)
        a, b = self.together(
            ("a", [self.unit("a0", 1.0, wait=both)], header),
            ("b", [self.unit("b0", 1.0, wait=both)], header),
        )
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        self.assertEqual(self.most_at_once(), 2)
        self.assertFalse(any("waiting" in s for s in (a[2] + b[2])), (a[2], b[2]))

    def test_jobs_hold_a_named_resource_shared_together(self):
        # Before release 0.6.0 the header's `mode` was dropped and the job held a place.
        header = {
            "resources": [{"name": "gen", "scope": "project"}],
            "needs": [{"name": "gen", "mode": "shared"}],
        }
        both = (self.times, "", 2)  # as in the test above
        a, b = self.together(
            ("a", [self.unit("a0", 1.0, wait=both)], header),
            ("b", [self.unit("b0", 1.0, wait=both)], header),
        )
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        self.assertEqual(self.most_at_once(), 2)

    def test_a_writer_waits_for_the_readers_and_stops_new_ones(self):
        tree = os.path.join(self.dir, "tree")
        os.mkdir(tree)
        shared = {"version": "0.6", "needs": [{"tree": tree, "mode": "shared"}]}
        out = {}

        def start(name, secs, header):
            def one():
                out[name] = self.job(name, [self.stamp(name + "0", secs)], **header)

            t = threading.Thread(target=one)
            t.start()
            return t

        def until(what):
            deadline = time.time() + 10
            while not what() and time.time() < deadline:
                time.sleep(0.05)
            self.assertTrue(what())

        threads = [start("r", 2.0, shared)]
        until(lambda: os.listdir(self.times))
        threads.append(start("w", 0.5, {"needs": [{"tree": tree}]}))
        until(lambda: any(j["name"] == "t:w" and j.get("wait") for j in self.state()["jobs"]))
        threads.append(start("s", 0.3, shared))  # a reader behind the waiting writer
        for t in threads:
            t.join(60)
        self.assertEqual([out[n][0] for n in "rws"], [0, 0, 0], out)
        spans = self.spans()
        self.assertLess(spans["r0"][1], spans["w0"][0])
        self.assertLess(spans["w0"][1], spans["s0"][0])

    def test_a_job_that_waits_to_hold_a_resource_stops_other_jobs_new_shared_units(self):
        """The review of 0.17.2, DI-7: a job waiting to hold `gen` for its run stopped later
        shared jobs, but not later shared units, and waited until a stream of them had all
        ended (owner, 2026-12-12: "A: in the dispatcher")."""
        gen = [{"name": "gen", "scope": "project"}]
        reader = {"name": "gen", "mode": "shared"}
        out = {}
        # Three streams of readers, each unit offered when the one before it in its stream has
        # ended: they overlap, and `gen` is never free between them.
        streams = [
            self.stamp(
                "r%d-%d" % (s, i),
                0.3 + 0.1 * s,
                defaults={"needs": [reader]},
                **({"after": ["r%d-%d" % (s, i - 1)]} if i else {}),
            )
            for s in range(3)
            for i in range(8)
        ]
        t = threading.Thread(target=lambda: out.update(r=self.job("r", streams, resources=gen)))
        t.start()
        deadline = time.time() + 10
        while len(os.listdir(self.times)) < 3 and time.time() < deadline:
            time.sleep(0.02)
        code, rec, said = self.job(
            "w", [self.stamp("w0", 0.2)], resources=gen, needs=[{"name": "gen"}]
        )
        t.join(60)
        self.assertEqual((code, out["r"][0]), (0, 0), (said, out["r"][2]))
        spans = self.spans()
        readers = sorted(v for n, v in spans.items() if n.startswith("r"))
        told = sorted(
            (round(v[0] - readers[0][0], 2), round(v[1] - readers[0][0], 2), n)
            for n, v in spans.items()
        )
        # It began once the readers that held it had ended, and well before the last of them.
        self.assertFalse(
            [v for v in readers if v[0] < spans["w0"][1] and v[1] > spans["w0"][0]], told
        )
        self.assertLess(spans["w0"][1], readers[-6][0], told)

    def _beside(self, long_job, header):
        """Run `long_job` and, once its unit has started, job "b" with `header`."""
        got = [None]

        def long():
            got[0] = self.job(*long_job[:2], **long_job[2])

        t = threading.Thread(target=long)
        t.start()
        deadline = time.time() + 10
        while not os.listdir(self.times) and time.time() < deadline:
            time.sleep(0.05)
        b = self.job("b", [self.stamp("b0", 0.1, **header.pop("unit", {}))], **header)
        t.join(30)
        return got[0], b

    def test_a_job_that_waits_to_begin_is_ended_at_its_wait_limit(self):
        tree = os.path.join(self.dir, "tree")
        os.mkdir(tree)
        # The holder's own limit ends nothing: its unit runs, so its clock does not.
        a, (code, rec, said) = self._beside(
            (
                "a",
                [self.stamp("a0", 4.0)],
                {"version": "0.7", "limits": {"wait": 1.0}, "needs": [{"tree": tree}]},
            ),
            {"version": "0.7", "limits": {"wait": 1.5}, "needs": [{"tree": tree}]},
        )
        self.assertEqual((code, rec), (4, None), said)
        self.assertTrue(
            any("past its wait limit of 1.5 s" in s and "held by t:a" in s for s in said), said
        )
        self.assertEqual(a[0], 0, a[2])
        self.assertNotIn("b0", self.spans())

    def test_a_job_whose_units_only_wait_is_ended_at_its_wait_limit(self):
        import drover.run

        res = [{"name": "dev", "scope": "machine"}]
        need = {"defaults": {"needs": ["dev"]}}
        early, drover.run.WAIT_SAY = drover.run.WAIT_SAY, 0.5
        try:
            a, (code, rec, said) = self._beside(
                ("a", [self.stamp("a0", 4.0, **need)], {"resources": res}),
                {"version": "0.7", "limits": {"wait": 2.0}, "resources": res, "unit": need},
            )
        finally:
            drover.run.WAIT_SAY = early
        self.assertEqual(code, 4, said)
        self.assertIn("it was waiting for dev, held by t:a", rec["stopped"])
        self.assertIn("past its wait limit of 2 s", rec["stopped"])
        self.assertEqual(rec["units"][0]["result"], None)
        # Early in the wait it said what it waited for, once.
        self.assertEqual(
            len([s for s in said if s.startswith("drover: waiting for dev, held by t:a")]), 1, said
        )
        self.assertTrue(any(s.startswith("WAITED") for s in said), said)
        self.assertEqual(a[0], 0, a[2])
        self.assertEqual(self.state()["jobs"], [])

    def _short_default(self, long_job, header):
        """`_beside`, with a default wait limit of 1 s and the early line at 0.5 s."""
        import drover.run

        keep = drover.run.WAIT_LIMIT, drover.run.WAIT_SAY
        drover.run.WAIT_LIMIT, drover.run.WAIT_SAY = 1.0, 0.5
        try:
            return self._beside(long_job, header)
        finally:
            drover.run.WAIT_LIMIT, drover.run.WAIT_SAY = keep

    def test_the_default_wait_limit_leaves_out_a_wait_for_lanes_alone(self):
        # One unit holds every lane for three times the default limit; the job behind it
        # names no limit, waits for lanes only, and runs (owner, 2026-12-04).
        a, (code, rec, said) = self._short_default(
            ("a", [self.stamp("a0", 3.0, defaults={"w": 6})], {}), {}
        )
        self.assertEqual((code, rec["counts"]["pass"]), (0, 1), said)
        self.assertEqual(
            len(
                [
                    s
                    for s in said
                    if s.startswith("drover: waiting for free lanes")
                    and "the default wait limit leaves this wait out" in s
                ]
            ),
            1,
            said,
        )
        self.assertEqual(a[0], 0, a[2])
        spans = self.spans()
        self.assertLess(spans["a0"][1], spans["b0"][0] + 0.2)

    def test_the_default_wait_limit_leaves_out_a_wait_for_lanes_with_a_width_too(self):
        a, (code, rec, said) = self._short_default(
            ("a", [self.stamp("a0", 3.0, defaults={"w": 6})], {}), {"width": 3}
        )
        self.assertEqual((code, rec["counts"]["pass"]), (0, 1), said)
        self.assertTrue(any("with at most 3 of" in s for s in said), said)
        self.assertEqual(a[0], 0, a[2])

    def test_a_wait_limit_the_job_file_names_covers_a_wait_for_lanes(self):
        a, (code, rec, said) = self._short_default(
            ("a", [self.stamp("a0", 3.0, defaults={"w": 6})], {}),
            {"version": "0.7", "limits": {"wait": 1.0}},
        )
        self.assertEqual(code, 4, said)
        self.assertIn("it was waiting for free lanes", rec["stopped"])
        self.assertIn("past its wait limit of 1 s", rec["stopped"])
        self.assertEqual(a[0], 0, a[2])
        self.assertNotIn("b0", self.spans())

    def test_the_default_wait_limit_covers_a_wait_for_a_resource(self):
        res = [{"name": "dev", "scope": "machine"}]
        need = {"defaults": {"needs": ["dev"]}}
        a, (code, rec, said) = self._short_default(
            ("a", [self.stamp("a0", 3.0, **need)], {"resources": res}),
            {"resources": res, "unit": need},
        )
        self.assertEqual(code, 4, said)
        self.assertIn("it was waiting for dev, held by t:a", rec["stopped"])
        self.assertIn("past its wait limit of 1 s", rec["stopped"])
        self.assertNotIn("free lanes", rec["stopped"])
        self.assertEqual(a[0], 0, a[2])

    def test_the_default_wait_limit_leaves_out_a_wait_between_timing_work_and_system_load(self):
        # Either way round, and for a job that asks for load in its header and so waits to
        # begin (owner, 2026-12-11).
        self.server.d.load = (self.server.d.load[0], 8)
        timing, load = {"priority": "timing"}, {"defaults": {"needs": ["system-load"]}}
        cases = {
            "load waits": (timing, {"unit": load}),
            "the job waits to begin": (timing, {"needs": ["system-load"]}),
            "timing waits": (load, {"unit": timing}),
        }
        for case, (first, header) in cases.items():
            with self.subTest(case):
                for name in os.listdir(self.times):
                    os.remove(os.path.join(self.times, name))
                a, (code, rec, said) = self._short_default(
                    ("a", [self.stamp("a0", 3.0, **first)], {"version": "0.17"}),
                    dict(header, version="0.17"),
                )
                self.assertEqual((code, a[0]), (0, 0), (said, a[2]))
                spans = self.spans()
                self.assertGreaterEqual(spans["b0"][0], spans["a0"][1], spans)

    def test_a_wait_limit_the_job_file_names_covers_a_wait_for_system_load(self):
        for header in (
            {"unit": {"defaults": {"needs": ["system-load"]}}},
            {"needs": ["system-load"]},
        ):
            with self.subTest(header):
                for name in os.listdir(self.times):
                    os.remove(os.path.join(self.times, name))
                a, (code, rec, said) = self._short_default(
                    ("a", [self.stamp("a0", 3.0, priority="timing")], {"version": "0.17"}),
                    dict(header, version="0.17", limits={"wait": 1.0}),
                )
                self.assertEqual((code, a[0]), (4, 0), (said, a[2]))
                self.assertTrue(
                    any("past its wait limit of 1 s" in s and "system-load" in s for s in said),
                    said,
                )

    def test_the_default_wait_limit_covers_a_wait_for_system_load_and_a_resource(self):
        # The job is told of the resource, though it names system load first.
        res = [{"name": "dev", "scope": "machine"}]
        both = ["system-load", "dev"]
        for header in ({"unit": {"defaults": {"needs": both}}}, {"needs": both}):
            with self.subTest(header):
                for name in os.listdir(self.times):
                    os.remove(os.path.join(self.times, name))
                a, (code, rec, said) = self._short_default(
                    (
                        "a",
                        [self.stamp("a0", 3.0, priority="timing", defaults={"needs": ["dev"]})],
                        # No wait limit for the holder: the default of 1 s is for `b`, and
                        # ended `a` itself in a stall of the machine (2026-12-18).
                        {"version": "0.17", "resources": res, "limits": {"wait": None}},
                    ),
                    dict(header, version="0.17", resources=res),
                )
                self.assertEqual((code, a[0]), (4, 0), (said, a[2]))
                self.assertTrue(
                    any(
                        "past its wait limit of 1 s" in s and "waiting for dev, held by t:a" in s
                        for s in said
                    ),
                    said,
                )

    def test_a_wait_for_lanes_after_one_for_a_resource_is_said_as_one_for_lanes(self):
        # `b` waits for dev until it has been seen to, and then for three times the default limit
        # for lanes alone: `full` took them all meanwhile. `hold` lets go at a word and not after a
        # time: a second's sleep took two on a full machine, past the limit.
        res = [{"name": "dev", "scope": "machine"}]
        seen = os.path.join(self.dir, "seen")
        hold = self.stamp("hold", defaults={"needs": ["dev"]})
        hold["run"] = [sys.executable, "-c", HOLD, self.times, "hold", seen]
        out, waits = {}, []

        def start(name, units, **header):
            t = threading.Thread(target=lambda: out.update({name: self.job(name, units, **header)}))
            t.start()
            return t

        def until(test):
            end = time.time() + 30
            while not test() and time.time() < end:
                time.sleep(0.02)

        import drover.run

        keep, drover.run.WAIT_LIMIT = drover.run.WAIT_LIMIT, 1.5
        try:
            threads = [
                start("hold", [hold], resources=res),
                start("full", [self.stamp("f%d" % i, 5.0) for i in range(5)]),
            ]
            until(lambda: len(os.listdir(self.times)) == 6)
            threads.append(
                start(
                    "b", [self.stamp("b", 0.1, defaults={"needs": ["dev"], "w": 3})], resources=res
                )
            )
            while any(t.is_alive() for t in threads):
                waits += [
                    j["wait"]
                    for j in self.state()["jobs"]
                    if j["name"] == "t:b" and j["wait"] and j["wait"] not in waits
                ]
                if waits and not os.path.exists(seen):
                    open(seen, "w").close()
                time.sleep(0.02)
        finally:
            drover.run.WAIT_LIMIT = keep
        self.assertEqual({n: v[0] for n, v in out.items()}, {"hold": 0, "full": 0, "b": 0}, out)
        self.assertEqual(
            waits, [{"for": "dev", "holder": "t:hold"}, {"for": "lanes", "holder": None}]
        )

    def test_a_job_that_will_not_wait_is_refused(self):
        tree = os.path.join(self.dir, "tree")
        os.mkdir(tree)
        got = [None]

        def long():
            got[0] = self.job("a", [self.stamp("a0", 1.5)], needs=[{"tree": tree}])

        t = threading.Thread(target=long)
        t.start()
        deadline = time.time() + 10
        while not os.listdir(self.times) and time.time() < deadline:
            time.sleep(0.05)
        code, rec, said = self.job(
            "b", [self.stamp("b0", 0.1)], needs=[{"tree": tree, "wait": False}]
        )
        t.join(30)
        self.assertEqual((code, rec), (2, None), said)
        self.assertTrue(any("is held by t:a" in s for s in said), said)
        self.assertEqual(got[0][0], 0)


class Loss(WardenCase):
    def test_status_shows_a_running_job(self):
        got = [None]

        def long():
            got[0] = self.job("a", [self.stamp("a%d" % i, 1.0) for i in range(5)])

        t = threading.Thread(target=long)
        t.start()
        deadline = time.time() + 10
        state = None
        while time.time() < deadline:
            state = self.state()
            if state["jobs"] and state["jobs"][0]["lanes"] == 3:
                break
            time.sleep(0.05)
        t.join(30)
        job = state["jobs"][0]
        self.assertEqual((job["name"], job["lanes"], len(job["running"])), ("t:a", 3, 3))
        self.assertEqual((state["used"], state["budget"]), (3, 3))

    def test_a_lost_warden_ends_the_job(self):
        got = [None]

        def long():
            got[0] = self.job("a", [self.stamp("a0", 30)])

        t = threading.Thread(target=long)
        t.start()
        deadline = time.time() + 10
        while not os.listdir(self.times) and time.time() < deadline:
            time.sleep(0.05)
        t0 = time.time()
        self.server.stop()
        t.join(20)
        code, rec, said = got[0]
        self.assertEqual(code, 3, said)
        self.assertLess(time.time() - t0, 10)
        self.assertTrue(any("Warden was lost" in s for s in said), said)

    def test_a_killed_drover_takes_its_units_with_it_and_then_frees_what_it_held(self):
        pidfile = os.path.join(self.dir, "pid")
        code = (
            "import os, sys, time\nopen(sys.argv[1], 'w').write(str(os.getpid()))\ntime.sleep(60)\n"
        )
        path = self.write(
            "k",
            [
                {
                    "name": "sleeper",
                    "plain": True,
                    "defaults": {"needs": ["dev"]},
                    "run": [sys.executable, "-c", code, pidfile],
                }
            ],
            resources=[{"name": "dev", "scope": "machine"}],
        )
        env = dict(os.environ, WARDEN_PIPE=self.pipe, PYTHONPATH=os.path.dirname(HERE))
        env.pop("DROVER_STANDALONE", None)
        drover = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "drover",
                "run",
                path,
                "--logs",
                os.path.join(self.dir, "k", "logs"),
            ],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.time() + 20
            while not (os.path.exists(pidfile) and text(pidfile)) and time.time() < deadline:
                time.sleep(0.05)
            unit = _open_process(int(text(pidfile)))
            self.assertTrue(unit)
            self.assertEqual(self.state()["jobs"][0]["lanes"], 1)
            drover.kill()
            drover.wait(10)
            deadline = time.time() + 10
            while (self.state()["jobs"] or not _exited(unit)) and time.time() < deadline:
                time.sleep(0.1)
            self.assertTrue(_exited(unit), "the unit outlived its Drover")
            self.assertEqual((self.state()["jobs"], self.state()["used"]), ([], 0))
            # What it held is free for the next job.
            code, rec, said = self.job(
                "n",
                [self.stamp("n0", 0.1, defaults={"needs": ["dev"]})],
                resources=[{"name": "dev", "scope": "machine"}],
            )
            self.assertEqual(code, 0, said)
        finally:
            if drover.poll() is None:
                drover.kill()


# A Drover that hangs: it greets Warden, takes a grant with a machine-wide resource, starts a child
# inside Drover's job object, drops the connection and sleeps.
HUNG = (
    "import os, subprocess, sys, time\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from drover.link import Link, PROTOCOL\n"
    "from drover.run import contain\n"
    "contain()\n"
    "link = Link.connect(sys.argv[2])\n"
    "link.send({'t': 'hello', 'v': PROTOCOL, 'job': {'project': 't', 'job': 'hung',\n"
    "           'pid': os.getpid()}, 'resources': [{'name': 'dev', 'scope': 'machine'}]})\n"
    "assert link.conn.poll(10) and b'welcome' in link.conn.recv_bytes()\n"
    "link.send({'t': 'offer', 'units': [{'k': 1, 'unit': 'u', 'needs': [['dev', 'place']]}]})\n"
    "assert link.conn.poll(10) and b'go' in link.conn.recv_bytes()\n"
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
    "open(sys.argv[3], 'w').write(str(child.pid))\n"
    "link.close()\n"
    "time.sleep(120)\n"
)


class Hung(WardenCase):
    grace = 1.5

    def test_a_job_that_names_another_process_as_its_own_is_refused(self):
        # The review of 0.17.2, SE13: Warden watched the process a `hello` named, whoever sent
        # it, and ended it once the connection had been gone for the grace.
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        job = {"project": "t", "job": "false", "pid": other.pid}
        got = link.ask({"t": "hello", "v": "proto-1", "job": job})
        self.assertEqual(got["t"], "no", got)
        self.assertIn(
            "its Drover is process %d, and process %d" % (other.pid, os.getpid()), got["why"]
        )
        self.assertEqual(list(self.server.jobs), [])

    def test_a_job_whose_process_windows_does_not_name_is_believed_and_logged(self):
        # The owner, 2026-12-31: "Believe it and log it". It was believed without a word.
        from warden import connections

        with mock.patch.object(connections, "pipe_client", lambda handle: None):
            link = Link.connect(self.pipe)
            self.addCleanup(link.close)
            job = {"project": "t", "job": "unnamed", "pid": os.getpid()}
            got = link.ask({"t": "hello", "v": "proto-1", "job": job})
        self.assertEqual(got["t"], "welcome", got)
        said = [x for x in self.log if "Windows does not say which process connected" in x]
        self.assertEqual(len(said), 1, self.log)
        self.assertIn("process %d" % os.getpid(), said[0])

    def test_a_job_of_the_test_s_own_process_that_is_lost_does_not_end_the_test(self):
        # `NotThisProcess`: with the real `Processes` this process ended here, with code 3.
        link = Link.connect(self.pipe)
        job = {"project": "t", "job": "lost", "pid": os.getpid()}
        self.assertEqual(link.ask({"t": "hello", "v": "proto-1", "job": job})["t"], "welcome")
        deadline = time.time() + 20
        while not self.server.jobs and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(len(self.server.jobs), 1)
        link.close()
        while self.server.jobs and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(list(self.server.jobs), [], self.log)

    def test_a_drover_that_hangs_without_its_connection_is_ended_after_the_grace(self):
        pidfile = os.path.join(self.dir, "pid")
        hung = subprocess.Popen(
            [sys.executable, "-c", HUNG, os.path.dirname(HERE), self.pipe, pidfile]
        )
        try:
            deadline = time.time() + 20
            while not (os.path.exists(pidfile) and text(pidfile)) and time.time() < deadline:
                time.sleep(0.05)
            child = _open_process(int(text(pidfile)))
            self.assertTrue(child)
            # What it keeps through the grace, what the state says of it and the end at the
            # grace are tested on a set clock (`test_warden_clock.Grace`); here, that the real
            # process is ended with exit code 3, and its child with it.
            self.assertEqual(hung.wait(10), 3)
            deadline = time.time() + 10
            while (self.state()["jobs"] or not _exited(child)) and time.time() < deadline:
                time.sleep(0.1)
            self.assertTrue(_exited(child), "its child outlived it")
            self.assertEqual((self.state()["jobs"], self.state()["used"]), ([], 0))
            self.assertTrue(any("was ended" in s for s in self.log), self.log)
            # What it held is free for the next job.
            code, rec, said = self.job(
                "n",
                [self.stamp("n0", 0.1, defaults={"needs": ["dev"]})],
                resources=[{"name": "dev", "scope": "machine"}],
            )
            self.assertEqual(code, 0, said)
        finally:
            if hung.poll() is None:
                hung.kill()


# A unit that says where its temporary directory is, leaves a file there and one in the job's
# folder, and then sleeps.
LITTER = (
    "import os, sys, time\n"
    "open(os.path.join(os.environ['TEMP'], 'left.bin'), 'wb').write(b'x' * 100000)\n"
    "open(os.path.join(sys.argv[2], 'left.txt'), 'w').write('x')\n"
    "os.makedirs(os.path.join(os.environ['TEMP'], 'deep'))\n"
    "ro = os.path.join(os.environ['TEMP'], 'deep', 'read-only')\n"
    "open(ro, 'w').write('x')\n"
    "os.chmod(ro, 0o444)\n"
    "open(sys.argv[1], 'w').write(os.environ['TEMP'] + chr(10) + sys.argv[2])\n"
    "time.sleep(float(sys.argv[3]))\n"
)


class Temp(WardenCase):
    def litter(self, where, secs=0.0):
        return {
            "name": "litter",
            "plain": True,
            "run": [sys.executable, "-c", LITTER, where, "{jobdir}", str(secs)],
        }

    def emptied(self, root, within=10):
        deadline = time.time() + within
        while self.names(root) and time.time() < deadline:
            time.sleep(0.1)
        return self.names(root)

    @staticmethod
    def names(root):
        """What is in a root, but Warden's mark."""
        return [n for n in os.listdir(root) if n != ROOT_MARK]

    def test_a_job_has_its_folder_under_wardens_root_and_warden_removes_it(self):
        where = os.path.join(self.dir, "where")
        root = self.server.root
        code, rec, said = self.job("a", [self.litter(where)])
        self.assertEqual(code, 0, said)
        temp, jobdir = text(where).split(chr(10))
        self.assertEqual(os.path.dirname(jobdir), root)
        self.assertTrue(temp.startswith(jobdir + os.sep), (temp, jobdir))
        self.assertEqual(self.state()["temp"], root)
        # The Drover of this test is this process, which has not gone: its folder waits, and
        # `status` names it. A handle to a process that has gone lets it go.
        self.assertEqual(self.state()["leaving"], [jobdir])
        self.server.folders.leaving[0][1] = None
        self.assertEqual(self.emptied(root), [])

    def test_a_killed_drover_leaves_nothing(self):
        where = os.path.join(self.dir, "where")
        path = self.write("k", [self.litter(where, 60)])
        env = dict(os.environ, WARDEN_PIPE=self.pipe, PYTHONPATH=os.path.dirname(HERE))
        env.pop("DROVER_STANDALONE", None)
        drover = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "drover",
                "run",
                path,
                "--logs",
                os.path.join(self.dir, "k", "logs"),
            ],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.time() + 20
            while not os.path.exists(where) and time.time() < deadline:
                time.sleep(0.05)
            time.sleep(0.2)
            with open(where) as f:
                temp, jobdir = f.read().split(chr(10))
            self.assertTrue(os.path.exists(os.path.join(temp, "left.bin")))
            self.assertEqual(self.state()["jobs"][0]["temp"], jobdir)
            drover.kill()
            drover.wait(10)
            self.assertEqual(self.emptied(self.server.root), [])
            self.assertEqual(self.state()["leaving"], [])
        finally:
            if drover.poll() is None:
                drover.kill()

    def test_a_drover_that_ends_well_leaves_nothing(self):
        where = os.path.join(self.dir, "where")
        path = self.write("k", [self.litter(where)])
        env = dict(os.environ, WARDEN_PIPE=self.pipe, PYTHONPATH=os.path.dirname(HERE))
        env.pop("DROVER_STANDALONE", None)
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "drover",
                "run",
                path,
                "--logs",
                os.path.join(self.dir, "k", "logs"),
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.emptied(self.server.root), [])

    def test_a_fresh_warden_empties_its_root_but_for_what_is_in_use(self):
        pipe = new_pipe(self)
        root = os.path.join(self.dir, "old-root")
        os.makedirs(os.path.join(root, "J-old", "u-1"))
        os.makedirs(os.path.join(root, "J-busy"))
        os.makedirs(os.path.join(root, ".gone-1-1-J-older"))
        open(os.path.join(root, "J-old", "u-1", "big.bin"), "wb").close()
        log = []
        with open(os.path.join(root, "J-busy", "open.txt"), "w"):
            server = Server(
                pipe,
                Settings(budget=2),
                say=log.append,
                root=root,
            )
            server.start()
            deadline = time.time() + 10
            while self.names(root) != ["J-busy"] and time.time() < deadline:
                time.sleep(0.1)
            self.assertEqual(self.names(root), ["J-busy"])
        server.stop()
        self.assertTrue(any("J-busy" in s and "still in use" in s for s in log), log)
        self.assertTrue(os.path.exists(os.path.join(root, ROOT_MARK)))

    def start_on(self, root):
        log = []
        server = Server(
            new_pipe(self),
            Settings(budget=2),
            say=log.append,
            root=root,
        )
        server.start()
        self.addCleanup(server.stop)
        return log

    def test_a_root_that_cannot_be_used_stops_no_warden_and_is_tried_again(self):
        # The review of 0.21.2, WP-3: Warden ended at its start, and its log said that another
        # Warden had the pipe.
        self.server.stop()
        self.thread.join(10)
        root = os.path.join(self.dir, "not-yet")
        open(root, "w").close()  # a file of that name: no folder can be made
        self.pipe = new_pipe(self)
        self.server = Server(
            self.pipe, Settings(budget=self.budget), say=self.log.append, root=root
        )
        self.server.start()
        self.thread = threading.Thread(target=self.server.serve, daemon=True)
        self.thread.start()
        self.assertTrue(
            any(root + ", the folder for" in s and "cannot be used" in s for s in self.log),
            self.log,
        )
        code, _, said = self.job("a", [self.stamp("a0", 0.1)])
        self.assertEqual(code, 2, said)
        self.assertTrue(
            any("Warden refused the job: its temporary folder" in s for s in said), said
        )
        self.assertEqual(self.state()["jobs"], [])
        # The folder is there now, with what an earlier Warden left in it.
        os.remove(root)
        os.makedirs(os.path.join(root, "J-old"))
        code, _, said = self.job("b", [self.stamp("b0", 0.1), self.stamp("b1", 0.1)])
        self.assertEqual(code, 0, said)
        self.assertEqual(self.job("c", [self.stamp("c0", 0.1)])[0], 0)
        # The two jobs' own folders stay: their Drover is this process, which has not exited.
        self.assertNotIn("J-old", os.listdir(root))
        self.assertEqual(len([n for n in os.listdir(root) if n.startswith("J-")]), 2)
        self.assertTrue(os.path.exists(os.path.join(root, ROOT_MARK)))
        self.assertEqual(len([s for s in self.log if "can be used now" in s]), 1, self.log)

    def test_a_job_whose_folder_cannot_be_made_is_told_so(self):
        # Its connection was cut, and its run said only that Warden was lost.
        self.assertEqual(self.job("a", [self.stamp("a0", 0.1)])[0], 0)
        root = self.server.root
        os.rename(root, root + "-away")
        open(root, "w").close()
        code, _, said = self.job("b", [self.stamp("b0", 0.1)])
        self.assertEqual(code, 2, said)
        self.assertTrue(
            any("Warden refused the job: its temporary folder" in s for s in said), said
        )
        os.remove(root)
        self.assertEqual(self.job("c", [self.stamp("c0", 0.1)])[0], 0)

    def test_a_folder_that_is_not_wardens_is_not_emptied(self):
        # The review of 0.17.2, SE7: a `temp` that names a working folder had its contents
        # removed at Warden's start.
        root = os.path.join(self.dir, "work")
        os.makedirs(os.path.join(root, "src"))
        os.makedirs(os.path.join(root, "J-looks-like-a-job"))
        with open(os.path.join(root, "notes.txt"), "w") as f:
            f.write("mine")
        log = self.start_on(root)
        time.sleep(1.0)
        self.assertEqual(sorted(os.listdir(root)), ["J-looks-like-a-job", "notes.txt", "src"])
        self.assertTrue(any("holds what is not Warden's (notes.txt, src)" in s for s in log), log)

    def test_a_marked_root_is_emptied_of_folders_and_files_alike(self):
        root = os.path.join(self.dir, "marked")
        os.makedirs(os.path.join(root, "J-old"))
        for name in (ROOT_MARK, "stray.txt"):
            open(os.path.join(root, name), "w").close()
        self.start_on(root)
        self.assertEqual(self.emptied(root), [])
        self.assertTrue(os.path.exists(os.path.join(root, ROOT_MARK)))


class Width(WardenCase):
    """`--width N` under Warden: at most N lanes (owner, 2026-12-19; topics/width-cap.md)."""

    budget = 4

    def test_a_job_with_a_width_keeps_to_it(self):
        # Four lanes are free. Every unit holds its lane until three have run at once, however
        # far apart a full machine starts them (fixtures/unit.py).
        three = (self.times, "", 3)
        code, rec, said = self.job(
            "f", [self.unit("f%d" % i, 0.5, wait=three) for i in range(9)], width=3
        )
        self.assertEqual(code, 0, said)
        self.assertEqual(self.most_at_once(), 3)
        self.assertTrue(any("with at most 3 of 4 lanes" in s for s in said), said)
        self.assertEqual(rec["width"], 3)
        self.assertTrue(any("began, with at most 3 lanes" in s for s in self.log), self.log)

    def test_the_lanes_it_does_not_use_are_the_others(self):
        # One unit of a job of at most three lanes, and three of another: each holds its lane
        # until four have run at once, which they do only if nothing is set aside.
        four = (self.times, "", 4)
        f, a = self.together(
            ("f", [self.unit("f0", 0.3, wait=four)], {"width": 3}),
            ("a", [self.unit("a%d" % i, 0.3, wait=four) for i in range(3)]),
        )
        self.assertEqual((f[0], a[0]), (0, 0), f[2] + a[2])
        self.assertEqual(self.most_at_once(), 4)

    def test_a_width_over_the_budget_is_bounded_by_the_budget(self):
        four = (self.times, "", 4)
        code, rec, said = self.job(
            "wide", [self.unit("w%d" % i, 0.2, wait=four) for i in range(6)], width=5
        )
        self.assertEqual(code, 0, said)
        self.assertEqual(self.most_at_once(), 4)
        self.assertEqual(rec["width"], 4)

    def test_a_unit_wider_than_the_job_s_width_is_refused(self):
        # Within the budget of 4 and wider than the job's 2 lanes: it could never be granted,
        # so it is refused at the offer (owner, 2026-12-04).
        code, rec, said = self.job(
            "b", [self.stamp("wide", 0.1, defaults={"w": 3}), self.stamp("fine", 0.1)], width=2
        )
        got = {u["name"]: (u["result"], u["why"]) for u in rec["units"]}
        self.assertEqual(got["fine"], ("pass", None), said)
        self.assertIn("above the job's width of 2", got["wide"][1])
        self.assertEqual(code, 1)

    def test_status_says_the_width(self):
        # The status is looked at until it says the width, 30 s at most, and the unit holds its
        # lanes until then, however slowly a full machine lets the job speak.
        got, seen = [], os.path.join(self.dir, "seen")

        def look():
            from drover.link import status_text

            end = time.time() + 30
            while time.time() < end:
                got[:] = status_text(self.state())
                if any("at most 2 lanes; 1 lane(s)" in s for s in got):
                    break
                time.sleep(0.05)
            open(seen, "w").close()

        t = threading.Thread(target=look)
        t.start()
        hold = {
            "name": "f0",
            "plain": True,
            "run": [sys.executable, "-c", HOLD, self.times, "f0", seen],
        }
        code, rec, said = self.job("f", [hold], width=2)
        t.join()
        self.assertEqual(code, 0, said)
        self.assertTrue(any("at most 2 lanes; 1 lane(s)" in s for s in got), got)


class Backstop(WardenCase):
    """Lanes a plain process claims beside its own and leaves idle (owner, 2026-12-11)."""

    budget = 4

    def beside(self, first, others, **header):
        """Run `first`, and once it runs a job of `others`; returns the state then."""
        out, seen = {}, {}
        t = threading.Thread(target=lambda: out.update(a=self.job("a", [first], **header)))
        t.start()
        deadline = time.time() + 30
        while time.time() < deadline and not seen:
            state = self.state()
            if any(j["grants"] for j in state["jobs"]):
                seen = state
            time.sleep(0.02)
        out["b"] = self.job("b", others)
        t.join(60)
        self.assertEqual((out["a"][0], out["b"][0]), (0, 0), out)
        return seen

    def test_its_lanes_are_kept_from_other_jobs_and_shown_as_idle(self):
        from drover.link import status_text
        from drover.monitor import history

        t0 = time.time()
        # `perf` holds until two of the other job's units have run, 30 s at most: under load
        # they start late, and a fixed two seconds saw only one of them.
        release = os.path.join(self.dir, "release")

        def watch():
            end = time.time() + 30
            while time.time() < end and len([n for n in self.spans() if n[0] == "b"]) < 2:
                time.sleep(0.05)
            open(release, "w").close()

        w = threading.Thread(target=watch)
        w.start()
        self.addCleanup(w.join, 35)
        held = HOLD + "open(os.path.join(d, '%.4f - %s' % (time.time(), name)), 'w').close()\n"
        perf = {
            "name": "perf",
            "plain": True,
            "backstop": 2,
            "run": [sys.executable, "-c", held, self.times, "perf", release],
        }
        state = self.beside(
            perf,
            [self.stamp("b%d" % i, 0.3) for i in range(6)],
            version="0.16",
        )
        spans = self.spans()
        # One lane is left beside the three: the other job's units run there one by one.
        inside = {n for n, (a, b) in spans.items() if n != "perf" and a < spans["perf"][1]}
        self.assertGreaterEqual(len(inside), 2, spans)
        self.assertEqual(self.most_at_once(inside), 1, spans)
        (job,) = state["jobs"]
        (grant,) = job["grants"]
        self.assertEqual((job["lanes"], grant["rows"], grant["backstop"]), (3, [1, 2, 3], 2))
        self.assertIn(
            "running perf  (lane 1, and as its backstop lanes 2-3)", "\n".join(status_text(state))
        )
        got = {r["unit"]: r for r in history(self.pipe, start=t0)["units"]}
        self.assertEqual((got["perf"]["w"], got["perf"]["backstop"]), (3, 2))
        self.assertNotIn("backstop", got["b0"])

    def test_a_monitor_is_told_of_it_in_the_go_event(self):
        from drover.monitor import Monitor

        mon, seen, stop = Monitor(self.pipe, every=0.1), [], []
        self.addCleanup(mon.close)
        mon.step(1.0)

        def watch():
            while not stop:
                mon.step(0.2)
                seen.extend(g for j in (mon.state or {}).get("jobs") or [] for g in j["grants"])

        t = threading.Thread(target=watch)
        t.start()
        code, _, said = self.job(
            "a", [self.stamp("perf", 0.8, backstop=1), self.stamp("u", 0.8)], version="0.16"
        )
        stop.append(True)
        t.join(10)
        self.assertEqual(code, 0, said)
        self.assertEqual({(g["unit"], g.get("backstop")) for g in seen}, {("perf", 1), ("u", None)})

    def test_a_process_with_a_width_is_told_its_own_lanes(self):
        note = os.path.join(self.dir, "width")
        tool = {
            "name": "tool",
            "plain": True,
            "width": [1, 8],
            "backstop": 1,
            "run": [
                sys.executable,
                "-c",
                "import os, sys; open(sys.argv[2], 'w').write("
                "sys.argv[1] + ' ' + os.environ['DROVER_WIDTH'])",
                "{n}",
                note,
            ],
        }
        code, _, said = self.job("w", [tool], version="0.16")
        self.assertEqual(code, 0, said)
        with open(note, encoding="utf-8") as f:
            self.assertEqual(f.read(), "3 3")

    def lister(self, units, secs, **more):
        """A process that lists `units`, each of which leaves a note (fixtures/priority.py)."""
        path = os.path.join(self.dir, "units.json")
        with open(path, "w") as f:
            json.dump(units, f)
        # The interpreter itself, as `test_drover.Priority` has it.
        python = getattr(sys, "_base_executable", sys.executable)
        fixture = os.path.join(HERE, "fixtures", "priority.py")
        run = [python, fixture, self.times, "list", path, "1", str(secs)]
        return dict({"name": "p", "run": run}, **more)

    def test_a_listed_unit_claims_its_own_and_timing_lanes_leave_it_out(self):
        # `timing` has two lanes here. Units that each claim an idle one beside their own run two
        # at once; with the idle one said in `w`, as it had to be, they ran one by one
        # (2026-12-20).
        from drover.monitor import history

        self.server.d.s.timing = 2
        t0 = time.time()
        units = [{"name": "t%d" % i, "priority": "timing", "backstop": 1} for i in range(4)]
        code, _, said = self.job("l", [self.lister(units, 1.5, copies=2)], version="0.17")
        self.assertEqual(code, 0, said)
        got = history(self.pipe, start=t0)["units"]
        self.assertEqual([(r["w"], r["backstop"]) for r in got], [(2, 1)] * 4)
        marks = sorted([(r["from"], 1) for r in got] + [(r["to"], -1) for r in got])
        self.assertEqual(max(sum(d for _, d in marks[: i + 1]) for i in range(8)), 2, got)

    def test_more_lanes_than_the_budget_are_refused(self):
        code, rec, said = self.job("l", [self.lister([{"name": "u", "backstop": 4}], 0.1)])
        self.assertEqual(code, 1, said)
        self.assertIn("weight 5 is above the budget of 4", rec["units"][0]["why"])
        code, rec, said = self.job("big", [self.stamp("p", 0.1, backstop=4)], version="0.16")
        self.assertEqual(code, 1, said)
        self.assertIn("weight 5 is above the budget of 4", rec["units"][0]["why"])


class Timing(WardenCase):
    """Work of priority `timing` has so many lanes, over every job (owner, 2026-12-11)."""

    budget = 6

    def setUp(self):
        super().setUp()
        self.server.d.s.timing = 2

    def test_the_lanes_are_limited_over_jobs_and_a_job_is_told_what_it_waits_for(self):
        from drover.link import status_text

        out, seen = {}, []
        unit = dict(priority="timing", backstop=1)
        # Every unit holds its lane until both of the other units have begun, however far apart
        # a full machine starts them: were those to wait behind the timing units, they would
        # begin only after 30 s.
        both = (self.times, "x", 2)

        def one(name, n):
            out[name] = self.job(
                name,
                [self.unit("%s%d" % (name, i), 1.2, wait=both, **unit) for i in range(n)]
                + [self.unit("x" + name, 0.2, wait=both)],
                version="0.17",
            )

        threads = [threading.Thread(target=one, args=a) for a in (("a", 2), ("b", 2))]
        for t in threads:
            t.start()
        deadline = time.time() + 60
        while any(t.is_alive() for t in threads) and time.time() < deadline:
            seen.append(self.state())
            time.sleep(0.05)
        for t in threads:
            t.join(5)
        self.assertEqual((out["a"][0], out["b"][0]), (0, 0), out)
        self.assertEqual(self.most_at_once({"a0", "a1", "b0", "b1"}), 2, self.spans())
        # The other units did not wait behind those.
        ends = sorted(e for n, (_, e) in self.spans().items() if n[0] != "x")
        for n in ("xa", "xb"):
            self.assertLess(self.spans()[n][0], ends[0], self.spans())
        full = next(s for s in seen if s["timing"]["used"] == 2)
        self.assertEqual(full["timing"], {"lanes": 2, "used": 2})
        grants = [g for j in full["jobs"] for g in j["grants"]]
        self.assertEqual({g.get("priority") for g in grants if g["unit"][0] != "x"}, {"timing"})
        self.assertIn(
            "2 of the 2 lanes for work of priority `timing` are in use",
            "\n".join(status_text(full)),
        )
        self.assertIn(", at priority timing", "\n".join(status_text(full)))

    def test_a_job_that_waits_for_one_is_told_who_has_it(self):
        out = {}
        t = threading.Thread(
            target=lambda: out.update(
                a=self.job(
                    "a",
                    [self.stamp("a%d" % i, 1.5, priority="timing") for i in range(2)],
                    version="0.17",
                )
            )
        )
        t.start()
        deadline = time.time() + 30
        while time.time() < deadline and self.state()["timing"]["used"] < 2:
            time.sleep(0.02)
        waits = []
        u = threading.Thread(
            target=lambda: out.update(
                b=self.job("b", [self.stamp("b", 0.1, priority="timing")], version="0.17")
            )
        )
        u.start()
        while u.is_alive() and time.time() < deadline:
            waits += [j["wait"] for j in self.state()["jobs"] if j["name"] == "t:b" and j["wait"]]
            time.sleep(0.05)
        t.join(30)
        u.join(5)
        self.assertEqual((out["a"][0], out["b"][0]), (0, 0), out)
        self.assertIn({"for": "timing lanes", "holder": "t:a"}, waits)

    def test_a_unit_wider_than_the_limit_is_refused_and_a_width_is_cut_to_it(self):
        note = os.path.join(self.dir, "width")
        tool = {
            "name": "tool",
            "plain": True,
            "width": [1, 8],
            "priority": "timing",
            "run": [
                sys.executable,
                "-c",
                "import os, sys; open(sys.argv[1], 'w').write(os.environ['DROVER_WIDTH'])",
                note,
            ],
        }
        wide = self.stamp("wide", 0.1, priority="timing", defaults={"w": 3})
        code, rec, said = self.job("w", [tool, wide], version="0.17")
        self.assertEqual(code, 1, said)
        why = {u["name"]: u["why"] for u in rec["units"]}
        self.assertIn(
            "wants 3 lanes at priority `timing`, and all jobs together have 2", why["wide"]
        )
        with open(note, encoding="utf-8") as f:
            self.assertEqual(f.read(), "2")

    def test_it_and_system_load_shut_each_other_out(self):
        # `load` holds system load for its run. A timing job and then a second job that asks for
        # load come while it runs: the timing one is next, and the second load waits for it.
        self.server.d.load = (self.server.d.load[0], 8)
        out, seen = {}, []

        def start(name, unit, **header):
            t = threading.Thread(
                target=lambda: out.update({name: self.job(name, [unit], **header)})
            )
            t.start()
            return t

        def until(test):
            end = time.time() + 30
            while time.time() < end:
                seen.append(self.state())
                if test(seen[-1]):
                    return
                time.sleep(0.02)
            self.fail((seen[-1], self.log))

        def job(s, name):
            return next((j for j in s["jobs"] if j["name"] == "t:" + name), None)

        # `load` and `time` each hold until the test has seen what comes next waiting, 30 s at
        # most, and then note their end: fixed times of 2 s and 1 s were outrun by the next
        # job's start on a full machine (2026-12-27).
        held = HOLD + "open(os.path.join(d, '%.4f - %s' % (time.time(), name)), 'w').close()\n"

        def holding(name, **more):
            gate = os.path.join(self.dir, "let-" + name)
            run = [sys.executable, "-c", held, self.times, name, gate]
            return dict({"name": name, "plain": True, "run": run}, **more)

        def let(name):
            open(os.path.join(self.dir, "let-" + name), "w").close()

        threads = [start("load", holding("load"), needs=["system-load"])]
        until(lambda s: s["load"]["held"])
        threads.append(start("time", holding("time", priority="timing"), version="0.17"))
        until(lambda s: job(s, "time") and job(s, "time")["wait"])
        self.assertEqual(job(seen[-1], "time")["wait"], {"for": "system-load", "holder": "t:load"})
        threads.append(start("more", self.stamp("more", 0.3), needs=["system-load"]))
        until(lambda s: job(s, "more") and job(s, "more")["wait"])
        let("load")
        until(lambda s: s["timing"]["used"] and job(s, "more") and job(s, "more")["wait"])
        let("time")
        while any(t.is_alive() for t in threads):
            seen.append(self.state())
            time.sleep(0.03)
        self.assertEqual({n: v[0] for n, v in out.items()}, {"load": 0, "time": 0, "more": 0}, out)
        spans = self.spans()
        self.assertGreaterEqual(spans["time"][0], spans["load"][1], spans)
        self.assertGreaterEqual(spans["more"][0], spans["time"][1], spans)
        timed = [s for s in seen if s["timing"]["used"]]
        self.assertTrue(timed)
        self.assertEqual(
            {(s["load"]["held"], s["load"]["spinning"], s["budget"]) for s in timed},
            {(False, 0, 6)},
        )

    def test_timing_work_that_waits_for_a_resource_keeps_no_load_out(self):
        # `time` waits for dev, which `hold` has. A job that asks for load in its header, and one
        # whose unit does, run meanwhile.
        self.server.d.load = (self.server.d.load[0], 8)
        res = [{"name": "dev", "scope": "machine"}]
        need = {"defaults": {"needs": ["dev"]}}
        for case, unit, header in (
            ("header", {}, {"needs": ["system-load"]}),
            ("unit", {"defaults": {"needs": ["system-load"]}}, {}),
        ):
            with self.subTest(case):
                for name in os.listdir(self.times):
                    os.remove(os.path.join(self.times, name))
                out, seen = {}, []

                def start(name, unit, **header):
                    t = threading.Thread(
                        target=lambda: out.update({name: self.job(name, [unit], **header)})  # noqa: B023
                    )
                    t.start()
                    return t

                def wait_of(name):
                    now = self.state()
                    seen.append(now)  # noqa: B023
                    return next((j["wait"] for j in now["jobs"] if j["name"] == "t:" + name), None)

                threads = [start("hold", self.stamp("hold", 4.0, **need), resources=res)]
                end = time.time() + 30
                while not os.listdir(self.times) and time.time() < end:
                    time.sleep(0.02)
                threads.append(
                    start(
                        "time",
                        self.stamp("time", 0.2, priority="timing", **need),
                        resources=res,
                        version="0.17",
                    )
                )
                while wait_of("time") != {"for": "dev", "holder": "t:hold"} and time.time() < end:
                    time.sleep(0.02)
                threads.append(start("load", self.stamp("load", 0.2, **unit), **header))
                for t in threads:
                    t.join(30)
                self.assertEqual(
                    {n: v[0] for n, v in out.items()}, {"hold": 0, "time": 0, "load": 0}, out
                )
                spans = self.spans()
                self.assertLess(spans["load"][1], spans["hold"][1], spans)
                self.assertGreaterEqual(spans["time"][0], spans["hold"][1], spans)

    def test_a_unit_that_asks_for_both_is_refused(self):
        # By its process's list, which the checker does not see.
        code = (
            "import json, sys\n"
            "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
            "say(dict(units=[dict(name='u', priority='timing', needs=['system-load'])]))\n"
            "say(dict(listed=True, v='0.17'))\n"
            "for line in sys.stdin: say(dict(done='u', result='pass'))\n"
        )
        code, rec, said = self.job(
            "both", [{"name": "p", "run": [sys.executable, "-c", code]}], version="0.17"
        )
        self.assertEqual(code, 1, said)
        self.assertIn("does not run under system load", rec["units"][0]["why"])

    def test_the_limit_is_a_quarter_of_the_logical_processors(self):
        self.assertEqual(Settings().timing, max(1, (os.cpu_count() or 4) // 4))


class Reload(WardenCase):
    """The budget is changed under a running job (owner, 2026-12-04)."""

    budget = 4

    def reload(self, budget):
        path = os.path.join(self.dir, "warden.json")
        with open(path, "w", encoding="utf-8") as f:
            # No brake: a test's Warden is not held back by the machine's load. The rest as it
            # was started, so that the budget is all that changes.
            said = {"budget": budget, "grace": self.grace, "brake": None, "wall": None}
            json.dump(dict(said, order="even"), f)
        self.server.settings_path = path
        link = Link.connect(self.pipe)
        try:
            return link.ask({"t": "reload"})
        finally:
            link.close()

    def test_a_job_is_told_of_a_changed_budget_and_a_unit_above_it_waits(self):
        when = {}

        def change():
            for _ in range(100):  # once the job is under Warden
                if any(j["welcomed"] for j in self.state()["jobs"]):
                    break
                time.sleep(0.05)
            when["lowered"] = self.reload(1)
            time.sleep(3.0)
            when["raised"] = time.time()
            self.reload(4)

        t = threading.Thread(target=change)
        t.start()
        # `wide` is offered when `long` has ended, under a budget of 1: it fitted the budget
        # the job began with, so it is not refused. It waits, and runs when the budget is back.
        code, rec, said = self.job(
            "r",
            [self.stamp("long", 1.5), self.stamp("wide", 0.2, defaults={"w": 4}, after=["long"])],
        )
        t.join()
        self.assertEqual(code, 0, said)
        self.assertEqual(when["lowered"]["changes"], ["the budget is 1 lanes, was 4"])
        self.assertTrue(any("budget is now 1 lanes, was 4" in s for s in said), said)
        self.assertTrue(any("budget is now 4 lanes, was 1" in s for s in said), said)
        self.assertGreaterEqual(self.spans()["wide"][0], when["raised"])
        self.assertEqual(rec["width"], 4)

    def test_a_job_that_begins_under_the_lowered_budget_is_refused_what_is_above_it(self):
        self.reload(2)
        code, rec, said = self.job(
            "n", [self.stamp("wide", 0.1, defaults={"w": 3}), self.stamp("fine", 0.1)]
        )
        got = {u["name"]: (u["result"], u["why"]) for u in rec["units"]}
        self.assertEqual(got["fine"], ("pass", None), said)
        self.assertIn("above the budget of 2", got["wide"][1])
        self.assertEqual(code, 1)

    def test_a_job_with_a_width_goes_on_under_a_budget_lowered_below_it(self):
        # `b0` holds its lane until `c0` has begun, so the budget falls while the job runs.
        out = {}
        c0 = (self.times, "c0", 1)
        t = threading.Thread(
            target=lambda: out.update(
                b=self.job(
                    "b",
                    [self.unit("b0", 0.1, wait=c0), self.stamp("b1", 0.1, after=["b0"])],
                    width=4,
                )
            )
        )
        t.start()
        for _ in range(1500):
            if self.state()["used"]:
                break
            time.sleep(0.02)
        self.assertEqual(self.reload(3)["changes"], ["the budget is 3 lanes, was 4"])
        code, rec, said = self.job("c", [self.unit("c0", 0.1)])
        self.assertEqual(code, 0, said)
        t.join(60)
        code, rec, said = out["b"]
        self.assertEqual((code, rec["counts"]["pass"]), (0, 2), said)
        self.assertTrue(any("budget is now 3 lanes, was 4" in s for s in said), said)
        self.assertEqual(rec["width"], 3)


class Fault(WardenCase):
    """An exception while handling one job's message ends that job only."""

    faults = True  # each test provokes one

    def test_a_fault_in_one_jobs_message_ends_that_job_and_warden_goes_on(self):
        offer = self.server._offer

        def faulty(job, msg):
            if job.name == "t:bad":
                raise ValueError("a fault put here by the test")
            return offer(job, msg)

        self.server._offer = faulty
        bad, good = self.together(
            ("bad", [self.stamp("x0", 0.3)]),
            ("good", [self.stamp("g%d" % i, 0.3) for i in range(4)]),
        )
        self.assertEqual(bad[0], 3, bad[2])
        self.assertEqual(good[0], 0, good[2])
        text = "\n".join(self.log)
        self.assertIn("FAULT while handling `offer` from J-", text)
        self.assertIn("a fault put here by the test", text)
        self.assertIn("Traceback (most recent call last)", text)
        # Warden still serves, and nothing of the faulty job is left in its account.
        code, rec, said = self.job("after", [self.stamp("n0", 0.1)])
        self.assertEqual(code, 0, said)
        # The faulty job's process is this test's own, so Warden still waits for it to exit.
        state = self.state()
        self.assertEqual(
            [(j["name"], j["connected"], j["lanes"]) for j in state["jobs"]], [("t:bad", False, 0)]
        )
        self.assertEqual(state["used"], 0)


class Defaults(unittest.TestCase):
    """The budget and the overdraft, worked out from the machine's logical processors (owner,
    2026-12-26)."""

    def test_the_budget_is_three_quarters_of_the_processors_at_least_one(self):
        got = {p: lanebase.budget(p) for p in (1, 2, 3, 4, 8, 12, 16, 64)}
        self.assertEqual(got, {1: 1, 2: 1, 3: 2, 4: 3, 8: 6, 12: 9, 16: 12, 64: 48})
        self.assertEqual(Settings.budget, lanebase.budget(lanebase.PROCESSORS))

    def test_the_overdraft_is_half_the_headroom_rounded_down(self):
        got = {p: lanebase.overdraft(p) for p in (1, 2, 3, 4, 8, 12, 16, 64)}
        self.assertEqual(got, {1: 0, 2: 0, 3: 0, 4: 0, 8: 1, 12: 1, 16: 2, 64: 8})

    def test_the_overdraft_is_the_machine_s_whatever_budget_is_set_and_never_passes_it(self):
        with mock.patch.object(lanebase, "PROCESSORS", 16):
            # "From the default": a budget set lower lends no more.
            self.assertEqual(
                {b: Settings(budget=b).overdraft for b in (2, 8, 12, 14, 15, 16, 20)},
                {2: 2, 8: 2, 12: 2, 14: 2, 15: 1, 16: 0, 20: 0},
            )
            self.assertEqual(Settings(budget=4, overdraft=0).overdraft, 0)
            s = Settings(budget=12)
            s.budget = 15  # as a reload sets it
            self.assertEqual(s.overdraft, 1)
            s.overdraft = 3
            self.assertEqual(s.overdraft, 3)

    def test_the_default_brake_follows_the_budget(self):
        # The review of 0.29.0, DE-1 and WK-3 (owner, 2026-12-26, "Budget+overdraft"): two short
        # of all the processors engaged on a job's own budget on 8, and could stay on on 4.
        def at(n):
            return {"at": n, "below": n - 1, "after": 2.0}

        got = {p: braking.default(processors=p) for p in (1, 2, 4, 8, 16)}
        self.assertEqual(got, {1: None, 2: at(2), 4: at(4), 8: at(7), 16: at(14)})
        self.assertEqual(braking.default(budget=5, processors=16), at(7))
        self.assertIsNone(braking.default(budget=16, processors=16))

    def test_the_default_brake_under_a_mask_leaves_room_for_the_other_processors(self):
        # The review of 0.33.0, WK-8 (owner, 2026-12-30, "Raise the marks"): the load is the
        # machine's, so work on the processors outside the mask alone held back every start.
        got = braking.default(processors=8, machine=16)
        self.assertEqual(got, {"at": 15, "below": 14, "after": 2.0})
        with mock.patch.object(braking, "PROCESSORS", 16):
            self.assertIsNone(braking.check(got))
            with mock.patch.object(lanebase, "PROCESSORS", 8):
                self.assertEqual(braking.default(), got)
                self.assertEqual(braking.default(3)["at"], 12)
            with mock.patch.object(lanebase, "PROCESSORS", 1):
                self.assertIsNone(braking.default())

    def test_the_processors_are_those_this_process_may_use(self):
        # The review of 0.29.0, DE-3 and LX-6 (owner, 2026-12-26, "Usable everywhere").
        self.assertEqual(lanebase.usable(16), 16)
        self.assertEqual(lanebase.usable(16, 4), 4)
        self.assertEqual(lanebase.usable(32, 32, 2), 2)
        self.assertEqual(lanebase.usable(8, 0, None), 8)
        if os.name == "nt":
            from lanebase.win import affinity_count

            self.assertIn(affinity_count(), (None, os.cpu_count()))  # the suite runs with no mask

    def test_a_container_s_cpu_quota_is_read_from_its_cgroups(self):
        from lanebase import posix

        self.assertIsNone(posix.cpu_max("max 100000"))
        self.assertEqual(posix.cpu_max("200000 100000"), 2)
        self.assertEqual(posix.cpu_max("150000 100000\n"), 2)
        self.assertIsNone(posix.cfs_quota("-1", "100000"))
        self.assertEqual(posix.cfs_quota("50000\n", "100000\n"), 1)
        root = tempfile.mkdtemp(prefix="cgroups-")
        self.addCleanup(shutil.rmtree, root, True)

        def put(path, text):
            os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
            with open(os.path.join(root, path), "w") as f:
                f.write(text)

        put("own", "0::/user.slice/job\n")
        put("user.slice/job/cpu.max", "max 100000\n")
        put("user.slice/cpu.max", "300000 100000\n")  # a group above it holds it to 3
        put("cpu.max", "max 100000\n")
        self.assertEqual(posix.quota_count(root, os.path.join(root, "own")), 3)
        put("own", "4:cpu,cpuacct:/docker/abc\n")  # version 1
        put("cpu,cpuacct/docker/abc/cpu.cfs_quota_us", "200000\n")
        put("cpu,cpuacct/docker/abc/cpu.cfs_period_us", "100000\n")
        self.assertEqual(posix.quota_count(root, os.path.join(root, "own")), 2)
        # A container that is told its path on the host, where its own group is the root it sees
        # (the review of 0.33.0, WK-6); a group between the two holds it to less.
        put("own", "4:cpu,cpuacct:/host/docker/def\n")
        put("cpu,cpuacct/cpu.cfs_quota_us", "400000\n")
        put("cpu,cpuacct/cpu.cfs_period_us", "100000\n")
        self.assertEqual(posix.quota_count(root, os.path.join(root, "own")), 4)
        put("cpu,cpuacct/host/cpu.cfs_quota_us", "300000\n")
        put("cpu,cpuacct/host/cpu.cfs_period_us", "100000\n")
        self.assertEqual(posix.quota_count(root, os.path.join(root, "own")), 3)
        put("own", "0::/\n")
        os.remove(os.path.join(root, "cpu.max"))
        self.assertIsNone(posix.quota_count(root, os.path.join(root, "own")))
        self.assertIsNone(posix.quota_count(root, os.path.join(root, "none")))
        with mock.patch.object(lanebase, "PROCESSORS", 8):
            self.assertEqual(Settings(budget=6).overdraft, 1)
        with mock.patch.object(lanebase, "PROCESSORS", 4):
            self.assertEqual(Settings(budget=3).overdraft, 0)
        with self.assertRaises(TypeError):
            Settings(_overdraft=1)


class SettingsFile(unittest.TestCase):
    """The settings file: read at Warden's start and on --reload (owner, 2026-12-02)."""

    def setUp(self):
        self.pipe = new_pipe(self)
        self.dir = tempfile.mkdtemp(prefix="warden-test-")
        self.file = os.path.join(self.dir, "kept", "warden.json")
        self.env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE))
        self.env.pop("DROVER_STANDALONE", None)
        self.p = None

    def tearDown(self):
        if self.p is not None:
            if self.p.poll() is None:
                self.p.kill()
                self.p.wait(10)
            self.p.stdout.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def put(self, **settings):
        """The settings file; with no brake unless it is named, so that a test's Warden is
        not held back by the machine's load."""
        settings.setdefault("brake", None)
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump(settings, f)

    def warden(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "warden", "--pipe", self.pipe] + list(args),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def start(self):
        from warden.server import ask_state

        self.p = subprocess.Popen(
            [sys.executable, "-m", "warden", "--pipe", self.pipe, "--settings", self.file],
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for _ in range(50):
            state = ask_state(self.pipe, 2.0)
            if state:
                return state
            time.sleep(0.2)
        self.fail("the Warden did not start")

    def test_a_file_that_is_not_there_gives_the_defaults_and_is_not_written(self):
        # The defaults that follow the machine are worked out at each start, and a file written
        # with them would keep the first start's (owner, 2026-12-26: "Leave it unwritten").
        from warden.server import read_settings

        s, notes = read_settings(self.file)
        self.assertEqual(
            s,
            {
                "budget": lanebase.budget(),
                "grace": 30.0,
                "silence": 300.0,
                "temp": None,
                "history": 30.0,
                "ports": [7700, 7999],
                "brake": braking.default(),
                "wall": 7200.0,
                "order": "even",
                "boost": 0.0,
            },
        )
        # At the budget and the overdraft, let go one below, over 2 s (owner, 2026-12-26).
        if lanebase.PROCESSORS == 16:
            self.assertEqual(s["budget"], 12)
            self.assertEqual(s["brake"], {"at": 14, "below": 13, "after": 2.0})
        self.assertEqual(len(notes), 1)
        self.assertIn("is not there: every setting is its default", notes[0])
        self.assertFalse(os.path.exists(self.file))
        self.assertFalse(os.path.exists(os.path.dirname(self.file)))

    def test_a_wrong_value_is_refused_and_an_unknown_name_is_noted(self):
        from warden.server import read_settings

        for bad in (
            {"budget": 0},
            {"budget": "12"},
            {"budget": True},
            {"grace": -1},
            {"temp": "relative"},
            {"silence": 5},
            {"silence": "300"},
            {"silence": True},
            {"history": 0},
            {"history": "30"},
            {"history": True},
            {"ports": [80, 90]},
            {"ports": [8000, 7000]},
            {"ports": "7700"},
            {"ports": [7700, True]},
            {"brake": {"at": 14, "below": 13}},
            {"brake": {"at": 14, "below": 15, "after": 2}},
            {"brake": {"at": 99, "below": 13, "after": 2}},
            {"brake": {"at": 14, "below": 13, "after": 0}},
            {"brake": {"at": 14, "below": 13, "after": True}},
            {"brake": 14},
            {"wall": 0},
            {"wall": "7200"},
            {"wall": True},
            {"order": "fair"},
            {"order": None},
            {"boost": -1},
            {"boost": None},
            {"boost": True},
            {"boost": "30"},
            {"boost": float("inf")},
        ):
            self.put(**bad)
            with self.assertRaises(ValueError, msg=bad):
                read_settings(self.file)
        self.put(silence=None)  # null: a silent Drover is never ended
        self.assertEqual(read_settings(self.file)[0]["silence"], None)
        self.put(budget=5)  # a file from before the setting
        self.assertEqual(read_settings(self.file)[0]["silence"], 300.0)
        # With no `brake`, its default follows the file's budget (owner, 2026-12-26). Written
        # here, since `put` names none.
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"budget": 5}, f)
        self.assertIsNotNone(braking.default(5))
        self.assertEqual(read_settings(self.file)[0]["brake"], braking.default(5))
        self.assertEqual(read_settings(self.file)[0]["history"], 30.0)
        self.put(history=None)  # null: Warden keeps no history
        self.assertEqual(read_settings(self.file)[0]["history"], None)
        self.assertEqual(read_settings(self.file)[0]["wall"], 7200.0)
        self.put(wall=None)  # null: a unit that names no limit has none
        self.assertEqual(read_settings(self.file)[0]["wall"], None)
        self.assertEqual(read_settings(self.file)[0]["order"], "even")
        self.put(order="least")
        self.assertEqual(read_settings(self.file)[0]["order"], "least")
        self.assertEqual(read_settings(self.file)[0]["boost"], 0.0)
        self.put(boost=30)
        self.assertEqual(read_settings(self.file)[0]["boost"], 30)
        self.put(brake=None)  # null: no brake
        self.assertEqual(read_settings(self.file)[0]["brake"], None)
        self.put(brake={"at": 3, "below": 2.5, "after": 1})
        self.assertEqual(read_settings(self.file)[0]["brake"], {"at": 3, "below": 2.5, "after": 1})
        with open(self.file, "w") as f:
            f.write("{not json")
        with self.assertRaises(ValueError):
            read_settings(self.file)
        self.put(budget=5, colour="blue")
        s, notes = read_settings(self.file)
        self.assertEqual(s["budget"], 5)
        self.assertIn("`colour`", notes[0])

    def test_warden_takes_its_settings_from_the_file_and_again_on_reload(self):
        root = os.path.join(self.dir, "root")
        self.put(budget=5, grace=7, temp=root, brake=braking.default(), order="least")
        state = self.start()
        self.assertEqual(state["budget"], 5)
        self.assertEqual(os.path.normcase(state["temp"]), os.path.normcase(root))
        self.assertEqual(os.path.normcase(state["settings"]), os.path.normcase(self.file))
        self.assertEqual(
            os.path.normcase(state["log"]),
            os.path.normcase(os.path.join(self.dir, "kept", "warden.log")),
        )
        # The brake of the file's defaults; whether it is on is the machine's.
        brake = state["brake"]
        self.assertEqual({k: brake[k] for k in ("at", "below", "after")}, braking.default())
        # Changing the file changes nothing until Warden is asked.
        self.put(budget=3, grace=7, temp=root, brake=None, order="even", boost=12.5)
        from warden.server import ask_state

        self.assertEqual(ask_state(self.pipe)["budget"], 5)
        done = self.warden("--reload")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("the budget is 3 lanes, was 5", done.stdout)
        self.assertEqual(ask_state(self.pipe)["budget"], 3)
        self.assertIn("no brake, was the brake at", done.stdout)
        least = "the job with the least left to do is served first"
        self.assertIn("the jobs are served evenly, where " + least, done.stdout)
        self.assertIn("is served first for its first 12.5 lane-seconds, was 0", done.stdout)
        self.assertIsNone(ask_state(self.pipe)["brake"])
        # A file that cannot be used changes nothing, and says why.
        self.put(budget=0)
        done = self.warden("--reload")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("nothing is changed", done.stdout)
        self.assertEqual(ask_state(self.pipe)["budget"], 3)
        self.assertEqual(self.warden("--stop").returncode, 0)
        self.p.wait(10)
        with open(os.path.join(self.dir, "kept", "warden.log"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("settings read again", text)
        self.assertIn("budget 5, grace 7 s", text)

    def test_what_ran_when_a_warden_was_ended_is_in_its_history(self):
        """A Warden with a settings file keeps its history beside it. This one is ended at
        once, as by --abort or a power cut, with a unit running; the next one has it."""
        from drover.monitor import history

        root = os.path.join(self.dir, "root")
        self.put(budget=5, temp=root)
        state = self.start()
        file = os.path.join(self.dir, "kept", "history.db")
        self.assertEqual(os.path.normcase(state["store"]["path"]), os.path.normcase(file))
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "cut",
                    "version": "0.1",
                    "processes": [
                        {"name": "quick", "plain": True, "run": [sys.executable, "-c", "pass"]},
                        {
                            "name": "long",
                            "plain": True,
                            "after": ["quick"],
                            "run": [sys.executable, "-c", "import time; time.sleep(60)"],
                        },
                    ],
                },
                f,
            )
        t0, out = time.time(), []
        t = threading.Thread(
            target=lambda: out.append(
                run(path, logs=os.path.join(self.dir, "logs"), say=lambda s: None, warden=self.pipe)
            )
        )
        t.start()

        def ran():
            return {r["unit"]: r["end"] for r in history(self.pipe)["units"]}

        for _ in range(200):
            if ran() == {"quick": "done", "long": None}:
                break
            time.sleep(0.05)
        self.assertEqual(ran(), {"quick": "done", "long": None})
        time.sleep(2.5)  # two batches
        self.p.kill()
        self.p.wait(10)
        self.p.stdout.close()
        died = time.time()
        t.join(30)
        self.assertEqual(out, [3])  # the job lost its Warden
        self.start()
        # In its memory from its start, and so the same with `earlier` or without, once each
        # (owner, 2026-12-13).
        for earlier in (False, True):
            units = history(self.pipe, start=t0, earlier=earlier)["units"]
            got = {r["unit"]: r for r in units}
            self.assertEqual(len(units), 2)
            self.assertEqual(
                {n: (r["end"], r["job"], r["warden"]) for n, r in got.items()},
                {"quick": ("done", "J-1", 1), "long": ("lost", "J-1", 1)},
            )
            self.assertLessEqual(got["long"]["to"], died)
        # Its days are read again with the rest; whether there is one is for the next start.
        self.put(budget=5, temp=root, history=7)
        self.assertIn("the history is kept for 7 days, was 30", self.warden("--reload").stdout)
        self.put(budget=5, temp=root, history=None)
        self.assertIn("`history` is changed in the file", self.warden("--reload").stdout)
        self.assertEqual(self.warden("--stop").returncode, 0)
        self.p.wait(10)

    def test_options_cannot_be_given_beside_a_settings_file(self):
        self.put(budget=5)
        done = self.warden("--settings", self.file, "--budget", "9")
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("--budget cannot be given here", done.stdout)

    def test_a_file_that_cannot_be_used_starts_no_warden(self):
        self.put(budget="many")
        done = self.warden("--settings", self.file)
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("not started", done.stdout)

    def test_a_warden_started_with_options_has_nothing_to_reload(self):
        server = Server(
            self.pipe, Settings(budget=3), say=lambda s: None, root=os.path.join(self.dir, "root")
        )
        self.assertFalse(server._reload()["ok"])


class StartsWarden(unittest.TestCase):
    """A routine run that finds no Warden starts one (owner, 2026-12-02)."""

    def test_a_run_that_finds_no_warden_starts_one_and_runs_under_it(self):
        from warden.server import ask_state

        pipe = new_pipe(self)
        tail = pipe.rsplit("\\", 1)[1]
        root = os.path.join(tempfile.gettempdir(), "lanes", tail)
        folder = tempfile.mkdtemp(prefix="warden-test-")
        path = os.path.join(folder, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "starts",
                    "version": "0.1",
                    "processes": [
                        {"name": "a", "plain": True, "run": [sys.executable, "-c", "pass"]}
                    ],
                },
                f,
            )
        said = []
        self.assertIsNone(ask_state(pipe))
        try:
            code = run(path, logs=os.path.join(folder, "logs"), say=said.append, warden=pipe)
            self.assertEqual(code, 0, said)
            self.assertTrue(any("starting one" in s for s in said), said)
            self.assertTrue(any("under Warden as J-1" in s for s in said), said)
            state = ask_state(pipe)
            self.assertTrue(state)
            self.assertNotEqual(state["pid"], os.getpid())
            self.assertIsNone(state["settings"])  # a pipe of its own: no settings file
            # Each step of the start, with its time, is in the log of the Warden it started: a
            # start that took 120 s on 2026-12-20 left no trace of where it stood. That Warden
            # has the user's environment, and this test the %TEMP% of its unit.
            self.assertEqual(os.path.normcase(state["log"]), os.path.normcase(root + ".log"))
            with open(root + ".log", encoding="utf-8") as f:
                steps = [x for x in f.read().splitlines() if "warden: start, " in x]
            for step in (
                r"asked by process \d+, whose parent is \d+$",
                r"nobody listens on ",
                r"WMI is asked to start it, from ",
                r"process \d+ is started; waiting for it to listen",
                r"process %d listens$" % state["pid"],
            ):
                self.assertTrue(any(re.search(step, x) for x in steps), (step, steps))
        finally:
            subprocess.run(
                [sys.executable, "-m", "warden", "--pipe", pipe, "--stop"],
                env=dict(os.environ, PYTHONPATH=os.path.dirname(HERE)),
                capture_output=True,
                timeout=60,
            )
            time.sleep(0.5)
            shutil.rmtree(folder, ignore_errors=True)
            shutil.rmtree(root, ignore_errors=True)
            if os.path.exists(root + ".log"):
                os.remove(root + ".log")

    STEPS = (
        "warden: start, 0.0 s: asked by process 1\nwarden: start, 0.1 s: WMI is asked to start it\n"
    )

    def test_a_start_that_is_not_waited_out_says_the_steps_it_had_taken(self):
        from drover import link

        def late(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, kw["timeout"], output=self.STEPS, stderr="")

        with mock.patch.object(link.subprocess, "run", late):
            why = link.start_warden(new_pipe(self))
        self.assertEqual(
            why.splitlines()[1:],
            [
                "  warden: start, 0.0 s: asked by process 1",
                "  warden: start, 0.1 s: WMI is asked to start it",
            ],
            why,
        )
        self.assertIn("timed out after 120 seconds", why.splitlines()[0])

    def test_a_start_does_not_give_warden_the_standard_input_the_stop_reader_waits_on(self):
        # 2026-12-24: Drover, run by a docs site's Node.js tools with a pipe for its standard
        # input, had an idle Warden stop, and its start stood still for 120 s: the child
        # inherited the pipe that the stop reader waits on, and a Python child stands still at
        # its start so.
        fx = os.path.join(HERE, "fixtures", "stdin_start.py")
        with subprocess.Popen(
            [sys.executable, fx],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as proc:
            said = proc.stdout.read()  # until it exits; its standard input stays open till then
            proc.stdin.close()
            proc.wait(30)
        self.assertEqual(said.strip(), "start: None", said)

    def test_a_run_whose_start_fails_says_what_the_start_said(self):
        folder = tempfile.mkdtemp(prefix="warden-test-")
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "j",
                    "version": "0.1",
                    "processes": [
                        {"name": "a", "plain": True, "run": [sys.executable, "-c", "pass"]}
                    ],
                },
                f,
            )
        why = "it took too long\n  warden: start, 0.1 s: WMI is asked to start it"
        said = []
        with mock.patch("drover.run.start_warden", lambda pipe: why):
            code = run(
                path, logs=os.path.join(folder, "logs"), say=said.append, warden=new_pipe(self)
            )
        self.assertEqual(code, 3, said)
        self.assertIn(
            "drover: no Warden could be started: it took too long. Nothing was run. `--alone` runs "
            "with no Warden, as an exception; what the start said:\n"
            "  warden: start, 0.1 s: WMI is asked to start it",
            said,
        )


# A stand-in for a service: it notes its process, says a line or opens a pipe, and stays until a
# file tells it to stop. `fail` exits at once; `deaf` never says it is ready.
SERVICE = (
    "import os, sys, time\n"
    "mode, mark = sys.argv[1], sys.argv[2]\n"
    "open(mark + '.pids', 'a').write(str(os.getpid()) + chr(10))\n"
    "if mode == 'fail':\n"
    "    print('the stand-in cannot do it', flush=True)\n"
    "    sys.exit(7)\n"
    "if mode == 'pipe':\n"
    "    from multiprocessing.connection import Listener\n"
    "    keep = Listener(sys.argv[3], 'AF_PIPE')\n"
    "if mode != 'deaf':\n"
    "    print('the stand-in is listening', flush=True)\n"
    # One that holds on while its standard input stays open, and leaves when it ends.
    "if mode == 'stdin':\n"
    "    sys.stdin.read()\n"
    "    open(mark + '.left', 'w').close()\n"
    "    sys.exit(0)\n"
    "while not os.path.exists(mark + '.stop'):\n"
    "    time.sleep(0.05)\n"
    # The stop command may still have the file open: Windows then refuses the removal,
    # and a file left behind would stop the next stand-in as it starts.
    "while True:\n"
    "    try:\n"
    "        os.remove(mark + '.stop')\n"
    "        break\n"
    "    except PermissionError:\n"
    "        time.sleep(0.01)\n"
)
# A unit that passes only if the service was started before it.
SEES = (
    "import os, sys, time\n"
    "ok = os.path.exists(sys.argv[1] + '.pids')\n"
    "time.sleep(float(sys.argv[2]))\n"
    "sys.exit(0 if ok else 1)\n"
)


def alive(pid):
    handle = _open_process(pid)
    if not handle:
        return False
    try:
        return not _exited(handle)
    finally:
        from warden.server import _close

        _close(handle)


class ServicesCase(WardenCase):
    def setUp(self):
        super().setUp()
        self.mark = os.path.join(self.dir, "svc")

    def service(self, mode="line", **more):
        decl = {
            "name": "svc",
            "scope": "machine",
            "run": [sys.executable, "-c", SERVICE, mode, self.mark],
            "ready": {"line": "is listening"},
            "stop": [
                sys.executable,
                "-c",
                "import sys; open(sys.argv[1], 'w').close()",
                self.mark + ".stop",
            ],
        }
        decl.update(more)
        if decl["stop"] is None:  # a service with no stop command
            del decl["stop"]
        return decl

    def sees(self, name, secs=0.2):
        return {
            "name": name,
            "plain": True,
            "run": [sys.executable, "-c", SEES, self.mark, str(secs)],
        }

    def pids(self):
        if not os.path.exists(self.mark + ".pids"):
            return []
        with open(self.mark + ".pids") as f:
            return [int(x) for x in f.read().split()]

    def until(self, test, within=10.0):
        deadline = time.time() + within
        while not test() and time.time() < deadline:
            time.sleep(0.1)
        return test()


class ServicesAlone(unittest.TestCase):
    """`Services` alone, with no Warden."""

    def setUp(self):
        from warden.services import Services

        self.dir = tempfile.mkdtemp(prefix="warden-test-")
        self.said = []
        self.services = Services(os.path.join(self.dir, "services"), self.said.append)
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.addCleanup(self.services.close)

    def decl(self, code, **more):
        from warden.services import clean

        return clean(
            dict(
                {
                    "name": "srv",
                    "run": [sys.executable, "-c", code],
                    "ready": {"line": "is listening"},
                },
                **more,
            )
        )

    def ticks(self, secs, test=lambda: False):
        """Tick for `secs` or until `test()`; returns the longest tick."""
        longest, deadline = 0.0, time.time() + secs
        while time.time() < deadline and not test():
            t = time.time()
            self.services.tick(time.monotonic())
            longest = max(longest, time.time() - t)
            time.sleep(0.05)
        return longest


class ServicePrograms(ServicesAlone):
    """The install manager's `python` alias as a service's program (the review of 0.29.0, WK-5)."""

    def test_the_alias_is_asked_for_its_interpreter_beside_the_loop(self):
        import threading

        from lanebase import command

        asked, answer = [], threading.Event()
        self.addCleanup(answer.set)

        def slow(path, env=None):
            key = (path.lower(), (env or {}).get("PYTHON_MANAGER_DEFAULT"))
            if key not in command._resolved:
                asked.append(threading.current_thread())
                answer.wait(0 if threading.current_thread() is threading.main_thread() else 60)
                command._resolved[key] = path
            return path

        for name, stand_in in (
            ("interpreter", slow),
            ("_alias", lambda path: path.lower() == sys.executable.lower()),
            ("_resolved", {}),
        ):
            patch = mock.patch.object(command, name, stand_in)
            patch.start()
            self.addCleanup(patch.stop)
        decl = self.decl("import sys; print('is listening', flush=True); sys.stdin.read()")

        def want():
            return self.services.want("m|srv", decl, "J-1", time.monotonic())

        self.assertEqual(want()[0], "wait")
        self.assertEqual(want()[0], "wait")  # asked once, however often the loop looks
        deadline = time.time() + 30
        while not asked and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(asked), 1)
        self.assertIsNot(asked[0], threading.current_thread())
        self.assertEqual(self.services.by_key, {})
        answer.set()
        deadline = time.time() + 30
        while want()[0] != "ready" and time.time() < deadline:
            self.ticks(0.1)
        self.assertEqual(want()[0], "ready", self.said)
        self.assertEqual(len(asked), 1)
        self.assertEqual(self.services.lookups, {})


class ServiceEnds(ServicesAlone):
    """What the review of 0.17.2 found in `Services` (SE5, SE6)."""

    def test_two_instances_of_one_name_have_a_log_each(self):
        late = (
            "import sys, time; time.sleep(4); print('is listening', flush=True); sys.stdin.read()"
        )
        now = "import sys; print('is listening', flush=True); sys.stdin.read()"
        a, b = self.decl(late), self.decl(now)
        self.assertEqual(self.services.want("j|J-1|srv", a, "J-1", time.monotonic())[0], "wait")
        self.assertEqual(self.services.want("j|J-2|srv", b, "J-2", time.monotonic())[0], "wait")
        sa, sb = self.services.by_key["j|J-1|srv"], self.services.by_key["j|J-2|srv"]
        self.ticks(5, lambda: sb.state == "ready")
        self.assertEqual(sb.state, "ready")
        self.ticks(0.5)
        # The other's line is not this one's.
        self.assertEqual(sa.state, "starting")
        self.assertNotEqual(sa.log, sb.log)
        self.assertEqual(os.path.basename(sa.log), "srv.log")
        self.assertEqual(os.path.basename(sb.log), "srv.2.log")

    def test_a_stop_command_that_lingers_holds_up_no_tick_and_ends_with_its_service(self):
        decl = self.decl(
            "import sys; print('is listening', flush=True); sys.stdin.read()",
            stop=[sys.executable, "-c", "import time; time.sleep(30)"],
        )
        self.services.want("m|srv", decl, "J-1", time.monotonic())
        s = self.services.by_key["m|srv"]
        self.ticks(10, lambda: s.state == "ready")
        self.assertEqual(s.state, "ready")
        self.services.leave("J-1", time.monotonic())
        self.services._stop(s, time.monotonic())
        stopper = s.stopper
        self.assertIsNotNone(stopper)
        # The service goes as its input closes; its stop command is ended with it.
        longest = self.ticks(
            5, lambda: "m|srv" not in self.services.by_key and stopper.poll() is not None
        )
        self.assertNotIn("m|srv", self.services.by_key)
        self.assertLess(longest, 1.0)
        self.assertIsNotNone(stopper.poll())

    @unittest.skipUnless(os.name == "nt", "a batch file and cmd.exe")
    def test_a_batch_file_service_has_its_arguments_quoted_as_a_process_of_a_job(self):
        # Started by Popen with a list, `a&b` went to cmd.exe bare: the batch file got `a`, and
        # cmd.exe ran `b` (the review of 0.17.2, FA-8). Through lanebase.command it is quoted.
        bat = os.path.join(self.dir, "svc.cmd")
        with open(bat, "w") as f:
            f.write("@echo off\r\necho got [%1]\r\necho is listening\r\nset /p x=\r\n")
        decl = self.decl("", run=[bat, "a&b"])
        self.services.want("m|srv", decl, "J-1", time.monotonic())
        s = self.services.by_key["m|srv"]
        self.ticks(10, lambda: s.state == "ready")
        self.assertEqual(s.state, "ready")
        self.assertIn('got ["a&b"]', self.services._output(s))

    @unittest.skipUnless(os.name == "nt", "job objects")
    def test_a_service_that_cannot_be_put_in_its_job_object_is_said(self):
        from unittest import mock

        decl = self.decl("import sys; print('is listening', flush=True); sys.stdin.read()")
        with mock.patch("lanebase.win.JobObject.add", return_value=False):
            self.assertEqual(self.services.want("m|srv", decl, "J-1", time.monotonic())[0], "wait")
        s = self.services.by_key["m|srv"]
        self.assertTrue(
            any("could not be put in its job object" in line for line in self.said), self.said
        )
        # It still runs, and is still ended with no job object to end it by.
        self.assertIsNone(s.job)
        self.ticks(10, lambda: s.state == "ready")
        proc = s.proc
        self.services.close()
        self.assertIsNotNone(proc.poll())


@unittest.skipUnless(os.name == "nt", "job objects and handles")
class ServiceTaken(ServicesAlone):
    """A service that goes from one Warden to another while it runs (topics/replace-under-jobs.md
    section 5)."""

    # It says the pid of a child of its own, then when its input has closed.
    CODE = (
        "import subprocess, sys; "
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        "print('child', c.pid, flush=True); print('is listening', flush=True); "
        "sys.stdin.read(); print('asked', flush=True)"
    )

    def setUp(self):
        super().setUp()
        from warden.services import Services

        self.other = Services(os.path.join(self.dir, "services"), self.said.append)
        self.addCleanup(self.other.close)

    def ready(self, **more):
        self.services.want("m|srv", self.decl(self.CODE, **more), "J-1", time.monotonic())
        s = self.services.by_key["m|srv"]
        self.ticks(10, lambda: s.state == "ready")
        self.assertEqual(s.state, "ready")
        return s

    def child(self, s):
        return int(re.search(r"child (\d+)", self.services._output(s)).group(1))

    def give(self, to, of=None):
        """`of`'s services to `to`, through JSON as they will go."""
        of, now = of or self.services, time.monotonic()
        given = json.loads(json.dumps(of.give(now)))
        self.assertIsNone(to.take(given, os.getpid(), now))
        of.let_go()
        self.assertEqual(of.by_key, {})
        (s,) = to.by_key.values()
        return s

    def follow(self, services, test, within=15.0):
        deadline = time.time() + within
        while not test() and time.time() < deadline:
            services.tick(time.monotonic())
            time.sleep(0.02)
        self.assertTrue(test(), self.said)

    def test_it_goes_on_and_leaves_when_the_other_closes_its_input(self):
        mine = self.ready(hold=0.3)
        pid, child, began = mine.proc.pid, self.child(mine), mine.t_start
        s = self.give(self.other)
        self.services.close()  # the first Warden goes
        self.assertEqual((s.proc.pid, s.state, s.users), (pid, "ready", {"J-1"}))
        self.assertAlmostEqual(s.t_start, began, places=3)
        self.assertEqual((s.log, s.offset), (mine.log, mine.offset))
        self.other.tick(time.monotonic())
        self.assertTrue(alive(pid) and alive(child))
        self.assertEqual(self.other.want("m|srv", s.decl, "J-2", time.monotonic()), ("ready", None))
        for job in ("J-1", "J-2"):
            self.other.leave(job, time.monotonic())
        self.follow(self.other, lambda: not self.other.by_key)
        self.assertIn("asked", self.services._output(s))  # it left by itself, at its input's end
        self.assertTrue(any("has stopped" in x for x in self.said), self.said)
        self.follow(self.other, lambda: not alive(child))  # and its tree went with it

    def test_its_tree_ends_with_the_other_warden(self):
        mine = self.ready()
        pid, child = mine.proc.pid, self.child(mine)
        self.give(self.other)
        self.other.close()
        self.assertFalse(alive(pid))
        self.follow(self.services, lambda: not alive(child))

    def test_one_that_ends_by_itself_is_told_with_its_code(self):
        s = self.ready()
        s = self.give(self.other)
        os.kill(s.proc.pid, 7)  # on Windows it ends the process with this code
        events, deadline = [], time.time() + 10
        while not events and time.time() < deadline:
            events = self.other.tick(time.monotonic())
            time.sleep(0.02)
        self.assertEqual(
            events, [("died", "srv", "service srv ended by itself with code 7", ["J-1"])]
        )

    def test_its_stop_command_runs_and_writes_to_its_log(self):
        # It does not read its input: only its stop command has it leave.
        word = os.path.join(self.dir, "word")
        decl = self.decl(
            "import os, sys, time; print('is listening', flush=True)\n"
            "while not os.path.exists(sys.argv[1]): time.sleep(0.05)",
            stop=[
                sys.executable,
                "-c",
                "import sys; print('the stop command', flush=True); open(sys.argv[1], 'w').close()",
                word,
            ],
        )
        decl["run"].append(word)
        self.services.want("m|srv", decl, "J-1", time.monotonic())
        mine = self.services.by_key["m|srv"]
        self.ticks(10, lambda: mine.state == "ready")
        s = self.give(self.other)
        self.other.leave("J-1", time.monotonic())
        self.follow(self.other, lambda: not self.other.by_key, within=8.0)  # sooner than its end
        self.assertIn("the stop command", self.services._output(s))

    def test_its_hold_on_time_goes_on_where_it_was(self):
        s = self.ready(hold=60)
        self.services.leave("J-1", time.monotonic())
        self.services.tick(time.monotonic())
        s.t_idle -= 50
        (mine,) = self.services.state(time.monotonic())
        self.give(self.other)
        (theirs,) = self.other.state(time.monotonic())
        self.assertAlmostEqual(theirs.pop("ends_in"), mine.pop("ends_in"), delta=1.0)
        self.assertAlmostEqual(theirs.pop("for"), mine.pop("for"), delta=1.0)
        self.assertEqual(theirs, mine)

    def test_it_may_be_given_on_by_the_one_that_took_it(self):
        pid = self.ready().proc.pid
        self.give(self.other)
        s = self.give(self.services, of=self.other)
        self.assertTrue(alive(pid))
        self.services.leave("J-1", time.monotonic())
        self.follow(self.services, lambda: not self.services.by_key)
        self.assertIn("asked", self.other._output(s))

    def test_all_or_none_are_taken_and_the_first_warden_keeps_what_is_not(self):
        s = self.ready()
        now = time.monotonic()
        given = self.services.give(now)
        bad = dict(given[0], key="m|bad", decl=dict(given[0]["decl"], name="bad"), process=0)
        why = self.other.take(given + [bad], os.getpid(), now)
        self.assertIn("service bad cannot be taken over", why)
        self.assertEqual(self.other.by_key, {})
        self.ticks(0.3)
        self.assertEqual((s.state, s.proc.poll()), ("ready", None))
        # Nor did it close the input: the service still waits to be asked.
        self.assertNotIn("asked", self.services._output(s))

    def test_one_that_starts_or_stops_is_unsettled(self):
        self.services.want("m|srv", self.decl(self.CODE), "J-1", time.monotonic())
        self.assertEqual(self.services.unsettled(), ["srv"])
        s = self.services.by_key["m|srv"]
        self.ticks(10, lambda: s.state == "ready")
        self.assertEqual(self.services.unsettled(), [])

    def between(self, last):
        """Two processes started through WMI, as the machine's Warden is, outside this one's job:
        one starts a service and gives it to the other. Returns the service's pid once the first
        has gone."""
        from lanebase import outside

        fixture = os.path.join(HERE, "fixtures", "handservice.py")
        there = lambda name: os.path.exists(os.path.join(self.dir, name))  # noqa: E731

        def word():
            open(os.path.join(self.dir, last), "w").close()

        self.addCleanup(word)  # also when this fails, so that none stays
        for role in ("hold", "take"):
            pid, why = outside.python([fixture, role, self.dir], self.dir)
            self.assertIsNone(why)
        deadline = time.time() + 40
        while not there("taken") and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(there("taken"))
        with open(os.path.join(self.dir, "given")) as f:
            (given,), holder = json.load(f)
        with open(os.path.join(self.dir, "taken")) as f:
            why, taker = json.load(f)
        self.assertIsNone(why)
        while alive(holder) and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(alive(holder))
        time.sleep(0.5)
        self.assertTrue(alive(given["pid"]), "it did not outlive the process that started it")
        word()
        while (alive(taker) or alive(given["pid"])) and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(alive(taker) or alive(given["pid"]))
        return given

    def test_between_two_processes_started_outside_it_is_asked_to_leave(self):
        given = self.between("leave")
        with open(os.path.join(self.dir, "over")) as f:
            said = json.load(f)
        self.assertTrue(any("has stopped" in x for x in said), said)
        self.assertIn("asked", text(given["log"]))

    def test_between_two_processes_started_outside_it_ends_with_the_one_that_took_it(self):
        self.between("vanish")


class Services(ServicesCase):
    """Long-lived processes that Warden starts for jobs (topics/services.md)."""

    def test_a_service_is_started_before_the_job_and_stopped_after_it(self):
        code, rec, said = self.job(
            "a", [self.sees("u0"), self.sees("u1")], services=[self.service()]
        )
        self.assertEqual(code, 0, said)
        self.assertEqual(len(self.pids()), 1)
        self.assertTrue(any("waiting for service svc: it is starting" in s for s in said), said)
        # No hold-on time: it is asked to stop when its job is over, and goes.
        self.assertTrue(self.until(lambda: not alive(self.pids()[0])), self.log)
        self.assertTrue(self.until(lambda: not self.state()["services"]))
        text = "\n".join(self.log)
        for part in (
            "service svc is started as process",
            "service svc is ready",
            "service svc is asked to stop",
            "service svc has stopped",
        ):
            self.assertIn(part, text)
        with open(os.path.join(self.server.services.folder, "svc.log")) as f:
            self.assertIn("the stand-in is listening", f.read())

    def test_two_jobs_that_declare_one_service_alike_share_it(self):
        a, b = self.together(
            ("a", [self.sees("a0", 0.6)], {"services": [self.service(version="1")]}),
            ("b", [self.sees("b0", 0.6)], {"services": [self.service(version="1", hold=30)]}),
        )
        self.assertEqual((a[0], b[0]), (0, 0), a[2] + b[2])
        self.assertEqual(len(self.pids()), 1)

    def test_a_service_is_kept_for_its_hold_on_time_and_used_by_the_next_job(self):
        code, rec, said = self.job(
            "a", [self.sees("a0")], services=[self.service(hold=30, version="1")]
        )
        self.assertEqual(code, 0, said)
        time.sleep(0.8)
        (s,) = self.state()["services"]
        self.assertEqual((s["state"], s["users"]), ("ready", []))
        self.assertGreater(s["ends_in"], 20)
        from drover.link import status_text

        self.assertTrue(
            any(
                "service svc" in line and "Warden stops it in" in line
                for line in status_text(self.state())
            )
        )
        code, rec, said = self.job(
            "b", [self.sees("b0")], services=[self.service(hold=30, version="1")]
        )
        self.assertEqual(code, 0, said)
        self.assertEqual(len(self.pids()), 1)
        self.assertFalse(any("waiting for service" in s for s in said), said)
        # It ends with its Warden.
        pid = self.pids()[0]
        self.assertTrue(alive(pid))
        self.server.stop()
        self.assertTrue(self.until(lambda: not alive(pid)))

    def test_what_a_service_starts_at_once_is_in_its_tree_and_ends_with_it(self):
        # A launcher may make its real program at once. Warden used to put a service in its
        # job object a moment after its start, and that program was then outside it, and
        # lived on. The moment is made wide here. (The Python install manager's `python` is
        # not this case: its interpreter is outside every job the launcher is in;
        # topics/llvm-cache.md section 8h.)
        import warden.services as ws

        made = ws.JobObject

        class Late(made):
            @classmethod
            def new(cls, kill_on_close=False, keep=False):
                time.sleep(1.0)
                return made.new(kill_on_close, keep)

        launcher = (
            "import subprocess, sys\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
            "open(sys.argv[1] + '.child', 'w').write(str(child.pid))\n"
            "print('the stand-in is listening', flush=True)\n"
            "sys.stdin.read()\n"
        )
        ws.JobObject = Late
        try:
            code, rec, said = self.job(
                "a",
                [self.stamp("a0", 0.2)],
                services=[self.service(run=[sys.executable, "-c", launcher, self.mark], stop=None)],
            )
        finally:
            ws.JobObject = made
        self.assertEqual(code, 0, said)
        with open(self.mark + ".child") as f:
            child = int(f.read())
        try:
            self.assertTrue(self.until(lambda: "service svc has stopped" in "\n".join(self.log)))
            self.assertTrue(self.until(lambda: not alive(child), 5), "the child outlived it")
        finally:
            if alive(child):
                os.kill(child, 9)

    def test_a_job_that_declares_it_differently_waits_and_then_gets_its_own(self):
        out = {}

        def first():
            out["a"] = self.job("a", [self.stamp("a0", 1.2)], services=[self.service(version="1")])

        t = threading.Thread(target=first)
        t.start()
        self.assertTrue(
            self.until(lambda: any(s["state"] == "ready" for s in self.state()["services"]))
        )
        b = self.job("b", [self.stamp("b0", 0.2)], services=[self.service(version="2")])
        t.join(60)
        self.assertEqual((out["a"][0], b[0]), (0, 0), out["a"][2] + b[2])
        self.assertTrue(any("as another job declared it" in s for s in b[2]), b[2])
        self.assertEqual(len(self.pids()), 2)
        spans = self.spans()
        self.assertGreater(spans["b0"][0], spans["a0"][1])

    def test_an_idle_service_is_ended_early_for_a_job_that_declares_it_differently(self):
        # The first job's service would be kept for a minute after it; the second job, which
        # declares it differently, does not wait that minute out.
        a = self.job("a", [self.stamp("a0", 0.2)], services=[self.service(version="1", hold=60)])
        self.assertEqual(a[0], 0, a[2])
        self.assertEqual([s["state"] for s in self.state()["services"]], ["ready"])
        t0 = time.time()
        b = self.job("b", [self.stamp("b0", 0.2)], services=[self.service(version="2")])
        self.assertEqual(b[0], 0, b[2])
        self.assertLess(time.time() - t0, 20)
        self.assertEqual(len(self.pids()), 2)
        # The same declaration again still finds its service kept.
        self.assertTrue(self.until(lambda: not self.state()["services"]))
        c = self.job("c", [self.stamp("c0", 0.2)], services=[self.service(version="1", hold=60)])
        d = self.job("d", [self.stamp("d0", 0.2)], services=[self.service(version="1", hold=60)])
        self.assertEqual((c[0], d[0]), (0, 0), c[2] + d[2])
        self.assertEqual(len(self.pids()), 3)

    def test_two_jobs_that_want_two_services_declared_crosswise_do_not_hold_one_each(self):
        # `a` is in use by a job as one job declares it, `b` by another as the other does. Each
        # job took the service it found as its own and waited for the other, and once the
        # first two had gone neither service was ever idle again: both jobs waited until
        # their wait limit (the review of 0.17.2, DI-14).
        def svc(name, version):
            return self.service("stdin", name=name, version=version, hold=60, stop=None)

        early = {}

        def users(name):
            return [s["users"] for s in self.state()["services"] if s["name"] == name]

        threads = [
            threading.Thread(
                target=lambda n=n, s=s: early.__setitem__(
                    n, self.job(n, [self.stamp(n + "0", 3.0)], services=[s])
                )
            )
            for n, s in (("p", svc("a", "1")), ("q", svc("b", "2")))
        ]
        for t in threads:
            t.start()
        self.assertTrue(
            self.until(lambda: users("a") and users("a")[0] and users("b") and users("b")[0]),
            self.log,
        )
        one, two = self.together(
            (
                "one",
                [self.stamp("one0", 0.2)],
                {
                    "version": "0.17",
                    "limits": {"wait": 20},
                    "services": [svc("a", "1"), svc("b", "1")],
                },
            ),
            (
                "two",
                [self.stamp("two0", 0.2)],
                {
                    "version": "0.17",
                    "limits": {"wait": 20},
                    "services": [svc("a", "2"), svc("b", "2")],
                },
            ),
        )
        for t in threads:
            t.join(60)
        self.assertEqual((early["p"][0], early["q"][0]), (0, 0), early["p"][2] + early["q"][2])
        self.assertEqual((one[0], two[0]), (0, 0), one[2] + two[2])

    def test_a_job_is_told_how_the_service_it_shares_differs_from_its_own(self):
        import drover.run as drun

        runners, init = [], drun.Runner.__init__

        def spy(runner, *a, **kw):
            init(runner, *a, **kw)
            runners.append(runner)

        drun.Runner.__init__ = spy
        try:
            first = self.service(version="1", hold=30, cwd=self.dir, env={"SVC_MODE": "a"})
            a = self.job("a", [self.stamp("a0", 0.1)], services=[first])
            b = self.job(
                "b",
                [self.stamp("b0", 0.1)],
                services=[self.service(version="1", hold=30, cwd=self.dir, env={"SVC_MODE": "b"})],
            )
            c = self.job("c", [self.stamp("c0", 0.1)], services=[first])
        finally:
            drun.Runner.__init__ = init
        self.assertEqual((a[0], b[0], c[0]), (0, 0, 0), a[2] + b[2] + c[2])
        self.assertEqual(len(self.pids()), 1)  # one version: one service
        told = [r.session.services_differ for r in runners]
        self.assertEqual((told[0], told[2]), ([], []))
        self.assertEqual([(d["name"], d["differs"]) for d in told[1]], [("svc", ["env"])])
        self.assertEqual(told[1][0]["env"].get("SVC_MODE"), "a")  # what it started with
        self.assertTrue(any("differs from its own in: env" in s for s in self.log), self.log)
        self.assertFalse(any("differs" in s for s in b[2]), b[2])  # Drover does not use it yet

    def test_a_stop_command_started_as_warden_stops_is_waited_for(self):
        # A test's tearDown stops Warden from another thread. If the serving thread is then
        # starting a service's stop command, that command must still be waited for: before,
        # `stop` ended the services itself, found no stop command yet, and the one made a
        # moment later was dropped while it ran (a ResourceWarning, seen under load).
        made, entered = [], threading.Event()
        popen = self.server.services._popen

        def slow(s, cmd, *held, **more):
            p = popen(s, cmd, *held, **more)
            if cmd == s.decl["stop"]:
                made.append(p)
                entered.set()
                time.sleep(0.5)
            return p

        self.server.services._popen = slow
        code, rec, said = self.job("a", [self.sees("a0")], services=[self.service()])
        self.assertEqual(code, 0, said)
        self.assertTrue(entered.wait(10))
        self.server.stop()
        self.thread.join(15)
        self.assertFalse(self.thread.is_alive())
        self.assertEqual(len(made), 1)
        self.assertIsNotNone(made[0].returncode)
        self.assertEqual(self.server.services.by_key, {})

    def test_a_service_leaves_when_warden_closes_its_standard_input(self):
        # Its standard input stays open while a job holds it, and is closed to ask it to
        # leave (owner, 2026-12-06). This one has no stop command: before, it had no input
        # at all, read its end at once and was gone under the job that held it.
        code, rec, said = self.job(
            "a", [self.sees("u0", 1.0)], services=[self.service("stdin", stop=None)]
        )
        self.assertEqual((code, rec["warnings"]), (0, []), said)
        t0 = time.time()
        self.assertTrue(self.until(lambda: not self.state()["services"]))
        self.assertLess(time.time() - t0, 5)  # not ended when its time was out
        self.assertFalse(alive(self.pids()[0]))
        self.assertTrue(os.path.exists(self.mark + ".left"))  # it left by itself
        text = "\n".join(self.log)
        for part in ("service svc is asked to stop", "service svc has stopped"):
            self.assertIn(part, text)
        self.assertNotIn("ended by itself", text)

    def test_a_service_that_does_not_leave_is_ended_when_its_time_is_out(self):
        # No stop command, and it does not read its standard input: it has the same time
        # as one with a stop command, and then its tree is ended.
        import warden.services

        self.addCleanup(setattr, warden.services, "STOP_WITHIN", warden.services.STOP_WITHIN)
        warden.services.STOP_WITHIN = 3.0  # time to see it alive on a full machine
        code, rec, said = self.job("a", [self.sees("u0")], services=[self.service(stop=None)])
        self.assertEqual(code, 0, said)
        pid = self.pids()[0]
        self.assertTrue(
            self.until(lambda: any("service svc is asked to stop" in s for s in self.log))
        )
        self.assertTrue(alive(pid))  # asked, not ended at once
        self.assertTrue(self.until(lambda: not self.state()["services"]))
        # Ended, and not waited for (`Services._gone`): it may take a moment more to go.
        self.assertTrue(self.until(lambda: not alive(pid)))
        self.assertIn("service svc did not stop within 3 s and is ended", "\n".join(self.log))

    def test_alone_a_service_leaves_when_drover_closes_its_standard_input(self):
        # The unit passes only if the service has not left while the job runs: with no
        # standard input, as before, it read its end at once and was gone by then.
        still = {
            "name": "u0",
            "plain": True,
            "run": [
                sys.executable,
                "-c",
                "import os, sys, time; time.sleep(0.5); "
                "sys.exit(1 if os.path.exists(sys.argv[1] + '.left') else 0)",
                self.mark,
            ],
        }
        path = self.write("alone", [still], services=[self.service("stdin", stop=None)])
        said = []
        t0 = time.time()
        code = run(
            path,
            width=2,
            logs=os.path.join(self.dir, "alone", "logs"),
            say=said.append,
            warden=False,
        )
        self.assertEqual(code, 0, said)
        self.assertLess(time.time() - t0, 8, said)  # not its ten seconds
        self.assertTrue(os.path.exists(self.mark + ".left"), said)
        self.assertFalse(alive(self.pids()[0]))

    def test_with_no_version_everything_is_compared(self):
        # The same command in the same folder: one service.
        same = self.service(cwd=self.dir)
        a, b = self.together(
            ("a", [self.sees("a0", 0.6)], {"services": [same]}),
            ("b", [self.sees("b0", 0.6)], {"services": [same]}),
        )
        self.assertEqual((a[0], b[0]), (0, 0), a[2] + b[2])
        self.assertEqual(len(self.pids()), 1)
        # The same command from another folder is another declaration: the later job waits.
        self.assertTrue(self.until(lambda: not self.state()["services"]))
        c, d = self.together(
            ("c", [self.sees("c0", 0.6)], {"services": [self.service()]}),
            ("d", [self.sees("d0", 0.6)], {"services": [self.service()]}),
        )
        self.assertEqual((c[0], d[0]), (0, 0), c[2] + d[2])
        self.assertEqual(len(self.pids()), 3)

    def test_a_service_that_does_not_start_refuses_the_job(self):
        code, rec, said = self.job("a", [self.stamp("a0", 0.1)], services=[self.service("fail")])
        self.assertEqual(code, 2, said)
        text = "\n".join(said)
        self.assertIn("service svc did not start: it exited with code 7", text)
        self.assertIn("the stand-in cannot do it", text)
        self.assertNotIn("a0", self.spans())
        self.assertEqual(self.state()["services"], [])

    def test_a_service_that_is_not_ready_in_time_is_ended_and_refuses_the_job(self):
        # The service's process as Warden made it: under load it can be ended before it writes
        # its pid, which left the pids file empty (2026-12-27, an IndexError).
        made, popen = [], self.server.services._popen

        def noted(s, cmd, *held, **more):
            p = popen(s, cmd, *held, **more)
            if cmd == s.decl["run"]:
                made.append(p.pid)
            return p

        self.server.services._popen = noted
        code, rec, said = self.job(
            "a",
            [self.stamp("a0", 0.1)],
            services=[self.service("deaf", ready={"line": "is listening", "within": 1})],
        )
        self.assertEqual(code, 2, said)
        self.assertTrue(any("was not ready within 1 s" in s for s in said), said)
        self.assertEqual(len(made), 1, made)
        self.assertTrue(self.until(lambda: not alive(made[0])))

    def test_a_service_is_ready_when_its_pipe_is_there(self):
        pipe = self.pipe + "-svc"
        decl = self.service("pipe", ready={"pipe": pipe})
        decl["run"].append(pipe)
        code, rec, said = self.job("a", [self.sees("a0")], services=[decl])
        self.assertEqual(code, 0, said)

    def test_a_service_that_ends_by_itself_is_told_to_the_job_that_holds_it(self):
        stopper = {
            "name": "end-it",
            "plain": True,
            "run": [
                sys.executable,
                "-c",
                "import sys, time; open(sys.argv[1], 'w').close(); time.sleep(1.5)",
                self.mark + ".stop",
            ],
        }
        code, rec, said = self.job("a", [stopper], services=[self.service(hold=30)])
        self.assertEqual(code, 0, said)
        self.assertTrue(any("service svc ended by itself" in s for s in said), said)
        self.assertTrue(any("service svc ended by itself" in w for w in rec["warnings"]), rec)

    def test_alone_drover_starts_the_service_itself_and_ends_it_with_the_run(self):
        path = self.write("alone", [self.sees("u0")], services=[self.service()])
        said = []
        logs = os.path.join(self.dir, "alone", "logs")
        code = run(path, width=2, logs=logs, say=said.append, warden=False)
        self.assertEqual(code, 0, said)
        self.assertTrue(any("service svc is ready" in s for s in said), said)
        self.assertEqual(len(self.pids()), 1)
        self.assertTrue(self.until(lambda: not alive(self.pids()[0])))
        self.assertEqual(self.state()["services"], [])
        self.assertTrue(os.path.exists(os.path.join(logs, "service-svc.log")))

    def test_the_checker_reads_a_service(self):
        from drover import jobfile

        good = self.service(version="3", hold=5)
        path = self.write("ok", [self.sees("u0")], services=[good])
        job, problems = jobfile.check(path)
        self.assertEqual([str(p) for p in problems if p.level == "error"], [])
        (s,) = job.services
        self.assertTrue(os.path.isabs(s.run[0]) and os.path.isabs(s.cwd))
        self.assertEqual((s.version, s.hold, s.scope), ("3", 5, "machine"))
        for bad, word in (
            (dict(good, hold=-1), "hold"),
            (dict(good, colour=1), "colour"),
            (dict(good, ready={"pipe": "x", "line": "y"}), "one way"),
            (dict(good, scope="world"), "scope"),
            (dict(good, run=["no-such-program-here"]), "command not found"),
        ):
            path = self.write("bad", [self.sees("u0")], services=[bad])
            job, problems = jobfile.check(path)
            self.assertTrue(any(word in str(p) for p in problems), (word, problems))
        path = self.write("twice", [self.sees("u0")], services=[good, good])
        self.assertTrue(any("used twice" in str(p) for p in jobfile.check(path)[1]))
        # Services came with version 0.2: a file that says 0.1 may not use them.
        path = self.write("old", [self.sees("u0")], services=[good], version="0.1")
        self.assertTrue(any("came with version 0.2" in str(p) for p in jobfile.check(path)[1]))
        path = self.write("old-plain", [self.sees("u0")], version="0.1")
        self.assertEqual([str(p) for p in jobfile.check(path)[1] if p.level == "error"], [])


class ServiceLanes(ServicesCase):
    """A service whose own work takes lanes (job-file.md section 6b, since version 0.10): they
    count against the budget while a unit that names the service in `uses` runs."""

    budget = 4

    def among(self, names, a, b):
        """The most of `names` that ran at once between two moments."""
        events = []
        for n, (began, ended) in self.spans().items():
            if n in names and began < b and ended > a:
                events += [(max(began, a), 1), (min(ended, b), -1)]
        most = now = 0
        for _, d in sorted(events):
            now += d
            most = max(most, now)
        return most

    def test_a_services_lanes_count_while_a_unit_uses_it(self):
        # Four lanes. The unit that uses the service holds one and the service two, so one
        # lane is left for the others while it runs, and all four after it.
        # The others hold their lanes until three have run at once, which only the end of the
        # unit that uses the service allows, however late a full machine starts them.
        others = ["u%d" % i for i in range(8)]
        three = (self.times, "u", 3)
        out = {}

        def go():
            out["a"] = self.job(
                "a",
                [self.stamp("llvm", 2.0, uses=["svc"])]
                + [self.unit(n, 0.5, wait=three) for n in others],
                services=[self.service(version="1", hold=30, lanes=2)],
                version="0.10",
            )

        t = threading.Thread(target=go)
        t.start()
        self.assertTrue(
            self.until(lambda: any(s.get("counting") for s in self.state()["services"])), self.log
        )
        state = self.state()
        self.assertLessEqual(state["used"], 4)
        self.assertGreaterEqual(state["used"], 3)
        from drover.link import status_text

        self.assertTrue(
            any("its 2 lane(s) count now" in line for line in status_text(state)),
            status_text(state),
        )
        t.join(60)
        code, rec, said = out["a"]
        self.assertEqual(code, 0, said)
        self.assertEqual(sorted(u["name"] for u in rec["units"]), sorted(["llvm"] + others))
        spans = self.spans()
        began, ended = spans["llvm"]
        self.assertEqual(self.among(others, began + 0.1, ended - 0.1), 1, spans)
        self.assertGreaterEqual(self.among(others, ended, ended + 60), 3, spans)
        # The job is over and the service is kept: its lanes count no more.
        (s,) = self.state()["services"]
        self.assertEqual((s["lanes"], s["busy"], s["counting"]), (2, "wait", False))
        self.assertEqual(self.state()["used"], 0)
        self.assertTrue(
            any("its 2 lane(s) do not count now" in line for line in status_text(self.state()))
        )

    def busy(self, busy, holds):
        """Job b fills the four lanes with units that end a second apart; job a's unit, which
        uses a service of two lanes, is ready meanwhile. Returns when each unit ran, and the
        most lanes that were in use.

        b's unit `holds`, the one that is to be running still when the unit starts, keeps its
        lane until the unit's process has been made, 30 s at most, and then ends: under load the
        unit's start can come later than a second after the lanes it waits for. Had Warden kept
        the unit waiting for that lane, the unit would start only after it, 30 s on, and the
        test would fail as before, later (topics/ninja-build-flake.md)."""
        out = {}

        def first():
            b = [self.unit("b%d" % i, 4.0 + i) for i in range(4)]
            b[holds] = self.unit("b%d" % holds, 0.5, wait=(self.times, "llvm", 1))
            out["b"] = self.job("b", b)

        t = threading.Thread(target=first)
        t.start()
        self.assertTrue(self.until(lambda: self.state()["used"] == 4), self.log)
        out["a"] = self.job(
            "a",
            [self.unit("llvm", 0.5, uses=["svc"])],
            services=[self.service(version=busy, lanes=2, busy=busy)],
            version="0.10",
        )
        t.join(60)
        self.assertEqual((out["a"][0], out["b"][0]), (0, 0), out["a"][2] + out["b"][2])
        return self.spans(), self.state()["peak"]

    def test_a_service_has_lanes_by_number_while_its_lanes_count(self):
        out = {}

        def go():
            out["a"] = self.job(
                "a",
                [self.stamp("llvm", 1.0, uses=["svc"])],
                services=[self.service(version="1", lanes=2, cwd=self.dir)],
                version="0.10",
            )

        seen = watched(
            self, lambda s: any(x["rows"] for x in s["services"]), threading.Thread(target=go)
        )
        self.assertEqual(out["a"][0], 0, out["a"][2])
        state = seen[-1]
        unit = lanes_of(state)["t:a", "llvm"][0]
        rows = state["services"][0]["rows"]
        self.assertEqual((len(rows), sorted(list(unit) + rows)), (2, [1, 2, 3]))
        self.assertTrue(
            self.until(
                lambda: self.state()["services"] and self.state()["services"][0]["rows"] == []
            ),
            self.log,
        )

    # b's units end a second apart, so that the service's own start, which takes a while on
    # a busy machine, is over before the first of them ends: the tests go by which of b's
    # units had ended when the unit began, not by a time.

    def test_a_unit_waits_for_the_lanes_of_a_service_that_says_wait(self):
        spans, peak = self.busy("wait", 3)
        # Its own lane and the service's two are free when three of b's units have ended.
        self.assertGreaterEqual(spans["llvm"][0], spans["b2"][1] - 0.05, spans)
        self.assertLess(spans["llvm"][0], spans["b3"][1], spans)
        self.assertEqual(peak, 4)

    def test_a_unit_starts_at_once_with_a_service_that_says_start(self):
        spans, peak = self.busy("start", 1)
        # It starts on the first lane that is free: three of b's units, its own lane and
        # the service's two are six lanes of four.
        self.assertGreaterEqual(spans["llvm"][0], spans["b0"][1] - 0.05, spans)
        self.assertLess(spans["llvm"][0], spans["b1"][1], spans)
        self.assertEqual(peak, 6)

    def test_two_jobs_share_a_service_and_its_lanes_count_once(self):
        a, b = self.together(
            (
                "a",
                [self.stamp("a-llvm", 1.5, uses=["svc"])],
                {"services": [self.service(version="1", lanes=2)], "version": "0.10"},
            ),
            (
                "b",
                [self.stamp("b-llvm", 1.5, uses=["svc"])],
                {"services": [self.service(version="1", lanes=2)], "version": "0.10"},
            ),
        )
        self.assertEqual((a[0], b[0]), (0, 0), a[2] + b[2])
        # Two units and the service's two lanes are the four: both run at once.
        self.assertEqual(self.most_at_once(), 2)
        self.assertEqual(self.state()["peak"], 4)

    def test_two_jobs_that_say_different_lanes_for_one_version_keep_the_first_ones(self):
        import drover.run as drun

        runners, init = {}, drun.Runner.__init__

        def spy(runner, job, *a, **kw):
            init(runner, job, *a, **kw)
            runners[job.job] = runner

        drun.Runner.__init__ = spy
        out = {}

        def first():
            out["a"] = self.job(
                "a",
                # It runs until b's unit has begun, 30 s at most: under load b's start can
                # come after a fixed time.
                [self.unit("a-llvm", 0.5, wait=(self.times, "b-llvm", 1), uses=["svc"])],
                services=[self.service(version="1", lanes=1, cwd=self.dir)],
                version="0.10",
            )

        try:
            t = threading.Thread(target=first)
            t.start()
            self.assertTrue(
                self.until(lambda: any(s.get("counting") for s in self.state()["services"])),
                self.log,
            )
            # b says three lanes for the same version: the service runs from a's declaration.
            out["b"] = self.job(
                "b",
                [self.unit("b-llvm", 0.5, uses=["svc"])],
                services=[self.service(version="1", lanes=3, cwd=self.dir)],
                version="0.10",
            )
            t.join(60)
        finally:
            drun.Runner.__init__ = init
        self.assertEqual((out["a"][0], out["b"][0]), (0, 0), out["a"][2] + out["b"][2])
        self.assertEqual(len(self.pids()), 1)
        self.assertEqual(runners["a"].session.services_differ, [])
        self.assertEqual(
            [(d["name"], d["differs"]) for d in runners["b"].session.services_differ],
            [("svc", ["lanes"])],
        )
        self.assertTrue(any("differs from its own in: lanes" in s for s in self.log), self.log)
        # Two units and the one lane of the first declaration: three, not the five of b's.
        self.assertEqual(self.most_at_once(), 2, (self.spans(), out, self.log))
        self.assertEqual(self.state()["peak"], 3)

    def test_a_service_s_lanes_are_not_among_those_of_a_job_s_width(self):
        # At most three lanes, and a service of two that says `wait`, on a budget of four: the
        # unit that uses it has one other beside it, and after it there are three at once.
        three = (self.times, "u", 3)
        code, rec, said = self.job(
            "a",
            [self.stamp("llvm", 1.2, uses=["svc"])]
            + [self.unit("u%d" % i, 0.3, wait=three) for i in range(4)],
            width=3,
            services=[self.service(version="1", lanes=2)],
            version="0.10",
        )
        self.assertEqual(code, 0, said)
        self.assertEqual(self.most_at_once(), 3)
        self.assertEqual(self.state()["peak"], 4)

    def edges_at_once(self, folder, a, b):
        """The most edges of a build that ran at once between two moments."""
        marks = {}
        for note in os.listdir(folder):
            what, name, t = note.split()
            marks.setdefault(name, {})[what[0]] = float(t)
        events = []
        for m in marks.values():
            began, ended = m["+"], m.get("-", b)
            if began < b and ended > a:
                events += [(max(began, a), 1), (min(ended, b), -1)]
        most = now = 0
        for _, d in sorted(events):
            now += d
            most = max(most, now)
        return most

    def real_ninja(self):
        """A build for the real ninja, in job a's folder: 90 edges of 0.25 to 0.4 s."""
        if not os.path.exists(NINJA):
            self.skipTest("needs ninja 1.13 or later: set DROVER_TEST_NINJA")

        def slash(path):
            return path.replace(chr(92), "/")

        lines = [
            "rule work",
            '  command = "%s" "%s" $out $secs'
            % (slash(sys.executable), slash(os.path.join(HERE, "fixtures", "edge.py"))),
            "",
        ]
        for i in range(90):
            lines += ["build e%02d.out: work" % i, "  secs = %g" % (0.25 + 0.05 * (i % 4))]
        folder = os.path.join(self.dir, "a")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "build.ninja"), "w") as f:
            f.write("".join(line + chr(10) for line in lines))
        return {"name": "build", "plain": True, "tool": "ninja", "run": [NINJA]}

    def beside_a_build(self, busy, build=None):
        edges = os.path.join(self.dir, "edges")
        os.mkdir(edges)
        build = build or {
            "name": "build",
            "plain": True,
            "tool": "ninja",
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "fakeninja.py"),
                "new",
                "60",
                "0.3",
            ],
        }
        code, rec, said = self.job(
            "a",
            # The unit's start is its process's making, as the edges' is; the build is looked at
            # from 2.5 s after it, which leaves the build time to give its tokens back as its
            # edges end under load, while the unit's own start-up no longer gives it that time.
            [build, self.unit("llvm", 4.0, uses=["svc"])],
            services=[self.service(version=busy, lanes=2, busy=busy)],
            version="0.10",
            env={"DROVER_TEST_TIMES": edges},
        )
        self.assertEqual((code, rec["errors"]), (0, []), said)
        with open(os.path.join(self.dir, "a", "logs", "lanes.log"), encoding="utf-8") as f:
            self.lanes = f.read()
        began, ended = self.spans()["llvm"]
        first = min(float(n.split()[2]) for n in os.listdir(edges))
        # The edges begun before the unit, and in all: a bound of the build's own pace, where a
        # bound in seconds was overrun as no edge ended for 5.8 s on a full machine
        # (bootstrap/kept/20261227-205453-62420).
        starts = [float(n.split()[2]) for n in os.listdir(edges) if n.startswith("+")]
        self.edges_before, self.edges_all = sum(1 for t in starts if t < began), len(starts)
        return (
            began - first,
            self.edges_at_once(edges, began + 2.5, ended - 0.2),
            self.edges_at_once(edges, ended + 0.5, ended + 60),
        )

    def tokens_back_before_it(self):
        """How many of the build's three tokens had come back as Drover started the unit, as
        lanes.log has them in order. With `start` the unit waits for its own lane alone, one token;
        with `wait` for the service's two lanes too, all three. One that ninja has not taken comes
        back at once, and one it has with an edge's end: under load it may have taken all three
        first, so neither the time nor the first edge's end tells the two apart."""
        back = 0
        for line in self.lanes.splitlines():
            if line.split()[2:4] == ["+", "llvm"]:
                return back
            got = re.search(r"  (\d+) token\(s\) back from the build", line)
            back += int(got[1]) if got else 0
        self.fail("the unit did not start: " + self.lanes)

    def test_beside_a_ninja_build_a_service_that_says_start_takes_the_builds_tokens(self):
        # Four lanes. The build has all four; the job's own unit comes first and is given one,
        # and the service's two count from then: the build is asked for its tokens, and runs
        # on its one lane while the unit does. After it, it has the four again.
        _, beside, later = self.beside_a_build("start")
        self.assertLessEqual(self.tokens_back_before_it(), 1, self.lanes)
        self.assertEqual(beside, 1)
        self.assertEqual(later, 4)
        self.assertEqual(self.state()["peak"], 6)

    def test_beside_a_ninja_build_a_unit_of_a_service_that_says_wait_still_starts(self):
        after, beside, later = self.beside_a_build("wait")
        self.assertEqual(self.tokens_back_before_it(), 3, self.lanes)
        # It needs three lanes of the four, which the build holds. The job's own units come
        # first: the build gives its tokens (1.2 s after its first edge, when this was
        # tried), and the lanes in use never exceed the four. It starts while most of the build
        # is still to run.
        self.assertGreater(after, 0.3)
        self.assertLess(self.edges_before, self.edges_all / 2, self.lanes)
        self.assertEqual(beside, 1)
        self.assertEqual(later, 4)
        self.assertEqual(self.state()["peak"], 4)

    def test_beside_the_real_ninja_a_service_that_says_start_takes_the_builds_tokens(self):
        _, beside, later = self.beside_a_build("start", self.real_ninja())
        self.assertLessEqual(self.tokens_back_before_it(), 1, self.lanes)
        # The real ninja gives a token back when an edge ends, so it is down to its one lane
        # within an edge or two of the unit's start.
        self.assertEqual(beside, 1, self.lanes)
        self.assertEqual(later, 4, self.lanes)
        self.assertLessEqual(self.state()["peak"], 6)

    def test_beside_the_real_ninja_a_unit_of_a_service_that_says_wait_still_starts(self):
        after, beside, later = self.beside_a_build("wait", self.real_ninja())
        self.assertEqual(self.tokens_back_before_it(), 3, self.lanes)
        self.assertGreater(after, 0.2, self.lanes)
        # It starts while most of the build is still to run.
        self.assertLess(self.edges_before, self.edges_all / 2, self.lanes)
        self.assertEqual(beside, 1, self.lanes)
        self.assertEqual(later, 4, self.lanes)
        self.assertEqual(self.state()["peak"], 4)

    def test_three_jobs_use_one_service_and_its_lanes_count_once(self):
        # Three units of three jobs and the service's one lane are the four lanes. Each unit
        # holds its lane until the three have run at once, so that they are seen together
        # however slowly load lets their processes start.
        jobs = [
            (
                n,
                [self.unit("llvm-" + n, 0.5, wait=(self.times, "llvm-", 3), uses=["svc"])],
                {"services": [self.service(version="1", lanes=1, cwd=self.dir)], "version": "0.10"},
            )
            for n in "abc"
        ]
        a, b, c = self.together(*jobs)
        self.assertEqual((a[0], b[0], c[0]), (0, 0, 0), a[2] + b[2] + c[2])
        self.assertEqual(len(self.pids()), 1)
        self.assertEqual(self.most_at_once(), 3)
        self.assertEqual(self.state()["peak"], 4)
        # A fourth job's unit would be a fifth lane: with the three running it waits. They too hold
        # their lanes until the three have run at once, and for 2.5 s more: a full machine had the
        # service still starting after the 10 s they were waited for.
        out = {}

        def three():
            out["abc"] = self.together(
                *[
                    (
                        n,
                        [self.unit("more-" + n, 2.5, wait=(self.times, "more-", 3), uses=["svc"])],
                        {
                            "services": [self.service(version="1", lanes=1, cwd=self.dir)],
                            "version": "0.10",
                        },
                    )
                    for n in "def"
                ]
            )

        t = threading.Thread(target=three)
        t.start()
        self.assertTrue(self.until(lambda: self.state()["used"] == 4, 60), self.log)
        g = self.job(
            "g",
            [self.stamp("g-llvm", 0.3, uses=["svc"])],
            services=[self.service(version="1", lanes=1, cwd=self.dir)],
            version="0.10",
        )
        t.join(60)
        self.assertEqual(g[0], 0, g[2])
        spans = self.spans()
        self.assertGreaterEqual(
            spans["g-llvm"][0], min(spans["more-" + n][1] for n in "def") - 0.05, spans
        )
        self.assertEqual(self.state()["peak"], 4, (spans, g[2], self.log))

    def test_beside_a_process_that_follows_the_services_lanes_are_not_given_to_it(self):
        log = os.path.join(self.dir, "widths.txt")
        tool = {
            "name": "tool",
            "plain": True,
            "width": [1, 4],
            "follows": True,
            "env": {"FOLLOW_LOG": log},
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "follow.py"),
                "greedy",
                "5.0",
                "0.0",
            ],
        }
        code, rec, said = self.job(
            "a",
            [self.stamp("llvm", 2.0, uses=["svc"]), tool],
            services=[self.service(version="1", lanes=2)],
            version="0.10",
        )
        self.assertEqual((code, rec["errors"]), (0, []), said)
        widths = [int(line.split()[1]) for line in text(log).splitlines()]
        # While the unit runs, it and the service's two leave the tool one lane; after it the
        # tool has the four. Never more than the four in all.
        self.assertEqual((widths[0], max(widths)), (1, 4), widths)
        self.assertEqual(self.state()["peak"], 4)

    def test_a_service_of_more_lanes_than_the_budget_is_refused(self):
        code, rec, said = self.job(
            "a",
            [self.stamp("llvm", 0.2, uses=["svc"])],
            services=[self.service(lanes=5)],
            version="0.10",
        )
        self.assertEqual(code, 2, said)
        self.assertTrue(any("more than the budget of 4" in s for s in said), said)
        self.assertEqual(self.pids(), [])

    def test_alone_a_service_s_lanes_leave_its_unit_a_lane_or_the_job_is_refused(self):
        # What they leave beside such a unit is in `test_drover_clock.AloneByWardensRules`. Each
        # unit holds its lane until two have run at once, however far apart a full machine starts
        # them (fixtures/unit.py).
        two = (self.times, "", 2)
        path = self.write(
            "alone",
            [self.unit("llvm", 0.3, wait=two, uses=["svc"])]
            + [self.unit("u%d" % i, 0.5, wait=two) for i in range(4)],
            services=[self.service(lanes=2)],
            version="0.10",
        )
        said = []
        code = run(
            path,
            width=4,
            logs=os.path.join(self.dir, "alone", "logs"),
            say=said.append,
            warden=False,
        )
        self.assertEqual(code, 0, said)
        self.assertGreaterEqual(self.most_at_once(), 2)
        self.assertFalse(any("are the job's services'" in s for s in said), said)
        # A width that leaves no lane for a unit is refused before anything starts.
        said = []
        code = run(
            path,
            width=2,
            logs=os.path.join(self.dir, "alone", "logs2"),
            say=said.append,
            warden=False,
        )
        self.assertEqual(code, 2, said)
        self.assertTrue(any("leaves no lane for a unit" in s for s in said), said)

    def test_the_checker_reads_a_services_lanes_and_a_process_s_uses(self):
        from drover import jobfile

        good = self.service(lanes=4, busy="start")
        path = self.write("ok", [self.stamp("u0", uses=["svc"])], services=[good], version="0.10")
        job, problems = jobfile.check(path)
        self.assertEqual([str(p) for p in problems if p.level == "error"], [])
        self.assertEqual((job.services[0].lanes, job.services[0].busy), (4, "start"))
        self.assertEqual(job.processes[0].uses, ["svc"])
        # The process keeps its own name: the first version named it after its service.
        self.assertEqual(job.processes[0].name, "u0")
        # With neither, a service holds no lane, and one that holds some waits for them.
        path = self.write("none", [self.stamp("u0")], services=[self.service()], version="0.10")
        self.assertEqual(
            (jobfile.check(path)[0].services[0].lanes, jobfile.check(path)[0].services[0].busy),
            (0, "wait"),
        )
        for service, process, word in (
            (dict(good, lanes=-1), {}, "whole number of lanes"),
            (dict(good, lanes=True), {}, "whole number of lanes"),
            (dict(good, busy="later"), {}, "must be one of wait, start"),
            (self.service(busy="start"), {}, "it has none"),
            (good, {"uses": ["other"]}, "`other` is not a service of this job file"),
            (good, {"uses": "svc"}, "a list of the names of services"),
        ):
            path = self.write(
                "bad", [self.stamp("u0", **process)], services=[service], version="0.10"
            )
            self.assertTrue(
                any(word in str(p) for p in jobfile.check(path)[1]), (word, jobfile.check(path)[1])
            )
        # They came with version 0.10: a file that says 0.9 may not use them.
        for service, process in ((good, {}), (self.service(), {"uses": ["svc"]})):
            path = self.write(
                "old", [self.stamp("u0", **process)], services=[service], version="0.9"
            )
            self.assertTrue(
                any("came with version 0.10" in str(p) for p in jobfile.check(path)[1]),
                jobfile.check(path)[1],
            )


class Crash(unittest.TestCase):
    """An exception that nothing catches is in the log file, and Warden ends."""

    def setUp(self):
        self.pipe = new_pipe(self)
        self.dir = tempfile.mkdtemp(prefix="warden-test-")
        self.log = Log(os.path.join(self.dir, "logs", "warden.log"), echo=False)
        self.server = Server(
            self.pipe, Settings(budget=3), say=self.log.say, root=os.path.join(self.dir, "root")
        )
        self.server.start()

    def tearDown(self):
        self.server.stop()
        self.log.f.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def text(self):
        with open(self.log.path, encoding="utf-8") as f:
            return f.read()

    def test_an_exception_in_the_loop_is_logged_and_ends_warden(self):
        def tick():
            raise ZeroDivisionError("a fault put here by the test")

        self.server._tick = tick
        self.assertEqual(serve_logged(self.server, self.log), 1)
        text = self.text()
        self.assertIn("CRASHED in the loop: ZeroDivisionError", text)
        self.assertIn("Traceback (most recent call last)", text)
        self.assertIn("a fault put here by the test", text)

    def test_messages_that_never_end_do_not_keep_warden_from_its_pass(self):
        # The review of 0.21.2, WC-8: a pass was made only once no message was left.
        ticks, began = [], time.monotonic()

        def on(conn, msg):
            time.sleep(0.005)
            late = time.monotonic() - began > 3
            self.server.q.put((None, "stop") if late or len(ticks) >= 5 else (conn, msg))

        self.server._on, self.server._tick = on, lambda: ticks.append(1)
        self.server.q.put(("a client", {"t": "watch", "once": True}))
        self.server.serve()
        self.assertGreaterEqual(len(ticks), 5)

    def test_a_log_that_cannot_be_written_ends_nothing_and_says_what_it_lost(self):
        # The review of 0.17.2, SE3: with the log's disk full, the next line said ended
        # Warden and every job.
        real = self.log.f

        class Full:
            def write(self, text):
                raise OSError(28, "No space left on device")

            def flush(self):
                raise OSError(28, "No space left on device")

        self.log.f = Full()
        stops = []

        def tick():
            self.log.say("a line said while the disk is full")
            self.log.say("and another")
            stops.append(1)
            if len(stops) == 3:
                self.log.f = real
                self.server.stop()

        self.server._tick = tick
        self.assertEqual(serve_logged(self.server, self.log), 0)
        self.log.say("the disk has room again")
        text = self.text()
        self.assertIn("warden: 6 line(s) of this log were lost, the last at ", text)
        self.assertIn("No space left on device", text)
        self.assertIn("the disk has room again", text)
        self.assertNotIn("CRASHED", text)

    def test_an_exception_in_a_thread_is_logged_and_ends_warden(self):
        died = []

        def die(code):
            died.append(code)
            self.server.stop()

        def on(conn, msg):
            def fail():
                raise KeyError("a fault in a thread")

            t = threading.Thread(target=fail, name="reader-of-the-test")
            t.start()
            t.join()

        self.server._on = on
        self.server.q.put((None, {"t": "anything"}))
        self.assertEqual(serve_logged(self.server, self.log, die=die), 0)
        self.assertEqual(died, [1])
        text = self.text()
        self.assertIn("CRASHED in the thread reader-of-the-test: KeyError", text)
        self.assertIn("Traceback (most recent call last)", text)

    def test_the_log_has_what_warden_says_with_the_date(self):
        self.log.say("warden: a line")
        self.assertRegex(self.text(), r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d warden: a line\n")

    def test_a_started_warden_writes_its_log_and_names_it(self):
        self.server.stop()
        pipe = self.pipe + "-own"
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE))
        root = os.path.join(self.dir, "own")
        p = subprocess.Popen(
            [sys.executable, "-m", "warden", "--pipe", pipe, "--temp", root],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            from warden.server import ask_state

            state = None
            for _ in range(50):
                state = ask_state(pipe, 2.0)
                if state:
                    break
                time.sleep(0.2)
            self.assertTrue(state)
            self.assertEqual(state["pid"], p.pid)
            self.assertEqual(os.path.normcase(state["log"]), os.path.normcase(root + ".log"))
            stop = subprocess.run(
                [sys.executable, "-m", "warden", "--pipe", pipe, "--stop"],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(stop.returncode, 0, stop.stdout + stop.stderr)
            self.assertIn("has stopped", stop.stdout)
            self.assertEqual(p.wait(10), 0)  # it stopped by itself, with no job left
        finally:
            if p.poll() is None:
                p.kill()
            p.stdout.close()
        with open(root + ".log", encoding="utf-8") as f:
            text = f.read()
        self.assertIn("listening on", text)
        self.assertIn("has no job left and stops, as asked by --stop", text)

    def test_abort_ends_a_warden_at_once(self):
        self.server.stop()
        pipe = self.pipe + "-abort"
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE))
        root = os.path.join(self.dir, "abort")
        p = subprocess.Popen(
            [sys.executable, "-m", "warden", "--pipe", pipe, "--temp", root],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            from warden.server import ask_state

            for _ in range(50):
                if ask_state(pipe, 2.0):
                    break
                time.sleep(0.2)
            done = subprocess.run(
                [sys.executable, "-m", "warden", "--pipe", pipe, "--abort"],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual(p.wait(10), 3)
        finally:
            if p.poll() is None:
                p.kill()
            p.stdout.close()
        with open(root + ".log", encoding="utf-8") as f:
            self.assertIn("was ended by --abort", f.read())


class Units(WardenCase):
    """Warden's picture of what a job has to run, from what its Drover names to it
    (topics/monitor-api.md section 6): `processes` in `hello`, `units`, `drop`, and the CPU
    time in `done`."""

    def watch(self, name, processes, until, **header):
        """Run a job, and return the state in which `until(job)` first held, with the job's
        result. The job is over when this returns."""
        got = [None]

        def go():
            got[0] = self.job(name, processes, **header)

        t = threading.Thread(target=go)
        t.start()
        seen, deadline = None, time.time() + 20
        while time.time() < deadline and t.is_alive():
            state = self.state()
            if state["jobs"] and until(state["jobs"][0]):
                seen = state
                break
            time.sleep(0.02)
        t.join(60)
        return seen, got[0]

    def test_the_units_that_wait_are_known_by_name(self):
        seen, (code, rec, said) = self.watch(
            "q",
            [self.stamp("a%d" % i, 1.0) for i in range(6)]
            + [self.stamp("then", 0.1, after=["a0"])],
            lambda j: j["lanes"] == 3 and j["units"] and len(j["units"]["offered"]) == 3,
        )
        self.assertEqual(code, 0, said)
        self.assertIsNotNone(seen, "the job was never seen with three units running")
        job = seen["jobs"][0]
        u = job["units"]
        self.assertEqual((u["listed"], u["final"], u["unlisted"], u["dropped"]), (7, True, [], 0))
        self.assertEqual(len(job["running"]), 3)
        self.assertEqual(sorted(job["running"] + u["offered"]), ["a%d" % i for i in range(6)])
        self.assertEqual(u["held"], ["then"])
        self.assertEqual((job["done"], job["total"]), (0, 7))
        from drover.link import status_text

        self.assertIn("      7 unit(s) listed: 4 wait (3 on offer, 1 held back)", status_text(seen))

    def test_a_unit_that_will_not_run_is_said_and_does_not_wait(self):
        py = [sys.executable, "-c"]
        seen, (code, rec, said) = self.watch(
            "d",
            [
                self.stamp("first", 0.1),
                {
                    "name": "bad",
                    "run": py + ["import sys; sys.exit(3)"],
                    "plain": True,
                    "after": ["first"],
                },
                self.stamp("never", 0.1, after=["bad"]),
                self.stamp("hold", 1.5, after=[{"name": "bad", "ended": True}]),
            ],
            lambda j: j["running"] == ["hold"] and j["units"]["dropped"],
        )
        self.assertEqual(code, 1, said)
        self.assertIsNotNone(seen, "`never` was not said to be dropped while `hold` ran")
        u = seen["jobs"][0]["units"]
        self.assertEqual(
            (u["listed"], u["done"], u["dropped"], u["offered"], u["held"]), (4, 2, 1, [], [])
        )

    def test_a_process_that_has_not_listed_leaves_the_total_open(self):
        fx = [sys.executable, os.path.join(HERE, "fixtures", "runfx.py")]
        seen, (code, rec, said) = self.watch(
            "l",
            [self.stamp("gate", 1.0), {"name": "p", "run": fx + ["locks"], "after": ["gate"]}],
            lambda j: j["running"] == ["gate"],
            resources=[{"name": "one"}],
        )
        self.assertEqual((code, rec["counts"]["pass"]), (0, 6), said)
        job = seen["jobs"][0]
        self.assertEqual(
            (job["units"]["unlisted"], job["units"]["final"], job["total"], job["units"]["listed"]),
            (["p"], False, None, 1),
        )
        # Once it has listed, its units are there, and the total with them.
        self.assertIn(("units", "p", 5), self.told)

    def test_a_unit_s_cpu_time_reaches_warden(self):
        burn = "import time\nt = time.process_time()\nwhile time.process_time() - t < 0.5: pass\n"
        seen, (code, rec, said) = self.watch(
            "c",
            [
                {"name": "burn", "plain": True, "run": [sys.executable, "-c", burn]},
                self.stamp("hold", 1.0, after=["burn"]),
            ],
            lambda j: j["running"] == ["hold"],
        )
        self.assertEqual(code, 0, said)
        self.assertGreaterEqual(seen["jobs"][0]["cpu"], 0.4)

    def test_the_cpu_time_of_a_unit_that_runs_reaches_warden(self):
        # The owner, 2026-12-30: a job of one long unit had none until the unit ended.
        import drover.run

        burn = "import time\nt = time.time()\nwhile time.time() - t < 3: pass\n"
        with mock.patch.object(drover.run, "PING_EVERY", 0.2):
            seen, (code, rec, said) = self.watch(
                "c",
                [{"name": "burn", "plain": True, "run": [sys.executable, "-c", burn]}],
                lambda j: j["running"] == ["burn"] and (j["cpu"] or 0) > 0.1,
            )
        self.assertEqual(code, 0, said)
        self.assertEqual(seen["jobs"][0]["done"], 0)

    def test_a_drover_that_names_no_units_is_shown_as_before(self):
        hello = self.server._hello

        def older(conn, msg):
            hello(conn, {k: v for k, v in msg.items() if k != "processes"})

        self.server._hello = older
        seen, (code, rec, said) = self.watch(
            "n", [self.stamp("y%d" % i, 0.6) for i in range(4)], lambda j: j["lanes"] == 3
        )
        self.assertEqual(code, 0, said)
        job = seen["jobs"][0]
        self.assertEqual((job["units"], job["total"], job["offered"]), (None, None, 1))
        from drover.link import status_text

        self.assertNotIn("listed", "\n".join(status_text(seen)))

    def setUp(self):
        super().setUp()
        self.told = []  # what the jobs named: ("units", process, count) or a drop
        on = self.server._on

        def note(conn, msg):
            t = msg.get("t") if isinstance(msg, dict) else None  # not all is a job's word
            if t == "units":
                self.told.append(("units", msg.get("process"), len(msg.get("units") or [])))
            elif t == "drop":
                self.told.append(("drop", msg.get("units") or msg.get("processes")))
            on(conn, msg)

        self.server._on = note


def watched(case, until, *threads, within=20.0):
    """Start the threads, look at Warden's state until they have ended, and return every
    state seen; `until`, if given, ends the looking early at the first state it holds for."""
    for t in threads:
        t.start()
    seen, deadline = [], time.time() + within
    while time.time() < deadline and any(t.is_alive() for t in threads):
        seen.append(case.state())
        if until and until(seen[-1]):
            break
        time.sleep(0.02)
    for t in threads:
        t.join(60)
    return seen


def lanes_of(state):
    """{(job's name, unit or token's build): [lane numbers]} of everything running, as lists
    of one entry for each grant."""
    out = {}
    for j in state["jobs"]:
        for g in j["grants"]:
            out.setdefault((j["name"], g.get("unit") or "token:" + g["token"]), []).append(
                tuple(g["rows"])
            )
    return out


class Rows(WardenCase):
    """Warden numbers the lanes, for drawing (topics/monitor-api.md section 5): what runs has
    its numbers from its `go` to its end, the lowest that were free."""

    def test_a_unit_keeps_its_lane_and_the_next_takes_the_one_that_came_free(self):
        out = {}

        def go():
            out["x"] = self.job(
                "x",
                [
                    self.stamp("x0", 0.4),
                    self.stamp("x1", 2.0),
                    self.stamp("x2", 2.0),
                    self.stamp("x3", 0.8),
                ],
            )

        seen = watched(self, None, threading.Thread(target=go))
        self.assertEqual(out["x"][0], 0, out["x"][2])
        had = {}
        for state in seen:
            now = lanes_of(state)
            numbers = [r for rows in now.values() for one in rows for r in one]
            self.assertEqual(len(numbers), len(set(numbers)), state)  # no lane twice
            self.assertTrue(all(1 <= r <= 3 for r in numbers), state)
            for name, rows in now.items():
                had.setdefault(name, set()).update(rows)
        self.assertEqual(sorted(n for _, n in had), ["x0", "x1", "x2", "x3"], had)
        # Each had one lane for its whole run; the three that began together had 1, 2 and 3.
        self.assertTrue(all(len(rows) == 1 for rows in had.values()), had)
        first = sorted(r for n in ("x0", "x1", "x2") for one in had["t:x", n] for r in one)
        self.assertEqual(first, [1, 2, 3])
        self.assertEqual(had["t:x", "x3"], had["t:x", "x0"])

    def test_a_wide_unit_has_a_lane_for_each_of_its_width(self):
        out = {}

        def go():
            out["w"] = self.job(
                "w", [self.stamp("wide", 1.0, defaults={"w": 2}), self.stamp("one", 1.0)]
            )

        seen = watched(self, lambda s: len(lanes_of(s)) == 2, threading.Thread(target=go))
        self.assertEqual(out["w"][0], 0, out["w"][2])
        now = lanes_of(seen[-1])
        wide, one = now["t:w", "wide"][0], now["t:w", "one"][0]
        self.assertEqual((len(wide), len(one), sorted(wide + one)), (2, 1, [1, 2, 3]))
        from drover.link import status_text

        self.assertIn("      running wide  (lanes %d-%d)" % wide, status_text(seen[-1]))


class WidthRows(WardenCase):
    budget = 4

    def test_the_units_of_a_job_with_a_width_are_numbered_as_any(self):
        four = (self.times, "", 4)
        out = {}

        def run(name, n, **kw):
            out[name] = self.job(
                name, [self.unit("%s%d" % (name, i), 0.5, wait=four) for i in range(n)], **kw
            )

        seen = watched(
            self,
            lambda s: len(lanes_of(s)) == 4,
            threading.Thread(target=run, args=("f", 1), kwargs={"width": 3}),
            threading.Thread(target=run, args=("a", 3)),
        )
        self.assertEqual((out["f"][0], out["a"][0]), (0, 0), out["f"][2] + out["a"][2])
        state = seen[-1]
        self.assertEqual(
            sorted(r for rows in lanes_of(state).values() for one in rows for r in one),
            [1, 2, 3, 4],
        )
        jobs = {j["name"]: j for j in state["jobs"]}
        self.assertEqual((jobs["t:f"]["width"], jobs["t:a"]["width"]), (3, None))
        # What a monitor of before reads of a block says that there is none.
        f = jobs["t:f"]
        self.assertEqual((f["block"], f["has_block"], f["block_rows"]), (None, False, []))
        from drover.monitor import history

        recs = history(self.pipe)["units"]
        self.assertEqual(sorted(r["unit"] for r in recs), ["a0", "a1", "a2", "f0"])
        self.assertFalse([r for r in recs if r.get("block") or r.get("inside")])


class Differences(unittest.TestCase):
    """The pieces of the open watch that need no Warden (`warden/watch.py`, and the monitor's
    `apply` in `drover/monitor.py`)."""

    def test_the_moves_of_the_names_held_back_turn_one_list_into_the_other(self):
        import random

        from drover.monitor import _held
        from warden.watch import moves

        rng = random.Random(7)
        names = ["u%d" % i for i in range(40)]
        for _ in range(200):
            old = [n for n in names if rng.random() < 0.5]
            new = [n for n in names if rng.random() < 0.5]
            out, runs = moves(old, new)
            units = {"held": list(old)}
            _held(units, {"out": out, "in": runs})
            self.assertEqual(units["held"], new, (old, out, runs))
        self.assertEqual(
            moves(["a", "b"], ["a", "b", "c", "d"]), ([], [{"before": None, "units": ["c", "d"]}])
        )
        # Names in another order are not said as moves.
        self.assertIsNone(moves(["a", "b"], ["b", "a"]))

    def test_a_clock_that_ended_and_began_again_between_two_looks_is_said(self):
        # A clock was said only when it appeared or went: a service released, taken and
        # released between two looks kept counting down from its old moment in the monitor
        # (the review of 0.17.2, LO-8).
        from warden.watch import diff

        def state(at, ends_in, ran, silent):
            return {
                "at": at,
                "jobs": [{"id": "J-1", "silent": silent}],
                "services": [{"key": "m|s", "name": "s", "ends_in": ends_in, "for": ran}],
            }

        old = state(100.0, 30.0, 5.0, 40.0)
        # A quarter of a second later, counted: nothing to say.
        self.assertEqual(diff(old, state(100.25, 29.8, 5.2, 40.2), {}), [])
        # Run down to 0 and stopped there: counted too.
        self.assertEqual(diff(state(100.0, 0.2, 5.0, 40.0), state(100.5, 0.0, 5.5, 40.5), {}), [])
        # Begun again: the service's hold-on time and the job's silence.
        events = diff(old, state(100.25, 60.0, 5.2, 0.1), {})
        self.assertEqual(
            events,
            [
                {"e": "service", "key": "m|s", "ends_in": 60.0},
                {"e": "job", "job": "J-1", "silent": 0.1},
            ],
        )
        # A service started anew under its old key: its `for` begins again.
        events = diff(old, state(100.25, 29.8, 0.1, 40.2), {})
        self.assertEqual(events, [{"e": "service", "key": "m|s", "for": 0.1}])

    def test_a_batch_says_a_level_once_and_keeps_every_grant(self):
        from warden.watch import squeeze

        events = [
            {"e": "lanes", "used": 1, "at": 1.0},
            {"e": "token", "job": "J-1", "k": 9, "build": "b", "on": True, "rows": [3]},
            {"e": "go", "job": "J-1", "k": 1, "unit": "a", "rows": [1]},
            {"e": "job", "job": "J-1", "lanes": 1},
            {"e": "lanes", "used": 2, "peak": 2, "at": 2.0},
            {"e": "done", "job": "J-1", "k": 1, "unit": "a", "result": "pass"},
            {"e": "token", "job": "J-1", "k": 9, "build": "b", "on": False},
            {"e": "job", "job": "J-1", "lanes": 0, "builds": {}},
            {"e": "job", "job": "J-2", "lanes": 1},
        ]
        kept = list(events)
        self.assertEqual(
            squeeze(events),
            [
                {"e": "go", "job": "J-1", "k": 1, "unit": "a", "rows": [1]},
                {"e": "lanes", "used": 2, "peak": 2, "at": 2.0},
                {"e": "done", "job": "J-1", "k": 1, "unit": "a", "result": "pass"},
                {"e": "job", "job": "J-1", "lanes": 0, "builds": {}},
                {"e": "job", "job": "J-2", "lanes": 1},
            ],
        )
        self.assertEqual(events, kept)

    def test_a_new_job_s_grants_are_as_old_as_the_event_says(self):
        from drover.monitor import aged, apply

        # The job and its first grant come in one event, a minute after the state.
        state = {"at": 100.0, "jobs": [], "services": []}
        apply(
            state,
            {
                "e": "job",
                "job": "J-1",
                "id": "J-1",
                "for": 0.25,
                "at": 160.0,
                "grants": [{"k": 1, "unit": "a", "rows": [1], "for": 0.125}],
            },
        )
        job = aged(state, 61.0)["jobs"][0]
        self.assertAlmostEqual(job["for"], 1.25)
        self.assertAlmostEqual(job["grants"][0]["for"], 1.125)

    def test_warden_s_time_is_never_ahead_of_the_clock(self):
        import warden.past as server

        for _ in range(2000):
            at = server.clock()
            self.assertLessEqual(at, time.time())
            self.assertAlmostEqual(at * 1000.0, round(at * 1000.0), places=3)
        # Half a millisecond short of the next one is still this one.
        real, server.time = (
            server.time,
            type("T", (), {"time": staticmethod(lambda: 1765303200.1236)}),
        )
        try:
            self.assertEqual(server.clock(), 1765303200.123)
        finally:
            server.time = real

    def test_a_monitor_ignores_what_it_does_not_know(self):
        from drover.monitor import apply

        state = {"at": 10.0, "jobs": [], "services": [], "used": 0}
        apply(state, {"e": "go", "job": "J-9", "k": 1, "unit": "x", "rows": [1], "at": 11.0})
        apply(state, {"e": "something-new", "job": "J-9", "at": 11.0})
        apply(state, {"e": "job", "job": "J-9", "lanes": 2, "at": 11.0})
        self.assertEqual(state, {"at": 10.0, "jobs": [], "services": [], "used": 0})


def plain(state):
    """A state without what moves by the clock alone, to compare two of them."""
    state = json.loads(json.dumps(state))
    for k in ("t", "at", "seq", "every"):
        state.pop(k, None)
    for entry in (
        state["jobs"] + state["services"] + [g for j in state["jobs"] for g in j["grants"]]
    ):
        for k in ("for", "ends_in", "silent", "not_reading"):
            entry.pop(k, None)
    return state


class Door(WardenCase):
    """What comes in is checked before anything of it is stored (the review of 0.17.2, SE1 and
    SE2): a message that cannot be read, or says what Warden cannot use, ends its own
    connection, and Warden goes on for every other job."""

    def raw(self):
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        return link.conn

    def answer(self, conn, within=5.0):
        try:
            while conn.poll(within):
                msg = json.loads(conn.recv_bytes().decode("utf-8"))
                if msg.get("t") not in ("budget", "level", "lacks", "waiting"):
                    return msg
        except (EOFError, OSError):
            pass  # Warden closed it
        return None

    def hello(self, conn, **more):
        from warden import PROTOCOL

        conn.send_bytes(
            json.dumps(
                dict(
                    {
                        "t": "hello",
                        "v": PROTOCOL,
                        "job": {"project": "t", "job": "raw"},
                        "processes": [{"name": "p", "plain": True, "after": []}],
                    },
                    **more,
                )
            ).encode()
        )
        return self.answer(conn)

    def closed(self, conn, within=5.0):
        """True if Warden has closed the connection."""
        deadline = time.time() + within
        while time.time() < deadline:
            try:
                if conn.poll(0.1):
                    conn.recv_bytes()
            except (EOFError, OSError):
                return True
        return False

    def goes_on(self):
        """Warden's loop is alive, and runs a job as before."""
        time.sleep(0.6)  # some ticks
        self.assertTrue(self.thread.is_alive(), "Warden's loop has ended")
        code, rec, said = self.job("after", [self.stamp("n0", 0.1)])
        self.assertEqual(code, 0, said)

    def watcher(self):
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        link.send({"t": "watch", "v": "0.12", "every": 0.1})
        return link

    def test_an_expect_of_infinity_ends_its_own_connection_and_no_other(self):
        self.faults = True  # it provokes one
        self.watcher()
        conn = self.raw()
        self.assertEqual(self.hello(conn)["t"], "welcome")
        inf = float("inf")
        conn.send_bytes(
            json.dumps(
                {"t": "units", "process": "p", "units": [{"unit": "u", "expect": inf}]}
            ).encode()
        )
        conn.send_bytes(
            json.dumps(
                {"t": "offer", "units": [{"k": 1, "unit": "u", "w": 1, "expect": inf}]}
            ).encode()
        )
        self.assertTrue(self.closed(conn))
        self.assertIn("is refused: it is not JSON that Warden reads: Infinity", "\n".join(self.log))
        self.goes_on()

    def test_a_number_offered_again_is_refused_and_the_first_grant_kept(self):
        """The review of 0.17.2, DI-13: a `k` offered again overwrote the first grant, and what
        it held stayed held."""
        conn = self.raw()
        self.assertEqual(self.hello(conn)["t"], "welcome")
        offer = json.dumps({"t": "offer", "units": [{"k": 1, "unit": "u", "w": 1}]}).encode()
        conn.send_bytes(offer)
        self.assertEqual(self.answer(conn)["t"], "go")
        conn.send_bytes(offer)
        got = self.answer(conn)
        self.assertEqual((got["t"], got["k"]), ("no", 1))
        self.assertIn("on offer or granted already", got["why"])
        self.assertEqual(self.state()["used"], 1)
        conn.send_bytes(json.dumps({"t": "done", "k": 1, "result": "pass"}).encode())
        time.sleep(0.5)
        self.assertEqual(self.state()["used"], 0)

    def test_a_build_is_held_sated_by_drovers_word_and_wants_again_by_it(self):
        # Drover tells Warden when a build holds lanes it does not use, and when it uses more
        # again; Warden's `welcome` says that it takes the word (topics/build-wants.md; DI-11).
        conn = self.raw()
        welcome = self.hello(conn)
        self.assertEqual((welcome["t"], welcome.get("sated")), ("welcome", True))
        conn.send_bytes(
            json.dumps({"t": "offer", "units": [{"k": 1, "unit": "b", "w": 1}]}).encode()
        )
        self.assertEqual(self.answer(conn)["t"], "go")
        conn.send_bytes(json.dumps({"t": "offer", "units": [{"k": 2, "token": "b"}]}).encode())
        self.assertEqual(self.answer(conn)["t"], "go")
        jid = welcome["id"]

        def sated(want):
            deadline = time.time() + 5
            while True:
                j = self.server.d.jobs.get(jid)
                got = dict(j.sated) if j else None
                if got == want or time.time() > deadline:
                    return got
                time.sleep(0.05)

        conn.send_bytes(json.dumps({"t": "sated", "token": "b", "uses": 0}).encode())
        self.assertEqual(sated({"b": 0}), {"b": 0})
        conn.send_bytes(json.dumps({"t": "sated", "token": "b", "uses": None}).encode())
        self.assertEqual(sated({}), {})

    def test_a_sated_build_with_a_count_that_is_no_whole_number_is_refused(self):
        self.faults = True  # it provokes one
        conn = self.raw()
        self.assertEqual(self.hello(conn)["t"], "welcome")
        conn.send_bytes(json.dumps({"t": "sated", "token": "b", "uses": -1}).encode())
        self.assertTrue(self.closed(conn))
        self.assertIn(
            "FAULT: `sated` from J-1 (t:raw) is refused: `uses` is a whole number",
            "\n".join(self.log),
        )
        self.goes_on()

    def test_a_weight_that_is_not_a_whole_number_is_refused(self):
        self.faults = True  # it provokes one
        self.watcher()
        conn = self.raw()
        self.assertEqual(self.hello(conn)["t"], "welcome")
        conn.send_bytes(
            json.dumps({"t": "offer", "units": [{"k": 1, "unit": "u", "w": 1.5}]}).encode()
        )
        self.assertTrue(self.closed(conn))
        self.assertIn(
            "FAULT: `offer` from J-1 (t:raw) is refused: units[0]'s `w` is a whole number of lanes",
            "\n".join(self.log),
        )
        self.goes_on()

    def test_a_done_with_a_wall_time_too_large_for_a_float_is_refused(self):
        self.faults = True  # it provokes one
        conn = self.raw()
        self.assertEqual(self.hello(conn)["t"], "welcome")
        conn.send_bytes(
            json.dumps({"t": "offer", "units": [{"k": 1, "unit": "u", "w": 1}]}).encode()
        )
        self.assertEqual(self.answer(conn)["t"], "go")
        conn.send_bytes(b'{"t": "done", "k": 1, "result": "pass", "wall": 1e400}')
        self.assertTrue(self.closed(conn))
        self.assertIn("too large a number", "\n".join(self.log))
        self.assertEqual(self.server.times.walls, {})
        self.goes_on()

    def test_a_message_nested_deeper_than_the_parser_goes_is_refused(self):
        self.faults = True  # it provokes one
        conn = self.raw()
        conn.send_bytes(b"[" * 200000)
        self.assertTrue(self.closed(conn))
        self.assertIn(
            "FAULT: a message from a connection with no job is refused", "\n".join(self.log)
        )
        self.goes_on()

    def test_a_service_whose_environment_cannot_be_given_is_refused_at_hello(self):
        conn = self.raw()
        said = self.hello(
            conn,
            services=[{"name": "s", "run": [sys.executable, "-c", "pass"], "env": {"A=B": "1"}}],
        )
        self.assertEqual(said["t"], "no", said)
        self.assertIn("not declared as Warden reads it", said["why"])
        self.goes_on()

    def test_a_builds_first_tokens_that_end_with_its_unit_are_said_to_the_monitors(self):
        # The review of 0.17.2, PL-5: the tokens granted with a build's unit end with it in
        # dispatch, and no monitor was told; Lookout drew their lanes until the job ended.
        from drover.monitor import apply

        link = self.watcher()
        self.assertTrue(link.conn.poll(5))
        state = json.loads(link.conn.recv_bytes().decode("utf-8"))
        conn = self.raw()
        self.assertEqual(self.hello(conn)["t"], "welcome")
        conn.send_bytes(
            json.dumps(
                {
                    "t": "offer",
                    "units": [
                        {"k": 1, "unit": "build", "w": 1},
                        {"k": 2, "token": "build", "with": 1},
                        {"k": 3, "token": "build", "with": 1},
                    ],
                }
            ).encode()
        )
        go = self.answer(conn)
        self.assertEqual((go["t"], go["k"], go.get("tokens")), ("go", 1, [2, 3]))
        conn.send_bytes(json.dumps({"t": "void", "k": 1}).encode())
        deadline = time.time() + 2.0
        while time.time() < deadline:
            if link.conn.poll(0.2):
                msg = json.loads(link.conn.recv_bytes().decode("utf-8"))
                for ev in msg.get("events") or []:
                    apply(state, ev)
        (job,) = [j for j in state["jobs"] if j["id"] == "J-1"]
        self.assertEqual(job.get("grants"), [])
        self.assertEqual(self.server.d.jobs["J-1"].grants, {})

    def test_a_fault_while_a_job_is_admitted_from_the_tick_ends_that_job_alone(self):
        self.faults = True  # it provokes one
        admit, calls = self.server._admit, []

        def faulty(job):
            if job.name == "t:raw" and not job.welcomed:
                calls.append(job.id)
                if len(calls) == 1:
                    return  # as if it waited, so the tick admits it later
                raise OSError(28, "a full disk, put here by the test")
            return admit(job)

        self.server._admit = faulty
        conn = self.raw()
        self.hello(conn)
        self.assertTrue(self.closed(conn))
        text = "\n".join(self.log)
        self.assertIn("FAULT while admitting J-1 (t:raw)", text)
        self.assertIn("a full disk, put here by the test", text)
        self.goes_on()
        self.assertNotIn("J-1", [j["id"] for j in self.state()["jobs"]])


class Shown(WardenCase):
    """A fault in what Warden only shows or records ends no job (the review of 0.17.2, SE4;
    owner, 2026-12-11: "Yes, guard them")."""

    def test_a_fault_in_the_monitors_batches_drops_the_monitors_and_ends_no_job(self):
        self.faults = True  # it provokes one
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        link.send({"t": "watch", "v": "0.12", "every": 0.1})
        self.assertTrue(link.conn.poll(5))
        link.conn.recv_bytes()
        levels = self.server.monitors.levels

        def faulty(*args):
            raise OverflowError("a fault put here by the test")

        self.server.monitors.levels = faulty
        code, rec, said = self.job("a", [self.stamp("a%d" % i, 0.2) for i in range(4)])
        self.assertEqual(code, 0, said)
        self.assertTrue(self.thread.is_alive())
        faults = [x for x in self.log if x.startswith("warden: FAULT in the monitors' batches")]
        self.assertEqual(len(faults), 1, faults)
        self.assertIn("a fault put here by the test", faults[0])
        self.assertEqual(self.server.monitors.watchers, {})
        with self.assertRaises((EOFError, OSError)):
            while True:
                link.conn.recv_bytes()
        # A monitor that asks again starts afresh.
        self.server.monitors.levels = levels
        self.assertEqual(self.state()["jobs"], [])

    def test_a_fault_in_the_expected_times_leaves_them_out_and_ends_no_job(self):
        self.faults = True  # it provokes one

        def faulty(*args):
            raise OverflowError("a fault put here by the test")

        self.server._expected = faulty
        holder = threading.Thread(target=self.job, args=("a", [self.stamp("a0", 2.0)]))
        holder.start()
        deadline = time.time() + 10
        while not self.state()["jobs"] and time.time() < deadline:
            time.sleep(0.1)
        (job,) = self.state()["jobs"]
        self.assertIsNone(job["expected"])
        holder.join(30)
        self.assertTrue(self.thread.is_alive())
        self.assertEqual(sum("FAULT in the expected times. No job ends" in x for x in self.log), 1)


class ChainOrder(WardenCase):
    """The order within a job by chain length (topics/chain-order.md; the owner, 2026-12-13):
    Drover offers the longest chains first, a longer chain takes the place of the shortest
    standing offer in a full window, Warden takes a job's offers longest chain first, and a
    unit's time from Warden's history comes first."""

    budget = 1

    def chained(self, stamp, expects=True):
        def unit(name, secs, after, expect):
            return stamp(
                name, secs, after=after, **({"defaults": {"expect": expect}} if expects else {})
            )

        return (
            [stamp("prep", 0.1), unit("build", 0.3, ["prep"], 0.3)]
            + [unit("s%d" % i, 0.2, ["prep"], 0.2) for i in range(1, 5)]
            + [unit("long", 0.6, ["build"], 2.0)]
        )

    def first_after_build(self, spans):
        ended = spans["build"][1]
        return min((began, name) for name, (began, _) in spans.items() if began >= ended)[1]

    def test_a_long_chain_ready_late_starts_before_short_units_offered_before_it(self):
        code, rec, said = self.job("c", self.chained(self.stamp))
        self.assertEqual(code, 0, said)
        spans = self.spans()
        self.assertEqual(
            self.first_after_build(spans), "long", sorted((v[0], k) for k, v in spans.items())
        )

    def test_warden_s_history_orders_the_next_run(self):
        # No `expect`: the first run knows no time, and so goes in the order listed.
        code, rec, said = self.job("h", self.chained(self.stamp, expects=False))
        self.assertEqual(code, 0, said)
        for name in os.listdir(self.times):
            os.remove(os.path.join(self.times, name))
        # Warden may read the last `done` a moment after the run has ended.
        names = ["prep", "build", "s1", "s2", "s3", "s4", "long"]
        keys = {n: ("t", "h", (), n) for n in names}
        end = time.time() + 10
        while any(self.server.times.of(k) is None for k in keys.values()) and time.time() < end:
            time.sleep(0.02)
        took = {n: self.server.times.of(k) and self.server.times.of(k)[0] for n, k in keys.items()}
        self.assertNotIn(None, took.values(), took)
        # The unit that the first run's times put first once `build` has ended, the longest
        # chain first and then the oldest offer, one lane: `long`, where its 0.6 s are not
        # outrun by a unit of 0.2 s that a full machine starved (`s1` went first,
        # bootstrap/kept/20261227-204121-81248).
        chain = dict(took, build=took["build"] + took["long"])
        ready, due = ["build", "s1", "s2", "s3", "s4"], None
        while due is None:
            pick = max(ready, key=lambda n: (chain[n], -names.index(n)))
            ready.remove(pick)
            if pick == "build":
                ready.append("long")
                due = max(ready, key=lambda n: (chain[n], -names.index(n)))
        code, rec, said = self.job("h", self.chained(self.stamp, expects=False))
        self.assertEqual(code, 0, said)
        spans = self.spans()
        self.assertEqual(
            self.first_after_build(spans), due, (took, sorted((v[0], k) for k, v in spans.items()))
        )


class RowsAlone(unittest.TestCase):
    """The lanes by number (`warden/rows.py`), with no server: what was numbered and what holds
    lanes now give the new numbers."""

    def test_a_grant_keeps_its_numbers_and_a_new_one_takes_the_lowest_free(self):
        from warden.rows import assign

        a, b, c = ("grant", "J-1", 1), ("grant", "J-2", 1), ("grant", "J-3", 1)
        first = assign({}, {a: (1.0, 1, 2), b: (2.0, 2, 1)})
        self.assertEqual(first, {a: [1, 2], b: [3]})
        then = assign(first, {b: (2.0, 2, 1), c: (3.0, 3, 3)})
        self.assertEqual(then, {b: [3], c: [1, 2, 4]})
        self.assertEqual(first, {a: [1, 2], b: [3]})  # what it was given is not changed


class Watching(WardenCase):
    """The open watch (spec/monitor.md): a monitor asks once, and Warden sends what changes,
    in batches. A monitor that applies them has Warden's state."""

    def open(self, every=0.1, v="0.12"):
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        link.send({"t": "watch", "v": v, "every": every})
        return link

    def read(self, link, within=5.0):
        if link.conn.poll(within):
            return json.loads(link.conn.recv_bytes().decode("utf-8"))
        return None

    def test_a_monitor_that_applies_the_batches_has_warden_s_state(self):
        import warden.watch
        from drover.monitor import apply

        # The state is brought up to date at every batch, so that what Warden holds as said
        # when a batch goes is the state the batch leads to, and can be compared with.
        least, warden.watch.LEAST = warden.watch.LEAST, 0.0
        self.addCleanup(setattr, warden.watch, "LEAST", least)
        link = self.open(0.1)
        state = self.read(link)
        self.assertEqual(
            (state["t"], state["seq"], state["every"], state["jobs"]), ("state", 1, 0.1, [])
        )
        said, send = {}, self.server.conns.send

        def note(conn, obj, keep=False):
            if obj.get("t") == "events" and conn in self.server.monitors.watchers:
                said[obj["seq"]] = json.loads(json.dumps(self.server.monitors.said))
            send(conn, obj, keep)

        self.server.conns.send = note
        fx = [sys.executable, os.path.join(HERE, "fixtures", "runfx.py")]
        py = [sys.executable, "-c"]
        jobs = threading.Thread(
            target=self.together,
            args=(
                (
                    "a",
                    [self.stamp("a%d" % i, 0.3) for i in range(5)],
                    {
                        "resources": [{"name": "one", "scope": "machine"}],
                        "needs": [{"name": "one"}],
                    },
                ),
                (
                    "b",
                    [
                        self.stamp("gate", 0.3),
                        {"name": "p", "run": fx + ["locks"], "after": ["gate"]},
                    ],
                    {"resources": [{"name": "one"}]},
                ),
                (
                    "c",
                    [
                        self.stamp("first", 0.1),
                        {
                            "name": "bad",
                            "run": py + ["import sys; sys.exit(3)"],
                            "plain": True,
                            "after": ["first"],
                        },
                        self.stamp("never", 0.1, after=["bad"]),
                    ],
                    {
                        "resources": [{"name": "one", "scope": "machine"}],
                        "needs": [{"name": "one"}],
                    },
                ),
            ),
        )
        jobs.start()
        kinds, batches, seq = set(), 0, state["seq"]
        deadline = time.time() + 60
        while time.time() < deadline and (jobs.is_alive() or state["jobs"]):
            msg = self.read(link, 1.0)
            if msg is None:
                continue
            self.assertEqual((msg["t"], msg["seq"]), ("events", seq + 1))
            seq = msg["seq"]
            for ev in msg["events"]:
                kinds.add(ev["e"])
                self.assertIsInstance(ev["at"], float, ev)
                apply(state, ev)
            batches += 1
            self.assertEqual(
                plain(state), plain(said[seq]), "after batch %d: %r" % (seq, msg["events"])
            )
        jobs.join(60)
        self.assertEqual(state["jobs"], [])
        self.assertGreater(batches, 8)
        self.assertLessEqual({"job", "go", "done", "queue", "wait", "lanes"}, kinds)
        self.assertEqual(plain(state), plain(self.state()))

    def test_a_version_that_warden_does_not_speak_is_refused_with_those_it_does(self):
        link = self.open(v="9.9")
        no = self.read(link)
        self.assertEqual(
            (no["t"], no["speaks"]),
            ("no", ["0.12", "0.13", "0.14", "0.15", "0.16", "0.17", "0.20", "0.21", "0.22"]),
        )
        self.assertIn("not 9.9", no["why"])
        self.assertEqual(self.server.monitors.watchers, {})
        # The request without a version is answered once, as it always was.
        link.send({"t": "watch"})
        self.assertNotIn("seq", self.read(link))
        self.assertEqual(self.server.monitors.watchers, {})

    def test_the_interval_a_monitor_asks_for_has_a_least_and_a_most(self):
        for asked, got in ((0.01, 0.1), (5, 5.0), (1e6, 60.0), ("soon", 0.25), (None, 0.25)):
            link = self.open(asked)
            self.assertEqual(self.read(link)["every"], got, asked)
            link.close()

    def test_a_monitor_that_does_not_read_gets_one_fresh_state_in_place_of_its_batches(self):
        from drover.monitor import apply

        link = self.open(0.1)
        first = self.read(link)
        # It reads nothing while a job runs. Answers to its own pings fill the pipe, so the
        # batches stand unwritten, and Warden puts one state in their place.
        for _i in range(96):
            link.send({"t": "ping", "key": "x" * 8192})
        code, rec, said = self.job("m", [self.stamp("m%02d" % i, 0.05) for i in range(24)])
        self.assertEqual(code, 0, said)
        time.sleep(0.5)
        state, states = first, 0
        while True:
            msg = self.read(link, 1.0)
            if msg is None:
                break
            if msg["t"] == "state":
                state, states = msg, states + 1
            elif msg["t"] == "events":
                for ev in msg["events"]:
                    apply(state, ev)
        self.assertGreaterEqual(states, 1, "no fresh state was sent")
        # Batches were dropped only before a state, which makes them good.
        self.assertEqual(plain(state), plain(self.state()))
        self.assertEqual(state["jobs"], [])
        self.assertEqual(len(self.server.monitors.watchers), 1)

    def test_a_warden_that_stops_tells_its_monitors_and_does_not_wait_for_them(self):
        from warden.server import ask

        link = self.open(0.1)
        self.assertFalse(self.read(link)["draining"])
        self.assertEqual(ask(self.pipe, {"t": "drain"})["jobs"], 0)
        events = []
        try:
            while True:
                msg = self.read(link, 5.0)
                if msg is None:
                    break
                events += msg["events"]
        except (EOFError, OSError):
            pass  # Warden has gone, and its pipe with it
        self.assertTrue(any(ev["e"] == "warden" and ev.get("draining") for ev in events), events)
        self.assertEqual(events[-1]["e"], "warden")
        self.assertTrue(events[-1]["exiting"])
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive(), "Warden waited for its monitor")
        with self.assertRaises((EOFError, OSError)):
            link.conn.recv_bytes()

    def test_the_monitor_keeps_the_state_by_the_batches(self):
        from drover.monitor import Monitor

        mon = Monitor(self.pipe, every=0.1)
        self.addCleanup(mon.close)
        self.assertTrue(mon.step(5.0))
        self.assertTrue(mon.live)
        seen = []
        t = threading.Thread(
            target=lambda: self.job("k", [self.stamp("k%d" % i, 0.4) for i in range(5)])
        )
        t.start()
        deadline = time.time() + 30
        while time.time() < deadline and (t.is_alive() or mon.state["jobs"]):
            if mon.step(0.5):
                seen.append(mon.picture())
        t.join(30)
        self.assertTrue(mon.live)
        # Five on a quiet machine, and fewer where two changes fall into one batch, as load has
        # them do (the first check of release 0.40.0 saw four): what was seen is held below.
        self.assertGreater(mon.batches, 1)
        full = [s for s in seen if s["jobs"] and len(s["jobs"][0]["grants"]) == 3]
        self.assertTrue(full, "the job was never seen with three units running")
        job = full[-1]["jobs"][0]
        self.assertEqual(sorted(r for g in job["grants"] for r in g["rows"]), [1, 2, 3])
        self.assertEqual(len(job["running"]), 3)
        self.assertTrue(all(g["for"] >= 0.0 for g in job["grants"]))
        from drover.link import status_text

        self.assertIn("running k", "\n".join(status_text(full[-1])))
        self.assertEqual(plain(mon.state), plain(self.state()))

    def test_the_monitor_says_why_a_warden_that_refuses_its_version_opens_no_watch(self):
        from drover.monitor import Monitor

        mon = Monitor(self.pipe, every=0.1, version="9.9", knows=("9.9",))
        self.addCleanup(mon.close)
        deadline = time.time() + 5
        while mon.refused is None and time.time() < deadline:
            mon.step(0.5)
        self.assertEqual((mon.live, mon.state), (False, None))
        self.assertIn("not 9.9", mon.refused)

    def test_the_monitor_asks_in_an_older_version_that_warden_speaks(self):
        import warden.watch
        from drover.monitor import Monitor

        # A Warden of release 0.12.0 speaks version 0.12 only, and this monitor asks for 0.22.
        speaks, warden.watch.SPEAKS = warden.watch.SPEAKS, ("0.12",)
        self.addCleanup(setattr, warden.watch, "SPEAKS", speaks)
        mon = Monitor(self.pipe, every=0.1)
        self.addCleanup(mon.close)
        self.assertEqual(mon.asks, "0.22")
        deadline = time.time() + 5
        while mon.state is None and time.time() < deadline:
            mon.step(0.5)
        self.assertEqual((mon.live, mon.asks, mon.refused), (True, "0.12", None))
        self.assertEqual(len(self.server.monitors.watchers), 1)


class Records(unittest.TestCase):
    """The record of what ran (`warden/past.py`), with no Warden."""

    def past(self, **more):
        from warden.past import Past

        p = Past(100.0, **more)
        p.level(100.0, 4)
        return p

    def unit(self, k, w=1, **more):
        return dict(
            {
                "job": "J-1",
                "name": "t:a",
                "k": k,
                "unit": "u%d" % k,
                "w": w,
                "rows": list(range(1, w + 1)),
            },
            **more,
        )

    def test_the_lanes_in_steps_are_the_mean_of_what_held_them(self):
        p = self.past()
        p.begin(("grant", "J-1", 1), 100.0, self.unit(1, 2))
        p.end(("grant", "J-1", 1), 105.0, end="done", result="pass")
        p.begin(("grant", "J-1", 2), 107.0, self.unit(2))
        p.begin(("service", "s|1"), 102.5, {"service": "cache", "key": "s|1", "w": 4, "rows": []})
        p.level(105.0, 6)
        got = p.lanes(100.0, 110.0, 5, 110.0)
        self.assertEqual(got["step"], 5.0)
        self.assertEqual(
            got["jobs"], [{"job": "J-1", "name": "t:a", "first": 0, "lanes": [2.0, 0.6]}]
        )
        self.assertEqual(
            got["services"], [{"key": "s|1", "name": "cache", "first": 0, "lanes": [2.0, 4.0]}]
        )
        self.assertEqual((got["steps"], got["budget"]), (2, [4, 6]))
        # Only the steps from a job's first to its last are said.
        late = p.lanes(90.0, 120.0, 5, 110.0)
        self.assertEqual(
            (late["steps"], late["jobs"][0]["first"], late["jobs"][0]["lanes"]), (6, 2, [2.0, 0.6])
        )
        self.assertEqual(late["budget"], [None, None, 4, 6, 6, 6])
        # A last step that is cut short is a mean over what there is of it.
        self.assertEqual(p.lanes(100.0, 108.0, 5, 110.0)["jobs"][0]["lanes"], [2.0, 0.33])
        # With no step named there are about 120, none under a second; never over 2000.
        self.assertEqual(p.lanes(100.0, 110.0, None, 110.0)["step"], 1.0)
        self.assertEqual(p.lanes(0.0, 4000.0, 0.1, 4000.0)["step"], 2.0)

    def test_a_block_counts_and_what_runs_inside_it_does_not(self):
        p = self.past()
        p.begin(
            ("block", "J-1"),
            100.0,
            {"job": "J-1", "name": "t:a", "block": True, "w": 3, "rows": [1, 2, 3]},
        )
        p.begin(("grant", "J-1", 1), 100.0, self.unit(1, inside=True))
        p.begin(("grant", "J-2", 1), 100.0, dict(self.unit(1), job="J-2", name="t:b"))
        p.gone("J-1", 104.0)
        self.assertEqual(sorted(p.open), [("grant", "J-2", 1)])
        self.assertEqual([r["end"] for r in p.closed], ["gone", "gone"])
        self.assertEqual(
            [(s["job"], s["lanes"]) for s in p.lanes(100.0, 104.0, 4, 110.0)["jobs"]],
            [("J-1", [3.0]), ("J-2", [1.0])],
        )

    def test_what_ended_long_ago_is_let_go_and_the_answer_says_from_when_there_is_something(self):
        p = self.past(keep=10.0, most=3)
        for k in range(1, 7):
            p.begin(("grant", "J-1", k), 100.0 + k, self.unit(k))
            p.end(("grant", "J-1", k), 100.5 + k, end="done")
        p.begin(("grant", "J-1", 9), 101.0, self.unit(9))  # it runs all the while
        p.prune(108.0)
        # The three newest stay; the record is whole from the end of the last that went.
        self.assertEqual(([r["k"] for r in p.closed], p.since), ([4, 5, 6], 103.5))
        self.assertEqual([r["k"] for r in p.units(0.0, 200.0)], [4, 5, 6, 9])
        self.assertEqual([r["k"] for r in p.units(105.2, 105.4)], [5, 9])
        p.prune(116.0)
        self.assertEqual(([r["k"] for r in p.closed], p.since), ([6], 106.0))
        p.prune(200.0)
        self.assertEqual(
            ([r["k"] for r in p.units(0.0, 200.0)], p.since, p.levels),
            ([9], 190.0, [(100.0, 4, None, None, None)]),
        )

    def test_an_answer_about_the_past_is_not_dropped_with_a_monitor_s_batches(self):
        from warden.clock import Clock
        from warden.connections import Kept, Outbox

        class Slow:
            def __init__(self):
                self.gate, self.sent = threading.Event(), []

            def send_bytes(self, data):
                self.gate.wait(10)
                self.sent.append(bytes(data))

        conn = Slow()
        out = Outbox(conn, Clock())
        out.q.put(b"a")
        deadline = time.time() + 5
        while out.since is None and time.time() < deadline:
            time.sleep(0.01)
        for data in (b"b", Kept(b"h"), b"c"):
            out.q.put(data)
        out.clear()
        self.assertEqual(out.waiting(), 1)
        conn.gate.set()
        out.q.put(None)
        out.thread.join(5)
        self.assertEqual(conn.sent, [b"a", b"h"])


class ConnectionFaults(unittest.TestCase):
    """A fault in a thread of one connection ends that connection, and not Warden with every job
    (the review of 0.21.2, WP-7)."""

    class Conn:
        """A connection that gives what is in `reads`, and raises what is an exception there."""

        def __init__(self, reads=(), write=None):
            self.reads, self.write = queue.Queue(), write
            for r in reads:
                self.reads.put(r)
            self.closed, self.sent = False, []

        def recv_bytes(self):
            r = self.reads.get(timeout=30)
            if isinstance(r, BaseException):
                raise r
            return r

        def send_bytes(self, data):
            if self.write is not None:
                raise self.write
            self.sent.append(data)

        def close(self):
            self.closed = True

    class Listener:
        """Gives the connections put into it, and raises what is an exception."""

        def __init__(self):
            self.q = queue.Queue()

        def accept(self):
            c = self.q.get(timeout=30)
            if isinstance(c, BaseException):
                raise c
            return c

        def close(self):
            self.q.put(OSError("closed"))

    def setUp(self):
        import warden.connections as connections

        self.said, self.died, self.posted = [], [], queue.Queue()
        for obj, name, value in (
            (connections, "RETRY", 0.01),
            # What leaves a thread ends Warden (`serve_logged`).
            (threading, "excepthook", lambda args: self.died.append(args.exc_type)),
        ):
            patch = mock.patch.object(obj, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        self.conns = connections.Connections("none", self.posted.put, self.said.append)
        self.listener = self.conns._listener = self.Listener()
        self.conns.accept()
        self.addCleanup(self.conns.stop_listening)

    def take(self, conn):
        """`conn` connects and says `ping`: the pipe is listened on, and its reader reads."""
        conn.reads.put(b'{"t": "ping"}')
        self.listener.q.put(conn)
        self.assertEqual(self.said_next(), (conn, {"t": "ping"}))
        return conn

    def said_next(self):
        try:
            return self.posted.get(timeout=5)
        except queue.Empty:
            self.fail(
                "nothing came to the loop; threads died: %s; said: %s" % (self.died, self.said)
            )

    def goes_on(self):
        """Nothing ended Warden, and the next client is taken, read from and written to."""
        conn = self.take(self.Conn())
        self.conns.send(conn, {"t": "state"})
        deadline = time.time() + 5
        while not conn.sent and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(conn.sent), 1)
        self.assertEqual(self.died, [])
        conn.reads.put(EOFError())
        self.assertEqual(self.said_next(), (conn, None))

    def test_a_fault_in_a_read_ends_that_connection_alone(self):
        for e in (MemoryError("too long"), AssertionError("err"), RuntimeError("no result")):
            with self.subTest(e=e):
                conn = self.take(self.Conn())
                conn.reads.put(e)
                self.assertEqual(self.said_next(), (conn, None))
                self.assertIn("FAULT in reading from a connection", self.said[-1])
                self.goes_on()
        self.assertIn("Traceback (most recent call last)", self.said[0])
        self.assertNotIn("Traceback", self.said[1])

    def test_a_fault_in_a_write_ends_that_connection_alone(self):
        conn = self.take(self.Conn(write=AssertionError("err")))
        self.conns.send(conn, {"t": "go"})
        self.assertEqual(self.said_next(), (conn, None))
        self.assertIn("FAULT in writing to a connection", self.said[-1])
        self.goes_on()

    def test_a_connection_closed_under_its_threads_is_no_fault(self):
        # What the library raises when the loop closes a connection between a thread's look
        # at its handle and its use.
        gone = TypeError("WriteFile() argument 1 must be int, not None")
        conn = self.take(self.Conn(write=gone))
        conn.close()
        self.conns.send(conn, {"t": "go"})
        conn.reads.put(gone)
        self.assertEqual(self.said_next(), (conn, None))
        self.conns.drop(conn)
        self.goes_on()
        self.assertEqual(self.said, [])

    def test_a_connection_with_no_thread_to_be_had_is_closed_and_the_next_taken(self):
        real, left = threading.Thread.start, []

        def start(thread):
            left[0] -= 1
            if left[0] == 0:
                raise RuntimeError("can't start new thread")
            real(thread)

        for n in (1, 2):  # its writer's thread, then its reader's
            with self.subTest(thread=n):
                conn = self.Conn()
                left[:] = [n]
                with mock.patch.object(threading.Thread, "start", start):
                    self.listener.q.put(conn)
                    deadline = time.time() + 5
                    while not conn.closed and time.time() < deadline:
                        time.sleep(0.01)
                self.assertTrue(conn.closed, (self.died, self.said))
                self.assertIn("FAULT in taking a connection", self.said[-1])
                self.assertIsNone(self.conns.waiting(conn))
                self.goes_on()

    def test_a_client_that_sends_without_a_pause_waits_in_its_own_pipe(self):
        # The review of 0.21.2, WC-8: what it sent stood before everyone else's messages.
        conn = self.take(self.Conn([b'{"t": "ping"}'] * 100))
        time.sleep(0.3)
        self.assertLess(self.posted.qsize(), 20)
        self.goes_on_beside(conn)

    def goes_on_beside(self, conn):
        """As the loop handles what `conn` sent, the rest of it is read, and all of it."""
        for _ in range(100):
            self.assertEqual(self.said_next(), (conn, {"t": "ping"}))
            self.conns.handled(conn)
        self.assertEqual(self.posted.qsize(), 0)

    def test_a_client_that_cannot_be_taken_does_not_stop_the_listening(self):
        # With an OSError Warden went on and took no connection any more, without a word.
        for e in (OSError(232, "The pipe is being closed"), AssertionError("err")):
            with self.subTest(e=e):
                self.said.clear()
                self.listener.q.put(e)
                self.listener.q.put(e)
                self.goes_on()
                self.assertEqual(len(self.said), 1, self.said)
                self.assertIn("a connection could not be taken", self.said[0])


class Causes(unittest.TestCase):
    """What a snapshot of the machine's processes is made of (`causes.py`), on this machine's."""

    def test_the_table_has_this_process_as_the_system_knows_it(self):
        from lanebase import win

        end = time.process_time() + 0.2
        while time.process_time() < end:
            pass
        table = win.process_table()
        made, cpu, parent, name = table[os.getpid()]
        self.assertAlmostEqual(cpu, time.process_time(), delta=0.1)
        self.assertAlmostEqual(
            made / 1e7 - 11644473600.0, win.process_began(os.getpid()), delta=0.001
        )
        self.assertEqual(parent, os.getppid())
        self.assertEqual(name.lower(), os.path.basename(win.image(os.getpid())).lower())
        self.assertEqual(table[0][3], "Idle")

    def test_the_time_of_interrupts_grows_and_is_less_than_the_machine_s(self):
        from lanebase import win

        began, first = time.monotonic(), win.interrupt_time()
        time.sleep(0.5)
        more, secs = win.interrupt_time() - first, time.monotonic() - began
        self.assertGreater(first, 0)
        self.assertGreaterEqual(more, 0)
        self.assertLess(more, secs * os.cpu_count())

    def test_a_session_is_known_by_its_register_and_its_start(self):
        from warden.causes import sessions

        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        table = {n: (100 + n, 0.0, 1, "claude.exe") for n in (1, 2, 3, 4, 5)}
        for name, text in {
            "1.json": '{"procStart": "101", "name": "one-3", "sessionId": "s-1"} left "over"}',
            "2.json": '{"pid": 2, "procStart": "7", "name": "its number was given again"}',
            "3.json": '{"pid": 3, "procStart": "103", "cwd": "D:\\\\wc\\\\three"}',
            "4.json": "no json",
            "5.key": "never read",
            "9.json": '{"pid": 9, "procStart": "109", "name": "gone"}',
        }.items():
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)
        self.assertEqual(sessions(table, d), {1: ("s-1", "one-3"), 3: ("", "three")})
        self.assertEqual(sessions(table, os.path.join(d, "none")), {})

    def test_a_process_is_its_nearest_owner_s_by_parents_that_are_older(self):
        from warden.causes import owner

        jobs = {20: ("J-1", "t:a", None), 70: ("J-2", "t:b", "s-2")}
        services, claude = {40: "tbbroker"}, {10: "s-1"}
        kin = {10: (1, 0), 20: (2, 10), 21: (3, 20), 22: (4, 21), 40: (5, 39), 41: (6, 40)}
        # J-2's shell has gone, and J-3's Drover has a session among its parents.
        jobs[80] = ("J-3", "t:c", "s-3")
        kin.update({70: (7, 69), 71: (8, 70), 80: (7, 10)})
        kin.update({50: (1, 20), 60: (9, 61), 61: (9, 60), 0: (0, 0)})
        whose = {"job": "J-1", "job_name": "t:a", "session": "s-1"}
        for pid, want in (
            (22, whose),
            (20, whose),
            (10, {"session": "s-1"}),
            (41, {"service": "tbbroker"}),
            (71, {"job": "J-2", "job_name": "t:b", "session": "s-2"}),  # as the job said
            (80, {"job": "J-3", "job_name": "t:c", "session": "s-1"}),  # as its parents say
            (50, {}),  # made before the process that has its parent's number now
            (60, {}),  # a circle ends
            (99, {}),
        ):
            self.assertEqual(owner(pid, kin, jobs, services, claude), want, pid)


class DefaultWall(WardenCase):
    """The wall limit of a unit that names none, in a job that names none (owner, 2026-12-29)."""

    def test_a_reload_changes_it_and_says_so(self):
        path = os.path.join(self.dir, "warden.json")
        with open(path, "w", encoding="utf-8") as f:
            said = {"budget": self.budget, "grace": self.grace, "brake": None, "order": "even"}
            json.dump(dict(said, wall=60), f)
        self.server.settings_path = path
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        said = "a unit with no wall limit is ended after 60 s, was never, in jobs yet to begin"
        self.assertEqual(link.ask({"t": "reload"})["changes"], [said])
        self.assertEqual(self.server.wall, 60)

    def test_it_ends_the_unit_and_a_job_s_own_word_wins(self):
        self.server.wall = 1.0
        code, rec, said = self.job("a", [self.stamp("slow", 60), self.stamp("quick", 0.1)])
        self.assertEqual(code, 1, said)
        got = {u["name"]: u for u in rec["units"]}
        self.assertEqual((got["slow"]["result"], got["quick"]["result"]), ("error", "pass"))
        self.assertIn("it ran for 1 s, the limit for a unit that names none", got["slow"]["msg"])
        # A unit's own limit, and a job's, whatever it is, stand in its place.
        for more, header in (({"defaults": {"wall": 30}}, {}), ({}, {"limits": {"wall": 30}})):
            code, _, said = self.job("b", [self.stamp("s", 2.0, **more)], **header)
            self.assertEqual(code, 0, said)
        code, _, said = self.job("c", [self.stamp("s", 2.0)], version="0.33", limits={"wall": None})
        self.assertEqual(code, 0, said)


class Goodbye(unittest.TestCase):
    """Why a Warden ended, in its log (owner, 2026-12-29: "1+2"; `goodbye.py`)."""

    BEGAN = "%s warden: release 0.33.0, running from C:\\w, process %d listening on p, budget 12"

    def before(self, *lines, boot=None):
        from warden.goodbye import before

        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        path = os.path.join(d, "warden.log")
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(line + "\n" for line in lines))
        return before(path, lambda: boot)

    def test_windows_word_is_passed_on(self):
        import ctypes

        from warden.goodbye import END, LOGOFF, QUERY, Listener

        said = []
        listener = Listener(said.append)
        self.assertTrue(listener.ready.wait(10))
        self.assertTrue(listener.window)
        send = ctypes.WinDLL("user32").SendMessageW
        send.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        self.assertEqual(send(listener.window, QUERY, 0, 0), 1)
        send(listener.window, END, 0, 0)  # another program refused it: nothing ends
        self.assertEqual(said, [])
        send(listener.window, END, 1, LOGOFF)
        send(listener.window, END, 1, 0)
        self.assertEqual(said, ["Windows logs the user off", "Windows shuts down or starts again"])

    def test_an_installer_s_request_is_not_the_end(self):
        # Windows' Restart Manager, for a program that wants a file Warden has open, sends the
        # words of a shutdown with a flag, and may close the window (the review of 0.33.0, WK-3).
        import ctypes

        from warden.goodbye import CLOSE, CLOSEAPP, END, LOGOFF, QUERY, Listener

        said = []
        listener = Listener(said.append)
        self.assertTrue(listener.ready.wait(10))
        send = ctypes.WinDLL("user32").SendMessageW
        send.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        self.assertEqual(send(listener.window, QUERY, 0, CLOSEAPP), 0)
        send(listener.window, END, 1, CLOSEAPP)
        send(listener.window, CLOSE, 0, 0)
        self.assertEqual(said, [])
        send(listener.window, END, 1, LOGOFF)  # which is still heard
        self.assertEqual(said, ["Windows logs the user off"])

    def test_a_silent_end_after_days_is_noted(self):
        # The start was looked for in the log's last megabyte, some two days of a busy
        # Warden (the review of 0.33.0, WK-1).
        t1, t2 = "2026-12-20 08:00:00", "2026-12-28 00:31:59"
        line = "2026-12-24 12:00:00 warden: the brake is on: 14.2 of 16 processors busy \u00e9"
        lines = [self.BEGAN % (t1, 498)] + [line] * 40000 + [t2 + " warden: the brake is off"]
        old = [self.BEGAN % ("2026-12-19 08:00:00", 497)] + [line] * 20000
        self.assertGreater(sum(map(len, lines)), 2 << 20)
        got = self.before(*old, *lines)
        self.assertIn("process 498, ended without a word", got)
        self.assertTrue(got.endswith(t2), got)
        self.assertIsNone(self.before(*old, *lines, t2 + " warden: process 498 ends: x"))
        self.assertIsNone(self.before(*[line] * 20000))  # no Warden began in it

    def test_a_silent_end_is_noted_and_no_other(self):
        t1, t2 = "2026-12-28 00:31:05", "2026-12-28 00:31:59"
        began, line = self.BEGAN % (t1, 498), t2 + " warden: J-9430 (z80js:test) is over"
        start = "2026-12-28 11:02:59 warden: start, 0.0 s: nobody listens"
        got = self.before(began, line, start)
        self.assertEqual(
            got,
            "warden: the Warden before this one, process 498, ended without a word; the last "
            "line it wrote is of " + t2,
        )
        later = time.mktime(time.strptime("2026-12-28 09:00:00", "%Y-%m-%d %H:%M:%S"))
        self.assertTrue(
            self.before(began, line, boot=later).endswith("Windows has started again since")
        )
        self.assertEqual(self.before(began, line, boot=later - 86400), got)
        for last in (
            " warden: process 498 ends: Windows logs the user off, with 2 job(s) under it",
            " warden: process 498 was ended by --abort, with 0 job(s) under it",
            " warden: CRASHED in the loop: ValueError: x. Its traceback follows, in y",
            " warden: CRASHED in the thread monitor-3: ValueError: x. Its traceback follows, in y",
        ):
            self.assertIsNone(self.before(began, line, t2 + last, start), last)
        # Words that end nothing, or another process (the review of 0.33.0, WK-2). A Warden from
        # before 0.33 says no more than these as it ends.
        for last in (
            " warden: asked to stop: 1 job(s) under it finish first, and no new job is taken",
            " warden: CRASHED in the swap: ValueError: x. Its traceback follows, in y",
            " warden: process 497 was ended by --abort, with 0 job(s) under it",
        ):
            self.assertIn("process 498", self.before(began, t2 + last, line, start) or "", last)
            older = began.replace("0.33.0", "0.32.0")
            self.assertIsNone(self.before(older, t2 + last, line, start), last)
        # Another's word is not its own, and what was said before it began does not count.
        other = t2 + " warden: process 497 ends: another Warden has taken over"
        self.assertIn("process 498", self.before(began, other))
        self.assertIn("process 498", self.before(t1 + " warden: asked to stop: 0", began))
        self.assertIsNone(self.before(start))
        self.assertIsNone(self.before())


class Stored(WardenCase):
    """What ran, kept on disk (`store.py`; topics/history-store.md)."""

    def setUp(self):
        super().setUp()
        import warden.store

        self.storing = warden.store
        self.file = os.path.join(self.dir, "history.db")
        for name, value in (("EVERY", 0.05), ("AGAIN", 0.2), ("BUSY", 0.1)):
            self.addCleanup(setattr, warden.store, name, getattr(warden.store, name))
            setattr(warden.store, name, value)

    def until(self, test, within=10.0):
        end = time.time() + within
        while time.time() < end:
            if test():
                return True
            time.sleep(0.02)
        return False

    def aside(self):
        """The histories that were set aside, by name."""
        return sorted(n for n in os.listdir(self.dir) if re.fullmatch(r"history\.db\..*\.old", n))

    def store(self, **more):
        s = self.storing.Store(self.file, "9.9.9", self.log.append, **more)
        s.start()
        return s

    def rows(self, sql="select * from held order by n"):
        import sqlite3

        db = sqlite3.connect(self.file)
        try:
            return db.execute(sql).fetchall()
        finally:
            db.close()

    def again(self, **more):
        """The test's Warden goes, and another one comes, with the same file. A pipe of its
        own: the first one's name stays taken in this process."""
        self.server.stop()
        self.thread.join(10)
        self.pipe = new_pipe(self)
        self.server = Server(
            self.pipe,
            Settings(budget=self.budget),
            say=self.log.append,
            root=os.path.join(self.dir, "root"),
            store=self.file,
            **more,
        )
        self.server.start()
        self.thread = threading.Thread(target=self.server.serve, daemon=True)
        self.thread.start()

    def ask(self, what="units", **more):
        from drover.monitor import history

        return history(self.pipe, what, **more)

    def test_the_brake_s_snapshots_are_kept_on_disk(self):
        # The owner, 2026-12-29: a lane held back a while ago says what kept the machine busy too.
        self.again()
        # By Warden's own clock, cut to the millisecond: a finer time may be after its "now".
        at = self.server.clock.at
        t0, mine = at(), {"busy": 15.0, "processes": [{"name": "\u00e9.exe", "busy": 9.0}]}
        self.server.past.cause(dict(mine, at=t0))
        self.assertTrue(self.until(lambda: self.rows("select at from cause") == [(t0,)]), self.log)
        for earlier in (False, True):  # once, though it is in memory and in the file
            got = self.ask("causes", start=t0 - 1, earlier=earlier)
            self.assertEqual(got["causes"], [dict(mine, at=t0)])
        self.again()
        t1 = at()
        self.server.past.cause(dict(mine, at=t1))
        # An earlier Warden's last two hours go to every monitor, once (the review of 0.33.0, WK-5).
        both = [(t0, 1), (t1, None)]
        for earlier in (False, True):
            got = self.ask("causes", start=t0 - 1, earlier=earlier)
            self.assertEqual([(c["at"], c.get("warden")) for c in got["causes"]], both)
            self.assertLessEqual(got["since"], t0)
        # What memory has let go of is on disk, and `since` says so.
        self.server.past.since = t1
        got = self.ask("causes", start=t0 - 1)
        self.assertEqual(([c["at"] for c in got["causes"]], got["since"]), ([t1], t1))
        got = self.ask("causes", start=t0 - 1, earlier=True)
        self.assertEqual([(c["at"], c.get("warden")) for c in got["causes"]], both)
        self.assertLessEqual(got["since"], t0)
        self.assertEqual(self.ask("causes", start=t0 - 9, end=t0 - 5, earlier=True)["causes"], [])

    def test_the_snapshots_on_disk_are_compressed(self):
        # The owner, 2026-12-30: as text they grew by some 8 MB a day.
        s = self.store()
        what = {"at": time.time(), "processes": [{"name": "\u00e9.exe", "busy": 0.5}] * 24}
        s.cause(what)
        s.close()
        ((kept,),) = self.rows("select what from cause")
        self.assertIsInstance(kept, bytes)
        self.assertEqual(json.loads(zlib.decompress(kept)), what)
        self.assertLess(len(kept), len(json.dumps(what)) / 3)

    def test_the_snapshots_of_a_release_before_are_compressed_and_read_meanwhile(self):
        import sqlite3

        self.store().close()
        t0 = time.time() - 60
        old = [{"at": t0 + k, "processes": [{"name": "\u00e9%d.exe" % k}]} for k in range(7)]
        db = sqlite3.connect(self.file)
        db.executemany(
            "insert into cause values(?, 1, ?)",
            [(w["at"], json.dumps(w, separators=(",", ":"))) for w in old],
        )
        db.commit()
        db.close()

        def read():
            got, _ = self.storing.causes(self.file, t0 - 1, t0 + 60, 99, t0 + 60, 100)
            return got

        def texts():
            return self.rows("select count(*) from cause where typeof(what) = 'text'")[0][0]

        whole = [dict(w, warden=1) for w in old]
        self.assertEqual(read(), whole)
        s = self.storing.Store(self.file, "9.9.9", self.log.append)
        s._ready()
        self.addCleanup(lambda: s._db.close())
        with mock.patch.object(self.storing, "PRESS", 3):
            for left in (4, 1, 0, 0):  # some at a time, each read whole
                s._press()
                self.assertEqual((texts(), read()), (left, whole))
        self.assertIsNone(s._press_from)  # and looked for no more

    def test_the_writer_compresses_the_snapshots_of_a_release_before(self):
        import sqlite3

        self.store().close()
        db = sqlite3.connect(self.file)
        db.execute("insert into cause values(?, 1, ?)", (time.time(), '{"at":1.0}'))
        db.commit()
        db.close()
        s = self.store()
        kind = "select typeof(what) from cause"
        self.assertTrue(self.until(lambda: self.rows(kind) == [("blob",)]), self.log)
        s.close()
        self.assertIsNone(s.why)

    def test_an_earlier_wardens_jobs_have_their_rows_from_the_file(self):
        # A view that looks back names the jobs of the time on screen, and an earlier Warden's
        # are on disk alone (the owner, 2026-12-18, "2a as recommended").
        self.again()
        t0 = time.time()
        self.assertEqual(self.job("s", [self.stamp("s0", 0.1)])[0], 0)
        self.again()
        for earlier in (False, True):
            got = self.ask(start=t0, earlier=earlier)
            (unit,) = got["units"]
            (row,) = got["jobs"]
            self.assertEqual((row["warden"], row["job"], row["name"]), (1, unit["job"], "t:s"))
            self.assertLessEqual(row["came"], unit["from"])
            self.assertGreaterEqual(row["went"], unit["to"])
            self.assertEqual(got["levels"][0][1], self.budget)
            self.assertLessEqual(got["levels"][0][0], t0)

    def test_a_later_warden_answers_for_an_earlier_one(self):
        self.maxDiff = None
        self.again()
        t0 = time.time()
        fails = {"name": "bad", "plain": True, "run": [sys.executable, "-c", "raise SystemExit(1)"]}
        self.assertEqual(self.job("s", [self.stamp("s0", 0.3), self.stamp("s1", 0.2), fails])[0], 1)
        before = self.ask(start=t0)["units"]
        # To the moment Warden answered up to: its clock may be a little behind this one, and the
        # means are then over a little less.
        steps = self.ask("lanes", start=t0, step=0.5)
        t1 = steps["to"]
        self.assertEqual(len(before), 3)
        first = self.server.past.since
        self.again()
        self.assertEqual(self.job("other", [self.stamp("o0", 0.1)])[0], 0)
        # Its own job carries on the numbers, and the earlier one's last two hours are in its
        # memory, for who asks for them and who does not, once each (owner, 2026-12-13).
        for earlier in (False, True):
            got = self.ask(start=t0, earlier=earlier)
            # Units that ended in the same millisecond have no order of their own, and the file
            # gives them in another than the memory did (2026-12-18, a release check:
            # bootstrap\kept\20261218-221511-32180).
            self.assertEqual([r["to"] for r in got["units"][:3]], [r["to"] for r in before])
            self.assertEqual(
                sorted(got["units"][:3], key=lambda r: r["k"]),
                sorted((dict(r, warden=1) for r in before), key=lambda r: r["k"]),
            )
            self.assertEqual([(r["job"], r["unit"]) for r in got["units"][3:]], [("J-2", "o0")])
            self.assertNotIn("warden", got["units"][3])
            self.assertAlmostEqual(got["since"], first, delta=0.5)
            lanes = self.ask("lanes", start=t0, step=0.5, earlier=earlier)
            self.assertEqual(
                [(j["job"], j["name"], j.get("warden")) for j in lanes["jobs"]],
                [("J-1", "t:s", 1), ("J-2", "t:other", None)],
            )
            self.assertEqual(lanes["budget"][0], self.budget)
        was = self.ask("lanes", start=t0, end=t1, step=0.5, earlier=True)
        self.assertEqual(was["jobs"], [dict(steps["jobs"][0], warden=1)])
        self.assertEqual(lanes["budget"][0], self.budget)
        self.assertEqual(
            self.state()["store"],
            {"path": self.file, "days": 30.0, "why": None, "left_out": 0},
        )

    def test_a_file_locked_as_warden_starts_is_carried_on_once_it_is_free(self):
        # The review of 0.21.2, WP-6: such a Warden had no expected times, none of the last two
        # hours and job numbers from J-1 on for as long as it ran.
        import sqlite3

        self.again()
        for _ in range(2):
            self.assertEqual(self.job("s", [self.stamp("s0", 0.1)])[0], 0)
        self.server.stop()
        self.thread.join(10)
        other = sqlite3.connect(self.file, isolation_level=None)
        self.addCleanup(other.close)
        other.execute("begin immediate")
        self.again()
        self.assertIn("locked", self.server.store.why)
        self.assertEqual(self.job("s", [self.stamp("s0", 0.1)])[0], 0)
        name = ("t", "s", (), "s0")
        (own,) = self.server.times.walls[name]
        other.execute("rollback")
        self.assertTrue(self.until(lambda: len(self.server.times.walls[name]) == 3), self.log)
        self.assertEqual(self.server.times.walls[name][-1], own)  # the newest, as it is
        self.assertEqual(self.job("s", [self.stamp("s0", 0.1)])[0], 0)
        got = self.ask()
        self.assertEqual(
            [(r.get("warden"), r["job"]) for r in got["units"]],
            [(1, "J-1"), (1, "J-2"), (None, "J-1"), (None, "J-3")],
        )
        self.assertEqual([r["to"] for r in got["units"]], sorted(r["to"] for r in got["units"]))
        self.assertTrue([x for x in self.log if "the next job is J-3" in x], self.log)
        self.server.stop()
        self.thread.join(10)
        self.assertEqual(
            self.rows("select warden, id from job order by n"),
            [(1, "J-1"), (1, "J-2"), (2, "J-1"), (2, "J-3")],
        )

    def test_a_starting_warden_reads_the_newest_records_that_fit(self):
        s = self.store(clock=lambda: 50.0)
        s.job("J-7", ("t", "x", ()), "t:x", "", 50.0)
        for i in range(5):
            r = self.rec("u%d" % i, 100.0 + i, k=i, job="J-7")
            s.begin(i, r, 1)
            s.end(i, dict(r, to=110.0 + i, end="done"))
        s.close()
        # Three at most: the newest three, whole from the end of the oldest of them.
        recs, _, since = self.storing.recent(self.file, 105.0, 200.0, 99, 3)
        self.assertEqual(
            [(r["job"], r["unit"], r["warden"]) for r in recs],
            [("J-7", "u%d" % i, s.warden) for i in (2, 3, 4)],
        )
        self.assertEqual(since, 112.0)
        recs, _, since = self.storing.recent(self.file, 111.5, 200.0, 99, 10)
        self.assertEqual([r["unit"] for r in recs], ["u2", "u3", "u4"])
        self.assertEqual(since, 111.5)
        # Its own records are not an earlier Warden's; and the job numbers go on from J-7.
        self.assertEqual(self.storing.recent(self.file, 0.0, 200.0, s.warden, 10)[0], [])
        s = self.store()
        s.close()
        self.assertEqual(s.numbered, 7)

    def test_the_lanes_of_any_number_of_records_are_added_up(self):
        # As from `read`, which gives no more than MOST of them: units, a build's token, a block
        # with a unit inside, a long row, a service; two Wardens, and one's own from memory.
        s = self.store()
        s.level(0.0, 4)
        s.job("J-1", ("t", "x", ()), "t:x", "", 0.0)
        token = {
            "job": "J-1",
            "name": "t:x",
            "k": 900,
            "token": "build",
            "w": 1,
            "rows": [2],
            "from": 100.0,
            "to": None,
            "end": None,
        }
        block = {
            "job": "J-1",
            "name": "t:x",
            "block": True,
            "w": 3,
            "rows": [1, 2, 3],
            "from": 400.0,
            "to": None,
            "end": None,
        }
        service = {
            "service": "cache",
            "key": "m|cache",
            "w": 2,
            "rows": [4, 5],
            "from": 50.0,
            "to": None,
            "end": None,
        }
        recs = [self.rec("u%d" % i, 10.0 * i, k=i) for i in range(1, 30)]
        recs = [(r, r["from"] + 7.0) for r in recs]
        recs += [
            (token, 350.0),
            (block, 600.0),
            (service, 900.0),
            (self.rec("long", 20.0, k=901), 5000.0),
            (dict(self.rec("in", 410.0, k=902), inside=True), 590.0),
        ]
        for n, (r, to) in enumerate(recs):
            s.begin(n, r, 1)
            s.end(n, dict(r, to=to, end="done"))
        s.close()
        from warden import past

        for start, end in ((0.0, 1000.0), (95.0, 420.0), (3000.0, 3100.0)):
            got = []
            for way in (self.storing.read, self.storing.held):
                rows, levels, first = way(self.file, start, end, 99, 0)
                got.append((past.lanes(rows, levels, start, end, 10, 9999.0), first))
            self.assertEqual(got[0], got[1])
            self.assertTrue(got[0][0]["jobs"])
        most, self.storing.MOST = self.storing.MOST, 5
        try:
            with self.assertRaises(self.storing.TooMany):
                self.storing.read(self.file, 0.0, 1000.0, 99, 0)
            rows, levels, _ = self.storing.held(self.file, 0.0, 1000.0, 99, 0)
            self.assertEqual(
                past.lanes(rows, levels, 0.0, 1000.0, 10, 9999.0),
                past.lanes(
                    *self.storing.held(self.file, 0.0, 1000.0, 99, 0)[:2], 0.0, 1000.0, 10, 9999.0
                ),
            )
            self.assertEqual(
                len(list(self.storing.held(self.file, 0.0, 1000.0, 99, 0)[0])), len(recs)
            )
        finally:
            self.storing.MOST = most

    def test_a_backstop_is_on_disk_also_in_a_file_from_before_it(self):
        # The file as release 0.15.0 made it: the table without the column.
        self.store().close()
        import sqlite3

        db = sqlite3.connect(self.file)
        db.execute("alter table held drop column backstop")
        db.execute(
            "insert into held(warden, kind, what, w, rows, began, ended, how) "
            "values(1, 0, 'old', 1, '1', ?, ?, 'done')",
            (time.time() - 60, time.time() - 50),
        )
        db.commit()
        db.close()
        self.again()
        t0 = time.time()
        code, _, said = self.job(
            "s", [self.stamp("s0", 0.2, backstop=2), self.stamp("s1", 0.1)], version="0.16"
        )
        self.assertEqual(code, 0, said)
        self.again()
        got = {r["unit"]: r for r in self.ask(start=t0, earlier=True)["units"]}
        self.assertEqual((got["s0"]["w"], got["s0"]["backstop"], len(got["s0"]["rows"])), (3, 2, 3))
        self.assertNotIn("backstop", got["s1"])
        self.assertEqual(self.rows("select what from held where what = 'old'"), [("old",)])
        self.assertEqual(self.aside(), [])

    def test_whether_a_unit_s_cpu_time_was_measured_is_kept_also_from_a_file_before_it(self):
        # The owner, 2027-01-01: for whose work comes first, a unit whose never was has no time.
        import sqlite3

        self.again()
        code, _, said = self.job("s", [self.stamp("s0", 0.1), self.stamp("s1", 0.1)])
        self.assertEqual(code, 0, said)
        names = {"s0", "s1"}
        self.assertEqual({n[-1] for n in self.server.times.measured}, names)
        self.again()
        self.assertEqual({n[-1] for n in self.server.times.measured}, names)
        self.server.stop()
        self.thread.join(10)
        db = sqlite3.connect(self.file)  # as a release before had it, and one not measured
        db.execute("update held set cpu=null where unit=(select n from unit where unit='s1')")
        db.execute("alter table unit drop column measured")
        db.commit()
        db.close()
        self.again()
        self.assertEqual({n[-1] for n in self.server.times.measured}, {"s0"})
        self.assertEqual(self.aside(), [])

    def test_waits_are_on_disk_also_in_a_file_from_before_them(self):
        # The review of 0.21.2, DS-9. The file as release 0.22.0 made it.
        import sqlite3

        from warden import waits

        self.store().close()
        db = sqlite3.connect(self.file)
        for table, column, _ in self.storing.LATER[1:]:
            db.execute("alter table %s drop column %s" % (table, column))
        db.commit()
        db.close()
        with self.assertRaisesRegex(ValueError, "from before"):
            waits.figures(self.file, 0, time.time())
        self.again()
        t0 = time.time()
        needs = {"defaults": {"needs": ["dev"]}}
        units = [self.stamp("a", 1.0, **needs), self.stamp("b", 0.1, **needs)]
        code, _, said = self.job("s", units, resources=[{"name": "dev", "scope": "machine"}])
        self.assertEqual(code, 0, said)
        shown = self.ask(start=t0)["units"]
        self.assertFalse({"waited", "behind"} & {k for r in shown for k in r}, shown)
        self.again()  # all is written
        got = waits.figures(self.file, t0, time.time())
        self.assertEqual((got["jobs"], got["steps"]["in all"][0] > 0), (1, True), got)
        self.assertEqual([len(v) for v in got["steps"].values()], [1] * 5, got)
        # This process, which runs the job, was made before the job came.
        self.assertGreater(got["steps"]["Drover's start, to Warden"][0], 0.0)
        ((first, second),) = (sorted(sum(got["units"].values(), [])),)
        self.assertLess(first, 0.9)
        self.assertGreater(second, 0.9)
        self.assertEqual(got["units"]["dev"], [second])
        self.assertEqual(waits.figures(self.file, t0, time.time(), "t:other")["jobs"], 0)
        self.assertIn("1 job(s) t:s in 1 h", waits.text(got, 1, "t:s"))

    def test_expected_times_outlive_their_warden(self):
        self.again()
        for _ in range(2):
            self.assertEqual(self.job("e", [self.stamp("e0", 0.2)])[0], 0)
        name = ("t", "e", (), "e0")
        had = self.server.times.of(name)
        self.assertIsNotNone(had)
        self.again()
        self.assertEqual(self.server.times.of(name), had)

    def test_a_run_the_machine_slept_through_is_no_expected_time(self):
        # Its pace was a throttled one (owner, 2026-12-13: "Drop them"): it is in the record,
        # as any run, and in neither the expected times nor the file's.
        from test_awake import Slept

        self.again()
        t0 = time.time()
        self.assertEqual(self.job("e", [self.stamp("e0", 0.2)])[0], 0)
        with Slept(600, after=0.6):
            self.assertEqual(self.job("e", [self.stamp("e0", 1.5)])[0], 0)
        name = ("t", "e", (), "e0")
        self.assertEqual(len(self.server.times.walls[name]), 1, self.server.times.walls)
        self.again()
        self.assertEqual(len(self.server.times.walls[name]), 1, self.server.times.walls)
        self.assertEqual(len(json.loads(self.rows("select walls from unit")[0][0])), 1)
        got = self.ask(start=t0, earlier=True)["units"]
        self.assertEqual(
            [(r["unit"], r["result"], "slept" in r) for r in got], [("e0", "pass", False)] * 2
        )

    def test_a_sleep_is_no_lane_time_in_the_file(self):
        # Units of 31 to 58 s had 49,650 lane-seconds each, by a night asleep (2026-12-20, J-2891),
        # and `warden.waits` counted the night's lanes as lanes there were to share.
        from test_awake import Slept
        from warden import waits

        self.again()
        t0 = time.time()
        with Slept(6000, after=0.6):
            self.assertEqual(self.job("e", [self.stamp("e0", 1.5)])[0], 0)
            self.again()  # all is written
            now = time.time()
        ((began, ended, secs),) = self.rows("select began, ended, secs from held")
        self.assertGreater(ended - began, 6000)  # the record's moments are the machine's
        self.assertGreater(secs, 0.5)
        self.assertLess(secs, 600)
        free, there = waits.figures(self.file, t0, now)["free"]
        self.assertLess(there, self.budget * 600)

    def test_a_sleep_is_left_out_of_a_builds_lane_seconds(self):
        import sqlite3

        gaps = [(1.0, 110.0, 190.0)]  # before this Warden's history: none of its business
        s = self.store(gaps=lambda: list(gaps))
        s.job("J-1", ("t", "x", ()), "t:x", "", 90.0)
        build = self.rec("build", 100.0, k=1)
        token = {"job": "J-1", "name": "t:x", "k": 2, "token": "build", "w": 2, "rows": [2, 3]}
        token.update({"from": 150.0, "to": None, "end": None})
        s.begin(1, build, 1)
        s.begin(2, token, 3)
        self.assertTrue(self.until(lambda: len(self.rows()) == 2), self.log)
        # Found while the file is locked: noted once, when it is free.
        other = sqlite3.connect(self.file, isolation_level=None)
        self.addCleanup(other.close)
        other.execute("begin immediate")
        gaps.append((2.0, 200.0, 1200.0))
        gaps.append((3.0, 1250.0, 1240.0))  # a clock set back
        s.end(2, dict(token, to=1300.0, end="over"))
        s.end(1, dict(build, to=1400.0, end="done"))
        self.assertTrue(self.until(lambda: s.why), self.log)
        other.execute("rollback")
        after = self.rec("after", 1250.0, k=3)
        s.begin(3, after, 1)
        s.end(3, dict(after, to=1300.0, end="done"))
        self.assertTrue(self.until(lambda: len(self.rows()) == 3), self.log)
        s.close()
        self.assertEqual(
            self.rows("select k, secs from held order by k"), [(1, 600.0), (2, 300.0), (3, 50.0)]
        )
        self.assertEqual(self.rows("select * from slept"), [(1, 200.0, 1200.0)])

    def test_the_waits_leave_out_a_sleep_and_a_file_without_them_is_read(self):
        self.enterContext(mock.patch.object(self.storing, "JUMP", float("inf")))
        import sqlite3

        from warden import waits

        seen = [[], []]
        # Two Wardens, as while one takes over from the other: both see the one sleep.
        one, two = (self.store(clock=lambda: 1390.0, gaps=lambda g=g: list(g)) for g in seen)
        seen[0].append((1.0, 200.0, 1200.0))
        seen[1].append((1.0, 250.0, 1200.0))
        one.level(100.0, 4)
        one.job("J-1", ("t", "x", ()), "t:x", "", 100.0, 99.0)
        one.welcomed("J-1", 1210.0)
        one.offered("J-1", 1210.0)
        unit = self.rec("u", 1215.0, k=1)
        one.begin(1, unit, 1, 5.0)
        one.end(1, dict(unit, to=1300.0, end="done"))
        one.close()
        two.close()
        hold = "services and holds, to `welcome`"
        got = waits.figures(self.file, 50.0, 1400.0)
        self.assertEqual((got["steps"][hold], got["steps"]["in all"]), ([110.0], [116.0]))
        self.assertEqual(got["free"], (5.0, 4 * 290.0))
        # A file from before the table: nothing is known of a sleep, and it is given the table.
        db = sqlite3.connect(self.file)
        db.execute("drop table slept")
        db.commit()
        db.close()
        self.assertEqual(waits.figures(self.file, 50.0, 1400.0)["steps"][hold], [1110.0])
        gaps = []
        s = self.store(clock=lambda: 40 * 86400.0, gaps=lambda: list(gaps))
        gaps += [(1.0, 300.0, 400.0), (2.0, 39 * 86400.0, 39 * 86400.0 + 60)]
        # What is older than the days kept goes.
        kept = [(39 * 86400.0,)]
        self.assertTrue(self.until(lambda: self.rows("select began from slept") == kept), self.log)
        s.close()

    def test_what_left_memory_is_answered_from_disk_once(self):
        self.again(keep=0.3)
        t0 = time.time()
        self.assertEqual(self.job("k", [self.stamp("k%d" % i, 0.4) for i in range(6)])[0], 0)
        # Out of memory after `keep` (tested on a set clock: `test_warden_clock.Record`).
        self.assertTrue(self.until(lambda: self.ask(start=t0)["units"] == []))
        got = self.ask(start=t0, earlier=True)["units"]
        self.assertEqual(sorted(r["unit"] for r in got), ["k%d" % i for i in range(6)])
        self.assertFalse([r for r in got if "warden" in r])
        self.assertEqual([r["to"] for r in got], sorted(r["to"] for r in got))

    def test_a_question_for_the_earlier_ones_says_from_when(self):
        self.again()
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        link.send({"t": "history", "key": 1, "what": "units", "earlier": True})
        self.assertTrue(link.conn.poll(5))
        got = json.loads(link.conn.recv_bytes().decode("utf-8"))
        self.assertEqual((got["t"], got["key"]), ("no", 1))
        most, self.storing.MOST = self.storing.MOST, 2
        self.addCleanup(setattr, self.storing, "MOST", most)
        t0 = time.time()
        self.assertEqual(self.job("m", [self.stamp("m%d" % i, 0.05) for i in range(3)])[0], 0)
        self.again()
        got = self.ask("units", start=t0, earlier=True)
        self.assertEqual(got["t"], "no")
        self.assertIn("more than 2 records", got["why"])
        # The lanes in use are added up from any number of records (owner, 2026-12-11).
        got = self.ask("lanes", start=t0, earlier=True)
        self.assertEqual([(j["name"], j["warden"]) for j in got["jobs"]], [("t:m", 1)])
        # A refusal leaves no place taken: the next question is answered.
        self.assertEqual(self.ask(start=time.time(), earlier=True)["units"], [])

    def rec(self, unit="u", began=100.0, **more):
        return dict(
            {
                "job": "J-1",
                "name": "t:x",
                "k": 1,
                "unit": unit,
                "w": 1,
                "rows": [1],
                "from": began,
                "to": None,
                "end": None,
            },
            **more,
        )

    def test_the_brake_and_the_load_are_kept_and_read_back(self):
        s = self.store(clock=lambda: 130.0)
        s.level(100.0, 4, False, 0)
        s.level(110.0, 4, False, 0, 14.25)
        s.level(111.0, 4, True, 3)
        self.assertTrue(
            self.until(
                lambda: os.path.exists(self.file) and len(self.rows("select * from level")) == 3
            )
        )
        s.close()
        s = self.store(clock=lambda: 500.0)
        _, levels, _ = self.storing.read(self.file, 105.0, 200.0, s.warden, 0)
        self.assertEqual(
            levels,
            [
                (100.0, 4, False, 0, None),
                (110.0, 4, False, 0, 14.25),
                (111.0, 4, True, 3, None),
                (130.0, None, None, None, None),
            ],
        )
        s.close()

    def test_a_file_from_before_the_brake_is_given_its_columns(self):
        import sqlite3

        s = self.store(clock=lambda: 130.0)
        s.level(100.0, 4)
        self.assertTrue(
            self.until(lambda: os.path.exists(self.file) and self.rows("select * from level"))
        )
        s.close()
        db = sqlite3.connect(self.file)
        try:  # the table as releases before 0.24.3 made it
            db.execute("drop index if exists level_at")
            db.execute("alter table level rename to was")
            db.execute("create table level(warden integer, at real, budget integer)")
            db.execute("insert into level select warden, at, budget from was")
            db.execute("drop table was")
            db.commit()
        finally:
            db.close()
        s = self.store(clock=lambda: 500.0)
        s.level(501.0, 4, True, 2, 15.0)
        self.assertTrue(self.until(lambda: len(self.rows("select * from level")) == 2))
        _, levels, _ = self.storing.read(self.file, 0.0, 600.0, s.warden, 0)
        self.assertEqual(levels[0], (100.0, 4, None, None, None))
        self.assertIn((501.0, 4, True, 2, 15.0), levels)
        s.close()

    def test_what_ran_when_a_warden_died_is_on_record_as_lost(self):
        s = self.store(clock=lambda: 130.0)
        s.job("J-1", ("t", "x", ()), "t:x", "", 99.0)
        s.begin(1, self.rec(), 1)
        self.assertTrue(self.until(lambda: os.path.exists(self.file) and self.rows()))
        s._batch = lambda waits, last: None  # it dies: no word and no last batch
        s.close()
        s = self.store(clock=lambda: 500.0)
        got, levels, since = self.storing.read(self.file, 0, 1000, s.warden, 0)
        self.assertEqual(
            [(r["unit"], r["from"], r["to"], r["end"], r["warden"]) for r in got],
            [("u", 100.0, 130.0, "lost", 1)],
        )
        s.close()

    def test_a_file_that_is_locked_is_written_later_and_nothing_twice(self):
        import sqlite3

        # Nothing is let go of: the rows are of 1970, and the first look for old ones, which comes
        # after the first batch, met the lock now and then, and came again once `u` had ended.
        s = self.store(days=None)
        s.job("J-1", ("t", "x", ()), "t:x", "", 99.0)
        s.begin(1, self.rec(), 1)
        self.assertTrue(self.until(self.rows))
        other = sqlite3.connect(self.file, isolation_level=None)
        other.execute("begin immediate")
        s.end(1, self.rec(to=103.0, end="done", result="pass", wall=3.0, cpu=1.0))
        s.begin(2, self.rec("v", 103.0, k=2), 1)
        self.assertTrue(self.until(lambda: s.why))
        self.assertIn("locked", s.why)
        other.execute("rollback")
        other.close()
        self.assertTrue(self.until(lambda: s.why is None))
        s.end(2, self.rec("v", 103.0, k=2, to=104.0, end="done", result="fail", wall=1.0))
        s.close()
        self.assertEqual(
            self.rows("select began, ended, how, result from held order by n"),
            [(100.0, 103.0, "done", "pass"), (103.0, 104.0, "done", "fail")],
        )
        self.assertEqual(
            self.rows("select unit, runs, walls, result from unit order by n"),
            [("u", 1, "[3.0]", "pass"), ("v", 1, "[]", "fail")],
        )
        self.assertEqual(self.rows("select count(*) from warden"), [(1,)])
        self.assertEqual(len([x for x in self.log if "cannot be written" in x]), 1, self.log)
        self.assertTrue([x for x in self.log if "is written again" in x])

    def test_a_file_that_is_no_history_is_set_aside(self):
        for text in (
            "this is no database at all, and longer than its head of a hundred bytes; "
            "so SQLite reads it and says that it is not one of its own files",
        ):
            with open(self.file, "w") as f:
                f.write(text)
            s = self.store()
            s.level(1.0, 3)
            s.close()
            self.assertIsNone(s.why)
            (aside,) = self.aside()
            with open(os.path.join(self.dir, aside)) as f:
                self.assertEqual(f.read(), text)
            self.assertEqual(self.rows("select budget from level"), [(3,)])
        # So is a layout this release does not know.
        import sqlite3

        db = sqlite3.connect(self.file)
        db.execute("update about set value='99' where name='layout'")
        db.commit()
        db.close()
        self.store().close()
        self.assertEqual(self.rows("select budget from level"), [])
        # Neither is written over (the review of 0.17.2, PL-11).
        self.assertEqual(len(self.aside()), 2, self.aside())

    def test_a_disk_that_damages_every_file_does_not_fill_with_them(self):
        s = self.storing.Store(self.file, "9.9.9", self.log.append, clock=lambda: 1.8e9)
        names = []
        for _ in range(5):
            names.append(s._name_aside())
            open(names[-1], "w").close()
        self.assertEqual(len(set(names)), 2, names)

    def test_a_date_far_ahead_lets_go_of_nothing_until_it_has_stood_for_a_week(self):
        # The review of 0.17.2, PL-11: a Warden that ran with the date a month ahead deleted it all.
        day = 86400.0
        now = [100 * day]

        def store():
            return self.store(days=30, clock=lambda: now[0])

        def looked(s):
            """The writer has looked at what is old since now."""
            self.assertTrue(self.until(lambda: s._pruned == now[0]))

        s = store()
        s.job("J-1", ("t", "x", ()), "t:x", "", now[0])
        s.begin(1, self.rec(began=now[0]), 1)
        s.end(1, self.rec(began=now[0], to=now[0] + 5, end="done", result="pass", wall=5.0))
        s.went("J-1", now[0] + 5)
        s.close()
        now[0] += 60 * day
        for _ in range(2):  # by the Warden that starts so, and by the next, which finds no jump
            s = store()
            looked(s)
            s.close()
            self.assertEqual(len(self.rows()), 1)
        said = [x for x in self.log if "days past the history's last entry" in x]
        self.assertEqual(len(said), 1, self.log)
        # Set right again: the row is a day old, and stays.
        now[0] -= 59 * day
        s = store()
        looked(s)
        self.assertEqual(len(self.rows()), 1)
        # The date was right after all: while Warden runs, and a week later the row goes.
        now[0] += 60 * day
        looked(s)
        self.assertEqual(len(self.rows()), 1)
        now[0] += 6 * day
        looked(s)
        self.assertEqual(len(self.rows()), 1)
        now[0] += 2 * day
        self.assertTrue(self.until(lambda: not self.rows()))
        s.close()

    def test_a_file_with_a_damaged_page_is_set_aside(self):
        # The review of 0.17.2, PL-3: damage met as the file is opened was never set aside,
        # and the history stayed off until someone deleted the file.
        import sqlite3

        s = self.store()
        s.job("J-1", ("t", "x", ()), "t:x", "", 1.0)
        for k in range(1, 400):
            s.begin(k, self.rec("u%d" % k, k=k), 1)
        s.close()
        db = sqlite3.connect(self.file)
        page, size = (
            db.execute("select rootpage from sqlite_master where name='held'").fetchone()[0],
            db.execute("pragma page_size").fetchone()[0],
        )
        db.close()
        with open(self.file, "r+b") as f:
            f.seek((page - 1) * size)
            f.write(b"\xff" * size)
        s = self.store()
        self.assertTrue(self.until(lambda: self.aside() and s.why is None), self.log)
        s.level(1.0, 3)
        s.close()
        self.assertEqual(self.rows("select budget from level"), [(3,)])
        self.assertTrue([x for x in self.log if "is set aside as" in x], self.log)

    def test_a_batch_is_written_once_when_the_prune_after_it_fails(self):
        # The review of 0.17.2, PL-4: the batch was written again after a failed prune.
        import sqlite3

        s = self.store()
        whole, failed = s._prune, []

        def locked(now):
            if not failed:
                failed.append(now)
                raise sqlite3.OperationalError("database is locked")
            return whole(now)

        s._prune = locked
        s.job("J-1", ("t", "x", ()), "t:x", "", 1.0)
        s.begin(1, self.rec("u", k=1), 1)
        self.assertTrue(self.until(lambda: failed and s.why is None))
        time.sleep(0.5)  # some batches more
        s.close()
        self.assertEqual(self.rows("select count(*) from job"), [(1,)])
        self.assertEqual(self.rows("select count(*) from held"), [(1,)])

    def test_an_entry_that_cannot_be_written_is_left_out(self):
        self.faults = True  # it provokes two
        s = self.store()
        s.job("J-1", ("t", "x", ()), "t:x", {"not": "a text"}, 99.0)
        s.begin(1, self.rec(unit=["no", "name"]), 1)
        s.begin(2, self.rec("v", k=2), 1)
        s.close()
        self.assertIsNone(s.why)
        self.assertEqual(self.rows("select k from held"), [(2,)])
        self.assertEqual(
            len([x for x in self.log if "could not be written and is left out" in x]), 1
        )
        self.assertEqual(s.picture()["left_out"], 1)

    def test_a_fault_in_one_entry_costs_that_entry_alone(self):
        # The review of 0.21.2, WP-5: a fault of a kind not foreseen took the whole batch with
        # it, every job's entries of that second, and after the first without a word.
        self.faults = True  # it provokes them
        s = self.store()
        whole = s._on_begin

        def faulty(n, rec, used, *waits):
            if rec["unit"] == "bad":
                raise AttributeError("a fault")
            whole(n, rec, used, *waits)

        s._on_begin = faulty
        s.job("J-1", ("t", "x", ()), "t:x", "", 99.0)
        for k in range(1, 13):
            s.begin(k, self.rec("bad" if k <= 10 else "u%d" % k, k=k), 1)
        s.went("J-1", 101.0)
        s.close()
        self.assertEqual(self.rows("select k from held order by n"), [(11,), (12,)])
        self.assertEqual(self.rows("select id, came, went from job"), [("J-1", 99.0, 101.0)])
        self.assertIsNone(s.why)
        self.assertEqual(s.picture()["left_out"], 10)
        said = [x for x in self.log if "FAULT" in x]
        self.assertEqual(len(said), 2, said)
        self.assertIn("AttributeError: a fault", said[0])  # with its traceback
        self.assertIn("10 times so far", said[1])

    def test_an_entry_left_out_of_a_batch_written_again_is_counted_once(self):
        import sqlite3

        self.faults = True  # it provokes one
        s = self.store()
        whole, failed = s._on_level, []

        def locked(at, budget, *brake):
            if not failed:
                failed.append(at)
                raise sqlite3.OperationalError("database is locked")
            whole(at, budget, *brake)

        def faulty(n, rec, used, *waits):
            raise AttributeError("a fault")

        s._on_level, s._on_begin = locked, faulty
        s.begin(1, self.rec(), 1)
        s.level(1.0, 3)
        self.assertTrue(self.until(lambda: failed and s.why is None and s.left_out))
        s.close()
        self.assertEqual(s.picture()["left_out"], 1)
        self.assertEqual(self.rows("select budget from level"), [(3,)])

    def test_status_says_what_was_left_out(self):
        from drover.link import status_text

        self.again()
        state = dict(self.state(), log="warden.log")  # a Warden of a test's has none
        self.assertNotIn("LEFT OUT", "\n".join(status_text(state)))
        self.server.store.left_out = 3
        state = dict(self.state(), log="warden.log")
        self.assertIn("LEFT OUT for a fault since it started: 3;", "\n".join(status_text(state)))

    def test_a_fault_in_the_writer_ends_nothing_and_costs_no_file(self):
        self.faults = True  # it provokes one
        s = self.store()
        whole = s._batch

        def faulty(waits, last):
            if waits:
                raise RuntimeError("a fault")
            whole(waits, last)

        s._batch = faulty
        s.level(1.0, 3)
        self.assertTrue(self.until(lambda: [x for x in self.log if "FAULT" in x]))
        s._batch = whole
        s.level(2.0, 4)
        s.close()
        self.assertEqual(self.rows("select budget from level"), [(4,)])
        self.assertEqual(self.aside(), [])
        self.assertGreaterEqual(s.picture()["left_out"], 1)

    def test_a_name_goes_a_year_after_its_last_run(self):
        # `u` ran once and `v` again after eight months. Warden runs on: a name that went is
        # given a row again when it runs.
        self.enterContext(mock.patch.object(self.storing, "JUMP", float("inf")))
        day = 86400.0
        now = [100 * day]
        s = self.store(days=30, clock=lambda: now[0])

        def ran(n, unit):
            s.job("J-%d" % n, ("t", "x", ()), "t:x", "", now[0])
            rec = dict(self.rec(unit, began=now[0]), job="J-%d" % n)
            s.begin(n, rec, 1)
            s.end(n, dict(rec, to=now[0] + 5, end="done", result="pass", wall=5.0))
            s.went("J-%d" % n, now[0] + 5)

        units = "select unit, walls from unit order by unit"
        ran(1, "u")
        ran(2, "v")
        self.assertTrue(self.until(lambda: len(self.rows(units)) == 2))
        now[0] += 240 * day
        ran(3, "v")
        self.assertTrue(self.until(lambda: [1 for _, w in self.rows(units) if w == "[5.0, 5.0]"]))
        self.assertEqual([u for u, _ in self.rows(units)], ["u", "v"])
        now[0] += 130 * day
        self.assertTrue(
            self.until(lambda: self.rows(units) == [("v", "[5.0, 5.0]")]), self.rows(units)
        )
        ran(4, "u")
        self.assertTrue(
            self.until(lambda: self.rows(units) == [("u", "[5.0]"), ("v", "[5.0, 5.0]")]),
            self.rows(units),
        )
        s.close()
        self.assertEqual(
            self.rows("select u.unit from held h join unit u on u.n = h.unit"), [("u",)]
        )

    def test_old_rows_go_and_the_names_stay(self):
        self.enterContext(mock.patch.object(self.storing, "JUMP", float("inf")))
        day = 86400.0
        now = [100 * day]
        s = self.store(days=30, clock=lambda: now[0])
        s.job("J-1", ("t", "x", ()), "t:x", "", now[0])
        s.begin(1, self.rec(began=now[0]), 1)
        s.end(1, self.rec(began=now[0], to=now[0] + 5, end="done", result="pass", wall=5.0))
        s.went("J-1", now[0] + 5)
        s.close()
        now[0] += 29 * day
        self.store(days=30, clock=lambda: now[0]).close()
        self.assertEqual(len(self.rows()), 1)
        now[0] += 2 * day
        s = self.store(days=30, clock=lambda: now[0])
        self.assertTrue(self.until(lambda: not self.rows()))
        s.close()
        self.assertEqual(self.rows("select * from job"), [])
        self.assertEqual(self.rows("select unit, walls from unit"), [("u", "[5.0]")])

    def test_a_build_s_row_has_the_lane_seconds_of_its_lanes(self):
        s = self.store()
        s.job("J-1", ("t", "x", ()), "t:x", "", 99.0)
        token = {
            "job": "J-1",
            "name": "t:x",
            "k": 2,
            "token": "build",
            "w": 1,
            "rows": [2],
            "from": 102.0,
            "to": None,
            "end": None,
        }
        s.begin(1, self.rec("build"), 1)
        s.begin(2, token, 2)
        s.end(2, dict(token, to=105.0, end="done"))
        s.end(1, self.rec("build", to=110.0, end="done", result="pass", wall=10.0))
        s.close()
        self.assertEqual(self.rows("select secs from held order by n"), [(13.0,), (3.0,)])

    def test_long_rows_are_found_by_the_stretch_they_span(self):
        s = self.store()
        s.job("J-1", ("t", "x", ()), "t:x", "", 0.0)
        for n, (a, b) in enumerate(
            ((0.0, 9000.0), (4000.0, 4100.0), (4990.0, 5010.0), (5020.0, 5021.0), (5100.0, 5200.0)),
            1,
        ):
            s.begin(n, self.rec("u%d" % n, a, k=n), 1)
            s.end(n, self.rec("u%d" % n, a, k=n, to=b, end="done", result="pass", wall=b - a))
        s.close()
        got = self.storing.read(self.file, 5000.0, 5060.0, 99, 0)[0]
        self.assertEqual([r["unit"] for r in got], ["u3", "u4", "u1"])


class FirstPart(unittest.TestCase):
    """A `units` answer in parts: the levels and the jobs' rows come in the first alone
    (spec/monitor.md section 8a)."""

    def test_the_levels_and_the_jobs_come_once(self):
        from warden import past as history
        from warden.answers import Answers

        base = time.time() - 10
        p = history.Past(base)
        p.level(base, 4)
        p.job("J-1", "t:x", "", base)
        for i in range(history.PART + 1):
            p.begin(("unit", "J-1", i), base + 1, {"job": "J-1", "name": "t:x", "k": i, "w": 1})
            p.end(("unit", "J-1", i), base + 2, end="done")
        sent = []

        class Conns:
            def send(self, conn, msg, keep=False):
                sent.append(msg)

            def waiting(self, conn):
                return 0

        a = Answers(p, None, Conns(), lambda found: None)
        a.ask("c", {"t": "history", "key": "h", "what": "units", "from": base})
        while a.busy():
            a.parts()
        self.assertEqual(len(sent), 2)
        self.assertEqual(sent[0]["levels"], [[base, 4]])
        self.assertEqual(
            sent[0]["jobs"],
            [{"job": "J-1", "name": "t:x", "label": "", "came": base, "went": None}],
        )
        self.assertNotIn("levels", sent[1])
        self.assertNotIn("jobs", sent[1])
        self.assertEqual(len(sent[0]["units"]) + len(sent[1]["units"]), history.PART + 1)

    def test_the_levels_are_those_of_the_stretch(self):
        from warden.past import levels_in

        levels = [(10.0, 12), (20.0, 18), (30.0, None), (40.0, 12)]
        self.assertEqual(levels_in(levels, 25.0, 45.0), [[20.0, 18], [30.0, None], [40.0, 12]])
        self.assertEqual(levels_in(levels, 5.0, 15.0), [[10.0, 12]])
        self.assertEqual(levels_in(levels, 0.0, 5.0), [])

    def test_the_brake_and_the_load_are_given_with_the_levels(self):
        """Owner, 2026-12-20: the brake and the machine's load are kept, to be plotted. A level
        is (when, budget, brake on, lanes held back, busy processors of a sample)."""
        from warden import past as history

        levels = [
            (0.0, 4, False, 0, None),
            (10.0, 4, False, 0, 8.0),
            (20.0, 4, True, 3, 15.0),
            (25.0, 4, True, 1, None),
            (30.0, 4, False, 0, 12.0),
            (40.0, None, None, None, None),
        ]
        self.assertEqual(history.levels_in(levels, 5.0, 45.0), [[0.0, 4], [40.0, None]])
        self.assertEqual(
            history.brakes_in(levels, 5.0, 45.0),
            [
                [0.0, False, 0],
                [20.0, True, 3],
                [25.0, True, 1],
                [30.0, False, 0],
                [40.0, None, None],
            ],
        )
        self.assertEqual(
            history.busy_in(levels, 5.0, 45.0), [[10.0, 8.0], [20.0, 15.0], [30.0, 12.0]]
        )
        got = history.lanes([], levels, 0.0, 40.0, 10.0, 40.0)
        # Held back: none, none, 3 for 5 s and 1 for 5 s, none.
        self.assertEqual(got["held"], [0.0, 0.0, 2.0, 0.0])
        # Each sample covers the 10 s before it.
        self.assertEqual(got["busy"], [8.0, 15.0, 12.0, None])
        self.assertEqual(got["budget"], [4, 4, 4, 4])
        # A level of an older store has two members: no brake and no load there.
        old = history.lanes([], [(0.0, 4)], 0.0, 20.0, 10.0, 20.0)
        self.assertEqual((old["held"], old["busy"]), ([None, None], [None, None]))

    def test_a_sample_of_the_load_runs_on_from_the_one_before(self):
        # Samples are up to some 0.25 s more than 10 apart (the review of 0.33.0, LK-5; the owner,
        # 2026-12-30, "Join small gaps"). A gap of more than a second stays one.
        from warden import past as history

        levels = [(t, 4, False, 0, v) for t, v in ((10.0, 8.0), (20.2, 9.0), (31.4, 7.0))]
        got = history.lanes([], levels, 10.0, 10.2, 0.1, 40.0)
        self.assertEqual(got["busy"], [9.0, 9.0])
        got = history.lanes([], levels, 20.2, 21.4, 0.6, 40.0)
        self.assertEqual(got["busy"], [None, None])

    def test_a_units_answer_says_the_brake_and_the_load_in_its_first_part(self):
        from warden import past as history
        from warden.answers import Answers

        base = time.time() - 30
        p = history.Past(base)
        p.level(base, 4, False, 0)
        p.level(base + 5, 4, False, 0, 13.5)
        p.level(base + 6, 4, True, 2)
        sent = []

        class Conns:
            def send(self, conn, msg, keep=False):
                sent.append(msg)

            def waiting(self, conn):
                return 0

        a = Answers(p, None, Conns(), lambda found: None)
        a.ask("c", {"t": "history", "key": "h", "what": "units", "from": base})
        while a.busy():
            a.parts()
        self.assertEqual(sent[0]["levels"], [[base, 4]])
        self.assertEqual(sent[0]["brakes"], [[base, False, 0], [base + 6, True, 2]])
        self.assertEqual(sent[0]["busy"], [[base + 5, 13.5]])


class Past(WardenCase):
    """What ran, asked of Warden afterwards (spec/monitor.md section 8): Warden keeps a
    record of everything that held lanes, whether a monitor watches or not."""

    def ask(self, what="units", **more):
        from drover.monitor import history

        return history(self.pipe, what, **more)

    def test_drover_says_the_claude_session_it_was_started_from(self):
        # The owner, 2026-12-29: for the snapshots of what kept the machine busy (`causes.py`).
        class Causes:
            came = []

            def arrived(self, session):
                self.came.append(session)

            def look(self, brake):
                pass

            def stop(self):
                pass

        self.server.causes = Causes()
        for says, want in (("s-1", ["s-1"]), ("", []), ("x" * 201, [])):
            Causes.came = []
            with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=says):
                self.assertEqual(self.job("s", [self.stamp("s0", 0.1)])[0], 0)
            self.assertEqual(Causes.came, want)

    def test_what_ran_is_on_record_though_no_monitor_watched(self):
        t0 = time.time()
        code, rec, said = self.job("s", [self.stamp("s%d" % i, 0.3) for i in range(4)])
        self.assertEqual(code, 0, said)
        self.assertEqual(self.server.monitors.watchers, {})
        got = self.ask(start=t0)
        self.assertEqual((got["t"], got["what"], got["from"]), ("history", "units", t0))
        self.assertNotIn("more", got)
        self.assertLessEqual(got["since"], t0)
        self.assertLessEqual(got["to"], time.time())
        units = {r["unit"]: r for r in got["units"]}
        self.assertEqual(sorted(units), ["s0", "s1", "s2", "s3"])
        self.assertEqual(len({r["k"] for r in got["units"]}), 4)
        spans = self.spans()
        for name, r in units.items():
            self.assertEqual(
                (r["name"], r["end"], r["result"], r["w"], len(r["rows"])),
                ("t:s", "done", "pass", 1, 1),
                r,
            )
            self.assertTrue(r["job"].startswith("J-"), r)
            self.assertGreater(r["wall"], 0.25)
            # It held its lane from before it began until after it ended.
            self.assertLessEqual(r["from"], spans[name][0])
            self.assertGreaterEqual(r["to"], spans[name][1])
            self.assertLess(r["to"] - r["from"], r["wall"] + 1.0)
        # Three began at once on lanes 1 to 3; the fourth took a lane that came free.
        first = sorted(got["units"], key=lambda r: r["from"])
        self.assertEqual(sorted(r["rows"][0] for r in first[:3]), [1, 2, 3])
        # A stretch before any of it has nothing, and one that ends inside it has its part.
        self.assertEqual(self.ask(start=t0 - 60, end=t0)["units"], [])
        some = self.ask(end=first[3]["from"] - 0.001)["units"]
        self.assertEqual(sorted(r["unit"] for r in some), sorted(r["unit"] for r in first[:3]))

    def test_an_answer_says_the_budget_and_the_jobs_of_its_stretch(self):
        # So that a view that looks back draws the budget as it was, and the jobs that ran
        # then (the owner, 2026-12-18, "1a", "2a as recommended").
        t0 = time.time()
        self.assertEqual(self.job("s", [self.stamp("s0", 0.2)])[0], 0)
        got = self.ask(start=t0)
        (unit,) = got["units"]
        (row,) = got["jobs"]
        self.assertEqual((row["job"], row["name"]), (unit["job"], "t:s"))
        self.assertNotIn("warden", row)
        self.assertLessEqual(row["came"], unit["from"])
        self.assertGreaterEqual(row["went"], unit["to"])
        self.assertEqual(len(got["levels"]), 1)
        self.assertLessEqual(got["levels"][0][0], t0)
        self.assertEqual(got["levels"][0][1], self.budget)
        # A job that runs has no end yet.
        out = {}
        t = threading.Thread(target=lambda: out.update(r=self.job("r", [self.stamp("r0", 1.0)])))
        t.start()
        deadline = time.time() + 20
        while not any(u["name"] == "t:r" for u in self.ask()["units"]) and time.time() < deadline:
            time.sleep(0.05)
        (running,) = [j for j in self.ask()["jobs"] if j["name"] == "t:r"]
        self.assertIsNone(running["went"])
        t.join(30)
        self.assertEqual(out["r"][0], 0)

    def test_a_unit_that_still_runs_is_on_record_with_no_end(self):
        t = threading.Thread(target=lambda: self.job("r", [self.stamp("long", 1.5)]))
        t.start()
        seen, deadline = None, time.time() + 20
        while seen is None and time.time() < deadline and t.is_alive():
            got = self.ask()
            if got["units"]:
                seen = got["units"][0]
                state = self.state()
            time.sleep(0.05)
        t.join(60)
        self.assertIsNotNone(seen, "the unit was never on record while it ran")
        self.assertEqual((seen["unit"], seen["to"], seen["end"]), ("long", None, None))
        self.assertEqual(
            [(g["k"], g["rows"]) for g in state["jobs"][0]["grants"]], [(seen["k"], seen["rows"])]
        )
        after = self.ask()["units"]
        self.assertEqual(
            [(r["unit"], r["k"], r["from"], r["end"]) for r in after],
            [("long", seen["k"], seen["from"], "done")],
        )

    def test_a_long_answer_comes_in_parts(self):
        import warden.past

        part, warden.past.PART = warden.past.PART, 2
        self.addCleanup(setattr, warden.past, "PART", part)
        code, rec, said = self.job("p", [self.stamp("p%d" % i, 0.05) for i in range(5)])
        self.assertEqual(code, 0, said)
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        link.send({"t": "history", "key": 7, "what": "units"})
        parts = []
        while link.conn.poll(5.0):
            parts.append(json.loads(link.conn.recv_bytes().decode("utf-8")))
            if not parts[-1].get("more"):
                break
        self.assertEqual(
            [(m["t"], m["key"], len(m["units"]), m.get("more", False)) for m in parts],
            [("history", 7, 2, True), ("history", 7, 2, True), ("history", 7, 1, False)],
        )
        self.assertEqual(
            sorted(r["unit"] for m in parts for r in m["units"]), ["p%d" % i for i in range(5)]
        )
        self.assertEqual(self.server.answers.asked, {})

    def test_a_grant_s_events_and_its_record_have_the_same_times(self):
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        link.send({"t": "watch", "v": "0.13", "every": 0.1})
        events = []
        code, rec, said = self.job("e", [self.stamp("e%d" % i, 0.2) for i in range(4)])
        self.assertEqual(code, 0, said)
        while not any(ev["e"] == "job" and "gone" in ev for ev in events) and link.conn.poll(5.0):
            events += json.loads(link.conn.recv_bytes().decode("utf-8")).get("events") or []
        went = {ev["k"]: ev["at"] for ev in events if ev["e"] == "go"}
        done = {ev["k"]: ev["at"] for ev in events if ev["e"] == "done"}
        units = self.ask()["units"]
        self.assertEqual(len(units), 4)
        self.assertEqual(
            {r["k"]: (r["from"], r["to"]) for r in units}, {k: (went[k], done[k]) for k in went}
        )

    def test_a_request_that_is_not_understood_is_refused_with_its_key(self):
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        no = link.ask({"t": "history", "key": "k1", "what": "cases"})
        self.assertEqual((no["t"], no["key"]), ("no", "k1"))
        self.assertIn("`units`, `lanes` or `causes`", no["why"])
        no = link.ask({"t": "history", "key": "k2", "what": "units", "from": "noon"})
        self.assertEqual((no["t"], no["key"]), ("no", "k2"))

    def test_status_prints_what_ran(self):
        import io

        from drover.__main__ import past

        code, rec, said = self.job("t", [self.stamp("t0", 0.1)])
        self.assertEqual(code, 0, said)
        out = io.StringIO()
        self.assertEqual(past(1, out=out, pipe=self.pipe), 0)
        lines = out.getvalue().splitlines()
        self.assertRegex(lines[0], r"^warden: 1 record\(s\) of what ran from ")
        self.assertRegex(
            lines[1], r"^  \d\d:\d\d:\d\d  J-\d+  t:t  t0  \(lane 1\)  \d+\.\d s  pass$"
        )
        out = io.StringIO()
        self.assertEqual(past(1, True, out=out, pipe=self.pipe), 0)
        self.assertEqual(json.loads(out.getvalue())["units"][0]["unit"], "t0")
        # A Warden that refuses the request: status says why.
        on = self.server._on

        def older(conn, msg):
            if msg and msg.get("t") == "history":
                self.server._send(conn, {"t": "no", "why": "say `hello` first"})
            else:
                on(conn, msg)

        self.server._on = older
        out = io.StringIO()
        self.assertEqual(past(1, out=out, pipe=self.pipe), 3)
        self.assertIn("Warden does not answer that: say `hello` first", out.getvalue())


class Times(unittest.TestCase):
    """How long a unit takes and when a job is expected to end (`warden/times.py`), with no
    Warden."""

    def test_the_expected_time_is_the_middle_one_of_the_last_ten_passing_runs(self):
        from warden.times import Times

        t = Times()
        self.assertIsNone(t.of("a"))
        for wall in (5.0, 1.0, 3.0):
            t.passed("a", wall)
        self.assertEqual(t.of("a"), (3.0, 5.0))
        t.passed("a", 2.0)  # of four, between the two in the middle
        self.assertEqual(t.of("a"), (2.5, 5.0))
        for wall in (None, "3", True, -1.0):
            t.passed("a", wall)  # no time at all: not counted
        self.assertEqual(len(t.walls["a"]), 4)
        for _ in range(10):
            t.passed("a", 7.0)  # the ten newest are all that count
        self.assertEqual(t.of("a"), (7.0, 7.0))

    def test_above_the_most_names_the_one_longest_without_a_run_goes(self):
        from warden.times import Times

        t = Times(names=2)
        t.passed("a", 1.0)
        t.passed("b", 2.0)
        self.assertEqual(t.of("a"), (1.0, 1.0))
        t.passed("a", 3.0)
        t.passed("c", 4.0)
        self.assertEqual((t.of("a"), t.of("b"), t.of("c")), ((2.0, 3.0), None, (4.0, 4.0)))

    def test_a_job_s_parameters_are_part_of_what_its_units_are_known_by(self):
        from warden.times import key

        self.assertEqual(
            key({"project": "p", "job": "j", "params": {"tier": "slow", "cc": None}}),
            ("p", "j", (("cc", "None"), ("tier", "slow"))),
        )
        self.assertEqual(key({"project": "p", "job": "j"}), ("p", "j", ()))
        self.assertNotEqual(
            key({"project": "p", "job": "j", "params": {"tier": "fast"}}),
            key({"project": "p", "job": "j", "params": {"tier": "slow"}}),
        )

    def test_a_unit_with_no_run_on_record_has_what_its_list_expected(self):
        from warden.times import Times, shown

        t = Times()
        job = ("p", "j", ())
        t.passed(job + ("ran",), 4.0)
        t.passed(job + ("both",), 6.0)
        listed = {
            "ran": {"w": 1},
            "both": {"expect": 60},
            "said": {"expect": 40},
            "neither": {"w": 2},
            "odd": {"expect": "long"},
        }
        self.assertEqual(
            shown(t, job, listed, ["ran", "both", "said", "neither", "odd", "new"]),
            {"ran": [4.0, 4.0], "both": [6.0, 6.0], "said": [40, None]},
        )
        # Another job's runs of the same names say nothing of this job's.
        self.assertEqual(shown(t, ("p", "other", ()), listed, ["ran"]), {})

    def test_a_job_s_expected_end_is_the_work_left_over_its_lanes(self):
        from warden.times import end

        # 30 lane-seconds wait and 6 more are left of what runs, on three lanes.
        self.assertEqual(
            end([(10.0, 1), (10.0, 2)], [(8.0, 9.0, 1, 2.0)], 3, True), (30.0, 12.0, 0)
        )
        # Never less than the longest unit left.
        self.assertEqual(end([(2.0, 1)], [(60.0, None, 1, 10.0)], 4, True), (2.0, 50.0, 0))
        # A unit that has run longer than expected is reckoned by the longest of its runs.
        self.assertEqual(end([], [(40.0, 51.0, 1, 39.0)], 1, True), (0.0, 1.0, 0))
        self.assertEqual(end([], [(40.0, 51.0, 1, 41.0)], 1, True), (0.0, 10.0, 0))
        self.assertEqual(end([(4.0, 1)], [(40.0, 51.0, 2, 41.0)], 3, True), (4.0, 10.0, 0))
        # Past that too, or with no run on record, it has nothing left, and is not owed any.
        self.assertEqual(end([(4.0, 1)], [(3.0, 5.0, 1, 9.0)], 1, True), (4.0, 4.0, 0))
        self.assertEqual(end([(4.0, 1)], [(3.0, None, 1, 9.0)], 1, True), (4.0, 4.0, 0))
        # A unit of unknown time is counted as that, and adds nothing.
        self.assertEqual(
            end([(4.0, 1), (4.0, 1), (None, 1)], [(None, None, 2, 1.0)], 4, True), (8.0, 4.0, 2)
        )
        # No end is said while a process has not listed, while the job has no lane, or
        # when nothing is known.
        self.assertEqual(end([(4.0, 1)], [], 1, False), (4.0, None, 0))
        self.assertEqual(end([(4.0, 1)], [], 0, True), (4.0, None, 0))
        self.assertEqual(end([(None, 1)], [(None, None, 1, 0.5)], 1, True), (0.0, None, 2))
        self.assertEqual(end([], [], 1, True), (0.0, None, 0))

    def test_a_monitor_is_told_the_times_that_changed_and_those_that_went(self):
        from drover.monitor import apply
        from warden.watch import _queue, squeeze

        def units(**times):
            return {
                "listed": 3,
                "final": True,
                "done": 0,
                "dropped": 0,
                "offered": [],
                "held": ["a", "b", "c"],
                "unlisted": [],
                "times": times,
            }

        old = {"id": "J-1", "done": 0, "units": units(a=[1.0, 2.0], b=[3.0, None])}
        new = {"id": "J-1", "done": 1, "units": units(b=[3.5, 4.0], c=[9.0, 9.0])}
        ev = _queue(old, new)
        self.assertEqual(
            ev, {"done": 1, "units": {"times": {"b": [3.5, 4.0], "c": [9.0, 9.0], "a": None}}}
        )
        state = {"at": 1.0, "jobs": [json.loads(json.dumps(old))], "services": []}
        apply(state, dict(json.loads(json.dumps(ev)), e="queue", job="J-1", at=1.0))
        self.assertEqual(state["jobs"][0]["units"], new["units"])
        # Two such events of one batch are one, with the times of both.
        one = squeeze(
            [
                {"e": "queue", "job": "J-1", "units": {"times": {"a": [1.0, 1.0], "b": None}}},
                {"e": "queue", "job": "J-1", "units": {"done": 2, "times": {"b": [2.0, 2.0]}}},
            ]
        )
        self.assertEqual(
            one,
            [
                {
                    "e": "queue",
                    "job": "J-1",
                    "units": {"done": 2, "times": {"a": [1.0, 1.0], "b": [2.0, 2.0]}},
                }
            ],
        )
        # An event stays as it was sent, whatever it and the events after it change.
        events = [
            {
                "e": "job",
                "job": "J-2",
                "id": "J-2",
                "for": 2.0,
                "at": 3.0,
                "grants": [{"k": 1, "unit": "a", "rows": [1], "for": 2.0}],
                "units": units(a=[1.0, 1.0]),
            },
            {
                "e": "queue",
                "job": "J-2",
                "at": 3.0,
                "units": {"out": ["a"], "times": {"a": None, "b": [2.0, 2.0]}},
            },
            {"e": "service", "key": "s", "name": "s", "for": 1.0, "at": 3.0},
        ]
        sent = json.loads(json.dumps(events))
        for ev in events:
            apply(state, ev)
        self.assertEqual(events, sent)
        self.assertEqual(state["jobs"][1]["units"]["times"], {"b": [2.0, 2.0]})
        # A state from a Warden that says no times gets none by an event without them.
        bare = {"at": 1.0, "services": [], "jobs": [{"id": "J-1", "units": {"held": ["a"]}}]}
        apply(bare, {"e": "queue", "job": "J-1", "units": {"out": ["a"]}, "at": 1.0})
        self.assertEqual(bare["jobs"][0]["units"], {"held": []})


class Expected(WardenCase):
    """A unit's expected time and a job's expected end, from what ran under this Warden
    (topics/history-store.md sections 4 and 5). They are shown and decide nothing."""

    def seen(self, name, processes, until, **header):
        """Run a job, and return the first state in which `until(job)` held, or None, and
        the job's result."""
        got = []
        t = threading.Thread(target=lambda: got.append(self.job(name, processes, **header)))
        states = watched(self, lambda s: bool(s["jobs"]) and until(s["jobs"][0]), t)
        last = states[-1] if states else None
        return (last if last and last["jobs"] and until(last["jobs"][0]) else None), got[0]

    def test_a_second_run_has_the_times_of_the_first(self):
        from drover.link import status_text

        procs = [self.stamp(n, 0.6) for n in "abc"] + [self.stamp("late", 0.6, after=["a"])]

        def until(j):
            return j["lanes"] == 3 and bool(j["units"]) and j["units"]["held"] == ["late"]

        first, (code, rec, said) = self.seen("x", procs, until)
        self.assertEqual(code, 0, said)
        walls = {u["name"]: u["wall"] for u in rec["units"]}
        self.assertIsNotNone(first, "the first run was never seen with three units running")
        job = first["jobs"][0]
        # Nothing has run under this Warden, and no list expects anything.
        self.assertEqual(
            (job["units"]["times"], job["expected"]), ({}, {"at": None, "left": 0.0, "unknown": 4})
        )
        self.assertNotIn("expected to end", "\n".join(status_text(first)))
        # Warden may read the last `done` a moment after the run has ended.
        end = time.time() + 10
        while len(self.server.times.walls) < 4 and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(sorted(k[3] for k in self.server.times.walls), ["a", "b", "c", "late"])
        second, (code, rec, said) = self.seen("x", procs, until)
        self.assertEqual(code, 0, said)
        self.assertIsNotNone(second, "the second run was never seen with three units running")
        job = second["jobs"][0]
        times = job["units"]["times"]
        self.assertEqual(sorted(times), ["a", "b", "c", "late"])
        for name, (mid, longest) in times.items():
            # One run each: the middle one and the longest are that run's wall time, as the
            # first run's record has it; not a fixed bound, which a stalled machine overran
            # (8.9 s for a unit of 0.6 s, bootstrap/kept/20261227-152847-40440).
            self.assertEqual(mid, longest, name)
            self.assertGreater(mid, 0.55, name)
            self.assertAlmostEqual(mid, walls[name], delta=0.002, msg=name)
        self.assertEqual(job["expected"]["unknown"], 0)
        # The expected end, and how `status` says it, are tested on a set clock
        # (`test_warden_clock.Expected`).
        # Both runs are on record under one name each, once Warden has read the last `done`.
        end = time.time() + 10
        while (
            len(self.server.times.walls.get(("t", "x", (), "late"), ())) < 2 and time.time() < end
        ):
            time.sleep(0.02)
        self.assertEqual(
            {k: len(v) for k, v in self.server.times.walls.items()},
            {("t", "x", (), n): 2 for n in ("a", "b", "c", "late")},
        )

    def test_a_run_that_fails_is_not_counted_and_a_parameter_makes_another_name(self):
        py = [sys.executable, "-c"]
        path = self.write(
            "f",
            [
                self.stamp("ok", 0.1),
                {"name": "bad", "run": py + ["import sys; sys.exit(3)"], "plain": True},
            ],
            params={"tier": "fast"},
        )
        for i, params in enumerate((None, {"tier": "slow"})):
            said = []
            code = run(
                path,
                params=params,
                logs=os.path.join(self.dir, "f", "logs%d" % i),
                say=said.append,
                warden=self.pipe,
            )
            self.assertEqual(code, 1, said)
        self.assertEqual(
            sorted(self.server.times.walls),
            [("t", "f", (("tier", "fast"),), "ok"), ("t", "f", (("tier", "slow"),), "ok")],
        )

    def test_a_monitor_that_applies_the_batches_has_the_times_too(self):
        import warden.watch
        from drover.monitor import apply

        least, warden.watch.LEAST = warden.watch.LEAST, 0.0
        self.addCleanup(setattr, warden.watch, "LEAST", least)
        procs = [self.stamp("w%d" % i, 0.3) for i in range(5)] + [
            self.stamp("then", 0.1, after=["w0"])
        ]
        code, rec, said = self.job("w", procs)
        self.assertEqual(code, 0, said)
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        link.send({"t": "watch", "v": "0.13", "every": 0.1})
        self.assertTrue(link.conn.poll(5.0))
        state = json.loads(link.conn.recv_bytes().decode("utf-8"))
        told, send = {}, self.server.conns.send

        def note(conn, obj, keep=False):
            if obj.get("t") == "events" and conn in self.server.monitors.watchers:
                told[obj["seq"]] = json.loads(json.dumps(self.server.monitors.said))
            send(conn, obj, keep)

        self.server.conns.send = note
        job = threading.Thread(target=self.job, args=("w", procs))
        job.start()
        began, seq, events, ends = time.time(), state["seq"], [], set()
        deadline = time.time() + 60
        while time.time() < deadline and (job.is_alive() or state["jobs"]):
            if not link.conn.poll(1.0):
                continue
            msg = json.loads(link.conn.recv_bytes().decode("utf-8"))
            self.assertEqual((msg["t"], msg["seq"]), ("events", seq + 1))
            seq = msg["seq"]
            for ev in msg["events"]:
                events.append(ev)
                apply(state, ev)
            self.assertEqual(
                plain(state), plain(told[seq]), "after batch %d: %r" % (seq, msg["events"])
            )
            for j in state["jobs"]:
                if j["expected"] and j["expected"]["at"] is not None:
                    ends.add(j["expected"]["at"])
        job.join(60)
        self.assertEqual(state["jobs"], [])
        times = {}
        for ev in events:
            if ev["e"] == "queue" and isinstance(ev.get("units"), dict):
                for name, t in (ev["units"].get("times") or {}).items():
                    times.setdefault(name, []).append(t)
        # Each unit's time was said when it was listed, and taken away when it was over;
        # the last ones go with their job, which no event about its queue follows.
        self.assertEqual(sorted(times), ["then"] + ["w%d" % i for i in range(5)])
        for name, said in times.items():
            self.assertIsNotNone(said[0], name)
        self.assertGreaterEqual(sum(1 for said in times.values() if said[-1] is None), 3)
        self.assertTrue(ends, "no expected end was ever said")
        # None lies before the job came, or further ahead of its end than all its work is long by
        # the first run. How far they lie apart goes by how long the units took: on a full
        # machine that was 21 s (2026-12-19).
        self.assertGreater(min(ends), began - 2.0)
        self.assertLess(max(ends), time.time() + sum(u["wall"] for u in rec["units"]) + 2.0)


class Stopping(WardenCase):
    budget = 4

    def test_stop_lets_the_jobs_finish_and_takes_no_new_one(self):
        from warden.server import ask

        # A Warden in a process of its own: when it stops, its pipe's name is free again,
        # which it is not while this test's process has had it open.
        self.server.stop()
        self.pipe += "-stopping"
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE))
        old = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "warden",
                "--pipe",
                self.pipe,
                "--temp",
                os.path.join(self.dir, "old"),
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.addCleanup(old.stdout.close)
        self.addCleanup(lambda: old.poll() is None and old.kill())
        self.assertTrue(self.until(lambda: self.state()))
        out = {}
        t = threading.Thread(
            target=lambda: out.update(
                a=self.job("a", [self.stamp("a0", 1.5), self.stamp("a1", 0.2, after=["a0"])])
            )
        )
        t.start()
        self.assertTrue(self.until(lambda: self.state()["jobs"]))
        got = ask(self.pipe, {"t": "drain"})
        self.assertEqual((got["t"], got["jobs"]), ("draining", 1))
        self.assertTrue(self.state()["draining"])
        # A `hello` is refused, and says why.
        link = Link.connect(self.pipe)
        try:
            no = link.ask({"t": "hello", "v": "1", "project": "t", "job": "x"})
        finally:
            link.close()
        self.assertEqual(no["t"], "no")
        self.assertIn("is stopping and takes no new job", no["why"])
        # A run that arrives now waits until this Warden has gone, starts a new one outside
        # the app, and runs under that. The job under way goes on to its end meanwhile, with
        # the unit it had not started yet.
        try:
            code, rec, said = self.job("b", [self.stamp("b0", 0.1)])
            t.join(60)
            self.assertEqual(out["a"][0], 0, out["a"][2])
            self.assertEqual(
                {u["name"]: u["result"] for u in out["a"][1]["units"]}, {"a0": "pass", "a1": "pass"}
            )
            self.assertEqual(old.wait(10), 0)  # with its last job gone it stopped
            with open(os.path.join(self.dir, "old") + ".log", encoding="utf-8") as f:
                self.assertIn("has no job left and stops", f.read())
            self.assertEqual(code, 0, said)
            self.assertTrue(
                any("is stopping, with 1 job(s) to finish; waiting" in s for s in said), said
            )
            self.assertTrue(any("starting one in the background" in s for s in said), said)
            self.assertGreater(self.spans()["b0"][0], self.spans()["a1"][1])
            new = self.state()
            self.assertNotEqual(new["pid"], old.pid)
            self.assertFalse(new["draining"])
        finally:
            subprocess.run(
                [sys.executable, "-m", "warden", "--pipe", self.pipe, "--abort"],
                env=dict(os.environ, PYTHONPATH=os.path.dirname(HERE)),
                capture_output=True,
                timeout=60,
            )
            time.sleep(0.5)

    def until(self, test, within=10.0):
        deadline = time.time() + within
        while time.time() < deadline:
            try:
                if test():
                    return True
            except Exception:
                pass
            time.sleep(0.1)
        return False


@unittest.skipUnless(os.name == "nt", "named pipes")
class Impersonation(unittest.TestCase):
    """Whoever listens on Warden's pipe may not act as who connects (the review of 0.21.2, WP-1)."""

    def level(self, talk):
        """What a listener gets by impersonating a client that does `talk(pipe)`: 1, it may
        learn who the client is; 2, it may act as them."""
        import ctypes
        from ctypes import wintypes
        from multiprocessing.connection import Listener

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        a = ctypes.WinDLL("advapi32", use_last_error=True)
        k.GetCurrentThread.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        a.ImpersonateNamedPipeClient.argtypes = [wintypes.HANDLE]
        a.OpenThreadToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.BOOL,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        a.GetTokenInformation.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        pipe = new_pipe(self)
        listener = Listener(pipe, "AF_PIPE")
        client = threading.Thread(target=talk, args=(pipe,), daemon=True)
        client.start()
        conn = listener.accept()
        try:
            self.assertEqual(json.loads(conn.recv_bytes().decode("utf-8"))["t"], "watch")
            token, level, size = wintypes.HANDLE(), wintypes.DWORD(), wintypes.DWORD()
            self.assertTrue(a.ImpersonateNamedPipeClient(conn.fileno()), ctypes.get_last_error())
            try:
                # TOKEN_QUERY, opened as this process and not as the client.
                opened = a.OpenThreadToken(k.GetCurrentThread(), 8, True, ctypes.byref(token))
                error = ctypes.get_last_error()
            finally:
                self.assertTrue(a.RevertToSelf())
            self.assertTrue(opened, error)
            try:
                self.assertTrue(
                    a.GetTokenInformation(  # TokenImpersonationLevel
                        token, 9, ctypes.byref(level), ctypes.sizeof(level), ctypes.byref(size)
                    )
                )
            finally:
                k.CloseHandle(token)
            conn.send_bytes(b'{"t": "state", "pid": 1}')
            client.join(10)
            return level.value
        finally:
            conn.close()
            listener.close()

    def test_drover_lets_a_listener_learn_who_it_is_and_no_more(self):
        got = []

        def talk(pipe):
            link = Link.connect(pipe)
            try:
                got.append(link.ask({"t": "watch", "once": True}))
            finally:
                link.close()

        self.assertEqual(self.level(talk), 1)
        self.assertEqual(got, [{"t": "state", "pid": 1}])

    def test_so_does_a_question_of_warden_s_own_commands(self):
        import lanebase

        got = []
        self.assertEqual(
            self.level(lambda pipe: got.append(lanebase.ask(pipe, {"t": "watch", "once": True}))), 1
        )
        self.assertEqual(got, [{"t": "state", "pid": 1}])


class Swapping:
    """What the tests of a swap share."""

    def setUp(self):
        super().setUp()
        self.said = []

    def hold(self, name, **more):
        """A unit that runs until `self.let(name)`."""
        run = [sys.executable, "-c", HOLD, self.times, name, os.path.join(self.dir, name)]
        return self.needing(dict({"name": name, "plain": True, "run": run}, **more))

    def stamp(self, name, secs=0.4, **more):
        return self.needing(super().stamp(name, secs, **more))

    @staticmethod
    def needing(process):
        if "needs" in process:
            process["defaults"] = {"needs": process.pop("needs")}
        return process

    def let(self, name):
        open(os.path.join(self.dir, name), "w").close()

    def begun(self, *names):
        def all_there():
            there = {f.split(" ", 2)[2] for f in os.listdir(self.times) if " + " in f}
            return there.issuperset(names)

        self.wait(all_there)

    def wait(self, test, within=20.0):
        deadline = time.time() + within
        while not test():
            self.assertLess(time.time(), deadline, "\n".join(self.log[-30:] + self.said[-30:]))
            time.sleep(0.02)

    def start(self, name, processes, **header):
        """Run a job in a thread of its own. Returns a function that waits for its end."""
        out = []
        path = self.write(name, processes, **header)

        def job():
            said = []

            def say(line):
                said.append(line)
                self.said.append("%s: %s" % (name, line))

            logs = os.path.join(self.dir, name, "logs")
            code = run(path, logs=logs, say=say, warden=self.pipe)
            with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
                out.append((code, json.load(f), said))

        t = threading.Thread(target=job)
        t.start()

        def end():
            t.join(60)
            self.assertFalse(t.is_alive(), "\n".join(self.log[-30:]))
            return out[0]

        self.addCleanup(t.join, 30)
        return end

    def make(self, options):
        return Server(
            self.pipe,
            Settings(budget=options["budget"]),
            say=self.log.append,
            grace=options["grace"],
            root=options["root"],
            store=options["store"],
        )

    def swap(self, make=None):
        """Another Warden takes over, and is this test's from then on."""
        from warden.swap import take_over

        old, thread = self.server, self.thread
        self.server = take_over(self.pipe, make or self.make)
        self.thread = threading.Thread(target=self.server.serve, daemon=True)
        self.thread.start()
        thread.join(10)
        self.assertFalse(thread.is_alive(), "the first Warden did not leave")
        self.assertIsNot(old, self.server)

    def settled(self):
        self.wait(lambda: not self.server.swap.expected and self.server.swap.began is None)

    def entry(self, name):
        (job,) = [j for j in self.state()["jobs"] if j["name"] == "t:" + name]
        return job


class Swaps(Swapping, WardenCase):
    """Another Warden takes over while jobs run (topics/replace-under-jobs.md section 4). Both are
    in this process, with a pipe, real Drovers and real units."""

    budget = 3

    def test_what_runs_goes_on_and_what_it_holds_stays_its_own(self):
        r = {"resources": [{"name": "r", "scope": "machine"}]}
        a = self.start("a", [self.hold("a1", needs=["r"]), self.hold("a2")], **r)
        self.begun("a1", "a2")
        b = self.start("b", [self.stamp("b1", 0.1, needs=["r"]), self.hold("b2")], **r)
        self.begun("b2")
        was = {n: self.entry(n) for n in "ab"}
        self.swap()
        self.settled()
        now = {n: self.entry(n) for n in "ab"}
        for n in "ab":
            for what in ("id", "pid", "running", "lanes", "temp", "welcomed"):
                self.assertEqual(now[n][what], was[n][what], (n, what))
            self.assertGreaterEqual(now[n]["for"], was[n]["for"])
        self.assertEqual(self.state()["used"], 3)
        # A lane comes free, and `b1` still waits for what `a1` holds of the first Warden's.
        self.let("a2")
        self.wait(lambda: self.entry("a")["lanes"] == 1)
        time.sleep(0.5)
        self.assertEqual(self.entry("b")["running"], ["b2"])
        self.let("a1")
        self.wait(lambda: "b1" in self.spans())
        self.let("b2")
        for code, rec, said in (a(), b()):
            self.assertEqual(code, 0, said)
            self.assertEqual((rec["errors"], rec["warnings"]), ([], []))
            self.assertTrue(any("another Warden has taken over" in s for s in said), said)
        # HOLD writes no end: `a1` ended after it was let go of, which is after this.
        self.assertGreater(
            self.spans()["b1"][0], os.path.getmtime(os.path.join(self.dir, "a1")) - 0.05
        )

    def test_ports_asked_for_stay_the_job_s_and_more_are_given(self):
        end = self.start("a", [asks(self.times, -1, 2, "u1", "u2")])
        first = os.path.join(self.times, "u1")
        self.wait(lambda: os.path.exists(first))
        with open(first) as f:
            mine = json.load(f)
        was = self.server.ports
        self.assertEqual(sorted(was), sorted(mine))
        self.swap()
        self.settled()
        self.assertEqual(self.server.ports, was)
        self.assertIsNot(self.server.ports, was)
        open(os.path.join(self.times, "go"), "w").close()
        code, rec, said = end()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), said)
        self.assertEqual([u["result"] for u in rec["units"]], ["pass", "pass"], said)
        self.wait(lambda: not self.server.ports)

    def test_what_a_job_holds_for_its_run_it_still_holds(self):
        r = {"resources": [{"name": "r", "scope": "machine"}]}
        a = self.start("a", [self.hold("a1")], needs=["r"], **r)
        self.begun("a1")
        b = self.start("b", [self.stamp("b1", 0.1)], needs=["r"], **r)
        self.wait(lambda: len(self.state()["jobs"]) == 2)
        self.swap()
        self.settled()
        # `b` waits to begin: it has come anew, and is as old as it was.
        self.wait(lambda: len(self.state()["jobs"]) == 2)
        time.sleep(0.5)
        self.assertFalse(self.entry("b")["welcomed"])
        self.assertEqual(self.entry("b")["wait"], {"for": "r", "holder": "t:a"})
        self.let("a1")
        for code, _, said in (a(), b()):
            self.assertEqual(code, 0, said)

    def test_a_tree_s_lock_file_is_held_through_it(self):
        path = os.path.join(self.dir, "x.lock")
        a = self.start(
            "a",
            [self.hold("a1")],
            version="0.34",
            needs=[{"tree": self.dir, "lock": "x.lock"}],
        )
        self.begun("a1")
        self.assertIsNone(self.lock_byte(path))
        self.swap()
        self.settled()
        self.assertIsNone(self.lock_byte(path))
        self.let("a1")
        code, _, said = a()
        self.assertEqual(code, 0, said)
        f = self.lock_byte(path)
        self.assertTrue(f)
        f.close()

    def test_units_that_end_while_no_warden_is_there_are_over(self):
        # The second takes a while to come: `a1` ends meanwhile, and `a2`, which follows it and
        # needs what it held, starts once the other Warden has the job.
        def slow(options):
            self.let("a1")
            self.wait(lambda: not alive(pid))
            time.sleep(0.5)
            return self.make(options)

        r = {"resources": [{"name": "r", "scope": "machine"}]}
        a = self.start(
            "a",
            [self.hold("a1", needs=["r"]), self.hold("a2", needs=["r"], after=["a1"])],
            **r,
        )
        self.begun("a1")
        pid = self.child_of("a1")
        self.swap(slow)
        self.begun("a2")
        self.settled()
        job = self.entry("a")
        self.assertEqual((job["running"], job["done"], job["lanes"]), (["a2"], 1, 1))
        self.assertEqual(job["units"]["done"], 1)
        self.let("a2")
        code, rec, said = a()
        self.assertEqual(code, 0, said)
        self.assertEqual([u["result"] for u in rec["units"]], ["pass", "pass"])

    def child_of(self, name):
        """The process of the unit `name`, by its command line."""
        out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Where-Object "
                "{ $_.CommandLine -like '*" + os.path.join(self.dir, name) + "*' } | "
                "ForEach-Object { $_.ProcessId }",
            ],
            capture_output=True,
            text=True,
        ).stdout.split()
        self.assertTrue(out)
        return int(out[0])

    def service(self):
        """A service that writes its pid to a file and runs until its input closes: its
        declaration, and the file."""
        pids = os.path.join(self.dir, "svc")
        code = (
            "import os, sys; open(sys.argv[1], 'a').write('%d ' % os.getpid()); "
            "print('is listening', flush=True); sys.stdin.read()"
        )
        svc = {
            "name": "svc",
            "scope": "machine",
            "version": "1",
            "run": [sys.executable, "-c", code, pids],
            "ready": {"line": "is listening"},
        }
        return svc, pids

    def test_a_job_that_waited_to_begin_does_not_keep_a_service_after_a_swap(self):
        # The review of 0.29.0, WK-1: `b` is the service's user while it waits for what `a` holds
        # for its run, and is not on the list the other Warden is given: it comes anew, with an
        # id of its own, and the old id held the service for ever.
        svc, pids = self.service()
        r = {"resources": [{"name": "r", "scope": "machine"}]}
        a = self.start("a", [self.hold("a1")], needs=["r"], services=[svc], **r)
        self.begun("a1")
        b = self.start("b", [self.stamp("b1", 0.1)], needs=["r"], services=[svc], **r)
        self.wait(lambda: len(self.state()["services"][0]["users"]) == 2)
        self.assertFalse(self.entry("b")["welcomed"])
        self.swap()
        self.settled()
        self.wait(lambda: len(self.state()["jobs"]) == 2)
        self.let("a1")
        for code, _, said in (a(), b()):
            self.assertEqual(code, 0, said)
        self.wait(lambda: self.state()["services"][0]["users"] == [])
        self.wait(lambda: not alive(int(text(pids))))

    def test_a_service_is_kept_with_its_job(self):
        svc, pids = self.service()
        a = self.start("a", [self.hold("a1")], services=[svc])
        self.begun("a1")
        self.swap()
        self.settled()
        (s,) = self.state()["services"]
        self.assertEqual((s["users"], s["state"]), ([self.entry("a")["id"]], "ready"))
        self.assertTrue(alive(int(text(pids))))
        b = self.start("b", [self.hold("b1")], services=[svc])  # another job joins it
        self.begun("b1")
        self.let("a1")
        self.assertEqual(a()[0], 0)
        self.assertTrue(alive(int(text(pids))))
        self.let("b1")
        self.assertEqual(b()[0], 0)
        self.wait(lambda: not alive(int(text(pids))))
        self.assertEqual(len(text(pids).split()), 1)  # it was started once

    def test_a_warden_that_dies_in_the_swap_leaves_its_jobs_and_services_to_the_other(self):
        # The review of 0.29.0, WK-6: the first dies once the other has said `taken`, before
        # `gone` reaches it. Its own handles went with it; the other took that for its going
        # back and let go of its own too, and every service and job was lost.
        from warden import swap

        svc, pids = self.service()
        a = self.start("a", [self.hold("a1")], services=[svc])
        self.begun("a1")
        first = self.server

        def dies(conn, msg):  # its handles go, and so does it, with no `gone`
            first.services.let_go()
            first.swap.over = True

        first.swap.said = dies
        # Both are this process: whether the first has died is the one thing said for it.
        died = mock.patch.object(
            swap, "_died", lambda server, handle: handle is not None, create=True
        )
        died.start()
        self.addCleanup(died.stop)
        self.swap()
        self.settled()
        self.assertTrue(any("died in the swap" in x for x in self.log), self.log[-10:])
        (s,) = self.state()["services"]
        self.assertEqual((s["users"], s["state"]), ([self.entry("a")["id"]], "ready"))
        self.assertTrue(alive(int(text(pids))))
        self.let("a1")
        code, _, said = a()
        self.assertEqual(code, 0, said)
        self.wait(lambda: not alive(int(text(pids))))
        self.assertEqual(len(text(pids).split()), 1)  # it was started once

    def test_a_warden_that_goes_back_after_taken_keeps_its_services(self):
        # Its link ends with no `gone`, as a dead one's does, but it lives: the other refuses, and
        # lets go of what it took (WK-6).
        from warden import swap

        self.addCleanup(setattr, swap, "DIED", swap.DIED)
        swap.DIED = 0.3
        svc, pids = self.service()
        a = self.start("a", [self.hold("a1")], services=[svc])
        self.begun("a1")
        first = self.server
        first.swap.said = lambda conn, msg: first.swap.back("a test goes back")
        with self.assertRaisesRegex(swap.Refused, "gone back on it"):
            swap.take_over(self.pipe, self.make)
        self.settled()
        self.assertIs(self.server, first)
        (s,) = self.state()["services"]
        self.assertEqual(s["state"], "ready")
        self.assertTrue(alive(int(text(pids))))
        self.let("a1")
        code, _, said = a()
        self.assertEqual(code, 0, said)
        self.wait(lambda: not alive(int(text(pids))))

    def test_whether_the_first_has_died_is_told_by_its_process(self):
        from warden import swap

        self.addCleanup(setattr, swap, "DIED", swap.DIED)
        swap.DIED = 0.3
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        procs = Processes()
        handle = procs.open(child.pid)
        self.addCleanup(procs.close, handle)
        server = mock.Mock(procs=procs)
        self.assertFalse(swap._died(server, handle))
        self.assertFalse(swap._died(server, None))
        child.kill()
        self.assertTrue(swap._died(server, handle))

    def test_a_job_s_folder_is_kept_though_nothing_in_it_is_open(self):
        path = os.path.join(self.dir, "a", "note")
        os.makedirs(os.path.dirname(path))
        code = (
            "import os, sys, time\n"
            "f = os.path.join(sys.argv[1], 'kept')\n"
            "open(f, 'w').close(); open(sys.argv[2], 'w').close()\n"
            "while not os.path.exists(sys.argv[3]): time.sleep(0.02)\n"
            "sys.exit(0 if os.path.exists(f) else 1)"
        )
        go = os.path.join(self.dir, "go")
        a = self.start(
            "a",
            [
                {
                    "name": "u",
                    "plain": True,
                    "run": [sys.executable, "-c", code, "{jobdir}", path, go],
                }
            ],
        )
        self.wait(lambda: os.path.exists(path))
        self.swap()
        self.settled()
        time.sleep(0.5)
        self.let("go")
        code, _, said = a()
        self.assertEqual(code, 0, said)

    def test_a_swap_may_be_followed_by_another(self):
        a = self.start("a", [self.hold("a1"), self.hold("a2", after=["a1"])])
        self.begun("a1")
        for _ in range(3):
            self.swap()
            self.settled()
        self.let("a1")
        self.begun("a2")
        self.swap()
        self.let("a2")
        code, _, said = a()
        self.assertEqual(code, 0, said)

    def test_the_first_goes_on_if_the_other_goes_before_it_has_taken_anything(self):
        r = {"resources": [{"name": "r", "scope": "machine"}]}
        a = self.start(
            "a", [self.hold("a1", needs=["r"]), self.stamp("a2", 0.1, after=["a1"])], **r
        )
        self.begun("a1")
        was = self.entry("a")
        for step in ("at once", "when it was given the list", "with a word"):
            with self.subTest(step):
                link = Link.connect(self.pipe)
                link.send({"t": "replace", "pid": 0})
                if step != "at once":
                    self.assertEqual(link.answer(10)["t"], "given")
                if step == "with a word":
                    link.send({"t": "no", "why": "a test"})
                    self.assertEqual(link.answer(10), {})
                link.close()
                self.wait(lambda: not self.state()["jobs"] or self.server.swap.began is None)
                self.settled()
                self.wait(lambda: len(self.state()["jobs"]) == 1)
                now = self.entry("a")
                self.assertEqual((now["id"], now["running"]), (was["id"], was["running"]))
        self.let("a1")
        code, _, said = a()
        self.assertEqual(code, 0, said)

    def test_a_job_is_told_to_move_though_the_other_goes_before_that_is_written(self):
        # `moving` was written by the connection's thread, and the connection closed by the loop
        # as the other went: closed first, the job had lost its Warden (seen 2026-12-20).
        a = self.start("a", [self.hold("a1")])
        self.begun("a1")
        (job,) = self.server.jobs.values()
        writes, tried = job.conn.send_bytes, []

        def late(data):
            self.wait(lambda: self.server.swap.to is None and self.server.swap.began is not None)
            time.sleep(0.3)
            tried.append(json.loads(data)["t"])
            writes(data)

        job.conn.send_bytes = late
        link = Link.connect(self.pipe)
        link.send({"t": "replace", "pid": 0})
        link.close()
        self.wait(lambda: tried)
        self.wait(lambda: len(self.state()["jobs"]) == 1)
        self.settled()
        self.let("a1")
        code, _, said = a()
        self.assertEqual((code, tried[0]), (0, "moving"), said)

    def test_the_first_goes_on_if_the_other_says_nothing(self):
        from warden import swap

        self.addCleanup(setattr, swap, "TAKE", swap.TAKE)
        swap.TAKE = 1.0
        a = self.start("a", [self.hold("a1")])
        self.begun("a1")
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        link.send({"t": "replace", "pid": 0})
        self.assertEqual(link.answer(10)["t"], "given")
        self.wait(lambda: any("said nothing for 1 s" in x for x in self.log))
        self.settled()
        self.let("a1")
        code, _, said = a()
        self.assertEqual(code, 0, said)

    def test_a_run_that_comes_meanwhile_waits_for_whoever_is_there_after(self):
        came = []

        def slow(options):
            came.append(self.start("b", [self.stamp("b1", 0.1)]))
            time.sleep(1.0)
            return self.make(options)

        a = self.start("a", [self.hold("a1")])
        self.begun("a1")
        self.swap(slow)
        self.wait(lambda: "b1" in self.spans())
        self.let("a1")
        for end in (a, came[0]):
            code, _, said = end()
            self.assertEqual(code, 0, said)

    def test_a_job_is_lost_if_no_warden_takes_over(self):
        # The other says that it has taken all, and is gone.
        import drover.session

        self.addCleanup(setattr, drover.session, "MOVE_END", drover.session.MOVE_END)
        drover.session.MOVE_END = 1.5
        a = self.start("a", [self.hold("a1")])
        self.begun("a1")
        pid = self.child_of("a1")
        link = Link.connect(self.pipe)
        link.send({"t": "replace", "pid": 0})
        self.assertEqual(link.answer(10)["t"], "given")
        link.send({"t": "taken"})
        self.assertEqual(link.answer(10), {"t": "gone"})
        link.close()
        code, rec, said = a()
        self.assertEqual(code, 3, said)
        self.assertFalse(alive(pid))

    def keeping_history(self):
        """This test's Warden made anew, with a history, on a pipe of its own."""
        self.server.stop()
        self.thread.join(10)
        self.pipe = new_pipe(self)
        self.server = self.make(
            {
                "budget": 3,
                "grace": 30.0,
                "root": os.path.join(self.dir, "root"),
                "store": os.path.join(self.dir, "history.db"),
            }
        )
        self.server.start()
        self.thread = threading.Thread(target=self.server.serve, daemon=True)
        self.thread.start()

    def test_a_unit_that_ends_while_no_warden_is_there_is_in_the_history_with_its_result(self):
        # The review of 0.29.0, DV-7: its `done` was said on the link that was left, and the
        # history kept only the first Warden's part of it, `lost`, with no result.
        from drover.monitor import history

        self.keeping_history()

        def slow(options):
            self.let("a1")
            self.wait(lambda: not alive(pid))
            time.sleep(0.5)
            return self.make(options)

        t0 = time.time()
        r = {"resources": [{"name": "r", "scope": "machine"}]}
        a = self.start(
            "a",
            [self.hold("a1", needs=["r"]), self.hold("a2", needs=["r"], after=["a1"])],
            **r,
        )
        self.begun("a1")
        pid = self.child_of("a1")
        self.swap(slow)
        self.begun("a2")
        self.settled()
        job = self.entry("a")
        self.assertEqual((job["running"], job["done"], job["lanes"]), (["a2"], 1, 1))
        self.assertEqual(job["units"]["done"], 1)
        self.let("a2")
        code, _, said = a()
        self.assertEqual(code, 0, said)
        units = history(self.pipe, "units", start=t0, earlier=True)["units"]
        ends = [(u["unit"], u.get("end"), u.get("result")) for u in units]
        self.assertEqual(
            [e for e in ends if e[0] == "a1"], [("a1", "lost", None), ("a1", "done", "pass")]
        )
        self.assertIn(("a2", "done", "pass"), ends)

    def test_the_last_unit_of_a_job_that_ends_in_a_swap_is_in_the_history(self):
        # The review of 0.33.0, DV-5: with nothing left to run, the job went without its `done`.
        from drover.monitor import history

        self.keeping_history()

        def slow(options):
            self.let("a1")
            self.wait(lambda: not alive(pid))
            time.sleep(0.5)
            return self.make(options)

        t0 = time.time()
        a = self.start("a", [self.hold("a1")])
        self.begun("a1")
        pid = self.child_of("a1")
        self.swap(slow)
        code, _, said = a()
        self.assertEqual(code, 0, said)

        def recorded():
            # None while the next Warden does not answer yet.
            got = history(self.pipe, "units", start=t0, earlier=True) or {"units": []}
            ends = [(u["unit"], u.get("end"), u.get("result")) for u in got["units"]]
            return ("a1", "done", "pass") in ends

        self.wait(recorded, 10.0)

    def test_job_numbers_and_the_history_go_on(self):
        self.keeping_history()
        t0 = time.time()
        a = self.start("a", [self.hold("a1")])
        self.begun("a1")
        self.swap()
        self.settled()
        self.let("a1")
        self.assertEqual(a()[0], 0)
        code, _, said = self.start("b", [self.stamp("b1", 0.1)])()
        self.assertEqual(code, 0, said)
        self.assertTrue(any("as J-2" in s for s in said), said)
        self.assertEqual(self.server.state()["store"]["why"], None)
        from drover.monitor import history

        units = history(self.pipe, "units", start=t0, earlier=True)["units"]
        ends = [(u["unit"], u.get("end"), u.get("result")) for u in units]
        # The first Warden's part of it ends with that one, the other's with the unit.
        self.assertEqual(
            ends, [("a1", "lost", None), ("a1", "done", "pass"), ("b1", "done", "pass")]
        )

    def no(self):
        link = Link.connect(self.pipe)
        try:
            got = link.ask({"t": "replace", "ask": True})
            self.assertEqual(got["t"], "no", got)
            return got["why"]
        finally:
            link.close()

    def test_it_is_refused_and_names_a_job_whose_drover_cannot_move(self):
        link = Link.connect(self.pipe)
        self.addCleanup(link.close)
        job = {"project": "t", "job": "old", "pid": os.getpid()}
        self.assertEqual(link.ask({"t": "hello", "v": "proto-1", "job": job})["t"], "welcome")
        why = self.no()
        self.assertIn("J-1 (t:old)", why)
        self.assertIn("cannot move", why)
        link.send({"t": "ping", "key": "p1"})  # nothing has changed for it
        self.assertEqual(link.answer(5), {"t": "pong", "key": "p1"})

    def test_it_is_refused_while_a_job_holds_system_load_or_a_warden_stops(self):
        load = {}
        a = self.start("a", [self.hold("a1", needs=["system-load"])], **load)
        self.begun("a1")
        self.assertIn("system load is held by t:a", self.no())
        link = Link.connect(self.pipe)
        link.ask({"t": "drain"})
        link.close()
        self.assertIn("it is stopping", self.no())
        self.let("a1")
        self.assertEqual(a()[0], 0)


class SwapsWithNoGrace(Swapping, WardenCase):
    """A Warden whose `grace` is 0 is swapped under a job (the review of 0.29.0, WK-2): its jobs
    have the swap's own time to come back, and are not ended at the other Warden's first look.
    That Warden ends no process here: the job's Drover runs in this test's own."""

    budget = 3
    grace = 0.0

    def setUp(self):
        super().setUp()
        self.ended = []

    def make(self, options):
        server = super().make(options)
        ended = self.ended

        class Kept(Processes):
            def end(self, handle, code):
                ended.append(code)
                return False

        server.procs = Kept()
        return server

    def test_a_job_comes_back_though_the_grace_is_none(self):
        a = self.start("a", [self.hold("a1")])
        self.addCleanup(self.let, "a1")  # first, should the test fail before it lets it go
        self.begun("a1")
        was = self.entry("a")
        self.swap()
        self.settled()
        self.assertEqual(self.ended, [], "\n".join(self.log[-30:]))
        self.assertEqual(self.entry("a")["id"], was["id"])
        self.let("a1")
        code, _, said = a()
        self.assertEqual(code, 0, said)


class SwapBuilds(Swapping, WardenCase):
    """A ninja build, and its tokens, across a swap."""

    budget = 4

    def setUp(self):
        super().setUp()
        edges = os.path.join(self.dir, "edges")
        os.mkdir(edges)
        for name, value in (
            ("DROVER_TEST_TIMES", edges),
            ("FAKE_NINJA_HOLD", "%s;1;60" % os.path.join(self.dir, "long")),
        ):
            patch = mock.patch.dict(os.environ, {name: value})
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_build_keeps_its_tokens_and_is_given_more_after_it(self):
        # Two lanes of four are the units', and each unit wants them: the build is asked for
        # lanes as the swap comes. Once the units are over, it is to have all four.
        fake = os.path.join(HERE, "fixtures", "fakeninja.py")
        build = {
            "name": "build",
            "plain": True,
            "tool": "ninja",
            "run": [sys.executable, fake, "new", "40", "0.1"],
        }
        a = self.start("a", [build])
        self.wait(lambda: self.state()["jobs"] and self.entry("a")["lanes"] == 4)
        b = self.start("b", [self.hold("b1"), self.hold("b2"), self.hold("b3")])

        def out():
            return self.entry("a")["builds"]["build"]["out"]

        self.let("long")  # its edges end, and give their tokens back
        self.begun("b1", "b2")
        os.remove(os.path.join(self.dir, "long"))
        self.wait(lambda: self.entry("a")["lanes"] == 2)
        had = out()
        self.swap()
        self.settled()
        self.assertEqual((out(), self.state()["used"]), (had, 4))
        for name in ("b1", "b2", "b3"):
            self.let(name)
        self.assertEqual(b()[0], 0)
        self.let("long")
        self.wait(lambda: out() == 3)
        code, rec, said = a()
        self.assertEqual(code, 0, said)
        self.assertEqual(rec["warnings"], [])


@unittest.skipUnless(launchers.WORKS, "launchers are looked for on a 64-bit Windows")
class LooksForLaunchers(WardenCase):
    """Warden looks for the install manager's launchers, and a Drover in a process of its own only
    while its job has one (lanebase/launchers.py)."""

    # `python -m drover` that says how often its keeper looked.
    COUNTS = (
        "import sys\n"
        "from lanebase.launchers import Keeper\n"
        "n, look = [0], Keeper.look\n"
        "def counted(self):\n"
        "    n[0] += 1\n"
        "    return look(self)\n"
        "Keeper.look = counted\n"
        "from drover.__main__ import main\n"
        "code = main(sys.argv[1:])\n"
        "print('looks', n[0])\n"
        "sys.exit(code)\n"
    )

    def drover(self, *run):
        """Run a job of the one unit `run`. Returns (its looks, its unit's record)."""
        path = self.write("a", [{"name": "u", "plain": True, "run": list(run)}])
        logs = os.path.join(self.dir, "logs-of-it")
        done = subprocess.run(
            [sys.executable, "-c", self.COUNTS, "run", path, "--logs", logs],
            env=dict(os.environ, WARDEN_PIPE=self.pipe, PYTHONPATH=os.path.dirname(HERE)),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=120,
        )
        self.assertEqual(done.returncode, 0, done.stdout)
        with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
            (unit,) = json.load(f)["units"]
        return int(done.stdout.split("looks ")[-1]), unit

    def test_a_drover_with_no_launcher_of_its_own_rests(self):
        # By itself it looks some ten times in two seconds.
        looks, _ = self.drover(sys.executable, "-c", "import time; time.sleep(2)")
        self.assertLessEqual(looks, 2)

    def test_what_one_of_its_own_lets_out_is_put_back(self):
        # As test_drover's `test_what_the_alias_starts_inside_a_unit_is_put_back_in_its_job`, but
        # that the launcher is seen by Warden, in this process, and not by Drover.
        from drover import launch

        alias = os.path.join(
            os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "python.exe"
        )
        if not launch._alias(alias):
            self.skipTest("there is no alias of the install manager's `python` here")
        burn = "import time\nwhile time.process_time() < 1.0: pass\n"
        inner = (
            "import subprocess, sys, time\n"
            "time.sleep(0.6)\n"
            "subprocess.run([sys.executable, '-c', %r])\n" % burn
        )
        outer = (
            "import subprocess, sys, time\n"
            "time.sleep(1)\n"
            "subprocess.run(sys.argv[1:], check=True)\n"
        )
        looks, unit = self.drover(sys.executable, "-c", outer, alias, "-c", inner)
        self.assertGreater(unit["cpu"], 0.5)
        self.assertGreater(looks, 1)


class SwapCommand(unittest.TestCase):
    """`python -m warden --replace`, with two Wardens and a Drover in processes of their own."""

    def setUp(self):
        self.pipe = new_pipe(self)
        self.dir = tempfile.mkdtemp(prefix="warden-test-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE), WARDEN_PIPE=self.pipe)
        self.env.pop("CLAUDECODE", None)

    def warden(self, *words):
        done = subprocess.run(
            [sys.executable, "-m", "warden", "--pipe", self.pipe, *words],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        return done.returncode, done.stdout + done.stderr

    def test_the_command_replaces_a_warden_under_a_job_and_its_service(self):
        from warden.server import ask_state

        go, began = os.path.join(self.dir, "go"), os.path.join(self.dir, "began")
        service = "import sys; print('is listening', flush=True); sys.stdin.read()"
        unit = (
            "import os, sys, time\n"
            "open(sys.argv[1], 'w').close()\n"
            "end = time.time() + 60\n"
            "while not os.path.exists(sys.argv[2]) and time.time() < end: time.sleep(0.05)"
        )
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "a",
                    "version": "0.2",
                    "services": [
                        {
                            "name": "svc",
                            "scope": "machine",
                            "run": [sys.executable, "-c", service],
                            "ready": {"line": "is listening"},
                        }
                    ],
                    "processes": [
                        {
                            "name": "u",
                            "plain": True,
                            "run": [sys.executable, "-c", unit, began, go],
                        },
                        {
                            "name": "v",
                            "plain": True,
                            "after": ["u"],
                            "run": [sys.executable, "-c", "pass"],
                        },
                    ],
                },
                f,
            )
        root = os.path.join(self.dir, "root")
        code, text = self.warden("--background", "--budget", "3", "--temp", root)
        self.assertEqual(code, 0, text)
        try:
            with open(root + ".log", encoding="utf-8") as f:
                # A trial's too (the owner, 2026-12-30, "Give trials it too").
                self.assertIn("a unit with no wall limit after 7200 s", f.read())
            job = subprocess.Popen(
                [sys.executable, "-m", "drover", "run", path],
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            self.addCleanup(job.stdout.close)
            self.addCleanup(job.wait, 60)
            self.addCleanup(lambda: open(go, "w").close())
            deadline = time.time() + 40
            while not os.path.exists(began) and time.time() < deadline:
                time.sleep(0.05)
            was = ask_state(self.pipe)
            code, text = self.warden("--replace")
            self.assertEqual(code, 0, text)
            self.assertIn(
                "has taken over from process %d, with 1 job(s) under it" % was["pid"], text
            )
            while alive(was["pid"]) and time.time() < deadline:
                time.sleep(0.05)
            now = ask_state(self.pipe)
            self.assertNotEqual(now["pid"], was["pid"])
            self.assertFalse(alive(was["pid"]))
            self.assertTrue(alive(was["services"][0]["pid"]))
            with open(root + ".log", encoding="utf-8") as f:
                end = "process %d ends: another Warden has taken over" % was["pid"]
                self.assertIn(end, f.read())
            for what in ("budget", "temp", "log"):
                self.assertEqual(now[what], was[what])
            self.assertEqual(now["services"][0]["pid"], was["services"][0]["pid"])
            self.assertEqual(now["jobs"][0]["id"], was["jobs"][0]["id"])
            self.assertEqual(now["jobs"][0]["running"], ["u"])
            open(go, "w").close()
            out, _ = job.communicate(timeout=60)
            self.assertEqual(job.returncode, 0, out)
            self.assertIn("another Warden has taken over", out)
        finally:
            open(go, "w").close()
            code, text = self.warden("--stop")
        self.assertEqual(code, 0, text)
        self.assertFalse(ask_state(self.pipe))
        with open(root + ".log", encoding="utf-8") as f:
            end = "process %d ends: it was asked to stop, and no job is left" % now["pid"]
            self.assertIn(end, f.read())

    def priority(self, pid):
        import ctypes

        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype = ctypes.c_void_p
        k.GetPriorityClass.argtypes = k.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        try:
            return k.GetPriorityClass(handle)
        finally:
            k.CloseHandle(handle)

    def test_the_other_is_at_high_priority_until_it_has_every_job(self):
        # The test is the one job's Drover, and takes its time to come back.
        from warden.server import ask_state

        HIGH, NORMAL = 0x80, 0x20
        job = {"project": "t", "job": "a", "pid": os.getpid()}
        hello = {"t": "hello", "v": "proto-1", "moves": True, "job": job}
        code, text = self.warden("--background", "--temp", os.path.join(self.dir, "root"))
        self.assertEqual(code, 0, text)
        done = []
        try:
            link = Link.connect(self.pipe)
            self.assertEqual(link.ask(hello)["t"], "welcome")
            was = ask_state(self.pipe)["pid"]
            self.assertEqual(self.priority(was), NORMAL)
            command = threading.Thread(target=lambda: done.append(self.warden("--replace")))
            command.start()
            self.assertEqual(link.answer(40), {"t": "moving"})
            link.close()
            deadline = time.time() + 30
            while (ask_state(self.pipe) or {"pid": was})["pid"] == was and time.time() < deadline:
                time.sleep(0.02)
            now = ask_state(self.pipe)["pid"]
            self.assertNotEqual(now, was)
            time.sleep(0.5)
            self.assertEqual(self.priority(now), HIGH)
            self.assertEqual(done, [])  # nor does the command say yet that it is done
            link = Link.connect(self.pipe)
            self.assertEqual(link.ask(dict(hello, resume={"id": "J-1"}))["t"], "welcome")
            deadline = time.time() + 10
            while self.priority(now) != NORMAL and time.time() < deadline:
                time.sleep(0.02)
            self.assertEqual(self.priority(now), NORMAL)
            command.join(60)
            self.assertEqual(done[0][0], 0, done)
            link.send({"t": "bye"})
            link.close()
            # With no job there is nothing to wait for.
            code, text = self.warden("--replace")
            self.assertEqual(code, 0, text)
            last = ask_state(self.pipe)["pid"]
            self.assertNotEqual(last, now)
            self.assertEqual(self.priority(last), NORMAL)
        finally:
            # At once: a Warden left waiting for this job would end its Drover, this process.
            self.warden("--abort")

    def test_the_command_counts_the_jobs_that_came_back_last(self):
        # The state was asked before the last job was back, and the wait for them after.
        import contextlib
        import io

        from warden import server

        states = [{"pid": 1, "jobs": [1, 2, 3]}] + [{"pid": 2, "jobs": [1] * n} for n in (2, 3)]
        said = io.StringIO()
        with (
            mock.patch.object(server, "ask_state", side_effect=states),
            mock.patch.object(server, "ask", side_effect=[{"t": "can"}, {"t": "can"}]),
            mock.patch.object(server.outside, "python", return_value=(2, None)),
            contextlib.redirect_stdout(said),
        ):
            self.assertEqual(server.replace(self.pipe), 0)
        self.assertIn("from process 1, with 3 job(s) under it", said.getvalue())


class StopWaits(unittest.TestCase):
    """`warden --stop` waits for the Warden it asked (the review of 0.17.2, SE11)."""

    def stop(self, *states):
        import contextlib
        import io

        from warden import server

        me = {"pid": os.getpid(), "jobs": [1]}
        left = [me] + [dict(me, **s) if isinstance(s, dict) else s for s in states]
        out = io.StringIO()
        with (
            mock.patch.object(server, "ask_state", lambda *a: left.pop(0)),
            mock.patch.object(server, "ask", lambda *a: {"t": "draining", "jobs": 1}),
            mock.patch.object(server.time, "sleep", lambda secs: None),
            contextlib.redirect_stdout(out),
        ):
            code = server.main(["--pipe", r"\\.\pipe\warden-test-nobody", "--stop"])
        self.assertIn("has stopped", out.getvalue())
        return code, len(left)

    def test_one_too_busy_to_answer_has_not_stopped(self):
        self.assertEqual(self.stop(False, {"jobs": []}, None), (0, 0))

    def test_one_that_comes_after_it_is_not_waited_for(self):
        self.assertEqual(self.stop({}, {"pid": 1}, {"pid": 1}, None), (0, 2))


class StopsAsARunComes(WardenCase):
    """Warden is asked to stop after a run has looked at it and before the run says `hello`
    (the review of 0.21.2, DS-1). The run ended with exit code 2, or with 3 if Warden had gone,
    and nothing had run."""

    budget = 4

    def setUp(self):
        super().setUp()
        self.server.stop()
        self.pipe += "-leaving"  # a process of its own has it, so that the name comes free
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE))
        self.old = subprocess.Popen(
            [sys.executable, "-m", "warden", "--pipe", self.pipe]
            + ["--temp", os.path.join(self.dir, "old")],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(lambda: self.old.poll() is None and (self.old.kill(), self.old.wait()))
        self.assertTrue(Stopping.until(self, self.state))

    def between(self, then):
        """Do `then` once, as the next run checks its job file: after its look at Warden."""
        from drover import jobfile

        real, todo = jobfile.check, [then]

        def check(*args, **more):
            if todo:
                todo.pop()()
            return real(*args, **more)

        self.addCleanup(setattr, jobfile, "check", real)
        jobfile.check = check

    def drain(self):
        from warden.server import ask

        self.assertEqual(ask(self.pipe, {"t": "drain"})["t"], "draining")

    def another(self):
        """The old one has gone, and this process has a Warden on its pipe."""
        self.assertEqual(self.old.wait(30), 0)
        self.server = Server(
            self.pipe,
            Settings(budget=self.budget),
            say=self.log.append,
            root=os.path.join(self.dir, "root"),
        )
        self.server.start()
        self.thread = threading.Thread(target=self.server.serve, daemon=True)
        self.thread.start()

    def passed_under_another(self, got):
        code, rec, said = got
        self.assertEqual(code, 0, said)
        self.assertEqual([u["result"] for u in rec["units"]], ["pass"])
        self.assertTrue(any("was asked to stop before it took the job" in s for s in said), said)

    def test_one_that_still_has_a_job_refuses_and_the_run_waits_for_it_to_go(self):
        from drover import run as running

        out = {}
        t = threading.Thread(target=lambda: out.update(a=self.job("a", [self.stamp("a0", 2.0)])))
        t.start()
        self.assertTrue(Stopping.until(self, lambda: self.state()["jobs"]))
        # The one started when it has gone is this process's.
        real = running.start_warden
        self.addCleanup(setattr, running, "start_warden", real)
        running.start_warden = lambda pipe: self.another()
        self.between(self.drain)
        got = self.job("b", [self.stamp("b0", 0.1)])
        t.join(60)
        self.assertEqual(out["a"][0], 0, out["a"][2])
        self.passed_under_another(got)
        self.assertTrue(any("with 1 job(s) to finish; waiting" in s for s in got[2]), got[2])

    def test_one_with_nothing_under_it_has_gone_and_another_is_there(self):
        def then():
            self.drain()
            self.another()

        self.between(then)
        self.passed_under_another(self.job("b", [self.stamp("b0", 0.1)]))

    def leaving(self, secs):
        """Warden is asked to stop with a job of one unit of `secs` under it; the job's thread."""
        t = threading.Thread(target=lambda: self.job("a", [self.stamp("a0", secs)]))
        t.start()
        self.addCleanup(t.join, 60)
        self.assertTrue(Stopping.until(self, lambda: self.state()["used"]))
        self.drain()
        patch = mock.patch("drover.run.start_warden", lambda pipe: self.another())
        patch.start()
        self.addCleanup(patch.stop)
        return t

    def test_the_wait_for_one_that_stops_ends_at_the_wait_limit(self):
        # The review of 0.21.2, DS-4: the wait counted toward nothing, and a job that hung under
        # a Warden that was asked to stop kept every later run for ever.
        t = self.leaving(6.0)
        with mock.patch("drover.run.WAIT_SAY", 1.0):
            code, rec, said = self.job(
                "b", [self.stamp("b0", 0.1)], version="0.7", limits={"wait": 2}
            )
        self.assertTrue(t.is_alive(), said)  # `a` has not ended yet
        self.assertEqual((code, rec), (4, None), said)
        what = r"waiting for Warden \(process %d\) to stop, with J-1 \(t:a\) to finish"
        what = what % self.old.pid
        self.assertRegex(said[-1], "past its wait limit of 2 s: it was " + what)
        self.assertEqual(len([s for s in said if re.search("drover: " + what, s)]), 1, said)
        self.assertFalse(any(" b0" in f for f in os.listdir(self.times)))

    def test_a_stop_ends_the_wait_for_one_that_stops(self):
        t = self.leaving(6.0)
        path = self.write("b", [self.stamp("b0", 0.1)])
        r, w = os.pipe()
        said = []

        def say(text):
            said.append(text)
            if "waiting for it to go" in text:
                os.write(w, b"stop\n")

        try:
            code = run(path, say=say, warden=self.pipe, stop_input=r)
        finally:
            os.close(w)  # first: its end lets Drover's reader go
            os.close(r)
        self.assertTrue(t.is_alive(), said)
        self.assertEqual(code, 5, said)
        self.assertIn("stopped on request before the job began", said[-1])

    def test_the_wait_ends_when_another_warden_is_there(self):
        # Another run started it between two looks: the wait went on until that one had gone.
        t = self.leaving(1.0)
        out = {}
        b = threading.Thread(
            target=lambda: out.update(b=self.job("b", [self.stamp("b0", 0.1)])), daemon=True
        )

        def there(pipe):
            self.assertTrue(Stopping.until(self, self.state))

        with mock.patch("drover.run.start_warden", there):
            b.start()
            self.another()
            b.join(20)
        t.join(30)
        self.assertIn("b", out, "the run still waits")
        self.assertEqual(out["b"][0], 0, out["b"][2])

    def test_a_job_file_with_mistakes_does_not_wait(self):
        t = self.leaving(6.0)
        code, _, said = self.job("b", [{"name": "b0", "plain": True}])
        self.assertTrue(t.is_alive(), said)
        self.assertEqual(code, 2, said)

    def test_a_refusal_by_one_that_stays_is_a_refusal(self):
        wide = {"name": "svc", "lanes": 99, "run": [sys.executable, "-c", "pass"]}
        code, _, said = self.job(
            "b", [self.stamp("b0", 0.1, uses=["svc"])], services=[wide], version="0.10"
        )
        self.assertEqual(code, 2, said)
        self.assertTrue(any("99 lanes" in s for s in said), said)
        self.assertFalse(any("was asked to stop" in s for s in said), said)


class Replaces(WardenCase):
    """A run that finds an older Warden with nothing under it has it stop, and starts one of
    its own release (owner, 2026-12-07)."""

    def until(self, test, within=10.0):
        return Stopping.until(self, test, within)

    def test_an_idle_older_warden_is_replaced(self):
        import drover

        # The older Warden is a process of its own, so that its pipe's name is free when it
        # has stopped.
        self.server.stop()
        self.pipe += "-older"
        tail = self.pipe.rsplit("\\", 1)[1]
        root = os.path.join(tempfile.gettempdir(), "lanes", tail)
        code = (
            "import sys, warden.server as s; s.VERSION = '0.9.0'; "
            "sys.exit(s.main(['--pipe', sys.argv[1], '--temp', sys.argv[2]]))"
        )
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE))
        old = subprocess.Popen(
            [sys.executable, "-c", code, self.pipe, os.path.join(self.dir, "old")],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.addCleanup(old.stdout.close)
        self.addCleanup(lambda: old.poll() is None and old.kill())
        self.assertTrue(self.until(lambda: self.state()))
        self.assertEqual((self.state()["release"], self.state()["pid"]), ("0.9.0", old.pid))
        try:
            code, rec, said = self.job("b", [self.stamp("b0", 0.1)], replace=True)
            self.assertEqual(code, 0, said)
            self.assertTrue(
                any(
                    "is release 0.9.0, older than this Drover (release %s), and "
                    "nothing is under it: it was asked to stop, and one of this "
                    "release is started" % drover.VERSION in s
                    for s in said
                ),
                said,
            )
            self.assertFalse(any("is stopping, with" in s for s in said), said)
            self.assertTrue(any("starting one in the background" in s for s in said), said)
            self.assertEqual(old.wait(10), 0)
            with open(os.path.join(self.dir, "old") + ".log", encoding="utf-8") as f:
                self.assertIn("has no job left and stops", f.read())
            new = self.state()
            self.assertEqual(new["release"], drover.VERSION)
            self.assertNotEqual(new["pid"], old.pid)
            self.assertFalse(new["draining"])
            self.assertEqual(rec["warnings"], [])  # the job ran under one of its release
        finally:
            subprocess.run(
                [sys.executable, "-m", "warden", "--pipe", self.pipe, "--abort"],
                env=env,
                capture_output=True,
                timeout=60,
            )
            time.sleep(0.5)
            shutil.rmtree(root, ignore_errors=True)
            if os.path.exists(root + ".log"):
                os.remove(root + ".log")

    def older(self):
        """This test's own Warden says an older release until the test ends."""
        import warden.server

        mine = warden.server.VERSION
        warden.server.VERSION = "0.9.0"
        self.addCleanup(setattr, warden.server, "VERSION", mine)

    def test_one_with_a_job_under_it_stays_and_the_run_goes_under_it(self):
        self.older()
        out = {}
        # a0 holds until b0's process is made too, 30 s at most, and both are dated by their
        # making: a fixed 2 s for a0 was outrun by b's start on a full machine
        # (bootstrap/kept/20261227-152847-40440).
        a0 = self.unit("a0", 0.1, wait=(self.times, "", 2))
        t = threading.Thread(target=lambda: out.update(a=self.job("a", [a0])))
        t.start()
        self.assertTrue(self.until(lambda: self.state()["jobs"]))
        code, rec, said = self.job("b", [self.unit("b0", 0.1)], replace=True)
        t.join(60)
        self.assertEqual((code, out["a"][0]), (0, 0), said)
        self.assertTrue(any("It stays until it is stopped" in s for s in said), said)
        self.assertFalse(any("was asked to stop" in s for s in said), said)
        self.assertFalse(self.state()["draining"])
        # The two ran at once, under the one Warden.
        self.assertLess(self.spans()["b0"][0], self.spans()["a0"][1])

    def test_on_a_pipe_that_was_named_an_idle_older_one_stays(self):
        self.older()
        code, rec, said = self.job("b", [self.stamp("b0", 0.1)])
        self.assertEqual(code, 0, said)
        self.assertTrue(any("It stays until it is stopped" in s for s in said), said)
        self.assertFalse(self.state()["draining"])

    def test_which_warden_may_be_replaced(self):
        import drover
        from drover.link import replaceable

        idle = {"release": "0.9.0", "pid": 1, "draining": False, "jobs": [], "services": []}
        self.assertTrue(replaceable(idle))
        self.assertTrue(replaceable({k: v for k, v in idle.items() if k != "services"}))
        for change in (
            {"release": drover.VERSION},
            {"release": "99.0.0"},
            {"draining": True},
            {"jobs": [{"id": "J-1"}]},
            {"services": [{"name": "s"}]},
        ):
            self.assertFalse(replaceable(dict(idle, **change)), change)
        # One from before a Warden could be asked to stop does not say `draining`.
        self.assertFalse(replaceable({k: v for k, v in idle.items() if k != "draining"}))
        self.assertFalse(replaceable(None))


class Daily(WardenCase):
    """What the owner uses from a terminal: the status that refreshes, and a second start."""

    def env(self):
        env = dict(os.environ, WARDEN_PIPE=self.pipe, PYTHONPATH=os.path.dirname(HERE))
        env.pop("DROVER_STANDALONE", None)
        return env

    def test_status_watch_prints_again_and_again(self):
        import io

        from drover.__main__ import watch

        old = os.environ.get("WARDEN_PIPE")
        os.environ["WARDEN_PIPE"] = self.pipe
        try:
            out = io.StringIO()
            self.assertEqual(watch(0.2, rounds=3, out=out), 0)
        finally:
            if old is None:
                del os.environ["WARDEN_PIPE"]
            else:
                os.environ["WARDEN_PIPE"] = old
        self.assertEqual(out.getvalue().count("warden: 0 of 3 lanes in use"), 3)

    def test_status_watch_waits_for_a_warden(self):
        import io

        from drover.__main__ import watch

        old = os.environ.get("WARDEN_PIPE")
        os.environ["WARDEN_PIPE"] = self.pipe + "-nobody"
        try:
            out = io.StringIO()
            self.assertEqual(watch(0.2, rounds=2, out=out), 0)
        finally:
            if old is None:
                del os.environ["WARDEN_PIPE"]
            else:
                os.environ["WARDEN_PIPE"] = old
        self.assertEqual(out.getvalue().count("no Warden is listening"), 2)

    def test_a_second_warden_says_one_is_listening_and_starts_nothing(self):
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "warden",
                "--pipe",
                self.pipe,
                "--temp",
                os.path.join(self.dir, "other-root"),
            ],
            env=self.env(),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("already listening", done.stdout)
        self.assertIn("0 of 3 lanes", done.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "other-root")))

    def test_warden_says_which_release_it_is(self):
        import drover
        import warden
        from drover.link import status_text

        self.assertEqual((warden.VERSION, warden.SPEC), (drover.VERSION, drover.SPEC))
        state = self.state()
        self.assertEqual((state["release"], state["spec"]), (drover.VERSION, drover.SPEC))
        self.assertIn(
            "  Warden is release %s, of version %s of the specification"
            % (drover.VERSION, drover.SPEC),
            status_text(state),
        )

    def status_json(self, pipe):
        done = subprocess.run(
            [sys.executable, "-m", "drover", "status", "--json"],
            env=dict(self.env(), WARDEN_PIPE=pipe),
            capture_output=True,
            text=True,
            timeout=30,
        )
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 1, done.stdout + done.stderr)
        return done.returncode, json.loads(lines[0])

    def test_status_json_says_which_warden_is_running(self):
        import drover

        ours = {"release": drover.VERSION, "spec": drover.SPEC}
        code, got = self.status_json(self.pipe)
        self.assertEqual((code, got["warden"], got["drover"]), (0, ours, ours))
        self.assertEqual(got["state"]["budget"], 3)
        code, got = self.status_json(self.pipe + "-nobody")
        self.assertEqual((code, got["warden"], got["drover"], got["state"]), (3, None, ours, None))

    def test_a_warden_older_than_drover_is_said_and_the_job_runs(self):
        import warden.server
        from drover.link import older_warden, versions

        mine = warden.server.VERSION
        try:
            warden.server.VERSION = "0.4.9"
            code, rec, said = self.job("old", [self.stamp("a0", 0.1)])
        finally:
            warden.server.VERSION = mine
        self.assertEqual(code, 0, said)
        self.assertTrue(any("is release 0.4.9, older than this Drover" in s for s in said), said)
        self.assertTrue(any("0.4.9" in w for w in rec["warnings"]), rec["warnings"])
        # A state with no release is an answer that did not come in time: nothing is said of
        # the release (owner, 2026-12-18: no Warden before 0.20 is provided for).
        before = {k: v for k, v in self.state().items() if k not in ("release", "spec")}
        self.assertIsNone(older_warden(before))
        self.assertIsNone(older_warden({}))
        self.assertEqual(versions(before)["warden"], {"release": None, "spec": None})
        # One of this release, or a newer one, is not spoken of.
        self.assertIsNone(older_warden(self.state()))
        self.assertIsNone(older_warden({"release": "9.0.0"}))
        code, rec, said = self.job("same", [self.stamp("b0", 0.1)])
        self.assertEqual((code, rec["warnings"]), (0, []), said)

    def test_warden_says_when_a_job_begins_and_ends(self):
        code, rec, said = self.job("a", [self.stamp("a0", 0.1)])
        self.assertEqual(code, 0, said)
        time.sleep(0.5)
        self.assertTrue(any("(t:a) began" in s for s in self.log), self.log)
        self.assertTrue(any("(t:a) is over: 1 unit(s) done" in s for s in self.log), self.log)


NINJA = os.environ.get("DROVER_TEST_NINJA") or os.path.join(
    os.environ.get("ProgramFiles", "C:/Program Files"),
    "Microsoft Visual Studio",
    "18",
    "Community",
    "Common7",
    "IDE",
    "CommonExtensions",
    "Microsoft",
    "CMake",
    "Ninja",
    "ninja.exe",
)


class Builds(WardenCase):
    """A ninja build under Warden: each lane past its first is a token that Warden grants."""

    budget = 4

    def setUp(self):
        super().setUp()
        self.edges = os.path.join(self.dir, "edges")
        os.mkdir(self.edges)

    def stamp(self, name, secs=0.4, wait=None, **more):
        return self.unit(name, secs, wait, **more)

    def fake(self, edges, secs):
        return {
            "name": "build",
            "plain": True,
            "tool": "ninja",
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "fakeninja.py"),
                "new",
                str(edges),
                str(secs),
            ],
        }

    def real(self, folder, edges=40):
        def slash(path):
            return path.replace(chr(92), "/")

        lines = [
            "rule work",
            '  command = "%s" "%s" $out $secs'
            % (slash(sys.executable), slash(os.path.join(HERE, "fixtures", "edge.py"))),
            "",
            "build long.out: work",
            "  secs = 4",
        ]
        for i in range(edges):
            lines += ["build e%02d.out: work" % i, "  secs = %g" % (0.25 + 0.05 * (i % 4))]
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "build.ninja"), "w") as f:
            f.write("".join(line + chr(10) for line in lines))
        return {"name": "build", "plain": True, "tool": "ninja", "run": [NINJA]}

    def test_a_build_that_cannot_be_started_gives_back_its_first_tokens_with_its_unit(self):
        # A file that is there and is no program: Windows refuses it after Warden's `go`, which
        # named tokens that no build ever had. They end with the unit, at Warden and in
        # Drover's record alike (`Account`), while `beside` runs.
        # Windows says so in a dialog box, and waits for it to be closed, in a run started from
        # Explorer or by Start-Process: one stood on the owner's desktop for each (2026-12-30).
        kernel = ctypes.WinDLL("kernel32")
        mode = kernel.GetErrorMode()
        self.addCleanup(kernel.SetErrorMode, mode)
        kernel.SetErrorMode(mode | 1)  # SEM_FAILCRITICALERRORS: what is started has it too
        bad = os.path.join(self.dir, "ninja.exe")
        with open(bad, "w") as f:
            f.write("no program")
        build = {"name": "build", "plain": True, "tool": "ninja", "run": [bad]}
        code, rec, said = self.job("bad", [build, self.stamp("beside")])
        self.assertEqual(code, 1, said)
        self.assertEqual(
            {u["name"]: u["result"] for u in rec["units"]}, {"build": "error", "beside": "pass"}
        )
        self.assertGreater(self.account.first, 0)

    def seen(self, units):
        """What ran when: the most at once in all, the most edges before the units, the most
        units at once, the most edges while as many units ran, the most edges after them."""
        events = [(a, 1, "unit") for a, b in self.spans().values()]
        events += [(b, -1, "unit") for a, b in self.spans().values()]
        for note in os.listdir(self.edges):
            what, name, t = note.split()
            events.append((float(t), 1 if what[0] == "+" else -1, "edge"))
        events.sort()
        first = min(t for t, d, k in events if k == "unit")
        last = max(t for t, d, k in events if k == "unit")
        now = {"edge": 0, "unit": 0}
        most = before = beside = narrow = after = 0
        for t, d, kind in events:
            now[kind] += d
            most = max(most, now["edge"] + now["unit"])
            if t < first:
                before = max(before, now["edge"])
            elif t > last:
                after = max(after, now["edge"])
            else:
                beside = max(beside, now["unit"])
                if now["unit"] == units:
                    narrow = max(narrow, now["edge"])
        return most, before, beside, narrow, after

    def edges_at_once(self):
        """The most edges at once so far, by their notes."""
        events = []
        for note in os.listdir(self.edges):
            what, name, t = note.split()
            events.append((float(t), 1 if what[0] == "+" else -1))
        most = now = 0
        for _, d in sorted(events):
            now += d
            most = max(most, now)
        return most

    def beside_another_job(self, build):
        """The build alone on the machine until it has run four edges at once, then a second job
        of eight units. Not after a fixed time: under load the edges are slow to start, and a
        token that comes after ninja has looked at the semaphore lies there until an edge ends,
        which can take seconds (topics/ninja-build-flake.md).

        The fake build's edges from the thirtieth on last until the second job is done, 3 s at
        most each: under load that job's units start slowly, and a build of short edges could
        end before it, which left it all four lanes and the build none after it."""
        out = {}
        done = os.path.join(self.dir, "b-done")
        env = {"DROVER_TEST_TIMES": self.edges, "FAKE_NINJA_HOLD": "%s;30;3" % done}

        def a():
            out["a"] = self.job("a", [build], env=env)

        t = threading.Thread(target=a)
        t.start()
        deadline = time.monotonic() + 60
        while self.edges_at_once() < 4 and t.is_alive() and time.monotonic() < deadline:
            time.sleep(0.1)
        b = self.job("b", [self.stamp("b%d" % i, wait=(self.times, "b", 2)) for i in range(8)])
        open(done, "w").close()
        t.join(120)
        a = out["a"]
        with open(os.path.join(self.dir, "a", "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2], lanes))
        self.assertEqual((a[1]["errors"], a[1]["warnings"]), ([], []))
        # Never more than the budget, by Warden's count and by the clocks of edges and units.
        most, before, beside, narrow, after = self.seen(2)
        self.assertLessEqual(self.server.peak, 4, lanes)
        self.assertLessEqual(most, 4, lanes)
        # The whole budget while it was alone; an even share, two lanes each, beside the other
        # job; the whole budget again when that job was done.
        self.assertEqual((before, beside, after), (4, 2, 4), lanes)
        self.assertLessEqual(narrow, 2, lanes)
        self.assertIn("back from the build", lanes)
        self.assertEqual((self.state()["jobs"], self.state()["used"]), ([], 0))
        return a[1]

    def test_a_build_gives_another_job_its_share_and_takes_the_lanes_back(self):
        rec = self.beside_another_job(self.fake(70, 0.3))
        build = [u for u in rec["units"] if u["name"] == "build"][0]["build"]
        self.assertEqual((build["edges"], build["of"], build["widest"]), (70, 70, 4))

    @unittest.skipUnless(os.path.exists(NINJA), "needs ninja 1.13 or later: set DROVER_TEST_NINJA")
    def test_a_real_ninja_beside_another_job(self):
        build = self.real(os.path.join(self.dir, "a"), 60)
        self.beside_another_job(build)

    def test_units_of_the_same_job_come_first(self):
        # The delay holds its lane until the build has run three edges at once, and each unit
        # holds its lane until three units have run at once: so the figures do not depend on how
        # fast the lanes come (topics/ninja-build-flake.md).
        processes = [self.fake(70, 0.3), self.stamp("delay", 1.2, wait=(self.edges, "e", 3))]
        processes += [
            self.stamp("u%d" % i, after=["delay"], wait=(self.times, "u", 3)) for i in range(6)
        ]
        code, rec, said = self.job("a", processes, env={"DROVER_TEST_TIMES": self.edges})
        with open(os.path.join(self.dir, "a", "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        os.remove(
            os.path.join(
                self.times, [f for f in os.listdir(self.times) if f.endswith("+ delay")][0]
            )
        )
        os.remove(
            os.path.join(
                self.times, [f for f in os.listdir(self.times) if f.endswith("- delay")][0]
            )
        )
        most, before, beside, narrow, after = self.seen(3)
        self.assertLessEqual(self.server.peak, 4, lanes)
        self.assertLessEqual(most, 4, lanes)
        # Three lanes to the units when they came, which left the build its one; the lanes back
        # to the build when they were done.
        self.assertEqual((beside, narrow, after), (3, 1, 4), lanes)
        self.assertGreaterEqual(before, 3, lanes)

    def test_timing_units_of_the_same_job_come_first_too(self):
        # As those above. Each unit holds its lane until three have run at once, which they do
        # only if the build gives lanes back: it has work to its end (owner, 2026-12-11).
        processes = [self.fake(70, 0.3), self.stamp("delay", 0.5, wait=(self.edges, "e", 3))]
        processes += [
            self.stamp("u%d" % i, after=["delay"], wait=(self.times, "u", 3), priority="timing")
            for i in range(3)
        ]
        self.server.d.s.timing = 3
        code, rec, said = self.job(
            "a", processes, env={"DROVER_TEST_TIMES": self.edges}, version="0.17"
        )
        with open(os.path.join(self.dir, "a", "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        ends = [float(n.split()[2]) for n in os.listdir(self.edges) if n.startswith("-")]
        spans = self.spans()
        self.assertGreater(max(ends), max(spans["u%d" % i][1] for i in range(3)), lanes)
        self.assertLessEqual(self.server.peak, 4, lanes)
        self.assertIn("back from the build", lanes)

    def test_a_build_keeps_its_lanes_while_timing_units_wait_for_the_limit(self):
        # The limit is one lane, and `t0` has it for all the build's time: no lane that the
        # build gave back would help `t1` and `t2`. `delay` holds its lane until `t0` has begun,
        # 30 s at most: on a full machine the token asked back for `t0` came late, `t0` took
        # `delay`'s lane, and the token came back inside the window looked at
        # (bootstrap/kept/20261227-214332-79488).
        processes = [self.fake(30, 0.3), self.stamp("delay", 0.2, wait=(self.times, "t0", 1))]
        processes += [self.stamp("t0", 2.5, priority="timing")]
        processes += [
            self.stamp("t%d" % i, 0.1, after=["delay"], priority="timing") for i in (1, 2)
        ]
        self.server.d.s.timing = 1
        # The build's edges from the twentieth on last until `delay` has ended, 10 s at most
        # each: where its lanes came back slowly, a build of short edges ended before `t0` did,
        # and no edge was left to begin while it ran (a forced run, 2026-12-28). Its last ones
        # then begin while `t0` runs.
        done = os.path.join(self.dir, "delay-done")

        def let_the_build_on():
            end = time.time() + 60
            while time.time() < end:
                if any(n.endswith(" - delay") for n in os.listdir(self.times)):
                    break
                time.sleep(0.02)
            open(done, "w").close()

        threading.Thread(target=let_the_build_on, daemon=True).start()
        env = {"DROVER_TEST_TIMES": self.edges, "FAKE_NINJA_HOLD": "%s;20;10" % done}
        code, rec, said = self.job("a", processes, env=env, version="0.17")
        with open(os.path.join(self.dir, "a", "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        until = self.spans()["t0"][1]
        after = self.spans()["delay"][1]
        began = [float(n.split()[2]) for n in os.listdir(self.edges) if n.startswith("+")]
        # `delay` gone, the build has three lanes, and nobody asks for one of them back.
        self.assertTrue([t for t in began if after < t < until], lanes)
        # With fewer edges left than lanes it gives some back by itself, and on a full machine it
        # comes to that before `t0` has ended (the release check of 0.24.1).
        last = [
            m.start() for m in re.finditer(r"build +(\d+) of 30 edges", lanes) if int(m[1]) > 26
        ]
        middle = lanes[lanes.index("- delay") : min([lanes.index("- t0")] + last)]
        self.assertNotIn("back from the build", middle, lanes)

    def test_a_builds_first_tokens_are_there_before_it_starts(self):
        # Ninja looks at the semaphore as it starts and then not until an edge ends. The first
        # tokens are granted with the build's `go` and put before its process is made, so a
        # put that is slow, as under load, delays the build and does not narrow it: its four
        # edges of 1.5 s all start before one has ended (topics/ninja-build-flake.md).
        import drover.run

        put, first = drover.run.Jobserver.put, []

        def late(js, n):
            if not first:
                first.append(n)
                time.sleep(1.0)
            return put(js, n)

        drover.run.Jobserver.put = late
        self.addCleanup(setattr, drover.run.Jobserver, "put", put)
        code, rec, said = self.job("a", [self.fake(4, 1.5)], env={"DROVER_TEST_TIMES": self.edges})
        with open(os.path.join(self.dir, "a", "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        self.assertEqual(first, [3], lanes)
        self.assertIn("3 token(s) granted with the build", lanes)
        notes = [note.split() for note in os.listdir(self.edges)]
        starts = [float(t) for what, name, t in notes if what == "+edge"]
        ends = [float(t) for what, name, t in notes if what == "-edge"]
        self.assertEqual(len(starts), 4)
        self.assertLess(max(starts), min(ends), lanes)
        self.assertLessEqual(self.server.peak, 4, lanes)
        build = [u for u in rec["units"] if u["name"] == "build"][0]["build"]
        self.assertEqual(build["widest"], 4)
        self.assertEqual((self.state()["jobs"], self.state()["used"]), ([], 0))

    def test_a_build_slow_to_start_gets_its_lanes_after_it_was_said_sated(self):
        # Ninja, slow to start under load, leaves the tokens of its `go` lying at two looks:
        # Drover says it is sated with none in use, and Warden takes them back. Then the one
        # more lane it asks for at each edge's end was granted and cut in the same pass, and
        # the build ran one edge at a time to its end (found on 2026-12-17). Now the lane
        # stays until Drover says whether it is used, and the build has the four again.
        env = {"DROVER_TEST_TIMES": self.edges, "FAKE_NINJA_START": "1.5"}
        code, rec, said = self.job("a", [self.fake(60, 0.2)], env=env)
        with open(os.path.join(self.dir, "a", "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertEqual((code, rec["errors"]), (0, []), (said, lanes))
        build = [u for u in rec["units"] if u["name"] == "build"][0]["build"]
        self.assertEqual(build["widest"], 4, lanes)
        self.assertEqual(self.edges_at_once(), 4, lanes)
        self.assertLessEqual(self.server.peak, 4, lanes)

    def test_a_build_tried_again_is_not_held_to_what_its_first_try_used(self):
        # The first try winds down to one long edge, is said sated, and fails. Warden kept that
        # word under the build's name, and held the second to three or four lanes of the eight
        # (the review of 0.21.2, WC-4).
        self.server.d.s.budget = 8  # of four, the lanes it was held to would be all
        failed = os.path.join(self.dir, "failed")
        env = {"DROVER_TEST_TIMES": self.edges, "FAKE_NINJA_FAIL": "%s;4;3" % failed}
        words, sated = [], self.server.d.sated

        def heard(job, build, uses):
            words.append((os.path.exists(failed), uses))
            return sated(job, build, uses)

        self.server.d.sated = heard
        build = dict(self.fake(100, 0.2), defaults={"retry": 1})
        code, rec, said = self.job("a", [build], env=env)
        with open(os.path.join(self.dir, "a", "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertEqual((code, rec["errors"]), (0, []), (said, lanes))
        unit = [u for u in rec["units"] if u["name"] == "build"][0]
        self.assertEqual(unit["tries"], 2, lanes)
        self.assertTrue([uses for _, uses in words if uses is not None], lanes)
        self.assertEqual(unit["build"]["widest"], 8, lanes)
        self.assertLessEqual(self.server.peak, 8, lanes)

    def test_status_names_a_build_and_its_tokens(self):
        seen = {}

        def watch():
            time.sleep(1.0)
            seen.update(self.state())

        t = threading.Thread(target=watch)
        t.start()
        code, rec, said = self.job("a", [self.fake(24, 0.3)], env={"DROVER_TEST_TIMES": self.edges})
        t.join(10)
        self.assertEqual(code, 0, said)
        self.assertEqual(seen["used"], 4)
        self.assertEqual(seen["jobs"][0]["builds"], {"build": {"out": 3, "most": 3}})
        self.assertEqual(seen["jobs"][0]["running"], ["build"])


class Following(WardenCase):
    """A plain process whose width follows the lanes, under Warden: its unit holds its least
    lanes, and each lane past them is a token that Warden grants, as for a ninja build."""

    budget = 4

    def follower(self, mode, seconds, lag=0.0, width=(1, 4)):
        self.widths_log = os.path.join(self.dir, "widths.txt")
        return {
            "name": "tool",
            "plain": True,
            "width": list(width),
            "follows": True,
            "env": {"FOLLOW_LOG": self.widths_log},
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "follow.py"),
                mode,
                str(seconds),
                str(lag),
            ],
        }

    def until(self, process, *widths, **of):
        """`process`, a stand-in of fixtures/follow.py, with its seconds counted from when it has
        been told `widths`, in that order; with `of`, {name: widths}, from when those have."""
        logs = {n: os.path.join(self.dir, "widths-%s.txt" % n) for n in of}
        want = [(logs[n], w) for n, w in of.items()]
        if widths:
            want.append((process["env"]["FOLLOW_LOG"], widths))
        process["env"]["FOLLOW_SEEN"] = "|".join(
            "%s=%s" % (log, ",".join(map(str, w))) for log, w in want
        )
        return process

    def wide(self, width):
        """Wait until the tool has been told `width`."""
        end = time.time() + 30
        while time.time() < end:
            # There is no file before the tool has begun, and a line may be half written.
            if os.path.exists(self.widths_log) and "width %d\n" % width in text(self.widths_log):
                return
            time.sleep(0.02)
        self.fail("the tool was never told %d lanes" % width)

    def widths(self):
        return [int(line.split()[1]) for line in text(self.widths_log).splitlines()]

    def lanes(self, name="a"):
        return text(os.path.join(self.dir, name, "logs", "lanes.log"))

    def test_alone_on_the_machine_it_gets_the_whole_budget(self):
        code, rec, said = self.job("a", [self.follower("greedy", 1.5)], version="0.9")
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, self.lanes()))
        widths = self.widths()
        self.assertEqual((widths[0], max(widths)), (1, 4), self.lanes())
        self.assertLessEqual(self.server.peak, 4, self.lanes())
        self.assertEqual(rec["units"][0]["follows"]["widest"], 4)

    def test_lanes_it_could_not_be_told_of_go_back_to_warden(self):
        # The review of 0.17.2, RU14, as in `test_drover.Follows`: here each is a grant.
        note = "open(r'%s', 'a').write('width 3\\n')" % os.path.join(self.dir, "widths-rest.txt")
        run = [sys.executable, "-c"]
        code, rec, said = self.job(
            "a",
            [
                self.until(self.follower("deaf", 0.1), rest=(3,)),
                {"name": "first", "plain": True, "run": run + ["import time; time.sleep(1)"]},
                {
                    "name": "rest",
                    "plain": True,
                    "width": [3, 3],
                    "after": ["first"],
                    "run": run + [note],
                },
            ],
            version="0.9",
        )
        lanes = self.lanes()
        self.assertEqual((code, rec["errors"]), (0, []), (said, lanes))
        self.assertIn("token(s) back from the build", lanes)
        self.assertLess(lanes.index("+ rest"), lanes.index("- tool"), lanes)
        self.assertLessEqual(self.server.peak, 4, lanes)

    def test_each_lane_of_a_process_that_follows_has_its_number(self):
        out = {}

        def go():
            out["a"] = self.job("a", [self.follower("greedy", 1.5)], version="0.9")

        seen = watched(
            self,
            lambda s: sum(len(v) for v in lanes_of(s).values()) == 4,
            threading.Thread(target=go),
        )
        self.assertEqual(out["a"][0], 0, out["a"][2])
        now = lanes_of(seen[-1])
        self.assertEqual(len(now["t:a", "token:tool"]), 3, now)
        self.assertEqual(
            sorted(now["t:a", "tool"] + now["t:a", "token:tool"]), [(1,), (2,), (3,), (4,)]
        )

    def test_its_time_left_counts_on_every_lane_it_holds_in_the_job_s_expected_end(self):
        # The process is taken to have 100 s to go, and four units of 100 s wait for its
        # end: on four lanes that is 200 s. Counted on its unit's lane alone, the work left
        # was 500 lane-seconds, and the end 125 s away, before the last units could be done.
        after = ["u%d" % i for i in range(4)]
        for name in ["tool"] + after:
            self.server.times.passed(("t", "a", (), name), 100.0)
        out = {}

        def go():
            out["a"] = self.job(
                "a",
                [self.follower("greedy", 1.5)]
                + [self.stamp(n, 0.1, after=["tool"]) for n in after],
                version="0.9",
            )

        def wide(s):
            return (
                len(lanes_of(s).get(("t:a", "token:tool"), [])) == 3
                and s["jobs"][0]["units"]["held"] == after
            )

        seen = watched(self, wide, threading.Thread(target=go))
        self.assertEqual(out["a"][0], 0, out["a"][2])
        self.assertTrue(wide(seen[-1]), "never seen on four lanes with the others waiting")
        ex = seen[-1]["jobs"][0]["expected"]
        self.assertEqual((ex["left"], ex["unknown"]), (400.0, 0))
        self.assertAlmostEqual(ex["at"] - seen[-1]["at"], 200.0, delta=10.0)

    def test_it_never_gets_more_than_its_most(self):
        code, rec, said = self.job("a", [self.follower("greedy", 1.5, width=(1, 2))], version="0.9")
        self.assertEqual(code, 0, (said, self.lanes()))
        self.assertEqual(max(self.widths()), 2, self.lanes())
        self.assertLessEqual(self.server.peak, 2, self.lanes())

    def test_beside_another_job_it_narrows_to_its_share_and_widens_again(self):
        tool = self.until(self.follower("greedy", 0.1, lag=0.3), 4, 2, 4)
        out = {}

        def a():
            out["a"] = self.job("a", [tool], version="0.9")

        # `b` comes once `a` has every lane, and `a` goes on until it has them again.
        # Its units hold their lanes until two run at once, 30 s at most, so that two given
        # lanes together are seen together however late they start.
        t = threading.Thread(target=a)
        t.start()
        self.wide(4)
        b = self.job("b", [self.unit("b%d" % i, 0.5, wait=(self.times, "b", 2)) for i in range(8)])
        t.join(120)
        a = out["a"]
        lanes = self.lanes()
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2], lanes))
        self.assertEqual((a[1]["errors"], a[1]["warnings"]), ([], []), lanes)
        widths = self.widths()
        wide = widths.index(4)
        # The whole budget while it was alone; an even share, two lanes, beside the other job;
        # the whole budget again when that job was done.
        self.assertEqual(min(widths[wide:]), 2, (widths, lanes))
        self.assertEqual(widths[-1], 4, (widths, lanes))
        # Never more than the budget, by Warden's count; and the other job ran two at a time
        # once the process had let go, which is at its own word.
        self.assertLessEqual(self.server.peak, 4, lanes)
        self.assertEqual(self.most_at_once(), 2, lanes)
        self.assertLess(
            lanes.index("holds 4 of 2"), lanes.index("token(s) back from the build"), lanes
        )

    def test_a_pool_beside_another_job_keeps_its_share_at_each_workers_end(self):
        # Found by a trial with a real tool (topics/following-width.md section 20). While
        # another job wants lanes, Warden says so, and Drover asks a process that follows
        # for the lanes it does not hold. A pool holds one fewer for the moment between one
        # worker's end and the next one's start: at every such moment it was told a lane
        # fewer, and the same lane again when it had said that it holds it after all.
        tool = self.until(self.follower("pool", 0.1, lag=0.3), 4, 2, 4)
        out = {}

        def a():
            out["a"] = self.job("a", [tool], version="0.9")

        t = threading.Thread(target=a)
        t.start()
        self.wide(4)
        b = self.job("b", [self.stamp("b%d" % i, 0.5) for i in range(12)])
        t.join(120)
        a = out["a"]
        lanes = self.lanes()
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2], lanes))
        self.assertEqual((a[1]["errors"], a[1]["warnings"]), ([], []), lanes)
        widths = self.widths()
        after = widths[widths.index(4) :]
        # Its share beside the other job is two lanes, and it is told no fewer; and it is
        # told a width when its lanes change, not at each worker's end: down to two and up
        # again is four lines, where some twenty workers ended meanwhile.
        self.assertEqual((min(after), widths[-1]), (2, 4), (widths, lanes))
        self.assertLessEqual(len(after), 8, (widths, lanes))

    def test_narrowed_for_units_of_its_own_job_it_widens_again_when_they_are_done(self):
        # 2026-12-06: the units wait for lanes while the process has tokens: its offers are
        # withdrawn and it is told its least width. It then holds one of one and says nothing
        # more, and no offer was made for it again: it stayed at one lane to its end with the
        # budget free.
        code, rec, said = self.job(
            "a",
            [self.until(self.follower("greedy", 0.1, lag=0.2), 3, 1, 4)]
            + [self.stamp("first", 1.0)]
            + [self.stamp("u%d" % i, 0.5, after=["first"]) for i in range(3)],
            version="0.9",
        )
        lanes = self.lanes()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        widths = self.widths()
        self.assertIn(3, widths, lanes)
        self.assertEqual(min(widths[widths.index(3) :]), 1, (widths, lanes))
        self.assertEqual(widths[-1], 4, (widths, lanes))
        self.assertLessEqual(self.server.peak, 4, lanes)

    def test_a_process_that_holds_more_than_its_width_is_ended_and_its_lanes_are_free(self):
        code, rec, said = self.job("a", [self.follower("breach", 30.0)], version="0.9")
        self.assertEqual(code, 2, (said, self.lanes()))
        self.assertTrue(
            any("does not keep to the width" in e for e in rec["errors"]), rec["errors"]
        )
        # Each of b's units holds its lane until the four have run at once, 30 s at most: under
        # load units of 0.3 s that start one by one need not overlap. Had a's lanes not come
        # free, they would wait the 30 s and the test fail as before, later.
        b = [self.unit("b%d" % i, 0.3, wait=(self.times, "b", 4)) for i in range(4)]
        code, rec, said = self.job("b", b)
        self.assertEqual(code, 0, said)
        self.assertEqual(self.most_at_once(), 4)

    def test_its_tokens_are_given_back_when_it_ends_for_the_units_after_it(self):
        # The review of 0.21.2, DR-1: from 0.18.4 a build that ended kept the tokens it held,
        # and its offers stood, until the job's end. The four units after it each hold their
        # lane until the four have run at once, 30 s at most: with the tokens kept they ran
        # one at a time.
        # The tool ends once it has been told all four lanes: 1.5 s were once too few for that.
        after = ["u%d" % i for i in range(4)]
        tool = self.until(self.follower("greedy", 0.1), 4)
        code, rec, said = self.job(
            "a",
            [tool] + [self.unit(n, 0.3, wait=(self.times, "u", 4), after=["tool"]) for n in after],
            version="0.9",
        )
        lanes = self.lanes()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        self.assertEqual(max(self.widths()), 4, lanes)
        self.assertEqual(self.most_at_once(after), 4, lanes)

    def test_a_process_that_says_nothing_holds_its_least_lanes_and_no_more(self):
        code, rec, said = self.job("a", [self.follower("silent", 1.0, width=(2, 4))], version="0.9")
        self.assertEqual(code, 0, (said, self.lanes()))
        self.assertEqual(self.widths(), [2])
        self.assertEqual(self.server.peak, 2, self.lanes())
        self.assertTrue(any("said no `held`" in w for w in rec["warnings"]), rec["warnings"])

    # An even share between a job's builds (topics/following-width.md section 13). Before it
    # the first to speak had every lane, and the other its least width until the first ended.

    def named(self, name, mode, seconds, lag=0.0, delay=0.0, width=(1, 4), after=None, told=None):
        # `after` names the one that speaks first, as in `test_drover.Follows`: this one
        # waits until that one has been told a width, and then its delay. By the delay
        # alone the order went by which process started first, and in a full run that was
        # once the wrong one.
        env = {"FOLLOW_LOG": os.path.join(self.dir, "widths-%s.txt" % name)}
        if after:
            env["FOLLOW_AFTER"] = os.path.join(self.dir, "widths-%s.txt" % after)
        if told:  # and until it has been told so many
            env["FOLLOW_AFTER_WIDTH"] = str(told)
        return {
            "name": name,
            "plain": True,
            "width": list(width),
            "follows": True,
            "env": env,
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "follow.py"),
                mode,
                str(seconds),
                str(lag),
                str(delay),
            ],
        }

    def told(self, name):
        return [
            int(line.split()[1])
            for line in text(os.path.join(self.dir, "widths-%s.txt" % name)).splitlines()
        ]

    def test_two_that_follow_come_to_an_even_share(self):
        # Four lanes. `a` speaks first and is told three; `b` speaks 0.3 s later.
        even = {"a": (3, 2), "b": (1, 2)}
        b = self.named("b", "greedy", 1.0, lag=0.2, delay=0.3, after="a", told=3)
        code, rec, said = self.job(
            "a",
            [
                self.until(self.named("a", "greedy", 1.0, lag=0.2), **even),
                self.until(b, **even),
            ],
            version="0.9",
        )
        lanes = self.lanes()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        a, b = self.told("a"), self.told("b")
        self.assertIn(3, a, lanes)
        self.assertEqual(min(a[a.index(3) :]), 2, (a, lanes))
        self.assertEqual(b[:2], [1, 2], (b, lanes))
        self.assertLessEqual(self.server.peak, 4, lanes)

    def test_two_whose_held_dips_come_to_an_even_share(self):
        # Found by a trial with a real tool (topics/following-width.md section 16): a pool
        # says one lane fewer each time a worker ends and one more when the next has started,
        # and each such dip began the smaller one's half second anew and took back what had
        # been asked of the larger. Four lanes; `a` speaks first and is told three.
        # `b` outlasts `a`, which would be told more once `b` is gone.
        even = {"a": (3, 2), "b": (1, 2)}
        b = self.named("b", "pool", 3.0, lag=0.3, delay=0.3, after="a", told=3)
        code, rec, said = self.job(
            "a",
            [
                self.until(self.named("a", "pool", 2.0, lag=0.3), **even),
                self.until(b, **even),
            ],
            version="0.9",
        )
        lanes = self.lanes()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        a, b = self.told("a"), self.told("b")
        self.assertIn(3, a, lanes)
        down = a[a.index(3) :]
        self.assertEqual(min(down), 2, (a, lanes))
        self.assertEqual(down, sorted(down, reverse=True), (a, lanes))
        self.assertEqual(b[:2], [1, 2], (b, lanes))
        self.assertLessEqual(self.server.peak, 4, lanes)

    def test_the_larger_makes_no_offer_while_the_smaller_goes_without(self):
        # Found by a trial (topics/following-width.md section 15). When the larger had come
        # down to one lane above the smaller it offered for the lane it had just given, and
        # Warden, which in that pass still had the smaller one's old level, could grant it
        # back. Whether it did was a race; that the offer was made is not.
        import drover.run

        offer, wrong = drover.run.Runner.offer_tokens, []

        def watched(runner, js, n):
            if n > 0:
                wrong.extend(
                    (js.key, js.base + js.out, b.key, b.base + b.out)
                    for b in runner.builds
                    if b is not js and b.hungry is not None and b.base + b.out < js.base + js.out
                )
            return offer(runner, js, n)

        even = {"a": (3, 2), "b": (1, 2)}
        b = self.named("b", "greedy", 1.5, lag=0.2, delay=0.3, after="a", told=3)
        drover.run.Runner.offer_tokens = watched
        try:
            code, rec, said = self.job(
                "a",
                [
                    self.until(self.named("a", "greedy", 1.5, lag=0.2), **even),
                    self.until(b, **even),
                ],
                version="0.9",
            )
        finally:
            drover.run.Runner.offer_tokens = offer
        lanes = self.lanes()
        self.assertEqual(code, 0, (said, lanes))
        self.assertEqual(wrong, [], lanes)
        a = self.told("a")
        self.assertEqual(min(a[a.index(3) :]), 2, (a, lanes))  # it did come down for `b`

    def test_one_that_uses_one_lane_gives_the_rest_to_one_that_would_use_them(self):
        # Eight lanes. `a` is told seven and holds one; `b`, which speaks later and ends
        # first, has them but for the one lane left to `a` above what it holds. `a` takes what
        # it is given until it has the seven: as one that held one lane from the first, it was
        # never told them on a full machine, where its word that it used one of two came before
        # the grants of the rest (bootstrap/kept/20270101-192403-31756).
        self.server.d.s.budget = 8  # before any job has said hello
        then = {"a": (7, 2), "b": (6,)}
        wide = {"width": (1, 8), "lag": 0.2}
        b = self.named("b", "greedy", 0.5, delay=0.3, after="a", told=7, **wide)
        a = self.named("a", "greedy", 1.5, width=(1, 8))
        a["env"]["FOLLOW_RESTS"] = "7"
        code, rec, said = self.job(
            "a",
            [
                self.until(a, **then),
                self.until(b, **then),
            ],
            version="0.9",
        )
        lanes = self.lanes()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        a, b = self.told("a"), self.told("b")
        self.assertIn(7, a, (a, b, said, lanes))
        self.assertEqual(a[a.index(7) :][1:2], [2], (a, lanes))  # told seven, and then two
        self.assertEqual(max(b), 6, (b, lanes))
        self.assertLessEqual(self.server.peak, 8, lanes)

    def test_a_build_in_one_long_edge_gives_the_tokens_it_passed_over(self):
        # Found by a trial (topics/following-width.md section 15). Eight lanes. The build's
        # one edge takes four seconds: it takes none of the tokens granted with it and prints
        # no status line until its end. The tool was given one at a time while the build had
        # two lanes more, and stopped at four; now the build keeps one and the tool has six.
        self.server.d.s.budget = 8  # before any job has said hello
        build = {
            "name": "build",
            "plain": True,
            "tool": "ninja",
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "fakeninja.py"),
                "late",
                "1",
                "4",
            ],
        }  # as the real ninja: it says nothing until its line
        code, rec, said = self.job(
            "a",
            [build, self.named("tool", "greedy", 3.0, lag=0.2, width=(1, 8))],
            version="0.9",
            env={"DROVER_TEST_TIMES": self.times},
        )
        lanes = self.lanes()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        self.assertEqual(max(self.told("tool")), 6, lanes)
        self.assertLessEqual(self.server.peak, 8, lanes)

    def test_a_build_whose_short_edges_are_over_is_not_taken_to_want_more(self):
        # Found by a trial with the real ninja (topics/following-width.md section 19). Seven
        # edges of the build end at 0.3 s and one runs for four seconds. Its last status line
        # counts the edge that ended as running, so by its lines the build used every token it
        # had left: the tool was asked for a lane for it, three times, and the lanes lay free.
        self.server.d.s.budget = 8  # before any job has said hello
        build = {
            "name": "build",
            "plain": True,
            "tool": "ninja",
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "fakeninja.py"),
                "late",
                "8",
                "0.3",
                "4",
            ],
        }
        code, rec, said = self.job(
            "a",
            [build, self.named("tool", "greedy", 3.0, lag=0.2, width=(1, 8))],
            version="0.9",
            env={"DROVER_TEST_TIMES": self.times},
        )
        lanes = self.lanes()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (said, lanes))
        tool = self.told("tool")
        self.assertIn(6, tool, lanes)
        self.assertEqual(tool[tool.index(6) :], [6], (tool, lanes))
        self.assertLessEqual(self.server.peak, 8, lanes)


class Stalled:
    """A stand-in for Warden that welcomes one job, answers its pings and grants what it
    offers. It says its state `late` seconds after it was asked, with `state` in it."""

    def __init__(self, pipe, late=0.0, **state):
        from multiprocessing.connection import Listener

        self.late, self.state = late, state
        self.listener = Listener(pipe, "AF_PIPE")
        self.got, self.over = [], False
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        from drover import SPEC, VERSION

        conn = self.listener.accept()

        def send(obj):
            conn.send_bytes(json.dumps(obj).encode("utf-8"))

        while not self.over:
            try:
                if not conn.poll(0.02):
                    continue
                msg = json.loads(conn.recv_bytes().decode("utf-8"))
                self.got.append(msg)
                t = msg.get("t")
                if t == "watch":
                    then = time.perf_counter() + self.late
                    while time.perf_counter() < then and not self.over:
                        time.sleep(0.02)
                    state = {"t": "state", "release": VERSION, "spec": SPEC, "pid": os.getpid()}
                    send(dict(state, **self.state))
                elif t == "hello":
                    send({"t": "welcome", "id": "J-1", "budget": 3})
                elif t == "ping":
                    send({"t": "pong", "key": msg.get("key")})
                elif t == "offer":
                    for u in msg["units"]:
                        send({"t": "go", "k": u["k"]})
            except (EOFError, OSError):
                break
        conn.close()

    def end(self):
        self.over = True
        self.thread.join(5)
        self.listener.close()


@unittest.skipUnless(sys.platform == "win32", "Warden's pipe is a named pipe of Windows")
class Silence(unittest.TestCase):
    """Drover's pings over a real pipe (design-server 8.1). What Drover does when Warden is
    silent with its pipe whole, and when its own clock stands still, is tested on a set clock
    (`test_drover_clock.Silence`); here, that the pings and the answers pass the pipe."""

    def setUp(self):
        import drover.run

        self.pipe = new_pipe(self, "-silent")
        self.dir = tempfile.mkdtemp(prefix="warden-test-")
        self.kept = {n: getattr(drover.run, n) for n in ("PING_EVERY", "SILENT_SAY", "SILENT_END")}
        self.warden = None

    def tearDown(self):
        import drover.run

        for name, value in self.kept.items():
            setattr(drover.run, name, value)
        if self.warden:
            self.warden.end()
        shutil.rmtree(self.dir, ignore_errors=True)

    def clocks(self, every, say, end):
        import drover.run

        drover.run.PING_EVERY, drover.run.SILENT_SAY, drover.run.SILENT_END = every, say, end

    def job(self, secs, say=None, stop_input=None, **header):
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                dict(
                    {
                        "project": "t",
                        "job": "a",
                        "version": "0.2",
                        "processes": [
                            {
                                "name": "u",
                                "plain": True,
                                "run": [sys.executable, "-c", "import time; time.sleep(%s)" % secs],
                            }
                        ],
                    },
                    **header,
                ),
                f,
            )
        said, logs = [], os.path.join(self.dir, "logs")

        def note(text):
            said.append((time.perf_counter(), text))
            if say:
                say(text)

        code = run(path, logs=logs, say=note, warden=self.pipe, stop_input=stop_input)
        record = None
        if os.path.exists(os.path.join(logs, "result.json")):
            with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
                record = json.load(f)
        return code, record, said

    def test_drover_pings_with_a_unit_running_and_a_warden_that_answers_is_not_silent(self):
        # Silence is said after 2 s, not 0.6: a pong took longer in a full run (2026-12-18).
        # The unit runs twice that, so that a Warden judged silent would be seen.
        self.clocks(0.2, 2.0, 30)
        self.warden = Stalled(self.pipe)
        code, rec, said = self.job(4.0)
        self.assertEqual(code, 0, said)
        keys = [m["key"] for m in self.warden.got if m.get("t") == "ping"]
        self.assertGreaterEqual(len(keys), 4, self.warden.got)
        self.assertEqual(len(set(keys)), len(keys))
        self.assertFalse([s for _, s in said if "answered nothing" in s], said)

    def test_a_warden_slow_to_say_its_state_is_waited_for(self):
        # The run went on after 5 s as if Warden had said nothing of itself: the job's folder was
        # not under Warden's root, and an older Warden was not seen (the review of 0.21.2, DS-5).
        root = os.path.join(self.dir, "root")
        self.clocks(5.0, 1.0, 60)
        self.warden = Stalled(self.pipe, late=6.0, temp=root, release="0.9.0")
        code, rec, said = self.job(0.1)
        self.assertEqual(code, 0, said)
        hello = [m for m in self.warden.got if m.get("t") == "hello"]
        self.assertRegex(hello[0]["temp"] or "", "^J-", said)
        # What is said before the job begins: on a full machine Warden may be a second late again
        # while the unit runs, and that is said too.
        texts = [s for _, s in said]
        texts = texts[: next(i for i, s in enumerate(texts) if "Warden found" in s)]
        self.assertEqual(len([s for s in texts if "has answered nothing for" in s]), 1, said)
        self.assertEqual(len([s for s in texts if "Warden answers, after" in s]), 1, said)
        self.assertEqual(len([w for w in rec["warnings"] if "is release 0.9.0" in w]), 1, rec)

    def test_a_warden_that_never_says_its_state_is_given_up(self):
        self.clocks(5.0, 0.5, 2.0)
        self.warden = Stalled(self.pipe, late=600.0)
        code, rec, said = self.job(0.1)
        self.assertEqual((code, rec), (3, None), said)
        self.assertIn("past the 2 s that a silent Warden is waited for", said[-1][1])
        self.assertEqual([m["t"] for m in self.warden.got], ["watch"])

    def test_a_stop_ends_the_wait_for_warden_s_state(self):
        self.clocks(5.0, 0.5, 60)
        self.warden = Stalled(self.pipe, late=600.0)
        r, w = os.pipe()

        def say(text):
            if "has answered nothing for" in text:
                os.write(w, b"stop\n")

        try:
            code, rec, said = self.job(0.1, say=say, stop_input=r)
        finally:
            os.close(w)  # first: its end lets Drover's reader go
            os.close(r)
        self.assertEqual((code, rec), (5, None), said)
        self.assertIn("stopped on request before the job began", said[-1][1])

    def status(self, *words):
        """What `drover status` prints, and its exit code; it waits `answer` seconds for Warden."""
        import contextlib
        import io

        from drover.__main__ import main

        out = io.StringIO()
        env = mock.patch.dict(os.environ, WARDEN_PIPE=self.pipe)
        wait = mock.patch("drover.__main__.ANSWER", self.answer, create=True)
        with env, wait, contextlib.redirect_stdout(out):
            code = main(["status", *words])
        return code, out.getvalue()

    answer = 0.5

    def test_status_waits_for_a_warden_that_is_slow(self):
        # It gave up after 5 s and said that no Warden is listening.
        self.answer = 30.0
        self.warden = Stalled(self.pipe, late=6.0)
        code, out = self.status("--json")
        self.assertEqual((code, json.loads(out)["state"]["pid"]), (0, os.getpid()))

    def test_status_says_of_a_warden_that_does_not_answer_that_it_listens(self):
        self.warden = Stalled(self.pipe, late=600.0)
        code, out = self.status()
        self.assertEqual(code, 3, out)
        self.assertIn("Warden (process %d) is listening and has not answered" % os.getpid(), out)

    def test_status_json_tells_a_warden_that_does_not_answer_from_none(self):
        self.warden = Stalled(self.pipe, late=600.0)
        code, out = self.status("--json")
        got = json.loads(out)
        self.assertEqual((code, got["state"]), (3, None))
        self.assertEqual(got["warden"], {"release": None, "spec": None})

    def test_status_past_says_of_a_warden_that_does_not_answer_that_it_listens(self):
        import io

        from drover.__main__ import past

        self.warden = Stalled(self.pipe)  # it passes the question over
        out = io.StringIO()
        with mock.patch("drover.__main__.ANSWER", self.answer, create=True):
            self.assertEqual(past(5, out=out, pipe=self.pipe), 3)
        self.assertIn("Warden is listening and has not answered", out.getvalue())

    def test_status_watch_says_of_a_warden_that_has_not_answered_that_it_listens(self):
        import io

        from drover.__main__ import watch

        self.warden = Stalled(self.pipe, late=600.0)
        out = io.StringIO()
        self.assertEqual(watch(0.2, rounds=2, out=out, pipe=self.pipe), 0)
        self.assertEqual(out.getvalue().count("is listening and has not answered yet"), 2)
        self.assertNotIn("no Warden", out.getvalue())

    def test_a_send_does_not_wait_for_a_warden_that_does_not_read(self):
        from multiprocessing.connection import Listener

        with Listener(self.pipe, "AF_PIPE") as listener:
            link = Link.connect(self.pipe)
            conn = listener.accept()
            t0 = time.perf_counter()
            for i in range(200):
                link.send({"t": "done", "k": i, "pad": "x" * 65536})
            self.assertLess(time.perf_counter() - t0, 1.0)
            link.close()  # gives up on what is queued, after a moment
            self.assertLess(time.perf_counter() - t0, 6.0)
            conn.close()


# A Drover that stops reading: it greets Warden, then asks for more than the pipe holds and
# reads none of the answers, its connection whole.
DEAF = (
    "import json, os, sys, time\n"
    "from multiprocessing.connection import Client\n"
    "conn = Client(sys.argv[1], 'AF_PIPE')\n"
    "def send(obj):\n"
    "    conn.send_bytes(json.dumps(obj).encode('utf-8'))\n"
    "send({'t': 'hello', 'v': sys.argv[2], 'job': {'project': 't', 'job': 'deaf',\n"
    "      'pid': os.getpid()}})\n"
    "assert conn.poll(10) and b'welcome' in conn.recv_bytes()\n"
    "for i in range(64):\n"
    "    send({'t': 'ping', 'key': 'x' * 8192})\n"
    "time.sleep(120)\n"
)


class NotReading(WardenCase):
    """Warden's sends are off its loop (design-server 8.1; owner, 2026-12-04)."""

    grace = 1.5

    def setUp(self):
        import warden.connections

        self.kept = (warden.connections.NOT_READING, warden.connections.NOT_READING_CLOSE)
        # Three seconds: a test that looks after half a second still finds it not yet shown
        # when the machine is full.
        warden.connections.NOT_READING, warden.connections.NOT_READING_CLOSE = 3.0, 2.0
        super().setUp()

    def tearDown(self):
        import warden.connections

        super().tearDown()
        warden.connections.NOT_READING, warden.connections.NOT_READING_CLOSE = self.kept

    def test_a_drover_that_does_not_read_holds_nobody_up_and_is_shown_closed_and_ended(self):
        from warden import PROTOCOL

        deaf = subprocess.Popen([sys.executable, "-c", DEAF, self.pipe, PROTOCOL])
        try:
            deadline = time.time() + 20
            while not self.log and time.time() < deadline:  # Warden says when it reads on
                time.sleep(0.05)
                if self.state()["jobs"]:
                    break
            time.sleep(0.5)
            # Warden answers a watcher at once, and runs another job, while it cannot write.
            # When it is shown and closed is tested on a set clock (`test_warden_clock.NotReading`).
            t0 = time.perf_counter()
            self.assertEqual(self.state()["jobs"][0]["not_reading"], None)
            self.assertLess(time.perf_counter() - t0, 1.0)
            code, rec, said = self.job("n", [self.stamp("n0", 0.1)])
            self.assertEqual(code, 0, said)
            # It is shown as not reading, its connection is closed, and it is ended as any
            # Drover that lost its connection and did not exit: after the grace, with exit code 3.
            self.assertEqual(deaf.wait(15), 3)
            self.assertTrue(any("J-1 (t:deaf) is not reading" in s for s in self.log), self.log)
            self.assertTrue(any("its connection is closed" in s for s in self.log), self.log)
            self.assertTrue(any("was ended" in s for s in self.log), self.log)
            deadline = time.time() + 10
            while self.state()["jobs"] and time.time() < deadline:
                time.sleep(0.1)
            self.assertEqual(self.state()["jobs"], [])
        finally:
            if deaf.poll() is None:
                deaf.kill()

    def test_what_is_queued_is_written_before_a_stopping_warden_closes(self):
        # The answer to a question is queued; a stop right behind it still lets it out.
        from multiprocessing.connection import Client

        conn = Client(self.pipe, "AF_PIPE")
        try:
            for i in range(20):
                conn.send_bytes(json.dumps({"t": "ping", "key": i}).encode("utf-8"))
            deadline = time.time() + 5
            while self.server.q.qsize() and time.time() < deadline:
                time.sleep(0.01)
            time.sleep(0.3)
            self.server.stop()
            got = []
            try:
                while conn.poll(2):
                    got.append(json.loads(conn.recv_bytes().decode("utf-8"))["key"])
            except (EOFError, OSError):
                pass
            self.assertEqual(got, list(range(20)))
        finally:
            conn.close()


# A Drover that hangs with its connection whole: it greets Warden, offers a unit, pings as many
# times as it is told, and then sends nothing more.
MUTE = (
    "import json, os, sys, time\n"
    "from multiprocessing.connection import Client\n"
    "conn = Client(sys.argv[1], 'AF_PIPE')\n"
    "def send(obj):\n"
    "    conn.send_bytes(json.dumps(obj).encode('utf-8'))\n"
    "send({'t': 'hello', 'v': sys.argv[2], 'job': {'project': 't', 'job': 'mute',\n"
    "      'pid': os.getpid()}})\n"
    "assert conn.poll(10) and b'welcome' in conn.recv_bytes()\n"
    "send({'t': 'offer', 'units': [{'k': 1, 'unit': 'u'}]})\n"
    "for i in range(int(sys.argv[3])):\n"
    "    send({'t': 'ping', 'key': i})\n"
    "    time.sleep(0.2)\n"
    "time.sleep(120)\n"
)


class Silent(WardenCase):
    """A Drover that has pinged and sends nothing more, its connection whole (design-server
    8.2; owner, 2026-12-04: "Yes, both")."""

    def setUp(self):
        super().setUp()
        self.server.silence = 2.0
        self.mute = None

    def tearDown(self):
        if self.mute is not None:
            if self.mute.poll() is None:
                self.mute.kill()
            self.mute.wait(10)
        super().tearDown()

    def start(self, pings):
        from warden import PROTOCOL

        self.mute = subprocess.Popen([sys.executable, "-c", MUTE, self.pipe, PROTOCOL, str(pings)])
        deadline = time.time() + 20
        while time.time() < deadline:
            jobs = self.state()["jobs"]
            if jobs and jobs[0]["lanes"]:
                return
            time.sleep(0.05)
        self.fail("the stand-in did not get its lane")

    # The times, what the state and `status` say on the way and the rules around them are
    # tested on a set clock (`test_warden_clock.Silence`); here, the real process.
    def test_a_drover_that_pinged_and_sends_nothing_is_shown_and_then_ended(self):
        self.start(3)
        # Its process is ended with the exit code of a job that lost its Warden, and what it
        # held is free.
        self.assertEqual(self.mute.wait(15), 3)
        self.assertTrue(any("J-1 (t:mute) has sent nothing for" in s for s in self.log), self.log)
        self.assertTrue(
            any("with its connection whole; process" in s and "was ended" in s for s in self.log),
            self.log,
        )
        deadline = time.time() + 10
        while self.state()["jobs"] and time.time() < deadline:
            time.sleep(0.1)
        state = self.state()
        self.assertEqual((state["jobs"], state["used"]), ([], 0))

    def test_a_job_whose_drover_pings_is_not_ended(self):
        import drover.run

        kept, drover.run.PING_EVERY = drover.run.PING_EVERY, 0.2
        try:
            code, rec, said = self.job("a", [self.stamp("a0", 4.0)])
        finally:
            drover.run.PING_EVERY = kept
        self.assertEqual(code, 0, said)
        self.assertFalse([s for s in self.log if "sent nothing" in s], self.log)


class Cycle(WardenCase):
    """The cycle check (design-server 5; owner, 2026-12-04: "Build it"): jobs that each hold
    for their whole run what another waits for."""

    budget = 6
    BOTH = [{"name": "x", "scope": "machine"}, {"name": "y", "scope": "machine"}]

    def holder(self, name, holds, wants, first=1.5):
        """A job that holds `holds` for its run; after a first unit, its next one needs `wants`."""
        return (
            name,
            [
                self.stamp(name + "-first", first),
                self.stamp(
                    name + "-next", 0.3, after=[name + "-first"], defaults={"needs": [wants]}
                ),
            ],
            {"resources": self.BOTH, "needs": [holds]},
        )

    def test_two_jobs_that_each_hold_what_the_other_waits_for_one_is_refused_the_other_runs(self):
        t0 = time.perf_counter()
        a, b = self.together(self.holder("a", "x", "y"), self.holder("b", "y", "x"))
        self.assertLess(time.perf_counter() - t0, 30)
        codes = sorted([a[0], b[0]])
        self.assertEqual(codes, [0, 1], (a[2], b[2], self.log))
        lost, won = (a, b) if a[0] == 1 else (b, a)
        # The job that closed the cycle: its waiting unit is not run, and says why; it is not
        # a failed test. Its first unit passed.
        units = {u["name"]: u for u in lost[1]["units"]}
        refused = [u for n, u in units.items() if n.endswith("-next")][0]
        self.assertEqual(refused["result"], None)
        self.assertIn("a cycle of jobs that each hold what another waits for", refused["why"])
        self.assertIn("holds x, waits for y", refused["why"])
        self.assertIn("holds y, waits for x", refused["why"])
        self.assertEqual(lost[1]["counts"], {"pass": 1, "fail": 0, "error": 0, "skip": 0})
        self.assertTrue(any("is not run" in s and "cycle" in s for s in lost[2]), lost[2])
        # The other one ran whole, once the first had ended and given up what it held.
        self.assertEqual(won[1]["counts"]["pass"], 2, won[2])
        self.assertEqual(len([s for s in self.log if "a cycle of jobs" in s]), 1, self.log)
        self.assertEqual((self.state()["jobs"], self.state()["used"]), ([], 0))

    def test_a_job_that_waits_for_a_holder_that_is_running_is_not_refused(self):
        # a holds x and waits for y; b holds y and needs nothing of a's: no cycle. a waits
        # until b has ended, more than a second with nothing running, and then runs.
        a, b = self.together(
            self.holder("a", "x", "y", first=1.0),
            ("b", [self.stamp("b-long", 4.0)], {"resources": self.BOTH, "needs": ["y"]}),
        )
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2], self.log))
        self.assertEqual(a[1]["counts"]["pass"], 2)
        self.assertFalse([s for s in self.log if "cycle" in s], self.log)
        spans = self.spans()
        self.assertGreater(spans["a-next"][0], spans["b-long"][1])


def cpu_seconds(popen):
    """The CPU time a process has used so far."""
    import ctypes
    from ctypes import wintypes

    made, gone, kernel, user = (wintypes.FILETIME() for _ in range(4))
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    if not k32.GetProcessTimes(int(popen._handle), made, gone, kernel, user):
        raise ctypes.WinError(ctypes.get_last_error())
    return sum((t.dwHighDateTime << 32 | t.dwLowDateTime) for t in (kernel, user)) / 1e7


@unittest.skipUnless(sys.platform == "win32", "Warden's busywork is started as on Windows")
class Busywork(unittest.TestCase):
    """The processes that spin (warden/load.py), with no Warden."""

    def uses(self, proc, secs):
        """Waits until `proc` has used so many CPU seconds more. A spinner runs below normal
        priority, and on a full machine it gets little in any one second."""
        most, end = cpu_seconds(proc) + secs, time.time() + 20
        while cpu_seconds(proc) < most and time.time() < end:
            time.sleep(0.05)
        self.assertGreaterEqual(cpu_seconds(proc), most)

    def test_a_spinner_spins_from_spin_to_rest_and_all_end_at_close(self):
        from warden.load import Spinners

        s = Spinners()
        try:
            self.assertEqual(s.set(2), 2)
            a, b = s.procs
            self.uses(a, 0.2)
            self.uses(b, 0.2)
            # One lane was granted: the last one rests, at once, and the other goes on.
            self.assertEqual(s.set(1), 1)
            time.sleep(0.2)
            b0 = cpu_seconds(b)
            self.uses(a, 0.3)
            self.assertLess(cpu_seconds(b) - b0, 0.1)
            # It spins again when a lane falls free, and no third process is started for it.
            self.assertEqual(s.set(2), 2)
            self.assertEqual(s.procs, [a, b])
            self.uses(b, 0.1)
            # One that has gone by itself is replaced.
            a.kill()
            a.wait(5)
            self.assertEqual(s.set(2), 2)
            self.assertEqual((len(s.procs), s.procs[0]), (2, b))
        finally:
            procs = list(s.procs)
            s.close()
        self.assertEqual((s.procs, s.spinning), ([], 0))
        self.assertTrue(all(p.poll() is not None for p in procs))


class SystemLoad(WardenCase):
    """System load (topics/system-load.md): while a job holds `system-load` the lanes to share
    are raised for every job, and Warden keeps those that nothing uses in busywork."""

    budget = 2
    raised = 4

    def setUp(self):
        super().setUp()
        self.server.d.load = (self.server.d.load[0], self.raised)
        # The spinners are kept for a while after the load (`test_warden_clock.Busywork`).
        kept = mock.patch("warden.server.SPINNERS_KEPT", 0.5)
        kept.start()
        self.addCleanup(kept.stop)

    def assertNoSpinnerLeft(self):
        end = time.time() + 20
        while time.time() < end and self.server.spinners.procs:
            time.sleep(0.05)
        self.assertEqual(self.server.spinners.procs, [])

    def watch(self, stop, seen):
        while not stop.is_set():
            s = self.state()
            seen.append((s["budget"], s["used"], s["load"]["held"], s["load"]["spinning"]))
            time.sleep(0.03)

    def while_loaded(self, loaded, other):
        """Run `loaded`, and `other` once system load is seen to be held; the states seen."""
        seen, stop, out = [], threading.Event(), {}
        watcher = threading.Thread(target=self.watch, args=(stop, seen))
        first = threading.Thread(
            target=lambda: out.update(loaded=self.job(*loaded[:2], **loaded[2]))
        )
        watcher.start()
        first.start()
        end = time.time() + 20
        while time.time() < end and not any(s[2] and s[3] for s in seen):
            time.sleep(0.02)
        if other:
            out["other"] = self.job(*other[:2], **other[2])
        first.join(60)
        # Until load is seen let go, 20 s at most: a fixed 0.6 s still saw it held in a stall
        # of the machine (2026-12-18).
        end = time.time() + 20
        while time.time() < end and (not seen or seen[-1][2]):
            time.sleep(0.05)
        time.sleep(0.3)
        stop.set()
        watcher.join(10)
        return out, seen

    def test_the_lanes_are_raised_for_every_job_and_the_free_ones_are_in_busywork(self):
        # The other job's units hold their lanes until three have run at once, and `long` holds
        # system load until then, however far apart a full machine starts them.
        three = (self.times, "o", 3)
        out, seen = self.while_loaded(
            ("loaded", [self.unit("long", 2.0, wait=three)], {"needs": ["system-load"]}),
            ("other", [self.unit("o%d" % i, 1.0, wait=three) for i in range(6)], {}),
        )
        self.assertEqual((out["loaded"][0], out["other"][0]), (0, 0), out)
        held = [s for s in seen if s[2]]
        # Before the other job: one lane in use, three in busywork, four to share.
        self.assertIn((4, 1, True, 3), held)
        # The other job's units have the raised lanes, by the usual order: three beside the one.
        self.assertEqual(self.most_at_once(["o%d" % i for i in range(6)]), 3)
        self.assertEqual(self.server.peak, 4)
        # A lane in busywork is free: with every lane in use nothing spins, and the lanes in use
        # and those in busywork are never more than the four.
        self.assertIn((4, 4, True, 0), held)
        self.assertEqual([s for s in seen if s[1] + s[3] > 4], [])
        # Let go, the lanes are the settings' again, and soon no spinner is left.
        self.assertEqual(seen[-1], (2, 0, False, 0))
        self.assertNoSpinnerLeft()
        log = "\n".join(self.log)
        self.assertIn("system load is held by t:loaded: the lanes to share are 4, not 2", log)
        self.assertIn("system load is let go: the lanes to share are 2 again", log)

    def test_the_jobs_are_told_the_lanes_and_come_down_by_themselves(self):
        # `other` begins before the load and outlives it: it is told four lanes and then two,
        # nothing of it is ended, and its last units run two at a time.
        #
        # It has 24 units, so that its last four begin when the load is over. It had 12, and
        # its last two were to begin then: that failed on a full machine, and three times of
        # fifteen beside a full run of the tests. The loaded job can be a second late twice.
        # `other`, there first, has the raised lanes before the loaded job has a unit on
        # offer; and the lane `wait` gives back goes to `other` before `long` is on offer.
        # Each time the loaded job has its lane only when a unit of `other` ends.
        sent, send = [], self.server._send

        def noting(conn, msg):
            if msg.get("t") == "budget":
                sent.append(msg["n"])
            return send(conn, msg)

        self.server._send = noting
        a, b = self.together(
            ("other", [self.stamp("o%d" % i, 1.0) for i in range(24)], {}),
            (
                "loaded",
                [self.stamp("wait", 0.5), self.stamp("long", 1.5, after=["wait"])],
                {"needs": ["system-load"]},
            ),
        )
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        self.assertEqual(a[1]["counts"]["pass"], 24)
        self.assertEqual(sorted(set(sent)), [2, 4])
        self.assertEqual(sent[-1], 2)
        self.assertEqual(self.server.peak, 4)
        spans = self.spans()
        t0 = min(v[0] for v in spans.values())
        told = (
            sorted((round(v[0] - t0, 2), round(v[1] - t0, 2), n) for n, v in spans.items()),
            sent,
            a[2],
            b[2],
            self.log,
        )
        others = sorted(v for n, v in spans.items() if n.startswith("o"))
        over = max(spans["long"][1], spans["wait"][1])
        # A unit takes a while to begin after its grant, on a full machine over a second: one
        # granted on the raised lanes can begin when the load is over. By their place in the
        # order, not by a time, the last four were granted after it.
        self.assertGreater(others[-4][0], over, told)
        for began, _ in others[-4:]:
            self.assertLessEqual(
                sum(1 for x, y in others if x <= began < y), 2, (round(began - t0, 2), told)
            )
        self.assertEqual(self.state()["budget"], 2)

    def test_a_job_that_arrives_has_a_raised_lane_for_its_first_unit(self):
        # `other` is there first, has the two lanes, and has more units on offer. The loaded
        # job says `hello` and offers `first` a moment later. The raised lanes are shared when
        # `first` is on offer: it begins beside a third unit of `other`, and does not wait
        # for a unit of `other` to end, as it did when its `hello` raised the lanes.
        # `other`'s units hold their lanes until `first` has begun, 30 s at most, however late a
        # full machine starts it: were `first` to wait for one of them to end, it would begin
        # only after 30 s.
        out = {}
        first = (self.times, "first", 1)

        def other():
            out["other"] = self.job(
                "other", [self.unit("o%d" % i, 1.5, wait=first) for i in range(8)]
            )

        t = threading.Thread(target=other)
        t.start()
        end = time.time() + 20
        while time.time() < end and len(os.listdir(self.times)) < 2:
            time.sleep(0.02)
        out["loaded"] = self.job("loaded", [self.unit("first", 0.5)], needs=["system-load"])
        t.join(60)
        self.assertEqual((out["loaded"][0], out["other"][0]), (0, 0), out)
        spans = self.spans()
        t0 = min(v[0] for v in spans.values())
        told = (
            sorted((round(v[0] - t0, 2), round(v[1] - t0, 2), n) for n, v in spans.items()),
            out["loaded"][2],
            self.log,
        )
        self.assertLess(
            spans["first"][0], min(v[1] for n, v in spans.items() if n != "first"), told
        )
        self.assertEqual(self.server.peak, 4, told)

    def test_a_process_that_holds_it_raises_the_lanes_while_it_runs(self):
        out, seen = self.while_loaded(
            (
                "unit",
                [
                    self.stamp("first", 1.0),
                    self.stamp("held", 2.5, holds=["system-load"], after=["first"]),
                ],
                {},
            ),
            None,
        )
        self.assertEqual(out["loaded"][0], 0, out)
        self.assertIn((4, 1, True, 3), seen)
        # Not before its unit ran, and not after.
        self.assertEqual(seen[0][2], False)
        self.assertEqual(seen[-1], (2, 0, False, 0))
        self.assertNoSpinnerLeft()

    def test_a_unit_above_the_settings_budget_is_refused_beside_another_job_s_load(self):
        """The review of 0.17.2, DI-10: whether such a unit was refused depended on whether
        another job held the load. It is judged by the settings' budget, unless its own job
        asks for the load (owner, 2026-12-12: "A: settings', own load")."""
        out, seen = self.while_loaded(
            ("loaded", [self.stamp("long", 4.0)], {"needs": ["system-load"]}),
            ("other", [self.stamp("wide", 0.1, defaults={"w": 3})], {}),
        )
        code, rec, said = out["other"]
        self.assertEqual(code, 1, said)
        self.assertIn("above the budget of 2", rec["units"][0]["why"])
        self.assertEqual(out["loaded"][0], 0, out["loaded"][2])
        # A job that asks for the load itself has the raised lanes for its units.
        code, rec, said = self.job(
            "own", [self.stamp("own", 0.1, defaults={"w": 3})], needs=["system-load"]
        )
        self.assertEqual(code, 0, said)

    def test_a_job_with_a_width_that_waits_for_another_keeps_no_lanes_from_it(self):
        """The review of 0.17.2, DI-8b: the `timing` unit of `blk` waits for the load that `h`
        holds for its run; `h`'s unit of three lanes waited for those of the block that
        `--width` was, and the default wait limit ended `blk`. Both pass now."""
        from unittest import mock

        import drover.run

        out = {}
        with mock.patch.object(drover.run, "WAIT_LIMIT", 3.0):
            b = threading.Thread(
                target=lambda: out.update(
                    blk=self.job(
                        "blk",
                        [
                            self.stamp("first", 1.5),
                            self.stamp("timed", 0.1, priority="timing", after=["first"]),
                        ],
                        width=2,
                        version="0.17",
                    )
                )
            )
            b.start()
            end = time.time() + 10
            while time.time() < end and not os.listdir(self.times):
                time.sleep(0.02)
            h = threading.Thread(
                target=lambda: out.update(
                    h=self.job(
                        "h", [self.stamp("wide", 0.1, defaults={"w": 3})], needs=["system-load"]
                    )
                )
            )
            h.start()
            b.join(60)
            h.join(60)
        self.assertIn("blk", out, "the job with a width did not end")
        code, rec, said = out["blk"]
        self.assertEqual(code, 0, said)
        self.assertEqual(out["h"][0], 0, out["h"][2])

    def test_status_says_who_holds_it(self):
        from drover.link import status_text

        got = {}

        def look():
            end = time.time() + 20
            while time.time() < end and "state" not in got:
                s = self.state()
                if s["load"]["held"] and s["load"]["spinning"]:
                    got["state"] = s
                time.sleep(0.05)

        t = threading.Thread(target=look)
        t.start()
        code, rec, said = self.job("loaded", [self.stamp("long", 2.0)], needs=["system-load"])
        t.join(30)
        self.assertEqual(code, 0, said)
        s = got["state"]
        self.assertEqual(
            s["load"],
            {"lanes": 4, "usual": 2, "held": True, "holders": ["t:loaded"], "spinning": 3},
        )
        self.assertEqual(s["jobs"][0]["holds"], ["system-load"])
        self.assertIn(
            "  system load is held by t:loaded: the lanes to share are 4, not 2, and 3 "
            "of them are in Warden's busywork now",
            status_text(s),
        )

    def test_two_jobs_hold_it_together_however_they_ask(self):
        # Each holds its lane until both have run at once, however far apart a full machine
        # starts them (fixtures/unit.py).
        both = (self.times, "", 2)
        a, b = self.together(
            ("a", [self.unit("a", 1.5, wait=both)], {"needs": ["system-load"]}),
            (
                "b",
                [self.unit("b", 1.5, wait=both)],
                {"needs": [{"name": "system-load", "wait": False}]},
            ),
        )
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        self.assertEqual(self.most_at_once(), 2)

    def test_the_checker_knows_the_name(self):
        from drover import jobfile

        def errors(**header):
            path = self.write("c", [self.stamp("u")], **header)
            return [str(p) for p in jobfile.check(path)[1] if p.level == "error"]

        self.assertEqual(errors(needs=["system-load"]), [])
        self.assertEqual(errors(needs=[{"name": "system-load", "mode": "shared"}]), [])
        self.assertEqual(len(errors(needs=[{"name": "system-load", "mode": "exclusive"}])), 1)
        declared = errors(resources=[{"name": "system-load", "scope": "machine"}])
        self.assertEqual(len(declared), 1, declared)
        self.assertIn("Warden's own", declared[0])

    def test_a_run_alone_makes_no_load_and_says_so(self):
        path = self.write(
            "alone",
            [self.stamp("u", 0.2), self.stamp("v", 0.2, holds=["system-load"])],
            needs=["system-load"],
        )
        said = []
        code = run(
            path,
            width=2,
            logs=os.path.join(self.dir, "alone", "logs"),
            say=said.append,
            warden=False,
        )
        self.assertEqual(code, 0, said)
        self.assertTrue(any("a run with no Warden makes no load" in s for s in said), said)


class Chain(WardenCase):
    """A job whose units follow one another, beside a job that would use every lane."""

    def test_a_unit_that_follows_another_has_the_lane_the_first_gives_back(self):
        # Three lanes. `chain` is there first and `first` runs; `other` has the two lanes
        # left. When `first` ends, `next` is ready, and the lane is `chain`'s by the even
        # share: `other` has two lanes and `chain` none.
        #
        # Found on 2026-12-08 by the timeline of a SystemLoad test. Drover said `done` and
        # offered `next` only in its next pass: Warden, with the lane free and nothing of
        # `chain` on offer, gave it to `other`, and `next` waited for a unit of `other` to
        # end. Now what a unit's end makes ready is offered before the unit is said to be
        # done. The test goes by the order: `next` begins before `other`'s third unit. Each
        # unit's start is the moment its process was made, which follows its grant however
        # slowly a full machine starts the interpreter, and `other`'s units hold their lanes
        # until `next` has begun, 30 s at most (fixtures/unit.py): the lane `first` gives back
        # is the only one free, and were it given to `other`, `next` would begin only after
        # 30 s, after `other`'s third unit.
        out = {}

        def chain():
            out["chain"] = self.job(
                "chain", [self.unit("first", 1.5), self.unit("next", 0.5, after=["first"])]
            )

        t = threading.Thread(target=chain)
        t.start()
        end = time.time() + 20
        while time.time() < end and not os.listdir(self.times):
            time.sleep(0.02)
        nxt = (self.times, "next", 1)
        out["other"] = self.job("other", [self.unit("o%d" % i, 2.0, wait=nxt) for i in range(5)])
        t.join(60)
        self.assertEqual((out["chain"][0], out["other"][0]), (0, 0), out)
        spans = self.spans()
        t0 = min(v[0] for v in spans.values())
        told = (
            sorted((round(v[0] - t0, 2), round(v[1] - t0, 2), n) for n, v in spans.items()),
            self.log,
        )
        third = sorted(v[0] for n, v in spans.items() if n.startswith("o"))[2]
        self.assertLess(spans["first"][1], third, told)  # `other` had two lanes beside it
        self.assertLess(spans["next"][0], third, told)
        self.assertEqual(self.server.peak, 3)


if __name__ == "__main__":
    unittest.main()
