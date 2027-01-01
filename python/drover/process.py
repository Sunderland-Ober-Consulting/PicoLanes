"""The process side of Droverish (spec/droverish.md).

A test program that has its own table of tests adds a flag and, under it, calls:

    from drover.process import serve
    sys.exit(serve(names, run))

`names` is the list of units: each a name, or a dict with "name" and any attributes of
spec/droverish.md section 3. `run(name, unit)` runs one unit and says how it went:

    return None or True       pass
    return False              fail
    return "skip"             or any of pass, fail, skip, error
    return ("fail", "why")    a result and a message
    raise Skip("why")         skip
    raise AssertionError      fail, with the message and the place
    raise anything else       error, with the message and the place

`unit` carries `name`, `attempt` (from 1), `temp` (the unit's temporary directory, or None),
`case(...)` to report a test case inside the unit, `log(text)` to add to the unit's output, and
`cpu`, which the unit may set to the CPU seconds it used. With `slots` above 1 the CPU time of
each running unit is sent to Drover about once a second, for the unit's `cpu` limit: the time of
the unit's thread, and of the children it starts with `unit.popen(...)`, which takes
what subprocess.Popen takes; `serve(..., children=True)` counts every child started through
`subprocess` on the unit's thread. Children are counted on Windows, and inside WSL for a process
that Drover runs there as root. A unit that measures its work itself keeps `unit.cpu` up to
date as it runs, and that is sent instead. A unit that
cannot be made small says
how far it is with `progress(done, of)`. For a unit that follows others,
`results` holds their results by name: a unit listed with `"after": "all"` runs last, whatever
the others' results, and finds every one of them there.

    serve(names, run, slots=10)

runs up to ten units at once, each on its own thread, as Drover names them. What a unit's thread
prints is then kept and sent with its result, since the process's one standard output could not
say whose it is. Output of a child process, or of another thread the unit starts, has to be read
by the unit and handed to `unit.log`.

`unit.ports(n)` asks Drover for `n` TCP ports on 127.0.0.1 and returns them, a list, once it has
answered: no other process under the same Warden is given them until the unit is done or, with
`keep=True`, until the process has ended. `NoPorts` is raised if there are not that many, or if
Drover is older than version 0.41 of the specification (spec/droverish.md section 4d).

serve() returns when Drover closes standard input, once the units then running have ended.
Standard input is taken away from the process while it serves: children inherit an empty one,
since the real one carries the protocol.

Standard input closes while units run only when Drover ends the process, which a process whose
job file gives it `leave` is given time for (spec/job-file.md section 6h). Each running unit's
`unit.leaving`, a threading.Event, is then set: a unit that watches it stops early, and serve()
returns once every unit has, so that what the program does after it runs in time.
"""

import itertools
import json
import os
import queue
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from .cpu import SUSPENDED, Meter, UnitGroup, home_group, resume, thread_clock

PREFIX = "@drover "
RESULTS = ("pass", "fail", "skip", "error")
_CHUNK = 200
REPORT = 1.0  # seconds between the reports of a running unit's CPU time


class Skip(Exception):
    """Raise inside a unit to report it skipped."""


class NoPorts(Exception):
    """`unit.ports` has none to give: its text says why."""


_Popen = subprocess.Popen
_current = threading.local()  # .unit: the unit the calling thread runs, with slots above 1


class _Counted(_Popen):
    """A child of one unit: started inside that unit's own job object, or its own cgroup inside
    WSL, so that its CPU time and that of everything it starts is the unit's (cpu.py)."""

    def __init__(self, *args, _unit=None, **kw):
        meter = _unit._job() if _unit is not None else None
        if meter is None:
            super().__init__(*args, **kw)
            return
        if isinstance(meter, UnitGroup):
            with meter.inside():
                super().__init__(*args, **kw)
            return
        kw["creationflags"] = kw.get("creationflags", 0) | SUSPENDED
        super().__init__(*args, **kw)
        try:
            meter.add(self)
        finally:
            resume(self)


class _Caught(_Counted):
    """Stands in for subprocess.Popen while serve(children=True) runs: a child started on a
    unit's thread is that unit's."""

    def __init__(self, *args, **kw):
        kw.setdefault("_unit", getattr(_current, "unit", None))
        super().__init__(*args, **kw)


class Unit:
    def popen(self, *args, **kw):
        """Start a child as subprocess.Popen does. With `slots` above 1, on Windows and in a
        process that Drover runs inside WSL as root, its CPU time and that of everything it
        starts is counted as this unit's and reported to Drover with it."""
        return _Counted(*args, _unit=self, **kw)

    def _job(self):
        """What this unit's children are started in, which has their CPU time: a job object, or
        a cgroup inside WSL. None where their time is not counted."""
        if self._count and self._meter is None:
            self._meter = Meter.new() or UnitGroup.new(self._home)
            if self._meter is None:
                self._count = False
        return self._meter

    def _children(self):
        now = self._meter.seconds() if self._meter is not None else None
        return now or 0.0

    def __init__(self, name, attempt, temp, results=None):
        self._count = False  # serve() sets it when it runs several units at once
        self._home = None  # the cgroup of the copy, inside WSL (serve())
        self._meter = None
        self.name = name
        self.attempt = attempt
        self.temp = temp
        self.results = results if isinstance(results, dict) else {}
        self.cases = []
        self.cpu = None
        # Set when standard input closes while the unit runs: Drover is ending the process.
        self.leaving = threading.Event()
        self._buf = None  # the unit's output, kept when the process runs several units at once
        self._emit = None
        self._told = None  # when progress was last sent
        self._ports = None  # the requests for ports of its process (`_Ports`)

    def ports(self, n, keep=False):
        """`n` TCP ports on 127.0.0.1, a list, that no other process under the same Warden is given
        until this unit is done or, with `keep`, until the process has ended. Waits for Drover's
        answer. Safe from any thread. Raises NoPorts if there are none to be had."""
        if self._ports is None:
            raise NoPorts("the unit does not run under Drover")
        return self._ports.ask(n, None if keep else self.name)

    def progress(self, done, of=None, text=None):
        """Say how far the unit is: `done` work items, out of `of` if the total is known.

        Call it as often as is handy: at most a few lines a second are sent, and always the first
        and the one where `done` reaches `of`."""
        now = time.monotonic()
        last = of is not None and done >= of
        if self._emit is None or (self._told is not None and not last and now - self._told < 0.25):
            return
        self._told = now
        msg = {"progress": self.name, "n": done}
        if of is not None:
            msg["of"] = of
        if text is not None:
            msg["text"] = str(text)
        self._emit(msg)

    def log(self, text):
        """Add to the unit's output. Safe from any thread."""
        text = str(text)
        if text and not text.endswith("\n"):
            text += "\n"
        if self._buf is not None:
            self._buf.append(text)
        else:
            sys.stdout.write(text)

    def case(self, name, result="pass", wall=None, msg=None, at=None, cpu=None):
        if result not in RESULTS:
            raise ValueError("case result must be one of %s" % ", ".join(RESULTS))
        c = {"name": str(name), "result": result}
        if wall is not None:
            c["wall"] = round(float(wall), 6)
        if cpu is not None:
            c["cpu"] = round(float(cpu), 6)
        if msg is not None:
            c["msg"] = str(msg)
        if at is not None:
            c["at"] = str(at)
        self.cases.append(c)


class _Tracker:
    """Stands in for sys.stdout, to know whether the last thing printed ended its line."""

    def __init__(self, inner):
        self._inner = inner
        self.midline = False

    def write(self, s):
        if s:
            self.midline = not s.endswith("\n")
        return self._inner.write(s)

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _Router:
    """Stands in for sys.stdout or sys.stderr: what a unit's thread writes goes to that unit."""

    def __init__(self, inner, local):
        self._inner = inner
        self._local = local

    def write(self, s):
        buf = getattr(self._local, "buf", None)
        if buf is None:
            return self._inner.write(s)
        buf.append(s)
        return len(s)

    def flush(self):
        if getattr(self._local, "buf", None) is None:
            self._inner.flush()

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _Emitter:
    def __init__(self, raw, tracker):
        self._raw = raw
        self._tracker = tracker
        self._lock = threading.Lock()
        self.apart = False  # after the list: an empty line before every protocol line

    def __call__(self, obj):
        line = PREFIX + json.dumps(obj, ensure_ascii=True, separators=(",", ":")) + "\n"
        with self._lock:
            # A child may have printed without ending its line, which this process cannot see, so
            # once units run every protocol line is sent with a line end before it. The receiver
            # drops the empty line that makes when there was nothing to end.
            head = b"\n" if self.apart else b""
            if self._tracker is not None:
                self._tracker.flush()
                if self._tracker.midline:
                    head = b"\n"
                    self._tracker.midline = False
            self._raw.write(head + line.encode("ascii"))
            self._raw.flush()


class _Ports:
    """The ports that units ask Drover for, and its answers, which the thread that reads standard
    input hands over: a unit that waits for one may be what the loop of serve() is in."""

    SINCE = (0, 41)  # the version of the specification whose Drover answers

    def __init__(self, emit):
        self._emit = emit
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._waiting = {}  # a request's id: where its answer is put
        self._closed = False

    def ask(self, n, unit):
        said = os.environ.get("DROVER_SPEC", "")
        parts = said.split(".")
        if not all(x.isdigit() for x in parts) or tuple(map(int, parts)) < self.SINCE:
            raise NoPorts(
                "ports are given from version 0.41 of the specification on, and this Drover %s"
                % ("writes %s" % said if said else "does not say its own")
            )
        answer = queue.Queue()
        with self._lock:
            ident = "p%d" % next(self._ids)
            if self._closed:
                answer.put(None)
            self._waiting[ident] = answer
        msg = {"ports": n, "id": ident}
        if unit is not None:
            msg["unit"] = unit
        self._emit(msg)
        got = answer.get()
        if got is None:
            raise NoPorts("Drover is ending the process")
        if not got.get("ports"):
            raise NoPorts(str(got.get("why") or "Drover gives none"))
        return got["ports"]

    def took(self, raw):
        """Whether a line of standard input is an answer, which is then handed over."""
        if b'"ports"' not in raw:
            return False
        line = raw.decode("utf-8", "replace")
        try:
            msg = json.loads(line[len(PREFIX) :]) if line.startswith(PREFIX) else None
        except ValueError:
            return False
        if not isinstance(msg, dict) or "ports" not in msg or "run" in msg:
            return False
        with self._lock:
            answer = self._waiting.pop(msg.get("id"), None)
        if answer is not None:
            answer.put(msg)
        return True

    def close(self):
        """Standard input has ended: nobody is answered any more."""
        with self._lock:
            self._closed = True
            left, self._waiting = list(self._waiting.values()), {}
        for answer in left:
            answer.put(None)


def take_stdin():
    """Keep the real standard input for ourselves and leave an empty one in its place. Returns its
    descriptor, which no child inherits."""
    private = os.dup(0)
    null = os.open(os.devnull, os.O_RDONLY)
    try:
        os.dup2(null, 0)
    finally:
        os.close(null)
    return private


# The version a program's list is written for: the lowest that has all it sends, so that an older
# Drover that can run it does (owner, 2026-12-29: "Name the lowest"). 0.4 has the lines that this
# module writes itself, as node/drover.mjs's; an attribute of a unit that came later says its own.
LEAST = "0.4"
SINCE = {"priority": "0.17", "backstop": "0.23"}


def written_for(units):
    """The lowest version of the specification that has what these units say."""
    said = [v for k, v in SINCE.items() if any(u.get(k) is not None for u in units)]
    return max([LEAST] + said, key=lambda v: [int(x) for x in v.split(".")])


def _normalise(units):
    out, seen = [], set()
    for u in units:
        u = {"name": u} if isinstance(u, str) else dict(u)
        name = u.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError("a unit needs a name: %r" % (u,))
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
            raise ValueError("a unit's name may not hold control characters: %r" % name)
        if name in seen:
            raise ValueError("unit listed twice: %s" % name)
        seen.add(name)
        out.append(u)
    return out, seen


def _place(tb):
    frames = traceback.extract_tb(tb)
    if not frames:
        return None
    here = os.path.dirname(os.path.abspath(__file__))
    for f in reversed(frames):
        if os.path.dirname(os.path.abspath(f.filename)) != here:
            return "%s:%d" % (os.path.basename(f.filename), f.lineno)
    f = frames[-1]
    return "%s:%d" % (os.path.basename(f.filename), f.lineno)


def _call(run, unit):
    """Run one unit; return (result, msg, at)."""
    try:
        r = run(unit.name, unit)
    except Skip as e:
        return "skip", str(e) or None, None
    except AssertionError as e:
        return "fail", str(e) or "assertion failed", _place(e.__traceback__)
    except SystemExit as e:
        return "error", "the unit called exit(%r)" % (e.code,), _place(e.__traceback__)
    except Exception as e:  # a unit's failure must not take the process down
        return "error", "%s: %s" % (type(e).__name__, e), _place(e.__traceback__)
    msg = None
    if isinstance(r, tuple) and len(r) == 2:
        r, msg = r
    if r is None or r is True:
        return "pass", msg, None
    if r is False:
        return "fail", msg, None
    if r in RESULTS:
        return r, msg, None
    return "error", "the unit returned %r, which is not a result" % (r,), None


def _done(unit, result, text, at):
    done = {"done": unit.name, "result": result}
    if text is not None:
        # An exception, a path or another object as the message: its text (SP-5).
        done["msg"] = text if isinstance(text, str) else str(text)
    if at is not None:
        done["at"] = at
    if unit.cpu is not None:
        done["cpu"] = round(float(unit.cpu), 6)
    if unit.cases:
        done["cases"] = unit.cases
    if unit._buf:
        done["out"] = "".join(unit._buf)
    return done


def serve(units, run, stdin=None, stdout=None, slots=1, children=False):
    """List `units`, then run each one Drover names until standard input closes. Returns 0.

    `slots` is how many units the process can run at once; above 1, each runs on its own thread
    and its output is sent with its result. `stdin` and `stdout` are binary streams and are for
    tests; left out, the process's own are used.

    `children`, with `slots` above 1, counts as a unit's CPU time that of every
    child started through the `subprocess` module on the unit's thread, as `unit.popen` does
    for one child, and where that does: `subprocess.Popen` is replaced while serve() runs. It
    does not see a child
    started any other way (`os.system`, `multiprocessing`), on another thread, or through a
    name bound before serve() began (`from subprocess import Popen`).
    """
    units, names = _normalise(units)
    if not isinstance(slots, int) or isinstance(slots, bool) or slots < 1:
        raise ValueError("slots must be a whole number, 1 or more")
    real = stdin is None and stdout is None
    tracker = None
    if real:
        # Ordinary output is UTF-8 too, whatever the console's code page: a unit that prints a
        # name the code page lacks must not fail for it.
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        tracker = _Tracker(sys.stdout)
        sys.stdout = tracker
        stdin = os.fdopen(take_stdin(), "rb")
        stdout = tracker.buffer
    emit = _Emitter(stdout, tracker)
    pool = local = None
    before = sys.stdout, sys.stderr
    if slots > 1:
        local = threading.local()
        sys.stdout = _Router(sys.stdout, local)
        sys.stderr = _Router(sys.stderr, local)
        pool = ThreadPoolExecutor(max_workers=slots, thread_name_prefix="unit")

    # With several units at once Drover cannot tell them apart by CPU time, so each running
    # unit's is sent to it about once a second, in a `progress` line (droverish.md section 4a).
    # It is the CPU time of the unit's thread, unless the unit keeps `unit.cpu` itself.
    active, act = {}, threading.Lock()
    # Looked up now, while the process is in it: it steps out for a moment as a unit starts a child.
    home = home_group() if slots > 1 else None
    over = threading.Event()

    def report():
        while not over.wait(REPORT):
            with act:
                for unit, used in active.items():
                    now = unit.cpu if unit.cpu is not None else used()
                    if now is not None:
                        try:
                            emit({"progress": unit.name, "cpu": round(float(now), 3)})
                        except (TypeError, ValueError):
                            pass

    def work(unit):
        local.buf = unit._buf = []
        clock = getattr(local, "clock", False)
        if clock is False:
            clock = local.clock = thread_clock()
        start = clock() if clock else None
        unit._count, unit._home = True, home

        def used():
            # The unit's thread, and the children it started through unit.popen or, with
            # `children`, through subprocess.
            mine = None if start is None else max(0.0, clock() - start)
            if mine is None and unit._meter is None:
                return None
            return (mine or 0.0) + unit._children()

        with act:
            active[unit] = used
        _current.unit = unit
        try:
            result, text, at = _call(run, unit)
        finally:
            _current.unit = None
            local.buf = None
            gone(unit)
            with act:
                # No report follows the unit's `done`.
                del active[unit]
            if unit.cpu is None:
                unit.cpu = used()
            if unit._meter is not None:
                unit._count = False
                unit._meter.close()  # ends nothing: a child left running lives on
                unit._meter = None
        finish(unit, result, text, at)

    def finish(unit, result, text, at):
        # Whatever goes wrong in building the line, the unit is reported: a unit with no `done`
        # looks like a hang.
        # The line is made into JSON inside `emit`, before anything is written: a value JSON
        # cannot carry fails there, and is caught (review of 0.17.2, SP-5).
        try:
            emit(_done(unit, result, text, at))
        except Exception as e:
            emit(
                {
                    "done": unit.name,
                    "result": "error",
                    "msg": "its result could not be reported: %s: %s" % (type(e).__name__, e),
                }
            )

    # Standard input is read on a thread of its own, so that its end is seen while a unit runs:
    # Drover closes it with units running only when it ends the process, and each running unit
    # is told (`unit.leaving`).
    lines = queue.Queue()
    running, leave, closed = set(), threading.Lock(), threading.Event()
    ports = _Ports(emit)

    def read():
        try:
            for raw in iter(stdin.readline, b""):
                if not ports.took(raw):
                    lines.put(raw)
        except (OSError, ValueError):
            pass
        finally:
            with leave:
                closed.set()
                for unit in running:
                    unit.leaving.set()
            ports.close()
            lines.put(None)

    def gone(unit):
        with leave:
            running.discard(unit)

    caught = pool is not None and children and (sys.platform == "win32" or home is not None)
    if pool is not None:
        threading.Thread(target=report, name="cpu-report", daemon=True).start()
    if caught:
        subprocess.Popen = _Caught
    try:
        for i in range(0, len(units), _CHUNK):
            chunk = {"units": units[i : i + _CHUNK]}
            if slots > 1 and i == 0:
                chunk["slots"] = slots
            emit(chunk)
        emit({"listed": True, "v": written_for(units)})
        emit.apart = True
        threading.Thread(target=read, name="drover-stdin", daemon=True).start()
        for raw in iter(lines.get, None):
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if not line.startswith(PREFIX):
                continue
            try:
                msg = json.loads(line[len(PREFIX) :])
            except ValueError:
                continue
            name = msg.get("run") if isinstance(msg, dict) else None
            if not isinstance(name, str):
                continue
            if name not in names:
                emit({"done": name, "result": "error", "msg": "not a unit of this process"})
                continue
            unit = Unit(name, msg.get("try", 1), msg.get("temp"), msg.get("results"))
            unit._emit = emit
            unit._ports = ports
            with leave:
                running.add(unit)
                if closed.is_set():
                    unit.leaving.set()
            if pool is not None:
                pool.submit(work, unit)
            else:
                try:
                    out = _call(run, unit)
                finally:
                    gone(unit)
                finish(unit, *out)
    finally:
        if pool is not None:
            pool.shutdown(wait=True)
            over.set()
            sys.stdout, sys.stderr = before
        if caught and subprocess.Popen is _Caught:
            subprocess.Popen = _Popen
        if real:
            sys.stdout = tracker._inner
    return 0
