"""One long job beside sessions that each submit a short job again as soon as the last is over, on
Warden's own `dispatch.py` and a set clock: what the long job gets (topics/long-jobs.md section 6).
A change of the order in which jobs are served is tried on it.

    python topics/barrage.py                     by the defaults
    python topics/barrage.py boost=30            with settings of `dispatch.Settings`
    python topics/barrage.py order=least

A unit takes 0.6 to 1.4 of its time and a session comes back after 0.5 to 1.5 s, so that nothing
falls in step: with equal times a rule looked better than it was. It takes some ten seconds.
"""

import heapq
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))

from warden.dispatch import Settings, Warden
from warden.plan import Plan

LENGTH = 1200.0  # seconds of the set clock
WINDOW = 24  # units of the long job on offer
CASES = ((12, 1), (20, 1), (40, 1), (30, 2), (20, 4), (40, 4), (6, 20), (12, 20))


def trial(sessions, units, settings):
    """(the long job's mean lanes, the longest it was given nothing, a short job's median)."""
    rnd, events, seq = random.Random(5), [], 0
    d = Warden(Settings(budget=12, overdraft=0, **settings))
    left, ends = {}, []  # a short job: [units left, when it came, its session]

    def push(t, *what):
        nonlocal seq
        seq += 1
        heapq.heappush(events, (t, seq, what))

    def come(now, name, n, secs, session=None):
        d.hello(name, now)
        plan = d.jobs[name].plan = Plan()
        plan.whole = True
        left[name] = [n, now, session]
        for k in range(1, n + 1):
            plan.add(k, secs)
            if k <= WINDOW:
                d.offer(name, now, k, kind="unit", w=1, expect=secs, usual=secs)

    come(0.0, "long", 6000, 10.0)
    for i in range(sessions):
        push(0.1 + 0.37 * i, "come", i, 0)
    k_next, got, longest, last, tick = WINDOW + 1, 0.0, 0.0, 0.0, 0.0
    while tick < LENGTH:
        if events and events[0][0] <= tick:
            now, _, what = heapq.heappop(events)
            if what[0] == "come":
                come(now, "s%d-%d" % what[1:], units, 5.0, what[1:])
            else:
                _, job, k, took = what
                d.done(job, k, now, took)
                d.jobs[job].plan.over(k)
                left[job][0] -= 1
                if not left[job][0]:
                    _, came, (i, m) = left.pop(job)
                    d.bye(job)
                    ends.append(now - came)
                    push(now + 0.5 + rnd.random(), "come", i, m + 1)
        else:
            now, tick = tick, tick + 0.5
        for m in d.dispatch(now):
            if m[0] != "go":
                continue
            took = (10.0 if m[1] == "long" else 5.0) * (0.6 + 0.8 * rnd.random())
            push(now + took, "done", m[1], m[2], took)
            if m[1] == "long":
                d.offer("long", now, k_next, kind="unit", w=1, expect=10.0, usual=10.0)
                k_next += 1
                got += min(took, LENGTH - now)
                longest, last = max(longest, now - last), now
    ends.sort()
    return got / LENGTH, max(longest, LENGTH - last), ends[len(ends) // 2]


def main(words):
    settings = {}
    for word in words:
        name, value = word.split("=", 1)
        settings[name] = value if name == "order" else float(value)
    print(
        "%-28s %11s %18s %15s" % ("short jobs", "long: lanes", "longest no start", "short: median")
    )
    with ProcessPoolExecutor(4) as pool:
        runs = [pool.submit(trial, sessions, units, settings) for sessions, units in CASES]
        for (sessions, units), run in zip(CASES, runs, strict=True):
            what = "%d sessions, %d x 5 s" % (sessions, units)
            print("%-28s %11.1f %16.0f s %13.0f s" % ((what,) + run.result()))


if __name__ == "__main__":
    main(sys.argv[1:])
