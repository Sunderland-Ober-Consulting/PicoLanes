"""A test program that runs several units at once: serve(..., slots=4)."""

import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from drover.process import serve  # noqa: E402

LOCK = threading.Lock()
RUNNING = set()
MOST = [0]
BESIDE_ALONE = []


def work(name, unit):
    with LOCK:
        RUNNING.add(name)
        MOST[0] = max(MOST[0], len(RUNNING))
        if name == "alone" and len(RUNNING) > 1:
            BESIDE_ALONE.extend(RUNNING - {"alone"})
        elif "alone" in RUNNING and name != "alone":
            BESIDE_ALONE.append(name)
    try:
        print("start of", name)
        if name == "stray" and "--stray" in sys.argv:
            os.write(1, b"a line nobody owns\n")
        time.sleep(0.3)
        print("end of", name, file=sys.stderr)
        unit.log("logged by %s" % name)
        unit.cpu = 0.125
        if name == "summary":
            assert not RUNNING - {"summary"}, "units still running: %s" % sorted(RUNNING)
            assert not BESIDE_ALONE, "ran beside `alone`: %s" % BESIDE_ALONE
            # The last unit is told how the units it follows went.
            if "--only-some" not in sys.argv:
                failed = sorted(n for n, r in unit.results.items() if r != "pass")
                assert (len(unit.results), failed) == (9, ["bad"]), unit.results
            return "pass", "most at once: %d" % MOST[0]
        if name == "bad":
            assert False, "meant to fail"
    finally:
        with LOCK:
            RUNNING.discard(name)


def main():
    plain = ["a", "b", "c", "d", "e", "f", "bad", "stray"]
    units = list(plain)
    units.append({"name": "alone", "exclusive": True})
    units.append({"name": "summary", "after": "all"})
    return serve(units, work, slots=4)


if __name__ == "__main__":
    sys.exit(main())
