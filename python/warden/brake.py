"""The brake (owner, 2026-12-20; topics/brake.md): Warden's lanes decide when a unit starts, and
the machine's measured load may only hold grants back. While the whole machine has been busy at
`at` logical processors or more, on the average over the last `after` seconds, nothing new is
granted; the brake lets go when that average is below `below`. It is off while a job holds
system load, whose point is a full machine.

The load is the machine's, PicoLanes' own units with it: a unit that uses more than it declared
holds back new grants as outside work does. What runs is never stopped.

`Meter` reads the machine; a test gives the server one it sets (`python/tests/virtual.py`).
`Brake` decides, on the server's clock, and knows nothing of the dispatcher."""

import os

import lanebase

# The machine's logical processors, the scale the meter reads on: `GetSystemTimes` sums every one.
PROCESSORS = lanebase.MACHINE


def default(budget=None, processors=None, machine=None):
    """The brake of a settings file that names none: at the budget and the overdraft, one above
    the budget at least and never past the processors, let go one below that, over 2 s (owner,
    2026-12-26, "Budget+overdraft", the review of 0.29.0, DE-1 and WK-3; 14 and 13 on 16 as
    "14 of 16, 2s" of 2026-12-20). `budget` is the settings' own, `processors` those Warden may
    use (`lanebase.PROCESSORS`). None where one above the budget would pass the processors.

    The meter counts every processor of the `machine`. Under an affinity mask those outside it are
    added to both marks, so that work there alone holds nothing back (owner, 2026-12-30)."""
    p = lanebase.PROCESSORS if processors is None else processors
    if machine is None:
        machine = PROCESSORS if processors is None else p
    b = lanebase.budget(p) if budget is None else budget
    if b + 1 > p:
        return None
    over = min(lanebase.overdraft(p), p - b)  # as `warden.dispatch.Settings.overdraft`
    at = min(max(b + over, b + 1), p) + machine - p
    return {"at": at, "below": at - 1, "after": 2.0}


def check(v):
    """Why `v` cannot be a brake's setting, in words; None if it can."""

    def number(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)

    if v is None:
        return None
    if not isinstance(v, dict) or set(v) != {"at", "below", "after"}:
        return 'is to be null or {"at": ..., "below": ..., "after": ...}'
    if not all(number(v[k]) for k in v):
        return "is to have numbers only"
    if not 0 < v["below"] <= v["at"] <= PROCESSORS:
        return "is to have 0 < below <= at <= %d, the logical processors" % PROCESSORS
    if not 0 < v["after"] <= 60:
        return "is to have `after` above 0 and at most 60 seconds"
    return None


def words(v):
    """The brake's setting, as a person reads it."""
    if v is None:
        return "no brake"
    return "the brake at %g of %d processors busy for %g s, let go below %g" % (
        v["at"],
        PROCESSORS,
        v["after"],
        v["below"],
    )


class Meter:
    """The machine's processors, as `GetSystemTimes` counts them: `read` gives the seconds all
    of them have been idle and the seconds they have run, each summed over every processor,
    since the machine started. None where it cannot be read."""

    processors = PROCESSORS

    def __init__(self):
        self._k = None

    def read(self):
        if os.name != "nt":
            return None
        import ctypes

        if self._k is None:
            self._k = ctypes.WinDLL("kernel32", use_last_error=True)
        idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
        if not self._k.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        # FILETIMEs, in 100 ns; the kernel's time has the idle time in it.
        return idle.value / 1e7, (kernel.value + user.value) / 1e7


class Sampler:
    """The machine's busy processors over each `every` seconds, for the history (owner,
    2026-12-20: "On/off and load")."""

    def __init__(self, every):
        self.every = every
        self.mark = None  # (when, idle, run) at the last sample's end

    def look(self, now, meter):
        """The busy processors over the last `every` seconds, once they have passed; else None."""
        got = meter.read()
        if got is None:
            self.mark = None
            return None
        if self.mark is None or now < self.mark[0]:
            self.mark = (now,) + tuple(got)
            return None
        t0, idle0, run0 = self.mark
        if now - t0 < self.every - 1e-6:
            return None
        self.mark = (now,) + tuple(got)
        ran = got[1] - run0
        if ran <= 0:
            return None
        return round(meter.processors * (1.0 - (got[0] - idle0) / ran), 2)


class Brake:
    def __init__(self, setting, meter=None):
        self.setting = setting
        self.meter = meter or Meter()
        self.on = False
        self.busy = None  # processors busy on the average over the last `after` s, if known
        self.since = None  # when it last engaged or let go
        self.marks = []  # (when, idle, run), oldest first, reaching back `after` s at least

    def reset(self):
        """Forget what was read: the machine slept, or the setting changed."""
        self.marks, self.busy = [], None

    def look(self, now, allowed=True):
        """Read the machine at `now` and decide. True when the brake has engaged or let go."""
        was = self.on
        got = self.meter.read() if self.setting and allowed else None
        if got is None:
            # Under system load nothing is kept: its busywork is not counted in the first
            # look after it is let go.
            self.reset()
        else:
            self.marks.append((now,) + tuple(got))
            after = self.setting["after"]
            while len(self.marks) > 2 and self.marks[1][0] <= now - after:
                del self.marks[0]
            t0, idle0, run0 = self.marks[0]
            span, ran = now - t0, got[1] - run0
            if span > 0 and ran > 0:
                self.busy = self.meter.processors * (1.0 - (got[0] - idle0) / ran)
            whole = span >= after - 1e-6
            if not self.on and whole and self.busy is not None:
                self.on = self.busy >= self.setting["at"]
            elif self.on and self.busy is not None:
                self.on = self.busy >= self.setting["below"]
        if got is None:
            self.on = False
        if self.on != was:
            self.since = now
            return True
        return False
