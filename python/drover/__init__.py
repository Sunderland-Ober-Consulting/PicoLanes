"""Drover: the shared runner of PicoLanes. See ../../spec/ for the contract.

What exists so far:

- drover.process  the process side of Droverish, for a test program's --drover flag
- drover.jobfile  reading and checking a job file
- drover.drive    driving one process over the pipe, checking every line it prints
- drover.run      running a whole job file, under Warden or alone
- drover.link     Drover's side of the pipe to Warden
- python -m drover check | try | run | status

Standard library only, and `lanebase` beside it, which Warden shares. Python 3.12 or later.
"""

# The version of the specification (spec/README.md, "Versions") that this package was written for
# and writes, and the versions it can read. A job file names its version in `version`; a process
# names its own in its `listed` line. Both it and VERSION, this release, are written once, in
# lanebase/__init__.py, for Drover and Warden.
from lanebase import SPEC, VERSION, release_key  # noqa: F401

SPEAKS = (
    "0.1",
    "0.2",
    "0.3",
    "0.4",
    "0.5",
    "0.6",
    "0.7",
    "0.8",
    "0.9",
    "0.10",
    "0.11",
    "0.12",
    "0.13",
    "0.14",
    "0.15",
    "0.16",
    "0.17",
    "0.18",
    "0.19",
    "0.20",
    "0.21",
    "0.22",
    "0.23",
    "0.24",
    "0.25",
    "0.26",
    "0.27",
    "0.28",
    "0.29",
    "0.30",
    "0.31",
    "0.32",
    "0.33",
    "0.34",
    "0.35",
    "0.36",
    "0.37",
    "0.38",
    "0.39",
    "0.40",
    "0.41",
    "0.42",
    "0.43",
    "0.44",
)

# What each version added to the job file, which a file that says an earlier version may not
# use, is the table `jobfile.SINCE`: `services` 0.2, `sets` 0.3, and so on. Below, what the
# versions added beside the job file.
# Version 0.4 added nothing to the job file: it added `cpu` to the `progress` line of Droverish.
# A process that runs several units at once and says an earlier version does not report its
# units' CPU time as they run, and their `cpu` limits are then not enforced.

# Version 0.5 added nothing to the job file or to Droverish: it added a way to ask which Warden
# is running (`python -m drover status --json`; spec/README.md, "Which Warden is running").

# Version 0.6 added `mode` to a tree request in the header's `needs`: a checkout held shared.
# Version 0.7 added `limits.wait`: a job that waits with nothing running is ended at a limit.
# Version 0.8 added nothing to the job file or to Droverish: it says what becomes of jobs that
# each hold what another waits for (spec/job-file.md section 6).
# Version 0.9 added `follows` to a plain process with a `width`: its width follows the lanes
# while it runs, by the lines `width` and `held` (spec/job-file.md section 6c).
# Version 0.10 added `lanes` and `busy` to a service and `uses` to a process: the lanes a
# service's own work takes count while a unit that uses it runs (section 6b).
# Version 0.11 added the resource `system-load`, Warden's own: while a job holds it the
# lanes are raised for every job and the free ones are in Warden's busywork (section 6d).
# Version 0.12 added nothing to the job file or to Droverish: it added the monitor's messages
# (spec/monitor.md), by which a program that shows Warden's state is told what changes.
# Version 0.13 added nothing to the job file or to Droverish: it added the `history` request
# to the monitor's messages, by which a program asks what ran (spec/monitor.md section 8).
# Version 0.14 added nothing to the job file or to Droverish: it added each unit's expected
# time and a job's expected end to the state a monitor is given (spec/monitor.md section 4d).
# Version 0.15 added nothing to the job file or to Droverish: it added what Warden keeps on
# disk to the monitor's messages, with `earlier` and `store` (spec/monitor.md section 8d).
# Version 0.19 added `leave` to a process that speaks Droverish: when Drover ends it, its
# standard input is closed and it is given that many seconds to leave (job-file.md section 6h).
# Version 0.20 added nothing to the job file or to Droverish: it added `python -m drover stop`,
# a stop of a job through Warden (job-file.md section 10), and `stopping` in a job's state for a
# monitor (spec/monitor.md section 4a).


def refusal(version, what):
    """None if this Drover speaks `version`; otherwise a sentence saying why not."""
    if not isinstance(version, str) or not version:
        return (
            "%s does not say which version of the specification it was written for (this "
            "Drover speaks %s)" % (what, ", ".join(SPEAKS))
        )
    # A job file or a process names major.minor; a patch number, if written, is not looked at.
    parts = version.split(".")
    if len(parts) == 3 and all(x.isdigit() for x in parts):
        version = ".".join(parts[:2])
    if version in SPEAKS:
        return None

    def key(v):
        return tuple(int(x) if x.isdigit() else -1 for x in v.split("."))

    if key(version) > key(SPEAKS[-1]):
        return (
            "%s was written for version %s of the specification and this Drover speaks only "
            "up to %s: update Drover" % (what, version, SPEAKS[-1])
        )
    return (
        "%s was written for version %s of the specification, which this Drover no longer "
        "speaks (it speaks %s): update %s" % (what, version, ", ".join(SPEAKS), what)
    )
