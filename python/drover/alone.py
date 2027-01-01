"""A run alone (`--alone`, and every run on Linux): what it does before and after its units run.

With no Warden the runner holds the header's `needs` for the whole run, and starts the job's
services itself and ends them. A resource of project or machine scope is a named mutex of Windows
or a lock file of the user's elsewhere (`Lock`).

`Alone` holds that state and those steps. Which unit starts when is decided by Warden's rules,
in `Inside`, which adds them (inside.py; topics/alone-dispatch.md). It reaches the runner
through `run` (the review of 0.17.2, section 5, stage 6).
"""

import hashlib
import os
import queue

import lanebase
from lanebase import ports as portage

from . import jobfile
from .drive import _kill
from .services import Local

LOAD = jobfile.LOAD  # system load: Warden's own, nothing in a run alone
TIMING = lanebase.TIMING  # alone: the lanes units of priority `timing` may have


class Lock:
    """A resource shared with other jobs: a named mutex, so that it is free when its holder dies.
    Off Windows a lock file of the user's (`lanebase.posix.FileLock`; the owner, 2026-12-26)."""

    def __new__(cls, label):
        if os.name != "nt":
            from lanebase.posix import FileLock

            return FileLock(_lock_name(label))
        return super().__new__(cls)

    def __init__(self, label):
        import ctypes

        self._k = ctypes.WinDLL("kernel32", use_last_error=True)
        self._k.CreateMutexW.restype = ctypes.c_void_p
        self._k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self._k.ReleaseMutex.argtypes = [ctypes.c_void_p]
        self._h = self._k.CreateMutexW(None, False, _lock_name(label))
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


def _lock_name(label):
    """The name of a resource's mutex or lock file: one for each label, whatever its case."""
    return "drover-" + hashlib.sha1(label.lower().encode("utf-8")).hexdigest()[:24]


class Alone:
    """The state and the steps of a run with no Warden, but for its starts."""

    def __init__(self, run):
        self.run = run
        self.job_locks = []
        self.taken = None  # a resource another job held, at the last look
        self.services = []  # the job's services, started here
        self.port_next = None  # where the next search for ports begins
        self.brokerage = None  # the talk with the broker of desktops, once one is asked for

    def take_job_needs(self):
        """The header's `needs`: held for the whole run. Returns a refusal, or None."""
        r = self.run
        for it in r.job.needs:
            if isinstance(it, dict) and "tree" in it:
                path = os.path.realpath(os.path.join(r.job.root, it["tree"]))
                label, shown = "tree:" + os.path.normcase(path), path
                shared = it.get("mode") == "shared"
            else:
                name = it if isinstance(it, str) else it.get("name")
                if r.scope(name) == "job":
                    continue  # the job's own resource, held by the job: its units pass
                if name == LOAD:
                    r.say(
                        "%s is Warden's to give: a run with no Warden makes no load, and "
                        "has the width it was given" % LOAD
                    )
                    continue
                label = "res:%s:%s" % (r.job.project if r.scope(name) == "project" else "", name)
                shown = name
                shared = isinstance(it, dict) and it.get("mode") == "shared"
            if shared:
                # A run alone holds a resource as a mutex of Windows, which has no shared mode.
                r.say("%s is asked for shared; a run with no Warden holds it exclusively" % shown)
            lock = Lock(label)
            wait = not (isinstance(it, dict) and it.get("wait") is False)
            told = False
            while not lock.take():
                if not wait:
                    return "%s is held by another job" % shown
                if not told:
                    r.say("waiting: %s is held by another job" % shown)
                    told = True
                over = r.wait_over("%s, held by another job" % shown)
                if over:
                    return over
                try:  # only a `stop` line can be there yet
                    r.time.get(r.q, 0.5)
                    return r.stopped_before()
                except queue.Empty:
                    pass
            self.job_locks.append(lock)
        return None

    # ------------------------------------------------------------------ the runner's interface
    # The same as `Session`'s: `Runner.way` is one or the other. `begin` and `waits_for` are
    # below with what they use, and the rest is in `Inside`.

    under_warden = False  # there is none
    temp_warden = False  # the job's folder is the run's own to remove

    def next_ping(self):
        return float("inf")  # no one to ping

    def say_stuck(self):
        pass  # no one to tell: a run alone waits for no grant

    def pulse(self):
        return None  # no one to be silent

    def wind_up(self):
        pass  # no one to tell of the job's end

    def end(self, step, stop_within):
        """The last step of the job: its locks given back and its services ended, each
        service in a step of its own."""
        r = self.run
        if self.brokerage is not None:
            self.brokerage.close()
        if not r.lock_files:
            self.give_job_locks()
        self.end_services(r.dog, step + stop_within)
        if r.lock_files:
            # They cover the services too, and go before the tree, which another job takes at once.
            r.give_lock_files()
            self.give_job_locks()

    def ask_ports(self, number, n):
        """Ports for a process that asks as it runs: picked here, and answered at once."""
        r = self.run
        got = portage.pick(n, taken=r.ports_held(), start=self.port_next)
        why = None
        if got is None:
            why = "%d port(s) were asked for, and fewer are free in %d-%d"
            why %= (n,) + portage.DEFAULT
        else:
            self.port_next = got[-1] + 1
        r.asked.answer(number, got, why)

    def no_leases(self):
        """A run alone asks the broker itself, and by the same rules as Warden."""
        return None

    def say_lease(self, msg):
        if self.brokerage is None:
            from warden.brokerage import Brokerage

            r = self.run
            self.brokerage = Brokerage(
                lambda item: r.q.put(("lease", *item)),
                lambda: self,
                lambda text: r.say(text.replace("warden:", "drover:", 1)),
            )
        self.brokerage.ask(self, msg, os.getpid())

    def told(self, conn, told):
        """What the broker said, in the runner's loop."""
        self.brokerage.told(conn, told)

    # What a `Brokerage` asks of connections: there is one, this run, which does not close.

    def waiting(self, conn):
        return 0 if conn is self else None

    def send(self, conn, msg):
        self.run.desktops.on_message(msg)

    def ports_back(self, ports):
        """Ports nobody has any more: a run alone keeps no list beside `Runner.ports_held`."""

    def refused(self):
        self.end_services()

    def stopping(self, now):
        """The job stops on request: there is no Warden to tell."""

    # ------------------------------------------------------------------ the run's beginning and end

    def begin(self):
        """Before the run: the header's `needs`, the ports, whether the services leave a lane,
        and the services started. Returns a refusal, or None."""
        r = self.run
        refusal = self.take_job_needs() or r.take_lock_files()
        if not refusal:
            refusal = r.own_ports()  # alone, as a run alone takes its resources
        if not refusal:
            refusal = self.service_lanes()
        if not refusal:
            # With no Warden the job's services are started here, inside this run's own job
            # object, and end with the run: alone, nobody else shares them.
            for decl in r.job.services:
                service = Local(decl, r.logdir)
                self.services.append(service)
                refusal = service.start()
                if refusal:
                    break
                r.say("drover: service %s is ready" % decl.name)
        return refusal

    def no_lane(self, lanes, names):
        return (
            "a width of %d leaves no lane for a unit beside the %d lane(s) of the "
            "job's services (%s): give a larger --width"
            % (self.run.width, lanes, ", ".join(sorted(names)))
        )

    def end_services(self, dog=None, secs=None):
        """End the services started here; with `dog`, each in a step of `secs` seconds."""
        for service in self.services:
            if dog is not None:
                dog.watch("ending service %s" % service.decl.name, secs)
            service.end(_kill)

    def give_job_locks(self):
        for lock in self.job_locks:
            lock.give()

    def lent(self, u):
        """The lanes above the width that `u` may start on: a run alone has none."""
        return 0

    def waits_for(self):
        """What the job waits for, if a resource another job holds."""
        if self.taken:
            return "%s, held by another job" % self.taken
        return None
