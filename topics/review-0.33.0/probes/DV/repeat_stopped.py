"""drover.tries: a repeated unit whose try passes after a stop was asked for, against one that
waited between two tries. Pure."""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, *[os.pardir] * 4, "python"))
sys.dont_write_bytecode = True
from drover import tries


def unit():
    return types.SimpleNamespace(
        repeat=5, tries=2, counts={"of": 5, "pass": 1, "fail": 0, "error": 0, "skip": 0},
        worst=("pass", None, None, ""), first_out="", out="", flaky=False,
        result=None, msg=None, at=None, limit=None)


u = unit()  # in flight as the stop comes: Runner._finish
u.result = "pass"
tries.count(u, "pass", None, None)
print("again:", tries.again(u, "pass", True, True))
tries.settle(u)
print("in flight at the stop, 2 of 5 tries: result", u.result)
u = unit()  # waiting at the stop: Runner.drop
tries.cut_short(u)
print("waiting at the stop, 1 of 5 tries: result", u.result)
