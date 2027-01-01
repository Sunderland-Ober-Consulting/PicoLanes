"""Schedules made at random, run through the dispatcher (review of 0.17.2, TE3).

The scenarios in test_scenarios.py try the features one at a time; the faults of section 2 of the
review were each two features meeting. Here jobs come and go at random with units, tools, ninja
builds, named resources held by units and by jobs for their run, jobs with a width of their own,
services with lanes, `timing` work and system load, voids, withdrawals and lost jobs; after each
pass the invariants are checked, and at the end nothing more arrives and every unit has to be
granted and end within ten minutes.

That a schedule drains does not say that it was served meanwhile (review of 0.21.2, DS-10), so
three more things are checked as it goes: nothing that could start is left waiting beside free
lanes (`served`); no job takes a resource twice past an older request of another job
that could have had it, nor holds it for its run past one that waited first (`overtakes`,
`passed_over`); and a sated build keeps the one lane more that it was granted. What a job's ended
units free is offered one pass later, as the real Drover does.

In the mixes with `swap` another Warden takes over now and then (topics/replace-under-jobs.md): the
jobs come to it in any order and say what they hold, while units end. The driver's own account of
what runs, `running` and `life`, is compared with the dispatcher's after every pass (`held`), so
that a grant that was lost on the way, or given to two, is seen.

After `topics/review-0.17.2/probes/fuzz.py`, a reviewer's. The driver plays Drover's part: it
withdraws what the cycle check refuses, says `stuck`, and gives back a build's tokens when told.

    bin\\tests.cmd --sim                      (from the checkout's root)
    set LANES_RANDOM=2000 & bin\\tests.cmd --sim      for more cases in each mix
"""

import collections
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dispatch import Settings, Warden

LOAD = "system-load"


class Bad(Exception):
    pass


def episode(seed, feats):
    """One schedule. Raises Bad with what went wrong; returns the log otherwise."""
    rnd = random.Random(seed)
    budget = rnd.choice([2, 4, 12])
    # Every other schedule by the order "least", with no plan said: what a job has used decides.
    order = "least" if seed % 2 else "even"
    w = Warden(Settings(budget=budget, timing=rnd.choice([1, 2, 4]), order=order))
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
    lost = set()
    sparing = {}
    builds = set()  # the units that run a ninja build
    freed = []  # the jobs whose units ended since the last pass
    got = {}  # (resource, job) -> when a unit of the job was last granted it
    passed = {}  # (an offer, a resource) -> the jobs that took a place in it past the offer
    kept = set()  # the units that lanes were kept for
    log = []
    specs = {}  # (job, k) -> (what its offer said, the lanes granted, its `go`), while it runs
    came = {}  # job -> (its `hello`, its width)
    asks = {}  # job -> what it wants to hold for its run

    def unkept(stops, share):
        """The lanes free beside those kept for a wide unit; None while its lanes are gathered,
        when only short units are let through."""
        if not w.keep:
            return w.free
        o = w.keep["offer"]
        need = max(1, w.weight(o, share) - w._lent(o)) + w._beside(o)
        return w.free - need if w.free >= need else None

    def overtakes(y):
        """`y` is granted. A job takes a resource past an older request of another job once at
        most, until that job has had it, and not at all if it came after the request was held
        up and that job last had it. Only a request that could have started now counts, and
        nothing is said of a wide unit that lanes were kept for, or that starts on lent ones:
        it goes first."""
        stops = w._stops(now)
        share = w.share(stops)
        free = unkept(stops, share)
        for n, mode in y.needs:
            got[n, y.job.id] = now
            for key in [x for x in passed if x[1] == n and x[0].job is y.job]:
                del passed[key]
            if free is None or y in kept or not w._fits(y, share, free):
                continue
            for j in w.jobs.values():
                for o in j.offers if j is not y.job else ():
                    if (
                        any(n == x and "place" in (m, mode) for x, m in o.needs)
                        and o.held_up.get(n, now) < y.t_offer
                        and w.ready(o, stops)
                        and w._fits(o, share, free)
                    ):
                        if y.job.t_hello > max(o.held_up[n], got.get((n, j.id), 0)):
                            raise Bad("%r is passed for %s by a new job, %s" % (o, n, y.job.id))
                        by = passed.setdefault((o, n), set())
                        if y.job.id in by:
                            raise Bad("%r is passed twice for %s by %s" % (o, n, y.job.id))
                        by.add(y.job.id)

    def passed_over(job):
        """The units that waited for what `job` asks to hold for its run since before it asked,
        that nothing but lanes keeps from starting, and whose job has not had it since."""
        a, stops = w.admits[job], w._stops(now)
        return [
            (o, n)
            for n, mode in a.needs
            if mode == "place"
            for j in w.jobs.values()
            if j.id != job and got.get((n, j.id), -1) < a.t_offer
            for o in j.offers
            if o.held_up.get(n, a.t_offer) < a.t_offer and w.ready(o, stops)
        ]

    def grant(o, *args):
        """No lane is lent to a unit with a backstop (WC-3 of the review of 0.21.2)."""
        if o.kind != "token":
            overtakes(o)
        done = Warden._go(w, o, *args)
        if o.backstop and not start_svc and w.used > w.budget:
            raise Bad("a backstop began with %d lanes in use of %d" % (w.used, w.budget))
        return done

    w._go = grant

    def said(spec):
        return {a: b for a, b in spec.items() if a != "_dur"}

    def held():
        """What the dispatcher has granted is what runs, by the driver's own account: each grant
        with its lanes and since when, and each resource with those that have it."""
        theirs = {(j.id, k): (o.got, o.t_go) for j in w.jobs.values() for k, o in j.grants.items()}
        ours = {x: specs[x][1:] for x in running}
        if theirs != ours:
            raise Bad("granted %r, and what runs is %r" % (theirs, ours))
        has = {n: ([], []) for n in w.res}  # a resource -> who has a place in it, and a share
        for job, k in running:
            for n, mode in specs[job, k][0].get("needs") or ():
                has[n][mode == "shared"].append((job, k))
        for job, holds in life.items():
            for n, _ in holds:
                has[n][dict(asks[job])[n] == "shared"].append((job, None))
        for n, r in w.res.items():
            got = [
                sorted(((h.job.id, getattr(h, "k", None)) for h in s), key=str)
                for s in (r.places, r.shared)
            ]
            if got != [sorted(s, key=str) for s in has[n]]:
                raise Bad("%s is held by %r, and those who have it are %r" % (n, got, has[n]))

    def tokens_end(job, unit):
        """A build's tokens end with its unit, granted or not: by what their offers said, so that
        `held` sees a dispatcher that keeps one."""
        for x in [x for x in running if x[0] == job and specs[x][0].get("of") == unit]:
            running.pop(x)
        for x in [x for x in waiting if x[0] == job and waiting[x].get("of") == unit]:
            waiting.pop(x)

    def swap():
        """Another Warden takes over (topics/replace-under-jobs.md, section 4). It is told by each
        job what it declares and what it holds, in whatever order they come; nothing is granted
        until all are back, and what ends before its job is back was never known to it. A job that
        waits to begin asks anew, the oldest first."""
        nonlocal w, now
        old, w = w, Warden(w.s)
        w.load, w.svc, w._go = old.load, dict(old.svc), grant
        for n, r in old.res.items():
            w.declare(n, r.count)
        sated = {job: dict(old.jobs[job].sated) for job in alive}
        order = {job: [o.k for o in old.jobs[job].offers] for job in alive}
        back = rnd.sample(sorted(alive), len(alive))
        log.append((round(now, 2), "swap", len(running), back))
        for job in back:
            now += rnd.choice([0, 0, 0.1, 1])
            for x in [x for x, e in list(running.items()) if e is not None and e <= now]:
                if x[0] in w.jobs and x in running:
                    finish(x)
                elif x in running:  # its Drover cannot say so, and leaves it out
                    running.pop(x)
                    tokens_end(*x)
                    freed.append(x[0])
                    log.append((round(now, 2), "ended meanwhile", *x))
            w.hello(job, came[job][0], width=came[job][1])
            if life.get(job):
                life[job] = w.hold(asks[job], w.jobs[job], now)
            for x in [x for x in running if x[0] == job]:
                spec, lanes, t_go = specs[x]
                wrong = w.take(job, now, x[1], lanes, now - t_go, **said(spec))
                # The same, but for rounding.
                specs[x] = (spec, lanes, w.jobs[job].grants[x[1]].t_go)
                if wrong or abs(specs[x][2] - t_go) > 1e-6:
                    raise Bad("%r is taken over wrongly: %r" % (x, wrong))
            for k in [k for k in order[job] if (job, k) in waiting]:
                w.offer(job, now, k, **said(waiting[job, k]))
            for b, uses in sated[job].items():
                if w.jobs[job].out(b):
                    w.sated(job, b, uses)
        for job in admitting:
            w.want(job, now, asks[job], w.jobs[job])
        lost.clear()  # a job with no connection does not come back: its process is ended
        for d in (passed, kept, sparing):
            d.clear()  # who goes first is reckoned anew, and every level is said again
        held()

    def check(granted, before):
        held()
        for r in w.res.values():
            if r.places and r.shared:
                raise Bad("%s is held shared beside a place" % r.name)
            if len(r.places) > r.count:
                raise Bad("%s has more places held than it has" % r.name)
        # A service that says `start` may stand above the budget.
        if granted and not start_svc:
            most = w.budget + w.s.overdraft
            if w.used > most and w.used > before:
                raise Bad("%d lanes in use after grants, of %d" % (w.used, most))
        for j in w.jobs.values():
            if j.width is not None and j.lanes > j.width:
                raise Bad("%s holds %d lanes of its %d" % (j.id, j.lanes, j.width))
        if w.timing_used > w.s.timing:
            raise Bad("more timing lanes in use than the limit")

    def served():
        """Nothing that could start waits beside lanes that are free and kept for nobody, and
        lanes are kept for no longer than a keeping lasts."""
        if w.keep and now - w.keep["since"] >= w.s.keep_for:
            raise Bad("lanes are kept for %r for too long" % w.keep["offer"])
        stops = w._stops(now)
        share = w.share(stops)
        free = unkept(stops, share)
        for j in w.jobs.values():
            for o in j.offers if free is not None else ():
                if w.ready(o, stops) and w._fits(o, share, free):
                    raise Bad("%r waits with %d lanes free" % (o, free))

    def dispatch():
        # As Warden's server does: each job that waits to begin is asked for, in order.
        for job in list(admitting):
            first = passed_over(job)
            holds = w.admit(job, now)
            if holds is not None:
                if first:
                    raise Bad("%s holds for its run what %r waited for first" % (job, first[0]))
                admitting.remove(job)
                life[job] = holds
                log.append((round(now, 2), "admitted", job))
        quiet = 0
        for _ in range(500):
            before = w.used
            msgs = w.dispatch(now)
            if w.keep:
                kept.add(w.keep["offer"])
            granted = False
            went = {m[1:3] for m in msgs if m[0] == "go"}
            for m in msgs:
                log.append((round(now, 2), m))
                if m[0] == "go":
                    granted = True
                    _, job, k, lanes, tokens = m
                    spec = waiting.pop((job, k))
                    running[job, k] = None if spec["kind"] == "token" else now + spec["_dur"]
                    specs[job, k] = (spec, lanes, now)
                    for t in tokens:
                        specs[job, t] = (waiting.pop((job, t)), 1, now)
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
                    uses = w.jobs[job].sated.get(b)
                    if (
                        uses is not None
                        and level <= uses
                        and level < len(out)
                        and w.used < w.budget
                        # A job that wants more is held to an even share, which another's `go` in
                        # the same pass makes smaller: what it was granted before then goes back.
                        and not w._wants(w.jobs[job], w._stops(now))
                        and any((job, k) in went for k in out)
                    ):
                        raise Bad("%s of %s has a lane granted and cut in one pass" % (b, job))
                    for k in out[: max(0, len(out) - level)]:
                        if rnd.random() < 0.8:
                            running.pop((job, k))
                            w.done(job, k, now)
            check(granted, before)
            # A level said is a change too, and what a keeping that ends held comes free in the
            # pass after it; Warden makes one at each message, and four a second without.
            quiet = 0 if msgs else quiet + 1
            if quiet == 2:
                break
        else:
            raise Bad("dispatch does not settle")
        served()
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
        cap = w.jobs[job].width or budget
        kind = rnd.choice(["unit"] * 6 + ["tool"] * 2 + ["build"])
        spec = {"kind": "unit", "w": 1, "_dur": rnd.choice([0.05, 0.5, 3, 20])}
        spec["expect"] = rnd.choice([None, spec["_dur"], 1.0])
        spec["usual"] = spec["_dur"]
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
        if "backstop" in feats and kind != "build" and rnd.random() < 0.4:
            least = spec["width"][0] if spec["kind"] == "tool" else spec["w"]
            if least > 1:
                spec["backstop"] = rnd.randint(1, least - 1)
        w.offer(job, now, k, **said(spec))
        waiting[job, k] = spec
        log.append((round(now, 2), "offer", job, k, spec))
        if kind == "build" and cap > 1:
            builds.add(k)
            for _ in range(rnd.randint(1, cap - 1)):
                last_k += 1
                token = {"kind": "token", "build": "b%d" % k, "of": k}
                w.offer(job, now, last_k, **token)
                waiting[job, last_k] = dict(token, _dur=0)

    def finish(key):
        job, k = key
        unit = w.jobs[job].grants[k].kind != "token"
        running.pop(key)
        if unit:
            freed.append(job)
        if rnd.random() < 0.05 and unit:
            for by in passed.values():
                by.discard(job)  # its turn is given back
            w.void(job, k, now, ran=rnd.choice([None, 0.1]))
        else:
            w.done(job, k, now)
        log.append((round(now, 2), "done", job, k))
        if unit:
            tokens_end(job, k)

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

    def lose(job):
        """Its connection goes and its process stays, for ever: with nothing of its own it is
        to hold up nobody (the review of 0.21.2, WC-5)."""
        w.lost(job)
        if job in admitting:
            admitting.remove(job)
        alive.discard(job)
        lost.add(job)
        for x in [x for x in waiting if x[0] == job]:
            waiting.pop(x)
        log.append((round(now, 2), "lost", job))

    def say():
        """Drover's word on a build that runs: sated, or no longer; or one more token."""
        nonlocal last_k
        running_builds = [(j.id, k) for j in w.jobs.values() for k in j.grants if k in builds]
        running_builds = [x for x in running_builds if x[0] in alive]
        if not running_builds:
            return
        job, k = rnd.choice(running_builds)
        b = "b%d" % k
        what = rnd.choice(["sated", "sated", "more", "token"])
        if what == "token":
            last_k += 1
            token = {"kind": "token", "build": b, "of": k}
            w.offer(job, now, last_k, **token)
            waiting[job, last_k] = dict(token, _dur=0)
        else:
            w.sated(job, b, rnd.randint(0, w.jobs[job].out(b)) if what == "sated" else None)
        log.append((round(now, 2), what, job, b))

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
            width = rnd.randint(1, budget) if "width" in feats and rnd.random() < 0.4 else None
            w.hello(job, now, width=width)
            came[job] = (now, width)
            log.append((round(now, 2), "hello", job, width))
            if "life" in feats and rnd.random() < 0.3:
                # What it holds for its run, one name or two, all or none; it offers nothing
                # until it has them.
                pool = names + ([LOAD] if "load" in feats else [])
                wants = [
                    (n, "shared" if n == LOAD else rnd.choice(["place", "shared"]))
                    for n in rnd.sample(pool, rnd.choice([1, 1, 2]))
                ]
                w.want(job, now, wants, w.jobs[job])
                asks[job] = wants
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
        if "lost" in feats and rnd.random() < 0.1:
            idle = [j for j in sorted(alive) if not (w.jobs[j].lanes or life.get(j))]
            if idle:
                lose(rnd.choice(idle))
        if "sated" in feats:
            say()
        if "swap" in feats and rnd.random() < 0.15 and not w.load_taken():
            swap()
        stucks()
        dispatch()
        # Drover says `done`, and then offers what that let it: Warden makes a pass between.
        after = [j for j in freed if j in alive and j not in admitting and rnd.random() < 0.5]
        freed.clear()
        if after:
            for job in after:
                offer(job)
            stucks()
            dispatch()

    # Nothing more arrives: every unit has to be granted and to end.
    t0 = now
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
        if now - t0 > 600:
            left = [(x, v) for x, v in waiting.items() if v["kind"] != "token"]
            raise Bad(
                "waited ten minutes with nothing more arriving: %r; to begin: %r"
                % (left[:4], admitting)
            )
    for job in sorted(alive | lost):
        bye(job)
    if any(r.places or r.shared for r in w.res.values()):
        raise Bad("something is left held")
    return log


MIXES = [
    (),
    ("width",),
    ("width", "life"),
    ("svc",),
    ("load",),
    ("timing",),
    ("load", "timing"),
    ("life",),
    ("life", "svc", "load", "timing"),
    ("width", "svc", "load", "timing"),
    ("width", "life", "svc", "load", "timing"),
    ("backstop",),
    ("backstop", "width", "svc", "load", "timing"),
    ("lost", "width", "svc", "load", "timing"),
    ("lost", "life", "load", "timing"),
    ("sated",),
    ("sated", "width", "svc", "load", "timing"),
    ("swap",),
    ("swap", "life", "load", "timing"),
    ("swap", "width", "svc", "sated"),
    ("swap", "backstop", "timing", "life", "lost"),
    ("swap", "width", "life", "svc", "load", "timing", "sated", "lost"),
]


class Random(unittest.TestCase):
    """The mixes in four parts, each a process of sim.job.json."""

    def part(self, first):
        n = int(os.environ.get("LANES_RANDOM", "60"))
        failed, swaps = [], 0
        for mix in MIXES[first::4]:
            for seed in range(n):
                try:
                    swaps += sum(x[1] == "swap" and x[2] > 0 for x in episode(seed, mix))
                except Bad as e:
                    failed.append((mix, seed, str(e)[:300]))
        self.assertEqual(failed, [], "%d failed; to see one: episode(seed, mix)" % len(failed))
        self.assertGreater(swaps, n // 2)  # with something running: else nothing was tried

    def test_random_schedules_part_1(self):
        self.part(0)

    def test_random_schedules_part_2(self):
        self.part(1)

    def test_random_schedules_part_3(self):
        self.part(2)

    def test_random_schedules_part_4(self):
        self.part(3)


if __name__ == "__main__":
    unittest.main()
