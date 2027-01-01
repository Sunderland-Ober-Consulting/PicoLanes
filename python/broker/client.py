"""The broker's own client, for its command: one request on a connection of its own."""

import _winapi
import json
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
    handle = _open(pipe, until)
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


def _open(pipe, until):
    while True:
        try:
            return _winapi.CreateFile(
                pipe,
                _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,
                0,
                _winapi.NULL,
                _winapi.OPEN_EXISTING,
                IDENTIFY_ONLY,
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
