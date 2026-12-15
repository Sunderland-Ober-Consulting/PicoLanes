"""Warden's time, in one place (the review of 0.17.2, TE4).

Every decision Warden makes over time reads one `Clock`: the silence of a job, the grace of
a lost one, the wait limits, the hold of a service, the monitors' batches, the record's
moments. A test gives the server a `SetClock`, and its time then passes only when the test
says so (`python/tests/virtual.py`).

What is left out: the wait for what is queued to be written as Warden stops
(`Connections.close`) and the stop of `serve_logged`, which time real threads; the history
store's retry after a file is found unfit (`store.py`), which times the disk."""

from lanebase.awake import now as awake
from lanebase.awake import slept_since

from .past import clock as stamp


class Clock:
    """The machine's clocks, as Warden reads them."""

    def __init__(self):
        self.t0 = awake()

    def now(self):
        """Seconds since Warden began, less the time the machine slept (`lanebase.awake`)."""
        return awake() - self.t0

    def at(self):
        """The machine's time, as said to a monitor and kept on record (`past.clock`)."""
        return stamp()

    def slept_since(self, t):
        """Whether the machine slept since `t`, a time `now` gave."""
        return slept_since(self.t0 + t)


class SetClock(Clock):
    """A clock a test sets: it stands still until `step` moves it, and the machine never
    sleeps. `at` is `now` after a moment in the year 2026, to the millisecond."""

    START = 1_790_000_000.0

    def __init__(self, at=START):
        self.t, self.base = 0.0, at

    def now(self):
        return self.t

    def at(self):
        return round(self.base + self.t, 3)

    def slept_since(self, t):
        return False

    def step(self, seconds):
        self.t += seconds
