"""Two units, one after the other: `none` uses next to no CPU, and a child of `some` burns 0.6 s."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from drover.process import serve

BURN = "import time\nwhile time.process_time() < 0.6: pass"


def run(name, unit):
    if name == "some":
        subprocess.run([sys.executable, "-c", BURN], check=True)


sys.exit(serve(["none", "some"], run))
