"""Clients of the broker: one request on a connection of its own, for its command, and a `Link`,
which stays open, for Warden."""

import _overlapped
import _winapi
import json
import threading
import time

from lanebase import win

BUSY = 231  # ERROR_PIPE_BUSY: every instance of the pipe has a client just now
# SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION: whoever listens may learn who asks and may not
# act as them, since any account can take a pipe's name first (as `lanebase.connect`).
IDENTIFY_ONLY = 0x00100000 | 0x00010000


class Mute(Exception):
    """Something serves the pipe and did not answer."""


def ask(pipe, op, within=10.0):
    """The broker's reply to `op`, as the line it sent. Raises FileNotFoundError if nobody serves
    the pipe, and Mute."""
    until = time.monotonic() + within
    handle = open_pipe(pipe, until)
    try:
        _winapi.WriteFile(handle, json.dumps({"op": op}).encode("utf-8") + b"\n")
        got = b""
        while not got.endswith(b"\n"):
            # Looked at before it is read: a read of an empty pipe waits for as long as it takes.
            if _winapi.PeekNamedPipe(handle, 0)[0]:
                got += _winapi.ReadFile(handle, 65536)[0]
            elif time.monotonic() > until:
                raise Mute("no answer within %d s" % within)
            else:
                time.sleep(0.01)
        return got
    except OSError as e:
        raise Mute(str(e)) from e
    finally:
        _winapi.CloseHandle(handle)


def open_pipe(pipe, until, flags=0):
    while True:
        try:
            return _winapi.CreateFile(
                pipe,
                _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,
                0,
                _winapi.NULL,
                _winapi.OPEN_EXISTING,
                IDENTIFY_ONLY | flags,
                _winapi.NULL,
            )
        except FileNotFoundError:
            raise
        except OSError as e:
            if e.winerror != BUSY or time.monotonic() > until:
                raise Mute(str(e)) from e
        time.sleep(0.02)


def serves(pipe):
    """Whether something serves the pipe, asked without connecting."""
    return win.pipe_there(pipe)


class Link:
    """A connection that one thread writes to while another waits for what comes. Raises
    FileNotFoundError if nobody serves the pipe, and Mute."""

    def __init__(self, pipe, within=10.0):
        self.handle = open_pipe(pipe, time.monotonic() + within, flags=_winapi.FILE_FLAG_OVERLAPPED)
        self._stop = _overlapped.CreateEvent(None, True, False, None)
        self._lock = threading.Lock()  # the handle is not closed under a write
        self._got = b""

    def _done(self, operation, error, ms):
        """Wait for a read or a write. Returns what it gave, or None once `close` was called or
        `ms` have passed. Raises OSError."""
        if error == _winapi.ERROR_IO_PENDING:
            waited = _winapi.WaitForMultipleObjects([operation.event, self._stop], False, ms)
            if waited != _winapi.WAIT_OBJECT_0:
                operation.cancel()
        count, error = operation.GetOverlappedResult(True)
        return None if error == _winapi.ERROR_OPERATION_ABORTED else count

    def send(self, request):
        """Raises OSError, also for a broker that does not read."""
        data = json.dumps(request).encode("utf-8") + b"\n"
        with self._lock:
            if self.handle is None:
                raise BrokenPipeError("the link is closed")
            write, error = _winapi.WriteFile(self.handle, data, overlapped=True)
            if self._done(write, error, 5000) is None:
                raise BrokenPipeError("the broker does not read")

    def reply(self, ms=_winapi.INFINITE):
        """The next reply; None once the link is closed or the broker has gone, or after `ms`."""
        try:
            while b"\n" not in self._got:
                read, error = _winapi.ReadFile(self.handle, 65536, overlapped=True)
                if self._done(read, error, ms) is None:
                    return None
                self._got += bytes(read.getbuffer() or b"")
        except OSError:
            return None
        line, self._got = self._got.split(b"\n", 1)
        return json.loads(line)

    def close(self):
        """Have `reply` return. Whoever waits in it calls `free` then."""
        with self._lock:
            if self.handle is not None:
                _overlapped.SetEvent(self._stop)

    def free(self):
        with self._lock:
            if self.handle is not None:
                _winapi.CloseHandle(self.handle)
                _winapi.CloseHandle(self._stop)
                self.handle = None
