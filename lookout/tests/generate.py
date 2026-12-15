"""Write random watches, and what the Python monitor holds after each batch of them, for the C
reader's test to hold Lookout to (the review of 0.17.2, LO-5).

    python lookout/tests/generate.py FILE [SEED]

Each watch begins with the `state` of `messages.jsonl` and goes on with batches made as Warden
makes them: a new state is made at random from the last, `warden.watch.diff` says the
difference, and grants begin and end by `go`, `token`, `done` and `void`. After each batch a
line `{"t": "expect", "state": ...}` has `drover.monitor.apply`'s state. A line
`{"t": "begin"}` stands before each watch. The same seed writes the same file."""

import copy
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "python"))

from drover.monitor import apply  # noqa: E402
from warden.watch import diff  # noqa: E402

WATCHES = 40
BATCHES = 40
NAMES = ["t/%s" % c for c in "abcdefghijkl"]


def first_state():
    with open(os.path.join(HERE, "messages.jsonl"), encoding="utf-8") as f:
        return json.loads(f.readline())


def clock(r):
    return r.choice([None, None, round(r.uniform(0, 400), 3)])


def new_job(r, n):
    return {
        "id": "J-%d" % n,
        "name": "toy:j%d" % n,
        "label": r.choice(["", "x"]),
        "pid": 100 + n,
        "welcomed": True,
        "connected": True,
        "block": None,
        "has_block": False,
        "block_rows": [],
        "lanes": 0,
        "holds": [],
        "builds": {},
        "grants": [],
        "running": [],
        "done": 0,
        "total": None,
        "offered": 0,
        "units": None,
        "expected": None,
        "cpu": None,
        "wait": None,
        "stuck": False,
        "for": round(r.uniform(0, 5), 3),
        "not_reading": None,
        "silent": None,
        "ends_in": None,
    }


def units(r):
    held = r.sample(NAMES, r.randint(0, 6))
    times = {
        n: [round(r.uniform(1, 30), 3), r.choice([None, 5.0])]
        for n in r.sample(NAMES, r.randint(0, 4))
    }
    return {
        "listed": len(NAMES),
        "final": r.random() < 0.5,
        "done": r.randint(0, 9),
        "dropped": r.randint(0, 2),
        "offered": r.sample(NAMES, r.randint(0, 3)),
        "held": held,
        "unlisted": [],
        "times": times,
    }


def change_units(r, u):
    u = copy.deepcopy(u)
    held = u["held"]
    if held and r.random() < 0.5:
        held.remove(r.choice(held))
    if r.random() < 0.5:
        n = r.choice([x for x in NAMES if x not in held] or NAMES)
        if n not in held:
            held.insert(r.randint(0, len(held)), n)
    if r.random() < 0.2:
        r.shuffle(held)  # in no order: said whole
    if r.random() < 0.5:
        u["times"][r.choice(NAMES)] = [round(r.uniform(1, 30), 3), None]
    if u["times"] and r.random() < 0.3:
        del u["times"][r.choice(sorted(u["times"]))]
    u["done"] += r.randint(0, 2)
    return u


def step(r, state, at, made):
    """A new state from `state`, and the grants' events that come before its difference."""
    new = copy.deepcopy(state)
    new["at"] = at
    grants_events, gone = [], {}
    if r.random() < 0.5:
        new["used"] = r.randint(0, 8)
        new["peak"] = max(new.get("peak", 0), new["used"])
    if r.random() < 0.1:
        new["draining"] = not new.get("draining")
    if r.random() < 0.1:
        new["store"] = r.choice(
            [None, {"path": "x", "days": 30, "why": None}, {"path": "x", "days": 30, "why": "full"}]
        )
    if r.random() < 0.2 and len(new["jobs"]) < 4:
        made[0] += 1
        new["jobs"].append(new_job(r, made[0]))
    if r.random() < 0.1 and new["jobs"]:
        j = r.choice(new["jobs"])
        new["jobs"].remove(j)
        gone[j["id"]] = {"gone": r.choice(["over", "exited", "refused"]), "done": [], "for": 3.0}
    for j in new["jobs"]:
        if r.random() < 0.3:
            j["lanes"] = r.randint(0, 4)
        if r.random() < 0.2:
            j["connected"] = r.random() < 0.7
        if r.random() < 0.2:
            j["label"] = r.choice(["", "x", "é😀"])
        for c in ("silent", "not_reading", "ends_in"):
            if r.random() < 0.15:
                j[c] = clock(r)
        if r.random() < 0.3:
            j["done"] += 1
            j["offered"] = r.randint(0, 5)
            j["cpu"] = round(r.uniform(0, 100), 3)
            j["total"] = r.choice([None, 12])
        if r.random() < 0.3:
            j["units"] = (
                units(r) if j["units"] is None or r.random() < 0.1 else change_units(r, j["units"])
            )
        if r.random() < 0.15:
            j["wait"] = r.choice(
                [None, {"for": "lanes", "holder": None}, {"for": "desk", "holder": "toy:x"}]
            )
            j["stuck"] = r.random() < 0.3
        # Grants: their events, which the difference leaves out.
        grants = j["grants"]
        if r.random() < 0.4:
            k = max([g["k"] for g in grants] + [0]) + 1
            if r.random() < 0.8:
                g = {"k": k, "unit": r.choice(NAMES), "rows": [r.randint(1, 8)], "for": 0.0}
                grants.append(g)
                grants_events.append(
                    {
                        "e": "go",
                        "job": j["id"],
                        "k": k,
                        "unit": g["unit"],
                        "w": 1,
                        "rows": g["rows"],
                        "at": at,
                    }
                )
            else:
                g = {"k": k, "token": "build", "rows": [r.randint(1, 8)], "for": 0.0}
                grants.append(g)
                grants_events.append(
                    {
                        "e": "token",
                        "job": j["id"],
                        "k": k,
                        "build": "build",
                        "on": True,
                        "rows": g["rows"],
                        "at": at,
                    }
                )
        if grants and r.random() < 0.3:
            g = r.choice(grants)
            grants.remove(g)
            if "token" in g:
                grants_events.append(
                    {"e": "token", "job": j["id"], "k": g["k"], "on": False, "at": at}
                )
            else:
                e = r.choice(["done", "void"])
                ev = {"e": e, "job": j["id"], "k": g["k"], "at": at}
                if e == "done":
                    ev.update(unit=g["unit"], result="pass", wall=1.0, cpu=None)
                grants_events.append(ev)
        j["running"] = sorted(g["unit"] for g in grants if "unit" in g)
    services = new["services"]
    if r.random() < 0.1 and services:
        services.remove(r.choice(services))
    if r.random() < 0.1:
        made[0] += 1
        services.append(
            {
                "key": "s%d" % made[0],
                "name": "svc",
                "version": "1",
                "state": "ready",
                "pid": 300,
                "users": [],
                "lanes": 0,
                "busy": "wait",
                "counting": False,
                "rows": [],
                "log": "x",
                "for": 0.0,
                "ends_in": clock(r),
            }
        )
    for s in services:
        if r.random() < 0.2:
            s["ends_in"] = clock(r)
        if r.random() < 0.1:
            s["users"] = [j["id"] for j in new["jobs"]][:1]
    return new, grants_events, gone


def main():
    out = sys.argv[1]
    r = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 17)
    lines = []
    for _ in range(WATCHES):
        lines.append({"t": "begin"})
        warden = first_state()
        made = [10]
        monitor = copy.deepcopy(warden)
        lines.append(copy.deepcopy(warden))
        at = warden["at"]
        for seq in range(2, BATCHES + 2):
            at = round(at + r.uniform(0.25, 3), 3)
            new, events, gone = step(r, warden, at, made)
            events += [dict(ev, at=at) for ev in diff(warden, new, gone)]
            warden = new
            batch = {"t": "events", "seq": seq, "at": at, "events": events}
            lines.append(batch)
            for ev in events:
                apply(monitor, ev)
            lines.append({"t": "expect", "state": copy.deepcopy(monitor)})
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        for line in lines:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")


main()
