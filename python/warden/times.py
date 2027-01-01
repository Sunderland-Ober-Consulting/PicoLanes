"""How long a unit takes, as Warden knows it from what ran since it started, and when a job
is expected to end (topics/history-store.md sections 4 and 5).

A unit is known by its project, its job, the job's parameters and its own full name. Of each
such name Warden keeps the wall times of its last passing runs; the expected time is the
middle one. A run that did not pass is not counted. It is all in memory; a Warden that keeps
a history (`store.py`) begins with the times that the file has.

The times are shown to a monitor and to `drover status`. The owner first had history for
monitoring and diagnostics only (2026-12-09), and has let two uses in since: a job is sent its
units' times in `welcome`, for the order of its own offers by chain length (2026-12-13;
topics/chain-order.md), and a unit whose list expects nothing is let through on a lane kept for a
wide one if it is short by them (2026-12-30; `dispatch.Offer.short`). The third is whose job comes
first (2027-01-01; `Times.sure`, `plan.py`, `dispatch.Warden.rank`), by no time that is in doubt.
"""

import collections
import statistics

RUNS = 10  # the passing runs of one name that are kept
APART = 3.0  # the longest of its last times over the shortest: above it a time is in doubt
LEAST = 0.5  # seconds: a shorter time counts as this one for that
NAMES = 50000  # the names kept at most: above them, the one longest without a run goes
SETTLE = 1.0  # an expected end is said again when it has moved by this many seconds


def number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def key(job):
    """What a job's units are known by, beside their own names, from the `job` of its
    `hello`: project, job and the parameters the run was given."""
    params = job.get("params")
    return (
        str(job.get("project", "?")),
        str(job.get("job", "?")),
        tuple(sorted((str(k), str(v)) for k, v in params.items()))
        if isinstance(params, dict)
        else (),
    )


class Times:
    def __init__(self, runs=RUNS, names=NAMES):
        self.runs, self.names = runs, names
        self.walls = {}  # name -> its last passing runs' wall times, the newest
        # last; the name that ran last is last
        self.figures = {}  # name -> (middle, longest), worked out when asked for
        self.measured = set()  # the names whose CPU time was measured, at least once

    def passed(self, name, wall):
        """A unit of that name passed, in `wall` seconds."""
        if not number(wall) or wall < 0:
            return
        runs = self.walls.pop(name, None)
        if runs is None:
            runs = collections.deque(maxlen=self.runs)
        runs.append(float(wall))
        self.walls[name] = runs
        self.figures.pop(name, None)
        while len(self.walls) > self.names:
            old = next(iter(self.walls))
            del self.walls[old]
            self.figures.pop(old, None)
            self.measured.discard(old)

    def sure(self, name):
        """The seconds a unit of that name takes, for whose work comes first, or None where that is
        in doubt (the owner, 2027-01-01): no passing run on record; a CPU time that was never
        measured; or times so far apart that the name stands for unlike work, or for a
        build that now has much to do and now nothing."""
        runs = self.walls.get(name)
        if not runs or name not in self.measured:
            return None
        if len(runs) >= 3 and max(runs) > APART * max(LEAST, min(runs)):
            return None
        return self.of(name)[0]

    def earlier(self, walls):
        """The times an earlier Warden left, [(name, [wall, ...]), ...], the name that ran last
        being last: all of them are older than those that are here."""
        own, self.walls, self.figures = self.walls, {}, {}
        for name, runs in list(walls) + list(own.items()):
            for wall in runs:
                self.passed(name, wall)

    def of(self, name):
        """(the middle one of its last passing runs' wall times, the longest of them), or
        None for a name with no passing run on record."""
        got = self.figures.get(name)
        if got is None:
            runs = self.walls.get(name)
            if not runs:
                return None
            got = self.figures[name] = (round(statistics.median(runs), 3), round(max(runs), 3))
        return got


def of_job(times, job):
    """{name: expected seconds} of every unit of the job's `key` that has a passing run on
    record: what the job is sent in `welcome`."""
    n = len(job)
    return {
        name[n]: times.of(name)[0]
        for name in list(times.walls)
        if len(name) == n + 1 and name[:n] == job
    }


def shown(times, job, listed, names):
    """The expected time of each of `names`, the units of one job, for a monitor:
    {name: [seconds, the longest of the runs they are from]}. A name with no run on record
    has what its list expected, and no longest; one with neither is left out, and its time
    is not known. `job` is the job's `key`; `listed` has what each unit's list said of it."""
    out = {}
    for n in names:
        got = times.of(job + (n,))
        if got is not None:
            out[n] = [got[0], got[1]]
        elif number((listed.get(n) or {}).get("expect")):
            out[n] = [listed[n]["expect"], None]
    return out


def end(waiting, running, lanes, final):
    """A job's expected end, the simple figure: the expected lane-seconds left, over the
    lanes the job has now, and not less than the longest unit left.

    `waiting` has (expected seconds or None, lanes) for each unit that waits; `running` has
    (expected seconds or None, the longest of its runs or None, lanes, seconds it has run)
    for each that runs, a build with every lane it holds. One that has run longer than expected is
    reckoned by the longest of its runs; past that too, it has nothing left. Returns the
    lane-seconds of the units that wait; the seconds until the end, or None; and how many
    units have no expected time. There is no end to say while a process has not listed
    (`final` is false), while the job has no lane, or when no unit's time is known."""
    left = longest = 0.0
    unknown = 0
    for secs, w in waiting:
        if secs is None:
            unknown += 1
            continue
        left += secs * w
        longest = max(longest, secs)
    total = left
    for secs, most, w, ran in running:
        if secs is None:
            unknown += 1
            continue
        if ran > secs and most is not None:
            secs = most
        rest = max(0.0, secs - ran)
        total += rest * w
        longest = max(longest, rest)
    if not final or lanes <= 0 or unknown == len(waiting) + len(running):
        return left, None, unknown
    return left, max(total / lanes, longest), unknown
