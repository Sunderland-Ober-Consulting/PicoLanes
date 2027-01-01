"""A private desktop and a slot for each copy of a process that asks (`"desktop": true`;
spec/job-file.md section 6i): a lease of the broker's for each copy, asked for before the copy's
units are offered, so that no lane waits for a desktop, and given back as the copy ends.

It asks through the runner's way: Warden passes the leases on, or a run alone asks the broker by
itself (`say_lease`). The leases are this Drover's, so they end with it, however it ends.
"""

ASKED_TWICE = 2  # times a lease is asked for that the broker could not be asked for


class Desktops:
    def __init__(self, run):
        self.run = run
        self.number = 0
        self.asked = {}  # a request's number -> [the process, how often it was asked]
        self.spare = {}  # a process's name -> the lease its next copy has
        self.failed = {}  # a process's name -> why there is none for its next copy

    def ready(self, proc):
        """Whether a copy of `proc` may be started, or is to be told that it cannot: it has its
        lease, or needs none. If not, one is asked for."""
        name = proc.name
        if not proc.spec.desktop or name in self.spare or name in self.failed:
            return True
        # A lease in hand waits for lanes, and others may want the slot: no more than could run.
        waiting = len(self.asked) + len(self.spare)
        if waiting < self.run.width and not any(p is proc for p, _ in self.asked.values()):
            self._ask(proc, 1)
            return name in self.failed
        return False

    def _ask(self, proc, times):
        why = self.run.way.no_leases()
        if why:
            self.failed[proc.name] = why
            return
        self.number += 1
        self.asked[self.number] = [proc, times]
        self._say(self.number, proc)

    def _say(self, number, proc):
        tag = "%s:%s/%s" % (self.run.job.project, self.run.job.job, proc.name)
        self.run.way.say_lease({"t": "lease", "k": number, "tag": tag, "wait": True})

    def again(self):
        """Another Warden has taken over: what the one before did not answer is asked of it."""
        for number, (proc, _) in self.asked.items():
            self._say(number, proc)

    def take(self, proc):
        """The lease of a copy that is started now: (lease, None), or (None, why there is none)."""
        if not proc.spec.desktop:
            return None, None
        why = self.failed.pop(proc.name, None)
        if why is None and proc.name not in self.spare:
            why = "none was asked for"  # not before `ready`
        if why:
            return None, "process %s has no desktop: %s" % (proc.name, why)
        return self.spare.pop(proc.name), None

    def on_message(self, m):
        """What is said of a lease: `leased`, `released`, `unleased`, or `no`."""
        t = m.get("t")
        if t == "unleased":
            self._lost(m.get("lease"))
            return
        proc, times = self.asked.pop(m.get("k"), (None, 0))
        if t == "leased":
            if proc is None:
                self.give(m)  # of a request that is nobody's any more
            else:
                self.spare[proc.name] = m
        elif t == "no" and proc is not None:
            if m.get("code") == "broker" and times < ASKED_TWICE:
                self._ask(proc, times + 1)  # it was lost, and the next request starts another
            else:
                self.failed[proc.name] = m.get("why") or "the broker gave none"

    def _lost(self, number):
        for name, lease in list(self.spare.items()):
            if lease["lease"] == number:
                del self.spare[name]
        for p in self.run.procs:
            for c in p.copies:
                if c.lease and c.lease["lease"] == number:
                    c.lease = None
                    self.run.warnings.append(
                        "process %s: the broker has gone, and with it the lease of %s, on which a "
                        "copy runs: its slot may be given to another" % (p.name, c.desktop)
                    )

    def give(self, lease):
        """A lease is of no more use."""
        if lease:
            self.run.way.say_lease({"t": "release", "lease": lease["lease"]})

    def over(self, copy):
        """A copy has ended."""
        lease, copy.lease = copy.lease, None
        self.give(lease)

    def sweep(self, wanted):
        """Give back what no copy will be started for, by `wanted(proc)`. Called in every pass."""
        for p in self.run.procs if self.spare or self.failed else ():
            if (p.name in self.spare or p.name in self.failed) and not wanted(p):
                self.failed.pop(p.name, None)
                self.give(self.spare.pop(p.name, None))

    def waits_for(self):
        return "a private desktop, from the broker" if self.asked else None

    def close(self):
        """The run is over."""
        self.asked = {}
        self.sweep(lambda proc: False)
