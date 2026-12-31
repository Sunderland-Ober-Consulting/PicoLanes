"""What Drover needs off Windows, on Linux above all (topics/linux.md): a lock that is free when
its holder dies, the user's own folders, a session for each process it starts and its group's
end, and Drover as a subreaper of what leaves them. Nothing here is used on Windows.

Standard library only.
"""

import atexit
import errno
import os
import signal
import stat
import sys
import tempfile
import threading

LINUX = sys.platform.startswith("linux")


# ---------------------------------------------------------------- the processors it may use


def affinity_count():
    """The logical processors this process may run on, by its affinity; None if not known."""
    get = getattr(os, "sched_getaffinity", None)
    return len(get(0)) if get else None


def cpu_max(text):
    """A cgroup v2 `cpu.max`, "QUOTA PERIOD" or "max PERIOD": the processors it allows, rounded up;
    None for no limit."""
    parts = text.split()
    if len(parts) != 2 or parts[0] == "max":
        return None
    quota, period = int(parts[0]), int(parts[1])
    return -(-quota // period) if quota > 0 and period > 0 else None


def cfs_quota(quota, period):
    """A cgroup v1 `cpu.cfs_quota_us` and `cpu.cfs_period_us`: the processors they allow, rounded
    up; None for no limit (a quota of -1)."""
    q, p = int(quota), int(period)
    return -(-q // p) if q > 0 and p > 0 else None


def _read(path):
    try:
        with open(path, encoding="ascii") as f:
            return f.read()
    except OSError:
        return None


def _and_above(path):
    """A cgroup's path below its root, then that of every group above it, the root's "" last."""
    rel = path.strip("/")
    while rel:
        yield rel
        rel = os.path.dirname(rel)
    yield ""


def quota_count(root="/sys/fs/cgroup", own="/proc/self/cgroup"):
    """The processors this process's cgroups allow, the least of their CPU quotas, as a container's
    `--cpus` sets them; None for no limit, or none that can be read. By its group and every group
    above it: version 2's `cpu.max`, version 1's quota of the `cpu` controller. A container of
    version 1 may be told its path on the host, which it does not have, while its own group is the
    root it sees (the review of 0.33.0, WK-6)."""
    text = _read(own)
    if text is None:
        return None
    found = []
    for line in text.splitlines():
        hierarchy, controllers, path = line.split(":", 2)
        if hierarchy == "0" and controllers == "":
            for rel in _and_above(path):
                limit = _read(os.path.join(root, rel, "cpu.max"))
                found.append(cpu_max(limit) if limit else None)
        elif "cpu" in controllers.split(","):
            for rel in _and_above(path):
                folder = os.path.join(root, controllers, rel)
                quota = _read(os.path.join(folder, "cpu.cfs_quota_us"))
                period = _read(os.path.join(folder, "cpu.cfs_period_us"))
                found.append(cfs_quota(quota, period) if quota and period else None)
    return min((n for n in found if n), default=None)


def user_folder(base):
    """`base`/drover-<uid>, made if it is not there, the user's alone: one that is no folder, or
    another user's, is refused with OSError, and one of the user's is made 0700. A file system
    that keeps no modes, such as a Windows drive inside WSL, shows it writable by all after that,
    and it is taken: there no user of Linux is kept out of anything."""
    path = os.path.join(base, "drover-%d" % os.getuid())
    os.makedirs(path, mode=0o700, exist_ok=True)
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise OSError("%s is not a folder of this user's" % path)
    if st.st_mode & 0o077:
        os.chmod(path, 0o700)
    return path


def temp_base():
    """Where a run's job folders and logs go: <temp>/drover-<uid> (the owner, 2026-12-26)."""
    return user_folder(tempfile.gettempdir())


def lock_folder():
    """Where the user's locks are: /tmp/drover-<uid>, whatever TMPDIR or XDG_RUNTIME_DIR say, so
    that every run of one user finds the same, a terminal's and cron's alike (the owner,
    2026-12-27, "/tmp/drover-<uid> only"; the review of 0.29.0, DE-2 and LX-7). Raises OSError
    as `user_folder` does."""
    return user_folder("/tmp")


class FileLock:
    """A lock of the user's, by `fcntl.flock` on a file: free when its holder dies. As a named
    mutex of Windows, it is held by a thread: a second take in the thread that holds it counts
    up, and a take in another thread, or another process, is refused while it is held."""

    _held = {}  # (path, thread) -> [descriptor, count], over every FileLock of the process
    _guard = threading.Lock()

    def __init__(self, name):
        self.path = os.path.join(lock_folder(), name + ".lock")
        self.held = 0

    def take(self):
        import fcntl

        if self.held:
            self.held += 1
            return True
        key = (self.path, threading.get_ident())
        with FileLock._guard:
            got = FileLock._held.get(key)
            if got is not None:
                got[1] += 1
                self.held = 1
                return True
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                return False
            FileLock._held[key] = [fd, 1]
        self.held = 1
        return True

    def give(self):
        if not self.held:
            return
        self.held -= 1
        if self.held:
            return
        key = (self.path, threading.get_ident())
        with FileLock._guard:
            got = FileLock._held.get(key)
            if got is None:
                return
            got[1] -= 1
            if got[1] <= 0:
                del FileLock._held[key]
                os.close(got[0])  # the lock goes with the descriptor


# ---------------------------------------------------------------------- sessions and their end

# The sessions started here whose processes may live on: their leaders' pids, each with when it
# was noted (`time.monotonic`). One goes once a reading finds its session empty (`prune`).
_groups = {}
_groups_lock = threading.Lock()
_at_exit = False
# The processes started here with `session()` that their Popen has not yet waited for: `reap`
# leaves them to it.
_popens = {}


def session():
    """What Popen is given for a process that is to have a session of its own: its session is
    ended whole (`end_group`), and a terminal's Ctrl+C reaches Drover and not it."""
    return {"start_new_session": True}


def started(popen):
    """Note a process started with `session()`: its session is ended at this process's exit, if
    nothing ended it before, as a job object of Windows would."""
    import time

    global _at_exit
    with _groups_lock:
        _groups[popen.pid] = time.monotonic()
        _popens[popen.pid] = popen
        if not _at_exit:
            atexit.register(end_all_groups)
            _at_exit = True


def prune(sessions, at):
    """Forget the sessions noted before `at` that a reading of /proc made at `at` found empty:
    their leader has been collected and nothing of them is left, so their number may be another
    process's by the run's end (the review of 0.29.0, LX-3). `sessions`: `scan`'s keys."""
    with _groups_lock:
        for pid, noted in list(_groups.items()):
            if noted < at and pid not in sessions:
                del _groups[pid]


KILL = getattr(signal, "SIGKILL", 9)
ROUNDS = 5  # times the processes of a session are looked for and ended, as they may start more


def _running(pid):
    """Whether `pid` is there and no zombie."""
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            text = f.read()
    except OSError:
        return False
    return text[text.rfind(b")") + 2 :][:1] != b"Z"


def end_group(popen, sig=KILL):
    """End every process of `popen`'s session, its leader too, also once the leader has exited:
    a session outlives its leader while any of it runs, and its number is not given to another
    process until all of it has gone. Its leader's group first, then on Linux every process that
    /proc shows in the session, since one may have made a group of its own in it, as `timeout`
    and a shell with `set -m` do (the review of 0.29.0, LX-2). True if any of it was there."""
    try:
        os.killpg(popen.pid, sig)
        there = True
    except (ProcessLookupError, PermissionError):
        there = False
    if LINUX:
        me = os.getpid()
        for _ in range(ROUNDS if sig == KILL else 1):
            others = [
                pid
                for pid in (scan(fresh=0) or {}).get(popen.pid, {})
                if pid != me and _running(pid)
            ]
            if not others:
                break
            for pid in others:
                try:
                    os.kill(pid, sig)
                    there = True
                except (ProcessLookupError, PermissionError):
                    pass
    if popen.poll() is None:
        try:
            popen.kill()
        except OSError:
            pass
    if not there:
        with _groups_lock:
            _groups.pop(popen.pid, None)
    return there


def end_all_groups():
    """End what is left of every session started here."""
    with _groups_lock:
        left = list(_groups)
        _groups.clear()
    for pid in left:
        try:
            os.killpg(pid, KILL)
        except (ProcessLookupError, PermissionError):
            pass


def reap(zombies):
    """Collect what came back to this process as a subreaper and has exited, so that it is not
    a zombie that `kill -0` and `pgrep` take for running until the run ends (the review of
    0.29.0, LX-1). `zombies`: (pid, session) of this process's children that are zombies. Left
    alone: a process that a Popen of this process waits for, whose exit code would be lost
    (CPython takes it as 0), and one of this process's own session, which only a Popen starts. A
    session's leader, as a Popen of `session()` is, is collected only once two readings in a
    row have found it a zombie, so that one whose process ended before `started` noted it is
    not taken for a daemon that left; what is no leader is never a Popen's."""
    global _leaders
    mine = os.getsid(0)
    with _groups_lock:
        for pid, popen in list(_popens.items()):
            if popen.returncode is not None:
                del _popens[pid]
        waited = set(_popens)
    seen, _leaders = _leaders, {pid for pid, sid in zombies if pid == sid}
    for pid, sid in zombies:
        if pid in waited or sid == mine or (pid == sid and pid not in seen):
            continue
        try:
            os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            pass


_leaders = set()  # the leaders that the last `reap` found zombies


def subreaper():
    """Make this process the one that what its children leave behind comes back to, rather than
    the system's first process (Linux's PR_SET_CHILD_SUBREAPER). True if it is."""
    if not LINUX:
        return False
    import ctypes

    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(36, 1, 0, 0, 0) == 0  # PR_SET_CHILD_SUBREAPER
    except (OSError, AttributeError):
        return False


def _children():
    """The pids of this process's children, as /proc has them."""
    me, out = os.getpid(), []
    try:
        names = os.listdir("/proc")
    except OSError:
        return out
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name, "rb") as f:
                text = f.read()
        except OSError:
            continue
        # pid (comm) state ppid ...: the name may hold spaces and parentheses.
        rest = text[text.rfind(b")") + 2 :].split()
        if len(rest) > 1 and int(rest[1]) == me:
            out.append(int(name))
    return out


LEFT_WITHIN = 5.0  # seconds that what is left of the run has to go, at the run's end


def end_children():
    """End every child of this process, what came back to it as a subreaper among them, and
    reap them; again while new ones come back, as their own children are handed on. For a
    Drover that is the program, at its end: in a process that is more than Drover it would
    end that program's children too. Returns the pids of those that have not gone within
    LEFT_WITHIN, as another user's process, which may not be ended, or one that waits on a disk:
    the run ends without them (the review of 0.29.0, LX-9)."""
    import time

    until = time.monotonic() + LEFT_WITHIN
    while True:
        kids = _children()
        if not kids or time.monotonic() > until:
            return kids
        for pid in kids:
            for kill in (os.killpg, os.kill):
                try:
                    kill(pid, KILL)
                except (ProcessLookupError, PermissionError):
                    pass
        for pid in kids:
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pass
        time.sleep(0.01)


# ---------------------------------------------------------------- CPU time and priority, by /proc

LOW = 10  # the nice of a process that runs below normal, as on Windows (the owner, 2026-12-26)
EVERY = 0.5  # seconds between two readings of every copy's session (the owner, 2026-12-26)
TICK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100

SHORT = (errno.EMFILE, errno.ENFILE, errno.ENOMEM)  # what this process or the system ran out of

_scan_lock = threading.Lock()
_scanned = (float("-inf"), {}, [])


def scan(fresh=0.02):
    """What /proc shows of every process, by session: {session: {pid: (ticks, ppid, nice)}},
    `ticks` its own CPU time, user and system. From a pass at most `fresh` seconds old: the
    loop asks for several copies at once. None where the pass failed (`reading`)."""
    return reading(fresh)[1]


def reading(fresh=0.02):
    """`scan`'s pass, as (when it began by `time.monotonic`, what it found, (pid, session) of this
    process's children that it found zombies), the three of one pass. What it found is None if this
    process was out of descriptors or memory: what such a pass lacks may be running, and is not
    to be taken for gone (the review of 0.33.0, WK-7). A process that may not be looked at, as
    where /proc is mounted with `hidepid`, is left out and fails nothing."""
    import time

    global _scanned
    with _scan_lock:
        now = time.monotonic()
        # Not one from ahead of the clock: a test's made-up clock may have been read for it.
        if 0 <= now - _scanned[0] <= fresh:
            return _scanned
        got, zombies, me = {}, [], os.getpid()
        try:
            names = os.listdir("/proc")
        except OSError:
            return now, None, []
        for name in names:
            if not name.isdigit():
                continue
            try:
                with open("/proc/%s/stat" % name, "rb") as f:
                    text = f.read()
            except OSError as e:
                if e.errno in SHORT:
                    return now, None, []
                continue
            # pid (comm) state ppid pgrp session ... utime stime cutime cstime priority nice
            rest = text[text.rfind(b")") + 2 :].split()
            try:
                sid, ppid = int(rest[3]), int(rest[1])
                ticks, nice = sum(int(x) for x in rest[11:15]), int(rest[16])
            except (IndexError, ValueError):
                continue
            got.setdefault(sid, {})[int(name)] = (ticks, ppid, nice)
            if ppid == me and rest[0] == b"Z":
                zombies.append((int(name), sid))
        _scanned = (now, got, zombies)
        return _scanned


class ProcMeter:
    """The CPU time of a copy's tree, which is its session (`session`), from /proc: where Windows
    has the copy's job object. Each process's own time is kept as it was last seen, also once it
    has gone; one that a process of the session collected went into that one's account, and
    what a process collects is not counted again. Not counted: a process that lived and went
    between two readings (`EVERY`) and that no process of the session collected; a process of
    the session that left it.

    Its `level` is the nice below which no process of the session is let stay: each reading
    lowers what it finds above it. Linux lets a user lower a process and not raise it back, so
    the level only goes down (the owner, 2026-12-26: "Start at 0, lower later")."""

    def __init__(self):
        self.popen = self.sid = None
        self.level = 0
        self.live = {}  # pid -> (ticks, ppid) at the last reading
        self.gone = 0  # ticks of processes that went and that no process of it collected
        self._lock = threading.Lock()

    @classmethod
    def new(cls):
        """A meter, or None where /proc cannot be read."""
        return cls() if LINUX and os.path.isdir("/proc/self") else None

    def add(self, popen):
        """Meter `popen`, which was started with `session()`. True."""
        self.popen, self.sid = popen, popen.pid
        Reader.watch(self)
        return True

    def take(self, members):
        """Take in a reading of the session: {pid: (ticks, ppid, nice)}."""
        with self._lock:
            for pid, (ticks, ppid) in self.live.items():
                if pid in members:
                    continue
                # It went. Into the account of the process that collected it, if that is of
                # the session; else its time leaves with it, and is kept here.
                if ppid not in self.live and ppid not in members:
                    self.gone += ticks
            self.live = {pid: (t, pp) for pid, (t, pp, _) in members.items()}
            level = self.level
        for pid in members:
            lower_threads(pid, level)

    def read(self, fresh=0.02):
        """Read the session, or keep the figures as they are where /proc could not be read."""
        got = scan(fresh) if self.sid is not None else None
        if got is not None:
            self.take(got.get(self.sid, {}))

    def seconds(self):
        """CPU seconds the tree has used so far."""
        self.read()
        with self._lock:
            return (self.gone + sum(t for t, _ in self.live.values())) / TICK

    def latest(self):
        """CPU seconds as of the last reading, `EVERY` ago at most, with none made for it: for the
        look at a limit, which the loop makes at each pass."""
        with self._lock:
            return (self.gone + sum(t for t, _ in self.live.values())) / TICK

    def lower(self, nice):
        """Let no process of the session run above `nice` from now on: at once, and at each
        reading. A level higher than the one it has is not taken back."""
        if nice <= self.level:
            return
        self.level = nice
        self.read(fresh=0)

    def last(self):
        """Read the leader once it has exited and before it is collected, so that its time is
        whole: it stays in /proc until it is waited for. Called by the thread that waits."""
        try:
            os.waitid(os.P_PID, self.sid, os.WEXITED | os.WNOWAIT)
        except (OSError, AttributeError):
            return
        self.read(fresh=0)

    def priority(self, cls, hold=True):
        """A job object's call, which off Windows does nothing: the level is `lower`'s."""

    def end(self):
        """End the whole session. True if it was there."""
        return self.popen is not None and end_group(self.popen)

    def close(self):
        Reader.forget(self)


class Reader:
    """One thread that reads every metered session every `EVERY` seconds while any is metered."""

    _meters = set()
    _lock = threading.Lock()
    _thread = None

    @classmethod
    def watch(cls, meter):
        with cls._lock:
            cls._meters.add(meter)
            if cls._thread is None:
                cls._thread = threading.Thread(target=cls._run, name="proc-reader", daemon=True)
                cls._thread.start()

    @classmethod
    def forget(cls, meter):
        with cls._lock:
            cls._meters.discard(meter)

    @classmethod
    def _run(cls):
        tick = threading.Event()  # its own wait, which no made-up `time.sleep` stands in for
        while True:
            tick.wait(EVERY)
            with cls._lock:
                meters = list(cls._meters)
                if not meters:
                    cls._thread = None
                    return
            at, got, zombies = reading(fresh=0)
            if got is None:
                continue  # the next one may be whole
            for m in meters:
                if m.sid is not None:
                    m.take(got.get(m.sid, {}))
            # After the meters have their figures: a zombie's time is in its session's.
            prune(got, at)
            reap(zombies)


def lower_threads(pid, nice):
    """Lower every thread of process `pid` that runs above `nice`. A nice is a thread's on Linux:
    `setpriority` on the pid sets its first thread alone, and threads made before it was lowered,
    a runtime's workers, kept theirs (the owner, 2026-12-27, "Every thread"; the review of 0.29.0,
    LX-4). Off Linux, or with no /proc, the process as a whole."""
    try:
        tids = [int(t) for t in os.listdir("/proc/%d/task" % pid)]
    except (OSError, ValueError):
        tids = [pid]
    for tid in tids:
        try:
            if os.getpriority(os.PRIO_PROCESS, tid) < nice:
                os.setpriority(os.PRIO_PROCESS, tid, nice)
        except OSError:
            pass


def lower(popen, nice=LOW):
    """Lower a process that has no meter, once, just after its start."""
    lower_threads(popen.pid, nice)
