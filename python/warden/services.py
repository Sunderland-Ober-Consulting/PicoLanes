"""Services: long-lived processes that Warden starts for jobs (topics/services.md).

A service is a process a job relies on that must outlive any one of the job's own and may be
shared between jobs, such as a cache server. Warden starts it, since only a process started
outside every Drover's job object outlives the run that asked for it, and ends it.

- A job holds its services for its whole run (owner, 2026-12-03).
- One instance for each name in its scope. A declaration with the same name, scope and `version`
  is the same service; with no `version`, everything else is compared. A job that declares it
  differently waits until the running one is gone, and then gets its own.
- After its last job a service is kept for its `hold` seconds, then asked to stop, then ended.
- A service's standard input is a pipe that Warden keeps open for as long as it wants the
  service, and closes to ask it to leave (owner, 2026-12-06): a program that holds something
  while its input stays open, and lets go when it ends, is a service as it is. The `stop`
  command, if there is one, is run as well. Either way the service has STOP_WITHIN seconds.
- Every service is in a job object that closes with this process: none outlives its Warden.
  It is started suspended and put in the job before it runs, so what it starts is in it too.
- Another Warden may take the services of this one while they run (`give`, `take`, `let_go`;
  topics/replace-under-jobs.md section 5): it copies the handles of the job object, of the process
  and of its standard input, and then this one closes its own.

This module starts and ends processes and decides nothing about lanes.
"""

import itertools
import json
import os
import re
import subprocess
import threading
import time

from lanebase import command
from lanebase.win import (
    SUSPENDED,
    JobObject,
    close_handle,
    copy_handles,
    end_process,
    exit_code,
    pipe_there,
)
from lanebase.win import resume as _resume

READY_WITHIN = 30.0  # seconds a service has to be ready, unless its `ready` says `within`
OTHER_WAITS = 2.0  # seconds a differing request counts as still waiting; one is made at every look
STOP_WITHIN = 10.0  # seconds a service asked to stop has before its tree is ended
TAIL = 800  # bytes of a service's output quoted when it fails


def clean(decl):
    """A service's declaration as it came in a `hello`, checked: the declaration, or None."""
    if not isinstance(decl, dict):
        return None
    name, run = decl.get("name"), decl.get("run")
    if (
        not isinstance(name, str)
        or not name
        or not isinstance(run, list)
        or not run
        or not all(isinstance(a, str) for a in run)
    ):
        return None
    ready = decl.get("ready") if isinstance(decl.get("ready"), dict) else {}
    stop = decl.get("stop")
    hold = decl.get("hold")
    env = decl.get("env") if isinstance(decl.get("env"), dict) else {}
    # What Windows cannot start a process with is refused here, at the job's `hello`, and not
    # when the service is first started from the loop's tick (the review of 0.17.2, SE2, PL-7).
    texts = (
        list(run)
        + (list(stop) if isinstance(stop, list) else [])
        + list(env)
        + [v for v in env.values() if isinstance(v, str)]
        + ([decl["cwd"]] if isinstance(decl.get("cwd"), str) else [])
    )
    if any(isinstance(t, str) and "\0" in t for t in texts) or any(
        not k or "=" in k for k in env if isinstance(k, str)
    ):
        return None
    lanes = decl.get("lanes")
    return {
        # The lanes its own work takes while a unit uses it, and what the first such unit does
        # when they are not free (since version 0.10 of the text).
        "lanes": lanes
        if isinstance(lanes, int) and not isinstance(lanes, bool) and lanes > 0
        else 0,
        "busy": "start" if decl.get("busy") == "start" else "wait",
        "name": name,
        "run": list(run),
        "cwd": decl.get("cwd") if isinstance(decl.get("cwd"), str) else None,
        "env": {
            k: v for k, v in env.items() if isinstance(k, str) and (v is None or isinstance(v, str))
        },
        "scope": decl.get("scope") if decl.get("scope") in ("job", "project", "machine") else "job",
        "version": decl.get("version") if isinstance(decl.get("version"), str) else None,
        "ready": ready,
        "stop": list(stop)
        if isinstance(stop, list) and stop and all(isinstance(a, str) for a in stop)
        else None,
        "hold": float(hold)
        if isinstance(hold, (int, float)) and not isinstance(hold, bool) and hold >= 0
        else 0.0,
    }


def ident(decl):
    """What makes two declarations the same service: the `version` the job file gives it, or
    with none everything but the hold-on time (owner, 2026-12-03)."""
    if decl["version"] is not None:
        return "version " + decl["version"]
    return json.dumps(
        [decl[k] for k in ("run", "cwd", "env", "ready", "stop", "lanes", "busy")], sort_keys=True
    )


class Service:
    def __init__(self, key, decl, now):
        self.key, self.decl, self.ident = key, decl, ident(decl)
        self.name, self.hold = decl["name"], decl["hold"]
        self.state = "starting"  # starting, ready, stopping
        self.users = set()  # the ids of the jobs that hold it, or wait for it to be ready
        self.t_start, self.t_idle, self.t_stop = now, None, None
        self.t_other = None  # when a job last asked for this name declared differently
        self.proc = self.job = self.out = self.stopper = None
        self.log = None  # its output's file
        self.offset = 0  # where this start's output begins in it


class Handle:
    """A handle copied from another process, closed once, when it is let go of at the latest."""

    def __init__(self, value):
        self.value = value

    def close(self):
        value, self.value = self.value, None
        if value is not None:
            close_handle(value)

    __del__ = close


class Taken:
    """The process of a service that another Warden started: what this module uses of a `Popen`, by
    the handles of it and of its standard input."""

    def __init__(self, pid, process, stdin):
        self.pid, self.returncode = pid, None
        self._process, self.stdin = Handle(process), Handle(stdin)

    def poll(self):
        if self.returncode is None:
            self.returncode = exit_code(self._process.value)
        return self.returncode

    def wait(self, timeout):
        end = time.monotonic() + timeout
        while self.poll() is None:
            if time.monotonic() >= end:
                raise subprocess.TimeoutExpired("process %d" % self.pid, timeout)
            time.sleep(0.02)
        return self.returncode

    def kill(self):
        end_process(self._process.value, 1)

    def handles(self):
        return [self._process.value, self.stdin.value]


def _handles(proc):
    """The handles of a service's process and of the end of its standard input that is kept."""
    if isinstance(proc, Taken):
        return proc.handles()
    import msvcrt

    return [int(proc._handle), msvcrt.get_osfhandle(proc.stdin.fileno())]


class Services:
    def __init__(self, folder, say):
        self.folder, self.say = folder, say
        self.by_key = {}
        self.ending = []  # processes ended and not yet seen to have exited
        self.lookups = {}  # (key, ident) -> the thread that finds its programs (`_found`)

    # ------------------------------------------------------------------ what a job asks

    def want(self, key, decl, job, now):
        """A job needs this service to be welcomed. Returns ("ready", None), ("wait", why) or
        ("no", why)."""
        s = self.by_key.get(key)
        if s is None:
            if not self._found(key, decl):
                return "wait", "the interpreter that its `python` stands for is looked up"
            try:
                s = self._start(key, decl, now)
            except OSError as e:
                return "no", "service %s could not be started: %s" % (decl["name"], e.strerror or e)
        if s.ident != ident(decl):
            s.t_other = now  # a job waits for another declaration of this name
            return "wait", "it is running as another job declared it, and that one has to go first"
        if s.state == "stopping":
            return "wait", "it is being stopped, and is started again after that"
        s.users.add(job)
        s.t_idle = None
        return ("ready", None) if s.state == "ready" else ("wait", "it is starting")

    def want_all(self, wanted, job, now):
        """A job needs all of `wanted`, [(key, decl)], to be welcomed. All or none: while one
        of them runs as another job declared it, or is being stopped, the job is a user of
        none, and none is started for it. Two jobs that each took the one they found and
        waited for the other kept both from going idle, and waited for ever (the review of
        0.17.2, DI-14). Returns (how, name, why) of the first that is not ready, or
        ("ready", None, None)."""
        first = None
        for key, decl in wanted:
            s = self.by_key.get(key)
            if s is None:
                continue
            if s.ident != ident(decl):
                s.t_other = now  # a job waits for another declaration of this name
                why = "it is running as another job declared it, and that one has to go first"
            elif s.state == "stopping":
                why = "it is being stopped, and is started again after that"
            else:
                continue
            first = first or ("wait", decl["name"], why)
        if first:
            return first
        for key, decl in wanted:
            how, why = self.want(key, decl, job, now)
            if how != "ready" and (first is None or how == "no"):
                first = (how, decl["name"], why)
            if how == "no":
                break
        return first or ("ready", None, None)

    def differs(self, key, decl):
        """How a job's declaration differs from the one the running service was started with:
        None if it does not, else {"name", "differs": [fields], "env": the env it started
        with}. Two declarations with one `version` are the same service whatever else they
        say (owner, 2026-12-03); the job is told of the difference (owner, 2026-12-04)."""
        s = self.by_key.get(key)
        if s is None:
            return None
        fields = [
            k
            for k in ("run", "cwd", "env", "ready", "stop", "lanes", "busy")
            if s.decl[k] != decl[k]
        ]
        if not fields:
            return None
        return {"name": s.name, "differs": fields, "env": dict(s.decl["env"])}

    def leave(self, job, now):
        for s in self.by_key.values():
            s.users.discard(job)

    # ------------------------------------------------------------------ starting and ending

    def _found(self, key, decl):
        """Whether the service's commands can be started with no wait. The Python install manager's
        alias is asked once for the interpreter it starts, up to 60 s, and on Warden's loop that
        held every grant and message (the review of 0.29.0, WK-5): a thread asks it, and the job
        waits meanwhile. Once the thread is over the service is started, whatever it found."""
        this = (key, ident(decl))
        thread = self.lookups.get(this)
        if thread is None:
            env = command.with_env(os.environ, decl["env"])
            cmds = [c for c in (decl["run"], decl["stop"]) if c]
            if not any(command.asks(c, decl["cwd"], env) for c in cmds):
                return True

            def look():
                for cmd in cmds:
                    try:
                        command.args(cmd, decl["cwd"], env)
                    except OSError:
                        pass  # it is said when the command is started

            thread = threading.Thread(target=look, name="find-python", daemon=True)
            self.lookups[this] = thread
            thread.start()
        if thread.is_alive():
            return False
        del self.lookups[this]
        return True

    def _start(self, key, decl, now):
        s = Service(key, decl, now)
        os.makedirs(self.folder, exist_ok=True)
        # Its own file: two instances of one name, in two jobs' scopes, shared one, and one
        # was taken as ready by the other's line (the review of 0.17.2, SE5). The usual one
        # is `<name>.log`; one started beside it the first of `<name>.2.log`, ... that is free.
        base = re.sub(r"[^A-Za-z0-9._-]", "_", s.name)
        taken = {o.log for o in self.by_key.values()}
        s.log = next(
            path
            for path in (
                os.path.join(self.folder, base + (".log" if n == 1 else ".%d.log" % n))
                for n in itertools.count(1)
            )
            if path not in taken
        )
        s.out = open(s.log, "ab")
        s.out.write(
            (
                "\n=== %s  %s is started for %s: %s\n"
                % (
                    time.strftime("%Y-%m-%d %H:%M:%S"),
                    s.name,
                    key,
                    subprocess.list2cmdline(decl["run"]),
                )
            ).encode("utf-8")
        )
        s.out.flush()
        s.offset = s.out.tell()
        # Started suspended, put in its job, and only then let run: so everything it starts
        # is in the job from its first instant, and ends with it and with Warden. A launcher
        # may make its real program at once, and one put in the job a moment after its
        # start had that program outside. The Python install manager's alias by its path is
        # started as its interpreter (`command.args`); what leaves the job through its launcher
        # all the same is put back (`keep`, lanebase/launchers.py).
        try:
            s.proc = self._popen(s, decl["run"], True, suspended=True)
        except BaseException:
            s.out.close()
            raise
        # One that ends every process in it when its last handle closes, so with Warden.
        s.job = JobObject.new(kill_on_close=True, keep=True)
        try:
            self._contain(s, s.proc, "it")
        finally:
            _resume(s.proc)
        self.by_key[key] = s
        self.say("warden: service %s is started as process %d (%s)" % (s.name, s.proc.pid, key))
        return s

    def _contain(self, s, proc, what):
        """Put `proc`, started suspended, in the service's job object; say so if it cannot be.
        Then what it starts is not ended with the service or with Warden (the review of 0.17.2,
        FA-8). With no job object at all, where Windows gave none, nothing is said."""
        if s.job is None or s.job.add(proc):
            return
        self.say(
            "warden: service %s: %s could not be put in its job object; what %s starts "
            "may outlive it" % (s.name, what, what)
        )
        if proc is s.proc:
            s.job.close()  # an empty job: ending it would end nothing
            s.job = None

    def _popen(self, s, cmd, held=False, suspended=False):
        """Start the service's own command (`held`: its standard input is a pipe that stays
        open until `_let_go`; `suspended`: it does not run until `_resume`), or its stop
        command, which has no input. It is found and started as a process of a job is, by
        `lanebase.command`: a batch file through cmd.exe with Drover's quoting (the review of
        0.17.2, FA-8). An argument a batch file cannot be given raises OSError."""
        # As Windows matches a name: `Path` is `PATH` (spec/job-file.md section 7).
        env = command.with_env(os.environ, s.decl["env"])
        return subprocess.Popen(
            command.args(cmd, s.decl["cwd"], env),
            cwd=s.decl["cwd"],
            env=env,
            stdin=subprocess.PIPE if held else subprocess.DEVNULL,
            stdout=s.out,
            stderr=subprocess.STDOUT,
            # no window; own group; and suspended if asked
            creationflags=0x08000000 | 0x00000200 | (SUSPENDED if suspended else 0),
        )

    def _let_go(self, s):
        """Close the service's standard input: the word to leave, for one that reads it."""
        if s.proc is not None and s.proc.stdin is not None:
            try:
                s.proc.stdin.close()
            except OSError:
                pass

    def _output(self, s):
        try:
            with open(s.log, "rb") as f:
                f.seek(s.offset)
                return f.read().decode("utf-8", "replace")
        except OSError:
            return ""

    def _ready(self, s, now):
        ready = s.decl["ready"]
        if isinstance(ready.get("pipe"), str):
            return pipe_there(ready["pipe"])
        if isinstance(ready.get("line"), str):
            return ready["line"] in self._output(s)
        secs = ready.get("seconds", 0)
        return now - s.t_start >= (secs if isinstance(secs, (int, float)) else 0)

    def _gone(self, s):
        """End what is left of a service's tree and forget it. Nothing is waited for here,
        on Warden's loop: what is ended is looked at again by `tick` until it has exited
        (the review of 0.17.2, SE6: a stop command that lingered held every grant 5 s)."""
        self._let_go(s)
        if s.job:
            s.job.end()
            s.job.close()
            s.job = None
        for p in (s.proc, s.stopper):
            if p is not None and p.poll() is None:
                try:
                    p.kill()  # with no job object; or a stop command outside it
                except OSError:
                    pass
                self.ending.append(p)
        s.stopper = None
        if s.out:
            s.out.close()
            s.out = None
        if self.by_key.get(s.key) is s:
            del self.by_key[s.key]

    def _stop(self, s, now):
        """Ask a service to leave: its standard input is closed, and its stop command is run
        if it has one. `tick` ends its tree when it has gone, or after STOP_WITHIN seconds."""
        s.state, s.t_stop = "stopping", now
        if s.proc.poll() is not None:
            self._gone(s)
            self.say("warden: service %s is ended" % s.name)
            return
        self._let_go(s)
        if s.decl["stop"]:
            # In the service's job object, as the service is: it ends with the service's tree
            # and with Warden, and nobody waits for it (the review of 0.17.2, SE6, PL-9).
            try:
                s.stopper = self._popen(s, s.decl["stop"], suspended=True)
            except OSError as e:
                self.say(
                    "warden: the stop command of service %s could not be started (%s)"
                    % (s.name, e.strerror or e)
                )
            else:
                try:
                    self._contain(s, s.stopper, "its stop command")
                finally:
                    _resume(s.stopper)
        self.say("warden: service %s is asked to stop" % s.name)

    def tick(self, now):
        """Look at every service. Returns what the jobs are to be told: ("failed", name, why,
        jobs) for one that did not start, ("died", name, why, jobs) for one that ended while
        jobs held it."""
        self.ending = [p for p in self.ending if p.poll() is None]
        events = []
        for s in list(self.by_key.values()):
            code = s.proc.poll()
            if s.state == "starting":
                within = s.decl["ready"].get("within")
                within = within if isinstance(within, (int, float)) and within > 0 else READY_WITHIN
                why = None
                if code is not None:
                    why = "it exited with code %d before it was ready" % code
                elif self._ready(s, now):
                    s.state = "ready"
                    self.say("warden: service %s is ready after %.1f s" % (s.name, now - s.t_start))
                elif now - s.t_start > within:
                    why = "it was not ready within %g s" % within
                if why:
                    tail = self._output(s)[-TAIL:].strip()
                    users = sorted(s.users)
                    self._gone(s)
                    why = "service %s did not start: %s%s" % (
                        s.name,
                        why,
                        ". Its last output:\n" + tail if tail else ", and it printed nothing",
                    )
                    self.say("warden: " + why)
                    events.append(("failed", s.name, why, users))
            elif s.state == "ready":
                if code is not None:
                    users = sorted(s.users)
                    self._gone(s)
                    why = "service %s ended by itself with code %d" % (s.name, code)
                    self.say(
                        "warden: %s; %d job(s) held it. It is started again for the next "
                        "job that asks" % (why, len(users))
                    )
                    events.append(("died", s.name, why, users))
                elif s.users:
                    s.t_idle = None
                elif s.t_idle is None:
                    s.t_idle = now
                elif now - s.t_idle >= s.hold:
                    self._stop(s, now)
                elif s.t_other is not None and now - s.t_other < OTHER_WAITS:
                    # Nobody uses it and a job waits for another declaration of its name: the
                    # hold-on time is cut short (owner, 2026-12-04). A waiting job asks again
                    # at every look, so a recent request means it is still there.
                    self.say(
                        "warden: service %s is idle and a job waits for another "
                        "declaration of it; its hold-on time is cut short" % s.name
                    )
                    self._stop(s, now)
            elif code is not None or now - s.t_stop > STOP_WITHIN:
                self._gone(s)
                self.say(
                    "warden: service %s %s"
                    % (
                        s.name,
                        "has stopped"
                        if code is not None
                        else "did not stop within %g s and is ended" % STOP_WITHIN,
                    )
                )
        return events

    # ------------------------------------------------------------------ another Warden

    def pids(self):
        """{pid: name} of the services that run."""
        return {s.proc.pid: s.name for s in self.by_key.values() if s.proc is not None}

    def unsettled(self):
        """The names of the services that start or stop: while there is one, none is given."""
        return sorted(s.name for s in self.by_key.values() if s.state != "ready")

    def give(self, now):
        """What another Warden needs to `take` every service, as plain data. Nothing changes here:
        they are still this one's until `let_go`, and it must not look at them meanwhile (`tick`),
        or one whose hold-on time ends would be stopped under the other."""
        out = []
        for s in self.by_key.values():
            process, stdin = _handles(s.proc)
            out.append(
                {
                    "key": s.key,
                    "decl": s.decl,
                    "users": sorted(s.users),
                    "pid": s.proc.pid,
                    "log": s.log,
                    "offset": s.offset,
                    "for": now - s.t_start,
                    "idle": None if s.t_idle is None else now - s.t_idle,
                    "process": process,
                    "stdin": stdin,
                    "job": s.job.handle if s.job else None,
                }
            )
        return out

    def take(self, given, pid, now):
        """Take the services that the Warden with process `pid` gives: all of them, or none, and
        then why not. They are both Wardens' until that one lets go of them, or this one closes its
        handles; if either goes meanwhile, the other has them."""
        got = []
        try:
            for g in given:
                wanted = [g["process"], g["stdin"]] + ([g["job"]] if g["job"] is not None else [])
                mine = copy_handles(pid, wanted)
                s = Service(g["key"], g["decl"], now - g["for"])
                s.proc = Taken(g["pid"], mine[0], mine[1])
                s.job = JobObject.given(mine[2], keep=True) if len(mine) > 2 else None
                got.append(s)
                s.state, s.users = "ready", set(g["users"])
                s.t_idle = None if g["idle"] is None else now - g["idle"]
                s.log, s.offset = g["log"], g["offset"]
                s.out = open(s.log, "ab")  # for what its stop command prints
        except OSError as e:
            for s in got:
                self._let_go_of(s)
            return "service %s cannot be taken over: %s" % (g["decl"]["name"], e.strerror or e)
        for s in got:
            self.by_key[s.key] = s
            self._found(s.key, s.decl)  # its stop command's, before it is needed
            self.say("warden: service %s, process %d, is taken over" % (s.name, s.proc.pid))
        return None

    def let_go(self):
        """Another Warden has taken every service: they are no longer this one's, and go on."""
        for s in self.by_key.values():
            self._let_go_of(s)
        self.by_key = {}

    def _let_go_of(self, s):
        """Close this Warden's handles of a service that another one has: it ends nothing."""
        if s.job:
            s.job.close()
        s.proc.stdin.close()
        if s.out:
            s.out.close()
        if isinstance(s.proc, subprocess.Popen):
            s.proc.returncode = 0  # no child of this one's now, for Popen to warn of

    def close(self):
        """End every service: Warden is going."""
        for s in list(self.by_key.values()):
            self._gone(s)
        for p in self.ending:
            try:
                p.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.ending = []

    def state(self, now):
        out = []
        for s in self.by_key.values():
            ends_in = None
            if s.state == "ready" and not s.users and s.t_idle is not None:
                ends_in = round(max(0.0, s.hold - (now - s.t_idle)), 1)
            out.append(
                {
                    "name": s.name,
                    "key": s.key,
                    "state": s.state,
                    "pid": s.proc.pid,
                    "version": s.decl["version"],
                    "users": sorted(s.users),
                    "lanes": s.decl["lanes"],
                    "busy": s.decl["busy"],
                    "ends_in": ends_in,
                    "log": s.log,
                    "for": round(now - s.t_start, 1),
                }
            )
        return out
