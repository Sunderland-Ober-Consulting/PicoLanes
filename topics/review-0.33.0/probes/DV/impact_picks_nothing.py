"""impact._code on changes whose old side is a comment, or that no test ran: what it picks.
Pure: git and the file reads are replaced, nothing is written."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, *[os.pardir] * 4, "python", "tests"))
sys.dont_write_bytecode = True
import impact

P = "python/drover/m.py"
OLD = "def f(x):\n    y = x + 1\n    # nothing more\n    return y\n\n\ndef g():\n    return 2\n"
the_map = impact.build(
    [{"test": "T.f", "ran": [P + ":f"], "lines": {P: [[2, 2], [4, 4]]}},
     {"test": "T.g", "ran": [P + ":g"], "lines": {P: [[8, 8]]}}], "c0")


def picks(what, new, hunks):
    impact.git = lambda *w: "" if w[0] != "rev-parse" else "c0"
    impact.text = lambda rev, path: OLD if rev == "c0" else new
    impact.hunks = lambda base, head, path: hunks
    print("%-58s %r" % (what, impact._code(impact.Chooser(the_map), P, "c0", None, "c0")))


picks("a line put in where there was none (picked)",
      OLD.replace("    # nothing more\n", "    # nothing more\n    y = 0\n"), [(3, 0, 4, 1)])
picks("the comment replaced by a statement",
      OLD.replace("    # nothing more\n", "    y = 0\n"), [(3, 1, 3, 1)])
picks("the comment reworded and a statement under it",
      OLD.replace("    # nothing more\n", "    # y is dropped\n    y = 0\n"), [(3, 1, 3, 2)])
