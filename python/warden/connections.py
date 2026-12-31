"""Warden's connections (design-server 8.1): the pipe it listens on, a thread that reads each
connection and posts what it read to the loop, and a thread that writes each, so that a client
that does not read never holds Warden up. A client that has read nothing for a while is shown,
and later its connection is closed.

This module decides nothing about jobs: what a connection says is the loop's.
"""

import json
import queue
import threading
import time
import traceback
from multiprocessing.connection import Listener, PipeListener

from lanebase.awake import now as awake
from lanebase.win import pipe_client

from . import messages
from .clock import Clock

NOT_READING = 60.0  # seconds a write to a client may stand still before it is shown
NOT_READING_CLOSE = 60.0  # seconds more after which that client's connection is closed
FLUSH = 2.0  # seconds a stopping Warden gives what is still queued to be written
RETRY = 1.0  # seconds before the pipe is listened on again when a connection could not be taken
AHEAD = 8  # messages of one connection that may wait for the loop before more of it is read


def _client(conn):
    """The process that connected, or None where it cannot be told, which costs no connection."""
    try:
        return pipe_client(conn.fileno())
    except (AttributeError, OSError, ValueError):
        return None


class Beside(PipeListener):
    """Listens on a pipe that another process of this user listens on too: a Warden that takes over
    from another (`swap.py`). A `Listener` is the first on its pipe, or none. Who connects comes to
    either of the two, and once the other has gone, to this one."""

    def _new_handle(self, first=False):
        return super()._new_handle()


class Kept(bytes):
    """A message that is not dropped when its monitor falls behind."""


class Outbox:
    """What is to be sent on one connection, and the thread that writes it. `fault(conn)` is
    called, inside the `except`, for what a write raises beyond the end of the connection; it
    returns True if the connection is to end for it."""

    def __init__(self, conn, clock, fault=None):
        self.conn, self.clock, self.fault = conn, clock, fault
        self.q = queue.Queue()  # messages as bytes, in order; None ends the thread
        self.since = None  # when the write now under way began, if one is
        self.shown = False  # it was said not to read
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
                pass  # its reader will see the end of the connection
            except Exception:
                if self.fault is None:
                    raise
                if self.fault(self.conn):
                    self.since = None
                    return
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
        self._faults = 0  # how many connections were ended for a fault in their threads
        self._conns = set()
        self._room = {}  # connection -> how many more of its messages may wait for the loop
        self._out = {}  # connection -> its Outbox, from accept to its end
        self._lock = threading.Lock()

    def open(self, beside=False):
        """Take the pipe. Raises OSError if another Warden has it, unless it is to be `beside`
        that one."""
        self._listener = Beside(self.pipe) if beside else Listener(self.pipe, "AF_PIPE")

    def accept(self):
        """From now on, take connections."""
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        said = False
        while not self._stop:
            try:
                conn = self._listener.accept()
            except Exception as e:
                if self._stop:
                    return  # the pipe was closed
                # One client that could not be taken: the next may be.
                if not said:
                    said = True
                    self.say(
                        "warden: FAULT: a connection could not be taken: %s: %s. Warden goes on "
                        "listening" % (type(e).__name__, e)
                    )
                time.sleep(RETRY)
                continue
            said = False
            if self._stop:
                # It came to the last instance of the pipe, which this thread waited on as the
                # others were closed. Nobody would answer it; closed, it looks for a Warden again.
                conn.close()
                return
            try:
                conn.client = _client(conn)  # for `Server._hello`
                out = Outbox(conn, self.clock, self._write_fault)
                with self._lock:
                    self._out[conn] = out
                threading.Thread(target=self._read, args=(conn,), daemon=True).start()
            except Exception:  # no thread to be had
                self._fault("taking", conn)
                self.drop(conn)
                conn.close()

    def _fault(self, doing, conn):
        """A fault in a thread of one connection ends that connection and no other: an exception
        that left the thread would end Warden, and every job with it (the review of 0.21.2,
        WP-7). Called inside the `except`. Returns False, and says nothing, if the loop had
        closed the connection under the thread, which is no fault."""
        if conn.closed:
            return False
        self._faults += 1
        text = traceback.format_exc().rstrip()
        self.say(
            "warden: FAULT in %s a connection (number %d). That connection is ended and Warden "
            "goes on. %s"
            % (
                doing,
                self._faults,
                "The traceback:\n" + text if self._faults == 1 else text.splitlines()[-1],
            )
        )
        return True

    def _write_fault(self, conn):
        ends = self._fault("writing to", conn)
        if ends:
            self.post((conn, None))
        return ends

    def _read(self, conn):
        self._conns.add(conn)
        room = self._room[conn] = threading.Semaphore(AHEAD)
        while True:
            # A client that sends faster than the loop handles waits in its own pipe, and not
            # before everyone else's messages (the review of 0.21.2, WC-8).
            room.acquire()
            try:
                # Read here, off the loop; what cannot be read is refused by the loop, for this
                # connection alone (the review of 0.17.2, SE2).
                msg = messages.parse(conn.recv_bytes())
            except Exception as e:
                if not isinstance(e, (EOFError, OSError)):
                    self._fault("reading from", conn)
                self._conns.discard(conn)
                self._room.pop(conn, None)
                self.post((conn, None))
                return
            self.post((conn, msg))

    def handled(self, conn):
        """The loop is done with a message of this connection: one more of it may be read."""
        room = self._room.get(conn)
        if room is not None:
            room.release()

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
                self.say(
                    "warden: %s has not read for %.0f s, with %d message(s) more waiting "
                    "for it; its connection is closed" % (who(conn), stuck, out.q.qsize())
                )
                close(conn)
            elif not out.shown:
                out.shown = True
                self.say(
                    "warden: %s is not reading: a message has waited %.0f s for it. Its "
                    "connection is closed if this lasts %g s more"
                    % (who(conn), stuck, NOT_READING_CLOSE)
                )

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
        for conn in list(self._conns):  # every job connected to it ends
            try:
                conn.close()
            except OSError:
                pass
