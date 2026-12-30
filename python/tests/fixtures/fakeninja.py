"""Stands in for ninja in the runner's tests, so that they need no ninja on the machine.

    fakeninja.py new|late|old|regen|slow EDGES SECONDS [LONG]

`new` behaves as ninja 1.13 does under a jobserver, as measured on 2026-11-29 on Windows: it opens
the semaphore named in MAKEFLAGS (on Linux a fifo, by ninja's documentation), says so, keeps one
slot of its own, takes a token for every further edge, looks for tokens only at its start and when
an edge ends, and gives a token back as its edge
ends. `old` behaves as 1.12 does: it ignores the semaphore and starts every edge at once. Both
print one status line per finished edge, in the form NINJA_STATUS asks for. `regen` is `new`
after a pass that brings the manifest up to date, as CMake's build does (measured on ninja
1.13.2, 2026-12-03): two status lines of that pass, one edge at a time, come before it says it
found the jobserver. `slow` is `old` given -j1: it ignores the semaphore and runs one edge at a
time. `late` is `new` whose word that it found the jobserver
comes only with its first status line, as the real ninja's did through a pipe (ninja 1.13.2,
2026-12-06, a build of one edge of ten seconds; topics/following-width.md section 19).

With LONG, the first edge takes that many seconds and the others SECONDS.

With FAKE_NINJA_START set to a number of seconds, it waits that long before it looks at the
semaphore, as a ninja slow to start under load does.

With FAKE_NINJA_HOLD set to `FILE;FROM;MOST` in its environment, every edge from number FROM on
takes, after its SECONDS, until FILE is there, MOST seconds more at most: the build has work for
as long as a test needs it, as a build of long edges would, and its short edges again once the
test has made FILE.

With FAKE_NINJA_FAIL set to `FILE;EDGES;LONG`, a build that finds no FILE makes it, runs EDGES
edges of which the first takes LONG seconds, and fails: a first try that winds down before its end.
The next one finds FILE and runs as its arguments say.

Every edge notes its start and end as an empty file in the folder DROVER_TEST_TIMES names: two
writers that append to one file lose lines on Windows.
"""

import ctypes
import os
import queue
import sys
import threading
import time


class WinTokens:
    def __init__(self, name):
        self.k = k = ctypes.WinDLL("kernel32")
        k.OpenSemaphoreW.restype = ctypes.c_void_p
        k.OpenSemaphoreW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k.ReleaseSemaphore.argtypes = [ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p]
        self.sem = k.OpenSemaphoreW(0x1F0003, False, name)
        if not self.sem:
            raise OSError("no such semaphore")

    def take(self):
        return self.k.WaitForSingleObject(self.sem, 0) == 0

    def give(self):
        self.k.ReleaseSemaphore(self.sem, 1, None)


class FifoTokens:
    def __init__(self, name):
        if not name.startswith("fifo:"):
            raise OSError("no fifo")
        self.r = os.open(name[5:], os.O_RDONLY | os.O_NONBLOCK)
        self.w = os.open(name[5:], os.O_WRONLY | os.O_NONBLOCK)

    def take(self):
        try:
            return len(os.read(self.r, 1)) == 1
        except BlockingIOError:
            return False

    def give(self):
        os.write(self.w, b"+")


def note(what, name):
    open(
        os.path.join(os.environ["DROVER_TEST_TIMES"], "%s %s %.3f" % (what, name, time.time())), "w"
    ).close()


def main():
    kind, edges, secs = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
    time.sleep(float(os.environ.get("FAKE_NINJA_START", "0")))
    long = float(sys.argv[4]) if len(sys.argv) > 4 else secs
    fail, code = os.environ.get("FAKE_NINJA_FAIL", "").split(";"), 0
    if len(fail) == 3 and not os.path.exists(fail[0]):
        open(fail[0], "w").close()
        edges, long, code = int(fail[1]), float(fail[2]), 1
    status = os.environ.get("NINJA_STATUS", "[%f/%t] ")
    sem = None
    if kind == "regen":
        for i, what in enumerate(("Re-checking globbed directories...", "Re-running CMake...")):
            line = status.replace("%f", str(i)).replace("%t", "2").replace("%r", "1")
            print(line + what, flush=True)
            time.sleep(0.2)
        kind = "new"
    found = None
    late, kind = kind == "late", "new" if kind == "late" else kind
    if kind == "new":
        flags = os.environ.get("MAKEFLAGS", "")
        name = [w.split("=", 1)[1] for w in flags.split() if w.startswith("--jobserver-auth=")]
        if name:
            try:
                sem = (WinTokens if sys.platform == "win32" else FifoTokens)(name[0])
            except OSError:
                pass
            if sem and late:
                found = "ninja: Jobserver mode detected: " + flags
            elif sem:
                print("ninja: Jobserver mode detected: " + flags, flush=True)
    ended = queue.Queue()

    hold = os.environ.get("FAKE_NINJA_HOLD", "").split(";")

    def edge(i, token):
        note("+edge", "e%02d" % i)
        time.sleep(secs if i else long)
        if len(hold) == 3 and i >= int(hold[1]):
            end = time.time() + float(hold[2])
            while not os.path.exists(hold[0]) and time.time() < end:
                time.sleep(0.02)
        note("-edge", "e%02d" % i)
        ended.put((i, token))

    started = finished = running = 0
    own_slot_used = False
    while finished < edges:
        while started < edges:
            token = False
            if kind == "slow":
                if running:
                    break
            elif kind == "old" or not sem:
                pass
            elif not own_slot_used:
                own_slot_used = True
            elif sem.take():
                token = True
            else:
                break
            threading.Thread(target=edge, args=(started, token), daemon=True).start()
            started += 1
            running += 1
        i, token = ended.get()
        if token:
            sem.give()
        elif sem:
            own_slot_used = False
        finished += 1
        if found:
            print(found, flush=True)
            found = None
        line = status.replace("%f", str(finished)).replace("%t", str(edges))
        print(line.replace("%r", str(running)) + "edge e%02d" % i, flush=True)
        running -= 1
    return code


if __name__ == "__main__":
    sys.exit(main())
