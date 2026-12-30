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
        ticks = int(text[text.rfind(b")") + 2 :].split()[19])  # since the system's start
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
