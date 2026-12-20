"""Units that run at once and whose children burn CPU time inside WSL: serve(..., children=True).
`leaves` leaves a `sleep` behind, for as many seconds as the argument says."""

import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from drover.cpu import home_group
from drover.process import serve

BURN = "import time\nwhile time.process_time() < float(__import__('sys').argv[1]): pass"
# Starts two that burn, at once, each in a session of its own, and waits for them.
TWO = '"$0" -c "$1" "$2" & setsid -w "$0" -c "$1" "$2" & wait'


def two(secs):
    return ["sh", "-c", TWO, sys.executable, BURN, str(secs)]


def run(name, unit):
    if name == "none":
        time.sleep(1)
    elif name == "runs":
        subprocess.run(two(0.2), check=True)
    elif name == "popen":
        for _ in range(2):
            unit.popen(two(0.2)).wait()
    elif name == "missing":
        try:
            subprocess.run(["no-such-command"])
        except FileNotFoundError:
            return
        return "fail", "a command that is not found gave no FileNotFoundError"
    elif name == "leaves":
        quiet = subprocess.DEVNULL
        subprocess.Popen(["setsid", "sleep", sys.argv[1]], stdin=quiet, stdout=quiet, stderr=quiet)
    elif name == "away":
        subprocess.run([sys.executable, "-c", BURN, "120"])


print("home is", home_group(), flush=True)
UNITS = ["none", "runs", "popen", "missing", "leaves"]
sys.exit(serve([*UNITS, {"name": "away", "after": UNITS, "cpu": 2}], run, slots=6, children=True))
