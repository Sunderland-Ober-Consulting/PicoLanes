"""Starting a copy of a process, and the one object that supervises it.

`Launcher` makes what a copy is started with (its environment, its command, the hand-over into
WSL) and starts it: suspended, in a job object of its own, then resumed, so that what it starts
is counted from the first. `Copy` is the copy from then on: its process, its job object, the
threads that read its output and wait for its exit, its log; and the one way each thing is done
to it: `end`, `shut`, `write`, `raise_to`. The runner keeps the job's state and reads what the
threads post to its queue: `("out" | "err", copy, line)`, `("eof" | "eof-err", copy, None)` and
`("exit", copy, code)`.
"""

import functools
import itertools
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

from lanebase.win import ReadPipe

from . import SPEC, cpu, launch, wslcpu
from .clock import Clock
from .drive import _kill, in_session, own_session
from .jobfile import to_wsl
from .process import PREFIX

BELOW_NORMAL = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
NORMAL = getattr(subprocess, "NORMAL_PRIORITY_CLASS", 0)
ABOVE_NORMAL = getattr(subprocess, "ABOVE_NORMAL_PRIORITY_CLASS", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
WINDOWS = sys.platform == "win32"
QUEUED = 20000  # lines that may wait to be read: above them the processes' readers wait
MSPDBSRV = "_MSPDBSRV_ENDPOINT_"  # names the mspdbsrv.exe that MSVC's tools connect to
# A WSL process: make its temporary directory on the Linux side, run it, remove the directory.
# Before that it enters a cgroup of its own, which all it starts is then in (topics/wsl-timing.md):
# $0 is the directory, $1 the group, $2 its weight; the rest is `NAME=value ... command`, handed
# to env as it is. With no group to be had it runs all the same, and says why on standard error.
CGROUPS = "/sys/fs/cgroup"
NO_GROUP = "drover: no cgroup for this process inside WSL: "
WSL_SHELL = (
    'g="$1"; w="$2"; shift 2; no=; '
    'if [ "$(id -u)" != 0 ]; then no="its user is not root"; '
    "elif ! grep -qw cpu %(all)s/cgroup.subtree_control 2>/dev/null; "
    'then no="there is no cpu controller of cgroup version 2"; '
    'elif ! { mkdir "$g" && echo "$w" > "$g/cpu.weight" && echo $$ > "$g/cgroup.procs"; } '
    '2>/dev/null; then rmdir "$g" 2>/dev/null; no="it could not be made"; fi; '
    '[ -z "$no" ] || echo "%(no)s$no" >&2; '
    # /tmp/drover is every user's, as /tmp is: made by a job of root's, it let no other user in.
    'mkdir -p "$0" && { chmod 1777 "${0%%/*/*}" 2>/dev/null; env "$@"; }; '
    'rc=$?; rm -rf "$0"; exit $rc'
) % {"all": CGROUPS, "no": NO_GROUP}
# A unit's directory, and the weight its copy's group has from now on, if it has one.
WSL_MAKE = 'mkdir -p "$0"; rc=$?; [ ! -d "$1" ] || echo "$2" > "$1/cpu.weight"; exit $rc'
# End every process in each group named, and remove the group with those made inside it. A
# process that has been ended leaves its group a moment later.
WSL_END = (
    'for g in "$@"; do [ -d "$g" ] || continue; echo 1 > "$g/cgroup.kill"; i=0; '
    'while [ -d "$g" ] && [ $i -lt 100 ]; do find "$g" -depth -type d -exec rmdir {} + ; '
    'i=$((i+1)); [ ! -d "$g" ] || sleep 0.02; done; done'
)
# At the job's end: its groups, $1 being what their names begin with, and its directory, $0.
WSL_CLEAR = 'd="$0"; set -- "$1"*; ' + WSL_END + '; rm -rf "$d"'
# The weights of a copy's group (the owner, 2026-12-20: "By lanes"): 10000 is the most there is.
TIMING_WEIGHT = 10000
LANE_WEIGHT = 100


def weight(units):
    """The weight of a copy's cgroup while it runs `units`: a backstop's lanes do no work."""
    if any(u.timing for u in units):
        return TIMING_WEIGHT
    lanes = sum(u.w - u.backstop for u in units)
    return min(TIMING_WEIGHT, LANE_WEIGHT * max(1, lanes))


class Copy:
    """One copy of a process, from its start to its end."""

    def __init__(self, proc, index, now=None):
        self.proc, self.index = proc, index
        self.now = now or Clock().now  # the runner's clock: when its readers began to wait
        self.port = None  # its own port, if its process asks for one
        self.lease = self.desktop = None  # its own desktop, and the lease of it (desktops.py)
        self.popen = self.log = self.temp = None
        self.meter = None  # of the CPU time of its whole tree (cpu.py; wslcpu.py inside WSL)
        self.v = None  # the version it said in `listed`
        self.can = set()  # keys of the units it listed
        self.listed = False
        self.unlisted = False  # it ended with no list, and that was taken in (`_no_list`)
        self.fresh = False  # started with no other copy of its process there
        self.slots = 1
        self.flying = {}  # key -> Unit
        self.closed = self.gone = False
        self.t0 = self.closed_at = None
        # Its end is known from its handle and its output both (review of 0.17.2, RU6): `code`
        # once it has exited, `eof` once its standard output has ended, and `over` once both
        # are taken in (the runner's `_on_eof`).
        self.code = self.exited_at = self.eof_at = None
        self.eof = self.over = self.pressed = False
        self.reading = None  # since when its output's reader waits on the pipe
        # Its standard error the same: `err_eof` once it has ended, `err_reading` since when its
        # reader waits on the pipe, and `err_done` once that reader has posted all it read.
        self.err_eof = self.err_done = False
        self.err_reading = None
        # Lines of standard error put in the queue by its reader, and taken from it by the
        # runner (`_on_line`): a line posted is not yet handled.
        self.err_posted = self.err_handled = 0
        self.err = None  # the pipe of its standard error (lanebase's ReadPipe)
        # A `done` read while what the copy wrote to standard error before it may still be in
        # the pipe, and every line after it: ("out", line) or ("eof", None), handled once
        # standard error is read (`err_drained`; the review of 0.17.2, RU9).
        self.held = None
        self.held_at = None
        self.held_cpu = False  # it waits for a reading inside WSL instead
        self.release_asked = False  # the runner has posted itself a "release" for them
        self.ended = False  # Drover ended it (`end`)
        # Drover asked it to leave (its process's `leave`, job-file.md section 6h): its standard
        # input is closed, and its tree is ended at `leaving` unless it has exited. What its units
        # held stays held until it is over: `kept` gives it back, and `kept_w` lanes are counted.
        self.leaving = None
        self.kept = []
        self.kept_w = 0
        # The temporary folders of units cut short here, (folder, its one inside WSL or None):
        # they go once it is over, since until then a unit may be at work in its own.
        self.temps = []
        self.blank = False  # an empty line was read and not yet written to the log
        self.raised = False  # it runs above normal priority, for a unit that does
        self.group = None  # its cgroup inside WSL, until it says that it could have none
        self.no_group = None  # why it has none

    def end(self):
        """End the copy's whole tree. Its job object first, where it has one: that ends every
        process in it at once, while `taskkill` takes a quarter of a second to start on a busy
        machine, in which a tree that passed a CPU limit goes on using CPU time. `taskkill`,
        which holds the loop, is only for a copy with no job object, or one that could not be
        ended: after it, it would reach nothing more, since with its parent gone it finds no child
        (the review of 0.21.2, DR-6). The process may be seen to run for a moment after this; its
        exit comes from the thread that waits for it (`watch`)."""
        self.ended = True  # its exit code is Drover's doing, and says nothing of it
        if self.meter is not None and self.meter.end():
            return
        _kill(self.popen)

    def shut(self):
        """Close the copy's standard input, which nothing else closes. Its output pipes are
        closed by the threads that read them."""
        stdin = self.popen.stdin
        if stdin is not None and not stdin.closed:
            try:
                stdin.close()
            except OSError:  # what was written and not read is lost with the process
                pass

    def write(self, msg):
        """Send the process one line of Droverish. False if it has closed its standard input."""
        try:
            self.popen.stdin.write((PREFIX + json.dumps(msg) + "\n").encode("utf-8"))
            self.popen.stdin.flush()
        except (OSError, ValueError):
            return False
        return True

    def poll(self):
        """Its exit code, or None while it runs."""
        return self.popen.poll()

    def wait(self, timeout):
        """Wait up to `timeout` seconds for it to exit. Its exit code, or None."""
        try:
            return self.popen.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None

    def raise_to(self, timing):
        """Give the copy's whole tree the priority of a `timing` unit, or take it back. On Windows
        only: on Linux a copy is lowered, once, and never raised (`lower`)."""
        if timing == self.raised or self.gone or self.meter is None or not WINDOWS:
            return
        self.raised = timing
        if timing:
            self.meter.priority(ABOVE_NORMAL)
        else:
            self.meter.priority(NORMAL if self.proc.spec.sensitive else BELOW_NORMAL, False)

    def lower(self):
        """Off Windows: let the copy's whole tree run below normal from now on, once none of its
        process's units left is of priority `timing` (the owner, 2026-12-26)."""
        if self.meter is not None and hasattr(self.meter, "lower"):
            from lanebase.posix import LOW

            self.meter.lower(LOW)

    def err_drained(self):
        """Whether everything the process wrote to standard error so far has been posted.

        Its reader has posted all it read once it waits in a read that has taken nothing, on an
        empty pipe (`ReadPipe.idle`); and the runner has handled all that was posted, which
        may stand in the queue behind the `done`. Something written after a `done` was read
        is not waited for: it was written after the `done`."""
        if not (self.err_done or self.err.idle()):
            return False
        return self.err_handled == self.err_posted  # read after: the reader has posted all

    def cpu_read(self, now):
        """Whether the reading inside WSL that its `done` waits for has come, or is given up."""
        return self.meter is None or not self.meter.asked or now >= (self.meter.until or now)

    def reads_until(self):
        """When a last reading inside WSL is given up, or None while none is waited for."""
        return getattr(self.meter, "until", None)

    def watch(self, q):
        """Start the threads that read its output and wait for its exit, posting to `q`."""

        def wait_room():
            # A process that prints faster than the loop reads waits, with its pipe full, and
            # not the loop's memory.
            while q.qsize() > QUEUED:
                time.sleep(0.01)

        def read_err(pipe):
            # Read as it comes and cut into lines here, so that a reader that waits on the
            # pipe has nothing of it unposted (`err_drained`).
            rest = b""
            try:
                while True:
                    self.err_reading = self.now()
                    chunk = pipe.read(65536)
                    self.err_reading = None
                    if not chunk:
                        break
                    lines = (rest + chunk).split(b"\n")
                    rest = lines.pop()
                    for line in lines:
                        wait_room()
                        self.err_posted += 1
                        q.put(("err", self, line + b"\n"))
                if rest:
                    self.err_posted += 1
                    q.put(("err", self, rest))
            finally:
                self.err_done = True
                pipe.close()
                q.put(("eof-err", self, None))

        def read(stream, kind):
            # The thread that reads a pipe closes it: a close from another thread would wait
            # for a read that a process left behind keeps open.
            try:
                while True:
                    if kind == "out":
                        # Since when this thread waits on the pipe: a wait that lasts past the
                        # process's exit is something it started holding the pipe, and not a
                        # loop that is behind (the runner's `_overdue`).
                        self.reading = self.now()
                    raw = stream.readline()
                    if kind == "out":
                        self.reading = None
                    if not raw:
                        break
                    wait_room()
                    q.put((kind, self, raw))
            finally:
                try:
                    stream.close()
                except OSError:
                    pass
                if kind == "out":
                    q.put(("eof", self, None))

        def wait():
            # Its end, from its handle: something it started may keep its output open. On Linux
            # its meter reads it once more as it ends, before it is collected (`ProcMeter.last`).
            last = getattr(self.meter, "last", None)
            if last is not None:
                last()
            q.put(("exit", self, self.popen.wait()))

        threading.Thread(target=read, args=(self.popen.stdout, "out"), daemon=True).start()
        threading.Thread(target=read_err, args=(self.err,), daemon=True).start()
        threading.Thread(target=wait, daemon=True).start()


class Launcher:
    """Starts the copies of a job's processes, and the short commands it runs inside WSL."""

    def __init__(self, job, q, clock=None):
        self.job, self.q = job, q
        self.time = clock or Clock()  # the runner's (drover/clock.py)
        self.jobdir = job.jobdir
        self.logdir = None  # set before the first start
        self._logs = {"lanes.log": None}  # a log's name in small letters -> its process's name
        # Temporary directories of WSL processes and units are on the Linux side (job-file.md
        # 2b): drvfs under /mnt has no case, no modes and no FIFOs, and is slow.
        self.wsl_root = "/tmp/drover/" + os.path.basename(job.jobdir)
        self.wsl_used = False
        # The short WSL commands not yet seen to end: a Popen dropped while its process runs
        # is a ResourceWarning.
        self._wsl_left, self._wsl_lock = [], threading.Lock()
        self._making = []  # the threads of `wsl_make`
        self.reader = None  # of the CPU time of its copies inside WSL (wslcpu.py)
        # The cgroups of the job's copies lie beside each other at the top: below one for the
        # job, the job's own weight would bound theirs.
        self.wsl_groups = "%s/drover.%s." % (CGROUPS, os.path.basename(job.jobdir))
        self._groups = 0  # how many were named

    def env(self, spec, temp, n=None, js=None, port=None, lease=None):
        under, over = js.environment() if js is not None else ({}, {})
        env = launch.with_env(dict(os.environ), under)
        for src in (spec.job_env, spec.environment(n, port, lease)):
            env = launch.with_env(env, src)  # `Path` is `PATH` (spec/job-file.md section 7)
        # TMPDIR too: Python prefers it to TEMP, and some shells set it.
        for k in ("TEMP", "TMP", "TMPDIR"):
            env[k] = temp
        env["DROVER_SPEC"] = SPEC
        # The log folder, where a failed try's files are kept (topics/artefacts.md).
        if self.logdir:
            env["DROVER_LOGS"] = os.path.abspath(self.logdir)
        # An mspdbsrv.exe of the job's own (topics/mspdbsrv.md): MSVC's `cl /FS` shares one
        # server for each endpoint, and a shared one would end with the first job that started
        # it. The value is the job's folder by its name: a path, with its backslashes, fails.
        # What the job file says of the variable stands, a null too.
        if (
            os.name == "nt"
            and spec.host != "wsl"
            and not any(k.upper() == MSPDBSRV for src in (spec.job_env, spec.raw_env) for k in src)
        ):
            env[MSPDBSRV] = os.path.basename(self.jobdir)
        env.update(width_env(spec, n))
        if port is not None:
            env["DROVER_PORT"] = str(port)  # its own port (job-file.md section 6g)
        if lease is not None:
            env["DROVER_DESKTOP"] = lease["desktop"]  # section 6i
            env["DROVER_SLOT"] = str(lease["slot"])
        env = launch.with_env(env, over)
        if spec.host != "wsl":
            env = launch.python_first(env)  # a batch file's `python` stays in the job (RU5)
        return env

    def command(self, spec, env, n=None, port=None, group="", weight=LANE_WEIGHT, lease=None):
        """The command, its folder and its environment, as Popen is to be given them. `group` and
        `weight`: the cgroup a WSL process is to make and enter."""
        cmd = spec.command(n, port, lease)
        if spec.host != "wsl":
            return cmd, spec.cwd, env
        # Inside WSL the environment is handed over on the command line, by `env`.
        pairs = {}
        for src in (spec.job_env, spec.environment(n)):
            pairs.update({k: v for k, v in src.items() if v is not None})
        pairs["DROVER_SPEC"] = SPEC
        if self.logdir:
            pairs["DROVER_LOGS"] = to_wsl(os.path.abspath(self.logdir))
        pairs.update(width_env(spec, n))
        temp = "%s/%s" % (self.wsl_root, os.path.basename(env["TEMP"]))
        for k in ("TEMP", "TMP", "TMPDIR"):
            pairs[k] = temp
        self.wsl_used = True
        head = self._wsl() + ["--cd", spec.cwd_host, "--exec", "sh", "-c", WSL_SHELL, temp]
        head += [group, str(weight)]
        return head + ["%s=%s" % kv for kv in pairs.items()] + cmd, None, dict(os.environ)

    def _wsl(self):
        wsl = self.job.wsl
        head = ["wsl.exe"]
        if wsl.get("distro"):
            head += ["-d", wsl["distro"]]
        if wsl.get("user"):
            head += ["-u", wsl["user"]]
        return head

    def wsl_run(self, args, wait):
        """Run a short command inside WSL, for a temporary directory there. With `wait`, True if
        it exited with code 0 within that many seconds; without, True if it started. One not
        waited for, or not ended in its time, is kept, and reaped here and by `wsl_reap`."""
        self._wsl_poll()
        try:
            p = subprocess.Popen(
                self._wsl() + ["--exec"] + args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            return False
        if not wait:
            with self._wsl_lock:
                self._wsl_left.append(p)
            return True
        try:
            return p.wait(wait) == 0
        except subprocess.TimeoutExpired:
            with self._wsl_lock:
                self._wsl_left.append(p)
            return False

    def _wsl_meter(self, copy):
        """The meter of a copy's CPU time inside WSL. The shell that reads it starts with the
        first copy there, and its answers wake the runner's loop."""
        if self.reader is None:
            self.reader = wslcpu.Reader(
                self.reader_command(),
                lambda meter: self.q.put(("cpu", meter.copy if meter else None, None)),
            )
        if self.reader.over:
            return None
        return wslcpu.GroupMeter(self.reader, copy.group, copy, self.time.now())

    def read_last(self, meters):
        """At the job's end: read these once more, all at once, and end the shell that reads."""
        if self.reader is None:
            return
        for meter in meters:
            meter.ask(self.time.now())
        end = time.monotonic() + self.reader.wait
        for meter in meters:
            meter.wait(end - time.monotonic())
        self.reader.close()

    def reader_command(self):
        return self._wsl() + ["--exec", "sh", "-c", wslcpu.WSL_CPU]

    def wsl_make(self, temp, group, weight, done, meter=None):
        """Make a unit's temporary directory inside WSL, and give its copy's cgroup `group`, if it
        has one, the weight it has with the unit, in a thread of its own: a start of
        `wsl.exe` takes a tenth of a second, and many on a loaded machine, in which the loop
        stood still (the review of 0.21.2, DR-6). `done(ok, used)` is called in that thread,
        `used` being the CPU seconds that `meter`, if given, then reads."""

        def make():
            args = ["sh", "-c", WSL_MAKE, temp, group or "", str(weight)]
            ok = self.wsl_run(args, 30)
            done(ok, meter.read(self.time.now()) if meter is not None else None)

        self.wsl_used = True
        self._making = [t for t in self._making if t.is_alive()]
        thread = threading.Thread(target=make, daemon=True)
        self._making.append(thread)
        thread.start()

    def wsl_made(self, wait):
        """At the job's end: wait up to `wait` seconds for the directories still being made, so
        that none is made after the job's own has been removed."""
        end = time.monotonic() + wait
        for thread in self._making:
            thread.join(max(0.0, end - time.monotonic()))

    def wsl_end(self, group):
        """End what is left in the cgroup of a copy that Drover ended, without waiting for it: a
        process that had left its session outlives its `wsl.exe`."""
        self.wsl_run(["sh", "-c", WSL_END, "sh", group], None)

    def wsl_clear(self, wait):
        """At the job's end: what its copies left running inside WSL, and its directory there."""
        self.wsl_run(["sh", "-c", WSL_CLEAR, self.wsl_root, self.wsl_groups], wait)

    def _wsl_poll(self):
        with self._wsl_lock:
            self._wsl_left = [p for p in self._wsl_left if p.poll() is None]

    def wsl_reap(self, wait):
        """At the job's end: wait up to `wait` seconds for the WSL commands still running, and
        end those that are not done then, so that none is left unwaited for."""
        end = time.monotonic() + wait
        with self._wsl_lock:
            left, self._wsl_left = self._wsl_left, []
        for p in left:
            try:
                p.wait(max(0.0, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()

    def _spawn(self, proc, temp, stdin, n=None, js=None, port=None, group=None, lease=None):
        """Start a copy. Returns it, the meter of its CPU time, which is None inside WSL, where
        `start` gives it one, and wherever a job object cannot be had, and the pipe of its
        standard error."""
        env = self.env(proc.spec, temp, n, js, port, lease)
        if proc.spec.host == "wsl":
            # A plain process is its unit. One that lists units has no unit yet: its weight is said
            # as each is named (`wsl_make`).
            first = weight([proc.unit] if proc.plain else [])
            cmd, cwd, env = self.command(proc.spec, env, n, port, group=group, weight=first)
        else:
            cmd, cwd, env = self.command(proc.spec, env, n, port, lease=lease)
        # A plain process is its unit. One that speaks Droverish starts as any other, and is
        # raised while a unit of priority `timing` runs in it (`Copy.raise_to`).
        timing = proc.plain and proc.unit.timing and proc.spec.host != "wsl"
        # Normal is said as well: left out, a process has the priority of a Drover that itself
        # runs below normal.
        flags = NEW_GROUP | (
            ABOVE_NORMAL if timing else NORMAL if proc.spec.sensitive else BELOW_NORMAL
        )
        # Standard error is a pipe that can be looked into while it is read (`Copy.err_drained`).
        err = ReadPipe.new()
        if err is None:
            raise OSError("no pipe could be made for its standard error")
        # What leaves it through the install manager's launcher is put back (lanebase/launchers.py).
        meter = cpu.tree_meter() if proc.spec.host != "wsl" else None
        if meter and WINDOWS:
            flags |= cpu.SUSPENDED
        make = subprocess.Popen
        if lease is not None:
            from lanebase import ondesktop

            make = functools.partial(ondesktop.Popen, desktop=lease["desktop"])
        try:
            popen = make(
                launch.args(cmd, cwd, env),
                cwd=cwd,
                env=env,
                stdin=stdin,
                stdout=subprocess.PIPE,
                stderr=err.child,
                creationflags=flags,
                **own_session(),
            )
            in_session(popen)
        except OSError:
            if meter:
                meter.close()
            err.close_child()
            err.close()
            raise
        finally:
            err.close_child()  # the child has its own; its end is the pipe's end
        if meter and not WINDOWS:
            # Its session, from now on; below normal just after its start, a plain process that
            # is not `timing` (the owner, 2026-12-26). A Droverish one starts at 0, and is lowered
            # once its process has no `timing` unit left (`Copy.lower`), unless that is so already.
            meter.add(popen)
            if not proc.spec.sensitive and not timing and (proc.plain or proc.lowered):
                from lanebase.posix import LOW

                meter.lower(LOW)
        elif not WINDOWS and proc.spec.host != "wsl" and proc.plain and not timing:
            from lanebase.posix import lower

            if not proc.spec.sensitive:
                lower(popen)  # no meter: once, and nothing it starts later
        elif meter:
            # In its own job before it runs: what it starts is counted from the first.
            if not meter.add(popen):
                meter.close()
                meter = None
            elif timing:
                meter.priority(ABOVE_NORMAL)  # what it starts has it too
            cpu.resume(popen)
        return popen, meter, err

    def _open_log(self, copy):
        name = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in copy.proc.name)
        # A plain process's log is its own; under --repeat each try's is (`Runner.start_plain`).
        log_try = copy.proc.log_try
        # Under `retry` a later try is put after the tries before, marked (`Runner.start_plain`).
        again = copy.proc.log_again if copy.proc.plain else None
        if copy.proc.plain:
            suffix = ".%d" % log_try if log_try else ""
        else:
            suffix = ".%d" % copy.index
        # Two processes whose names differ only in case, or in a character that is replaced, wrote
        # one log, and one was lost (the review of 0.17.2, SP-12).
        for n in itertools.count(1):
            log = name + ("" if n == 1 else "~%d" % n) + suffix + ".log"
            if self._logs.setdefault(log.lower(), copy.proc.name) == copy.proc.name:
                break
        copy.log = open(
            os.path.join(self.logdir, log),
            "a" if again else "w",
            encoding="utf-8",
            errors="backslashreplace",
            newline="\n",
        )
        if again:
            copy.log.write("@ try %d of %d (the try before: %s)\n" % again)

    def start(self, proc, index, n=None, js=None, port=None, lease=None):
        """Start copy number `index` of `proc`, told a width of `n` and served by the build `js`
        if it has one. Returns (copy, None), or (None, why it could not be started)."""
        copy = Copy(proc, index, self.time.now)
        copy.port = port
        copy.temp = tempfile.mkdtemp(prefix="p-", dir=self.jobdir)
        self._open_log(copy)
        if proc.spec.host == "wsl":
            self._groups += 1
            copy.group = "%s%d" % (self.wsl_groups, self._groups)
        try:
            copy.popen, copy.meter, copy.err = self._spawn(
                proc,
                copy.temp,
                subprocess.DEVNULL if proc.plain and not proc.spec.follows else subprocess.PIPE,
                n,
                js,
                port,
                copy.group,
                lease,
            )
        except OSError as e:
            copy.log.close()
            return None, "cannot start %s: %s" % (proc.spec.run[0], e.strerror or e)
        if copy.group is not None:
            copy.meter = self._wsl_meter(copy)  # None once the shell that reads has ended
        copy.t0 = self.time.now()
        copy.watch(self.q)
        return copy, None


def width_env(spec, n):
    """DROVER_WIDTH for a plain process: its width, or 1 with none. A ninja build's width
    changes as it runs, so it gets none."""
    if not spec.plain or spec.tool:
        return {}
    return {"DROVER_WIDTH": str(n if n is not None else 1)}
