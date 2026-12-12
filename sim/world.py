"""A world for the dispatcher: jobs made of numbers, a clock, and a ninja that behaves as measured.

Nothing here starts a process. A job is a list of units with durations; a Drover is a few rules
for what it offers; a build is ninja as `topics/ninja-toy.md` measured it: one slot of its own, a
token for every further edge, a look at the semaphore only at its start and after each edge it
handles. Drover's side of a build is Drover's own code: `Builds` and a `Jobserver`
(drover/builds.py), given a semaphore made of numbers and a port into this world.

    w = World(jobs=[Job("a", units=[Unit("u%d" % i, 0.3) for i in range(100)])])
    w.run()
    w.mean_lanes("a", 0, 5)
"""

import heapq
import itertools

from dispatch import Hold, Settings, Warden
from drover.builds import Builds, Jobserver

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


READ = 0.005        # Drover reads what its semaphore's thread got, and ninja's status lines, this
#                     long after they were posted: a turn of its loop on a full machine
LOOK = 0.001        # ninja looks at the semaphore this long after it gave an ended edge's token
#                     back, and handles the next ended edge after that. Drover's loop may come
#                     between (topics/ninja-build-flake.md, "A fault in Drover")


class _Semaphore:
    """A semaphore made of numbers, with the parts of `drover.builds.WinSemaphore` that a
    `Jobserver` uses. The thread that waits for tokens is a count: while it wants some, a token
    given back is its at once, and is posted to Drover, which reads of it `READ` later."""

    def __init__(self, world, post):
        self.world, self._post = world, post
        self.name = "sim"
        self.lying = 0              # tokens in the semaphore
        self._want = 0              # tokens the thread waits for
        self.came = 0               # tokens the thread got that Drover has not read of
        self.closed = False

    def _serve(self):
        while self._want > 0 and self.lying > 0 and not self.closed:
            self.lying -= 1
            self._want -= 1
            self.came += 1
            self.world.at(self.world.now + READ, self._post)

    def release(self, n):
        self.lying += n
        self._serve()
        return True

    def try_take(self):
        if self.lying > 0:
            self.lying -= 1
            return True
        return False

    def want(self, n):
        self._want = max(0, n)
        self._serve()

    def still(self):
        self._want = 0
        return self.came

    def wanted(self):
        return self.came, self._want

    def read(self):
        self.came -= 1

    def close(self):
        self.closed = True


class _Build:
    """Ninja under a jobserver, as `topics/ninja-toy.md` measured it, served by Drover's own
    `Jobserver` and `Builds` (drover/builds.py) through a semaphore of numbers and a port."""

    def __init__(self, world, run, phases):
        self.world, self.run = world, run
        self.phases = [list(p) for p in phases]
        self.total = sum(len(p) for p in self.phases)
        self.ready, self.running, self.finished = [], 0, 0
        self.own_busy = False
        self.widest = 0             # the most edges that ran at once
        self.js = None              # Drover's Jobserver, made at the build's `go`
        self.over = False

    def begin(self, tokens, first):
        """The build's `go`: `tokens` were granted with it, and the rest of `first` stand."""
        w, run = self.world, self.run
        self.sem = _Semaphore(w, lambda: run.builds.came(self.js, w.now))
        js = self.js = Jobserver(None, sem=self.sem)
        js.put(len(tokens))
        js.key, js.served, js.t_born = "build", True, w.now
        run.builds.append(js)
        for k in first:
            if k in tokens:
                js.tokens.append([k, -1])
                w.ledger(run, 1)
            else:
                js.offered.add(k)
        self.ready = self.phases.pop(0)
        w.at(w.now + run.spec.build_start, self._look)

    def _look(self):
        """Ninja starts what it can: on its own slot, then on a token for each further edge.
        Then it handles the next edge that has ended, if one has."""
        while self.ready and not self.over:
            if not self.own_busy:
                self.own_busy, tok = True, False
            elif self.sem.try_take():
                tok = True
            else:
                break
            dur = self.ready.pop(0)
            self.running += 1
            self.world.at(self.world.now + dur, lambda tok=tok: self._edge_end(tok))
        self.widest = max(self.widest, self.running)
        self.busy = False
        if self.ended:
            self._handle()

    busy = False                    # ninja handles an ended edge and has not looked again yet
    ended = ()                      # edges that ended and that ninja has not handled yet

    def _edge_end(self, tok):
        """An edge's process ended. Ninja handles one at a time, and looks between."""
        self.ended = list(self.ended) + [tok]
        if not self.busy:
            self._handle()

    def _handle(self):
        """Ninja prints a status line for the edge, which counts it as running, and gives its
        token back; it looks at the semaphore a moment later."""
        w = self.world
        tok = self.ended.pop(0)
        self.busy = True
        line = (self.finished + 1, self.total, self.running)
        self.running -= 1
        self.finished += 1
        if tok:
            self.sem.release(1)
        else:
            self.own_busy = False
        w.at(w.now + READ, lambda: self._line(*line))
        if not self.ready and not self.running:
            if not self.phases:
                self.over = True
                return w.at(w.now + READ, self._exit)
            self.ready = self.phases.pop(0)
        w.at(w.now + LOOK, self._look)

    def _line(self, edges, total, running):
        """Drover reads a status line (run.py, `_on_ninja`)."""
        js = self.js
        if js.closed:
            return
        js.lines += 1
        js.edges, js.total = edges, total
        js.widest = max(js.widest, running)
        js.running, js.t_line, js.probed, js.lying = running, self.world.now, False, 0
        js.t_look = None
        self.run.builds.line(js, running, self.world.now)

    def _exit(self):
        """Ninja has exited: Drover ends the build and says its unit is done."""
        run = self.run
        self.world.ledger(run, -run.builds.over(self.js))
        run.builds.remove(self.js)
        self.world.unit_done(run, self.build_k)


class _Port:
    """What `Builds` reaches Drover through (drover/builds.py, `BuildPolicy`)."""

    warden = True

    def __init__(self, world, run):
        self.world, self.run = world, run

    @property
    def width(self):
        return self.run.spec.block or self.world.s.budget

    @property
    def used(self):
        r = self.run
        return sum(w for _, w, _ in r.running.values()) + sum(js.out for js in r.builds)

    def offer_tokens(self, js, n):
        for _ in range(max(0, n)):
            js.offered.add(self.world.offer(self.run, kind="token", build=js.key,
                                            token_of=self.run.build))

    def withdraw_tokens(self, js):
        for k in sorted(js.offered):
            self.run.on_offer.pop(k, None)
            self.world.warden.withdraw(self.run.spec.name, k)
        js.offered.clear()

    def drop_offers(self, js):
        for k in js.offered:
            self.run.on_offer.pop(k, None)
        js.offered.clear()

    def token_done(self, k):
        self.world.token_back(self.run, k)

    def ledger(self, n):
        self.world.ledger(self.run, n)

    def trace(self, text):
        pass


class _Run:
    def __init__(self, spec):
        self.spec = spec
        self.pending = list(spec.units)
        self.on_offer = {}          # k -> Unit, or a _Build for a token
        self.running = {}           # k -> (Unit, lanes, started)
        self.started, self.ended = {}, {}
        self.refused = []           # the units Warden refused because their job closed a cycle
        self.build = None
        self.builds = None          # Drover's `Builds`, with a port into this world
        self.ledger = 0             # lanes the build's tokens hold, counted as Drover counts them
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
            # A build's policy goes by time too (QUIET, DIP): Drover's loop turns while it lasts.
            waiting = any(r.on_offer or r.pending or r.builds for r in self.runs.values())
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
        for run in self.runs.values():
            self._own_units_first(run)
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
            # Its unit, and its first tokens offered with it (run.py, `_offer_warden`).
            run.build = b = _Build(self, run, spec.build)
            run.builds = Builds(_Port(self, run))
            b.build_k = self.offer(run, unit=Unit("build", 0))
            b.first = [self.offer(run, kind="token", build="build", token_of=b, of=b.build_k)
                       for _ in range(run.builds.port.width - 1)]
        self._top_up(run)

    def _own_units_first(self, run):
        """Drover's turn for its builds (run.py, `_own_units_first`): the lanes its own units
        wait for alone."""
        if not run.builds:
            if run.builds is not None:
                run.builds.short = 0
            return
        j = self.warden.jobs.get(run.spec.name)
        short = sum(u.w for u in run.on_offer.values()
                    if isinstance(u, Unit) and not u.timing and not u.needs)
        run.builds.own_units_first(self.now, short if j is not None else 0)

    def ledger(self, run, n):
        run.ledger += n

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
        self.gos += 1 + len(tokens)
        run = self.runs[job]
        what = run.on_offer.pop(k)
        if isinstance(what, _Build):            # a token (run.py, `_on_warden`)
            js = what.js
            js.offered.discard(k)
            if js.closed:
                self.warden.void(job, k, self.now)
                return
            js.granted(k)
            self.ledger(run, 1)
            return
        run.started[what.name] = self.now
        run.running[k] = (what, w, self.now)
        if run.build and k == run.build.build_k:
            # Its first tokens: those granted with it, and those that stand (`_start_plain`).
            b = run.build
            for t in b.first:
                if t in tokens:
                    run.on_offer.pop(t)
            return b.begin(tokens, b.first)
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

    def _on_level(self, job, build, n, spare):
        run = self.runs[job]
        js = run.build.js
        if spare and js is not None and not js.sparing:
            self.spares += 1
        if run.builds:
            run.builds.on_level({"token": build, "most": n, "spare": spare}, self.now)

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
