"""A run alone by Warden's own rules: `warden.dispatch`, which decides and does nothing else, runs
in this process, with this job as its only one (the review of 0.17.2, AR-8; the owner, 2026-12-31,
"The whole one"; topics/alone-dispatch.md). No Warden is started or looked for.

`Rules` stands where the pipe to Warden does: it takes the messages of `Offers`, and gives back
what is granted. `Inside` is the runner's way: what `Alone` does before and after the run, and the
offers and grants of a run under Warden in between.
"""

import os

from . import alone, jobfile
from .alone import Alone
from .offers import Offers

LOAD = jobfile.LOAD
JOB = "job"  # the one job the rules know


class Elsewhere:
    """What stands in a resource's place while another run holds its lock. The rules take it for a
    job's hold for its whole run: they look at these three, as at `dispatch.Hold`."""

    expect = None
    life = True
    t_go = 0.0

    def __init__(self, job):
        self.job = job


class Rules:
    """The rules, with the messages a job sends to Warden and those it gets."""

    def __init__(self, now, width, resources, label, services=(), wide=lambda unit, text: None):
        """`now()` is the run's clock. `resources`: {name: (count, scope)}. `label(name)` is a
        resource's name for its lock, where it is another run's too. `services`: [(name, the
        lanes its own work takes, "wait" or "start")]. `wide(unit, text)` is told of a unit that
        runs by itself for want of lanes, at each offer of it."""
        from warden.dispatch import Settings, Warden

        self.now, self.width, self.label, self.wide = now, width, label, wide
        # No lane above the width: it is what the run was told to keep to.
        self.rules = Warden(Settings(budget=width, overdraft=0, timing=alone.TIMING))
        self.shared = {n for n, (_, scope) in resources.items() if scope != "job"}
        for name, (count, _) in resources.items():
            self.rules.declare(name, count)
        for name, lanes, busy in services:
            self.rules.service(name, lanes, busy)
        # The lanes that have to be free beside a unit, for each service it waits for.
        self.beside = {name: lanes for name, lanes, busy in services if busy == "wait"}
        self.rules.hello(JOB, now())
        self.job = self.rules.jobs[JOB]
        self.least = {}  # the number of an offer -> the lanes its unit has at least
        self.locks = {}  # resource name -> its Lock, made once
        self.taken = None  # a resource another run held at the last look

    # ------------------------------------------------------------------ what the job says

    def send(self, m):
        t = m["t"]
        if t == "offer":
            for u in m["units"]:
                self._offer(u)
        elif t == "withdraw":
            for k in m["k"]:
                self.rules.withdraw(JOB, k)
                self.least.pop(k, None)
        elif t in ("done", "void"):
            self._over(m)
        elif t == "sated":
            self.rules.sated(JOB, m["token"], m["uses"])

    def _offer(self, u):
        now, k = self.now(), u["k"]
        if "token" in u:
            self.rules.offer(
                JOB, now, k, kind="token", build=u["token"], of=u.get("with"), chain=u["chain"]
            )
            return
        spec = {
            # System load is Warden's to give: a run alone makes none, and waits for none.
            "needs": [(n, mode) for n, mode in u.get("needs") or () if n != LOAD],
            "expect": u.get("expect"),
            "sensitive": bool(u.get("sensitive")),
            "timing": u.get("priority") == "timing",
            "chain": u["chain"],
            "uses": u.get("uses") or (),
        }
        width = u.get("width") or [u["w"], u["w"]]
        self.least[k] = width[0]
        # A unit that wants more than the whole width runs by itself: it asks for all of it, but
        # for the lanes of the services it uses.
        room = self.width - sum(self.beside.get(n, 0) for n in set(spec["uses"]))
        if width[0] > room:
            beside = " beside its services" if room < self.width else ""
            text = "wants %d lanes and the run has %d%s: it runs by itself"
            self.wide(u["unit"], text % (width[0], room, beside))
        least, most = (min(n, room) for n in width)
        spec.update({"kind": "tool", "width": (least, most)} if "width" in u else {"w": least})
        idle = min(u.get("backstop") or 0, least - 1)
        if spec["timing"]:  # and one that wants more `timing` lanes than there are, beside no other
            if width[0] <= room and least - idle > alone.TIMING:
                text = "wants %d lanes for `timing` and there are %d: no other such unit runs then"
                self.wide(u["unit"], text % (least - idle, alone.TIMING))
            idle = max(idle, least - alone.TIMING)
        spec["backstop"] = idle
        self.rules.offer(JOB, now, k, **spec)
        self.rules.begins(JOB, u["unit"])

    def _over(self, m):
        k = m["k"]
        o = self.job.grants.get(k)
        if o is None:
            return
        if m["t"] == "done":
            self.rules.done(JOB, k, self.now(), m.get("wall"))
        else:
            self.rules.void(JOB, k, self.now(), m.get("ran"))
        for name, _ in o.needs:
            if name in self.shared:
                self.locks[name].give()

    # ------------------------------------------------------------------ what it is granted

    def grants(self):
        """What the rules grant now, as Warden's messages."""
        looked, away = self._look()
        try:
            out = []
            for m in self.rules.dispatch(self.now()):
                if m[0] == "go":
                    _, _, k, w, tokens = m
                    o = self.job.grants[k]
                    for name, _ in o.needs:
                        if name in self.shared:
                            self.locks[name].take()  # had by `_look`: it counts up
                    if o.kind != "token":
                        w = max(w, self.least.pop(k))
                    out.append({"t": "go", "k": k, "w": w, "tokens": tokens})
                elif m[0] == "level":
                    out.append({"t": "level", "token": m[2], "most": m[3], "spare": m[4]})
            return out
        finally:
            for lock in looked:
                lock.give()
            for name, stand_in in away:
                self.rules.res[name].places.difference_update(stand_in)

    def _look(self):
        """Take the locks of the resources that a unit on offer needs and no unit of this run
        holds, for as long as the pass takes; those that another run has are not there. Returns
        the locks taken, and [(name, what stands for the other run)]."""
        self.taken, looked, away = None, [], []
        for name in {n for o in self.job.offers for n, _ in o.needs if n in self.shared}:
            if name not in self.locks:
                self.locks[name] = alone.Lock(self.label(name))
            if self.locks[name].take():
                looked.append(self.locks[name])
                continue
            self.taken = name
            r = self.rules.res[name]
            stand_in = {Elsewhere(self.job) for _ in range(r.count)}
            r.places |= stand_in
            away.append((name, stand_in))
        return looked, away

    def lacks(self):
        """The lanes that `timing` units wait for alone, which the job's builds are asked for."""
        return self.rules.lacks(JOB, self.now())

    def close(self):
        """The run is over: what a unit held to the end is free."""
        for o in list(self.job.grants.values()):
            self._over({"t": "void", "k": o.k})


class Inside(Offers, Alone):
    """The state and the steps of a run alone by Warden's rules."""

    lent = Alone.lent  # no lane above the width
    refuses = False  # one wider than it runs by itself

    def __init__(self, run):
        Offers.__init__(self, run)
        Alone.__init__(self, run)
        self.sated_ok = True
        self.wide = set()  # the namespaces of which a too wide unit was said

    def begin(self):
        refusal = Alone.begin(self)
        if refusal:
            return refusal
        r = self.run
        for it in r.job.needs:
            name = it if isinstance(it, str) else it.get("name")
            if name is not None and name != LOAD:
                self.job_held.add(name)  # held by the job: its units pass
        resources = {n: (v.get("count", 1), v["scope"]) for n, v in r.job.resources.items()}
        services = [(s.name, s.lanes, s.busy) for s in r.job.services]
        self.link = Rules(r.time.now, r.width, resources, self._label, services, self._wide)
        return None

    def _wide(self, unit, text):
        """Say of a unit that it is too wide for the run (the owner, 2026-12-31, "Run it, and say
        so"): it is slower on fewer lanes than it was written for, and may reach its limit. Of a
        process's units, the first alone, since hundreds may be as wide."""
        space = unit.split("/", 1)[0]
        if space not in self.wide:
            self.wide.add(space)
            more = "; no more is said of others of this process" if "/" in unit else ""
            self.run.warnings.append("%s %s%s" % (unit, text, more))

    def service_lanes(self):
        """A service's lanes count while a unit that uses it runs, as under Warden (the owner,
        2026-12-31: "Yes, as Warden does"). One that is waited for has to leave a lane."""
        lanes = {s.name: s.lanes for s in self.run.job.services if s.busy == "wait"}
        for p in self.run.procs:
            names = [n for n in set(p.spec.uses) if lanes.get(n)]
            taken = sum(lanes[n] for n in names)
            if p.selected and taken and taken >= self.run.width:
                return self.no_lane(taken, names)
        return None

    def _label(self, name):
        r = self.run
        return "res:%s:%s" % (r.job.project if r.scope(name) == "project" else "", name)

    def dispatch(self):
        """Offer what could start, say what is done, and start what is granted; again while
        something is: what started may have filled the last place of a copy, so that a further one
        is to be started, and a build may have given lanes back."""
        r = self.run
        while True:
            try:
                self.offer()
            finally:
                self.say_done()
            said = self.link.grants()
            for m in said:
                if m["t"] == "level":
                    r.builds.on_level(m, r.time.now())
                else:
                    self.on_grant(m)
            if not said:
                break
        self.taken = self.link.taken
        self.lacks = self.link.lacks()

    def over(self, u, how, result=None, keep=None):
        self.grant_over(u, how, result, keep)

    def wind_up(self):
        self.say_done()

    def end(self, step, stop_within):
        self.say_done()  # of what has ended since
        if self.link is not None:
            self.link.close()
        Alone.end(self, step, stop_within)


def way(run):
    """How a run with no Warden decides its starts: see `RULES`."""
    return Inside(run) if RULES == "warden" else Alone(run)


# "warden": Warden's rules, here; "own": `Alone.dispatch`, as up to release 0.34.3, by the variable
# DROVER_ALONE_RULES. The older way is kept until this one has been used on real jobs,
# to go back to and to compare with.
RULES = os.environ.get("DROVER_ALONE_RULES") or "warden"
