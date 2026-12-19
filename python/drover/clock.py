"""Drover's time, in one place (the review of 0.17.2, TE4, its second stage; the owner,
2026-12-14: "Go on with TE4's second stage, Drover's clock").

Every decision the runner makes over time reads one `Clock`, `Runner.time`: the pings and
Warden's silence, the wait limit, `stuck`, a unit's wall limit, a copy that leaves, a
build's looks, the moments of a unit's start and end; and the loop's wait for what comes
next goes through it too (`get`). A test gives the runner a `SetClock`, and its time then
passes only when the loop would wait with nothing to read: it moves to the next thing the
test has set to happen, or by the whole wait (`python/tests/drover_virtual.py`).

What is left out: Drover's watchdog (`Watchdog`), which times the steps of the ending and must
go on if the loop stands still; the start of a Warden (`_look_and_run`), and the wait for one
that stops, which has a `Clock` of its own (`arrive.py`); a service of a run alone
(`services.py`) and `drover try` (`drive.py`), which time real programs; and the CPU time a
meter reads (`cpu.py`)."""

import heapq
import itertools
import queue
import time

from lanebase.awake import now as awake


class Clock:
    """The machine's clock, as Drover reads it."""

    def now(self):
        """Seconds, less the time the machine slept (`lanebase.awake`)."""
        return awake()

    def get(self, q, timeout):
        """The next item of `q`, waiting up to `timeout` seconds; queue.Empty if none came."""
        return q.get(timeout=timeout)

    def sleep(self, secs):
        time.sleep(secs)


class SetClock(Clock):
    """A clock a test sets: it stands still while there is something to read, and the machine
    never sleeps. What the test sets to happen at a moment (`at`, `after`) happens when the
    loop waits past that moment, in the order set; the clock then stands at that moment.

    `limit` is the most seconds a test may run: past it, `get` raises `Overrun`, so that a
    loop that never ends fails the test and does not hang it."""

    def __init__(self, limit=3600.0):
        self.t = 0.0
        self.limit = limit
        self._due = []  # (when, order, what): a heap
        self._order = itertools.count()

    def now(self):
        return self.t

    def at(self, when, what):
        """Call `what()` at `when`, or at once if that is past, at the loop's next wait."""
        heapq.heappush(self._due, (max(when, self.t), next(self._order), what))

    def after(self, secs, what):
        self.at(self.t + secs, what)

    def step(self, secs):
        """The clock moves on by `secs` with nothing looked at: a process that stood still."""
        self.t += secs

    def _until(self, end):
        """Do the first thing due by `end`, with the clock at its moment. True if there was
        one."""
        if self._due and self._due[0][0] <= end:
            when, _, what = heapq.heappop(self._due)
            self.t = max(self.t, when)
            what()
            return True
        return False

    def get(self, q, timeout):
        end = self.t + max(0.0, timeout)
        while True:
            try:
                return q.get_nowait()
            except queue.Empty:
                pass
            if not self._until(end):
                break
        self.t = max(self.t, end)  # what was due may have moved it past `end` (`step`)
        if self.t > self.limit:
            raise Overrun("the set clock passed %g s" % self.limit)
        raise queue.Empty

    def sleep(self, secs):
        end = self.t + max(0.0, secs)
        while self._until(end):
            pass
        self.t = max(self.t, end)


class Overrun(Exception):
    """A run on a set clock went on past its limit."""
