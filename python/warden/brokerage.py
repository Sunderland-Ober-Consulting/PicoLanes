"""The brokerage of desktops, slots and ports in Warden's messages (spec/broker.md section 8).

The broker, a process of its own, has the pool. Warden is a client of it, by one link, and keeps
nothing that a lease hangs on: each is taken for the process that asks, by its number, which the
broker then watches. So leases outlive a swap of Wardens, and a Warden that is lost.

The link is two threads', begun when the first asks: one that connects, starts a broker where none
runs, and writes; one that reads. What they find they post to Warden's loop, as a `Told`. Nothing
here holds a lane, and dispatch knows nothing of it.
"""

import itertools
import os
import queue
import threading
import traceback

from lanebase import installed

BEGIN = "begin"  # not a message: Warden has begun, and the broker is to be there

KEEPER = "warden"  # by this name any Warden has a word on the leases of another
NEEDS = {"keeper", "ports"}  # what a broker has to say in `hello` that it can


class Unable(Exception):
    """Why the broker cannot be asked: `code` and words for a person."""

    def __init__(self, code, why):
        super().__init__(why)
        self.code = code


class Told:
    """What the broker answered to `msg`, for the loop: `answer` is the message to send. `lost`
    stands for the end of a broker, with no answer."""

    def __init__(self, answer=None, pid=None, lost=False):
        self.answer, self.pid, self.lost = answer, pid, lost


def kept_with(pipe):
    """Whether the Warden on `pipe` has the broker started as it starts itself (the owner,
    2027-01-01): the machine's, and no test's or trial's. A test that stands in for the usual pipe
    has the name of a user that is none (`lanebase.user`)."""
    return installed.usual(pipe) and not os.environ.get("LANES_TEST_USER")


class Brokerage:
    """`post((conn, Told))` hands the loop what was found, and `conns()` gives Warden's connections.
    `pipe` and `options` are the broker's; a test gives its own."""

    def __init__(self, post, conns, say, pipe=None, options=()):
        self.post, self.conns, self.say = post, conns, say
        self.pipe, self.options = pipe, list(options)
        self.q = queue.Queue()  # (conn, message, process) for the thread that writes
        self.thread = None
        self.leased = {}  # the loop's: lease -> the connection that asked, while it is open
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
            return
        answer, there = told.answer, self.conns().waiting(conn) is not None
        if answer["t"] == "leased":
            if there:
                self.leased[answer["lease"]] = conn
            else:  # it waited, and its connection has closed: nobody knows of this lease
                self.ask(None, {"t": "release", "lease": answer["lease"]}, told.pid)
        elif answer["t"] == "released":
            self.leased.pop(answer["lease"], None)
        if there:
            self.conns().send(conn, answer)

    def gone(self, conn):
        """A connection has closed. Its leases stay: its process keeps them."""
        self.leased = {n: c for n, c in self.leased.items() if c is not conn}

    def close(self):
        """Let go of the link. The broker goes on, and so do the leases; who waits is dropped."""
        self.closing = True
        if self.thread is not None:
            self.q.put(None)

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
        link = self._linked(start=kind in ("lease", BEGIN))
        if kind == BEGIN:
            gives = "" if NEEDS <= link.can else ", which gives no leases through Warden"
            self.say("warden: the broker is %s, process %s%s" % (link.version, link.pid, gives))
            return
        if kind == "leases":
            if link is None:
                self._post(conn, msg, {"t": "leases", "broker": None})
                return
            request = {"op": "status"}
        elif link is None:
            raise Unable("no-lease", "no broker runs, and so there is no lease")
        elif not NEEDS <= link.can:
            raise Unable(
                "broker",
                "the broker that runs, %s, process %s, gives no leases through Warden. It goes on "
                "for who asks it by its own protocol" % (link.version, link.pid),
            )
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

    def _linked(self, start):
        """The link, made anew if there is none; None if no broker runs and none is to be started.
        Raises Unable."""
        from broker import client, options
        from broker.start import start as start_broker

        if self.link is not None and not self.link.lost:
            return self.link
        # LANES_TEST_BROKER stands in for the usual pipe, for tests of a run alone.
        pipe = self.pipe or os.environ.get("LANES_TEST_BROKER") or options.usual_pipe()
        try:
            try:
                link = client.Link(pipe)
            except FileNotFoundError:
                if not start:
                    return None
                warned = []
                words = options.words_of(options.options(["--pipe", pipe, *self.options]))
                usual = pipe.lower() == options.usual_pipe().lower()
                ok = start_broker(pipe, words, usual, lambda text: None, warned.append)
                for text in warned:
                    self.say("warden: the broker: " + text)
                if not ok:
                    raise Unable("broker", "; ".join(warned)) from None
                self.say("warden: started the broker, on %s" % pipe)
                link = client.Link(pipe)
            link.send({"op": "hello", "client": "Warden", "keeper": KEEPER})
            hello = link.reply(10000)
        except (OSError, client.Mute) as e:
            raise Unable("broker", "the broker does not answer: %s" % e) from e
        if not hello or not hello.get("ok") or hello.get("protocol") != 1:
            link.free()
            raise Unable("broker", "the broker does not answer as one")
        link.can, link.pid = set(hello.get("can") or ()), hello.get("pid")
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
                    self._answer(*asked, reply)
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

    def _answer(self, conn, msg, pid, reply):
        if not reply["ok"]:
            self._no(conn, msg, reply["error"], reply["message"])
        elif msg["t"] == "lease":
            lease = {f: reply[f] for f in ("lease", "slot", "desktop")}
            ports = reply.get("ports") or []
            self._post(conn, msg, dict({"t": "leased"}, **lease, ports=ports), pid)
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

    def _post(self, conn, msg, answer, pid=None):
        if "k" in msg:
            answer["k"] = msg["k"]
        self.post((conn, Told(answer, pid)))
