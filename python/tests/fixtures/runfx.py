"""A test program for the runner's own tests: units that overlap, hang, and pass on a second try."""

import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from drover.process import serve  # noqa: E402

LOCK = threading.Lock()
HOLDING = set()
OVERLAP = []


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
    if mode == "early":
        sys.exit(5)
    raise SystemExit("unknown mode")


if __name__ == "__main__":
    sys.exit(main())
