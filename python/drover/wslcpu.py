"""CPU time inside WSL: of a copy's cgroup (topics/wsl-cpu.md).

Each copy of a WSL process has a cgroup (start.py), whose `cpu.stat` has the CPU time of all that
ran in it, of processes that have ended too. One shell for each job stays inside WSL and reads it
when asked by a line: that takes about half a millisecond, where a `wsl.exe` for each reading would
take a tenth of a second. Drover's loop never waits for it: an answer is posted to the loop.

`GroupMeter` stands where a copy on Windows has its job object (`cpu.Meter`), and is asked the
same: but `seconds` is the latest answer, and not the time now.
"""

import subprocess
import threading

# A line is a number and a group's path; the answer is the number and the microseconds used, or
# `none` for a group that is not there. Only what the shell does itself: it starts nothing.
WSL_CPU = (
    "while read -r n g; do u=; "
    '{ while read -r k v; do [ "$k" != usage_usec ] || u=$v; done < "$g/cpu.stat"; } 2>/dev/null; '
    'echo "$n ${u:-none}"; done'
)
FIRST_WAIT = 5.0  # seconds a last reading is waited for while the shell has answered nothing yet
WAIT = 1.0  # and once it has


class Reader:
    """The shell of one job. `command` starts it; `posted(meter)` is called in a thread of its own
    for each answer, and with None once if the shell ended and was not closed."""

    def __init__(self, command, posted):
        self._posted = posted
        self._lock = threading.Lock()
        self._asked = {}  # number -> the meter it was asked for
        self._n = 0
        self.answers = False  # it has answered once
        self.over = self._closing = False
        self._popen = None
        try:
            self._popen = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            self.over = True
            posted(None)
            return
        self._thread = threading.Thread(target=self._read, name="wsl-cpu", daemon=True)
        self._thread.start()

    @property
    def wait(self):
        """Seconds that a last reading is waited for."""
        return WAIT if self.answers else FIRST_WAIT

    def ask(self, meter):
        """Ask for the CPU time of a meter's group. False if there is nobody to ask."""
        with self._lock:
            if self.over or self._closing:
                return False
            self._n += 1
            self._asked[self._n] = meter
            try:
                self._popen.stdin.write(b"%d %s\n" % (self._n, meter.group.encode("utf-8")))
                self._popen.stdin.flush()
            except (OSError, ValueError):
                del self._asked[self._n]
                return False  # its end comes from the thread that reads
        return True

    def _read(self):
        try:
            for raw in iter(self._popen.stdout.readline, b""):
                number, _, used = raw.decode("ascii", "replace").strip().partition(" ")
                with self._lock:
                    meter = self._asked.pop(int(number) if number.isdigit() else 0, None)
                if meter is not None:
                    self.answers = True
                    meter.told(int(used) / 1e6 if used.isdigit() else None)
                    self._posted(meter)
        finally:
            self._popen.stdout.close()
            with self._lock:
                self.over, left = True, list(self._asked.values())
                self._asked.clear()
            for meter in left:
                meter.told(None)  # nobody waits for an answer that will not come
            if not self._closing:
                self._posted(None)

    def close(self):
        """End the shell: it goes once its input has ended."""
        with self._lock:
            self._closing = True
        if self._popen is None:
            return
        try:
            self._popen.stdin.close()
        except OSError:
            pass
        try:
            self._popen.wait(2)
        except subprocess.TimeoutExpired:
            self._popen.kill()
            self._popen.wait()
        self._thread.join(2)


class GroupMeter:
    """The CPU time of one copy's cgroup, as last read."""

    def __init__(self, reader, group, copy, now):
        self.reader, self.group, self.copy = reader, group, copy
        self.at = now  # when the latest reading was asked for
        self._used = None
        self._cond = threading.Condition()
        self._flying = 0  # readings asked for and not answered
        self._last = None  # when the last reading, of a unit or of the copy, is given up

    def seconds(self):
        """CPU seconds by the latest reading, or None with none."""
        return self._used

    @property
    def asked(self):
        return self._flying > 0

    def ask(self, now):
        with self._cond:
            self._flying += 1
            self.at = now
        if not self.reader.ask(self):
            self.told(None)

    def told(self, used):
        """The answer to one reading, in the reader's thread."""
        with self._cond:
            self._flying -= 1
            if used is not None:
                self._used = max(used, self._used or 0.0)
            self._cond.notify_all()

    def settled(self, now):
        """Whether the time used up to the first call is known, or is not to be had in time. The
        first call asks for it, and a call after a True begins anew."""
        if self._last is None:
            self._last = now + self.reader.wait
            self.ask(now)
        if self._flying and now < self._last:
            return False
        self._last = None
        return True

    @property
    def until(self):
        """When `settled` gives the reading up; None while none is waited for."""
        return self._last

    def read(self, now):
        """Read now, and wait for it: for a thread that is not the loop."""
        self.ask(now)
        return self._used if self.wait(self.reader.wait) else None

    def wait(self, secs):
        """Wait up to `secs` seconds until nothing asked is unanswered. False if it was not."""
        with self._cond:
            return self._cond.wait_for(lambda: not self._flying, max(0.0, secs))

    # What a job object does beside: priority is the group's weight, said with a unit's folder,
    # and the group is ended by a command of its own (`Launcher.wsl_end`).
    def priority(self, cls, hold=True):
        return True

    def end(self):
        return False

    def close(self):
        pass
