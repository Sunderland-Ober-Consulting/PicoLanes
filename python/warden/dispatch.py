"""Warden's dispatch rules, as code that can be run.

This is the order of topics/design-server.md section 4 and the waiting rules of its section 5,
written so that the reviewers' scenarios can be run through it instead of argued. It decides and
does nothing else: it starts no process and keeps no clock of its own. A caller tells it what
happened (`hello`, `offer`, `done`, `void`, ...) and calls `dispatch(now)`, which returns the
messages Warden would send. `world.py` is such a caller, with jobs made of numbers.

What is here: grants and their end, the one order for a free lane, the allowance, the even share,
lanes kept for a wide unit, tools with a width, the overdraft, a ninja build's tokens, named
resources with places and shared holders, turns by job, and stops; and a job with a width of its
own, which never holds more lanes than that (owner, 2026-12-19: "At most N lanes").

Also here: the cycle check (section 5), for the jobs that hold a resource for their whole run
and have said that they are stuck.

What is not: process starts and what a process holds for its life, services, desktops, the wait
clock (it is Drover's), Warden's own failure.
"""

import math

import lanebase
from lanebase import TIMING

NEVER = float("-inf")


class Settings:
    # Three quarters of the logical processors (owner, 2026-12-26), unless the settings name one.
    budget = lanebase.budget()
    # Lane-seconds a job is served first for, up to an even share; 0: none is (the owner,
    # 2027-01-01). Above 0, jobs smaller than that which keep coming shut a long one out
    # (topics/long-jobs.md section 6).
    boost = 0.0
    allowance = 30.0  # lane-seconds up to which a job counts as new, for a lane over the budget
    keep_after = 5.0  # a wide unit waits this long before lanes are kept for it
    keep_for = 30.0  # lanes are kept this long at most
    lend_expect = 2.0  # a unit let through on a kept lane is expected to take this at most
    _overdraft = None  # set: lanes over the budget, for the whole machine, as given
    overdraft_after = 5.0  # a first unit waits this long before it is given one
    # Lanes that units of priority `timing` may have at once, over every job: a quarter of the
    # logical processors (owner, 2026-12-11). Such units run above normal priority.
    timing = TIMING
    # Whose units come first once a lane is free: "even", the job with the fewest lanes, or "least",
    # the one with the least left to do (topics/long-jobs.md section 5), which starves a long job
    # while short ones keep coming: no default (the owner, 2027-01-01; section 6 there).
    order = "even"
    patience = 300.0  # seconds after which what a job has left counts half, for "least"
    stop_after = 10.0  # a unit needing several resources waits this long before it stops them
    stop_soon = 60.0  # a stop is lifted while another resource it needs is held longer than this

    def __init__(self, **kw):
        for k, v in kw.items():
            if not hasattr(Settings, k) or k.startswith("_"):
                raise TypeError(k)
            setattr(self, k, v)

    @property
    def overdraft(self):
        """Lanes over the budget, for the whole machine: the machine's (`lanebase.overdraft`,
        from its default budget, whatever budget is set), capped so that the budget and it never
        pass the processors (owner, 2026-12-26). One given is taken as it is."""
        if self._overdraft is not None:
            return self._overdraft
        p = lanebase.PROCESSORS
        return min(lanebase.overdraft(p), max(0, p - self.budget))

    @overdraft.setter
    def overdraft(self, n):
        self._overdraft = n


class Offer:
    def __init__(
        self,
        k,
        job,
        seq,
        now,
        kind="unit",
        w=1,
        width=None,
        needs=(),
        expect=None,
        sensitive=False,
        build=None,
        of=None,
        uses=(),
        backstop=0,
        timing=False,
        chain=0.0,
        usual=None,
    ):
        self.k, self.job, self.seq, self.t_offer = k, job, seq, now
        # The seconds of the longest chain that waits on it, its own time included, as its
        # Drover reckons them: a job's offers are taken longest chain first (the owner,
        # 2026-12-13; topics/chain-order.md). A token has its build's.
        self.chain = chain
        self.uses = tuple(uses)  # the services whose lanes count while it runs
        self.kind = kind  # unit, tool, token
        self.w, self.width = w, width  # width is (least, most) for a tool
        self.needs = tuple((n, "place") if isinstance(n, str) else tuple(n) for n in needs)
        self.expect, self.sensitive, self.build = expect, sensitive, build
        # The seconds it usually takes by Warden's history, or None. Only `short` goes by it.
        self.usual = usual
        # A token offered with its build's own unit: the `k` of that unit's offer. It is granted
        # only once the unit is, and in that pass it goes out with the unit's `go`.
        self.of = of
        self.backstop = backstop  # of its lanes, those it leaves idle
        self.timing = timing  # its other lanes count against `Settings.timing`
        self.granted = False
        self.taken = False  # another Warden granted it (`Warden.take`)
        self.held_up = {}  # resource -> when it was first passed over for it
        self.lapsed = False  # a tool whose keeping ran out
        self.t_timing = None  # since when it waits for `timing` lanes alone
        self.got = self.t_go = None  # lanes granted, and when
        self.charge = 0.0
        self.undo = None  # what a void puts back

    def short(self, most):
        """Whether it is expected to take `most` seconds or less: by its list, or by the history
        where the list says nothing (the owner, 2026-12-30: "Use the history")."""
        secs = self.usual if self.expect is None else self.expect
        return secs is not None and secs <= most

    def __repr__(self):
        return "<%s %s/%s>" % (self.kind, self.job.id, self.k)


class Hold:
    """What stands in a resource's place for a job that holds it for its whole run. It has no
    expected time, and it does not end soon: a stop is lifted while one is in the way."""

    expect = None
    life = True

    def __init__(self, job, now):
        self.job, self.t_go = job, now


class Admission:
    """A job's request to hold resources for its whole run, all or none, while it waits to
    begin (owner, 2026-12-12: "A: in the dispatcher"; review of 0.17.2, DI-7). It stops and
    is stopped as a unit's request is, so that other jobs' new units wait their turn behind it
    and the cycle check sees it. It takes no lanes."""

    kind = "admit"
    timing = False
    backstop = 0
    uses = ()
    granted = False

    def __init__(self, job, seq, now, needs, holder):
        self.job, self.seq, self.t_offer = job, seq, now
        self.k = None
        self.needs = tuple((n, "place") if isinstance(n, str) else tuple(n) for n in needs)
        self.holder = holder  # what each Hold names as its job
        self.held_up = {}
        self.passed = set()  # (resource, job) of each unit granted one while this waited

    def __repr__(self):
        return "<admit %s>" % self.job.id


class Job:
    def __init__(self, id, now, width=None):
        self.id, self.t_hello = id, now
        # The most lanes it may hold at once, or None (`--width N`; topics/width-cap.md).
        self.width = width
        self.paused = False
        self.offers = []  # on offer: the longest chain first, then the oldest
        self.grants = {}  # k -> Offer
        self.last_go = NEVER
        self.charged = 0.0  # lane-seconds charged to the allowance and settled
        self.first_wide = None  # (k, since): its first ready unit is wide and waits
        self.level = {}  # build -> the most tokens it was last told to keep out
        self.told = {}  # build -> (level, spare) as last sent
        # build -> the tokens it uses, by Drover's word that it holds lanes it does not use:
        # it wants no more until Drover says that it uses more (`sated`; DI-11)
        self.sated = {}
        # sated builds that were granted the one more lane they asked for: they keep it until
        # Drover's next word on them
        self.lent = set()
        self.cap = None  # with builds: the lanes its tokens may bring it to
        self.stuck = None  # when it said that it is stuck, if it is
        self.spoke = False  # it has had something on offer
        self.plan = None  # what it has left to do (`plan.Plan`), if the server says it
        self.spent = 0.0  # the lane-seconds of its grants that have ended, tokens and all

    @property
    def lanes(self):
        return sum(o.got for o in self.grants.values())

    def out(self, build):
        return sum(1 for o in self.grants.values() if o.kind == "token" and o.build == build)

    def begun(self, o):
        """False for a token that was offered with its build's unit while that unit waits."""
        return o.of is None or o.of in self.grants


class Resource:
    def __init__(self, name, count):
        self.name, self.count = name, count
        self.places, self.shared = set(), set()  # the offers that hold it
        self.last = {}  # job id -> when it was last granted it, a place or shared


class Warden:
    def __init__(self, settings=None):
        self.s = settings or Settings()
        self.jobs, self.res = {}, {}
        self.svc = {}  # a service that holds lanes -> (lanes, "start" or "wait")
        self.load = None  # (a resource's name, the lanes to share while it is held)
        self.seq = 0
        self.keep = None  # {"offer", "since", "lent": set of offers}
        self.bar_until = NEVER  # lanes are kept for nobody before this
        self.tkeep = None  # {"offer", "since"}: `timing` lanes kept for a wide unit
        self.tbar_until = NEVER  # and for nobody before this
        self.admits = {}  # job id -> its Admission, while it waits to begin
        # The brake (`brake.py`; owner, 2026-12-20): while the machine is busy, nothing new is
        # granted. The server says when; the order below is otherwise the same.
        self.braked = False
        self.msgs = []
        self.fresh = {}

    # ---------------------------------------------------------------- what Warden is told

    def declare(self, name, count=1):
        self.res[name] = Resource(name, count)

    def service(self, key, lanes=0, busy="wait"):
        """A service whose own work takes `lanes` lanes (job-file.md section 6b). They count
        against the budget, once, while a unit that uses the service runs. `busy` says what
        the first such unit does when they are not free: "wait" for them, or "start" at once,
        and the lanes in use then stand above the budget until running units end."""
        if lanes:
            self.svc[key] = (lanes, busy)
        else:
            self.svc.pop(key, None)

    def hello(self, job, now, width=None):
        self.jobs[job] = Job(job, now, width)

    def bye(self, job):
        j = self.jobs.pop(job)
        for o in list(j.grants.values()):
            self._release(o)
            if self.keep:
                self.keep["lent"].discard(o)  # DI-12
        if self.keep and self.keep["offer"].job is j:
            self.keep = None
        if self.tkeep and self.tkeep["offer"].job is j:
            self.tkeep = None

    def offer(self, job, now, k, **spec):
        j = self.jobs[job]
        self.seq += 1
        if k in {o.k for o in j.offers} or k in j.grants:
            # Drover numbers each offer once; a repeated number would lose a grant and leave
            # its resources held (review of 0.17.2, DI-13). The server refuses it first.
            raise KeyError("offer %r of %s is on offer or granted already" % (k, job))
        o = Offer(k, j, self.seq, now, **spec)
        for name, _mode in o.needs:
            if name not in self.res:
                raise KeyError("resource %r is not declared" % name)
        # In its place among the job's offers: after every one with a chain as long, so that
        # wherever a job's first offer is taken, it is its longest chain, then its oldest.
        at = next((i for i, x in enumerate(j.offers) if x.chain < o.chain), len(j.offers))
        j.offers.insert(at, o)
        j.spoke = True
        return o

    def sated(self, job, build, uses):
        """Drover's word on a build of the job (topics/build-wants.md): it holds lanes it does
        not use and uses `uses` tokens, and wants no more; or, with None, it uses more than
        that again."""
        j = self.jobs.get(job)
        if j is None:
            return
        j.lent.discard(build)
        if uses is None:
            j.sated.pop(build, None)
        else:
            j.sated[build] = max(0, int(uses))

    def begins(self, job, build):
        """The unit `build` is put on offer: a build it runs is a new one, also where an earlier
        try of it ran under the same name. What was said of that one, and to it, is none of the
        new one's (review of 0.21.2, WC-4): a retry was held to the few lanes its first try used
        as it ended."""
        j = self.jobs[job]
        j.lent.discard(build)
        for said in (j.sated, j.level, j.told):
            said.pop(build, None)

    # ---------------------------------------------------------------- holds for a job's run

    def want(self, job, now, needs, holder=None):
        """A job asks to hold `needs` ([(name, "place" or "shared")]) for its whole run. It
        waits until `admit` gives it them all. `holder`: what its holds name as their job."""
        for name, _ in needs:
            if name not in self.res:
                raise KeyError("resource %r is not declared" % name)
        self.seq += 1
        j = self.jobs.get(job) or Job(job, now)
        self.admits[job] = Admission(j, self.seq, now, needs, holder if holder is not None else j)
        return self.admits[job]

    def unwant(self, job):
        """The job has gone, or was refused, before it began."""
        self.admits.pop(job, None)

    def admit_in_the_way(self, job, now):
        """What keeps a job's request for its run waiting: the names, in its own order."""
        return self._admit_out(self.admits[job], self._stops(now))

    def _admit_out(self, a, stops):
        def placed(n):
            # A hold for a whole run, taken shared, would keep a unit that waits for a place
            # out for that whole run: it waits for the unit first, however new the unit is. Not
            # for one that its own job's width holds back (the review of 0.29.0, WK-4).
            return any(
                (n, "place") in o.needs and not self.over_width(o)
                for j in self.jobs.values()
                if not j.paused
                for o in j.offers
            )

        return [
            n
            for n, m in a.needs
            if not self._there(a, self.res[n], m)
            or self._barred(a, n, m, stops)
            or (placed(n) if m == "shared" else self._goes_first(a, n, stops))
        ]

    def _goes_first(self, a, name, stops):
        """Whether a unit of another job, held up for the resource since before `a` asked to hold
        it for its run, is to have it first: one unit of each such job, so that the unit does
        not wait for every later job's whole run, nor the later job for a whole queue (owner,
        2026-12-18: "One unit per job"; review of 0.21.2, DS-3). Only a unit that nothing but
        the resource and lanes holds up, or the resource would stand free for nothing: so not
        one that its own job's width holds back (the review of 0.29.0, WK-4)."""
        return any(
            o.held_up.get(name, a.t_offer) < a.t_offer
            and not self.over_width(o)
            and not self.timing_bars(o)
            and not (o.timing and self.load_taken())
            and (o.width[0] if o.kind == "tool" else o.w) + self._beside(o)
            <= self.budget + self.s.overdraft
            and all(
                (n == name or self._there(o, self.res[n], m)) and not self._barred(o, n, m, stops)
                for n, m in o.needs
            )
            for j in self.jobs.values()
            if j is not a.job and not j.paused and (name, j.id) not in a.passed
            for o in j.offers
        )

    def admit(self, job, now):
        """Give the job what it asked for its run, if all of it can be had now: [(name,
        Hold)], or None and it waits. To be called for the jobs in the order they came: nothing
        here keeps a later one from what an earlier one waits for and could have."""
        a = self.admits[job]
        out = self._admit_out(a, self._stops(now))
        for n in out:
            a.held_up.setdefault(n, now)
        if out:
            return None
        del self.admits[job]
        return self.hold(a.needs, a.holder, now)

    def hold(self, needs, holder, now):
        """A job holds `needs` for its whole run from `now` on, whether they were free or not:
        [(name, Hold)]. `admit` has seen that they are; a job that comes from another Warden has
        them already (topics/replace-under-jobs.md)."""
        holds = []
        for name, mode in needs:
            h = Hold(holder, now)
            (self.res[name].shared if mode == "shared" else self.res[name].places).add(h)
            holds.append((name, h))
        return holds

    def take(self, job, now, k, got, ran, **spec):
        """A grant that another Warden made and that still holds: `got` lanes, for `ran` seconds
        by now; `spec` is what its offer said (topics/replace-under-jobs.md). It is taken as
        given, above the budget and a job's width too, since it runs: nothing more starts until
        enough has ended. Returns the resources that it holds beside what shuts it out, which no
        Warden grants: [] if all is well. To be called before anything is granted here."""
        o = self.offer(job, now - ran, k, **spec)
        o.taken = True
        self._granted(o, got, now - ran)
        return [
            name
            for name, _ in o.needs
            for r in (self.res[name],)
            if len(r.places) > r.count or (r.places and r.shared)
        ]

    def withdraw(self, job, k):
        j = self.jobs[job]
        j.offers = [o for o in j.offers if o.k != k and o.of != k]

    def _with(self, j, k):
        """A unit's grant has ended: the tokens offered with it end with it."""
        j.offers = [o for o in j.offers if o.of != k]
        for t in [t for t in j.grants.values() if t.of == k]:
            del j.grants[t.k]
            self._release(t)
            if self.keep:
                self.keep["lent"].discard(t)

    def pause(self, job, on=True):
        self.jobs[job].paused = on

    def lost(self, job):
        """The job's connection is gone and its process may still run: it keeps what it was
        granted, until `bye`, and nothing more of it can start. So it waits for nothing that
        another job could have: not to hold something for its run, nor for more lanes for its
        builds (the review of 0.21.2, WC-5)."""
        self.unwant(job)
        if job in self.jobs:
            self.jobs[job].offers = []
            self.pause(job)

    def stuck(self, job, now, on=True):
        """The job says that nothing of it runs, and that nothing of it can start but by the
        grant of a unit it has on offer; or that this is over."""
        self.jobs[job].stuck = now if on else None

    # ---------------------------------------------------------------- the cycle check

    def _against(self, o, name, mode, among):
        """The jobs of `among` whose holds for their whole run are enough, by themselves, to
        keep this request waiting. A resource with several places is shut only when the jobs
        of `among` fill it (design-server 5): a holder outside may yet give its place up."""
        r = self.res[name]

        def life(holders):
            ids = [getattr(h.job, "id", h.job) for h in holders if getattr(h, "life", False)]
            return [i for i in ids if i in among and i != o.job.id]

        places, shared = life(r.places), life(r.shared)
        if mode == "shared":
            return set(places)
        if shared:
            return set(shared) | set(places)
        return set(places) if len(places) >= r.count else set()

    def cycle(self, now=None):
        """A deadlock among jobs that hold resources for their whole run: each has said it is
        stuck, and every unit it has on offer waits for a resource that the others hold. None,
        or (job, [k], [(job, [what it holds that another waits for], [what it waits for])]):
        the job whose `stuck` came last, which is the request that closed the cycle, its
        offers, and the jobs of the cycle. Jobs that only wait behind the cycle are left out.

        A unit barred by a stop waits for what the stop's own unit waits for (DI-5): `now`
        says which stops are in force; without it, none is counted."""
        stops = self._stops(now) if now is not None else []

        def by_stops(o, n, m, among):
            """The jobs whose holds keep the stops that bar `o` on `n` from ever lifting."""
            out, own = set(), [s for s in stops if s[0] is o]
            for s in stops:
                if s[0] is not o and s[1] == n and self._barred(o, n, m, own + [s]):
                    for a, b in s[0].needs:
                        out |= self._against(s[0], a, b, among)
            return out

        def dead(j, among):
            if j.stuck is None or j.paused or j.grants or not j.offers:
                return None
            waits = {}
            for o in j.offers:
                if o.kind == "token":
                    if j.begun(o):
                        return None
                    continue  # it waits with its build's unit
                shut = {
                    n: self._against(o, n, m, among) | by_stops(o, n, m, among) for n, m in o.needs
                }
                if self.load and (
                    o.timing or ((self.load[0], "shared") in o.needs and self._timing_first(stops))
                ):
                    # A `timing` unit waits for system load as a place would: for every holder.
                    # A request for the load that `timing` work keeps out waits for the same.
                    n = self.load[0]
                    shut[n] = shut.get(n, set()) | self._against(o, n, "place", among)
                shut = {n: ids for n, ids in shut.items() if ids}
                if not shut:
                    return None  # this unit waits for nothing the others hold
                for n, ids in shut.items():
                    waits.setdefault(n, set()).update(ids)
            return waits

        among = set(self.jobs)
        while True:
            waits = {i: dead(self.jobs[i], among) for i in among}
            keep = {i for i in among if waits[i] is not None}
            if keep == among:
                break
            among = keep
        # Of those, the jobs that another one waits for: the rest only wait behind the cycle.
        while among:
            needed = {i for k in among for ids in waits[k].values() for i in ids if i in among}
            if needed == among:
                break
            among = needed
        if not among:
            return None
        last = max(among, key=lambda i: (self.jobs[i].stuck, self.jobs[i].t_hello, i))
        members = []
        for i in sorted(among, key=lambda i: (self.jobs[i].t_hello, i)):
            holds = sorted({n for k in among if k != i for n, ids in waits[k].items() if i in ids})
            members.append((i, holds, sorted(n for n, ids in waits[i].items() if ids & among)))
        return last, [o.k for o in self.jobs[last].offers if o.kind != "token"], members

    def done(self, job, k, now, wall=None):
        j = self.jobs[job]
        o = j.grants.pop(k)
        j.spent += max(0.0, now - o.t_go) * o.got
        self._release(o)
        if o.kind != "token":
            self._with(j, k)
            ran = wall if wall is not None else now - o.t_go
            j.charged += ran * o.got - o.charge
        if self.keep:
            self.keep["lent"].discard(o)

    def void(self, job, k, now, ran=None):
        """The grant was not used: put back what its `go` changed."""
        j = self.jobs[job]
        o = j.grants.pop(k)
        j.spent += max(0.0, now - o.t_go) * o.got
        self._release(o)
        if o.kind != "token":
            self._with(j, k)
        j.charged -= o.charge
        if ran:
            j.charged += ran * o.got
        else:
            j.last_go = o.undo["last_go"]
            for name, when in o.undo["turns"].items():
                if when is None:
                    self.res[name].last.pop(j.id, None)
                else:
                    self.res[name].last[j.id] = when
            for a, what in o.undo["passed"]:
                a.passed.discard(what)
        if self.keep:
            self.keep["lent"].discard(o)

    def _release(self, o):
        for name, _mode in o.needs:
            r = self.res[name]
            r.places.discard(o)
            r.shared.discard(o)

    # ---------------------------------------------------------------- counting

    def counting(self):
        """The services whose lanes count now: those that a running unit uses."""
        if not self.svc:
            return set()
        return {
            s
            for j in self.jobs.values()
            for o in j.grants.values()
            for s in o.uses
            if s in self.svc
        }

    @property
    def service_lanes(self):
        return sum(self.svc[s][0] for s in self.counting())

    def _beside(self, o):
        """The lanes that have to be free beside the unit's own: those of each service it
        uses that waits for its lanes, and whose lanes do not count yet."""
        if not o.uses or not self.svc:
            return 0
        on = self.counting()
        return sum(
            self.svc[s][0]
            for s in set(o.uses)
            if s in self.svc and s not in on and self.svc[s][1] == "wait"
        )

    def loaded(self):
        """True while anything holds the resource that raises the lanes (`load`): a job for
        its whole run, or a unit that runs. One that only waits for it raises nothing, and
        neither does a job that has had nothing on offer yet: it says `hello` first and
        offers its units a moment later, and lanes raised at its `hello` went to the jobs
        that were there, before it had a unit to share them with (found 2026-12-08)."""
        r = self.res.get(self.load[0]) if self.load else None
        return bool(r and any(self._raises(h) for h in r.shared))

    def _raises(self, h):
        """Whether a holder of system load raises the lanes now: a unit that runs does, and
        a job's hold for its run does once the job has had something on offer. A hold of
        a job the dispatcher does not know raises them."""
        if not getattr(h, "life", False):
            return True
        j = self.jobs.get(getattr(h.job, "id", h.job))
        return j is None or j.spoke

    @property
    def budget(self):
        """The lanes to share now: the settings' budget, or more while system load is held
        (owner, 2026-12-08). Every job has them, by the usual order. When the last holder lets
        go nothing is cut off: nothing starts until enough has ended, as after a lower budget."""
        if self.loaded():
            return max(self.s.budget, self.load[1])
        return self.s.budget

    @property
    def used(self):
        return sum(j.lanes for j in self.jobs.values()) + self.service_lanes

    @property
    def timing_used(self):
        """The lanes that units of priority `timing` work on now. A backstop is idle, and so is
        not among them."""
        return sum(
            o.got - o.backstop for j in self.jobs.values() for o in j.grants.values() if o.timing
        )

    def timing_bars(self, o):
        """Whether `o` has to wait for other `timing` units to end, whatever lanes are free."""
        if not o.timing:
            return False
        room = self.s.timing - self.timing_used
        kept = self.tkeep["offer"] if self.tkeep else None
        if kept is not None and kept is not o:
            room -= self._own(kept)  # kept for a wide `timing` unit that waits (DI-4)
        return self._own(o) > room

    @staticmethod
    def _own(o):
        """The lanes of a unit that work: its least, less its backstop."""
        return (o.width[0] if o.kind == "tool" else o.w) - o.backstop

    def _timing_keeping(self, now, stops):
        """`timing` lanes kept for a wide `timing` unit, as lanes are kept for a wide unit
        (owner, 2026-12-12: "A: keep for both"; review of 0.17.2, DI-4): the oldest that has
        waited `keep_after` for them alone has them as they come free, for `keep_for` at most;
        then none is kept for as long. Without it, a stream of narrower ones takes each."""
        s = self.s
        if self.tkeep:
            o = self.tkeep["offer"]
            if o.granted or o not in o.job.offers:
                self.tkeep = None
            elif now - self.tkeep["since"] >= s.keep_for:
                self.tbar_until = now + s.keep_for
                self.tkeep = None
        waiting = []
        for j in self.jobs.values():
            if j.paused:
                continue
            for o in j.offers:
                if not o.timing or o.kind == "token" or self._own(o) < 2:
                    continue
                if (
                    o is not (self.tkeep or {}).get("offer")
                    and self.timing_bars(o)
                    and not self.over_width(o)
                    and not self.in_the_way(o, stops)
                ):
                    if o.t_timing is None:
                        o.t_timing = now
                    waiting.append(o)
                else:
                    o.t_timing = None
        if not self.tkeep and now >= self.tbar_until:
            waited = [o for o in waiting if now - o.t_timing >= s.keep_after]
            if waited:
                o = min(waited, key=lambda o: (o.t_timing, o.seq))
                self.tkeep = {"offer": o, "since": now}

    def lacks(self, job, now):
        """`timing_lacks` as things stand at `now`."""
        return self.timing_lacks(job, self._stops(now))

    def timing_lacks(self, job, stops):
        """The lanes that the job's `timing` units on offer wait for and nothing else: not for the
        limit, system load or another resource. The job's own builds are to give them back, also
        where it is the job's own width that they fill."""
        n, room = 0, self.s.timing - self.timing_used
        for o in self.jobs[job].offers:
            if o.timing and self._clear(o, stops):
                own = (o.width[0] if o.kind == "tool" else o.w) - o.backstop
                if own <= room:
                    n, room = n + own + o.backstop, room - own
        return n

    @property
    def free(self):
        return self.budget - self.used

    @property
    def held(self):
        """The lanes the brake holds back: every lane free while it is on (owner, 2026-12-20:
        "Every free lane")."""
        return max(0, self.free) if self.braked else 0

    def _sensitive_running(self):
        return any(o.sensitive for j in self.jobs.values() for o in j.grants.values())

    def _overdraft_left(self):
        if self._sensitive_running() or self.loaded():
            return 0  # nothing is lent above lanes that are raised already
        return max(0, self.s.overdraft - max(0, self.used - self.budget))

    def _lent(self, o):
        """The lanes above the budget that a wide unit may start on now. None for one with a
        backstop: it claims idle lanes so that less runs beside it, from its start (owner,
        2026-12-19: "Yes, wait"; the review of 0.21.2, WC-3)."""
        return 0 if o.backstop else self._overdraft_left()

    def boosted(self, j, now):
        """Whether a job is still served first, for its first `boost` lane-seconds."""
        s = self.s
        return s.boost > 0 and self.allowance_left(j, now) > s.allowance - s.boost

    def allowance_left(self, j, now):
        running = sum(
            (now - o.t_go) * o.got
            for o in j.grants.values()
            if o.kind != "token" and o.expect is None
        )
        return self.s.allowance - j.charged - running

    # ---------------------------------------------------------------- resources

    def _turn(self, r, j):
        """Whose turn it is: the job that had it longest ago; one that never had it counts from
        its `hello`, or every new job would go before one that had it once (DS-10)."""
        return (r.last.get(j.id, j.t_hello), j.id in r.last, j.t_hello, j.id)

    def _there(self, o, r, mode):
        """Is the resource there for this request, stops aside? System load is not there while
        work of priority `timing` runs (owner, 2026-12-11)."""
        if mode == "shared":
            return not r.places and not (self._is_load(r.name) and self._timing_runs())
        return not r.shared and len(r.places) < r.count

    # `timing` work and system load shut each other out by these two predicates, and not as
    # places in the load resource: as places, a stop on the resource barred a `timing` unit,
    # and a `timing` unit with one need of its own was a unit of several (review of 0.17.2,
    # DI-1 and AR-1).

    def _is_load(self, name):
        return self.load is not None and name == self.load[0]

    def _timing_runs(self):
        return any(o.timing for j in self.jobs.values() for o in j.grants.values())

    def load_taken(self):
        """Whether anything holds system load, so that `timing` work waits: a job for its
        whole run (also one that has had nothing on offer yet) or a unit."""
        r = self.res.get(self.load[0]) if self.load else None
        return bool(r and (r.shared or r.places))

    def _stops(self, now):
        """The stops in force: (unit, resource, kind). A stop keeps its resource for its unit."""
        out = []
        # A unit its own job's width holds back waits for that job's units, and stops nobody
        # meanwhile. A job's request to hold resources for its run stops as a unit's does (DI-7).
        groups = [
            [o for o in j.offers if not self.over_width(o)]
            for j in self.jobs.values()
            if not j.paused
        ] + [[a] for a in self.admits.values()]
        for offers in groups:
            oldest = {}  # of one job's stops on a resource, only the oldest counts
            for o in offers:
                # A unit that needs several resources and has waited stops each of them; but not
                # one that has them all there and waits only for lanes or stops (DI-8b), and
                # not system load, which is held shared by all who ask (DI-1).
                several = (
                    len(o.needs) > 1
                    and o.held_up
                    and now - min(o.held_up.values()) >= self.s.stop_after
                    and not all(self._there(o, self.res[n], m) for n, m in o.needs)
                )
                for name, mode in o.needs:
                    r = self.res[name]
                    # A request for a place stops new shared grants.
                    if mode == "place" and r.shared:
                        out.append((o, name, "place"))
                    if (
                        several
                        and not self._is_load(name)
                        and not self._cannot_help_soon(o, name, now)
                        and name not in oldest
                    ):
                        oldest[name] = o
            out += [(o, name, "several") for name, o in oldest.items()]
        # The unit lanes are kept for keeps what it needs with them (DI-4).
        if self.keep and not self.keep["offer"].job.paused:
            o = self.keep["offer"]
            out += [(o, name, "keep") for name, _ in o.needs]
        return out

    def _turns(self):
        """For each resource, the best turn among the jobs that have a unit on offer for it."""
        best = {}
        for j in self.jobs.values():
            for o in j.offers:
                for name, _ in o.needs:
                    t = self._turn(self.res[name], j)
                    if name not in best or t < best[name]:
                        best[name] = t
        return best

    def _held_for(self, o, stops, best, now):
        """Whether `o` waits only for resources that units hold, and whose turn is its job's in
        each: lanes may then be kept for it, and those resources with them (owner, 2026-12-12:
        "A: keep for both"; review of 0.17.2, DI-4). Not one that waits for a job's hold for its
        whole run, for system load, for `timing` lanes or behind another's stop; and not one
        whose resource is not expected while a keeping could last, which would lapse before it
        helped (owner, 2026-12-18: "Both rules"; review of 0.21.2, DS-2)."""
        if (
            o.kind == "token"
            or o.job.paused
            or self.over_width(o)
            or self.timing_bars(o)
            or (o.timing and self.load_taken())
        ):
            return False
        names = [n for n, m in o.needs if not self._there(o, self.res[n], m)]
        if not names:
            return False
        if any(self._barred(o, n, m, stops) for n, m in o.needs):
            return False
        modes = dict(o.needs)
        for n in names:
            r = self.res[n]
            if self._is_load(n) or any(getattr(h, "life", False) for h in r.places | r.shared):
                return False
            if self._turn(r, o.job) > best.get(n, self._turn(r, o.job)):
                return False
            if self._left(r, modes[n], now) > self.s.keep_for:
                return False
        return True

    def _left(self, r, mode, now):
        """Seconds until the resource is there for a request, by its holders' expected times. A
        holder with none, or past its own, is taken to end at any moment."""
        left = sorted(
            0.0 if h.expect is None else max(0.0, h.expect - (now - h.t_go))
            for h in r.places | r.shared
        )
        if mode == "place" and not r.shared:
            # One place is enough, so only so many holders have to end.
            left = left[: max(0, len(left) - r.count + 1)]
        return left[-1] if left else 0.0

    def _cannot_help_soon(self, o, name, now):
        """Another resource `o` needs is held by something that will not end soon."""
        for other, _mode in o.needs:
            if other == name:
                continue
            r = self.res[other]
            for h in r.places | r.shared:
                if getattr(h, "life", False):
                    return True  # held for a job's whole run (owner, 2026-12-04)
                if h.expect is not None and h.expect - (now - h.t_go) > self.s.stop_soon:
                    return True
        return False

    def _timing_first(self, stops):
        """Whether work of priority `timing` is on offer that could run but for system load, or
        lanes. Then nothing more takes system load, however long it has waited (owner,
        2026-12-11: "the timing one always has priority"). Work that waits for another
        resource does not count: who holds that may be waiting for system load. Nor does work
        that its own job's width holds back."""
        load = self.load[0]
        return any(
            o.timing
            and not self.over_width(o)
            and all(
                self._there(o, self.res[n], m) and not self._barred(o, n, m, stops)
                for n, m in o.needs
                if n != load
            )
            for j in self.jobs.values()
            if not j.paused
            for o in j.offers
        )

    def _barred(self, o, name, mode, stops):
        # Timing work goes first.
        if mode == "shared" and self._is_load(name) and self._timing_first(stops):
            return True
        mine = min((s.seq for s, _, _ in stops if s is o), default=None)
        r = self.res[name]
        for s, sname, kind in stops:
            if s is o or sname != name:
                continue
            if mine is not None and mine < s.seq:
                continue  # the older stop wins
            if kind == "place":
                if mode == "shared" and o.seq > s.seq:
                    return True
            elif kind == "keep":
                # Kept for the unit lanes are kept for: whatever would keep it out.
                theirs = dict(s.needs).get(name)
                if (mode == "place" or theirs == "place") and (s.job is not o.job or o.seq > s.seq):
                    return True
            elif s.job is o.job:
                if o.seq > s.seq:
                    return True
            elif self._turn(r, o.job) > self._turn(r, s.job):
                return True  # behind the stop's job in the turn; one ahead is not held
        return False

    def rank(self, j, now):
        """A job's place in the order "least": the lowest is served first. It is the lane-seconds it
        has left, of which its running units have done some. Where a part of it is not known, it is
        what the job has used and the allowance, besides what is known: a job that has used little
        comes early, and one that goes on and on falls back. Either counts for less the longer
        the job is there, by far too little to keep a long job from waiting for as long as short
        ones keep coming (topics/long-jobs.md section 6)."""
        p, running = j.plan, [o for o in j.grants.values() if o.t_go is not None]
        if p is not None and p.sure:
            done = sum(
                min(o.usual or 0.0, now - o.t_go) * o.got for o in running if o.kind != "token"
            )
            left = max(0.0, p.known - done)
        else:
            left = self.s.allowance + j.spent + sum((now - o.t_go) * o.got for o in running)
            left += p.known if p is not None else 0.0
        return left / (1.0 + max(0.0, now - j.t_hello) / self.s.patience)

    def over_width(self, o):
        """Whether the job's own width holds `o` back now. It waits for the job's other units
        then, so with none of them running it never is: one wider than the width is refused
        at its offer (topics/width-cap.md)."""
        j = o.job
        if j.width is None:
            return False
        least = 1 if o.kind == "token" else o.width[0] if o.kind == "tool" else o.w
        return j.lanes + least > j.width

    def ready(self, o, stops):
        return not self.over_width(o) and self._clear(o, stops)

    def _clear(self, o, stops):
        """Whether `o` waits for lanes alone: free ones, or those its job's own width allows."""
        if o.job.paused:
            return False
        if o.kind == "token":
            j = o.job
            # Its build's level, and its job's: two builds of one job each have a level, and
            # a token of either counts against what the job may have.
            return (
                j.begun(o)
                and j.out(o.build) < j.level.get(o.build, self.budget - 1)
                and (j.cap is None or j.lanes < j.cap)
            )
        if self.timing_bars(o):
            return False
        return not self.in_the_way(o, stops)

    def in_the_way(self, o, stops):
        """The resources `o` cannot have now. `held_up` has those it ever was passed over for.
        For a `timing` unit, system load while it is held."""
        out = [
            n
            for n, m in o.needs
            if not self._there(o, self.res[n], m) or self._barred(o, n, m, stops)
        ]
        if o.timing and self.load_taken():
            out.append(self.load[0])
        return out

    # ---------------------------------------------------------------- shares and widths

    def share(self, stops):
        """An even share: what is left by the jobs that can use no more, among those that can.
        One whose own width is less than that can use no more than its width."""
        wanting, settled = [], self.service_lanes  # a service's lanes come off the top
        for j in self.jobs.values():
            if self._wants(j, stops):
                wanting.append(math.inf if j.width is None else j.width)
            else:
                # A sated build that asks again has one lane left for it, to show whether it
                # uses more (topics/build-wants.md).
                settled += j.lanes + any(o.kind == "token" and j.begun(o) for o in j.offers)
        share, left = self.budget, self.budget - settled
        for n, width in enumerate(sorted(wanting)):
            share = math.ceil(max(0, left) / (len(wanting) - n))
            if width >= share:
                break
            left -= width
        return share

    def _wants(self, j, stops):
        """Whether a job can use more lanes: a unit of it is ready, or a
        build of it that is not sated runs. A running build can always be offered another
        lane, unless Drover has said that it holds lanes it does not use and has not said
        since that it uses more (topics/build-wants.md; the review of 0.17.2, DI-11). A
        Drover that says neither has its builds counted as wanting, as before."""
        if j.paused:
            return False
        for o in j.offers:
            if o.kind == "token":
                if j.begun(o) and o.build not in j.sated:
                    return True
            elif self.ready(o, stops):
                return True
        return any(o.kind == "token" and o.build not in j.sated for o in j.grants.values())

    def weight(self, o, share):
        if o.kind == "token":
            return 1
        if o.kind == "tool":
            least, most = o.width
            if o.timing:
                most = min(most, self.s.timing - self.timing_used + o.backstop)
            if o.job.width is not None:
                most = min(most, o.job.width - o.job.lanes)
            # Never more than the budget leaves beside the lanes of a service it waits for:
            # wider, it could not start on an empty machine (DI-2).
            return max(least, min(most, share - o.job.lanes, self.budget - self._beside(o)))
        return o.w

    def _fits(self, o, share, free):
        """The lanes `o` would start with now, or 0."""
        w, beside = self.weight(o, share), self._beside(o)
        if w + beside <= free:
            return w
        if o.kind == "tool" and o.lapsed and o.width[0] + beside <= free:
            return free - beside
        return 0

    # ---------------------------------------------------------------- the order

    def dispatch(self, now):
        self.msgs = []
        self.fresh = {}  # (job, k) of each unit granted in this pass -> its tokens
        # A level that has risen is said before the grants: the lane one build gave back for
        # another of its job is then granted in this pass, and Drover has the level before
        # the token.
        self._tokens(now, rise=True)
        while self._step(now):
            pass
        self._tokens(now)
        return self.msgs

    def _granted(self, o, w, now):
        """`o` is granted `w` lanes and what it needs, at `now`: the account of it."""
        j = o.job
        o.undo = {"last_go": j.last_go, "turns": {}, "passed": []}
        j.offers.remove(o)
        j.grants[o.k] = o
        o.granted, o.got, o.t_go = True, w, now
        if o.kind == "token" and j.plan is not None:
            j.plan.doubt(o.build)  # its lanes come and go
        j.last_go = max(j.last_go, now)
        if o.kind != "token" and o.expect is not None:
            o.charge = o.expect * w
            j.charged += o.charge
        for name, mode in o.needs:
            r = self.res[name]
            if mode == "shared":
                r.shared.add(o)
            else:
                r.places.add(o)
            o.undo["turns"][name] = r.last.get(j.id)
            r.last[j.id] = max(r.last.get(j.id, now), now)

    def _go(self, o, w, now):
        j = o.job
        self._granted(o, w, now)
        for name, _ in o.needs:
            for a in self.admits.values():
                if (name, j.id) not in a.passed:
                    a.passed.add((name, j.id))
                    o.undo["passed"].append((a, (name, j.id)))
        if j.first_wide and j.first_wide[0] == o.k:
            j.first_wide = None
        if o.kind == "token" and o.build in j.sated:
            j.lent.add(o.build)
        if o.kind == "token" and (j.id, o.of) in self.fresh:
            self.fresh[j.id, o.of].append(o.k)  # it goes out with its unit's `go`
            return True
        with_it = []
        if o.kind != "token":
            self.fresh[j.id, o.k] = with_it
        self.msgs.append(("go", j.id, o.k, w, with_it))
        return True

    def _step(self, now):
        """Grant one thing, by the order. False when nothing can be granted."""
        s = self.s
        stops = self._stops(now)
        self._timing_keeping(now, stops)
        share = self.share(stops)
        free = self.free
        best = self._turns()

        def is_wide(o):
            # No lanes are kept for a unit that could not start with every lane free: one above
            # a budget that was lowered under its job waits for the budget, and holds up nobody.
            return 1 < self.weight(o, share) + self._beside(o) <= self.budget + (
                0 if o.backstop else s.overdraft
            ) and not self._fits(o, share, free)

        # Note what is passed over for a resource, and each job's first ready unit; or its
        # first wide one that waits for resources whose turn is its job's (DI-4).
        for j in self.jobs.values():
            first = None
            for o in j.offers:
                if o.kind == "token":
                    continue
                for name, mode in o.needs:
                    r = self.res[name]
                    if not self._there(o, r, mode) or self._barred(o, name, mode, stops):
                        o.held_up.setdefault(name, now)
                if first is None and (
                    self.ready(o, stops) or (self._held_for(o, stops, best, now) and is_wide(o))
                ):
                    first = o
            wide = first is not None and is_wide(first)
            if not wide:
                j.first_wide = None
            elif not j.first_wide or j.first_wide[0] != first.k:
                j.first_wide = (first.k, now)

        # Lanes kept for a wide unit: when the keeping ends, and when it begins.
        if self.keep:
            o = self.keep["offer"]
            if (
                o.granted
                or o not in o.job.offers
                or not (self.ready(o, stops) or self._held_for(o, stops, best, now))
            ):
                self.keep = None
            elif now - self.keep["since"] >= s.keep_for:
                # The machine's bar, not the unit's; as long as the keeping, and no longer than
                # it was meant to be, whatever the clock did meanwhile (DI-9).
                self.bar_until = now + min(now - self.keep["since"], s.keep_for)
                o.lapsed = True
                o.job.first_wide = None
                self.keep = None
        if not self.keep and now >= self.bar_until:
            # A tool whose keeping lapsed starts with what is free while the bar lasts, and
            # may have lanes kept again after it (DI-3).
            for j in self.jobs.values():
                for o in j.offers:
                    o.lapsed = False
            waited = [
                (j.first_wide[1], j)
                for j in self.jobs.values()
                if j.first_wide and now - j.first_wide[1] >= s.keep_after
            ]
            if waited:
                since, j = min(waited, key=lambda x: (x[0], x[1].t_hello))
                o = next(o for o in j.offers if o.k == j.first_wide[0])
                self.keep = {"offer": o, "since": now, "lent": set()}

        if self.braked:
            # The waits above are still noted, and a keeping still lapses on time; nothing is
            # granted, not on a kept lane, a lent one or the overdraft.
            return False

        lend_only = False
        kept = 0  # of the lanes free, those kept for the wide unit
        if self.keep:
            # 1. A lane kept for a wide unit goes to that unit.
            o = self.keep["offer"]
            w = self.weight(o, share)
            # A service's lanes are never taken from the overdraft: one that waits for its
            # lanes does not put the machine above the budget.
            need = max(1, w - self._lent(o)) + self._beside(o)
            if free >= need:
                if self.ready(o, stops):
                    self.keep = None
                    return self._go(o, w, now)
                # Its lanes are there, and the resources it keeps not yet: the rest goes on
                # (owner, 2026-12-18: "Both rules"; review of 0.21.2, DS-2).
                kept, free = need, free - need
            elif free + len(self.keep["lent"]) >= need:
                return False  # enough is kept: wait for what was lent
            else:
                kept, lend_only = free, True  # short units are let through meanwhile

        if free <= 0:
            return self._overdraw(now, stops) if not self.keep else False

        def may(o):
            if o.kind == "token" and lend_only:
                return 0
            if lend_only and not (o.kind == "unit" and o.w == 1 and o.short(s.lend_expect)):
                return 0
            return self._fits(o, share, free) if self.ready(o, stops) else 0

        def grant(o):
            w = may(o)
            if lend_only:
                self.keep["lent"].add(o)
            return self._go(o, w, now)

        # 2. A resource that has come free goes to a unit that was held up for it: a place, or
        # a shared hold, so that a shared request waits for one holder at most and not for a
        # chain of another job's places (design-server 5; DI-6).
        firsts = {}  # resource -> the unit whose turn it is there
        for r in self.res.values():
            modes = [
                m
                for m, ok in (
                    ("place", not r.shared and len(r.places) < r.count),
                    ("shared", not r.places and not r.shared),
                )
                if ok
            ]
            if not modes:
                continue
            held = [
                o
                for j in self.jobs.values()
                for o in j.offers
                if any((r.name, m) in o.needs for m in modes)
                and o.held_up.get(r.name, now) < now
                and may(o)
            ]
            if held:
                firsts[r.name] = min(held, key=lambda o: (self._turn(r, o.job), -o.chain, o.seq))
        if firsts:
            # Not one that would take with it what is another job's turn, if there is another;
            # where each would, the oldest (DS-10).
            clean = [
                o for o in firsts.values() if all(firsts.get(n, o).job is o.job for n, _ in o.needs)
            ]
            return grant(clean[0] if clean else min(firsts.values(), key=lambda o: o.seq))

        able = {}  # job -> its first startable unit, in its own order
        for j in self.jobs.values():
            for o in j.offers:
                if may(o):
                    able[j] = o
                    break
        if not able:
            return False
        keeper = self.keep["offer"].job if self.keep else None

        def lanes(j):
            return j.lanes + (kept if j is keeper else 0)  # lanes kept count as its job's

        # 3 and 4, by the other order: the job with the least left to do.
        if s.order == "least":
            return grant(able[min(able, key=lambda j: (self.rank(j, now), j.t_hello))])
        # 3. Small first, if there is a boost: within it, and only up to an even share.
        small = [j for j in able if self.boosted(j, now) and lanes(j) < share]
        if small:
            return grant(able[min(small, key=lambda j: (lanes(j), j.t_hello))])
        # 4. Fair share: the fewest lanes in use, then the longest wait, since its last go or, for
        # one that had none, since it came: one that never had a lane went before all others, and
        # jobs of one unit that kept coming shut a long one out. 5. Its own order.
        return grant(
            able[min(able, key=lambda j: (lanes(j), max(j.last_go, j.t_hello), j.t_hello))]
        )

    def _overdraw(self, now, stops):
        """No lane is free. A new small job that has waited is given one over the budget."""
        if self._overdraft_left() < 1 or self.used > self.budget:
            return False
        for j in sorted(self.jobs.values(), key=lambda j: j.t_hello):
            if j.paused or j.lanes or self.allowance_left(j, now) <= 0:
                continue
            first = next((o for o in j.offers if o.kind == "unit" and self.ready(o, stops)), None)
            if (
                first
                and first.w == 1
                and not self._beside(first)
                and now - first.t_offer >= self.s.overdraft_after
            ):
                return self._go(first, 1, now)
        return False

    # ---------------------------------------------------------------- a ninja build's tokens

    def _tell(self, j, b, level, spare, rise):
        """Say a build's level when it has changed. With `rise`, only a level that is higher
        than the one last said, and nothing new about `spare`."""
        told = j.told.get(b)
        if rise:
            if told is None or level <= told[0]:
                return
            spare = told[1]
        if told != (level, spare):
            if spare and not (told or (0, False))[1]:
                # Going on, it also cancels the token offers not yet granted.
                j.offers = [o for o in j.offers if not (o.kind == "token" and o.build == b)]
            j.told[b] = (level, spare)
            j.level[b] = level
            self.msgs.append(("level", j.id, b, level, spare))

    @staticmethod
    def _cut(out, most):
        """Levels for a job's builds that together have more tokens out than the job may
        have: lanes are taken from the largest, one at a time, so what is left is as even
        as it can be. `out`: build -> its tokens out."""
        levels = dict(out)
        for _ in range(sum(levels.values()) - most):
            b = max(levels, key=lambda b: (levels[b], str(b)))
            levels[b] -= 1
        return levels

    def _tokens(self, now, rise=False):
        """Tell each build how many tokens it may keep out, and whether it is to give back the
        ones ninja is not using because a unit waits for a lane. After the grants of a pass;
        and before them (`rise`) for the levels that have risen, and those only."""
        stops = self._stops(now)
        share = self.share(stops)
        free = self.free
        missing = 0
        if self.keep:
            o = self.keep["offer"]
            need, beside = self.weight(o, share) - self._lent(o), self._beside(o)
            if beside:
                need = max(1, need) + beside
            missing = max(0, need - free - len(self.keep["lent"]))
        lacking = any(
            self.ready(o, stops) and not self._fits(o, share, free)
            for j in self.jobs.values()
            for o in j.offers
            if o.kind != "token"
        )
        for j in self.jobs.values():
            builds = {o.build for o in j.offers if o.kind == "token" and j.begun(o)} | {
                o.build for o in j.grants.values() if o.kind == "token"
            }
            if not builds:
                j.cap = None  # a build that starts later starts as a first one does
                continue
            builds = sorted(builds, key=str)
            # What the job's builds may have out between them: its share less what its units
            # hold; less when the machine is above its budget, or lanes are missing for a
            # wide unit; and never more than its own width leaves. Counted for the job and not
            # for each build: a level that took the other builds' tokens off the share cut each
            # build by what the whole job was over (found on 2026-12-06, mended on 2026-12-08).
            out = {b: j.out(b) for b in builds}
            total = sum(out.values())
            units = j.lanes - total
            # A job that wants no more, whose builds are sated, keeps what they use and not
            # its share: what lies unused comes back, and nothing that is used is taken. A
            # sated build that asks again may have one lane more, from what is free: if it
            # uses it, Drover says so and it wants again. That lane, once granted, is kept
            # until Drover's next word (`lent`): cut in the pass that granted it, a build said
            # sated with none in use ran one edge at a time to its end (found on 2026-12-17;
            # the owner, "A: Warden keeps the lane").
            sated = (
                None
                if self._wants(j, stops)
                else {
                    b: min(out[b], j.sated.get(b, out[b]) + (b in j.lent))
                    + any(o.kind == "token" and o.build == b and j.begun(o) for o in j.offers)
                    for b in builds
                }
            )
            if j.paused:
                most = 0
            else:
                most = share - units if sated is None else sum(sated.values())
                if self.used > self.budget:
                    most = min(most, total - (self.used - self.budget))
                if missing and self.keep["offer"].job is not j:
                    most = min(most, total - missing)
                if j.width is not None:
                    most = min(most, j.width - units)
                most = max(0, most)
            if not rise or j.cap is None or units + most > j.cap:
                j.cap = units + most
            if sated is not None and not j.paused:
                levels = self._cut(sated, most)
            elif most >= total:
                # Room is left, and any of them may take it.
                levels = {b: most - (total - out[b]) for b in builds}
            else:
                levels = self._cut(out, most)
            # A unit that waits for the job's own width wants lanes of this job's builds alone.
            spare = lacking or any(
                o.kind != "token" and self.over_width(o) and self._clear(o, stops) for o in j.offers
            )
            for b in builds:
                # `spare`: lanes are wanted, so the build is to give back what ninja passes over.
                # It is a state, said when it changes, and not an order repeated at every pass.
                self._tell(j, b, min(self.budget - 1, levels[b]), spare, rise)
