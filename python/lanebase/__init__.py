"""What Drover and Warden both need, written once (the owner, 2026-12-12: a third package that
both import). It decides nothing, and imports neither of them.

- lanebase.win    job objects, a process started suspended, process handles, named pipes
- lanebase.files  removing a tree

Standard library only. Python 3.8 or later.
"""

import getpass
import os

# The release, by semantic versioning: SPEC and a count of fixes that change nothing a job file or
# a process may rely on. The tag is `spec-` and this. `drover.VERSION` and `warden.VERSION` are
# this one, as are their `SPEC`s (spec/README.md, "Versions" and "Which Warden is running").
VERSION = "0.17.5"
# The version of the specification this release was written for.
SPEC = "0.18"

PROTOCOL = "proto-1"     # the messages between Drover and Warden; not part of the specification

LOAD = "system-load"     # Warden's own resource: system load (topics/system-load.md)


def pipe_name():
    """The pipe Warden listens on: WARDEN_PIPE if set, else one for this user."""
    return os.environ.get("WARDEN_PIPE") or r"\\.\pipe\warden.%s" % getpass.getuser()
