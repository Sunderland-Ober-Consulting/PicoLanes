"""The broker's pipe (spec/broker.md section 2): JSON lines over a named pipe in byte mode, on
Windows only.

One thread. Every read, write and wait for a client goes to one completion port, which the loop
waits on, a quarter of a second at most, and then the pool looks at what it holds for. So no client
is waited for: one that does not read its replies is cut off after a while and holds up nobody.
`_overlapped` is the standard library's own, under its `asyncio`. That one's pipes carry messages,
not bytes, so it does not serve.
"""

import _overlapped
import _winapi
import traceback

from lanebase import awake
from lanebase.win import pipe_client

LINE = 65536  # bytes: a longer request closes its connection
TAKEN_WITHIN = 5.0  # seconds a client has to take a reply
TICK = 0.25  # seconds between two looks of the pool
LISTENERS = 4  # instances that wait for a client at once, so that several can come together
BUFFER = 65536
REJECT_REMOTE = 8  # PIPE_REJECT_REMOTE_CLIENTS; the modes of bytes and of waiting are 0
MOST = 255  # PIPE_UNLIMITED_INSTANCES


class Taken(Exception):
    """Another broker serves the pipe."""


class Connection:
    """One instance of the pipe, with its client once it has one."""

    def __init__(self, pipe, handle):
        self.pipe, self.handle = pipe, handle
        self.number = self.pid = None
        self.name = self.keeper = ""
        self.data = b""  # what has come of a line that has not ended
        self.out = []  # replies not yet given to Windows
        self.reading = False
        self.writing = None  # when the write that goes on began
        self.ending = False  # it is closed once its replies are taken
        self.open = True

    def __str__(self):
        return "connection %s" % self.number

    def send(self, data):
        self.out.append(data)
        self.pipe.due.add(self)


class Pipe:
    def __init__(self, name, log=lambda text: None, now=awake.now):
        """Takes the pipe's name, for as long as this process serves it. Raises Taken or OSError."""
        self.name, self.log, self.now = name, log, now
        self.port = _overlapped.CreateIoCompletionPort(
            _overlapped.INVALID_HANDLE_VALUE, _overlapped.NULL, 0, 1
        )
        self.answers = None
        self.last = 0  # the number of the last connection
        self.listening, self.connections = set(), set()
        self.pending = {}  # an operation's address -> (it, its connection, what to do then)
        self.due = set()  # connections that may have something to write or to read
        try:
            self._listen(first=True)
        except OSError as e:
            _winapi.CloseHandle(self.port)
            if e.winerror == 5:  # ERROR_ACCESS_DENIED: it is not the first instance
                raise Taken(name) from e
            raise

    def serve(self, answers):
        """Answer until a client asks for the stop, and has been told that it is done."""
        self.answers = answers
        looked = self.now()
        try:
            while not (answers.stopping and not any(c.ending for c in self.connections)):
                self._fill()
                left = looked + TICK - self.now()
                if left > 0:
                    done = _overlapped.GetQueuedCompletionStatus(self.port, int(left * 1000) + 1)
                    if done:
                        self._completed(done[3])
                else:
                    looked = self.now()
                    self._look()
                while self.due:
                    self._go_on(self.due.pop())
        finally:
            for conn in list(self.listening | self.connections):
                self._close(conn)
            # What the closes cancelled ends at once; until it has, its memory is Windows'.
            while self.pending:
                done = _overlapped.GetQueuedCompletionStatus(self.port, 1000)
                if not done:
                    break
                self._completed(done[3])
            _winapi.CloseHandle(self.port)

    # ------------------------------------------------------------ clients come

    def _listen(self, first=False):
        """One more instance that waits for a client. Raises OSError."""
        flags = _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED
        if first:
            flags |= _winapi.FILE_FLAG_FIRST_PIPE_INSTANCE
        handle = _winapi.CreateNamedPipe(
            self.name, flags, REJECT_REMOTE, MOST, BUFFER, BUFFER, 0, _winapi.NULL
        )
        conn = Connection(self, handle)
        self.listening.add(conn)
        try:
            _overlapped.CreateIoCompletionPort(handle, self.port, 0, 0)
            wait = _overlapped.Overlapped(_overlapped.NULL)
            there = wait.ConnectNamedPipe(handle)
        except OSError:  # such as a client that came and left in between
            self._close(conn)
            raise
        if there:  # it came in between, and nothing more will say so
            self._connected(conn)
        else:
            self.pending[wait.address] = wait, conn, self._came

    def _fill(self):
        while len(self.listening) < LISTENERS:
            try:
                self._listen()
            except OSError as e:
                self.log("no new instance of the pipe: %s" % e)
                return  # again after the next look or event

    def _came(self, conn, wait):
        wait.getresult()
        self._connected(conn)

    def _connected(self, conn):
        self.listening.discard(conn)
        self.connections.add(conn)
        self.last += 1
        conn.number, conn.pid = self.last, pipe_client(conn.handle) or 0
        self.due.add(conn)
        if self.answers:
            self.answers.connected(conn)

    # ------------------------------------------------------------ what is done

    def _completed(self, address):
        operation, conn, then = self.pending.pop(address)
        if conn.open:  # else it is the end of what the close cancelled
            self._guarded(conn, then, operation)

    def _guarded(self, conn, do, *args):
        """Do it. An OSError is the client's end. Anything else is a fault of this program: it costs
        that client its connection, and not everybody their leases."""
        try:
            do(conn, *args)
        except OSError:
            self._close(conn)
        except Exception:
            self.log("FAULT, on %s: %s" % (conn, traceback.format_exc()))
            self._close(conn)

    def _look(self):
        for conn in list(self.connections):
            if conn.writing is not None and self.now() - conn.writing > TAKEN_WITHIN:
                self.log("%s took no reply for %d s" % (conn, TAKEN_WITHIN))
                self._close(conn)
        try:
            self.answers.tick()
        except Exception:
            self.log("FAULT, in a look: %s" % traceback.format_exc())

    def _go_on(self, conn):
        if conn.open:
            self._guarded(conn, self._next)

    def _next(self, conn):
        """Start what the connection needs next. Its replies go first: while it does not take them,
        nothing more is read of it."""
        if conn.writing is not None:
            return
        if conn.out:
            data, conn.out = b"".join(conn.out), []
            write = _overlapped.Overlapped(_overlapped.NULL)
            write.WriteFile(conn.handle, data)
            conn.writing = self.now()
            self.pending[write.address] = write, conn, self._written
        elif conn.ending:
            self._close(conn)
        elif not conn.reading:
            read = _overlapped.Overlapped(_overlapped.NULL)
            read.ReadFile(conn.handle, BUFFER)
            conn.reading = True
            self.pending[read.address] = read, conn, self._read

    def _written(self, conn, write):
        conn.writing = None
        write.getresult()
        self.due.add(conn)

    def _read(self, conn, read):
        conn.reading = False
        lines = (conn.data + read.getresult()).split(b"\n")
        conn.data = lines.pop()
        self.due.add(conn)
        for line in lines + [None]:
            if conn.ending:
                return
            if len(conn.data if line is None else line) > LINE:
                self.answers.too_long(conn, LINE)
                conn.ending = True
            elif line is not None:
                self.answers.line(conn, line)

    def _close(self, conn):
        """Close it. What goes on on it is cancelled, and is kept until the port says it has ended:
        Windows may write to it until then."""
        if not conn.open:
            return
        conn.open = False
        self.listening.discard(conn)
        self.connections.discard(conn)
        _winapi.CloseHandle(conn.handle)
        if conn.number is not None and self.answers:
            self.answers.closed(conn)
