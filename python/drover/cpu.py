"""CPU time on Windows: of a copy's whole process tree, and of one thread. Inside WSL it is
wslcpu.py's.

A copy of a process is started suspended, put in a job object of its own (nested in the one that
contains the run), and resumed; so everything it starts is in that job from its first instant, and
the job's account is the tree's CPU time, user and kernel, of processes that have ended too. The
job has no limits of its own but a priority while a unit of priority `timing` runs in it
(`Meter.priority`): closing it ends nothing.

Windows charges a thread a whole clock tick, 15.6 ms, when the clock finds it running, so a figure
below about half a second says little.

On other systems nothing is measured here: `Meter.new()` gives None.
"""

import sys

from lanebase.win import SUSPENDED, JobObject, resume  # noqa: F401
from lanebase.win import kernel as _kernel

# The job object round one copy of a process (lanebase/win.py); the name is kept for its users.
Meter = JobObject


def thread_clock():
    """A function that gives the CPU seconds the calling thread has used so far, and that any
    thread may call while this one lives; or None where that cannot be had."""
    import threading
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
