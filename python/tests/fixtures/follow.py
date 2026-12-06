"""A stand-in for a tool whose width follows the lanes (job-file.md section 6c).

    follow.py MODE [SECONDS [LAG [DELAY]]]

greedy   takes every lane of its width at once; told a narrower one, it keeps what it holds for
         LAG seconds, as long work would, and then comes down to it
idle     follows, and never holds more than one lane
silent   says nothing
breach   says it holds one lane more than its width
stale    names a width that Drover never told it
garbled  says a `held` that is not a number

It waits DELAY seconds before it says anything, so that a test can have another process speak
first. It then runs for SECONDS and exits with 0. With FOLLOW_LOG set, every width it reads is added to that
file as a line.
"""
import json
import os
import sys
import threading
import time

mode = sys.argv[1]
seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
lag = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
delay = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
lock = threading.Lock()
width = int(os.environ["DROVER_WIDTH"])
held = 0


def note(text):
    if os.environ.get("FOLLOW_LOG"):
        with open(os.environ["FOLLOW_LOG"], "a", encoding="utf-8") as f:
            f.write(text + "\n")


def say(h, w):
    sys.stdout.write("\n@drover " + json.dumps({"held": h, "width": w}) + "\n")
    sys.stdout.flush()


def lower():
    global held
    time.sleep(lag)
    with lock:
        if held > width:
            held = width
            say(held, width)


def read():
    global width, held
    for line in sys.stdin:
        if not line.startswith("@drover "):
            continue
        n = json.loads(line[len("@drover "):]).get("width")
        if n is None:
            continue
        note("width %d" % n)
        with lock:
            width = n
            if mode == "greedy" and n >= held:
                held = n
            say(held, width)
        if mode == "greedy" and held > n:
            threading.Thread(target=lower, daemon=True).start()


note("first %d" % width)
time.sleep(delay)
if mode != "silent":
    with lock:
        held = width if mode == "greedy" else min(1, width)
        if mode == "breach":
            say(width + 1, width)
        elif mode == "stale":
            say(1, width + 7)
        elif mode == "garbled":
            sys.stdout.write('\n@drover {"held":"two","width":1}\n')
            sys.stdout.flush()
        else:
            say(held, width)
    threading.Thread(target=read, daemon=True).start()
print("working")
sys.stdout.flush()
time.sleep(seconds)
