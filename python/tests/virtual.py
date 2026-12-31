"""Warden on a set clock (the review of 0.17.2, TE4; the owner, 2026-12-14: "A: Warden first").

A `Virtual` is Warden's own server with no pipe, no thread and no process of a job: its time
passes only when the test moves it (`warden.clock.SetClock`), its clients are `Client`s that
the test speaks for, and a job's process is a `Proc` that the test says has exited. Each
message is handled as the real loop handles it, and each is followed by one pass (`_tick`),
as the loop makes one after what came at once. `run(seconds)` moves the clock in passes of
the loop's own tick.

What it is for: Warden's decisions over time (silence, a lost job's grace, the wait limits,
a client that does not read, the monitors' batches, the record's moments), deterministic and
in a fraction of a second. What it is not for: processes, pipes, services' programs,
spinners, ninja, Drover's own behaviour; the tests of those run the real thing."""

import os
import queue
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from warden import PROTOCOL, messages  # noqa: E402
from warden import server as serving  # noqa: E402
from warden.clock import SetClock  # noqa: E402
from warden.connections import Connections  # noqa: E402
from warden.dispatch import Settings  # noqa: E402


class Proc:
    """A job's process, as the test has it: running until `exit` is called or Warden ends it."""

    def __init__(self, pid):
        self.pid = pid
        self.exited = False
        self.ended = None  # the exit code Warden ended it with, if it did
        self.closed = False

    def exit(self):
        self.exited = True


class Procs:
    """The fakes for `warden.procs.Processes`: no real process is opened or ended."""

    def __init__(self):
        self.by_pid = {}
        self.made = {}  # pid -> when it was made, if the test says

    def open(self, pid):
        return self.by_pid.setdefault(pid, Proc(pid))

    def began(self, pid):
        return self.made.get(pid)

    def exited(self, handle):
        return handle.exited

    def end(self, handle, code):
        handle.ended, handle.exited = code, True
        return True

    def close(self, handle):
        handle.closed = True


class Client:
    """One connection, which the test speaks for. `got` is every message Warden sent it that
    it has read, in order. While it does not read (`reading = False`), what is sent waits."""

    def __init__(self, name):
        self.name = name
        self.got = []
        self.closed = False

    def close(self):
        self.closed = True

    def last(self, t):
        """The last message of type `t` it has read, or None."""
        for msg in reversed(self.got):
            if msg.get("t") == t:
                return msg
        return None

    def all(self, t):
        return [m for m in self.got if m.get("t") == t]

    def __repr__(self):
        return self.name


class Outbox:
    """What waits to be read by one client: the real outbox's measure of a write that stands
    still, on the set clock."""

    def __init__(self, client, clock):
        self.conn, self.clock = client, clock
        self.q = queue.Queue()
        self.since = None
        self.shown = False
        self.reading = True

    def put(self, obj):
        if self.reading:
            self.conn.got.append(obj)
        else:
            if self.since is None:
                self.since = self.clock.now()
            self.q.put(obj)

    def read(self):
        """The client reads again: what waited is read, in order."""
        self.reading = True
        while not self.q.empty():
            self.conn.got.append(self.q.get())
        self.since = None

    def stuck(self):
        return 0.0 if self.since is None else self.clock.now() - self.since

    def waiting(self):
        return self.q.qsize()

    def clear(self):
        while not self.q.empty():
            self.q.get()


class Conns(Connections):
    """The real connections' rules (`look`, for a client that does not read) over `Outbox`es."""

    def __init__(self, say, clock):
        super().__init__(None, None, say, clock)

    def add(self, client):
        with self._lock:
            self._out[client] = Outbox(client, self.clock)

    def send(self, conn, obj, keep=False):
        out = self._outbox(conn)
        if out is not None:
            out.put(obj)

    def drop(self, conn):
        with self._lock:
            self._out.pop(conn, None)

    def open(self):
        pass

    def accept(self):
        pass

    def stop_listening(self):
        pass

    def close(self):
        with self._lock:
            outs, self._out = list(self._out.values()), {}
        for out in outs:
            out.conn.close()


class Virtual(serving.Server):
    """Warden's server on a set clock. `budget` and the other settings are as `Settings`
    takes them; `grace`, `silence`, `keep` and the rest as `Server` does."""

    def __init__(self, budget=4, settings=None, **kw):
        self.lines = []  # what Warden said, as said
        self.root_dir = tempfile.mkdtemp(prefix="warden-virtual-")
        self.n_pid = 0
        super().__init__(
            pipe=r"\\.\pipe\warden.virtual-%d" % os.getpid(),
            settings=settings or Settings(budget=budget),
            say=self.lines.append,
            root=os.path.join(self.root_dir, "lt"),
            clock=SetClock(),
            procs=Procs(),
            **kw,
        )
        self.conns = Conns(lambda text: self.say(text), self.clock)
        self.monitors.conns = self.answers.conns = self.conns
        if self.causes is not None:  # no real process is looked at, unless a test says so
            self.causes.table, self.causes.claude = dict, lambda table: {}
            self.causes.interrupts = lambda: None
            self.causes.threaded = False
        os.makedirs(self.root, exist_ok=True)

    # ---------------------------------------------------------------- time

    def run(self, seconds, step=serving.TICK):
        """Let `seconds` pass, in passes of the loop."""
        end = self.clock.now() + seconds
        while self.clock.now() + 1e-9 < end:
            self.clock.step(min(step, end - self.clock.now()))
            self._drain()
            self._tick()

    def now(self):
        return self.clock.now()

    # ---------------------------------------------------------------- clients

    def connect(self, name="c"):
        client = Client(name)
        self.conns.add(client)
        return client

    def say_to(self, client, **msg):
        """`client` sends `msg`; it is handled as the loop handles one, then a pass."""
        self._handle(client, msg)
        self._drain()
        self._tick()

    def lose(self, client):
        """The client's connection ends, with no `bye`."""
        self.conns.drop(client)
        self._handle(client, None)
        self._tick()

    def _handle(self, conn, msg):
        try:
            self._on(conn, msg)
        except Exception:
            if conn is None or not isinstance(msg, (dict, messages.Unreadable)):
                raise
            self._fault(conn, msg)

    def _drain(self):
        """What Warden's own threads posted to its loop (an answer worked out off the loop)."""
        while True:
            try:
                conn, msg = self.q.get_nowait()
            except queue.Empty:
                return
            self._handle(conn, msg)

    def history(self, client, what="units", start=None, end=None, step=None, within=10.0):
        """Ask what ran, as `drover.monitor.history` does, and join the parts. A `lanes`
        answer is worked out on a thread of Warden's: this waits for it, in real time, with the
        clock standing still. Warden's `no`, if it refuses; None if no answer comes."""
        ask = {"t": "history", "key": "h", "what": what}
        ask.update(
            {k: v for k, v in (("from", start), ("to", end), ("step", step)) if v is not None}
        )
        seen = len(client.got)
        self.say_to(client, **ask)
        out, deadline = None, time.monotonic() + within
        while True:
            for part in client.got[seen:]:
                if part.get("t") == "no" and part.get("key") == "h":
                    return part
                if part.get("t") != "history" or part.get("key") != "h":
                    continue
                part = dict(part)
                if out is None:
                    out = part
                else:
                    out["units"] += part.get("units") or []
                if not part.pop("more", False):
                    out.pop("more", None)
                    return out
            seen = len(client.got)
            if time.monotonic() > deadline:
                return None
            time.sleep(0.002)
            self._drain()
            self._tick()

    def stop_reading(self, client):
        self.conns._outbox(client).reading = False

    def read(self, client):
        self.conns._outbox(client).read()

    def job(self, name="a", project="p", resources=(), **more):
        """A Drover that connects and says `hello`, with a process of its own. Returns its
        client and its `Proc`."""
        self.n_pid += 1
        pid = 100000 + self.n_pid
        client = self.connect(name)
        hello = dict(
            {
                "t": "hello",
                "v": PROTOCOL,
                "pid": pid,
                "job": {"project": project, "job": name, "pid": pid},
                "resources": list(resources),
                "cwd": self.root_dir,
            },
            **more,
        )
        self.say_to(client, **hello)
        return client, self.procs.by_pid.get(pid)

    def said(self, text):
        """The lines Warden said that hold `text`."""
        return [line for line in self.lines if text in line]

    def close(self):
        self.stop()
        shutil.rmtree(self.root_dir, ignore_errors=True)
