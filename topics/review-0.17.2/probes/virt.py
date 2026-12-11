"""Warden's server with no pipe, no thread, no process, and a clock the test sets."""
import sys, time, os; sys.path.insert(0, "python")
from warden.server import Server; from warden.dispatch import Settings; from warden import PROTOCOL
class Virtual(Server):
    def __init__(self, **kw):
        super().__init__(pipe=r"\\.\pipe\none", settings=Settings(**kw), say=lambda s: self.log.append((self.t, s)), root="unused-root")
        self.t, self.log, self.sent = 0.0, [], []
    def now(self): return self.t
    def _send(self, conn, obj, keep=False): self.sent.append((self.t, conn, obj))
    def say_to(self, conn, **m): self._on(conn, m); self._tick()
    def run(self, to, step=0.25):
        while self.t < to: self.t += step; self._tick()
class Conn:
    def __init__(s, n): s.n = n
    def close(s): pass
    def __repr__(s): return s.n
t0 = time.perf_counter()
w = Virtual(budget=12, timing=4); a = Conn("a")
w.say_to(a, t="hello", v=PROTOCOL, pid=os.getpid(), job={"project": "p", "job": "a"}, resources=[{"name": "afd", "scope": "machine"}], cwd=".")
w.say_to(a, t="offer", units=[{"k": 1, "unit": "t1", "priority": "timing"}, {"k": 2, "unit": "a", "needs": [["afd", "place"], ["system-load", "shared"]]}])
w.run(20); w.say_to(a, t="offer", units=[{"k": 3, "unit": "t2", "priority": "timing"}])
w.run(40); w.say_to(a, t="done", k=1, result="pass"); w.run(3600)
for s in w.sent: print(s)
print("virtual 3600 s in %.2f s; lanes in use %d; FAULT: %s" % (time.perf_counter() - t0, w.d.used, [l for l in w.log if "FAULT" in l[1]]))
