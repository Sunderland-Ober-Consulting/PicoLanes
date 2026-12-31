"""A unit of the ninja build tests (class Builds of test_warden.py): note its start, wait if told
to, sleep, note its end, each note an empty file named for the moment in the folder FOLDER.

    unit.py FOLDER NAME SECONDS [WATCH PREFIX N]

The start noted is the moment the unit's process was made, not the moment its interpreter was up:
under load the start-up can outlast the sleep. With WATCH, the unit holds its lane until the notes
in that folder whose names begin with PREFIX show N at once (a unit's notes or a build's edges),
or 30 s have passed, and only then sleeps. So units that hold their lanes together are seen
together however slowly the lanes came to them (topics/ninja-build-flake.md).
"""

import ctypes
import os
import sys
import time


def born():
    if sys.platform.startswith("linux"):
        with open("/proc/self/stat", "rb") as f:
            text = f.read()
        # Since the system's start, in whole ticks of 10 ms, rounded down: the end of that tick, or
        # a process is noted as begun before the one whose lane it has had ended.
        ticks = int(text[text.rfind(b")") + 2 :].split()[19]) + 1
        ago = time.clock_gettime(time.CLOCK_BOOTTIME) - ticks / os.sysconf("SC_CLK_TCK")
        return time.time() - ago
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(ctypes.c_ulonglong)] * 4
    t = [ctypes.c_ulonglong() for _ in range(4)]
    k.GetProcessTimes(k.GetCurrentProcess(), *t)
    return t[0].value / 1e7 - 11644473600


def most_at_once(folder, prefix):
    """The most at once so far, by the notes: a unit's are 'TIME + NAME', an edge's
    '+edge NAME TIME'."""
    events = []
    for note in os.listdir(folder):
        a, b, c = note.split(" ", 2)
        sign, name, t = (a[0], b, c) if a[0] in "+-" else (b, c, a)
        if name.startswith(prefix):
            events.append((float(t), 1 if sign == "+" else -1))
    most = now = 0
    for _, d in sorted(events):
        now += d
        most = max(most, now)
    return most


folder, name, secs = sys.argv[1], sys.argv[2], float(sys.argv[3])
open(os.path.join(folder, "%.4f + %s" % (born(), name)), "w").close()
if len(sys.argv) > 4:
    watch, prefix, n = sys.argv[4], sys.argv[5], int(sys.argv[6])
    end = time.time() + 30
    while most_at_once(watch, prefix) < n and time.time() < end:
        time.sleep(0.02)
time.sleep(secs)
open(os.path.join(folder, "%.4f - %s" % (time.time(), name)), "w").close()
