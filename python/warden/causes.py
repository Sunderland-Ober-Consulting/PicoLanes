"""What kept the machine busy while the brake was on (owner, 2026-12-29; topics/brake.md section
9): a snapshot of the processes that used the processors, each with the job of PicoLanes, the
service or the Claude session it was started by.

The brake goes by the whole machine's load, and most of that load is not the units' (section 8
there), so the lanes it holds back do not say why. A snapshot does. It decides nothing: `brake.py`
knows nothing of it.

`Causes` is told of each look of the loop. While the load is near the brake's mark it reads the
system's table of processes once a second, on a thread of its own, since what a process used is
the difference of two readings; while the brake is on it makes a snapshot of the last two seconds
and hands it to the loop. Whose a process is, its parents say. No command line and no environment
is read: they may hold a key.
"""

import collections
import json
import os
import queue
import threading

from lanebase import win

LOOK = 1.0  # seconds between two readings of the table
OVER = 2.0  # seconds a snapshot is over, about
APART = 5.0  # seconds at least between two snapshots, however often the brake engages
EVERY = 10.0  # seconds between them while it stays on
NEAR = 0.5  # the part of the brake's mark from which the table is read
MOST = 24  # the entries of a snapshot at most
LEAST = 0.05  # processors: what used less goes into `others`
KIN = 20000  # processes remembered for their children, before they are forgotten
NAMES = 1000  # sessions whose names are remembered, before they are forgotten
DEEP = 64  # parents followed at most


class Snapshot:
    """A snapshot, on its way from the thread to the loop."""

    def __init__(self, what):
        self.what = what


def sessions(table, folder=None):
    """{pid: (id, name)} of the Claude sessions that run, by the register Claude Code keeps: a
    file `<pid>.json` for each. It is Claude's own and no contract: what cannot be read is left
    out. A number that was given out again is told by the process's start."""
    folder = folder or os.path.join(
        os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"),
        "sessions",
    )
    out = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        stem, end = os.path.splitext(name)
        if end != ".json" or not stem.isdigit() or int(stem) not in table:
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                # A file written over a longer one was seen to have the old one's end behind it.
                got, _ = json.JSONDecoder().raw_decode(f.read(65536))
            if int(got["procStart"]) != table[int(stem)][0]:
                continue
            says = got.get("name") or os.path.basename(str(got.get("cwd") or "").rstrip("\\/"))
            ident = str(got.get("sessionId") or "")
            out[int(stem)] = (ident, str(says or ident or "?"))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def owner(pid, kin, jobs, services, claude):
    """Whose a process is: the nearest of itself and its parents that is a job's Drover, the
    nearest that is a service, and the nearest that is a Claude session, those there are. `jobs` is
    {pid: (id, name, the name of the session the job said it was started from, or None)}, which
    stands where the parents lead to no session: a shell between may have exited. `kin` is
    {pid: (made, parent)}. A parent made after its child is another process, given the number of
    one that has gone."""
    out, said = {}, None
    for _ in range(DEEP):
        if pid in jobs and "job" not in out:
            out["job"], out["job_name"], said = jobs[pid]
        if pid in services and "service" not in out:
            out["service"] = services[pid]
        if pid in claude:
            out["session"] = claude[pid]
            break
        made, parent = kin.get(pid, (0, pid))
        if parent == pid or parent not in kin or kin[parent][0] > made:
            break
        pid = parent
    if said and "session" not in out:
        out["session"] = said
    return out


def compare(readings, processors, kin, owners):
    """What the processes used over `readings`, [(when, the table as `win.process_table` gives it,
    the seconds of interrupts so far or None)], the oldest first. One entry for the processes of
    one name and one owner. Each reading is compared with the one before, so that a process which
    only one in the middle has is counted too, as far as it had come (the owner, 2026-12-31;
    topics/short-processes.md)."""
    secs = readings[-1][0] - readings[0][0]
    spent, seen_as, idle = {}, {}, 0.0
    for (_, old, _), (_, new, _) in zip(readings, readings[1:], strict=False):
        for pid, (made, cpu, parent, name) in new.items():
            was = old.get(pid)
            x = max(0.0, cpu - (was[1] if was and was[0] == made else 0.0)) / secs
            if pid == 0:  # the idle time
                idle += x
                continue
            one = (pid, made)  # a number may be given out again
            spent[one] = spent.get(one, 0.0) + x
            seen_as[one] = (parent, name)
    busy = max(0.0, processors - idle)
    groups = {}
    for (pid, made), x in spent.items():
        if x <= 0:
            continue
        parent, name = seen_as[pid, made]
        whose = owner(pid, collections.ChainMap({pid: (made, parent)}, kin), *owners)
        key = (name,) + tuple(sorted(whose.items()))
        g = groups.setdefault(key, dict(whose, name=name, n=0, busy=0.0, pid=pid, top=0.0))
        g["n"] += 1
        g["busy"] += x
        if x > g["top"]:
            g["pid"], g["top"] = pid, x
    entries = sorted(groups.values(), key=lambda g: -g["busy"])
    shown = [g for g in entries[:MOST] if g["busy"] >= LEAST]
    seen = sum(g["busy"] for g in entries)
    others = seen - sum(g["busy"] for g in shown)
    for g in shown:
        del g["top"]
        g["busy"] = round(g["busy"], 2)
    unseen, out = max(0.0, busy - seen), {}
    if readings[0][2] is not None and readings[-1][2] is not None:
        # No process's; no more than is left, so that the figures add up to `busy`.
        took = min(unseen, max(0.0, readings[-1][2] - readings[0][2]) / secs)
        unseen -= took
        out["interrupts"] = round(took, 2)
    return dict(
        out,
        secs=round(secs, 2),
        processors=processors,
        busy=round(busy, 2),
        processes=shown,
        others=round(others, 2),
        unseen=round(unseen, 2),  # processes that no reading has, or that ended after one
    )


class Causes:
    """`clock` is Warden's; `post(Snapshot)` hands the loop a snapshot; `owners()` gives, on the
    loop's thread, {pid: (job, its name, its session's id or None)} of the Drovers and {pid: name}
    of the services. A test
    gives `table`, `claude` and `interrupts`, and has it all done on its own thread (`threaded`)."""

    def __init__(self, clock, post, owners, say=print, table=None, claude=None, threaded=True):
        self.clock, self.post, self.owners, self.say = clock, post, owners, say
        self.table, self.claude = table or win.process_table, claude or sessions
        self.interrupts = win.interrupt_time
        self.threaded = threaded
        self.looked = self.shot = None  # when the table was last asked for, and a snapshot
        self.on = False
        self._q = queue.Queue()
        self._thread = None
        self._tables = collections.deque()  # (when, table, interrupts), of the last seconds
        self._kin = {}
        self._names = {}  # the id of a session some job said -> its name, also once it has gone
        self._failed = False

    # ---------------------------------------------------------------- the loop's thread

    def look(self, brake):
        """After each look of the brake's: ask for what is due."""
        now, was, self.on = self.clock.now(), self.on, brake.on
        mark = brake.setting["at"] if brake.setting else None
        if mark is None or not (brake.on or (brake.busy or 0) >= NEAR * mark):
            if self.looked is not None:
                self.looked = None
                self._ask(None)
            return
        since = float("inf") if self.shot is None else now - self.shot
        due = brake.on and since >= (EVERY if was else APART)
        if not due and self.looked is not None and now - self.looked < LOOK:
            return
        if self._q.qsize() > 1:
            return  # the thread is behind: the machine is full
        self.looked = now
        if due:
            self.shot = now
        self._ask((self.clock.at(), brake.meter.processors, self.owners() if due else None))

    def arrived(self, session):
        """A job came that was started from the Claude session of this id: its name is looked up
        now, since the session may have gone when a snapshot asks."""
        self._ask(session)

    def _ask(self, what):
        if not self.threaded:
            self._do(what)
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        self._q.put((what,))

    def stop(self):
        if self._thread is not None:
            self._q.put(None)

    # ---------------------------------------------------------------- its own

    def _run(self):
        while True:
            got = self._q.get()
            if got is None:
                return
            try:
                self._do(got[0])
            except Exception as e:  # a snapshot is no reason for Warden not to go on
                if not self._failed:
                    self._failed = True
                    self.say(
                        "warden: FAULT in looking at what keeps the machine busy: %s: %s. "
                        "Warden goes on, and it is not said again" % (type(e).__name__, e)
                    )

    def _do(self, what):
        if what is None:
            self._tables.clear()
            self._kin.clear()
            return
        if isinstance(what, str):
            if what not in self._names:
                self._named({what}, self.claude(self.table()))
            return
        at, processors, owners = what
        now, table = self.clock.now(), self.table()
        if not table:
            return
        if len(self._kin) > KIN:
            self._kin.clear()
        # Those that have gone stay, for their children.
        self._kin.update({pid: (p[0], p[2]) for pid, p in table.items()})
        while self._tables and now - self._tables[0][0] > OVER + LOOK:
            self._tables.popleft()
        self._tables.append((now, table, self.interrupts()))
        if owners is None:
            return
        # The latest reading that is far enough back, or else the oldest.
        base = 0
        for i, one in enumerate(self._tables):
            if now - one[0] >= OVER - 0.3:
                base = i
        readings = list(self._tables)[base:]
        if now - readings[0][0] < 0.2:
            return
        claude, (jobs, services) = self.claude(table), owners
        self._named({session for _, _, session in jobs.values() if session}, claude)
        whose = (
            {pid: (i, name, self._names.get(session)) for pid, (i, name, session) in jobs.items()},
            services,
            {pid: name for pid, (_, name) in claude.items()},
        )
        got = compare(readings, processors, self._kin, whose)
        self.post(Snapshot(dict(at=at, **got)))

    def _named(self, idents, claude):
        """Note the names, as they are now, of those of these sessions that run."""
        if len(self._names) > NAMES:
            self._names.clear()
        self._names.update({ident: name for ident, name in claude.values() if ident in idents})
