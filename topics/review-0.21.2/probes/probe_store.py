import sys, os, time, random, sqlite3
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))
from warden import store
here = os.path.dirname(os.path.abspath(__file__))
path = os.path.join(here, "h.db")
if not os.path.exists(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("pragma journal_mode=wal")
    for line in store.TABLES.split(";"):
        if line.strip(): db.execute(line)
    db.execute("insert into about values('layout','1')")
    now = time.time(); start = now - 30*86400
    db.execute("begin")
    for w in range(1, 61):
        db.execute("insert into warden values(?,?,?,?,?)", (w, start + (w-1)*43200, start + w*43200, "0.21.2", 1))
    rows = []
    N = 1500000
    for i in range(N):
        b = start + i * (30*86400/N)
        w = 1 + int((b - start)//43200)
        rows.append((w, i//100, None, 0, "u%d" % (i%5000), i%10, 1, "1", None, b, b+5, "done", "pass", 5.0, 1.0, None, 1, 5.0, None))
        if len(rows) == 50000:
            db.executemany("insert into held(warden,job,unit,kind,what,k,w,rows,inside,began,ended,how,result,wall,cpu,expect,used,secs,backstop) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows); rows=[]
    db.execute("commit"); db.close()
print("size MB", os.path.getsize(path)/1e6)
now = time.time()
t=time.perf_counter(); out = store.recent(path, now-7200, now, 999, 50000, 30); print("recent", time.perf_counter()-t, len(out[0]))
db = sqlite3.connect(path, isolation_level=None)
t=time.perf_counter(); print(db.execute("explain query plan select h.warden from held h where h.ended is not null and h.warden != 1 and h.ended >= 0 order by h.ended desc limit 5").fetchall()); 
t=time.perf_counter(); db.execute("select count(*) from held where ended is null").fetchone(); print("open scan", time.perf_counter()-t)
