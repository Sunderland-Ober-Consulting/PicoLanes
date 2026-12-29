"""WK probes: pure functions only; writes only under this folder."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, *[".."] * 4, "python")))
sys.dont_write_bytecode = True
from warden import brake, causes, goodbye
from lanebase import posix

log = os.path.join(HERE, "sample.log")
BEGAN = "2026-12-20 08:00:00 warden: release 0.33.0, running from C:\\w, process 498 listening on p, budget 12\n"
ON = "2026-12-22 08:00:00 warden: the brake is on: 14.6 of 16 processors busy over 2 s; nothing new starts until fewer than 13 are\n"
OFF = "2026-12-22 08:00:03 warden: the brake is off: 12.4 of 16 processors busy\n"

def before(text):
    with open(log, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return goodbye.before(log, lambda: None)

print("A bytes of one brake cycle:", len(ON + OFF), " a week at 17,270:", 17270 * len(ON + OFF))
print("A cycles until BEGAN leaves the tail:", goodbye.TAIL // len(ON + OFF))
print("A 100 cycles :", before(BEGAN + (ON + OFF) * 100))
print("A 6000 cycles:", before(BEGAN + (ON + OFF) * 6000))
print("B asked to stop, then hours of work, then silence:", before(
    BEGAN + "2026-12-22 08:00:00 warden: asked to stop: 1 job(s) under it finish first, and no new job is taken\n" + (ON + OFF) * 50))
print("B a W2 that crashed before it took over, W1 went on:", before(
    BEGAN + "2026-12-22 08:00:00 warden: CRASHED in the swap: KeyError: x. Its traceback follows, in y\n" + (ON + OFF) * 50))
print("B CLOSEAPP words:", goodbye.words(1))
os.remove(log)

print("C brake with 8 of 16 usable:", brake.default(None, 8), "on a meter of", brake.PROCESSORS)

new = {0: (0, 2.0, 0, "Idle")}
kin = {}
for i in range(1, 40):
    new[i * 4] = (i, 2.0 * 14 / 39, 0, "program-%d.exe" % i)
kin = {p: (v[0], v[2]) for p, v in new.items()}
jobs = {p: ("J-94%02d" % (p // 4), "project:test", "web-3") for p in new if p}
snap = dict(at=1765302611.4, **causes.compare({}, new, 2.0, 16, kin, (jobs, {}, {})))
print("D full snapshot:", len(snap["processes"]), "entries,", len(json.dumps(snap, separators=(",", ":"))), "bytes")

root, own = os.path.join(HERE, "cg"), os.path.join(HERE, "own")
os.makedirs(os.path.join(root, "cpu,cpuacct"), exist_ok=True)
for n, v in (("cpu.cfs_quota_us", "200000"), ("cpu.cfs_period_us", "100000")):
    with open(os.path.join(root, "cpu,cpuacct", n), "w") as f:
        f.write(v)
for path in ("/", "/docker/abc"):
    with open(own, "w") as f:
        f.write("4:cpu,cpuacct:%s\n" % path)
    print("E v1 quota of 2, group shown as", path, "->", posix.quota_count(root, own))

posix._groups[123] = 1.0
posix.prune({}, 2.0)  # what `reading` gives when /proc cannot be listed
print("F groups left after a reading that failed:", posix._groups)
