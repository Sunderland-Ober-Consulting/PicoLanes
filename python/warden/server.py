"""Warden's server: the pipe, the jobs connected to it, and what `dispatch.py` does not decide.

One thread accepts connections and one reads each; everything they read goes to one queue, and
one loop takes from it, tells the dispatcher, and queues what the dispatcher answers. Each
connection has a queue of what is to be sent and a thread that writes it, so a client that does
not read never holds the loop up (owner, 2026-12-04: "Yes, sends only"); the file work, the
log among it, stays on the loop. The rules for
lanes and for a unit's resources are the dispatcher's. What is added here:

- names of resources, made apart by their scope: a job's own, a project's, the machine's;
- the count in force when jobs declare one name differently: the smallest;
- what a job holds for its whole run (the header's `needs`), and waiting for it before `welcome`;
- a job whose connection has gone: it keeps what it has until its process has exited, and a
  process that has not exited within a grace is ended (owner, 2026-11-29: "Yes, after a grace");
- a job whose Drover has pinged and then sends nothing, its connection whole: it is shown, and
  its process is ended when the silence has lasted (owner, 2026-12-04: "Yes, both").

Warden also owns the root of temporary directories (design-server 5b). A job's folder is under
it; when the job is over and its process has gone, the folder is renamed aside and removed by a
thread of its own, so a killed Drover leaves nothing and Warden is not deaf while it goes. When
Warden starts, what an earlier Warden left in the root goes the same way.

Warden keeps a log file beside that root: every line it says, and the traceback of whatever ends
it. An exception that nothing catches, in the loop or in any thread, is written there and ends
Warden with exit code 1: its jobs then see the pipe break and end, where a Warden with a dead
thread would leave them waiting.

A message is one JSON object, sent as one message of the pipe (multiprocessing.connection), not
as a line: a shortcut of this prototype.
"""

import ctypes
import faulthandler
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback

from lanebase import LANES, TIMING_LANES, ask, installed
from lanebase import ports as portage
from lanebase.win import (
    close_handle as _close,
)
from lanebase.win import (
    end_process,
)
from lanebase.win import (
    open_process as _open_process,
)

from . import PROTOCOL, SPEC, VERSION, connections, install, messages, outside, pipe_name
from . import past as history
from . import rows as numbering
from . import store as storing
from . import times as timing
from .answers import Answers, Found
from .clock import Clock
from .connections import Connections
from .dispatch import Hold, Settings, Warden
from .folders import Folders
from .load import KEPT as SPINNERS_KEPT
from .load import KEY as LOAD
from .load import NAME as LOAD_NAME
from .load import Spinners
from .load import lanes as load_lanes
from .monitors import Monitors
from .procs import Processes
from .services import Services
from .services import clean as clean_service

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder Warden runs from
TICK = 0.25  # seconds between looks at the clock when nothing arrives
GRACE = 30.0  # seconds a Drover whose connection is gone has to exit by itself
ENDED = 3  # the exit code of a Drover that Warden ended: a job that lost its Warden
LOG_MOST = 4 << 20  # bytes of log after which a starting Warden sets the file aside as .old
SILENCE = 300.0  # seconds a Drover that has pinged may send nothing before it is ended
SILENCE_SHOWN = 60.0  # seconds of that silence after which it is shown, in the log and the state
CLOCK_GAP = 5.0  # a gap between two looks at the clock that is left out of every silence
PART_WAIT = 0.02  # seconds between looks while an answer about the past is not sent whole
DRAIN = 0.05  # seconds of messages after which the loop makes its pass, though more are there


class Job:
    def __init__(self, conn, ident, hello, now):
        self.conn, self.id = conn, ident
        self.want_ports, self.ports = 0, []  # the ports it asked for, and those it has
        j = hello.get("job") or {}
        self.name = "%s:%s" % (j.get("project", "?"), j.get("job", "?"))
        self.project = j.get("project", "?")
        # What its units' times are kept under, beside their names (`times.py`): project,
        # job and the run's parameters. A Drover that does not say them has none.
        self.key = timing.key(j)
        self.end_at = None  # when it is expected to end, as last worked out
        self.pid = j.get("pid")
        self.label = j.get("label", "")
        self.total = j.get("units")
        self.t_hello = now
        self.scopes = {}  # the names it declared -> scope
        self.declared = []  # the qualified names it declared
        self.wants = []  # [(qualified name, shown name, "place" or "shared")] it is
        # to hold for its run
        self.wait = True  # False: refuse at once if a need is taken
        self.holds = []  # [(qualified name, Hold)]
        self.welcomed = False
        self.connected = True
        self.handle = None  # of its process, to learn when it has exited
        self.units = {}  # k -> the unit's name, for the status
        self.done = 0
        self.waits_on = None  # what its `hello` waits for, as last told
        self.lacks = 0  # the lanes its `timing` units wait for, as last told
        self.temp = None  # its folder under Warden's root, if it asked for one
        self.services = []  # [(key, declaration)] it holds for its run
        width = hello.get("width")
        # A job of fixed width (`--width N`): N lanes are its own for its whole run.
        self.block = (
            width if isinstance(width, int) and not isinstance(width, bool) and width > 0 else None
        )
        self.most = 0  # the largest budget of the settings since its `welcome`
        self.t_lost = None  # when its connection went, if its process was still running
        self.ended = False  # Warden has ended its process, or tried to
        self.t_heard = None  # when it last sent anything, once it has pinged: a Drover
        # before release 0.7.1 never pings, and is never judged
        self.quiet_shown = False  # it was said to be silent
        # What the job has to run, as its Drover says it (topics/monitor-api.md section 6):
        # for the picture of the queue only, and no part of dispatch. A Drover from before
        # release 0.11.8 says none of it, and `procs` is None.
        said = hello.get("processes")
        self.procs = (
            None
            if not isinstance(said, list)
            else {
                p["name"]: {
                    "plain": bool(p.get("plain")),
                    "after": p.get("after"),
                    "listed": False,
                    "dropped": None,
                }
                for p in said
                if isinstance(p, dict) and isinstance(p.get("name"), str)
            }
        )
        self.listed = {}  # a unit's name -> what its process listed of it, in order
        self.over = {}  # a unit's name -> ("done", result) or ("dropped", why)
        self.cpu = None  # CPU seconds its units said in `done`, summed
        # A stop on request (spec/job-file.md section 10): whether its Drover takes one from
        # Warden (since release 0.20.0), and how it stops, as its Drover last said.
        self.takes_stop = hello.get("stop") is True
        self.stopping = None  # None, "graceful" or "at once"

    def picture(self, offered, running):
        """The job's units as Warden works them out, or None if its Drover does not say them:
        how many are listed and whether that is all; how many are over and how; those on
        offer; those held back, in listed order; and the processes that have not listed."""
        if self.procs is None:
            return None
        busy = set(offered) | set(running)
        return {
            "listed": len(self.listed),
            "final": all(p["listed"] or p["dropped"] is not None for p in self.procs.values()),
            "done": sum(1 for how, _ in self.over.values() if how == "done"),
            "dropped": sum(1 for how, _ in self.over.values() if how == "dropped"),
            "offered": list(offered),
            "held": [n for n in self.listed if n not in self.over and n not in busy],
            "unlisted": [
                n for n, p in self.procs.items() if not p["listed"] and p["dropped"] is None
            ],
        }

    def qualify(self, name):
        if name == LOAD_NAME:
            return LOAD  # Warden's own: one for the machine, whatever a job declares
        scope = self.scopes.get(name)
        if scope is None:
            return None
        if scope == "machine":
            return "m|" + name
        if scope == "project":
            return "p|%s|%s" % (self.project, name)
        return "j|%s|%s" % (self.id, name)


def _end_process(handle):
    """End the process. What it started goes with it, by Drover's job object. True if allowed."""
    return end_process(handle, ENDED)


class Log:
    """Warden's log file: every line it says, with the date, and the traceback of what ends it."""

    def __init__(self, path, echo=True):
        self.path = os.path.abspath(path)
        self.echo = echo
        self.lock = threading.Lock()
        self.lost, self.lost_at, self.lost_why = 0, None, None
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        try:
            if os.path.getsize(self.path) > LOG_MOST:
                os.replace(self.path, self.path + ".old")
        except OSError:
            pass
        self.f = open(self.path, "a", encoding="utf-8")
        try:
            faulthandler.enable(self.f)  # a fault below Python leaves its stacks here too
        except (OSError, ValueError, RuntimeError):
            pass

    def say(self, text):
        """Write a line. This never raises: a full disk ended Warden and every job through
        it (the review of 0.17.2, SE3, PL-1). What could not be written is counted, and said
        with the next line that can be."""
        with self.lock:
            self._write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
        if self.echo:
            try:
                print(time.strftime("%H:%M:%S"), text, flush=True)
            except (OSError, ValueError):
                pass  # no window to say it in

    def crash(self, where, exc):
        """Write the traceback of the exception that is ending Warden."""
        self.say(
            "warden: CRASHED in %s: %s: %s. Its traceback follows, in %s"
            % (where, exc[0].__name__, exc[1], self.path)
        )
        with self.lock:
            self._write("".join(traceback.format_exception(exc[0], exc[1], exc[2])))

    def _write(self, text):
        """Write, under the lock, with what was lost before."""
        try:
            if self.lost:
                self.f.write(
                    "%s warden: %d line(s) of this log were lost, the last at %s: %s\n"
                    % (time.strftime("%Y-%m-%d %H:%M:%S"), self.lost, self.lost_at, self.lost_why)
                )
                self.lost = 0
            self.f.write(text)
            self.f.flush()
        except (OSError, ValueError) as e:
            self.lost += 1
            self.lost_at, self.lost_why = time.strftime("%Y-%m-%d %H:%M:%S"), e


def serve_logged(server, log, die=os._exit):
    """Run the loop with every uncaught exception written to the log. An exception in the loop
    returns 1; one in a thread calls `die(1)`, since the loop cannot be told from there."""

    def in_thread(args):
        if args.exc_type is SystemExit:
            return
        log.crash(
            "the thread %s" % (args.thread.name if args.thread else "?"),
            (args.exc_type, args.exc_value, args.exc_traceback),
        )
        die(1)

    old = threading.excepthook
    threading.excepthook = in_thread
    try:
        server.serve()
    except KeyboardInterrupt:
        log.say("warden: stopped; every job connected to it ends")
    except Exception:
        log.crash("the loop", sys.exc_info())
        return 1
    finally:
        threading.excepthook = old
    return 0


def ask_state(pipe, timeout=5.0):
    """What the Warden on this pipe says of itself: its state, None if nobody listens, or False
    if something has the pipe and does not answer as a Warden."""
    state = ask(pipe, {"t": "watch", "once": True}, timeout, mute=False)
    return None if state is None else state or False


def background(pipe, args, folder=None):
    """Start a Warden with no window, outside whatever job this process is in: through WMI, so
    that one started from a Claude session outlives the app. It runs the packages in `folder`:
    an installed release's, or these. Returns (ok, text)."""
    pid, why = outside.python(["-m", "warden", "--pipe", pipe] + args, folder or HERE)
    if pid is None:
        return False, "warden: %s" % why
    t_end = time.monotonic() + 15.0
    while time.monotonic() < t_end:
        state = ask_state(pipe, 2.0)
        if state:
            return True, (
                "warden: started in the background, process %s, release %s, budget %d, listening "
                "on %s; it runs from %s; its log is %s"
                % (
                    state.get("pid"),
                    state.get("release"),
                    state.get("budget", 0),
                    pipe,
                    state.get("folder"),
                    state.get("log"),
                )
            )
        time.sleep(0.3)
    return False, (
        "warden: process %s was started and does not listen on %s after 15 s; look "
        "in its log, by default under %%TEMP%%\\lanes" % (pid, pipe)
    )


def hand_over(pipe, args, folder):
    """Run the Warden in `folder` in this window, in place of this one, and return its exit
    code. Ctrl+C reaches both; this one only waits."""
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)  # it names this checkout, and the folder is to be enough
    proc = subprocess.Popen(
        [sys.executable, "-m", "warden", "--pipe", pipe] + args, cwd=folder, env=env
    )
    while True:
        try:
            return proc.wait()
        except KeyboardInterrupt:
            pass


class Earlier:
    """What earlier Wardens left in the history: `walls` for `Times.earlier`, the highest job
    number, and what `Past.load` takes, or None if that could not be read."""

    def __init__(self, walls, numbered, loaded):
        self.walls, self.numbered, self.loaded = walls, numbered, loaded


class Server:
    def __init__(
        self,
        pipe=None,
        settings=None,
        say=print,
        grace=GRACE,
        root=None,
        silence=SILENCE,
        load=None,
        keep=history.KEEP,
        store=None,
        days=storing.DAYS,
        ports=portage.DEFAULT,
        clock=None,
        procs=None,
    ):
        # Every decision over time reads this, and a test may give one it sets (`clock.py`).
        self.clock = clock or Clock()
        # The jobs' processes, opened, looked at and ended through this (`procs.py`).
        self.procs = procs or Processes()
        self.log_path = None  # where the log is, for whoever asks the state
        self.q = queue.Queue()  # what the loop is to handle: (connection, message)
        self.settings_path = None  # the settings file, if this Warden has one
        self.temp_setting = None  # `temp` as the settings file had it at the start
        self.pipe = pipe or pipe_name()
        self.grace = grace
        self.span = tuple(ports)  # the ports Warden gives, first and last (job-file.md 6g)
        self.ports = {}  # port: the id of the job that has it
        self.port_next = None  # where the next search for ports begins
        self.silence = silence  # None: a silent Drover is never ended
        self.t_tick = None  # when the clock was last looked at
        # One root for each Warden, by its pipe: a test's Warden never empties the real one's.
        self.root = (
            os.path.abspath(root)
            if root
            else os.path.join(
                tempfile.gettempdir(),
                "lanes",
                re.sub(r"[^A-Za-z0-9._-]", "_", self.pipe.rsplit(chr(92), 1)[-1]),
            )
        )
        # The jobs' temporary folders (`folders.py`).
        self.folders = Folders(self.root, lambda text: self.say(text), self.procs)
        # Services write their output beside the temporary root, or where `main` says.
        self.services = Services(self.root + ".services", lambda text: self.say(text))
        self.d = Warden(settings or Settings())
        self.say = say
        # System load (topics/system-load.md): a resource of Warden's own. While a job holds
        # it the lanes to share are `load`, the logical processors and two unless a trial
        # says otherwise, and Warden keeps the free ones in busywork.
        self.d.declare(LOAD, 1)
        self.d.load = (LOAD, load or load_lanes())
        self.spinners = Spinners(lambda text: self.say(text))
        self.load_on = False  # the resource is held, as last looked
        self.load_off = None  # when it was let go, while its spinners rest and are kept
        self.told_budget = self.d.budget  # the lanes to share as the jobs were last told
        self.jobs = {}  # id -> Job, from `hello` to the job's end
        self.by_conn = {}
        self.decl = {}  # qualified name -> {job id: count}
        self.n = 0
        self.peak = 0  # the most lanes ever in use at once
        # The lanes by number, for drawing only (topics/monitor-api.md section 5): what holds
        # lanes -> the numbers it has, from 1. A key is ("grant", job, k), ("block", job) or
        # ("service", key). No process is bound to a processor by it, and dispatch never
        # reads it.
        self.rows = {}
        # The connections (`connections.py`), and the monitors whose watch stays open
        # (`monitors.py`; spec/monitor.md).
        self.conns = Connections(self.pipe, self.q.put, lambda text: self.say(text), self.clock)
        self.monitors = Monitors(self.state, self.conns, self.clock)
        # What ran (spec/monitor.md section 8; `past.py`): a record of everything that held
        # lanes, kept in memory for `keep` seconds after its end, whether a monitor watches
        # or not. `answers` sends what is asked of it (`answers.py`).
        self.past = history.Past(self.clock.at(), keep)
        self.times = timing.Times()  # how long each unit took when it passed, by name
        self.past.level(self.past.since, self.d.budget)
        self.shown_faults = {}  # what only shows or records -> its faults so far (SE4)
        # The history on disk (`store.py`; topics/history-store.md), if this Warden keeps one.
        self.store = (
            storing.Store(store, VERSION, lambda text: self.say(text), days, self.clock.at)
            if store
            else None
        )
        self.answers = Answers(self.past, self.store, self.conns, self.q.put, self.clock)
        self._serving = None  # the thread that runs `serve`, while it does
        self.draining = False  # asked to stop: jobs under it finish, and no new one is taken

    # ------------------------------------------------------------------ the pipe

    def start(self):
        """Open the pipe. Raises OSError if another Warden has it."""
        self.conns.open()
        self.folders.start()
        if self.store is not None:
            # Only now: the pipe is this Warden's, so no other one writes the file.
            # A file that cannot be opened now is read when it can be, on the store's thread, and
            # what it has is handed to the loop (the review of 0.21.2, WP-6).
            self.store.later = lambda: self.q.put((None, self._left_by_earlier()))
            if self.store.start():
                self._carry_on(self._left_by_earlier())
            self.past.store, self.past.used = self.store, lambda: self.d.used
            self.store.level(*self.past.levels[-1])
        self.conns.accept()

    def _left_by_earlier(self):
        """What the file, just opened, has of earlier Wardens. Changes nothing of the loop's, and
        raises nothing."""
        store, loaded = self.store, None
        try:
            recs, levels, since = storing.recent(
                store.path,
                self.past.began - self.past.keep,
                self.past.began,
                store.warden,
                self.past.most,
                store.days,
            )
            keys = {(r["warden"], r["job"]) for r in recs if "job" in r}
            loaded = (recs, levels, since, storing.jobs(store.path, keys))
        except Exception as e:  # no reason for Warden not to go on
            self.say(
                "warden: the history %s could not be read for the last %d minutes: "
                "%s: %s" % (store.path, self.past.keep / 60, type(e).__name__, e)
            )
        walls, store.walls = store.walls, []
        return Earlier(walls, store.numbered, loaded)

    def _carry_on(self, left):
        """Go on from what earlier Wardens left: the job numbers go on from the file's, their
        units' times are older than any here, and their last `keep` seconds are this one's
        record too (the owner, 2026-12-13). Jobs that came before the file could be read keep
        their numbers."""
        self.n = max(self.n, left.numbered)
        self.times.earlier(left.walls)
        # Once this Warden has let go of records of its own, theirs are too old as well.
        if left.loaded is not None and self.past.since <= self.past.began:
            self.past.load(*left.loaded)

    # ------------------------------------------------------------------ connections

    def _send(self, conn, obj, keep=False):
        """Queue a message for a connection. Never blocks: its own thread writes it."""
        self.conns.send(conn, obj, keep)

    def _drop(self, conn):
        """The connection is over: nothing more is sent on it."""
        self.conns.drop(conn)

    def _not_reading(self):
        """A client that has read nothing while a message waits for it is shown, and later its
        connection is closed (`connections.py`). Its job is then one that lost its connection."""

        def who(conn):
            job = self.by_conn.get(conn)
            return "%s (%s)" % (job.id, job.name) if job else "a connection with no job"

        self.conns.look(who, lambda conn: self._on(conn, None))

    def stop(self):
        self.q.put((None, "stop"))
        self.answers.stop()
        self.conns.stop_listening()
        # Only the serving thread ends the services. Called from another thread, as a test's
        # tearDown does, this would end them while that thread may be starting a service's
        # stop command, which then nobody waits for. The loop ends them as it leaves.
        if self._serving in (None, threading.get_ident()):
            self.services.close()
            if self.store is not None:
                self.store.close()
        # What is queued is given a moment to be written: the answer to `--stop` is among it.
        # Every job connected to it ends.
        self.conns.close()

    def serve(self):
        """The loop. Returns when `stop` is called."""
        self._serving = threading.get_ident()
        try:
            self._serve()
        finally:
            self.spinners.close()
            self.services.close()
            if self.store is not None:
                self.store.close()
            self._serving = None

    def _serve(self):
        while True:
            try:
                conn, msg = self.q.get(timeout=self._patience())
            except queue.Empty:
                conn = msg = None
            # A pass is made even if the messages never end: without this bound two clients that
            # asked for the state without a pause kept every job from its grants (the review of
            # 0.21.2, WC-8).
            until = time.monotonic() + DRAIN
            while conn is not None or msg is not None:
                if msg == "stop":
                    return
                try:
                    self._on(conn, msg)
                except Exception:
                    if conn is None or not isinstance(msg, (dict, messages.Unreadable)):
                        raise  # not one job's message: nothing to pin it on
                    self._fault(conn, msg)
                if isinstance(msg, (dict, messages.Unreadable)):  # what a connection's reader read
                    self.conns.handled(conn)
                if time.monotonic() >= until:
                    break
                try:
                    conn, msg = self.q.get_nowait()
                except queue.Empty:
                    conn = msg = None
            self._tick()
            if self.draining and not self.jobs:
                self.say(
                    "warden: process %d has no job left and stops, as asked by --stop" % os.getpid()
                )
                self._shown("the monitors' last batch", self.monitors.farewell)
                self.stop()  # the pipe closes, so a run that waited finds none
                return

    def _reload(self):
        """Read the settings file again (owner, 2026-12-02: "Read the file at start and upon an
        explicit request to reload"). The budget and the grace change at once: a lower budget
        cuts nothing off, it only starts nothing until enough has ended."""
        if not self.settings_path:
            return {
                "t": "reloaded",
                "ok": False,
                "why": "this Warden has no settings file; it was started with options",
            }
        try:
            s, notes = read_settings(self.settings_path)
        except ValueError as e:
            self.say("warden: asked to read its settings again; nothing is changed: %s" % e)
            return {"t": "reloaded", "ok": False, "why": str(e)}
        changes = []
        if s["budget"] != self.d.s.budget:
            changes.append("the budget is %d lanes, was %d" % (s["budget"], self.d.s.budget))
            self.d.s.budget = s["budget"]
            self._budget()
            self._void_blocks()
        if s["grace"] != self.grace:
            changes.append("the grace is %g s, was %g" % (s["grace"], self.grace))
            self.grace = float(s["grace"])
        if tuple(s["ports"]) != self.span:
            changes.append("the ports are %d-%d, were %d-%d" % (tuple(s["ports"]) + self.span))
            self.span = tuple(s["ports"])  # those given stay with their jobs
        if s["silence"] != self.silence:
            changes.append(
                "a silent Drover is ended after %s, was %s"
                % (_secs(s["silence"]), _secs(self.silence))
            )
            self.silence = None if s["silence"] is None else float(s["silence"])
        if (s["history"] is None) != (self.store is None):
            notes.append(
                "`history` is changed in the file; that takes effect when Warden is next started"
            )
        elif self.store is not None and s["history"] != self.store.days:
            changes.append(
                "the history is kept for %g days, was %g" % (s["history"], self.store.days)
            )
            self.store.days = s["history"]
        if s["temp"] != self.temp_setting:
            notes.append(
                "`temp` is changed in the file; that takes effect when Warden is next started"
            )
        self.say(
            "warden: settings read again from %s: %s"
            % (self.settings_path, "; ".join(changes + notes) or "nothing is changed")
        )
        return {
            "t": "reloaded",
            "ok": True,
            "settings": self.settings_path,
            "changes": changes,
            "notes": notes,
            "budget": self.d.s.budget,
            "grace": self.grace,
            "silence": self.silence,
        }

    def _budget(self):
        """Tell the jobs the lanes to share, if they are not what they were last told: the
        settings were read again, or system load was taken or let go. Every job under Warden
        is told (owner, 2026-12-04: "Yes, tell them"). A job of fixed width has its block,
        whatever the budget."""
        n = self.d.budget
        if n == self.told_budget:
            return
        self.told_budget = n
        for job in self.jobs.values():
            if job.welcomed:
                job.most = max(job.most, self.d.s.budget)
                if job.connected and not job.block:
                    self._send(job.conn, {"t": "budget", "n": n})

    def _void_why(self, job):
        return (
            "the job's width of %d is more than the budget of %d lanes, which was lowered "
            "while it waited for its block" % (job.block, self.d.s.budget)
        )

    def _void_blocks(self):
        """A block that waits and is wider than the budget, lowered under it, would never be
        granted and would stop every other job's starts: its offers are refused, as a width
        over the budget is at `hello`, and the job ends (owner, 2026-12-12: "A: void the
        block"; review of 0.17.2, AR-3). The dispatcher no longer waits for it."""
        for jid in self.d.void_blocks():
            job, dj = self.jobs.get(jid), self.d.jobs[jid]
            if job is None:
                continue
            why = self._void_why(job)
            self.say("warden: %s (%s): %s; its units are refused" % (job.id, job.name, why))
            for o in list(dj.offers):
                self.d.withdraw(jid, o.k)
                if job.connected:
                    self._send(job.conn, {"t": "no", "k": o.k, "why": why})

    def _load_holders(self):
        """The names of the jobs that hold system load, for their run or by a running unit."""
        ids = {h.job.id for h in self.d.res[LOAD].shared}
        return sorted(self.jobs[i].name for i in ids if i in self.jobs)

    def _spin(self):
        """Keep the free lanes in busywork while system load is held, and none otherwise. A
        lane in busywork is free to the dispatcher: this is called after each dispatch and
        before its `go`s are written, so a spinner rests before the unit on its lane starts
        (owner, 2026-12-08: "please switch to end at once").

        Let go, the spinners rest at once, and are ended when nothing has held it for
        `SPINNERS_KEPT`. Between two units that ask for it there is a pass with no holder,
        and to end and start them all there kept every job's grants waiting (the review of
        0.21.2, WC-7)."""
        on = self.d.loaded()
        if on != self.load_on:
            self.load_on = on
            self.load_off = None if on else self.now()
            if on:
                self.say(
                    "warden: system load is held by %s: the lanes to share are %d, not %d, "
                    "and those that nothing uses are in busywork"
                    % (", ".join(self._load_holders()) or "?", self.d.budget, self.d.s.budget)
                )
            else:
                self.spinners.set(0)
                self.say(
                    "warden: system load is let go: the lanes to share are %d again; %d "
                    "are in use" % (self.d.budget, self.d.used)
                )
        if on:
            self.spinners.set(self.d.free)
        elif self.load_off is not None and self.now() - self.load_off >= SPINNERS_KEPT:
            self.load_off = None
            self.spinners.close()

    def _fault(self, conn, msg):
        """An exception while handling one connection's message (owner, 2026-12-02: "Option 2").
        That connection is ended, so its job ends by itself with what it held freed as for any
        lost connection, and Warden goes on for the others. Called inside the `except`."""
        job = self.by_conn.get(conn)
        self.say(
            "warden: FAULT while handling `%s` from %s. That connection is ended and Warden "
            "goes on. The traceback:\n%s"
            % (
                msg.get("t") if isinstance(msg, dict) else "?",
                "%s (%s)" % (job.id, job.name) if job else "a connection with no job",
                traceback.format_exc().rstrip(),
            )
        )
        self._cut(conn)

    def _refuse(self, conn, msg, why):
        """A message that cannot be read, or says what Warden cannot use (the review of
        0.17.2, SE1 and SE2): its connection is ended, as for a fault in handling it, and
        nothing of it is stored. A `hello` is answered `no` instead: its job has nothing yet."""
        job = self.by_conn.get(conn)
        t = msg.get("t") if isinstance(msg, dict) else None
        if t == "hello" and job is None:
            self.say("warden: a `hello` is refused: %s" % why)
            self._send(conn, {"t": "no", "why": "the `hello` cannot be used: %s" % why})
            return
        self.say(
            "warden: FAULT: %s from %s is refused: %s. That connection is ended and Warden "
            "goes on"
            % (
                "`%s`" % t if t else "a message",
                "%s (%s)" % (job.id, job.name) if job else "a connection with no job",
                why,
            )
        )
        self._cut(conn)

    def _cut(self, conn):
        """End a connection for what it sent: its job is one that lost its connection."""
        job = self.by_conn.get(conn)
        if job is not None:
            self._lost(job)
        for q, ids in list(self.decl.items()):  # what a `hello` left half done
            for i in [i for i in ids if i not in self.jobs]:
                ids.pop(i)
            self._count(q)
        self._drop(conn)
        self._unwatch(conn)
        try:
            conn.close()
        except OSError:
            pass

    def now(self):
        """Seconds since Warden began, less the time the machine slept (`lanebase.awake`)."""
        return self.clock.now()

    # ------------------------------------------------------------------ what arrives

    def _on(self, conn, msg):
        if isinstance(msg, Found):
            self._shown("the answers about the past", self.answers.found, conn, msg)
            return
        if isinstance(msg, Earlier):
            self._shown("what earlier Wardens left", self._carry_on, msg)
            self.say(
                "warden: the history could be read only now: the next job is J-%d" % (self.n + 1)
            )
            return
        if isinstance(msg, messages.Unreadable):
            self._refuse(conn, msg, msg.why)
            return
        if isinstance(msg, dict) and not (self.draining and msg.get("t") == "hello"):
            # A stopping Warden says so to any `hello`, before it looks at what it says.
            why = messages.problem(msg)
            if why:
                self._refuse(conn, msg, why)
                return
        job = self.by_conn.get(conn)
        if msg is None:
            self._drop(conn)
            self._unwatch(conn)
            self.answers.forget(conn)
            if job is not None:
                self._lost(job)
            try:
                conn.close()
            except OSError:
                pass
            return
        t = msg.get("t")
        if job is not None and (t == "ping" or job.t_heard is not None):
            # A Drover that pings does so every few seconds, from the loop that does all its
            # work; whatever it sends shows that the loop is alive.
            job.t_heard = self.now()
            if job.quiet_shown and not job.ended:
                job.quiet_shown = False
                self.say("warden: %s (%s) is heard again" % (job.id, job.name))
        if t == "hello":
            self._hello(conn, msg)
        elif t == "watch":
            self._watch(conn, msg)
        elif t == "history":
            self.answers.ask(conn, msg)
        elif t == "reload":
            self._send(conn, self._reload())
        elif t == "drain":
            # --stop (owner, 2026-12-04): the jobs under it wrap up, no new job is taken, and
            # Warden exits when the last has gone. --abort is the way to drop everything.
            if not self.draining:
                self.draining = True
                self.say(
                    "warden: asked to stop: %d job(s) under it finish first, and no new "
                    "job is taken" % len(self.jobs)
                )
            self._send(conn, {"t": "draining", "jobs": len(self.jobs), "pid": os.getpid()})
        elif t == "ping":
            self._send(conn, {"t": "pong", "key": msg.get("key")})
        elif t == "stop":
            self._stop(conn, msg)
        elif job is None:
            self._send(conn, {"t": "no", "why": "say `hello` first"})
        elif t == "offer":
            self._offer(job, msg)
        elif t == "withdraw":
            for k in msg.get("k") or []:
                self.d.withdraw(job.id, k)
                if k not in self.d.jobs[job.id].grants:
                    job.units.pop(k, None)
        elif t in ("done", "void"):
            self._end_grant(job, msg, t)
        elif t in ("stuck", "unstuck"):
            # Drover says that nothing of the job runs or can start but by a grant, or that
            # this is over: what the cycle check goes by (design-server 5).
            if job.id in self.d.jobs:
                self.d.stuck(job.id, self.now(), t == "stuck")
        elif t == "units":
            self._units(job, msg)
        elif t == "drop":
            self._dropped(job, msg)
        elif t == "sated":
            # A build holds lanes it does not use and wants no more, or uses more again
            # (topics/build-wants.md; since release 0.20.1).
            if job.welcomed:
                self.d.sated(job.id, str(msg["token"]), msg.get("uses"))
        elif t == "bye":
            self._end(job)
        elif t == "stopping":
            # Its Drover stops on request, by whichever way it was asked (the owner,
            # 2026-12-13: "Yes, from either way"): for `status` and the monitors only.
            how = "at once" if msg.get("now") else "graceful"
            if job.stopping != how:
                job.stopping = how
                self.say(
                    "warden: %s (%s) is stopping on request, %s"
                    % (
                        job.id,
                        job.name,
                        "at once" if msg.get("now") else "letting what runs finish",
                    )
                )

    def _stop(self, conn, msg):
        """`drover stop JOB` (spec/job-file.md section 10; the owner, 2026-12-13): the request
        is passed to that job's Drover, which stops as for a `stop` line on its standard input.
        Warden only finds the job, by its number or a name that one running job has, and passes
        the word on; it decides nothing of the stop."""
        asked, now = msg["job"].strip(), bool(msg.get("now"))
        live = [j for j in self.jobs.values() if not j.ended]
        ident = (
            "J-" + asked[2:]
            if asked[:2].upper() == "J-"
            else "J-" + asked
            if asked.isdigit()
            else None
        )
        found = [j for j in live if j.id == ident] or [j for j in live if j.name == asked]
        job, why = (found[0] if len(found) == 1 else None), None
        if not found:
            why = "no job under this Warden is %s" % asked
        elif job is None:
            why = "%d jobs are named %s: %s; name one by its number" % (
                len(found),
                asked,
                ", ".join(j.id for j in found),
            )
        elif not job.connected:
            why = "%s (%s) has lost its connection to Warden, which cannot pass it a stop" % (
                job.id,
                job.name,
            )
        elif not job.takes_stop:
            why = (
                "%s (%s) runs under a Drover of a release before 0.20.0, which takes no "
                "stop from Warden: a line `stop` on its standard input stops it"
                % (job.id, job.name)
            )
        if why:
            self._send(conn, {"t": "no", "why": why})
            return
        self._send(job.conn, {"t": "stop", "now": now})
        self.say(
            "warden: a stop%s of %s (%s) is asked, and passed to its Drover"
            % (" at once" if now else "", job.id, job.name)
        )
        self._send(
            conn,
            {"t": "passed", "job": job.id, "name": job.name, "now": now, "stopping": job.stopping},
        )

    # ------------------------------------------------------------------ monitors

    def _watch(self, conn, msg):
        """A request for the state, once or a watch that stays open (`monitors.py`)."""
        self.monitors.watch(conn, msg)

    def _unwatch(self, conn):
        """The connection is over, or is ended: if it watched, it does so no more."""
        self.monitors.unwatch(conn)

    def _emit(self, e, **members):
        """Something happened that a difference of two states would lose (`monitors.py`)."""
        self._shown("what the monitors are told", self.monitors.emit, e, **members)

    def _note(self, step, *args, **members):
        """Put something in the record of what ran, in memory and on disk."""
        self._shown("the record of what ran", step, *args, **members)

    def _levels(self):
        """Bring what the monitors were told up to the state now."""
        self.monitors.levels()

    def _patience(self):
        """How long the loop may wait for a message: its tick, or less if an answer's next
        part is due or a monitor has something to be sent before that."""
        return self.monitors.patience(PART_WAIT if self.answers.busy() else TICK)

    # ------------------------------------------------------------------ the record

    def _record(self, key, n, block):
        """The record of what begins to hold lanes: who it is, its lanes and their numbers."""
        rec = {}
        if key[0] == "service":
            s = self.services.by_key.get(key[1])
            rec = {"service": s.name if s is not None else None, "key": key[1]}
        else:
            job = self.jobs.get(key[1])
            rec = {"job": key[1], "name": job.name if job is not None else None}
            if key[0] == "block":
                rec["block"] = True
            else:
                o = self.d.jobs[key[1]].grants[key[2]]
                rec["k"] = o.k
                if o.kind == "token":
                    rec["token"] = o.build
                else:
                    rec["unit"] = job.units.get(o.k) if job is not None else None
                    if o.expect is not None:
                        rec["expect"] = o.expect
                    if o.backstop:
                        rec["backstop"] = o.backstop
                if block is not None:
                    rec["inside"] = True
        rec.update(w=n, rows=list(self.rows.get(key, [])))
        return rec

    def _units(self, job, msg):
        """A process of the job has listed: its units, as listed. Several messages may carry
        one process's list, all but the last with `more`."""
        if job.procs is None:
            return
        for u in msg.get("units") or []:
            if isinstance(u, dict) and isinstance(u.get("unit"), str):
                job.listed.setdefault(
                    u["unit"], {k: u[k] for k in ("w", "expect", "needs", "after") if k in u}
                )
        p = job.procs.get(msg.get("process"))
        if p is not None and not msg.get("more"):
            p["listed"] = True

    def _dropped(self, job, msg):
        """Units that will never be offered, and processes that will never list."""
        if job.procs is None:
            return
        why = msg.get("why") if isinstance(msg.get("why"), str) else None
        for name in msg.get("units") or []:
            if isinstance(name, str) and job.over.get(name, ("", ""))[0] != "done":
                job.over[name] = ("dropped", why)
        for name in msg.get("processes") or []:
            p = job.procs.get(name) if isinstance(name, str) else None
            if p is not None and not p["listed"]:
                p["dropped"] = why or ""

    def _hello(self, conn, msg):
        if self.draining:
            self._send(
                conn,
                {
                    "t": "no",
                    "why": "this Warden is stopping and takes no new job; "
                    "%d job(s) under it are finishing. Run again "
                    "when it has gone" % len(self.jobs),
                },
            )
            return
        if msg.get("v") != PROTOCOL:
            self._send(
                conn,
                {
                    "t": "no",
                    "why": "this Warden speaks %s, not %s" % (PROTOCOL, msg.get("v")),
                    "speaks": [PROTOCOL],
                },
            )
            return
        self.n += 1
        job = Job(conn, "J-%d" % self.n, msg, self.now())
        job.want_ports = msg.get("ports") or 0
        if job.block and job.block > self.d.s.budget:
            self._send(
                conn,
                {
                    "t": "no",
                    "why": "a width of %d is more than the budget of %d "
                    "lanes" % (job.block, self.d.s.budget),
                },
            )
            return
        for r in msg.get("resources") or []:
            if not isinstance(r, dict) or not isinstance(r.get("name"), str):
                continue
            if r["name"] == LOAD_NAME:
                continue  # Warden's own: Drover declares it for an older Warden's sake
            job.scopes[r["name"]] = r.get("scope", "job")
            q = job.qualify(r["name"])
            count = r.get("count", 1)
            self.decl.setdefault(q, {})[job.id] = (
                count if isinstance(count, int) and count > 0 else 1
            )
            job.declared.append(q)
            self._count(q)
        for need in msg.get("needs") or []:
            if not isinstance(need, dict):
                continue
            if need.get("wait") is False:
                job.wait = False
            if "tree" in need:
                q, shown = "t|" + os.path.normcase(str(need["tree"])), str(need["tree"])
                if q not in self.d.res:
                    self.d.declare(q, 1)
            else:
                q, shown = job.qualify(need.get("name")), need.get("name")
                if q is None:
                    self._forget(job)
                    self._send(conn, {"t": "no", "why": "resource %r is not declared" % shown})
                    return
            # System load is held together by all who ask for it, however they ask.
            shared = need.get("mode") == "shared" or q == LOAD
            job.wants.append((q, shown, "shared" if shared else "place"))
        for raw in msg.get("services") or []:
            decl = clean_service(raw)
            if decl is None:
                self._forget(job)
                self._send(
                    conn,
                    {"t": "no", "why": "a service is not declared as Warden reads it: %r" % (raw,)},
                )
                return
            if decl["lanes"] > self.d.s.budget:
                self._forget(job)
                self._send(
                    conn,
                    {
                        "t": "no",
                        "why": "service %s says its work takes %d lanes, "
                        "which is more than the budget of %d"
                        % (decl["name"], decl["lanes"], self.d.s.budget),
                    },
                )
                return
            key = {"machine": "m|%s", "project": "p|" + job.project + "|%s"}.get(
                decl["scope"], "j|" + job.id + "|%s"
            ) % decl["name"]
            job.services.append((key, decl))
        temp = msg.get("temp")
        if (
            isinstance(temp, str)
            and re.fullmatch(r"J-[A-Za-z0-9._-]+", temp)
            and not os.path.exists(os.path.join(self.root, temp))
        ):
            job.temp = os.path.join(self.root, temp)
        job.handle = self.procs.open(job.pid)
        self.jobs[job.id] = job
        self.by_conn[conn] = job
        self._note(self.past.job, job.id, job.name, job.label, self.clock.at())
        if self.store is not None:
            self._note(self.store.job, job.id, job.key, job.name, job.label, self.clock.at())
        # It is admitted in the pass that follows (`_tick`), which asks the oldest job first. Asked
        # here, it took what a message just before it had freed, and an older job that waited for
        # that waited for its whole run (the review of 0.21.2, WC-6).
        if job.id in self.jobs:
            self._shown(
                "what the monitors are told",
                self.monitors.joined,
                job.id,
                lambda: self._entry(job),
            )

    def _count(self, q):
        """The count in force for a name is the smallest that a connected job declared."""
        counts = self.decl.get(q)
        if counts:
            if q in self.d.res:
                self.d.res[q].count = min(counts.values())
            else:
                self.d.declare(q, min(counts.values()))

    def _holder(self, q):
        """Who holds a resource, for a message."""
        r = self.d.res.get(q)
        for h in (list(r.places) + list(r.shared)) if r else []:
            j = h.job if isinstance(h, Hold) else self.jobs.get(h.job.id)
            if j is not None:
                return j.name
        if q == LOAD:
            # Nothing holds it, and `timing` work keeps it away.
            for dj in self.d.jobs.values():
                if dj.id in self.jobs and any(o.timing for o in dj.grants.values()):
                    return self.jobs[dj.id].name
        return None

    def _admit(self, job):
        """Give the job what it is to hold for its run, all or none, and then welcome it."""
        if job.welcomed or not job.connected:
            return
        # Its services first, all or none (DI-14): each is started if it is not running, and
        # all are asked at once so that they start side by side. The job is welcomed when
        # every one is ready.
        waits = None
        how, name, why = self.services.want_all(job.services, job.id, self.now())
        if how == "no":
            self._send(job.conn, {"t": "no", "why": why})
            self.by_conn.pop(job.conn, None)
            self._forget(job)
            return
        if how == "wait":
            waits = ("service " + name, why)
        if waits:
            if job.waits_on != waits:
                job.waits_on = waits
                self._send(job.conn, {"t": "waiting", "for": waits[0], "why": waits[1]})
            return
        # What it holds for its run, all or none: a request in the dispatcher, which stops and
        # is stopped as a unit's is (owner, 2026-12-12: "A: in the dispatcher"; DI-7).
        now = self.now()
        if job.wants:
            if job.id not in self.d.admits:
                self.d.want(job.id, now, [(q, mode) for q, _, mode in job.wants], job)
            holds = self.d.admit(job.id, now)
            if holds is None:
                # System load last: Drover's default wait limit leaves out a wait for it, and
                # so is told of it only when nothing else is in the way.
                q = min(self.d.admit_in_the_way(job.id, now), key=lambda n: n == LOAD)
                shown = next(s for w, s, _ in job.wants if w == q)
                holder = self._holder(q)
                if not job.wait:
                    self._send(job.conn, {"t": "no", "why": "busy", "for": shown, "holder": holder})
                    self.by_conn.pop(job.conn, None)
                    self._forget(job)
                    return
                if job.waits_on != (shown, holder):
                    job.waits_on = (shown, holder)
                    self._send(job.conn, {"t": "waiting", "for": shown, "holder": holder})
                return
            job.holds = holds
        if job.want_ports and not job.ports:
            # Its ports, for its whole run (owner, 2026-12-13: "For the job's run"), from
            # Warden's range and free now, never one another job has.
            got = portage.pick(job.want_ports, self.span, self.ports, self.port_next)
            if got is None:
                self._send(
                    job.conn,
                    {
                        "t": "no",
                        "why": "%d port(s) were asked for, and fewer "
                        "are free in %d-%d" % ((job.want_ports,) + self.span),
                    },
                )
                self.by_conn.pop(job.conn, None)
                self._forget(job)
                return
            job.ports = got
            for port in got:
                self.ports[port] = job.id
            self.port_next = got[-1] + 1
        if job.temp:
            why = self.folders.make(job.temp)
            if why:
                self.say("warden: %s (%s) is refused: %s" % (job.id, job.name, why))
                self._send(job.conn, {"t": "no", "why": why})
                self.by_conn.pop(job.conn, None)
                self._forget(job)
                return
        job.welcomed, job.waits_on = True, None
        job.most = self.d.s.budget
        self.d.hello(job.id, now, block=job.block)
        # A service the job shares may have been started from another declaration of the same
        # version: the job is told how its own differs, and the env the service started with.
        # What Drover does with that is Drover's (owner, 2026-12-04).
        differ = [d for d in (self.services.differs(key, decl) for key, decl in job.services) if d]
        # The lanes a service's own work takes are those of the declaration it runs from: of
        # two jobs that share it, the first one's count stands (owner, 2026-12-07).
        for key, decl in job.services:
            running = self.services.by_key.get(key)
            said = running.decl if running is not None else decl
            self.d.service(key, said["lanes"], said["busy"])
        for d in differ:
            self.say(
                "warden: %s (%s) shares service %s, which was started from a declaration "
                "that differs from its own in: %s"
                % (job.id, job.name, d["name"], ", ".join(d["differs"]))
            )
        self._send(
            job.conn,
            {
                "t": "welcome",
                "v": PROTOCOL,
                "id": job.id,
                "budget": job.block or self.d.budget,
                "block": job.block,
                "temp": job.temp,
                "services": differ,
                "first_tokens": True,
                "service_lanes": True,
                "system_load": self.d.load[1],
                "units": True,
                "timing": self.d.s.timing,
                "sated": True,
                "ports": job.ports,
                # Its units' expected times, for the order of its offers by
                # chain length (the owner, 2026-12-13): since release 0.18.1.
                "times": timing.of_job(self.times, job.key),
            },
        )
        self.say(
            "warden: %s (%s) began%s%s"
            % (
                job.id,
                job.name,
                ", at a fixed width of %d" % job.block if job.block else "",
                "  [%s]" % job.label if job.label else "",
            )
        )

    def _offer(self, job, msg):
        if not job.welcomed:
            return
        dj = self.d.jobs.get(job.id)
        for u in msg.get("units") or []:
            k = u.get("k")
            if dj is not None and (k in dj.grants or any(o.k == k for o in dj.offers)):
                # Drover numbers each offer once: a number again would lose the first grant and
                # leave what it holds held (review of 0.17.2, DI-13).
                self._send(
                    job.conn,
                    {"t": "no", "k": k, "why": "offer %s is on offer or granted already" % k},
                )
                continue
            if dj is not None and job.block and not dj.has_block and job.block > self.d.s.budget:
                self._send(job.conn, {"t": "no", "k": k, "why": self._void_why(job)})
                continue
            if "token" in u:  # one more lane for a ninja build that is running
                # `with` (since release 0.9.3): the token is offered with its build's own unit,
                # named by the `k` of that unit's offer in this same message, and is granted
                # with it or after it.
                of = u.get("with")
                dj = self.d.jobs.get(job.id)
                if of is not None and not any(
                    o.k == of and o.kind != "token" for o in (dj.offers if dj else ())
                ):
                    self._send(job.conn, {"t": "no", "k": k, "why": "its unit is not on offer"})
                    continue
                self.d.offer(
                    job.id,
                    self.now(),
                    k,
                    kind="token",
                    build=str(u["token"]),
                    of=of,
                    chain=float(u.get("chain") or 0.0),
                )
                continue
            needs = []
            for name, mode in u.get("needs") or []:
                q = job.qualify(name)
                if q is None:
                    self._send(
                        job.conn, {"t": "no", "k": k, "why": "resource %r is not declared" % name}
                    )
                    break
                needs.append((q, "shared" if mode == "shared" or q == LOAD else "place"))
            else:
                spec = {
                    "needs": needs,
                    "expect": u.get("expect"),
                    "sensitive": bool(u.get("sensitive")),
                    "chain": float(u.get("chain") or 0.0),
                }
                width = u.get("width")
                least = width[0] if width else u.get("w", 1)
                # `uses` (since version 0.10 of the text): the job's services whose own work
                # the unit causes. The lanes of each count while such a unit runs; one that
                # waits for its lanes needs them free beside the unit's own.
                keys = {decl["name"]: key for key, decl in job.services}
                uses = [n for n in u.get("uses") or [] if isinstance(n, str)]
                unknown = [n for n in uses if n not in keys]
                if unknown:
                    self._send(
                        job.conn,
                        {
                            "t": "no",
                            "k": k,
                            "why": "service %r is not one of the job's" % unknown[0],
                        },
                    )
                    continue
                if uses:
                    spec["uses"] = [keys[n] for n in uses]
                    if not job.block:
                        least += sum(
                            self.d.svc[q][0]
                            for q in set(spec["uses"])
                            if q in self.d.svc and self.d.svc[q][1] == "wait"
                        )
                # What can never fit is refused: inside a block, by the block (owner,
                # 2026-12-04: "Yes, refuse it"); otherwise by the largest budget of the settings
                # since the job began, so that a unit above a budget lowered under its job waits
                # for the budget, as one already on offer does ("Yes, it waits"). The lanes that
                # system load raises count only for a job that asks for the load itself, in its
                # header or in this unit: another job's load is let go when that job pleases
                # (owner, 2026-12-12: "A: settings', own load"; review of 0.17.2, DI-10).
                if job.block and least > job.block:
                    self._send(
                        job.conn,
                        {
                            "t": "no",
                            "k": k,
                            "why": "weight %d is above the job's width of %d" % (least, job.block),
                        },
                    )
                    continue
                most = max(job.most, self.d.s.budget)
                if any(q == LOAD for q, _ in needs) or any(q == LOAD for q, _, _ in job.wants):
                    most = max(most, self.d.load[1])
                if not job.block and least > most:
                    self._send(
                        job.conn,
                        {
                            "t": "no",
                            "k": k,
                            "why": "weight %d is above the budget of %d" % (least, most),
                        },
                    )
                    continue
                # Of the unit's lanes, those it claims and leaves idle (since version 0.16 of
                # the text): they are granted like the rest, and only shown as what they are.
                idle = u.get("backstop")
                if isinstance(idle, int) and not isinstance(idle, bool) and 0 < idle < least:
                    spec["backstop"] = idle
                # A unit of priority `timing` (since version 0.17 of the text) works above
                # normal priority, and the lanes such units work on are limited over every job.
                if u.get("priority") == "timing":
                    spec["timing"] = True
                    if any(q == LOAD for q, _ in needs) or any(q == LOAD for q, _, _ in job.wants):
                        self._send(
                            job.conn,
                            {
                                "t": "no",
                                "k": k,
                                "why": "work of priority "
                                "`timing` does not run under system load, which "
                                "this unit or its job asks for",
                            },
                        )
                        continue
                    own = (width[0] if width else u.get("w", 1)) - spec.get("backstop", 0)
                    if own > self.d.s.timing:
                        self._send(
                            job.conn,
                            {
                                "t": "no",
                                "k": k,
                                "why": "it wants %d lanes at "
                                "priority `timing`, and all jobs together have %d"
                                % (own, self.d.s.timing),
                            },
                        )
                        continue
                if width:
                    spec.update(kind="tool", width=(width[0], width[1]))
                else:
                    spec.update(w=u.get("w", 1))
                self.d.offer(job.id, self.now(), k, **spec)
                job.units[k] = u.get("unit", "?")
                self.d.begins(job.id, str(job.units[k]))  # a build's key is its unit's
                job.over.pop(job.units[k], None)  # offered again: it is not over

    def _end_grant(self, job, msg, t):
        k = msg.get("k")
        dj = self.d.jobs.get(job.id)
        if dj is None or k not in dj.grants:
            return
        at = self.clock.at()  # one moment for the monitors and for the record
        slept = False
        if dj.grants[k].kind == "token":
            self._emit("token", job=job.id, k=k, build=dj.grants[k].build, on=False, at=at)
            self._note(self.past.end, ("grant", job.id, k), at, end=t)
        elif t == "done":
            said = {"result": msg.get("result"), "wall": msg.get("wall"), "cpu": msg.get("cpu")}
            self._emit("done", job=job.id, k=k, unit=job.units.get(k), at=at, **said)
            # A run the machine slept through is kept in the record, and is no measure of the
            # unit's time (owner, 2026-12-13: "Drop them").
            t_go = dj.grants[k].t_go
            slept = t_go is not None and self.clock.slept_since(t_go)
            self._note(
                self.past.end,
                ("grant", job.id, k),
                at,
                end=t,
                **dict(said, slept=True) if slept else said,
            )
        else:
            self._emit("void", job=job.id, k=k, unit=job.units.get(k), at=at)
            self._note(self.past.end, ("grant", job.id, k), at, end=t)
        if t == "done":
            job.done += dj.grants[k].kind != "token"
            if dj.grants[k].kind != "token" and k in job.units:
                job.over[job.units[k]] = ("done", msg.get("result"))
                if msg.get("result") == "pass" and not slept:
                    # A passing run's wall time is kept by the unit's name, for its
                    # expected time, unless the machine slept while it ran. Shown and used for
                    # the order of a job's offers only: nothing in dispatch reads it.
                    self.times.passed(job.key + (job.units[k],), msg.get("wall"))
            cpu = msg.get("cpu")
            if isinstance(cpu, (int, float)) and not isinstance(cpu, bool) and cpu >= 0:
                job.cpu = (job.cpu or 0.0) + cpu
            self.d.done(job.id, k, self.now(), msg.get("wall"))
        else:
            self.d.void(job.id, k, self.now(), msg.get("ran"))
        job.units.pop(k, None)

    # ------------------------------------------------------------------ a job's end

    def _lost(self, job):
        """The connection closed with no `bye`: free nothing while its process may be running."""
        job.connected = False
        self.by_conn.pop(job.conn, None)
        if job.handle is None or self.procs.exited(job.handle):
            self._end(job, "exited")
        else:
            job.t_lost = self.now()
            self.say(
                "warden: %s (%s) lost its connection; process %s is still running, and "
                "keeps what it has. It has %g s to exit" % (job.id, job.name, job.pid, self.grace)
            )
            self.d.lost(job.id)  # nothing more of it can start, and nothing waits for it

    def _forget(self, job, how="refused"):
        self._shown(
            "what the monitors are told",
            self.monitors.went,
            job.id,
            how,
            done=job.done,
            **{"for": round(self.now() - job.t_hello, 1)},
        )
        self.services.leave(job.id, self.now())
        # What it held for its run: also for a job refused after its holds were granted, for
        # its ports (the review of 0.21.2, WC-1), which `_end` never reaches.
        for q, hold in job.holds:
            self.d.res[q].places.discard(hold)
            self.d.res[q].shared.discard(hold)
        job.holds = []
        for port in job.ports:
            if self.ports.get(port) == job.id:
                del self.ports[port]
        self.d.unwant(job.id)
        for q in job.declared:
            self.decl.get(q, {}).pop(job.id, None)
        if self.jobs.pop(job.id, None) is not None:
            self._note(self.past.went, job.id, self.clock.at())
            if self.store is not None:
                self._note(self.store.went, job.id, self.clock.at())
        if job.handle:
            self.procs.close(job.handle)
            job.handle = None
        self._sweep()

    def _end(self, job, how="over"):
        """The job is over: `over` by its own word, `exited` if its connection went first."""
        if job.id not in self.jobs:
            return
        if job.id in self.d.jobs:
            self.d.bye(job.id)
        self._note(self.past.gone, job.id, self.clock.at())
        self.by_conn.pop(job.conn, None)
        if job.welcomed:
            self.say(
                "warden: %s (%s) is over: %d unit(s) done in %.0f s"
                % (job.id, job.name, job.done, self.now() - job.t_hello)
            )
        if job.temp:
            # Its folder goes once its process has: the handle moves to the folder's entry.
            self.folders.later(job.temp, job.handle, self.now())
            job.handle = None
        self._forget(job, how)

    def _sweep(self):
        """Drop the resources nobody declares or holds, and set the counts of the rest."""
        for q in list(self.d.res):
            r = self.d.res[q]
            if q == LOAD:
                continue  # Warden's own: it is there while Warden is
            if q.startswith("t|"):
                if (
                    not r.places
                    and not r.shared
                    and not any(q == w for j in self.jobs.values() for w, _, _ in j.wants)
                ):
                    del self.d.res[q]
                continue
            if self.decl.get(q):
                r.count = min(self.decl[q].values())
            elif not r.places and not r.shared:
                del self.d.res[q]
                self.decl.pop(q, None)

    # ------------------------------------------------------------------ the clock

    def _silent(self, job):
        """Seconds a connected job whose Drover pings has sent nothing; None if it is not
        judged: it has never pinged, its connection is gone, or no silence ends a job."""
        if self.silence is None or job.t_heard is None or not job.connected:
            return None
        return max(0.0, self.now() - job.t_heard)

    def _silence(self):
        """A Drover that hangs with its connection whole (design-server 8.2; owner, 2026-12-04:
        "Yes, both"). Its pings come from its main loop, so one that has pinged and now sends
        nothing is not running that loop. It is shown first, and after `silence` seconds its
        process is ended, as that of a Drover whose connection is gone: its job object ends
        its units, and what it held is free once the process is seen to have exited."""
        now = self.now()
        step, self.t_tick = (0.0 if self.t_tick is None else now - self.t_tick), now
        if step > CLOCK_GAP:
            # Warden itself did not look for a while (the machine slept, a debugger, slow file
            # work): that time is nobody's silence.
            for job in self.jobs.values():
                if job.t_heard is not None:
                    job.t_heard = min(now, job.t_heard + step)
        for job in list(self.jobs.values()):
            quiet = self._silent(job)
            if quiet is None or job.ended:
                continue
            if quiet >= self.silence:
                job.ended = True
                if job.handle is not None and self.procs.end(job.handle, ENDED):
                    self.say(
                        "warden: %s (%s) sent nothing for %.0f s, with its connection "
                        "whole; process %s was ended" % (job.id, job.name, quiet, job.pid)
                    )
                else:
                    self.say(
                        "warden: %s (%s) sent nothing for %.0f s, and process %s could not "
                        "be ended (error %d); it keeps what it has"
                        % (job.id, job.name, quiet, job.pid, ctypes.get_last_error())
                    )
            elif quiet >= min(SILENCE_SHOWN, self.silence / 2) and not job.quiet_shown:
                job.quiet_shown = True
                self.say(
                    "warden: %s (%s) has sent nothing for %.0f s, with its connection "
                    "whole: its Drover may hang. Process %s is ended if this lasts %.0f s "
                    "more" % (job.id, job.name, quiet, job.pid, self.silence - quiet)
                )

    def _tick(self):
        """One look at everything, after the messages that came. The order is load-bearing:
        1. clients that do not read; Drovers that are silent (a closed connection is a lost
           job before anything below looks at the jobs);
        2. jobs whose process has exited are over, and those past their grace are ended;
        3. the folders of jobs that are over; the services, whose failures their jobs are told;
        4. admission, the oldest `hello` first; the budget, the dispatch, the budget again (a
           unit that holds system load was granted), the spinners;
        5. the grants and levels sent to the jobs;
        6. the lanes' numbers and the record, after the grants, so that each has its numbers
           when the monitors are told of it; the next parts of the answers about the past;
        7. the cycle check and what each job waits for, on the dispatch as it now stands;
        8. the monitors' batches last, so that they have all of this pass."""
        self._not_reading()
        self._silence()
        for job in list(self.jobs.values()):
            if not job.connected and (job.handle is None or self.procs.exited(job.handle)):
                self.say("warden: %s (%s) has exited; what it held is free" % (job.id, job.name))
                self._end(job, "exited")
            elif not job.connected and not job.ended and self.now() - job.t_lost >= self.grace:
                # Its units end with it, by its job object. What it held is free when the
                # process is seen to have exited, at a later look.
                job.ended = True
                if self.procs.end(job.handle, ENDED):
                    self.say(
                        "warden: %s (%s) did not exit within %g s of losing its connection; "
                        "process %s was ended" % (job.id, job.name, self.grace, job.pid)
                    )
                else:
                    self.say(
                        "warden: %s (%s) did not exit within %g s, and process %s could not "
                        "be ended (error %d); it keeps what it has"
                        % (job.id, job.name, self.grace, job.pid, ctypes.get_last_error())
                    )
        self.folders.look(self.now())
        for what, name, why, users in self.services.tick(self.now()):
            for job in [self.jobs[i] for i in users if i in self.jobs]:
                if what == "failed" and not job.welcomed:
                    self._send(job.conn, {"t": "no", "why": why})
                    self.by_conn.pop(job.conn, None)
                    self._forget(job)
                elif job.connected:
                    self._send(job.conn, {"t": "service", "name": name, "gone": True, "why": why})
        for job in sorted(self.jobs.values(), key=lambda j: j.t_hello):
            # One job's admission is that job's: its folder, its services' start (the review
            # of 0.17.2, SE2). A fault there ends its connection, as one in its message does.
            try:
                self._admit(job)
            except Exception:
                self.say(
                    "warden: FAULT while admitting %s (%s). Its connection is ended and "
                    "Warden goes on. The traceback:\n%s"
                    % (job.id, job.name, traceback.format_exc().rstrip())
                )
                if job.connected:
                    self._cut(job.conn)
                else:
                    self._forget(job)
        self._budget()  # a job that holds system load was admitted, or one left
        msgs = self.d.dispatch(self.now())
        self._budget()  # a unit that holds it was granted
        self._spin()
        went = []  # the grants of this pass, for the monitors
        for m in msgs:
            job = self.jobs.get(m[1])
            if m[0] == "go" and job is not None and self.monitors.watchers:
                went += [(job, k) for k in [m[2]] + list(m[4])]
            if job is None or not job.connected:
                continue
            if m[0] == "go":
                go = {"t": "go", "k": m[2], "w": m[3]}
                if m[4]:
                    go["tokens"] = list(m[4])  # a build's tokens granted with its unit
                self._send(job.conn, go)
            elif m[0] == "level":
                self._send(job.conn, {"t": "level", "token": m[2], "most": m[3], "spare": m[4]})
            elif m[0] == "block":
                self._send(job.conn, {"t": "block", "lanes": m[2]})
                self.say("warden: %s (%s) has its %d lanes" % (job.id, job.name, m[2]))
        self.peak = max(self.peak, self.d.used)
        # What is only shown or recorded ends no job (owner, 2026-12-11: "Yes, guard them").
        self._shown("the lanes' numbers and the record", self._said, went)
        self._shown("the answers about the past", self.answers.parts)
        self._cycle()
        # A welcomed job with units on offer and none running is told what it waits for, and
        # who holds it, when that changes: Drover says it early in a wait and at its wait
        # limit (owner, 2026-12-04; since release 0.7.0).
        stops = self.d._stops(self.now())
        for job in self.jobs.values():
            if not job.welcomed or not job.connected:
                continue
            wait = self._waits(job, stops)
            if wait is None:
                job.told = None
            elif wait != getattr(job, "told", None):
                job.told = wait
                self._send(job.conn, dict(wait, t="waiting"))
            # The lanes its `timing` units wait for, and nothing else, when that changes: only
            # Warden knows what such a unit waits for, and Drover asks the job's own builds for
            # those lanes as it does for its other units (owner, 2026-12-11).
            lacks = self.d.timing_lacks(job.id, stops)
            if lacks != job.lacks:
                job.lacks = lacks
                self._send(job.conn, {"t": "lacks", "lanes": lacks})
        self._shown("the monitors' batches", self.monitors.batches)

    def _shown(self, what, step, *args, **members):
        """Run a step that only shows or records (the review of 0.17.2, SE4; owner,
        2026-12-11: "Yes, guard them"). A fault there ends no job: it is said, with its
        traceback the first time and counted after, the monitors are dropped, since what they
        were told may now be wrong, and so are the answers about the past still being sent.
        They start afresh when they ask again."""
        try:
            step(*args, **members)
        except Exception:
            self._fault_shown(what, "the monitors are dropped and ")
            for conn in set(self.monitors.watchers) | self.answers.connections():
                self._drop(conn)
                self._unwatch(conn)
                self.answers.forget(conn)
                try:
                    conn.close()
                except OSError:
                    pass
            self.monitors.forget()

    def _fault_shown(self, what, how=""):
        """Say a fault in what only shows or records: with its traceback the first time, and
        then counted. Called inside the `except`."""
        n = self.shown_faults.get(what, 0) + 1
        self.shown_faults[what] = n
        if n == 1:
            self.say(
                "warden: FAULT in %s. No job ends: %sWarden goes on. The traceback:\n%s"
                % (what, how, traceback.format_exc().rstrip())
            )
        elif n in (10, 100, 1000) or n % 10000 == 0:
            self.say(
                "warden: FAULT in %s, %d times so far; the same is not said again but "
                "at these counts" % (what, n)
            )

    def _said(self, went):
        """Number the lanes, tell the monitors of this pass's grants, and keep the record."""
        self._number()
        # A grant is said with the numbers of its lanes, which it has only now; in the
        # order in which the state lists the grants.
        grants = [
            (job, self.d.jobs[job.id].grants.get(k)) for job, k in went if job.id in self.d.jobs
        ]
        for job, o in sorted(
            (g for g in grants if g[1] is not None), key=lambda g: (g[1].t_go, g[1].seq)
        ):
            rows = self.rows.get(("grant", job.id, o.k), [])
            at = (self.past.open.get(("grant", job.id, o.k)) or {}).get("from")
            if o.kind == "token":
                self._emit("token", job=job.id, k=o.k, build=o.build, on=True, rows=rows, at=at)
            else:
                self._emit(
                    "go",
                    job=job.id,
                    k=o.k,
                    unit=job.units.get(o.k),
                    w=o.got,
                    rows=rows,
                    at=at,
                    **dict({} if o.expect is None else {"expect": o.expect}, **self._marks(o)),
                )
        now = self.clock.at()
        self.past.level(now, self.d.budget)
        self.past.prune(now)

    def _cycle(self):
        """The cycle check (design-server 5; owner, 2026-12-04: "Build it"). Jobs that hold a
        resource for their whole run, each stuck and waiting for what another holds, would wait
        until their wait limits. The job whose `stuck` came last closed the cycle: its units
        on offer are refused, so they are not run, the job ends, and what it held is free."""
        found = self.d.cycle(self.now())
        if not found:
            return
        last, ks, members = found

        def shown(names):
            return ", ".join(q.split("|")[-1] for q in names)

        lines = [
            "%s holds %s, waits for %s"
            % (self.jobs[i].name if i in self.jobs else i, shown(holds), shown(waits))
            for i, holds, waits in members
        ]
        job = self.jobs.get(last)
        for k in ks:
            self.d.withdraw(last, k)
            if job is not None:
                job.units.pop(k, None)
                if job.connected:
                    self._send(job.conn, {"t": "no", "k": k, "why": "cycle", "cycle": lines})
        self.say(
            "warden: a cycle of jobs that each hold what another waits for: %s. %d unit(s) "
            "of %s (%s), which closed it, are refused"
            % ("; ".join(lines), len(ks), last, job.name if job else "?")
        )

    # ------------------------------------------------------------------ the state, for watchers

    def _waits(self, job, stops=None):
        """What a job waits for, with nothing of its own running: {"for", "holder"}, or None."""
        dj = self.d.jobs.get(job.id)
        if not job.welcomed and job.waits_on and job.waits_on[0].startswith("service "):
            return {"for": job.waits_on[0], "holder": None, "why": job.waits_on[1]}
        if not job.welcomed and job.waits_on:
            return {"for": job.waits_on[0], "holder": job.waits_on[1]}
        if dj is not None and dj.offers and not dj.grants:
            # What is in the way now: a unit that waited for a resource may wait for lanes by
            # now, which Drover's default limit leaves out.
            stops = self.d._stops(self.now()) if stops is None else stops
            held = [n for o in dj.offers for n in self.d.in_the_way(o, stops)]
            if held:
                # Another resource before system load, which that limit leaves out too.
                q = min(held, key=lambda n: n == LOAD)
                return {"for": q.split("|")[-1], "holder": self._holder(q)}
            if all(self.d.timing_bars(o) for o in dj.offers):
                # A wait for lanes, if for lanes of a kind: Drover's default limit leaves it out.
                by = [
                    self.jobs[j.id].name
                    for j in self.d.jobs.values()
                    if j.id in self.jobs and any(o.timing for o in j.grants.values())
                ]
                return {"for": TIMING_LANES, "holder": by[0] if by else None}
            return {"for": LANES, "holder": None}
        return None

    def _stuck(self, job):
        """Seconds a job has not read what waits for it, once that is long enough to show."""
        stuck = self.conns.stuck(job.conn) if job.connected else 0.0
        return round(stuck, 1) if stuck >= connections.NOT_READING else None

    def _number(self):
        """Give what holds lanes its numbers, and take back those of what has ended
        (`rows.py`); then begin and end the record of what ran with them. Run from the tick,
        after the dispatch: `state()` only reads the numbers."""
        want = numbering.wants(self.d)
        self.rows = numbering.assign(self.rows, want)
        # The record of what ran (`past.py`) begins and ends with the numbers. A grant's end
        # is on record already, by its `done` or `void`, with what that said.
        at = self.clock.at()
        for key in [key for key in self.past.open if key not in want]:
            if key[0] == "grant":
                # A grant that ended with no `done` or `void` of its own: a build's first
                # tokens, which end with its unit. The monitors are told here, or they keep
                # its lanes until the job ends (the review of 0.17.2, PL-5).
                rec = self.past.open[key]
                if "token" in rec:
                    self._emit("token", job=key[1], k=key[2], build=rec["token"], on=False, at=at)
                else:
                    self._emit("void", job=key[1], k=key[2], unit=rec.get("unit"), at=at)
            self.past.end(key, at, end="over" if key[0] == "service" else "gone")
        for key in want:
            if key not in self.past.open:
                self.past.begin(key, at, self._record(key, want[key][2], want[key][3]))

    def _expected(self, job, dj, units, running):
        """Put into `units` the expected time of each unit that waits or runs, and return
        the job's expected end (`times.py`; topics/history-store.md sections 4 and 5): when,
        by the machine's clock, or None; the lane-seconds of the units that wait; and how
        many units have no expected time. The end is the simple figure, and is said anew
        only when it has moved by a second, so that a job that goes as expected says it
        once."""
        waiting = units["offered"] + units["held"]
        times = units["times"] = timing.shown(self.times, job.key, job.listed, waiting + running)

        def secs(name):
            return times[name][0] if name in times else None

        def most(name):
            return times[name][1] if name in times else None

        def lanes(name):
            w = (job.listed.get(name) or {}).get("w")
            return w if isinstance(w, int) and not isinstance(w, bool) and w > 0 else 1

        # A build's time left is on every lane it holds, its tokens' too: they are among the
        # job's lanes, and no other unit has them until it gives them back.
        left, rest, unknown = timing.end(
            [(secs(n), lanes(n)) for n in waiting],
            [
                (
                    secs(job.units[o.k]),
                    most(job.units[o.k]),
                    o.got + dj.out(job.units[o.k]),
                    self.now() - o.t_go,
                )
                for o in (dj.grants.values() if dj else ())
                if o.kind != "token" and o.k in job.units
            ],
            dj.lanes if dj else 0,
            units["final"],
        )
        at = None if rest is None else self.clock.at() + rest
        if at is not None and job.end_at is not None and abs(at - job.end_at) < timing.SETTLE:
            at = job.end_at
        elif at is not None:
            at = float(round(at))
        job.end_at = at
        return {"at": at, "left": round(left, 1), "unknown": unknown}

    @staticmethod
    def _marks(o):
        """What a unit's grant says of itself only when there is something to say."""
        return dict(
            {"backstop": o.backstop} if o.backstop else {},
            **({"priority": "timing"} if o.timing else {}),
        )

    def _entry(self, job):
        """One job, as the state has it."""
        dj = self.d.jobs.get(job.id)
        wait = self._waits(job)
        quiet = self._silent(job) if job.quiet_shown else None
        running = sorted(job.units[k] for k in (dj.grants if dj else ()) if k in job.units)
        units = job.picture(
            [job.units[o.k] for o in (dj.offers if dj else ()) if o.k in job.units], running
        )
        expected = None
        if units:
            try:
                expected = self._expected(job, dj, units, running)
            except Exception:
                self._fault_shown("the expected times")
        # What runs, each with the numbers of its lanes: a unit by its name, a build's
        # further lane by the build's. In the order of their `go`.
        grants = [
            dict(
                {
                    "k": o.k,
                    "rows": self.rows.get(("grant", job.id, o.k), []),
                    "for": round(self.now() - o.t_go, 1),
                },
                **(
                    {"token": o.build}
                    if o.kind == "token"
                    else dict({"unit": job.units.get(o.k)}, **self._marks(o))
                ),
            )
            for o in sorted(dj.grants.values() if dj else (), key=lambda o: (o.t_go, o.seq))
        ]
        return {
            "id": job.id,
            "name": job.name,
            "label": job.label,
            "pid": job.pid,
            "temp": job.temp,
            "connected": job.connected,
            "welcomed": job.welcomed,
            "not_reading": self._stuck(job),
            "silent": None if quiet is None else round(quiet, 1),
            "stuck": bool(dj and dj.stuck is not None),
            "stopping": job.stopping,
            "ends_in": None
            if job.ended
            else round(max(0.0, self.silence - quiet), 1)
            if quiet is not None
            else None
            if job.connected or job.t_lost is None
            else round(max(0.0, self.grace - (self.now() - job.t_lost)), 1),
            "block": job.block,
            "has_block": bool(dj and dj.has_block),
            "lanes": dj.lanes if dj else 0,
            "offered": sum(1 for o in dj.offers if dj.begun(o)) if dj else 0,
            "running": running,
            "grants": grants,
            "block_rows": self.rows.get(("block", job.id), []),
            # A job whose Drover says its units: `done` counts units, not tries, and
            # `total` is known once every process has listed.
            "done": units["done"] if units else job.done,
            "total": units["listed"] if units and units["final"] else job.total,
            "units": units,
            "expected": expected,
            "cpu": None if job.cpu is None else round(job.cpu, 3),
            "wait": wait,
            "builds": {
                b: {"out": dj.out(b), "most": most}
                for b, most in (dj.level.items() if dj else ())
                if dj.out(b) or any(o.build == b for o in dj.offers)
            },
            "holds": [shown for _, shown, _ in job.wants] if job.welcomed else [],
            "for": round(self.now() - job.t_hello, 1),
        }

    def state(self):
        """Warden's state, as `status` and a monitor have it (spec/monitor.md). It only reads:
        the lanes' numbers and the record are made in the tick."""
        counting = self.d.counting()
        return {
            "t": "state",
            "v": PROTOCOL,
            "release": VERSION,
            "spec": SPEC,
            "at": self.clock.at(),
            "budget": self.d.budget,
            "used": self.d.used,
            "load": {
                "lanes": self.d.load[1],
                "usual": self.d.s.budget,
                "held": self.d.loaded(),
                "holders": self._load_holders(),
                "spinning": self.spinners.spinning,
            },
            "peak": self.peak,
            "timing": {"lanes": self.d.s.timing, "used": self.d.timing_used},
            "jobs": [
                self._entry(job) for job in sorted(self.jobs.values(), key=lambda j: j.t_hello)
            ],
            "temp": self.root,
            "pid": os.getpid(),
            "folder": HERE,
            "log": self.log_path,
            "settings": self.settings_path,
            "draining": self.draining,
            "store": self.store.picture() if self.store is not None else None,
            "services": [
                dict(
                    s, counting=s["key"] in counting, rows=self.rows.get(("service", s["key"]), [])
                )
                for s in self.services.state(self.now())
            ],
            "leaving": [e[0] for e in self.folders.leaving],
            "left": list(self.folders.left),
        }


def lanes_dir():
    """Where Warden keeps what must last: its settings, its log, later its history (owner,
    2026-12-02). Only a Warden outside the Claude app is to use it: inside the app what is
    written under %LOCALAPPDATA% goes to a copy that nothing outside sees."""
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Lanes")


DEFAULTS = {
    "budget": Settings.budget,
    "grace": GRACE,
    "silence": SILENCE,
    "temp": None,
    "history": storing.DAYS,
    "ports": list(portage.DEFAULT),
}
SILENCE_LEAST = 30.0  # the least `silence` the settings file may name: Drover pings every 5 s


def _secs(v):
    return "never" if v is None else "%g s" % v


def read_settings(path):
    """The settings file: (settings, notes). A file that is not there is written with the
    defaults. Raises ValueError, with words for a person, if it cannot be used."""
    notes = []
    if not os.path.exists(path):
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(DEFAULTS, f, indent=2)
                f.write("\n")
            notes.append("%s was not there and is written with the defaults" % path)
        except OSError as e:
            raise ValueError("%s cannot be written (%s)" % (path, e.strerror or e)) from e
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as e:
        raise ValueError("%s cannot be read (%s)" % (path, e.strerror or e)) from e
    except ValueError as e:
        raise ValueError("%s is not JSON: %s" % (path, e)) from e
    if not isinstance(data, dict):
        raise ValueError("%s is to hold one JSON object" % path)
    out = dict(DEFAULTS)
    for k, v in data.items():
        if k not in DEFAULTS:
            notes.append("`%s` in %s is not a setting and is ignored" % (k, path))
        elif k == "budget" and not (isinstance(v, int) and not isinstance(v, bool) and v >= 1):
            raise ValueError("`budget` in %s is to be a whole number of lanes, 1 or more" % path)
        elif k == "grace" and not (
            isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
        ):
            raise ValueError("`grace` in %s is to be a number of seconds, 0 or more" % path)
        elif k == "silence" and not (
            v is None
            or (isinstance(v, (int, float)) and not isinstance(v, bool) and v >= SILENCE_LEAST)
        ):
            raise ValueError(
                "`silence` in %s is to be a number of seconds, %g or more, or null "
                "for never" % (path, SILENCE_LEAST)
            )
        elif k == "history" and not (
            v is None
            or (isinstance(v, (int, float)) and not isinstance(v, bool) and 1 <= v <= 36500)
        ):
            raise ValueError(
                "`history` in %s is to be a number of days, 1 or more, or null for "
                "no history" % path
            )
        elif k == "temp" and not (v is None or (isinstance(v, str) and os.path.isabs(v))):
            raise ValueError("`temp` in %s is to be null or a folder's full path" % path)
        elif k == "ports" and portage.span_of(v) is None:
            raise ValueError(
                "`ports` in %s is to be [first, last], ports from 1024 to 65535" % path
            )
        else:
            out[k] = v
    return out, notes


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser(
        prog="python -m warden",
        description="Warden, the machine-wide "
        "server of Lanes: a prototype. On the usual pipe its settings "
        "come from the file warden.json in %%LOCALAPPDATA%%\\Lanes, "
        "read at its start and on --reload.",
    )
    ap.add_argument(
        "--pipe",
        metavar="NAME",
        help="the pipe to listen on (default: WARDEN_PIPE, or one for this user)",
    )
    ap.add_argument(
        "--settings",
        metavar="FILE",
        help="the settings file (default, on the "
        "usual pipe only: warden.json in %%LOCALAPPDATA%%\\Lanes)",
    )
    ap.add_argument(
        "--budget",
        type=int,
        metavar="N",
        help="lanes to share (default %d). Only "
        "with no settings file: on a pipe of its own, for a trial" % Settings.budget,
    )
    ap.add_argument(
        "--load",
        type=int,
        metavar="N",
        help="lanes to share while a job holds "
        "system load (default: the logical processors and two, %d here). For a "
        "trial on a pipe of its own" % load_lanes(),
    )
    ap.add_argument(
        "--ports",
        metavar="FIRST-LAST",
        help="the ports Warden gives to the processes that ask for one (default "
        "%d-%d). Only with no settings file" % portage.DEFAULT,
    )
    ap.add_argument(
        "--grace",
        type=float,
        metavar="SECONDS",
        help="how long a Drover whose connection is gone has to exit before it is "
        "ended (default %g). Only with no settings file" % GRACE,
    )
    ap.add_argument(
        "--silence",
        type=float,
        metavar="SECONDS",
        help="how long a Drover that has pinged may send nothing, its connection "
        "whole, before it is ended (default %g; 0 for never). Only with no settings "
        "file" % SILENCE,
    )
    ap.add_argument(
        "--temp",
        metavar="FOLDER",
        help="the root of temporary directories, which "
        "Warden empties as it starts (default: one under %%TEMP%%\\lanes). Only "
        "with no settings file",
    )
    ap.add_argument(
        "--log",
        metavar="FILE",
        help="the log file: every line Warden says, and "
        "the traceback of whatever ends it (default: warden.log beside the settings "
        "file, or with none the name of the temporary root with .log added)",
    )
    ap.add_argument(
        "--history",
        metavar="FILE",
        help="keep what ran in this file, for a trial. "
        "Only with no settings file; with one it is history.db beside it, for the "
        "days that `history` says there",
    )
    ap.add_argument(
        "--background",
        action="store_true",
        help="start Warden with no window, outside the Claude app if this is inside it, and return",
    )
    ap.add_argument(
        "--stop",
        action="store_true",
        help="have the Warden that is listening "
        "stop: the jobs under it finish, no new job is taken, and it exits when the "
        "last has gone. The command waits for that; interrupting it does not undo "
        "the request",
    )
    ap.add_argument(
        "--abort",
        action="store_true",
        help="end the Warden that is listening at once, and with it every job under it",
    )
    ap.add_argument(
        "--reload",
        action="store_true",
        help="have the Warden that is listening read its settings file again",
    )
    ap.add_argument(
        "--install",
        metavar="X.Y.Z",
        help="install that release of Warden, out of its tag in this checkout's git. The "
        "machine's Warden is the newest installed, from its next start on; the last %d are "
        "kept" % install.KEEP,
    )
    ap.add_argument(
        "--uninstall",
        metavar="X.Y.Z",
        help="remove that installed release, unless it runs",
    )
    ap.add_argument(
        "--installed",
        action="store_true",
        help="list the releases that are installed, and which one runs",
    )
    a = ap.parse_args(argv)
    pipe = a.pipe or pipe_name()
    usual = installed.usual(pipe)
    inside = bool(os.environ.get("CLAUDECODE"))
    # The settings file is in force on the usual pipe, or when one is named. A Warden running
    # inside the Claude app would read and write the app's copy of that folder, so it takes
    # options instead; one started from there with --background runs outside and takes the file.
    filed = bool(a.settings) or (usual and (a.background or not inside))
    given = [
        n
        for n in ("budget", "grace", "silence", "temp", "history", "ports")
        if getattr(a, n) is not None
    ]
    if a.ports is not None and portage.span_of(a.ports) is None:
        print("warden: --ports is to be FIRST-LAST, ports from 1024 to 65535, not %r" % a.ports)
        return 2
    state = ask_state(pipe)
    if a.install:
        return install.command("put", a.install, state=state)
    if a.uninstall:
        return install.command("away", a.uninstall, state=state)
    if a.installed:
        return install.show(state)
    if a.stop:
        if not state:
            print("warden: none is listening on %s" % pipe)
            return 1
        got = ask(pipe, {"t": "drain"})
        if not got or got.get("t") != "draining":
            print(
                "warden: process %s did not answer the request to stop; it may run code from "
                "before there was one. --abort ends it at once, with every job under it"
                % state.get("pid")
            )
            return 1
        print(
            "warden: process %s is stopping: %d job(s) under it finish first, and no new job "
            "is taken. Waiting for it to go (--abort ends it at once)"
            % (state.get("pid"), got.get("jobs", 0))
        )
        sys.stdout.flush()
        left = got.get("jobs", 0)
        try:
            while True:
                time.sleep(0.5)
                now = ask_state(pipe)
                if not now:
                    break
                if len(now.get("jobs", ())) != left:
                    left = len(now.get("jobs", ()))
                    print("warden: %d job(s) left" % left)
                    sys.stdout.flush()
        except KeyboardInterrupt:
            print(
                "warden: no longer waiting; process %s still stops when its jobs are over"
                % state.get("pid")
            )
            return 1
        print("warden: process %s has stopped" % state.get("pid"))
        return 0
    if a.abort:
        if not state:
            print("warden: none is listening on %s" % pipe)
            return 1
        handle = _open_process(state.get("pid") or 0)
        ok = bool(handle) and _end_process(handle)
        if handle:
            _close(handle)
        if ok and state.get("log"):
            # An ended process says nothing; without this line its log would end as after a
            # fault that left no trace.
            try:
                with open(state["log"], "a", encoding="utf-8") as f:
                    f.write(
                        time.strftime("%Y-%m-%d %H:%M:%S ") + "warden: process %s was ended "
                        "by --abort, with %d job(s) under it\n"
                        % (state.get("pid"), len(state.get("jobs", ())))
                    )
            except OSError:
                pass
        print(
            "warden: process %s %s; %d job(s) were under it"
            % (
                state.get("pid"),
                "is ended" if ok else "could not be ended",
                len(state.get("jobs", ())),
            )
        )
        return 0 if ok else 1
    if a.reload:
        if not state:
            print("warden: none is listening on %s" % pipe)
            return 1
        got = ask(pipe, {"t": "reload"})
        if not got or got.get("t") != "reloaded":
            print(
                "warden: process %s did not answer the request; it may run code from before "
                "there was one" % state.get("pid")
            )
            return 1
        for note in got.get("notes") or []:
            print("warden: " + note)
        if not got.get("ok"):
            print("warden: nothing is changed: %s" % got.get("why"))
            return 1
        print(
            "warden: %s read again: %s"
            % (
                got.get("settings"),
                "; ".join(got["changes"]) if got.get("changes") else "nothing is changed",
            )
        )
        return 0
    if state:
        # One Warden for each user. If one is listening already there is nothing to do, and
        # saying what it is doing is more use than an error.
        print(
            "warden: one is already listening on %s: process %s, release %s, %d of %d lanes "
            "in use, %d job(s); its log is %s. Nothing was started"
            % (
                pipe,
                state.get("pid"),
                state.get("release") or "not said (before 0.5.0)",
                state.get("used", 0),
                state.get("budget", 0),
                len(state.get("jobs", ())),
                state.get("log"),
            )
        )
        return 0
    if state is False:
        print("warden: something has %s open and does not answer as a Warden" % pipe)
        return 1
    if filed and given:
        print(
            "warden: --%s cannot be given here: this Warden's settings come from %s. Change "
            "the file, and `python -m warden --reload` if one is running"
            % (", --".join(given), a.settings or os.path.join(lanes_dir(), "warden.json"))
        )
        return 2
    # The machine's Warden is the newest release that is installed, whichever checkout asks for
    # one (owner, 2026-12-15); with none installed it is this one.
    newest = installed.newest(pipe)
    folder = newest[1] if newest else None
    if folder and os.path.normcase(folder) == os.path.normcase(HERE):
        folder = None  # this is that one
    if a.background or folder:
        args = []
        for flag, value in (
            ("--settings", a.settings),
            ("--temp", a.temp),
            ("--log", a.log),
            ("--history", a.history),
        ):
            if value:
                args += [flag, os.path.abspath(value)]
        for flag, value in (
            ("--budget", a.budget),
            ("--grace", a.grace),
            ("--silence", a.silence),
            ("--load", a.load),
            ("--ports", a.ports),
        ):
            if value is not None:
                args += [flag, str(value)]
        if not a.background:
            print("warden: release %s is installed, and is the one that is started" % newest[0])
            sys.stdout.flush()
            return hand_over(pipe, args, folder)
        ok, text = background(pipe, args, folder)
        print(text)
        return 0 if ok else 1
    path, notes = None, []
    s = {
        "budget": a.budget if a.budget is not None else Settings.budget,
        "grace": a.grace if a.grace is not None else GRACE,
        "silence": SILENCE if a.silence is None else (a.silence if a.silence > 0 else None),
        "temp": a.temp,
        "history": storing.DAYS if a.history else None,
        "ports": portage.span_of(a.ports) if a.ports else portage.DEFAULT,
    }
    if filed:
        path = os.path.abspath(a.settings or os.path.join(lanes_dir(), "warden.json"))
        try:
            s, notes = read_settings(path)
        except ValueError as e:
            print("warden: not started: %s" % e)
            try:
                Log(a.log or os.path.join(os.path.dirname(path), "warden.log"), echo=False).say(
                    "warden: not started: %s" % e
                )
            except OSError:
                pass
            return 2
    server = Server(
        pipe,
        Settings(budget=max(1, s["budget"])),
        grace=max(0.0, s["grace"]),
        root=s["temp"],
        silence=s["silence"],
        load=a.load if a.load and a.load > 0 else None,
        store=None
        if s["history"] is None
        else os.path.join(os.path.dirname(path), "history.db")
        if path
        else os.path.abspath(a.history),
        days=s["history"],
        ports=tuple(s["ports"]),
    )
    server.settings_path, server.temp_setting = path, s["temp"]
    if path:
        server.services.folder = os.path.join(os.path.dirname(path), "services")
    log = Log(
        a.log
        or (os.path.join(os.path.dirname(path), "warden.log") if path else server.root + ".log")
    )
    server.say = log.say
    server.log_path = log.path
    for note in notes:
        log.say("warden: " + note)
    if inside:
        log.say(
            "warden: this Warden was started from inside a Claude session. It ends when the "
            "app does, and every job under it with it, and it does not use the settings "
            "file. For daily use start it with --background, or from a terminal of your own."
        )
    try:
        server.start()
    except OSError as e:
        log.say(
            "warden: cannot open %s: another Warden has it, most likely (%s)"
            % (server.pipe, e.strerror or e)
        )
        return 1
    except Exception:
        log.crash("its start", sys.exc_info())
        return 1
    log.say(
        "warden: release %s, running from %s, process %d listening on %s, budget %d, "
        "grace %g s, a silent Drover ended after %s; temporary directories under %s; settings "
        "from %s; %s; this log is %s"
        % (
            VERSION,
            HERE,
            os.getpid(),
            server.pipe,
            server.d.s.budget,
            server.grace,
            _secs(server.silence),
            server.root,
            path or "its options",
            "its history is %s, kept for %g days" % (server.store.path, server.store.days)
            if server.store
            else "it keeps no history",
            log.path,
        )
    )
    return serve_logged(server, log)
