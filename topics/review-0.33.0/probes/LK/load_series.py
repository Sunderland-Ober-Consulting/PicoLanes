"""Probe LK: a line by line port of series_put, series_cut, put_sample and past_series_mean of
lookout/past.c (e09f020). It imports nothing of the project, and opens and writes nothing."""
import random

SAMPLE = 10.0


def put(s, when, v):
    at = len(s)
    while at > 0 and s[at - 1][0] > when:
        at -= 1
    if at > 0 and s[at - 1][0] == when:
        s[at - 1][1] = v
        return
    if at > 0 and s[at - 1][1] == v and at == len(s):
        return
    s.insert(at, [when, v])


def sample(s, when, busy):
    frm = when - SAMPLE
    last = s[-1] if s else None
    if last and last[1] < 0 and last[0] >= frm and last[0] < when:
        frm = last[0]
    put(s, frm, busy)
    put(s, when, -1)


def cut(s, frm, to):
    s[:] = [x for x in s if x[0] < frm or x[0] >= to]


def known(s, frm, to):
    """The seconds between `frm` and `to` with a value, and the longest stretch with none."""
    total = longest = run = 0.0
    pts = [frm] + [x[0] for x in s if frm < x[0] < to] + [to]
    for a, b in zip(pts, pts[1:]):
        v = -1
        for w, x in s:
            if w <= a:
                v = x
        if v >= 0:
            total += b - a
            run = 0.0
        else:
            run += b - a
            longest = max(longest, run)
    return total, longest


def case(name, times, end):
    """The answer about [T, end) taken into a series that is empty, and into one that has the
    samples after `end` already, as when a view is made longer."""
    t0 = times[0]
    for title, newer in (("empty", False), ("newer samples there", True)):
        s = []
        if newer:
            for t in times:
                if t > end:
                    sample(s, t, 5.0)
        cut(s, t0 - SAMPLE, end)
        for i, t in enumerate(times):
            if t - SAMPLE < end:
                sample(s, t, 3.0 + i % 2)
        total, longest = known(s, t0, end)
        print("%-34s %-20s known %6.2f of %6.2f s, longest gap %6.3f s" % (name, title, total, end - t0, longest))


T = 1765302600.0
case("spacing 9.999 s", [round(T + 9.999 * i, 3) for i in range(13)], T + 60)
case("spacing 10.000 s, as stamped", [round(T + 0.137 + 10.0 * i, 3) for i in range(13)], T + 60)
case("spacing 10.12 s", [round(T + 10.12 * i, 3) for i in range(13)], T + 60)
random.seed(1)
t, times = T, []
for _ in range(13):
    times.append(round(t, 3))
    t += 10 + random.random() * 0.25
case("spacing 10 to 10.25 s (TICK)", times, T + 60)
