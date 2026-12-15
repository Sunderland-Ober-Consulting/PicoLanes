"""The monitors whose watch stays open (spec/monitor.md; `watch.py` has the rules): each is sent
the state once, then what changed, in batches. While there is one, `said` is the state as Warden
last said it and `events` what has happened since some monitor was last sent a batch; with none,
nothing is kept. A monitor is no job.

This module decides nothing: the server says what happened, and `state()` what is.
"""

from . import watch as watching
from .clock import Clock

NEVER = float("-inf")  # a time before any the clock gives


class Monitors:
    """`state()` gives Warden's state now; `conns` are its connections (`connections.py`)."""

    def __init__(self, state, conns, clock=None):
        self.state, self.conns = state, conns
        self.clock = clock or Clock()  # Warden's (`clock.py`)
        self.watchers = {}  # connection -> Watcher
        self.events = []  # the events not yet sent to every monitor, in order
        self.base = 0  # the number of the first of them
        self.said = None  # the state as last said
        # When it was worked out. Long ago at first: Warden's clock begins at 0 (`clock.py`).
        self.t_said = NEVER
        self.gone = {}  # a job that went since then -> how, for its last event

    def watch(self, conn, msg):
        """A request for the state. With `once`, or with no version, it is answered and that
        is all. With a version of spec/monitor.md the watch stays open: the state now, with
        a number, and from then on what changes, in batches."""
        v = msg.get("v")
        if msg.get("once") or v is None:
            self.conns.send(conn, self.state())
            return
        if v not in watching.SPEAKS:
            self.conns.send(
                conn,
                {
                    "t": "no",
                    "why": "this Warden speaks version %s of the "
                    "monitor's messages, not %s" % (", ".join(watching.SPEAKS), v),
                    "speaks": list(watching.SPEAKS),
                },
            )
            return
        w = self.watchers.get(conn)
        if w is None:
            w = self.watchers[conn] = watching.Watcher(0.0, 0, 0.0)
        w.every = watching.every(msg.get("every"))
        self.fresh(conn, w)

    def unwatch(self, conn):
        """The connection is over, or is ended: if it watched, it does so no more."""
        if self.watchers.pop(conn, None) is not None and not self.watchers:
            self.events, self.said = [], None  # nobody watches: nothing is kept
            self.gone.clear()

    def forget(self):
        """What was said may be wrong: it is not kept (the watchers are dropped as well)."""
        self.events, self.said = [], None

    def fresh(self, conn, w):
        """Send a monitor the state now; what it is sent next begins there."""
        self.levels()
        w.pos, w.t_sent = self.base + len(self.events), self.clock.now()
        w.seq += 1
        self.conns.send(conn, dict(self.said, seq=w.seq, every=w.every))

    def emit(self, e, **members):
        """Something happened that a difference of two states would lose. `at` is when, if
        the caller has the moment; else it is now."""
        if self.watchers:
            at = members.pop("at", None)
            self.events.append(dict(members, e=e, at=self.clock.at() if at is None else at))

    def went(self, job, how, **more):
        """A job went: how, and `more` of it, for its last event, if anyone watches."""
        if self.watchers:
            self.gone[job] = dict({"gone": how}, **more)

    def joined(self, job, entry):
        """A job came: `entry()` gives its entry in the state, which is said as it happens,
        since a job may come and go between two looks at the state. Worked out only if
        anyone watches."""
        if self.watchers and self.said is not None:
            entry = entry()
            self.said["jobs"].append(entry)
            self.emit("job", job=job, **entry)

    def levels(self):
        """Bring what was said up to the state now: the difference becomes events."""
        new = self.state()
        if self.said is not None:
            for ev in watching.diff(self.said, new, self.gone):
                ev["at"] = new["at"]
                self.events.append(ev)
        self.gone.clear()
        self.said, self.t_said = new, self.clock.now()

    def batches(self):
        """Send each monitor that is due what has happened since its last batch, and nothing
        if nothing has. One that has not read several messages gets one fresh state in
        their place."""
        if not self.watchers:
            return
        now = self.clock.now()
        due = [(c, w) for c, w in self.watchers.items() if now - w.t_sent >= w.every]
        if not due:
            return
        if now - self.t_said >= watching.LEAST:
            self.levels()
        for conn, w in due:
            waiting = self.conns.waiting(conn)
            if waiting is not None and waiting > watching.BEHIND:
                self.conns.clear(conn)
                self.fresh(conn, w)
                continue
            end = self.base + len(self.events)
            if w.pos >= end:
                continue
            w.seq += 1
            self.conns.send(
                conn,
                {
                    "t": "events",
                    "seq": w.seq,
                    "at": self.clock.at(),
                    "events": watching.squeeze(self.events[w.pos - self.base :]),
                },
            )
            w.pos, w.t_sent = end, now
        low = min(w.pos for w in self.watchers.values())
        del self.events[: low - self.base]
        self.base = low

    def patience(self, most):
        """How long the loop may wait for a message: `most`, or less if a monitor has
        something to be sent before that."""
        if not self.watchers or not self.events:
            return most
        now, end = self.clock.now(), self.base + len(self.events)
        waits = [w.every - (now - w.t_sent) for w in self.watchers.values() if w.pos < end]
        return min([most] + [max(0.01, t) for t in waits])

    def farewell(self):
        """Warden is about to exit: each monitor is sent what it has not been, and that."""
        if not self.watchers:
            return
        self.levels()
        self.emit("warden", exiting=True)
        for w in self.watchers.values():
            w.t_sent = NEVER  # each is due now, however young Warden is
        self.t_said = self.clock.now()
        self.batches()
