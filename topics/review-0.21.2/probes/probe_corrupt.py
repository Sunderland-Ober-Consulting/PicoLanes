import sys, os, sqlite3, shutil, random
here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, "small.db")
if os.path.exists(src): os.remove(src)
db = sqlite3.connect(src, isolation_level=None)
db.execute("create table t(a integer primary key, b text)")
db.execute("create index tb on t(b)")
db.execute("begin")
for i in range(20000): db.execute("insert into t(b) values(?)", ("x"*50+str(i),))
db.execute("commit"); db.close()
seen = {}
for trial in range(40):
    p = os.path.join(here, "c%d.db" % trial)
    shutil.copy(src, p)
    with open(p, "r+b") as f:
        size = os.path.getsize(p)
        page = random.randrange(2, size//4096)
        f.seek(page*4096 + random.randrange(0, 100)); f.write(os.urandom(200))
    try:
        d = sqlite3.connect(p, isolation_level=None)
        d.execute("begin immediate")
        d.execute("insert into t(b) values('zzzz')")
        d.execute("update t set b = b || 'y' where a % 7 = 0")
        d.execute("select count(*) from t where b like 'x%'").fetchall()
        d.execute("commit")
        r = "ok"
    except Exception as e:
        r = "%s|%s|%s" % (type(e).__name__, getattr(e, 'sqlite_errorname', None), e)
    finally:
        d.close()
    seen[r] = seen.get(r, 0) + 1
    os.remove(p)
for k, v in seen.items(): print(v, k)
