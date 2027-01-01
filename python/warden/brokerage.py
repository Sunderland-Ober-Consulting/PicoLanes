"""The brokerage of desktops, slots and ports in Warden's messages (spec/broker.md section 8).

The broker, a process of its own, has the pool. Warden is a client of it, by one link, and keeps
nothing that a lease of our own broker hangs on: each is taken for the process that asks, by its
number, which the broker then watches. So leases outlive a swap of Wardens, and a Warden that is
lost.

**Any broker that serves the pipe is used,** ours or another program's, such as `tblaunch`'s (the
owner, 2027-01-01). One that cannot take a lease for another process, by its `can`, gives it to
Warden's connection: Warden then watches the process that asked, and releases the lease as that
ends (`Kept`).

The link is two threads', begun when the first asks: one that connects, starts a broker where none
runs, and writes; one that reads. What they find they post to Warden's loop, as a `Told`. Nothing
here holds a lane, and dispatch knows nothing of it.
"""

import itertools
import os
import queue
import threading
import time
import traceback

from lanebase import VERSION, installed, release_key, win

# Not messages: Warden has begun, and the broker is to be there; Warden leaves.
BEGIN, LEAVES = "begin", "leaves"

KEEPER = "warden"  # by this name any Warden has a word on the leases of another
NEEDS = {"keeper", "ports"}  # what a broker that takes leases for others says that it can
RENEW = 5  # times an older broker of ours is asked to stop, a second apart
LEAVE = 3.0  # seconds a Warden that leaves gives another program's broker to take its word


class Unable(Exception):
    """Why the broker cannot be asked: `code` and words for a person."""

    def __init__(self, code, why):
        super().__init__(why)
        self.code = code


class Told:
    """What the broker answered to `msg`, for the loop: `answer` is the message to send. `lost`
    stands for the end of a broker, with no answer."""

    def __init__(self, answer=None, pid=None, lost=False, plain=False):
        self.answer, self.pid, self.lost = answer, pid, lost
        self.plain = plain  # of a lease: the broker gave it to Warden's connection


def kept_with(pipe):
    """Whether the Warden on `pipe` has the broker started as it starts itself (the owner,
    2027-01-01): the machine's, and no test's or trial's. A test that stands in for the usual pipe
    has the name of a user that is none (`lanebase.user`)."""
    return installed.usual(pipe) and not os.environ.get("LANES_TEST_USER")


class Kept:
    """A lease that a broker gave to Warden's connection, and the process that asked for it."""

    def __init__(self, pid):
        self.pid, self.process, self.going = pid, win.open_process(pid), False

    def over(self):
        return self.process is None or win.exited(self.process)

    def close(self):
        if self.process is not None:
            win.close_handle(self.process)


class Brokerage:
    """`post((conn, Told))` hands the loop what was found, and `conns()` gives Warden's connections.
    `pipe` and `options` are the broker's; a test gives its own."""

    def __init__(self, post, conns, say, pipe=None, options=()):
        self.post, self.conns, self.say = post, conns, say
        self.pipe, self.options = pipe, list(options)
        self.q = queue.Queue()  # (conn, message, process) for the thread that writes
        self.thread = None
        self.leased = {}  # the loop's: lease -> the connection that asked, while it is open
        self.kept = {}  # the loop's: lease -> Kept, of a broker that keeps none for others
        self.link = None  # the writer's
        self.numbers = itertools.count(1)
        self.closing = False

    # ------------------------------------------------------------ in Warden's loop

    def begin(self):
        """Have the broker there before anybody asks: a job's own way to start one could start
        another program. Warden waits for nothing, and a broker that is there already stays."""
        self.ask(None, {"t": BEGIN}, os.getpid())

    def ask(self, conn, msg, pid):
        """`lease`, `hold`, `release` or `leases`, said by process `pid`."""
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="brokerage", daemon=True)
            self.thread.start()
        self.q.put((conn, msg, pid))

    def told(self, conn, told):
        """Send what was found."""
        if told.lost:
            for lease, asker in self.leased.items():
                self.conns().send(asker, {"t": "unleased", "lease": lease})
            self.leased = {}
            self._forget(*self.kept)
            return
        answer, there = told.answer, self.conns().waiting(conn) is not None
        if answer["t"] == "leased":
            if told.plain:
                self.kept[answer["lease"]] = Kept(told.pid)
            if there:
                self.leased[answer["lease"]] = conn
            else:  # it waited, and its connection has closed: nobody knows of this lease
                self.ask(None, {"t": "release", "lease": answer["lease"]}, told.pid)
        elif answer["t"] == "released":
            self.leased.pop(answer["lease"], None)
            self._forget(answer["lease"])
        if there:
            self.conns().send(conn, answer)

    def gone(self, conn):
        """A connection has closed. Its leases stay: its process keeps them."""
        self.leased = {n: c for n, c in self.leased.items() if c is not conn}

    def look(self):
        """Release what was kept for a process that has ended. Called in every pass of the loop."""
        for lease, kept in self.kept.items():
            if not kept.going and kept.over():
                kept.going = True
                self.ask(None, {"t": "release", "lease": lease}, kept.pid)

    def _forget(self, *leases):
        for lease in leases:
            kept = self.kept.pop(lease, None)
            if kept:
                kept.close()

    def close(self):
        """Let go of the link. The broker goes on, and so do the leases; who waits is dropped. What
        is kept by this Warden's connection is given to the processes themselves: another Warden has
        no word on it, and it ends with them."""
        if self.closing:
            return
        self.closing = True
        if self.thread is not None:
            mine = [(n, k.pid) for n, k in self.kept.items() if k.pid != os.getpid()]
            if mine:
                self.q.put((None, {"t": LEAVES, "leases": mine}, os.getpid()))
            self.q.put(None)
            if mine:
                self.thread.join(LEAVE + 1)

    # ------------------------------------------------------------ the thread that writes

    def _run(self):
        while True:
            item = self.q.get()
            if item is None:
                if self.link is not None:
                    self.link.close()
                return
            conn, msg, pid = item
            try:
                self._pass_on(conn, msg, pid)
            except Unable as e:
                if msg["t"] == BEGIN:
                    self.say("warden: there is no broker: %s" % e)
                self._no(conn, msg, e.code, str(e))
            except Exception:
                self.say("warden: FAULT in asking the broker: %s" % traceback.format_exc().rstrip())
                self._no(conn, msg, "broker", "Warden could not ask the broker")

    def _pass_on(self, conn, msg, pid):
        kind = msg["t"]
        if pid is None:
            raise Unable("no-process", "Windows does not say which process asks")
        link = self._linked(start=kind in ("lease", BEGIN), renew=kind == BEGIN)
        if kind == BEGIN:
            whose = "" if link.full else ", another program's, and is used"
            self.say("warden: the broker is %s, process %s%s" % (link.version, link.pid, whose))
            return
        if kind == LEAVES:
            self._leave(link, msg["leases"])
            return
        if kind == "leases":
            if link is None:
                self._post(conn, msg, {"t": "leases", "broker": None})
                return
            request = {"op": "status"}
        elif link is None:
            raise Unable("no-lease", "no broker runs, and so there is no lease")
        elif not link.full:
            request = self._plain(link, msg, pid)
        elif kind == "lease":
            request = {
                "op": "lease",
                "ports": msg.get("ports") or 0,
                "tag": msg.get("tag") or "",
                "wait": bool(msg.get("wait")),
                "for": pid,
            }
        else:
            request = {"op": kind, "lease": msg["lease"], "for": pid}
            if kind == "hold":
                request["pid"] = msg["pid"]
        number = next(self.numbers)
        link.asked[number] = conn, msg, pid
        try:
            link.send(dict(request, id=number))
        except OSError:
            link.close()
            if link.asked.pop(number, None):  # else the thread that reads has said so
                raise Unable("broker", "the broker was lost") from None

    def _plain(self, link, msg, pid):
        """The request to a broker that has the protocol as it first was. Raises Unable."""
        if msg["t"] == "lease":
            ports = msg.get("ports") or 0
            if ports > 1:
                raise Unable(
                    "no-port",
                    "the broker that runs, %s, process %s, gives a lease one port at most, and %d "
                    "were asked for" % (link.version, link.pid, ports),
                )
            tag, wait = msg.get("tag") or "", bool(msg.get("wait"))
            return {"op": "lease", "port": ports == 1, "tag": tag, "wait": wait}
        kept = self.kept.get(msg["lease"])
        if kept is None:
            raise Unable("no-lease", "no lease %d was taken through this Warden" % msg["lease"])
        if kept.pid != pid:
            raise Unable("not-yours", "another process took lease %d" % msg["lease"])
        return {"op": msg["t"], "lease": msg["lease"], "pid": msg.get("pid")}

    def _leave(self, link, leases):
        if link is None:
            return
        for lease, pid in leases:
            number = next(self.numbers)
            link.asked[number] = None, {"t": "hold", "lease": lease}, pid
            link.send({"op": "hold", "lease": lease, "pid": pid, "id": number})
        until = time.monotonic() + LEAVE
        while link.asked and not link.lost and time.monotonic() < until:
            time.sleep(0.02)

    def _older(self, hello, usual):
        """The release of a broker of ours that is older than the one that would be started, or
        None: a newer one, another program's, or one that does not know how to stop if idle."""
        from broker.answers import OURS

        said = str(hello.get("version"))
        release = said[len(OURS) :] if said.startswith(OURS) else None
        newest = installed.newest_broker(usual)
        ours = release_key(newest[0] if newest else VERSION)
        known = release_key(release)
        return release if known and known < ours and "idle" in (hello.get("can") or ()) else None

    def _renewed(self, link, pipe, release):
        """Have an older broker stop if nobody uses it (the owner, 2027-01-01). It decides that
        itself, in one step, so that no lease is lost. True once it has gone."""
        from broker import client

        link.send({"op": "status"})
        status = link.reply(10000) or {}
        busy = status.get("leases") or status.get("waiting")
        for n in range(0 if busy else RENEW):
            if n:
                time.sleep(1.0)  # the Warden before this one may be connected still
            link.send({"op": "stop", "idle": True})
            if (link.reply(10000) or {}).get("ok"):
                until = time.monotonic() + 10
                while client.serves(pipe) and time.monotonic() < until:
                    time.sleep(0.02)
                self.say("warden: the broker was of release %s and idle, and has stopped" % release)
                return True
        self.say("warden: the broker is of release %s, and stays, since it is in use" % release)
        return False

    def _linked(self, start, renew=False):
        """The link, made anew if there is none; None if no broker runs and none is to be started.
        Raises Unable."""
        from broker import client, options
        from broker.start import start as start_broker

        if self.link is not None and not self.link.lost:
            return self.link
        # LANES_TEST_BROKER stands in for the usual pipe, for tests of a run alone.
        pipe = self.pipe or os.environ.get("LANES_TEST_BROKER") or options.usual_pipe()
        usual = pipe.lower() == options.usual_pipe().lower()
        try:
            try:
                link = client.Link(pipe)
            except FileNotFoundError:
                if not start:
                    return None
                warned = []
                words = options.words_of(options.options(["--pipe", pipe, *self.options]))
                ok = start_broker(pipe, words, usual, lambda text: None, warned.append)
                for text in warned:
                    self.say("warden: the broker: " + text)
                if not ok:
                    raise Unable("broker", "; ".join(warned)) from None
                self.say("warden: started the broker, on %s" % pipe)
                link = client.Link(pipe)
            link.send({"op": "hello", "client": "Warden", "keeper": KEEPER})
            hello = link.reply(10000)
            older = self._older(hello or {}, usual) if renew else None
            if older and self._renewed(link, pipe, older):
                link.free()
                return self._linked(start)
        except (OSError, client.Mute) as e:
            raise Unable("broker", "the broker does not answer: %s" % e) from e
        if not hello or not hello.get("ok") or hello.get("protocol") != 1:
            link.free()
            raise Unable("broker", "the broker does not answer as one")
        link.full = NEEDS <= set(hello.get("can") or ())
        link.pid = hello.get("pid")
        link.version = hello.get("version")
        link.asked, link.lost = {}, False  # asked: number -> (conn, message, process)
        self.link = link
        threading.Thread(target=self._read, args=(link,), name="broker", daemon=True).start()
        return link

    # ------------------------------------------------------------ the thread that reads

    def _read(self, link):
        try:
            while (reply := link.reply()) is not None:
                asked = link.asked.pop(reply.get("id"), None)
                if asked:
                    self._answer(link, *asked, reply)
        except Exception:
            self.say("warden: FAULT in reading the broker: %s" % traceback.format_exc().rstrip())
        link.lost = True
        link.free()
        if self.closing:
            return
        while link.asked:
            _, (conn, msg, _) = link.asked.popitem()
            self._no(conn, msg, "broker", "the broker was lost")
        self.say("warden: the broker, process %s, has gone, and its leases with it" % link.pid)
        self.post((None, Told(lost=True)))

    def _answer(self, link, conn, msg, pid, reply):
        if not reply["ok"]:
            self._no(conn, msg, reply["error"], reply["message"])
        elif msg["t"] == "lease":
            lease = {f: reply[f] for f in ("lease", "slot", "desktop")}
            ports = reply.get("ports") or [p for p in (reply.get("port"),) if p]
            answer = dict({"t": "leased"}, **lease, ports=ports)
            self._post(conn, msg, answer, pid, plain=not link.full)
        elif msg["t"] == "leases":
            fields = ("broker", "connections", "slots", "leases", "waiting")
            self._post(conn, msg, dict({"t": "leases"}, **{f: reply[f] for f in fields}))
        else:
            word = "held" if msg["t"] == "hold" else "released"
            self._post(conn, msg, {"t": word, "lease": msg["lease"]})

    def _no(self, conn, msg, code, why):
        answer = {"t": "no", "code": code, "why": why}
        if "lease" in msg:
            answer["lease"] = msg["lease"]
        self._post(conn, msg, answer)

    def _post(self, conn, msg, answer, pid=None, plain=False):
        if "k" in msg:
            answer["k"] = msg["k"]
        self.post((conn, Told(answer, pid, plain=plain)))
