"""Drover's builds: a ninja build, whose jobserver Drover is (`Jobserver`), and a plain process
that follows the lanes (`Follower`, job-file.md section 6c), with the runner's policy for them
(`BuildPolicy`): the tokens each is given, asked back and offered to Warden, and the even share
between a job's builds (topics/following-width.md).

The review of 0.17.2 (section 5, stage 4) moves these out of `run.py` in three steps. This is the
first: moved unchanged, the policy a part of `Runner` that it inherits.
"""

import json
import os
import re
import threading
import time

from .process import PREFIX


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


class Build:
    """What a ninja build (`Jobserver`) and a process that follows (`Follower`) have in common:
    the lanes above their unit's own are tokens, given and taken back by the runner, and under
    Warden each is a grant. Where the two differ, the runner asks the build and does not ask
    which kind it is (the review of 0.17.2, section 5, stage 4). Each build keeps `out`, `closed`,
    `key`, `tokens`, `offered`, `level`, `sparing`, `owed`, `base`, `even` and `hungry`.

    `port` in the methods below is the runner: `_back(build, n, newest)` (tokens back in its
    hands), `_withdraw_tokens(build)`, `_offer_tokens(build, n)`, and `t_even`, when a token
    last came back on its way to another build."""

    dip = None                       # a process that follows: since when, while hungry, it holds
    #                                  less than it was told

    def over_level(self):
        """Tokens to come back: above Warden's level, for this job's units, or for another
        build of the job."""
        return max(self.out - self.level if self.level is not None else 0, self.owed, self.even)

    def is_hungry(self, now):
        """The build uses every lane it has and could be given another."""
        if self.closed or self.owed:
            return False
        return self._hungry(now)

    def dips(self, now):
        """It went without and holds less than it was told for a moment only (`Follower`)."""
        return False

    def look(self, now):
        """Find the tokens a build in long edges passed over (`Jobserver`). True if some lie
        there: an offer granted now would lie there too."""
        return False

    def spare(self, port):
        """Warden says lanes are wanted: give back at once what surely lies unused."""

    def keep_offers(self, now, port, yields, short):
        """After `settle`: the offers the build has standing on its own behalf."""

    def due(self):
        """When the build is to be looked at again for its own sake, or None."""
        return None


class Jobserver(Build):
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

    def put_alone(self, n):
        """A run alone gives the build `n` tokens, dated by the status lines read so far."""
        self.put(n)
        for _ in range(n):
            self.tokens.append([None, self.lines if self.t_born is not None else -1])

    def granted(self, k):
        """Warden granted the offer `k`: a token more, dated by the status lines read so far."""
        self.put(1)
        self.tokens.append([k, self.lines])

    def passed_over(self):
        """The tokens ninja surely left lying when it last started what it could. It looks at the
        semaphore after each status line, and a line counts the edge that ended as running: so
        between the last two lines it held one token for each running edge but its own, and what
        was out by the line before those and not held lay there."""
        old = sum(1 for _, at in self.tokens if max(at, 0) <= self.lines - 2)
        return max(0, old - max(0, self.running - 1))

    def lying_now(self, now):
        """How many of the tokens lie in the semaphore, by a look not older than `DIP`. A look
        takes them all and puts them back."""
        if self.t_look is None or now - self.t_look >= DIP:
            got = self.take(self.out)
            self.put(got)
            self.t_look, self.lies = now, got
        return self.lies

    def idle_lanes(self):
        """Lanes the build has and has shown it does not use."""
        return max(self.passed_over(), self.lying)

    def _hungry(self, now):
        if not self.served or self.lines <= 0:
            return False
        if self.t_line is not None and now - self.t_line > QUIET:
            # Its last status line is old, and counted the edge that ended as running: by it
            # a build whose short edges are over still uses a token that lies there. The
            # semaphore says what it holds now (section 19).
            return self.lying_now(now) == 0
        # Ninja: by its last status line, which counts the edge that ended as running, every
        # token out was held. One put since that line is out and not yet counted there.
        return self.running - 1 >= self.out

    def look(self, now):
        """Another build of the job goes without, and this one has printed no status line for
        `QUIET`: it is in long edges, and ninja has long since looked at the semaphore. What
        lies there now, but for the tokens put in since its last look, it has passed over
        (`lying`). Before its first line ninja's last look was at its start, and only the
        tokens put before the process was made were there then."""
        since = self.t_line if self.t_line is not None else self.t_born
        if self.closed or since is None or now - since <= QUIET:
            return False
        young = sum(1 for _, at in self.tokens if at >= self.lines)
        self.lying = max(0, self.lying_now(now) - young)
        return bool(self.lying)

    def lend(self, n):
        """Give up to `n` unused lanes to a build of the job that goes without. Returns the
        lanes lent and the tokens that are back in the runner's hands now."""
        got = self.take(n)
        self.lying, self.lies = max(0, self.lying - got), max(0, self.lies - got)
        return got, got

    def settle(self, now, port):
        """Keep to the level, and to what this job's own units wait for."""
        over = self.over_level()
        if over > 0:
            got = self.take(over)
            if got and self.even:    # a lane is on its way to a hungry build
                port.t_even = now
            over -= port._back(self, got, newest=True)
        # A build that has printed nothing for a while is in long edges, and ninja has long since
        # looked at the semaphore: what lies there now, but for the tokens put in since the last
        # line, it has passed over. Counting them means taking them all and putting those back.
        if self.sparing and not self.probed and self.t_line is not None \
                and now - self.t_line > QUIET:
            self.probed = True
            young = sum(1 for _, at in self.tokens if at >= self.lines)
            got = self.take(self.out)
            keep = min(got, young)
            self.put(keep)
            if got > keep:
                over -= port._back(self, got - keep)
                port._withdraw_tokens(self)
        self.reclaim(max(0, over))

    def spare(self, port):
        port._back(self, self.take(self.passed_over()))


class Follower(Build):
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

    def put_alone(self, n):
        self.put(n)

    def granted(self, k):
        """Warden granted the offer `k`: a lane more."""
        self.put(1)
        self.tokens.append([k, 0])

    def idle_lanes(self):
        """Lanes it was told and does not hold. One that goes without and only dips (`dips`)
        has shown no such thing."""
        return 0 if self.hungry is not None else self.unused()

    def _hungry(self, now):
        return (self.spoke and not self.pending and not self.deaf and not self.want
                and self.held >= self.told and self.room() > 0)

    def dips(self, now):
        """It went without and for a moment holds less than it was told, as a pool does between
        one worker's end and the next one's start (section 16). For `DIP` seconds it still goes
        without: its half second does not begin anew, what was asked of a larger build for it
        stands, and its offers stand."""
        if self.hungry is None or self.closed or self.owed or not self.spoke or self.pending \
                or self.deaf or self.want or self.room() <= 0:
            return False
        if self.dip is None:
            self.dip = now
        return now - self.dip < DIP

    def lend(self, n):
        """Asked for `n` lanes for a build of the job that goes without: they come back at the
        process's word. Returns the lanes lent and the tokens back now (none)."""
        self.even = n
        return n, 0

    def settle(self, now, port):
        """What it was told and does not hold comes back when Warden says lanes are wanted; but
        not what it lets go for a moment only, as a pool does at each worker's end."""
        self.reclaim(max(self.over_level(), self.lasting(now) if self.sparing else 0, 0))

    def keep_offers(self, now, port, yields, short):
        """A process that follows makes its offers when it speaks. One that could use more and
        has none standing would be granted nothing: its offers were withdrawn while it was the
        larger or while units of the job waited, or dropped by Warden. It speaks again only when
        what it holds changes, and one that holds all of a width of one, with work waiting, says
        nothing more (found by vitest-project, 2026-12-06: a lone process narrowed to one lane stayed
        there to its end)."""
        if (self.hungry is not None or self.is_hungry(now)) and not self.offered \
                and not yields and not short:
            port._offer_tokens(self, 1)
        elif self.hungry is None and self.offered and self.unused():
            port._withdraw_tokens(self)      # a dip that lasted: the lane does lie unused

    def due(self):
        """A lane it does not hold is asked back when it has lain for DIP."""
        if self.sparing and self.slack is not None:
            return self.slack + DIP
        return None


BUILDS = Build


class BuildPolicy:
    """The runner's methods for its builds. A part of `Runner`, and of nothing else: they use
    its fields (`builds`, `link`, `width`, `offers`, `short`, `capped`, `t_even`, ...)."""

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
            self._end(copy)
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
            self._end(copy)
            return
        self._trace("  %s holds %d of %d" % (u.key, f.held, msg.get("width")))
        if freed:
            if f.even:
                self.t_even = time.perf_counter()    # a lane is on its way to a hungry build
            if self.link:
                self._back(f, freed, newest=True)
            else:
                self._ledger -= freed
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
                keen = [b for b in takers if not b.idle_lanes()]
                if len(self.builds) > 1 and keen:
                    takers = keen
                if not takers:
                    break
                js = min(takers, key=self._lanes_of)
                js.put_alone(1)
                given += 1
            if given:
                self._ledger += given
                self._trace("  %d token(s) offered to the build" % given)

    # An even share between a job's builds (topics/following-width.md section 13; the owner,
    # 2026-12-06: "Drover only", "Whole lanes", "As an equal"). A build is a ninja build or a
    # process that follows. Left to themselves the first comer has every lane: whoever can
    # take first is given all that is free, and a token comes back only for a unit that waits.

    @staticmethod
    def _lanes_of(js):
        """A build's whole lanes: its unit's and its tokens."""
        return js.base + js.out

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
            self._ledger -= n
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
            if on and len(live) > 1 and b.is_hungry(now):
                b.hungry, b.dip = b.hungry or now, None
            elif on and len(live) > 1 and b.dips(now):
                pass
            else:
                b.hungry, b.dip = None, None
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
            if b.look(now) and self.link:
                self._withdraw_tokens(b)     # one granted now would lie there too
            n = b.idle_lanes() - 1
            if n <= 0:
                continue
            given, back = b.lend(n)
            self._home(b, back)
            lent += given
            if back:
                self.t_even = now
        if lent:
            return
        # Then the largest gives one, if it is two lanes or more above.
        big = max(others, key=self._lanes_of)
        if id(big) in self.capped and big.out > 0:
            big.even = 1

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
            self._ledger -= n
            js.owed = max(0, js.owed - n)
            self._trace("  %d token(s) back from the build" % n)
        return n

    def _build_line(self, js, running):
        """A status line: an edge ended, and ninja is about to start what it can."""
        js.running, js.t_line, js.probed = running, time.perf_counter(), False
        passed = js.passed_over()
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
        js.settle(time.perf_counter(), self)

    def _own_units_first(self):
        """Units first inside the job, as in a run alone: while units of this job wait for lanes
        alone, its builds are offered no token and are asked for theirs. Whether the lanes then
        go to this job is Warden's to say."""
        if not self.builds:
            self.short = 0
            return
        self.short = sum(u.w for u in self.offers.values() if not isinstance(u, BUILDS)
                         and not u.timing and all(n in self.job_held for n, _ in u.reqs))
        # One of priority `timing` may wait for what no build can give: the limit on such lanes,
        # or system load. Warden says when it waits for lanes alone (since release 0.17.3).
        self.short += min(self.lacks, sum(u.w for u in self.offers.values()
                                          if not isinstance(u, BUILDS) and u.timing))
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
            js.keep_offers(time.perf_counter(), self, self._yields(js), self.short)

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
        if spare:
            js.spare(self)
        self._settle(js)
