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
import itertools
import json
import math
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from multiprocessing.connection import Listener

from lanebase import ports as portage
from lanebase.files import remove_tree
from lanebase.win import close_handle as _close, exited as _exited, end_process, \
    open_process as _open_process

from . import PROTOCOL, SPEC, VERSION, pipe_name
from .dispatch import Hold, Settings, Warden
from .load import KEY as LOAD, NAME as LOAD_NAME, Spinners, lanes as load_lanes
from .services import Services, clean as clean_service
from . import messages
from . import past as history
from . import store as storing
from . import times as timing
from . import watch as watching

TICK = 0.25              # seconds between looks at the clock when nothing arrives
GRACE = 30.0             # seconds a Drover whose connection is gone has to exit by itself
ENDED = 3                # the exit code of a Drover that Warden ended: a job that lost its Warden
LOG_MOST = 4 << 20       # bytes of log after which a starting Warden sets the file aside as .old
NOT_READING = 60.0       # seconds a write to a client may stand still before it is shown
NOT_READING_CLOSE = 60.0  # seconds more after which that client's connection is closed
FLUSH = 2.0              # seconds a stopping Warden gives what is still queued to be written
SILENCE = 300.0          # seconds a Drover that has pinged may send nothing before it is ended
SILENCE_SHOWN = 60.0     # seconds of that silence after which it is shown, in the log and the state
CLOCK_GAP = 5.0          # a gap between two looks at the clock that is left out of every silence
PART_WAIT = 0.02         # seconds between looks while an answer about the past is not sent whole
ROOT_MARK = ".lanes-warden-root"   # the file that marks the root of temporary folders as Warden's


class Outbox:
    """What is to be sent on one connection, and the thread that writes it."""

    def __init__(self, conn):
        self.conn = conn
        self.q = queue.Queue()       # messages as bytes, in order; None ends the thread
        self.since = None            # when the write now under way began, if one is
        self.shown = False           # it was said not to read
        self.thread = threading.Thread(target=self._write, daemon=True)
        self.thread.start()

    def _write(self):
        while True:
            data = self.q.get()
            if data is None:
                return
            self.since = time.monotonic()
            try:
                self.conn.send_bytes(data)
            except (OSError, ValueError):
                pass                 # its reader will see the end of the connection
            self.since = None

    def stuck(self):
        """Seconds the write under way has stood still: the client is not reading."""
        since = self.since
        return 0.0 if since is None else time.monotonic() - since

    def waiting(self):
        """How many messages are not yet written."""
        return self.q.qsize()

    def clear(self):
        """Drop what is not yet written: for a monitor that fell behind, which is then sent
        one fresh state in its place. An answer about the past stays: no state makes it good."""
        with self.q.mutex:
            kept = [data for data in self.q.queue if isinstance(data, Kept)]
            self.q.queue.clear()
            self.q.queue.extend(kept)


def clock():
    """The machine's time as Warden says it to a monitor and keeps it on record: to the
    millisecond, cut down and not rounded. A time rounded up is ahead of the clock, and a
    monitor that reads it within that half millisecond finds a grant begun in the future."""
    t = time.time()
    at = math.floor(t * 1000.0) / 1000.0
    return at if at <= t else at - 0.001


class Kept(bytes):
    """A message that is not dropped when its monitor falls behind."""


class Found:
    """An answer about the past that another thread worked out, for the loop to send."""

    def __init__(self, head, recs):
        self.head, self.recs = head, recs


class Job:
    def __init__(self, conn, ident, hello, now):
        self.conn, self.id = conn, ident
        self.want_ports, self.ports = 0, []     # the ports it asked for, and those it has
        j = hello.get("job") or {}
        self.name = "%s:%s" % (j.get("project", "?"), j.get("job", "?"))
        self.project = j.get("project", "?")
        # What its units' times are kept under, beside their names (`times.py`): project,
        # job and the run's parameters. A Drover that does not say them has none.
        self.key = timing.key(j)
        self.end_at = None           # when it is expected to end, as last worked out
        self.pid = j.get("pid")
        self.label = j.get("label", "")
        self.total = j.get("units")
        self.t_hello = now
        self.scopes = {}             # the names it declared -> scope
        self.declared = []           # the qualified names it declared
        self.wants = []              # [(qualified name, shown name, "place" or "shared")] it is
                                     # to hold for its run
        self.wait = True             # False: refuse at once if a need is taken
        self.holds = []              # [(qualified name, Hold)]
        self.welcomed = False
        self.connected = True
        self.handle = None           # of its process, to learn when it has exited
        self.units = {}              # k -> the unit's name, for the status
        self.done = 0
        self.waits_on = None         # what its `hello` waits for, as last told
        self.lacks = 0               # the lanes its `timing` units wait for, as last told
        self.temp = None             # its folder under Warden's root, if it asked for one
        self.services = []           # [(key, declaration)] it holds for its run
        width = hello.get("width")
        # A job of fixed width (`--width N`): N lanes are its own for its whole run.
        self.block = width if isinstance(width, int) and not isinstance(width, bool) \
            and width > 0 else None
        self.most = 0                # the largest budget of the settings since its `welcome`
        self.t_lost = None           # when its connection went, if its process was still running
        self.ended = False           # Warden has ended its process, or tried to
        self.t_heard = None          # when it last sent anything, once it has pinged: a Drover
                                     # before release 0.7.1 never pings, and is never judged
        self.quiet_shown = False     # it was said to be silent
        # What the job has to run, as its Drover says it (topics/monitor-api.md section 6):
        # for the picture of the queue only, and no part of dispatch. A Drover from before
        # release 0.11.8 says none of it, and `procs` is None.
        said = hello.get("processes")
        self.procs = None if not isinstance(said, list) else {
            p["name"]: {"plain": bool(p.get("plain")), "after": p.get("after"),
                        "listed": False, "dropped": None}
            for p in said if isinstance(p, dict) and isinstance(p.get("name"), str)}
        self.listed = {}             # a unit's name -> what its process listed of it, in order
        self.over = {}               # a unit's name -> ("done", result) or ("dropped", why)
        self.cpu = None              # CPU seconds its units said in `done`, summed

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
            "unlisted": [n for n, p in self.procs.items()
                         if not p["listed"] and p["dropped"] is None]}

    def qualify(self, name):
        if name == LOAD_NAME:
            return LOAD              # Warden's own: one for the machine, whatever a job declares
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
            faulthandler.enable(self.f)      # a fault below Python leaves its stacks here too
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
                pass                 # no window to say it in

    def crash(self, where, exc):
        """Write the traceback of the exception that is ending Warden."""
        self.say("warden: CRASHED in %s: %s: %s. Its traceback follows, in %s"
                 % (where, exc[0].__name__, exc[1], self.path))
        with self.lock:
            self._write("".join(traceback.format_exception(exc[0], exc[1], exc[2])))

    def _write(self, text):
        """Write, under the lock, with what was lost before."""
        try:
            if self.lost:
                self.f.write("%s warden: %d line(s) of this log were lost, the last at %s: %s\n"
                             % (time.strftime("%Y-%m-%d %H:%M:%S"), self.lost,
                                self.lost_at, self.lost_why))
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
        log.crash("the thread %s" % (args.thread.name if args.thread else "?"),
                  (args.exc_type, args.exc_value, args.exc_traceback))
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
    from multiprocessing.connection import Client
    try:
        conn = Client(pipe, "AF_PIPE")
    except OSError:
        return None
    state = False
    try:
        conn.send_bytes(json.dumps({"t": "watch", "once": True}).encode("utf-8"))
        if conn.poll(timeout):
            state = json.loads(conn.recv_bytes().decode("utf-8")) or False
    except (OSError, EOFError, ValueError):
        pass
    conn.close()
    return state


def background(pipe, args):
    """Start a Warden with no window, outside whatever job this process is in: through WMI, so
    that one started from a Claude session outlives the app. Returns (ok, text)."""
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(exe):
        exe = sys.executable
    line = subprocess.list2cmdline([exe, "-m", "warden", "--pipe", pipe] + args)
    ps = ("$s = New-CimInstance -CimClass (Get-CimClass Win32_ProcessStartup) -ClientOnly "
          "-Property @{ShowWindow = [uint16]0}; "
          "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
          "@{CommandLine = $env:WARDEN_BG_LINE; CurrentDirectory = $env:WARDEN_BG_DIR; "
          "ProcessStartupInformation = $s}; '' + $r.ReturnValue + ' ' + $r.ProcessId")
    env = dict(os.environ, WARDEN_BG_LINE=line,
               WARDEN_BG_DIR=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                              env=env, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, "warden: could not ask WMI to start it (%s)" % e
    got = done.stdout.split()
    if len(got) != 2 or got[0] != "0":
        return False, "warden: WMI did not start it: %s" % (done.stdout + done.stderr).strip()
    t_end = time.monotonic() + 15.0
    while time.monotonic() < t_end:
        state = ask_state(pipe, 2.0)
        if state:
            return True, ("warden: started in the background, process %s, budget %d, listening "
                          "on %s; its log is %s" % (state.get("pid"), state.get("budget", 0),
                                                    pipe, state.get("log")))
        time.sleep(0.3)
    return False, ("warden: process %s was started and does not listen on %s after 15 s; look "
                   "in its log, by default under %%TEMP%%\\lanes" % (got[1], pipe))


class Server:
    def __init__(self, pipe=None, settings=None, say=print, grace=GRACE, root=None,
                 silence=SILENCE, load=None, keep=history.KEEP, store=None,
                 days=storing.DAYS, ports=portage.DEFAULT):
        self.log_path = None         # where the log is, for whoever asks the state
        self.settings_path = None    # the settings file, if this Warden has one
        self.temp_setting = None     # `temp` as the settings file had it at the start
        self.pipe = pipe or pipe_name()
        self.grace = grace
        self.span = tuple(ports)     # the ports Warden gives, first and last (job-file.md 6g)
        self.ports = {}              # port: the id of the job that has it
        self.port_next = None        # where the next search for ports begins
        self.silence = silence       # None: a silent Drover is never ended
        self.t_tick = None           # when the clock was last looked at
        # One root for each Warden, by its pipe: a test's Warden never empties the real one's.
        self.root = os.path.abspath(root) if root else os.path.join(
            tempfile.gettempdir(), "lanes", re.sub(r"[^A-Za-z0-9._-]", "_",
                                                   self.pipe.rsplit(chr(92), 1)[-1]))
        self.leaving = []            # folders of jobs that are over: [path, handle, since, said]
        self.left = []               # folders that could not be removed whole
        self._rm = queue.Queue()
        self._aside_n = 0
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
        self.load_on = False         # the resource is held, as last looked
        self.told_budget = self.d.budget     # the lanes to share as the jobs were last told
        self.q = queue.Queue()
        self.jobs = {}               # id -> Job, from `hello` to the job's end
        self.by_conn = {}
        self.decl = {}               # qualified name -> {job id: count}
        self.n = 0
        self.peak = 0                # the most lanes ever in use at once
        # The lanes by number, for drawing only (topics/monitor-api.md section 5): what holds
        # lanes -> the numbers it has, from 1. A key is ("grant", job, k), ("block", job) or
        # ("service", key). No process is bound to a processor by it, and dispatch never
        # reads it.
        self.rows = {}
        # The monitors whose watch stays open (spec/monitor.md; `watch.py`). While there is
        # one, `said` is the state as Warden last said it and `events` what has happened
        # since some monitor was last sent a batch; with none, nothing is kept.
        self.watchers = {}           # connection -> Watcher
        self.events = []             # the events not yet sent to every monitor, in order
        self.base = 0                # the number of the first of them
        self.said = None             # the state as last said
        self.t_said = 0.0            # when it was worked out
        self.gone = {}               # a job that went since then -> how, for its last event
        # What ran (spec/monitor.md section 8; `past.py`): a record of everything that held
        # lanes, kept in memory for `keep` seconds after its end, whether a monitor watches
        # or not. `asked` has the answers about it that are not yet sent whole.
        self.past = history.Past(clock(), keep)
        self.times = timing.Times()  # how long each unit took when it passed, by name
        self.past.level(self.past.since, self.d.budget)
        self.asked = {}              # connection -> [[the answer's head, its records, sent]]
        self.shown_faults = {}       # what only shows or records -> its faults so far (SE4)
        self._sums = None            # the requests for the thread that works them out
        self.finding = {}            # connection -> how many of its requests are there
        # The history on disk (`store.py`; topics/history-store.md), if this Warden keeps one.
        self.store = storing.Store(store, VERSION, lambda text: self.say(text), days) \
            if store else None
        self.t0 = time.monotonic()
        self._listener = None
        self._stop = False
        self._serving = None        # the thread that runs `serve`, while it does
        self.draining = False        # asked to stop: jobs under it finish, and no new one is taken
        self._conns = set()
        self._out = {}               # connection -> its Outbox, from accept to its end
        self._out_lock = threading.Lock()

    # ------------------------------------------------------------------ the pipe

    def start(self):
        """Open the pipe. Raises OSError if another Warden has it."""
        self._listener = Listener(self.pipe, "AF_PIPE")
        threading.Thread(target=self._remover, daemon=True).start()
        self._empty_root()
        if self.store is not None:
            # Only now: the pipe is this Warden's, so no other one writes the file.
            self.store.start()
            for name, walls in self.store.walls:
                for wall in walls:
                    self.times.passed(name, wall)
            self.store.walls = []
            # The job numbers go on from the file's, and the last `keep` seconds of earlier
            # Wardens are this one's record too (the owner, 2026-12-13). A file that cannot be
            # read leaves both as they were.
            self.n = max(self.n, self.store.numbered)
            if self.store.warden is not None:
                try:
                    self.past.load(*storing.recent(
                        self.store.path, self.past.began - self.past.keep, self.past.began,
                        self.store.warden, self.past.most, self.store.days))
                except Exception as e:   # no reason for Warden not to start
                    self.say("warden: the history %s could not be read for the last %d minutes: "
                             "%s: %s" % (self.store.path, self.past.keep / 60, type(e).__name__, e))
            self.past.store, self.past.used = self.store, lambda: self.d.used
            self.store.level(*self.past.levels[-1])
        threading.Thread(target=self._accept, daemon=True).start()

    # ------------------------------------------------------------------ temporary directories

    def _remover(self):
        """Removes what was renamed aside. Tens of gigabytes take time, and nobody waits for it."""
        while True:
            path = self._rm.get()
            if os.path.isdir(path) and not os.path.islink(path):
                remove_tree(path)
            else:
                try:
                    os.remove(path)          # a file, or a link: never what it points to
                except OSError:
                    pass
            if os.path.exists(path):
                self.left.append(path)
                self.say("warden: %s could not be removed whole" % path)

    def _aside(self, path):
        """Rename a folder out of the way and have it removed. False if the rename is refused,
        which is when a file below it is open or a process has its current directory there."""
        if not os.path.exists(path):
            return True
        self._aside_n += 1
        gone = os.path.join(os.path.dirname(path), ".gone-%d-%d-%s" % (
            os.getpid(), self._aside_n, os.path.basename(path)))
        try:
            os.rename(path, gone)
        except OSError:
            return False
        self._rm.put(gone)
        return True

    def _empty_root(self):
        """Warden starts clean: what is in the root was left by a Warden before. This prototype
        keeps no list of who must be gone first, so what is still in use is left and named.

        Only a root that is Warden's is emptied (the review of 0.17.2, SE7): one with Warden's
        mark in it, or one that holds nothing but what a Warden puts there, which is then
        marked. Of any other folder that `temp` names, nothing is removed."""
        os.makedirs(self.root, exist_ok=True)
        names = [n for n in os.listdir(self.root) if n != ROOT_MARK]
        mark = os.path.join(self.root, ROOT_MARK)
        if not os.path.exists(mark):
            other = [n for n in names if not (n.startswith(".gone-") or n.startswith("J-"))]
            if other:
                self.say("warden: %s, the folder for the jobs' temporary folders, holds what is "
                         "not Warden's (%s) and has no mark that it is Warden's: nothing in it "
                         "is removed. Name a new or empty folder in the settings' `temp`"
                         % (self.root, ", ".join(sorted(other)[:5])
                            + (", ..." if len(other) > 5 else "")))
                return
            try:
                with open(mark, "w", encoding="utf-8") as f:
                    f.write("This folder holds the temporary folders of the jobs under Lanes' "
                            "Warden. A Warden that starts removes everything in it.\n")
            except OSError as e:
                self.say("warden: %s could not be marked as Warden's (%s); it is emptied this "
                         "time" % (self.root, e))
        for name in names:
            path = os.path.join(self.root, name)
            if name.startswith(".gone-"):
                self._rm.put(path)
            elif not self._aside(path):
                self.say("warden: %s was left by an earlier Warden and is still in use; it stays"
                         % path)

    def _accept(self):
        while not self._stop:
            try:
                conn = self._listener.accept()
            except OSError:
                return
            with self._out_lock:
                self._out[conn] = Outbox(conn)
            threading.Thread(target=self._read, args=(conn,), daemon=True).start()

    def _read(self, conn):
        self._conns.add(conn)
        while True:
            try:
                data = conn.recv_bytes()
            except (EOFError, OSError):
                self._conns.discard(conn)
                self.q.put((conn, None))
                return
            # Read here, off the loop; what cannot be read is refused by the loop, for this
            # connection alone (the review of 0.17.2, SE2).
            self.q.put((conn, messages.parse(data)))

    def _send(self, conn, obj, keep=False):
        """Queue a message for a connection. Never blocks: its own thread writes it."""
        data = json.dumps(obj).encode("utf-8")
        if keep:
            data = Kept(data)
        with self._out_lock:
            out = self._out.get(conn)
        if out is not None:
            out.q.put(data)

    def _drop(self, conn):
        """The connection is over: nothing more is sent on it."""
        with self._out_lock:
            out = self._out.pop(conn, None)
        if out is not None:
            out.q.put(None)

    def _not_reading(self):
        """A client that has read nothing while a message waits for it (design-server 8.1): it is
        shown after NOT_READING seconds, and its connection is closed after NOT_READING_CLOSE
        more. Its job is then one that lost its connection."""
        with self._out_lock:
            outs = list(self._out.items())
        for conn, out in outs:
            stuck, job = out.stuck(), self.by_conn.get(conn)
            who = "%s (%s)" % (job.id, job.name) if job else "a connection with no job"
            if stuck < NOT_READING:
                if out.shown:
                    out.shown = False
                    self.say("warden: %s reads again" % who)
            elif stuck >= NOT_READING + NOT_READING_CLOSE:
                self.say("warden: %s has not read for %.0f s, with %d message(s) more waiting "
                         "for it; its connection is closed" % (who, stuck, out.q.qsize()))
                self._on(conn, None)
            elif not out.shown:
                out.shown = True
                self.say("warden: %s is not reading: a message has waited %.0f s for it. Its "
                         "connection is closed if this lasts %g s more"
                         % (who, stuck, NOT_READING_CLOSE))

    def stop(self):
        self._stop = True
        self.q.put((None, "stop"))
        if self._sums is not None:
            self._sums.put(None)
        if self._listener:
            try:
                self._listener.close()
            except OSError:
                pass
        # Only the serving thread ends the services. Called from another thread, as a test's
        # tearDown does, this would end them while that thread may be starting a service's
        # stop command, which then nobody waits for. The loop ends them as it leaves.
        if self._serving in (None, threading.get_ident()):
            self.services.close()
            if self.store is not None:
                self.store.close()
        # What is queued is given a moment to be written: the answer to `--stop` is among it.
        with self._out_lock:
            outs, self._out = list(self._out.values()), {}
        for out in outs:
            out.q.put(None)
        until = time.monotonic() + FLUSH
        for out in outs:
            out.thread.join(max(0.0, until - time.monotonic()))
        for conn in list(self._conns):       # every job connected to it ends
            try:
                conn.close()
            except OSError:
                pass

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
            while conn is not None or msg is not None:
                if msg == "stop":
                    return
                try:
                    self._on(conn, msg)
                except Exception:
                    if conn is None or not isinstance(msg, (dict, messages.Unreadable)):
                        raise            # not one job's message: nothing to pin it on
                    self._fault(conn, msg)
                try:
                    conn, msg = self.q.get_nowait()
                except queue.Empty:
                    conn = msg = None
            self._tick()
            if self.draining and not self.jobs:
                self.say("warden: process %d has no job left and stops, as asked by --stop"
                         % os.getpid())
                self._shown("the monitors' last batch", self._farewell)
                self.stop()          # the pipe closes, so a run that waited finds none
                return

    def _reload(self):
        """Read the settings file again (owner, 2026-12-02: "Read the file at start and upon an
        explicit request to reload"). The budget and the grace change at once: a lower budget
        cuts nothing off, it only starts nothing until enough has ended."""
        if not self.settings_path:
            return {"t": "reloaded", "ok": False, "why": "this Warden has no settings file; it "
                                                         "was started with options"}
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
            self.span = tuple(s["ports"])    # those given stay with their jobs
        if s["silence"] != self.silence:
            changes.append("a silent Drover is ended after %s, was %s"
                           % (_secs(s["silence"]), _secs(self.silence)))
            self.silence = None if s["silence"] is None else float(s["silence"])
        if (s["history"] is None) != (self.store is None):
            notes.append("`history` is changed in the file; that takes effect when Warden is "
                         "next started")
        elif self.store is not None and s["history"] != self.store.days:
            changes.append("the history is kept for %g days, was %g"
                           % (s["history"], self.store.days))
            self.store.days = s["history"]
        if s["temp"] != self.temp_setting:
            notes.append("`temp` is changed in the file; that takes effect when Warden is next "
                         "started")
        self.say("warden: settings read again from %s: %s"
                 % (self.settings_path, "; ".join(changes + notes) or "nothing is changed"))
        return {"t": "reloaded", "ok": True, "settings": self.settings_path, "changes": changes,
                "notes": notes, "budget": self.d.s.budget, "grace": self.grace,
                "silence": self.silence}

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
        return "the job's width of %d is more than the budget of %d lanes, which was lowered " \
               "while it waited for its block" % (job.block, self.d.s.budget)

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
        (owner, 2026-12-08: "please switch to end at once")."""
        on = self.d.loaded()
        if on != self.load_on:
            self.load_on = on
            if on:
                self.say("warden: system load is held by %s: the lanes to share are %d, not %d, "
                         "and those that nothing uses are in busywork"
                         % (", ".join(self._load_holders()) or "?", self.d.budget,
                            self.d.s.budget))
            else:
                self.spinners.close()
                self.say("warden: system load is let go: the lanes to share are %d again; %d "
                         "are in use" % (self.d.budget, self.d.used))
        if on:
            self.spinners.set(self.d.free)

    def _fault(self, conn, msg):
        """An exception while handling one connection's message (owner, 2026-12-02: "Option 2").
        That connection is ended, so its job ends by itself with what it held freed as for any
        lost connection, and Warden goes on for the others. Called inside the `except`."""
        job = self.by_conn.get(conn)
        self.say("warden: FAULT while handling `%s` from %s. That connection is ended and Warden "
                 "goes on. The traceback:\n%s"
                 % (msg.get("t") if isinstance(msg, dict) else "?",
                    "%s (%s)" % (job.id, job.name) if job else "a connection with no job",
                    traceback.format_exc().rstrip()))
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
        self.say("warden: FAULT: %s from %s is refused: %s. That connection is ended and Warden "
                 "goes on" % ("`%s`" % t if t else "a message",
                              "%s (%s)" % (job.id, job.name) if job else "a connection with no "
                              "job", why))
        self._cut(conn)

    def _cut(self, conn):
        """End a connection for what it sent: its job is one that lost its connection."""
        job = self.by_conn.get(conn)
        if job is not None:
            self._lost(job)
        for q, ids in list(self.decl.items()):       # what a `hello` left half done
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
        return time.monotonic() - self.t0

    # ------------------------------------------------------------------ what arrives

    def _on(self, conn, msg):
        if isinstance(msg, Found):
            if conn in self.finding:
                self.finding[conn] -= 1
                if msg.head is None:
                    return           # it was refused, and is said to be
                self.asked.setdefault(conn, []).append([msg.head, msg.recs, 0])
                self._parts()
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
            self.asked.pop(conn, None)
            self.finding.pop(conn, None)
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
            self._history(conn, msg)
        elif t == "reload":
            self._send(conn, self._reload())
        elif t == "drain":
            # --stop (owner, 2026-12-04): the jobs under it wrap up, no new job is taken, and
            # Warden exits when the last has gone. --abort is the way to drop everything.
            if not self.draining:
                self.draining = True
                self.say("warden: asked to stop: %d job(s) under it finish first, and no new "
                         "job is taken" % len(self.jobs))
            self._send(conn, {"t": "draining", "jobs": len(self.jobs), "pid": os.getpid()})
        elif t == "ping":
            self._send(conn, {"t": "pong", "key": msg.get("key")})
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
        elif t == "bye":
            self._end(job)

    # ------------------------------------------------------------------ monitors

    def _watch(self, conn, msg):
        """A request for the state. With `once`, or with no version, it is answered and that
        is all. With a version of spec/monitor.md the watch stays open: the state now, with
        a number, and from then on what changes, in batches. A monitor is no job."""
        v = msg.get("v")
        if msg.get("once") or v is None:
            self._send(conn, self.state())
            return
        if v not in watching.SPEAKS:
            self._send(conn, {"t": "no", "why": "this Warden speaks version %s of the monitor's "
                                                "messages, not %s"
                                                % (", ".join(watching.SPEAKS), v),
                              "speaks": list(watching.SPEAKS)})
            return
        w = self.watchers.get(conn)
        if w is None:
            w = self.watchers[conn] = watching.Watcher(0.0, 0, 0.0)
        w.every = watching.every(msg.get("every"))
        self._fresh(conn, w)

    def _unwatch(self, conn):
        """The connection is over, or is ended: if it watched, it does so no more."""
        if self.watchers.pop(conn, None) is not None and not self.watchers:
            self.events, self.said = [], None        # nobody watches: nothing is kept
            self.gone.clear()

    def _fresh(self, conn, w):
        """Send a monitor the state now; what it is sent next begins there."""
        self._levels()
        w.pos, w.t_sent = self.base + len(self.events), time.monotonic()
        w.seq += 1
        self._send(conn, dict(self.said, seq=w.seq, every=w.every))

    def _emit(self, e, **members):
        """Something happened that a difference of two states would lose. `at` is when, if
        the caller has the moment; else it is now."""
        if self.watchers:
            at = members.pop("at", None)
            self.events.append(dict(members, e=e, at=clock() if at is None else at))

    def _levels(self):
        """Bring what was said up to the state now: the difference becomes events."""
        new = self.state()
        if self.said is not None:
            for ev in watching.diff(self.said, new, self.gone):
                ev["at"] = new["at"]
                self.events.append(ev)
        self.gone.clear()
        self.said, self.t_said = new, time.monotonic()

    def _batches(self):
        """Send each monitor that is due what has happened since its last batch, and nothing
        if nothing has. One that has not read several messages gets one fresh state in
        their place."""
        if not self.watchers:
            return
        now = time.monotonic()
        due = [(c, w) for c, w in self.watchers.items() if now - w.t_sent >= w.every]
        if not due:
            return
        if now - self.t_said >= watching.LEAST:
            self._levels()
        for conn, w in due:
            with self._out_lock:
                out = self._out.get(conn)
            if out is not None and out.waiting() > watching.BEHIND:
                out.clear()
                self._fresh(conn, w)
                continue
            end = self.base + len(self.events)
            if w.pos >= end:
                continue
            w.seq += 1
            self._send(conn, {"t": "events", "seq": w.seq, "at": clock(),
                              "events": watching.squeeze(self.events[w.pos - self.base:])})
            w.pos, w.t_sent = end, now
        low = min(w.pos for w in self.watchers.values())
        del self.events[:low - self.base]
        self.base = low

    def _patience(self):
        """How long the loop may wait for a message: its tick, or less if a monitor has
        something to be sent before that."""
        most = PART_WAIT if self.asked else TICK     # an answer's next part is due soon
        if not self.watchers or not self.events:
            return most
        now, end = time.monotonic(), self.base + len(self.events)
        waits = [w.every - (now - w.t_sent) for w in self.watchers.values() if w.pos < end]
        return min([most] + [max(0.01, t) for t in waits])

    def _farewell(self):
        """Warden is about to exit: each monitor is sent what it has not been, and that."""
        if not self.watchers:
            return
        self._levels()
        self._emit("warden", exiting=True)
        for w in self.watchers.values():
            w.t_sent = 0.0
        self.t_said = time.monotonic()
        self._batches()

    # ------------------------------------------------------------------ the past

    def _history(self, conn, msg):
        """A request for what ran in a stretch of time (spec/monitor.md section 8): `units`,
        each record; or `lanes`, the lanes in use by job, in steps. Whoever is connected may
        ask, a monitor or not. The records go in parts, each when the one before is written,
        so that a long answer holds up nothing."""
        key, what = msg.get("key"), msg.get("what")
        # What is on disk is only for who asks for it: the ids of an earlier Warden's jobs
        # are this one's too, and a monitor from before version 0.15 would mix them up.
        earlier = msg.get("earlier") is True

        def number(v):
            return isinstance(v, (int, float)) and not isinstance(v, bool)
        start, end = msg.get("from"), msg.get("to")
        why = None
        if what not in ("units", "lanes"):
            why = "`what` is `units` or `lanes`, not %r" % (what,)
        elif not all(v is None or number(v) for v in (start, end)):
            why = "`from` and `to` are seconds since 1970"
        elif earlier and start is None:
            why = "with `earlier`, `from` is to be given"
        elif what == "units" and len(self.asked.get(conn, ())) + self.finding.get(conn, 0) \
                >= history.ASKED:
            why = "%d answers are not yet sent to this connection" % history.ASKED
        if why:
            self._send(conn, {"t": "no", "key": key, "why": why}, keep=True)
            return
        now = clock()
        self.past.prune(now)
        start = self.past.since if start is None else float(start)
        end = now if end is None else min(float(end), now)
        head = {"t": "history", "key": key, "what": what, "from": start, "to": end,
                "since": self.past.since}
        earlier = earlier and self.store is not None and self.store.warden is not None
        if what == "lanes" or earlier:
            # Worked out on a thread of its own, from the records as they are now: over two
            # full hours it is a third of a second's work, and a disk may be slow. No `go`
            # waits for it.
            if self._sums is None:
                self._sums = queue.Queue()
                threading.Thread(target=self._find, daemon=True).start()
            if what == "units":
                self.finding[conn] = self.finding.get(conn, 0) + 1
            self._sums.put((conn, head, self.past.units(start, end), list(self.past.levels),
                            msg.get("step"), now, earlier))
            return
        self.asked.setdefault(conn, []).append([head, self.past.units(start, end), 0])
        self._parts()

    def _find(self):
        """The thread that works out the `lanes` answers and those that need the disk, one
        after another."""
        while True:
            asked = self._sums.get()
            if asked is None:
                return               # Warden stops
            conn, head, recs, levels, step, now, earlier = asked
            try:
                if earlier:
                    recs, levels = (self._earlier if head["what"] == "units" else
                                    self._earlier_lanes)(head, recs, levels, now)
                if head["what"] == "units":
                    self.q.put((conn, Found(head, recs)))
                    continue
                got = history.lanes(recs, levels, head["from"], head["to"], step, now)
            except Exception as e:   # no request ends this thread, or Warden
                self._send(conn, {"t": "no", "key": head["key"], "why":
                                  str(e) if isinstance(e, storing.TooMany)
                                  else "it could not be worked out: %s" % e}, keep=True)
                if head["what"] == "units":
                    self.q.put((conn, Found(None, None)))
                continue
            self._send(conn, dict(head, **got), keep=True)

    def _earlier(self, head, recs, levels, now):
        """The records in memory and those on disk before them, and so the budget's levels.
        A file that cannot be read leaves what is in memory."""
        try:
            old, was, since = storing.read(self.store.path, head["from"], head["to"],
                                           self.store.warden, head["since"], self.store.days,
                                           now)
        except (storing.sqlite3.Error, OSError):
            return recs, levels
        if since is not None:
            head["since"] = min(since, head["since"])
        recs, levels = self._own(recs, levels)
        here = {(r.get("job"), r.get("k")) for r in recs if "k" in r}
        old = [r for r in old if "warden" in r or "k" not in r or (r["job"], r["k"]) not in here]
        ended = sorted(old + [r for r in recs if r["to"] is not None], key=lambda r: r["to"])
        first = levels[0][0] if levels else float("inf")
        return (ended + [r for r in recs if r["to"] is None],
                [v for v in was if v[0] < first] + levels)

    def _own(self, recs, levels):
        """Of what is in memory, this Warden's own: what an earlier one left there at the start
        (`Past.load`) is read from the file with the rest of it."""
        return ([r for r in recs if "warden" not in r],
                [v for v in levels if v[0] >= self.past.began])

    def _earlier_lanes(self, head, recs, levels, now):
        """The same for the lanes in use, with no limit on how many records there are: they are
        added up as they come from the file."""
        try:
            old, was, since = storing.held(self.store.path, head["from"], head["to"],
                                           self.store.warden, head["since"], self.store.days,
                                           now)
        except (storing.sqlite3.Error, OSError):
            return recs, levels
        if since is not None:
            head["since"] = min(since, head["since"])
        recs, levels = self._own(recs, levels)
        here = {(r.get("job"), r.get("k")) for r in recs if "k" in r}
        first = levels[0][0] if levels else float("inf")
        return (itertools.chain((r for r in old if "warden" in r or "k" not in r
                                 or (r["job"], r["k"]) not in here), recs),
                [v for v in was if v[0] < first] + levels)

    def _parts(self):
        """Send the next part of each answer whose connection has nothing unwritten."""
        for conn, answers in list(self.asked.items()):
            with self._out_lock:
                out = self._out.get(conn)
            if out is None:
                del self.asked[conn]
                continue
            if out.waiting():
                continue
            head, recs, sent = answers[0]
            answers[0][2] = sent + history.PART
            more = answers[0][2] < len(recs)
            self._send(conn, dict(head, units=recs[sent:sent + history.PART],
                                  **({"more": True} if more else {})), keep=True)
            if not more:
                del answers[0]
                if not answers:
                    del self.asked[conn]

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
                job.listed.setdefault(u["unit"], {k: u[k] for k in ("w", "expect", "needs",
                                                                  "after") if k in u})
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
            self._send(conn, {"t": "no", "why": "this Warden is stopping and takes no new job; "
                                                "%d job(s) under it are finishing. Run again "
                                                "when it has gone" % len(self.jobs)})
            return
        if msg.get("v") != PROTOCOL:
            self._send(conn, {"t": "no", "why": "this Warden speaks %s, not %s"
                                                % (PROTOCOL, msg.get("v")), "speaks": [PROTOCOL]})
            return
        self.n += 1
        job = Job(conn, "J-%d" % self.n, msg, self.now())
        job.want_ports = msg.get("ports") or 0
        if job.block and job.block > self.d.s.budget:
            self._send(conn, {"t": "no", "why": "a width of %d is more than the budget of %d "
                                                "lanes" % (job.block, self.d.s.budget)})
            return
        for r in msg.get("resources") or []:
            if not isinstance(r, dict) or not isinstance(r.get("name"), str):
                continue
            if r["name"] == LOAD_NAME:
                continue             # Warden's own: Drover declares it for an older Warden's sake
            job.scopes[r["name"]] = r.get("scope", "job")
            q = job.qualify(r["name"])
            count = r.get("count", 1)
            self.decl.setdefault(q, {})[job.id] = count if isinstance(count, int) and count > 0 else 1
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
                self._send(conn, {"t": "no", "why": "a service is not declared as Warden "
                                                    "reads it: %r" % (raw,)})
                return
            if decl["lanes"] > self.d.s.budget:
                self._forget(job)
                self._send(conn, {"t": "no", "why": "service %s says its work takes %d lanes, "
                                                    "which is more than the budget of %d"
                                                    % (decl["name"], decl["lanes"],
                                                       self.d.s.budget)})
                return
            key = {"machine": "m|%s", "project": "p|" + job.project + "|%s"}.get(
                decl["scope"], "j|" + job.id + "|%s") % decl["name"]
            job.services.append((key, decl))
        temp = msg.get("temp")
        if isinstance(temp, str) and re.fullmatch(r"J-[A-Za-z0-9._-]+", temp) \
                and not os.path.exists(os.path.join(self.root, temp)):
            job.temp = os.path.join(self.root, temp)
        job.handle = _open_process(job.pid)
        self.jobs[job.id] = job
        self.by_conn[conn] = job
        if self.store is not None:
            self.store.job(job.id, job.key, job.name, job.label, clock())
        self._admit(job)
        if self.watchers and self.said is not None and job.id in self.jobs:
            # Said as it happens: a job may come and go between two looks at the state.
            entry = self._entry(job)
            self.said["jobs"].append(entry)
            self._emit("job", job=job.id, **entry)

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
        # Its services first: each is started if it is not running, and all are asked at once
        # so that they start side by side. The job is welcomed when every one is ready.
        waits = None
        for key, decl in job.services:
            how, why = self.services.want(key, decl, job.id, self.now())
            if how == "no":
                self._send(job.conn, {"t": "no", "why": why})
                self.by_conn.pop(job.conn, None)
                self._forget(job)
                return
            if how == "wait" and waits is None:
                waits = ("service " + decl["name"], why)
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
                self._send(job.conn, {"t": "no", "why": "%d port(s) were asked for, and fewer "
                                                        "are free in %d-%d" % ((job.want_ports,)
                                                                              + self.span)})
                self.by_conn.pop(job.conn, None)
                self._forget(job)
                return
            job.ports = got
            for port in got:
                self.ports[port] = job.id
            self.port_next = got[-1] + 1
        job.welcomed, job.waits_on = True, None
        job.most = self.d.s.budget
        self.d.hello(job.id, now, block=job.block)
        if job.temp:
            os.makedirs(job.temp, exist_ok=True)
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
            self.say("warden: %s (%s) shares service %s, which was started from a declaration "
                     "that differs from its own in: %s"
                     % (job.id, job.name, d["name"], ", ".join(d["differs"])))
        self._send(job.conn, {"t": "welcome", "v": PROTOCOL, "id": job.id,
                              "budget": job.block or self.d.budget, "block": job.block,
                              "temp": job.temp, "services": differ, "first_tokens": True,
                              "service_lanes": True, "system_load": self.d.load[1],
                              "units": True, "timing": self.d.s.timing,
                              "ports": job.ports})
        self.say("warden: %s (%s) began%s%s" % (
            job.id, job.name, ", at a fixed width of %d" % job.block if job.block else "",
            "  [%s]" % job.label if job.label else ""))

    def _offer(self, job, msg):
        if not job.welcomed:
            return
        dj = self.d.jobs.get(job.id)
        for u in msg.get("units") or []:
            k = u.get("k")
            if dj is not None and (k in dj.grants or any(o.k == k for o in dj.offers)):
                # Drover numbers each offer once: a number again would lose the first grant and
                # leave what it holds held (review of 0.17.2, DI-13).
                self._send(job.conn, {"t": "no", "k": k, "why": "offer %s is on offer or "
                                                                "granted already" % k})
                continue
            if dj is not None and job.block and not dj.has_block \
                    and job.block > self.d.s.budget:
                self._send(job.conn, {"t": "no", "k": k, "why": self._void_why(job)})
                continue
            if "token" in u:         # one more lane for a ninja build that is running
                # `with` (since release 0.9.3): the token is offered with its build's own unit,
                # named by the `k` of that unit's offer in this same message, and is granted
                # with it or after it.
                of = u.get("with")
                dj = self.d.jobs.get(job.id)
                if of is not None and not any(o.k == of and o.kind != "token"
                                              for o in (dj.offers if dj else ())):
                    self._send(job.conn, {"t": "no", "k": k, "why": "its unit is not on offer"})
                    continue
                self.d.offer(job.id, self.now(), k, kind="token", build=str(u["token"]), of=of)
                continue
            needs = []
            for name, mode in u.get("needs") or []:
                q = job.qualify(name)
                if q is None:
                    self._send(job.conn, {"t": "no", "k": k,
                                          "why": "resource %r is not declared" % name})
                    break
                needs.append((q, "shared" if mode == "shared" or q == LOAD else "place"))
            else:
                spec = {"needs": needs, "expect": u.get("expect"),
                        "sensitive": bool(u.get("sensitive"))}
                width = u.get("width")
                least = width[0] if width else u.get("w", 1)
                # `uses` (since version 0.10 of the text): the job's services whose own work
                # the unit causes. The lanes of each count while such a unit runs; one that
                # waits for its lanes needs them free beside the unit's own.
                keys = {decl["name"]: key for key, decl in job.services}
                uses = [n for n in u.get("uses") or [] if isinstance(n, str)]
                unknown = [n for n in uses if n not in keys]
                if unknown:
                    self._send(job.conn, {"t": "no", "k": k, "why": "service %r is not one of "
                                          "the job's" % unknown[0]})
                    continue
                if uses:
                    spec["uses"] = [keys[n] for n in uses]
                    if not job.block:
                        least += sum(self.d.svc[q][0] for q in set(spec["uses"])
                                     if q in self.d.svc and self.d.svc[q][1] == "wait")
                # What can never fit is refused: inside a block, by the block (owner,
                # 2026-12-04: "Yes, refuse it"); otherwise by the largest budget of the settings
                # since the job began, so that a unit above a budget lowered under its job waits
                # for the budget, as one already on offer does ("Yes, it waits"). The lanes that
                # system load raises count only for a job that asks for the load itself, in its
                # header or in this unit: another job's load is let go when that job pleases
                # (owner, 2026-12-12: "A: settings', own load"; review of 0.17.2, DI-10).
                if job.block and least > job.block:
                    self._send(job.conn, {"t": "no", "k": k, "why": "weight %d is above the "
                                          "job's width of %d" % (least, job.block)})
                    continue
                most = max(job.most, self.d.s.budget)
                if any(q == LOAD for q, _ in needs) or any(q == LOAD for q, _, _ in job.wants):
                    most = max(most, self.d.load[1])
                if not job.block and least > most:
                    self._send(job.conn, {"t": "no", "k": k, "why": "weight %d is above the "
                                          "budget of %d" % (least, most)})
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
                        self._send(job.conn, {"t": "no", "k": k, "why": "work of priority "
                                              "`timing` does not run under system load, which "
                                              "this unit or its job asks for"})
                        continue
                    own = (width[0] if width else u.get("w", 1)) - spec.get("backstop", 0)
                    if own > self.d.s.timing:
                        self._send(job.conn, {"t": "no", "k": k, "why": "it wants %d lanes at "
                                              "priority `timing`, and all jobs together have %d"
                                              % (own, self.d.s.timing)})
                        continue
                if width:
                    spec.update(kind="tool", width=(width[0], width[1]))
                else:
                    spec.update(w=u.get("w", 1))
                self.d.offer(job.id, self.now(), k, **spec)
                job.units[k] = u.get("unit", "?")
                job.over.pop(job.units[k], None)     # offered again: it is not over

    def _end_grant(self, job, msg, t):
        k = msg.get("k")
        dj = self.d.jobs.get(job.id)
        if dj is None or k not in dj.grants:
            return
        at = clock()   # one moment for the monitors and for the record
        if dj.grants[k].kind == "token":
            self._emit("token", job=job.id, k=k, build=dj.grants[k].build, on=False, at=at)
            self.past.end(("grant", job.id, k), at, end=t)
        elif t == "done":
            said = {"result": msg.get("result"), "wall": msg.get("wall"), "cpu": msg.get("cpu")}
            self._emit("done", job=job.id, k=k, unit=job.units.get(k), at=at, **said)
            self.past.end(("grant", job.id, k), at, end=t, **said)
        else:
            self._emit("void", job=job.id, k=k, unit=job.units.get(k), at=at)
            self.past.end(("grant", job.id, k), at, end=t)
        if t == "done":
            job.done += dj.grants[k].kind != "token"
            if dj.grants[k].kind != "token" and k in job.units:
                job.over[job.units[k]] = ("done", msg.get("result"))
                if msg.get("result") == "pass":
                    # A passing run's wall time is kept by the unit's name, for its
                    # expected time. Shown only: nothing in dispatch reads it.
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
        if job.handle is None or _exited(job.handle):
            self._end(job, "exited")
        else:
            job.t_lost = self.now()
            self.say("warden: %s (%s) lost its connection; process %s is still running, and "
                     "keeps what it has. It has %g s to exit" % (job.id, job.name, job.pid,
                                                                 self.grace))
            dj = self.d.jobs.get(job.id)
            if dj is not None:
                dj.offers = []       # nothing more of it can start

    def _forget(self, job, how="refused"):
        if self.watchers:
            self.gone[job.id] = {"gone": how, "done": job.done,
                                 "for": round(self.now() - job.t_hello, 1)}
        self.services.leave(job.id, self.now())
        for port in job.ports:
            if self.ports.get(port) == job.id:
                del self.ports[port]
        self.d.unwant(job.id)
        for q in job.declared:
            self.decl.get(q, {}).pop(job.id, None)
        if self.jobs.pop(job.id, None) is not None and self.store is not None:
            self.store.went(job.id, clock())
        if job.handle:
            _close(job.handle)
            job.handle = None
        self._sweep()

    def _end(self, job, how="over"):
        """The job is over: `over` by its own word, `exited` if its connection went first."""
        if job.id not in self.jobs:
            return
        if job.id in self.d.jobs:
            self.d.bye(job.id)
        self.past.gone(job.id, clock())
        for q, hold in job.holds:
            self.d.res[q].places.discard(hold)
            self.d.res[q].shared.discard(hold)
        self.by_conn.pop(job.conn, None)
        if job.welcomed:
            self.say("warden: %s (%s) is over: %d unit(s) done in %.0f s"
                     % (job.id, job.name, job.done, self.now() - job.t_hello))
        if job.temp:
            # Its folder goes once its process has: the handle moves to the folder's entry.
            self.leaving.append([job.temp, job.handle, self.now(), False])
            job.handle = None
        self._forget(job, how)

    def _remove_folders(self):
        for entry in list(self.leaving):
            path, handle, since, said = entry
            if handle is not None and not _exited(handle):
                continue
            if self._aside(path):
                if handle is not None:
                    _close(handle)
                self.leaving.remove(entry)
            elif not said and self.now() - since > 5.0:
                entry[3] = True
                self.say("warden: %s cannot be removed yet: its job is over, and something below "
                         "it is still in use" % path)

    def _sweep(self):
        """Drop the resources nobody declares or holds, and set the counts of the rest."""
        for q in list(self.d.res):
            r = self.d.res[q]
            if q == LOAD:
                continue             # Warden's own: it is there while Warden is
            if q.startswith("t|"):
                if not r.places and not r.shared and                         not any(q == w for j in self.jobs.values() for w, _, _ in j.wants):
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
                if job.handle is not None and _end_process(job.handle):
                    self.say("warden: %s (%s) sent nothing for %.0f s, with its connection "
                             "whole; process %s was ended" % (job.id, job.name, quiet, job.pid))
                else:
                    self.say("warden: %s (%s) sent nothing for %.0f s, and process %s could not "
                             "be ended (error %d); it keeps what it has"
                             % (job.id, job.name, quiet, job.pid, ctypes.get_last_error()))
            elif quiet >= min(SILENCE_SHOWN, self.silence / 2) and not job.quiet_shown:
                job.quiet_shown = True
                self.say("warden: %s (%s) has sent nothing for %.0f s, with its connection "
                         "whole: its Drover may hang. Process %s is ended if this lasts %.0f s "
                         "more" % (job.id, job.name, quiet, job.pid, self.silence - quiet))

    def _tick(self):
        self._not_reading()
        self._silence()
        for job in list(self.jobs.values()):
            if not job.connected and (job.handle is None or _exited(job.handle)):
                self.say("warden: %s (%s) has exited; what it held is free" % (job.id, job.name))
                self._end(job, "exited")
            elif not job.connected and not job.ended and self.now() - job.t_lost >= self.grace:
                # Its units end with it, by its job object. What it held is free when the
                # process is seen to have exited, at a later look.
                job.ended = True
                if _end_process(job.handle):
                    self.say("warden: %s (%s) did not exit within %g s of losing its connection; "
                             "process %s was ended" % (job.id, job.name, self.grace, job.pid))
                else:
                    self.say("warden: %s (%s) did not exit within %g s, and process %s could not "
                             "be ended (error %d); it keeps what it has"
                             % (job.id, job.name, self.grace, job.pid, ctypes.get_last_error()))
        self._remove_folders()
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
                self.say("warden: FAULT while admitting %s (%s). Its connection is ended and "
                         "Warden goes on. The traceback:\n%s"
                         % (job.id, job.name, traceback.format_exc().rstrip()))
                if job.connected:
                    self._cut(job.conn)
                else:
                    self._forget(job)
        self._budget()               # a job that holds system load was admitted, or one left
        msgs = self.d.dispatch(self.now())
        self._budget()               # a unit that holds it was granted
        self._spin()
        went = []                    # the grants of this pass, for the monitors
        for m in msgs:
            job = self.jobs.get(m[1])
            if m[0] == "go" and job is not None and self.watchers:
                went += [(job, k) for k in [m[2]] + list(m[4])]
            if job is None or not job.connected:
                continue
            if m[0] == "go":
                go = {"t": "go", "k": m[2], "w": m[3]}
                if m[4]:
                    go["tokens"] = list(m[4])    # a build's tokens granted with its unit
                self._send(job.conn, go)
            elif m[0] == "level":
                self._send(job.conn, {"t": "level", "token": m[2], "most": m[3], "spare": m[4]})
            elif m[0] == "block":
                self._send(job.conn, {"t": "block", "lanes": m[2]})
                self.say("warden: %s (%s) has its %d lanes" % (job.id, job.name, m[2]))
        self.peak = max(self.peak, self.d.used)
        # What is only shown or recorded ends no job (owner, 2026-12-11: "Yes, guard them").
        self._shown("the lanes' numbers and the record", self._said, went)
        self._shown("the answers about the past", self._parts)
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
        self._shown("the monitors' batches", self._batches)

    def _shown(self, what, step, *args):
        """Run a step that only shows or records (the review of 0.17.2, SE4; owner,
        2026-12-11: "Yes, guard them"). A fault there ends no job: it is said, with its
        traceback the first time and counted after, the monitors are dropped, since what they
        were told may now be wrong, and so are the answers about the past still being sent.
        They start afresh when they ask again."""
        try:
            step(*args)
        except Exception:
            self._fault_shown(what, "the monitors are dropped and ")
            for conn in set(self.watchers) | set(self.asked) | set(self.finding):
                self._drop(conn)
                self._unwatch(conn)
                self.asked.pop(conn, None)
                self.finding.pop(conn, None)
                try:
                    conn.close()
                except OSError:
                    pass
            self.events, self.said = [], None

    def _fault_shown(self, what, how=""):
        """Say a fault in what only shows or records: with its traceback the first time, and
        then counted. Called inside the `except`."""
        n = self.shown_faults.get(what, 0) + 1
        self.shown_faults[what] = n
        if n == 1:
            self.say("warden: FAULT in %s. No job ends: %sWarden goes on. The traceback:\n%s"
                     % (what, how, traceback.format_exc().rstrip()))
        elif n in (10, 100, 1000) or n % 10000 == 0:
            self.say("warden: FAULT in %s, %d times so far; the same is not said again but "
                     "at these counts" % (what, n))

    def _said(self, went):
        """Number the lanes, tell the monitors of this pass's grants, and keep the record."""
        self._number()
        # A grant is said with the numbers of its lanes, which it has only now; in the
        # order in which the state lists the grants.
        grants = [(job, self.d.jobs[job.id].grants.get(k)) for job, k in went
                  if job.id in self.d.jobs]
        for job, o in sorted((g for g in grants if g[1] is not None),
                             key=lambda g: (g[1].t_go, g[1].seq)):
            rows = self.rows.get(("grant", job.id, o.k), [])
            at = (self.past.open.get(("grant", job.id, o.k)) or {}).get("from")
            if o.kind == "token":
                self._emit("token", job=job.id, k=o.k, build=o.build, on=True, rows=rows, at=at)
            else:
                self._emit("go", job=job.id, k=o.k, unit=job.units.get(o.k), w=o.got,
                           rows=rows, at=at,
                           **dict({} if o.expect is None else {"expect": o.expect},
                                  **self._marks(o)))
        now = clock()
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
        lines = ["%s holds %s, waits for %s" % (self.jobs[i].name if i in self.jobs else i,
                                                 shown(holds), shown(waits))
                 for i, holds, waits in members]
        job = self.jobs.get(last)
        for k in ks:
            self.d.withdraw(last, k)
            if job is not None:
                job.units.pop(k, None)
                if job.connected:
                    self._send(job.conn, {"t": "no", "k": k, "why": "cycle", "cycle": lines})
        self.say("warden: a cycle of jobs that each hold what another waits for: %s. %d unit(s) "
                 "of %s (%s), which closed it, are refused"
                 % ("; ".join(lines), len(ks), last, job.name if job else "?"))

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
                by = [self.jobs[j.id].name for j in self.d.jobs.values() if j.id in self.jobs
                      and any(o.timing for o in j.grants.values())]
                return {"for": "timing lanes", "holder": by[0] if by else None}
            return {"for": "lanes", "holder": None}
        return None

    def _stuck(self, job):
        """Seconds a job has not read what waits for it, once that is long enough to show."""
        with self._out_lock:
            out = self._out.get(job.conn)
        stuck = out.stuck() if out is not None and job.connected else 0.0
        return round(stuck, 1) if stuck >= NOT_READING else None

    def _number(self):
        """Give what holds lanes its numbers, and take back those of what has ended. A grant
        keeps its numbers from its `go` to its end; a new one gets the lowest that are free,
        the oldest grant first. A job of fixed width has its block's numbers while it has the
        block, and its units are numbered within them. A service has numbers while its lanes
        count."""
        want, blocks = {}, {}
        for dj in self.d.jobs.values():
            if dj.has_block:
                want["block", dj.id] = (0.0, 0, dj.block, None)
            for o in dj.grants.values():
                want["grant", dj.id, o.k] = (o.t_go, o.seq, o.got,
                                             dj.id if dj.has_block else None)
        for key in self.d.counting():
            want["service", key] = (float("inf"), 0, self.d.svc[key][0], None)
        for key in [key for key in self.rows if key not in want]:
            del self.rows[key]
        new = sorted((key for key in want if key not in self.rows),
                     key=lambda key: (key[0] != "block", want[key][0], want[key][1]))
        for key in new:
            _, _, n, block = want[key]
            if block is None:
                taken = {r for k, rows in self.rows.items() for r in rows
                         if not (k[0] == "grant" and ("block", k[1]) in self.rows)}
                free = (r for r in itertools.count(1) if r not in taken)
            else:
                # Inside its job's block; past it only if the block is full, which a service
                # that starts beside its unit can make it.
                taken = {r for k, rows in self.rows.items() for r in rows
                         if k[0] != "block" or k[1] != block}
                mine = [r for r in self.rows.get(("block", block), []) if r not in taken]
                free = itertools.chain(mine, (r for r in itertools.count(1) if r not in taken
                                              and r not in mine))
            self.rows[key] = sorted(itertools.islice(free, n))
        # The record of what ran (`past.py`) begins and ends with the numbers. A grant's end
        # is on record already, by its `done` or `void`, with what that said.
        at = clock()
        for key in [key for key in self.past.open if key not in want]:
            if key[0] == "grant":
                # A grant that ended with no `done` or `void` of its own: a build's first
                # tokens, which end with its unit. The monitors are told here, or they keep
                # its lanes until the job ends (the review of 0.17.2, PL-5).
                rec = self.past.open[key]
                if "token" in rec:
                    self._emit("token", job=key[1], k=key[2], build=rec["token"], on=False,
                               at=at)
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
        times = units["times"] = timing.shown(self.times, job.key, job.listed,
                                              waiting + running)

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
            [(secs(job.units[o.k]), most(job.units[o.k]), o.got + dj.out(job.units[o.k]),
              self.now() - o.t_go)
             for o in (dj.grants.values() if dj else ()) if o.kind != "token" and o.k in job.units],
            dj.lanes if dj else 0, units["final"])
        at = None if rest is None else time.time() + rest
        if at is not None and job.end_at is not None and abs(at - job.end_at) < timing.SETTLE:
            at = job.end_at
        elif at is not None:
            at = float(round(at))
        job.end_at = at
        return {"at": at, "left": round(left, 1), "unknown": unknown}

    @staticmethod
    def _marks(o):
        """What a unit's grant says of itself only when there is something to say."""
        return dict({"backstop": o.backstop} if o.backstop else {},
                    **({"priority": "timing"} if o.timing else {}))

    def _entry(self, job):
        """One job, as the state has it."""
        dj = self.d.jobs.get(job.id)
        wait = self._waits(job)
        quiet = self._silent(job) if job.quiet_shown else None
        running = sorted(job.units[k] for k in (dj.grants if dj else ()) if k in job.units)
        units = job.picture([job.units[o.k] for o in (dj.offers if dj else ())
                             if o.k in job.units], running)
        expected = None
        if units:
            try:
                expected = self._expected(job, dj, units, running)
            except Exception:
                self._fault_shown("the expected times")
        # What runs, each with the numbers of its lanes: a unit by its name, a build's
        # further lane by the build's. In the order of their `go`.
        grants = [dict({"k": o.k, "rows": self.rows.get(("grant", job.id, o.k), []),
                        "for": round(self.now() - o.t_go, 1)},
                       **({"token": o.build} if o.kind == "token"
                          else dict({"unit": job.units.get(o.k)}, **self._marks(o))))
                  for o in sorted(dj.grants.values() if dj else (),
                                  key=lambda o: (o.t_go, o.seq))]
        return {
            "id": job.id, "name": job.name, "label": job.label, "pid": job.pid,
            "temp": job.temp,
            "connected": job.connected, "welcomed": job.welcomed,
            "not_reading": self._stuck(job),
            "silent": None if quiet is None else round(quiet, 1),
            "stuck": bool(dj and dj.stuck is not None),
            "ends_in": None if job.ended
            else round(max(0.0, self.silence - quiet), 1) if quiet is not None
            else None if job.connected or job.t_lost is None
            else round(max(0.0, self.grace - (self.now() - job.t_lost)), 1),
            "block": job.block, "has_block": bool(dj and dj.has_block),
            "lanes": dj.lanes if dj else 0,
            "offered": sum(1 for o in dj.offers if dj.begun(o)) if dj else 0,
            "running": running, "grants": grants,
            "block_rows": self.rows.get(("block", job.id), []),
            # A job whose Drover says its units: `done` counts units, not tries, and
            # `total` is known once every process has listed.
            "done": units["done"] if units else job.done,
            "total": units["listed"] if units and units["final"] else job.total,
            "units": units, "expected": expected,
            "cpu": None if job.cpu is None else round(job.cpu, 3),
            "wait": wait,
            "builds": {b: {"out": dj.out(b), "most": most}
                       for b, most in (dj.level.items() if dj else ())
                       if dj.out(b) or any(o.build == b for o in dj.offers)},
            "holds": [shown for _, shown, _ in job.wants] if job.welcomed else [],
            "for": round(self.now() - job.t_hello, 1)}

    def state(self):
        try:
            self._number()
        except Exception:
            self._fault_shown("the lanes' numbers and the record")
        counting = self.d.counting()
        return {"t": "state", "v": PROTOCOL, "release": VERSION, "spec": SPEC,
                "at": clock(),
                "budget": self.d.budget, "used": self.d.used,
                "load": {"lanes": self.d.load[1], "usual": self.d.s.budget,
                         "held": self.d.loaded(), "holders": self._load_holders(),
                         "spinning": self.spinners.spinning},
                "peak": self.peak,
                "timing": {"lanes": self.d.s.timing, "used": self.d.timing_used},
                "jobs": [self._entry(job)
                         for job in sorted(self.jobs.values(), key=lambda j: j.t_hello)],
                "temp": self.root,
                "pid": os.getpid(), "log": self.log_path, "settings": self.settings_path,
                "draining": self.draining,
                "store": self.store.picture() if self.store is not None else None,
                "services": [dict(s, counting=s["key"] in counting,
                                  rows=self.rows.get(("service", s["key"]), []))
                             for s in self.services.state(self.now())],
                "leaving": [e[0] for e in self.leaving], "left": list(self.left)}

def lanes_dir():
    """Where Warden keeps what must last: its settings, its log, later its history (owner,
    2026-12-02). Only a Warden outside the Claude app is to use it: inside the app what is
    written under %LOCALAPPDATA% goes to a copy that nothing outside sees."""
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Lanes")


DEFAULTS = {"budget": Settings.budget, "grace": GRACE, "silence": SILENCE, "temp": None,
            "history": storing.DAYS, "ports": list(portage.DEFAULT)}
SILENCE_LEAST = 30.0     # the least `silence` the settings file may name: Drover pings every 5 s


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
            raise ValueError("%s cannot be written (%s)" % (path, e.strerror or e))
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as e:
        raise ValueError("%s cannot be read (%s)" % (path, e.strerror or e))
    except ValueError as e:
        raise ValueError("%s is not JSON: %s" % (path, e))
    if not isinstance(data, dict):
        raise ValueError("%s is to hold one JSON object" % path)
    out = dict(DEFAULTS)
    for k, v in data.items():
        if k not in DEFAULTS:
            notes.append("`%s` in %s is not a setting and is ignored" % (k, path))
        elif k == "budget" and not (isinstance(v, int) and not isinstance(v, bool) and v >= 1):
            raise ValueError("`budget` in %s is to be a whole number of lanes, 1 or more" % path)
        elif k == "grace" and not (isinstance(v, (int, float)) and not isinstance(v, bool)
                                   and v >= 0):
            raise ValueError("`grace` in %s is to be a number of seconds, 0 or more" % path)
        elif k == "silence" and not (v is None or (
                isinstance(v, (int, float)) and not isinstance(v, bool) and v >= SILENCE_LEAST)):
            raise ValueError("`silence` in %s is to be a number of seconds, %g or more, or null "
                             "for never" % (path, SILENCE_LEAST))
        elif k == "history" and not (v is None or (
                isinstance(v, (int, float)) and not isinstance(v, bool) and 1 <= v <= 36500)):
            raise ValueError("`history` in %s is to be a number of days, 1 or more, or null for "
                             "no history" % path)
        elif k == "temp" and not (v is None or (isinstance(v, str) and os.path.isabs(v))):
            raise ValueError("`temp` in %s is to be null or a folder's full path" % path)
        elif k == "ports" and portage.span_of(v) is None:
            raise ValueError("`ports` in %s is to be [first, last], ports from 1024 to 65535"
                             % path)
        else:
            out[k] = v
    return out, notes


def ask(pipe, msg, timeout=10.0):
    """Send one message to the Warden on this pipe and return its answer, or None."""
    from multiprocessing.connection import Client
    try:
        conn = Client(pipe, "AF_PIPE")
    except OSError:
        return None
    try:
        conn.send_bytes(json.dumps(msg).encode("utf-8"))
        if conn.poll(timeout):
            return json.loads(conn.recv_bytes().decode("utf-8"))
    except (OSError, EOFError, ValueError):
        pass
    finally:
        conn.close()
    return None


def main(argv=None):
    import argparse
    import getpass
    ap = argparse.ArgumentParser(prog="python -m warden", description="Warden, the machine-wide "
                                 "server of Lanes: a prototype. On the usual pipe its settings "
                                 "come from the file warden.json in %%LOCALAPPDATA%%\\Lanes, "
                                 "read at its start and on --reload.")
    ap.add_argument("--pipe", metavar="NAME", help="the pipe to listen on (default: WARDEN_PIPE, "
                    "or one for this user)")
    ap.add_argument("--settings", metavar="FILE", help="the settings file (default, on the "
                    "usual pipe only: warden.json in %%LOCALAPPDATA%%\\Lanes)")
    ap.add_argument("--budget", type=int, metavar="N", help="lanes to share (default %d). Only "
                    "with no settings file: on a pipe of its own, for a trial" % Settings.budget)
    ap.add_argument("--load", type=int, metavar="N", help="lanes to share while a job holds "
                    "system load (default: the logical processors and two, %d here). For a "
                    "trial on a pipe of its own" % load_lanes())
    ap.add_argument("--ports", metavar="FIRST-LAST",
                    help="the ports Warden gives to the processes that ask for one (default "
                    "%d-%d). Only with no settings file" % portage.DEFAULT)
    ap.add_argument("--grace", type=float, metavar="SECONDS",
                    help="how long a Drover whose connection is gone has to exit before it is "
                    "ended (default %g). Only with no settings file" % GRACE)
    ap.add_argument("--silence", type=float, metavar="SECONDS",
                    help="how long a Drover that has pinged may send nothing, its connection "
                    "whole, before it is ended (default %g; 0 for never). Only with no settings "
                    "file" % SILENCE)
    ap.add_argument("--temp", metavar="FOLDER", help="the root of temporary directories, which "
                    "Warden empties as it starts (default: one under %%TEMP%%\\lanes). Only "
                    "with no settings file")
    ap.add_argument("--log", metavar="FILE", help="the log file: every line Warden says, and "
                    "the traceback of whatever ends it (default: warden.log beside the settings "
                    "file, or with none the name of the temporary root with .log added)")
    ap.add_argument("--history", metavar="FILE", help="keep what ran in this file, for a trial. "
                    "Only with no settings file; with one it is history.db beside it, for the "
                    "days that `history` says there")
    ap.add_argument("--background", action="store_true", help="start Warden with no window, "
                    "outside the Claude app if this is inside it, and return")
    ap.add_argument("--stop", action="store_true", help="have the Warden that is listening "
                    "stop: the jobs under it finish, no new job is taken, and it exits when the "
                    "last has gone. The command waits for that; interrupting it does not undo "
                    "the request")
    ap.add_argument("--abort", action="store_true", help="end the Warden that is listening at "
                    "once, and with it every job under it")
    ap.add_argument("--reload", action="store_true", help="have the Warden that is listening "
                    "read its settings file again")
    a = ap.parse_args(argv)
    pipe = a.pipe or pipe_name()
    usual = pipe.lower() == (r"\\.\pipe\warden.%s" % getpass.getuser()).lower()
    inside = bool(os.environ.get("CLAUDECODE"))
    # The settings file is in force on the usual pipe, or when one is named. A Warden running
    # inside the Claude app would read and write the app's copy of that folder, so it takes
    # options instead; one started from there with --background runs outside and takes the file.
    filed = bool(a.settings) or (usual and (a.background or not inside))
    given = [n for n in ("budget", "grace", "silence", "temp", "history", "ports")
             if getattr(a, n) is not None]
    if a.ports is not None and portage.span_of(a.ports) is None:
        print("warden: --ports is to be FIRST-LAST, ports from 1024 to 65535, not %r" % a.ports)
        return 2
    state = ask_state(pipe)
    if a.stop:
        if not state:
            print("warden: none is listening on %s" % pipe)
            return 1
        got = ask(pipe, {"t": "drain"})
        if not got or got.get("t") != "draining":
            print("warden: process %s did not answer the request to stop; it may run code from "
                  "before there was one. --abort ends it at once, with every job under it"
                  % state.get("pid"))
            return 1
        print("warden: process %s is stopping: %d job(s) under it finish first, and no new job "
              "is taken. Waiting for it to go (--abort ends it at once)"
              % (state.get("pid"), got.get("jobs", 0)))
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
            print("warden: no longer waiting; process %s still stops when its jobs are over"
                  % state.get("pid"))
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
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "warden: process %s was ended "
                            "by --abort, with %d job(s) under it\n"
                            % (state.get("pid"), len(state.get("jobs", ()))))
            except OSError:
                pass
        print("warden: process %s %s; %d job(s) were under it"
              % (state.get("pid"), "is ended" if ok else "could not be ended",
                 len(state.get("jobs", ()))))
        return 0 if ok else 1
    if a.reload:
        if not state:
            print("warden: none is listening on %s" % pipe)
            return 1
        got = ask(pipe, {"t": "reload"})
        if not got or got.get("t") != "reloaded":
            print("warden: process %s did not answer the request; it may run code from before "
                  "there was one" % state.get("pid"))
            return 1
        for note in got.get("notes") or []:
            print("warden: " + note)
        if not got.get("ok"):
            print("warden: nothing is changed: %s" % got.get("why"))
            return 1
        print("warden: %s read again: %s" % (got.get("settings"), "; ".join(got["changes"])
                                             if got.get("changes") else "nothing is changed"))
        return 0
    if state:
        # One Warden for each user. If one is listening already there is nothing to do, and
        # saying what it is doing is more use than an error.
        print("warden: one is already listening on %s: process %s, release %s, %d of %d lanes "
              "in use, %d job(s); its log is %s. Nothing was started"
              % (pipe, state.get("pid"), state.get("release") or "not said (before 0.5.0)",
                 state.get("used", 0), state.get("budget", 0),
                 len(state.get("jobs", ())), state.get("log")))
        return 0
    if state is False:
        print("warden: something has %s open and does not answer as a Warden" % pipe)
        return 1
    if filed and given:
        print("warden: --%s cannot be given here: this Warden's settings come from %s. Change "
              "the file, and `python -m warden --reload` if one is running"
              % (", --".join(given), a.settings or os.path.join(lanes_dir(), "warden.json")))
        return 2
    if a.background:
        args = []
        for flag, value in (("--settings", a.settings), ("--temp", a.temp), ("--log", a.log),
                            ("--history", a.history)):
            if value:
                args += [flag, os.path.abspath(value)]
        for flag, value in (("--budget", a.budget), ("--grace", a.grace),
                            ("--silence", a.silence), ("--load", a.load), ("--ports", a.ports)):
            if value is not None:
                args += [flag, str(value)]
        ok, text = background(pipe, args)
        print(text)
        return 0 if ok else 1
    path, notes = None, []
    s = {"budget": a.budget if a.budget is not None else Settings.budget,
         "grace": a.grace if a.grace is not None else GRACE,
         "silence": SILENCE if a.silence is None else (a.silence if a.silence > 0 else None),
         "temp": a.temp, "history": storing.DAYS if a.history else None,
         "ports": portage.span_of(a.ports) if a.ports else portage.DEFAULT}
    if filed:
        path = os.path.abspath(a.settings or os.path.join(lanes_dir(), "warden.json"))
        try:
            s, notes = read_settings(path)
        except ValueError as e:
            print("warden: not started: %s" % e)
            try:
                Log(a.log or os.path.join(os.path.dirname(path), "warden.log"), echo=False).say(
                    "warden: not started: %s" % e)
            except OSError:
                pass
            return 2
    server = Server(pipe, Settings(budget=max(1, s["budget"])), grace=max(0.0, s["grace"]),
                    root=s["temp"], silence=s["silence"],
                    load=a.load if a.load and a.load > 0 else None,
                    store=None if s["history"] is None else os.path.join(
                        os.path.dirname(path), "history.db") if path
                    else os.path.abspath(a.history),
                    days=s["history"], ports=tuple(s["ports"]))
    server.settings_path, server.temp_setting = path, s["temp"]
    if path:
        server.services.folder = os.path.join(os.path.dirname(path), "services")
    log = Log(a.log or (os.path.join(os.path.dirname(path), "warden.log") if path
                        else server.root + ".log"))
    server.say = log.say
    server.log_path = log.path
    for note in notes:
        log.say("warden: " + note)
    if inside:
        log.say("warden: this Warden was started from inside a Claude session. It ends when the "
                "app does, and every job under it with it, and it does not use the settings "
                "file. For daily use start it with --background, or from a terminal of your own.")
    try:
        server.start()
    except OSError as e:
        log.say("warden: cannot open %s: another Warden has it, most likely (%s)"
                % (server.pipe, e.strerror or e))
        return 1
    except Exception:
        log.crash("its start", sys.exc_info())
        return 1
    log.say("warden: release %s, process %d listening on %s, budget %d, grace %g s, a silent "
            "Drover ended after %s; temporary directories under %s; settings from %s; %s; this "
            "log is %s"
            % (VERSION, os.getpid(), server.pipe, server.d.s.budget, server.grace,
               _secs(server.silence), server.root, path or "its options",
               "its history is %s, kept for %g days" % (server.store.path, server.store.days)
               if server.store else "it keeps no history", log.path))
    return serve_logged(server, log)
