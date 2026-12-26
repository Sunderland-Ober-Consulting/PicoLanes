"""P1: a wide unit that waits for a resource held by a long unit: how much of the machine idles."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))
from warden.dispatch import Settings, Warden


def run(with_c, hold=600.0, cw=6, expect_a=None, stream_expect=None):
    w = Warden(Settings(budget=12))
    w.declare("X", 1)
    for j in "ABC":
        w.hello(j, 0.0)
    k = [0]
    running = {}  # (job,k) -> end
    def offer(job, **spec):
        k[0] += 1
        w.offer(job, now, k[0], **spec)
        return k[0]
    now = 0.0
    offer("A", needs=[("X", "place")], expect=expect_a)
    durs = {}
    lane_secs = 0.0
    idle_log = []
    c_at = None
    granted_c = None
    t = 0
    nb = 0
    while now < hold + 60:
        # B keeps 20 units of 10 s on offer
        while sum(1 for o in w.jobs["B"].offers) < 20:
            offer("B", expect=stream_expect)
        if with_c and c_at is None and now >= 1.0:
            c_at = offer("C", w=cw, needs=[("X", "place")])
        for (job, kk), end in list(running.items()):
            if end <= now:
                w.done(job, kk, now)
                del running[job, kk]
        for _ in range(100):
            msgs = w.dispatch(now)
            go = [m for m in msgs if m[0] == "go"]
            for m in go:
                _, job, kk, lanes, _ = m
                dur = hold if job == "A" else (5.0 if job == "C" else 10.0)
                running[job, kk] = now + dur
                if job == "C":
                    granted_c = now
                if job == "B":
                    nb += 1
            if not go:
                break
        lane_secs += w.used * 0.25
        idle_log.append((now, w.used, bool(w.keep)))
        now += 0.25
    return lane_secs, granted_c, nb, idle_log

for name, kw in [("no C", dict(with_c=False)), ("C w=6 needs X", dict(with_c=True)),
                 ("C w=2 needs X", dict(with_c=True, cw=2)),
                 ("C w=6, A expect 600", dict(with_c=True, expect_a=600.0)),
                 ]:
    ls, gc, nb, log = run(**kw)
    first600 = [u for t, u, kp in log if t < 600]
    print("%-22s B units started %4d; mean lanes in use over 600 s %.1f; C granted at %s; samples with <=1 lane in use: %d of %d"
          % (name, nb, sum(first600) / len(first600), gc, sum(1 for u in first600 if u <= 1), len(first600)))
ls, gc, nb, log = run(with_c=True)
prev = None
for t, u, kp in log[:600]:
    if (u, kp) != prev:
        print("  t=%6.2f used=%2d keep=%s" % (t, u, kp))
        prev = (u, kp)
