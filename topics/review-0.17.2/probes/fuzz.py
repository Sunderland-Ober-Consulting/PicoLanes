import random, sys, collections
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "python")
from warden.dispatch import Warden, Settings, Hold
LOAD = "system-load"
ALL = ("life", "block", "svc", "load", "timing")
class Bad(Exception): pass

def episode(seed, feats, log=None):
    R = random.Random(seed)
    B = R.choice([2, 4, 12]); T = R.choice([1, 2, 4])
    w = Warden(Settings(budget=B, timing=T))
    w.declare(LOAD, 1); w.load = (LOAD, B + R.choice([0, 2, 6]))
    names = ["r%d" % i for i in range(3)]
    for n in names: w.declare(n, R.choice([1, 1, 2]))
    if "svc" in feats:
        w.service("s1", R.randint(1, max(1, B // 2)), R.choice(["wait", "start"]))
    now, K, nj = 0.0, 0, 0
    run = {}      # (job,k) -> end time (None for token)
    life = collections.defaultdict(list)
    alive = set(); outstanding = {}   # (job,k) -> (spec, t)
    sparing = {}
    start_svc = bool(w.svc) and any(v[1] == "start" for v in w.svc.values())
    lowered = [0]
    say = log.append if log is not None else (lambda x: None)
    def check(granted):
        for r in w.res.values():
            if r.places and r.shared: raise Bad("shared beside a place on %s" % r.name)
            if len(r.places) > r.count: raise Bad("too many places")
        for j in w.jobs.values():
            if j.has_block and j.lanes > j.block and not j_over_ok(j): raise Bad("job above its block")
        if granted and not start_svc:
            lim = w.budget + w.s.overdraft
            if w.used > lim and w.used > before_used[0]: raise Bad("used %d > %d after grants (was %d)" % (w.used, lim, before_used[0]))
        if w.timing_used > w.s.timing: raise Bad("timing above limit")
    def j_over_ok(j): return False
    before_used = [0]
    def dispatch():
        nonlocal now
        for n in range(500):
            before_used[0] = w.used
            msgs = w.dispatch(now)
            g = False
            for m in msgs:
                say((round(now, 2), m))
                if m[0] == "go":
                    g = True
                    _, job, k, lanes, toks = m
                    sp = outstanding.pop((job, k))[0]
                    run[job, k] = None if sp["kind"] == "token" else now + sp["_dur"]
                    for t in toks:
                        outstanding.pop((job, t)); run[job, t] = None
                elif m[0] == "level":
                    _, job, b, lv, spare = m
                    if spare and not sparing.get((job, b)):
                        ids = {o.k for o in w.jobs[job].offers}
                        for key in [x for x in outstanding if x[0] == job and x[1] not in ids]:
                            outstanding.pop(key)
                    sparing[job, b] = spare
                    js = w.jobs[job]
                    out = [o.k for o in js.grants.values() if o.kind == "token" and o.build == b]
                    for k in out[:max(0, len(out) - lv)]:
                        if R.random() < .8:
                            run.pop((job, k)); w.done(job, k, now); say((round(now,2), "back", job, k))
            check(g)
            if not g: break
        else: raise Bad("does not settle")
        f = w.cycle()
        if f:
            for k in f[1]:
                w.withdraw(f[0], k); outstanding.pop((f[0], k), None)
            for x in [x for x in outstanding if x[0] == f[0] and outstanding[x][0].get("of") in f[1]]: outstanding.pop(x)
            say((now, "cycle", f))
    def stucks():
        for j in w.jobs.values():
            idle = not j.grants and any(o.kind != "token" for o in j.offers)
            if idle and j.stuck is None: w.stuck(j.id, now)
            elif not idle and j.stuck is not None: w.stuck(j.id, now, False)
    def offer(job):
        nonlocal K
        K += 1; k = K; blk = w.jobs[job].block
        cap = blk or B
        kind = R.choice(["unit"] * 6 + ["tool"] * 2 + ["build"])
        sp = {"kind": "unit", "w": 1, "_dur": R.choice([.05, .5, 3, 20])}
        sp["expect"] = R.choice([None, sp["_dur"], 1.0])
        if kind == "tool":
            a = R.randint(1, cap); sp.update(kind="tool", width=(a, R.randint(a, cap)))
        elif R.random() < .2: sp["w"] = R.randint(1, cap)
        needs = []
        if R.random() < .35:
            for n in R.sample(names, R.choice([1, 1, 2])):
                if any(n == x for x, _ in life[job]): continue
                needs.append((n, R.choice(["place", "place", "shared"])))
        if "load" in feats and R.random() < .1 and not any(x == LOAD for x, _ in life[job]): needs.append((LOAD, "shared"))
        elif "timing" in feats and R.random() < .2 and not any(x == LOAD for x, _ in life[job]):
            least = sp["width"][0] if sp["kind"] == "tool" else sp["w"]
            if least <= w.s.timing: sp["timing"] = True
        sp["needs"] = needs
        if "svc" in feats and R.random() < .2:
            least = sp["width"][0] if sp["kind"] == "tool" else sp["w"]
            if least + w.svc["s1"][0] <= B: sp["uses"] = ("s1",)
        if R.random() < .1: sp["sensitive"] = True
        w.offer(job, now, k, **{a: b for a, b in sp.items() if a != "_dur"})
        outstanding[job, k] = (sp, now); say((round(now, 2), "offer", job, k, sp))
        if kind == "build" and cap > 1:
            for _ in range(R.randint(1, cap - 1)):
                K += 1; t = {"kind": "token", "build": "b%d" % k, "of": k}
                w.offer(job, now, K, **t); outstanding[job, K] = (dict(t, _dur=0), now)
    def finish(key):
        job, k = key
        o = w.jobs[job].grants[k]
        isunit = o.kind != "token"
        run.pop(key)
        if R.random() < .05 and isunit: w.void(job, k, now, ran=R.choice([None, .1]))
        else: w.done(job, k, now)
        say((round(now, 2), "done", job, k))
        if isunit:
            for x in [x for x in run if x[0] == job and x[1] not in w.jobs[job].grants]: run.pop(x)
            ids = {o.k for o in w.jobs[job].offers}
            for x in [x for x in outstanding if x[0] == job and x[1] not in ids]: outstanding.pop(x)
    def bye(job):
        w.bye(job); alive.discard(job)
        for n, h in life.pop(job, []): w.res[n].places.discard(h); w.res[n].shared.discard(h)
        for d in (run, outstanding):
            for x in [x for x in d if x[0] == job]: d.pop(x)
        say((round(now, 2), "bye", job))
    for step in range(R.choice([20, 60])):
        now += R.choice([0, .01, .25, 2, 6])
        for key in [x for x, e in list(run.items()) if e is not None and e <= now]:
            if key in run: finish(key)
        a = R.random()
        if len(alive) < 5 and (a < .2 or not alive):
            nj += 1; job = "J%d" % nj; alive.add(job)
            blk = R.randint(1, B) if "block" in feats and R.random() < .15 else None
            w.hello(job, now, block=blk); say((round(now, 2), "hello", job, blk))
            if "life" in feats and R.random() < .3:
                n = R.choice(names + ([LOAD] if "load" in feats else []))
                r = w.res[n]; mode = "shared" if n == LOAD else R.choice(["place", "shared"])
                if w._there(None, r, mode):
                    h = Hold(w.jobs[job], now); (r.shared if mode == "shared" else r.places).add(h); life[job].append((n, h)); say(("life", job, n, mode))
        elif a < .75: offer(R.choice(sorted(alive)))
        elif a < .8 and outstanding:
            job, k = R.choice(sorted(outstanding)); 
            if outstanding[job, k][0]["kind"] != "token":
                w.withdraw(job, k); ids = {o.k for o in w.jobs[job].offers}
                for x in [x for x in outstanding if x[0] == job and x[1] not in ids]: outstanding.pop(x)
                say((round(now, 2), "withdraw", job, k))
        elif a < .85 and len(alive) > 1: bye(R.choice(sorted(alive)))
        stucks(); dispatch()
    # settle: nothing more arrives; everything has to be granted and end
    t0 = now
    while any(v[0]["kind"] != "token" for v in outstanding.values()) or any(e is not None for e in run.values()):
        now += .25
        for key in [x for x, e in list(run.items()) if e is not None and e <= now]:
            if key in run: finish(key)
        for job in sorted(alive):
            if not any(x[0] == job for x in outstanding) and not any(x[0] == job and e is not None for x, e in run.items()): bye(job)
        stucks(); dispatch()
        if now - t0 > 600:
            say((w, outstanding, run)); raise Bad("starved: B=%d timing=%d load=%s svc=%s waiting=%s running=%s" % (B, T, w.load, w.svc, [(x, v[0]) for x, v in outstanding.items() if v[0]["kind"] != "token"][:4], run))
    for job in sorted(alive): bye(job)
    if any(r.places or r.shared for r in w.res.values()): raise Bad("left held")
    return now
if __name__ == "__main__":
    import time
    n = int(sys.argv[2]); t = time.time(); seen = collections.Counter(); first = {}
    sets = [(), ("block",), ("svc",), ("load",), ("timing",), ("load", "timing"), ("life",), ("life", "block", "svc", "load", "timing")]
    i = 0
    while i < n and time.time() - t < 60:
        f = sets[i % len(sets)]
        try: episode(i, f)
        except Bad as e:
            key = (f, str(e)[:28]); seen[key] += 1; first.setdefault(key, (i, str(e)[:700]))
        except Exception as e:
            import traceback
            key = (f, repr(e)[:60]); seen[key] += 1; first.setdefault(key, (i, traceback.format_exc()[-500:]))
        i += 1
    print(i, "episodes", round(time.time() - t, 1), "s")
    for k, c in seen.most_common(): print(c, k, first[k])
