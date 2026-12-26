"""Read bootstrap/history.jsonl (read only): full runs of the Python tests, how many failed, which
tests failed most, and the wall times.

Usage: python -I history.py PATH [SINCE]   (SINCE: a run name prefix such as 20261218)
"""
import collections
import json
import statistics
import sys

path = sys.argv[1]
since = sys.argv[2] if len(sys.argv) > 2 else ""
full = []
for line in open(path, encoding="utf-8"):
    try:
        r = json.loads(line)
    except ValueError:
        continue
    if r.get("kind") != "tests" or r.get("words") or r.get("run", "") < since:
        continue
    full.append(r)
failed = [r for r in full if not r.get("passed")]
print(f"full runs of the tests since {since or 'ever'}: {len(full)}, not passed: {len(failed)}")
walls = [r["wall"] for r in full if r.get("passed") and r.get("wall")]
if walls:
    print(f"wall of passing runs: median {statistics.median(walls):.0f} s, min {min(walls):.0f}, max {max(walls):.0f}")
names = collections.Counter()
keys = collections.Counter()
for r in failed:
    for k in r:
        keys[k] += 1
    for n in r.get("failed") or r.get("not_passed") or r.get("bad") or []:
        names[n] += 1
print("keys of failed records:", dict(keys))
for n, c in names.most_common(25):
    print(f"  {c} {n}")
