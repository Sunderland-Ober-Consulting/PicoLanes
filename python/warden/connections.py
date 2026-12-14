"""Warden's connections (design-server 8.1): the pipe it listens on, a thread that reads each
connection and posts what it read to the loop, and a thread that writes each, so that a client
that does not read never holds Warden up. A client that has read nothing for a while is shown,
and later its connection is closed.

This module decides nothing about jobs: what a connection says is the loop's.
"""

import json
import queue
import threading
from multiprocessing.connection import Listener

from lanebase.awake import now as awake

from . import messages
from .clock import Clock

NOT_READING = 60.0       # seconds a write to a client may stand still before it is shown
NOT_READING_CLOSE = 60.0  # seconds more after which that client's connection is closed
FLUSH = 2.0              # seconds a stopping Warden gives what is still queued to be written


class Kept(bytes):
    """A message that is not dropped when its monitor falls behind."""


class Outbox:
    """What is to be sent on one connection, and the thread that writes it."""

    def __init__(self, conn, clock):
        self.conn, self.clock = conn, clock
        self.q = queue.Queue()       # messages as bytes, in order; None ends the thread
        self.since = None            # when the write now under way began, if one is
        self.shown = False           # it was said not to read
        self.thread = threading.Thread(target=self._write, daemon=True)
        self.thread.start()

    def _write(self):
        while True:
            data = self.q.get()
            if data is None:
                return
            self.since = self.clock.now()
            try:
                self.conn.send_bytes(data)
            except (OSError, ValueError):
                pass                 # its reader will see the end of the connection
            self.since = None

    def stuck(self):
        """Seconds the write under way has stood still: the client is not reading."""
        since = self.since
        return 0.0 if since is None else self.clock.now() - since

    def waiting(self):
        """How many messages are not yet written."""
        return self.q.qsize()

    def clear(self):
        """Drop what is not yet written: for a monitor that fell behind, which is then sent
        one fresh state in its place. An answer about the past stays: no state makes it good."""
        with self.q.mutex:
            kept = [data for data in self.q.queue if isinstance(data, Kept)]
            self.q.queue.clear()
            self.q.queue.extend(kept)


class Connections:
    """`post((conn, msg))` hands the loop what a connection said, parsed, or None at its end;
    `say` writes a line to the log."""

    def __init__(self, pipe, post, say, clock=None):
        self.pipe, self.post, self.say = pipe, post, say
        self.clock = clock or Clock()  # Warden's (`clock.py`)
        self._listener = None
        self._stop = False
        self._conns = set()
        self._out = {}               # connection -> its Outbox, from accept to its end
        self._lock = threading.Lock()

    def open(self):
        """Take the pipe. Raises OSError if another Warden has it."""
        self._listener = Listener(self.pipe, "AF_PIPE")

    def accept(self):
        """From now on, take connections."""
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self._stop:
            try:
                conn = self._listener.accept()
            except OSError:
                return
            with self._lock:
                self._out[conn] = Outbox(conn, self.clock)
            threading.Thread(target=self._read, args=(conn,), daemon=True).start()

    def _read(self, conn):
        self._conns.add(conn)
        while True:
            try:
                data = conn.recv_bytes()
            except (EOFError, OSError):
                self._conns.discard(conn)
                self.post((conn, None))
                return
            # Read here, off the loop; what cannot be read is refused by the loop, for this
            # connection alone (the review of 0.17.2, SE2).
            self.post((conn, messages.parse(data)))

    def send(self, conn, obj, keep=False):
        """Queue a message for a connection. Never blocks: its own thread writes it."""
        data = json.dumps(obj).encode("utf-8")
        if keep:
            data = Kept(data)
        out = self._outbox(conn)
        if out is not None:
            out.q.put(data)

    def drop(self, conn):
        """The connection is over: nothing more is sent on it."""
        with self._lock:
            out = self._out.pop(conn, None)
        if out is not None:
            out.q.put(None)

    def _outbox(self, conn):
        with self._lock:
            return self._out.get(conn)

    def waiting(self, conn):
        """How many messages wait to be written on a connection; None if it is over."""
        out = self._outbox(conn)
        return None if out is None else out.waiting()

    def clear(self, conn):
        """Drop what waits to be written on a connection, but for what is kept."""
        out = self._outbox(conn)
        if out is not None:
            out.clear()

    def stuck(self, conn):
        """Seconds a connection's write has stood still; 0 if it is over."""
        out = self._outbox(conn)
        return out.stuck() if out is not None else 0.0

    def look(self, who, close):
        """A client that has read nothing while a message waits for it (design-server 8.1): it is
        shown after NOT_READING seconds, and `close(conn)` is called after NOT_READING_CLOSE
        more. `who(conn)` names it in the log."""
        with self._lock:
            outs = list(self._out.items())
        for conn, out in outs:
            stuck = out.stuck()
            if stuck < NOT_READING:
                if out.shown:
                    out.shown = False
                    self.say("warden: %s reads again" % who(conn))
            elif stuck >= NOT_READING + NOT_READING_CLOSE:
                self.say("warden: %s has not read for %.0f s, with %d message(s) more waiting "
                         "for it; its connection is closed" % (who(conn), stuck, out.q.qsize()))
                close(conn)
            elif not out.shown:
                out.shown = True
                self.say("warden: %s is not reading: a message has waited %.0f s for it. Its "
                         "connection is closed if this lasts %g s more"
                         % (who(conn), stuck, NOT_READING_CLOSE))

    def stop_listening(self):
        self._stop = True
        if self._listener:
            try:
                self._listener.close()
            except OSError:
                pass

    def close(self):
        """Give what is queued FLUSH seconds to be written, then close every connection."""
        with self._lock:
            outs, self._out = list(self._out.values()), {}
        for out in outs:
            out.q.put(None)
        until = awake() + FLUSH
        for out in outs:
            out.thread.join(max(0.0, until - awake()))
        for conn in list(self._conns):       # every job connected to it ends
            try:
                conn.close()
            except OSError:
                pass
