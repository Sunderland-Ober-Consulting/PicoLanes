"""Drive one process over the pipe and check every line it prints (spec/droverish.md).

This is the checker's half of Drover: it starts the process, reads its list, names each unit in
turn and waits for it to be reported done. It asks no Warden and measures wall time only. It runs
one unit at a time, or as many at once as the process says it has slots for.

    report = drive(["python", "petest.py", "--drover"])
    report.ok          no protocol errors
    report.passed      no protocol errors and no unit failed
"""

import json
import os
import queue
import random
import subprocess
import sys
import tempfile
import threading

from lanebase import ports as portage
from lanebase.awake import now as awake

from . import SPEC, launch, refusal
from .clean import remove_tree
from .droverish import (
    Done,
    Listed,
    Listing,
    Log,
    Ports,
    Progress,
    Ready,
    UnitSpec,
    follows,
    judge_after,
    not_listed,
    parse,
    read,
)
from .process import PREFIX

TICKS = 0.031  # two Windows clock ticks: the floor on a unit's size


class Report:
    def __init__(self):
        self.errors = []  # the process broke the protocol
        self.warnings = []  # allowed, and probably not meant
        self.units = []  # the list, as printed
        self.results = []  # dicts: name, result, wall, msg, at, cases, out, cpu, progress
        self.not_run = []  # names listed and not run, with the reason
        self.slots = 1  # how many units at once the process said it can run
        self.version = None  # the version of the specification the process said it speaks
        self.width = 1  # how many at once this run used
        self.exit_code = None
        self.order = "listed"
        self.seed = None

    @property
    def ok(self):
        return not self.errors

    @property
    def passed(self):
        return self.ok and all(r["result"] in ("pass", "skip") for r in self.results)

    def count(self, result):
        return sum(1 for r in self.results if r["result"] == result)


def _reader(stream, q):
    for raw in iter(stream.readline, b""):
        q.put(raw)
    q.put(None)


def own_session():
    """What Popen is given for a process of Drover's: on Windows nothing more; elsewhere a
    session of its own, which `_kill` ends whole (topics/linux.md; the owner, 2026-12-26)."""
    if os.name == "nt":
        return {}
    from lanebase.posix import session

    return session()


def in_session(popen):
    """Note a process started with `own_session()`, once it has started."""
    if os.name != "nt":
        from lanebase.posix import started

        popen.drover_session = True
        started(popen)


def _kill(proc):
    if getattr(proc, "drover_session", False):
        # Its whole session, also once its leader has exited: what it started and left behind.
        from lanebase.posix import end_group

        end_group(proc)
        return
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    try:
        proc.kill()
    except OSError:
        pass


def _reap(proc, wall=5.0):
    """Wait a little for a process that closed its output; one that stays is ended."""
    try:
        proc.wait(timeout=wall)
    except subprocess.TimeoutExpired:
        _kill(proc)
        try:
            proc.wait(timeout=wall)
        except subprocess.TimeoutExpired:
            pass


def _check_unit(rep, u):
    spec, problems, unknown = UnitSpec.read(u)  # as `run` reads them
    if spec is None:
        rep.errors += problems
        return None
    for k in unknown:
        rep.warnings.append("unit %s: unknown attribute `%s` (ignored)" % (spec.name, k))
    # A name with control characters is shown with them escaped.
    shown = (
        repr(spec.name) if any(ord(ch) < 32 or ord(ch) == 127 for ch in spec.name) else spec.name
    )
    for text in problems:
        rep.errors.append("unit %s: %s" % (shown, text))
    return spec.name


def _follows(u, units):
    """The names of the units `u` must follow. "all" is every unit that does not itself say so."""
    return follows(u.get("after", []), [(v["name"], v.get("after", [])) for v in units])


def _check_done(rep, done):
    """Say what is wrong with a `done` line, a `Done`."""
    for text in done.problems:
        rep.errors.append("unit %s: %s" % (done.name, text))
    if done.result in ("fail", "error") and not done.msg:
        rep.warnings.append("unit %s: reported %s with no `msg`" % (done.name, done.result))


def _ordered(units, order, seed):
    """The run order: as asked, but never before what a unit says it must follow."""
    names = [u["name"] for u in units]
    if order == "reverse":
        names.reverse()
    elif order == "shuffle":
        random.Random(seed).shuffle(names)
    after = {u["name"]: _follows(u, units) for u in units}
    out, placed = [], set()

    def place(n, trail=()):
        if n in placed or n in trail or n not in after:
            return
        for a in after[n]:
            place(a, trail + (n,))
        placed.add(n)
        out.append(n)

    for n in names:
        place(n)
    return out


def drive(
    cmd,
    cwd=None,
    env=None,
    order="listed",
    seed=None,
    only=None,
    limit=None,
    list_only=False,
    list_wall=60.0,
    unit_wall=600.0,
    exit_wall=10.0,
    on_line=None,
    on_done=None,
    slots=None,
    below=False,
    whole=True,
    priority=None,
):
    """Run `cmd` as a process that speaks Droverish, and return a Report.

    order      "listed", "reverse" or "shuffle": the order units are named in
    only       a function of a name, saying whether to run that unit
    limit      run at most this many units
    list_only  read the list and stop
    *_wall     seconds to wait for the list, for one unit, and for the exit
    on_line    called with (unit name or None, text) for every ordinary line of output
    on_done    called with each result as it arrives
    slots      run at most this many units at once; left out, as many as the process has slots
    below      start it below normal priority, as a run's processes are (`run --list`)
    whole      its list is all of its namespace, so a name in `after` that it did not list is
               a mistake; `run --list` says False and judges that over the namespace itself
    priority   the process's `priority` from its job file, for a unit that says none
    """
    rep = Report()
    rep.order = order
    if order == "shuffle":
        rep.seed = seed if seed is not None else random.randrange(1 << 30)
    try:
        env = dict(os.environ if env is None else env, DROVER_SPEC=SPEC)
        lower = {}
        if below and os.name == "nt":
            lower["creationflags"] = subprocess.BELOW_NORMAL_PRIORITY_CLASS
        proc = subprocess.Popen(
            launch.args(cmd, cwd, env),
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **lower,
            **own_session(),
        )
        in_session(proc)
        if below and os.name != "nt":
            # Just after its start, as a run's (the owner, 2026-12-26): no code runs in the child.
            from lanebase.posix import lower as lowered

            lowered(proc)
    except OSError as e:
        rep.errors.append("cannot start %s: %s" % (cmd[0], e.strerror or e))
        return rep
    q = queue.Queue()
    threading.Thread(target=_reader, args=(proc.stdout, q), daemon=True).start()
    err_lines = []

    def read_err():
        for raw in iter(proc.stderr.readline, b""):
            err_lines.append(raw.decode("utf-8", "replace").rstrip("\r\n"))
            if on_line:
                on_line(None, err_lines[-1])

    threading.Thread(target=read_err, daemon=True).start()
    temp_root = tempfile.mkdtemp(prefix="drover-try-")
    flying = {}  # the units now running: name -> (start time, temporary directory)
    lent = []  # the ports the process asked for and has: (a unit's name or None, ports)

    def give_ports(rec):
        """Answer a `ports` line, as a run alone does (spec/droverish.md section 4d)."""
        got, why = None, None
        if rec.problems:
            rep.errors.extend(rec.problems)
            why = rec.problems[0]
        elif rec.unit is not None and rec.unit not in flying:
            why = "unit %s is not running" % rec.unit
            rep.errors.append("a `ports` line for %r, which is not running" % (rec.unit,))
        else:
            got = portage.pick(rec.n, taken=[p for _, ports in lent for p in ports])
            if got is None:
                why = "%d port(s) were asked for, and fewer are free in %d-%d"
                why %= (rec.n,) + portage.DEFAULT
        if rec.id is None:
            return
        answer = {"ports": got, "id": rec.id}
        if got is None:
            answer["why"] = why
        else:
            lent.append((rec.unit, got))
        try:
            proc.stdin.write((PREFIX + json.dumps(answer) + "\n").encode("utf-8"))
            proc.stdin.flush()
        except OSError:
            pass  # it has gone: the end of its output says so

    stray = [False]
    held = [False]  # an empty line was read and not yet passed on

    def next_message(deadline):
        """The next protocol object, or 'eof' or 'timeout'. Ordinary lines go to on_line."""
        while True:
            left = deadline - awake()
            if left <= 0:
                return "timeout"
            try:
                raw = q.get(timeout=left)
            except queue.Empty:
                return "timeout"
            if raw is None:
                return "eof"
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if held[0] and not line.startswith(PREFIX) and on_line:
                on_line(next(iter(flying)) if len(flying) == 1 else None, "")
            held[0] = False
            if line == "":
                held[0] = True  # dropped if a protocol line follows (spec/droverish.md section 2)
                continue
            msg, why = parse(line)
            if why:
                rep.errors.append(why)
                continue
            if msg is not None:
                return msg
            if PREFIX in line:
                rep.errors.append(
                    "`%s` in the middle of a line, so the line is taken as "
                    "output: something printed without ending its line first: %s"
                    % (PREFIX.strip(), line[:160])
                )
            if len(flying) > 1 and not stray[0]:
                stray[0] = True
                rep.warnings.append(
                    "ordinary output while several units were running, so it "
                    "belongs to none of them; send it in `out` with `done`, or "
                    "as `log` lines: %s" % line[:120]
                )
            if on_line:
                on_line(next(iter(flying)) if len(flying) == 1 else None, line)

    try:
        # The list.
        deadline = awake() + list_wall
        seen = set()
        while True:
            msg = next_message(deadline)
            if msg == "eof":
                _reap(proc)
                rep.exit_code = proc.returncode
                rep.errors.append("the process exited (code %s) before `listed`" % proc.returncode)
                return rep
            if msg == "timeout":
                rep.errors.append("no `listed` within %g s of the start" % list_wall)
                return rep
            rec = read(msg)
            if isinstance(rec, Listing):
                rep.errors.extend(rec.problems)
                for u in rec.entries:
                    name = _check_unit(rep, u)
                    if name is None:
                        continue
                    if name in seen:
                        rep.errors.append("unit %s is listed twice" % name)
                        continue
                    seen.add(name)
                    rep.units.append(u)
                if rec.slots is not None:
                    rep.slots = rec.slots
            elif isinstance(rec, Listed) and not rec.problems:
                rep.version = rec.v
                problem = refusal(rep.version, "the process")
                if problem:
                    rep.errors.append(problem + '; put "v" in its `listed` line')
                break
            elif isinstance(rec, Done):
                rep.errors.append("`done` for %r before any unit was named" % (rec.name,))
            elif isinstance(rec, Ports):
                give_ports(rec)
            elif not isinstance(rec, Ready):
                # A `log` or `progress` line here names no unit that runs, and a `listed` that
                # is not true lists nothing: while listing, each is an unknown line.
                rep.warnings.append(
                    "unknown protocol line while listing (ignored): %s" % json.dumps(msg)[:120]
                )
        if not rep.units:
            rep.warnings.append("the process listed no units")
        pairs = [(u["name"], u.get("after", [])) for u in rep.units]
        for unit, a in not_listed(pairs, {name for name, _ in pairs}) if whole else []:
            rep.errors.append("unit %s: its `after` names `%s`, which is not listed" % (unit, a))
        for u in rep.units:
            for k in ("runs", "fresh", "group", "measure"):
                if k in u:
                    rep.warnings.append(
                        "unit %s: `%s` is a reserved attribute with no rules "
                        "yet; it is ignored" % (u["name"], k)
                    )
        if list_only:
            return rep

        # The units.
        names = _ordered(rep.units, order, rep.seed)
        by_name = {u["name"]: u for u in rep.units}
        # As in a run, a `timing` unit, by its own word or else its process's, runs with nothing
        # beside it (the review of 0.29.0, DV-4).
        alone = {
            u["name"]
            for u in rep.units
            if u.get("exclusive") or (u.get("priority") or priority) == "timing"
        }
        waiting = []
        # The units not run here that count as passed for what follows them, as in a run: one
        # that declares `skip` (its result there), one --only leaves out (not selected), and one
        # over --limit, which comes after all it follows.
        passed_over = set()
        for name in names:
            u = by_name[name]
            if u.get("skip"):
                rep.not_run.append((name, "declared skip: %s" % u["skip"]))
                passed_over.add(name)
            elif only and not only(name):
                passed_over.add(name)
            elif limit is not None and len(waiting) >= limit:
                rep.not_run.append((name, "over --limit"))
                passed_over.add(name)
            else:
                waiting.append(name)
        rep.width = max(1, min(rep.slots, slots) if slots else rep.slots)
        started = 0

        finished = {}
        never = set()  # not run, as what they follow did not pass: final, and not passed
        latest = {}  # the last `progress` of each unit

        def follows(name):
            return _follows(by_name[name], rep.units)

        def lookup(name):
            """A unit as `judge_after` asks of it, as a run sees it (`Runner.unit_after`)."""
            if name not in by_name:
                return None
            if name in finished:
                return name, True, finished[name] in ("pass", "skip")
            if name in passed_over or name in never:
                return name, True, name in passed_over
            return name, False, False

        def verdict(name):
            # "all" is each unit that does not say so, however it ended (droverish.md section 4b).
            after = by_name[name].get("after", [])
            if after == "all":
                after = [{"name": a, "ended": True} for a in follows(name)]
            return judge_after(after, lookup)

        def pick():
            """The first unit that waits and may start now. One that never will is not run, with
            a run's words (the owner, 2026-12-27, "Try as run"): until then `try` ran it once
            what it follows had finished, however that ended."""
            while True:
                for n in waiting:
                    state = verdict(n)
                    if state == "go":
                        return n
                    if state != "wait":
                        waiting.remove(n)
                        never.add(n)
                        rep.not_run.append((n, state))
                        break  # what follows it may now be judged too
                else:
                    return None

        def give_up(why):
            rep.not_run.extend((n, why) for n in waiting)

        def left_by_itself():
            rep.warnings.append(
                "the process exited by itself (code 0) with %d unit(s) still to "
                "run; Drover runs those in a fresh copy, and this check does "
                "not" % len(waiting)
            )
            give_up("the process exited by itself")

        while waiting or flying:
            # Name as many units as there is room for. A unit waits for the ones it follows, and
            # an `exclusive` or `timing` one runs with nothing beside it.
            while waiting and len(flying) < rep.width:
                if any(n in alone for n in flying):
                    break
                name = pick()
                if name is None or (name in alone and flying):
                    break
                waiting.remove(name)
                temp = os.path.join(temp_root, "u%d" % started)
                started += 1
                os.mkdir(temp)
                run = {"run": name, "try": 1, "temp": temp.replace("\\", "/")}
                before = {a: finished[a] for a in follows(name) if a in finished}
                if before:
                    run["results"] = before
                line = PREFIX + json.dumps(run)
                flying[name] = (awake(), temp)
                try:
                    proc.stdin.write(line.encode("utf-8") + b"\n")
                    proc.stdin.flush()
                except OSError:
                    _reap(proc)
                    rep.exit_code = proc.returncode
                    del flying[name]
                    waiting.insert(0, name)
                    if proc.returncode == 0:
                        left_by_itself()
                    else:
                        rep.errors.append(
                            "the process was gone (code %s) when unit %s was named"
                            % (proc.returncode, name)
                        )
                        give_up("the process was gone")
                    return rep
            if not flying:
                if waiting:
                    rep.errors.append(
                        "units wait on each other and none can start: %s" % ", ".join(waiting[:5])
                    )
                    give_up("waits on a unit that cannot run")
                break  # or the last that waited are not to be run

            oldest = min(flying, key=lambda n: flying[n][0])
            msg = next_message(flying[oldest][0] + unit_wall)
            if msg == "eof":
                _reap(proc)
                rep.exit_code = proc.returncode
                if proc.returncode == 0:
                    # It may exit by itself after a `done` (spec/droverish.md section 4). A unit
                    # named as it left never ran.
                    waiting[:0] = sorted(flying, key=lambda n: flying[n][0])
                    flying.clear()
                    left_by_itself()
                    return rep
                rep.errors.append(
                    "the process exited (code %s) during unit %s; Drover would "
                    "report it as `error` and start a fresh copy"
                    % (proc.returncode, ", ".join(flying))
                )
                give_up("the process exited")
                return rep
            if msg == "timeout":
                rep.errors.append("unit %s: no `done` within %g s" % (oldest, unit_wall))
                give_up("an earlier unit hung")
                return rep
            rec = read(msg)
            if isinstance(rec, Log):
                if rec.name not in flying:
                    rep.errors.append("a `log` line for %r, which is not running" % (rec.name,))
                elif rec.problems:
                    rep.errors.extend(rec.problems)
                elif on_line:
                    for text in rec.text.splitlines():
                        on_line(rec.name, text)
                continue
            if isinstance(rec, Progress):
                name, n, of = rec.name, rec.n, rec.of
                if name not in flying:
                    rep.errors.append("a `progress` line for %r, which is not running" % (name,))
                elif rec.problems:
                    rep.errors.extend(rec.problems)
                elif n is None and of is None:
                    pass  # a report of the unit's CPU time so far, and nothing else
                else:
                    if name in latest and n < latest[name]["done"]:
                        rep.warnings.append(
                            "unit %s: its progress went back, from %g to %g"
                            % (name, latest[name]["done"], n)
                        )
                    if of is not None and n > of:
                        rep.warnings.append("unit %s: progress %g of %g" % (name, n, of))
                    latest[name] = {
                        "done": n,
                        "of": of,
                        "lines": latest.get(name, {}).get("lines", 0) + 1,
                    }
                continue
            if isinstance(rec, Ports):
                give_ports(rec)
                continue
            if not isinstance(rec, Done):
                if isinstance(rec, (Listing, Listed)):
                    rep.errors.append("a list line after `listed`")
                elif not isinstance(rec, Ready):
                    rep.warnings.extend(rec.problems)
                continue
            name = rec.name
            if name not in flying:
                rep.errors.append(
                    "`done` for %r, which is not running (running: %s)" % (name, ", ".join(flying))
                )
                continue
            t0, temp = flying.pop(name)
            wall = awake() - t0
            lent[:] = [(of, ports) for of, ports in lent if of != name]
            _check_done(rep, rec)
            finished[name] = rec.result
            out = rec.out
            if out and on_line:
                for text in out.splitlines():
                    on_line(name, text)
            left = os.listdir(temp)
            if left:
                rep.warnings.append(
                    "unit %s left %d item(s) in its temporary directory: %s"
                    % (name, len(left), ", ".join(sorted(left)[:5]))
                )
            r = {
                "name": name,
                "result": rec.result,
                "wall": wall,
                "msg": rec.msg,
                "at": rec.at,
                "cases": rec.cases,
                "out": out,
                "cpu": rec.cpu,
                "progress": latest.get(name),
            }
            rep.results.append(r)
            if on_done:
                on_done(r)

        # The exit.
        proc.stdin.close()
        try:
            proc.wait(timeout=exit_wall)
        except subprocess.TimeoutExpired:
            rep.errors.append(
                "the process did not exit within %g s of standard input closing" % exit_wall
            )
            return rep
        rep.exit_code = proc.returncode
        if proc.returncode != 0:
            # An error, as in a run (droverish.md section 4; the review of 0.29.0, DV-4).
            rep.errors.append(
                "the process exited with code %d after a clean close" % proc.returncode
            )
        return rep
    finally:
        _kill(proc)
        try:
            # Reaped: off Windows a process that is never waited for stays a zombie until the
            # Popen is collected, which warns of it as still running.
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass

        # Closing a pipe that a surviving grandchild still writes to can block for ever; the
        # reader threads are daemons, so the pipes are left to them.
        def close():
            for s in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    s.close()
                except OSError:
                    pass

        closer = threading.Thread(target=close, daemon=True)
        closer.start()
        closer.join(2.0)
        remove_tree(temp_root)
