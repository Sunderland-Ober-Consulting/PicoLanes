"""One Warden takes over from another while jobs run (topics/replace-under-jobs.md).

The Warden that runs is W1 here, the one that takes over W2. W2 says `replace` on W1's pipe. W1
grants nothing more, says `moving` to each job and reads each connection to its end; then it gives
W2 the list of its jobs and services (`given`). W2 copies the services' handles, listens on the same
pipe beside W1, and says `taken`; W1 lets go of the services, answers `gone`, closes its history and
exits. Up to `taken` W1 can go back, and has its own jobs come to it as they would to W2.

Each Drover comes again by itself, with a `hello` that has `resume`: the job's id and the grants it
holds. Until every job on the list is back, or its process has gone, nothing is granted.

`Swap` is the server's part of it, on either side; `take_over` is W2's start.
"""

import json
import os
import time

from lanebase import connect

from . import VERSION

LEAVE = 5.0  # seconds the Drovers have to close their connections before the list is given
TAKE = 10.0  # seconds W2 has to take what it was given before W1 goes back
ANSWER = 20.0  # seconds W2 waits for each answer of W1's: longer than W1 takes to give up
NAMED = 5  # the most jobs that are named in a line
# The least time the jobs have to come back, whatever `grace` is: a grace of 0, which the settings
# allow, would end them at the first look (the review of 0.29.0, WK-2).
COME = 30.0
# Seconds W2 waits to see W1's process end, once W1's link has ended with no `gone`: a process
# that dies may be seen to close its link a moment before it is seen to end (WK-6).
DIED = 2.0


def _names(jobs):
    out = ", ".join("%s (%s)" % (j.id, j.name) for j in jobs[:NAMED])
    return out + (" and %d more" % (len(jobs) - NAMED) if len(jobs) > NAMED else "")


class Swap:
    def __init__(self, server):
        self.server = server
        # As W1: the connection of the Warden that takes over, since when, and what it was given.
        self.to = None
        self.since = None
        self.given = None
        self.late = []  # [(connection, message)] of those who came meanwhile, in order
        self.over = False  # the other has taken everything: this one leaves
        # As W2, or as W1 gone back: job id -> what the list says of it and its process's handle.
        self.expected = {}
        self.until = None  # when those that are not back are ended
        self.began = None
        self.came = 0
        self.whole = lambda: None  # called once every job is back, or has gone

    # ------------------------------------------------------------------ W1

    def why_not(self):
        """Why no other Warden can take over now, or None."""
        s = self.server
        if s.draining:
            return "it is stopping"
        if self.to is not None:
            return "another Warden is taking over from it already"
        if self.expected:
            return "it waits for %d job(s) to come back from a swap" % len(self.expected)
        old = [j for j in s.jobs.values() if j.connected and not j.moves]
        if old:
            return (
                "a Drover of a release before swaps cannot move to another Warden, and %d job(s) "
                "run under one: %s" % (len(old), _names(old))
            )
        gone = [j for j in s.jobs.values() if not j.connected]
        if gone:
            return "%d job(s) have lost their connection: %s" % (len(gone), _names(gone))
        services = s.services.unsettled()
        if services:
            return "a service starts or stops: %s" % ", ".join(services)
        if s.d.load_taken():
            return "system load is held by %s" % (", ".join(s._load_holders()) or "a job")
        return None

    def asked(self, conn, msg):
        """`replace`: with `ask`, whether it could be; without, it begins."""
        s = self.server
        why = self.why_not()
        if why:
            s._send(conn, {"t": "no", "why": why, "waits": len(self.expected)})
            return
        if msg.get("ask"):
            s._send(conn, {"t": "can", "jobs": len(s.jobs), "pid": os.getpid()})
            return
        self.to, self.since, self.given = conn, s.now(), None
        s.say(
            "warden: release %s, process %s, takes over: %d job(s) move to it"
            % (msg.get("release"), msg.get("pid"), len(s.jobs))
        )
        for job in s.jobs.values():
            s._send(job.conn, {"t": "moving"})

    def holds(self, conn, msg):
        """While W1 gives, whether this message waits: whoever comes now is told nothing, and is
        heard if W1 goes back. A connection that has said `hello` so has all it says after it
        kept too. Not a question about the state, nor a ping."""
        if self.to is None or conn is self.to or conn in self.server.by_conn:
            return False
        if msg.get("t") in ("watch", "ping") and not any(c is conn for c, _ in self.late):
            return False
        self.late.append((conn, msg))
        return True

    def closed(self, conn):
        """A connection has ended. True if that is the swap's, and no job's loss."""
        self.late = [x for x in self.late if x[0] is not conn]
        if self.to is None:
            return False
        if conn is self.to:
            self.back("the Warden that was to take over has gone")
            return True
        job = self.server.by_conn.pop(conn, None)
        if job is not None:
            job.connected = False  # its Drover has read `moving`, and all it said before is read
        return True

    def said(self, conn, msg):
        """W2's word: it has taken everything, or cannot."""
        if conn is not self.to or self.given is None:
            return
        if msg.get("t") != "taken":
            self.back("the other Warden cannot take over: %s" % msg.get("why"))
            return
        s = self.server
        s.services.let_go()
        s._send(conn, {"t": "gone"})
        self.over = True
        s.say(
            "warden: process %d has given its %d job(s) to another Warden, and leaves"
            % (os.getpid(), len(self.given["jobs"]))
        )

    def _roster(self):
        """The jobs that have begun, for whoever waits for them. One that waits to begin holds
        nothing, and says `hello` anew."""
        s = self.server
        return [
            {
                "id": j.id,
                "name": j.name,
                "pid": j.pid,
                "began": s.procs.began(j.pid),
                "temp": j.temp,
            }
            for j in s.jobs.values()
            if j.welcomed
        ]

    def _give(self):
        s = self.server
        for job in list(s.jobs.values()):
            if not job.connected and (job.handle is None or s.procs.exited(job.handle)):
                s._end(job, "exited")
        self.given = {
            "t": "given",
            "pid": os.getpid(),
            "n": s.n,
            "jobs": self._roster(),
            "services": s.services.give(s.now()),
            "options": s.options(),
        }
        self.since = s.now()
        s._send(self.to, self.given)

    def back(self, why):
        """W1 stays after all. What it had of its jobs it forgets, as if it were W2: each Drover
        comes again and says what it holds."""
        s = self.server
        s.say("warden: no other Warden takes over: %s. This one goes on" % why)
        conn, late = self.to, self.late
        roster = self.given["jobs"] if self.given else self._roster()
        self.to, self.given, self.late = None, None, []
        s._drop(conn)
        try:
            conn.close()
        except OSError:
            pass
        users = {key: set(v.users) for key, v in s.services.by_key.items()}
        for job in list(s.jobs.values()):
            if job.connected:
                # It has not read `moving` yet: it is on its way out, and comes again too. Its
                # connection is left for it to close: closed here, `moving` might not be written
                # yet, and a Drover whose connection ends without it has lost its Warden. What it
                # still says there is nobody's: it says what it holds as it comes again.
                s.by_conn.pop(job.conn, None)
                s._drop(job.conn)
            if job.id in s.d.jobs:
                s.d.bye(job.id)
            s._forget(job, "moved")
        listed = {j["id"] for j in roster}
        for key, v in s.services.by_key.items():
            v.users |= users.get(key, set()) & listed
        self.expect(roster)
        for item in late:
            s.q.put(item)

    # ------------------------------------------------------------------ W2, or W1 gone back

    def expect(self, roster):
        """Wait for these jobs: each is to come again, or its process to go. A service's users are
        those on the list: one that waited to begin is not on it, and comes anew under another id
        (the review of 0.29.0, WK-1)."""
        s = self.server
        self.began = s.now()
        self.until, self.came = self.began + self.window(), 0
        listed = {e["id"] for e in roster}
        for v in s.services.by_key.values():
            v.users &= listed
        for e in roster:
            e = dict(e, handle=s.procs.open(e["pid"]))
            began = s.procs.began(e["pid"])
            if began != e["began"] and e["handle"] is not None:
                s.procs.close(e["handle"])  # another process has its number by now
                e["handle"] = None
            self.expected[e["id"]] = e
        self.look()

    def window(self):
        """How long the jobs on the list have to come back: the grace, and `COME` at least."""
        return max(self.server.grace, COME)

    def _without(self, e, how):
        """A job on the list does not come: what it held is free."""
        s = self.server
        del self.expected[e["id"]]
        s.say("warden: %s (%s) %s; what it held is free" % (e["id"], e["name"], how))
        s.services.leave(e["id"], s.now())
        if e["temp"]:
            s.folders.later(e["temp"], e["handle"], s.now())
        elif e["handle"] is not None:
            s.procs.close(e["handle"])

    def take(self, ident, pid):
        """The list's entry for a job that has come again, or None if it is not waited for."""
        e = self.expected.get(ident)
        if e is None or e["pid"] != pid:
            return None
        del self.expected[ident]
        self.came += 1
        return e

    def look(self):
        """A look at the jobs that are waited for, and whether there is none any more. In what
        order they came is nothing: each has its age, and Warden goes by that."""
        s = self.server
        if self.began is None:
            return
        for e in list(self.expected.values()):
            if e["handle"] is None or s.procs.exited(e["handle"]):
                self._without(e, "has exited and did not come back")
            elif s.now() >= self.until:
                from .server import ENDED

                ended = s.procs.end(e["handle"], ENDED)
                self._without(
                    e,
                    "did not come back within %g s, and its process %s %s"
                    % (self.window(), e["pid"], "was ended" if ended else "could not be ended"),
                )
        if not self.expected:
            s.say(
                "warden: %d job(s) are back, %.1f s after the swap: grants go on"
                % (self.came, s.now() - self.began)
            )
            self.began = None
            self.whole()

    def tick(self):
        """The server's look at the clock. True if it is to do nothing else in this pass."""
        if self.over:
            return True
        if self.to is None:
            return False
        waited = self.server.now() - self.since
        if self.given is None:
            if waited >= LEAVE or not any(j.connected for j in self.server.jobs.values()):
                self._give()
        elif waited >= TAKE:
            self.back("the other Warden said nothing for %g s" % TAKE)
            return False
        return True


# ---------------------------------------------------------------------- W2's start


class Refused(Exception):
    """No swap: W1 goes on."""


def _read(conn, within):
    try:
        if conn.poll(within):
            msg = json.loads(conn.recv_bytes().decode("utf-8"))
            return msg if isinstance(msg, dict) else {}
    except (OSError, EOFError, ValueError):
        return {}
    return {}


def _died(server, handle):
    """Whether W1's process has ended, looked at for up to `DIED` seconds. A W1 that goes back
    lives on; one that has died has gone with its own handles, and W2's are the services' last."""
    if handle is None:
        return False
    until = time.monotonic() + DIED
    while not server.procs.exited(handle):
        if time.monotonic() >= until:
            return False
        time.sleep(0.05)
    return True


def take_over(pipe, make):
    """Take over from the Warden on `pipe`. `make(options)` makes the Server that is to go on from
    it, with W1's own options. Returns it, listening and with all that W1 had, ready to serve; or
    raises Refused, and nothing has changed."""
    try:
        conn = connect(pipe)
    except OSError:
        raise Refused("none is listening on %s" % pipe) from None
    server = None
    w1 = None  # a handle on W1's process, opened while it surely runs (WK-6)
    taken = False
    try:

        def say(msg):
            conn.send_bytes(json.dumps(msg).encode("utf-8"))

        say({"t": "replace", "release": VERSION, "pid": os.getpid()})
        given = _read(conn, ANSWER)
        if given.get("t") != "given":
            raise Refused(given.get("why") or "it did not answer")
        try:
            server = make(given["options"])
            w1 = server.procs.open(given["pid"])
            why = server.services.take(given["services"], given["pid"], server.now())
        except ValueError as e:  # its settings file cannot be used
            why = str(e)
        if why is None:
            try:
                server.conns.open(beside=True)
            except OSError as e:
                why = "the pipe cannot be listened on beside it: %s" % (e.strerror or e)
        if why:
            say({"t": "no", "why": why})
            raise Refused(why)
        taken = True
        say({"t": "taken"})
        if _read(conn, ANSWER).get("t") != "gone":
            raise Refused("it has gone back on it")
        # From here W1 is leaving. Its connection ends once its history is closed.
        _read(conn, ANSWER)
    except (Refused, OSError) as e:
        # A W1 that dies once W2 has taken the services is no W1 going back: their handles
        # went with it, so W2's are the last, and W2 goes on with them (the review of 0.29.0,
        # WK-6). Before, W2 let go of them too, and every service and job was lost.
        if taken and _died(server, w1):
            server.say(
                "warden: process %s died in the swap, after this one had taken what it was "
                "given: this one goes on with its jobs and services" % given["pid"]
            )
        else:
            if server is not None:
                server.conns.stop_listening()
                server.services.let_go()  # both had them: they are W1's alone again
            raise e if isinstance(e, Refused) else Refused("its connection was lost") from None
    finally:
        conn.close()
        if w1 is not None:
            server.procs.close(w1)
    server.n = given["n"]
    server.folders.keep = {os.path.basename(j["temp"]) for j in given["jobs"] if j["temp"]}
    server.start(listening=True)
    server.swap.expect(given["jobs"])
    return server
