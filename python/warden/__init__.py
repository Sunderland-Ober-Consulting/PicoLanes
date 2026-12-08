"""Warden: the machine-wide server of Lanes. A first slice of the prototype.

What is here: one process on a named pipe that shares a budget of lanes among the jobs connected
to it, by the rules of `dispatch.py`, and grants named resources across jobs. What is not is
listed in ../README-warden.md.

- warden.dispatch  the decisions, and nothing else; the simulator in ../../sim runs the same code
- warden.server    the pipe, the jobs, and what the decisions do not cover
- python -m warden
"""

import getpass
import os

PROTOCOL = "proto-1"     # the messages between Drover and Warden; not part of the specification

# The release this Warden is, and the version of the specification it was written for
# (spec/README.md, "Versions" and "Which Warden is running"). Warden says both in its state,
# so that `python -m drover status` can. They are the same as `drover.VERSION` and
# `drover.SPEC` of the release; neither package imports the other, and a test holds them equal.
VERSION = "0.11.2"
SPEC = "0.11"


def pipe_name():
    """The pipe Warden listens on: WARDEN_PIPE if set, else one for this user."""
    return os.environ.get("WARDEN_PIPE") or r"\\.\pipe\warden.%s" % getpass.getuser()
