"""What Drover and Warden both need, written once (the owner, 2026-12-12: a third package that
both import). It decides nothing, and imports neither of them.

- lanebase.win    job objects, a process started suspended, process handles, named pipes
- lanebase.desktops  Windows' desktops: made, opened, the windows on one counted
- lanebase.ondesktop  a process started on another desktop than its parent's
- lanebase.outside  a program started outside this process's job, through WMI
- lanebase.posix  off Windows: the user's locks and folders, a session for each process and its
  end, Drover as a subreaper
- lanebase.files  removing a tree
- lanebase.command  how a command is found and started on Windows (once `drover/launch.py`)
- lanebase.ports  TCP ports for the copies of a process
- lanebase.installed  which releases of Warden are installed, and which one a start takes
- lanebase.awake  the clock every duration goes by: the time this process was awake to see
- lanebase.launchers  what the Python install manager's launchers let out of a job, put back in it
- here: the release, the protocol, the pipe's name, the timing quarter, the default budget and
  overdraft, the words for what a job waits for, `connect` and `ask`

Standard library only. Python 3.12 or later.
"""

import getpass
import os
import sys

# The release, by semantic versioning: SPEC and a count of fixes that change nothing a job file or
# a process may rely on. The tag is `spec-` and this. `drover.VERSION` and `warden.VERSION` are
# this one, as are their `SPEC`s (spec/README.md, "Versions" and "Which Warden is running").
VERSION = "0.44.0"
# The version of the specification this release was written for.
SPEC = "0.44"

PROTOCOL = "proto-1"  # the messages between Drover and Warden; not part of the specification

LOAD = "system-load"  # Warden's own resource: system load (topics/system-load.md)

# What Warden says a job waits for, beside a resource's name: lanes, or one of the lanes that
# units of priority `timing` may have.
LANES = "lanes"
TIMING_LANES = "timing lanes"

MACHINE = os.cpu_count() or 4  # the machine's logical processors


def usable(machine, mine=None, quota=None):
    """The processors a process may use: the machine's, fewer under its affinity (`mine`) or a
    CPU quota (`quota`, Linux's cgroups), at least 1. None for what is not known."""
    return max(1, min(n for n in (machine, mine, quota) if n))


def _usable_here():
    mine = quota = None
    try:
        if sys.platform == "win32":
            from .win import affinity_count

            mine = affinity_count()
        else:
            from .posix import affinity_count, quota_count

            mine, quota = affinity_count(), quota_count()
    except (OSError, ValueError, AttributeError):
        pass
    return usable(MACHINE, mine, quota)


# The logical processors this process may use: the machine's, but fewer under an affinity mask or
# a container's CPU quota (owner, 2026-12-26, "Usable everywhere"; the review of 0.29.0, DE-3 and
# LX-6). Warden's budget, overdraft and brake and a run alone's width count these.
PROCESSORS = _usable_here()

# Lanes that units of priority `timing` may have at once: a quarter of the logical processors
# (owner, 2026-12-11; topics/priority.md). Over every job in Warden, over the run in a run alone.
TIMING = max(1, PROCESSORS // 4)


def budget(processors=PROCESSORS):
    """The lanes Warden shares when its settings name no budget, and a run alone's width: three
    quarters of the logical processors, rounded down, at least 1 (owner, 2026-12-26): 12 of 16."""
    return max(1, processors * 3 // 4)


def overdraft(processors=PROCESSORS):
    """The lanes Warden may lend above the budget, for the whole machine: half the processors above
    the default budget, rounded down (owner, 2026-12-26): 2 on 16, 1 on 8, none on 4 or fewer. It
    is the machine's, whatever budget is set; `warden.dispatch.Settings` caps it."""
    return (processors - budget(processors)) // 2


def release_key(release):
    """A release such as "0.4.2" as numbers to compare; None if it is not three numbers."""
    parts = str(release).split(".") if release else []
    if len(parts) == 3 and all(x.isdigit() for x in parts):
        return tuple(int(x) for x in parts)
    return None


def user():
    """The user's name, on Windows as the account has it: `getpass` takes the first of LOGNAME,
    USER, LNAME and USERNAME that is set, and a shell that sets one of the first three otherwise
    started a second Warden, with a budget of its own (the review of 0.17.2, PL-10; the owner,
    2026-12-31, "Mend it"). LANES_TEST_USER stands in for it, for the tests of the usual pipe.
    A user of Linux who has no name, as `docker run -u 12345` makes one, goes by the number (the
    review of 0.29.0, LX-13)."""
    if os.name == "nt":
        from .win import user_name

        name = os.environ.get("LANES_TEST_USER") or user_name()
        if name:
            return name
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        if not hasattr(os, "getuid"):
            raise
        return str(os.getuid())


def pipe_name():
    """The pipe Warden listens on: WARDEN_PIPE if set, else one for this user."""
    return os.environ.get("WARDEN_PIPE") or r"\\.\pipe\warden.%s" % user()


def connect(pipe):
    """A connection to whoever listens on `pipe`, as `multiprocessing.connection.Client` makes
    it, but that the listener may learn who asks and may not act as them, as in Lookout's
    `pipe.c`: any account of the machine can take a pipe's name before Warden does (the review
    of 0.21.2, WP-1). Raises OSError if nobody listens."""
    if os.name != "nt":
        raise OSError("Warden runs on Windows")
    import _winapi
    import time
    from multiprocessing.connection import PipeConnection

    # SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, which `_winapi` has no names for.
    flags = _winapi.FILE_FLAG_OVERLAPPED | 0x00100000 | 0x00010000
    until = time.monotonic() + 20.0  # as `Client`: all its instances may be taken for a moment
    while True:
        try:
            _winapi.WaitNamedPipe(pipe, 1000)
            handle = _winapi.CreateFile(
                pipe,
                _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,
                0,
                _winapi.NULL,
                _winapi.OPEN_EXISTING,
                flags,
                _winapi.NULL,
            )
            break
        except OSError as e:
            busy = e.winerror in (_winapi.ERROR_SEM_TIMEOUT, _winapi.ERROR_PIPE_BUSY)
            if not busy or time.monotonic() > until:
                raise
    try:
        _winapi.SetNamedPipeHandleState(handle, _winapi.PIPE_READMODE_MESSAGE, None, None)
    except OSError:
        _winapi.CloseHandle(handle)
        raise
    return PipeConnection(handle)


def ask(pipe, msg, timeout=10.0, mute=None):
    """Send one message to the Warden on `pipe`, on a connection of its own, and return its
    answer: None if nobody listens there, `mute` if something does and gives no answer that can
    be read within `timeout` seconds."""
    import json

    try:
        conn = connect(pipe)
    except OSError:
        return None
    try:
        conn.send_bytes(json.dumps(msg).encode("utf-8"))
        if conn.poll(timeout):
            return json.loads(conn.recv_bytes().decode("utf-8"))
    except (OSError, EOFError, ValueError):
        pass
    finally:
        conn.close()
    return mute
