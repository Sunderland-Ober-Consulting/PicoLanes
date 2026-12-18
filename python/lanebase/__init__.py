"""What Drover and Warden both need, written once (the owner, 2026-12-12: a third package that
both import). It decides nothing, and imports neither of them.

- lanebase.win    job objects, a process started suspended, process handles, named pipes
- lanebase.files  removing a tree
- lanebase.command  how a command is found and started on Windows (once `drover/launch.py`)
- lanebase.ports  TCP ports for the copies of a process
- lanebase.installed  which releases of Warden are installed, and which one a start takes
- lanebase.awake  the clock every duration goes by: the time this process was awake to see
- here: the release, the protocol, the pipe's name, the timing quarter, the words for what a job
  waits for, and `ask`

Standard library only. Python 3.8 or later.
"""

import getpass
import os

# The release, by semantic versioning: SPEC and a count of fixes that change nothing a job file or
# a process may rely on. The tag is `spec-` and this. `drover.VERSION` and `warden.VERSION` are
# this one, as are their `SPEC`s (spec/README.md, "Versions" and "Which Warden is running").
VERSION = "0.21.1"
# The version of the specification this release was written for.
SPEC = "0.21"

PROTOCOL = "proto-1"  # the messages between Drover and Warden; not part of the specification

LOAD = "system-load"  # Warden's own resource: system load (topics/system-load.md)

# What Warden says a job waits for, beside a resource's name: lanes, or one of the lanes that
# units of priority `timing` may have.
LANES = "lanes"
TIMING_LANES = "timing lanes"

# Lanes that units of priority `timing` may have at once: a quarter of the logical processors
# (owner, 2026-12-11; topics/priority.md). Over every job in Warden, over the run in a run alone.
TIMING = max(1, (os.cpu_count() or 4) // 4)


def release_key(release):
    """A release such as "0.4.2" as numbers to compare; None if it is not three numbers."""
    parts = str(release).split(".") if release else []
    if len(parts) == 3 and all(x.isdigit() for x in parts):
        return tuple(int(x) for x in parts)
    return None


def pipe_name():
    """The pipe Warden listens on: WARDEN_PIPE if set, else one for this user."""
    return os.environ.get("WARDEN_PIPE") or r"\\.\pipe\warden.%s" % getpass.getuser()


def ask(pipe, msg, timeout=10.0, mute=None):
    """Send one message to the Warden on `pipe`, on a connection of its own, and return its
    answer: None if nobody listens there, `mute` if something does and gives no answer that can
    be read within `timeout` seconds."""
    import json
    from multiprocessing.connection import Client

    try:
        conn = Client(pipe, "AF_PIPE")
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
