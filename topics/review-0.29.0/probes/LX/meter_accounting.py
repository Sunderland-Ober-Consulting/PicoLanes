"""LX probe: ProcMeter.take's accounting, fed fixed readings (no /proc, no process, level 0 so
no setpriority). Readings are {pid: (ticks, ppid, nice)}; ticks are own + collected children."""

import sys

sys.path.insert(0, r"<checkout>\python")

from lanebase import posix  # noqa: E402


def total(m):
    return m.gone + sum(t for t, _ in m.live.values())


def run(name, readings, expect):
    m = posix.ProcMeter()
    m.sid = 100  # never read; take() is fed directly
    for r in readings:
        m.take(r)
    got = total(m)
    print("%-62s got %3d expect %3d %s" % (name, got, expect, "ok" if got == expect else "WRONG"))


DROVER = 1
# 1. Leader L=100 runs child C=101 (50 ticks), collects it; then L itself is collected by Drover.
run(
    "child collected by leader, leader collected by Drover",
    [
        {100: (10, DROVER, 0), 101: (50, 100, 0)},
        {100: (10 + 50, DROVER, 0)},  # L waited for C: its cutime has C's 50
        {},  # L gone (Drover reaped it)
    ],
    60,
)
# 2. P=101 (child of L) and its child X=102 both end within one interval; P collected X, L collected P.
run(
    "parent and grandchild end in one interval, both collected",
    [
        {100: (5, DROVER, 0), 101: (20, 100, 0), 102: (30, 101, 0)},
        {100: (5 + 20 + 30, DROVER, 0)},
    ],
    55,
)
# 3. Grandchild orphaned to an outside reaper (init/Drover) and seen so, then gone.
run(
    "orphan seen reparented outside, then reaped outside",
    [
        {100: (5, DROVER, 0), 101: (20, 100, 0), 102: (30, 101, 0)},
        {100: (25, DROVER, 0), 102: (40, 1, 0)},  # P gone, collected by L; X now init's
        {100: (25, DROVER, 0)},  # X reaped by init
    ],
    65,
)
# 4. Parent P ends and orphan X ends in the same interval, X reaped by init (not by P):
#    X's stored ppid is P, which was in `live`, so X's 30 ticks are taken to be in P's account.
run(
    "parent and orphan end in one interval, orphan reaped outside",
    [
        {100: (5, DROVER, 0), 101: (20, 100, 0), 102: (30, 101, 0)},
        {100: (25, DROVER, 0)},  # L collected P (20, without X); init reaped X
    ],
    55,
)
