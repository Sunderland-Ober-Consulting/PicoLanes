"""A test program for the runner's own tests: units that overlap, hang, and pass on a second try."""

import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from drover.process import serve

LOCK = threading.Lock()
HOLDING = set()
OVERLAP = []


def units_at_once(folder):
    """The most `timed` units at once so far, by their notes '+unit NAME TIME' and
    '-unit NAME TIME'."""
    events = []
    for note in os.listdir(folder):
        what, _, t = note.split()
        if what[1:] == "unit":
            events.append((float(t), 1 if what[0] == "+" else -1))
    most = now = 0
    for _, d in sorted(events):
        now += d
        most = max(most, now)
    return most


def work(name, unit):
    if name.startswith("locked"):
        with LOCK:
            HOLDING.add(name)
            if len(HOLDING) > 1:
                OVERLAP.append(sorted(HOLDING))
        time.sleep(0.2)
        with LOCK:
            HOLDING.discard(name)
    elif name == "hang":
        time.sleep(60)
    elif name == "second-try":
        assert unit.attempt == 2, "this is try %d" % unit.attempt
    elif name == "beside":
        time.sleep(0.4)
    elif name == "nearly":
        # Done just as its process is being ended for `hang`: the test says when that is.
        end = time.time() + 30
        while not os.path.exists(os.environ["DROVER_TEST_ENDING"]) and time.time() < end:
            time.sleep(0.01)
    elif name.startswith("timed"):
        # The unit holds its lane until three units have been seen at once, or 30 s have
        # passed, and only then sleeps: so units that hold their lanes together are seen
        # together however slowly the lanes came to them (topics/ninja-build-flake.md).
        d = os.environ["DROVER_TEST_TIMES"]
        open(os.path.join(d, "+unit %s %.3f" % (name, time.time())), "w").close()
        end = time.time() + 30
        while units_at_once(d) < 3 and time.time() < end:
            time.sleep(0.02)
        time.sleep(0.4)
        open(os.path.join(d, "-unit %s %.3f" % (name, time.time())), "w").close()
    elif name.startswith(("long", "short")):
        d = os.environ["DROVER_TEST_TIMES"]
        open(os.path.join(d, "%.4f + %s" % (time.time(), name)), "w").close()
        time.sleep(1.0 if name.startswith("long") else 0.2)
        open(os.path.join(d, "%.4f - %s" % (time.time(), name)), "w").close()
    elif name == "runaway":
        while True:
            pass
    elif name == "idle":
        time.sleep(1.5)
    elif name.startswith("err"):
        # Its reason on standard error, past the process's own streams, and then `done`: the
        # last of it is in the pipe as the `done` is written (the review of 0.17.2, RU9).
        os.write(
            2,
            (
                "".join("%s line %d of its reason\n" % (name, i) for i in range(100))
                + "end-of-%s\n" % name
            ).encode(),
        )
        return "fail", "its reason is on standard error"
    elif name == "verdict":
        assert not OVERLAP, "units holding one resource ran together: %s" % OVERLAP
        return "pass", "tries seen: %s" % sorted(unit.results.items())


def main():
    mode = sys.argv[1]
    if mode == "locks":
        units = [{"name": "locked%d" % i, "needs": ["one"]} for i in range(4)]
        units.append({"name": "verdict", "after": "all"})
        return serve(units, work, slots=4)
    if mode == "limit":
        units = [{"name": "hang", "wall": 1}, "beside", {"name": "second-try", "retry": 1}]
        return serve(units, work, slots=3)
    if mode == "late":
        return serve([{"name": "hang", "wall": 1}, "nearly"], work, slots=2)
    if mode == "timed":
        return serve(["timed%d" % i for i in range(9)], work, slots=3)
    if mode in ("cpu", "cpu-slots"):
        # A unit that runs away is ended by its CPU limit; one that only waits is not.
        units = [{"name": "runaway", "cpu": 0.5}, {"name": "idle", "cpu": 0.5}]
        return serve(units, work, slots=2 if mode == "cpu-slots" else 1)
    if mode == "behind":
        # Units that need the job's one resource, listed ahead of units that need nothing.
        units = [{"name": "long%d" % i, "needs": ["one"]} for i in range(4)]
        units += ["short%d" % i for i in range(4)]
        return serve(units, work, slots=1)
    if mode == "stderr":
        return serve(["err%d" % i for i in range(40)], work, slots=1)
    if mode == "many":
        # Many units that do nothing: what a pass costs Drover as they wait (RU12).
        return serve(["many%d" % i for i in range(300)], work, slots=1)
    if mode == "chain":
        # Units that each follow the one before, and one that follows them all (RU12).
        units = ["chain0"] + [
            {"name": "chain%d" % i, "after": ["chain%d" % (i - 1)]} for i in range(1, 200)
        ]
        return serve(units + [{"name": "last", "after": "all"}], work, slots=1)
    if mode == "early":
        sys.exit(5)
    if mode == "second":
        # The first copy lists and runs units that last until the second has gone; the second
        # prints its list and exits before `listed`.
        d = os.environ["DROVER_TEST_TIMES"]
        mark = os.path.join(d, "first")
        try:
            open(mark, "x").close()
        except FileExistsError:
            print("@drover " + json.dumps({"units": [{"name": "s%d" % i} for i in range(6)]}))
            sys.stdout.flush()
            open(os.path.join(d, "second gone"), "w").close()
            sys.exit(3)

        def wait(name, unit):
            end = time.time() + 20
            while not os.path.exists(os.path.join(d, "second gone")) and time.time() < end:
                time.sleep(0.02)
            time.sleep(0.5)

        return serve(["s%d" % i for i in range(6)], wait, slots=1)
    raise SystemExit("unknown mode")


if __name__ == "__main__":
    sys.exit(main())
