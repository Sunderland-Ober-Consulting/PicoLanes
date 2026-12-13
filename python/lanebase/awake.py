"""The time this process was awake to see: the clock every duration in Drover and Warden goes by
(owner, 2026-12-13: sleep and hibernation are left out of every duration, "A, then B if
needed").

`time.perf_counter` and `time.monotonic` count the time the machine was asleep or hibernating:
on Windows both are `QueryPerformanceCounter`, and on a machine with Modern Standby so is the
"unbiased" interrupt time. A unit that slept eight hours was eight hours old by them, and a
wall limit ran out while nothing ran.

`now()` is `time.perf_counter()` less every gap in which this process did not run at all. A
thread of its own looks at the clock every LOOK seconds, at a raised priority; a step between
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

GAP = 10.0          # a step of the clock longer than this, between two looks, is left out
LOOK = 0.25         # seconds between the looking thread's looks

_lock = threading.Lock()
_last = None        # perf_counter at the last look
_awake = None       # now() at the last look
_lost = 0.0         # the seconds left out so far
_thread = None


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


def _raise():
    """The looking thread runs above the process's other threads, so that a busy machine is not
    taken for a sleeping one. Windows only; the thread sleeps nearly all the time."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentThread.restype = ctypes.c_void_p
        k.SetThreadPriority.argtypes = (ctypes.c_void_p, ctypes.c_int)
        k.SetThreadPriority(k.GetCurrentThread(), 2)     # THREAD_PRIORITY_HIGHEST
    except (OSError, AttributeError):
        pass
