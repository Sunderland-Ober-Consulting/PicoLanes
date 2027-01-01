"""The bookkeeping of a job's CPU time (the review of 0.29.0, the factoring plan's step 4; the
owner, 2026-12-28: "All the bookkeeping").

What a unit's try has used and what the job has, whether a limit on either is enforced and what
is said where it is not, and when it has to be looked at again. The runner asks, and does what
follows: it ends units and copies, and holds a `done` back until its reading has come.

The time is read by a copy's `meter`: its job object on Windows, /proc on Linux (`cpu.tree_meter`),
its cgroup inside WSL, by a shell that answers later (`wslcpu.GroupMeter`). The meter is the
copy's, which also ends its tree and sets its priority by it. A process that runs several units
at once reports each one's time itself (`Unit.said`).

A job object has the peaks of its tree's memory too, which go into a plain process's record here,
as its try ends (`_peaks`).

All of it is the runner's loop's: no other thread calls it."""

import sys

import lanebase

from . import supported

LEAST = 0.05  # seconds at least between two looks at a limit
# A try that used so many times the lanes it held, and so many CPU seconds, is warned of
# (`beyond`): the session's figures. Windows counts by ticks, and a start is often a burst.
TIMES, MUCH = 1.5, 5.0


class CpuTime:
    """The CPU time of one job: `procs` are its processes, `now` the runner's clock, and
    `warn(text)` takes a warning of the job's."""

    def __init__(self, job, procs, now, warn):
        self.job, self.procs, self.now, self.warn = job, procs, now, warn
        self.all = None  # CPU seconds of every copy, read when the run is over (`close`)
        self.blind = False  # nothing outside WSL is measured here, and that was said (`note_job`)
        # By process, the units with a try far beyond its lanes: their keys, and the worst such
        # try as (CPU seconds beyond, key, CPU seconds, wall, lanes on the average).
        self.wide = {}

    @property
    def limit(self):
        """The job's own limit, or None."""
        return self.job.limits.get("cpu")

    # ------------------------------------------------------------------ a unit's try

    def begin(self, u, copy):
        """A try of a plain process's unit: all that its copy uses is its own. `copy` is None for
        a build whose process starts later, and it begins again with it."""
        u.meter, u.base, u.said = copy.meter if copy else None, 0.0, None
        if copy and u.spec.cpu is not None:
            self.kept(u)

    def name(self, u, copy):
        """A try of a listed unit. One unit at a time: its CPU time is what the copy's tree uses
        from here to its `done`. Several at once: it is what the process reports."""
        u.meter, u.base, u.said = None, 0.0, None
        if copy.proc.spec.host != "wsl":  # there it is read once the unit's folder is made
            self.count_from(u, copy, copy.meter.seconds() if copy.meter is not None else None)

    def count_from(self, u, copy, base):
        """A listed unit's CPU time is counted from here, its copy having used `base`: None where
        that is not known. With several units at once it is what the process reports."""
        if base is not None and copy.meter is not None and copy.slots == 1:
            u.meter, u.base = copy.meter, base
        if u.spec.cpu is not None:
            self.kept(u)

    def void(self, u):
        """The try does not count, nor does what it used."""
        u.meter = None

    def settle(self, u):
        """The try has ended: what it used goes into its record. Returns what is said of it if it
        ended over its limit, between two readings, else None."""
        used = u.try_cpu = self.used(u)
        over = None
        if used is not None:
            u.total_cpu = (u.total_cpu or 0.0) + used
            u.cpu = round(u.total_cpu, 3)
            self._compare(u, used)
            limit = u.spec.cpu
            if limit is not None and used > limit and u.limit is None and self.kept(u):
                over = "it used %.3f s of CPU time, over its CPU limit of %g s" % (used, limit)
        self._peaks(u)
        u.meter = None
        return over

    @staticmethod
    def _peaks(u):
        """The most memory the try that has ended had committed, if that is more than an earlier
        try's. Of a plain process alone: a copy's peaks are of all the units it ran (the owner,
        2027-01-01, "Build it"). Only a job object has them: on Linux and inside WSL none."""
        read = getattr(u.meter, "peaks", None) if u.by.plain else None
        peaks = read() if read is not None else None
        if peaks is not None:
            u.peaks = tuple(max(pair) for pair in zip(peaks, u.peaks or peaks, strict=True))

    def _compare(self, u, used):
        """The try that has ended used `used` CPU seconds: note it if that is far beyond the lanes
        it held, those of a build's tokens and of a backstop among them. Warden counts on a unit
        keeping to its lanes, and what it starts beside them nobody has made room for (the owner,
        2027-01-01, "Build the warning")."""
        held = u.w * u.wall + (u.js.count() if u.js is not None else 0.0)
        if used < MUCH or used < TIMES * held:
            return
        keys, worst = self.wide.get(u.by, (set(), None))
        keys.add(u.key)
        this = (used - held, u.key, used, u.wall, held / u.wall if u.wall else float(u.w))
        self.wide[u.by] = keys, max(worst or this, this)

    def beyond(self):
        """The warnings of units that used far more than their lanes, one for each process."""
        out = []
        for p, (keys, (_, key, used, wall, lanes)) in self.wide.items():
            which, field = key, "width"
            if not p.plain:
                which, field = "process %s: %d unit(s), the most %s" % (p.name, len(keys), key), "w"
            out.append(
                "%s: used far more processors than its lanes: %.1f s of CPU time in %.1f s, on "
                "%.3g lane(s); it is to claim what it uses (`%s`), or to use less"
                % (which, used, wall, lanes, field)
            )
        return out

    @staticmethod
    def _latest(meter):
        """What a meter says for the look at a limit, made at each pass of the loop: on Linux by
        its last reading, half a second old at most, since a new one walks all of /proc (the
        review of 0.29.0, LX-11; the owner, 2026-12-31). A unit's end reads anew (`settle`)."""
        return getattr(meter, "latest", meter.seconds)()

    def used(self, u, latest=False):
        """CPU seconds of a running unit's present try, or None if they are not known. Inside
        WSL, by the latest reading (wslcpu.py); with `latest`, on Linux too."""
        if u.meter is not None:
            now = self._latest(u.meter) if latest else u.meter.seconds()
            return None if now is None else max(0.0, now - u.base)
        return u.said

    def by_grant(self, flying):
        """What the present tries of the units in `flying` have used so far, as Warden is told:
        [grant, CPU seconds] for each one whose time is known. A reading inside WSL is asked for
        a limit's sake alone, and may be as old as the unit: none is said of those."""
        out = []
        for u in flying:
            if u.grant is None or u.meter is not None and u.by.spec.host == "wsl":
                continue
            used = self.used(u)
            if used is not None:
                out.append([u.grant, round(used, 3)])
        return out

    def over(self, u):
        """Whether a running unit is past its limit, and that is enforced."""
        limit = u.spec.cpu
        used = self.used(u, latest=True) if limit is not None else None
        return used is not None and used > limit and self.kept(u)

    # ------------------------------------------------------------------ what is enforced

    def enforced(self, u):
        """Is a `cpu` limit of `u` enforced?"""
        # With no cgroup inside WSL a process cannot count what its units start.
        return u.meter is not None or (u.by.reports and not self._groupless(u.by))

    def kept(self, u):
        """`enforced`, and says why not where it is not."""
        if self.enforced(u):
            return True
        self.note(u.by)
        return False

    def note(self, p):
        """Say once for a process that the limits of its units are not enforced, and why."""
        if p.cpu_noted:
            return
        p.cpu_noted = True
        whys = self._groupless(p)
        if whys or (p.spec.host == "wsl" and not p.slotted):
            why = "CPU time could not be measured inside WSL" + (
                ", where it has no cgroup: %s" % whys[0] if whys else ""
            )
        elif not supported.CPU.on(p.spec.host):
            why = supported.CPU.lacking
        elif p.slotted:
            why = (
                "it runs several units at once and does not report their CPU time as "
                "they run; a process that speaks version 0.4 does"
            )
        else:
            why = "its CPU time could not be measured"
        self.warn("process %s: `cpu` limits of its units are not enforced: %s" % (p.name, why))

    def note_job(self):
        """Before anything starts: say so if the job's limit cannot be enforced here at all."""
        if self.limit and sys.platform != "win32":
            # Enforced on Linux since 0.29.0, where /proc can be read: the warning said Windows
            # only (the review of 0.29.0, DV-6, SW-5, LX-10).
            from lanebase.posix import ProcMeter

            if ProcMeter.new() is None:
                self.blind = True
                self.warn("`limits.cpu` is not enforced: " + supported.CPU.lacking)

    def started(self, copy):
        """A copy has started: without a meter where it could be given none, as a process on
        Windows that could not be put in a job object."""
        if copy.meter is None and (copy.proc.spec.host == "wsl" or not self.blind):
            self._uncounted(copy)

    def lost(self, copies=None):
        """The CPU time of these copies inside WSL, or of all there, is not measured from here
        on."""
        for c in self._inside() if copies is None else copies:
            if c.meter is None:
                continue
            meter, c.meter = c.meter, None
            for u in [c.proc.unit] if c.proc.plain else list(c.flying.values()):
                if u.meter is meter:
                    u.meter = None
                    if u.spec.cpu is not None:
                        self.kept(u)
            self._uncounted(c)

    def _uncounted(self, copy):
        """Say once for its process that the job's `cpu` limit does not count a copy."""
        p = copy.proc
        if self.limit and not p.uncounted:
            p.uncounted = True
            self.warn(
                "`limits.cpu` does not count process %s: CPU time could not be measured%s%s"
                % (
                    p.name,
                    " inside WSL" if p.spec.host == "wsl" else "",
                    ": " + copy.no_group if copy.no_group else "",
                )
            )

    @staticmethod
    def _groupless(p):
        """Why copies of a process have no cgroup inside WSL, of those that have none."""
        return [c.no_group for c in p.copies if c.no_group]

    # ------------------------------------------------------------------ the job

    def total(self, latest=False):
        """CPU seconds of every copy the job has started; None if none was measured. `latest` as
        for `used`."""
        total = None
        for p in self.procs:
            for c in p.copies:
                if c.meter is None:
                    continue
                now = self._latest(c.meter) if latest else c.meter.seconds()
                if now is not None:
                    total = (total or 0.0) + now
        return total

    def job_over(self):
        """What ends the job if it is past its limit while it runs, else None."""
        if self.limit and (self.total(latest=True) or 0) > self.limit:
            return "the job reached its CPU limit of %g s" % self.limit
        return None

    def close(self, launcher):
        """The run is over: read every copy once more, and close the meters."""
        launcher.read_last([c.meter for c in self._inside()])
        self.all = self.total()
        for p in self.procs:
            for c in p.copies:
                if c.meter is not None:
                    c.meter.close()
                    c.meter = None

    def job_ended_over(self):
        """After `close`: what is said if the job went over its limit between two readings, which
        is the same end as if it had been caught, else None."""
        if self.limit and (self.all or 0) > self.limit:
            return "the job used %.3f s of CPU time, over its CPU limit of %g s" % (
                self.all,
                self.limit,
            )
        return None

    # ------------------------------------------------------------------ when to look

    def due(self, flying, now):
        """When a limit has to be looked at again: the soonest that one of a unit in `flying` or
        the job's could be reached, or a reading inside WSL is to be asked for. None: never."""
        # Not "if it keeps to its lanes": a unit of one lane whose tree ran on three processors
        # was ended at three times its limit (2026-12-04).
        due = [
            self._soonest(now, u.spec.cpu - (self.used(u, latest=True) or 0.0))
            for u in flying
            if u.spec.cpu is not None and u.meter is not None and u.by.spec.host != "wsl"
        ]
        total = self.total(latest=True) if self.limit else None
        if total is not None:
            due.append(self._soonest(now, self.limit - total))
        due += [t for t in map(self._ask_at, self._inside()) if t is not None]
        return min(due, default=None)

    def ask(self):
        """Ask for the readings inside WSL that are due."""
        now = self.now()
        for c in self._inside():
            due = self._ask_at(c)
            if due is not None and due <= now:
                c.meter.ask(now)

    def settled(self, copy):
        """Whether the CPU time that a copy has used by now is known, or is not to be had. Inside
        WSL it is asked for, and the loop goes on meanwhile: what waits for it comes here again
        with the answer."""
        if copy.proc.spec.host != "wsl" or copy.meter is None:
            return True
        return copy.meter.settled(self.now())

    @staticmethod
    def _soonest(t, left, processors=None):
        """The soonest after `t` that `left` CPU seconds can be used, every processor at work: of
        those this process may use, which hold what it starts too, or of `processors`."""
        return t + max(LEAST, left / (processors or lanebase.PROCESSORS))

    def _inside(self):
        """The copies that are not over whose CPU time is read inside WSL."""
        return [
            c
            for p in self.procs
            if p.spec.host == "wsl"
            for c in p.copies
            if not c.over and c.meter is not None
        ]

    def _ask_at(self, copy):
        """When the CPU time of a copy inside WSL has to be read again, for a limit of a unit
        that runs there or of the job: the soonest that could be reached, by the latest reading.
        None where no limit bounds it, or while a reading is under way."""
        if copy.meter.asked:
            return None  # its answer wakes the loop
        units = [copy.proc.unit] if copy.proc.plain else copy.flying.values()
        left = [
            u.spec.cpu - (self.used(u) or 0.0)
            for u in units
            if u.spec.cpu is not None and u.meter is copy.meter
        ]
        if self.limit:
            left.append(self.limit - (self.total() or 0.0))
        # This process's affinity mask does not hold what runs there (the review of 0.33.0, DV-8).
        return self._soonest(copy.meter.at, min(left), lanebase.MACHINE) if left else None
