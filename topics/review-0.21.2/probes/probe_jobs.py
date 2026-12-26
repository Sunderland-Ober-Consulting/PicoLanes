import sys, os, time, sqlite3
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))
from warden import store
here = os.path.dirname(os.path.abspath(__file__))
path = os.path.join(here, "h.db")
db = sqlite3.connect(path, isolation_level=None)
n = db.execute("select count(*) from job").fetchone()[0]
if n < 30000:
    db.execute("begin")
    for i in range(30000):
        db.execute("insert into job(warden,id,name,label,came,went) values(?,?,?,?,?,?)", (1+i//500, "J-%d" % i, "name%d" % i, None, 0, 1))
    db.execute("commit")
print(db.execute("explain query plan select name, label, came, went from job where warden = ? and id = ? order by n desc limit 1", (1, "J-1")).fetchall())
db.close()
for k in (100, 1000):
    keys = {(1 + i//500, "J-%d" % i) for i in range(0, 30000, 30000//k)}
    t = time.perf_counter(); out = store.jobs(path, keys); print(k, "keys", round(time.perf_counter()-t, 3), "s", len(out))
