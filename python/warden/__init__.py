"""Warden: the machine-wide server of PicoLanes. A first slice of the prototype.

What is here: one process on a named pipe that shares a budget of lanes among the jobs connected
to it, by the rules of `dispatch.py`, and grants named resources across jobs. What is not is
listed in ../README-warden.md.

- warden.dispatch  the decisions, and nothing else; the simulator in ../../sim runs the same code
- warden.server    the pipe, the jobs, and what the decisions do not cover
- python -m warden
"""

# PROTOCOL, the messages between Drover and Warden; VERSION, this release; SPEC, the version of the
# specification it was written for; pipe_name(), the pipe Warden listens on. Written once, in
# lanebase/__init__.py, for Drover and Warden (spec/README.md, "Which Warden is running").
from lanebase import PROTOCOL, SPEC, VERSION, pipe_name  # noqa: F401
