"""Under Warden: how a job is allowed to start its units, by Warden's grant.

The runner says `hello` and waits for `welcome`; offers Warden the units that could start, with
their chains, and takes back those that no longer could; starts each on Warden's `go`; says
`done` for each after the pass's offers; tells Warden what the job has to run, for its picture of
the queue; pings it and measures its silence; says `stuck` when nothing of the job can start but
by a grant. A build's tokens are offered and given back here too.

`Session` holds that state and those steps. It reaches the runner through `run`: the graph of
processes and units, the lanes, and the ways a unit is started (the review of 0.17.2, section
5, stage 6).
"""

import os
import queue
import threading
import time

import lanebase
from lanebase.launchers import KEEPER

from . import jobfile
from .builds import BUILDS
from .link import PROTOCOL, Link
from .offers import Offers

WARDEN_STOP = "through Warden"  # how a stop came that `drover stop` asked for

LOAD = jobfile.LOAD  # system load: Warden's own resource (topics/system-load.md)
UNITS_AT_ONCE = 500  # the most units one `units` message names to Warden
MOVE_END = 60.0  # seconds a job looks for the Warden that takes over from its own
MOVE_LOOK = 0.1  # seconds between two looks for it
LAST_WORD = 5.0  # seconds a job that has ended waits for it, to say which units are done


def claude_session():
    """{"session": id} by the variable Claude Code gives whatever it starts, or {}."""
    ident = os.environ.get("CLAUDE_CODE_SESSION_ID")
    return {"session": ident} if ident and len(ident) <= 200 else {}


class Session(Offers):
    """The state and the steps of a run under Warden."""

    under_warden = True

    def __init__(self, run, silence, stuck):
        super().__init__(run)
        self.link = None  # the connection to Warden, if this job runs under one
        self.job_id = None
        self.pipe = self.pid = None  # where Warden was found, and which process it was
        self.may_look_again = False  # a Warden that goes before it takes the job is no loss
        self.look_again = False  # it went so: the run looks for a Warden anew
        self.fixed = None  # the width asked for (`--width N`)
        self.block = False  # it is a block of exactly N, as a Warden before 0.22 gives it
        self.shared = None  # the lanes Warden shares, as last told
        # Another Warden takes over from this job's (topics/replace-under-jobs.md): since when it
        # looks for that one, None while it does not; and whether it has said what it holds and is
        # not welcomed yet. `told`: it has been so once, and tells the new one of all its units.
        self.moving = None
        self.left_at = None  # when it left the one it had, however often it looks
        self.returning = False
        self.told = False
        self.hello = None  # the `hello` it said
        self.t_hello = self.t_welcome = None
        self.again = []  # [(a build, how many tokens it had on offer)], to be offered again
        self.looked = None  # when `pulse` last saw that it moves
        self.temp_name = None  # the job's folder under Warden's root, by its name
        self.temp_warden = False  # Warden has the job's folder, and removes it
        self.services_differ = []  # what `welcome` said of shared services that differ
        self.more_ports = False  # Warden gives ports while the job runs, as `welcome` said
        self.leases = False  # it passes the broker's leases on, as `welcome` said
        self.unsaid = []  # leases given back while another Warden takes over
        # Warden's silence (design-server 8.1): a ping every `silence.every` seconds from the
        # main loop, and the time since Warden last sent anything at all.
        self.silence = silence
        # The cycle check (design-server 5): Warden is told when nothing of the job runs and
        # nothing of it can start but by the grant of a unit on offer, and when that is over.
        self.stuck = stuck

    # ------------------------------------------------------------------ the runner's interface
    # The same as `Inside`'s: `Runner.way` is one or the other.

    def begin(self):
        """Before the run: `hello` and `welcome`. Returns a refusal, or None."""
        r = self.run
        refusal = self.greet()
        if refusal:
            return refusal
        refusal = r.take_lock_files()
        if refusal:
            self.link.send({"t": "bye"})  # the tree is free again for the next job at once
            return refusal
        if self.fixed and not self.block:
            r.say(
                "drover: under Warden as %s, with at most %d of %d lanes"
                % (self.job_id, r.width, self.shared)
            )
        elif self.fixed:
            r.say(
                "drover: under Warden as %s, at a fixed width of %d: it starts when that many "
                "lanes are free, and they are its own until it ends" % (self.job_id, r.width)
            )
        else:
            r.say("drover: under Warden as %s, sharing %d lanes" % (self.job_id, r.width))
        return None

    def over(self, u, how, result=None, keep=None):
        """A unit's lanes and resources are free: Warden's to give, when its grant ends. With
        `keep`, a list, Warden is told once what is put in it is called (a copy that leaves
        holds them until it is over)."""
        self.grant_over(u, how, result, keep)

    def waits_for(self):
        """What the job waits for, by Warden's word, or None."""
        if self.moving is not None:
            return "the Warden that takes over"
        waits = self.run.clock.waits
        if waits and waits[0] == lanebase.LANES:
            why = waits[2] if len(waits) > 2 else None
            return "free lanes: %s" % why if why else "free lanes"
        if waits and waits[0] == lanebase.TIMING_LANES:
            return "a lane for work of priority `timing`, held by %s" % (waits[1] or "another job")
        if waits:
            return "%s, held by %s" % (waits[0], waits[1] or "another job")
        if self.offers:
            return "Warden's go"
        return None

    def next_ping(self):
        if self.moving is not None:
            return self.run.time.now() + 1.0
        return self.silence.next_ping()

    def wind_up(self):
        """The job's end: what it leaves not run, and the units done since the last pass."""
        if not self.run.lost:
            self.say_units()
        self.say_done()

    def end(self, step, stop_within):
        """The last step of the job: `bye`, unless Warden was lost."""
        r = self.run
        KEEPER.rely_no_more(self)
        r.give_lock_files()  # before the tree, which another job takes at once
        r.dog.watch("taking leave of Warden", step + LAST_WORD)
        self.last_word()
        if not r.lost:
            self.link.send({"t": "bye"})
        self.link.close()

    def last_word(self):
        """The job has ended while Warden is being replaced, with units whose `done` waits for
        the `welcome` of the one that takes over (`say_done`): it is waited for, `LAST_WORD`
        seconds at most, so that the history has their results. If it does not come the job
        ends as it would have, with its own result: nothing here is a loss of Warden."""
        r = self.run
        until = r.time.now() + LAST_WORD
        while self.dones and not r.lost and (self.moving is not None or self.returning):
            left = until - r.time.now()
            if left <= 0:
                return
            try:
                kind, link, m = r.time.get(r.q, left)
            except queue.Empty:
                return
            if kind in ("warden", "moved") and not self.late(kind, link, m):
                return

    def late(self, kind, link, m):
        """What comes from Warden, or of the move to another, once the job's loop is over: only
        what the move needs is taken, and nothing is started. False if no Warden is to be had."""
        if kind == "moved":
            return self.arrived(m)
        if m is None:
            return not self.gone(link)
        if link is not self.link:
            return True  # of one that was left
        t = m.get("t")
        if t == "moving":
            self.leave()
        elif t == "welcome" and self.returning:
            self.back(m)
        elif t == "no" and m.get("k") is None and self.returning:
            return False
        return True

    def ask_ports(self, number, n):
        """Ask Warden for `n` ports more; its `ports` is the answer. While another Warden takes
        over nobody is asked: `back` asks that one."""
        if self.moving is not None or self.returning:
            return
        if self.more_ports:
            self.link.send({"t": "ports", "a": number, "n": n})
        else:
            self.run.asked.answer(
                number, None, "the Warden that runs is of a release that gives none to a process"
            )

    def no_leases(self):
        """Why no desktop can be had through this Warden, or None."""
        if self.leases:
            return None
        return "the Warden that runs is of a release before 0.43, which gives none"

    def say_lease(self, msg):
        """Say `lease` or `release`. While another Warden takes over, that one is told (`back`)."""
        if self.moving is None and not self.returning:
            self.link.send(msg)
        elif msg["t"] == "release":
            self.unsaid.append(msg)

    def ports_back(self, ports):
        self.link.send({"t": "ports_back", "ports": ports})

    def refused(self):
        KEEPER.rely_no_more(self)
        self.link.close()

    def stopping(self, now):
        """The job stops on request, by whichever way it was asked: Warden is told, for
        `status` and the monitors (the owner, 2026-12-13: "Yes, from either way")."""
        if self.link:
            self.link.send({"t": "stopping", "now": now})

    # ------------------------------------------------------------------ the talk

    def greet(self):
        """Say `hello` and wait for `welcome`. Returns a refusal, or None."""
        r = self.run
        needs = []
        for it in r.job.needs:
            wait = not (isinstance(it, dict) and it.get("wait") is False)
            mode = "shared" if isinstance(it, dict) and it.get("mode") == "shared" else "exclusive"
            if isinstance(it, dict) and "tree" in it:
                path = os.path.realpath(os.path.join(r.job.root, it["tree"]))
                needs.append({"tree": path, "wait": wait, "mode": mode})
            else:
                name = it if isinstance(it, str) else it.get("name")
                if r.scope(name) == "job":
                    continue  # the job's own resource, held by the job: its units pass
                needs.append(
                    {"name": name, "wait": wait, "mode": "shared" if name == LOAD else mode}
                )
                self.job_held.add(name)
        self.hello = {
            "t": "hello",
            "v": PROTOCOL,
            "needs": needs,
            "temp": self.temp_name,
            "width": self.fixed,
            "services": [s.as_dict() for s in r.job.services],
            # A port for each copy of a process that asks, for the job's run (section 6g).
            "ports": sum(c for _, c in r.ports_wanted()),
            # It takes a stop on request from Warden, `drover stop` (job-file.md section 10;
            # since release 0.20.0). A Warden from before it passes this over.
            "stop": True,
            # It can go to another Warden that takes over from this one.
            "moves": True,
            # Warden is to look for the install manager's launchers, and to tell of each
            # (lanebase/launchers.py). One that does not know this says nothing of it in its
            # `welcome`, and the keeper goes on looking.
            "launchers": True,
            # The parameters and the selection are for Warden's record of how long a unit
            # takes: one name can do other work under another parameter
            # (topics/history-store.md section 4). A Warden from before it passes them over.
            "job": {
                "project": r.job.project,
                "job": r.job.job,
                "pid": os.getpid(),
                "label": r.job.root,
                "params": r.job.params,
                "only": list(r.only),
                "exclude": list(r.exclude),
                # The Claude session the run was started from, if one was: Warden finds its name
                # by the processes' parents too, but not once the shell between has exited (the
                # owner, 2026-12-29: "Build it"). A Warden from before it passes it over.
                **claude_session(),
            },
            # The processes this run selected, for Warden's picture of the queue
            # (topics/monitor-api.md section 6). A Warden from before it passes them over.
            "processes": [
                {
                    "name": p.name,
                    "plain": p.plain,
                    "after": p.spec.after
                    if p.spec.after == "all"
                    else [ref for ref, _ in p.spec.after],
                }
                for p in r.procs
                if p.selected
            ],
            # System load is declared for the sake of a Warden from before it, to which it is
            # a resource like another; Warden's own passes the declaration over.
            "resources": [
                {"name": n, "count": d["count"], "scope": d["scope"]}
                for n, d in r.job.resources.items()
            ]
            + [{"name": LOAD, "count": 1, "scope": "machine"}],
        }
        self._listen()
        self.silence.start(self.run.time.now())
        self.t_hello = self.run.time.now()
        self.link.send(self.hello)
        waits = "Warden's welcome"
        answered = False
        while True:
            try:
                kind, link, m = r.time.get(r.q, min(1.0, self.silence.every))
            except queue.Empty:
                over = self.pulse() or r.wait_over(waits)
                if over:
                    return over
                continue
            if kind == "stop":  # a `stop` line on Drover's standard input
                return r.stopped_before()
            if kind == "moved":
                if not self.arrived(m):
                    r.lost = True
                    return "Warden was lost before the job began"
                continue
            if m is None:
                if not self.gone(link):
                    continue
                r.lost = True
                # One that had said the job waits had taken it: its end is the job's.
                self.look_again = not answered and self._went()
                return "Warden was lost before the job began"
            answered = True
            self.heard()
            t = m.get("t")
            if t == "moving":
                self.leave()
                continue
            if t == "welcome":
                self.t_welcome, self.returning = r.time.now(), False
                self._who_looks(m)
                self.waits_now(None)
                self.job_id, r.width = m.get("id"), m.get("budget", r.width)
                self.shared = m.get("lanes", r.width)
                self.block = bool(self.fixed) and not m.get("width")
                if self.fixed and not self.block:
                    r.width = min(self.fixed, self.shared)
                # Services this job shares that were started from a declaration differing
                # from its own: [{"name", "differs": [fields], "env": what it started with}].
                # Kept and not used yet (owner, 2026-12-04).
                self.services_differ = m.get("services") or []
                r.default_wall = m.get("wall")  # kept if another Warden takes over
                self.more_ports = m.get("more_ports") is True
                self.leases = m.get("leases") is True
                # Warden 0.20.0 does not take `sated`; no Warden before 0.20 is provided for
                # (owner, 2026-12-18).
                self.sated_ok = bool(m.get("sated"))
                # Its units' expected times from Warden's history, which come first for the
                # chains.
                times = m.get("times") if isinstance(m.get("times"), dict) else {}
                r.times = {
                    n: float(t)
                    for n, t in times.items()
                    if isinstance(t, (int, float)) and not isinstance(t, bool) and t >= 0
                }
                r.chains_stale = True
                self.temp_warden = bool(m.get("temp")) and os.path.normcase(
                    m["temp"]
                ) == os.path.normcase(r.jobdir)
                wanted = sum(c for _, c in r.ports_wanted())
                if wanted:
                    got = [x for x in m.get("ports") or [] if isinstance(x, int)]
                    if len(got) != wanted:
                        return "Warden gave %d port(s), and %d were asked for" % (len(got), wanted)
                    r.deal_ports(got)
                return None
            if t == "waiting":
                self.waits_now((m.get("for"), m.get("holder")))
            if t == "waiting" and m.get("why"):
                waits = "%s: %s" % (m.get("for"), m["why"])
                r.say("waiting for %s" % waits)
            elif t == "waiting":
                waits = "%s, held by %s" % (m.get("for"), m.get("holder") or "another job")
                r.say(
                    "waiting: %s is held by %s" % (m.get("for"), m.get("holder") or "another job")
                )
            elif t == "no":
                if m.get("why") == "busy":
                    return "%s is held by %s" % (m.get("for"), m.get("holder") or "another job")
                self.look_again = self._went()
                return "Warden refused the job: %s" % m.get("why")
            elif t == "stop":
                return r.stopped_before(bool(m.get("now")), WARDEN_STOP)

    def _who_looks(self, welcome):
        """The Warden of this `welcome` looks for launchers, or this process goes on doing so."""
        if welcome.get("launchers") is True:
            KEEPER.rely(self)
        else:
            KEEPER.rely_no_more(self)

    def _went(self):
        """Whether the Warden this run found is stopping, or has gone, though it was not when the
        run looked: it was asked to stop between that look and this job's `hello` (review of
        0.21.2, DS-1). It is asked, and its refusal not read, so that a Warden of any release
        will do."""
        if not self.may_look_again:
            return False
        link = Link.connect(self.pipe)
        if link is None:
            return True
        try:
            state = link.ask({"t": "watch", "once": True}) or {}
        finally:
            link.close()
        return bool(state.get("draining")) or state.get("pid") != self.pid

    # ------------------------------------------------------------------ to another Warden

    def _listen(self):
        """What this link's Warden says goes to the job's queue, with the link it came on."""
        link, q = self.link, self.run.q
        link.listen(lambda m: q.put(("warden", link, m)))

    def leave(self):
        """Another Warden takes over from this job's, which has said `moving` and says nothing
        more: what waits to be said is said, the connection is closed, and the job looks for the
        other on the same pipe. What runs goes on. Nothing is on offer any more, anywhere."""
        r = self.run
        KEEPER.rely_no_more(self)  # until another says that it looks
        self.say_done()
        self.moving = self.looked = r.time.now()
        if not self.returning:
            self.left_at = self.moving
            r.say("drover: Warden is being replaced: what runs goes on, and nothing new starts yet")
        self.returning = False
        for x in self.offers.values():
            if isinstance(x, BUILDS):
                continue
            x.k, x.first = None, []
        self.offers = {}
        self.again = [(js, len(js.offered)) for js in r.builds if js.offered]
        for js in r.builds:
            js.offered.clear()
            # The other says anew whether lanes are wanted, and with the first such word drops the
            # offers that stand: Drover drops them only where it did not know.
            js.sparing = False
        self.lacks = 0
        link, link.left = self.link, True
        link.close()
        link.lost = True  # what is said from here on is said to nobody
        threading.Thread(
            target=self._seek, args=(r.q, self.pipe), name="drover-moves", daemon=True
        ).start()

    @staticmethod
    def _seek(q, pipe):
        """Look for whoever listens, and post the connection; None after `MOVE_END`."""
        until = time.monotonic() + MOVE_END
        while time.monotonic() < until:
            time.sleep(MOVE_LOOK)
            link = Link.connect(pipe)
            if link is not None:
                q.put(("moved", None, link))
                return
        q.put(("moved", None, None))

    def arrived(self, link):
        """The job has a connection again, to the Warden that took over or to its own, which has
        gone back on it: it says `hello`, with what it holds if it had begun. False if there is
        none to be had."""
        r = self.run
        if link is None:
            return False
        now = r.time.now()
        # What has ended since `moving` is still held, and among the grants: its `done`s are
        # said once the job is welcomed (`back`), so that the Warden that has it records them.
        self.link = link
        self._listen()
        self.silence.start(now)
        self.stuck.said, self.stuck.since = False, None
        hello = dict(self.hello, age=round(max(0.0, now - self.t_hello), 3))
        if self.t_welcome is not None:
            hello["resume"] = {
                "id": self.job_id,
                "since": round(max(0.0, now - self.t_welcome), 3),
                "grants": self._grants(now),
                "ports": r.ports_held(),
                "done": self.n_done,
                "cpu": self.cpu,
            }
        link.send(hello)
        self.returning, self.moving = True, None
        if self.t_welcome is None:
            return True
        # All of it anew: the other Warden knows none of it. It comes after the `hello`, on one
        # pipe, so it is read once the job is there.
        self.told = True
        for p in r.procs:
            p.told = False
        for js, n in self.again:
            if not js.closed:
                self.offer_tokens(js, n)
        for js in r.builds:
            if js.sated is not None:
                self.say_sated(js, js.sated)
        if r.stops:
            link.send({"t": "stopping", "now": r.stops > 1})
        return True

    def _grants(self, now):
        """What the job holds, as its offers said it, with the lanes it got and how long it has
        had them."""
        of = {k: n for n, g in self.held.items() for k in g.first}
        return [
            dict(
                g.item,
                k=k,
                got=g.w,
                ran=round(max(0.0, now - g.t), 3),
                **({"with": of[k]} if k in of else {}),
            )
            for k, g in self.held.items()
        ]

    def gone(self, link):
        """A connection has ended. True if it was the job's Warden, and that is lost. One that was
        left is none of it; and one that ends before the job is welcomed on it was that of the
        Warden that leaves, met once more: the job looks again."""
        if link is not None and (link is not self.link or link.left):
            return False
        if self.returning:
            self.leave()
            return False
        KEEPER.rely_no_more(self)
        return True

    def back(self, m):
        """The `welcome` of the Warden that took over."""
        r = self.run
        self.returning = False
        self._who_looks(m)
        self.sated_ok = bool(m.get("sated"))
        self.more_ports = m.get("more_ports") is True
        self.leases = m.get("leases") is True
        unsaid, self.unsaid = self.unsaid, []
        for msg in unsaid:
            self.link.send(msg)
        r.desktops.again()
        for number, n in r.asked.unanswered():
            self.ask_ports(number, n)  # the one before did not answer, or nobody was asked
        n = m.get("lanes")
        if isinstance(n, int) and not isinstance(n, bool) and n >= 1:
            self.shared, r.width = n, min(n, self.fixed or n)
        r.say(
            "drover: another Warden has taken over, after %.1f s: the job goes on as %s"
            % (r.time.now() - self.left_at, m.get("id"))
        )
        self.say_done()  # what ended while there was none

    def dispatch(self):
        """Offer Warden what could start this instant, and take back what no longer could.
        Then say which units are done."""
        if self.moving is not None:
            return
        try:
            self.say_units()
            self.offer()
        finally:
            self.say_done()

    def say_units(self):
        """Tell Warden what the job has to run, for its picture of the queue: a process's
        units once, when it has listed, as listed; and what Warden cannot see, the units that
        will never be offered and the processes that will never list. Drover reckons nothing
        here, and Warden works out the rest (topics/monitor-api.md section 6)."""
        r = self.run
        gone = []
        for p in r.procs:
            if p.told or not p.selected:
                continue
            if p.plain or p.listed:
                p.told = True
                mine = [
                    u
                    for u in ([p.unit] if p.plain else p.units)
                    if u.selected and (not u.final or self.told)
                ]
                items = []
                for u in mine:
                    u.told = True
                    item = {"unit": u.key, "w": u.w}
                    if u.final:  # of a job that has come from another Warden
                        item["over"] = u.result or "dropped"
                    if u.spec.expect is not None:
                        item["expect"] = u.spec.expect
                    needs = [[n, m] for n, m in u.reqs if n not in self.job_held]
                    if needs:
                        item["needs"] = needs
                    if u.spec.after:
                        item["after"] = u.spec.after
                    items.append(item)
                for i in range(0, max(1, len(items)), UNITS_AT_ONCE):
                    part = {"t": "units", "process": p.name, "units": items[i : i + UNITS_AT_ONCE]}
                    if i + UNITS_AT_ONCE < len(items):
                        part["more"] = True
                    self.link.send(part)
            elif p.state in ("blocked", "done"):
                p.told = True
                gone.append(p)
        for p in gone:
            self.link.send({"t": "drop", "processes": [p.name], "why": p.why or "it did not list"})
        # The units made final since the last look, and not every unit (RU12), in the order of
        # `_all_units`: by process in the job file's order, then as listed.
        final = r.index.final_since()
        if final:
            order = {id(p): i for i, p in enumerate(r.procs)}
            final.sort(key=lambda u: (order[id(u.owner)], u.seq))
        dropped = {}
        for u in final:
            if u.told and u.final and not u.dropped and not u.granted_done:
                u.dropped = True
                dropped.setdefault(u.why or u.result or "not run", []).append(u.key)
        for why, keys in dropped.items():
            self.link.send({"t": "drop", "units": keys, "why": why})

    def on_message(self, m):
        r = self.run
        t, k = m.get("t"), m.get("k")
        if t == "moving":
            return self.leave()
        if t == "welcome":
            return self.back(m)
        if t in ("leased", "released", "unleased") or (t == "no" and "code" in m):
            return r.desktops.on_message(m)
        if t == "no" and k is None and self.returning:
            r.say("drover: the Warden that took over does not take this job: %s" % m.get("why"))
            r.lost = True
            return
        if t == "level":
            return r.builds.on_level(m, self.run.time.now())
        if t == "block":  # from a Warden before 0.22
            r.say("drover: has its %s lanes" % m.get("lanes"))
            r.clock.block = True
            return
        if t == "waiting":
            # What the job waits for with nothing running, and who holds it (since 0.7.0), and
            # why where Warden says (the brake: the review of 0.29.0, DE-1's rest).
            self.waits_now((m.get("for"), m.get("holder"), m.get("why")))
            return
        if t == "stop":
            # `drover stop` through Warden: as a `stop` line on Drover's standard input.
            r.on_stop(bool(m.get("now")), WARDEN_STOP)
            return
        if t == "launcher":
            KEEPER.hear(m.get("pid"), m.get("parent"))
            return
        if t == "lacks":
            self.lacks = m.get("lanes") or 0
            return
        if t == "ports":  # the answer to `ask_ports`
            r.asked.answer(m.get("a"), m.get("ports"), m.get("why"))
            return
        if t == "budget":
            # Warden's budget was changed while the job runs (since release 0.5.1). A job that
            # has a block is not told.
            n = m.get("n")
            ok = isinstance(n, int) and not isinstance(n, bool) and n >= 1
            if ok and not self.block and n != self.shared:
                r.say("drover: Warden's budget is now %d lanes, was %d" % (n, self.shared))
                self.shared, r.width = n, min(n, self.fixed or n)
            return
        if t == "service":
            # A service the job holds has ended by itself. The job goes on: what needs the
            # service will say so by failing.
            text = "%s, while this job held it" % (
                m.get("why") or "service %s ended" % m.get("name")
            )
            r.warnings.append(text)
            r.say("drover: " + text)
            return
        self.on_grant(m)

    def say_stuck(self):
        """Say `stuck` to Warden when nothing of the job runs and nothing of it can start but
        by the grant of a unit on offer, and `unstuck` when that is over. Whether those units
        wait for a resource, and who holds it, is Warden's to know: it looks for a cycle of
        such jobs, and refuses the units of the job that closed one."""
        r = self.run
        if not self.link or self.job_id is None or self.moving is not None:
            return
        idle = (
            r.used == 0
            and not r.builds
            and any(not isinstance(u, BUILDS) for u in self.offers.values())
            and not any(not c.gone and not c.listed for p in r.procs for c in p.copies)
        )
        word = self.stuck.look(self.run.time.now(), idle)
        if word:
            self.link.send({"t": word})

    def heard(self):
        """Warden has sent something: it is not silent."""
        r = self.run
        said = self.silence.heard_at(self.run.time.now())
        if said:
            r.say(said.text)
            r.trace("  Warden answers again")

    def pulse(self):
        """Ping Warden when it is time, and measure its silence (`Silence`). Called from the
        main loop when everything Warden has sent was read, so that Drover's own delay is not
        taken for Warden's. Returns why the job is ended once the silence has lasted
        SILENT_END."""
        r = self.run
        if not self.link:
            return None
        if self.moving is not None:
            now = r.time.now()
            step, self.looked = now - self.looked, now
            r.clock.hold(step)  # no waiting of the job's own
            if now - self.left_at > MOVE_END:
                r.lost = True
                return "no Warden has taken over within %g s" % MOVE_END
            return None
        out = self.silence.look(self.run.time.now())
        if out.gap:
            # Drover itself did not run (a debugger, sleep and resume): the count of Warden's
            # silence and of a start's time to list begin anew, and the wait clock leaves the
            # gap out.
            for p in r.procs:
                for c in p.copies:
                    if not c.gone and not c.listed and c.t0 is not None:
                        c.t0 += out.gap
        r.clock.hold(out.hold)
        if out.ping:
            # With it what runs has used so far: `done` says a unit's only as it ends, and a job
            # of one long unit was shown with no CPU time (the owner, 2026-12-30).
            used = r.cpu.by_grant(r.flight.values())
            self.link.send(dict({"t": "ping", "key": out.ping}, **({"cpu": used} if used else {})))
        if out.end:
            r.lost = True
            return out.end
        if out.say:
            r.say(out.say)
            r.trace("  Warden is silent")
        return None

    def waits_now(self, waits):
        """What the job waits for has changed, by Warden's word."""
        r = self.run
        r.clock.told(waits, self.run.time.now())
