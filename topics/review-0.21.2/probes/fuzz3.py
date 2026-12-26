"""Schedules made at random, run through the dispatcher (review of 0.17.2, TE3).

The scenarios in test_scenarios.py try the features one at a time; the faults of section 2 of the
review were each two features meeting. Here jobs come and go at random with units, tools, ninja
builds, named resources held by units and by jobs for their run, services with lanes, `timing`
work and system load, voids, withdrawals and lost jobs; after each pass the invariants are checked,
and at the end nothing more arrives and every unit has to be granted and end within ten minutes.

After `topics/review-0.17.2/probes/fuzz.py`, a reviewer's. The driver plays Drover's part: it
withdraws what the cycle check refuses, says `stuck`, and gives back a build's tokens when told.

    python -m unittest test_random                   (from this folder)
    set LANES_RANDOM=2000 & python -m unittest test_random      for more cases in each mix

Not tried together: a job of fixed width and jobs that hold a resource for their run. A granted
block can wait for a job's hold, whose job waits for the block's lanes, and the cycle check does
not count lanes (topics/review-0.17.2.md, section 2, DI-8b).
"""

import collections
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))

from warden.dispatch import Settings, Warden

LOAD = "system-load"


class Bad(Exception):
    pass


def episode(seed, feats):
    """One schedule. Raises Bad with what went wrong; returns the log otherwise."""
    rnd = random.Random(seed)
    budget = rnd.choice([2, 4, 12]) if 'reload' not in feats else 12
    w = Warden(Settings(budget=budget, timing=rnd.choice([1, 2, 4])))
    w.declare(LOAD, 1)
    w.load = (LOAD, budget + rnd.choice([0, 2, 6]))
    names = ["r%d" % i for i in range(3)]
    for n in names:
        w.declare(n, rnd.choice([1, 1, 2]))
    if "svc" in feats:
        w.service("s1", rnd.randint(1, max(1, budget // 2)), rnd.choice(["wait", "start"]))
    start_svc = any(v[1] == "start" for v in w.svc.values())
    now, last_k, n_jobs = 0.0, 0, 0
    running = {}  # (job, k) -> its end, or None for a token
    life = collections.defaultdict(list)  # job -> [(name, Hold)]
    admitting = []  # the jobs that wait to hold something for their run, in order
    alive, waiting = set(), {}  # waiting: (job, k) -> spec
    sparing = {}
    log = []

    def check(granted, before):
        for r in w.res.values():
            if r.places and r.shared:
                raise Bad("%s is held shared beside a place" % r.name)
            if len(r.places) > r.count:
                raise Bad("%s has more places held than it has" % r.name)
        # A service that says `start`, and one used inside a block, may stand above the budget.
        if granted and not start_svc and not any(j.has_block for j in w.jobs.values()):
            most = w.budget + w.s.overdraft
            if w.used > most and w.used > before:
                raise Bad("%d lanes in use after grants, of %d" % (w.used, most))
        if w.timing_used > w.s.timing:
            raise Bad("more timing lanes in use than the limit")

    def dispatch():
        # As Warden's server does: each job that waits to begin is asked for, in order.
        for job in list(admitting):
            holds = w.admit(job, now)
            if holds is not None:
                admitting.remove(job)
                life[job] = holds
                log.append((round(now, 2), "admitted", job))
        for _ in range(500):
            before = w.used
            msgs = w.dispatch(now)
            granted = False
            for m in msgs:
                log.append((round(now, 2), m))
                if m[0] == "go":
                    granted = True
                    _, job, k, lanes, tokens = m
                    spec = waiting.pop((job, k))
                    running[job, k] = None if spec["kind"] == "token" else now + spec["_dur"]
                    for t in tokens:
                        waiting.pop((job, t))
                        running[job, t] = None
                elif m[0] == "level":
                    _, job, b, level, spare = m
                    if spare and not sparing.get((job, b)):
                        ids = {o.k for o in w.jobs[job].offers}
                        for key in [x for x in waiting if x[0] == job and x[1] not in ids]:
                            waiting.pop(key)
                    sparing[job, b] = spare
                    out = [
                        o.k
                        for o in w.jobs[job].grants.values()
                        if o.kind == "token" and o.build == b
                    ]
                    for k in out[: max(0, len(out) - level)]:
                        if rnd.random() < 0.8:
                            running.pop((job, k))
                            w.done(job, k, now)
            check(granted, before)
            if not granted:
                break
        else:
            raise Bad("dispatch does not settle")
        found = w.cycle(now)
        if found:
            job, ks = found[0], found[1]
            for k in ks:
                w.withdraw(job, k)
                waiting.pop((job, k), None)
            for x in [x for x in waiting if x[0] == job and waiting[x].get("of") in ks]:
                waiting.pop(x)
            log.append((now, "cycle", found))

    def stucks():
        for j in w.jobs.values():
            idle = not j.grants and any(o.kind != "token" for o in j.offers)
            if idle and j.stuck is None:
                w.stuck(j.id, now)
            elif not idle and j.stuck is not None:
                w.stuck(j.id, now, False)

    def offer(job):
        nonlocal last_k
        last_k += 1
        k = last_k
        cap = w.jobs[job].block or budget
        kind = rnd.choice(["unit"] * 6 + ["tool"] * 2 + ["build"])
        spec = {"kind": "unit", "w": 1, "_dur": rnd.choice([0.05, 0.5, 3, 20])}
        spec["expect"] = rnd.choice([None, spec["_dur"], 1.0])
        if kind == "tool":
            least = rnd.randint(1, cap)
            spec.update(kind="tool", width=(least, rnd.randint(least, cap)))
        elif rnd.random() < 0.2:
            spec["w"] = rnd.randint(1, cap)
        needs = []
        if rnd.random() < 0.35:
            for n in rnd.sample(names, rnd.choice([1, 1, 2])):
                if not any(n == x for x, _ in life[job]):
                    needs.append((n, rnd.choice(["place", "place", "shared"])))
        holds_load = any(x == LOAD for x, _ in life[job])
        if "load" in feats and rnd.random() < 0.1 and not holds_load:
            needs.append((LOAD, "shared"))
        elif "timing" in feats and rnd.random() < 0.2 and not holds_load:
            least = spec["width"][0] if spec["kind"] == "tool" else spec["w"]
            if least <= w.s.timing:
                spec["timing"] = True
        spec["needs"] = needs
        if "svc" in feats and rnd.random() < 0.2:
            least = spec["width"][0] if spec["kind"] == "tool" else spec["w"]
            if least + w.svc["s1"][0] <= budget:
                spec["uses"] = ("s1",)
        if rnd.random() < 0.1:
            spec["sensitive"] = True
        w.offer(job, now, k, **{a: b for a, b in spec.items() if a != "_dur"})
        waiting[job, k] = spec
        log.append((round(now, 2), "offer", job, k, spec))
        if kind == "build" and cap > 1:
            for _ in range(rnd.randint(1, cap - 1)):
                last_k += 1
                token = {"kind": "token", "build": "b%d" % k, "of": k}
                w.offer(job, now, last_k, **token)
                waiting[job, last_k] = dict(token, _dur=0)

    def finish(key):
        job, k = key
        unit = w.jobs[job].grants[k].kind != "token"
        running.pop(key)
        if rnd.random() < 0.05 and unit:
            w.void(job, k, now, ran=rnd.choice([None, 0.1]))
        else:
            w.done(job, k, now)
        log.append((round(now, 2), "done", job, k))
        if unit:
            for x in [x for x in running if x[0] == job and x[1] not in w.jobs[job].grants]:
                running.pop(x)
            ids = {o.k for o in w.jobs[job].offers}
            for x in [x for x in waiting if x[0] == job and x[1] not in ids]:
                waiting.pop(x)

    def bye(job):
        w.bye(job)
        w.unwant(job)
        if job in admitting:
            admitting.remove(job)
        alive.discard(job)
        for n, h in life.pop(job, []):
            w.res[n].places.discard(h)
            w.res[n].shared.discard(h)
        for d in (running, waiting):
            for x in [x for x in d if x[0] == job]:
                d.pop(x)
        log.append((round(now, 2), "bye", job))

    def end_what_is_due():
        for key in [x for x, e in list(running.items()) if e is not None and e <= now]:
            if key in running:
                finish(key)

    for _ in range(rnd.choice([20, 60])):
        now += rnd.choice([0, 0.01, 0.25, 2, 6])
        end_what_is_due()
        a = rnd.random()
        if len(alive) < 5 and (a < 0.2 or not alive):
            n_jobs += 1
            job = "J%d" % n_jobs
            alive.add(job)
            block = rnd.randint(1, budget) if "block" in feats and rnd.random() < 0.15 else None
            w.hello(job, now, block=block)
            log.append((round(now, 2), "hello", job, block))
            if "life" in feats and rnd.random() < 0.3:
                # What it holds for its run, one name or two, all or none; it offers nothing
                # until it has them.
                pool = names + ([LOAD] if "load" in feats else [])
                wants = [
                    (n, "shared" if n == LOAD else rnd.choice(["place", "shared"]))
                    for n in rnd.sample(pool, rnd.choice([1, 1, 2]))
                ]
                w.want(job, now, wants, w.jobs[job])
                admitting.append(job)
                log.append((round(now, 2), "wants", job, wants))
        elif a < 0.75:
            ready = sorted(alive - set(admitting))
            if ready:
                offer(rnd.choice(ready))
        elif a < 0.8 and waiting:
            job, k = rnd.choice(sorted(waiting))
            if waiting[job, k]["kind"] != "token":
                w.withdraw(job, k)
                ids = {o.k for o in w.jobs[job].offers}
                for x in [x for x in waiting if x[0] == job and x[1] not in ids]:
                    waiting.pop(x)
                log.append((round(now, 2), "withdraw", job, k))
        elif a < 0.85 and len(alive) > 1:
            bye(rnd.choice(sorted(alive)))
        elif a < 0.9 and "reload" in feats:
            w.s.budget = rnd.choice([2, 4, 12])
            for jid in w.void_blocks():
                for o in list(w.jobs[jid].offers):
                    w.withdraw(jid, o.k)
                    waiting.pop((jid, o.k), None)
            log.append((round(now, 2), "budget", w.s.budget))
        elif a < 0.95 and "sated" in feats:
            builds = sorted({(j.id, o.build) for j in w.jobs.values() for o in j.grants.values() if o.kind == "token"})
            if builds:
                jid, b = rnd.choice(builds)
                uses = rnd.choice([None, 0, 1, 2, w.jobs[jid].out(b)])
                w.sated(jid, b, uses)
                if uses is not None and rnd.random() < 0.5:
                    # Drover withdraws the build's token offers when it is sated
                    for o in [o for o in w.jobs[jid].offers if o.kind == "token" and o.build == b]:
                        w.jobs[jid].offers.remove(o)
                        waiting.pop((jid, o.k), None)
                log.append((round(now, 2), "sated", jid, b, uses))
        elif a < 0.97 and "lost" in feats and alive:
            jid = rnd.choice(sorted(alive))
            if jid not in admitting:
                for o in w.jobs[jid].offers:
                    waiting.pop((jid, o.k), None)
                w.jobs[jid].offers = []
                log.append((round(now, 2), "lost", jid))
        stucks()
        dispatch()

    # Nothing more arrives: every unit has to be granted and to end.
    w.s.budget = budget
    t0 = now
    idle = [0.0, 0.0]
    while (
        any(v["kind"] != "token" for v in waiting.values())
        or any(e is not None for e in running.values())
        or admitting
    ):
        now += 0.25
        end_what_is_due()
        for job in sorted(alive):
            if (
                job not in admitting
                and not any(x[0] == job for x in waiting)
                and not any(x[0] == job and e is not None for x, e in running.items())
            ):
                bye(job)
        stucks()
        dispatch()
        if not any(e is not None for e in running.values()) and any(v["kind"] != "token" for v in waiting.values()):
            idle[0] += 0.25
            if idle[0] > idle[1]:
                idle[1] = idle[0]
        else:
            idle[0] = 0.0
        if now - t0 > 600:
            left = [(x, v) for x, v in waiting.items() if v["kind"] != "token"]
            raise Bad(
                "waited ten minutes with nothing more arriving: %r; to begin: %r"
                % (left[:4], admitting)
            )
    for job in sorted(alive):
        bye(job)
    if any(r.places or r.shared for r in w.res.values()):
        raise Bad("something is left held")
    return log, idle[1]



MIXES = [
    ("sated",),
    ("sated", "timing", "load"),
    ("lost",),
    ("lost", "life", "svc", "load", "timing"),
    ("lost", "block"),
    ("reload",),
    ("reload", "timing", "load"),
    ("reload", "block"),
    ("reload", "life", "svc"),
    ("sated", "lost", "reload", "life", "svc", "load", "timing"),
]

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    ALL = [(), ("block",), ("svc",), ("load",), ("timing",), ("load", "timing"), ("life",),
           ("life", "svc", "load", "timing"), ("block", "svc", "load", "timing")] + MIXES
    for mix in ALL:
        worst = []
        for seed in range(n):
            try:
                _, idle = episode(seed, mix)
                worst.append((idle, seed))
            except Exception as e:
                worst.append((9999, seed))
        worst.sort(reverse=True)
        print(mix, worst[:4])
