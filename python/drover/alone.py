"""A run alone: how a job with no Warden is allowed to start its units (`--alone`).

With no Warden the runner decides each start itself: it keeps the units running within the width
it was given, takes the resources the units need as counts of its own and, for those of project
and machine scope, as named mutexes of Windows or lock files of the user's elsewhere (`Lock`);
holds the header's `needs` for the whole run; holds `timing` work to the lanes Warden would give
it; makes a ninja build's process once its first tokens are put; and starts the job's services
itself, their lanes off the width.

`Alone` holds that state and those steps. It reaches the runner through `run`: the graph of
processes and units, the lanes, and the ways a unit is started (the review of 0.17.2, section
5, stage 6).
"""

import hashlib
import os
import queue

import lanebase

from . import jobfile
from .drive import _kill
from .services import Local

LOAD = jobfile.LOAD  # system load: Warden's own, nothing in a run alone
TIMING = lanebase.TIMING  # alone: the lanes units of priority `timing` may have


class Lock:
    """A resource shared with other jobs: a named mutex, so that it is free when its holder dies.
    Off Windows a lock file of the user's (`lanebase.posix.FileLock`; the owner, 2026-12-26)."""

    def __new__(cls, label):
        if os.name != "nt":
            from lanebase.posix import FileLock

            return FileLock(_lock_name(label))
        return super().__new__(cls)

    def __init__(self, label):
        import ctypes

        self._k = ctypes.WinDLL("kernel32", use_last_error=True)
        self._k.CreateMutexW.restype = ctypes.c_void_p
        self._k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self._k.ReleaseMutex.argtypes = [ctypes.c_void_p]
        self._h = self._k.CreateMutexW(None, False, _lock_name(label))
        self.held = 0

    def take(self):
        if self.held:
            self.held += 1
            return True
        if self._h and self._k.WaitForSingleObject(self._h, 0) in (0, 0x80):  # got it, or abandoned
            self.held = 1
            return True
        return False

    def give(self):
        self.held -= 1
        if not self.held and self._h:
            self._k.ReleaseMutex(self._h)


def _lock_name(label):
    """The name of a resource's mutex or lock file: one for each label, whatever its case."""
    return "drover-" + hashlib.sha1(label.lower().encode("utf-8")).hexdigest()[:24]


class Alone:
    """The state and the steps of a run with no Warden."""

    def __init__(self, run):
        self.run = run
        self.holders = {}  # resource name -> {"places": n, "shared": n}
        self.locks = {}  # resource name -> Lock, for project and machine scope
        self.job_locks = []
        self.taken = None  # a resource another job held, at the last look
        self.unborn = []  # the builds whose process waits for this pass's tokens
        self.services = []  # the job's services, started here

    # ------------------------------------------------------------------ resources

    def can_take(self, reqs, closed=()):
        job = self.run.job
        for name, mode in reqs:
            h = self.holders.setdefault(name, {"places": 0, "shared": 0})
            count = job.resources.get(name, {}).get("count", 1)
            if mode == "shared":
                if h["places"] or name in closed:
                    return False
            elif h["shared"] or h["places"] >= count:
                return False
        return True

    def take(self, reqs):
        """Take every resource of `reqs`, or none. False if another job holds one."""
        r = self.run
        got = []
        for name, _mode in reqs:
            if r.scope(name) != "job" and name != LOAD:  # (alone, system load is nothing)
                if name not in self.locks:  # one made at every take left a handle open each time
                    project = r.job.project if r.scope(name) == "project" else ""
                    self.locks[name] = Lock("res:%s:%s" % (project, name))
                if not self.locks[name].take():
                    for n in got:
                        self.locks[n].give()
                    self.taken = name
                    return False
                got.append(name)
        for name, mode in reqs:
            self.holders[name]["shared" if mode == "shared" else "places"] += 1
        return True

    def give(self, reqs):
        for name, mode in reqs:
            self.holders[name]["shared" if mode == "shared" else "places"] -= 1
            if name in self.locks:
                self.locks[name].give()

    def take_job_needs(self):
        """The header's `needs`: held for the whole run. Returns a refusal, or None."""
        r = self.run
        for it in r.job.needs:
            if isinstance(it, dict) and "tree" in it:
                path = os.path.realpath(os.path.join(r.job.root, it["tree"]))
                label, shown = "tree:" + os.path.normcase(path), path
                shared = it.get("mode") == "shared"
            else:
                name = it if isinstance(it, str) else it.get("name")
                if r.scope(name) == "job":
                    continue  # the job's own resource, held by the job: its units pass
                if name == LOAD:
                    r.say(
                        "%s is Warden's to give: a run with no Warden makes no load, and "
                        "has the width it was given" % LOAD
                    )
                    continue
                label = "res:%s:%s" % (r.job.project if r.scope(name) == "project" else "", name)
                shown = name
                shared = isinstance(it, dict) and it.get("mode") == "shared"
            if shared:
                # A run alone holds a resource as a mutex of Windows, which has no shared mode.
                r.say("%s is asked for shared; a run with no Warden holds it exclusively" % shown)
            lock = Lock(label)
            wait = not (isinstance(it, dict) and it.get("wait") is False)
            told = False
            while not lock.take():
                if not wait:
                    return "%s is held by another job" % shown
                if not told:
                    r.say("waiting: %s is held by another job" % shown)
                    told = True
                over = r.wait_over("%s, held by another job" % shown)
                if over:
                    return over
                try:  # only a `stop` line can be there yet
                    r.time.get(r.q, 0.5)
                    return r.stopped_before()
                except queue.Empty:
                    pass
            self.job_locks.append(lock)
        return None

    # ------------------------------------------------------------------ the runner's interface
    # The same as `Session`'s: `Runner.way` is one or the other. `begin`, `dispatch` and
    # `waits_for` are below with what they use.

    warden = False  # the run has its own lanes, and is its builds' jobserver
    under_warden = False  # there is none
    bears_late = True  # a build's process starts at the pass's end (`bear`)
    temp_warden = False  # the job's folder is the run's own to remove

    def over(self, u, how, result=None, keep=None):
        """A unit's lanes and resources are free; with `keep`, a list, once what is put in it
        is called (a copy that leaves holds them until it is over)."""
        reqs = list(u.reqs)
        if keep is None:
            self.give(reqs)
        else:
            keep.append(lambda: self.give(reqs))

    def build_started(self, u, later, first, tokens):
        if later:
            self.unborn.append(u)

    def next_ping(self):
        return float("inf")  # no one to ping

    def say_stuck(self):
        pass  # no one to tell: a run alone waits for no grant

    def pulse(self):
        return None  # no one to be silent

    def wind_up(self):
        pass  # no one to tell of the job's end

    def end(self, step, stop_within):
        """The last step of the job: its locks given back and its services ended, each
        service in a step of its own."""
        r = self.run
        if not r.lock_files:
            self.give_job_locks()
        self.end_services(r.dog, step + stop_within)
        if r.lock_files:
            # They cover the services too, and go before the tree, which another job takes at once.
            r.give_lock_files()
            self.give_job_locks()

    def refused(self):
        self.end_services()

    def stopping(self, now):
        """The job stops on request: there is no Warden to tell."""

    # ------------------------------------------------------------------ the run's beginning and end

    def begin(self):
        """Before the run: the header's `needs`, the ports, the services' lanes off the width,
        and the services started. Returns a refusal, or None."""
        r = self.run
        refusal = self.take_job_needs() or r.take_lock_files()
        if not refusal:
            refusal = r.own_ports()  # alone, as a run alone takes its resources
        if not refusal:
            refusal = self.service_lanes()
        if not refusal:
            # With no Warden the job's services are started here, inside this run's own job
            # object, and end with the run: alone, nobody else shares them.
            for decl in r.job.services:
                service = Local(decl, r.logdir)
                self.services.append(service)
                refusal = service.start()
                if refusal:
                    break
                r.say("drover: service %s is ready" % decl.name)
        return refusal

    def service_lanes(self):
        """The lanes of the services that a selected process uses come off the run's width, for the
        whole run. Returns a refusal, or None."""
        r = self.run
        used = {n for p in r.procs if p.selected for n in p.spec.uses}
        lanes = sum(s.lanes for s in r.job.services if s.name in used)
        if not lanes:
            return None
        if r.width - lanes < 1:
            return self.no_lane(lanes, used)
        r.width -= lanes
        r.say(
            "drover: %d lane(s) are the job's services' (%s); %d are left for its "
            "units" % (lanes, ", ".join(sorted(used)), r.width)
        )
        return None

    def no_lane(self, lanes, names):
        return (
            "a width of %d leaves no lane for a unit beside the %d lane(s) of the "
            "job's services (%s): give a larger --width"
            % (self.run.width, lanes, ", ".join(sorted(names)))
        )

    def end_services(self, dog=None, secs=None):
        """End the services started here; with `dog`, each in a step of `secs` seconds."""
        for service in self.services:
            if dog is not None:
                dog.watch("ending service %s" % service.decl.name, secs)
            service.end(_kill)

    def give_job_locks(self):
        for lock in self.job_locks:
            lock.give()

    # ------------------------------------------------------------------ dispatch

    def lent(self, u):
        """The lanes above the width that `u` may start on: a run alone has none."""
        return 0

    def would_start(self, u, fits, planned):
        """Lanes aside, could `u` start beside the units already counted in `planned`?"""
        room = None
        if fits is not None:
            room = [c for c in fits if len(c.flying) + planned.get(id(c), 0) < c.slots]
            if not room:
                return False
        places = [name for name, mode in u.reqs if mode == "place"]
        for name in places:
            count = self.run.job.resources.get(name, {}).get("count", 1)
            if self.holders[name]["places"] + planned.get(name, 0) >= count:
                return False
        for key in places + ([id(room[0])] if room else []):
            planned[key] = planned.get(key, 0) + 1
        return True

    def dispatch(self):
        r = self.run
        self.taken = None
        # A unit that waits for a place in a resource stops new shared grants of it, so that a
        # stream of shared holders cannot keep it out for ever.
        closed = set()
        # What the pass works out once for all its units, and the processes for whose units no
        # copy has a free place nor can be started: their further units are not looked at (RU12).
        places, full, spent = {}, set(), set()
        waiting = [u for u in r.candidates()]
        for u in waiting:
            closed.update(
                name
                for name, mode in u.reqs
                if mode == "place" and self.holders.get(name, {}).get("shared")
            )
        short = 0  # lanes wanted by units that wait for nothing but lanes
        planned = {}  # the places those units would take, in copies and resources
        for u in waiting:
            p = u.owner
            if self.timing_bars(u) or r.no_room(u):
                continue
            if p.plain:
                width = p.spec.width
                ninja = p.spec.tool == "ninja"
                if ninja:
                    u.w = 1  # the slot ninja always has; the rest are tokens
                least = width[0] + u.backstop if width else u.w
                if not self.can_take(u.reqs, closed):
                    continue
                if not r.has_lanes(least):
                    if self.would_start(u, None, planned):
                        short += least
                    continue
                if not self.take(u.reqs):
                    continue
                if width and p.spec.follows:
                    u.w = width[0]  # the lanes it always has; the rest are tokens
                elif width:
                    u.w = u.backstop + max(width[0], min(width[1], r.width - r.used - u.backstop))
                    if u.timing:
                        u.w = u.backstop + max(width[0], min(u.w - u.backstop, TIMING))
                r.start_plain(u)
                continue
            if (id(p), u.exclusive) in spent or (id(p), u.exclusive, u.w) in spent:
                continue
            fits = r.fits(u, places)
            if not fits:
                if u.w <= r.width - r.used or not r.used:
                    r.more_copies(u, full)
                    if r.no_place(u, places, full):
                        spent.add((id(p), u.exclusive))  # no copy has a free slot, nor can start
                else:
                    # Too few lanes to start a copy for a unit as wide: the lanes only grow
                    # fewer in a pass, so no later one starts a copy either (RU12).
                    spent.add((id(p), u.exclusive, u.w))
                continue
            if not self.can_take(u.reqs, closed):
                continue
            if not r.has_lanes(u.w):
                if self.would_start(u, fits, planned):
                    short += u.w
                # The lanes are short for units as wide: once the units counted in `planned`
                # fill every free slot, none of them adds to `short`, nor starts (RU12).
                left = {
                    id(c): c.slots - len(c.flying) - planned.get(id(c), 0)
                    for c in r.places(p.space, places)
                }
                if r.no_place(u, places, full, left):
                    spent.add((id(p), u.exclusive, u.w))
                continue
            if not self.take(u.reqs):
                continue
            r.start_on(u, min(fits, key=lambda c: len(c.flying)))
        r.builds.share(self.run.time.now(), short)
        self.bear()

    def bear(self):
        """Make the process of each ninja build that this pass started, now that `share` has
        put its first tokens. Ninja looks at the semaphore as it starts and then not until an
        edge ends, so a token put after its start lies unseen for an edge's length
        (topics/ninja-build-flake.md)."""
        r = self.run
        unborn, self.unborn = self.unborn, []
        for u in unborn:
            js = u.js
            copy, problem = r.start_copy(u.owner, None, js)
            if problem:
                r.builds.remove(js)
                u.js = None
                r.flight.pop(u.key, None)
                r.not_started(u, js, problem)
                continue
            u.t0 = self.run.time.now()
            js.born(r, copy, u.t0)
            r.cpu.begin(u, copy)

    def timing_bars(self, u):
        """Whether `u`, of priority `timing`, has to wait for another such unit. The limit is
        Warden's, kept within the run."""
        if not u.timing:
            return False
        used = sum(v.w - v.backstop for v in self.run.flight.values() if v.timing)
        width = u.owner.spec.width if u.owner.plain else None
        return bool(used) and used + (width[0] if width else u.w - u.backstop) > TIMING

    def waits_for(self):
        """What the job waits for, if a resource another job holds."""
        if self.taken:
            return "%s, held by another job" % self.taken
        return None
