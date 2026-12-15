"""A small test program with a --drover flag, as spec/droverish.md section 6 describes."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from drover.process import Skip, serve


def t_pass(unit):
    print("working on", unit.name)


def t_fail(unit):
    assert 1 + 1 == 3, "arithmetic is off"


def t_skip(unit):
    raise Skip("not on this machine")


def t_error(unit):
    raise RuntimeError("boom")


def t_midline(unit):
    sys.stdout.write("no newline here")


def t_child_stdin(unit):
    # A child must see an empty standard input, not the protocol's.
    out = subprocess.run(
        [sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"],
        stdout=subprocess.PIPE,
        timeout=20,
    ).stdout.strip()
    assert out == b"0", "the child read %r from standard input" % out


def t_cases(unit):
    unit.case("first")
    unit.case("second", "fail", wall=0.02, msg="nope", at="x.py:3")
    return "fail", "one case failed"


def t_leftover(unit):
    with open(os.path.join(unit.temp, "left.txt"), "w") as f:
        f.write("x")


def t_attempt(unit):
    assert unit.attempt == 1
    for i in range(101):
        unit.progress(i, 100, "item %d" % i)


TESTS = [
    ("pass", t_pass),
    ("fail", t_fail),
    ("skip", t_skip),
    ("error", t_error),
    ("midline", t_midline),
    ("child-stdin", t_child_stdin),
    ("cases", t_cases),
    ("leftover", t_leftover),
    ("attempt", t_attempt),
]


def main():
    table = dict(TESTS)
    if "--drover" in sys.argv:
        units = [{"name": n, "wall": 30} if n == "child-stdin" else n for n, _ in TESTS]
        units.append({"name": "declared-skip", "skip": "needs a device"})
        table["declared-skip"] = t_pass
        return serve(units, lambda name, unit: table[name](unit))
    print("the old way: %d tests" % len(TESTS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
