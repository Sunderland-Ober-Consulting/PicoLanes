"""What Warden says to a monitor whose watch stays open (spec/monitor.md).

A monitor asks once and is then told what changes, in batches. Warden keeps the state as it
last said it; what a batch says is the difference between that and the state now, so a
monitor that applies every event has Warden's own state, and tracks nothing by itself. Only
what would be lost in a difference is said as it happens: a job's arrival, and each grant's
beginning and end, since one may begin and end between two looks.

Nothing here decides anything: `dispatch.py` does not know that anyone watches.
"""

# The versions of spec/monitor.md a `watch` may name.
SPEAKS = ("0.12", "0.13", "0.14", "0.15", "0.16", "0.17", "0.20", "0.21", "0.22")
EVERY = 0.25  # seconds between a monitor's batches, if it names none
LEAST = 0.1  # the shortest it may name
MOST = 60.0  # the longest
BEHIND = 4  # messages unwritten above which a monitor gets one fresh state instead

# The members that move with time. A difference says one only when it appears or goes, or
# is not where counting would have brought it (`_moved`).
CLOCKS = ("for", "ends_in", "silent", "not_reading")
LANES = ("budget", "used", "peak", "load", "brake", "machine")
QUEUE = ("done", "total", "offered", "cpu")
WAIT = ("wait", "stuck")
# Of a job's entry, what no `job` event says: clocks apart, the grants are said as they
# begin and end, and the names that run follow from them.
NOT_JOB = QUEUE + WAIT + ("units", "grants", "running", "for")
NOT_WARDEN = LANES + ("t", "at", "seq", "every", "jobs", "services")


class Watcher:
    """One connection whose watch is open."""

    def __init__(self, every, pos, now):
        self.every = every  # seconds between its batches
        self.pos = pos  # the first event it has not been sent
        self.seq = 0  # the number of its last message
        self.t_sent = now  # when its last batch went


def every(asked):
    """The seconds between batches for what a monitor asked."""
    if isinstance(asked, bool) or not isinstance(asked, (int, float)):
        return EVERY
    return min(MOST, max(LEAST, float(asked)))


def _changed(old, new, skip=(), dt=0.0):
    """The members of `new` that differ from `old`'s. A clock counts when it appears or goes,
    and when it is more than `SLACK` from what counting since `old` gives, `dt` seconds
    later: one that ended and began again between two looks (the review of 0.17.2, LO-8)."""
    out = {}
    for k, v in new.items():
        if k in skip:
            continue
        was = old.get(k)
        if k in CLOCKS:
            if (was is None) != (v is None) or was is not None and _moved(k, was, v, dt):
                out[k] = v
        elif was != v:
            out[k] = v
    return out


SLACK = 1.0  # seconds a clock may differ from the count before it is said again


def _moved(k, was, v, dt):
    """Whether a clock that was `was` is now `v` by anything but `dt` seconds of counting."""
    if (
        isinstance(was, bool)
        or isinstance(v, bool)
        or not isinstance(was, (int, float))
        or not isinstance(v, (int, float))
    ):
        return was != v
    counted = max(0.0, was - dt) if k == "ends_in" else was + dt
    return abs(v - counted) > SLACK


def moves(old, new):
    """What turns the list of names `old` into `new`: the names that leave, and runs of names
    that come, each run with the name it stands before (None: at the end). None if the names
    in both are not in one order, which the caller then says whole."""
    olds, news = set(old), set(new)
    out = [n for n in old if n not in news]
    if [n for n in old if n in news] != [n for n in new if n in olds]:
        return None
    runs, run, before = [], None, None
    for n in reversed(new):
        if n in olds:
            before, run = n, None
        else:
            if run is None:
                run = {"before": before, "units": []}
                runs.append(run)
            run["units"].append(n)
    for r in runs:
        r["units"].reverse()
    runs.reverse()
    return out, runs


def _queue(old, new):
    """The `queue` event's members for one job, or none."""
    ev = _changed(old, new, skip=[k for k in new if k not in QUEUE])
    was, now = old.get("units"), new.get("units")
    if was != now:
        if was is None or now is None:
            ev["units"] = now
        else:
            u = _changed(was, now, skip=("held", "times"))
            # The expected times: those that are new or have changed, and `None` for a
            # name that has one no more.
            a, b = was.get("times") or {}, now.get("times") or {}
            times = {n: v for n, v in b.items() if a.get(n) != v}
            times.update({n: None for n in a if n not in b})
            if times:
                u["times"] = times
            if was["held"] != now["held"]:
                m = moves(was["held"], now["held"])
                if m is None:
                    u["held"] = now["held"]
                else:
                    if m[0]:
                        u["out"] = m[0]
                    if m[1]:
                        u["in"] = m[1]
            ev["units"] = u
    return ev


def diff(old, new, gone):
    """The events that turn the state `old` into `new`, but for the grants. `gone` has, for
    a job that is no longer there, how it went."""
    out = []
    # The clocks are as of each state's `at` (spec/monitor.md section 6).
    dt = (new.get("at") or 0.0) - (old.get("at") or 0.0)
    lanes = _changed(old, new, skip=[k for k in new if k not in LANES])
    if lanes:
        out.append(dict(lanes, e="lanes"))
    rest = _changed(old, new, skip=NOT_WARDEN)
    if rest:
        out.append(dict(rest, e="warden"))
    was = {s["key"]: s for s in old["services"]}
    for s in new["services"]:
        if s["key"] not in was:
            out.append(dict(s, e="service"))
        else:
            ch = _changed(was.pop(s["key"]), s, dt=dt)
            if ch:
                out.append(dict(ch, e="service", key=s["key"]))
    for key in was:
        out.append({"e": "service", "key": key, "gone": True})
    was = {j["id"]: j for j in old["jobs"]}
    for j in new["jobs"]:
        o = was.pop(j["id"], None)
        if o is None:
            out.append(dict(j, e="job", job=j["id"]))
            continue
        for e, ch in (
            ("job", _changed(o, j, skip=NOT_JOB, dt=dt)),
            ("queue", _queue(o, j)),
            ("wait", _changed(o, j, skip=[k for k in j if k not in WAIT])),
        ):
            if ch:
                out.append(dict(ch, e=e, job=j["id"]))
    for ident in was:
        out.append(dict(gone.get(ident) or {"gone": "over"}, e="job", job=ident))
    return out


def squeeze(events):
    """A batch with what cancels out left out: a level said several times is said once, with
    its last values, where it was last said; a build's lane granted and given back inside
    the batch is not said. A job's whole entry, a job's going and the queue's moves stay as
    they are and where they are. Nothing in `events` is changed."""
    out, last, tokens = [], {}, {}
    for ev in events:
        e = ev["e"]
        if e == "token":
            key = (ev["job"], ev["k"])
            if ev.get("on"):
                tokens[key] = len(out)
            elif key in tokens:
                out[tokens.pop(key)] = None
                continue
            out.append(ev)
            continue
        whole = e == "job" and ("id" in ev or "gone" in ev)
        moved = (
            e == "queue"
            and isinstance(ev.get("units"), dict)
            and any(k in ev["units"] for k in ("out", "in", "held"))
        )
        key = (e, ev.get("job"), ev.get("key"))
        if e in ("go", "done", "void") or whole or moved or "gone" in ev:
            if whole or moved or "gone" in ev:
                last.pop(key, None)  # what comes after is not merged across it
            out.append(ev)
            continue
        at = last.get(key)
        if at is None:
            last[key] = len(out)
            out.append(ev)
            continue
        merged = dict(out[at])
        for k, v in ev.items():
            if k == "units" and isinstance(v, dict) and isinstance(merged.get(k), dict):
                was = merged[k]
                merged[k] = dict(was, **v)
                if "times" in was and "times" in v:
                    merged[k]["times"] = dict(was["times"], **v["times"])
            else:
                merged[k] = v
        out[at] = None
        last[key] = len(out)
        out.append(merged)
    return [ev for ev in out if ev is not None]
