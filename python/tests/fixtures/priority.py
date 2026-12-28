"""A unit, or a process that lists units, that notes the priority class it runs at.

    priority.py NOTES unit NAME SECONDS [AFTER]
    priority.py NOTES list UNITS-FILE SLOTS SECONDS

Each unit leaves a file NOTES/NAME with the class of its own process, that of a child it
started, and when it began and ended. As it begins it leaves an empty NOTES-began/NAME; with
AFTER, it does not end until NOTES-began/AFTER is there, or 60 s have passed, so that units seen
to overlap with it do so however slowly their processes start (test_drover.Priority).
"""

import ctypes
import json
import os
import subprocess
import sys
import threading
import time


def own():
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.GetPriorityClass.argtypes = [ctypes.c_void_p]
    return k.GetPriorityClass(k.GetCurrentProcess())


def note(name, secs, after=None):
    began = time.time()
    marks = sys.argv[1] + "-began"
    os.makedirs(marks, exist_ok=True)
    open(os.path.join(marks, name), "w").close()
    mine = own()
    # No input: a child that has the pipe this process reads would wait at its start.
    child = int(
        subprocess.run(
            [sys.executable, __file__, "-", "child"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
        ).stdout
    )
    time.sleep(secs)
    end = time.monotonic() + 60
    while after and not os.path.exists(os.path.join(marks, after)) and time.monotonic() < end:
        time.sleep(0.05)
    with open(os.path.join(sys.argv[1], name), "w") as f:
        json.dump([mine, child, began, time.time()], f)


def say(o):
    print("@drover " + json.dumps(o), flush=True)


def one(name, secs):
    note(name, secs)
    say({"done": name, "result": "pass"})


if sys.argv[2] == "child":
    print(own())
elif sys.argv[2] == "unit":
    note(sys.argv[3], float(sys.argv[4]), sys.argv[5] if len(sys.argv) > 5 else None)
else:
    with open(sys.argv[3]) as f:
        say({"units": json.load(f), "slots": int(sys.argv[4])})
    say({"listed": True, "v": "0.17"})
    for line in sys.stdin:
        if line.startswith("@drover "):
            m = json.loads(line[8:])
            if "run" in m:
                threading.Thread(target=one, args=(m["run"], float(sys.argv[5]))).start()
