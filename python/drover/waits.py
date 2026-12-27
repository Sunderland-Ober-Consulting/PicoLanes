"""Drover's clocks: the wait limit, Warden's silence, and `stuck`.

Each takes the time as `now`, sends nothing and prints nothing, and returns what is to be done;
the runner does it. So the 30-minute, 5-minute and one-second rules are tried by plain calls
(tests/test_waits.py). The thresholds are given when a clock is made: the runner gives its
module's values, which some tests lower.
"""


class Say:
    """A line for the job's output."""

    def __init__(self, text):
        self.text = text

    def __repr__(self):
        return "Say(%r)" % self.text


class End:
    """The job is to end, for this reason."""

    def __init__(self, text):
        self.text = text

    def __repr__(self):
        return "End(%r)" % self.text


class WaitClock:
    """The wait limit (job-file.md section 9): it runs while nothing of the job's runs, and a
    unit that starts sets it back.

    `limit` is the seconds the job may wait (infinite for `"wait": null`); `named` says that the
    job file names a limit, which then covers every wait. Otherwise a wait that Warden says is
    for one of `spared` alone is left out (owner, 2026-12-04 and 2026-12-11), unless the job
    has its block of lanes (`block`, from a Warden before 0.22): it then holds lanes another job
    may be waiting for, while it waits for that job (owner, 2026-12-12, "Go for B";
    the review of 0.17.2, DI-8b). A run alone is told nothing by Warden, and leaves out nothing
    (`warden` false)."""

    def __init__(self, limit, named, say_after, spared, warden=False):
        self.limit, self.named, self.say_after = limit, named, say_after
        self.spared_for, self.warden = spared, warden
        self.block = False
        self.since = None  # when this wait began
        self.said = None  # what the job was last said to wait for, in this wait
        self.tick = None  # when the clock was last looked at, in this wait
        self.spared = 0.0  # seconds of this wait that the default limit leaves out
        self.waits = None  # (what, holder) or (what, holder, why) as Warden last told it

    def start(self, now):
        """The job's wait begins before it is let in."""
        self.since = now

    def _left_out(self):
        return bool(
            self.warden
            and self.waits
            and self.waits[0] in self.spared_for
            and not self.named
            and not self.block
        )

    def counted(self, now):
        """Seconds of this wait that count toward the limit, and whether the wait of this
        moment is left out."""
        spared = self._left_out()
        if spared and self.tick is not None:
            self.spared += max(0.0, now - self.tick)
        self.tick = now
        return max(0.0, now - self.since - self.spared), spared

    def told(self, waits, now):
        """What the job waits for has changed, by Warden's word: the time up to now is counted
        as a wait for what it was. Without that, the time between the last look and a
        `welcome`, up to a second, counted though it was left out (found 2026-12-11)."""
        if self.since is not None:
            self.counted(now)
        self.waits = waits

    def hold(self, secs):
        """Leave `secs` out of the wait: they were not the job's waiting."""
        if self.since is not None:
            self.since += secs
        if self.tick is not None:
            self.tick += secs

    def more(self):
        """The words for the seconds left out, after the seconds counted."""
        return (
            ""
            if not self.spared
            else (
                " (and %.0f s more for free lanes or system load, which the default limit "
                "leaves out)" % self.spared
            )
        )

    def over_before(self, now, what):
        """Before the job has begun: an End if it has waited past its limit, or None."""
        counted, _ = self.counted(now)
        if counted <= self.limit:
            return None
        return End(
            "the job waited %.0f s to begin%s, past its wait limit of %g s: it was "
            "waiting for %s" % (counted, self.more(), self.limit, what)
        )

    def look(self, now, running, what):
        """A look in the job's loop. `running` says that something of the job's runs, which
        ends the wait; `what` is what the job waits for, in words. Returns an End once the wait
        is past its limit, a Say early in a wait and when what it waits for changes, or None."""
        if running:
            self.since = self.said = self.waits = self.tick = None
            self.spared = 0.0
            return None
        if self.since is None:
            self.since = now
        waited = now - self.since
        counted, spared = self.counted(now)
        if counted > self.limit:
            return End(
                "the job waited %.0f s with nothing running%s, past its wait limit of "
                "%g s: it was waiting for %s" % (counted, self.more(), self.limit, what)
            )
        if waited >= self.say_after and self.said != what:
            self.said = what
            return Say(
                "drover: waiting for %s (%.0f s so far; %s)"
                % (
                    what,
                    waited,
                    "the job has no wait limit"
                    if self.limit == float("inf")
                    else "the default wait limit leaves this wait out"
                    if spared
                    else "the wait limit is %g s" % self.limit,
                )
            )
        return None


class Pulse:
    """What a look at Warden's silence asks the runner to do."""

    def __init__(self):
        self.gap = 0.0  # Drover itself did not run for so long: shift what it times
        self.hold = 0.0  # seconds to leave out of the wait clock
        self.ping = None  # the key of a ping to send
        self.say = None  # a line for the job's output
        self.end = None  # why the job is ended: Warden is taken as lost


class Silence:
    """Warden's silence (design-server 8.1): a ping every `every` seconds, a line after `say`
    seconds without a word from Warden, the job's end after `end` seconds. Looked at from the
    main loop when everything Warden has sent was read, so that Drover's own delay is not taken
    for Warden's. A gap in Drover's own clock above `gap` (a debugger, sleep and resume) begins
    the count anew."""

    def __init__(self, every, say, end, gap):
        self.every, self.say_after, self.end_after, self.gap = every, say, end, gap
        self.heard = self.pinged = self.tick = None
        self.pings = 0
        self.silent = False  # Warden has been said to be silent, and has not answered

    def start(self, now):
        self.heard = self.pinged = self.tick = now

    def heard_at(self, now):
        """Warden has sent something. Returns a Say if it had been said to be silent."""
        out = None
        if self.silent:
            self.silent = False
            out = Say("drover: Warden answers again, after %.0f s" % (now - self.heard))
        self.heard = now
        return out

    def next_ping(self):
        return self.pinged + self.every

    def look(self, now):
        out = Pulse()
        step, self.tick = now - self.tick, now
        if step > self.gap:
            self.heard = now
            out.gap = out.hold = step
        elif self.silent:
            out.hold = step
        if now - self.pinged >= self.every:
            self.pinged, self.pings = now, self.pings + 1
            out.ping = "p%d" % self.pings
        quiet = now - self.heard
        if quiet > self.end_after:
            out.end = (
                "Warden answered nothing for %.0f s, with its pipe whole: past the %g s "
                "that a silent Warden is waited for" % (quiet, self.end_after)
            )
            return out
        if quiet > self.say_after and not self.silent:
            self.silent = True
            out.hold += quiet
            out.say = (
                "drover: Warden has answered nothing for %.0f s. What runs goes on, "
                "nothing new starts, and the job is ended if Warden stays silent for "
                "%g s" % (quiet, self.end_after)
            )
        return out


class Stuck:
    """The cycle check's word (design-server 5): `stuck` once nothing of the job has run and
    nothing of it could start but by the grant of a unit on offer for `after` seconds, and
    `unstuck` when that is over."""

    def __init__(self, after):
        self.after = after
        self.since = None
        self.said = False

    def look(self, now, idle):
        """Returns "stuck", "unstuck", or None."""
        if not idle:
            self.since = None
            if self.said:
                self.said = False
                return "unstuck"
            return None
        if self.since is None:
            self.since = now
        elif not self.said and now - self.since >= self.after:
            self.said = True
            return "stuck"
        return None
