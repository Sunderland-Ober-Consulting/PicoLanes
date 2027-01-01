"""A stand-in for a tool whose width follows the lanes (job-file.md section 6c).

    follow.py MODE [SECONDS [LAG [DELAY]]]

greedy   takes every lane of its width at once; told a narrower one, it keeps what it holds for
         LAG seconds, as long work would, and then comes down to it
pool     as greedy, and as a pool of workers does: every 0.15 s it says one lane fewer, a
         worker having ended, and 0.03 s later one more again, if its width still has room
idle     follows, and never holds more than one lane
silent   says nothing
deaf     as idle, its standard input closed before it says the first word
breach   says it holds one lane more than its width
stale    names a width that Drover never told it
garbled  says a `held` that is not a number

It waits DELAY seconds before it says anything, so that a test can have another process speak
first. With FOLLOW_AFTER set, to another one's FOLLOW_LOG, it first waits until that one has
been told a width: DELAY alone counts from each one's own start, and on a busy machine the one
that was to speak first can start the later. With FOLLOW_AFTER_WIDTH set too, it waits until that
one has been told that very width, which Warden may grant in more than one pass. It then runs
for SECONDS and exits with 0. With FOLLOW_LOG set, every width it reads is added to that file as
a line.

With FOLLOW_RESTS set to a width, `greedy` is that until it has been told that width or more, and
from then on holds one lane, as `idle`. An `idle` one may say that it uses one of two before the
rest of what it would be given has come, and is then never told more.

With FOLLOW_SEEN set, its SECONDS begin once the widths named there have been told, in that order,
with others between them or not: LOG=7,4|LOG=1,2, each LOG a FOLLOW_LOG, its own or another's. So
a test need not guess how long is long enough. It waits 60 s for them at most, and the test then
finds that they were not told.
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
greedy = mode in ("greedy", "pool")
rests = int(os.environ.get("FOLLOW_RESTS", "0"))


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
    global width, held, greedy
    for line in sys.stdin:
        if not line.startswith("@drover "):
            continue
        n = json.loads(line[len("@drover ") :]).get("width")
        if n is None:
            continue
        note("width %d" % n)
        with lock:
            width = n
            if rests and n >= rests:
                greedy, held = False, 1
            if greedy and n >= held:
                held = n
            say(held, width)
        if greedy and held > n:
            threading.Thread(target=lower, daemon=True).start()


def dip():
    global held
    while True:
        time.sleep(0.12)
        with lock:
            if held < 1:
                continue
            held -= 1
            say(held, width)
        time.sleep(0.03)
        with lock:
            if held < width:
                held += 1
                say(held, width)


def told(path, width):
    try:
        with open(path, encoding="utf-8") as f:
            return any(line.startswith("width ") and width in (None, line.split()[1]) for line in f)
    except OSError:
        return False


def seen(wanted):
    path, widths = wanted.rsplit("=", 1)
    try:
        with open(path, encoding="utf-8") as f:
            # A line that is being written has no end yet.
            told = iter([line.split()[1] for line in f if line.endswith("\n")])
    except OSError:
        return False
    return all(w in told for w in widths.split(","))


note("first %d" % width)
after = os.environ.get("FOLLOW_AFTER")
end = time.time() + 20
while after and not told(after, os.environ.get("FOLLOW_AFTER_WIDTH")) and time.time() < end:
    time.sleep(0.02)
time.sleep(delay)
if mode == "deaf":
    os.close(0)
if mode != "silent":
    with lock:
        held = width if greedy else min(1, width)
        if mode == "breach":
            say(width + 1, width)
        elif mode == "stale":
            say(1, width + 7)
        elif mode == "garbled":
            sys.stdout.write('\n@drover {"held":"two","width":1}\n')
            sys.stdout.flush()
        else:
            say(held, width)
    if mode != "deaf":
        threading.Thread(target=read, daemon=True).start()
    if mode == "pool":
        threading.Thread(target=dip, daemon=True).start()
print("working")
sys.stdout.flush()
wanted, end = os.environ.get("FOLLOW_SEEN"), time.time() + 60
while wanted and time.time() < end and not all(map(seen, wanted.split("|"))):
    time.sleep(0.02)
time.sleep(seconds)
# At once, and with no line half said: an interpreter that shuts down while one of the threads
# holds standard output's buffer ends the process as a crash (seen 2026-12-11 on a full machine).
lock.acquire()
sys.stdout.flush()
os._exit(0)
