"""How long work waited, by the history on disk (topics/history-store.md section 9).

    python -m warden.waits [HOURS] [--job PROJECT:JOB] [--file HISTORY.DB]

Of the jobs that came in the last HOURS (24), or of one of that name: how long each step took
before its first unit ran; how long its units were on offer before they had their lanes, and what
they were first held up for; and the lanes that stood free meanwhile, of every job. It only reads,
and needs no Warden. What ran before a Warden that records waits is left out, and so is the time
the machine slept, since a Warden that records that too.
"""

import argparse
import os
import sys
import time
from collections import defaultdict

from . import store

LANES = "lanes alone"
STEPS = (
    ("Drover's start, to Warden", "started", "came"),
    ("services and holds, to `welcome`", "came", "welcomed"),
    ("the list, to its first offer", "welcomed", "offered"),
    ("the first unit's wait", "offered", "first"),
    ("in all", "started", "first"),
)


def free_lanes(held, waits, levels, end):
    """(lane-seconds that stood free while a unit that would have fitted waited for lanes alone,
    lane-seconds there were to share). `held`: (lanes, from, to) of all that held lanes; `waits`:
    (lanes, from, to) of the units' waits; `levels`: (when, budget or None), or (when, budget or
    None, whether the brake was on), in order; `end`: when the last level ends. No lane stands
    free while the brake holds it (the review of 0.29.0, DE-1's rest)."""
    moves = [(v[0], 0, (v[1], len(v) > 2 and bool(v[2]))) for v in levels if v[0] < end]
    for kind, spans in ((1, held), (2, waits)):
        for w, a, b in spans:
            if b > a:
                moves += [(a, kind, w), (b, -kind, w)]
    moves.sort(key=lambda m: m[0])
    moves.append((end, None, None))
    budget, braked, used, waiting = None, False, 0, defaultdict(int)
    idle = there = 0.0
    last = moves[0][0]
    for at, kind, v in moves:
        at = min(at, end)
        if budget is not None and at > last:
            free = budget - used
            there += budget * (at - last)
            if free > 0 and not braked:
                fit = sum(w * n for w, n in waiting.items() if w <= free)
                idle += min(free, fit) * (at - last)
        last = max(last, at)
        if kind == 0:
            budget, braked = v
        elif kind in (1, -1):
            used += kind * v
        elif kind is not None:
            waiting[v] += 1 if kind == 2 else -1
    return idle, there


def sleeps(db, since):
    """(from, to) of each time the machine slept that ended after `since`, in order, those that two
    Wardens saw as one. None in a file from before a Warden that records them."""
    if not db.execute("select 1 from sqlite_master where name = 'slept'").fetchone():
        return []
    out = []
    for a, b in db.execute(
        "select began, ended from slept where ended > ? order by began", (since,)
    ):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def figures(path, since, now, name=None):
    """What the file has of the jobs that came from `since` on: {"jobs": their number, "steps":
    {step: [seconds]}, "units": {what they waited for: [seconds]}, "free": `free_lanes`}."""
    db = store._reader(path)
    try:
        db.execute("begin")
        if "waited" not in {r[1] for r in db.execute("pragma table_info(held)")}:
            raise ValueError("%s is from before a Warden that records waits" % path)
        slept = sleeps(db, since)

        def awake(t):
            """The moment `t` on a clock that stands still while the machine sleeps."""
            return None if t is None else t - store.asleep(slept, since, t)

        jobs = {
            n: dict(
                zip(
                    ("name", "started", "came", "welcomed", "offered"),
                    (name_, *map(awake, row)),
                    strict=False,
                )
            )
            for n, name_, *row in db.execute(
                "select n, name, started, came, welcomed, offered from job where came >= ? "
                "and welcomed is not null",
                (since,),
            )
        }
        held, waits, units = [], [], defaultdict(list)
        for job, w, inside, began, ended, waited, behind in db.execute(
            "select job, w, inside, began, ended, waited, behind from held "
            "where began >= ? or ended is null or ended >= ?",
            (since, since),
        ):
            ran = began >= since
            began, ended = awake(max(began, since)), awake(now if ended is None else ended)
            if not inside:
                held.append((w, began, ended))
            if waited is None or not ran:
                continue
            if behind is None:
                waits.append((w, max(began - waited, since), began))
            j = jobs.get(job)
            if j is not None:
                j["first"] = min(began, j.get("first", began))
                if name is None or j["name"] == name:
                    units[behind or LANES].append(waited)
        # The lanes are reckoned from the first job whose waits are known.
        start = min((j["came"] for j in jobs.values()), default=awake(now))
        levels = [
            (max(awake(v[0]), start), v[1], v[2]) for v in store._levels(db, since, now, None)
        ]
    finally:
        db.close()
    mine = [j for j in jobs.values() if name is None or j["name"] == name]
    steps = {
        step: [max(0.0, j[b] - j[a]) for j in mine if j.get(a) and j.get(b)] for step, a, b in STEPS
    }
    return {
        "jobs": len(mine),
        "steps": steps,
        "units": dict(units),
        "free": free_lanes(held, waits, levels, awake(now)) if levels else (0.0, 0.0),
    }


def line(what, secs):
    secs = sorted(secs)
    if not secs:
        return "  %-34s %7s" % (what, "--")
    at = [secs[min(len(secs) - 1, int(q * len(secs)))] for q in (0.5, 0.9)]
    return "  %-34s %7d %9.2f %9.2f %9.1f %10.0f" % (what, len(secs), *at, secs[-1], sum(secs))


def text(got, hours, name=None):
    head = "  %-34s %7s %9s %9s %9s %10s"
    columns = ("number", "median", "9 in 10", "longest", "sum")
    out = ["%d job(s)%s in %g h, in seconds" % (got["jobs"], " " + name if name else "", hours)]
    out += [head % (("before the first unit",) + columns)]
    out += [line(step, got["steps"][step]) for step, _, _ in STEPS]
    out += [head % (("a unit on offer, held up for",) + columns)]
    units = sorted(got["units"].items(), key=lambda u: -sum(u[1]))
    out += [line(what, secs) for what, secs in units]
    idle, there = got["free"]
    out.append(
        "lanes free while a unit that would fit waited for lanes alone: %.0f lane-seconds of "
        "%.0f, %.1f%%, every job counted" % (idle, there, 100 * idle / there if there else 0)
    )
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m warden.waits")
    ap.add_argument("hours", nargs="?", type=float, default=24.0)
    ap.add_argument("--job", metavar="PROJECT:JOB")
    ap.add_argument("--file")
    a = ap.parse_args(argv)
    path = a.file or os.path.join(os.environ.get("LOCALAPPDATA", "."), "Lanes", "history.db")
    now = time.time()
    try:
        print(text(figures(path, now - a.hours * 3600.0, now, a.job), a.hours, a.job))
    except (ValueError, store.sqlite3.Error) as e:
        print("warden.waits: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
