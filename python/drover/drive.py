"""Drive one process over the pipe and check every line it prints (spec/droverish.md).

This is the checker's half of Drover: it starts the process, reads its list, names each unit in
turn and waits for it to be reported done. It asks no Warden, runs one unit at a time and measures
wall time only.

    report = drive(["python", "petest.py", "--drover"])
    report.ok          no protocol errors
    report.passed      no protocol errors and no unit failed
"""

import json
import os
import queue
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from .jobfile import UNIT
from .process import PREFIX, RESULTS

TICKS = 0.031  # two Windows clock ticks: the floor on a unit's size
_NUMBER = (int, float)
_ATTRS = {"runs": int, "cpu": _NUMBER, "wall": _NUMBER, "w": _NUMBER, "needs": list,
          "expect": _NUMBER, "after": list, "sensitive": bool, "fresh": bool, "exclusive": bool,
          "group": str, "measure": bool}


class Report:
    def __init__(self):
        self.errors = []      # the process broke the protocol
        self.warnings = []    # allowed, and probably not meant
        self.units = []       # the list, as printed
        self.results = []     # dicts: name, result, wall, msg, at, cases
        self.not_run = []     # names listed and not run, with the reason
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


def _kill(proc):
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        proc.kill()
    except OSError:
        pass


def _check_unit(rep, u):
    if not isinstance(u, dict) or not isinstance(u.get("name"), str) or not u["name"]:
        rep.errors.append("a list entry needs a `name`: %s" % json.dumps(u)[:120])
        return None
    name = u["name"]
    for k, v in u.items():
        if k not in UNIT:
            rep.warnings.append("unit %s: unknown attribute `%s` (ignored)" % (name, k))
        elif k in _ATTRS and (not isinstance(v, _ATTRS[k])
                              or (isinstance(v, bool) and _ATTRS[k] is not bool)):
            rep.errors.append("unit %s: `%s` has the wrong type" % (name, k))
    return name


def _check_done(rep, name, msg):
    result = msg.get("result")
    if result not in RESULTS:
        rep.errors.append("unit %s: `result` is %r; it must be one of %s"
                          % (name, result, ", ".join(RESULTS)))
        result = "error"
    if result in ("fail", "error") and not msg.get("msg"):
        rep.warnings.append("unit %s: reported %s with no `msg`" % (name, result))
    cases = msg.get("cases", [])
    if not isinstance(cases, list):
        rep.errors.append("unit %s: `cases` must be a list" % name)
        cases = []
    for c in cases:
        if not (isinstance(c, dict) and isinstance(c.get("name"), str)
                and c.get("result") in RESULTS and isinstance(c.get("wall"), _NUMBER)
                and not isinstance(c.get("wall"), bool)):
            rep.errors.append("unit %s: a case needs `name`, `result` and `wall`: %s"
                              % (name, json.dumps(c)[:120]))
            break
    return result, cases


def _ordered(units, order, seed):
    """The run order: as asked, but never before what a unit says it must follow."""
    names = [u["name"] for u in units]
    if order == "reverse":
        names.reverse()
    elif order == "shuffle":
        random.Random(seed).shuffle(names)
    after = {u["name"]: [a if isinstance(a, str) else a.get("name") for a in u.get("after", [])
                         if isinstance(a, (str, dict))] for u in units}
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


def drive(cmd, cwd=None, env=None, order="listed", seed=None, only=None, limit=None,
          list_only=False, list_wall=60.0, unit_wall=600.0, exit_wall=10.0, on_line=None,
          on_done=None):
    """Run `cmd` as a process that speaks Droverish, and return a Report.

    order      "listed", "reverse" or "shuffle": the order units are named in
    only       a function of a name, saying whether to run that unit
    limit      run at most this many units
    list_only  read the list and stop
    *_wall     seconds to wait for the list, for one unit, and for the exit
    on_line    called with (unit name or None, text) for every ordinary line of output
    on_done    called with each result as it arrives
    """
    rep = Report()
    rep.order = order
    if order == "shuffle":
        rep.seed = seed if seed is not None else random.randrange(1 << 30)
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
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
    current = [None]

    def next_message(deadline):
        """The next protocol object, or 'eof' or 'timeout'. Ordinary lines go to on_line."""
        while True:
            left = deadline - time.perf_counter()
            if left <= 0:
                return "timeout"
            try:
                raw = q.get(timeout=left)
            except queue.Empty:
                return "timeout"
            if raw is None:
                return "eof"
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith(PREFIX):
                try:
                    msg = json.loads(line[len(PREFIX):])
                except ValueError:
                    rep.errors.append("a protocol line is not JSON: %s" % line[:160])
                    continue
                if not isinstance(msg, dict):
                    rep.errors.append("a protocol line is not a JSON object: %s" % line[:160])
                    continue
                return msg
            if PREFIX in line:
                rep.errors.append("`%s` in the middle of a line, so the line is taken as "
                                  "output: something printed without ending its line first: %s"
                                  % (PREFIX.strip(), line[:160]))
            if on_line:
                on_line(current[0], line)

    try:
        # The list.
        deadline = time.perf_counter() + list_wall
        seen = set()
        while True:
            msg = next_message(deadline)
            if msg == "eof":
                proc.wait()
                rep.exit_code = proc.returncode
                rep.errors.append("the process exited (code %s) before `listed`" % proc.returncode)
                return rep
            if msg == "timeout":
                rep.errors.append("no `listed` within %g s of the start" % list_wall)
                return rep
            if "units" in msg:
                if not isinstance(msg["units"], list):
                    rep.errors.append("`units` must be a list")
                    continue
                for u in msg["units"]:
                    name = _check_unit(rep, u)
                    if name is None:
                        continue
                    if name in seen:
                        rep.errors.append("unit %s is listed twice" % name)
                        continue
                    seen.add(name)
                    rep.units.append(u)
                if "slots" in msg:
                    rep.warnings.append("`slots` is announced; this checker still runs one unit "
                                        "at a time")
            elif msg.get("listed") is True:
                break
            elif "done" in msg:
                rep.errors.append("`done` for %r before any unit was named" % (msg["done"],))
            elif "ready" not in msg:
                rep.warnings.append("unknown protocol line while listing (ignored): %s"
                                    % json.dumps(msg)[:120])
        if not rep.units:
            rep.warnings.append("the process listed no units")
        if list_only:
            return rep

        # The units.
        names = _ordered(rep.units, order, rep.seed)
        by_name = {u["name"]: u for u in rep.units}
        ran = 0
        for i, name in enumerate(names):
            u = by_name[name]
            if u.get("skip"):
                rep.not_run.append((name, "declared skip: %s" % u["skip"]))
                continue
            if only and not only(name):
                continue
            if limit is not None and ran >= limit:
                rep.not_run.append((name, "over --limit"))
                continue
            ran += 1
            temp = os.path.join(temp_root, "u%d" % i)
            os.mkdir(temp)
            current[0] = name
            line = PREFIX + json.dumps({"run": name, "try": 1, "temp": temp.replace("\\", "/")})
            t0 = time.perf_counter()
            try:
                proc.stdin.write(line.encode("utf-8") + b"\n")
                proc.stdin.flush()
            except OSError:
                proc.wait()
                rep.exit_code = proc.returncode
                rep.errors.append("the process was gone (code %s) when unit %s was named"
                                  % (proc.returncode, name))
                rep.not_run.extend((n, "the process was gone") for n in names[i:])
                return rep
            deadline = t0 + unit_wall
            while True:
                msg = next_message(deadline)
                if msg == "eof":
                    proc.wait()
                    rep.exit_code = proc.returncode
                    rep.errors.append("the process exited (code %s) during unit %s; Drover "
                                      "would report the unit as `error` and start a fresh copy"
                                      % (proc.returncode, name))
                    rep.not_run.extend((n, "the process exited") for n in names[i + 1:])
                    return rep
                if msg == "timeout":
                    rep.errors.append("unit %s: no `done` within %g s" % (name, unit_wall))
                    rep.not_run.extend((n, "an earlier unit hung") for n in names[i + 1:])
                    return rep
                if "done" in msg:
                    if msg["done"] != name:
                        rep.errors.append("`done` for %r while unit %s was running"
                                          % (msg["done"], name))
                        continue
                    break
                if "units" in msg or "listed" in msg:
                    rep.errors.append("a list line after `listed`")
                elif "ready" not in msg:
                    rep.warnings.append("unknown protocol line (ignored): %s"
                                        % json.dumps(msg)[:120])
            wall = time.perf_counter() - t0
            result, cases = _check_done(rep, name, msg)
            left = os.listdir(temp)
            if left:
                rep.warnings.append("unit %s left %d item(s) in its temporary directory: %s"
                                    % (name, len(left), ", ".join(sorted(left)[:5])))
            r = {"name": name, "result": result, "wall": wall, "msg": msg.get("msg"),
                 "at": msg.get("at"), "cases": cases}
            rep.results.append(r)
            current[0] = None
            if on_done:
                on_done(r)

        # The exit.
        proc.stdin.close()
        try:
            proc.wait(timeout=exit_wall)
        except subprocess.TimeoutExpired:
            rep.errors.append("the process did not exit within %g s of standard input closing"
                              % exit_wall)
            return rep
        rep.exit_code = proc.returncode
        if proc.returncode != 0:
            rep.warnings.append("the process exited with code %d after a clean close"
                                % proc.returncode)
        return rep
    finally:
        _kill(proc)
        for s in (proc.stdin, proc.stdout, proc.stderr):
            try:
                s.close()
            except OSError:
                pass
        shutil.rmtree(temp_root, ignore_errors=True)
