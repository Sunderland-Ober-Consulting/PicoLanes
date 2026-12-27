"""Drover on a set clock (the review of 0.17.2, TE4, its second stage; the owner, 2026-12-14:
"Go on with TE4's second stage, Drover's clock").

`Virtual.run` runs Drover's own runner, its loop and its talk with Warden as they are, with
three things in place of the real ones: its clock is a `drover.clock.SetClock`, Warden is a
`Warden` that the test scripts, and a plain process is a `Copy` that does what its `Plan`
says at the moments it says, and a process that speaks Droverish is a `DroverishCopy` that
does what its `Script` says (the review of 0.29.0, SW-3). Time passes only when the loop would
wait with nothing to read, so a run of an hour takes a fraction of a second and comes out the
same every time.

What it is for: what Drover decides over time (the pings and Warden's silence, the wait
limit and what it leaves out, `stuck`, a unit's wall limit, a stop on request, a copy that
leaves), and how it drives Droverish copies (their units, tries and namespaces, `--repeat`,
`"after": "all"`, a copy that leaves by itself). What it is not for: real processes and their
output, pipes, CPU time, ninja, WSL; the tests of those run the real thing."""

import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from drover import SPEC, jobfile  # noqa: E402
from drover import run as running  # noqa: E402
from drover.clock import SetClock  # noqa: E402
from drover.process import PREFIX  # noqa: E402
from drover.start import Copy as RealCopy  # noqa: E402
from drover.start import Launcher as RealLauncher  # noqa: E402


class Warden:
    """A stand-in for Drover's link to Warden, scripted by the test. `got` is every message
    Drover sent, with the clock's time: (t, message).

    By default it welcomes the job, answers each ping and grants each unit offered at once.
    `grant` False grants nothing until the test calls `go`; `waiting`, a (for, holder) pair, or
    (for, holder, why), is said with the welcome, or before it if the welcome is held.
    `welcome_at` is when the welcome is said (None: not until the test calls `welcome_now`).
    While it is quiet
    (`quiet(start, end)`, or `quiet_after_welcome(secs)`) it reads nothing: what Drover sent
    meanwhile is answered when the quiet is over, as a Warden that stood still."""

    def __init__(self, clock, budget=3, welcome=None, grant=True, waiting=None, welcome_at=0.0):
        self.clock, self.budget = clock, budget
        self.welcome = dict({"t": "welcome", "id": "J-1", "budget": budget}, **(welcome or {}))
        self.grant, self.waiting, self.welcome_at = grant, waiting, welcome_at
        self.welcomed = None  # when it said the welcome
        self.after_welcome = []  # quiets that begin so many seconds after the welcome
        self.got = []
        self.lost = False
        self.post = None
        self.closed = False
        self.quiets = []  # (start, end)
        self.offered = []  # the `k` of each unit offered and not yet granted

    # ---- the link's interface, as the runner uses it

    def listen(self, post):
        self.post = post

    def send(self, obj):
        if self.lost or self.closed:
            return
        self.got.append((self.clock.now(), obj))
        handle = getattr(self, "on_" + str(obj.get("t")), None)
        if handle is None:
            return
        end = self._quiet_until(self.clock.now())
        if end is None:
            handle(obj)
        else:
            self.clock.at(end, lambda: handle(obj))

    def close(self):
        self.closed = True

    # ---- what it does

    def _quiet_until(self, t):
        for start, end in self.quiets:
            if start <= t < end:
                return end
        return None

    def quiet(self, start, end=float("inf")):
        self.quiets.append((start, end))

    def quiet_after_welcome(self, secs=float("inf"), start=0.0):
        """Quiet for `secs` from `start` seconds after the welcome."""
        self.after_welcome.append((start, secs))

    def say(self, **msg):
        """Send Drover a message, at the loop's next wait."""
        self.clock.after(0.0, lambda: self.post(msg))

    def lose(self):
        """The pipe breaks."""
        self.lost = True
        self.clock.after(0.0, lambda: self.post(None))

    def go(self, k=None):
        """Grant unit `k`, or every one offered."""
        ks = [k] if k is not None else list(self.offered)
        for k in ks:
            self.offered.remove(k)
            self.say(t="go", k=k)

    def on_hello(self, msg):
        if self.waiting and self.welcome_at != 0.0:  # the job waits to begin
            self.say_waiting()
        if self.welcome_at is not None:
            self.clock.at(self.welcome_at, self.welcome_now)

    def welcome_now(self):
        self.welcomed = self.clock.now()
        for start, secs in self.after_welcome:
            self.quiet(self.welcomed + start, self.welcomed + start + secs)
        self.post(dict(self.welcome))
        if self.waiting:
            self.say_waiting()

    def say_waiting(self):
        what, holder, *why = self.waiting
        self.say(t="waiting", **{"for": what, "holder": holder}, **({"why": why[0]} if why else {}))

    def on_ping(self, msg):
        self.say(t="pong", key=msg.get("key"))

    def on_offer(self, msg):
        for u in msg.get("units") or []:
            self.offered.append(u["k"])
        if self.grant:
            self.go()

    def sent(self, t):
        """Drover's messages of type `t`, with their times."""
        return [(at, m) for at, m in self.got if m.get("t") == t]


class Plan:
    """What a copy of a plain process does: it prints `out`, one line each `every` seconds
    from its start, and exits with `code` after `secs`. `leaves` is how long it takes to
    leave once its standard input is closed (None: it does not leave by itself). `code` may be
    a list, one for each start of the process, its last for the starts past it; `{start}` in a
    line of `out` is the start's number, from 1."""

    def __init__(self, secs=0.1, code=0, out=(), every=0.0, leaves=None):
        self.secs, self.code, self.out, self.every = secs, code, list(out), every
        self.leaves = leaves
        self.starts = 0

    def begun(self):
        """Count a start; returns its exit code and its lines."""
        self.starts += 1
        codes = self.code if isinstance(self.code, list) else [self.code]
        code = codes[min(self.starts, len(codes)) - 1]
        return code, [line.replace("{start}", str(self.starts)) for line in self.out]


class Script:
    """What a copy of a process that speaks Droverish does (the review of 0.29.0, SW-3). It lists
    `units`, each a name or a dict of a unit's attributes, with `slots` if given, and says
    `listed`. Named a unit, it says `done` after `secs` (seconds, or a dict of a unit's name to
    seconds, `default` for the rest) with the result `results` gives (a dict of a unit's name to
    a result, or to a list of results, one for each try; `pass` for the rest). With `exits_after`
    it leaves by itself, exit code 0, `leaves` seconds after the `done` of its `exits_after`-th
    unit, as a process may (droverish.md section 4); a unit named to it meanwhile is not run.
    It leaves `leaves` seconds after its standard input closes. `then` is protocol lines it says
    after `listed`, and `says` of a unit's name those it says when that unit is named, before
    its `done`: each a dict."""

    def __init__(
        self,
        units,
        secs=0.1,
        results=None,
        slots=None,
        exits_after=None,
        leaves=0.05,
        then=(),
        says=None,
    ):
        self.units, self.secs, self.results = units, secs, results or {}
        self.slots, self.exits_after, self.leaves = slots, exits_after, leaves
        self.then, self.says = list(then), says or {}

    def secs_of(self, name):
        if isinstance(self.secs, dict):
            return self.secs.get(name, self.secs.get("default", 0.1))
        return self.secs

    def result_of(self, name, n):
        """The result of unit `name`'s try `n`, from 1."""
        r = self.results.get(name, "pass")
        return r[min(n, len(r)) - 1] if isinstance(r, list) else r


class Copy(RealCopy):
    """A copy of a plain process that runs on the set clock: no process, no pipe, no meter."""

    def __init__(self, proc, index, clock, q, plan):
        super().__init__(proc, index, clock.now)
        self.clock, self.q, self.plan = clock, q, plan
        self.err_done = True
        self.stdin_closed = False
        self.over_at = None  # when it exited
        self.planned = 0  # its exit code, as `begin` counts the start (a DroverishCopy's 0)

    def begin(self):
        self.planned, out = self.plan.begun()
        for i, line in enumerate(out):
            self.clock.after(
                i * self.plan.every, lambda line=line: self._post("out", (line + "\n").encode())
            )
        self.clock.after(self.plan.secs, lambda: self._exit(self.planned))

    def _post(self, kind, raw):
        if self.code is None:
            self.q.put((kind, self, raw))

    def _exit(self, code):
        if self.code is not None:
            return
        self.code, self.over_at = code, self.clock.now()
        self.q.put(("eof", self, None))
        self.q.put(("eof-err", self, None))
        self.q.put(("exit", self, code))

    def end(self):
        self.ended = True
        self._exit(1)

    def shut(self):
        if not self.stdin_closed and self.plan.leaves is not None and self.code is None:
            self.clock.after(self.plan.leaves, lambda: self._exit(self.planned))
        self.stdin_closed = True

    def write(self, msg):
        return not self.stdin_closed

    def poll(self):
        return self.code

    def wait(self, timeout):
        return self.code

    def raise_to(self, timing):
        self.raised = timing

    def err_drained(self):
        return True

    def watch(self, q):
        raise AssertionError("a copy on a set clock has no threads")


class DroverishCopy(Copy):
    """A copy of a process that speaks Droverish, on the set clock, by its `Script`. `got` is
    every line Drover wrote to it, with the clock's time."""

    def __init__(self, proc, index, clock, q, script):
        super().__init__(proc, index, clock, q, Plan(leaves=script.leaves))
        self.script = script
        self.named = 0  # units it was named and took
        self.quitting = False  # its last unit is named; `leaving` is the copy's own deadline
        self.got = []

    def say(self, **msg):
        self._post("out", (PREFIX + json.dumps(msg) + "\n").encode())

    def begin(self):
        first = {"units": [u if isinstance(u, dict) else {"name": u} for u in self.script.units]}
        if self.script.slots is not None:
            first["slots"] = self.script.slots
        self.say(**first)
        self.say(listed=True, v=SPEC)
        for msg in self.script.then:
            self.say(**msg)

    def write(self, msg):
        if self.stdin_closed or self.code is not None:
            return False
        self.got.append((self.clock.now(), msg))
        if "run" in msg and not self.quitting:
            name, n = msg["run"], msg.get("try", 1)
            self.named += 1
            last = self.script.exits_after is not None and self.named >= self.script.exits_after
            self.quitting = last
            for said in self.script.says.get(name, ()):
                self.say(**said)

            def done():
                self.say(done=name, result=self.script.result_of(name, n))
                if last:
                    self.clock.after(self.script.leaves, lambda: self._exit(0))

            self.clock.after(self.script.secs_of(name), done)
        return True


class Launcher(RealLauncher):
    """Starts `Copy`s, each by the `Plan` of its process's name, or `DroverishCopy`s by its
    `Script`."""

    def __init__(self, job, q, clock, plans):
        super().__init__(job, q, clock)
        self.clock, self.plans = clock, plans
        self.started = []  # (t, process name)
        self.copies = []  # every copy started, in order

    def start(self, proc, index, n=None, js=None, port=None):
        plan = self.plans.get(proc.name)
        if proc.plain:
            copy = Copy(proc, index, self.clock, self.q, plan or Plan())
        elif isinstance(plan, Script):
            copy = DroverishCopy(proc, index, self.clock, self.q, plan)
        else:
            raise AssertionError("process %s speaks Droverish: give it a Script" % proc.name)
        copy.port = port
        copy.temp = tempfile.mkdtemp(prefix="p-", dir=self.jobdir)
        self._open_log(copy)
        copy.t0 = self.clock.now()
        self.started.append((copy.t0, proc.name))
        self.copies.append(copy)
        copy.begin()
        return copy, None


class Result:
    def __init__(self, code, record, said, warden, launcher, clock, runner=None):
        self.code, self.record, self.said = code, record, said
        self.warden, self.launcher, self.clock = warden, launcher, clock
        self.runner = runner  # what it decided by, for a test that looks inside

    def lines(self, part):
        """Drover's lines that contain `part`, with their times."""
        return [(t, s) for t, s in self.said if part in s]

    def texts(self):
        return [s for _, s in self.said]


class Virtual:
    """A job file and its runs, each on a set clock of its own."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="drover-virtual-")
        self.n = 0

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def job(self, processes, **header):
        """A job file of the given processes, each a dict or a name of a plain one."""
        procs = [
            p
            if isinstance(p, dict)
            else {"name": p, "plain": True, "run": [sys.executable, "-c", "pass"]}
            for p in processes
        ]
        return dict({"project": "t", "job": "a", "version": "0.2", "processes": procs}, **header)

    def run(
        self, job, plans=None, warden=True, width=3, script=None, limit=36000.0, fixed=None, **kw
    ):
        """Run `job` on a set clock. `warden` True is a `Warden` of its defaults, a dict its
        arguments, False a run alone. `script(clock, warden)` is called before the run, to set
        what happens when. Returns a `Result`."""
        self.n += 1
        base = os.path.join(self.dir, "r%d" % self.n)
        os.makedirs(base)
        path = os.path.join(base, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        jobdir = os.path.join(base, "J-1")
        checked, problems = jobfile.check(path, None, jobdir=jobdir)
        errors = [str(p) for p in problems if p.level == "error"]
        if checked is None or errors:
            raise AssertionError("the job file has mistakes: %s" % errors)
        clock = SetClock(limit)
        said = []
        runner = running.Runner(
            checked, width, say=lambda s: said.append((clock.now(), str(s))), clock=clock, **kw
        )
        link = None
        if warden:
            link = Warden(clock, **(warden if isinstance(warden, dict) else {}))
        runner.session.link = link
        runner.session.fixed = fixed if link else None
        runner.launcher = Launcher(checked, runner.q, clock, plans or {})
        runner.logdir = os.path.join(base, "logs")
        if script:
            script(clock, link)
        code = runner.run()
        record = None
        result = os.path.join(base, "logs", "result.json")
        if os.path.exists(result):
            with open(result, encoding="utf-8") as f:
                record = json.load(f)
        return Result(code, record, said, link, runner.launcher, clock, runner)
