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

`unit` carries `name`, `attempt` (from 1), `temp` (the unit's temporary directory, or None), and
`case(...)` to report a test case inside the unit.

serve() returns when Drover closes standard input. Standard input is taken away from the process
while it serves: children inherit an empty one, since the real one carries the protocol.
"""

import json
import os
import sys
import traceback

PREFIX = "@drover "
RESULTS = ("pass", "fail", "skip", "error")
_CHUNK = 200


class Skip(Exception):
    """Raise inside a unit to report it skipped."""


class Unit:
    def __init__(self, name, attempt, temp):
        self.name = name
        self.attempt = attempt
        self.temp = temp
        self.cases = []

    def case(self, name, result="pass", wall=0.0, msg=None, at=None, cpu=None):
        if result not in RESULTS:
            raise ValueError("case result must be one of %s" % ", ".join(RESULTS))
        c = {"name": str(name), "result": result, "wall": round(float(wall), 6)}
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


class _Emitter:
    def __init__(self, raw, tracker):
        self._raw = raw
        self._tracker = tracker

    def __call__(self, obj):
        head = b""
        if self._tracker is not None:
            self._tracker.flush()
            if self._tracker.midline:
                head = b"\n"
                self._tracker.midline = False
        line = PREFIX + json.dumps(obj, ensure_ascii=True, separators=(",", ":")) + "\n"
        self._raw.write(head + line.encode("ascii"))
        self._raw.flush()


def _take_stdin():
    """Keep the real standard input for ourselves and leave an empty one in its place."""
    private = os.dup(0)
    null = os.open(os.devnull, os.O_RDONLY)
    try:
        os.dup2(null, 0)
    finally:
        os.close(null)
    return os.fdopen(private, "rb")


def _normalise(units):
    out, seen = [], set()
    for u in units:
        u = {"name": u} if isinstance(u, str) else dict(u)
        name = u.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError("a unit needs a name: %r" % (u,))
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


def serve(units, run, stdin=None, stdout=None):
    """List `units`, then run each one Drover names until standard input closes. Returns 0.

    `stdin` and `stdout` are binary streams and are for tests; left out, the process's own are used.
    """
    units, names = _normalise(units)
    real = stdin is None and stdout is None
    tracker = None
    if real:
        tracker = _Tracker(sys.stdout)
        sys.stdout = tracker
        stdin = _take_stdin()
        stdout = tracker.buffer
    emit = _Emitter(stdout, tracker)
    try:
        for i in range(0, len(units), _CHUNK):
            emit({"units": units[i:i + _CHUNK]})
        emit({"listed": True})
        for raw in iter(stdin.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if not line.startswith(PREFIX):
                continue
            try:
                msg = json.loads(line[len(PREFIX):])
            except ValueError:
                continue
            name = msg.get("run") if isinstance(msg, dict) else None
            if not isinstance(name, str):
                continue
            if name not in names:
                emit({"done": name, "result": "error", "msg": "not a unit of this process"})
                continue
            unit = Unit(name, msg.get("try", 1), msg.get("temp"))
            result, text, at = _call(run, unit)
            done = {"done": name, "result": result}
            if text is not None:
                done["msg"] = text
            if at is not None:
                done["at"] = at
            if unit.cases:
                done["cases"] = unit.cases
            emit(done)
    finally:
        if real:
            sys.stdout = tracker._inner
    return 0
