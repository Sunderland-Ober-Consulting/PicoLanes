"""A run before its job has begun: the wait for Warden's first answer, the wait for a Warden that
is stopping, and the `stop` lines that come meanwhile.

A Warden that was asked to stop takes no new job and goes when its last one has ended. A run that
meets it waits for that, and then looks for a Warden anew (owner, 2026-12-04). That wait is the
job's own: it counts toward its wait limit, a `stop` on Drover's standard input ends it, and about
a minute into it Drover says whose jobs it waits for. It had none of these, and one job that hung
under such a Warden kept every later run of the machine for ever (the review of 0.21.2, DS-4).

A run goes by what Warden says of itself: whether it is stopping, its release, and the root of its
temporary folders. One that is slow to say it is waited for as a silent Warden is later, in the
job. The run went on after 5 s as if Warden had said nothing of the kind (DS-5).
"""

import os
import queue
import threading

from .clock import Clock
from .link import Link
from .waits import End, WaitClock

STOP_WORD = "stop"  # the line on Drover's standard input that asks for a stop
LOOK = 0.5  # seconds between two looks whether the Warden that stops has gone
ASK_EVERY = 30.0  # seconds between two questions to it, which jobs it still has
NAMED = 3  # the most of those jobs that are named in a line


class Stops:
    """The `stop` lines on Drover's standard input, if it was given as a file descriptor, read by
    one thread for the whole run: those that come before a job reads them are kept for it
    (`to`), or end the wait for a Warden (`asked`).

    The input's end is no stop: a run whose input is empty or closed runs as before. The
    descriptor is read with os.read and never closed: a thread that waits in a buffered stream's
    read holds its lock, which the interpreter's end then waits for."""

    def __init__(self, fd=None):
        self.fd = fd
        self._early = queue.Queue()
        self._to = None  # the job's queue, once it reads
        self._lock = threading.Lock()
        self._thread = None

    def _start(self):
        if self.fd is not None and self._thread is None:
            self._thread = threading.Thread(target=self._read, name="drover-stop", daemon=True)
            self._thread.start()

    def _read(self):
        part = b""
        while True:
            try:
                chunk = os.read(self.fd, 4096)
            except OSError:
                return
            if not chunk:
                return
            part += chunk
            *lines, part = part.split(b"\n")
            for line in lines:
                if line.decode("utf-8", "replace").strip().lower() == STOP_WORD:
                    with self._lock:
                        (self._to or self._early).put(("stop", None, None))

    def to(self, q):
        """From now on each `stop` is put in `q`, those that came before first."""
        self._start()
        with self._lock:
            self._to = q
            while not self._early.empty():
                q.put(self._early.get())

    def keep(self, q):
        """The job that read `q` did not begin, and the run looks for a Warden anew: what stands
        there unread, and what comes, is kept for the next."""
        with self._lock:
            self._to = None
            while not q.empty():
                item = q.get()
                if item[0] == "stop":
                    self._early.put(item)

    def asked(self, clock, secs):
        """Wait `secs` for a `stop`. Whether one came."""
        self._start()
        try:
            clock.get(self._early, secs)
            return True
        except queue.Empty:
            return False


class Arrival:
    """What a run keeps from its start until its job begins, however often it looks for a
    Warden: when its wait began, None until it waits, and its `stop` lines."""

    def __init__(self, stop_input=None, clock=None):
        self.stops = Stops(stop_input)
        self.time = clock or Clock()
        self.since = None

    def ask(self, link, msg, say_after, end_after, say):
        """Send `msg` and wait for the answer: {} if the connection was lost. A line is said
        after `say_after` seconds without one. Returns an End after `end_after` seconds, or
        "stop" if a stop was asked. It is asked once: the answer comes on the same connection,
        however late, and the answer to a second question would stand there unread."""
        link.send(msg)
        asked, silent = self.time.now(), False
        while True:
            got = link.answer(LOOK)
            quiet = self.time.now() - asked
            if got is not None:
                if silent and got:
                    say("drover: Warden answers, after %.0f s" % quiet)
                if silent and self.since is not None:
                    self.since += quiet  # the wait limit leaves out a Warden's silence
                return got
            if self.stops.asked(self.time, 0):
                return "stop"
            if quiet > end_after:
                return End(
                    "Warden answered nothing for %.0f s, with its pipe whole: past the %g s that "
                    "a silent Warden is waited for. Nothing was run" % (quiet, end_after)
                )
            if quiet > say_after and not silent:
                silent = True
                say(
                    "drover: Warden has answered nothing for %.0f s. The job begins once it "
                    "answers, and is given up if Warden stays silent for %g s" % (quiet, end_after)
                )

    def wait_out(self, pipe, state, limit, named, say_after, say):
        """Wait until the Warden that gave `state` listens on `pipe` no more: nobody does, or
        another that some other run has started. Returns None then; else the End of the job at
        its wait limit, or "stop" if a stop was asked."""
        now = asked = self.time.now()
        if self.since is None:
            self.since = now
        clock = WaitClock(limit, named, say_after, ())
        clock.start(self.since)
        pid, jobs = state.get("pid"), state.get("jobs") or []
        while True:
            if self.stops.asked(self.time, LOOK):
                return "stop"
            link = Link.connect(pipe)
            if link is None:
                return None
            try:
                if pid is not None and link.process() not in (None, pid):
                    return None
                now = self.time.now()
                if now - asked >= ASK_EVERY:
                    asked = now
                    jobs = (link.ask({"t": "watch", "once": True}) or {}).get("jobs") or jobs
            finally:
                link.close()
            what = "Warden (process %s) to stop%s" % (pid, _with(jobs))
            out = clock.over_before(now, what) or clock.look(now, False, what)
            if isinstance(out, End):
                return out
            if out is not None:
                say(out.text)


def _with(jobs):
    """The jobs that a Warden still has, in words: ", with J-12 (p:test) to finish"."""
    if not jobs:
        return ""
    names = ["%s (%s)" % (j.get("id"), j.get("name")) for j in jobs[:NAMED]]
    if len(jobs) > NAMED:
        names.append("%d more" % (len(jobs) - NAMED))
    return ", with %s to finish" % ", ".join(names)
