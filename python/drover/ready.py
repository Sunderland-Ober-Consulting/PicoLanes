"""Drover's index of ready units: the listed units that wait and could start, kept as units change
state, so that a pass need not look at every unit (RU12).

Each count here stands for the plain rule `Runner._unit_after` over every unit that waits (RU12,
the review of 0.21.2, DR-5). The review of 0.29.0 (SW-2) moved them out of `run.py`, and
`tests/test_drover_clock.ReadyIndex` compares them with that rule after every pass.

Its port is three members of the runner, and it reads no others: the namespaces (`spaces`,
namespace -> [Proc]), the units (`units`, key -> Unit) and the rule (`_unit_after(u)`). Each is
read from the runner where it is used, since a test may set it anew. A unit's own process counts
its open units itself (`Proc.open`, in `Runner._made`).
"""

import bisect
from collections import Counter

from .droverish import follows


class ReadyIndex:
    def __init__(self, runner):
        self.runner = runner
        # By namespace, its listed units that are not final, and those that wait; and the units
        # made final since `Session.say_units` last looked (`final_since`).
        self.open_units, self.waiting_units, self.made_final = Counter(), Counter(), []
        # By namespace, the units not final that do not say "after": "all": what those that do
        # wait for (the review of 0.21.2, DR-5).
        self.before_all = Counter()
        # The index of ready units (`Runner._candidates`): the listed units that wait and could
        # start, as (-chain, seq, key) in the one order, and by key; the units whose readiness is
        # to be worked out again, as things change; and what changes it. A unit's `after` names
        # units of its namespace (`follows`): those that wait on a name, by (namespace, name);
        # those that say "all", and those that say anything, by namespace; and whether a
        # process of the namespace may list more yet, as last seen.
        self.ready, self.ready_keys, self.recheck = [], {}, {}
        # And how many ready units there are of each class (`ready_class`), for a pass that
        # stops once no further one could be placed (`Session.offer`). A class keeps its entry
        # at none.
        self.ready_classes = Counter()
        self.waiting_on, self.after_all, self.with_after, self.was_listing = {}, {}, {}, {}

    def made(self, u):
        """A listed unit is made, in state `wait`: it is counted by its namespace."""
        space = u.owner.space
        self.open_units[space] += 1
        self.waiting_units[space] += 1
        after = u.spec.after
        if after == "all":
            self.after_all.setdefault(space, []).append(u)
        else:
            self.before_all[space] += 1
            for name in follows(after, None):
                self.waiting_on.setdefault((space, name), []).append(u)
        if after:
            self.with_after.setdefault(space, []).append(u)
        self.recheck[u.key] = u
        # Those that waited on its name, which no process of the namespace had listed.
        for v in self.waiting_on.get((space, u.name), ()):
            self.recheck[v.key] = v

    def changed(self, u, old, new):
        """A change of a unit's state, listed or not (`Runner._state_changed`)."""
        if new == "done":
            self.made_final.append(u)
        if not u.counted:
            return
        space = u.owner.space
        if old == "wait" or new == "wait":
            self.waiting_units[space] += 1 if new == "wait" else -1
        if old == "done" or new == "done":
            by = 1 if old == "done" else -1
            self.open_units[space] += by
            if u.spec.after != "all":
                self.before_all[space] += by
        if old == "wait" and u.key in self.ready_keys:
            self.ready.pop(bisect.bisect_left(self.ready, self.ready_keys.pop(u.key)))
            self.ready_classes[u.rclass] -= 1
        if new == "wait":
            self.recheck[u.key] = u
        elif new == "done":
            # What may follow it now: the units that name it, and, with the last they wait for,
            # those that say "all". A namespace whose units all say "all" counts none before
            # them (`made`).
            last = [] if self.before_all[space] else self.after_all.get(space, [])
            for v in self.waiting_on.get((space, u.name), []) + last:
                if v.state == "wait":
                    self.recheck[v.key] = v

    def refresh(self):
        """Bring the index up to date: work out again the units that changes since the last pass
        may have made ready, or not to be run (`_unit_after`); a unit made final here may make
        others so in its turn."""
        for space, procs in self.runner.spaces.items():
            listing = any(
                d.state == "pending" or (d.state == "running" and not d.listed)
                for d in procs
                if not d.plain
            )
            if self.was_listing.get(space) != listing:
                self.was_listing[space] = listing
                for v in self.with_after.get(space, ()):
                    if v.state == "wait":
                        self.recheck[v.key] = v
        while self.recheck:
            look, self.recheck = self.recheck, {}
            for u in look.values():
                if u.state != "wait" or u.key in self.ready_keys:
                    continue
                state = self.runner._unit_after(u)
                if state == "wait":
                    continue
                if state != "go":
                    u.state, u.why = "done", state
                    continue
                entry = self.ready_keys[u.key] = (-u.chain, u.seq, u.key)
                bisect.insort(self.ready, entry)
                u.rclass = self.ready_class(u)
                self.ready_classes[u.rclass] += 1

    def reorder(self):
        """The chains were worked out again: put the index in their order anew."""
        units = self.runner.units
        ready = [units[e[2]] for e in self.ready]
        self.ready = sorted((-v.chain, v.seq, v.key) for v in ready)
        self.ready_keys = {e[2]: e for e in self.ready}

    def taken(self):
        """The ready units in the one order, as they are taken: a copy of the index, which
        changes as they are placed."""
        return (self.runner.units[e[2]] for e in self.ready[:])

    def final_since(self):
        """The units made final since the last call."""
        final, self.made_final = self.made_final, []
        return final

    @staticmethod
    def ready_class(u):
        """What decides where a ready unit may be placed, but for its place in the order: its
        process, whether it is of priority `timing`, the resources it needs, and whether it is
        exclusive."""
        return (u.owner, u.timing, tuple(sorted({n for n, _ in u.reqs})), u.exclusive)
