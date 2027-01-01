"""How long the runs of a stretch took, by their size, from Warden's history: to compare the order
in which jobs are served before and after release 0.38.0 (topics/long-jobs.md section 5). It
only reads.

    python topics/run-times.py "2026-12-25 00:00" "2027-01-01 13:32"
    python topics/run-times.py "2027-01-01 13:32"                        up to now

A run is counted from its first unit's offer to its last unit's end, the time the machine slept
left out; its size is the lane-seconds it held. Two stretches compare only as far as the machine was
as busy: the first line says how many runs there were at once and the lanes in use."""

import os
import sqlite3
import statistics
import sys
import time
from collections import Counter

SIZES = (30, 100, 300, 1000, 3000, float("inf"))


def main(words):
    start, end = [time.mktime(time.strptime(w, "%Y-%m-%d %H:%M")) for w in words[:2]] + (
        [time.time()] if len(words) < 2 else []
    )
    path = os.path.join(os.environ["LOCALAPPDATA"], "Lanes", "history.db").replace("\\", "/")
    db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    sleeps = []
    slept = "select began, ended from slept where ended > ? order by began"
    for a, b in db.execute(slept, (start,)):
        if sleeps and a <= sleeps[-1][1]:
            sleeps[-1][1] = max(sleeps[-1][1], b)
        else:
            sleeps.append([a, b])

    def awake(t):
        return t - sum(min(b, t) - a for a, b in sleeps if a < t)

    runs, size = {}, Counter()
    for job, kind, w, a, b, waited in db.execute(
        "select job, kind, w, began, ended, waited from held where job is not null and "
        "ended is not null and kind in (0, 1) and (inside is null or kind = 1) and "
        "began >= ? and began < ?",
        (start, end),
    ):
        a, b = awake(a), awake(b)
        size[job] += w * (b - a)
        if kind == 0:
            first, last = runs.get(job, (a, b))
            runs[job] = min(first, a - (waited or 0.0)), max(last, b)
    # A run that the stretch cuts off at either end is left out.
    inside = "select n from job where came >= ? and went < ?"
    whole = {n for (n,) in db.execute(inside, (start, end))}
    took = {n: b - a for n, (a, b) in runs.items() if n in whole}
    going = sum(took.values())
    spans, busy, last = sorted(runs.values()), 0.0, 0.0
    for a, b in spans:  # the time in which any run was there
        busy += max(0.0, b - max(a, last))
        last = max(last, b)
    print(
        "%d runs; in the %.1f h with any: %.1f at once and %.1f lanes in use, on the average"
        % (len(took), busy / 3600, going / busy, sum(size.values()) / busy)
    )
    print("lane-seconds     runs   median     mean   nine in ten")
    low = 0
    for high in SIZES:
        got = sorted(t for n, t in took.items() if low <= size[n] < high)
        if got:
            figures = statistics.median(got), statistics.mean(got), got[len(got) * 9 // 10]
            print("%5s to %-6s %6d %8.0f %8.0f %8.0f" % (low, high, len(got), *figures))
        low = high
    figures = len(took), statistics.median(took.values()), going / len(took)
    print("all             %6d %8.0f %8.0f" % figures)


if __name__ == "__main__":
    main(sys.argv[1:])
