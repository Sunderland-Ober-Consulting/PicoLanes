"""Python's install manager and job objects, for Drover and Warden both: which of its launchers
run, and what they let out of a job put back in it (the owner, 2026-12-20: "Both: resolve and
recapture"; topics/llvm-cache.md section 8h).

The install manager's launcher is a packaged app, which its alias in WindowsApps starts. Started
by a process in a job, it is outside that job; put in it, the interpreter it starts is outside;
and so is what the interpreter starts. The older `py` launcher, which makes the same job of its
own, keeps them in (trials of 2026-12-20).

- `Look`    one look at the machine's processes: the table of them, and the launchers in it
- `strays`  what is to be put back in a job, by such a table
- `KEEPER`  this process's thread that looks, for the jobs it is asked to watch

One look costs some 15 ms of a processor, five times a second. So Warden looks for every Drover (the
owner, 2026-12-30: "Build it"): its keeper tells whoever `listen`s of each new launcher, Warden
passes it on, and a Drover's keeper that can `rely` on that looks by itself only while a launcher of
its own job runs. One launcher in a job is rare: Drover starts the alias as its interpreter.
"""

import collections
import ctypes
import sys
import threading
import time
import traceback

from . import win

# Part of the path of a launcher's program, in lower case.
LAUNCHERS = ("\\windowsapps\\pythonsoftwarefoundation.python",)
# Whether launchers can be looked for here: `win.process_table` reads a 64-bit Windows' table.
WORKS = sys.platform == "win32" and ctypes.sizeof(ctypes.c_void_p) == 8


class Look:
    """Looks at the machine's processes, by one call that opens none of them; the program of each
    process is read once, when it is first seen. `table` and `image` are a test's."""

    def __init__(self, table=None, image=None):
        self._table, self._image = table or win.process_table, image or win.image
        self._known = {}  # pid: (when it was made, whether it is a launcher), at the last look
        self.new = []  # (pid, its parent's) of each launcher that the look before did not see

    def __call__(self):
        """(the table, the pids of the launchers in it). A table that cannot be had is {}."""
        table, self.new = self._table(), []
        if not table:
            return {}, []
        was, self._known = self._known, {}
        for pid, (made, _, parent, _) in table.items():
            known = was.get(pid)
            if known is None or known[0] != made:  # a number may be given out again
                path = (self._image(pid) or "").lower()
                known = made, any(part in path for part in LAUNCHERS)
                if known[1]:
                    self.new.append((pid, parent))
            self._known[pid] = known
        return table, [pid for pid, (_, is_one) in self._known.items() if is_one]


def strays(table, inside, launchers):
    """The processes to put back in a job: the `launchers` (pids, of the whole machine) that a
    process `inside` it started, and what any launcher in it or started so started, down the
    tree, that are not `inside` it. `table` is `win.process_table`'s. A process that began before
    the one its parent's number names has a parent that is gone, whose number was given out again:
    it is not followed."""

    def child(pid, parent):
        return pid != parent and parent in table and table[pid][0] >= table[parent][0]

    out, roots = [], []
    for pid in launchers:
        parent = table[pid][2]
        if pid in inside:
            roots.append(pid)
        elif parent in inside and child(pid, parent):
            roots.append(pid)
            out.append(pid)
    if not roots:
        return []
    children = {}
    for pid, (_, _, parent, _) in table.items():
        children.setdefault(parent, []).append(pid)
    seen, todo = set(roots), list(roots)
    while todo:
        parent = todo.pop()
        for pid in children.get(parent, ()):
            if pid in seen or not child(pid, parent):
                continue
            seen.add(pid)
            if pid not in inside:
                out.append(pid)
            todo.append(pid)
    return out


class Keeper:
    """Puts back in its job what leaves it through a launcher. While it watches a job that has a
    process in it, or somebody listens, a thread looks every `PERIOD` seconds. What runs between a
    stray's start and the next look is not the job's: its CPU time then, and a short process
    altogether. What a stray starts once it is back stays in. What Windows will not put back, a
    launcher that a process in the job started and the interpreter a launcher in it started, is
    held and ended by the job's `end`; the interpreter ends with its launcher.

    While another process looks for this one (`rely`), it looks only while `_on`: once as that
    begins, so that nothing falls between the two, and from the word of a launcher that a job of
    its own has (`hear`) until a look finds none. A process has one keeper: where several runs share
    a process, as in the tests, one that relies has the others' jobs looked after no better."""

    PERIOD = 0.2

    def __init__(self, look=None):
        self._jobs = set()
        self._lock = threading.Lock()  # a job is not closed while it is looked at
        self._thread = None
        self._look = look or Look()
        self._tell = {}  # who listens -> (told of each new launcher, told of a fault)
        self._relying = set()  # the sessions whose Warden looks
        self._on = False  # it looks though it relies on another
        self._heard = collections.deque()  # (pid, its parent's) of the launchers heard of
        self._wake = threading.Event()
        self._failed = False
        self.taken = 0  # strays put back so far

    def watch(self, job):
        with self._lock:
            self._jobs.add(job)
            self._start()

    def _start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="keeper", daemon=True)
            self._thread.start()

    def listen(self, who, tell, fault):
        """From now on `tell(pid, its parent's)` of each launcher when it is first seen, on the
        keeper's thread, the ones that run already included; and `fault(e)`, once, of an error."""
        with self._lock:
            self._tell[who] = tell, fault
            self._start()
        self._wake.set()

    def unlisten(self, who):
        with self._lock:
            self._tell.pop(who, None)

    def rely(self, who):
        """`who`'s Warden looks for launchers, and what it sees comes by `hear`."""
        with self._lock:
            self._relying.add(who)
            self._on = True
        self._wake.set()

    def rely_no_more(self, who):
        with self._lock:
            self._relying.discard(who)
        self._wake.set()

    def hear(self, pid, parent):
        """Another process saw this launcher. Waits for no look."""
        self._heard.append((pid, parent))
        self._wake.set()

    def forget(self, job):
        """Stop watching `job`, which is being closed, and let go of what it holds."""
        with self._lock:
            self._jobs.discard(job)
            self._let_go(job, False)

    def end_held(self, job):
        with self._lock:
            self._let_go(job, True)

    @staticmethod
    def _let_go(job, end):
        held, job.held = job.held, {}
        for h in held.values():
            if end:
                win.end_process(h, 1)
            win.close_handle(h)

    def _run(self):
        while True:
            if self.rests():
                self._wake.wait()
                self._wake.clear()
            else:
                time.sleep(self.PERIOD)
            with self._lock:
                try:
                    self.step()
                except OSError:
                    pass
                except Exception as e:  # what one look met is no reason not to look again
                    if not self._failed:
                        self._failed = True
                        for _, fault in self._tell.values():
                            fault(e)
                        if not self._tell:
                            traceback.print_exc()

    def rests(self):
        """Whether it is left to another to look."""
        return bool(self._relying) and not self._tell and not self._on

    def step(self):
        """Look, unless that is left to another and nothing heard is a job's of this process. The
        caller holds the lock."""
        heard = []
        while self._heard:  # one that comes meanwhile is in this step or in the next
            heard.append(self._heard.popleft())
        if self.rests():
            inside = {pid for job in self._jobs for pid in job.pids()} if heard else ()
            if not any(pid in inside or parent in inside for pid, parent in heard):
                return
            self._on = True
        self.look()

    def look(self):
        """Look once; the caller holds the lock. Returns how many were put back."""
        for job in self._jobs:
            for pid, h in list(job.held.items()):
                if win.exited(h):
                    win.close_handle(h)
                    del job.held[pid]
        jobs = [(job, set(job.pids())) for job in self._jobs]
        jobs = [(job, inside) for job, inside in jobs if inside]
        if not jobs and not self._tell:
            self._on = False
            return 0
        table, launchers = self._look()
        if not table:
            return 0
        for tell, _ in self._tell.values():
            for pid, parent in self._look.new:
                tell(pid, parent)
        n, self._on = 0, False
        for job, inside in jobs:
            out = strays(table, inside, launchers)
            if out or any(pid in inside for pid in launchers):
                self._on = True  # a launcher of its own runs
            for pid in out:
                if job.take(pid):
                    n += 1
                elif pid not in job.held:
                    # A launcher that a process in the job started, or the interpreter a
                    # launcher in it started: Windows refuses either (access denied). It is
                    # ended with the job, and the interpreter with its launcher.
                    h = win.open_process(pid)
                    if h:
                        job.held[pid] = h
        self.taken += n
        return n


KEEPER = Keeper()
