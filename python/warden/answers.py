"""The answers about what ran (spec/monitor.md section 8): a request for a stretch of time, its
records sent in parts, each when the one before is written, so that a long answer holds up
nothing; and a thread that works out the `lanes` answers and those that need the disk.

Whoever is connected may ask, a monitor or not. This module decides nothing: `past.py` keeps the
record in memory, `store.py` on disk.
"""

import itertools
import queue
import threading

from . import past as history
from . import store as storing
from .clock import Clock


class Found:
    """An answer about the past that another thread worked out, for the loop to send."""

    def __init__(self, head, recs):
        self.head, self.recs = head, recs


class Answers:
    """`past` is the record in memory, `store` the one on disk or None, `conns` Warden's
    connections, and `post((conn, Found))` hands the loop an answer the thread worked out."""

    def __init__(self, past, store, conns, post, clock=None):
        self.past, self.store, self.conns, self.post = past, store, conns, post
        self.clock = clock or Clock()  # Warden's (`clock.py`)
        self.asked = {}  # connection -> [[the answer's head, its records, sent]]
        self.finding = {}  # connection -> how many of its requests are there
        self._sums = None  # the requests for the thread that works them out

    def busy(self):
        """Some answer is not sent whole: its next part is due soon."""
        return bool(self.asked)

    def connections(self):
        """The connections that have an answer under way."""
        return set(self.asked) | set(self.finding)

    def forget(self, conn):
        """The connection is over: what it asked is not sent."""
        self.asked.pop(conn, None)
        self.finding.pop(conn, None)

    def stop(self):
        if self._sums is not None:
            self._sums.put(None)

    def ask(self, conn, msg):
        """A request for what ran in a stretch of time: `units`, each record; or `lanes`, the
        lanes in use by job, in steps; or `causes`, the snapshots of what kept the machine busy
        while the brake was on."""
        key, what = msg.get("key"), msg.get("what")
        # What is on disk is only for who asks for it: the ids of an earlier Warden's jobs
        # are this one's too, and a monitor from before version 0.15 would mix them up.
        earlier = msg.get("earlier") is True

        def number(v):
            return isinstance(v, (int, float)) and not isinstance(v, bool)

        start, end = msg.get("from"), msg.get("to")
        why = None
        if what not in ("units", "lanes", "causes"):
            why = "`what` is `units`, `lanes` or `causes`, not %r" % (what,)
        elif not all(v is None or number(v) for v in (start, end)):
            why = "`from` and `to` are seconds since 1970"
        elif earlier and start is None:
            why = "with `earlier`, `from` is to be given"
        elif (
            what == "units"
            and len(self.asked.get(conn, ())) + self.finding.get(conn, 0) >= history.ASKED
        ):
            why = "%d answers are not yet sent to this connection" % history.ASKED
        if why:
            self.conns.send(conn, {"t": "no", "key": key, "why": why}, keep=True)
            return
        now = self.clock.at()
        self.past.prune(now)
        start = self.past.since if start is None else float(start)
        end = now if end is None else min(float(end), now)
        head = {
            "t": "history",
            "key": key,
            "what": what,
            "from": start,
            "to": end,
            "since": self.past.since,
        }
        earlier = earlier and self.store is not None and self.store.warden is not None
        if what == "causes":
            head["causes"] = [c for c in self.past.causes if start <= c["at"] <= end]
            head["causes"] = head["causes"][-history.CAUSES :]
            if not earlier:
                self.conns.send(conn, head, keep=True)
                return
        if what == "lanes" or earlier:
            # Worked out on a thread of its own, from the records as they are now: over two
            # full hours it is a third of a second's work, and a disk may be slow. No `go`
            # waits for it.
            if self._sums is None:
                self._sums = queue.Queue()
                threading.Thread(target=self._find, daemon=True).start()
            if what == "units":
                self.finding[conn] = self.finding.get(conn, 0) + 1
            self._sums.put(
                (
                    conn,
                    head,
                    self.past.units(start, end),
                    list(self.past.levels),
                    msg.get("step"),
                    now,
                    earlier,
                    {k: dict(v) for k, v in self.past.jobs.items()},
                )
            )
            return
        recs = self.past.units(start, end)
        self._about(head, recs, self.past.levels, self.past.rows(recs))
        self.asked.setdefault(conn, []).append([head, recs, 0])
        self.parts()

    @staticmethod
    def _about(head, recs, levels, jobs):
        """What a `units` answer says beside its records, in its first part (spec/monitor.md
        section 8a): the budget's levels over the stretch, the brake's changes and the
        machine's load over it, and the rows of the jobs."""
        head["levels"] = history.levels_in(levels, head["from"], head["to"])
        head["brakes"] = history.brakes_in(levels, head["from"], head["to"])
        head["busy"] = history.busy_in(levels, head["from"], head["to"])
        head["jobs"] = jobs

    def found(self, conn, msg):
        """The thread's `units` answer has come to the loop: it is sent in parts."""
        if conn in self.finding:
            self.finding[conn] -= 1
            if msg.head is None:
                return  # it was refused, and is said to be
            self.asked.setdefault(conn, []).append([msg.head, msg.recs, 0])
            self.parts()

    def _find(self):
        """The thread that works out the `lanes` answers and those that need the disk, one
        after another."""
        while True:
            asked = self._sums.get()
            if asked is None:
                return  # Warden stops
            conn, head, recs, levels, step, now, earlier, rows = asked
            try:
                if head["what"] == "causes":
                    self.conns.send(conn, self._earlier_causes(head, now), keep=True)
                    continue
                if earlier:
                    recs, levels = (
                        self._earlier if head["what"] == "units" else self._earlier_lanes
                    )(head, recs, levels, now)
                if head["what"] == "units":
                    self._about(head, recs, levels, self._rows(recs, rows))
                    self.post((conn, Found(head, recs)))
                    continue
                got = history.lanes(recs, levels, head["from"], head["to"], step, now)
            except Exception as e:  # no request ends this thread, or Warden
                self.conns.send(
                    conn,
                    {
                        "t": "no",
                        "key": head["key"],
                        "why": str(e)
                        if isinstance(e, storing.TooMany)
                        else "it could not be worked out: %s" % e,
                    },
                    keep=True,
                )
                if head["what"] == "units":
                    self.post((conn, Found(None, None)))
                continue
            self.conns.send(conn, dict(head, **got), keep=True)

    def _earlier(self, head, recs, levels, now):
        """The records in memory and those on disk before them, and so the budget's levels.
        A file that cannot be read leaves what is in memory."""
        try:
            old, was, since = storing.read(
                self.store.path,
                head["from"],
                head["to"],
                self.store.warden,
                head["since"],
                self.store.days,
                now,
            )
        except (storing.sqlite3.Error, OSError):
            return recs, levels
        if since is not None:
            head["since"] = min(since, head["since"])
        recs, levels = self._own(recs, levels)
        here = {(r.get("job"), r.get("k")) for r in recs if "k" in r}
        old = [r for r in old if "warden" in r or "k" not in r or (r["job"], r["k"]) not in here]
        ended = sorted(old + [r for r in recs if r["to"] is not None], key=lambda r: r["to"])
        first = levels[0][0] if levels else float("inf")
        return (
            ended + [r for r in recs if r["to"] is None],
            [v for v in was if v[0] < first] + levels,
        )

    def _earlier_causes(self, head, now):
        """The snapshots on disk before those in memory. A file that cannot be read leaves what is
        in memory."""
        try:
            old, since = storing.causes(
                self.store.path,
                head["from"],
                head["to"],
                self.store.warden,
                head["since"],
                history.CAUSES,
                self.store.days,
                now,
            )
        except (storing.sqlite3.Error, OSError):
            return head
        if since is not None:
            head["since"] = min(since, head["since"])
        # An earlier Warden's of the last two hours are in memory too, and all of them on disk.
        own = [c for c in head["causes"] if "warden" not in c]
        head["causes"] = (old + own)[-history.CAUSES :]
        return head

    def _rows(self, recs, rows):
        """The rows of the jobs of `recs`: from what the record in memory had when the request
        came (`rows`), and from the file for an earlier Warden's job it had none of. A file
        that cannot be read leaves those out."""
        keys = {
            (r["warden"], r["job"])
            for r in recs
            if "warden" in r and "job" in r and (r["warden"], r["job"]) not in rows
        }
        more = {}
        if keys and self.store is not None:
            try:
                more = storing.jobs(self.store.path, keys)
            except (storing.sqlite3.Error, OSError):
                pass
        return history.rows(rows, recs, more)

    def _own(self, recs, levels):
        """Of what is in memory, this Warden's own: what an earlier one left there at the start
        (`Past.load`) is read from the file with the rest of it."""
        return (
            [r for r in recs if "warden" not in r],
            [v for v in levels if v[0] >= self.past.began],
        )

    def _earlier_lanes(self, head, recs, levels, now):
        """The same for the lanes in use, with no limit on how many records there are: they are
        added up as they come from the file."""
        try:
            old, was, since = storing.held(
                self.store.path,
                head["from"],
                head["to"],
                self.store.warden,
                head["since"],
                self.store.days,
                now,
            )
        except (storing.sqlite3.Error, OSError):
            return recs, levels
        if since is not None:
            head["since"] = min(since, head["since"])
        recs, levels = self._own(recs, levels)
        here = {(r.get("job"), r.get("k")) for r in recs if "k" in r}
        first = levels[0][0] if levels else float("inf")
        return (
            itertools.chain(
                (r for r in old if "warden" in r or "k" not in r or (r["job"], r["k"]) not in here),
                recs,
            ),
            [v for v in was if v[0] < first] + levels,
        )

    def parts(self):
        """Send the next part of each answer whose connection has nothing unwritten."""
        for conn, answers in list(self.asked.items()):
            waiting = self.conns.waiting(conn)
            if waiting is None:
                del self.asked[conn]
                continue
            if waiting:
                continue
            head, recs, sent = answers[0]
            answers[0][2] = sent + history.PART
            more = answers[0][2] < len(recs)
            if sent:  # the levels and the jobs' rows come in the first part alone
                head = {
                    k: v for k, v in head.items() if k not in ("levels", "brakes", "busy", "jobs")
                }
            self.conns.send(
                conn,
                dict(
                    head, units=recs[sent : sent + history.PART], **({"more": True} if more else {})
                ),
                keep=True,
            )
            if not more:
                del answers[0]
                if not answers:
                    del self.asked[conn]
