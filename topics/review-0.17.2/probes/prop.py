"""Random legal event sequences against warden.dispatch.Warden, with a driver that does what
server.py and Drover do. A case is (config, [op]); every op is total (indexes are taken modulo),
so any subset of ops is again a legal case and a failure is minimised by deletion."""
import sys, random, collections, argparse
sys.path.insert(0, 'python')
from warden.dispatch import Warden, Settings, Hold

HL = 75
class Bad(Exception):
    def __init__(s, rule, text): s.rule = rule; super().__init__("%s: %s" % (rule, text))

class Driver:
    def __init__(s, cfg, log=None):
        s.cfg = cfg; s.log = log
        s.d = Warden(Settings(budget=cfg["budget"], overdraft=cfg["over"], timing=cfg["timing"]))
        for n, c in cfg["res"]: s.d.declare(n, c)
        s.d.declare("L", 1); s.d.load = ("L", cfg["budget"] + 3)
        for n, l, b in cfg["svc"]: s.d.service(n, l, b)
        s.t = 0.0; s.k = 0; s.n = 0
        s.run = {}        # (job, k) -> end time
        s.dur = {}        # (job, k) -> duration
        s.hold = {}       # job -> [(res, Hold)]
        s.most = {}       # job -> largest budget since its hello
        s.want = []       # jobs not yet welcomed: (id, holds, block, t)
        s.build = {}      # (job, unit k) -> dict(level)
        s.ran = collections.Counter(); s.idle_since = {}; s.st = {}
        s.refused = 0; s.late = 0
    def say(s, *a):
        if s.log is not None: s.log.append("%6.2f  %s" % (s.t, " ".join(map(str, a))))
    # -- ops
    def op(s, op):
        getattr(s, "do_" + op[0])(*op[1:])
    def jobs(s): return [j for j in s.d.jobs if j not in s.lost]
    lost = ()
    def do_hello(s, holds, block):
        if len(s.d.jobs) + len(s.want) >= 5: return
        s.n += 1
        if block and block > s.d.s.budget: return           # the server refuses it
        s.want.append(("J%d" % s.n, holds, block, s.t)); s.say("hello J%d holds=%s block=%s" % (s.n, holds, block))
        s.admit()
    def free_for(s, job, q, mode):           # server._free_for
        r = s.d.res[q]
        if mode != "shared": return not r.shared and len(r.places) < r.count
        if r.places: return False
        if q == "L": return not s.d._timing_first(s.d._stops(s.t))
        for i, holds, b, t in s.want:
            if i == job: break
            if any(w == q and m == "place" for w, m in holds): return False
        return not any(n == q and m == "place" for dj in s.d.jobs.values() for o in dj.offers for n, m in o.needs)
    def admit(s):
        for w in list(s.want):
            i, holds, block, t = w
            if all(s.free_for(i, q, m) for q, m in holds):
                s.want.remove(w); s.hold[i] = []
                for q, m in holds:
                    h = Hold(s.jobobj(i), s.t); r = s.d.res[q]
                    (r.shared if m == "shared" else r.places).add(h); s.hold[i].append((q, h))
                s.most[i] = s.d.budget; s.d.hello(i, s.t, block=block); s.say("welcome", i)
    class _J:
        def __init__(s, id): s.id = id
    def jobobj(s, i): return Driver._J(i)
    def pick(s, j):
        js = [x for x in s.d.jobs]
        return js[j % len(js)] if js else None
    def do_offer(s, j, dur, kw, tokens):
        j = s.pick(j)
        if j is None: return
        kw = dict(kw); held = {q for q, h in s.hold[j]}
        needs = [(q, m) for q, m in kw.pop("needs", ()) if q not in held]    # Drover leaves them out
        timing = kw.get("timing")
        if timing and ("L" in held or any(q == "L" for q, m in needs)): kw.pop("timing"); timing = None
        dj = s.d.jobs[j]
        w = kw["width"][0] if kw.get("width") else kw.get("w", 1)
        least = w + (0 if dj.block else sum(s.d.svc[q][0] for q in set(kw.get("uses", ())) if q in s.d.svc and s.d.svc[q][1] == "wait"))
        if least > (dj.block or max(s.most[j], s.d.budget)): return
        if timing and w - kw.get("backstop", 0) > s.d.s.timing: return
        s.k += 1; k = s.k
        s.d.offer(j, s.t, k, needs=needs, **kw); s.dur[j, k] = dur
        s.say("offer", j, k, "dur=%s" % dur, "needs=%s" % needs, {a: b for a, b in kw.items()}, "tokens=%d" % tokens)
        if tokens:
            s.build[j, k] = {"level": 99, "n": tokens}
            for _ in range(tokens):
                s.k += 1; s.d.offer(j, s.t, s.k, kind="token", build=(j, k), of=k)
    def units(s, j): return [o for o in s.d.jobs[j].offers if o.kind != "token"]
    def do_withdraw(s, j, n):
        j = s.pick(j)
        if j and s.units(j):
            o = s.units(j)[n % len(s.units(j))]; s.d.withdraw(j, o.k); s.say("withdraw", j, o.k)
    def do_void(s, n, ran):                  # a withdraw that crossed a go, or a unit cut short
        ks = [x for x in s.run]
        if ks:
            j, k = ks[n % len(ks)]; del s.run[j, k]; s.d.withdraw(j, k)
            s.say("void", j, k); s.d.void(j, k, s.t, min(ran, s.t - s.st[j, k]) if ran else None); s.after(j, k)
            if ran: s.ran[j] += min(ran, s.t - s.st[j, k]) * s.got[j, k]
    got = None
    def after(s, j, k):
        if (j, k) in s.build:
            b = (j, k); del s.build[b]; dj = s.d.jobs[j]
            for o in [o for o in dj.grants.values() if o.kind == "token" and o.build == b]: s.d.done(j, o.k, s.t)
            for o in [o for o in dj.offers if o.kind == "token" and o.build == b]: s.d.withdraw(j, o.k)
    def do_lose(s, j):
        j = s.pick(j)
        if j: s.say("lost", j); s.leave(j)
    def leave(s, j):
        s.d.bye(j)
        for q, h in s.hold.pop(j): s.d.res[q].places.discard(h); s.d.res[q].shared.discard(h)
        for x in [x for x in s.run if x[0] == j]: del s.run[x]
        for x in [x for x in s.build if x[0] == j]: del s.build[x]
    def do_budget(s, n): s.d.s.budget = n; s.say("budget", n)
    def do_wait(s, dt):
        end = s.t + dt
        while s.t < end - 1e-9:
            ev = min([e for e in s.run.values()] + [end, s.t + 0.25]); s.t = max(s.t, ev); s.tick()
    # -- time
    def tick(s):
        for (j, k), e in list(s.run.items()):
            if e <= s.t + 1e-9:
                del s.run[j, k]; s.say("done", j, k); s.d.done(j, k, s.t); s.ran[j] += (s.t - s.st[j, k]) * s.got[j, k]; s.after(j, k)
        s.admit(); s.dispatch(); s.stuck()
    def dispatch(s):
        s.got = s.got or {}
        before = set(s.d._stops(s.t)) and None
        msgs = s.d.dispatch(s.t); gos = 0
        for m in msgs:
            if m[0] == "go":
                gos += 1; j, k = m[1], m[2]; o = s.d.jobs[j].grants.get(k)
                if o is None: raise Bad("go-without-grant", m)
                if o.kind != "token":
                    s.got[j, k] = o.got; s.st[j, k] = s.t
                    s.run[j, k] = s.t + s.dur[j, k]; s.say("go", j, k, "w=%d" % o.got)
            elif m[0] == "block": s.say("block", m[1], m[2])
        s.check(gos, msgs)
        # Drover: tokens above the level come back, and more are offered while there is room
        for m in msgs:
            if m[0] == "level" and m[2] in s.build: s.build[m[2]]["level"] = m[3]
        for b, st in s.build.items():
            j = b[0]; dj = s.d.jobs[j]
            if b[1] not in dj.grants: continue
            out = [o for o in dj.grants.values() if o.kind == "token" and o.build == b]
            for o in out[max(0, st["level"]):]: s.d.done(j, o.k, s.t)
            have = len(out[:st["level"]]) + sum(1 for o in dj.offers if o.kind == "token" and o.build == b)
            for _ in range(max(0, min(st["n"], st["level"]) - have)):
                s.k += 1; s.d.offer(j, s.t, s.k, kind="token", build=b)
    def check(s, gos, msgs):
        d = s.d; live = {o for j in d.jobs.values() for o in j.grants.values()}
        holds = {h for hs in s.hold.values() for q, h in hs}
        for r in d.res.values():
            if r.places and r.shared: raise Bad("exclusive-and-shared", r.name)
            if not (r.places | r.shared) <= live | holds: raise Bad("resource-leak", r.name)
            if len(r.places) > r.count: raise Bad("count", r.name)
        start = sum(l for q, (l, b) in d.svc.items() if b == "start" or any(j.block for j in d.jobs.values()))
        if any(m[0] in ("go", "block") for m in msgs) and d.used > d.budget + d.s.overdraft + start:
            # a job of fixed width works inside lanes it has, whatever the budget is now
            if any(not d.jobs[m[1]].has_block for m in msgs if m[0] == "go"): raise Bad("over-budget", (d.used, d.budget))
        if d.timing_used > d.s.timing: raise Bad("timing", d.timing_used)
        for j in d.jobs.values():
            if j.has_block and j.lanes > j.block: raise Bad("block-overrun", j.id)
            on = {o.k for o in j.offers} | set(j.grants)
            for o in list(j.offers) + list(j.grants.values()):
                if o.of is not None and o.of not in on: raise Bad("orphan-token", o.k)
            if not j.grants and abs(j.charged - s.ran[j.id]) > 1e-6: raise Bad("charge", (j.id, j.charged, s.ran[j.id]))
        if d.keep and not d.keep["lent"] <= live: raise Bad("lent-leak", d.keep["lent"])
        pass
        for m in d.dispatch(s.t):     # a token may go in a second pass: its level is said after the first one's grants
            if m[0] == "go" and d.jobs[m[1]].grants[m[2]].kind == "token": s.late += 1
            elif m[0] == "go": raise Bad("not-settled", m)
            elif m[0] == "level" and m[2] in s.build: s.build[m[2]]["level"] = m[3]
        # over-holding: everything the unit needs is there, its lanes are free, and it waits
        can = {}
        for j in d.jobs.values():
            if j.block and not j.has_block: continue
            for o in j.offers:
                if o.kind == "token": continue
                w = (o.width[0] if o.width else o.w) + d._beside(o)
                free = d._room(j) if j.block else d.free
                if w <= free and not d.timing_bars(o) and all(d._there(o, d.res[n], m) for n, m in o.needs): can[j.id, o.k] = 1
        s.idle_since = {x: s.idle_since.get(x, s.t) for x in can}
        for x, t in s.idle_since.items():
            if s.t - t > s.cfg["hold_limit"]: raise Bad("held-back", "%s startable but not started for %d s" % (x, s.t - t))
    def stuck(s):
        d = s.d
        for j in d.jobs.values():
            idle = not j.grants and j.offers
            if idle and j.stuck is None: d.stuck(j.id, s.t)
            elif not idle and j.stuck is not None: d.stuck(j.id, s.t, False)
        f = d.cycle()
        if f:
            s.say("cycle: refused", f[0], f[1]); s.refused += 1
            if not s.real(f): raise Bad("false-cycle", f)
            for k in f[1]: d.withdraw(f[0], k)
    def real(s, f):
        """Is it a deadlock? Nobody in it may hold a grant, and each offer must be shut by members."""
        ids = {i for i, a, b in f[2]}
        return all(not s.d.jobs[i].grants and all(any((h.job.id in ids and h.job.id != i) for n, m in o.needs for h in s.d.res[n].places | s.d.res[n].shared) for o in s.d.jobs[i].offers if o.kind != "token") for i in ids)
    def drain(s):
        """No more offers. Every job leaves when it has nothing left. All must come to an end."""
        s.say("-- drain"); s.d.s.budget = max(s.d.s.budget, s.cfg["drain_budget"]) if s.cfg["drain_budget"] else s.d.s.budget
        last, sig = s.t, None
        while s.d.jobs or s.want:
            for j in list(s.d.jobs):
                if not s.d.jobs[j].offers and not s.d.jobs[j].grants: s.say("bye", j); s.leave(j)
            now = (len(s.st), len(s.d.jobs), len(s.run), len(s.want))
            if now != sig: sig, last = now, s.t
            if s.t - last > 400 and not s.run:
                fit = s.d.budget + s.d.s.overdraft
                for j in s.d.jobs.values():
                    if any((o.w if not o.width else o.width[0]) + s.d._beside(o) > s.d.s.budget for o in j.offers if o.kind != "token"): return "above-budget"
                kind = []
                if any(j.block and not j.has_block for j in s.d.jobs.values()): kind.append("block waits")
                if any(j.has_block for j in s.d.jobs.values()): kind.append("block held")
                raise Bad("deadlock" + (" (%s)" % ", ".join(kind) if kind else ""), {j.id: [(o.k, o.needs) for o in j.offers if o.kind != "token"] for j in s.d.jobs.values()})
            s.t += 0.25 if not s.run or min(s.run.values()) > s.t + .25 else max(0.0, min(s.run.values()) - s.t); s.tick()
        for r in s.d.res.values():
            if r.places or r.shared: raise Bad("leak-at-end", r.name)
        if s.d.used or s.d.keep: raise Bad("leak-at-end", "used %d keep %s" % (s.d.used, s.d.keep))

def play(case, log=None):
    cfg, ops = case; s = Driver(cfg, log)
    try:
        s.tick()
        for op in ops: s.op(op); s.tick()
        s.drain()
    except Bad as e:
        if log is not None: log.append("%6.2f  FAILS %s" % (s.t, e))
        return e.rule, str(e)
    except Exception as e:
        if log is not None: raise
        return "exception " + type(e).__name__, repr(e)

def make(rnd, feat):
    B = rnd.randint(2, 6)
    cfg = dict(budget=B, over=rnd.choice([0, 1, 2]), timing=rnd.randint(1, 3), res=[("X", 1), ("Y", 1), ("Z", 2)], svc=[("s1", 1, "wait"), ("s2", 1, "start")] if "svc" in feat else [],
               hold_limit=HL, drain_budget=B if "lower" not in feat else 0)
    def need():
        r = []
        for n in ("X", "Y", "Z"):
            if rnd.random() < .3: r.append((n, "shared" if rnd.random() < (.4 if "shared" in feat else 0) else "place"))
        if "load" in feat and rnd.random() < .1: r.append(("L", "shared"))
        return tuple(r)
    ops = []
    for _ in range(rnd.randint(6, 40)):
        x = rnd.random()
        if x < .18 or len(ops) < 2:
            ops.append(("hello", need() if "holds" in feat and rnd.random() < .6 else (), rnd.randint(1, B) if "block" in feat and rnd.random() < .15 else None))
        elif x < .68:
            kw = {}; tok = 0; y = rnd.random()
            n = need()
            if n: kw["needs"] = n
            if y < .2: kw["w"] = rnd.randint(1, B)
            elif y < .3: a = rnd.randint(1, B); kw.update(kind="tool", width=(a, rnd.randint(a, B)))
            elif y < .42 and "build" in feat: tok = rnd.randint(1, B)
            if rnd.random() < .6: kw["expect"] = rnd.choice([.5, 2, 10, 90])
            if rnd.random() < .1: kw["sensitive"] = True
            if "timing" in feat and not tok and rnd.random() < .15:
                kw["timing"] = kw["sensitive"] = True
                if kw.get("w", 1) > 1 and rnd.random() < .5: kw["backstop"] = rnd.randint(1, kw["w"] - 1)
            if "svc" in feat and rnd.random() < .2: kw["uses"] = (rnd.choice(["s1", "s2"]),)
            ops.append(("offer", rnd.randrange(8), rnd.choice([.3, 1, 2, 5, 15, 40]), kw, tok))
        elif x < .88: ops.append(("wait", rnd.choice([.25, .5, 1, 3, 6, 12, 35])))
        elif x < .91: ops.append(("withdraw", rnd.randrange(8), rnd.randrange(8)))
        elif x < .95: ops.append(("void", rnd.randrange(8), rnd.choice([None, .5])))
        elif x < .97 and "lose" in feat: ops.append(("lose", rnd.randrange(8)))
        elif "budget" in feat: ops.append(("budget", rnd.randint(1, B + 2)))
    return cfg, ops

def shrink(case, rule):
    cfg, ops = case; again = True
    while again:
        again = False
        for i in range(len(ops) - 1, -1, -1):
            c = ops[:i] + ops[i + 1:]; r = play((cfg, c))
            if r and r[0] == rule: ops = c; again = True
        for i, op in enumerate(ops):
            if op[0] == "offer":
                for k in list(op[3]):
                    if k in ("kind", "width"): continue
                    kw = {a: b for a, b in op[3].items() if a != k}; c = ops[:i] + [(*op[:3], kw, op[4])] + ops[i + 1:]
                    r = play((cfg, c))
                    if r and r[0] == rule: ops = c; op = ops[i]; again = True
    return cfg, ops

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("feat"); a.add_argument("n", type=int); a.add_argument("--seed", type=int, default=0); a.add_argument("--skip", default=""); a.add_argument("--hl", type=float, default=75)
    a = a.parse_args(); HL = a.hl; feat = a.feat.split(","); seen = collections.Counter(); first = {}
    for i in range(a.seed, a.seed + a.n):
        case = make(random.Random(i), feat); r = play(case)
        if r: seen[r[0]] += 1; first.setdefault(r[0], (i, case, r[1])) 
    print(feat, a.n, "cases:", dict(seen))
    for rule, (i, case, text) in first.items():
        if a.skip and rule in a.skip.split(";"): continue
        c = shrink(case, rule); log = []
        print("\n### %s (seed %d) cfg budget=%d over=%d timing=%d hold_limit=%d" % (rule, i, c[0]["budget"], c[0]["over"], c[0]["timing"], c[0]["hold_limit"]))
        play(c, log); print("\n".join(log if len(log) < 45 else log[:30] + ["..."] + log[-14:]))
