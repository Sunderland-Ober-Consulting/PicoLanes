"""The time this process was awake to see: the clock every duration in Drover and Warden goes by
(owner, 2026-12-13: sleep and hibernation are left out of every duration, "A, then B if
needed").

`time.perf_counter` and `time.monotonic` count the time the machine was asleep or hibernating:
on Windows both are `QueryPerformanceCounter`, and on a machine with Modern Standby so is the
"unbiased" interrupt time. A unit that slept eight hours was eight hours old by them, and a
wall limit ran out while nothing ran.

`now()` is `time.perf_counter()` less every gap in which this process did not run at all. A
thread of its own looks at the clock every LOOK seconds, time critical; a step between
two looks of more than GAP seconds, by whoever looked, is a gap and counts for nothing. A step
back (a clock set back, never a real one) also counts for nothing. Until a gap, `now()` is
`time.perf_counter()`.

What a gap cannot tell apart: a process starved of the processor for more than GAP seconds, its
own looking thread too, is taken for one that slept. GAP is set well above a starvation seen so
far, and well below a sleep.

Standard library only.
"""

import os
import threading
import time

GAP = 10.0  # a step of the clock longer than this, between two looks, is left out
LOOK = 0.25  # seconds between the looking thread's looks

_lock = threading.Lock()
_last = None  # perf_counter at the last look
_awake = None  # now() at the last look
_lost = 0.0  # the seconds left out so far
# The last gaps: (now() at each, which lies just after it; when it began and when it ended, by
# `time.time()`).
_gaps = []
_thread = None
KEPT = 100


def now():
    """Seconds, as `time.perf_counter()`, less the time this process did not run."""
    with _lock:
        if _thread is None:
            _start()
        return _step()


def lost():
    """The seconds left out so far, as gaps."""
    with _lock:
        if _thread is not None:
            _step()
        return _lost


def slept_since(t):
    """Whether a gap was left out after `t`, a value of now(): a span that began at `t` and goes
    on to now spanned a sleep (owner, 2026-12-13: such a run is not kept among a unit's expected
    times)."""
    with _lock:
        if _thread is not None:
            _step()
        return bool(_gaps) and _gaps[-1][0] > t


def gaps():
    """The last gaps, the oldest first: (now() just after it, when it began, when it ended), the
    last two by the machine's clock, `time.time()`. A gap begins at the last look before it, up
    to LOOK seconds early."""
    with _lock:
        if _thread is not None:
            _step()
        return list(_gaps)


def _step():
    global _last, _awake, _lost
    t = time.perf_counter()
    if _last is None:
        _last = _awake = t
        return t
    step = t - _last
    if 0.0 <= step <= GAP:
        _awake += step
    else:
        _lost += step
        # A gap is said to lie just before the moment it was found: a span that began at that
        # very moment did not span it.
        _awake += 1e-6
        wall = time.time()
        _gaps.append((_awake, wall - step, wall))
        del _gaps[:-KEPT]
    _last = t
    return _awake


def _start():
    global _thread
    _step()
    _thread = threading.Thread(target=_look, name="lanebase.awake", daemon=True)
    _thread.start()


def _look():
    _raise()
    while True:
        time.sleep(LOOK)
        with _lock:
            _step()


TIME_CRITICAL = 15  # THREAD_PRIORITY_TIME_CRITICAL
priority = None  # what the looking thread's priority was found to be, once it has begun


def _raise():
    """The looking thread runs time critical (owner, 2026-12-13): priority 15, above every
    thread of a process short of the real-time class, so that a busy machine is not taken for a
    sleeping one. It wakes for a moment four times a second. Windows only."""
    global priority
    if os.name != "nt":
        return
    try:
        import ctypes

        k = ctypes.WinDLL("kernel32")
        k.GetCurrentThread.restype = ctypes.c_void_p
        k.SetThreadPriority.argtypes = (ctypes.c_void_p, ctypes.c_int)
        k.GetThreadPriority.argtypes = (ctypes.c_void_p,)
        k.SetThreadPriority(k.GetCurrentThread(), TIME_CRITICAL)
        priority = k.GetThreadPriority(k.GetCurrentThread())
    except (OSError, AttributeError):
        pass
