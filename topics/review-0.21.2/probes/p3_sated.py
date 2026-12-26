"""P3: a build said sated, ended, and started again (a retry) under the same name."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))
from warden.dispatch import Settings, Warden

def run(stale):
    w = Warden(Settings(budget=12))
    w.hello("J", 0.0)
    k = [0]
    def start(now):
        k[0] += 1
        unit = k[0]
        w.offer("J", now, unit, build=None)
        for _ in range(11):
            k[0] += 1
            w.offer("J", now, k[0], kind="token", build="b", of=unit)
        return unit
    now = 0.0
    u = start(now)
    for _ in range(8):
        w.dispatch(now); now += 0.25
    first = w.jobs["J"].lanes
    if stale is not None:
        w.sated("J", "b", stale)          # Drover: it holds lanes it does not use
        for _ in range(8):
            msgs = w.dispatch(now); now += 0.25
            for m in msgs:
                if m[0] == "level":
                    out = [o.k for o in w.jobs["J"].grants.values() if o.kind == "token"]
                    for kk in out[: max(0, len(out) - m[3])]:
                        w.done("J", kk, now)
    w.done("J", u, now)                    # the build's unit ends: fail, to be tried again
    for _ in range(4):
        w.dispatch(now); now += 0.25
    u = start(now)                         # the retry: a new Jobserver in Drover, same key
    for _ in range(400):                   # 100 s; Drover keeps a token on offer, as a hungry build does
        w.dispatch(now); now += 0.25
        if not any(o.kind == "token" for o in w.jobs["J"].offers):
            k[0] += 1
            w.offer("J", now, k[0], kind="token", build="b")
    return first, w.jobs["J"].lanes, dict(w.jobs["J"].sated), dict(w.jobs["J"].level)

for stale in (None, 0, 1, 2):
    print("said sated with uses=%s before it ended: first run had %d lanes; the retry has %d lanes of 12 after 100 s; Warden's sated=%s level=%s" % ((stale,) + run(stale)))
