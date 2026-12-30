"""What ran, as Warden keeps it in memory for a monitor that asks (spec/monitor.md section 8).

A record for each thing that held lanes: a unit, a build's further lane, a job's block, a
service's lanes while they counted. Each has when it began and when it ended, by the
machine's clock, and is kept for `keep` seconds after its end. The record is made whether a
monitor watches or not, and is lost with the Warden that made it; `store.py` has it on disk.

Nothing here decides anything: `dispatch.py` does not know that a record is kept.
"""

import bisect
import math
import time

KEEP = 7200.0  # seconds a record is kept after its end
MOST = 50000  # the records kept at most: above them the oldest go, whatever their age
PART = 500  # the records in one part of an answer: some 3 ms of the loop's time
ASKED = 16  # the answers one connection may have unfinished
STEPS = 2000  # the steps a `lanes` answer has at most
STEP = 0.1  # the shortest step, in seconds
CAUSES = 200  # the snapshots one answer has at most, the last of its stretch
SAMPLE = 10.0  # seconds over which the machine's busy processors are averaged and kept
JOIN = 1.0  # how much longer than that a sample may be, if the one before it ended then


def clock():
    """The machine's time as Warden says it to a monitor and keeps it on record: to the
    millisecond, cut down and not rounded. A time rounded up is ahead of the clock, and a
    monitor that reads it within that half millisecond finds a grant begun in the future."""
    t = time.time()
    at = math.floor(t * 1000.0) / 1000.0
    return at if at <= t else at - 0.001


class Past:
    def __init__(self, now, keep=KEEP, most=MOST):
        self.keep, self.most = keep, most
        self.since = now  # from when the record is whole
        self.began = now  # when this Warden began: what is before is an earlier one's
        self.open = {}  # what holds lanes now -> its record
        self.closed = []  # the records of what has ended, in the order of their ends
        self.ends = []  # the ends of those, for the search
        # (when, budget, on, held, busy): the lanes to share, whether the brake was on and the
        # lanes it held back (None for a Warden with no brake), each time one changed; and the
        # machine's busy processors over the `SAMPLE` seconds before `when`, on a row of its
        # own each `SAMPLE` seconds, None on the others (owner, 2026-12-20: the brake and the
        # load are kept, so that they can be plotted).
        self.levels = []
        # (warden, job id) -> the job's own row: its name, label, and when it came and went. The
        # warden is None for this one's jobs (`job`, `went`), its number for an earlier one's
        # (`load`); a row goes once its job went before what the record keeps.
        self.jobs = {}
        # What kept the machine busy while the brake was on (`causes.py`), by time.
        self.causes = []
        self.store = None  # who keeps it on disk too (`store.py`), if anyone
        self.used = lambda: None  # the lanes in use now, for the store's rows
        self.n = 0  # the records the store was told of
        self.numbers = {}  # what holds lanes now -> its record's number there

    def begin(self, key, at, rec, waited=None, behind=None):
        """What `key` names holds lanes from now on. How long it had waited for them since it was
        offered, and the first resource it was passed over for, go to the store alone: they are
        no members of a record."""
        rec.update({"from": at, "to": None, "end": None})
        self.open[key] = rec
        if self.store is not None:
            self.n += 1
            self.numbers[key] = self.n
            self.store.begin(self.n, rec, self.used(), waited, behind)
        return rec

    def end(self, key, at, **more):
        """What `key` names has ended. Nothing if it is not on record as running. `slept`, a
        run the machine slept through, goes to the store alone, which keeps no expected time of
        it; it is no member of a record."""
        slept = more.pop("slept", False)
        rec = self.open.pop(key, None)
        if rec is None:
            return
        at = max(at, rec["from"])
        rec.update(more, to=at)
        if self.store is not None:
            self.n += 1
            self.store.end(self.numbers.pop(key, self.n), dict(rec, slept=True) if slept else rec)
        # In the order of their ends, also when the machine's clock was set back.
        i = bisect.bisect_right(self.ends, at)
        self.ends.insert(i, at)
        self.closed.insert(i, rec)

    def gone(self, job, at):
        """A job went: what it still had running ends with it."""
        for key in [k for k in self.open if k[0] != "service" and k[1] == job]:
            self.end(key, at, end="gone")

    def job(self, ident, name, label, at):
        """A job came."""
        self.jobs[None, ident] = {
            "job": ident,
            "name": name,
            "label": label,
            "came": at,
            "went": None,
        }

    def went(self, ident, at):
        """A job went."""
        row = self.jobs.get((None, ident))
        if row is not None:
            row["went"] = at

    def load(self, recs, levels, since, jobs=None, causes=()):
        """What earlier Wardens left in the store (`store.recent`), before anything of this
        one's: records that have ended, each with its `warden`, the budget's levels, and from
        when they are whole; the rows of their jobs (`store.jobs`); and their snapshots of what kept
        the machine busy (`store.causes`). They are this Warden's record from then on, for every
        monitor."""
        recs = sorted(recs, key=lambda r: r["to"])
        self.closed[:0] = recs
        self.ends[:0] = [r["to"] for r in recs]
        self.levels[:0] = [v for v in levels if v[0] < self.began]
        self.since = min(self.since, since)
        self.causes[:0] = causes
        for key, row in (jobs or {}).items():
            self.jobs.setdefault(key, row)

    def rows(self, recs):
        return rows(self.jobs, recs)

    def level(self, at, budget, on=None, held=None, busy=None):
        """The lanes to share and the brake now; with `busy`, a sample of the machine's load."""
        if busy is None and self.levels and tuple(self.levels[-1][1:4]) == (budget, on, held):
            return
        self.levels.append((at, budget, on, held, busy))
        if self.store is not None:
            self.store.level(at, budget, on, held, busy)

    def cause(self, what):
        """A snapshot of what kept the machine busy while the brake was on."""
        self.causes.append(what)
        if self.store is not None:
            self.store.cause(what)

    def prune(self, now):
        """Let go of what ended more than `keep` seconds ago, and of the oldest above `most`."""
        n = bisect.bisect_left(self.ends, now - self.keep)
        self.since = max(self.since, now - self.keep)
        if len(self.ends) - n > self.most:
            n = len(self.ends) - self.most
            self.since = max(self.since, self.ends[n - 1])
        if n:
            del self.closed[:n], self.ends[:n]
        while len(self.levels) > 1 and self.levels[1][0] <= self.since:
            del self.levels[0]
        while self.causes and self.causes[0]["at"] < self.since:
            del self.causes[0]
        for key in [k for k, row in self.jobs.items() if (row["went"] or now) < self.since]:
            del self.jobs[key]

    def units(self, start, end):
        """The records of what ran at any time between `start` and `end`: those that have
        ended, in the order of their ends, and then those that still run."""
        i = bisect.bisect_left(self.ends, start)
        return [r for r in self.closed[i:] if r["from"] < end] + [
            dict(r) for r in self.open.values() if r["from"] < end
        ]

    def lanes(self, start, end, step, now):
        return lanes(self.units(start, end), list(self.levels), start, end, step, now)


def rows(jobs, recs, more=None):
    """The rows of the jobs that `recs` are of, from `jobs` as `Past.jobs` has them, as an
    answer gives them (spec/monitor.md section 8a): an earlier Warden's say which. `more` has
    rows read from the file for the jobs `jobs` has none of. A job of which no row is known has
    none."""
    out, seen = [], set()
    for r in recs:
        key = (r.get("warden"), r.get("job"))
        if key[1] is None or key in seen:
            continue
        seen.add(key)
        row = jobs.get(key) or (more or {}).get(key)
        if row is not None:
            out.append(dict(row, **({"warden": key[0]} if key[0] is not None else {})))
    return out


def _changes(levels, start, end, value):
    """The changes of `value(level)` over a stretch: the one in force at `start`, if any, and
    each change before `end`."""
    out = []
    for v in levels:
        x = value(v)
        if v[0] <= start:
            out = [[v[0]] + x]
        elif v[0] < end and (not out or out[-1][1:] != x):
            out.append([v[0]] + x)
    return out


def levels_in(levels, start, end):
    """The budget's levels over a stretch, as a `units` answer gives them (spec/monitor.md
    section 8a): the one in force at `start`, if any, and each change before `end`; `None` from
    where no Warden ran."""
    return _changes(levels, start, end, lambda v: [v[1]])


def brakes_in(levels, start, end):
    """The brake over a stretch, as a `units` answer gives it: `[when, on, held]` for the one
    in force at `start` and each change before `end`; `on` and `held` `None` where there was
    no brake or no Warden."""
    return _changes(levels, start, end, lambda v: [_at(v, 2), _at(v, 3)])


def busy_in(levels, start, end):
    """The machine's load over a stretch: `[when, busy]` for each sample that covers some of it,
    each the mean of the `SAMPLE` seconds before `when`."""
    return [
        [v[0], v[4]]
        for v in levels
        if _at(v, 4) is not None and start < v[0] and v[0] - SAMPLE < end
    ]


def _at(v, i):
    """A member of a level, None where it has not that many: one of an older store."""
    return v[i] if len(v) > i else None


def _means(pieces, start, end, step, n):
    """For each step, the mean of a value over the part of the step that `pieces`, each
    (from, to, value), cover; None for a step they do not cover."""
    sums, cover = [0.0] * n, [0.0] * n
    for a, b, v in pieces:
        a, b = max(a, start), min(b, end)
        if b <= a:
            continue
        for x in range(
            min(n - 1, int((a - start) / step)), min(n - 1, int((b - start) / step)) + 1
        ):
            lo, hi = max(a, start + x * step), min(b, start + (x + 1) * step)
            if hi > lo:
                sums[x] += (hi - lo) * v
                cover[x] += hi - lo
    return [round(sums[x] / cover[x], 2) if cover[x] > 0 else None for x in range(n)]


def _held(levels, now):
    """The lanes the brake held back, as pieces: every free one while it was on."""
    for k, v in enumerate(levels):
        on, held = _at(v, 2), _at(v, 3)
        if on is None or v[1] is None:
            continue
        to = levels[k + 1][0] if k + 1 < len(levels) else now
        yield v[0], to, (held or 0) if on else 0


def _busy(levels):
    """The machine's load, as pieces: each sample over the seconds before it, back to the one
    before if that is nearer than `SAMPLE`, or up to `JOIN` further (owner, 2026-12-30)."""
    last = None
    for v in levels:
        busy = _at(v, 4)
        if busy is None:
            continue
        since = v[0] - SAMPLE
        yield last if last is not None and last >= since - JOIN else since, v[0], busy
        last = v[0]


def lanes(recs, levels, start, end, step, now):
    """The lanes in use between `start` and `end`, in steps, from the records `recs` and the
    budget's `levels`: for each job and each service the mean of its lanes over each step,
    from the first step in which it had any to the last; and the lanes to share at each
    step's beginning. It reads its arguments and nothing else, so that Warden can have it
    worked out away from the thread that dispatches."""
    span = max(0.0, end - start)
    if isinstance(step, bool) or not isinstance(step, (int, float)) or step <= 0:
        step = max(1.0, span / 120)
    step = max(float(step), STEP, span / STEPS)
    n = 0
    while start + n * step < end:
        n += 1
    jobs, services = {}, {}
    for r in recs:
        if r.get("inside"):
            continue  # its lanes are its job's block's, which has its own record
        a, b = max(r["from"], start), min(now if r["to"] is None else r["to"], end)
        if b <= a:
            continue
        if "service" in r:
            s = services.setdefault(r["key"], {"key": r["key"], "name": r["service"]})
        else:
            s = jobs.setdefault((r.get("warden"), r["job"]), {"job": r["job"], "name": r["name"]})
        if "warden" in r:
            s["warden"] = r["warden"]  # an earlier one's: its ids are its own
        sums = s.setdefault("sums", {})
        i, j = min(n - 1, int((a - start) / step)), min(n - 1, int((b - start) / step))
        if i == j:
            sums[i] = sums.get(i, 0.0) + (b - a) * r["w"]
            continue
        sums[i] = sums.get(i, 0.0) + (start + (i + 1) * step - a) * r["w"]
        for x in range(i + 1, j):
            sums[x] = sums.get(x, 0.0) + step * r["w"]
        sums[j] = sums.get(j, 0.0) + (b - (start + j * step)) * r["w"]
    out = []
    for series in (jobs, services):
        rows = []
        for s in series.values():
            sums = {i: v for i, v in s.pop("sums").items() if v > 0}
            if not sums:
                continue
            first, last = min(sums), max(sums)
            s["first"] = first
            s["lanes"] = [
                round(sums.get(i, 0.0) / min(step, end - (start + i * step)), 2)
                for i in range(first, last + 1)
            ]
            rows.append(s)
        out.append(sorted(rows, key=lambda s: s["first"]))
    budget, k = [], 0
    for i in range(n):
        while k < len(levels) and levels[k][0] <= start + i * step:
            k += 1
        budget.append(levels[k - 1][1] if k else None)
    return {
        "step": step,
        "steps": n,
        "jobs": out[0],
        "services": out[1],
        "budget": budget,
        "held": _means(_held(levels, now), start, end, step, n),
        "busy": _means(_busy(levels), start, end, step, n),
    }
