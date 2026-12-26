import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))
from warden import store, past
here = os.path.dirname(os.path.abspath(__file__))
path = os.path.join(here, "h.db")
now = time.time()
for days in (1.5, 7, 30):
    start = now - days*86400
    t = time.perf_counter()
    recs, levels, first = store.held(path, start, now, 999, now, 30, now)
    recs = list(recs)
    t1 = time.perf_counter()
    got = past.lanes(recs, levels, start, now, None, now)
    t2 = time.perf_counter()
    print(days, "days", len(recs), "rows; read %.2f s, lanes %.2f s" % (t1-t, t2-t1))
