"""What Drover needs off Windows, on Linux above all (topics/linux.md): a lock that is free when
its holder dies, the user's own folders, a session for each process it starts and its group's
end, and Drover as a subreaper of what leaves them. Nothing here is used on Windows.

Standard library only.
"""

import atexit
import os
import signal
import stat
import sys
import tempfile
import threading

LINUX = sys.platform.startswith("linux")


def user_folder(base):
    """`base`/drover-<uid>, made if it is not there, the user's alone: one that is no folder, or
    another user's, is refused with OSError, and one of the user's is made 0700. A file system
    that keeps no modes, such as a Windows drive inside WSL, shows it writable by all after that,
    and it is taken: there no user of Linux is kept out of anything."""
    path = os.path.join(base, "drover-%d" % os.getuid())
    os.makedirs(path, mode=0o700, exist_ok=True)
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise OSError("%s is not a folder of this user's" % path)
    if st.st_mode & 0o077:
        os.chmod(path, 0o700)
    return path


def temp_base():
    """Where a run's job folders and logs go: <temp>/drover-<uid> (the owner, 2026-12-26)."""
    return user_folder(tempfile.gettempdir())


def lock_folder():
    """Where the user's locks are: $XDG_RUNTIME_DIR/drover, else /tmp/drover-<uid>, whatever
    TMPDIR says, so that two runs of one user find the same (the owner, 2026-12-26)."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isdir(runtime):
        path = os.path.join(runtime, "drover")
        os.makedirs(path, mode=0o700, exist_ok=True)
        return path
    return user_folder("/tmp")


class FileLock:
    """A lock of the user's, by `fcntl.flock` on a file: free when its holder dies. As a named
    mutex of Windows, it is held by a thread: a second take in the thread that holds it counts
    up, and a take in another thread, or another process, is refused while it is held."""

    _held = {}  # (path, thread) -> [descriptor, count], over every FileLock of the process
    _guard = threading.Lock()

    def __init__(self, name):
        self.path = os.path.join(lock_folder(), name + ".lock")
        self.held = 0

    def take(self):
        import fcntl

        if self.held:
            self.held += 1
            return True
        key = (self.path, threading.get_ident())
        with FileLock._guard:
            got = FileLock._held.get(key)
            if got is not None:
                got[1] += 1
                self.held = 1
                return True
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                return False
            FileLock._held[key] = [fd, 1]
        self.held = 1
        return True

    def give(self):
        if not self.held:
            return
        self.held -= 1
        if self.held:
            return
        key = (self.path, threading.get_ident())
        with FileLock._guard:
            got = FileLock._held.get(key)
            if got is None:
                return
            got[1] -= 1
            if got[1] <= 0:
                del FileLock._held[key]
                os.close(got[0])  # the lock goes with the descriptor


# ---------------------------------------------------------------------- sessions and their end

_groups = set()  # the sessions started here whose processes may live on: their leaders' pids
_groups_lock = threading.Lock()
_at_exit = False


def session():
    """What Popen is given for a process that is to have a session of its own: its group is
    ended whole (`end_group`), and a terminal's Ctrl+C reaches Drover and not it."""
    return {"start_new_session": True}


def started(popen):
    """Note a process started with `session()`: its group is ended at this process's exit, if
    nothing ended it before, as a job object of Windows would."""
    global _at_exit
    with _groups_lock:
        _groups.add(popen.pid)
        if not _at_exit:
            atexit.register(end_all_groups)
            _at_exit = True


KILL = getattr(signal, "SIGKILL", 9)


def end_group(popen, sig=KILL):
    """End every process of `popen`'s session, its leader too, also once the leader has exited:
    a group outlives its leader while any of it runs, and its number is not given to another
    process until all of it has gone. True if the group was there."""
    try:
        os.killpg(popen.pid, sig)
        there = True
    except (ProcessLookupError, PermissionError):
        there = False
    if popen.poll() is None:
        try:
            popen.kill()
        except OSError:
            pass
    if not there:
        with _groups_lock:
            _groups.discard(popen.pid)
    return there


def end_all_groups():
    """End what is left of every session started here."""
    with _groups_lock:
        left = list(_groups)
        _groups.clear()
    for pid in left:
        try:
            os.killpg(pid, KILL)
        except (ProcessLookupError, PermissionError):
            pass


def subreaper():
    """Make this process the one that what its children leave behind comes back to, rather than
    the system's first process (Linux's PR_SET_CHILD_SUBREAPER). True if it is."""
    if not LINUX:
        return False
    import ctypes

    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(36, 1, 0, 0, 0) == 0  # PR_SET_CHILD_SUBREAPER
    except (OSError, AttributeError):
        return False


def _children():
    """The pids of this process's children, as /proc has them."""
    me, out = os.getpid(), []
    try:
        names = os.listdir("/proc")
    except OSError:
        return out
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name, "rb") as f:
                text = f.read()
        except OSError:
            continue
        # pid (comm) state ppid ...: the name may hold spaces and parentheses.
        rest = text[text.rfind(b")") + 2 :].split()
        if len(rest) > 1 and int(rest[1]) == me:
            out.append(int(name))
    return out


def end_children(rounds=20):
    """End every child of this process, what came back to it as a subreaper among them, and
    reap them; again while new ones come back, as their own children are handed on. For a
    Drover that is the program, at its end: in a process that is more than Drover it would
    end that program's children too."""
    for _ in range(rounds):
        kids = _children()
        if not kids:
            return
        for pid in kids:
            for kill in (os.killpg, os.kill):
                try:
                    kill(pid, KILL)
                except (ProcessLookupError, PermissionError):
                    pass
        for pid in kids:
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass
