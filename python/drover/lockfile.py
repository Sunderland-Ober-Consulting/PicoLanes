"""The lock file that a tree request names (`lock`; spec/job-file.md section 6): held for the job's
run, so that a program outside PicoLanes that locks the same byte and the job shut each other out
(the owner, 2026-12-30, "Approve, build it"; topics/tree-lock-file.md).

Windows frees the lock when this process ends, however it ends. What the job starts does not
inherit the file's handle, and would otherwise keep the lock.
"""

import json
import os
import time

OFFSET, LENGTH = 1 << 30, 1  # the byte locked: far past the record, which can be read meanwhile
TRY_FOR, TRY_EACH = 1.0, 0.02  # seconds: a program that only tests the lock has it for an instant
HELD = (13, 36)  # EACCES, EDEADLOCK: what `msvcrt.locking` says of a byte that is locked


class LockFile:
    """One such file. `take` says why it could not be had, or None; `give` frees it."""

    def __init__(self, tree, name):
        self.name = name  # as the job file has it
        self.path = os.path.join(tree, *name.split("/"))
        self.fd = None

    def take(self, who):
        import msvcrt

        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_BINARY)
        except OSError as e:
            return "%s cannot be opened: %s" % (self.name, e.strerror or e)
        try:
            until = time.monotonic() + TRY_FOR
            while True:
                try:
                    os.lseek(fd, OFFSET, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, LENGTH)
                    break
                except OSError as e:
                    if e.errno not in HELD:
                        raise
                if time.monotonic() >= until:
                    os.close(fd)
                    return "%s is held by another program%s" % (self.name, self._holder())
                time.sleep(TRY_EACH)
            os.lseek(fd, 0, os.SEEK_SET)
            os.ftruncate(fd, 0)
            os.write(fd, json.dumps(record(who)).encode("utf-8"))
        except OSError as e:
            os.close(fd)
            return "%s cannot be locked: %s" % (self.name, e.strerror or e)
        self.fd = fd
        return None

    def give(self):
        if self.fd is not None:
            os.close(self.fd)  # the lock goes with the handle
            self.fd = None

    def _holder(self):
        """Who has it, by the record at the file's start, for a program that writes one."""
        try:
            with open(self.path, encoding="utf-8") as f:
                rec = json.loads(f.read(4096))
            said = [" ".join(str(rec[k]).split())[:80] for k in ("pid", "who", "since")]
        except (OSError, ValueError, KeyError, TypeError):
            return ""
        return ": pid %s, %s, since %s" % tuple(said)


def record(who):
    return {"pid": os.getpid(), "who": who, "since": time.strftime("%Y-%m-%d %H:%M:%S")}


def problem(name):
    """What is wrong with a `lock` of a job file, or None."""
    if not isinstance(name, str) or not name:
        return "must be a path from the tree's root, such as `build/checkout.lock`"
    if "\\" in name or ":" in name:
        return "must be a path from the tree's root, with `/` between its parts"
    if any(part in ("", ".", "..") for part in name.split("/")):
        return "must be a path to a file inside the tree, from the tree's root"
    return None


def of_job(job):
    """The lock files that the header's `needs` name, each once."""
    out = {}
    for it in job.needs:
        if isinstance(it, dict) and it.get("lock"):
            lock = LockFile(os.path.realpath(os.path.join(job.root, it["tree"])), it["lock"])
            out.setdefault(os.path.normcase(lock.path), lock)
    return list(out.values())
