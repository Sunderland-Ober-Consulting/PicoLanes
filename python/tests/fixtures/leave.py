"""A test program for `leave` (spec/job-file.md section 6h): what a process does when Drover ends
it and gives it time to leave. The first argument is the mode, the second a folder it writes to.

- heed:  `hang` waits for `unit.leaving`, then returns; after serve() the program writes
         `cleaned`. A unit's limit or the job's end lets the cleanup run.
- deaf:  `hang` sleeps through it: the tree is ended at the end of the process's `leave`.
- job:   as heed, but the unit has no limit: the job's wall limit ends the job.
- slots: two slots; `hang` reaches its wall limit while `beside` runs. Both heed `leaving`, and
         `hang` takes a second more to go; `beside` writes when each of its tries starts, and
         the program writes when it is about to exit, so that a test sees whether the rerun
         waited for the lanes the leaving copy kept.
- second: the first copy's unit runs until it is told to leave, and takes a second more; the
         second copy, started for `more`, says in its `listed` a version that nobody speaks.

A unit that is told to leave writes whether its temporary folder is still there.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from drover.process import serve

MODE, OUT = sys.argv[1], sys.argv[2]


def note(name, text):
    with open(os.path.join(OUT, name), "a") as f:
        f.write("%s %.3f\n" % (text, time.time()))


def work(name, unit):
    if name == "beside":
        note("beside", "start")
        if unit.leaving.wait(3):
            return "fail"  # ended with the copy: run again elsewhere
        return None
    if MODE == "deaf":
        time.sleep(30)
        return None
    if MODE == "second":
        note("running", "start")
    if unit.leaving.wait(30):
        note("hang", "told")
        time.sleep(1 if MODE in ("slots", "second") else 0.3)
        note("temp", "there" if os.path.isdir(unit.temp) else "gone")
        return "fail"
    return None


# In mode `job` the unit has no limit of its own: the job's wall limit ends it.
units = [{"name": "hang"} if MODE == "job" else {"name": "hang", "wall": 1}]
if MODE == "second":
    units = [{"name": "hang", "needs": ["db"]}, {"name": "more"}]
    try:
        open(os.path.join(OUT, "first"), "x").close()
    except FileExistsError:
        while not os.path.exists(os.path.join(OUT, "taker waits")):
            time.sleep(0.02)
        print("@drover " + json.dumps({"units": units}), flush=True)
        print("@drover " + json.dumps({"listed": True, "v": "99.0"}), flush=True)
        sys.stdin.read()
        sys.exit(0)
if MODE == "slots":
    units.append({"name": "beside"})
serve(units, work, slots=2 if MODE == "slots" else 1)
# What it says as it cleans up, after its standard input closed: kept in its log.
print("cleaning up", flush=True)
print("a note on standard error", file=sys.stderr, flush=True)
note("cleaned", "cleaned")
