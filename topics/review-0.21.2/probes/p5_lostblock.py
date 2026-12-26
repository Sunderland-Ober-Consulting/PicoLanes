import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))
from warden.dispatch import Settings, Warden
# a waiting block of a job that can start nothing more (its connection is lost: Server._lost sets offers = [])
w = Warden(Settings(budget=4))
w.hello("A", 0.0); w.hello("C", 0.0)
for k in (1, 2): w.offer("A", 0.0, k)
print(w.dispatch(0.0))
w.hello("B", 1.0, block=3); w.offer("B", 1.0, 3); w.jobs["B"].offers = []
w.offer("C", 1.0, 4)
print("2 lanes free, B lost with its block waiting:", w.dispatch(2.0), "| C still on offer:", len(w.jobs["C"].offers))
w.done("A", 1, 3.0)
print("one of A's units ends:", w.dispatch(3.0), "| used", w.used, "| C still on offer:", len(w.jobs["C"].offers))
