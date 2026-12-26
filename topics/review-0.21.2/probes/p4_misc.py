import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))
from warden.dispatch import Settings, Warden, Hold

# (a) a later job's request for its run is admitted before an older one's, if it is asked first
w = Warden(Settings(budget=12)); w.declare("X", 1)
w.hello("J1", 0.0); w.offer("J1", 0.0, 1, needs=[("X", "place")]); w.dispatch(0.0)
w.want("J2", 1.0, [("X", "place")]); print("(a) J2 at 1 s:", w.admit("J2", 1.0))
w.done("J1", 1, 50.0)                       # J1's `done` and J3's `hello` come before the next tick
w.want("J3", 50.0, [("X", "place")]); print("(a) J3, asked first at 50 s as _hello does:", w.admit("J3", 50.0))
print("(a) J2, in the tick after:", w.admit("J2", 50.0), "- waits for", w.admit_in_the_way("J2", 50.0))

# (b) a timing unit above a lowered budget waits for ever, and keeps system load from everybody
w = Warden(Settings(budget=12, timing=4)); w.declare("L", 1); w.load = ("L", 18)
w.hello("T", 0.0); w.offer("T", 0.0, 1, w=6, backstop=4, timing=True)
w.s.budget = 4                              # reload, before a lane was free for it
w.want("M", 1.0, [("L", "shared")])
for t in (1.0, 100.0, 5000.0):
    print("(b) t=%6.0f go=%s  load admitted=%s" % (t, [m for m in w.dispatch(t) if m[0] == "go"], w.admit("M", t)))

# (c) a waiting block of a job that can start nothing more (its connection is lost: offers = [])
w = Warden(Settings(budget=4))
w.hello("A", 0.0); w.hello("B", 0.0, block=3); w.hello("C", 0.0)
for k in (1, 2): w.offer("A", 0.0, k)
w.dispatch(0.0)
w.offer("B", 1.0, 3); w.jobs["B"].offers = []     # as Server._lost does
w.offer("C", 1.0, 4)
print("(c) with A's 2 units running, 2 lanes free:", w.dispatch(2.0))
w.done("A", 1, 3.0)
print("(c) one of A's ends:", w.dispatch(3.0), "used", w.used, "C on offer still:", len(w.jobs["C"].offers))
