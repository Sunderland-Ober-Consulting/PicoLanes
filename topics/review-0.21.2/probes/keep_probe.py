import sys
sys.path.insert(0, sys.argv[1])
from warden.dispatch import Warden, Settings

def run(expect_holder):
    w = Warden(Settings(budget=12))
    w.declare("afd", 1)
    w.hello("B", 0.0); w.hello("A", 0.0); w.hello("C", 0.0)
    k = [0]
    def offer(job, now, **spec):
        k[0] += 1
        w.offer(job, now, k[0], **spec); return k[0]
    running = {}  # (job,k) -> end
    # B: one long unit holding afd for 600 s
    offer("B", 0.0, needs=["afd"], expect=expect_holder)
    # C: a stream of 20 s units, weight 1, no expect; keeps 12 on offer
    for _ in range(12): offer("C", 0.0)
    now = 0.0
    granted_c = 0; idle_lane_s = 0.0; a_k = None; log = []
    while now < 400.0:
        for (j, kk), end in list(running.items()):
            if end <= now:
                w.done(j, kk, now); del running[j, kk]
                if j == "C": offer("C", now)
        if now == 10.0:
            a_k = offer("A", now, w=6, needs=["afd"])   # wide unit needing afd
        for m in w.dispatch(now):
            if m[0] == "go":
                _, j, kk, lanes, _t = m
                dur = 600.0 if j == "B" else 20.0
                running[j, kk] = now + dur
                if j == "C": granted_c += 1
                if j == "A": log.append(("A granted", now))
        # C has units ready at all times: any free lane is a lane held back
        idle_lane_s += max(0, w.free) * 0.25
        state = ("keep" if w.keep else "bar" if now < w.bar_until else "-")
        if not log or log[-1][0] != state: log.append((state, now, w.free))
        now += 0.25
    return granted_c, idle_lane_s, log

for e in (None, 600.0):
    g, idle, log = run(e)
    print("holder expect", e, ": C units granted in 400 s:", g, "; free lane-seconds with C ready:", idle)
    print("  ", log[:14])
