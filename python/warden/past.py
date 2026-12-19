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
        self.levels = []  # (when, budget): the lanes to share, each time they changed
        # (warden, job id) -> the job's own row: its name, label, and when it came and went. The
        # warden is None for this one's jobs (`job`, `went`), its number for an earlier one's
        # (`load`); a row goes once its job went before what the record keeps.
        self.jobs = {}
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

    def load(self, recs, levels, since, jobs=None):
        """What earlier Wardens left in the store (`store.recent`), before anything of this
        one's: records that have ended, each with its `warden`, the budget's levels, and from
        when they are whole; and the rows of their jobs (`store.jobs`). They are this Warden's
        record from then on, for every monitor."""
        recs = sorted(recs, key=lambda r: r["to"])
        self.closed[:0] = recs
        self.ends[:0] = [r["to"] for r in recs]
        self.levels[:0] = [v for v in levels if v[0] < self.began]
        self.since = min(self.since, since)
        for key, row in (jobs or {}).items():
            self.jobs.setdefault(key, row)

    def rows(self, recs):
        return rows(self.jobs, recs)

    def level(self, at, budget):
        if not self.levels or self.levels[-1][1] != budget:
            self.levels.append((at, budget))
            if self.store is not None:
                self.store.level(at, budget)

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


def levels_in(levels, start, end):
    """The budget's levels over a stretch, as a `units` answer gives them (spec/monitor.md
    section 8a): the one in force at `start`, if any, and each change before `end`; `None` from
    where no Warden ran."""
    out = []
    for at, budget in levels:
        if at <= start:
            out = [[at, budget]]
        elif at < end:
            out.append([at, budget])
    return out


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
    return {"step": step, "steps": n, "jobs": out[0], "services": out[1], "budget": budget}
