"""What ran, kept on disk (topics/history-store.md): a SQLite file that one thread writes.

The dispatcher's thread hands over what began and what ended (`begin`, `end`, `job`, `went`,
`level`) and never waits: they go on a queue, and the writer puts them in the file, a batch
each second. A file that cannot be written is said once, in the log and in the state; Warden
goes on, and the writer tries again.

One row for each thing that held lanes, kept for `days`; and for each unit's name a summary
that stays: how often it ran, its last passing wall times, its last result. The first answers
"what did the lanes do then", the second "how long does this unit take".

A row is written when its thing begins, and again when it ends. So what ran when a Warden was
ended at once is on record: the next one closes those rows, with the end `lost`, at the time
the file was last written.

Nothing here decides anything: `dispatch.py` does not know that a history is kept.
"""

import json
import os
import queue
import sqlite3
import threading
import time
import traceback
import zlib

from lanebase import awake

from .past import SAMPLE

LAYOUT = 1  # the tables' layout. A file with another one is begun again
DAYS = 30.0  # days a row is kept after its end
NAMED = 365.0  # days a name's summary is kept after its last run (owner, 2026-12-11)
JUMP = 7 * 86400.0  # seconds from the history's last entry to now that may be a wrong date
HELD = 7 * 86400.0  # seconds after such a jump for which what was kept before it stays
EVERY = 1.0  # seconds between batches
BEAT = 10.0  # seconds between notes of "still here" while something runs
AGAIN = 15.0  # seconds until a file that could not be written is tried again
WAITING = 100000  # the entries that may wait to be written: above them the oldest go
RUNS = 20  # the passing wall times kept for each name
LONG = 600.0  # seconds: a row longer than this is found by an index of its own
MOST = 50000  # the rows one question may have for its answer
PRESS = 200  # snapshots written as text by a release before that are compressed after a batch
BUSY = 5.0  # seconds a write waits for another program that has the file
CLOSING = 5.0  # seconds a Warden that stops waits for the last batch

KINDS = ("unit", "token", "block", "service")

TABLES = (
    """
create table about(name text primary key, value text);
create table warden(n integer primary key, began real, last real, release text, pid integer);
create table job(n integer primary key, warden integer, id text, name text, label text,
                 came real, went real, started real, welcomed real, offered real);
create table unit(n integer primary key, project text, job text, params text, unit text,
                  runs integer, walls text, result text, last real, measured integer,
                  unique(project, job, params, unit));
create table held(n integer primary key, warden integer, job integer, unit integer,
                  kind integer, what text, k integer, w integer, rows text, inside integer,
                  began real, ended real, how text, result text, wall real, cpu real,
                  expect real, used integer, secs real, backstop integer,
                  waited real, behind text);
create table level(warden integer, at real, budget integer, brake integer, kept integer,
                   busy real);
create index held_began on held(began);
create index held_long on held(ended) where ended - began > %g;
create index job_went on job(went);
"""
    % LONG
)


# When the machine slept, as each Warden saw it (`lanebase.awake`). A table that came later: a file
# from before it is given it, and an earlier release goes on with the file and leaves it alone.
SLEPT = "create table if not exists slept(warden integer, began real, ended real)"


# What kept the machine busy while the brake was on (`causes.py`; owner, 2026-12-29), a snapshot as
# JSON, compressed (`_pressed`; owner, 2026-12-30): a table that came later too. A release before
# wrote the JSON as text, which the writer compresses some at a time after its start (`_press`).
CAUSE = "create table if not exists cause(at real, warden integer, what text)"
CAUSE_AT = "create index if not exists cause_at on cause(at)"


# SQLite's errors that are one entry's and not the file's. Every other error of SQLite's or of
# the system's is the file's; what is neither is a fault here, and one entry's too.
ENTRY = (
    sqlite3.InterfaceError,
    sqlite3.ProgrammingError,
    sqlite3.IntegrityError,
    sqlite3.DataError,
)


# The columns that came after the tables: what a file from before them is given. The layout's
# number stays: an earlier release names the columns it writes and reads, and so goes on with it.
LATER = (
    ("held", "backstop", "integer"),  # version 0.16 of the text
    ("held", "waited", "real"),  # DS-9 of the review of 0.21.2, as are those below
    ("held", "behind", "text"),
    ("job", "started", "real"),
    ("job", "welcomed", "real"),
    ("job", "offered", "real"),
    # The brake and the machine's load (owner, 2026-12-20): whether the brake was on, the lanes
    # it held back, and the busy processors of a sample (`past.SAMPLE`); null where none.
    ("level", "brake", "integer"),
    ("level", "kept", "integer"),
    ("level", "busy", "real"),
    # 1 once a run of the unit had its CPU time measured (the owner, 2027-01-01: one whose never was
    # has no time to go by for whose work comes first).
    ("unit", "measured", "integer"),
)
# What the rows kept say of it, for a file from before that column.
MEASURED = (
    "update unit set measured=1 where n in (select unit from held where kind=0 and cpu is not null)"
)

# A level a stretch asks for is found by its time: a Warden that runs for weeks has a sample of
# the load every 10 s. A table that a file from before has the index added to.
LEVEL_AT = "create index if not exists level_at on level(warden, at)"


class TooMany(Exception):
    """A question whose answer would have more than MOST rows."""


def _open(path):
    db = sqlite3.connect(path, timeout=BUSY, check_same_thread=False, isolation_level=None)
    try:
        db.execute("pragma journal_mode=wal")
        db.execute("pragma synchronous=normal")
        return db, _layout(db)
    except sqlite3.OperationalError:
        db.close()
        raise  # locked, or the disk: nothing is wrong with the file
    except sqlite3.DatabaseError:
        db.close()
        return None, None  # it is no database


def _layout(db):
    """The file's layout, 0 for a new file, or None for one that is not a history of ours."""
    tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    if not tables:
        return 0
    if "about" not in tables:
        return None
    got = db.execute("select value from about where name='layout'").fetchone()
    return int(got[0]) if got and str(got[0]).isdigit() else None


def asleep(slept, start, end):
    """The seconds between `start` and `end` that the machine slept, by `slept`, spans (from, to)
    of which no two overlap."""
    return sum(max(0.0, min(b, end) - max(a, start)) for a, b in slept)


class Store:
    def __init__(self, path, release, say=print, days=DAYS, clock=time.time, gaps=awake.gaps):
        self.path, self.release, self.say, self.clock = path, release, say, clock
        self._gaps = gaps  # the gaps of the clock that leaves out a sleep, as `awake.gaps`
        self._gap = max((g[0] for g in gaps()), default=None)  # the last one looked at
        self._slept = []  # (from, to) of each since this store was made
        self._noted = 0  # how many of them the file has
        self.days = days
        self.why = None  # why nothing is written, in words, while that is so
        self.warden = None  # this Warden's number in the file
        self.measured = set()  # the names of those whose CPU time was measured, with `walls`
        self.walls = []  # [(project, job, params, unit), [wall, ...]], the name
        # that ran last being last; as it was at the start
        self.numbered = 0  # the highest job number in the file at the start
        self.later = lambda: None  # called on the writer's thread, once, when a file that could
        # not be opened at the start is open: `walls` and `numbered` are there to be read then
        self._opened = False  # the file was open at some time
        self._q = queue.Queue()
        self._db = None
        self._jobs = {}  # job id -> its row
        self._open = {}  # a record's number -> its row, while it runs
        self._builds = {}  # (job id, unit) -> the row of the job's unit of that name
        self._names = {}  # (project, job, params, unit) -> its row
        self._keys = {}  # job id -> (project, job, params)
        self._level = None  # the lanes to share, as last said
        self._broken = False  # the file opened and could not be read: not to be kept
        self.left_out = 0  # the entries left out for a fault, since this Warden started
        self._faults = {}  # what was being written -> the faults met in it
        self._beat = self._pruned = 0.0
        self._at = None  # the time at the last look at what is old, or of the last Warden's end
        self._jump = None  # (the time before a jump of the clock, the time after it): `_trusted`
        self._aside = []  # the files this Warden has set aside
        self._press_from = 0  # the snapshots after this row may be text; None: none is
        self._stop = threading.Event()
        self._thread = None

    # ---------------------------------------------------------------- Warden's thread

    def start(self):
        """Open the file and read what Warden wants of it at its start. Never raises: a file
        that cannot be used now is tried again by the writer, which calls `later` once it is
        open. Returns whether it is open now."""
        try:
            self._ready()
            self._opened = True
        except Exception as e:
            self._bad(e)
        opened = self._opened  # before the writer may change it
        self._thread = threading.Thread(target=self._write, daemon=True)
        self._thread.start()
        return opened

    def job(self, ident, key, name, label, at, started=None):
        """A job came. `started`: when its Drover's process was made, if that is known."""
        self._q.put(("job", ident, key, name, label, at, started))

    def welcomed(self, ident, at):
        self._q.put(("mark", ident, "welcomed", at))

    def offered(self, ident, at):
        """The job's first unit is on offer."""
        self._q.put(("mark", ident, "offered", at))

    def went(self, ident, at):
        self._q.put(("went", ident, at))

    def begin(self, n, rec, used, waited=None, behind=None):
        self._q.put(("begin", n, dict(rec), used, waited, behind))

    def end(self, n, rec):
        self._q.put(("end", n, dict(rec)))

    def level(self, at, budget, on=None, held=None, busy=None):
        self._q.put(("level", at, budget, on, held, busy))

    def cause(self, what):
        self._q.put(("cause", what))

    def close(self):
        """Write what is waiting, for a few seconds at most."""
        self._stop.set()
        self._q.put(None)
        if self._thread is not None:
            self._thread.join(CLOSING)

    def picture(self):
        """For the state."""
        return {
            "path": self.path,
            "days": self.days,
            "why": self.why,
            "left_out": self.left_out,
        }

    # ---------------------------------------------------------------- the writer's thread

    def _ready(self):
        """The file, open and with this Warden in it."""
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        db, layout = _open(self.path)
        try:
            if self._broken or layout not in (0, LAYOUT):
                if db is not None:
                    db.close()
                aside = self._name_aside()
                os.replace(self.path, aside)
                if os.path.exists(self.path + "-wal"):  # what is not in the file itself yet
                    os.replace(self.path + "-wal", aside + "-wal")
                if os.path.exists(self.path + "-shm"):
                    os.remove(self.path + "-shm")
                self.say(
                    "warden: %s is not a history this release can read; it is set aside as "
                    "%s, and a new one is begun" % (self.path, aside)
                )
                self._broken = False
                db, layout = _open(self.path)
            now = self.clock()
            db.execute("begin immediate")
            if layout == 0:
                for line in TABLES.split(";"):
                    if line.strip():
                        db.execute(line)
                db.execute("insert into about values('layout', ?)", (str(LAYOUT),))
            else:
                for table, column, kind in LATER:
                    if column not in {r[1] for r in db.execute("pragma table_info(%s)" % table)}:
                        db.execute("alter table %s add column %s %s" % (table, column, kind))
                        if column == "measured":
                            db.execute(MEASURED)
            db.execute(SLEPT)
            db.execute(CAUSE)
            db.execute(CAUSE_AT)
            db.execute(LEVEL_AT)
            # What an earlier Warden left running ended when that one did.
            db.execute(
                "update held set ended = max(began, coalesce((select last from warden "
                "where warden.n = held.warden), began)), how = 'lost' "
                "where ended is null"
            )
            db.execute(
                "update job set went = coalesce((select last from warden "
                "where warden.n = job.warden), came) where went is null"
            )
            came = db.execute("select last from warden order by n desc limit 1").fetchone()
            jump = db.execute("select value from about where name='jump'").fetchone()
            self.warden = db.execute(
                "insert into warden(began, last, release, pid) values(?, ?, ?, ?)",
                (now, now, self.release, os.getpid()),
            ).lastrowid
            walls = [
                ((p, j, _params(s), u), json.loads(w))
                for p, j, s, u, w in db.execute(
                    "select project, job, params, unit, walls from unit "
                    "where walls != '[]' order by last"
                )
            ]
            measured = {
                (p, j, _params(s), u)
                for p, j, s, u in db.execute(
                    "select project, job, params, unit from unit where measured = 1"
                )
            }
            # A Warden with a store carries on the job numbers (the owner, 2026-12-13).
            numbered = db.execute(
                "select max(cast(substr(id, 3) as integer)) from job where id like 'J-%'"
            ).fetchone()[0]
            db.execute("commit")
        except BaseException:
            if db is not None:
                db.close()
            raise
        self._db, self.walls, self.measured = db, walls, measured
        self.numbered = max(self.numbered, numbered or 0)
        self._jobs, self._open, self._builds, self._names = {}, {}, {}, {}
        self._pruned = 0.0
        self._at = came[0] if came else None
        self._jump = tuple(json.loads(jump[0])) if jump else None
        self._press_from = 0
        self._noted = 0

    def _name_aside(self):
        """The name for a file that is set aside: with the date, so that none is written over (the
        review of 0.17.2, PL-11). On a disk that damages every file one would come each few
        seconds: from its third on, a Warden writes over the last it set aside itself."""
        if len(self._aside) > 1:
            return self._aside[-1]
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.clock()))
        name, n = "%s.%s.old" % (self.path, stamp), 1
        while os.path.exists(name):
            n += 1
            name = "%s.%s-%d.old" % (self.path, stamp, n)
        self._aside.append(name)
        return name

    def _bad(self, e):
        """Say what is wrong. A file that is locked or a disk that is full may be well again;
        one that is damaged is closed, and set aside when it is opened again. Nothing else is
        a reason to set the file aside. Damage is known by the error alone: it is met as the
        file is opened, too, when nothing of it is held yet (the review of 0.17.2, PL-3)."""
        if type(e) is sqlite3.DatabaseError:  # corrupt, or no database; not one entry's
            self._broken = True
            if self._db is not None:
                try:
                    self._db.close()
                except sqlite3.Error:
                    pass
                self._db = None
        why = str(e) or type(e).__name__
        if why != self.why:
            self.say(
                "warden: the history %s cannot be written: %s. Warden goes on without it "
                "and tries again" % (self.path, why)
            )
        self.why = why

    def _fault(self, what, how):
        """Say a fault: with its traceback the first time for each `what`, and then counted, as
        the server's `_fault_shown` does. Called inside the `except`."""
        n = self._faults[what] = self._faults.get(what, 0) + 1
        if n == 1:
            self.say(
                "warden: FAULT in writing the history: %s %s. Warden goes on. The traceback:\n%s"
                % (what, how, traceback.format_exc().rstrip())
            )
        elif n in (10, 100, 1000) or n % 10000 == 0:
            self.say(
                "warden: FAULT in writing the history: %s %s, %d times so far; the same is not "
                "said again but at these counts" % (what, how, n)
            )

    def _write(self):
        waits = []
        tried = time.monotonic()  # when the file was last found unfit
        while True:
            last = self._stop.wait(EVERY)
            while True:
                try:
                    entry = self._q.get_nowait()
                except queue.Empty:
                    break
                if entry is not None:
                    waits.append(entry)
            if len(waits) > WAITING:
                del waits[: len(waits) - WAITING]
            if self.why is not None and not last and time.monotonic() - tried < AGAIN:
                continue
            if self._db is None:
                tried = time.monotonic()
                try:
                    self._ready()
                    self._again(waits)
                    if not self._opened:
                        self._opened = True
                        self.later()
                except Exception as e:
                    self._bad(e)
            for step in ("batch", "prune", "press"):
                if self._db is None:
                    break
                # The prune is a step of its own, after the batch is written: a prune that
                # failed had the written batch written again (the review of 0.17.2, PL-4).
                try:
                    if step == "batch":
                        self._batch(waits, last)
                        waits = []
                        if self.why is not None:
                            self.why = None
                            self.say("warden: the history %s is written again" % self.path)
                    elif last:
                        pass
                    elif step == "prune":
                        self._prune(self.clock())
                    else:
                        self._press()
                except (sqlite3.Error, OSError) as e:
                    self._bad(e)
                    tried = time.monotonic()
                except Exception:  # a fault here: no reason for Warden to end
                    if step == "batch":
                        self.left_out += len(waits)
                        waits = []
                        self._fault("a batch", "could not be written and is left out")
                    elif step == "prune":
                        self._fault("what is old", "could not be let go of")
                    else:
                        self._press_from = None  # they are read as they are
                        self._fault("the older snapshots", "could not be compressed")
            if last:
                if self._db is not None:
                    self._db.close()
                    self._db = None
                return

    def _again(self, waits):
        """The file was begun anew: the jobs that are here and the lanes to share are said to
        it again."""
        if self._level is not None:
            waits.insert(0, ("level",) + self._level)
        waits[:0] = [("job",) + v for v in self._keys.values()]

    def _look(self):
        """Take in the gaps since the last look. Looked for after the entries are taken off the
        queue, so that every sleep before one's end is known as it is written."""
        for at, began, ended in self._gaps():
            if self._gap is None or at > self._gap:
                self._gap = at
                if ended > began:  # a clock set back is a gap too, and no sleep
                    self._slept.append((began, ended))

    def _batch(self, waits, last):
        now, db = self.clock(), self._db
        self._look()
        slept = self._slept[self._noted :]
        beat = last or (self._open and now - self._beat >= BEAT)
        if waits or beat or slept:
            # What the entries note here is taken back if the batch is not written.
            had = [dict(d) for d in (self._jobs, self._open, self._builds, self._keys)]
            self._new = []
            left = 0
            db.execute("begin immediate")
            try:
                for e in waits:
                    try:
                        getattr(self, "_on_" + e[0])(*e[1:])
                    except Exception as x:
                        # The file's trouble is the batch's, and so is a fault that ended the
                        # transaction; any other is this entry's (the review of 0.21.2, WP-5).
                        files = isinstance(x, (sqlite3.Error, OSError)) and not isinstance(x, ENTRY)
                        if files or not db.in_transaction:
                            raise
                        left += 1
                        self._fault("an entry `%s`" % e[0], "could not be written and is left out")
                db.executemany(
                    "insert into slept values(?, ?, ?)", [(self.warden, a, b) for a, b in slept]
                )
                db.execute("update warden set last = ? where n = ?", (now, self.warden))
                db.execute("commit")
                self._noted += len(slept)
                self.left_out += left  # here, since a batch that fails is written again
            except BaseException:
                self._jobs, self._open, self._builds, self._keys = had
                for full in self._new:
                    self._names.pop(full, None)
                try:
                    if db.in_transaction:
                        db.execute("rollback")
                except sqlite3.Error:
                    pass
                raise
            self._beat = now

    def _trusted(self, now):
        """The time by which what is old is let go of. Where the clock is more than JUMP past the
        last entry, the date may be wrong, and a month ahead it had the whole history deleted
        (the review of 0.17.2, PL-11): for HELD from then it is the time before the jump. After
        that, as after a holiday, it is the clock's again; at once if the clock is set back. It
        is in the file too, for a Warden that starts meanwhile."""
        before, self._at = self._at, now
        if before is not None and now - before > JUMP:
            held = self._jump is not None and before < self._jump[1] + HELD
            self._jump = (self._jump[0] if held else before, now)
            self._db.execute(
                "insert or replace into about values('jump', ?)", (json.dumps(self._jump),)
            )
            self.say(
                "warden: the date is %d days past the history's last entry. In case it is wrong, "
                "nothing kept before that is let go of as too old for %d days"
                % ((now - before) / 86400.0, HELD / 86400.0)
            )
        if self._jump is None:
            return now
        seen, jumped = self._jump
        if jumped - 86400.0 <= now < jumped + HELD:
            return seen
        self._jump = None
        self._db.execute("delete from about where name='jump'")
        return now

    def _prune(self, now):
        """Let go of the rows older than `days`, some at a time so that no batch waits long,
        once an hour. A name's summary goes NAMED days after its last run, and not while a row
        has it."""
        if self.days is None:
            return
        trusted = self._trusted(now)
        if 0 <= now - self._pruned < 3600.0:  # below 0: the clock was set back
            return
        before, db = trusted - self.days * 86400.0, self._db
        n = db.execute(
            "delete from held where n in (select n from held where began < ? "
            "and ended < ? limit 2000)",
            (before, before),
        ).rowcount
        if n == 2000:
            return  # the rest with the next batches
        db.execute("delete from job where went < ?", (before,))
        db.execute(
            "delete from level where warden in (select n from warden where last < ?)", (before,)
        )
        db.execute("delete from slept where ended < ?", (before,))
        db.execute("delete from cause where at < ?", (before,))
        # A Warden that runs for longer than the days kept has its old samples of the load go.
        db.execute("delete from level where at < ? and busy is not null", (before,))
        db.execute("delete from warden where last < ? and n != ?", (before, self.warden))
        if db.execute(
            "delete from unit where coalesce(last, 0) < ? and n not in "
            "(select unit from held where unit is not null)",
            (trusted - NAMED * 86400.0,),
        ).rowcount:
            self._names = {}  # a name that went is given a row again if it runs
        self._pruned = now

    def _press(self):
        """Compress the snapshots that a release before wrote as text, PRESS at a time so that no
        batch waits long, until there is none. They are put in anew at the table's end: made
        shorter in their place they would leave gaps that no later row could use."""
        if self._press_from is None:
            return
        db = self._db
        rows = db.execute(
            "select rowid, at, warden, what from cause where rowid > ? and typeof(what) = 'text' "
            "order by rowid limit ?",
            (self._press_from, PRESS),
        ).fetchall()
        if rows:
            db.execute("begin immediate")
            try:
                db.executemany("delete from cause where rowid = ?", [r[:1] for r in rows])
                db.executemany(
                    "insert into cause values(?, ?, ?)",
                    [(at, warden, _pressed(what)) for _, at, warden, what in rows],
                )
                db.execute("commit")
            except BaseException:
                if db.in_transaction:
                    db.execute("rollback")
                raise
        self._press_from = rows[-1][0] if len(rows) == PRESS else None

    def _on_job(self, ident, key, name, label, at, started):
        self._keys[ident] = (ident, key, name, label, at, started)
        self._jobs[ident] = self._db.execute(
            "insert into job(warden, id, name, label, came, started) values(?, ?, ?, ?, ?, ?)",
            (self.warden, ident, name, _text(label), at, started),
        ).lastrowid

    def _on_mark(self, ident, what, at):
        self._db.execute("update job set %s = ? where n = ?" % what, (at, self._jobs.get(ident)))

    def _on_went(self, ident, at):
        self._db.execute("update job set went = ? where n = ?", (at, self._jobs.pop(ident, None)))
        self._keys.pop(ident, None)
        for k in [k for k in self._builds if k[0] == ident]:
            del self._builds[k]

    def _on_level(self, at, budget, on=None, held=None, busy=None):
        self._level = (at, budget, on, held, busy)
        self._db.execute(
            "insert into level(warden, at, budget, brake, kept, busy) values(?, ?, ?, ?, ?, ?)",
            (self.warden, at, budget, None if on is None else int(on), held, busy),
        )

    def _on_cause(self, what):
        self._db.execute(
            "insert into cause values(?, ?, ?)",
            (what["at"], self.warden, _pressed(json.dumps(what, separators=(",", ":")))),
        )

    def _name(self, ident, unit):
        if ident not in self._keys:
            return None
        project, job, params = self._keys[ident][1]
        full = (project, job, json.dumps(params), unit)
        if full not in self._names:
            self._db.execute(
                "insert or ignore into unit(project, job, params, unit, runs, walls) "
                "values(?, ?, ?, ?, 0, '[]')",
                full,
            )
            self._names[full] = self._db.execute(
                "select n from unit where project=? and job=? and params=? and unit=?", full
            ).fetchone()[0]
            self._new.append(full)
        return self._names[full]

    def _on_begin(self, n, rec, used, waited=None, behind=None):
        kind = next(k for k in KINDS if k in rec)
        what = rec[kind] if kind != "block" else None
        unit = self._name(rec["job"], what) if kind in ("unit", "token") and what else None
        self._open[n] = self._db.execute(
            "insert into held(warden, job, unit, kind, what, k, w, rows, inside, began, expect, "
            "used, backstop, waited, behind) "
            "values(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                self.warden,
                self._jobs.get(rec.get("job")),
                unit,
                KINDS.index(kind),
                what if unit is None else None,
                rec.get("k"),
                rec["w"],
                " ".join(map(str, rec["rows"])),
                1 if rec.get("inside") else None,
                rec["from"],
                rec.get("expect"),
                used,
                rec.get("backstop"),
                waited,
                behind,
            ),
        ).lastrowid
        if kind == "unit":
            self._builds[rec["job"], what] = self._open[n]

    def _on_end(self, n, rec):
        if n not in self._open:  # it began before the file could be written
            self._on_begin(n, rec, None)
        row = self._open.pop(n)
        # The lanes it held while the machine slept did no work (owner, 2026-12-13: a sleep is
        # left out of every duration).
        slept = asleep(self._slept, rec["from"], rec["to"])
        secs = rec["w"] * max(0.0, rec["to"] - rec["from"] - slept)
        self._db.execute(
            "update held set ended=?, how=?, result=?, wall=?, cpu=?, "
            "secs=coalesce(secs, 0) + ? where n=?",
            (
                rec["to"],
                rec["end"],
                _text(rec.get("result")),
                _real(rec.get("wall")),
                _real(rec.get("cpu")),
                secs,
                row,
            ),
        )
        if "token" in rec:  # its lane-seconds are its build's too
            self._db.execute(
                "update held set secs=coalesce(secs, 0) + ? where n=?",
                (secs, self._builds.get((rec["job"], rec["token"]))),
            )
        if rec.get("unit") and rec["end"] == "done":
            unit = self._name(rec["job"], rec["unit"])
            got = self._db.execute("select walls from unit where n=?", (unit,)).fetchone()
            walls, wall = json.loads(got[0]) if got else [], _real(rec.get("wall"))
            # A run the machine slept through is no measure of the unit's time (owner,
            # 2026-12-13: "Drop them").
            if (
                rec.get("result") == "pass"
                and wall is not None
                and wall >= 0
                and not rec.get("slept")
            ):
                walls = (walls + [round(wall, 3)])[-RUNS:]
            self._db.execute(
                "update unit set runs=runs+1, walls=?, result=?, last=?, "
                "measured=coalesce(measured, ?) where n=?",
                (
                    json.dumps(walls),
                    _text(rec.get("result")),
                    rec["to"],
                    None if _real(rec.get("cpu")) is None else 1,
                    unit,
                ),
            )


def _real(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _text(v):
    return v if v is None or isinstance(v, str) else str(v)


def _pressed(text):
    """A snapshot's JSON as the file keeps it: about a quarter of its size."""
    return zlib.compress(text.encode("utf-8"))


def _unpressed(what):
    """A snapshot from the file, which may still be a release before's, as text."""
    return json.loads(zlib.decompress(what) if isinstance(what, bytes) else what)


def _params(text):
    return tuple((str(k), str(v)) for k, v in json.loads(text))


def _reader(path):
    return sqlite3.connect(
        "file:%s?mode=ro"
        % os.path.abspath(path)
        .replace("\\", "/")
        .replace("%", "%25")
        .replace("?", "%3f")
        .replace("#", "%23"),
        uri=True,
        timeout=BUSY,
    )


def _first(db, days, now):
    """From when there is anything."""
    first = db.execute("select min(began) from warden").fetchone()[0]
    if days is not None and now is not None and first is not None:
        first = max(first, now - days * 86400.0)
    return first


def _levels(db, start, end, warden):
    """The levels of the Wardens that ran between `start` and `end`, as `Past.levels` has them:
    each one's last before `start` and those after it, with `None` from where one ended until the
    next one's first."""
    levels = []
    ask = "select at, budget, brake, kept, busy from level where warden = ? and "
    for n, _began, last in db.execute(
        "select n, began, last from warden where began < ? order by began", (end,)
    ).fetchall():
        if n != warden and last < start:
            continue
        rows = db.execute(
            ask + "at < ? and busy is null order by at desc limit 1", (n, start)
        ).fetchall()
        rows += db.execute(
            ask + "at >= ? and at < ? order by at", (n, start, end + SAMPLE)
        ).fetchall()
        levels += [
            (at, budget, None if on is None else bool(on), held, busy)
            for at, budget, on, held, busy in rows
        ]
        if n != warden:
            levels.append((last, None, None, None, None))  # no Warden, until the next one's
    return levels


def read(path, start, end, warden, since, days=None, now=None):
    """What the file has of the time between `start` and `end`, beside what Warden number
    `warden` has in memory, which is whole from `since` on. Returns (records, levels, from
    when there is anything). The records are as `past.py` has them, in the order of their
    ends; those of another Warden say which, in `warden`. For a thread that is not the
    dispatcher's. Raises TooMany."""
    db = _reader(path)
    try:
        db.execute("begin")  # one moment for all that is read
        first = _first(db, days, now)
        ask = (
            "select h.warden, h.kind, j.id, j.name, coalesce(u.unit, h.what), h.k, h.w, "
            "h.rows, h.inside, h.began, h.ended, h.how, h.result, h.wall, h.cpu, h.expect, "
            "h.backstop "
            "from held h left join job j on j.n = h.job left join unit u on u.n = h.unit "
            "where h.ended is not null and (h.warden != ? or h.ended <= ?) and "
        )
        rows = db.execute(
            ask + "h.began >= ? and h.began < ? and h.ended >= ? limit ?",
            (warden, since, start - LONG, end, start, MOST + 1),
        ).fetchall()
        if len(rows) <= MOST:
            rows += db.execute(
                ask + "h.ended - h.began > %g and h.ended >= ? and h.began < ? limit ?" % LONG,
                (warden, since, start, min(end, start - LONG), MOST + 1),
            ).fetchall()
        if len(rows) > MOST:
            raise TooMany("the stretch has more than %d records: ask for a shorter one" % MOST)
        out = [_record(r, warden) for r in sorted(rows, key=lambda r: r[10])]
        return out, _levels(db, start, end, warden), first
    finally:
        db.close()


def causes(path, start, end, warden, since, most, days=None, now=None):
    """The last `most` snapshots of what kept the machine busy between `start` and `end`, in
    order, but for those that Warden number `warden` has in memory, which are from `since` on; an
    earlier Warden's say which, as its records do. And from when the file has anything, or None."""
    db = _reader(path)
    try:
        first, out = _first(db, days, now), []
        for n, what in db.execute(
            "select warden, what from cause where at >= ? and at <= ? "
            "and (warden != ? or at < ?) order by at desc limit ?",
            (start, end, warden, since, most),
        ):
            got = _unpressed(what)
            if n != warden:
                got["warden"] = n
            out.append(got)
        return out[::-1], first
    finally:
        db.close()


def jobs(path, keys):
    """The jobs' own rows, for the (warden, job id) pairs in `keys`: {pair: row}, each row as
    `Past.jobs` has one. For a thread that is not the dispatcher's."""
    db = _reader(path)
    try:
        out = {}
        for warden, ident in keys:
            row = db.execute(
                "select name, label, came, went from job where warden = ? and id = ? "
                "order by n desc limit 1",
                (warden, ident),
            ).fetchone()
            if row is not None:
                name, label, came, went = row
                out[warden, ident] = {
                    "job": ident,
                    "name": name,
                    "label": label,
                    "came": came,
                    "went": went,
                }
        return out
    finally:
        db.close()


def recent(path, start, now, warden, most, days=None):
    """For a Warden that starts, number `warden`: the records of earlier Wardens that ended
    from `start` on, as `read` gives them, the newest `most` of them; the budget's levels from
    `start` on; and from when that is whole. On the Warden's own thread, before it takes a job,
    or on the writer's if the file could not be opened then (the owner, 2026-12-13: "Warden
    should always populate the in-memory history from the database on startup")."""
    db = _reader(path)
    try:
        db.execute("begin")
        first = _first(db, days, now)
        rows = db.execute(
            "select h.warden, h.kind, j.id, j.name, coalesce(u.unit, h.what), h.k, h.w, "
            "h.rows, h.inside, h.began, h.ended, h.how, h.result, h.wall, h.cpu, h.expect, "
            "h.backstop "
            "from held h left join job j on j.n = h.job left join unit u on u.n = h.unit "
            "where h.ended is not null and h.warden != ? and h.ended >= ? "
            "order by h.ended desc limit ?",
            (warden, start, most + 1),
        ).fetchall()
        since = max(start, first if first is not None else start)
        if len(rows) > most:
            since = max(since, rows[most - 1][10]) if most else now
            del rows[most:]
        out = [_record(r, warden) for r in reversed(rows)]
        return out, [v for v in _levels(db, start, now, warden) if v[0] < now], since
    finally:
        db.close()


def held(path, start, end, warden, since, days=None, now=None):
    """As `read`, for who only adds the lanes up: the records come one after another, with no more
    in them than that takes and in no order, so a stretch may have any number of them."""
    db = _reader(path)
    try:
        db.execute("begin")
        first, levels = _first(db, days, now), _levels(db, start, end, warden)
    except BaseException:
        db.close()
        raise

    def records():
        ask = (
            "select h.warden, h.kind, j.id, j.name, h.what, h.k, h.w, h.inside, h.began, "
            "h.ended from held h left join job j on j.n = h.job "
            "where h.ended is not null and (h.warden != ? or h.ended <= ?) and "
        )
        try:
            for where, words in (
                ("h.began >= ? and h.began < ? and h.ended >= ?", (start - LONG, end, start)),
                (
                    "h.ended - h.began > %g and h.ended >= ? and h.began < ?" % LONG,
                    (start, min(end, start - LONG)),
                ),
            ):
                rows = db.execute(ask + where, (warden, since) + words)
                while True:
                    some = rows.fetchmany(1000)
                    if not some:
                        break
                    for n, kind, job, name, what, k, w, inside, began, ended in some:
                        r = {"w": w, "from": began, "to": ended}
                        if n != warden:
                            r["warden"] = n
                        if KINDS[kind] == "service":
                            r.update(service=what, key="%d|%s" % (n, what))
                        else:
                            r.update(job=job, name=name)
                            if KINDS[kind] != "block":
                                r["k"] = k
                            if inside:
                                r["inside"] = True
                        yield r
                    time.sleep(0)  # the dispatcher's thread goes first
        finally:
            db.close()

    return records(), levels, first


def _record(r, mine):
    (
        warden,
        kind,
        job,
        name,
        what,
        k,
        w,
        rows,
        inside,
        began,
        ended,
        how,
        result,
        wall,
        cpu,
        expect,
        backstop,
    ) = r
    kind, out = KINDS[kind], {}
    if warden != mine:
        out["warden"] = warden
    if kind == "service":
        # Its key was a name within that Warden's life, and no other record has to match it.
        out.update(service=what, key="%d|%s" % (warden, what))
    else:
        out.update(job=job, name=name)
        if kind == "block":
            out["block"] = True
        else:
            out.update({"k": k, kind: what})
    if expect is not None:
        out["expect"] = expect
    if backstop:
        out["backstop"] = backstop
    if inside:
        out["inside"] = True
    out.update(
        {"w": w, "rows": [int(x) for x in rows.split()], "from": began, "to": ended, "end": how}
    )
    if kind == "unit" and how == "done":
        out.update(result=result, wall=wall, cpu=cpu)
    return out
