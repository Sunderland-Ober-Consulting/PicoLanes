"""A world for the dispatcher: jobs made of numbers, a clock, and a ninja that behaves as measured.

Nothing here starts a process. A job is a list of units with durations; a Drover is a few rules
for what it offers; a build is ninja as `topics/ninja-toy.md` measured it: one slot of its own, a
token for every further edge, a look at the semaphore only at its start and when an edge ends.

    w = World(jobs=[Job("a", units=[Unit("u%d" % i, 0.3) for i in range(100)])])
    w.run()
    w.mean_lanes("a", 0, 5)
"""

import heapq
import itertools

from dispatch import Hold, Settings, Warden

TICK = 0.25         # the dispatcher is also run on a clock, for the rules that go by time


class Unit:
    def __init__(self, name, dur, w=1, needs=(), expect="dur", sensitive=False, width=None,
                 work=None, uses=(), timing=False):
        """`expect` is what Warden is told: "dur" for the true time, None for unknown, or a number.
        A tool has `width` (least, most) and `work` in lane-seconds; it then runs for work / width.
        `uses`: the services whose lanes count while it runs. `timing`: of that priority."""
        self.name, self.dur, self.w, self.needs = name, dur, w, needs
        self.uses, self.timing = tuple(uses), timing
        self.expect = dur if expect == "dur" else expect
        self.sensitive, self.width, self.work = sensitive, width, work


class Job:
    def __init__(self, name, at=0.0, units=(), room=None, build=None, build_start=0.3,
                 block=None, holds=()):
        """`room`: how many units its processes can hold at once (offered or running).
        `build`: phases of a ninja build, each a list of edge durations that are ready together.
        `block`: a job of fixed width, which holds that many lanes as its own.
        `holds`: resources it holds for its whole run. They are taken as it arrives, with no
        waiting: a scenario is to have them free then."""
        self.name, self.at, self.units, self.room = name, at, list(units), room
        self.block, self.holds = block, tuple(holds)
        self.build, self.build_start = build, build_start


class _Build:
    """Ninja under a jobserver, and the part of Drover that serves it."""

    def __init__(self, world, job, phases):
        self.world, self.job = world, job
        self.phases = [list(p) for p in phases]
        self.ready, self.running, self.finished = [], 0, 0
        self.own_busy = False
        self.sem = []               # tokens lying in the semaphore: [k, seen_by_ninja]
        self.held = []              # tokens ninja holds
        self.level = None           # the most tokens Warden lets it keep out
        self.sparing = False
        self.offered = 0
        self.over = False
        self.widest = 0

    @property
    def out(self):
        return len(self.sem) + len(self.held)

    def begin(self):
        # Its first tokens were offered with its unit, and those granted with it lie in the
        # semaphore before ninja starts.
        self.ready = self.phases.pop(0)
        self.world.at(self.world.now + self.job.spec.build_start, self._look)

    def _offer(self, n, of=None):
        for _ in range(n):
            self.offered += 1
            self.world.offer(self.job, kind="token", build="build", token_of=self, of=of)

    def token(self, k):                         # a `go` for a token
        self.offered -= 1
        if self.over:
            return False
        self.sem.append([k, False])             # ninja does not look now
        return True

    def _look(self):
        """Ninja starts what it can: on its own slot, then on a token for each further edge."""
        while self.ready:
            if not self.own_busy:
                self.own_busy, tok = True, None
            elif self.sem:
                tok = self.sem.pop(0)[0]
                self.held.append(tok)
            else:
                break
            dur = self.ready.pop(0)
            self.running += 1
            self.world.at(self.world.now + dur, lambda tok=tok: self._edge_end(tok))
        self.widest = max(self.widest, self.running)

    def _edge_end(self, tok):
        self.running -= 1
        self.finished += 1
        if tok is None:
            self.own_busy = False
        else:
            self.held.remove(tok)
            if self.level is not None and self.out + 1 > self.level:
                self.world.token_back(self.job, tok)        # Drover was waiting for it
            else:
                self.sem.append([tok, False])
        if not self.ready and not self.running:
            if not self.phases:
                return self._end()
            self.ready = self.phases.pop(0)
        self._look()
        for t in self.sem:
            t[1] = True                         # ninja was at the semaphore and left these
        unused = bool(self.sem)
        if self.sparing:
            self._give_spare()
        # The status line is all Drover sees of ninja. If every token that is out is in use, the
        # build may be able to use more: have as many again on offer, and one. If some lie
        # unused, it cannot: take back the offers that stand, so that none is granted into a
        # link, where it would lie unseen until the link ends.
        if unused:
            self.world.withdraw_tokens(self.job)
            self.offered = 0
        else:
            want = min(len(self.held) + 1, self.world.s.budget - 1 - self.out)
            self._offer(max(0, want - self.offered))

    def _end(self):
        self.over = True
        for k, _ in self.sem:
            self.world.token_back(self.job, k)
        self.sem = []
        self.world.withdraw_tokens(self.job)
        self.world.unit_done(self.job, self.build_k)

    def _give_spare(self):
        for t in [t for t in self.sem if t[1]]:
            self.sem.remove(t)
            self.world.token_back(self.job, t[0])

    def set_level(self, n, spare):
        if spare and not self.sparing:
            # Lanes are wanted: give back the tokens ninja has passed over, now and at every
            # status line while it lasts. Warden has dropped the offers it had not granted.
            self.offered = 0
            self.world.spares += 1
        self.sparing = spare
        if spare:
            self._give_spare()
        self.level = n
        while self.out > n and self.sem:
            self.world.token_back(self.job, self.sem.pop()[0])


class _Run:
    def __init__(self, spec):
        self.spec = spec
        self.pending = list(spec.units)
        self.on_offer = {}          # k -> Unit, or a _Build for a token
        self.running = {}           # k -> (Unit, lanes, started)
        self.started, self.ended = {}, {}
        self.refused = []           # the units Warden refused because their job closed a cycle
        self.build = None
        self.t_end = None


class World:
    def __init__(self, jobs, resources=None, settings=None, services=None, **kw):
        """`services`: {name: (lanes, "start" or "wait")}, the services that hold lanes."""
        self.s = settings or Settings(**kw)
        self.warden = Warden(self.s)
        for name, count in (resources or {}).items():
            self.warden.declare(name, count)
        # A dispatcher from before services held lanes is told of none, and of no unit's `uses`.
        self.serves = hasattr(self.warden, "service")
        for name, (lanes, busy) in (services or {}).items():
            if self.serves:
                self.warden.service(name, lanes, busy)
        self.now = 0.0
        self.events, self.order = [], itertools.count()
        self.k = itertools.count(1)
        self.runs = {}
        self.trace = []             # (time, {job: lanes}, lanes kept for a wide unit)
        self.gos = self.spares = 0
        self.max_used = 0
        self.block_at = {}          # job -> when its block was granted
        self.cycles = []            # (time, the job that closed it, its members)
        for spec in jobs:
            self.at(spec.at, lambda spec=spec: self._arrive(spec))

    # ---------------------------------------------------------------- the clock

    def at(self, t, fn):
        heapq.heappush(self.events, (t, next(self.order), fn))

    def run(self, until=3600.0):
        next_tick = 0.0
        while self.now < until:
            waiting = any(r.on_offer or r.pending for r in self.runs.values())
            t_event = self.events[0][0] if self.events else None
            if t_event is None and not waiting:
                break
            if t_event is None or (waiting and next_tick < t_event):
                self.now = max(self.now, next_tick)
            else:
                self.now = t_event
                while self.events and self.events[0][0] <= self.now:
                    heapq.heappop(self.events)[2]()
            next_tick = self.now + TICK
            self._dispatch()
        return self

    def _dispatch(self):
        self._admit()
        for _ in range(1000):
            msgs = self.warden.dispatch(self.now)
            for m in msgs:
                getattr(self, "_on_" + m[0])(*m[1:])
            if not any(m[0] == "go" for m in msgs):
                break
        else:
            raise RuntimeError("dispatch does not settle at %.2f" % self.now)
        self._cycles()
        w = self.warden
        self.max_used = max(self.max_used, w.used)
        self.trace.append((self.now, {j: job.lanes for j, job in w.jobs.items()},
                           w.free if w.keep else 0))

    # ---------------------------------------------------------------- Drover

    def _cycles(self):
        """Drover says `stuck` when nothing of its job runs and units are on offer, and
        `unstuck` when that is over. Warden then looks for a cycle of such jobs, and refuses
        the units of the job that closed it: they are not run, and the job goes on to its end."""
        w = self.warden
        if not hasattr(w, "cycle"):
            return                  # a dispatcher from before the cycle check
        for name, run in self.runs.items():
            j = w.jobs.get(name)
            if j is None or not run.admitted:
                continue
            idle = not run.running and any(isinstance(u, Unit) for u in run.on_offer.values())
            if idle and j.stuck is None:
                w.stuck(name, self.now)
            elif not idle and j.stuck is not None:
                w.stuck(name, self.now, False)
        found = w.cycle(self.now)
        if found:
            last, ks, members = found
            run = self.runs[last]
            for k in ks:
                w.withdraw(last, k)
                run.refused.append(run.on_offer.pop(k).name)
            self.cycles.append((self.now, last, members))
            self._top_up(run)
            self._maybe_end(run)

    def _arrive(self, spec):
        run = self.runs[spec.name] = _Run(spec)
        run.spec = spec
        run.admitted = True
        if spec.holds and hasattr(self.warden, "want"):
            # What it holds for its run it asks for, as Warden's server does, and it begins
            # when the dispatcher gives it all (review of 0.17.2, DI-7).
            self.warden.want(spec.name, self.now, [(n, "place") for n in spec.holds],
                             spec.name)
            run.admitted, run.holds = False, []
            return
        self.warden.hello(spec.name, self.now, block=spec.block)
        run.holds = [(name, Hold(spec.name, self.now)) for name in spec.holds]
        for name, hold in run.holds:
            self.warden.res[name].places.add(hold)
        self._begin(run)

    def _admit(self):
        """The jobs that wait to hold something for their run, in the order they came."""
        for run in self.runs.values():
            if not run.admitted:
                holds = self.warden.admit(run.spec.name, self.now)
                if holds is not None:
                    run.admitted, run.holds = True, holds
                    self.warden.hello(run.spec.name, self.now, block=run.spec.block)
                    self._begin(run)

    def _begin(self, run):
        spec = run.spec
        if spec.build:
            run.build = _Build(self, run, spec.build)
            run.build.build_k = self.offer(run, unit=Unit("build", 0))
            run.build._offer(self.s.budget - 1, of=run.build.build_k)
        self._top_up(run)

    def offer(self, run, unit=None, kind="unit", build=None, token_of=None, of=None):
        k = next(self.k)
        if kind == "token":
            run.on_offer[k] = token_of
            more = {} if of is None else {"of": of}
            self.warden.offer(run.spec.name, self.now, k, kind="token", build=build, **more)
            return k
        run.on_offer[k] = unit
        more = {"uses": unit.uses} if unit.uses and self.serves else {}
        self.warden.offer(run.spec.name, self.now, k, kind="tool" if unit.width else "unit",
                          w=unit.w, width=unit.width, needs=unit.needs, expect=unit.expect,
                          sensitive=unit.sensitive, timing=unit.timing, **more)
        return k

    def _top_up(self, run):
        """Keep a window on offer: as many as the budget, and never more than the room."""
        def units(d):
            return sum(1 for u in d.values() if isinstance(u, (Unit, tuple)))
        while run.pending:
            held = units(run.on_offer) + units(run.running)
            if run.spec.room is not None and held >= run.spec.room:
                break
            if units(run.on_offer) >= self.s.budget + self._waiting(run):
                break
            self.offer(run, unit=run.pending.pop(0))

    def _waiting(self, run):
        j = self.warden.jobs[run.spec.name]
        return sum(1 for o in j.offers if o.held_up or o.timing)

    def _on_block(self, job, n):
        self.block_at[job] = self.now

    def _on_go(self, job, k, w, tokens=()):
        self.gos += 1
        for t in tokens:                        # a build's tokens, granted with its unit
            self._on_go(job, t, 1)
        run = self.runs[job]
        what = run.on_offer.pop(k)
        if isinstance(what, _Build):
            if not what.token(k):
                self.warden.void(job, k, self.now)
            return
        run.started[what.name] = self.now
        run.running[k] = (what, w, self.now)
        if run.build and k == run.build.build_k:
            return run.build.begin()
        dur = what.work / w if what.work else what.dur
        self.at(self.now + dur, lambda: self.unit_done(run, k))

    def unit_done(self, run, k):
        unit, w, t0 = run.running.pop(k)
        run.ended[unit.name] = self.now
        self.warden.done(run.spec.name, k, self.now)
        self._top_up(run)
        self._maybe_end(run)

    def _maybe_end(self, run):
        if not run.pending and not run.running and \
                not any(isinstance(u, Unit) for u in run.on_offer.values()):
            run.t_end = self.now
            self.warden.bye(run.spec.name)
            for name, hold in run.holds:
                self.warden.res[name].places.discard(hold)

    def token_back(self, run, k):
        if run.spec.name in self.warden.jobs:
            self.warden.done(run.spec.name, k, self.now)

    def withdraw_tokens(self, run):
        for k in [k for k, u in run.on_offer.items() if isinstance(u, _Build)]:
            del run.on_offer[k]
            self.warden.withdraw(run.spec.name, k)

    def _on_level(self, job, build, n, spare):
        run = self.runs[job]
        if spare and not run.build.sparing:
            for k in [k for k, u in run.on_offer.items() if isinstance(u, _Build)]:
                del run.on_offer[k]
        run.build.set_level(n, spare)

    # ---------------------------------------------------------------- what was seen

    def mean_lanes(self, job, a, b):
        """The mean number of lanes `job` had in use between two times."""
        total, last_t, last = 0.0, a, 0
        for t, lanes, kept in self.trace:
            if t > b:
                break
            if t >= a:
                total += last * (t - last_t)
                last_t = t
            last = lanes.get(job, 0)
        return (total + last * (b - last_t)) / (b - a)

    def lanes_at(self, t):
        got = {}
        for when, lanes, kept in self.trace:
            if when > t:
                break
            got = lanes
        return got

    def kept_time(self, a, b):
        """How long, between two times, lanes stood kept for a wide unit."""
        total, last_t, last = 0.0, a, False
        for t, lanes, kept in self.trace:
            if t > b:
                break
            if t >= a:
                total += (t - last_t) if last else 0
                last_t = t
            last = kept > 0
        return total + ((b - last_t) if last else 0)

    def started(self, job, unit):
        return self.runs[job].started.get(unit)

    def ended(self, job, unit=None):
        return self.runs[job].ended.get(unit) if unit else self.runs[job].t_end
