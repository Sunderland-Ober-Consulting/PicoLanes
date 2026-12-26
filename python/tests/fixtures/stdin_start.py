"""`start_warden` while the stop reader waits on Drover's standard input, a pipe kept open, as
under a docs site's Node.js tools (2026-12-24). The start's command is swapped for a Python child
that does nothing, with a limit of 8 s, and nothing else of it: no Warden is started. Prints what
the start returned. A child that inherits the pipe stands still at its start and is timed out."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from drover import link
from drover.arrive import Stops
from drover.clock import Clock

Stops(os.dup(0)).asked(Clock(), 0.5)  # the reader now waits in os.read on the pipe
real = subprocess.run


def quick(cmd, **kw):
    kw["timeout"] = 8
    return real([sys.executable, "-c", "pass"], **kw)


link.subprocess.run = quick
print("start: %r" % (link.start_warden(r"\\.\pipe\unused"),), flush=True)
os._exit(0)  # the reader still waits in its read
