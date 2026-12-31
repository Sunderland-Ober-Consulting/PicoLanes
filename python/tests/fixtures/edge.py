"""One edge of a toy ninja build: note the start (in the folder DROVER_TEST_TIMES names), sleep,
note the end, write the output.

    edge.py OUTPUT SECONDS

The start noted is the moment the edge's process was made, not the moment its interpreter was up:
under load the start-up can outlast the sleep, and the tests' clocks would then miss edges that
held their lanes together (topics/ninja-build-flake.md).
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


def note(what, when):
    # A file for each note: two writers that append to one file lose lines on Windows.
    open(
        os.path.join(os.environ["DROVER_TEST_TIMES"], "%s %s %.4f" % (what, sys.argv[1], when)), "w"
    ).close()


note("+edge", born())
time.sleep(float(sys.argv[2]))
note("-edge", time.time())
open(sys.argv[1], "w").close()
