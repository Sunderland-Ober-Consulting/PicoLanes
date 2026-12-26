"""System load (topics/system-load.md; owner, 2026-12-08): while a job holds the resource
`system-load`, the lanes to share are the machine's logical processors and two more, and
Warden keeps every lane that nothing has busy with busywork of its own. The raised count is
the dispatcher's (`dispatch.py`, `budget`); here are the processes that spin.

One process for each lane that has ever been free at once while the resource was held, kept
until it has been let go for `KEPT` seconds. Each spins from the word `spin` to the word `rest`
(`spin.py`). A lane in busywork is free to the dispatcher: its spinner is told to rest in the
pass that grants it."""

import os
import subprocess
import sys

import lanebase

NAME = lanebase.LOAD  # the name a job file asks for
KEY = "m|" + NAME  # the resource in the dispatcher: one for the machine
BELOW_NORMAL = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)  # as Drover's processes
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
KEPT = 10.0  # seconds the spinners rest, with system load let go, before they are ended


def lanes():
    """The lanes to share while the resource is held."""
    return lanebase.PROCESSORS + 2  # those Warden may use (owner, 2026-12-26, "Usable everywhere")


class Spinners:
    def __init__(self, say=lambda text: None):
        self.say = say
        self.procs = []  # every one started and not known to be gone
        self.spinning = 0  # the first so many of them spin
        self.failed = False

    def _start(self):
        try:
            return subprocess.Popen(
                [
                    sys.executable,
                    os.path.join(os.path.dirname(os.path.abspath(__file__)), "spin.py"),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=BELOW_NORMAL | NO_WINDOW,
            )
        except OSError as e:
            if not self.failed:
                self.failed = True
                self.say("warden: busywork cannot be started: %s" % e)
            return None

    @staticmethod
    def _tell(proc, word):
        try:
            proc.stdin.write(word + b"\n")
            proc.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def set(self, n):
        """Have `n` lanes in busywork, no more and no fewer. Returns how many spin."""
        n = max(0, n)
        alive, spun = [], 0
        for i, proc in enumerate(self.procs):  # one that went by itself is dropped
            if proc.poll() is None:
                alive.append(proc)
                spun += i < self.spinning
            else:
                self._reap(proc)
        self.procs, self.spinning = alive, spun
        while self.spinning > n:  # rest first: a lane was granted
            self.spinning -= 1
            self._tell(self.procs[self.spinning], b"rest")
        while self.spinning < n:
            if self.spinning == len(self.procs):
                proc = self._start()
                if proc is None:
                    break
                self.procs.append(proc)
            if not self._tell(self.procs[self.spinning], b"spin"):
                self._end(self.procs.pop(self.spinning))
                continue
            self.spinning += 1
        return self.spinning

    @staticmethod
    def _reap(proc):
        """A spinner that has gone by itself: close what is left of it."""
        try:
            proc.stdin.close()
        except OSError:
            pass

    @staticmethod
    def _end(proc):
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass

    def close(self):
        """End every spinner: the resource was let go a while ago, or Warden leaves."""
        procs, self.procs, self.spinning = self.procs, [], 0
        for proc in procs:
            self._end(proc)
