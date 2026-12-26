"""Failed full runs since a date by how many tests failed; the names in runs of one or two."""
import collections, json, sys
since = sys.argv[2]
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
rows = [r for r in rows if r.get("kind") == "tests" and not r.get("words") and r.get("run", "") >= since and not r.get("passed")]
print(collections.Counter(len(r.get("failed") or []) for r in rows))
names = collections.Counter(n for r in rows if 0 < len(r.get("failed") or []) <= 2 for n in r["failed"])
for n, c in names.most_common(): print(" ", c, n)
