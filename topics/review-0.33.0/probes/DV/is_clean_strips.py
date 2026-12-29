"""suite.is_clean on what git prints for a tree whose one change is runs.csv, through suite.git's
own strip(). Pure: subprocess.run is replaced, no process is started."""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, *[os.pardir] * 4, "python", "tests"))
sys.dont_write_bytecode = True
import suite

for said in (" M python/tests/runs.csv\n", "M  python/tests/runs.csv\n"):
    suite.subprocess = types.SimpleNamespace(
        run=lambda *a, said=said, **k: types.SimpleNamespace(returncode=0, stdout=said),
        PIPE=None, DEVNULL=None)
    print("%r: is_clean() is %s" % (said, suite.is_clean()))
