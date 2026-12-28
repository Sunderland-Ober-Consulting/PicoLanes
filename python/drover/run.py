"""Run a whole job file: Drover's runner.

It reads a job file, starts the processes in the order the file gives, names units to the
processes that speak Droverish, and keeps the job's queue. Under Warden, which is the routine
way, it offers Warden the units that are ready and starts each on Warden's `go`; if Warden is
lost it ends its processes and exits with code 3. With `--alone`, an exception, there is no
Warden: it decides the starts itself and keeps the units running at any moment within a width
it is told.

    python -m drover run JOBFILE [--width N] [--alone] [--param NAME=VALUE]...
                         [--only PAT]... [--exclude PAT]...

What it does not do yet is said in python/README.md and in spec/README.md, "What works". In
short: no `runs`, no desktops or ports; and in a run alone a resource shared between jobs is a
named mutex of Windows, exclusive only.

A ninja build (`"tool": "ninja"`) is one unit that holds one lane, the slot ninja always has. The
runner is its jobserver: every further lane the build may use is a token in a semaphore. A token
that ninja has not taken is taken back the moment a unit wants its lane; one that ninja holds comes
back when an edge ends, to a thread that waits for it. Ninja looks at the semaphore only when an
edge ends, so the build's width changes only then, both ways.
"""

import heapq
import itertools
import json
import os
import queue
import sys
import tempfile
import threading
import time

import lanebase
from lanebase import installed, pipe_name
from lanebase import ports as portage
from lanebase.win import JobObject

from . import artefacts, chains, jobfile, refusal
from .alone import Alone, Lock  # noqa: F401  (Lock: the tests take it from here)
from .arrive import Arrival
from .builds import QUIET, BuildPolicy, Builds, Follower, Jobserver
from .clean import remove_tree
from .clock import Clock
from .droverish import (
    Done,
    Listed,
    Listing,
    Log,
    Progress,
    Ready,
    UnitSpec,
    follows,
    judge_after,
    parse,
    read,
)
from .link import Link, older_warden, replaceable, start_warden
from .match import matches, may_begin
from .process import PREFIX, RESULTS
from .ready import ReadyIndex
from .services import STOP_WITHIN
from .session import Session
from .start import NO_GROUP, Launcher, weight
from .waits import End, Silence, Stuck, WaitClock

LOAD = jobfile.LOAD  # system load: Warden's own resource (topics/system-load.md)
EXIT_WALL = 10.0  # seconds a process gets to exit once its standard input is closed, and a
#                      Droverish copy once its standard output is
HELD_OPEN = 1.0  # seconds a process's standard output or error may stay open after it
#                      exited, held by something it started, before its tree is ended (review of
#                      0.17.2, RU6 and RU9)
ERR_WAIT = 1.0  # the most seconds a `done` waits for what was written to standard error
#                      before it to be read (review of 0.17.2, RU9)
NO_WARDEN = 3  # the exit code of a job that lost its Warden
WAITED = 4  # the exit code of a job that was ended at its wait limit
STOPPED = 5  # the exit code of a job that was stopped on request (`stop`)
AGAIN = -1  # no exit code: Warden went before it took the job, and the run looks anew
LOOKS = 5  # times at most that a run looks for a Warden
NOT_STARTED = "the job was stopped"  # why a unit was not run, in a job stopped on request
WAIT_LIMIT = 1800.0  # seconds a job may wait with nothing of its own running: `limits.wait`.
# As the default it leaves out a wait that is only for lanes (owner,
# 2026-12-04): lanes come free when the units that hold them end. And one
# between `timing` work and system load, which shut each other out
# (owner, 2026-12-11).
WAIT_SAY = 60.0  # seconds into a wait after which Drover says what the job waits for
TIMING_LANES = lanebase.TIMING_LANES  # what Warden says a job waits for that waits for one of those
SPARED = (lanebase.LANES, TIMING_LANES, LOAD)  # what the default wait limit leaves out a wait for
LIST_WALL = 120.0  # seconds a process gets to print its list
PING_EVERY = 5.0  # seconds between two pings to Warden (design-server 8.1)
SILENT_SAY = 10.0  # seconds without a word from Warden after which Drover says so
SILENT_END = 300.0  # seconds of Warden's silence, its pipe whole, after which the job is ended
CLOCK_GAP = 2.0  # a gap in Drover's own clock that restarts what it was timing
DRAIN = 0.05  # seconds the loop reads what processes said before it looks at the limits again
OUT_KEPT = 16000  # characters of a unit's output that are kept for its record
RANK = {"pass": 0, "skip": 1, "fail": 2, "error": 3}  # under --repeat, the worst try is the result
STUCK_AFTER = 1.0  # seconds nothing of the job has run or could start before it says `stuck`
END_STEP = 15.0  # seconds each step of ending a job may take before Drover's watchdog ends
# the process outright (design-server 8.2)
END_REMOVE = 60.0  # the same for removing the job's folders, once its result is written
PROCESSORS = lanebase.PROCESSORS  # the most CPU seconds a tree can use in one second


def judge_selection(only, exclude, keys, dark):
    """What is said of the patterns of a selection that fit no unit, for a run and for
    `--list`: (errors, warnings). `keys` are the full names of the units known, `dark` the
    namespaces (`t/`) of processes that have not listed: a pattern that may fit one of their
    units is not judged, since what such a process lacks is said elsewhere."""

    def none(pats):
        return [
            pat
            for pat in pats
            if not any(matches(k, pat) for k in keys) and not any(may_begin(d, pat) for d in dark)
        ]

    no_only, errors, warnings = none(only or []), [], []
    # One pattern of several may fit nothing on purpose: the `--suite` of a vitest suite of
    # thousands of short tests says both `suites/x` and `suites/x/*`, of which one fits. None at
    # all is the mistake: a set whose unit was renamed would be green for ever.
    fits_none = errors if no_only and len(no_only) == len(only) else warnings
    for pat in no_only:
        fits_none.append("`%s` of the selection fits no unit of this job" % pat)
    for pat in none(exclude or []):
        warnings.append("`%s`, which was to be left out, fits no unit of this job" % pat)
    return errors, warnings


# Units in the order they were made: listed units by their listing, plain processes' after.
SEQ = itertools.count()


class Unit:
    def __init__(self, key, spec, owner):
        # `spec`, a UnitSpec, is what the unit's attributes say, read and checked (droverish.py).
        # `owner` is the process that listed it first. Where processes share a namespace,
        # another may run it: `by`, the process of its last try (`_start_on`).
        self.key, self.name, self.spec, self.owner = key, spec.name, spec, owner
        self.by = owner
        self.seq = next(SEQ)
        self._state = "wait"  # wait, fly, done: `state`
        # Told of every change of `state` (`Runner._state_changed`), wherever it is made.
        self.watch = None
        self.result = None  # pass, fail, skip, error; None if it was not run
        self.why = None  # why it was not run
        self.msg = self.at = self.cpu = None
        self.cases, self.out, self.progress = [], "", None
        self.tries = 0  # attempts started
        self.deaths = 0  # copies that died with this unit in flight
        self.t0 = self.wall = None
        self.total_wall = 0.0
        self.copy = self.temp = None
        self.selected = True
        self.left = []  # what it left in its temporary directory
        self.artefacts = []  # its failed tries' files kept, relative to the log folder
        self.flaky = False  # it failed, was run again, and may yet pass
        # Of `w`, the lanes it claims and leaves idle: a listed unit's own word or its process's
        # `defaults`; a plain process's is its own field (`Runner.run`).
        self.backstop = spec.backstop
        self.w = spec.w + self.backstop
        # Priority `timing`: its process runs above normal priority while the unit runs, and has
        # no other unit meanwhile. The unit's own word counts, then its process's.
        self.timing = (spec.priority or owner.spec.priority) == "timing"
        self.exclusive = spec.exclusive or self.timing
        self.reqs = []  # (resource, "place" or "shared")
        self.limit = None  # "wall" or "cpu" if a limit ended it
        # CPU time. `meter` is its copy's, where Drover measures the unit itself: `base` is what
        # the meter read when the unit was named. In a process that runs several units at once
        # there is no meter, and `said` is what the process last reported.
        self.meter, self.base, self.said = None, 0.0, None
        self.total_cpu = None  # over every try, as `total_wall` is
        self.k = None  # under Warden: the number of its offer, while it is on offer
        self.chain = 0.0  # its chain's seconds, for the order (`Runner._chains`)
        self.grant = None  # under Warden: the number of its grant, while it runs
        self.item = None  # under Warden: what its standing offer said (`Session.offer`)
        self.js = None  # a ninja build's Jobserver
        self.first = []  # under Warden: the tokens offered with a ninja build's unit
        self.temp_wsl = None  # its temporary directory on the Linux side, if it runs there
        # Its `run` line while it is not yet sent: that directory is being made (`_start_on`).
        self.unnamed = None
        # Under Warden, for its picture of the queue (`Session.say_units`): the unit was named to
        # Warden; its last grant ended in a `done`; it was said to be dropped.
        self.told = self.granted_done = self.dropped = False
        self.try_cpu = None  # CPU seconds of the try that just ended, if measured
        # Under --repeat N (spec/running.md section 1), for a selected unit: N, its tries by
        # result, the end of its first failing try's output, and the worst try so far as
        # (result, msg, at, out). 0 and None for a unit that runs once.
        self.repeat, self.counts, self.first_out, self.worst = 0, None, "", None

    @property
    def state(self):
        return self._state

    @state.setter
    def state(self, new):
        old, self._state = self._state, new
        if new != old and self.watch is not None:
            self.watch(self, old, new)

    @property
    def final(self):
        return self._state == "done"

    @property
    def good(self):
        """Passed, for the purpose of `after`: pass or skip, or not selected at all."""
        return self.final and (self.result in ("pass", "skip") or not self.selected)


class Proc:
    def __init__(self, spec):
        self.spec = spec
        self.name = spec.name
        self.plain = spec.plain
        self.space = spec.namespace
        self.state = "pending"  # pending, running, done, blocked
        self.why = None
        self.lost = None  # it was over before its units were: why those are not run
        self.copies = []
        self.listed = False
        # A further copy of it failed as it started: no more are started beside those it has.
        self.narrow = False
        self.unit = None  # a plain process's one unit
        self.units = []  # a Droverish process's, in the order listed: those it listed first
        self.open = 0  # how many of them are not final
        # Once it is done: the key of the first of them that did not pass, or "" (`_after_state`).
        self.bad = None
        self.selected = True
        self.slotted = False  # it runs several units at once
        self.reports = False  # and reports their CPU time as they run (version 0.4)
        self.groupless = False  # it was said that its `timing` units have no priority inside WSL
        self.lowered = False  # off Windows: its copies run below normal, for good (`_lower`)
        self.uncounted = False  # and that the job's `cpu` limit does not count it
        self.cpu_noted = False  # it was said that its units' `cpu` limits are not enforced
        self.told = False  # under Warden: its units were named to Warden, or it
        #                              was said that it will never list


class Watchdog:
    """Ends the process outright when a step of ending the job stands still (design-server 8.2;
    owner, 2026-12-04: "Yes, both"). The path that ends a job ends processes, closes files and
    pipes and removes folders, and any of those can hang; a Drover that hangs there keeps its
    lanes and its resources. A thread of its own looks at the step under way, and when one has
    taken longer than it was given it says so on standard error and ends the process with
    `code`. The job object then ends what the process started, and Warden sees it exit.

    The time is counted by the looks of that thread, a look counting for a second at most, so
    that a machine that slept, or a process stopped in a debugger, is not taken for a hang."""

    LOOK = 0.25  # seconds between two looks
    MOST = 1.0  # the most seconds one look counts for
    die = staticmethod(os._exit)

    @staticmethod
    def tell(data):
        os.write(2, data)

    def __init__(self):
        self.code = 2  # the exit code if it must end the process
        self.result = None  # where the job's result was written, once it was
        self._lock = threading.Lock()
        self._step = self._left = self._given = None
        self._thread = None

    def watch(self, step, secs):
        """A step of the ending begins: it has `secs` seconds."""
        with self._lock:
            self._step, self._left, self._given = step, secs, secs
            if self._thread is None:
                self._thread = threading.Thread(target=self._look, daemon=True)
                self._thread.start()

    def rest(self):
        """Nothing is watched any more."""
        with self._lock:
            self._step = self._left = None

    def _look(self):
        last = time.monotonic()
        while True:
            time.sleep(self.LOOK)
            now = time.monotonic()
            spent, last = min(now - last, self.MOST), now
            with self._lock:
                if self._left is None:
                    self._thread = None
                    return
                self._left -= spent
                if self._left > 0:
                    continue
                step, given = self._step, self._given
                self._thread = None
            self._bark(step, given)
            return

    def _bark(self, step, given):
        text = (
            "drover: %s took more than %g s. Drover's watchdog ends the process, and with "
            "it what the job started, with exit code %d; %s\n"
            % (
                step,
                given,
                self.code,
                "the result is in %s" % self.result if self.result else "no result was written",
            )
        )

        def tell():
            try:
                self.tell(text.encode("utf-8", "replace"))
            except (OSError, ValueError):
                pass

        # Standard error may be what stands still: the line gets a second, and no more.
        teller = threading.Thread(target=tell, daemon=True)
        teller.start()
        teller.join(1.0)
        self.die(self.code)


def wait_limit(limits):
    """The seconds a job may wait by its `limits`, and whether it names them itself."""
    named = "wait" in limits
    if named and limits["wait"] is None:
        return float("inf"), named
    return limits.get("wait") or WAIT_LIMIT, named


class Runner(BuildPolicy):
    def __init__(
        self,
        job,
        width,
        only=None,
        exclude=None,
        verbose=False,
        say=print,
        clock=None,
        since=None,
        repeat=None,
        progress=None,
    ):
        # Every time the runner decides by is read from `time`, and the loop waits through
        # it (drover/clock.py): a test gives a clock it sets (the review of 0.17.2, TE4).
        self.time = clock or Clock()
        self.dog = Watchdog()  # ends the process if ending the job stands still
        self.job, self.width, self.verbose, self.say = job, max(1, width), verbose, say
        self.only, self.exclude = only or [], exclude or []
        # --repeat N: each selected unit runs N times; 1 is a run without it.
        self.repeat = repeat if repeat and repeat > 1 else 0
        self.q = queue.Queue()
        self.procs = [Proc(p) for p in job.processes]
        self.by_name = {p.name: p for p in self.procs}
        self.units = {}  # key -> Unit, in the order listed
        # The order within the job, longest chain first (the owner, 2026-12-13;
        # topics/chain-order.md): Warden's expected times of its units, from `welcome`, and
        # whether the chains are to be worked out again, as units are listed.
        self.times = {}
        self.chains_stale = True
        self.spaces = {}  # namespace -> [Proc]
        for p in self.procs:
            if not p.plain:
                self.spaces.setdefault(p.space, []).append(p)
        self.flight = {}  # key -> Unit: the units that hold their lanes (`used`)
        # Kept as units change state (`_state_changed`), so that a pass need not look at every
        # unit (RU12): the counts by namespace, the ready units and the units made final since
        # `Session.say_units` last looked (drover/ready.py).
        self.index = ReadyIndex(self)
        self.builds = Builds(self)  # every build that is running, and the policy for them
        self.alone = Alone(self)  # with no Warden: its resources, services and starts
        # Under Warden: the talk with it. Its silence and the cycle check's word are made here,
        # where their figures are (the tests lower them).
        self.session = Session(
            self, Silence(PING_EVERY, SILENT_SAY, SILENT_END, CLOCK_GAP), Stuck(STUCK_AFTER)
        )
        self.lanes_log = None
        self.warnings, self.errors = [], []
        # (process, kind of line) of what `try` refuses and a run warns of, said once each
        # (`_line_warning`).
        self.line_warned = set()
        self.t_start = self.time.now()
        self.busy_since, self.busy_total = None, 0.0
        self.jobdir = job.jobdir
        # Starts the copies, and keeps the log folder.
        self.launcher = Launcher(job, self.q, self.time)
        self.cpu_all = None  # CPU seconds of every copy, read when the run is over
        self.lost = False  # Warden was lost
        self.ports = {}  # a process's name: the ports its copies have (section 6g)
        self.clock = WaitClock(*wait_limit(job.limits), WAIT_SAY, SPARED)
        self.waited = False  # the job was ended at its wait limit
        self.since = since  # when the job's wait began, if that was before it ran (`Arrival`)
        # A stop on request (job-file.md section 10): what reads the `stop` lines (`Stops`), if
        # anything, and how many have come. One: nothing more is started, and what runs is let
        # finish. Two: the job is ended at once.
        self.stop_lines = None
        self.stops = 0
        # `--echo` (job-file.md section 11): None, "text" or "json"; `emit` writes one JSON
        # object as a line, for "json".
        self.echo = None
        self.emit = None
        # `--progress SECONDS` (spec/running.md section 1): a line every so many seconds of how
        # far the run is; None, none. `progress_due` is when the next one is said.
        self.progress = progress
        self.progress_due = None

    @property
    def way(self):
        """How the job's units are allowed to start: `Session`, by Warden's grant, if the job
        runs under one, else `Alone`. Both have one interface; the rest of the runner is the
        same for either (the review of 0.17.2, section 5, stage 6)."""
        return self.session if self.session.link else self.alone

    @property
    def logdir(self):
        """The folder of the job's logs and its result, set before the run."""
        return self.launcher.logdir

    @logdir.setter
    def logdir(self, path):
        self.launcher.logdir = path

    @property
    def used(self):
        """Lanes in use: those of the units in flight, and a build's tokens while they are out
        (the review of 0.17.2, FA-5; it was a count kept by hand), and those a copy that leaves
        keeps for the units that were running in it (job-file.md section 6h)."""
        return (
            sum(u.w for u in self.flight.values())
            + sum(js.out for js in self.builds)
            + sum(c.kept_w for p in self.procs for c in p.copies)
        )

    # ------------------------------------------------------------------ selection

    def _picked(self, key):
        if self.only and not any(matches(key, p) for p in self.only):
            return False
        return not any(matches(key, p) for p in self.exclude)

    def _repeats(self, u, picked):
        """Under --repeat, a unit the selection picked runs N times; one only brought, once. Its
        `retry` is ignored: every try counts as it comes (the owner, 2026-12-23). An "all" unit
        runs once, after everything (spec/running.md section 1)."""
        if not self.repeat or not picked or u.spec.after == "all":
            return
        u.repeat = self.repeat
        u.counts = {"of": self.repeat, "pass": 0, "fail": 0, "error": 0, "skip": 0}
        if u.spec.retry:
            self.warnings.append("%s: its `retry` is ignored under --repeat" % u.key)

    def _unmatched(self):
        """What the run says of the patterns of its selection that fit no unit: (errors,
        warnings), by `judge_selection`."""
        keys = [p.name for p in self.procs if p.plain] + list(self.units)
        dark = [p.space + "/" for p in self.procs if not p.plain and not p.listed]
        return judge_selection(self.only, self.exclude, keys, dark)

    def _select_processes(self):
        """With --only, a process runs if it may hold a selected unit, or one such follows it."""
        if not self.only:
            # --exclude alone: a plain process is its one unit, so it is left out here. Nothing
            # is brought back for what follows it; an unselected process counts as over.
            for p in self.procs:
                if p.plain:
                    p.selected = self._picked(p.name)
            return
        for p in self.procs:
            if p.plain:
                p.selected = self._picked(p.name)
            else:
                # Its units are not known yet: it runs if a pattern may fit one of them. `*`
                # goes across the `/`, so `*x` may fit `t/x`.
                p.selected = any(may_begin(p.space + "/", pat) for pat in self.only)
        changed = True
        while changed:
            changed = False
            for p in self.procs:
                after = p.spec.after
                if not p.selected or after == "all":
                    continue
                for ref, must_pass in after:
                    if not must_pass:
                        continue
                    head = ref.split("/", 1)[0]
                    for d in (
                        [self.by_name[ref]] if ref in self.by_name else self.spaces.get(head, [])
                    ):
                        if d.plain and any(matches(d.name, x) for x in self.exclude):
                            continue  # --exclude wins over being brought
                        if not d.selected:
                            d.selected = changed = True
                            d.brought = True
                        elif not d.plain:
                            # Brought whole, though the patterns picked some of its units (the
                            # review of 0.29.0, DV-3; the owner, 2026-12-27, "Code to spec"). A
                            # plain process is its one unit, and keeps its --repeat.
                            d.brought = True

    # ------------------------------------------------------------------ resources

    def _requests(self, items):
        out = []
        for it in items or []:
            if isinstance(it, str):
                out.append((it, "place"))
            elif isinstance(it, dict) and "name" in it:
                out.append((it["name"], "shared" if it.get("mode") == "shared" else "place"))
        # System load is held together by all who ask for it, however they ask.
        return [(n, "shared" if n == LOAD else m) for n, m in out]

    def _scope(self, name):
        if name == LOAD:
            return "machine"  # Warden's own, declared by no job file
        return self.job.resources.get(name, {}).get("scope", "job")

    # ------------------------------------------------------------------ starting things

    def _start_copy(self, proc, n=None, js=None):
        """Start another copy of `proc` (start.py). Returns (copy, None) or (None, why not)."""
        port = None
        if proc.spec.port:
            # The first of the process's ports that no copy of it still running has: a copy
            # that takes the place of one that ended takes its port.
            held = {c.port for c in proc.copies if not c.over}
            free = [x for x in self.ports.get(proc.name, []) if x not in held]
            if not free:
                return None, "every port of the process is held by a copy of it still running"
            port = free[0]
        copy, problem = self.launcher.start(proc, len(proc.copies) + 1, n, js, port)
        if copy is not None:
            copy.fresh = all(c.gone for c in proc.copies)
            proc.copies.append(copy)
            if proc.spec.host == "wsl" and copy.meter is None:
                self._uncounted(copy)
        return copy, problem

    def _ports_wanted(self):
        """The processes of this run that ask for ports, with the copies of each."""
        return [(p.name, p.spec.copies) for p in self.procs if p.selected and p.spec.port]

    def _deal_ports(self, got):
        """Give the ports `got` out to the processes that ask, a port for each copy."""
        at = 0
        for name, copies in self._ports_wanted():
            self.ports[name] = got[at : at + copies]
            at += copies

    def _own_ports(self):
        """Pick the job's ports from the default range, as a run alone does. Returns a
        refusal, or None."""
        wanted = sum(c for _, c in self._ports_wanted())
        got = portage.pick(wanted) if wanted else []
        if got is None:
            return "%d port(s) are wanted, and fewer are free in %d-%d" % (
                (wanted,) + portage.DEFAULT
            )
        self._deal_ports(got)
        return None

    # ------------------------------------------------------------------ order

    def _refs(self, ref):
        """What a process-level `after` entry stands for: (ready, units), ready False if a
        process it names has not listed yet."""
        if ref in self.by_name:
            procs = [self.by_name[ref]]
            pick = None
        else:
            space, pick = ref.split("/", 1)
            procs = self.spaces.get(space, [])
            pick = "%s/%s" % (space, pick)
        units = []
        for d in procs:
            if d.state == "blocked":
                continue
            if d.plain:
                units.append(d.unit)
            elif not d.listed:
                return False, []
            elif pick is None:
                units += d.units
            elif pick in self.units:
                units.append(self.units[pick])
        return True, units

    def _after_state(self, proc):
        """'go', 'wait', or a string saying why the process will never start."""
        after = proc.spec.after
        if after == "all":
            others = [p for p in self.procs if p.spec.after != "all"]
            return "go" if all(p.state in ("done", "blocked") for p in others) else "wait"
        for ref, must_pass in after:
            named = (
                [self.by_name[ref]]
                if ref in self.by_name
                else self.spaces.get(ref.split("/", 1)[0], [])
            )
            # A process left out by --exclude counts as passed for what follows it, as an
            # unselected unit does inside a process (owner, 2026-12-03).
            if must_pass and any(d.state == "blocked" and d.selected for d in named):
                return "it follows %s, which was not run" % ref
            d = self.by_name.get(ref)
            if d is not None and not d.plain:
                # By its count of open units, and the look for one that did not pass made once:
                # its units were gone through in every pass (the review of 0.21.2, DR-5).
                if d.state == "blocked":
                    continue
                if d.state != "done" or d.open:
                    return "wait"
                if must_pass:
                    if d.bad is None:
                        d.bad = next((u.key for u in d.units if not u.good), "")
                    if d.bad:
                        return "it follows %s, which did not pass" % d.bad
                continue
            ready, units = self._refs(ref)
            if (
                ready
                and not units
                and "/" in ref
                and ref not in self.by_name
                and any(d.state != "blocked" for d in named)
            ):
                # A unit that was renamed: with nothing to wait for, the order would be lost
                # without a word, and the job green.
                return "it follows `%s`, which no process listed" % ref
            if not ready or not all(u.final for u in units):
                return "wait"
            if any(d.state not in ("done", "blocked") for d in named if "/" not in ref):
                return "wait"
            if must_pass:
                bad = [u.key for u in units if not u.good]
                if bad:
                    return "it follows %s, which did not pass" % bad[0]
        return "go"

    def _unit_after(self, u):
        """The same for a unit, within its namespace."""
        after = u.spec.after
        if not after:
            return "go"
        # A process of the namespace that has not said `listed` may list more yet: its units
        # come in lines of many (review of 0.17.2, RU7), and one that has not started lists
        # none so far.
        listing = any(
            d.state == "pending" or (d.state == "running" and not d.listed)
            for d in self.spaces.get(u.owner.space, [])
            if not d.plain
        )
        if after == "all":
            # By the count, however those ended: the list of the namespace, made for every unit
            # in every pass, took 24.5 s of a run of 900 units (RU12), and made at every unit's
            # end 13 s of one of 4,000 (the review of 0.21.2, DR-5).
            return "wait" if listing or self.index.before_all[u.owner.space] else "go"
        space = u.owner.space

        def lookup(name):
            other = self.units.get("%s/%s" % (space, name))
            return None if other is None else (other.key, other.final, other.good)

        # The rule `try` follows too (the review of 0.29.0, SW-1).
        return judge_after(after, lookup, listing)

    # ------------------------------------------------------------------ the loop

    def _finish(self, u, result, msg=None, at=None, why=None, cut=False):
        """A unit's attempt is over. It is run again if it may be; otherwise it is final. `cut`:
        it reached a limit and runs still, and its copy is ended next."""
        ran = u.state == "fly"
        if ran:
            # Two copies that died with it in flight are two in one try: the count starts again
            # with each try (the review of 0.29.0, DV-1).
            u.deaths = 0
            u.wall = self.time.now() - u.t0
            u.total_wall += u.wall
            used = u.try_cpu = self._cpu_used(u)
            if used is not None:
                u.total_cpu = (u.total_cpu or 0.0) + used
                u.cpu = round(u.total_cpu, 3)
                limit = u.spec.cpu
                if limit is not None and used > limit and u.limit is None and self._cpu_kept(u):
                    # It ended over its limit between two readings. The result is the same as
                    # if it had been caught: it depends on the time used, not on when Drover
                    # looked (the owner, 2026-12-04).
                    u.limit = "cpu"
                    result, at = "error", None
                    msg = "it used %.3f s of CPU time, over its CPU limit of %g s" % (used, limit)
            u.meter = None
            self.flight.pop(u.key, None)
            if u.js is not None and not u.js.closed:
                # Its tokens back to Warden, its offers withdrawn, its semaphore closed (the
                # review of 0.21.2, DR-1: taken out with `_ledger` in 0.18.4).
                self.builds.over(u.js)
                self.builds.remove(u.js)
            self._trace("- %s  %s" % (u.key, result))
            self._over(u, "done", result)
            if u.copy is not None:
                u.copy.flying.pop(u.key, None)
                self._raise(u.copy)
            if result in ("fail", "error"):
                self._keep(u)
            if u.temp:
                try:
                    u.left = sorted(os.listdir(u.temp))
                except OSError:
                    u.left = []
                self._clear(u, u.copy, cut)
                if u.left:
                    self.warnings.append(
                        "%s left %d item(s) in its temporary directory: %s"
                        % (u.key, len(u.left), ", ".join(u.left[:5]))
                    )
            u.copy = u.temp = u.unnamed = None
        u.result, u.msg, u.at, u.why = result, msg, at, why
        if u.repeat:
            if ran and result in RANK:
                u.counts[result] += 1
                if result in ("fail", "error") and not u.first_out:
                    u.first_out = u.out[-4000:]
                if u.worst is None or RANK[result] >= RANK[u.worst[0]]:
                    u.worst = (result, msg, at, u.out)
            # Every try counts as it comes, a failed one as a passed one; a stop on request
            # starts no more of them.
            again = ran and u.tries < u.repeat and not self.stops
        else:
            again = result in ("fail", "error") and u.limit is None and u.tries <= u.spec.retry
        if ran and self.echo == "json":
            done = {
                "t": "done",
                "unit": u.key,
                "try": u.tries,
                "result": result,
                "wall": round(u.wall or 0.0, 3),
                "again": again,
            }
            if msg is not None:
                done["msg"] = str(msg)
            self.emit(done)
        if again:
            u.state = "wait"
            if u.repeat:
                if self.verbose:
                    self.say(
                        "%-5s %s  (try %d of %d, %.1f s)"
                        % (result, u.key, u.tries, u.repeat, u.wall or 0.0)
                    )
                return
            u.flaky = True
            if self.verbose:
                self.say("retry %s  (%s: %s)" % (u.key, result, msg or ""))
            return
        if u.repeat and u.worst is not None:
            # Its result is its worst try's, with that try's word and output; the why of an
            # end that came before all its tries stays.
            u.result, u.msg, u.at, u.out = u.worst
            result, msg, at = u.result, u.msg, u.at
            c = u.counts
            u.flaky = c["pass"] > 0 and c["fail"] + c["error"] > 0
        u.state = "done"
        if result in ("fail", "error"):
            where = "  at %s" % at if at else ""
            self.say("%-5s %s  (%.1f s)%s" % (result, u.key, u.total_wall, where))
            for text in str(msg or "").splitlines()[:8]:
                self.say("      %s" % text)
            tail = [t for t in u.out.splitlines() if t.strip()][-6:]
            for text in tail:
                self.say("      | %s" % text)
        elif self.verbose and result:
            self.say("%-5s %s  (%.1f s)" % (result, u.key, u.total_wall))

    def _drop(self, u, why):
        """`u` is final with no try of its own: it is not run, or not run again."""
        u.state, u.why = "done", why
        self._short_of_tries(u)

    @staticmethod
    def _short_of_tries(u):
        """Under --repeat, a unit that ends before its tries are done has its worst try's result
        if one failed, and else none: one pass of N is no pass (the review of 0.29.0, DV-2).
        Without --repeat, the result of its last try stands."""
        if not u.repeat:
            return
        if u.worst is not None and u.worst[0] in ("fail", "error"):
            u.result, u.msg, u.at, u.out = u.worst
        else:
            u.result = u.msg = u.at = None

    # ------------------------------------------------------------------ CPU time

    def _cpu_used(self, u):
        """CPU seconds of a running unit's present try, or None if they are not known. Inside
        WSL, by the latest reading (wslcpu.py)."""
        if u.meter is not None:
            now = u.meter.seconds()
            return None if now is None else max(0.0, now - u.base)
        return u.said

    def _cpu_kept(self, u):
        """Is a `cpu` limit of `u` enforced? Says once, for its process, why not."""
        p = u.by
        wsl = p.spec.host == "wsl"
        # With no cgroup inside WSL a process cannot count what its units start.
        whys = [c.no_group for c in p.copies if c.no_group]
        if u.meter is not None or (p.reports and not whys):
            return True
        if not p.cpu_noted:
            p.cpu_noted = True
            if whys or (wsl and not p.slotted):
                why = "CPU time could not be measured inside WSL" + (
                    ", where it has no cgroup: %s" % whys[0] if whys else ""
                )
            elif sys.platform != "win32" and not sys.platform.startswith("linux"):
                why = "CPU time is measured on Windows and Linux only"
            elif p.slotted:
                why = (
                    "it runs several units at once and does not report their CPU time as "
                    "they run; a process that speaks version 0.4 does"
                )
            else:
                why = "its CPU time could not be measured"
            self.warnings.append(
                "process %s: `cpu` limits of its units are not enforced: %s" % (p.name, why)
            )
        return False

    def _cpu_total(self):
        """CPU seconds of every copy the job has started; None if none was measured."""
        total = None
        for p in self.procs:
            for c in p.copies:
                now = c.meter.seconds() if c.meter is not None else None
                if now is not None:
                    total = (total or 0.0) + now
        return total

    def _wsl_meters(self):
        """The copies that are not over whose CPU time is read inside WSL."""
        return [
            c
            for p in self.procs
            if p.spec.host == "wsl"
            for c in p.copies
            if not c.over and c.meter is not None
        ]

    def _cpu_due(self, copy):
        """When the CPU time of a copy inside WSL has to be read again, for a limit of a unit
        that runs there or of the job: the soonest that could be reached, by the latest reading.
        None where no limit bounds it, or while a reading is under way."""
        if copy.meter.asked:
            return None  # its answer wakes the loop
        units = [copy.proc.unit] if copy.proc.plain else copy.flying.values()
        left = [
            u.spec.cpu - (self._cpu_used(u) or 0.0)
            for u in units
            if u.spec.cpu is not None and u.meter is copy.meter
        ]
        job_cpu = self.job.limits.get("cpu")
        if job_cpu:
            left.append(job_cpu - (self._cpu_total() or 0.0))
        return copy.meter.at + max(0.05, min(left) / PROCESSORS) if left else None

    def _read_cpu(self):
        """Ask for the readings inside WSL that are due."""
        now = self.time.now()
        for c in self._wsl_meters():
            due = self._cpu_due(c)
            if due is not None and due <= now:
                c.meter.ask(now)

    def _cpu_lost(self, copies):
        """The CPU time of these copies inside WSL is not measured, from here on."""
        for c in copies:
            meter, c.meter = c.meter, None
            for u in [c.proc.unit] if c.proc.plain else list(c.flying.values()):
                if u.meter is meter:
                    u.meter = None
                    if u.spec.cpu is not None:
                        self._cpu_kept(u)
            self._uncounted(c)

    def _uncounted(self, copy):
        """Say once for its process that the job's `cpu` limit does not count a copy inside WSL."""
        p = copy.proc
        if self.job.limits.get("cpu") and not p.uncounted:
            p.uncounted = True
            self.warnings.append(
                "`limits.cpu` does not count process %s: CPU time could not be measured "
                "inside WSL%s" % (p.name, ": " + copy.no_group if copy.no_group else "")
            )

    def _cpu_settled(self, copy):
        """Whether the CPU time that a copy has used by now is known, or is not to be had. Inside
        WSL it is asked for, and the loop goes on meanwhile: what waits for it comes here again
        with the answer."""
        if copy.proc.spec.host != "wsl" or copy.meter is None:
            return True
        return copy.meter.settled(self.time.now())

    def _over(self, u, how, result=None, copy=None):
        """What a unit held is free: at once, or, where its copy leaves, once that is over."""
        copy = copy if copy is not None else u.copy
        if copy is not None and copy.leaving is not None and not copy.over:
            copy.kept_w += u.w
            self.way.over(u, how, result, keep=copy.kept)
        else:
            self.way.over(u, how, result)

    def _let_go(self, copy):
        """A copy that left is over: what its units held is free."""
        kept, copy.kept, copy.kept_w = copy.kept, [], 0
        for give in kept:
            give()

    def _leave(self, copy):
        """Ask a copy to leave, if its process says `leave` (job-file.md section 6h): its
        standard input is closed, and its tree is ended once that many seconds have passed
        unless it has exited. True if it leaves, now or already; False if it is to be ended."""
        if copy.leaving is not None:
            return True
        leave = copy.proc.spec.leave
        if not leave or copy.ended or copy.over:
            return False
        copy.shut()
        copy.leaving = self.time.now() + leave
        self._trace("  process %s is asked to leave, within %d s" % (copy.proc.name, leave))
        return True

    def _requeue(self, u, copy=None):
        """Its copy was ended for another unit's sake: run it again, and do not count this try."""
        if self.echo == "json":
            self.emit({"t": "again", "unit": u.key, "try": u.tries})
        u.meter = None
        self.flight.pop(u.key, None)
        self._over(u, "void", copy=copy)
        if u.temp:
            self._clear(u, copy)
        u.copy = u.temp = u.unnamed = None
        u.tries -= 1
        u.state = "wait"

    def _keep(self, u):
        """A failed try's files that its process's `artefacts` names, copied to the log folder as
        the try ends: also where the folder's removal waits for a leaving or ended copy, so that
        a unit that follows finds them (topics/artefacts.md; the owner, 2026-12-25)."""
        p = u.by
        if not p.spec.artefacts:
            return
        # A plain process's one unit has its copy's folder, its TEMP.
        temp = (p.copies[-1].temp if p.copies else None) if p.plain else u.temp
        if not temp or not os.path.isdir(temp):
            return
        kept, warning = artefacts.keep(temp, p.spec.artefacts, self.logdir, u.key, u.tries)
        u.artefacts += kept
        if warning:
            self.warnings.append(warning)

    def _clear(self, u, copy, cut=False):
        """Remove a unit's temporary folder: at once, or, where the unit was cut short in a copy
        that leaves or is ended, once that copy is over (the review of 0.21.2, DR-2)."""
        temps, u.temp_wsl = (u.temp, u.temp_wsl), None
        if copy is not None and not copy.over and (cut or copy.ended or copy.leaving is not None):
            copy.temps.append(temps)
        else:
            self._remove(*temps)

    def _remove(self, temp, temp_wsl):
        """Remove a unit's folder, and its one on the Linux side without waiting for it."""
        remove_tree(temp)
        if temp_wsl:
            self.launcher.wsl_run(["rm", "-rf", temp_wsl], None)

    def _copy_died(self, copy, culprit=None, silent=None):
        """End a copy now. `culprit` reached a limit; the others in flight are run again. `silent`:
        what it did not do, for one that runs and has printed no list."""
        code = copy.poll()
        if code is None and not self._leave(copy):
            # Its whole tree, by its job object: `taskkill /T` cannot reach a child whose parent
            # has gone (review of 0.17.2, FA-3). A copy that left by itself keeps what it
            # left behind, as an `mspdbsrv` is meant to stay. One whose process says `leave`
            # is asked to leave first.
            copy.end()
        copy.gone = True
        flying = list(copy.flying.values())
        copy.flying.clear()
        for u in flying:
            u.copy = None
            if u is culprit:
                continue
            u.deaths += 1
            # A copy that exits with code 0 left by itself, which it may after a `done`; a unit
            # named to it as it left never ran, and is run again. Twice is no accident.
            alone = len(flying) == 1 and code != 0
            if culprit is None and (alone or u.deaths >= 2):
                self._finish(
                    u,
                    "error",
                    "its process exited (code %s) while it ran%s"
                    % (code, "" if alone else ", for the second time"),
                )
            else:
                self._requeue(u, copy)
        if not copy.listed and not copy.proc.plain and not copy.unlisted:
            copy.unlisted = True  # said once: the exit of one that was ended comes here too
            self._no_list(copy, silent or "exited (code %s) before `listed`" % code, silent)

    def _no_list(self, copy, what, silent):
        """A copy ended with no list (droverish.md section 5). One started beside others, once
        the process had listed, is an error of the job and costs no unit: the copies that listed
        go on, and no further one is started beside them. Otherwise it was the process's first,
        or the one copy started since none was left, and the process is over: none of its
        units run from now on. (The review of 0.21.2, DR-3; the owner, 2026-12-19: "Let them
        finish".)"""
        p = copy.proc
        if p.state != "blocked":
            if p.listed and not (copy.fresh and self.index.open_units[p.space]):
                self.errors.append("a further copy of process %s %s" % (p.name, what))
                p.narrow = True
                return
            self.errors.append("process %s %s" % (p.name, what))
            p.state, p.why = "blocked", "it " + (silent or "exited before `listed`")
        self._end_process(p)

    def _end_process(self, p):
        """`p` is over before its units are (`_no_list`), or its version is not spoken here: its
        other copies are ended, the units in flight there are put back, and its units that wait
        are not run, but for those another process can run (`_lose`)."""
        for c in p.copies:
            if c.gone:
                continue
            # First, as in `_copy_died`: what its units held is kept until a copy that leaves is
            # over, and their folders until any is (the review of 0.21.2, DR-2).
            if c.poll() is None and not self._leave(c):
                c.end()
            c.gone = True
            flying = list(c.flying.values())
            c.flying.clear()
            for u in flying:
                u.copy = None
                self._requeue(u, c)
        p.lost = p.lost or "its process exited before `listed`"
        self._lose(p.space)

    def _lose(self, space):
        """The units that a process of the namespace listed, and that wait, are not run once it
        is over early (`Proc.lost`), unless another process that runs has listed them too. One
        that has yet to list may: they wait, and are looked at again when it has listed, or is
        over too. One that has not started is not waited for: it may itself follow them. (The
        review of 0.21.2, DR-4: it went by which process had listed a unit first.)"""
        procs = self.spaces.get(space, [])
        lost = [p for p in procs if p.lost]
        runs = [p for p in procs if p.state == "running"]
        if not lost or any(not p.listed for p in runs):
            return
        kept = {key for p in runs for c in p.copies for key in c.can}
        for p in lost:
            keys = {key for c in p.copies for key in c.can} - kept
            for u in sorted((self.units[key] for key in keys), key=lambda u: u.seq):
                if u.state == "wait":
                    self._drop(u, p.lost)

    def _echo(self, copy, text, unit):
        """A line of a process's ordinary output, echoed as it comes (`--echo`, job-file.md
        section 11): tagged with its unit, or with its process where no single unit owns it."""
        if self.echo == "json":
            out = (
                {"t": "out", "unit": unit.key}
                if unit is not None
                else {"t": "out", "process": copy.proc.name}
            )
            out["text"] = text
            self.emit(out)
        elif self.echo:
            self.say("[%s] %s" % (unit.key if unit is not None else copy.proc.name, text))

    def _started(self, u):
        if self.echo == "json":
            self.emit({"t": "start", "unit": u.key, "try": u.tries})

    def _log(self, copy, text, unit=None):
        if copy.log:
            copy.log.write(text + "\n")
        if unit is not None:
            unit.out += text + "\n"
            if len(unit.out) > 2 * OUT_KEPT:  # its end only: the whole is in the log
                unit.out = unit.out[-OUT_KEPT:]

    def _let_leave(self, leaving):
        """At the job's end: wait for the copies asked to leave until each has exited or its
        time is up, and keep what they print meanwhile, in its process's log and echoed with
        its process's tag (the owner, 2026-12-13: a job ended at once is to leave a word of its
        clean-up). The job's loop is over, so their lines are taken off the queue here; a line
        of Droverish is not taken (job-file.md section 6h). A copy's output is read until it
        ends, at most HELD_OPEN after its exit."""
        ends = {c: {"eof", "eof-err"} for c in leaving}  # the ends of output not yet seen
        exited = {}
        while True:
            now = self.time.now()
            for c in leaving:
                if c not in exited and c.wait(0) is not None:
                    exited[c] = now
            if not [
                c
                for c in leaving
                if c not in exited
                and now < c.leaving
                or c in exited
                and ends[c]
                and now < exited[c] + HELD_OPEN
            ]:
                break
            try:
                kind, copy, raw = self.time.get(self.q, 0.05)
            except queue.Empty:
                continue
            if copy not in ends:
                continue
            if kind in ends[copy]:
                ends[copy].discard(kind)
            elif kind in ("out", "err") and raw is not None:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if not line.startswith(PREFIX):
                    self._log(copy, line)
                    self._echo(copy, line, None)
        for c in leaving:
            if c not in exited:
                self.warnings.append(
                    "process %s did not leave within %d s of its standard "
                    "input closing, and was ended" % (c.proc.name, c.proc.spec.leave)
                )

    def _on_line(self, copy, raw, kind):
        if kind == "err":
            copy.err_handled += 1  # `Copy.err_drained`
        elif copy.held is not None:
            copy.held.append(("out", raw))  # after a `done` that waits for standard error
            return
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if kind == "err" and copy.group is not None and line.startswith(NO_GROUP):
            # The shell that starts a copy inside WSL says so before anything of the copy runs.
            copy.group, copy.no_group = None, line[len(NO_GROUP) :]
            if copy.meter is not None:
                self._cpu_lost([copy])
            self._groupless(copy)
            self._log(copy, line)
            return
        owner = next(iter(copy.flying.values())) if len(copy.flying) == 1 else None
        if copy.proc.plain:
            owner = copy.proc.unit
            if (
                owner.js is not None
                and kind == "out"
                and owner.js.took_line(self, copy, owner, line)
            ):
                return
        if kind == "err" or not line.startswith(PREFIX):
            if kind == "out" and line == "":
                copy.blank = True
                return
            if copy.blank:
                self._log(copy, "", owner)
                self._echo(copy, "", owner)
                copy.blank = False
            self._log(copy, line, owner)
            self._echo(copy, line, owner)
            return
        copy.blank = False
        msg, why = parse(line)
        if why:
            self.errors.append("process %s: %s" % (copy.proc.name, why))
            return
        if (
            copy.proc.plain
            and owner.js is not None
            and "held" in msg
            and owner.js.took_held(self, copy, owner, msg)
        ):
            return
        rec = read(msg)
        if isinstance(rec, (Listing, Listed)) and copy.listed:
            # Taken again, a second `listed` lowered the process and judged its namespace
            # again; `try` refuses it (SW-1).
            self._line_warning(copy, "list", "a list line after `listed` (ignored)")
        elif isinstance(rec, Listing):
            # What `try` refuses is an error here too, where it was dropped without a word (the
            # review of 0.29.0, SW-1): a `units` that is no list listed nothing, and the job
            # could pass.
            for text in rec.problems:
                self.errors.append("process %s: %s" % (copy.proc.name, text))
            if rec.slots is not None:
                copy.slots = rec.slots
            for entry in rec.entries:
                # Read as the text says, or not run: a limit in the wrong type would be no
                # limit, and `"needs": "afd"` three resources (the review of 0.17.2, SP-3).
                spec, wrong, _ = UnitSpec.read(entry, copy.proc.spec.defaults)
                if spec is None:
                    self.errors.append("process %s: %s" % (copy.proc.name, wrong[0]))
                    continue
                key = "%s/%s" % (copy.proc.space, spec.name)
                if key in copy.can:
                    self.errors.append("process %s listed `%s` twice" % (copy.proc.name, spec.name))
                    continue
                copy.can.add(key)
                if key not in self.units:
                    # A name the job file does not declare: under Warden it is refused, and alone
                    # it was a lock of the job's own that excluded nobody, without a word.
                    wrong += [
                        "resource `%s` is not declared in the job file" % n
                        for n, _ in ([] if wrong else self._requests(spec.needs))
                        if n != LOAD and n not in self.job.resources
                    ]
                    u = self.units[key] = Unit(
                        key, spec if not wrong else UnitSpec(spec.name), copy.proc
                    )
                    copy.proc.units.append(u)
                    self._made(u, listed=True)
                    self.chains_stale = True
                    u.reqs = self._requests(u.spec.needs)
                    # --exclude wins over being brought (job-file.md section 9).
                    picked = self._picked(key)
                    u.selected = picked or (
                        getattr(copy.proc, "brought", False)
                        and not any(matches(key, p) for p in self.exclude)
                    )
                    self._repeats(u, picked)
                    if wrong:
                        self.errors += [
                            "process %s: unit %s: %s" % (copy.proc.name, spec.name, t)
                            for t in wrong
                        ]
                        u.state, u.why = "done", "its attributes are wrong: " + wrong[0]
                    elif not u.selected:
                        u.state, u.why = "done", "not selected"
                    elif u.spec.skip:
                        u.state, u.result, u.msg = "done", "skip", str(u.spec.skip)
        elif isinstance(rec, Listed) and not rec.problems:
            problem = refusal(rec.v, "process %s" % copy.proc.name)
            if problem:
                self.errors.append(problem)
                copy.proc.state, copy.proc.why = "blocked", "its version is not spoken here"
                copy.proc.lost = copy.proc.why
                self._lose(copy.proc.space)
                if not self._leave(copy):
                    copy.end()
                return
            copy.listed = copy.proc.listed = True
            self._lower(copy.proc)
            copy.v = rec.v
            if copy.slots > 1:
                copy.proc.slotted = True
                copy.proc.reports = _version(copy.v) >= (0, 4)
            self._lose(copy.proc.space)
        elif isinstance(rec, Log):
            u = copy.flying.get("%s/%s" % (copy.proc.space, rec.name))
            if u is None:
                self._not_running(copy, "log", rec.name)
            elif rec.problems:
                self._line_warning(copy, "log", "%s (ignored)" % rec.problems[0])
            else:
                for text in rec.text.splitlines():
                    self._log(copy, "[%s] %s" % (u.name, text), u)
                    self._echo(copy, text, u)
        elif isinstance(rec, Progress):
            u = copy.flying.get("%s/%s" % (copy.proc.space, rec.name))
            if u is None:
                self._not_running(copy, "progress", rec.name)
            elif rec.problems:
                # Not kept: a value that is no number was kept as given (SW-1).
                self._line_warning(copy, "progress", "%s (ignored)" % rec.problems[0])
            else:
                if rec.n is not None:
                    u.progress = (rec.n, rec.of)
                if _seconds(rec.cpu):
                    u.said = rec.cpu
        elif isinstance(rec, Done):
            if not copy.err_drained():
                # What the unit wrote to standard error before its `done` is its own, and may
                # still be in the pipe: the `done`, and every line after it, wait for it (the
                # review of 0.17.2, RU9; the owner: "A: exact wait").
                copy.held, copy.held_at = [("out", raw)], self.time.now()
                copy.release_asked = copy.held_cpu = False
                return
            if copy.slots == 1 and not self._cpu_settled(copy):
                # And for the CPU time the unit has used, inside WSL.
                copy.held, copy.held_at = [("out", raw)], self.time.now()
                copy.release_asked, copy.held_cpu = False, True
                return
            copy.held_cpu = False
            u = copy.flying.get("%s/%s" % (copy.proc.space, rec.name))
            if u is None:
                if copy.gone:
                    # Drover ended this copy, for a unit's limit, and its units in flight are
                    # run again: a `done` one of them wrote before the end, read after it, is
                    # no fault of the process, and that try does not count.
                    return
                self.errors.append(
                    "process %s: `done` for %r, which is not running there"
                    % (copy.proc.name, rec.name)
                )
                return
            for text in rec.problems:  # as `try` (SW-1)
                self.errors.append("%s: %s" % (u.key, text))
            for text in rec.out.splitlines():
                self._log(copy, "[%s] %s" % (u.name, text), u)
                self._echo(copy, text, u)
            u.cases = rec.cases
            if _seconds(rec.cpu):
                u.said = rec.cpu
            self._log(copy, "@ %s %s" % (rec.result, u.name))
            self._finish(u, rec.result, rec.msg, rec.at)
        elif not isinstance(rec, Ready):
            # An unknown line, or a `listed` that is not true.
            self._line_warning(
                copy, "unknown", "unknown protocol line (ignored): %s" % json.dumps(msg)[:120]
            )

    def _line_warning(self, copy, kind, text):
        """What `try` refuses of a line that decides no unit's result: a `log` or `progress`
        line it cannot take, an unknown line, a list line after `listed`. A run warns of it,
        its exit code unchanged (the review of 0.29.0, SW-1; the owner, 2026-12-27, "Warn"),
        once for each process and kind of problem, as a process that sends one such line tends
        to send many. A plain process speaks no Droverish and `try` reads none: what it prints so
        is passed over, as before."""
        p = copy.proc
        if p.plain or (p.name, kind) in self.line_warned:
            return
        self.line_warned.add((p.name, kind))
        self.warnings.append("process %s: %s" % (p.name, text))

    def _not_running(self, copy, kind, name):
        """A `log` or `progress` line for a unit not running in this copy. One in flight in a
        copy Drover ended is run again elsewhere: what the copy said of it before the end, read
        after it, is no fault of the process, as with a `done` (`_on_line`)."""
        if not copy.gone:
            text = "a `%s` line for %r, which is not running there (ignored)" % (kind, name)
            self._line_warning(copy, kind + " for", text)

    def _ended(self, copy, kind, code=None):
        """The end of a copy's standard output (`eof`), of its standard error (`eof-err`) or of
        its process (`exit`, with its code). The copy is over when all three have come, or when
        `_overdue` says so."""
        now = self.time.now()
        if kind == "exit":
            copy.code, copy.exited_at = code, now
        elif kind == "eof-err":
            copy.err_eof = True
        elif copy.held is not None:
            copy.held.append(("eof", None))  # after a `done` that waits for standard error
            return
        else:
            # It can say nothing more: no unit is given to it, as before.
            copy.eof, copy.eof_at, copy.gone = True, now, True
        self._look_ended(copy)

    def _look_ended(self, copy):
        """The copy is over if its three ends have come, and its last CPU time with them."""
        if copy.over or not (copy.eof and copy.err_eof and copy.exited_at is not None):
            return
        if self._cpu_settled(copy):
            self._on_eof(copy)

    def _look_held(self):
        """A copy whose `done` waits for its standard error is released once that has all been
        read, or after ERR_WAIT, by a message to the loop: it then comes after the lines of
        standard error that are already in the queue."""
        now = self.time.now()
        for p in self.procs:
            for c in p.copies:
                if (
                    c.held is not None
                    and not c.release_asked
                    and (
                        c.cpu_read(now)
                        if c.held_cpu
                        else c.err_drained() or now - c.held_at > ERR_WAIT
                    )
                ):
                    c.release_asked = True
                    self.q.put(("release", c, None))

    def _release(self, copy):
        """Handle what a copy said from its held `done` on. A later `done` may be held again."""
        held, copy.held, copy.release_asked = copy.held or [], None, False
        for kind, raw in held:
            if copy.held is not None:
                copy.held.append((kind, raw))
            elif kind == "eof":
                self._ended(copy, "eof")
            else:
                self._on_line(copy, raw, "out")

    @staticmethod
    def _held_open(c):
        """When a copy whose process has exited counts as having its output held open by
        something it started: the latest of its exit and the moments its readers began to
        wait on pipes that have not ended. None while it has not exited, while a reader of a
        pipe that has not ended is busy (its output is still coming), and while a `done` of it
        waits for standard error."""
        if c.exited_at is None or c.held is not None:
            return None
        t = c.exited_at
        for ended, since in ((c.eof, c.reading), (c.err_eof, c.err_reading)):
            if not ended:
                if since is None:
                    return None
                t = max(t, since)
        return None if c.eof and c.err_eof else t

    def _overdue(self):
        """A copy whose process has exited while what it started keeps its output or its
        standard error open, or a Droverish copy whose output has ended while its process runs
        on (review of 0.17.2, RU6 and RU9). A copy's end is known from its process handle, and
        whatever holds its pipes after that is ended: a wait on a pipe alone would last as long
        as a grandchild. A plain process that closed its output and works on is left to its
        limits."""
        now = self.time.now()
        for p in self.procs:
            for c in p.copies:
                if c.over:
                    continue
                if c.leaving is not None and not c.ended and now > c.leaving:
                    self.warnings.append(
                        "process %s did not leave within %d s of its standard "
                        "input closing, and was ended" % (p.name, p.spec.leave)
                    )
                    c.end()
                held = self._held_open(c)
                if c.eof and c.err_eof and c.exited_at is not None:
                    self._look_ended(c)  # it waits for its CPU time inside WSL
                elif held is not None and now - held > HELD_OPEN:
                    what = " and ".join(
                        name
                        for name, ended in (
                            ("standard output", c.eof),
                            ("standard error", c.err_eof),
                        )
                        if not ended
                    )
                    self.warnings.append(
                        "process %s exited (code %s), and something it started kept its %s "
                        "open for %g s: that was ended" % (p.name, c.code, what, HELD_OPEN)
                    )
                    c.end()
                    c.gone = c.eof = c.err_eof = True
                    self._look_ended(c)
                elif (
                    c.eof
                    and c.exited_at is None
                    and not p.plain
                    and not c.pressed
                    and now - c.eof_at > EXIT_WALL
                ):
                    self.warnings.append(
                        "process %s closed its standard output and did not "
                        "exit within %g s; it was ended" % (p.name, EXIT_WALL)
                    )
                    c.end()
                    c.pressed = True  # its exit, which follows, ends it here

    def _overdue_deadline(self):
        soonest = None
        for p in self.procs:
            for c in p.copies:
                if c.over:
                    continue
                if c.leaving is not None and not c.ended:
                    soonest = c.leaving if soonest is None else min(soonest, c.leaving)
                held = self._held_open(c)
                if c.held is not None and not c.release_asked and not c.held_cpu:
                    t = self.time.now()  # looked at again at once (`_look_held`)
                elif c.meter is not None and c.reads_until() is not None:
                    t = c.reads_until()  # the answer itself wakes the loop before
                elif held is not None:
                    t = held + HELD_OPEN
                elif c.eof and c.exited_at is None and not p.plain and not c.pressed:
                    t = c.eof_at + EXIT_WALL
                else:
                    continue
                soonest = t if soonest is None else min(soonest, t)
        return soonest

    def _on_eof(self, copy):
        """A copy is over: its process has exited, and its output has ended or is given up."""
        if copy.over:
            return
        copy.over = copy.gone = True
        code = copy.code
        copy.shut()
        for u in [v for v in copy.flying.values() if v.unnamed is not None]:
            self._left_already(u, copy)  # it never ran there
        self._let_go(copy)
        if copy.proc.plain:
            u = copy.proc.unit
            if u.state == "fly":
                if u.js is not None:
                    self.warnings += u.js.ended(u.key, code)
                self._finish(
                    u, "pass" if code == 0 else "fail", None if code == 0 else "exit code %s" % code
                )
            # A unit that is to be tried again has its process started again.
            copy.proc.state = "pending" if u.state == "wait" else "done"
        elif copy.flying or not copy.listed:
            self._copy_died(copy)
        elif code not in (0, None) and not copy.ended and copy.leaving is None:
            # With no unit in flight there is none to blame, and droverish.md section 4 asks for
            # exit code 0: a leak checker's code at shutdown, or a crash between units, would be
            # lost in a PASS (the review of 0.17.2, RU8; the owner, 2026-12-12: an error).
            self.errors.append(
                "process %s exited with code %s with no unit in flight; a Droverish "
                "process exits with code 0" % (copy.proc.name, code)
            )
        if copy.log:
            copy.log.close()
            copy.log = None
        if copy.ended and copy.group is not None:
            # Its whole tree goes, as on Windows. What a copy that left by itself leaves running
            # goes with the job (the owner, 2026-12-20: "Same as Windows").
            self.launcher.wsl_end(copy.group)
        temps, copy.temps = copy.temps, []
        for temp in temps:
            self._remove(*temp)
        remove_tree(copy.temp)

    def _start_processes(self):
        for p in self.procs:
            if p.state != "pending":
                continue
            state = "go" if p.selected else "it was not selected"
            if state == "go":
                state = self._after_state(p)
            if state == "wait":
                continue
            if state != "go":
                p.state, p.why = "blocked", state
                if p.plain:
                    p.unit.state, p.unit.why = "done", state
                    p.unit.selected = p.selected
                continue
            if p.plain:
                continue  # started by the way's `dispatch`, when lanes and resources allow
            copy, problem = self._start_copy(p)
            if problem:
                self.errors.append(problem)
                p.state, p.why = "blocked", problem
            else:
                p.state = "running"

    def _lanes(self, n):
        """True if `n` lanes are free. Tokens that no build has taken are taken back for them."""
        free = self.width - self.used
        if free < n and self.used:
            free = self.builds.free_up(n, free)
        return free >= n or not self.used

    def _not_started(self, u, js, problem):
        """A plain process could not be started: its unit is an error, and what it had is free."""
        if js is not None:
            js.close()
        self.way.over(u, "void")
        u.state, u.result, u.msg = "done", "error", problem
        self.say("error %s\n      %s" % (u.key, problem))
        u.owner.state = "done"
        return False

    def _places(self, space, places=None):
        """The copies of a namespace that have listed. `places`, a dict that one pass keeps,
        holds them once worked out: a pass looks at every unit that waits, and so worked them
        out for each, which made Drover's work grow with the units listed (RU12)."""
        if places is not None and space in places:
            return places[space]
        out = [c for c in self._copies(space) if c.listed]
        if places is not None:
            places[space] = out
        return out

    def _fits(self, u, places=None):
        """The copies that could take this unit now."""
        return [
            c
            for c in self._places(u.owner.space, places)
            if u.key in c.can
            and not c.gone
            and not c.closed
            and len(c.flying) < c.slots
            and not any(v.exclusive for v in c.flying.values())
            and not (u.exclusive and c.flying)
        ]

    def _start_plain(self, u, tokens=()):
        """Start a plain process, which is its one unit. Its lanes and resources are settled.
        `tokens` are those Warden granted a ninja build with its unit's `go`: they are in the
        semaphore before ninja starts, since ninja looks there as it starts and then not until
        an edge ends."""
        p = u.owner
        width = p.spec.width
        js = problem = None
        first, u.first = u.first, []
        if p.spec.tool == "ninja":
            try:
                js = Jobserver(self.q.put)
                js.put(len(tokens))
            except OSError as e:
                problem = str(e)
        elif p.spec.follows:
            js = Follower(width[0], width[1])
        # Alone, a ninja build's process is made at the end of this pass, after its tokens
        # are put (`Alone.bear`). Under Warden they came with its `go` and are in already.
        later = js is not None and js.made_late and self.way.bears_late
        # The unit's time is counted from before its process is made: the process runs from
        # inside `_start_copy`, and a loaded machine can be slow to return from it.
        t0 = self.time.now()
        copy = None
        # Under --repeat each try has a log of its own, `<proc>.<try>.log` (start.py).
        p.log_try = u.tries + 1 if u.repeat else None
        # Under `retry` a later try is put after the tries before in the one log, marked (the
        # review of 0.29.0, DV-5; the owner, 2026-12-27, "Append, marked").
        again = u.tries and not u.repeat
        p.log_again = (u.tries + 1, u.spec.retry + 1, u.result) if again else None
        if u.repeat:
            u.out = ""  # each try's output its own, for `first_out` and `out`
        if not problem and not later:
            # The process is told its own lanes, and not those it claims to leave idle.
            copy, problem = self._start_copy(p, u.w - u.backstop if width else None, js)
        if problem:
            return self._not_started(u, js, problem)
        p.state = "running"
        u.state, u.tries, u.t0, u.copy = "fly", u.tries + 1, t0, None
        self._started(u)
        u.meter, u.base, u.said, u.limit = copy.meter if copy else None, 0.0, None, None
        if copy and u.spec.cpu is not None:
            self._cpu_kept(u)
        self.flight[u.key] = u
        if js is not None:
            u.js = js
            js.key, js.chain = u.key, u.chain
            self.builds.append(js)
        self._trace("+ %s" % u.key)
        if copy is not None and js is not None:
            js.born(self, copy, u.t0)
        if js is not None:
            self.way.build_started(u, later, first, tokens)
        return True

    def _raise(self, copy):
        """Give a copy's whole tree the priority of the unit that runs in it. Inside WSL that is
        the weight of its cgroup, said with the unit's folder (`Launcher.wsl_make`) or as the
        copy starts."""
        copy.raise_to(any(v.timing for v in copy.flying.values()))
        self._groupless(copy)
        self._lower(copy.proc)

    def _lower(self, p):
        """Off Windows a Droverish process's copies start at normal priority, since Linux lets a
        user lower a process and not raise it back: once it has listed and none of its units left
        is of priority `timing`, they go below normal, and stay there (the owner, 2026-12-26)."""
        if sys.platform == "win32" or p.plain or p.spec.sensitive or p.lowered or not p.listed:
            return
        if p.spec.host == "wsl" or any(u.timing and not u.final for u in p.units):
            return
        p.lowered = True
        for c in p.copies:
            if not c.over:
                c.lower()

    def _groupless(self, copy):
        """Say once for its process that a `timing` unit has no priority, its copy having no
        cgroup inside WSL."""
        p = copy.proc
        units = [p.unit] if p.plain else copy.flying.values()
        if copy.no_group is None or p.groupless or not any(v.timing for v in units):
            return
        p.groupless = True
        self.warnings.append(
            "process %s: priority `timing` is not acted on inside WSL, where it has no cgroup: %s; "
            "its lanes are counted all the same" % (p.name, copy.no_group)
        )

    def _start_on(self, u, copy):
        """Name a unit to a copy that listed it. Its lanes and resources are settled. Where it
        runs, and so where its folder is and how its CPU time is known, goes by the copy's
        process and not by the one that listed it first (the review of 0.21.2, DR-4)."""
        p = u.by = copy.proc
        u.temp = tempfile.mkdtemp(prefix="u-", dir=self.jobdir)
        # The namespace's list only for "all", as in `_unit_after`: made for every start, it
        # was much of what a start of a unit cost in a job of thousands (RU12).
        mine = None
        if u.spec.after == "all":
            mine = [(v.name, v.spec.after) for v in self.units.values() if v.owner.space == p.space]
        before = {}
        for name in follows(u.spec.after, mine):
            other = self.units.get("%s/%s" % (p.space, name))
            if other is not None and other.result:
                before[name] = other.result
        temp = u.temp.replace("\\", "/")
        if p.spec.host == "wsl":
            # On the Linux side, and made before the unit is named: one start of wsl.exe.
            temp = u.temp_wsl = "%s/%s" % (self.launcher.wsl_root, os.path.basename(u.temp))
        run = {"run": u.name, "try": u.tries + 1, "temp": temp}
        if before:
            run["results"] = before
        u.state, u.tries, u.t0, u.copy, u.limit = "fly", u.tries + 1, self.time.now(), copy, None
        self._started(u)
        u.out = ""
        # One unit at a time: the unit's CPU time is what the copy's tree uses from here to its
        # `done`. Several at once: it is what the process reports.
        u.meter, u.base, u.said = None, 0.0, None
        if p.spec.host != "wsl":  # there it is read once its folder is made (`_made_temp`)
            self._cpu_from(u, copy, copy.meter.seconds() if copy.meter is not None else None)
        copy.flying[u.key] = u
        self._raise(copy)
        self.flight[u.key] = u
        self._trace("+ %s" % u.key)
        if u.temp_wsl:
            # Off the loop: the unit has its place, its lanes and its resources meanwhile.
            u.unnamed = run
            self.launcher.wsl_make(
                temp,
                copy.group,
                weight(copy.flying.values()),
                lambda ok, used: self.q.put(("made", copy, (u, run, ok, used))),
                copy.meter if copy.slots == 1 else None,
            )
        else:
            self._name(u, copy, run)

    def _cpu_from(self, u, copy, base):
        """A listed unit's CPU time is counted from here, its copy having used `base`: None where
        that is not known. With several units at once it is what the process reports."""
        if base is not None and copy.meter is not None and copy.slots == 1:
            u.meter, u.base = copy.meter, base
        if u.spec.cpu is not None:
            self._cpu_kept(u)

    def _made_temp(self, copy, u, run, ok, used):
        """A unit's directory inside WSL is made, or could not be: name the unit to its copy. Its
        time is counted from here."""
        if u.unnamed is not run:
            # Its copy is gone and it was put back meanwhile: the directory may have been made
            # after its removal.
            self.launcher.wsl_run(["rm", "-rf", run["temp"]], None)
            return
        u.unnamed = None
        if not ok:
            self.warnings.append(
                "%s: its temporary directory %s could not be made inside WSL" % (u.key, run["temp"])
            )
        u.t0 = self.time.now()
        self._cpu_from(u, copy, used)
        self._name(u, copy, run)

    def _name(self, u, copy, run):
        if u.repeat:
            self._log(copy, "@ run %s (try %d of %d)" % (u.name, u.tries, u.repeat))
        else:
            self._log(copy, "@ run %s" % u.name)
        if not copy.write(run):
            self._left_already(u, copy)

    def _left_already(self, u, copy):
        """`u` was named to a copy that had closed its standard input, or was to be named to one
        that has exited: the copy leaves by itself, and the unit never ran there. It is run again
        elsewhere and this try is not counted, but for the second time, which is no accident
        (droverish.md section 5). The copy is named nothing more, and is let: its exit is taken
        as that of any copy, and `_close_finished` ends one that does not exit. Before, it was
        waited for on the loop for 2 s and then ended, and the unit was `error` (the review of
        0.21.2, DR-7)."""
        copy.closed, copy.closed_at = True, self.time.now()
        copy.shut()
        u.deaths += 1
        if u.deaths >= 2:
            self._finish(
                u, "error", "its process left by itself as it was named to it, for the second time"
            )
        else:
            copy.flying.pop(u.key, None)
            self._raise(copy)
            self._requeue(u, copy)

    # ------------------------------------------------------------------ the queue
    # (Under Warden, the talk with it is `Session`'s, in session.py; alone, `Alone`'s.)

    def _progress(self, now):
        """Every `progress` seconds, a line of how far the run is (`--progress`, spec/running.md
        section 1; the owner, 2026-12-28, at PELoader's request): the seconds since Drover began,
        the units done of those picked and listed so far, which grows as Droverish processes
        list, the counts by result, the lanes in use of the width, and the unit that has run
        longest, by which a unit that hangs is told from a slow run. The first is said
        `progress` seconds after the loop began."""
        if not self.progress:
            return
        if self.progress_due is None:
            self.progress_due = now + self.progress
            return
        if now < self.progress_due:
            return
        while self.progress_due <= now:
            self.progress_due += self.progress
        units = [u for u in self._all_units() if u.selected]
        done = [u for u in units if u.state == "done"]
        count = {r: sum(1 for u in done if u.result == r) for r in RESULTS}
        longest = max(self.flight.values(), key=lambda u: (-u.t0, u.key), default=None)
        elapsed = now - self.t_start
        if self.echo == "json":
            self.emit(
                {
                    "t": "progress",
                    "elapsed": round(elapsed, 1),
                    "done": len(done),
                    "listed": len(units),
                    "counts": count,
                    "lanes": self.used,
                    "width": self.width,
                    "longest": None
                    if longest is None
                    else {"unit": longest.key, "for": round(now - longest.t0, 1)},
                }
            )
            return
        self.say(
            "progress: %d s; %d of %d done (%d pass, %d fail, %d error, %d skip); "
            "%d/%d lanes; %s"
            % (
                elapsed,
                len(done),
                len(units),
                count["pass"],
                count["fail"],
                count["error"],
                count["skip"],
                self.used,
                self.width,
                "nothing running"
                if longest is None
                else "longest running: %s (%d s)" % (longest.key, now - longest.t0),
            )
        )

    def _trace(self, text):
        """A line in lanes.log: the time, the lanes in use after the event, the event."""
        if self.lanes_log:
            self.lanes_log.write(
                "%8.2f  %2d/%d  %s\n"
                % (self.time.now() - self.t_start, self.used, self.width, text)
            )

    def _candidates(self):
        """Units that could start now but for lanes, resources and a free place in a copy."""
        plain, units = self._ready_split()
        return list(heapq.merge(plain, units, key=lambda u: (-u.chain, u.seq)))

    def _ready_split(self):
        """The same in two parts, each in the one order: the plain processes' units, and the
        listed units, as they are taken, so that a pass may stop before the end (RU12)."""
        out = []
        for p in self.procs:
            if (
                p.plain
                and p.state == "pending"
                and p.selected
                and self._after_state(p) == "go"
                and p.unit.state == "wait"
            ):
                out.append(p.unit)
        self._ready_again()
        if self._chains():
            # The chains were worked out again: the index is put in their order anew.
            self.index.reorder()
        # Longest chain first, plain processes and units in one order, the order listed among
        # equals (the owner, 2026-12-13: "Yes, one order"). The index keeps the units in it,
        # and a plain process's unit was made before any unit was listed.
        out.sort(key=lambda u: (-u.chain, u.seq))
        return out, self.index.taken()

    def _chains(self):
        """Work out each unit's chain again, and say so, if units were listed or times came since
        (`chains.py`): its expected time, Warden's first, then its listed `expect` (the
        owner, 2026-12-13: "Warden's history"), and the longest chain of what waits for it,
        through a unit's `after` and a process's."""
        if not self.chains_stale:
            return False
        self.chains_stale = False
        plain = [p.unit for p in self.procs if p.plain and getattr(p, "unit", None) is not None]
        every = plain + list(self.units.values())
        times = {u.key: self.times.get(u.key, u.spec.expect) for u in every}
        after, joints = {}, []

        def waits(pred, unit):
            after.setdefault(pred.key, []).append(unit.key)

        def all_wait(preds, units):
            # Through a joint: a link for each of them, where one for each pair kept the loop
            # for 1.3 s with 2,000 units after 2,000.
            joint = ("joint", len(joints))
            joints.append(joint)
            for v in preds:
                after.setdefault(v.key, []).append(joint)
            after[joint] = [u.key for u in units]

        for space, _procs in self.spaces.items():
            mine = [v for v in self.units.values() if v.owner.space == space]
            last = [v for v in mine if v.spec.after == "all"]
            if last:
                all_wait([v for v in mine if v.spec.after != "all"], last)
            for u in mine:
                if not u.spec.after or u.spec.after == "all":
                    continue
                for name in follows(u.spec.after, None):
                    other = self.units.get("%s/%s" % (space, name))
                    if other is not None:
                        waits(other, u)
        for p in self.procs:
            if not p.spec.after:
                continue
            mine = [v for v in every if v.owner is p]
            if p.spec.after == "all":
                # Every process that does not itself say "all" (`_after_state`).
                preds = [v for v in every if v.owner.spec.after != "all"]
            else:
                preds = [v for ref, _ in p.spec.after for v in self._refs(ref)[1]]
            all_wait(preds, mine)
        got = chains.lengths(times, after, joints)
        for u in every:
            u.chain = got.get(u.key, 0.0)
        return True

    def _copies(self, space):
        return [c for p in self.spaces.get(space, []) for c in p.copies]

    def _no_more_copies(self, space, full=None):
        """No process of the namespace can start a further copy now, for any unit: it is not
        running, a copy of it has not listed yet, or it has all the copies its job file allows.
        `full`, a set that one pass keeps, holds the namespaces found so (RU12)."""
        if full is not None and space in full:
            return True
        for p in self.spaces.get(space, []):
            live = [c for c in p.copies if not c.gone]  # one that leaves counts until it is over
            if not self._may_widen(p, live):
                continue
            if p.state == "running" and len(live) < p.spec.copies:
                return False
        if full is not None:
            full.add(space)
        return True

    def _no_place(self, u, places, full, *counts):
        """A pass need look at no further unit of `u`'s process that is exclusive as it is, and
        counted as it is: none of them can be given a place, nor a copy started for it. No copy
        of the namespace has a free place left by the counts the pass keeps (each a dict by
        copy; with none, by its free slots), and either no further copy can be started or a
        copy of the process has a free slot, which would take any of its units, since every
        copy of a process lists the same units (droverish.md section 1)."""
        p, takes = u.owner, False
        for c in self._places(p.space, places):
            if c.gone or c.closed or any(v.exclusive for v in c.flying.values()):
                continue
            free = c.slots - len(c.flying)
            if free <= 0:
                continue
            if not counts or any(n.get(id(c), free) > 0 for n in counts):
                return False
            if c in p.copies and not (u.exclusive and c.flying):
                takes = True
        return takes or self._no_more_copies(p.space, full)

    @staticmethod
    def _may_widen(p, live):
        """Whether a copy may be started beside the `live` ones of `p`: not while one has yet to
        list, or has ended without and that is not taken in (its exit comes in parts), and not
        once one failed so (`_no_list`)."""
        if any(not c.listed and not c.unlisted for c in p.copies):
            return False
        return not (p.narrow and live)

    def _maybe_more_copies(self, u, full=None):
        """No copy has room for this unit: start another, if the job file allows one. `full`
        is what one pass keeps for `_no_more_copies`."""
        if self._no_more_copies(u.owner.space, full):
            return
        for p in self.spaces.get(u.owner.space, []):
            live = [c for c in p.copies if not c.gone]
            if p.state != "running" or not self._may_widen(p, live):
                continue
            if len(live) < p.spec.copies and (not live or u.key in live[0].can):
                copy, problem = self._start_copy(p)
                if problem:
                    self.errors.append(problem)
                    p.narrow = True  # not tried again in every pass
                return

    def _close_finished(self):
        """A process whose units are all final gets its standard input closed, and then exits."""
        now = self.time.now()
        for p in self.procs:
            if p.plain or p.state != "running":
                continue
            live = [c for c in p.copies if not c.gone]
            others_listing = any(not q.listed for q in self.spaces[p.space] if q.state == "running")
            if p.listed and not others_listing and not self.index.open_units[p.space]:
                for c in live:
                    if not c.closed:
                        c.closed, c.closed_at = True, now
                        c.shut()
                if not live and all(c.over for c in p.copies):
                    p.state = "done"
            elif not live and p.listed and all(c.over for c in p.copies):
                # Not before a copy whose output has ended is over too: the units in flight
                # there are put back to wait only then (`_copy_died`, from `_on_eof`).
                # Every copy is gone and units remain: start a fresh one for them.
                if self.index.waiting_units[p.space]:
                    copy, problem = self._start_copy(p)
                    if problem:
                        self.errors.append(problem)
                        p.state, p.why = "blocked", problem
                        self._end_process(p)
                else:
                    p.state = "done"
            for c in live:
                if c.closed and c.flying:
                    c.closed_at = now  # it left by itself with units running: they may end first
                elif c.closed and now - c.closed_at > EXIT_WALL:
                    self.warnings.append(
                        "process %s did not exit within %g s of its standard "
                        "input closing, and was ended" % (p.name, EXIT_WALL)
                    )
                    c.end()
                    c.closed_at = now
                if not c.listed and now - c.t0 > LIST_WALL:
                    self._copy_died(c, silent="printed no list within %g s" % LIST_WALL)

    def _limits(self):
        now = self.time.now()
        job_wall = self.job.limits.get("wall")
        busy = self.busy_total + (now - self.busy_since if self.busy_since is not None else 0)
        if job_wall and busy > job_wall:
            return "the job reached its wall limit of %g s" % job_wall
        flying = self._flying()
        job_cpu = self.job.limits.get("cpu")
        if job_cpu and (self._cpu_total() or 0) > job_cpu:
            return "the job reached its CPU limit of %g s" % job_cpu
        for u in flying:
            wall, limit = u.spec.wall, u.spec.cpu
            used = self._cpu_used(u) if limit is not None else None
            if wall is not None and u.unnamed is None and now - u.t0 > wall:
                u.limit = "wall"
                msg = "it reached its wall limit of %g s and was ended" % wall
            elif used is not None and used > limit and self._cpu_kept(u):
                u.limit = "cpu"
                msg = "it reached its CPU limit of %g s and was ended" % limit
            else:
                continue
            copy = u.copy if u.copy is not None else u.owner.copies[-1]
            if not u.owner.plain:
                self._leave(copy)  # first: what the unit held is kept until the copy is over
            self._finish(u, "error", msg, cut=True)
            if u.owner.plain:
                copy.end()
            else:
                self._copy_died(copy, culprit=u)
        return None

    def _wait_over(self, what):
        """Before the job has begun: a refusal if it has waited past its limit, or None."""
        over = self.clock.over_before(self.time.now(), what)
        if over is None:
            return None
        self.waited = True
        return over.text

    def _waits_for(self):
        return self.way.waits_for() or "its own processes, with no unit ready to start"

    def _waiting(self):
        """The wait clock (`WaitClock`): runs while nothing of the job's runs. Says what the
        job waits for early in a wait; returns why the job is ended once the wait is past its
        limit."""
        running = self.used > 0
        out = self.clock.look(self.time.now(), running, None if running else self._waits_for())
        if isinstance(out, End):
            self.waited = True
            return out.text
        if out is not None:
            self.say(out.text)
        return None

    def _next_deadline(self):
        now = self.time.now()
        # Builds are looked at every QUIET: under Warden, and where two are to be kept even.
        soonest = now + (
            QUIET if self.builds and (self.way.warden or len(self.builds) > 1) else 1.0
        )
        soonest = min(soonest, self.way.next_ping())
        for js in self.builds:
            due = js.due()
            if due is not None:
                soonest = min(soonest, due)
        for u in self.flight.values():
            if u.spec.wall is not None and u.unnamed is None:
                soonest = min(soonest, u.t0 + u.spec.wall)
            if u.spec.cpu is not None and u.meter is not None and u.by.spec.host != "wsl":
                # The soonest it can reach its CPU limit. Not "if it keeps to its lanes": a
                # unit of one lane whose tree ran on three processors was ended at three times
                # its limit (2026-12-04).
                left = u.spec.cpu - (self._cpu_used(u) or 0.0)
                soonest = min(soonest, now + max(0.05, left / PROCESSORS))
        job_cpu = self.job.limits.get("cpu")
        total = self._cpu_total() if job_cpu else None
        if total is not None:
            soonest = min(soonest, now + max(0.05, (job_cpu - total) / PROCESSORS))
        for c in self._wsl_meters():
            due = self._cpu_due(c)
            if due is not None:
                soonest = min(soonest, due)
        overdue = self._overdue_deadline()
        if overdue is not None:
            soonest = min(soonest, overdue)
        if self.progress_due is not None:
            soonest = min(soonest, self.progress_due)
        return max(0.01, soonest - now)

    def _active(self):
        return any(p.state in ("pending", "running") for p in self.procs)

    def _on_stop(self, now=False, came=None):
        """A stop on request: a `stop` line on Drover's standard input, or `drover stop`
        through Warden, which `came` names (job-file.md section 10). The first stops what has
        not started; the second, of either kind, or one asked `now`, ends the job. Warden is
        told, once for each."""
        before = self.stops
        self.stops = max(before + 1, 2) if now else before + 1
        came = " " + came if came else ""
        if self.stops == 1:
            running = len(self.flight)
            self.say(
                "drover: stop asked%s: nothing more is started, and the %d unit(s) running "
                "are let finish; a second stop ends the job at once" % (came, running)
            )
            self._stop_waiting()
        elif before == 0:
            self.say("drover: stop at once asked%s: the job is ended at once" % came)
        else:
            self.say("drover: stop asked again%s: the job is ended at once" % came)
        if before < 2:
            self.way.stopping(self.stops > 1)

    def stopped_before(self, now=False, came=None):
        """A stop that came before the job has begun: nothing has started, and nothing will.
        Returns the refusal."""
        self._on_stop(now, came)
        return "stopped on request before the job began"

    def _stop_waiting(self):
        """In a job stopped on request, nothing that has not started will: every unit that
        waits is not run, and every process that has not started is not started."""
        if not self.stops:
            return
        for p in self.procs:
            if p.state == "pending":
                p.state, p.why = "blocked", NOT_STARTED
            if p.plain and p.unit.state == "wait":
                self._drop(p.unit, NOT_STARTED)
        for u in self.units.values():
            if u.state == "wait":
                self._drop(u, NOT_STARTED)

    def run(self):
        for p in self.procs:
            if p.plain:
                # Its `defaults` were checked with the job file.
                p.unit = Unit(p.name, UnitSpec.of(p.name, p.spec.defaults), p)
                self._made(p.unit, listed=False)
                p.unit.backstop = p.spec.backstop
                p.unit.w += p.unit.backstop
                p.unit.reqs = self._requests(p.unit.spec.needs) + self._requests(p.spec.holds)
            elif p.spec.holds:
                self.warnings.append(
                    "process %s: `holds` is not honoured by this runner yet" % p.name
                )
            if p.spec.tool and (sys.platform != "win32" or p.spec.host == "wsl"):
                return self._refuse(
                    "process %s: a ninja build is run by this runner on Windows only" % p.name
                )
            if p.spec.on_timeout:
                self.warnings.append(
                    "process %s: `on_timeout` is not run by this runner yet" % p.name
                )
            for key in p.spec.unbuilt:
                self.warnings.append(
                    "process %s: `%s` is not acted on by this runner yet "
                    '(spec/README.md, "What works")' % (p.name, key)
                )
        if self.job.limits.get("cpu") and sys.platform != "win32":
            # Enforced on Linux since 0.29.0, where /proc can be read: the warning said Windows
            # only (the review of 0.29.0, DV-6, SW-5, LX-10).
            from lanebase.posix import ProcMeter

            if ProcMeter.new() is None:
                self.warnings.append(
                    "`limits.cpu` is not enforced: CPU time is measured on Windows and Linux only"
                )
        self._select_processes()
        for p in self.procs:
            if p.plain:
                p.unit.selected = p.selected
                picked = p.selected and not getattr(p, "brought", False)
                self._repeats(p.unit, picked and p.spec.after != "all")
        self.clock.warden = self.way.warden
        self.clock.start(self.time.now() if self.since is None else self.since)
        if self.stop_lines is not None:
            self.stop_lines.to(self.q)  # from here: a job that waits to begin can be stopped
        refusal = self.way.begin()
        if refusal and self.session.look_again:
            self.way.refused()
            if self.stop_lines is not None:
                self.stop_lines.keep(self.q)
            return AGAIN
        if refusal:
            return self._refuse(refusal)
        os.makedirs(self.jobdir, exist_ok=True)
        os.makedirs(self.logdir, exist_ok=True)
        artefacts.clear(self.logdir)  # the last run's, as its logs are replaced
        self.lanes_log = open(
            os.path.join(self.logdir, "lanes.log"), "w", encoding="utf-8", newline="\n"
        )
        code = None
        try:
            stopped = self._work()
            self.dog.watch("writing the job's result", END_STEP)
            code = self._report(stopped)
            self.dog.code, self.dog.result = code, os.path.join(self.logdir, "result.json")
        finally:
            # The folders go last, with the result written: one that cannot be removed in time
            # costs the job nothing but the folder left behind.
            if self.launcher.wsl_used:
                self.dog.watch(
                    "ending what is left inside WSL, and removing the job's folder there",
                    END_STEP + 40,
                )
                self.launcher.wsl_made(10)
                self.launcher.wsl_clear(30)
                self.launcher.wsl_reap(10)  # the units' own removals, none left unwaited for
            # Under Warden the job's folder is Warden's to remove, once this process has gone:
            # it may be large, and removing it is no part of the job. A lost Warden removes
            # nothing.
            if not self.way.temp_warden or self.lost:
                self.dog.watch("removing the job's folder %s" % self.jobdir, END_REMOVE)
                remove_tree(self.jobdir)
            self.dog.rest()
        return code

    def _work(self):
        """The job's loop, and the end of what it started. Returns why the job was stopped,
        or None."""
        stopped = None
        try:
            while self._active():
                self._stop_waiting()
                self._start_processes()
                self.way.dispatch()
                self.way.say_stuck()
                self._close_finished()
                self._look_held()
                self._overdue()
                self._read_cpu()
                flying = self.used > 0
                now = self.time.now()
                self._progress(now)
                if flying and self.busy_since is None:
                    self.busy_since = now
                elif not flying and self.busy_since is not None:
                    self.busy_total += now - self.busy_since
                    self.busy_since = None
                if not self._active():
                    break
                try:
                    kind, copy, raw = self.time.get(self.q, self._next_deadline())
                except queue.Empty:
                    kind = None
                # Not until the queue is empty: a unit that prints without end would keep the
                # loop from its limits, its pings and its starts (a unit with a wall limit of
                # 2 s that printed 50,000 lines ran for 39 s and passed).
                until = self.time.now() + DRAIN
                while kind:
                    if kind in ("eof", "eof-err", "exit"):
                        self._ended(copy, kind, raw)
                    elif kind == "made":  # a unit's directory inside WSL
                        self._made_temp(copy, *raw)
                    elif kind == "cpu":  # a reading inside WSL: what waits for it looks itself
                        if copy is None:  # its shell ended by itself
                            self._cpu_lost(self._wsl_meters())
                    elif kind == "release":  # a `done` waited for standard error
                        self._release(copy)
                    elif kind == "warden":  # `raw`: a message of Warden's, or None; `copy`: a Link
                        if raw is None:
                            self.lost = self.session.gone(copy) or self.lost
                        else:
                            self.session.heard()
                            self.session.on_message(raw)
                    elif kind == "moved":  # a connection to the Warden that took over, or None
                        self.lost = not self.session.arrived(raw) or self.lost
                    elif kind == "token":  # `copy` is a Jobserver: ninja gave one back
                        self.builds.came(copy, self.time.now())
                    elif kind == "stop":  # a `stop` line on Drover's standard input
                        self._on_stop()
                    else:
                        self._on_line(copy, raw, kind)
                    if self.time.now() > until:
                        break
                    try:
                        kind, copy, raw = self.q.get_nowait()
                    except queue.Empty:
                        kind = None
                stopped = (
                    "Warden was lost"
                    if self.lost
                    else "stopped on request, at once"
                    if self.stops > 1
                    else (self.way.pulse() or self._limits() or self._waiting())
                )
                if stopped:
                    break
        except KeyboardInterrupt:
            stopped = "interrupted"
        finally:
            self.way.wind_up()
            # From here a watchdog ends the process if a step stands still (design-server 8.2).
            self.dog.code = (
                NO_WARDEN if self.lost else WAITED if self.waited else STOPPED if self.stops else 2
            )
            # A copy whose process says `leave` is asked to leave, all at once, and is waited
            # for until its time is up (job-file.md section 6h); what is left is ended below.
            leaving = [
                c
                for p in self.procs
                for c in p.copies
                if not c.over and not c.ended and (c.leaving is not None or p.spec.leave)
            ]
            if leaving:
                for c in leaving:
                    self._leave(c)
                last = max(c.leaving for c in leaving)
                self.dog.watch(
                    "letting %d process(es) leave" % len(leaving),
                    max(0.0, last - self.time.now()) + END_STEP,
                )
                self._let_leave(leaving)
            # Every tree at once, before any `taskkill`; a copy Drover ended for a limit too,
            # which `gone` would pass by, with what it left (review of 0.17.2, FA-3). A copy that
            # is over left by itself, and keeps what it left.
            for p in self.procs:
                for c in p.copies:
                    if not c.over and c.meter is not None:
                        c.meter.end()
            for p in self.procs:
                for c in p.copies:
                    self.dog.watch("ending process %s" % p.name, END_STEP)
                    if not c.over:
                        c.end()
                        c.wait(5)  # it is ended: take its exit code, so that
                        #                          nothing is left to the collector
                    c.shut()
                    if c.log:
                        c.log.close()
            self.dog.watch("reading the job's CPU time", END_STEP)
            self.launcher.read_last([c.meter for c in self._wsl_meters()])
            self.cpu_all = self._cpu_total()
            for p in self.procs:
                for c in p.copies:
                    if c.meter is not None:
                        c.meter.close()
                        c.meter = None
            self.dog.watch("closing the job's builds and locks", END_STEP)
            for js in self.builds:
                js.close()
            self.lanes_log.close()
            self.lanes_log = None
            # A service that says how it is stopped has STOP_WITHIN seconds to do so.
            self.way.end(END_STEP, STOP_WITHIN)
        return stopped

    # ------------------------------------------------------------------ the end

    def _refuse(self, text):
        code = self.dog.code = (
            NO_WARDEN if self.lost else STOPPED if self.stops else WAITED if self.waited else 2
        )
        self.way.refused()
        self.dog.watch("refusing the job", END_STEP)
        self.say("drover: %s" % text)
        self.dog.rest()
        return code

    def _all_units(self):
        """Every unit, by process in the job file's order, then as listed."""
        out = []
        for p in self.procs:
            if p.plain:
                out.append(p.unit)
            else:
                out += p.units
        return out

    def _made(self, u, listed):
        """A unit is made, in state `wait`: from now on its changes of state are followed. A
        listed unit, of a Droverish process, is counted by its namespace (`index`)."""
        u.counted = listed
        if listed:
            u.owner.open += 1
            self.index.made(u)
        u.watch = self._state_changed

    def _state_changed(self, u, old, new):
        """Every change of a unit's state, wherever it is made (`Unit.state`)."""
        if u.counted and (old == "done" or new == "done"):
            u.owner.open += 1 if old == "done" else -1
        self.index.changed(u, old, new)

    def _ready_again(self):
        """Bring the index of ready units up to date (`ReadyIndex.refresh`)."""
        self.index.refresh()

    # What the runner shows of its index: `Session.offer` reads the classes, and the tests read
    # these (tests/test_drover_clock.ReadyIndex).
    @property
    def ready_keys(self):
        return self.index.ready_keys

    @property
    def ready_classes(self):
        return self.index.ready_classes

    @property
    def open_units(self):
        return self.index.open_units

    @property
    def waiting_units(self):
        return self.index.waiting_units

    @property
    def before_all(self):
        return self.index.before_all

    def _flying(self):
        """The units in flight, which `flight` holds (a unit is in it exactly while its state is
        `fly`), in the order of `self.units` and then the plain processes': a pass looks at
        these and not at every unit (RU12)."""
        return sorted(self.flight.values(), key=lambda u: (u.owner.plain, u.seq))

    def _report(self, stopped):
        if self.stops and not stopped:
            stopped = "stopped on request"  # what ran was let finish
        units = self._all_units()
        job_cpu = self.job.limits.get("cpu")
        if not stopped and job_cpu and (self.cpu_all or 0) > job_cpu:
            # Over its limit between two readings: the same end as if it had been caught.
            stopped = "the job used %.3f s of CPU time, over its CPU limit of %g s" % (
                self.cpu_all,
                job_cpu,
            )
        for u in units:
            if u.state != "done":
                self._short_of_tries(u)
                if u.why is None:
                    u.why = stopped or "the run ended first"
        count = {r: sum(1 for u in units if u.state == "done" and u.result == r) for r in RESULTS}
        not_run = [u for u in units if u.result is None and u.selected]
        whole = [p for p in self.procs if p.state == "blocked" and not p.plain and p.selected]
        # A selection that fits nothing is a mistake, not a run that passed: a set whose unit
        # was renamed would be green for ever.
        errors, warnings = self._unmatched()
        self.errors.extend(errors)
        self.warnings.extend(warnings)
        if not sum(count.values()) and not (
            not_run or whole or self.errors or stopped or self.lost or self.waited
        ):
            self.errors.append("no unit was run")
        wall = self.time.now() - self.t_start
        record = {
            "project": self.job.project,
            "job": self.job.job,
            "params": self.job.params,
            "width": self.width,
            "wall": round(wall, 3),
            "cpu": None if self.cpu_all is None else round(self.cpu_all, 3),
            "stopped": stopped,
            "counts": count,
            "errors": self.errors,
            "warnings": self.warnings,
            "not_started": [{"process": p.name, "why": p.why} for p in whole],
            "units": [
                {
                    "name": u.key,
                    "result": u.result,
                    "why": u.why,
                    "wall": round(u.total_wall, 3),
                    "tries": u.tries,
                    # Under --repeat: its tries both passed and failed. Else: it passed on a
                    # later try.
                    "flaky": u.flaky and (bool(u.repeat) or u.result == "pass"),
                    "repeat": u.counts,
                    "cpu": u.cpu,
                    "msg": u.msg,
                    "at": u.at,
                    "cases": u.cases,
                    "left": u.left,
                    "artefacts": u.artefacts,
                    "follows": None,
                    "build": None,
                    **(u.js.record() if u.js else {}),
                    "out": u.out[-4000:] if u.result in ("fail", "error") else "",
                    "first_out": u.first_out,
                }
                for u in units
            ],
        }
        path = os.path.join(self.logdir, "result.json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(record, f, indent=1)
        for w in self.warnings:
            self.say("warning: %s" % w)
        for e in self.errors:
            self.say("error: %s" % e)
        reasons = {}
        for u in not_run:
            reasons.setdefault(u.why, []).append(u.key)
        for why, keys in reasons.items():
            self.say(
                "not run: %d (%s): %s%s"
                % (len(keys), why, ", ".join(keys[:4]), ", ..." if len(keys) > 4 else "")
            )
        for p in whole:
            self.say("not started: process %s (%s)" % (p.name, p.why))
        flaky = [u.key for u in units if u.flaky and u.result == "pass" and not u.repeat]
        if flaky:
            self.say("flaky (passed on a later try): %s" % ", ".join(flaky))
        if self.repeat:
            failed = [u for u in units if u.counts and u.counts["fail"] + u.counts["error"]]
            for u in failed:
                self.say(
                    "repeat: %s failed %d of %d"
                    % (u.key, u.counts["fail"] + u.counts["error"], u.repeat)
                )

            def tries(u):
                return sum(n for k, n in u.counts.items() if k != "of")

            short = [u for u in units if u.counts and tries(u) < u.repeat]
            for u in short:
                self.say("repeat: %s ran %d of %d" % (u.key, tries(u), u.repeat))
            if not failed and not short:
                self.say("repeat: %d tries each, no failures" % self.repeat)
        self.say(
            "%d units: %d pass, %d fail, %d error, %d skip, %d not run; %.1f s wall, width %d"
            % (
                len(units),
                count["pass"],
                count["fail"],
                count["error"],
                count["skip"],
                len(not_run),
                wall,
                self.width,
            )
        )
        self.say("result: %s" % path)
        if stopped:
            self.say("drover: %s" % stopped)
        if self.lost:
            self.say("BROKEN: Warden was lost, and the job with it")
            return NO_WARDEN
        if self.waited:
            self.say("WAITED: the job was ended at its wait limit")
            return WAITED
        if self.stops:
            # Whatever the units that ran did: a job stopped on request did not run as its file
            # says, and is never a pass (the owner, 2026-12-13: "Exit code 5, its own").
            self.say("STOPPED: the job was stopped on request")
            return STOPPED
        if self.errors or stopped:
            code = 2
        elif count["fail"] or count["error"] or not_run or whole:
            code = 1
        else:
            code = 0
        self.say({0: "PASS", 1: "FAIL", 2: "BROKEN: the job did not run as its file says"}[code])
        return code


def _seconds(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0


def _version(v):
    """`major.minor` as a pair of numbers; (0, 0) for anything else."""
    parts = v.split(".") if isinstance(v, str) else []
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]), int(parts[1])
    return 0, 0


_JOB = None


def contain():
    """Put this process in a job object of Windows that ends every process in it when its last
    handle closes. The handle is never closed, so that is when this process ends, however it
    ends: what it started, and what those started, go with it."""
    global _JOB
    if _JOB is not None:
        return
    job = JobObject.new(kill_on_close=True)
    if job is not None and job.add_self():
        _JOB = job


def run(
    path,
    params=None,
    width=None,
    only=None,
    exclude=None,
    logs=None,
    verbose=False,
    say=print,
    warden=None,
    subset=None,
    replace=None,
    stop_input=None,
    echo=None,
    repeat=None,
    progress=None,
):
    """Run the job file at `path`. Returns 0 if every unit passed, 1 if not, 2 if the job file or a
    process was at fault, 3 if Warden was lost, 4 if the job was ended at its wait limit, 5 if
    it was stopped on request.

    `stop_input`, a file descriptor, is read for `stop` lines: the first stops the job
    gracefully, the second at once. `python -m drover run` gives it a copy of its own standard
    input's.

    `echo` (job-file.md section 11): "text" says every line of the processes' ordinary output as
    it comes, tagged with its unit or process; "json" says everything as JSON objects, one to a
    `say`: Drover's own lines as `say`, the output as `out`, each unit's `start`, `done` and
    `again`, and last `end`, with the exit code and the record's path.

    `repeat` (spec/running.md section 1): each selected unit runs that many times.

    `progress` (spec/running.md section 1): a line of how far the run is every so many seconds;
    under `echo` "json", a `progress` object."""
    if echo != "json":
        return _run(
            path,
            params,
            width,
            only,
            exclude,
            logs,
            verbose,
            say,
            warden,
            subset,
            replace,
            stop_input,
            echo,
            repeat=repeat,
            progress=progress,
        )
    plain = say

    def emit(obj):
        plain(json.dumps(obj, ensure_ascii=True, separators=(",", ":")))

    def said(text):
        emit({"t": "say", "text": str(text)})

    ended = {}
    code = None
    try:
        code = _run(
            path,
            params,
            width,
            only,
            exclude,
            logs,
            verbose,
            said,
            warden,
            subset,
            replace,
            stop_input,
            echo,
            emit,
            ended,
            repeat=repeat,
            progress=progress,
        )
    finally:
        record = ended.get("result")
        emit(
            {
                "t": "end",
                "code": 2 if code is None else code,
                "result": record if record and os.path.exists(record) else None,
            }
        )
    return code


def _run(*args, repeat=None, progress=None):
    """`_look_and_run`, once more when the Warden it found was asked to stop before it took the
    job: this run then waits for it to go, or starts one, as any run that arrives a moment later
    (spec/running.md section 5; review of 0.21.2, DS-1). Nothing has been started by then."""
    arrival = Arrival()
    for left in range(LOOKS - 1, -1, -1):
        code = _look_and_run(
            *args, again=left > 0, arrival=arrival, repeat=repeat, progress=progress
        )
        if code != AGAIN:
            break
    return code


def _wait_out(arrival, pipe, state, path, params, say):
    """Wait until the Warden that gave `state`, and is stopping, has gone (`Arrival.wait_out`),
    within the job's own wait limit. Returns None, or the exit code if the job ends there."""
    # Only its limit is read here. With its folder under Warden's root, which the next one says,
    # the file is read again; one with mistakes need not wait for that.
    job, problems = jobfile.check(path, params)
    if job is None or any(p.level == "error" for p in problems):
        for p in problems:
            say(str(p))
        say("drover: the job file has mistakes; nothing was started")
        return 2
    limit, named = wait_limit(job.limits)
    out = arrival.wait_out(pipe, state, limit, named, WAIT_SAY, say)
    return None if out is None else _ended_before(out, WAITED, say)


def _ended_before(out, code, say):
    """The exit code of a run that ends before its job began, which is said: `code` for an End,
    else for a stop."""
    if isinstance(out, End):
        say("drover: %s" % out.text)
        return code
    say("drover: stopped on request before the job began")
    return STOPPED


def _look_and_run(
    path,
    params,
    width,
    only,
    exclude,
    logs,
    verbose,
    say,
    warden,
    subset,
    replace,
    stop_input,
    echo,
    emit=None,
    ended=None,
    again=False,
    *,
    arrival,
    repeat=None,
    progress=None,
):
    """`run`, with Drover's own lines said through `say` and, for `--echo json`, the events
    through `emit`; `ended["result"]` is where the record is written.

    `warden` is the name of Warden's pipe, None for the usual one, or False to run alone. The job
    runs under Warden if one is listening, and alone, within `width`, if none is.

    `replace` says whether an older Warden with nothing under it is asked to stop for one of
    this release. None, the default, is yes on the machine's usual pipe and no on one that was
    named, here or by WARDEN_PIPE: a Warden there is a trial's or a test's own.

    `again` lets it return AGAIN, with nothing started, if Warden went before it took the job.
    `arrival`, an `Arrival`, is the run's own over all its looks: its wait so far and its `stop`
    lines."""
    arrival.stops.fd = stop_input
    if replace is None:
        replace = warden is None and not os.environ.get("WARDEN_PIPE")
    # What a Warden started now would be: the newest installed, or with none this checkout's.
    newest = installed.newest(warden or pipe_name())
    # Two runs may begin in one second, and in one process when Drover is used as a module.
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-%d-%s" % (os.getpid(), os.urandom(2).hex())
    if os.name == "nt":
        base = os.path.join(tempfile.gettempdir(), "drover")
    else:  # <temp>/drover-<uid>, the user's alone (the owner, 2026-12-26)
        from lanebase.posix import lock_folder, temp_base

        try:
            base = temp_base()
        except OSError as e:
            say("drover: no folder for the job (%s); nothing was started" % (e.strerror or e))
            return 2
        try:
            lock_folder()  # at the start, not at the first lock (the review of 0.29.0, LX-7)
        except OSError as e:
            say(
                "drover: no folder for the user's locks (%s); nothing was started"
                % (e.strerror or e)
            )
            return 2
    jobdir = os.path.join(base, "J-" + stamp)
    link = temp_name = None
    state = {}
    while warden is not False and not os.environ.get("DROVER_STANDALONE"):
        link = Link.connect(warden)
        if link is not None:
            # A Warden that was asked to stop takes no new job. This run waits until it has
            # gone, and then a new one is started as for any run that finds none (owner,
            # 2026-12-04).
            state = arrival.ask(link, {"t": "watch", "once": True}, SILENT_SAY, SILENT_END, say)
            if not isinstance(state, dict):
                link.close()
                return _ended_before(state, 3, say)
            under = len(state.get("jobs") or ())
            if not state.get("draining"):
                # A Warden older than the one that would be started, with nothing under it, is
                # asked to stop, once, and that one takes its place (owner, 2026-12-07 and
                # 2026-12-15). One that does not answer the request as a Warden that stops is
                # left, and the run goes under it.
                if not (replace and replaceable(state, newest and newest[0])):
                    break
                replace = False
                got = arrival.ask(link, {"t": "drain"}, SILENT_SAY, SILENT_END, say)
                if not isinstance(got, dict):
                    link.close()
                    return _ended_before(got, 3, say)
                if got.get("t") != "draining":
                    break
                if newest:
                    say(
                        "drover: the Warden that is running (process %s) is release %s, older "
                        "than the newest installed (release %s), and nothing is under it: it was "
                        "asked to stop, and that one is started"
                        % (state.get("pid"), state.get("release"), newest[0])
                    )
                else:
                    say(
                        "drover: " + older_warden(state).split(". ")[0] + ", and nothing is "
                        "under it: it was asked to stop, and one of this release is started"
                    )
                under = got.get("jobs") or 0
            link.close()
            if under or state.get("draining"):
                say(
                    "drover: Warden (process %s) is stopping, with %d job(s) to finish; "
                    "waiting for it to go, and then a new one is started"
                    % (state.get("pid"), under)
                )
            code = _wait_out(arrival, warden, state, path, params, say)
            if code is not None:
                return code
            continue  # none is listening now, or another, and that one is asked as any other
        if link is None and os.name == "nt":
            # A routine run is under Warden. With none listening, one is started; running with
            # none is an exception that is asked for with --alone (owner, 2026-12-02).
            say("drover: no Warden is listening; starting one in the background")
            why = start_warden(warden)
            link = None if why else Link.connect(warden)
            if link is None:
                # The first line of why, then what the start said, a line for each step.
                why, _, steps = (why or "it does not answer").partition("\n")
                say(
                    "drover: no Warden could be started: %s. Nothing was run. `--alone` runs "
                    "with no Warden, as an exception%s"
                    % (why, steps and "; what the start said:\n" + steps)
                )
                return 3
            link.close()
            continue  # the new one is asked what it is doing, as any other
        break
    if link:
        # Warden owns the root of temporary directories. The job's folder is named here, since
        # {jobdir} is filled in as the job file is read, before Warden is greeted.
        if state.get("temp"):
            temp_name = "J-" + stamp
            jobdir = os.path.join(state["temp"], temp_name)
    job, problems = jobfile.check(path, params, jobdir=jobdir)
    for p in problems:
        say(str(p))
    if job is None or any(p.level == "error" for p in problems):
        say("drover: the job file has mistakes; nothing was started")
        if link:
            link.close()
        return 2
    if subset is not None:
        # --set NAME: the set's patterns, as if --only and --exclude had said them. --exclude
        # on the command line adds to the set's; --only with --set was refused before this.
        chosen = job.sets.get(subset)
        if chosen is None:
            say(
                "drover: the job file has no set `%s`; its sets: %s. Nothing was started"
                % (subset, ", ".join(sorted(job.sets)) or "none")
            )
            if link:
                link.close()
            return 2
        only = chosen["only"]
        exclude = chosen["exclude"] + list(exclude or [])
    fixed = width if isinstance(width, int) and width > 0 else None  # `--width N` was given
    if width is None:
        env = os.environ.get("DROVER_STANDALONE", "")
        width = int(env) if env.isdigit() and int(env) > 0 else lanebase.budget()
    contain()
    runner = Runner(
        job,
        width,
        only,
        exclude,
        verbose,
        say,
        since=arrival.since,
        repeat=repeat,
        progress=progress,
    )
    runner.session.link, runner.session.temp_name = link, temp_name
    runner.session.fixed = fixed if link else None
    runner.session.pipe, runner.session.pid = warden, state.get("pid")
    runner.session.may_look_again = again
    runner.stop_lines = arrival.stops
    runner.echo, runner.emit = echo, emit
    if logs:
        runner.logdir = os.path.abspath(logs)
    elif job.logs:
        runner.logdir = os.path.join(job.root, job.logs, stamp)
    else:
        runner.logdir = os.path.join(base, "logs", "%s-%s-%s" % (job.project, job.job, stamp))
    if link:
        say("drover: %s/%s, Warden found; logs in %s" % (job.project, job.job, runner.logdir))
        # Warden is started by whichever run first finds none, from the package beside that
        # run's Drover, and stays up: it may be older than this Drover. The run goes on.
        old = older_warden(state)
        if old:
            say("drover: " + old)
            runner.warnings.append(old)
    else:
        say(
            "drover: %s/%s, width %d, no Warden; logs in %s"
            % (job.project, job.job, width, runner.logdir)
        )
    if ended is not None:
        ended["result"] = os.path.join(runner.logdir, "result.json")
    try:
        code = runner.run()
        if code == AGAIN:
            say(
                "drover: Warden (process %s) was asked to stop before it took the job; looking for "
                "one again" % state.get("pid")
            )
        return code
    except Exception:
        # A fault of Drover's own is no failed test: exit code 1 would say so, and with no
        # record (the review of 0.17.2, FA-4). The processes were ended on the way out.
        import traceback

        text = traceback.format_exc()
        try:
            os.makedirs(runner.logdir, exist_ok=True)
            with open(os.path.join(runner.logdir, "drover-fault.txt"), "w", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            pass
        say(text.rstrip())
        say(
            "BROKEN: Drover itself failed; what it said is in %s"
            % os.path.join(runner.logdir, "drover-fault.txt")
        )
        return 2
