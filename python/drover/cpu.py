"""CPU time on Windows: of a copy's whole process tree, and of one thread. Inside WSL it is
wslcpu.py's.

A copy of a process is started suspended, put in a job object of its own (nested in the one that
contains the run), and resumed; so everything it starts is in that job from its first instant, and
the job's account is the tree's CPU time, user and kernel, of processes that have ended too. The
job has no limits of its own but a priority while a unit of priority `timing` runs in it
(`Meter.priority`): closing it ends nothing.

Windows charges a thread a whole clock tick, 15.6 ms, when the clock finds it running, so a figure
below about half a second says little.

On other systems `Meter.new()` gives None. On Linux a copy's tree is its session, metered from
/proc (`tree_meter`; lanebase/posix.py, `ProcMeter`; topics/linux.md). `UnitGroup` is for a
process that Drover runs inside WSL: the CPU time of one unit's children.
"""

import contextlib
import itertools
import os
import sys
import threading

from lanebase.win import SUSPENDED, JobObject, resume  # noqa: F401
from lanebase.win import kernel as _kernel

# The job object round one copy of a process (lanebase/win.py); the name is kept for its users.
Meter = JobObject


def tree_meter():
    """The meter of a copy's whole tree: its job object on Windows, its session from /proc on
    Linux; None where there is neither. Not for a process inside WSL, whose units' children have
    a cgroup (`UnitGroup`)."""
    if sys.platform == "win32":
        return Meter.new(keep=True)
    from lanebase.posix import ProcMeter

    return ProcMeter.new()


CGROUPS = "/sys/fs/cgroup"


def home_group():
    """The cgroup that Drover gave the copy this process is in (start.py), as a folder; or None
    where there is none, or no group can be made in it."""
    try:
        with open("/proc/self/cgroup", encoding="utf-8") as f:
            path = f.read().partition("0::")[2].strip()
    except OSError:
        return None
    if not any(part.startswith("drover.") for part in path.split("/")):
        return None
    home = CGROUPS + path
    return home if os.access(home, os.W_OK) else None


class UnitGroup:
    """A cgroup for what one unit starts, inside its copy's (topics/wsl-cpu.md), whose `cpu.stat`
    has the CPU time of it all, of processes that have ended too.

    A child is in it from its first instant: this process enters the group, starts the child, and
    goes back, one start at a time. Put there after its start, a child would have left what it
    started first outside; a shell in front would change how a command that is not found fails;
    and code between fork and exec is not safe with threads."""

    _moving = threading.Lock()
    _numbers = itertools.count(1)
    _left = []  # groups that something still ran in as their unit ended

    def __init__(self, home, path):
        self.home, self.path = home, path

    @classmethod
    def new(cls, home):
        """A new group in `home`, or None where none can be made."""
        if home is None:
            return None
        path = "%s/u%d-%d" % (home, os.getpid(), next(cls._numbers))
        try:
            os.mkdir(path)
        except OSError:
            return None
        return cls(home, path)

    @staticmethod
    def _enter(path):
        # One write, whose failure is an error here and not at a later close.
        fd = os.open(path + "/cgroup.procs", os.O_WRONLY)
        try:
            os.write(fd, b"%d" % os.getpid())
        finally:
            os.close(fd)

    @contextlib.contextmanager
    def inside(self):
        """What is started in the `with` block is in the group. If the group cannot be entered it
        is started all the same, and not counted."""
        with self._moving:
            try:
                self._enter(self.path)
            except OSError:
                pass
            try:
                yield
            finally:
                try:
                    self._enter(self.home)
                except OSError:
                    pass

    def seconds(self):
        """CPU seconds used so far by all that is or was in the group; None if unknown."""
        try:
            with open(self.path + "/cpu.stat", encoding="ascii") as f:
                for line in f:
                    key, _, value = line.partition(" ")
                    if key == "usage_usec":
                        return int(value) / 1e6
        except (OSError, ValueError):
            pass
        return None

    def close(self):
        """Remove the group. One in which a child still runs is tried again at a later unit's end,
        and Drover removes what is left with the copy's."""
        with self._moving:
            self._left.append(self.path)
            for path in list(self._left):
                try:
                    os.rmdir(path)
                except OSError:
                    continue
                self._left.remove(path)


def thread_clock():
    """A function that gives the CPU seconds the calling thread has used so far, and that any
    thread may call while this one lives; or None where that cannot be had."""
    import time

    try:
        if sys.platform == "win32":
            import ctypes

            k = _kernel()
            handle = k.OpenThread(0x0800, False, threading.get_native_id())  # query limited
            if not handle:
                return None

            def read():
                t = (ctypes.c_ulonglong * 4)()
                if not k.GetThreadTimes(
                    handle,
                    ctypes.byref(t, 0),
                    ctypes.byref(t, 8),
                    ctypes.byref(t, 16),
                    ctypes.byref(t, 24),
                ):
                    return None
                return (t[2] + t[3]) / 1e7

            return read
        clock = time.pthread_getcpuclockid(threading.get_ident())
        return lambda: time.clock_gettime(clock)
    except (AttributeError, OSError):
        return None
