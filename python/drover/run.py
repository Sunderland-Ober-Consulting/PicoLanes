"""Run a whole job file: Drover's runner.

It reads a job file, starts the processes in the order the file gives, names units to the
processes that speak Droverish, and keeps the job's queue. Under Warden, which is the routine
way, it offers Warden the units that are ready and starts each on Warden's `go`; if Warden is
lost it ends its processes and exits with code 3. With `--alone`, an exception, there is no
Warden: it decides the starts itself and keeps the units running at any moment within a width
it is told.

    python -m drover run JOBFILE [--width N] [--alone] [--param NAME=VALUE]... [--only PAT]... [--exclude PAT]...

What it does not do yet is said in python/README.md and in spec/README.md, "What works". In
short: no `runs`, no desktops or ports; and in a run alone a resource shared between jobs is a
named mutex of Windows, exclusive only.

A ninja build (`"tool": "ninja"`) is one unit that holds one lane, the slot ninja always has. The
runner is its jobserver: every further lane the build may use is a token in a semaphore. A token
that ninja has not taken is taken back the moment a unit wants its lane; one that ninja holds comes
back when an edge ends, to a thread that waits for it. Ninja looks at the semaphore only when an
edge ends, so the build's width changes only then, both ways.
"""

import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from . import SPEC, cpu, jobfile, launch, refusal, release_key
from .jobfile import unit_problems
from .clean import remove_tree
from .drive import _follows, _kill
from .match import matches, may_begin
from .link import PROTOCOL, Link, older_warden, replaceable, start_warden
from .process import PREFIX, RESULTS
from .services import STOP_WITHIN, Local

BELOW_NORMAL = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
NORMAL = getattr(subprocess, "NORMAL_PRIORITY_CLASS", 0)
ABOVE_NORMAL = getattr(subprocess, "ABOVE_NORMAL_PRIORITY_CLASS", 0)
LOAD = jobfile.LOAD  # system load: Warden's own resource (topics/system-load.md)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
EXIT_WALL = 10.0     # seconds a process gets to exit once its standard input is closed, and a
#                      Droverish copy once its standard output is
HELD_OPEN = 1.0      # seconds a process's standard output may stay open after it exited, held
#                      by something it started, before its tree is ended (review of 0.17.2, RU6)
TIMING = max(1, (os.cpu_count() or 4) // 4)  # alone: the lanes units of priority `timing` may have
NO_WARDEN = 3        # the exit code of a job that lost its Warden
WAITED = 4           # the exit code of a job that was ended at its wait limit
WAIT_LIMIT = 1800.0  # seconds a job may wait with nothing of its own running: `limits.wait`.
                     # As the default it leaves out a wait that is only for lanes (owner,
                     # 2026-12-04): lanes come free when the units that hold them end. And one
                     # between `timing` work and system load, which shut each other out
                     # (owner, 2026-12-11).
WAIT_SAY = 60.0      # seconds into a wait after which Drover says what the job waits for
TIMING_LANES = "timing lanes"  # what Warden says a job waits for that waits for one of those
SPARED = ("lanes", TIMING_LANES, LOAD)  # what the default wait limit leaves out a wait for
LIST_WALL = 120.0    # seconds a process gets to print its list
PING_EVERY = 5.0     # seconds between two pings to Warden (design-server 8.1)
SILENT_SAY = 10.0    # seconds without a word from Warden after which Drover says so
SILENT_END = 300.0   # seconds of Warden's silence, its pipe whole, after which the job is ended
CLOCK_GAP = 2.0      # a gap in Drover's own clock that restarts what it was timing
DRAIN = 0.05         # seconds the loop reads what processes said before it looks at the limits again
QUEUED = 20000       # lines that may wait to be read: above them the processes' readers wait
OUT_KEPT = 16000     # characters of a unit's output that are kept for its record
STUCK_AFTER = 1.0    # seconds nothing of the job has run or could start before it says `stuck`
END_STEP = 15.0      # seconds each step of ending a job may take before Drover's watchdog ends
                     # the process outright (design-server 8.2)
END_REMOVE = 60.0    # the same for removing the job's folders, once its result is written
UNITS_AT_ONCE = 500  # the most units one `units` message names to Warden
PROCESSORS = os.cpu_count() or 4     # the most CPU seconds a tree can use in one second
# What a ninja build is told to start every status line with: edges finished, edges in all, edges
# running. Ninja prints one such line as each edge finishes, and counts that edge as running.
NINJA_STATUS = "@drover-ninja %f/%t %r | "
NINJA_LINE = re.compile(r"@drover-ninja (\d+)/(\d+) (\d+) \| ?(.*)")
NINJA_SERVED = "ninja: Jobserver mode detected"
QUIET = 0.5              # seconds without a status line after which ninja has surely looked
EVEN_GAP = 2             # lanes a build has above a hungry one of its job before it is asked for
#                          one: a difference of one is left (topics/following-width.md section 13)
DIP = 0.25               # seconds a process that follows may hold less than it was told and still
#                          count as using every lane: a pool says one lower when a worker ends
#                          and one higher when the next has started (section 16 there)
MSPDBSRV = "_MSPDBSRV_ENDPOINT_"   # names the mspdbsrv.exe that MSVC's tools connect to
# A WSL process: make its temporary directory on the Linux side, run it, remove the directory.
# $0 is the directory; the rest is `NAME=value ... command`, handed to env as it is.
WSL_SHELL = 'mkdir -p "$0" && env "$@"; rc=$?; rm -rf "$0"; exit $rc'


def _end(copy):
    """End a copy's whole tree. Its job object first, where it has one: that ends every
    process in it at once, while `taskkill` takes a quarter of a second to start on a busy
    machine, in which a tree that passed a CPU limit goes on using CPU time."""
    copy.ended = True                # its exit code is Drover's doing, and says nothing of it
    if copy.meter is not None:
        copy.meter.end()
    _kill(copy.popen)


def _shut(copy):
    """Close a copy's standard input, which nothing else closes. Its output pipes are closed
    by the threads that read them."""
    stdin = copy.popen.stdin
    if stdin is not None and not stdin.closed:
        try:
            stdin.close()
        except OSError:          # what was written and not read is lost with the process
            pass


class Unit:
    def __init__(self, key, name, attrs, owner):
        self.key, self.name, self.attrs, self.owner = key, name, attrs, owner
        self.state = "wait"          # wait, fly, done
        self.result = None           # pass, fail, skip, error; None if it was not run
        self.why = None              # why it was not run
        self.msg = self.at = self.cpu = None
        self.cases, self.out, self.progress = [], "", None
        self.tries = 0               # attempts started
        self.deaths = 0              # copies that died with this unit in flight
        self.t0 = self.wall = None
        self.total_wall = 0.0
        self.copy = self.temp = None
        self.selected = True
        self.left = []               # what it left in its temporary directory
        self.flaky = False           # it failed, was run again, and may yet pass
        w = attrs.get("w", 1)
        self.w = w if isinstance(w, int) and not isinstance(w, bool) and w >= 1 else 1
        # Priority `timing`: its process runs above normal priority while the unit runs, and has
        # no other unit meanwhile. The unit's own word counts, then its process's.
        said = attrs.get("priority")
        self.timing = (said if said in jobfile.PRIORITIES else owner.spec["priority"]) == "timing"
        if self.timing:
            attrs["exclusive"] = True
        self.backstop = 0            # of `w`, the lanes a plain process claims and leaves idle
        self.reqs = []               # (resource, "place" or "shared")
        self.limit = None            # "wall" or "cpu" if a limit ended it
        # CPU time. `meter` is its copy's, where Drover measures the unit itself: `base` is what
        # the meter read when the unit was named. In a process that runs several units at once
        # there is no meter, and `said` is what the process last reported.
        self.meter, self.base, self.said = None, 0.0, None
        self.total_cpu = None        # over every try, as `total_wall` is
        self.k = None                # under Warden: the number of its offer, while it is on offer
        self.grant = None            # under Warden: the number of its grant, while it runs
        self.js = None               # a ninja build's Jobserver
        self.first = []              # under Warden: the tokens offered with a ninja build's unit
        self.temp_wsl = None         # its temporary directory on the Linux side, if it runs there
        # Under Warden, for its picture of the queue (`_say_units`): the unit was named to
        # Warden; its last grant ended in a `done`; it was said to be dropped.
        self.told = self.granted_done = self.dropped = False
        self.try_cpu = None          # CPU seconds of the try that just ended, if measured

    @property
    def final(self):
        return self.state == "done"

    @property
    def good(self):
        """Passed, for the purpose of `after`: pass or skip, or not selected at all."""
        return self.final and (self.result in ("pass", "skip") or not self.selected)

    def number(self, key, default=None):
        v = self.attrs.get(key, default)
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else default


class Copy:
    def __init__(self, proc, index):
        self.proc, self.index = proc, index
        self.popen = self.log = self.temp = None
        self.meter = None            # of the CPU time of its whole tree (cpu.py)
        self.v = None                # the version it said in `listed`
        self.can = set()             # keys of the units it listed
        self.listed = False
        self.slots = 1
        self.flying = {}             # key -> Unit
        self.closed = self.gone = False
        self.t0 = self.closed_at = None
        # Its end is known from its handle and its output both (review of 0.17.2, RU6): `code`
        # once it has exited, `eof` once its standard output has ended, and `over` once both
        # are taken in (`_on_eof`).
        self.code = self.exited_at = self.eof_at = None
        self.eof = self.over = self.pressed = False
        self.reading = None          # since when its output's reader waits on the pipe
        self.ended = False           # Drover ended it (`_end`)
        self.blank = False           # an empty line was read and not yet written to the log
        self.raised = False          # it runs above normal priority, for a unit that does


class Proc:
    def __init__(self, spec):
        self.spec = spec
        self.name = spec["name"]
        self.plain = spec["plain"]
        self.space = spec["namespace"]
        self.state = "pending"       # pending, running, done, blocked
        self.why = None
        self.copies = []
        self.listed = False
        self.unit = None             # a plain process's one unit
        self.selected = True
        self.slotted = False         # it runs several units at once
        self.reports = False         # and reports their CPU time as they run (version 0.4)
        self.cpu_noted = False       # it was said that its units' `cpu` limits are not enforced
        self.told = False            # under Warden: its units were named to Warden, or it
        #                              was said that it will never list


class Lock:
    """A resource shared with other jobs: a named mutex, so that it is free when its holder dies."""

    def __init__(self, label):
        import ctypes
        self._k = ctypes.WinDLL("kernel32", use_last_error=True)
        self._k.CreateMutexW.restype = ctypes.c_void_p
        self._k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self._k.ReleaseMutex.argtypes = [ctypes.c_void_p]
        name = "drover-" + hashlib.sha1(label.lower().encode("utf-8")).hexdigest()[:24]
        self._h = self._k.CreateMutexW(None, False, name)
        self.held = 0

    def take(self):
        if self.held:
            self.held += 1
            return True
        if self._h and self._k.WaitForSingleObject(self._h, 0) in (0, 0x80):  # got it, or abandoned
            self.held = 1
            return True
        return False

    def give(self):
        self.held -= 1
        if not self.held and self._h:
            self._k.ReleaseMutex(self._h)


class Jobserver:
    """The jobserver of one ninja build: a named semaphore of Windows, which ninja 1.13 opens by the
    name it finds in MAKEFLAGS. It is made anew for each build, since a ninja that is killed does not
    give its tokens back.

    `out` counts the tokens that are not in the runner's hands: those lying in the semaphore and
    those ninja holds. The runner cannot tell the two apart by looking, but it can by trying:
    `take` gets back only tokens that lie there. A token ninja holds comes back when its edge ends,
    and then only to someone already waiting, so `reclaim` keeps a thread waiting for as many as
    are wanted; each one it gets is posted to the runner's queue.

    Until the runner reads that word, `out` still counts the token, and `came` says how many such
    there are. What is wanted back is wanted less those: without that, edges that ended together
    cost a build one token more than was asked of it (found 2026-12-11). So `take` and `reclaim`
    first have the thread stand still (`_still`), and `came` is then exact."""

    INFINITE = 0xFFFFFFFF

    def __init__(self, post):
        import ctypes
        k = self._k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateSemaphoreW.restype = k.CreateEventW.restype = ctypes.c_void_p
        k.CreateSemaphoreW.argtypes = [ctypes.c_void_p, ctypes.c_long, ctypes.c_long,
                                       ctypes.c_wchar_p]
        k.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k.WaitForSingleObject.restype = ctypes.c_uint32
        k.WaitForMultipleObjects.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p),
                                             ctypes.c_int, ctypes.c_uint32]
        k.WaitForMultipleObjects.restype = ctypes.c_uint32
        k.ReleaseSemaphore.argtypes = [ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p]
        k.SetEvent.argtypes = k.CloseHandle.argtypes = [ctypes.c_void_p]
        self.name = "drover-js-%d-%s" % (os.getpid(), os.urandom(6).hex())
        self._sem = k.CreateSemaphoreW(None, 0, 0x7FFF, self.name)
        self._evt = k.CreateEventW(None, False, False, None)      # wakes the waiting thread
        if not self._sem or not self._evt:
            raise OSError("cannot make a semaphore for the build")
        self._both = (ctypes.c_void_p * 2)(self._evt, self._sem)
        self._lock = threading.Condition()
        self._want, self._stop, self._post = 0, False, post
        self._idle = False           # the thread waits for no token
        self.out = 0
        self.came = 0                # tokens the thread got and the runner has not yet read of
        self.closed = False
        self.served = False          # ninja said that it found the jobserver
        self.lines = 0               # status lines read
        self.idle = False            # ninja said there was nothing to build
        self.edges = self.total = None
        self.widest = 0              # the most edges ninja reported running
        # Under Warden: each token that is out is a grant of Warden's.
        self.key = None              # the build's name to Warden: its unit's key
        self.tokens = []             # [number of the grant, status lines read when it was put;
        #                              -1 for one put before the build's process was made]
        self.offered = set()         # the numbers of the token offers that stand
        self.level = None            # the most tokens Warden lets it have out
        self.sparing = False         # Warden said that lanes are wanted
        self.running = 0             # edges running by the last status line, the ended one included
        self.t_line = None           # when the last status line was read
        self.probed = False          # the semaphore was looked into since that line
        self.t_born = None           # when the build's process was made
        self.lying = 0               # tokens found lying, passed over, since the last line
        self.t_look = None           # when the semaphore was last looked into
        self.lies = 0                # the tokens that lay there then
        self.owed = 0                # tokens to come back for this job's own units
        self.base = 1                # the lanes that are its unit's: ninja's own slot
        self.even = 0                # tokens asked of it for another build of its job
        self.hungry = None           # since when it could use more and had none to take
        self._thread = threading.Thread(target=self._wait, daemon=True)
        self._thread.start()

    def _wait(self):
        while True:
            with self._lock:
                while self._want <= 0 or self._stop:
                    self._idle = True
                    self._lock.notify_all()
                    if self._stop:
                        return
                    self._lock.wait()
                self._idle = False
            # The event is looked at first, so once it is set no token is taken.
            if self._k.WaitForMultipleObjects(2, self._both, False, self.INFINITE) == 1:
                with self._lock:
                    self._want = max(0, self._want - 1)
                    self.came += 1
                self._post(("token", self, None))

    def _still(self):
        """Have the thread wait for nothing, and see that it does. Returns `came`."""
        with self._lock:
            self._want = 0
            if not self._idle:
                self._k.SetEvent(self._evt)
                while not self._idle and self._thread.is_alive():
                    self._lock.wait(1.0)
            return self.came

    def asked(self, n, or_more=False):
        """Is the thread waiting for what is left of `n` already, or for more? Then it is left to
        it: while it stands still, a token that ninja gives back may go to ninja's next edge."""
        with self._lock:
            left = max(0, n - self.came)
            return self._want > left and or_more or self._want == left

    def arrived(self):
        """The runner has read of a token that the thread got."""
        with self._lock:
            self.came -= 1
        self.out -= 1

    def put(self, n):
        """Offer the build `n` more tokens."""
        if n > 0 and self._k.ReleaseSemaphore(self._sem, n, None):
            self.out += n

    def take(self, n):
        """Take back up to `n` tokens that ninja has not taken, less those that the thread got
        already. Returns how many it got. None, if the thread waits for as many: then none lies
        there that it does not get, and it is left to it (`asked`). Otherwise nothing is waited
        for after it until `reclaim`."""
        if self.asked(n, or_more=True):
            return 0
        n -= self._still()
        got = 0
        while got < n and self._k.WaitForSingleObject(self._sem, 0) == 0:
            got += 1
        self.out -= got
        return got

    def reclaim(self, n):
        """Have `n` tokens come back as ninja's edges end, those that the thread got already
        among them; 0 stops the waiting."""
        if not self.asked(n):
            n -= self._still()
            with self._lock:
                self._want = max(0, n)
                self._lock.notify_all()

    def close(self):
        """The build is over. Returns the tokens that were out."""
        self.closed = True
        with self._lock:
            self._stop = True
            self._lock.notify_all()
        self._k.SetEvent(self._evt)
        self._thread.join(2)
        if not self._thread.is_alive():
            self._k.CloseHandle(self._sem)
            self._k.CloseHandle(self._evt)
        out, self.out = self.out, 0
        return out

    def room(self):
        """How many more tokens the build may be offered: ninja takes what it can use."""
        return 0 if self.closed else 0x7FFF


class Follower:
    """The width of a plain process that follows the lanes (job-file.md section 6c). It stands
    where a ninja build's Jobserver does: the process's unit holds `least` lanes, and every lane
    above them is a token, which under Warden is a grant of Warden's.

    The runner tells the process its width in a `width` line and the process says what it holds
    in a `held` line that names the width it last read. The two directions cross, so only one
    `width` line is ever unanswered: a `held` line that names the width told last was written
    after the process read it. `out` counts the tokens that are the process's: it rises when the
    runner gives one and falls only at the process's word."""

    def __init__(self, least, most):
        self.least, self.most = least, most
        self.out = 0
        self.closed = False
        self.key = None              # the process's name to Warden: its unit's key
        self.tokens = []             # [number of the grant, 0]
        self.offered = set()         # the numbers of the token offers that stand
        self.level = None            # the most tokens Warden lets it have out
        self.sparing = False         # Warden said that lanes are wanted
        self.owed = 0                # tokens to come back for this job's own units
        self.base = least            # the lanes that are its unit's
        self.even = 0                # tokens asked of it for another build of its job
        self.hungry = None           # since when it could use more and had none to take
        self.dip = None              # since when, while hungry, it holds less than it was told
        self.slack = None            # since when it holds less than it was told, hungry or not
        self.lines = 0               # not used: a Jobserver's tokens are dated by it
        self.send = None             # writes a `width` line; False if the process cannot be told
        self.told = least            # the width the process was last told
        self.widths = {least}        # every width it was ever told
        self.pending = False         # the last `width` line is not yet answered
        self.spoke = False           # it has said `held`
        self.deaf = False            # a `width` line could not be written
        self.held = None             # what it last said it holds
        self.want = 0                # tokens the runner wants back
        self.widest = least          # the widest it was told

    def room(self):
        """How many more tokens the process may be given."""
        if self.closed or self.deaf or not self.spoke:
            return 0
        return max(0, self.most - self.least - self.out)

    def unused(self):
        """Lanes it was told and does not hold, by its last word on the width it has now."""
        if not self.spoke or self.pending:
            return 0
        return max(0, self.told - max(self.held, self.least))

    def lasting(self, now):
        """Lanes it was told and has not held for `DIP` seconds: lanes it does not use. A pool
        of workers holds one fewer between one worker's end and the next one's start, and
        says so; that is no lane to ask back (topics/following-width.md section 20)."""
        n = self.unused()
        if not n:
            self.slack = None
            return 0
        if self.slack is None:
            self.slack = now
        return n if now - self.slack >= DIP else 0

    def put(self, n):
        """Give the process `n` more tokens: a wider width."""
        self.out += n
        self._aim()

    def take(self, n):
        """A token comes back only at the process's word: none is to be had at once."""
        return 0

    def reclaim(self, n):
        """Want `n` of the process's tokens back; 0 stops the wanting. While a narrower width is
        unanswered the wanting is not lowered: the answer is what frees the lanes."""
        n = min(n, self.out)
        if self.pending and n < self.want:
            return
        self.want = n
        self._aim()

    def _aim(self):
        target = self.least + self.out - self.want
        if self.closed or self.deaf or self.pending or not self.spoke or target == self.told:
            return
        if not self.send(target):
            self.deaf = True
            return
        self.told, self.pending = target, True
        self.slack = None            # what it holds of the new width is not yet known
        self.widths.add(target)
        self.widest = max(self.widest, target)

    def heard(self, held, named):
        """A `held` line. Returns (tokens that came back, the breach or None, whether it was the
        process's first)."""
        ok = all(isinstance(x, int) and not isinstance(x, bool) for x in (held, named))
        if not ok or held < 0:
            return 0, "its `held` line does not give `held` and `width` as whole numbers", False
        if named not in self.widths:
            return 0, ("its `held` line names a width of %d, which Drover never told it" % named), False
        if held > named and (self.held is None or held > self.held):
            return 0, ("it said it holds %d lanes with a width of %d, and held %s before"
                       % (held, named, "none" if self.held is None else self.held)), False
        first, self.spoke, self.held = not self.spoke, True, held
        if held >= self.told:
            self.slack = None        # it holds all it was told: a dip, if it was one, is over
        freed = 0
        if named == self.told:
            self.pending = False
            freed = max(0, min(self.least + self.out - max(self.told, held, self.least),
                               self.want))
            self.out -= freed
            self.want -= freed
        self._aim()
        return freed, None, first

    def close(self):
        """The process is over. Returns the tokens that were out."""
        self.closed = True
        out, self.out = self.out, 0
        return out


BUILDS = (Jobserver, Follower)


class Watchdog:
    """Ends the process outright when a step of ending the job stands still (design-server 8.2;
    owner, 2026-12-04: "Yes, both"). The path that ends a job ends processes, closes files and
    pipes and removes folders, and any of those can hang; a Drover that hangs there keeps its
    lanes and its resources. A thread of its own looks at the step under way, and when one has
    taken longer than it was given it says so on standard error and ends the process with
    `code`. The job object then ends what the process started, and Warden sees it exit.

    The time is counted by the looks of that thread, a look counting for a second at most, so
    that a machine that slept, or a process stopped in a debugger, is not taken for a hang."""

    LOOK = 0.25                      # seconds between two looks
    MOST = 1.0                       # the most seconds one look counts for
    die = staticmethod(os._exit)

    @staticmethod
    def tell(data):
        os.write(2, data)

    def __init__(self):
        self.code = 2                # the exit code if it must end the process
        self.result = None           # where the job's result was written, once it was
        self._lock = threading.Lock()
        self._step = self._left = self._given = None
        self._thread = None

    def watch(self, step, secs):
        """A step of the ending begins: it has `secs` seconds."""
        with self._lock:
            self._step, self._left, self._given = step, secs, secs
            if self._thread is None:
                self._thread = threading.Thread(target=self._look, daemon=True)
                self._thread.start()

    def rest(self):
        """Nothing is watched any more."""
        with self._lock:
            self._step = self._left = None

    def _look(self):
        last = time.monotonic()
        while True:
            time.sleep(self.LOOK)
            now = time.monotonic()
            spent, last = min(now - last, self.MOST), now
            with self._lock:
                if self._left is None:
                    self._thread = None
                    return
                self._left -= spent
                if self._left > 0:
                    continue
                step, given = self._step, self._given
                self._thread = None
            self._bark(step, given)
            return

    def _bark(self, step, given):
        text = ("drover: %s took more than %g s. Drover's watchdog ends the process, and with "
                "it what the job started, with exit code %d; %s\n"
                % (step, given, self.code, "the result is in %s" % self.result if self.result
                   else "no result was written"))

        def tell():
            try:
                self.tell(text.encode("utf-8", "replace"))
            except (OSError, ValueError):
                pass
        # Standard error may be what stands still: the line gets a second, and no more.
        teller = threading.Thread(target=tell, daemon=True)
        teller.start()
        teller.join(1.0)
        self.die(self.code)


class Runner:
    def __init__(self, job, width, only=None, exclude=None, verbose=False, say=print):
        self.dog = Watchdog()        # ends the process if ending the job stands still
        self.job, self.width, self.verbose, self.say = job, max(1, width), verbose, say
        self.fixed = None            # under Warden: the width asked for, a block of lanes
        self.local_services = []     # with no Warden: the job's services, started here
        self.only, self.exclude = only or [], exclude or []
        self.q = queue.Queue()
        self.procs = [Proc(p) for p in job["processes"]]
        self.by_name = {p.name: p for p in self.procs}
        self.units = {}              # key -> Unit, in the order listed
        self.spaces = {}             # namespace -> [Proc]
        for p in self.procs:
            if not p.plain:
                self.spaces.setdefault(p.space, []).append(p)
        self.used = 0                # lanes in use; a build's tokens count while they are out
        self.builds = []             # the Jobserver of every ninja build that is running
        self.unborn = []             # alone: the builds whose process waits for this pass's tokens
        self.lanes_log = None
        self.holders = {}            # resource name -> {"places": n, "shared": n}
        self.locks = {}              # resource name -> Lock, for project and machine scope
        self.job_locks = []
        self.warnings, self.errors = [], []
        self.t_start = time.perf_counter()
        self.busy_since, self.busy_total = None, 0.0
        self.jobdir = job["jobdir"]
        self.logdir = None
        self.cpu_all = None          # CPU seconds of every copy, read when the run is over
        self.link = None            # the connection to Warden, if this job runs under one
        self.job_id = None
        self.offers = {}             # the number of an offer -> its Unit
        self.dones = []              # `done` messages that wait for the pass's offers
        self.next_k = 0
        self.job_held = set()        # resources the job holds for its whole run, by Warden's grant
        self.lost = False
        self.short = 0               # lanes this job's own units wait for, under Warden
        self.lacks = 0               # those its `timing` units wait for alone, as Warden says it
        self.capped = set()          # the builds that are offered no token: each has EVEN_GAP
        #                              lanes above a hungry build of the job
        self.t_even = 0.0            # when a token last came back for another build
        self.temp_name = None        # the job's folder under Warden's root, by its name
        # Temporary directories of WSL processes and units are on the Linux side (job-file.md
        # 2b): drvfs under /mnt has no case, no modes and no FIFOs, and is slow.
        self.wsl_root = "/tmp/drover/" + os.path.basename(job["jobdir"])
        self.wsl_used = False
        self.temp_warden = False     # Warden has the job's folder, and removes it
        self.services_differ = []    # what `welcome` said of shared services that differ
        self.service_lanes = False   # under Warden: it counts the lanes a service holds
        self.tells = False           # under Warden: it takes the job's units (`units`, `drop`)
        self.t_owed = 0.0            # when the builds were last asked for tokens for them
        # The wait clock (since release 0.7.0): it runs from the job's start while nothing of
        # the job's runs, and a unit that starts sets it back.
        self.wait_since = None
        self.wait_said = None        # what the job was last said to wait for, in this wait
        self.wait_tick = None        # when the wait clock was last looked at, in this wait
        self.wait_spared = 0.0       # seconds of this wait that the default limit leaves out
        self.waits = None            # (what, holder) as Warden last told it
        self.has_block = False       # a job run with `--width N` that Warden gave its block
        self.taken = None            # a resource another job held, at the last look (alone)
        self.waited = False          # the job was ended at its wait limit
        # Warden's silence (design-server 8.1): a ping every PING_EVERY seconds from the main
        # loop, and the time since Warden last sent anything at all.
        self.heard = self.pinged = self.tick = None
        self.pings = 0
        self.silent = False          # Warden has been said to be silent, and has not answered
        # The cycle check (design-server 5): Warden is told when nothing of the job runs and
        # nothing of it can start but by the grant of a unit on offer, and when that is over.
        self.stuck_since = None
        self.stuck_said = False

    # ------------------------------------------------------------------ selection

    def _picked(self, key):
        if self.only and not any(matches(key, p) for p in self.only):
            return False
        return not any(matches(key, p) for p in self.exclude)

    def _unmatched(self):
        """The patterns of the selection that fit no unit: (of `only`, of `exclude`). A pattern
        that may fit a unit of a process that has not listed is not among them: what that
        process lacks is said elsewhere."""
        keys = [p.name for p in self.procs if p.plain] + list(self.units)
        dark = [p.space + "/" for p in self.procs if not p.plain and not p.listed]

        def none(pats):
            return [pat for pat in pats if not any(matches(k, pat) for k in keys)
                    and not any(may_begin(d, pat) for d in dark)]
        return none(self.only), none(self.exclude)

    def _select_processes(self):
        """With --only, a process runs if it may hold a selected unit, or one such follows it."""
        if not self.only:
            # --exclude alone: a plain process is its one unit, so it is left out here. Nothing
            # is brought back for what follows it; an unselected process counts as over.
            for p in self.procs:
                if p.plain:
                    p.selected = self._picked(p.name)
            return
        for p in self.procs:
            if p.plain:
                p.selected = self._picked(p.name)
            else:
                # Its units are not known yet: it runs if a pattern may fit one of them. `*`
                # goes across the `/`, so `*x` may fit `t/x`.
                p.selected = any(may_begin(p.space + "/", pat) for pat in self.only)
        changed = True
        while changed:
            changed = False
            for p in self.procs:
                after = p.spec["after"]
                if not p.selected or after == "all":
                    continue
                for ref, must_pass in after:
                    if not must_pass:
                        continue
                    head = ref.split("/", 1)[0]
                    for d in ([self.by_name[ref]] if ref in self.by_name
                              else self.spaces.get(head, [])):
                        if d.plain and any(matches(d.name, x) for x in self.exclude):
                            continue                # --exclude wins over being brought
                        if not d.selected:
                            d.selected = changed = True
                            d.brought = True

    # ------------------------------------------------------------------ resources

    def _requests(self, items):
        out = []
        for it in items or []:
            if isinstance(it, str):
                out.append((it, "place"))
            elif isinstance(it, dict) and "name" in it:
                out.append((it["name"], "shared" if it.get("mode") == "shared" else "place"))
        # System load is held together by all who ask for it, however they ask.
        return [(n, "shared" if n == LOAD else m) for n, m in out]

    def _scope(self, name):
        if name == LOAD:
            return "machine"         # Warden's own, declared by no job file
        return self.job["resources"].get(name, {}).get("scope", "job")

    def _can_take(self, reqs, closed=()):
        for name, mode in reqs:
            h = self.holders.setdefault(name, {"places": 0, "shared": 0})
            count = self.job["resources"].get(name, {}).get("count", 1)
            if mode == "shared":
                if h["places"] or name in closed:
                    return False
            elif h["shared"] or h["places"] >= count:
                return False
        return True

    def _take(self, reqs):
        """Take every resource of `reqs`, or none. False if another job holds one."""
        got = []
        for name, mode in reqs:
            if self._scope(name) != "job" and name != LOAD:     # (alone, system load is nothing)
                lock = self.locks.setdefault(name, Lock("res:%s:%s" % (
                    self.job["project"] if self._scope(name) == "project" else "", name)))
                if not lock.take():
                    for n in got:
                        self.locks[n].give()
                    self.taken = name
                    return False
                got.append(name)
        for name, mode in reqs:
            self.holders[name]["shared" if mode == "shared" else "places"] += 1
        return True

    def _give(self, reqs):
        if self.link:
            return                   # Warden's to give: it does so when the grant ends
        for name, mode in reqs:
            self.holders[name]["shared" if mode == "shared" else "places"] -= 1
            if name in self.locks:
                self.locks[name].give()

    def _take_job_needs(self):
        """The header's `needs`: held for the whole run. Returns a refusal, or None."""
        for it in self.job["needs"]:
            if isinstance(it, dict) and "tree" in it:
                path = os.path.realpath(os.path.join(self.job["root"], it["tree"]))
                label, shown = "tree:" + os.path.normcase(path), path
                shared = it.get("mode") == "shared"
            else:
                name = it if isinstance(it, str) else it.get("name")
                if self._scope(name) == "job":
                    continue        # the job's own resource, held by the job: its units pass
                if name == LOAD:
                    self.say("%s is Warden's to give: a run with no Warden makes no load, and "
                             "has the width it was given" % LOAD)
                    continue
                label = "res:%s:%s" % (self.job["project"] if self._scope(name) == "project"
                                       else "", name)
                shown = name
                shared = isinstance(it, dict) and it.get("mode") == "shared"
            if shared:
                # A run alone holds a resource as a mutex of Windows, which has no shared mode.
                self.say("%s is asked for shared; a run with no Warden holds it exclusively"
                         % shown)
            lock = Lock(label)
            wait = not (isinstance(it, dict) and it.get("wait") is False)
            told = False
            while not lock.take():
                if not wait:
                    return "%s is held by another job" % shown
                if not told:
                    self.say("waiting: %s is held by another job" % shown)
                    told = True
                over = self._wait_over("%s, held by another job" % shown)
                if over:
                    return over
                time.sleep(0.5)
            self.job_locks.append(lock)
        return None

    # ------------------------------------------------------------------ starting things

    def _env(self, proc, temp, n=None, js=None):
        env = dict(os.environ)
        spec = proc.spec
        if isinstance(js, Jobserver):
            # The job file may set its own NINJA_STATUS and lose the progress; MAKEFLAGS is ours.
            env["NINJA_STATUS"] = NINJA_STATUS
            env.pop("CMAKE_BUILD_PARALLEL_LEVEL", None)    # cmake --build would make it a -j
        for src in (spec["job_env"], self._own_env(spec, n)):
            env = launch.with_env(env, src)     # `Path` is `PATH` (spec/job-file.md section 7)
        # TMPDIR too: Python prefers it to TEMP, and some shells set it.
        for k in ("TEMP", "TMP", "TMPDIR"):
            env[k] = temp
        env["DROVER_SPEC"] = SPEC
        # An mspdbsrv.exe of the job's own (topics/mspdbsrv.md): MSVC's `cl /FS` shares one
        # server for each endpoint, and a shared one would end with the first job that started
        # it. The value is the job's folder by its name: a path, with its backslashes, fails.
        # What the job file says of the variable stands, a null too.
        if os.name == "nt" and spec["host"] != "wsl" and not any(
                k.upper() == MSPDBSRV for src in (spec["job_env"], spec["raw_env"]) for k in src):
            env[MSPDBSRV] = os.path.basename(self.jobdir)
        env.update(self._width_env(spec, n))
        if isinstance(js, Jobserver):
            env["MAKEFLAGS"] = "--jobserver-auth=" + js.name
        return env

    @staticmethod
    def _own_env(spec, n):
        """The process's own `env`, with {n} as the width it was given."""
        if n is None:
            return spec["env"]
        vals = dict(spec["values"], n=str(n))
        return {k: (None if v is None else jobfile.expand(v, vals, lambda t: None))
                for k, v in spec["raw_env"].items()}

    @staticmethod
    def _width_env(spec, n):
        """DROVER_WIDTH for a plain process: its width, or 1 with none. A ninja build's width
        changes as it runs, so it gets none."""
        if not spec["plain"] or spec["tool"]:
            return {}
        return {"DROVER_WIDTH": str(n if n is not None else 1)}

    def _command(self, proc, env, n=None):
        spec = proc.spec
        run = spec["run"]
        if n is not None:
            vals = dict(spec["values"], n=str(n))
            run = [jobfile.expand(a, vals, lambda t: None) for a in spec["raw_run"]]
        cmd = list(spec["wrapper"]) + list(run)
        if spec["host"] != "wsl":
            return cmd, spec["cwd"], env
        # Inside WSL the environment is handed over on the command line, by `env`.
        pairs = {}
        for src in (spec["job_env"], self._own_env(spec, n)):
            pairs.update({k: v for k, v in src.items() if v is not None})
        pairs["DROVER_SPEC"] = SPEC
        pairs.update(self._width_env(spec, n))
        temp = "%s/%s" % (self.wsl_root, os.path.basename(env["TEMP"]))
        for k in ("TEMP", "TMP", "TMPDIR"):
            pairs[k] = temp
        self.wsl_used = True
        head = self._wsl() + ["--cd", spec["cwd_host"], "--exec", "sh", "-c", WSL_SHELL, temp]
        return head + ["%s=%s" % kv for kv in pairs.items()] + cmd, None, dict(os.environ)

    def _wsl(self):
        wsl = self.job["wsl"]
        head = ["wsl.exe"]
        if wsl.get("distro"):
            head += ["-d", wsl["distro"]]
        if wsl.get("user"):
            head += ["-u", wsl["user"]]
        return head

    def _wsl_do(self, args, wait):
        """Run a short command inside WSL, for a temporary directory there."""
        try:
            p = subprocess.Popen(self._wsl() + ["--exec"] + args, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return p.wait(wait) == 0 if wait else True
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _spawn(self, proc, temp, stdin, n=None, js=None):
        """Start a copy. Returns it and the meter of its CPU time, which is None inside WSL and
        wherever a job object cannot be had."""
        env = self._env(proc, temp, n, js)
        cmd, cwd, env = self._command(proc, env, n)
        # A plain process is its unit. One that speaks Droverish starts as any other, and is
        # raised while a unit of priority `timing` runs in it (`_raise`).
        timing = proc.plain and proc.unit.timing and proc.spec["host"] != "wsl"
        # Normal is said as well: left out, a process has the priority of a Drover that itself
        # runs below normal.
        flags = NEW_GROUP | (ABOVE_NORMAL if timing else
                             NORMAL if proc.spec["sensitive"] else BELOW_NORMAL)
        meter = cpu.Meter.new() if proc.spec["host"] != "wsl" else None
        if meter:
            flags |= cpu.SUSPENDED
        try:
            popen = subprocess.Popen(launch.args(cmd, cwd, env), cwd=cwd, env=env, stdin=stdin,
                                     stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, creationflags=flags)
        except OSError:
            if meter:
                meter.close()
            raise
        if meter:
            # In its own job before it runs: what it starts is counted from the first.
            if not meter.add(popen):
                meter.close()
                meter = None
            elif timing:
                meter.priority(ABOVE_NORMAL)     # what it starts has it too
            cpu.resume(popen)
        return popen, meter

    def _pump(self, copy):
        def read(stream, kind):
            # The thread that reads a pipe closes it: a close from another thread would wait
            # for a read that a process left behind keeps open.
            try:
                while True:
                    if kind == "out":
                        # Since when this thread waits on the pipe: a wait that lasts past the
                        # process's exit is something it started holding the pipe, and not a
                        # loop that is behind (`_overdue`).
                        copy.reading = time.perf_counter()
                    raw = stream.readline()
                    if kind == "out":
                        copy.reading = None
                    if not raw:
                        break
                    # A process that prints faster than the loop reads waits here, with its
                    # pipe full, and not the loop's memory.
                    while self.q.qsize() > QUEUED:
                        time.sleep(0.01)
                    self.q.put((kind, copy, raw))
            finally:
                try:
                    stream.close()
                except OSError:
                    pass
                if kind == "out":
                    self.q.put(("eof", copy, None))
        def wait():
            # Its end, from its handle: something it started may keep its output open.
            self.q.put(("exit", copy, copy.popen.wait()))
        for stream, kind in ((copy.popen.stdout, "out"), (copy.popen.stderr, "err")):
            threading.Thread(target=read, args=(stream, kind), daemon=True).start()
        threading.Thread(target=wait, daemon=True).start()

    def _open_log(self, copy):
        name = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in copy.proc.name)
        suffix = "" if copy.proc.plain else ".%d" % copy.index
        copy.log = open(os.path.join(self.logdir, name + suffix + ".log"), "w", encoding="utf-8",
                        errors="backslashreplace", newline="\n")

    def _start_copy(self, proc, n=None, js=None):
        copy = Copy(proc, len(proc.copies) + 1)
        copy.temp = tempfile.mkdtemp(prefix="p-", dir=self.jobdir)
        self._open_log(copy)
        try:
            copy.popen, copy.meter = self._spawn(
                proc, copy.temp, subprocess.DEVNULL if proc.plain and not proc.spec["follows"]
                else subprocess.PIPE, n, js)
        except OSError as e:
            copy.log.close()
            return None, "cannot start %s: %s" % (proc.spec["run"][0], e.strerror or e)
        copy.t0 = time.perf_counter()
        proc.copies.append(copy)
        self._pump(copy)
        return copy, None

    # ------------------------------------------------------------------ order

    def _refs(self, ref):
        """What a process-level `after` entry stands for: (ready, units), ready False if a
        process it names has not listed yet."""
        if ref in self.by_name:
            procs = [self.by_name[ref]]
            pick = None
        else:
            space, pick = ref.split("/", 1)
            procs = self.spaces.get(space, [])
            pick = "%s/%s" % (space, pick)
        units = []
        for d in procs:
            if d.state == "blocked":
                continue
            if d.plain:
                units.append(d.unit)
            elif not d.listed:
                return False, []
            else:
                units += [u for u in self.units.values() if u.owner in procs
                          and (pick is None or u.key == pick)]
        return True, units

    def _after_state(self, proc):
        """'go', 'wait', or a string saying why the process will never start."""
        after = proc.spec["after"]
        if after == "all":
            others = [p for p in self.procs if p.spec["after"] != "all"]
            return "go" if all(p.state in ("done", "blocked") for p in others) else "wait"
        for ref, must_pass in after:
            named = [self.by_name[ref]] if ref in self.by_name else \
                self.spaces.get(ref.split("/", 1)[0], [])
            # A process left out by --exclude counts as passed for what follows it, as an
            # unselected unit does inside a process (owner, 2026-12-03).
            if must_pass and any(d.state == "blocked" and d.selected for d in named):
                return "it follows %s, which was not run" % ref
            ready, units = self._refs(ref)
            if ready and not units and "/" in ref and ref not in self.by_name \
                    and any(d.state != "blocked" for d in named):
                # A unit that was renamed: with nothing to wait for, the order would be lost
                # without a word, and the job green.
                return "it follows `%s`, which no process listed" % ref
            if not ready or not all(u.final for u in units):
                return "wait"
            if any(d.state not in ("done", "blocked") for d in named if "/" not in ref):
                return "wait"
            if must_pass:
                bad = [u.key for u in units if not u.good]
                if bad:
                    return "it follows %s, which did not pass" % bad[0]
        return "go"

    def _unit_after(self, u):
        """The same for a unit, within its namespace."""
        after = u.attrs.get("after", [])
        if not after:
            return "go"
        # A process of the namespace that has not said `listed` may list more yet: its units
        # come in lines of many (review of 0.17.2, RU7), and one that has not started lists
        # none so far.
        listing = any(d.state == "pending" or (d.state == "running" and not d.listed)
                      for d in self.spaces.get(u.owner.space, []) if not d.plain)
        if after == "all":
            if listing:
                return "wait"
            # The list of the namespace only for "all": made for every unit in every pass, it
            # took 24.5 s of a run of 900 units (RU12).
            mine = [v.attrs for v in self.units.values() if v.owner.space == u.owner.space]
        else:
            mine = None
        for name in _follows(u.attrs, mine):
            other = self.units.get("%s/%s" % (u.owner.space, name))
            if other is None:
                if listing:
                    return "wait"
                return "it follows `%s`, which no process of its namespace listed" % name
            if not other.final:
                return "wait"
            ended_ok = after == "all" or any(isinstance(a, dict) and a.get("name") == name
                                             and a.get("ended") for a in after)
            if not ended_ok and not other.good:
                return "it follows %s, which did not pass" % other.key
        return "go"

    # ------------------------------------------------------------------ the loop

    def _finish(self, u, result, msg=None, at=None, why=None):
        """A unit's attempt is over. It is run again if it may be; otherwise it is final."""
        if u.state == "fly":
            u.wall = time.perf_counter() - u.t0
            u.total_wall += u.wall
            used = u.try_cpu = self._cpu_used(u)
            if used is not None:
                u.total_cpu = (u.total_cpu or 0.0) + used
                u.cpu = round(u.total_cpu, 3)
                limit = u.number("cpu")
                if limit is not None and used > limit and u.limit is None and self._cpu_kept(u):
                    # It ended over its limit between two readings. The result is the same as
                    # if it had been caught: it depends on the time used, not on when Drover
                    # looked (the owner, 2026-12-04).
                    u.limit = "cpu"
                    result, at = "error", None
                    msg = "it used %.3f s of CPU time, over its CPU limit of %g s" % (used, limit)
            u.meter = None
            self.used -= u.w
            if u.js is not None and not u.js.closed:
                self._build_over(u.js)
                self.used -= u.js.close()
                self.builds.remove(u.js)
            self._trace("- %s  %s" % (u.key, result))
            self._give(u.reqs)
            self._grant_over(u, "done", result)
            if u.copy is not None:
                u.copy.flying.pop(u.key, None)
                self._raise(u.copy)
            if u.temp:
                try:
                    u.left = sorted(os.listdir(u.temp))
                except OSError:
                    u.left = []
                remove_tree(u.temp)
                self._wsl_gone(u)
                if u.left:
                    self.warnings.append("%s left %d item(s) in its temporary directory: %s"
                                         % (u.key, len(u.left), ", ".join(u.left[:5])))
            u.copy = u.temp = None
        u.result, u.msg, u.at, u.why = result, msg, at, why
        retry = u.attrs.get("retry")
        times = retry.get("times", 0) if isinstance(retry, dict) else (retry or 0)
        if result in ("fail", "error") and u.limit is None and u.tries <= times \
                and isinstance(times, int):
            u.state = "wait"
            u.flaky = True
            if self.verbose:
                self.say("retry %s  (%s: %s)" % (u.key, result, msg or ""))
            return
        u.state = "done"
        if result in ("fail", "error"):
            where = "  at %s" % at if at else ""
            self.say("%-5s %s  (%.1f s)%s" % (result, u.key, u.total_wall, where))
            for text in str(msg or "").splitlines()[:8]:
                self.say("      %s" % text)
            tail = [t for t in u.out.splitlines() if t.strip()][-6:]
            for text in tail:
                self.say("      | %s" % text)
        elif self.verbose and result:
            self.say("%-5s %s  (%.1f s)" % (result, u.key, u.total_wall))

    # ------------------------------------------------------------------ CPU time

    def _cpu_used(self, u):
        """CPU seconds of a running unit's present try, or None if they are not known."""
        if u.meter is not None:
            now = u.meter.seconds()
            return None if now is None else max(0.0, now - u.base)
        return u.said

    def _cpu_kept(self, u):
        """Is a `cpu` limit of `u` enforced? Says once, for its process, why not."""
        p = u.owner
        wsl = p.spec["host"] == "wsl"
        if not wsl and (u.meter is not None or p.reports):
            return True
        if not p.cpu_noted:
            p.cpu_noted = True
            if wsl:
                why = "CPU time is not measured inside WSL"
            elif sys.platform != "win32":
                why = "CPU time is measured on Windows only"
            elif p.slotted:
                why = ("it runs several units at once and does not report their CPU time as "
                       "they run; a process that speaks version 0.4 does")
            else:
                why = "its CPU time could not be measured"
            self.warnings.append("process %s: `cpu` limits of its units are not enforced: %s"
                                 % (p.name, why))
        return False

    def _cpu_total(self):
        """CPU seconds of every copy the job has started, on Windows; None if none was measured."""
        total = None
        for p in self.procs:
            for c in p.copies:
                now = c.meter.seconds() if c.meter is not None else None
                if now is not None:
                    total = (total or 0.0) + now
        return total

    def _requeue(self, u):
        """Its copy was ended for another unit's sake: run it again, and do not count this try."""
        u.meter = None
        self.used -= u.w
        self._give(u.reqs)
        self._grant_over(u, "void")
        if u.temp:
            remove_tree(u.temp)
            self._wsl_gone(u)
        u.copy = u.temp = None
        u.tries -= 1
        u.state = "wait"

    def _wsl_gone(self, u):
        """Remove a unit's directory on the Linux side, without waiting for it."""
        if u.temp_wsl:
            self._wsl_do(["rm", "-rf", u.temp_wsl], None)
            u.temp_wsl = None

    def _copy_died(self, copy, culprit=None):
        """End a copy now. `culprit` reached a limit; the others in flight are run again."""
        code = copy.popen.poll()
        if code is None:
            # Its whole tree, by its job object: `taskkill /T` cannot reach a child whose parent
            # has gone (review of 0.17.2, FA-3). A copy that left by itself keeps what it
            # left behind, as an `mspdbsrv` is meant to stay.
            _end(copy)
        copy.gone = True
        flying = list(copy.flying.values())
        copy.flying.clear()
        for u in flying:
            u.copy = None
            if u is culprit:
                continue
            u.deaths += 1
            # A copy that exits with code 0 left by itself, which it may after a `done`; a unit
            # named to it as it left never ran, and is run again. Twice is no accident.
            alone = len(flying) == 1 and code != 0
            if culprit is None and (alone or u.deaths >= 2):
                self._finish(u, "error", "its process exited (code %s) while it ran%s"
                             % (code, "" if alone else ", for the second time"))
            else:
                self._requeue(u)
        if not copy.listed and not copy.proc.plain:
            self.errors.append("process %s exited (code %s) before `listed`" % (copy.proc.name, code))
            copy.proc.state, copy.proc.why = "blocked", "it exited before `listed`"

    def _log(self, copy, text, unit=None):
        if copy.log:
            copy.log.write(text + "\n")
        if unit is not None:
            unit.out += text + "\n"
            if len(unit.out) > 2 * OUT_KEPT:     # its end only: the whole is in the log
                unit.out = unit.out[-OUT_KEPT:]

    def _on_line(self, copy, raw, kind):
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        owner = next(iter(copy.flying.values())) if len(copy.flying) == 1 else None
        if copy.proc.plain:
            owner = copy.proc.unit
            if isinstance(owner.js, Jobserver) and kind == "out" \
                    and self._on_ninja(copy, owner, line):
                return
        if kind == "err" or not line.startswith(PREFIX):
            if kind == "out" and line == "":
                copy.blank = True
                return
            if copy.blank:
                self._log(copy, "", owner)
                copy.blank = False
            self._log(copy, line, owner)
            return
        copy.blank = False
        try:
            msg = json.loads(line[len(PREFIX):])
        except ValueError:
            msg = None
        if not isinstance(msg, dict):
            self.errors.append("process %s: a protocol line is not a JSON object: %s"
                               % (copy.proc.name, line[:120]))
            return
        if copy.proc.plain and isinstance(owner.js, Follower) and "held" in msg:
            self._on_held(copy, owner, msg)
            return
        if "units" in msg and not copy.listed:
            if isinstance(msg.get("slots"), int) and msg["slots"] >= 1:
                copy.slots = msg["slots"]
            for entry in msg["units"] if isinstance(msg["units"], list) else []:
                if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                    self.errors.append("process %s: a list entry needs a `name`" % copy.proc.name)
                    continue
                key = "%s/%s" % (copy.proc.space, entry["name"])
                if key in copy.can:
                    self.errors.append("process %s listed `%s` twice" % (copy.proc.name, entry["name"]))
                    continue
                copy.can.add(key)
                if key not in self.units:
                    attrs = dict(copy.proc.spec["defaults"])
                    attrs.update(entry)
                    # Read as the text says, or not run: a limit in the wrong type would be no
                    # limit, and `"needs": "afd"` three resources (the review of 0.17.2, SP-3).
                    wrong = ([] if entry["name"] and not any(ord(ch) < 32 or ord(ch) == 127
                                                             for ch in entry["name"])
                             else ["a name is text without control characters"]) + unit_problems(attrs)
                    # A name the job file does not declare: under Warden it is refused, and alone
                    # it was a lock of the job's own that excluded nobody, without a word.
                    wrong += ["resource `%s` is not declared in the job file" % n
                              for n, _ in ([] if wrong else self._requests(attrs.get("needs")))
                              if n != LOAD and n not in self.job["resources"]]
                    u = self.units[key] = Unit(key, entry["name"], attrs if not wrong else
                                               {"name": entry["name"]}, copy.proc)
                    u.reqs = self._requests(u.attrs.get("needs"))
                    u.selected = self._picked(key) or getattr(copy.proc, "brought", False)
                    if wrong:
                        self.errors += ["process %s: unit %s: %s" % (copy.proc.name, entry["name"], t)
                                        for t in wrong]
                        u.state, u.why = "done", "its attributes are wrong: " + wrong[0]
                    elif not u.selected:
                        u.state, u.why = "done", "not selected"
                    elif attrs.get("skip"):
                        u.state, u.result, u.msg = "done", "skip", str(attrs["skip"])
        elif msg.get("listed") is True:
            problem = refusal(msg.get("v"), "process %s" % copy.proc.name)
            if problem:
                self.errors.append(problem)
                copy.proc.state, copy.proc.why = "blocked", "its version is not spoken here"
                for key in copy.can:
                    u = self.units[key]
                    if u.state == "wait":
                        u.state, u.why = "done", copy.proc.why
                _end(copy)
                return
            copy.listed = copy.proc.listed = True
            copy.v = msg.get("v")
            if copy.slots > 1:
                copy.proc.slotted = True
                copy.proc.reports = _version(copy.v) >= (0, 4)
        elif "log" in msg:
            u = copy.flying.get("%s/%s" % (copy.proc.space, msg["log"]))
            if u is not None and isinstance(msg.get("text"), str):
                for text in msg["text"].splitlines():
                    self._log(copy, "[%s] %s" % (u.name, text), u)
        elif "progress" in msg:
            u = copy.flying.get("%s/%s" % (copy.proc.space, msg["progress"]))
            if u is not None:
                if "n" in msg or "of" in msg:
                    u.progress = (msg.get("n"), msg.get("of"))
                if _seconds(msg.get("cpu")):
                    u.said = msg["cpu"]
        elif "done" in msg:
            u = copy.flying.get("%s/%s" % (copy.proc.space, msg["done"]))
            if u is None:
                if copy.gone:
                    # Drover ended this copy, for a unit's limit, and its units in flight are
                    # run again: a `done` one of them wrote before the end, read after it, is
                    # no fault of the process, and that try does not count.
                    return
                self.errors.append("process %s: `done` for %r, which is not running there"
                                   % (copy.proc.name, msg["done"]))
                return
            result = msg.get("result")
            if result not in RESULTS:
                self.errors.append("%s: `result` is %r" % (u.key, result))
                result = "error"
            if isinstance(msg.get("out"), str):
                for text in msg["out"].splitlines():
                    self._log(copy, "[%s] %s" % (u.name, text), u)
            u.cases = msg["cases"] if isinstance(msg.get("cases"), list) else []
            if _seconds(msg.get("cpu")):
                u.said = msg["cpu"]
            self._log(copy, "@ %s %s" % (result, u.name))
            self._finish(u, result, msg.get("msg"), msg.get("at"))

    def _on_ninja(self, copy, u, line):
        """A line of a ninja build's standard output. True if it was a status line, which is the
        unit's progress and is kept out of the log."""
        js = u.js
        m = NINJA_LINE.match(line)
        if not m:
            if line.startswith(NINJA_SERVED):
                js.served = True
            elif line.startswith("ninja: no work to do"):
                js.idle = True
            return False
        js.lines += 1
        js.edges, js.total, running = int(m.group(1)), int(m.group(2)), int(m.group(3))
        js.widest = max(js.widest, running)
        u.progress = (js.edges, js.total)
        if u.state != "fly":
            return True
        js.running, js.t_line, js.probed, js.lying = running, time.perf_counter(), False, 0
        js.t_look = None
        self._trace("  %s  %d of %d edges, %d were running" % (u.key, js.edges, js.total, running))
        if not js.served and running < 2:
            # One edge at a time is within the build's one lane, whether ninja has found the
            # jobserver or not. A ninja that first brings its own manifest up to date (CMake's
            # "Re-checking globbed directories", "Re-running CMake") does that pass one edge at
            # a time and says it found the jobserver only after it (C27).
            pass
        elif not js.served:
            # A ninja that runs edges side by side and has not said it found the jobserver is
            # older than 1.13 or was given -j, and runs as wide as it likes while it counts as
            # one lane here.
            problem = ("%s: the build does not take its width from Drover: ninja ran %d edges at "
                       "once and had printed no `%s`. It is older than 1.13, or it was given -j. "
                       "The build was ended" % (u.key, running, NINJA_SERVED))
            self.errors.append(problem)
            u.limit = "jobserver"
            self._finish(u, "error", "ninja does not take its width from Drover")
            _end(copy)
        elif self.link:
            self._build_line(js, running)
        return True

    # A plain process whose width follows the lanes (job-file.md section 6c).

    def _tell(self, copy, n):
        """Write a `width` line. False if the process has closed its standard input."""
        try:
            copy.popen.stdin.write((PREFIX + json.dumps({"width": n}) + "\n").encode("utf-8"))
            copy.popen.stdin.flush()
        except (OSError, ValueError):
            return False
        self._log(copy, "@ width %d" % n)
        self._trace("  %s is told a width of %d" % (copy.proc.unit.key, n))
        return True

    def _on_held(self, copy, u, msg):
        """A `held` line: what the process holds, and the width it last read."""
        f = u.js
        if u.state != "fly" or f.closed:
            return
        freed, breach, first = f.heard(msg.get("held"), msg.get("width"))
        if breach:
            self.errors.append("%s: the process does not keep to the width Drover tells it: %s. "
                               "The process was ended" % (u.key, breach))
            u.limit = "width"
            self._finish(u, "error", "it does not keep to the width Drover tells it")
            _end(copy)
            return
        self._trace("  %s holds %d of %d" % (u.key, f.held, msg.get("width")))
        if freed:
            if f.even:
                self.t_even = time.perf_counter()    # a lane is on its way to a hungry build
            if self.link:
                self._back(f, freed, newest=True)
            else:
                self.used -= freed
                self._trace("  %d lane(s) back from %s" % (freed, u.key))
        if not self.link:
            return
        if first:
            self._offer_tokens(f, min(f.room(), self.width - f.least))
        elif f.unused():
            # A lane lies unused: the process can use no more. But one that went without until
            # this line may only dip (`_dips`): its offers stand until `_own_units_first` has
            # seen the dip last.
            if f.hungry is None:
                self._withdraw_tokens(f)
        elif self._yields(f):
            pass                     # another build of the job is to have the next lane
        elif not (f.pending or f.want or f.owed or self.short):
            # Every lane it has is in use: have as many again on offer.
            self._offer_tokens(f, min(max(1, f.out), f.room(), self.width - f.least - f.out)
                               - len(f.offered))

    def _ended(self, copy, kind, code=None):
        """The end of a copy's standard output (`eof`) or of its process (`exit`, with its code).
        The copy is over when both have come, or when `_overdue` says so."""
        now = time.perf_counter()
        if kind == "exit":
            copy.code, copy.exited_at = code, now
        else:
            # It can say nothing more: no unit is given to it, as before.
            copy.eof, copy.eof_at, copy.gone = True, now, True
        if copy.eof and copy.exited_at is not None:
            self._on_eof(copy)

    def _overdue(self):
        """A copy whose process has exited while what it started keeps its output open, or a
        Droverish copy whose output has ended while its process runs on (review of 0.17.2, RU6).
        A copy's end is known from its process handle, and whatever holds its pipe after that
        is ended: a wait on the pipe alone would last as long as a grandchild. A plain process
        that closed its output and works on is left to its limits."""
        now = time.perf_counter()
        for p in self.procs:
            for c in p.copies:
                if c.over:
                    continue
                reading = c.reading
                if c.exited_at is not None and not c.eof and reading is not None \
                        and now - max(c.exited_at, reading) > HELD_OPEN:
                    self.warnings.append(
                        "process %s exited (code %s), and something it started kept its standard "
                        "output open for %g s: that was ended" % (p.name, c.code, HELD_OPEN))
                    _end(c)
                    c.gone = True
                    self._on_eof(c)
                elif c.eof and c.exited_at is None and not p.plain and not c.pressed \
                        and now - c.eof_at > EXIT_WALL:
                    self.warnings.append("process %s closed its standard output and did not "
                                         "exit within %g s; it was ended" % (p.name, EXIT_WALL))
                    _end(c)
                    c.pressed = True         # its exit, which follows, ends it here

    def _overdue_deadline(self):
        soonest = None
        for p in self.procs:
            for c in p.copies:
                if c.over:
                    continue
                reading = c.reading
                if c.exited_at is not None and not c.eof and reading is not None:
                    t = max(c.exited_at, reading) + HELD_OPEN
                elif c.eof and c.exited_at is None and not p.plain and not c.pressed:
                    t = c.eof_at + EXIT_WALL
                else:
                    continue
                soonest = t if soonest is None else min(soonest, t)
        return soonest

    def _on_eof(self, copy):
        """A copy is over: its process has exited, and its output has ended or is given up."""
        if copy.over:
            return
        copy.over = copy.gone = True
        code = copy.code
        _shut(copy)
        if copy.proc.plain:
            u = copy.proc.unit
            if u.state == "fly":
                js = u.js if isinstance(u.js, Jobserver) else None
                if isinstance(u.js, Follower) and not u.js.spoke:
                    self.warnings.append(
                        "%s: the process said no `held`, so its width stayed at %d: it does "
                        "not follow the lanes, though its job file says `follows`"
                        % (u.key, u.js.least))
                if js is not None and code == 0 and not (js.lines or js.served or js.idle):
                    self.warnings.append(
                        "%s: the build printed no status line of Drover's and no `%s`, so it "
                        "cannot be told whether it kept to its lanes" % (u.key, NINJA_SERVED))
                elif js is not None and code == 0 and js.lines and not js.served:
                    self.warnings.append(
                        "%s: the build never printed `%s` and ran one edge at a time: it kept "
                        "to its one lane and took no more from Drover. It is older than 1.13, "
                        "or it was given -j1" % (u.key, NINJA_SERVED))
                self._finish(u, "pass" if code == 0 else "fail",
                             None if code == 0 else "exit code %s" % code)
            # A unit that is to be tried again has its process started again.
            copy.proc.state = "pending" if u.state == "wait" else "done"
        elif copy.flying or not copy.listed:
            self._copy_died(copy)
        elif code not in (0, None) and not copy.ended:
            # With no unit in flight there is none to blame, and droverish.md section 4 asks for
            # exit code 0: a leak checker's code at shutdown, or a crash between units, would be
            # lost in a PASS (the review of 0.17.2, RU8; the owner, 2026-12-12: an error).
            self.errors.append("process %s exited with code %s with no unit in flight; a Droverish "
                               "process exits with code 0" % (copy.proc.name, code))
        if copy.log:
            copy.log.close()
            copy.log = None
        remove_tree(copy.temp)

    def _start_processes(self):
        for p in self.procs:
            if p.state != "pending":
                continue
            state = "go" if p.selected else "it was not selected"
            if state == "go":
                state = self._after_state(p)
            if state == "wait":
                continue
            if state != "go":
                p.state, p.why = "blocked", state
                if p.plain:
                    p.unit.state, p.unit.why = "done", state
                    p.unit.selected = p.selected
                continue
            if p.plain:
                continue             # started by _dispatch, when lanes and resources allow
            copy, problem = self._start_copy(p)
            if problem:
                self.errors.append(problem)
                p.state, p.why = "blocked", problem
            else:
                p.state = "running"

    def _lanes(self, n):
        """True if `n` lanes are free. Tokens that no build has taken are taken back for them."""
        free = self.width - self.used
        if free < n and self.used:
            for js in self.builds:
                got = js.take(n - free)
                if got:
                    self.used -= got
                    free += got
                    self._trace("  %d token(s) the build was not using, taken back" % got)
                if free >= n:
                    break
        return free >= n or not self.used

    def _would_start(self, u, fits, planned):
        """Lanes aside, could `u` start beside the units already counted in `planned`?"""
        room = None
        if fits is not None:
            room = [c for c in fits if len(c.flying) + planned.get(id(c), 0) < c.slots]
            if not room:
                return False
        places = [name for name, mode in u.reqs if mode == "place"]
        for name in places:
            count = self.job["resources"].get(name, {}).get("count", 1)
            if self.holders[name]["places"] + planned.get(name, 0) >= count:
                return False
        for key in places + ([id(room[0])] if room else []):
            planned[key] = planned.get(key, 0) + 1
        return True

    def _share(self, short):
        """Lanes and the ninja builds. `short` is the lanes that units wait for and nothing else:
        the builds are asked for as many tokens. With no unit waiting, every free lane is offered
        to a build as a token."""
        if not self.builds:
            return
        free = self.width - self.used
        if short:
            self._even(False)
            lack = max(1, short - free)
            for js in self.builds:
                n = min(js.out, lack)
                js.reclaim(n)
                lack -= n
            return
        self._even(True)
        for js in self.builds:
            js.reclaim(js.even)
        free = self.width - self.used
        if free > 0:
            given = 0
            for _ in range(free):
                takers = [b for b in self.builds if b.room() > 0 and id(b) not in self.capped]
                # With several builds, a lane goes first to one that has not shown it can use
                # no more; with one build, or when all have, it goes as it always did.
                keen = [b for b in takers if not self._idle_lanes(b)]
                if len(self.builds) > 1 and keen:
                    takers = keen
                if not takers:
                    break
                js = min(takers, key=self._lanes_of)
                js.put(1)
                if isinstance(js, Jobserver):
                    js.tokens.append([None, js.lines if js.t_born is not None else -1])
                given += 1
            if given:
                self.used += given
                self._trace("  %d token(s) offered to the build" % given)

    # An even share between a job's builds (topics/following-width.md section 13; the owner,
    # 2026-12-06: "Drover only", "Whole lanes", "As an equal"). A build is a ninja build or a
    # process that follows. Left to themselves the first comer has every lane: whoever can
    # take first is given all that is free, and a token comes back only for a unit that waits.

    @staticmethod
    def _lanes_of(js):
        """A build's whole lanes: its unit's and its tokens."""
        return js.base + js.out

    def _idle_lanes(self, js):
        """Lanes the build has and has shown it does not use. One that goes without and only
        dips (`_dips`) has shown no such thing."""
        if isinstance(js, Follower):
            return 0 if js.hungry is not None else js.unused()
        return max(self._passed_over(js), js.lying)

    def _hungry(self, js):
        """The build uses every lane it has and could be given another."""
        if js.closed or js.owed:
            return False
        if isinstance(js, Follower):
            return (js.spoke and not js.pending and not js.deaf and not js.want
                    and js.held >= js.told and js.room() > 0)
        if not js.served or js.lines <= 0:
            return False
        now = time.perf_counter()
        if js.t_line is not None and now - js.t_line > QUIET:
            # Its last status line is old, and counted the edge that ended as running: by it
            # a build whose short edges are over still uses a token that lies there. The
            # semaphore says what it holds now (section 19).
            return self._lies(js, now) == 0
        # Ninja: by its last status line, which counts the edge that ended as running, every
        # token out was held. One put since that line is out and not yet counted there.
        return js.running - 1 >= js.out

    def _lies(self, js, now):
        """How many of a ninja build's tokens lie in its semaphore, by a look not older than
        `DIP`. A look takes them all and puts them back."""
        if js.t_look is None or now - js.t_look >= DIP:
            got = js.take(js.out)
            js.put(got)
            js.t_look, js.lies = now, got
        return js.lies

    def _dips(self, js, now):
        """The build went without and for a moment holds less than it was told, as a pool does
        between one worker's end and the next one's start (section 16). For `DIP` seconds it
        still goes without: its half second does not begin anew, what was asked of a larger
        build for it stands, and its offers stand."""
        if not isinstance(js, Follower) or js.hungry is None or js.closed or js.owed \
                or not js.spoke or js.pending or js.deaf or js.want or js.room() <= 0:
            return False
        if js.dip is None:
            js.dip = now
        return now - js.dip < DIP

    def _yields(self, js):
        """The build is to make no offer and be given no lane: one of its job with fewer lanes
        goes without. Not only one two lanes below, which `capped` is for: when the
        difference has come to one, the larger would otherwise offer for the lane it has just
        given, and under Warden be granted it before the smaller (section 15)."""
        return id(js) in self.capped or any(
            b is not js and not b.closed and b.hungry is not None
            and self._lanes_of(b) < self._lanes_of(js) for b in self.builds)

    def _home(self, js, n):
        """`n` tokens of a ninja build are in the runner's hands again."""
        if n <= 0:
            return
        if self.link:
            self._back(js, n)
        else:
            del js.tokens[:n]
            self.used -= n
            self._trace("  %d token(s) back from the build" % n)

    def _even(self, on):
        """Set what each build is asked for on behalf of another build of the job (`even`), and
        which builds are offered nothing meanwhile (`capped`). With `on` false, units of the
        job wait for lanes: they come first, and nothing is asked for a build."""
        now = time.perf_counter()
        live = [b for b in self.builds if not b.closed]
        self.capped = set()
        for b in self.builds:
            b.even = 0
            if on and len(live) > 1 and self._hungry(b):
                b.hungry = b.hungry or now
                if isinstance(b, Follower):
                    b.dip = None
            elif on and len(live) > 1 and self._dips(b, now):
                pass
            else:
                b.hungry = None
                if isinstance(b, Follower):
                    b.dip = None
        # No lane is free for it: it has gone without for QUIET, and so long since a token
        # last came back for a build, which may be on its way to this one.
        starving = [b for b in live if b.hungry is not None
                    and now - max(b.hungry, self.t_even) >= QUIET]
        if not starving:
            return
        h = min(starving, key=self._lanes_of)
        others = [b for b in live if b is not h]
        # The larger does not take the lane back: it is offered none.
        for b in others:
            if self._lanes_of(b) - self._lanes_of(h) >= EVEN_GAP:
                self.capped.add(id(b))
                if self.link:
                    self._withdraw_tokens(b)
        # What is not used goes first, but for one lane, which is left so that the build can
        # show that it has work for it again.
        lent = 0
        for b in others:
            if isinstance(b, Jobserver):
                self._look(b, now)
            n = self._idle_lanes(b) - 1
            if n <= 0:
                continue
            if isinstance(b, Follower):
                b.even = n
                lent += n
            else:
                got = b.take(n)
                self._home(b, got)
                b.lying, b.lies = max(0, b.lying - got), max(0, b.lies - got)
                lent += got
                if got:
                    self.t_even = now
        if lent:
            return
        # Then the largest gives one, if it is two lanes or more above.
        big = max(others, key=self._lanes_of)
        if id(big) in self.capped and big.out > 0:
            big.even = 1

    def _dispatch(self):
        if self.link:
            return self._dispatch_warden()
        self.taken = None
        # A unit that waits for a place in a resource stops new shared grants of it, so that a
        # stream of shared holders cannot keep it out for ever.
        closed = set()
        waiting = [u for u in self._candidates()]
        for u in waiting:
            closed.update(name for name, mode in u.reqs if mode == "place"
                          and self.holders.get(name, {}).get("shared"))
        short = 0                    # lanes wanted by units that wait for nothing but lanes
        planned = {}                 # the places those units would take, in copies and resources
        for u in waiting:
            p = u.owner
            if self._timing_bars(u):
                continue
            if p.plain:
                width = p.spec["width"]
                ninja = p.spec["tool"] == "ninja"
                if ninja:
                    u.w = 1          # the slot ninja always has; the rest are tokens
                least = width[0] + u.backstop if width else u.w
                if not self._can_take(u.reqs, closed):
                    continue
                if not self._lanes(least):
                    if self._would_start(u, None, planned):
                        short += least
                    continue
                if not self._take(u.reqs):
                    continue
                if width and p.spec["follows"]:
                    u.w = width[0]   # the lanes it always has; the rest are tokens
                elif width:
                    u.w = u.backstop + max(width[0], min(width[1], self.width - self.used
                                                         - u.backstop))
                    if u.timing:
                        u.w = u.backstop + max(width[0], min(u.w - u.backstop, TIMING))
                self._start_plain(u)
                continue
            fits = self._fits(u)
            if not fits:
                if u.w <= self.width - self.used or not self.used:
                    self._maybe_more_copies(u)
                continue
            if not self._can_take(u.reqs, closed):
                continue
            if not self._lanes(u.w):
                if self._would_start(u, fits, planned):
                    short += u.w
                continue
            if not self._take(u.reqs):
                continue
            self._start_on(u, min(fits, key=lambda c: len(c.flying)))
        self._share(short)
        self._bear()

    def _bear(self):
        """A run alone: make the process of each ninja build that this pass started, now that
        `_share` has put its first tokens. Ninja looks at the semaphore as it starts and then
        not until an edge ends, so a token put after its start lies unseen for an edge's
        length (topics/ninja-build-flake.md)."""
        unborn, self.unborn = self.unborn, []
        for u in unborn:
            js = u.js
            copy, problem = self._start_copy(u.owner, None, js)
            if problem:
                self.builds.remove(js)
                u.js = None
                self.used -= u.w + js.out
                self._not_started(u, js, problem)
                continue
            u.t0, u.meter = time.perf_counter(), copy.meter
            js.t_born = u.t0
            if u.number("cpu") is not None:
                self._cpu_kept(u)

    def _not_started(self, u, js, problem):
        """A plain process could not be started: its unit is an error, and what it had is free."""
        if js is not None:
            js.close()
        self._give(u.reqs)
        self._grant_over(u, "void")
        u.state, u.result, u.msg = "done", "error", problem
        self.say("error %s\n      %s" % (u.key, problem))
        u.owner.state = "done"
        return False

    def _fits(self, u):
        """The copies that could take this unit now."""
        return [c for c in self._copies(u.owner.space) if u.key in c.can and c.listed
                and not c.gone and not c.closed and len(c.flying) < c.slots
                and not any(v.attrs.get("exclusive") for v in c.flying.values())
                and not (u.attrs.get("exclusive") and c.flying)]

    def _start_plain(self, u, tokens=()):
        """Start a plain process, which is its one unit. Its lanes and resources are settled.
        `tokens` are those Warden granted a ninja build with its unit's `go`: they are in the
        semaphore before ninja starts, since ninja looks there as it starts and then not until
        an edge ends."""
        p = u.owner
        width = p.spec["width"]
        js = problem = None
        first, u.first = u.first, []
        if p.spec["tool"] == "ninja":
            try:
                js = Jobserver(self.q.put)
                js.put(len(tokens))
            except OSError as e:
                problem = str(e)
        elif p.spec["follows"]:
            js = Follower(width[0], width[1])
        # Alone, a ninja build's process is made at the end of this pass, after its tokens
        # are put (`_bear`). Under Warden they came with its `go` and are in already.
        later = isinstance(js, Jobserver) and not self.link
        copy = None
        if not problem and not later:
            # The process is told its own lanes, and not those it claims to leave idle.
            copy, problem = self._start_copy(p, u.w - u.backstop if width else None, js)
        if problem:
            return self._not_started(u, js, problem)
        p.state = "running"
        u.state, u.tries, u.t0, u.copy = "fly", u.tries + 1, time.perf_counter(), None
        u.meter, u.base, u.said, u.limit = copy.meter if copy else None, 0.0, None, None
        if copy and u.number("cpu") is not None:
            self._cpu_kept(u)
        self.used += u.w
        if js is not None:
            u.js = js
            js.key = u.key
            self.builds.append(js)
        self._trace("+ %s" % u.key)
        if later:
            self.unborn.append(u)
        if isinstance(js, Follower):
            js.send = lambda n: self._tell(copy, n)     # its tokens wait for its first `held`
        elif js is not None and self.link:
            js.t_born = u.t0
            for k in first:
                if k in tokens:
                    js.tokens.append([k, -1])
                    self.used += 1
                else:                # it stands on offer, and is granted when a lane is free
                    self.offers[k] = js
                    js.offered.add(k)
            if tokens:
                self._trace("  %d token(s) granted with the build" % len(tokens))
        return True

    def _raise(self, copy):
        """Give a copy's whole tree the priority of the unit that runs in it."""
        timing = any(v.timing for v in copy.flying.values())
        if timing == copy.raised or copy.gone or copy.meter is None:
            return
        copy.raised = timing
        if timing:
            copy.meter.priority(ABOVE_NORMAL)
        else:
            copy.meter.priority(NORMAL if copy.proc.spec["sensitive"] else BELOW_NORMAL, False)

    def _timing_bars(self, u):
        """A run alone: whether `u`, of priority `timing`, has to wait for another such unit.
        The limit is Warden's, kept within the run."""
        if not u.timing:
            return False
        used = sum(v.w - v.backstop for v in self._all_units() if v.timing and v.state == "fly")
        width = u.owner.spec["width"] if u.owner.plain else None
        return bool(used) and used + (width[0] if width else u.w - u.backstop) > TIMING

    def _start_on(self, u, copy):
        """Name a unit to a copy of its process. Its lanes and resources are settled."""
        p = u.owner
        u.temp = tempfile.mkdtemp(prefix="u-", dir=self.jobdir)
        mine = [v.attrs for v in self.units.values() if v.owner.space == p.space]
        before = {}
        for name in _follows(u.attrs, mine):
            other = self.units.get("%s/%s" % (p.space, name))
            if other is not None and other.result:
                before[name] = other.result
        temp = u.temp.replace("\\", "/")
        if p.spec["host"] == "wsl":
            # On the Linux side, and made before the unit is named: one start of wsl.exe.
            temp = u.temp_wsl = "%s/%s" % (self.wsl_root, os.path.basename(u.temp))
            self.wsl_used = True
            if not self._wsl_do(["mkdir", "-p", temp], 30):
                self.warnings.append("%s: its temporary directory %s could not be made inside "
                                     "WSL" % (u.key, temp))
        run = {"run": u.name, "try": u.tries + 1, "temp": temp}
        if before:
            run["results"] = before
        u.state, u.tries, u.t0, u.copy, u.limit = "fly", u.tries + 1, time.perf_counter(), copy, None
        u.out = ""
        # One unit at a time: the unit's CPU time is what the copy's tree uses from here to its
        # `done`. Several at once: it is what the process reports.
        u.meter, u.base, u.said = None, 0.0, None
        base = copy.meter.seconds() if copy.meter is not None and copy.slots == 1 else None
        if base is not None:
            u.meter, u.base = copy.meter, base
        if u.number("cpu") is not None:
            self._cpu_kept(u)
        copy.flying[u.key] = u
        self._raise(copy)
        self.used += u.w
        self._trace("+ %s" % u.key)
        self._log(copy, "@ run %s" % u.name)
        try:
            copy.popen.stdin.write((PREFIX + json.dumps(run) + "\n").encode("utf-8"))
            copy.popen.stdin.flush()
        except OSError:
            # It closed its standard input: it is leaving. Let it, so its exit code is known.
            try:
                copy.popen.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            self._copy_died(copy)

    # ------------------------------------------------------------------ under Warden

    def _greet(self):
        """Say `hello` and wait for `welcome`. Returns a refusal, or None."""
        needs = []
        for it in self.job["needs"]:
            wait = not (isinstance(it, dict) and it.get("wait") is False)
            mode = "shared" if isinstance(it, dict) and it.get("mode") == "shared" else "exclusive"
            if isinstance(it, dict) and "tree" in it:
                path = os.path.realpath(os.path.join(self.job["root"], it["tree"]))
                needs.append({"tree": path, "wait": wait, "mode": mode})
            else:
                name = it if isinstance(it, str) else it.get("name")
                if self._scope(name) == "job":
                    continue        # the job's own resource, held by the job: its units pass
                needs.append({"name": name, "wait": wait,
                              "mode": "shared" if name == LOAD else mode})
                self.job_held.add(name)
        self.link.listen(lambda m: self.q.put(("warden", None, m)))
        self.heard = self.pinged = self.tick = time.perf_counter()
        self.link.send({
            "t": "hello", "v": PROTOCOL, "needs": needs, "temp": self.temp_name,
            "width": self.fixed, "services": self.job["services"],
            # The parameters and the selection are for Warden's record of how long a unit
            # takes: one name can do other work under another parameter
            # (topics/history-store.md section 4). A Warden from before it passes them over.
            "job": {"project": self.job["project"], "job": self.job["job"], "pid": os.getpid(),
                    "label": self.job["root"], "params": self.job["params"],
                    "only": list(self.only), "exclude": list(self.exclude)},
            # The processes this run selected, for Warden's picture of the queue
            # (topics/monitor-api.md section 6). A Warden from before it passes them over.
            "processes": [{"name": p.name, "plain": p.plain,
                           "after": p.spec["after"] if p.spec["after"] == "all"
                           else [ref for ref, _ in p.spec["after"]]}
                          for p in self.procs if p.selected],
            # System load is declared for the sake of a Warden from before it, to which it is
            # a resource like another; Warden's own passes the declaration over.
            "resources": [{"name": n, "count": r["count"], "scope": r["scope"]}
                          for n, r in self.job["resources"].items()]
            + [{"name": LOAD, "count": 1, "scope": "machine"}]})
        waits = "Warden's welcome"
        while True:
            try:
                kind, _, m = self.q.get(timeout=min(1.0, PING_EVERY))
            except queue.Empty:
                over = self._pulse() or self._wait_over(waits)
                if over:
                    return over
                continue
            if m is None:
                self.lost = True
                return "Warden was lost before the job began"
            self._heard()
            t = m.get("t")
            if t == "welcome":
                self._waits_now(None)
                self.job_id, self.width = m.get("id"), m.get("budget", self.width)
                # Services this job shares that were started from a declaration differing
                # from its own: [{"name", "differs": [fields], "env": what it started with}].
                # Kept and not used yet (owner, 2026-12-04).
                self.services_differ = m.get("services") or []
                # A Warden from before the release that counts a service's lanes ignores
                # them: the job runs, and the service's work is counted by no lane, as before.
                self.service_lanes = bool(m.get("service_lanes"))
                self.tells = bool(m.get("units"))
                if not self.service_lanes and any(s["lanes"] for s in self.job["services"]):
                    self.say("drover: this Warden is of a release before services held lanes: "
                             "the lanes of %s are not counted"
                             % ", ".join(s["name"] for s in self.job["services"] if s["lanes"]))
                if LOAD in self.job_held and not m.get("system_load"):
                    self.say("drover: this Warden is of a release before system load: %s is "
                             "held as a resource like another, the lanes are not raised and "
                             "no load is made" % LOAD)
                if not m.get("timing") and any(p.selected and p.spec["priority"] == "timing"
                                               for p in self.procs):
                    self.say("drover: this Warden is of a release before priorities: the lanes "
                             "that all jobs' work of priority `timing` may have are not limited")
                self.temp_warden = bool(m.get("temp")) and os.path.normcase(m["temp"]) == \
                    os.path.normcase(self.jobdir)
                if not m.get("first_tokens") and any(p.plain and p.selected and p.spec["tool"]
                                                     == "ninja" for p in self.procs):
                    # A build's first tokens are offered with its unit (since release 0.9.3),
                    # and a Warden from before would grant them before the build has its lane.
                    return ("Warden is of a release before 0.9.3 and cannot run this job's ninja "
                            "build: stop it with `warden --stop`, and the next run starts a "
                            "Warden of its own release")
                return None
            if t == "waiting":
                self._waits_now((m.get("for"), m.get("holder")))
            if t == "waiting" and m.get("why"):
                waits = "%s: %s" % (m.get("for"), m["why"])
                self.say("waiting for %s" % waits)
            elif t == "waiting":
                waits = "%s, held by %s" % (m.get("for"), m.get("holder") or "another job")
                self.say("waiting: %s is held by %s" % (m.get("for"), m.get("holder") or
                                                        "another job"))
            elif t == "no":
                if m.get("why") == "busy":
                    return "%s is held by %s" % (m.get("for"), m.get("holder") or "another job")
                return "Warden refused the job: %s" % m.get("why")

    def _grant_over(self, u, how, result=None):
        """Tell Warden that a grant has ended: the unit is done, or the grant was not used."""
        if not self.link or u.grant is None:
            return
        if how == "done":
            # Not sent yet: what this unit's end makes ready is offered first (`_say_done`).
            self.dones.append({"t": "done", "k": u.grant, "result": result,
                               "wall": round(u.wall or 0.0, 3)})
            if u.try_cpu is not None:            # measured on Windows only
                self.dones[-1]["cpu"] = round(u.try_cpu, 3)
            u.granted_done = True
        else:
            ran = round(time.perf_counter() - u.t0, 3) if u.state == "fly" and u.t0 else None
            self.link.send({"t": "void", "k": u.grant, "ran": ran})
        u.grant = None

    def _say_done(self):
        """Tell Warden of the units that have ended since the last pass. This comes after the
        pass's offers, so that Warden has the unit a `done` made ready on offer when it shares
        the lane that `done` frees. Said at once, the lane went to another job that had units
        on offer, though it was above its share, and a job whose units follow one another
        waited at each step for a unit of the other to end (found 2026-12-08)."""
        for m in self.dones:
            self.link.send(m)
        self.dones = []

    def _dispatch_warden(self):
        """Offer Warden what could start this instant, and take back what no longer could.
        Then say which units are done."""
        try:
            self._say_units()
            self._offer_warden()
        finally:
            self._say_done()

    def _say_units(self):
        """Tell Warden what the job has to run, for its picture of the queue: a process's
        units once, when it has listed, as listed; and what Warden cannot see, the units that
        will never be offered and the processes that will never list. Drover reckons nothing
        here, and Warden works out the rest (topics/monitor-api.md section 6)."""
        if not self.tells:
            return
        gone = []
        for p in self.procs:
            if p.told or not p.selected:
                continue
            if p.plain or p.listed:
                p.told = True
                mine = [u for u in ([p.unit] if p.plain else self.units.values())
                        if u.owner is p and u.selected and not u.final]
                items = []
                for u in mine:
                    u.told = True
                    item = {"unit": u.key, "w": u.w}
                    if u.number("expect") is not None:
                        item["expect"] = u.number("expect")
                    needs = [[n, m] for n, m in u.reqs if n not in self.job_held]
                    if needs:
                        item["needs"] = needs
                    if u.attrs.get("after"):
                        item["after"] = u.attrs["after"]
                    items.append(item)
                for i in range(0, max(1, len(items)), UNITS_AT_ONCE):
                    part = {"t": "units", "process": p.name, "units": items[i:i + UNITS_AT_ONCE]}
                    if i + UNITS_AT_ONCE < len(items):
                        part["more"] = True
                    self.link.send(part)
            elif p.state in ("blocked", "done"):
                p.told = True
                gone.append(p)
        for p in gone:
            self.link.send({"t": "drop", "processes": [p.name], "why": p.why or "it did not list"})
        dropped = {}
        for u in self._all_units():
            if u.told and u.final and not u.dropped and not u.granted_done:
                u.dropped = True
                dropped.setdefault(u.why or u.result or "not run", []).append(u.key)
        for why, keys in dropped.items():
            self.link.send({"t": "drop", "units": keys, "why": why})

    def _offer_warden(self):
        # A copy's free places are counted twice over: once for the units that wait for a
        # resource Warden grants, once for the others. A unit that waits for a resource may
        # wait long with lanes free, and the place it is offered with would stand empty
        # before the units listed after it. Two units that get their `go` for one place: the
        # second finds no copy, its grant is given back, and a further copy is started for it
        # if the job file allows one.
        want, room, held = [], {}, {}
        for u in self._candidates():
            if u.owner.plain:
                want.append(u)
                continue
            fits = self._fits(u)
            if not fits:
                self._maybe_more_copies(u)
                continue
            alone = bool(u.attrs.get("exclusive"))
            count = held if u.timing or any(n not in self.job_held for n, m in u.reqs) else room
            for c in fits:
                left = count.get(id(c), c.slots - len(c.flying))
                if left > 0 and not (alone and left < c.slots):
                    count[id(c)] = 0 if alone else left - 1
                    want.append(u)
                    break
        wanted = {id(u) for u in want}
        gone = [k for k, u in self.offers.items() if isinstance(u, Unit) and id(u) not in wanted]
        for k in gone:
            u = self.offers.pop(k)
            u.k, u.first = None, []          # Warden drops a build's tokens with its unit
        if gone:
            self.link.send({"t": "withdraw", "k": gone})
        # A window of offers: twice the budget of units that wait for lanes alone.
        # One of priority `timing` waits for more than lanes: there is a limit to such units.
        out = sum(1 for u in self.offers.values()
                  if isinstance(u, Unit) and not u.reqs and not u.timing)
        new = []
        for u in want:
            if u.k is not None or (not u.reqs and not u.timing and out >= 2 * self.width):
                continue
            if u.owner.plain and u.owner.spec["tool"] == "ninja":
                u.w = 1              # the slot ninja always has; the rest are tokens
            self.next_k += 1
            u.k = self.next_k
            u.granted_done = False       # what its last grant ended in no longer says how it ends
            self.offers[u.k] = u
            item = {"k": u.k, "unit": u.key}
            width = u.owner.spec["width"] if u.owner.plain else None
            if width and u.owner.spec["follows"]:
                item["w"] = u.w = width[0]   # the lanes it always has; the rest are tokens
            elif width:
                item["width"] = [n + u.backstop for n in width]
            else:
                item["w"] = u.w
            if u.backstop:
                # Warden grants the lanes like any others; this is for who shows them
                # (spec/monitor.md section 4a). An older Warden passes it over.
                item["backstop"] = u.backstop
            needs = [[n, m] for n, m in u.reqs if n not in self.job_held]
            if needs:
                item["needs"] = needs
            if u.number("expect") is not None:
                item["expect"] = u.number("expect")
            if u.attrs.get("sensitive") is True or u.owner.spec["sensitive"] or u.timing:
                item["sensitive"] = True
            if u.timing:
                item["priority"] = "timing"
            if u.owner.spec["uses"] and self.service_lanes:
                # The services whose own work this unit causes: Warden counts their lanes
                # while it runs (job-file.md section 6b). An older Warden is not told.
                item["uses"] = list(u.owner.spec["uses"])
            new.append(item)
            out += not u.reqs and not u.timing
            if u.owner.plain and u.owner.spec["tool"] == "ninja":
                # The build's first tokens, offered with its unit: Warden grants what it can of
                # them in the pass that grants the unit, and names them in the unit's `go`.
                u.first = list(range(self.next_k + 1, self.next_k + self.width))
                self.next_k += len(u.first)
                new += [{"k": k, "token": u.key, "with": u.k} for k in u.first]
        if new:
            self.link.send({"t": "offer", "units": new})
        self._own_units_first()

    # A ninja build under Warden (design-server 4.5). Warden grants each token and says how many
    # the build may keep; what ninja does with them is read from its status lines.

    def _offer_tokens(self, js, n):
        new = []
        for _ in range(max(0, n)):
            self.next_k += 1
            self.offers[self.next_k] = js
            js.offered.add(self.next_k)
            new.append({"k": self.next_k, "token": js.key})
        if new:
            self.link.send({"t": "offer", "units": new})

    def _withdraw_tokens(self, js):
        if js.offered:
            for k in js.offered:
                self.offers.pop(k, None)
            self.link.send({"t": "withdraw", "k": sorted(js.offered)})
            js.offered.clear()

    def _back(self, js, n, newest=False):
        """`n` tokens are back in the runner's hands: tell Warden, which frees their lanes."""
        for _ in range(min(n, len(js.tokens))):
            k, _ = js.tokens.pop(-1 if newest else 0)
            self.link.send({"t": "done", "k": k})
        if n:
            self.used -= n
            js.owed = max(0, js.owed - n)
            self._trace("  %d token(s) back from the build" % n)
        return n

    def _passed_over(self, js):
        """The tokens ninja surely left lying when it last started what it could. It looks at the
        semaphore after each status line, and a line counts the edge that ended as running: so
        between the last two lines it held one token for each running edge but its own, and what
        was out by the line before those and not held lay there."""
        old = sum(1 for _, at in js.tokens if max(at, 0) <= js.lines - 2)
        return max(0, old - max(0, js.running - 1))

    def _look(self, js, now):
        """A build of the job goes without, and this ninja build has printed no status line
        for `QUIET`: it is in long edges, and ninja has long since looked at the semaphore.
        What lies there now, but for the tokens put in since its last look, it has passed
        over (`lying`). Counting them means taking them all and putting them back. Before
        its first line ninja's last look was at its start, and only the tokens put before
        the process was made were there then."""
        since = js.t_line if js.t_line is not None else js.t_born
        if js.closed or since is None or now - since <= QUIET:
            return
        young = sum(1 for _, at in js.tokens if at >= js.lines)
        js.lying = max(0, self._lies(js, now) - young)
        if js.lying and self.link:
            self._withdraw_tokens(js)       # one granted now would lie there too

    def _build_line(self, js, running):
        """A status line: an edge ended, and ninja is about to start what it can."""
        js.running, js.t_line, js.probed = running, time.perf_counter(), False
        passed = self._passed_over(js)
        if passed:
            # A token lies unused: the build can use no more. One granted now would lie unseen
            # until the next edge ends.
            self._withdraw_tokens(js)
            if js.sparing:
                self._back(js, js.take(passed))
        elif self._yields(js):
            pass                     # another build of the job is to have the next lane
        elif not self.short and not js.owed \
                and all(max(at, 0) <= js.lines - 2 for _, at in js.tokens):
            # Every token out is in use: have as many again on offer, and one.
            self._offer_tokens(js, min(max(1, running), self.width - 1 - js.out)
                               - len(js.offered))

    def _settle(self, js):
        """Keep the build to its level, and to what this job's own units wait for."""
        over = max(js.out - js.level if js.level is not None else 0, js.owed, js.even)
        if isinstance(js, Follower):
            # What it was told and does not hold comes back when Warden says lanes are wanted;
            # but not what it lets go for a moment only, as a pool does at each worker's end.
            js.reclaim(max(over, js.lasting(time.perf_counter()) if js.sparing else 0, 0))
            return
        if over > 0:
            got = js.take(over)
            if got and js.even:      # a lane is on its way to a hungry build
                self.t_even = time.perf_counter()
            over -= self._back(js, got, newest=True)
        # A build that has printed nothing for a while is in long edges, and ninja has long since
        # looked at the semaphore: what lies there now, but for the tokens put in since the last
        # line, it has passed over. Counting them means taking them all and putting those back.
        if js.sparing and not js.probed and js.t_line is not None \
                and time.perf_counter() - js.t_line > QUIET:
            js.probed = True
            young = sum(1 for _, at in js.tokens if at >= js.lines)
            got = js.take(js.out)
            keep = min(got, young)
            js.put(keep)
            if got > keep:
                over -= self._back(js, got - keep)
                self._withdraw_tokens(js)
        js.reclaim(max(0, over))

    def _own_units_first(self):
        """Units first inside the job, as in a run alone: while units of this job wait for lanes
        alone, its builds are offered no token and are asked for theirs. Whether the lanes then
        go to this job is Warden's to say."""
        if not self.builds:
            self.short = 0
            return
        self.short = sum(u.w for u in self.offers.values() if isinstance(u, Unit)
                         and not u.timing and all(n in self.job_held for n, _ in u.reqs))
        # One of priority `timing` may wait for what no build can give: the limit on such lanes,
        # or system load. Warden says when it waits for lanes alone (since release 0.17.3).
        self.short += min(self.lacks, sum(u.w for u in self.offers.values()
                                          if isinstance(u, Unit) and u.timing))
        now = time.perf_counter()
        if not self.short:
            for js in self.builds:
                js.owed = 0
        elif now - self.t_owed > QUIET:
            self.t_owed, lack = now, self.short
            for js in self.builds:
                self._withdraw_tokens(js)
                js.owed = min(js.out, lack)
                lack -= js.owed
        self._even(not self.short)
        for js in self.builds:
            self._settle(js)
            # A process that follows makes its offers when it speaks. One that could use more
            # and has none standing would be granted nothing: its offers were withdrawn while
            # it was the larger or while units of the job waited, or dropped by Warden. It
            # speaks again only when what it holds changes, and one that holds all of a width
            # of one, with work waiting, says nothing more (found by vitest-project, 2026-12-06: a
            # lone process narrowed to one lane stayed there to its end).
            if isinstance(js, Follower) and (js.hungry is not None or self._hungry(js)) \
                    and not js.offered and not self._yields(js) and not self.short:
                self._offer_tokens(js, 1)
            elif isinstance(js, Follower) and js.hungry is None and js.offered and js.unused():
                self._withdraw_tokens(js)    # a dip that lasted: the lane does lie unused

    def _build_over(self, js):
        """The build has ended: every token is the runner's again, and no offer stands."""
        if self.link:
            self._withdraw_tokens(js)
            for k, _ in js.tokens:
                self.link.send({"t": "done", "k": k})
            js.tokens = []

    def _on_level(self, m):
        """Warden's word on a build's tokens: the most it may have out, and whether lanes are
        wanted, in which case each token ninja passes over is given back."""
        js = next((b for b in self.builds if b.key == m.get("token")), None)
        if js is None:
            return
        spare = bool(m.get("spare"))
        if spare and not js.sparing:
            for k in js.offered:             # Warden has dropped the offers it had not granted
                self.offers.pop(k, None)
            js.offered.clear()
            js.probed = False
        js.sparing, js.level = spare, m.get("most")
        self._trace("  %s may have %s token(s) out%s" % (js.key, js.level,
                                                       "; lanes are wanted" if spare else ""))
        if spare and isinstance(js, Jobserver):
            self._back(js, js.take(self._passed_over(js)))
        self._settle(js)

    def _on_warden(self, m):
        t, k = m.get("t"), m.get("k")
        if t == "level":
            return self._on_level(m)
        if t == "block":
            self.say("drover: has its %s lanes" % m.get("lanes"))
            self.has_block = True
            return
        if t == "waiting":
            # What the job waits for with nothing running, and who holds it (since 0.7.0).
            self._waits_now((m.get("for"), m.get("holder")))
            return
        if t == "lacks":
            self.lacks = m.get("lanes") or 0
            return
        if t == "budget":
            # Warden's budget was changed while the job runs (since release 0.5.1). A job of
            # fixed width keeps its block.
            n = m.get("n")
            ok = isinstance(n, int) and not isinstance(n, bool) and n >= 1
            if ok and not self.fixed and n != self.width:
                self.say("drover: Warden's budget is now %d lanes, was %d" % (n, self.width))
                self.width = n
            return
        if t == "service":
            # A service the job holds has ended by itself. The job goes on: what needs the
            # service will say so by failing.
            text = "%s, while this job held it" % (m.get("why") or "service %s ended"
                                                   % m.get("name"))
            self.warnings.append(text)
            self.say("drover: " + text)
            return
        if t == "go" and isinstance(self.offers.get(k), BUILDS):
            js = self.offers.pop(k)
            js.offered.discard(k)
            if js.closed:
                self.link.send({"t": "void", "k": k})       # the build has ended
                return
            js.put(1)
            js.tokens.append([k, js.lines])
            self.used += 1
            self._trace("  1 token offered to the build")
            return
        if t == "no" and isinstance(self.offers.get(k), BUILDS):
            self.offers.pop(k).offered.discard(k)
            return
        if t == "go":
            u = self.offers.pop(k, None)
            if u is None or u.state != "wait":
                self.link.send({"t": "void", "k": k})     # it crossed a withdraw
                return
            u.k, u.grant = None, k
            if u.owner.plain:
                if u.owner.spec["width"] and not u.owner.spec["follows"]:
                    u.w = m.get("w") or u.w
                self._start_plain(u, m.get("tokens") or ())
                return
            fits = self._fits(u)
            if fits:
                self._start_on(u, min(fits, key=lambda c: len(c.flying)))
            else:
                self._grant_over(u, "void")              # its copy filled or went meanwhile
        elif t == "no" and k in self.offers:
            u = self.offers.pop(k)
            u.k = None
            u.state, u.why = "done", "Warden refused it: %s" % m.get("why")
            if m.get("why") == "cycle":
                # The job closed a cycle of jobs that each hold what another waits for.
                u.why = ("Warden refused it: it would wait for ever, in a cycle of jobs that "
                         "each hold what another waits for (%s)" % "; ".join(m.get("cycle") or []))
                self.say("drover: %s is not run: %s" % (u.key, u.why))
            if u.owner.plain:
                u.owner.state, u.owner.why = "blocked", u.why

    def _stuck(self):
        """Say `stuck` to Warden when nothing of the job runs and nothing of it can start but
        by the grant of a unit on offer, and `unstuck` when that is over. Whether those units
        wait for a resource, and who holds it, is Warden's to know: it looks for a cycle of
        such jobs, and refuses the units of the job that closed one."""
        if not self.link or self.job_id is None:
            return
        idle = self.used == 0 and not self.builds \
            and any(isinstance(u, Unit) for u in self.offers.values()) \
            and not any(not c.gone and not c.listed for p in self.procs for c in p.copies)
        now = time.perf_counter()
        if not idle:
            self.stuck_since = None
            if self.stuck_said:
                self.stuck_said = False
                self.link.send({"t": "unstuck"})
        elif self.stuck_since is None:
            self.stuck_since = now
        elif not self.stuck_said and now - self.stuck_since >= STUCK_AFTER:
            self.stuck_said = True
            self.link.send({"t": "stuck"})

    def _trace(self, text):
        """A line in lanes.log: the time, the lanes in use after the event, the event."""
        if self.lanes_log:
            self.lanes_log.write("%8.2f  %2d/%d  %s\n" % (time.perf_counter() - self.t_start,
                                                         self.used, self.width, text))

    def _candidates(self):
        """Units that could start now but for lanes, resources and a free place in a copy."""
        out = []
        for p in self.procs:
            if p.plain and p.state == "pending" and p.selected and self._after_state(p) == "go" \
                    and p.unit.state == "wait":
                out.append(p.unit)
        for u in self.units.values():
            if u.state != "wait" or u.owner.plain:
                continue
            state = self._unit_after(u)
            if state == "wait":
                continue
            if state != "go":
                u.state, u.why = "done", state
                continue
            out.append(u)
        return out

    def _copies(self, space):
        return [c for p in self.spaces.get(space, []) for c in p.copies]

    def _maybe_more_copies(self, u):
        """No copy has room for this unit: start another, if the job file allows one."""
        for p in self.spaces.get(u.owner.space, []):
            live = [c for c in p.copies if not c.gone and not c.closed]
            if p.state != "running" or any(not c.listed for c in live):
                continue
            if len(live) < p.spec["copies"] and (not live or u.key in live[0].can):
                copy, problem = self._start_copy(p)
                if problem:
                    self.errors.append(problem)
                return

    def _close_finished(self):
        """A process whose units are all final gets its standard input closed, and then exits."""
        now = time.perf_counter()
        for p in self.procs:
            if p.plain or p.state != "running":
                continue
            live = [c for c in p.copies if not c.gone]
            mine = [u for u in self.units.values() if u.owner.space == p.space]
            others_listing = any(not q.listed for q in self.spaces[p.space] if q.state == "running")
            if p.listed and not others_listing and all(u.final for u in mine):
                for c in live:
                    if not c.closed:
                        c.closed, c.closed_at = True, now
                        try:
                            c.popen.stdin.close()
                        except OSError:
                            pass
                    elif now - c.closed_at > EXIT_WALL:
                        self.warnings.append("process %s did not exit within %g s of its standard "
                                             "input closing, and was ended" % (p.name, EXIT_WALL))
                        _end(c)
                        c.closed_at = now
                if not live and all(c.over for c in p.copies):
                    p.state = "done"
            elif not live and p.listed and all(c.over for c in p.copies):
                # Not before a copy whose output has ended is over too: the units in flight
                # there are put back to wait only then (`_copy_died`, from `_on_eof`).
                # Every copy is gone and units remain: start a fresh one for them.
                if any(u.state == "wait" for u in mine):
                    self._start_copy(p)
                else:
                    p.state = "done"
            for c in live:
                if not c.listed and now - c.t0 > LIST_WALL:
                    self.errors.append("process %s printed no list within %g s" % (p.name, LIST_WALL))
                    self._copy_died(c)

    def _limits(self):
        now = time.perf_counter()
        job_wall = self.job["limits"].get("wall")
        busy = self.busy_total + (now - self.busy_since if self.busy_since is not None else 0)
        if job_wall and busy > job_wall:
            return "the job reached its wall limit of %g s" % job_wall
        flying = [u for u in self.units.values() if u.state == "fly"]
        flying += [p.unit for p in self.procs if p.plain and p.unit.state == "fly"]
        job_cpu = self.job["limits"].get("cpu")
        if job_cpu and (self._cpu_total() or 0) > job_cpu:
            return "the job reached its CPU limit of %g s" % job_cpu
        for u in flying:
            wall, limit = u.number("wall"), u.number("cpu")
            used = self._cpu_used(u) if limit is not None else None
            if wall is not None and now - u.t0 > wall:
                u.limit = "wall"
                msg = "it reached its wall limit of %g s and was ended" % wall
            elif used is not None and used > limit and self._cpu_kept(u):
                u.limit = "cpu"
                msg = "it reached its CPU limit of %g s and was ended" % limit
            else:
                continue
            copy = u.copy if u.copy is not None else u.owner.copies[-1]
            self._finish(u, "error", msg)
            if u.owner.plain:
                _end(copy)
            else:
                self._copy_died(copy, culprit=u)
        return None

    def _heard(self):
        """Warden has sent something: it is not silent."""
        now = time.perf_counter()
        if self.silent:
            self.silent = False
            self.say("drover: Warden answers again, after %.0f s" % (now - self.heard))
            self._trace("  Warden answers again")
        self.heard = now

    def _hold_wait(self, secs):
        """Leave `secs` out of the wait clock: they were not the job's waiting."""
        if self.wait_since is not None:
            self.wait_since += secs
        if self.wait_tick is not None:
            self.wait_tick += secs

    def _pulse(self):
        """Ping Warden when it is time, and measure its silence. Called from the main loop
        when everything Warden has sent was read, so that Drover's own delay is not taken for
        Warden's. Returns why the job is ended once the silence has lasted SILENT_END."""
        if not self.link:
            return None
        now = time.perf_counter()
        step, self.tick = now - self.tick, now
        if step > CLOCK_GAP:
            # Drover itself did not run (a debugger, sleep and resume): the count of Warden's
            # silence and of a start's time to list begin anew, and the wait clock leaves the
            # gap out.
            self.heard = now
            self._hold_wait(step)
            for p in self.procs:
                for c in p.copies:
                    if not c.gone and not c.listed and c.t0 is not None:
                        c.t0 += step
        elif self.silent:
            self._hold_wait(step)
        if now - self.pinged >= PING_EVERY:
            self.pinged, self.pings = now, self.pings + 1
            self.link.send({"t": "ping", "key": "p%d" % self.pings})
        quiet = now - self.heard
        if quiet > SILENT_END:
            self.lost = True
            return ("Warden answered nothing for %.0f s, with its pipe whole: past the %g s "
                    "that a silent Warden is waited for" % (quiet, SILENT_END))
        if quiet > SILENT_SAY and not self.silent:
            self.silent = True
            self._hold_wait(quiet)
            self.say("drover: Warden has answered nothing for %.0f s. What runs goes on, "
                     "nothing new starts, and the job is ended if Warden stays silent for "
                     "%g s" % (quiet, SILENT_END))
            self._trace("  Warden is silent")
        return None

    def _wait_limit(self):
        """Seconds the job may wait; infinite if its file says `"wait": null`."""
        limits = self.job["limits"]
        if "wait" in limits and limits["wait"] is None:
            return float("inf")
        return limits.get("wait") or WAIT_LIMIT

    def _wait_over(self, what):
        """Before the job has begun: a refusal if it has waited past its limit, or None."""
        counted, _ = self._wait_counted(time.perf_counter())
        if counted <= self._wait_limit():
            return None
        self.waited = True
        return ("the job waited %.0f s to begin%s, past its wait limit of %g s: it was waiting "
                "for %s" % (counted, self._wait_more(), self._wait_limit(), what))

    def _wait_counted(self, now):
        """Seconds of this wait that count toward the limit, and whether the wait of this moment
        is left out. The default limit leaves out the time the job waited for lanes alone, or for
        `timing` work or system load to let the other begin, as Warden told it (owner,
        2026-12-04 and 2026-12-11). A limit the job file names covers every wait.

        A job that has its block of lanes has every wait counted: it holds lanes another job
        may be waiting for, while it waits for that job, and the cycle check counts no lanes
        (owner, 2026-12-12: "Go for B"; the review of 0.17.2, DI-8b)."""
        spared = bool(self.link and self.waits and self.waits[0] in SPARED
                      and "wait" not in self.job["limits"] and not self.has_block)
        if spared and self.wait_tick is not None:
            self.wait_spared += max(0.0, now - self.wait_tick)
        self.wait_tick = now
        return max(0.0, now - self.wait_since - self.wait_spared), spared

    def _waits_now(self, waits):
        """What the job waits for has changed, by Warden's word: the time up to now is counted
        as a wait for what it was. Without that, the time between the last look at the clock and
        a `welcome`, up to a second, counted though it was left out (found 2026-12-11)."""
        if self.wait_since is not None:
            self._wait_counted(time.perf_counter())
        self.waits = waits

    def _wait_more(self):
        return "" if not self.wait_spared else (
            " (and %.0f s more for free lanes or system load, which the default limit leaves out)"
            % self.wait_spared)

    def _waits_for(self):
        if self.link:
            if self.waits and self.waits[0] == "lanes":
                return "free lanes"
            if self.waits and self.waits[0] == TIMING_LANES:
                return "a lane for work of priority `timing`, held by %s" % (self.waits[1]
                                                                             or "another job")
            if self.waits:
                return "%s, held by %s" % (self.waits[0], self.waits[1] or "another job")
            if self.offers:
                return "Warden's go"
        elif self.taken:
            return "%s, held by another job" % self.taken
        return "its own processes, with no unit ready to start"

    def _waiting(self):
        """The wait clock: runs while nothing of the job's runs. Says what the job waits for
        early in a wait; returns why the job is ended once the wait is past its limit."""
        now = time.perf_counter()
        if self.used > 0:
            self.wait_since = self.wait_said = self.waits = self.wait_tick = None
            self.wait_spared = 0.0
            return None
        if self.wait_since is None:
            self.wait_since = now
        waited, what = now - self.wait_since, self._waits_for()
        counted, spared = self._wait_counted(now)
        if counted > self._wait_limit():
            self.waited = True
            return ("the job waited %.0f s with nothing running%s, past its wait limit of %g s: "
                    "it was waiting for %s" % (counted, self._wait_more(), self._wait_limit(),
                                               what))
        if waited >= WAIT_SAY and self.wait_said != what:
            self.wait_said = what
            limit = self._wait_limit()
            self.say("drover: waiting for %s (%.0f s so far; %s)" % (
                what, waited, "the job has no wait limit" if limit == float("inf")
                else "the default wait limit leaves this wait out" if spared
                else "the wait limit is %g s" % limit))
        return None

    def _next_deadline(self):
        now = time.perf_counter()
        # Builds are looked at every QUIET: under Warden, and where two are to be kept even.
        soonest = now + (QUIET if self.builds and (self.link or len(self.builds) > 1) else 1.0)
        if self.link:
            soonest = min(soonest, self.pinged + PING_EVERY)
        for js in self.builds:
            # A lane that a process that follows does not hold is asked back when it has
            # lain for DIP.
            if isinstance(js, Follower) and js.sparing and js.slack is not None:
                soonest = min(soonest, js.slack + DIP)
        for u in list(self.units.values()) + [p.unit for p in self.procs if p.plain]:
            if u.state == "fly" and u.number("wall") is not None:
                soonest = min(soonest, u.t0 + u.number("wall"))
            if u.state == "fly" and u.number("cpu") is not None and u.meter is not None:
                # The soonest it can reach its CPU limit. Not "if it keeps to its lanes": a
                # unit of one lane whose tree ran on three processors was ended at three times
                # its limit (found by vitest-project, 2026-12-04).
                left = u.number("cpu") - (self._cpu_used(u) or 0.0)
                soonest = min(soonest, now + max(0.05, left / PROCESSORS))
        job_cpu = self.job["limits"].get("cpu")
        total = self._cpu_total() if job_cpu else None
        if total is not None:
            soonest = min(soonest, now + max(0.05, (job_cpu - total) / PROCESSORS))
        overdue = self._overdue_deadline()
        if overdue is not None:
            soonest = min(soonest, overdue)
        return max(0.01, soonest - now)

    def _active(self):
        return any(p.state in ("pending", "running") for p in self.procs)

    def run(self):
        for p in self.procs:
            if p.plain:
                attrs = dict(p.spec["defaults"])
                p.unit = Unit(p.name, p.name, attrs, p)
                p.unit.backstop = p.spec["backstop"]
                p.unit.w += p.unit.backstop
                p.unit.reqs = self._requests(attrs.get("needs")) + self._requests(p.spec["holds"])
            elif p.spec["holds"]:
                self.warnings.append("process %s: `holds` is not honoured by this runner yet"
                                     % p.name)
            if p.spec["tool"] and (sys.platform != "win32" or p.spec["host"] == "wsl"):
                return self._refuse("process %s: a ninja build is run by this runner on Windows "
                                    "only" % p.name)
            if p.spec["priority"] == "timing" and p.spec["host"] == "wsl":
                self.warnings.append("process %s: priority `timing` is not acted on inside WSL; "
                                     "its lanes are counted all the same" % p.name)
            if p.spec["on_timeout"]:
                self.warnings.append("process %s: `on_timeout` is not run by this runner yet"
                                     % p.name)
            for key in p.spec["unbuilt"]:
                self.warnings.append("process %s: `%s` is not acted on by this runner yet "
                                     "(spec/README.md, \"What works\")" % (p.name, key))
        if self.job["limits"].get("cpu"):
            if sys.platform != "win32":
                self.warnings.append("`limits.cpu` is not enforced: CPU time is measured on "
                                     "Windows only")
            elif any(p.spec["host"] == "wsl" for p in self.procs):
                self.warnings.append("`limits.cpu` does not count the job's WSL processes: CPU "
                                     "time is not measured inside WSL")
        self._select_processes()
        for p in self.procs:
            if p.plain:
                p.unit.selected = p.selected
        self.wait_since = time.perf_counter()
        refusal = self._greet() if self.link else self._take_job_needs()
        if not refusal and not self.link:
            # Alone, the lanes of the services that a selected process uses come off the run's
            # width, for the whole run (job-file.md section 6b).
            used = {n for p in self.procs if p.selected for n in p.spec["uses"]}
            lanes = sum(s["lanes"] for s in self.job["services"] if s["name"] in used)
            if lanes and self.width - lanes < 1:
                refusal = ("a width of %d leaves no lane for a unit beside the %d lane(s) of the "
                           "job's services (%s): give a larger --width"
                           % (self.width, lanes, ", ".join(sorted(used))))
            elif lanes:
                self.width -= lanes
                self.say("drover: %d lane(s) are the job's services' (%s); %d are left for its "
                         "units" % (lanes, ", ".join(sorted(used)), self.width))
        if not refusal and not self.link:
            # With no Warden the job's services are started here, inside this run's own job
            # object, and end with the run: alone, nobody else shares them.
            for decl in self.job["services"]:
                service = Local(decl, self.logdir)
                self.local_services.append(service)
                refusal = service.start()
                if refusal:
                    break
                self.say("drover: service %s is ready" % decl["name"])
        if refusal:
            for service in self.local_services:
                service.end(_kill)
            return self._refuse(refusal)
        if self.link:
            if self.fixed:
                self.say("drover: under Warden as %s, at a fixed width of %d: it starts when "
                         "that many lanes are free, and they are its own until it ends"
                         % (self.job_id, self.width))
            else:
                self.say("drover: under Warden as %s, sharing %d lanes"
                         % (self.job_id, self.width))
        os.makedirs(self.jobdir, exist_ok=True)
        os.makedirs(self.logdir, exist_ok=True)
        self.lanes_log = open(os.path.join(self.logdir, "lanes.log"), "w", encoding="utf-8",
                              newline="\n")
        code = None
        try:
            stopped = self._work()
            self.dog.watch("writing the job's result", END_STEP)
            code = self._report(stopped)
            self.dog.code, self.dog.result = code, os.path.join(self.logdir, "result.json")
        finally:
            # The folders go last, with the result written: one that cannot be removed in time
            # costs the job nothing but the folder left behind.
            if self.wsl_used:
                self.dog.watch("removing the job's folder inside WSL", END_STEP + 30)
                self._wsl_do(["rm", "-rf", self.wsl_root], 30)
            # Under Warden the job's folder is Warden's to remove, once this process has gone:
            # it may be large, and removing it is no part of the job. A lost Warden removes
            # nothing.
            if not self.temp_warden or self.lost:
                self.dog.watch("removing the job's folder %s" % self.jobdir, END_REMOVE)
                remove_tree(self.jobdir)
            self.dog.rest()
        return code

    def _work(self):
        """The job's loop, and the end of what it started. Returns why the job was stopped,
        or None."""
        stopped = None
        try:
            while self._active():
                self._start_processes()
                self._dispatch()
                self._stuck()
                self._close_finished()
                self._overdue()
                flying = self.used > 0
                now = time.perf_counter()
                if flying and self.busy_since is None:
                    self.busy_since = now
                elif not flying and self.busy_since is not None:
                    self.busy_total += now - self.busy_since
                    self.busy_since = None
                if not self._active():
                    break
                try:
                    kind, copy, raw = self.q.get(timeout=self._next_deadline())
                except queue.Empty:
                    kind = None
                # Not until the queue is empty: a unit that prints without end would keep the
                # loop from its limits, its pings and its starts (a unit with a wall limit of
                # 2 s that printed 50,000 lines ran for 39 s and passed).
                until = time.perf_counter() + DRAIN
                while kind:
                    if kind in ("eof", "exit"):
                        self._ended(copy, kind, raw)
                    elif kind == "warden":       # `raw` is a message of Warden's, or None
                        if raw is None:
                            self.lost = True
                        else:
                            self._heard()
                            self._on_warden(raw)
                    elif kind == "token":        # `copy` is a Jobserver: ninja gave one back
                        if not copy.closed:
                            copy.arrived()
                            if copy.even:    # a lane is on its way to a hungry build
                                self.t_even = time.perf_counter()
                            self._home(copy, 1)
                    else:
                        self._on_line(copy, raw, kind)
                    if time.perf_counter() > until:
                        break
                    try:
                        kind, copy, raw = self.q.get_nowait()
                    except queue.Empty:
                        kind = None
                stopped = "Warden was lost" if self.lost else (
                    self._pulse() or self._limits() or self._waiting())
                if stopped:
                    break
        except KeyboardInterrupt:
            stopped = "interrupted"
        finally:
            if self.link:
                if not self.lost:
                    self._say_units()    # what the job's end leaves not run
                self._say_done()
            # From here a watchdog ends the process if a step stands still (design-server 8.2).
            self.dog.code = NO_WARDEN if self.lost else WAITED if self.waited else 2
            # Every tree at once, before any `taskkill`; a copy Drover ended for a limit too,
            # which `gone` would pass by, with what it left (review of 0.17.2, FA-3). A copy that
            # is over left by itself, and keeps what it left.
            for p in self.procs:
                for c in p.copies:
                    if not c.over and c.meter is not None:
                        c.meter.end()
            for p in self.procs:
                for c in p.copies:
                    self.dog.watch("ending process %s" % p.name, END_STEP)
                    if not c.over:
                        _end(c)
                        try:                     # it is ended: take its exit code, so that
                            c.popen.wait(timeout=5)      # nothing is left to the collector
                        except subprocess.TimeoutExpired:
                            pass
                    _shut(c)
                    if c.log:
                        c.log.close()
            self.dog.watch("reading the job's CPU time", END_STEP)
            self.cpu_all = self._cpu_total()
            for p in self.procs:
                for c in p.copies:
                    if c.meter is not None:
                        c.meter.close()
                        c.meter = None
            self.dog.watch("closing the job's builds and locks", END_STEP)
            for js in self.builds:
                js.close()
            self.lanes_log.close()
            self.lanes_log = None
            for lock in self.job_locks:
                lock.give()
            for service in self.local_services:
                # A service that says how it is stopped has STOP_WITHIN seconds to do so.
                self.dog.watch("ending service %s" % service.decl["name"],
                               END_STEP + STOP_WITHIN)
                service.end(_kill)
            self.dog.watch("taking leave of Warden", END_STEP)
            if self.link:
                if not self.lost:
                    self.link.send({"t": "bye"})
                self.link.close()
        return stopped

    # ------------------------------------------------------------------ the end

    def _refuse(self, text):
        code = self.dog.code = NO_WARDEN if self.lost else WAITED if self.waited else 2
        self.dog.watch("refusing the job", END_STEP)
        self.say("drover: %s" % text)
        if self.link:
            self.link.close()
        self.dog.rest()
        return code

    def _all_units(self):
        out = []
        for p in self.procs:
            if p.plain:
                out.append(p.unit)
            else:
                out += [u for u in self.units.values() if u.owner is p]
        return out

    def _report(self, stopped):
        units = self._all_units()
        job_cpu = self.job["limits"].get("cpu")
        if not stopped and job_cpu and (self.cpu_all or 0) > job_cpu:
            # Over its limit between two readings: the same end as if it had been caught.
            stopped = "the job used %.3f s of CPU time, over its CPU limit of %g s" % (
                self.cpu_all, job_cpu)
        for u in units:
            if u.state != "done" and u.why is None:
                u.why = stopped or "the run ended first"
        count = {r: sum(1 for u in units if u.state == "done" and u.result == r) for r in RESULTS}
        not_run = [u for u in units if u.result is None and u.selected]
        whole = [p for p in self.procs if p.state == "blocked" and not p.plain and p.selected]
        # A selection that fits nothing is a mistake, not a run that passed: a set whose unit
        # was renamed would be green for ever.
        no_only, no_exclude = self._unmatched()
        # One pattern of several may fit nothing on purpose: vitest-project's `--suite` says both
        # `suites/x` and `suites/x/*`, of which one fits. None at all is the mistake.
        if no_only and len(no_only) == len(self.only):
            for pat in no_only:
                self.errors.append("`%s` of the selection fits no unit of this job" % pat)
        else:
            for pat in no_only:
                self.warnings.append("`%s` of the selection fits no unit of this job" % pat)
        for pat in no_exclude:
            self.warnings.append("`%s`, which was to be left out, fits no unit of this job" % pat)
        if not sum(count.values()) and not (not_run or whole or self.errors or stopped
                                             or self.lost or self.waited):
            self.errors.append("no unit was run")
        wall = time.perf_counter() - self.t_start
        record = {
            "project": self.job["project"], "job": self.job["job"], "params": self.job["params"],
            "width": self.width, "wall": round(wall, 3),
            "cpu": None if self.cpu_all is None else round(self.cpu_all, 3), "stopped": stopped,
            "counts": count, "errors": self.errors, "warnings": self.warnings,
            "not_started": [{"process": p.name, "why": p.why} for p in whole],
            "units": [{
                "name": u.key, "result": u.result, "why": u.why, "wall": round(u.total_wall, 3),
                "tries": u.tries, "flaky": u.flaky and u.result == "pass",
                "cpu": u.cpu, "msg": u.msg, "at": u.at, "cases": u.cases, "left": u.left,
                "follows": None if not isinstance(u.js, Follower) else {
                    "least": u.js.least, "most": u.js.most, "widest": u.js.widest,
                    "spoke": u.js.spoke},
                "build": None if not isinstance(u.js, Jobserver) else {
                    "edges": u.js.edges, "of": u.js.total, "widest": u.js.widest},
                "out": u.out[-4000:] if u.result in ("fail", "error") else ""} for u in units]}
        path = os.path.join(self.logdir, "result.json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(record, f, indent=1)
        for w in self.warnings:
            self.say("warning: %s" % w)
        for e in self.errors:
            self.say("error: %s" % e)
        reasons = {}
        for u in not_run:
            reasons.setdefault(u.why, []).append(u.key)
        for why, keys in reasons.items():
            self.say("not run: %d (%s): %s%s" % (len(keys), why, ", ".join(keys[:4]),
                                                 ", ..." if len(keys) > 4 else ""))
        for p in whole:
            self.say("not started: process %s (%s)" % (p.name, p.why))
        flaky = [u.key for u in units if u.flaky and u.result == "pass"]
        if flaky:
            self.say("flaky (passed on a later try): %s" % ", ".join(flaky))
        self.say("%d units: %d pass, %d fail, %d error, %d skip, %d not run; %.1f s wall, width %d"
                 % (len(units), count["pass"], count["fail"], count["error"], count["skip"],
                    len(not_run), wall, self.width))
        self.say("result: %s" % path)
        if stopped:
            self.say("drover: %s" % stopped)
        if self.lost:
            self.say("BROKEN: Warden was lost, and the job with it")
            return NO_WARDEN
        if self.waited:
            self.say("WAITED: the job was ended at its wait limit")
            return WAITED
        if self.errors or stopped:
            code = 2
        elif count["fail"] or count["error"] or not_run or whole:
            code = 1
        else:
            code = 0
        self.say({0: "PASS", 1: "FAIL", 2: "BROKEN: the job did not run as its file says"}[code])
        return code


def _seconds(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0


def _version(v):
    """`major.minor` as a pair of numbers; (0, 0) for anything else."""
    parts = v.split(".") if isinstance(v, str) else []
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]), int(parts[1])
    return 0, 0


_JOB = None


def contain():
    """Put this process in a job object of Windows that ends every process in it when its last
    handle closes. The handle is never closed, so that is when this process ends, however it
    ends: what it started, and what those started, go with it."""
    global _JOB
    if _JOB is not None or sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basic),
                    ("IoInfo", ctypes.c_ulonglong * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = ctypes.c_void_p
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                          wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    handle = k.CreateJobObjectW(None, None)
    if not handle:
        return
    info = Extended()
    info.BasicLimitInformation.LimitFlags = 0x2000          # KILL_ON_JOB_CLOSE
    if k.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info)) and \
            k.AssignProcessToJobObject(handle, k.GetCurrentProcess()):
        _JOB = handle


def run(path, params=None, width=None, only=None, exclude=None, logs=None, verbose=False,
        say=print, warden=None, subset=None, replace=None):
    """Run the job file at `path`. Returns 0 if every unit passed, 1 if not, 2 if the job file or a
    process was at fault, 3 if Warden was lost.

    `warden` is the name of Warden's pipe, None for the usual one, or False to run alone. The job
    runs under Warden if one is listening, and alone, within `width`, if none is.

    `replace` says whether an older Warden with nothing under it is asked to stop for one of
    this release. None, the default, is yes on the machine's usual pipe and no on one that was
    named, here or by WARDEN_PIPE: a Warden there is a trial's or a test's own."""
    if replace is None:
        replace = warden is None and not os.environ.get("WARDEN_PIPE")
    # Two runs may begin in one second, and in one process when Drover is used as a module.
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-%d-%s" % (os.getpid(), os.urandom(2).hex())
    base = os.path.join(tempfile.gettempdir(), "drover")
    jobdir = os.path.join(base, "J-" + stamp)
    link = temp_name = None
    state = {}
    while warden is not False and not os.environ.get("DROVER_STANDALONE"):
        link = Link.connect(warden)
        if link is not None:
            # A Warden that was asked to stop takes no new job. This run waits until it has
            # gone, and then a new one is started as for any run that finds none (owner,
            # 2026-12-04).
            state = link.ask({"t": "watch", "once": True}) or {}
            under = len(state.get("jobs") or ())
            if not state.get("draining"):
                # An older Warden with nothing under it is asked to stop, once, and one of
                # this run's release takes its place (owner, 2026-12-07). One that does not
                # answer the request as a Warden that stops is left, and the run goes under it.
                if not (replace and replaceable(state)):
                    break
                replace = False
                got = link.ask({"t": "drain"}) or {}
                if got.get("t") != "draining":
                    break
                say("drover: " + older_warden(state).split(". ")[0] + ", and nothing is "
                    "under it: it was asked to stop, and one of this release is started")
                under = got.get("jobs") or 0
            link.close()
            if under or state.get("draining"):
                say("drover: Warden (process %s) is stopping, with %d job(s) to finish; "
                    "waiting for it to go, and then a new one is started"
                    % (state.get("pid"), under))
            while True:
                time.sleep(0.5)
                probe = Link.connect(warden)
                if probe is None:
                    break
                probe.close()
            link = None
        if link is None and os.name == "nt":
            # A routine run is under Warden. With none listening, one is started; running with
            # none is an exception that is asked for with --alone (owner, 2026-12-02).
            say("drover: no Warden is listening; starting one in the background")
            why = start_warden(warden)
            link = None if why else Link.connect(warden)
            if link is None:
                say("drover: no Warden could be started: %s. Nothing was run. `--alone` runs "
                    "with no Warden, as an exception" % (why or "it does not answer"))
                return 3
            link.close()
            continue                 # the new one is asked what it is doing, as any other
        break
    if link:
        # Warden owns the root of temporary directories. The job's folder is named here, since
        # {jobdir} is filled in as the job file is read, before Warden is greeted.
        if state.get("temp"):
            temp_name = "J-" + stamp
            jobdir = os.path.join(state["temp"], temp_name)
    job, problems = jobfile.check(path, params, jobdir=jobdir)
    for p in problems:
        say(str(p))
    if job is None or any(p.level == "error" for p in problems):
        say("drover: the job file has mistakes; nothing was started")
        if link:
            link.close()
        return 2
    if subset is not None:
        # --set NAME: the set's patterns, as if --only and --exclude had said them. --exclude
        # on the command line adds to the set's; --only with --set was refused before this.
        chosen = job["sets"].get(subset)
        if chosen is None:
            say("drover: the job file has no set `%s`; its sets: %s. Nothing was started"
                % (subset, ", ".join(sorted(job["sets"])) or "none"))
            if link:
                link.close()
            return 2
        only = chosen["only"]
        exclude = chosen["exclude"] + list(exclude or [])
    fixed = width if isinstance(width, int) and width > 0 else None     # `--width N` was given
    if width is None:
        env = os.environ.get("DROVER_STANDALONE", "")
        width = int(env) if env.isdigit() and int(env) > 0 else max(1, (os.cpu_count() or 4) * 3 // 4)
    contain()
    runner = Runner(job, width, only, exclude, verbose, say)
    runner.link, runner.temp_name = link, temp_name
    runner.fixed = fixed if link else None
    if logs:
        runner.logdir = os.path.abspath(logs)
    elif job.get("logs"):
        runner.logdir = os.path.join(job["root"], job["logs"], stamp)
    else:
        runner.logdir = os.path.join(base, "logs", "%s-%s-%s" % (job["project"], job["job"], stamp))
    if link:
        say("drover: %s/%s, Warden found; logs in %s" % (job["project"], job["job"], runner.logdir))
        # Warden is started by whichever run first finds none, from the package beside that
        # run's Drover, and stays up: it may be older than this Drover. The run goes on.
        old = older_warden(state)
        if old:
            say("drover: " + old)
            runner.warnings.append(old)
        theirs = release_key((state or {}).get("release"))
        if (theirs is None or theirs < (0, 6, 0)) and any(
                isinstance(it, dict) and it.get("mode") == "shared" for it in job["needs"]):
            old = ("the job asks to hold a resource shared for its whole run; a Warden before "
                   "release 0.6.0 holds it exclusively, so the job may wait for jobs it could "
                   "run beside")
            say("drover: " + old)
            runner.warnings.append(old)
    else:
        say("drover: %s/%s, width %d, no Warden; logs in %s"
            % (job["project"], job["job"], width, runner.logdir))
    try:
        return runner.run()
    except Exception:
        # A fault of Drover's own is no failed test: exit code 1 would say so, and with no
        # record (the review of 0.17.2, FA-4). The processes were ended on the way out.
        import traceback
        text = traceback.format_exc()
        try:
            os.makedirs(runner.logdir, exist_ok=True)
            with open(os.path.join(runner.logdir, "drover-fault.txt"), "w", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            pass
        say(text.rstrip())
        say("BROKEN: Drover itself failed; what it said is in %s"
            % os.path.join(runner.logdir, "drover-fault.txt"))
        return 2
