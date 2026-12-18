"""A monitor of Warden: its state, kept up to date by what Warden pushes (spec/monitor.md).

`python -m drover status --watch` is this, printed as text. It tracks nothing itself: it asks
once with a watch that stays open, holds the state Warden answers with, and applies each
event of each batch to it. Under a Warden that has no open watch (one from before version
0.12 of the text) it asks for the whole state again and again, as it always did.
"""

import copy
import json
import time

from .link import Link, _lanes

VERSION = "0.21"  # the version of spec/monitor.md this monitor asks for
KNOWS = (
    "0.12",
    "0.13",
    "0.14",
    "0.15",
    "0.16",
    "0.17",
    "0.20",
    "0.21",
)  # those it can do with, the newest last: a Warden that refuses
# the one asked for and speaks another of these is asked for that
EVERY = 0.25  # seconds between batches, as asked of Warden
ASK = 1.0  # seconds between requests under a Warden that has no open watch

UP = ("for", "silent", "not_reading")  # clocks that run up, and the one that runs down
DOWN = ("ends_in",)


def _rebase(entry, late):
    """An entry said `late` seconds after the state's own time, with its clocks as of then:
    set them back to the state's time, so that every clock of a state runs from one moment."""
    for k in UP:
        if isinstance(entry.get(k), (int, float)):
            entry[k] -= late
    for k in DOWN:
        if isinstance(entry.get(k), (int, float)):
            entry[k] += late
    return entry


def _held(units, ev):
    """A `queue` event's moves in the names that are held back: those in `out` leave; each
    run of `in` comes before the name it says, or at the end."""
    held = units.get("held") or []
    if ev.get("out"):
        out = set(ev["out"])
        held = [n for n in held if n not in out]
    for run in ev.get("in") or []:
        at = held.index(run["before"]) if run.get("before") in held else len(held)
        held[at:at] = run["units"]
    units["held"] = held


def apply(state, ev):
    """Change `state`, as Warden sent it, by one event of a batch (spec/monitor.md
    section 5). An event this monitor does not know, or one about a job it does not have,
    changes nothing. The event stays as it was sent, and the state shares nothing with it."""
    ev = copy.deepcopy(ev)
    e = ev.get("e")
    late = ev.get("at", state.get("at", 0.0)) - state.get("at", 0.0)
    members = {k: v for k, v in ev.items() if k not in ("e", "at", "job", "gone")}
    if e in ("lanes", "warden"):
        state.update(members)
        return
    if e == "service":
        services = state.setdefault("services", [])
        s = next((x for x in services if x.get("key") == ev.get("key")), None)
        if ev.get("gone"):
            if s is not None:
                services.remove(s)
        elif s is not None:
            s.update(_rebase(members, late))
        elif "name" in members:
            services.append(_rebase(members, late))
        return
    jobs = state.setdefault("jobs", [])
    j = next((x for x in jobs if x.get("id") == ev.get("job")), None)
    if e == "job":
        if "gone" in ev:
            if j is not None:
                jobs.remove(j)
        elif j is not None:
            j.update(_rebase(members, late))
        elif "id" in members:
            # A whole new entry: its grants' clocks are as of the event too.
            for g in members.get("grants") or []:
                if isinstance(g, dict):
                    _rebase(g, late)
            jobs.append(_rebase(members, late))
        return
    if j is None:
        return
    if e == "wait":
        j.update(members)
    elif e == "queue":
        units = members.pop("units", False)
        j.update(members)
        if units is None or (units and j.get("units") is None):
            j["units"] = units
        elif units:
            moved = {k: units.pop(k) for k in ("out", "in") if k in units}
            times = units.pop("times", None) or {}
            j["units"].update(units)
            _held(j["units"], moved)
            # The expected times that are new or have changed; `null` takes one away.
            had = j["units"].setdefault("times", {}) if times else {}
            for name, t in times.items():
                if t is None:
                    had.pop(name, None)
                else:
                    had[name] = t
    elif e in ("go", "token", "done", "void"):
        grants = [g for g in j.get("grants") or [] if g.get("k") != ev.get("k")]
        if e == "go":
            grants.append(
                {
                    "k": ev.get("k"),
                    "rows": ev.get("rows") or [],
                    "for": -late,
                    "unit": ev.get("unit"),
                    **{k: ev[k] for k in ("backstop", "priority") if k in ev},
                }
            )
        elif e == "token" and ev.get("on"):
            grants.append(
                {
                    "k": ev.get("k"),
                    "rows": ev.get("rows") or [],
                    "for": -late,
                    "token": ev.get("build"),
                }
            )
        j["grants"] = grants
        j["running"] = sorted(g["unit"] for g in grants if g.get("unit") is not None)


def aged(state, by):
    """A copy of the state with its clocks `by` seconds on, for showing."""
    state = json.loads(json.dumps(state))
    if isinstance(state.get("at"), (int, float)):
        state["at"] += by  # a job's expected end is a moment, and is shown from now

    def age(entry):
        for k in UP:
            if isinstance(entry.get(k), (int, float)):
                entry[k] += by
        for k in DOWN:
            if isinstance(entry.get(k), (int, float)):
                entry[k] = max(0.0, entry[k] - by)

    for j in state.get("jobs") or []:
        age(j)
        for g in j.get("grants") or []:
            age(g)
    for s in state.get("services") or []:
        age(s)
    return state


def history(pipe=None, what="units", start=None, end=None, step=None, timeout=10.0, earlier=False):
    """Ask Warden what ran between `start` and `end`, seconds since 1970 (spec/monitor.md
    section 8). The answer, with the records of all its parts in one; Warden's `no` if it
    refuses, as one from before version 0.13 of the text does; None with no Warden
    listening, or none that answers. `earlier` asks also for what Warden has on disk (since
    version 0.15 of the text): an older one does not look at that."""
    link = Link.connect(pipe)
    if link is None:
        return None
    ask = {"t": "history", "key": "h", "what": what}
    ask.update({k: v for k, v in (("from", start), ("to", end), ("step", step)) if v is not None})
    if earlier:
        ask["earlier"] = True
    out = None
    try:
        link.send(ask)
        while link.conn.poll(timeout):
            part = json.loads(link.conn.recv_bytes().decode("utf-8"))
            if part.get("t") == "no":
                return part
            if part.get("t") != "history" or part.get("key") != "h":
                continue
            if out is None:
                out = part
            else:
                out["units"] += part.get("units") or []
            if not part.pop("more", False):
                out.pop("more", None)
                return out
    except (EOFError, OSError, ValueError):
        pass
    finally:
        link.close()
    return None


def past_text(answer):
    """The records of a `units` answer as lines of text, in the order in which they began."""
    # With the date, once the stretch is longer than what its hours alone can tell apart.
    form = "%H:%M:%S" if answer["to"] - answer["from"] < 72000 else "%Y-%m-%d %H:%M:%S"

    def clock(t):
        return time.strftime(form, time.localtime(t))

    recs = sorted(answer.get("units") or [], key=lambda r: r["from"])
    out = [
        "warden: %d record(s) of what ran from %s to %s; Warden's record begins at %s"
        % (
            len(recs),
            clock(answer["from"]),
            clock(answer["to"]),
            time.strftime(
                "%Y-%m-%d %H:%M:%S" if time.time() - answer["since"] > 72000 else "%H:%M:%S",
                time.localtime(answer["since"]),
            ),
        )
    ]
    for r in recs:
        if "service" in r:
            who = "service %s" % r["service"]
        elif r.get("block"):
            who = "%s  %s  its block" % (r["job"], r["name"])
        elif "token" in r:
            who = "%s  %s  a lane more for %s" % (r["job"], r["name"], r["token"])
        else:
            who = "%s  %s  %s" % (r["job"], r["name"], r.get("unit"))
        if "warden" in r and "service" not in r:
            who += "  (an earlier Warden's)"
        if r["to"] is None:
            how = "runs"
        elif "unit" in r and r.get("end") == "done":
            how = "%.1f s  %s" % (r["to"] - r["from"], r.get("result"))
        else:
            how = "%.1f s  %s" % (
                r["to"] - r["from"],
                {
                    "void": "not used",
                    "gone": "ended with its job",
                    "lost": "was running when its Warden ended",
                    "over": "counted no more",
                }.get(r.get("end"), "ended"),
            )
        out.append("  %s  %s  (%s)  %s" % (clock(r["from"]), who, _lanes(r.get("rows") or []), how))
    return out


class Monitor:
    """One connection to Warden and the state it gives.

    `step` waits for what Warden sends and applies it. `state` is None with no Warden
    listening. `live` says that the watch is open: the state then changes only by Warden's
    batches; otherwise it is asked for again every `ASK` seconds."""

    def __init__(self, pipe=None, every=EVERY, ask=ASK, version=VERSION, knows=KNOWS):
        self.pipe, self.every, self.ask, self.version = pipe, every, ask, version
        self.asks, self.knows = version, knows  # the version asked of this Warden
        self.link = None
        self.state = None
        self.live = False
        self.seq = None
        self.refused = None  # why Warden would not open the watch, if it would not
        self.exiting = False  # Warden said that it is about to exit
        self.batches = 0  # how many batches were applied, for whoever counts
        self._at = 0.0  # this machine's clock when the state was as it says
        self._asked = 0.0  # when the state was last asked for
        self._waiting = False  # a state has been asked for and has not come

    def _request(self):
        if self.refused is None:
            self.link.send({"t": "watch", "v": self.asks, "every": self.every})
        else:
            self.link.send({"t": "watch", "once": True})
        self._asked, self._waiting = time.monotonic(), True

    def _lose(self):
        if self.link is not None:
            self.link.close()
        self.link, self.state, self.live, self.seq = None, None, False, None
        self._waiting = False

    def step(self, timeout=1.0):
        """Wait up to `timeout` seconds for a message of Warden's and apply it, and all that
        have come with it. True if the state may have changed."""
        if self.link is None:
            self.link = Link.connect(self.pipe)
            if self.link is None:
                time.sleep(timeout)
                return False
            self.exiting = False
            self.asks, self.refused = self.version, None  # another Warden may speak more
            self._request()
        elif not self.live and not self._waiting and time.monotonic() - self._asked >= self.ask:
            self._request()
        changed = False
        try:
            wait = (
                timeout
                if self.live or self._waiting
                else max(0.0, min(timeout, self.ask - (time.monotonic() - self._asked)))
            )
            while self.link.conn.poll(wait):
                wait = 0.0
                changed = (
                    self._on(json.loads(self.link.conn.recv_bytes().decode("utf-8"))) or changed
                )
        except (EOFError, OSError, ValueError):
            self._lose()
            return True
        return changed

    def _on(self, msg):
        t = msg.get("t") if isinstance(msg, dict) else None
        if t == "state":
            self.state, self._waiting = msg, False
            at = msg.get("at")
            self._at = at if isinstance(at, (int, float)) else time.time()
            self.live = "seq" in msg
            self.seq = msg.get("seq")
            return True
        if t == "no":
            # Warden does not speak the version asked for. If it speaks an older one that
            # this monitor knows, the watch is asked for in that; else the state is asked
            # for whole, again and again.
            speaks = msg.get("speaks") if isinstance(msg.get("speaks"), list) else []
            older = [v for v in self.knows if v in speaks and v != self.asks]
            if older:
                self.asks = older[-1]
            else:
                self.refused = msg.get("why") or "refused"
            self._request()
            return False
        if t != "events" or not self.live or self.state is None:
            return False
        if msg.get("seq") != self.seq + 1:
            # A batch is missing: what is held is not Warden's state. Ask for it again.
            self.live = False
            self._request()
            return False
        self.seq = msg["seq"]
        self.batches += 1
        for ev in msg.get("events") or []:
            if isinstance(ev, dict):
                if ev.get("e") == "warden" and ev.get("exiting"):
                    self.exiting = True
                apply(self.state, ev)
        return True

    def picture(self):
        """The state with its clocks as of now, or None."""
        if self.state is None:
            return None
        return aged(self.state, max(0.0, time.time() - self._at))

    def close(self):
        self._lose()
