import sys
sys.path.insert(0, sys.argv[1])
from warden.dispatch import Warden, Settings
w = Warden(Settings(budget=12)); w.declare("afd", 1)
def tick(now, admitting, life):
    for j in list(admitting):
        h = w.admit(j, now)
        if h is not None:
            admitting.remove(j); life[j] = h; w.hello(j, now); print("%6.1f admitted %s" % (now, j))
    for m in w.dispatch(now):
        print("%6.1f %s" % (now, m))
life, admitting = {}, []
# A1 holds afd for its run
w.want("A1", 0.0, [("afd", "place")]); admitting.append("A1"); tick(0.0, admitting, life)
# B (no header needs) offers a unit that needs afd: older than every later A
w.hello("B", 1.0); w.offer("B", 1.0, 1, needs=["afd"]); tick(1.0, admitting, life)
now = 1.0
for n in range(2, 6):
    # the next job with afd in its header arrives while the last still runs
    now += 50.0
    name = "A%d" % n
    w.want(name, now, [("afd", "place")]); admitting.append(name); tick(now, admitting, life)
    # the one before ends
    now += 50.0
    prev = "A%d" % (n - 1)
    for nm, h in life.pop(prev):
        w.res[nm].places.discard(h)
    w.bye(prev); tick(now, admitting, life)
print("B's unit still on offer:", [o.k for o in w.jobs["B"].offers], "held up since", w.jobs["B"].offers[0].held_up)
print("stops:", w._stops(now))
