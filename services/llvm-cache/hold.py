"""hold.py: the LLVM cache service of Lanes (spec/shared-services.md; spec/job-file.md section 6b).

    python hold.py [threads] [--install FOLDER]

twinBASIC's LLVM cache server is `<install>\\bin\\twinBASIC_win64.exe --cache=1`. Every
twinBASIC compiler on the machine finds it through one pipe, whose name the install's
compiler DLL holds, and compiles in it, on the server's own threads. A compiler that finds
none starts one inside its own job, and that one ends with the job while other builds use
it. So under Lanes it is a service, started by Warden outside every job.

This program makes sure a server answers, and holds on for as long as its standard input
stays open:

- it finds the install: the folder --install names, else the one of the IDE that TB_IDE
  names, else the newest `twinBASIC_IDE_BETA_<n>` on the Desktop that has a cache server;
- if the install's pipe is there it registers with the server behind it, whoever started it;
- if not, it takes the lock that every starter of the server takes, looks again, and
  starts the install's server with `threads` threads (2 unless said) and `--keepalive=0`;
- it registers itself: the server counts the registered processes, and ends by itself 15 s
  after the last of them has ended;
- it prints one line, `{"pipe":...,"serverPid":...,"holderPid":...,"started":...,
  "install":...,"threads":...}`, which is the service's `ready` line;
- it leaves when its standard input ends, and when the server goes away.

A server it found is its starter's, in its threads and in its end. A server it started is
in a job object of this program's own and ends when this program ends, however it ends.
Warden's job for the service is not enough: run as `python`, the Python install manager's
launcher puts the interpreter in a job that lets what it starts leave every job.

Exit codes: 0 left at the end of standard input; 1 no server could be reached or started,
or the server went away; 2 it was called wrongly, no install was found, or not on Windows.

The lock, the registration and the pipe's name follow the LLVM cache library (`llvm-cache.mjs`
and its README, "The contract"; the docs repository has a copy in `scripts/lib/llvm-cache/`),
written again here.

A temporary program (the owner, 2026-12-09): until an executable of the owner's holds by
itself. Standard library only.
"""

import json
import os
import random
import re
import subprocess
import sys
import threading
import time

PIPES = "\\\\.\\pipe\\"
PREFIX = "twinBASIC.LLVMCache.Registration.v"
LOCK = "tbtools.llvm-cache.start-lock.v"    # with the pipe's digits; tblaunch takes the same
FOLDER = re.compile(r"^twinBASIC_IDE_BETA_(\d+)$")
ACCESS_DENIED = 5           # the lock: another process has the pipe's first instance
PIPE_BUSY = 231             # the pipe has no instance free just now
SYNCHRONIZE = 0x00100000
# SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION: whoever listens on the pipe may learn who
# connects and may not act as them; any account can take a pipe's name first (the review of
# 0.21.2, WP-1, as `lanebase.connect`).
IDENTIFY_ONLY = 0x00100000 | 0x00010000
LOCK_WITHIN = 60.0          # seconds to wait for the starters' lock
START_WITHIN = 15.0         # seconds for a started server's pipe to appear
TRIES = 4


def fail(code, text):
    sys.stderr.write("llvm-cache hold: %s\n" % text)
    sys.stderr.flush()
    os._exit(code)


# ---- the install ---------------------------------------------------------------------------

def desktop():
    """The user's Desktop folder, as Windows says it."""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(520)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
            return buf.value
    except (OSError, AttributeError, ImportError):
        pass
    return os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"), "Desktop")


def server_exe(install):
    return os.path.join(install, "bin", "twinBASIC_win64.exe")


def installs(folder):
    """Every twinBASIC_IDE_BETA_<n> in `folder` that has the server's program, the newest
    first: [(n, its path)]."""
    found = []
    try:
        names = os.listdir(folder)
    except OSError:
        return found
    for name in names:
        m = FOLDER.match(name)
        path = os.path.join(folder, name)
        if m and os.path.isfile(server_exe(path)):
            found.append((int(m.group(1)), path))
    return sorted(found, reverse=True)


def pipe_name(install):
    """The registration pipe of an install, read from its compiler DLL as UTF-16 text; None
    if no DLL of it names one (an install from before the cache server, or no install)."""
    needle = PREFIX.encode("utf-16-le")
    for dll in ("twinBASIC_win64.dll", "twinBASIC_win32.dll"):
        try:
            with open(os.path.join(install, "bin", dll), "rb") as f:
                data = f.read()
        except OSError:
            continue
        at = data.find(needle)
        while at >= 0:
            digits = ""
            i = at + len(needle)
            while i + 1 < len(data) and data[i + 1] == 0 and 48 <= data[i] <= 57:
                digits += chr(data[i])
                i += 2
            if digits:
                return PIPES + PREFIX + digits
            at = data.find(needle, at + 1)
    return None


def choose(named):
    """(install, pipe): the install to start a server from, and its pipe."""
    if not named and os.environ.get("TB_IDE"):
        named = os.path.dirname(os.path.abspath(os.environ["TB_IDE"]))
    if named:
        install = os.path.abspath(named)
        if not os.path.isfile(server_exe(install)):
            fail(2, "no cache server's program at %s" % server_exe(install))
        pipe = pipe_name(install)
        if not pipe:
            fail(2, "the install at %s names no cache pipe: it is from before the LLVM cache"
                 % install)
        return install, pipe
    where = desktop()
    for _, install in installs(where):
        pipe = pipe_name(install)
        if pipe:
            return install, pipe
    fail(2, "no twinBASIC_IDE_BETA_<n> with a cache server in %s; --install or TB_IDE names "
            "one that lies elsewhere" % where)


# ---- the server ----------------------------------------------------------------------------

def exists(pipe):
    """Is the pipe there? By the list of pipes: a connection would cost the server a client."""
    name = pipe[len(PIPES):].lower()
    try:
        return any(n.lower() == name for n in os.listdir(PIPES))
    except OSError:
        return False


def open_pipe(pipe, within):
    """The pipe, open for reading and writing. A pipe whose every instance is busy is waited
    for up to `within` seconds; one that is not there raises FileNotFoundError at once. It is
    opened with CreateFile, which says ERROR_PIPE_BUSY: the C runtime's `open` says only
    EINVAL for it, and so the wait never ran (the review of 0.17.2, PL-2)."""
    import _winapi
    import msvcrt
    until = time.monotonic() + within
    while True:
        try:
            handle = _winapi.CreateFile(pipe, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0,
                                        _winapi.NULL, _winapi.OPEN_EXISTING, IDENTIFY_ONLY,
                                        _winapi.NULL)
            break
        except OSError as e:
            left = until - time.monotonic()
            if getattr(e, "winerror", None) != PIPE_BUSY or left <= 0:
                raise
        try:
            _winapi.WaitNamedPipe(pipe, max(1, int(min(left, 1.0) * 1000)))
        except OSError:
            time.sleep(0.02 + random.random() * 0.03)    # still busy, or gone: look again
    try:
        return open(msvcrt.open_osfhandle(handle, 0), "r+b", buffering=0)
    except OSError:
        _winapi.CloseHandle(handle)
        raise


def register(pipe, within=5.0):
    """Register this process with the server on `pipe`: (the open connection, the server's
    process id). Raises FileNotFoundError when no server serves the pipe."""
    conn = open_pipe(pipe, within)
    try:
        conn.write(os.urandom(32) + os.getpid().to_bytes(4, "little"))
        got = b""
        while len(got) < 4:
            more = conn.read(4 - len(got))
            if not more:
                raise FileNotFoundError("the pipe closed before the server answered")
            got += more
    except OSError:
        conn.close()
        raise
    return conn, int.from_bytes(got, "little")


def lock(pipe, within):
    """The starters' lock: the first instance of a pipe named after the registration pipe's
    version, which nobody connects to and which Windows frees when its holder ends.
    Returns the handle to close."""
    import _winapi
    name = PIPES + LOCK + re.search(r"(\d+)$", pipe).group(1)
    until = time.monotonic() + within
    while True:
        try:
            return _winapi.CreateNamedPipe(
                name, _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_FIRST_PIPE_INSTANCE,
                _winapi.PIPE_WAIT, _winapi.PIPE_UNLIMITED_INSTANCES, 0, 0, 0, _winapi.NULL)
            # Any number of instances: with one, Node's starter (llvm-cache.mjs, takeLock)
            # is told the pipe is busy, which it takes for a fault and not for the lock.
        except OSError as e:
            if getattr(e, "winerror", None) not in (ACCESS_DENIED, PIPE_BUSY):
                raise
            if time.monotonic() > until:
                fail(1, "the start lock %s was not freed within %d s" % (name, within))
        time.sleep(0.1)


def command(install, threads):
    return [server_exe(install), "--threads=%d" % threads, "--keepalive=0", "--cache=1"]


KEPT = []                   # the job of the server this program started: open until it ends


def job():
    """A job object that ends every process in it when its last handle closes, or None."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basic),
                    ("IoInfo", ctypes.c_ulonglong * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k = ctypes.WinDLL("kernel32")
    k.CreateJobObjectW.restype = ctypes.c_void_p
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                          wintypes.DWORD]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k.CreateJobObjectW(None, None)
    if not handle:
        return None
    info = Extended()
    info.BasicLimitInformation.LimitFlags = 0x2000          # KILL_ON_JOB_CLOSE
    if not k.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
        k.CloseHandle(handle)
        return None
    return handle


def bind(child):
    """Put a process started suspended in a job of this program's own, and let it run. The
    job's one handle is this program's, so the process ends when this program ends, however
    it ends: also when this program was itself let out of its service's job, as a `python`
    launcher lets out what the interpreter starts (topics/llvm-cache.md section 8h)."""
    import ctypes
    k = ctypes.WinDLL("kernel32")
    k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = [ctypes.c_void_p]
    try:
        handle = job()
        if not handle or not k.AssignProcessToJobObject(handle, int(child._handle)):
            sys.stderr.write("llvm-cache hold: the server could not be put in a job of its "
                             "own, and may outlive this program\n")
        if handle:
            KEPT.append(handle)
    finally:
        ntdll.NtResumeProcess(int(child._handle))


def start(install, threads, pipe):
    """Start the install's server, in a job that ends it with this program, and wait for its
    pipe."""
    child = subprocess.Popen(command(install, threads), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                             | 0x00000004)          # suspended, until it is in the job
    bind(child)
    until = time.monotonic() + START_WITHIN
    while not exists(pipe):
        if child.poll() is not None:
            fail(1, "the server ended with exit code %d before its pipe %s appeared"
                 % (child.returncode, pipe))
        if time.monotonic() > until:
            child.kill()
            fail(1, "%s did not appear within %d s of starting the server (process %d)"
                 % (pipe, START_WITHIN, child.pid))
        time.sleep(0.05)
    return child


def acquire(install, threads, pipe):
    """(the connection, the server's process id, whether this call started the server)."""
    import _winapi
    for _ in range(TRIES):
        if exists(pipe):
            try:
                return register(pipe) + (False,)
            except FileNotFoundError:
                pass                    # it went between the look and the connection
        held = lock(pipe, LOCK_WITHIN)
        try:
            started = False
            if not exists(pipe):        # looked again, now that no one else can start one
                start(install, threads, pipe)
                started = True
            try:
                return register(pipe) + (started,)
            except FileNotFoundError:
                continue
        finally:
            _winapi.CloseHandle(held)
    fail(1, "could not register with a cache server on %s" % pipe)


def gone(pid):
    """Wait until the process `pid` has ended. False if it cannot be watched."""
    import _winapi
    try:
        handle = _winapi.OpenProcess(SYNCHRONIZE, False, pid)
    except OSError:
        return False
    _winapi.WaitForSingleObject(handle, _winapi.INFINITE)
    return True


def main(argv):
    if os.name != "nt":
        fail(2, "the cache server runs on Windows")
    options = list(argv)
    named = None
    if "--install" in options:
        at = options.index("--install")
        if at + 1 >= len(options):
            fail(2, "--install needs a folder")
        named = options[at + 1]
        del options[at:at + 2]
    threads = 2
    if options:
        if len(options) > 1 or not options[0].isdigit() or not 1 <= int(options[0]) <= 64:
            fail(2, "usage: hold.py [threads, 1 to 64] [--install FOLDER]")
        threads = int(options[0])
    install, pipe = choose(named)
    try:
        conn, server, started = acquire(install, threads, pipe)
    except OSError as e:
        fail(1, "the cache server could not be reached on %s: %s" % (pipe, e))
    sys.stdout.write(json.dumps({"pipe": pipe, "serverPid": server, "holderPid": os.getpid(),
                                 "started": started, "install": install,
                                 "threads": threads if started else None}) + "\n")
    sys.stdout.flush()

    def asked_to_leave():
        try:
            while sys.stdin.buffer.read(4096):
                pass
        except (OSError, ValueError):
            pass
        os._exit(0)
    threading.Thread(target=asked_to_leave, daemon=True).start()
    # The connection stays open and nothing more is said on it. The server is watched as a
    # process: one that cannot be watched is held on to until this program is asked to leave.
    if gone(server):
        fail(1, "the cache server on %s (process %d) went away" % (pipe, server))
    threading.Event().wait()
    conn.close()


if __name__ == "__main__":
    main(sys.argv[1:])
