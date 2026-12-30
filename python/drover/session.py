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

WARDEN_STOP = "through Warden"  # how a stop came that `drover stop` asked for

LOAD = jobfile.LOAD  # system load: Warden's own resource (topics/system-load.md)
UNITS_AT_ONCE = 500  # the most units one `units` message names to Warden
MOVE_END = 60.0  # seconds a job looks for the Warden that takes over from its own
MOVE_LOOK = 0.1  # seconds between two looks for it
LAST_WORD = 5.0  # seconds a job that has ended waits for it, to say which units are done


class Grant:
    """One grant of Warden's, as `Session.held` keeps it: `item`, what the offer said; `w`, the
    lanes granted; `t`, when its `go` was read; and for a ninja build's unit `first`, the numbers
    of the tokens offered with it, which end with it whichever way they were granted."""

    def __init__(self, item, w, t, first=()):
        self.item, self.w, self.t, self.first = item, w, t, frozenset(first)


def claude_session():
    """{"session": id} by the variable Claude Code gives whatever it starts, or {}."""
    ident = os.environ.get("CLAUDE_CODE_SESSION_ID")
    return {"session": ident} if ident and len(ident) <= 200 else {}


class Session:
    """The state and the steps of a run under Warden."""

    def __init__(self, run, silence, stuck):
        self.run = run
        self.link = None  # the connection to Warden, if this job runs under one
        self.job_id = None
        self.pipe = self.pid = None  # where Warden was found, and which process it was
        self.may_look_again = False  # a Warden that goes before it takes the job is no loss
        self.look_again = False  # it went so: the run looks for a Warden anew
        self.fixed = None  # the width asked for (`--width N`)
        self.block = False  # it is a block of exactly N, as a Warden before 0.22 gives it
        self.shared = None  # the lanes Warden shares, as last told
        self.offers = {}  # the number of an offer -> its Unit, or a build for a token
        self.dones = []  # `done` messages that wait for the pass's offers
        # All that the job holds of Warden's but what it holds for its whole run: the number of
        # each grant -> its Grant, from its `go` until Warden is told that it is over. That may be
        # well after the unit's end, where its copy leaves (topics/replace-under-jobs.md section 6).
        self.held = {}
        # Another Warden takes over from this job's (topics/replace-under-jobs.md): since when it
        # looks for that one, None while it does not; and whether it has said what it holds and is
        # not welcomed yet. `told`: it has been so once, and tells the new one of all its units.
        self.moving = None
        self.left_at = None  # when it left the one it had, however often it looks
        self.returning = False
        self.told = False
        self.hello = None  # the `hello` it said
        self.t_hello = self.t_welcome = None
        self.n_done, self.cpu = 0, None  # the units it has said `done` for, and their CPU seconds
        self.again = []  # [(a build, how many tokens it had on offer)], to be offered again
        self.looked = None  # when `pulse` last saw that it moves
        self.next_k = 0
        self.job_held = set()  # resources the job holds for its whole run, by Warden's grant
        self.lacks = 0  # lanes its `timing` units wait for alone, as Warden says it
        self.temp_name = None  # the job's folder under Warden's root, by its name
        self.temp_warden = False  # Warden has the job's folder, and removes it
        self.services_differ = []  # what `welcome` said of shared services that differ
        self.sated_ok = False  # it takes a build's `sated` (since release 0.20.1)
        # Warden's silence (design-server 8.1): a ping every `silence.every` seconds from the
        # main loop, and the time since Warden last sent anything at all.
        self.silence = silence
        # The cycle check (design-server 5): Warden is told when nothing of the job runs and
        # nothing of it can start but by the grant of a unit on offer, and when that is over.
        self.stuck = stuck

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

    # ------------------------------------------------------------------ the runner's interface
    # The same as `Alone`'s: `Runner.way` is one or the other.

    warden = True  # Warden grants the lanes, and a build's tokens
    bears_late = False  # a build's tokens came with its `go`: its process starts now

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
                "ports": [port for ports in r.ports.values() for port in ports],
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
        n = m.get("lanes")
        if isinstance(n, int) and not isinstance(n, bool) and n >= 1:
            self.shared, r.width = n, min(n, self.fixed or n)
        r.say(
            "drover: another Warden has taken over, after %.1f s: the job goes on as %s"
            % (r.time.now() - self.left_at, m.get("id"))
        )
        self.say_done()  # what ended while there was none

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
        )
        # One of priority `timing` may wait for what no build can give: the limit on such lanes,
        # or system load. Warden says when it waits for lanes alone (since release 0.17.3).
        short += min(
            self.lacks,
            sum(u.w for u in self.offers.values() if not isinstance(u, BUILDS) and u.timing),
        )
        r.builds.own_units_first(self.run.time.now(), short)

    def on_message(self, m):
        r = self.run
        t, k = m.get("t"), m.get("k")
        if t == "moving":
            return self.leave()
        if t == "welcome":
            return self.back(m)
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
