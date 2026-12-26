"""P2: a `sensitive` unit is itself started on the overdraft."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))
from warden.dispatch import Settings, Warden

# (a) the kept wide unit: sensitive, 5 lanes of which 4 a backstop (spec/job-file.md's perf example)
w = Warden(Settings(budget=12))
w.hello("A", 0.0); w.hello("P", 0.0)
ends = {}
for k in range(1, 13):
    w.offer("A", 0.0, k, expect=None)
w.dispatch(0.0)
for k in range(1, 13):
    ends[k] = 20.0 + k * 3     # A's units end one every 3 s from t=23
w.offer("P", 1.0, 100, w=5, backstop=4, sensitive=True)
t = 1.0
while t < 80:
    for k, e in list(ends.items()):
        if e <= t:
            w.done("A", k, t); del ends[k]
            w.offer("A", t, 1000 + int(t * 4) + k, expect=None)   # A always has more to run
    for m in w.dispatch(t):
        if m[0] == "go" and m[1] == "P":
            print("(a) t=%.2f perf granted %d lanes; used=%d of budget %d; other jobs' working lanes=%d" % (
                t, m[3], w.used, w.budget, w.used - 5))
            t = 1e9
        elif m[0] == "go":
            ends[m[2]] = t + 30
    t += 0.25

# (b) the overdraft's one lane for a new small job goes to a sensitive unit
w = Warden(Settings(budget=2))
w.hello("A", 0.0); w.hello("S", 0.0)
w.offer("A", 0.0, 1); w.offer("A", 0.0, 2); w.dispatch(0.0)
w.offer("S", 1.0, 3, sensitive=True)
t = 1.0
while t < 10:
    for m in w.dispatch(t):
        if m[0] == "go":
            print("(b) t=%.2f sensitive unit granted; used=%d of budget %d" % (t, w.used, w.budget))
    t += 0.25
