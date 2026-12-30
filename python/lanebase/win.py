"""Windows, through ctypes: job objects, a process started suspended, process handles, named pipes,
and a pipe for a child's output that can be looked into while it is read (`ReadPipe`).

Nothing here is called on another system but `pipe_there`, which then says no, and
`JobObject.new`, which then gives None. Nothing is loaded before it is first used, so that a
test program that imports `drover.process` inside WSL loads no Windows library.
"""

import os
import sys

SUSPENDED = 0x00000004  # CREATE_SUSPENDED
NORMAL, HIGH = 0x20, 0x80  # priority classes; above HIGH is only real time

_K = None


def kernel():
    """kernel32, with the prototypes of what this package and its users call."""
    global _K
    if _K is None:
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = ctypes.c_void_p
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.QueryInformationJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        k.SetInformationJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        k.TerminateJobObject.argtypes = [ctypes.c_void_p, wintypes.UINT]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.GetNamedPipeServerProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        k.OpenProcess.restype = ctypes.c_void_p
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.TerminateProcess.argtypes = [ctypes.c_void_p, wintypes.UINT]
        k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
        k.DuplicateHandle.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        k.WaitForSingleObject.restype = wintypes.DWORD
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        k.OpenThread.restype = ctypes.c_void_p
        k.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.GetThreadTimes.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p] * 4
        k.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p] * 4
        k.QueryFullProcessImageNameW.argtypes = [
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_wchar_p,
            ctypes.POINTER(wintypes.DWORD),
        ]
        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.K32EnumProcesses.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        _K = k
    return _K


_S = None


def _structures():
    """The job object's structures, made once: made for every call, they were a sixth of what
    Drover spent on a unit of 10 ms, whose meter is read twice (2026-12-18)."""
    global _S
    if _S is None:
        _S = _make_structures()
    return _S


def _make_structures():
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):  # JOBOBJECT_BASIC_LIMIT_INFORMATION
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [
            ("BasicLimitInformation", Basic),
            ("IoInfo", ctypes.c_ulonglong * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class Account(ctypes.Structure):  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
        _fields_ = [
            ("TotalUserTime", ctypes.c_longlong),
            ("TotalKernelTime", ctypes.c_longlong),
            ("ThisPeriodTotalUserTime", ctypes.c_longlong),
            ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
            ("TotalPageFaultCount", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    return Basic, Extended, Account


class JobObject:
    """A job object of Windows. One made with `kill_on_close` ends every process in it when its
    last handle closes; one made without has no limits but a priority while `priority` holds
    it, and closing it ends nothing."""

    def __init__(self, handle):
        self._h = handle
        # What left it and could not be put back, by the keeper: {pid: a handle that ends it},
        # ended with the job by `end`, and let go by `close`: a handle closed by a Warden that
        # hands its services over ends nothing.
        self.held = {}

    @classmethod
    def new(cls, kill_on_close=False, keep=False):
        """A new job object, or None where there is none to be had. With `keep`, what leaves it
        through the Python install manager's launcher is put back, or ended with it (`_Keeper`)."""
        if sys.platform != "win32":
            return None
        try:
            k = kernel()
            handle = k.CreateJobObjectW(None, None)
        except OSError:
            return None
        if not handle:
            return None
        if kill_on_close:
            import ctypes

            info = _structures()[1]()
            info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
            if not k.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
                k.CloseHandle(handle)
                return None
        return cls.given(handle, keep)

    @classmethod
    def given(cls, handle, keep=False):
        """The job object of `handle`, watched by the keeper with `keep`."""
        job = cls(handle)
        if keep:
            KEEPER.watch(job)
        return job

    @property
    def handle(self):
        return self._h

    def add(self, popen):
        """Put a process, just started and still suspended, in the job. False if it cannot be."""
        return self.add_handle(int(popen._handle))

    def add_handle(self, handle):
        return bool(self._h and kernel().AssignProcessToJobObject(self._h, handle))

    def add_self(self):
        """Put this process in the job. False if it cannot be."""
        return self.add_handle(kernel().GetCurrentProcess())

    def take(self, pid):
        """Put the running process `pid` in the job. False if it cannot be."""
        k = kernel()
        h = k.OpenProcess(0x0101, False, pid)  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
        if not h:
            return False
        try:
            return self.add_handle(h)
        finally:
            k.CloseHandle(h)

    def pids(self):
        """The processes in the job now, those of the jobs nested in it too; [] if unknown."""
        import ctypes
        from ctypes import wintypes

        n = 64
        while self._h:

            class Ids(ctypes.Structure):  # JOBOBJECT_BASIC_PROCESS_ID_LIST
                _fields_ = [
                    ("assigned", wintypes.DWORD),
                    ("listed", wintypes.DWORD),
                    ("ids", ctypes.c_size_t * n),
                ]

            got = Ids()
            if kernel().QueryInformationJobObject(
                self._h, 3, ctypes.byref(got), ctypes.sizeof(got), None
            ):
                return list(got.ids[: got.listed])
            if ctypes.get_last_error() != 234 or n >= 65536:  # ERROR_MORE_DATA
                return []
            n *= 4
        return []

    def seconds(self):
        """CPU seconds used so far by every process that is or was in the job; None if unknown."""
        import ctypes

        a = _structures()[2]()
        if not self._h or not kernel().QueryInformationJobObject(
            self._h, 1, ctypes.byref(a), ctypes.sizeof(a), None
        ):
            return None
        return (a.TotalUserTime + a.TotalKernelTime) / 1e7

    def priority(self, cls, hold=True):
        """Give every process in the job the priority class `cls`, at once, and while `hold`
        also what they start, which Windows would begin at normal priority under a parent that
        is above it. Without `hold` they are left with it, and may change it themselves. False
        if it could not be done. It sets the job's basic limits whole: not for a job made with
        `kill_on_close`, whose flag it would clear."""
        import ctypes

        if not self._h:
            return False
        good = True
        for flags in (0x20,) if hold else (0x20, 0):  # JOB_OBJECT_LIMIT_PRIORITY_CLASS
            limits = _structures()[0](LimitFlags=flags, PriorityClass=cls if flags else 0)
            good = (
                bool(
                    kernel().SetInformationJobObject(
                        self._h, 2, ctypes.byref(limits), ctypes.sizeof(limits)
                    )
                )
                and good
            )
        return good

    def end(self):
        """End every process in the job, at once, and what the keeper holds of it. False if that
        could not be done."""
        KEEPER.end_held(self)
        return bool(self._h and kernel().TerminateJobObject(self._h, 1))

    def close(self):
        KEEPER.forget(self)
        if self._h:
            kernel().CloseHandle(self._h)
            self._h = None


# The Python install manager's launcher is a packaged app, which its alias in WindowsApps
# starts. Started by a process in a job, it is outside that job; put in it, the interpreter it
# starts is outside; and so is what the interpreter starts. The older `py` launcher, which makes
# the same job of its own, keeps them in (topics/llvm-cache.md section 8h, trials of 2026-12-20).
LAUNCHERS = ("\\windowsapps\\pythonsoftwarefoundation.python",)


def strays(parents, inside, launchers, began):
    """The processes to put back in a job: the `launchers` (pids, of the whole machine) that a
    process `inside` it started, and what any launcher in it or started so started, down the
    tree, that are not `inside` it. `parents` is {pid: its parent's pid} of every process;
    `began(pid)` its start, or None. A process that began before the one its parent's number
    names has a parent that is gone, whose number was given out again: it is not followed."""

    def child(pid, parent):
        b, pb = began(pid), began(parent)
        return pid != parent and b is not None and pb is not None and b >= pb

    out, roots = [], []
    for pid in launchers:
        if pid in inside:
            roots.append(pid)
        elif parents.get(pid) in inside and child(pid, parents[pid]):
            roots.append(pid)
            out.append(pid)
    children = {}
    for pid, parent in parents.items():
        if pid != parent:
            children.setdefault(parent, []).append(pid)
    seen, todo = set(roots), list(roots)
    while todo:
        parent = todo.pop()
        for pid in children.get(parent, ()):
            if pid in seen or not child(pid, parent):
                continue
            seen.add(pid)
            if pid not in inside:
                out.append(pid)
            todo.append(pid)
    return out


def processes():
    """The numbers of every process now; [] if they cannot be had."""
    import ctypes
    from ctypes import wintypes

    k, n = kernel(), 1024
    while n <= 1 << 20:
        ids, got = (wintypes.DWORD * n)(), wintypes.DWORD()
        if not k.K32EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got)):
            return []
        if got.value < ctypes.sizeof(ids):
            return list(ids[: got.value // ctypes.sizeof(wintypes.DWORD)])
        n *= 4
    return []


def image(pid):
    """The full path of process `pid`'s program, or None."""
    import ctypes
    from ctypes import wintypes

    k = kernel()
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(len(buf))
        return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else None
    finally:
        k.CloseHandle(h)


def parents():
    """{pid: its parent's pid} of every process now; {} if that cannot be told."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):  # PROCESSENTRY32W
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    k = kernel()
    snap = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return {}
    try:
        e = Entry(dwSize=ctypes.sizeof(Entry))
        out, ok = {}, k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out[e.th32ProcessID] = e.th32ParentProcessID
            ok = k.Process32NextW(snap, ctypes.byref(e))
        return out
    finally:
        k.CloseHandle(snap)


class _Keeper:
    """Puts back in its job what leaves it through the install manager's launcher (the owner,
    2026-12-20: "Both: resolve and recapture"). While it watches a job that has a process in it,
    a thread lists the machine's processes every `PERIOD` seconds and reads the program of each
    new one; only while a launcher runs anywhere does it read their parents. What runs between a
    stray's start and the next look is not the job's: its CPU time then, and a short process
    altogether. What a stray starts once it is back stays in. What Windows will not put back, a
    launcher that a process in the job started and the interpreter a launcher in it started, is
    held and ended by the job's `end`; the interpreter ends with its launcher. A launcher that
    takes the number of a process that ended since the last look is not seen as one."""

    PERIOD = 0.2

    def __init__(self):
        import threading

        self._jobs = set()
        self._lock = threading.Lock()  # a job is not closed while it is looked at
        self._thread = None
        self._launcher = {}  # pid: whether it is a launcher, of the processes at the last look
        self.taken = 0  # strays put back so far

    def watch(self, job):
        import threading

        with self._lock:
            self._jobs.add(job)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="keeper", daemon=True)
                self._thread.start()

    def forget(self, job):
        """Stop watching `job`, which is being closed, and let go of what it holds."""
        with self._lock:
            self._jobs.discard(job)
            self._let_go(job, False)

    def end_held(self, job):
        with self._lock:
            self._let_go(job, True)

    @staticmethod
    def _let_go(job, end):
        held, job.held = job.held, {}
        for h in held.values():
            if end:
                end_process(h, 1)
            close_handle(h)

    def _run(self):
        import time

        while True:
            time.sleep(self.PERIOD)
            with self._lock:
                try:
                    self.look()
                except OSError:
                    pass

    def look(self):
        """Look once; the caller holds the lock. Returns how many were put back."""
        jobs = [(job, set(job.pids())) for job in self._jobs]
        jobs = [(job, inside) for job, inside in jobs if inside]
        if not jobs:
            self._launcher = {}  # numbers not followed meanwhile may be given out again
            return 0
        known, self._launcher = self._launcher, {}
        for pid in processes():
            is_one = known.get(pid)
            if is_one is None:
                path = (image(pid) or "").lower()
                is_one = any(name in path for name in LAUNCHERS)
            self._launcher[pid] = is_one
        launchers = [pid for pid, is_one in self._launcher.items() if is_one]
        if not launchers:
            return 0
        table, n = parents(), 0
        for job, inside in jobs:
            for pid, h in list(job.held.items()):
                if exited(h):
                    close_handle(h)
                    del job.held[pid]
            for pid in strays(table, inside, launchers, process_began):
                if job.take(pid):
                    n += 1
                elif pid not in job.held:
                    # A launcher that a process in the job started, or the interpreter a
                    # launcher in it started: Windows refuses either (access denied). It is
                    # ended with the job, and the interpreter with its launcher.
                    h = open_process(pid)
                    if h:
                        job.held[pid] = h
        self.taken += n
        return n


KEEPER = _Keeper()


def resume(popen):
    """Let a process that was started suspended run."""
    import ctypes

    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = [ctypes.c_void_p]
    ntdll.NtResumeProcess(int(popen._handle))


_ROOM = 1 << 20  # bytes for the table of processes, as last needed


def no_error_dialogs():
    """Have Windows show no dialog box for a program it cannot start or that crashes, for this
    process and all that it starts: the start fails and the crash ends it, where each would wait
    for somebody to close the box. Whether they are shown is taken from who started this process."""
    if os.name == "nt":
        k = kernel()
        # SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX
        k.SetErrorMode(k.GetErrorMode() | 0x0001 | 0x0002)


def process_table():
    """{pid: (made, CPU seconds, its parent's pid, its program's name)} of every process now, by
    one call that opens none of them; {} if it cannot be had. `made` is in the system's steps of
    100 ns; process 0 is the idle time of every processor."""
    global _ROOM
    import ctypes
    import struct

    if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
        return {}
    ask = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    need = ctypes.c_ulong()
    for _ in range(8):
        buf = ctypes.create_string_buffer(_ROOM)
        got = ask(5, buf, _ROOM, ctypes.byref(need)) & 0xFFFFFFFF  # SystemProcessInformation
        if got != 0xC0000004:  # STATUS_INFO_LENGTH_MISMATCH: more came since
            break
        _ROOM = max(_ROOM, need.value) + (1 << 18)
    if got:
        return {}
    base, raw, at, out = ctypes.addressof(buf), memoryview(buf), 0, {}
    while True:
        # SYSTEM_PROCESS_INFORMATION: the times, the name's length and place, the two pids.
        after = struct.unpack_from("<I", raw, at)[0]
        made, user, kernel_, length, name, pid, parent = struct.unpack_from(
            "<qqqH6xQ8xQQ", raw, at + 32
        )
        text = bytes(raw[name - base : name - base + length]).decode("utf-16-le", "replace")
        out[pid] = (made, (user + kernel_) / 1e7, parent, text if name else "Idle")
        if not after:
            return out
        at += after


def open_process(pid):
    """A handle that tells when the process has exited, and by which it can be ended; or None.
    It stays this process's even if the number is given out again."""
    if os.name != "nt" or not isinstance(pid, int):
        return None
    k = kernel()
    # SYNCHRONIZE | PROCESS_TERMINATE, or SYNCHRONIZE alone where ending it is not allowed.
    return k.OpenProcess(0x00100001, False, pid) or k.OpenProcess(0x00100000, False, pid) or None


def process_began(pid):
    """When process `pid` was made, by the machine's clock in seconds, or None if it cannot be
    told."""
    if os.name != "nt" or not isinstance(pid, int):
        return None
    import ctypes

    k = kernel()
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        times = [ctypes.c_ulonglong() for _ in range(4)]
        if not k.GetProcessTimes(h, *(ctypes.byref(t) for t in times)):
            return None
        return times[0].value / 1e7 - 11644473600.0  # from 1601, in steps of 100 ns
    finally:
        k.CloseHandle(h)


def affinity_count():
    """The logical processors this process may run on, by its affinity mask; None where the mask
    cannot say it: off Windows, or on a machine of more than one processor group, whose mask
    covers one group only."""
    if os.name != "nt":
        return None
    import ctypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)  # its own: the prototypes are set here
    k.GetActiveProcessorGroupCount.restype = ctypes.c_ushort
    if k.GetActiveProcessorGroupCount() > 1:
        return None
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.GetProcessAffinityMask.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.POINTER(ctypes.c_size_t),
    ]
    mine, system = ctypes.c_size_t(), ctypes.c_size_t()
    if not k.GetProcessAffinityMask(
        k.GetCurrentProcess(), ctypes.byref(mine), ctypes.byref(system)
    ):
        return None
    return bin(mine.value).count("1") or None


def own_priority(cls):
    """Give this process the priority class `cls`. What it starts is at normal priority, also
    under one that is above it. True if it could be done."""
    k = kernel()
    return bool(k.SetPriorityClass(k.GetCurrentProcess(), cls))


def end_process(handle, code):
    """End the process with the exit code `code`. True if allowed."""
    return bool(kernel().TerminateProcess(handle, code))


def exited(handle):
    return kernel().WaitForSingleObject(handle, 0) == 0


def close_handle(handle):
    kernel().CloseHandle(handle)


def exit_code(handle):
    """The exit code of the process, or None while it runs."""
    from ctypes import byref, wintypes

    code = wintypes.DWORD()
    if not exited(handle) or not kernel().GetExitCodeProcess(handle, byref(code)):
        return None
    return code.value


def copy_handles(pid, handles):
    """Handles of process `pid`, copied into this one: all of them, or OSError and none. They mean
    the same objects with the same rights, and live on when that process goes."""
    import ctypes

    k, got = kernel(), []
    source = k.OpenProcess(0x0040, False, pid)  # PROCESS_DUP_HANDLE
    if not source:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        for handle in handles:
            mine = ctypes.c_void_p()
            # DUPLICATE_SAME_ACCESS; not inherited by what this process starts
            if not k.DuplicateHandle(
                source, handle, k.GetCurrentProcess(), ctypes.byref(mine), 0, False, 2
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            got.append(mine.value)
    except BaseException:
        for handle in got:
            k.CloseHandle(handle)
        raise
    finally:
        k.CloseHandle(source)
    return got


_API = None


def _pipe_api():
    """kernel32's pipe calls, with their prototypes, and the OVERLAPPED structure."""
    global _API
    if _API is None:
        import ctypes
        from ctypes import wintypes

        k = kernel()
        v, d = ctypes.c_void_p, wintypes.DWORD
        k.CreateNamedPipeW.restype = v
        k.CreateNamedPipeW.argtypes = [ctypes.c_wchar_p, d, d, d, d, d, d, v]
        k.CreateFileW.restype = v
        k.CreateFileW.argtypes = [ctypes.c_wchar_p, d, d, v, d, d, v]
        k.CreateEventW.restype = v
        k.CreateEventW.argtypes = [v, wintypes.BOOL, wintypes.BOOL, ctypes.c_wchar_p]
        k.ConnectNamedPipe.argtypes = [v, v]
        k.ReadFile.argtypes = [v, v, d, v, v]
        k.GetOverlappedResult.argtypes = [v, v, v, wintypes.BOOL]
        k.PeekNamedPipe.argtypes = [v, v, d, v, v, v]
        k.ResetEvent.argtypes = [v]

        class Overlapped(ctypes.Structure):
            _fields_ = [
                ("Internal", ctypes.c_size_t),
                ("InternalHigh", ctypes.c_size_t),
                ("Offset", d),
                ("OffsetHigh", d),
                ("hEvent", v),
            ]

        _API = k, Overlapped
    return _API


class ReadPipe:
    """A pipe for a child's output that one thread reads while another asks, without waiting,
    whether it is all read (`idle`). On Windows its read end is opened for overlapped I/O: on a
    handle opened for synchronous I/O, a read that waits holds the handle, and `PeekNamedPipe`
    beside it waits for that read, for as long as the child writes nothing (found with the
    review of 0.17.2, RU9). `child` is what Popen is given for the stream; `close_child`
    closes this process's copy of it once the child has started, and `close` the rest, by the
    thread that reads."""

    _serial = 0

    def __init__(self, read, child, event=None):
        import threading

        self._h, self.child, self._event = read, child, event
        self._lock = threading.Lock()  # `idle` never looks at a handle being closed
        self._waiting = False  # the reading thread waits for bytes
        self._gen = 0  # its waits so far

    @classmethod
    def new(cls):
        """A new pipe, or None if none can be had."""
        if os.name != "nt":
            r, w = os.pipe()
            return cls(r, w)
        import ctypes
        import msvcrt

        k, Overlapped = _pipe_api()
        bad = ctypes.c_void_p(-1).value
        cls._serial += 1
        name = "\\\\.\\pipe\\lanes-out-%d-%d-%s" % (os.getpid(), cls._serial, os.urandom(6).hex())
        # PIPE_ACCESS_INBOUND | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE; a byte
        # pipe that refuses remote clients, of one instance, with 64 kB of room.
        read = k.CreateNamedPipeW(name, 0x1 | 0x40000000 | 0x80000, 0x8, 1, 0, 65536, 0, None)
        if read in (None, bad):
            return None
        write = k.CreateFileW(name, 0x40000000, 0, None, 3, 0, None)  # GENERIC_WRITE, OPEN_EXISTING
        event = k.CreateEventW(None, True, False, None)
        if write in (None, bad) or not event:
            for h in (read, write, event):
                if h and h != bad:
                    k.CloseHandle(h)
            return None
        ov = Overlapped(hEvent=event)
        if (
            not k.ConnectNamedPipe(read, ctypes.byref(ov)) and ctypes.get_last_error() != 535
        ):  # ERROR_PIPE_CONNECTED: the write end is open
            for h in (read, write, event):
                k.CloseHandle(h)
            return None
        return cls(read, msvcrt.open_osfhandle(write, os.O_WRONLY), event)

    def close_child(self):
        if self.child is not None:
            try:
                os.close(self.child)
            except OSError:
                pass
            self.child = None

    def read(self, n):
        """Up to `n` bytes, waiting for them; b"" at the pipe's end. One thread reads."""
        if os.name != "nt":
            import select

            # As on Windows, the wait takes nothing from the pipe: bytes written into a waiting
            # `os.read` left the pipe before it returned, and `idle` took them to be handed on.
            self._gen += 1
            self._waiting = True
            try:
                select.select([self._h], [], [])
            except (OSError, ValueError):
                return b""
            finally:
                self._waiting = False
            try:
                return os.read(self._h, n)
            except OSError:
                return b""
        import ctypes
        from ctypes import wintypes

        k, Overlapped = _pipe_api()
        got = wintypes.DWORD(0)
        while True:
            # Wait by a read of no bytes, which takes nothing from the pipe: bytes written into
            # a waiting read of some size may leave the pipe before the read's event is set
            # (not shown, but not ruled out), and `idle` could not tell they had gone. So bytes
            # leave the pipe only by the read below, made once this thread has stopped waiting.
            self._gen += 1
            self._waiting = True
            try:
                if not self._overlapped(k, Overlapped, None, 0, got):
                    return b""  # the pipe's end (ERROR_BROKEN_PIPE)
            finally:
                self._waiting = False
            avail = wintypes.DWORD(0)
            if not k.PeekNamedPipe(self._h, None, 0, None, ctypes.byref(avail), None):
                return b""
            if avail.value:
                break
        buf = ctypes.create_string_buffer(min(n, avail.value))
        if not self._overlapped(k, Overlapped, buf, len(buf), got):
            return b""
        return buf.raw[: got.value]

    def _overlapped(self, k, Overlapped, buf, n, got):
        """One read, waited for. False at the pipe's end or on a fault."""
        import ctypes

        ov = Overlapped(hEvent=self._event)
        k.ResetEvent(self._event)
        ok = k.ReadFile(self._h, buf, n, None, ctypes.byref(ov))
        if ok or ctypes.get_last_error() == 997:  # ERROR_IO_PENDING
            ok = k.GetOverlappedResult(self._h, ctypes.byref(ov), ctypes.byref(got), True)
        return bool(ok)

    def idle(self):
        """True if the reading thread waits for bytes and the pipe is empty: what was written
        before this call has been read and handed on by that thread. Bytes leave the pipe only
        by a read the thread makes once it has stopped waiting, so a wait that is the same
        before the look and after it (`_gen`) had nothing to take; elsewhere the same, with
        `select` for the wait and the look."""
        with self._lock:
            gen = self._gen
            if self._h is None or not self._waiting:
                return False
            if os.name != "nt":
                import select

                try:
                    empty = not select.select([self._h], [], [], 0)[0]
                except (OSError, ValueError):
                    return False
            else:
                import ctypes
                from ctypes import wintypes

                k, _ = _pipe_api()
                avail = wintypes.DWORD(0)
                empty = (
                    bool(k.PeekNamedPipe(self._h, None, 0, None, ctypes.byref(avail), None))
                    and not avail.value
                )
            return empty and self._waiting and self._gen == gen

    def close(self):
        with self._lock:
            h, self._h = self._h, None
        if h is None:
            return
        if os.name != "nt":
            os.close(h)
            return
        k, _ = _pipe_api()
        k.CloseHandle(h)
        if self._event:
            k.CloseHandle(self._event)
            self._event = None


def pipe_there(name):
    """Does a named pipe of this name exist? Asked without opening it, which would use up an
    instance that a client is meant to get."""
    tail = name.replace("/", "\\").rsplit("\\", 1)[-1].lower()
    try:
        return any(n.lower() == tail for n in os.listdir("\\\\.\\pipe\\"))
    except OSError:
        return False
