"""What a job asks the dispatch rules for, and what it does with what they grant: the same under
Warden, over the pipe (`Session`), and in a run alone, where the rules run in this process
(`Inside`; topics/alone-dispatch.md).

`Offers` puts the units that could start on offer, a window of them, with a build's tokens; takes
back those that no longer could; starts each on its `go`; and says `done` for each after the
pass's offers. It says all of it through `link.send`, and decides nothing about lanes.
"""

import lanebase

from . import jobfile
from .builds import BUILDS

LOAD = jobfile.LOAD  # system load: Warden's own resource (topics/system-load.md)


class Grant:
    """One grant of Warden's, as `Session.held` keeps it: `item`, what the offer said; `w`, the
    lanes granted; `t`, when its `go` was read; and for a ninja build's unit `first`, the numbers
    of the tokens offered with it, which end with it whichever way they were granted."""

    def __init__(self, item, w, t, first=()):
        self.item, self.w, self.t, self.first = item, w, t, frozenset(first)


class Offers:
    """The offers and the grants of one job. `run` is its Runner; `link` takes the messages."""

    link = None
    # Another Warden takes over from this job's (`Session`): since when it looks for that one, and
    # whether it is not welcomed yet. Meanwhile nothing is offered nor said to be done.
    moving = None
    returning = False
    warden = True  # each lane past a build's own is granted
    bears_late = False  # a build's tokens came with its `go`: its process starts now
    fixed = None  # the width asked for (`--width N`), above which nothing is lent
    refuses = True  # a unit wider than the whole width is refused at its offer

    def __init__(self, run):
        self.run = run
        self.offers = {}  # the number of an offer -> its Unit, or a build for a token
        self.dones = []  # `done` messages that wait for the pass's offers
        # All that the job holds by a grant but what it holds for its whole run: the number of
        # each grant -> its Grant, from its `go` until it is said to be over. That may be
        # well after the unit's end, where its copy leaves (topics/replace-under-jobs.md section 6).
        self.held = {}
        self.n_done, self.cpu = 0, None  # the units it has said `done` for, and their CPU seconds
        self.next_k = 0
        self.job_held = set()  # resources the job holds for its whole run
        self.lacks = 0  # lanes its `timing` units wait for alone, as it is told
        self.sated_ok = False  # a build's `sated` is taken (Warden's, since release 0.20.1)

    # ------------------------------------------------------------------ the port of `Builds`

    def offer_tokens(self, js, n):
        """Offer Warden `n` tokens for the build, numbered among the job's offers."""
        if self.moving is not None:
            return  # there is none to offer them to
        new = []
        for _ in range(max(0, n)):
            self.next_k += 1
            self.offers[self.next_k] = js
            js.offered.add(self.next_k)
            new.append(self.token_item(js.key, js.chain, self.next_k))
        if new:
            self.link.send({"t": "offer", "units": new})

    @staticmethod
    def token_item(key, chain, k):
        """What the offer of a token says: one more lane for the build `key`."""
        return {"k": k, "token": key, "chain": round(chain, 3)}

    def withdraw_tokens(self, js):
        """Take back the build's offers that stand."""
        if js.offered:
            for k in js.offered:
                self.offers.pop(k, None)
            self.link.send({"t": "withdraw", "k": sorted(js.offered)})
            js.offered.clear()

    def drop_offers(self, js):
        """Warden has dropped the build's offers that it had not granted."""
        for k in js.offered:
            self.offers.pop(k, None)
        js.offered.clear()

    def token_done(self, k):
        """A granted token is back: Warden frees its lane."""
        self.give_back({"t": "done", "k": k})

    def say_sated(self, js, uses):
        """The build holds lanes it does not use and uses `uses` tokens; None: it uses more
        again (topics/build-wants.md). Only to a Warden that takes it: an older one would
        count the build as wanting whatever it was told, and is told nothing."""
        if self.sated_ok:
            self.link.send({"t": "sated", "token": js.key, "uses": uses})

    def build_started(self, u, later, first, tokens):
        """A build's process has started: the tokens that came with its `go` are its own, and
        the rest of its first ones stand on offer."""
        r, js = self.run, u.js
        for k in first:
            if k in tokens:
                js.tokens.append([k, -1])
            else:  # it stands on offer, and is granted when a lane is free
                self.offers[k] = js
                js.offered.add(k)
        if tokens:
            r.trace("  %d token(s) granted with the build" % len(tokens))

    # ------------------------------------------------------------------ offers and grants

    def give_back(self, m):
        """Say `m`, the `done` or the `void` of a grant: from here on Warden has it back, and
        with a build's unit the tokens that were offered with it."""
        over = self.held.pop(m["k"], None)
        if over is not None:
            for k in over.first:
                self.held.pop(k, None)
        self.link.send(m)

    def grant_over(self, u, how, result=None, keep=None):
        """Tell Warden that a grant has ended: the unit is done, or the grant was not used.
        With `keep`, a list, the message is made now and said once what is put in it is
        called: the unit may be granted anew meanwhile."""
        if not self.link or u.grant is None:
            return
        if how == "done":
            # Not sent yet: what this unit's end makes ready is offered first (`say_done`).
            m = {"t": "done", "k": u.grant, "result": result, "wall": round(u.wall or 0.0, 3)}
            if u.try_cpu is not None:  # measured (cputime.py)
                m["cpu"] = round(u.try_cpu, 3)
            u.granted_done = True
            if keep is None:
                self.dones.append(m)
            else:
                keep.append(lambda: self.dones.append(m))
        else:
            ran = round(self.run.time.now() - u.t0, 3) if u.state == "fly" and u.t0 else None
            m = {"t": "void", "k": u.grant, "ran": ran}
            if keep is None:
                self.give_back(m)
            else:
                keep.append(lambda: self.give_back(m))
        u.grant = None

    def say_done(self):
        """Tell Warden of the units that have ended since the last pass. This comes after the
        pass's offers, so that Warden has the unit a `done` made ready on offer when it shares
        the lane that `done` frees. Said at once, the lane went to another job that had units
        on offer, though it was above its share, and a job whose units follow one another
        waited at each step for a unit of the other to end (found 2026-12-08).

        From `moving` until the `welcome` of the Warden that takes over, they wait: said on the
        link that was left, or on one that met the leaving Warden once more, they were heard by
        none, and the unit's record kept no result (the review of 0.29.0, DV-7)."""
        if self.moving is not None or self.returning:
            return
        for m in self.dones:
            self.n_done += 1
            if "cpu" in m:
                self.cpu = round((self.cpu or 0.0) + m["cpu"], 3)
            self.give_back(m)
        self.dones = []

    def offer(self):
        r = self.run
        # A copy's free places are counted twice over: once for the units that wait for a
        # resource Warden grants, once for the others. A unit that waits for a resource may
        # wait long with lanes free, and the place it is offered with would stand empty
        # before the units listed after it. Two units that get their `go` for one place: the
        # second finds no copy, its grant is given back, and a further copy is started for it
        # if the job file allows one.
        want, room, held = [], {}, {}
        # What the pass works out once for all its units, and the kinds of unit (by process,
        # by count and by being exclusive) none of which can be given a place nor a copy
        # started for: their further units are not looked at. A pass looked at every unit
        # that waited, which made Drover's work grow with the units listed (RU12).
        places, full, spent = {}, set(), set()

        def counted_in(timing, needs):
            return held if timing or any(n not in self.job_held for n in needs) else room

        # How many ready units of each kind there are, and how many are left to look at in
        # kinds not spent: none left, the pass ends, but for the plain processes' units.
        # The index first: bringing it up to date may make units ready.
        plain, units = r.ready_split()
        kinds, seen = {}, {}
        for (owner, timing, needs, exclusive), n in r.ready_classes.items():
            if n:
                kind = (id(owner), id(counted_in(timing, needs)), exclusive)
                kinds[kind] = kinds.get(kind, 0) + n
        todo = sum(kinds.values())

        def place(v):  # in the one order
            return (-v.chain, v.seq)

        order = 0  # the plain processes' units taken so far
        for u in units:
            if not todo:
                break
            while order < len(plain) and place(plain[order]) < place(u):
                want.append(plain[order])
                order += 1
            count = counted_in(u.timing, [n for n, m in u.reqs])
            kind = (id(u.owner), id(count), u.exclusive)
            if kind in spent:
                continue
            todo -= 1
            seen[kind] = seen.get(kind, 0) + 1
            if self.held_back(u):
                continue
            fits = r.fits(u, places)
            if not fits:
                r.more_copies(u, full)
            else:
                alone = u.exclusive
                for c in fits:
                    left = count.get(id(c), c.slots - len(c.flying))
                    if left > 0 and not (alone and left < c.slots):
                        count[id(c)] = 0 if alone else left - 1
                        want.append(u)
                        break
            if r.no_place(u, places, full, count):
                spent.add(kind)
                todo -= kinds[kind] - seen[kind]
        want += plain[order:]
        want = [u for u in want if not self.held_back(u)]
        wanted = {id(u) for u in want}
        gone = [
            k for k, u in self.offers.items() if not isinstance(u, BUILDS) and id(u) not in wanted
        ]
        for k in gone:
            u = self.offers.pop(k)
            u.k, u.first = None, []  # Warden drops a build's tokens with its unit
        if gone:
            self.link.send({"t": "withdraw", "k": gone})
        # A window of offers: twice the budget of units that wait for lanes alone.
        # One of priority `timing` waits for more than lanes: there is a limit to such units.
        out = sum(
            1
            for u in self.offers.values()
            if not isinstance(u, BUILDS) and not u.reqs and not u.timing
        )
        new, pushed = [], []
        for u in want:
            if u.k is not None:
                continue
            if not u.reqs and not u.timing and out >= 2 * r.width:
                # The window is full: a unit with a longer chain takes the place of the
                # standing offer with the shortest, which is withdrawn and is offered again in
                # its turn (the owner, 2026-12-13: "Yes, withdraw it"). `want` is longest
                # first, so one pushed out is never longer than one standing.
                standing = [
                    v
                    for v in self.offers.values()
                    if not isinstance(v, BUILDS) and not v.reqs and not v.timing
                ]
                low = min(standing, key=lambda v: (v.chain, -v.k), default=None)
                if low is None or low.chain >= u.chain:
                    continue
                self.offers.pop(low.k)
                pushed.append(low.k)
                low.k, low.first = None, []  # Warden drops a build's tokens with its unit
                out -= 1
            if u.owner.plain and u.owner.spec.tool == "ninja":
                u.w = 1  # the slot ninja always has; the rest are tokens
            self.next_k += 1
            u.k = self.next_k
            u.granted_done = False  # what its last grant ended in no longer says how it ends
            self.offers[u.k] = u
            item = {"k": u.k, "unit": u.key, "chain": round(u.chain, 3)}
            width = u.owner.spec.width if u.owner.plain else None
            if width and u.owner.spec.follows:
                item["w"] = u.w = width[0]  # the lanes it always has; the rest are tokens
            elif width:
                item["width"] = [n + u.backstop for n in width]
            else:
                item["w"] = u.w
            if u.backstop:
                # Warden grants the lanes like any others; this is for who shows them
                # (spec/monitor.md section 4a).
                item["backstop"] = u.backstop
            needs = [[n, m] for n, m in u.reqs if n not in self.job_held]
            if needs:
                item["needs"] = needs
            if u.spec.expect is not None:
                item["expect"] = u.spec.expect
            if u.spec.sensitive or u.owner.spec.sensitive or u.timing:
                item["sensitive"] = True
            if u.timing:
                item["priority"] = "timing"
            if u.owner.spec.uses:
                # The services whose own work this unit causes: Warden counts their lanes
                # while it runs (job-file.md section 6b).
                item["uses"] = list(u.owner.spec.uses)
            u.item = item
            new.append(item)
            out += not u.reqs and not u.timing
            if u.owner.plain and u.owner.spec.tool == "ninja":
                # The build's first tokens, offered with its unit: Warden grants what it can of
                # them in the pass that grants the unit, and names them in the unit's `go`.
                u.first = list(range(self.next_k + 1, self.next_k + r.width))
                self.next_k += len(u.first)
                new += [dict(self.token_item(u.key, u.chain, k), **{"with": u.k}) for k in u.first]
        if pushed:
            self.link.send({"t": "withdraw", "k": pushed})
        if new:
            self.link.send({"t": "offer", "units": new})
        self.own_units_first()

    def held_back(self, u):
        """Whether `u` is kept off the offers, since it cannot start before a build of this job
        has ended: on offer it would have lanes kept for it meanwhile, which the builds could
        use. One above the whole width goes on offer all the same: Warden refuses it."""
        r = self.run
        return r.no_room(u) and (not self.refuses or r.least_lanes(u) <= r.width)

    def lent(self, u):
        """The lanes above the budget that Warden may start `u` on (design-server 4.4). Its
        settings may name another number, which Drover is not told."""
        return 0 if u.backstop or self.fixed else lanebase.overdraft()

    def own_units_first(self):
        """The lanes this job's own units wait for alone, under Warden, for its builds
        (`Builds.own_units_first`)."""
        r = self.run
        if not r.builds:
            r.builds.short = 0
            return
        short = sum(
            u.w
            for u in self.offers.values()
            if not isinstance(u, BUILDS)
            and not u.timing
            and all(n in self.job_held for n, _ in u.reqs)
            and not r.no_room(u)
        )
        # One of priority `timing` may wait for what no build can give: the limit on such lanes,
        # or system load. Warden says when it waits for lanes alone (since release 0.17.3).
        short += min(
            self.lacks,
            sum(u.w for u in self.offers.values() if not isinstance(u, BUILDS) and u.timing),
        )
        r.builds.own_units_first(self.run.time.now(), short)

    def on_grant(self, m):
        """A `go`, or a `no` to an offer."""
        r = self.run
        t, k = m.get("t"), m.get("k")
        if t == "go" and isinstance(self.offers.get(k), BUILDS):
            js = self.offers.pop(k)
            js.offered.discard(k)
            if js.closed:
                self.give_back({"t": "void", "k": k})  # the build has ended
                return
            self.held[k] = Grant(self.token_item(js.key, js.chain, k), 1, r.time.now())
            js.granted(k)
            r.trace("  1 token offered to the build")
            return
        if t == "no" and isinstance(self.offers.get(k), BUILDS):
            self.offers.pop(k).offered.discard(k)
            return
        if t == "go":
            u = self.offers.pop(k, None)
            if u is None or u.state != "wait":
                self.give_back({"t": "void", "k": k})  # it crossed a withdraw
                return
            u.k, u.grant = None, k
            now = r.time.now()
            self.held[k] = Grant(u.item, m.get("w") or u.w, now, u.first)
            for n in m.get("tokens") or ():
                self.held[n] = Grant(self.token_item(u.key, u.chain, n), 1, now)
            if u.owner.plain:
                if u.owner.spec.width and not u.owner.spec.follows:
                    u.w = m.get("w") or u.w
                r.start_plain(u, m.get("tokens") or ())
                return
            fits = r.fits(u)
            if fits:
                r.start_on(u, min(fits, key=lambda c: len(c.flying)))
            else:
                self.grant_over(u, "void")  # its copy filled or went meanwhile
        elif t == "no" and k in self.offers:
            u = self.offers.pop(k)
            u.k = None
            why = "Warden refused it: %s" % m.get("why")
            if m.get("why") == "cycle":
                # The job closed a cycle of jobs that each hold what another waits for.
                why = (
                    "Warden refused it: it would wait for ever, in a cycle of jobs that "
                    "each hold what another waits for (%s)" % "; ".join(m.get("cycle") or [])
                )
            r.drop(u, why)
            if m.get("why") == "cycle":
                r.say("drover: %s is not run: %s" % (u.key, u.why))
            if u.owner.plain:
                u.owner.state, u.owner.why = "blocked", u.why
