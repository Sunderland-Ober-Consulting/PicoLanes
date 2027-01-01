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
        k.GetNamedPipeClientProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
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
        self.keeper = None  # who puts back what leaves it (launchers.py), if it is watched
        # What left it and could not be put back, by the keeper: {pid: a handle that ends it},
        # ended with the job by `end`, and let go by `close`: a handle closed by a Warden that
        # hands its services over ends nothing.
        self.held = {}

    @classmethod
    def new(cls, kill_on_close=False, keep=False):
        """A new job object, or None where there is none to be had. With `keep`, what leaves it
        through the Python install manager's launcher is put back, or ended with it
        (launchers.py)."""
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
            from .launchers import KEEPER

            job.keeper = KEEPER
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

    def peaks(self):
        """The most memory committed so far, in bytes, as (by the largest single process that is
        or was in the job, by all in it together); None if unknown. Windows keeps both with no
        limit set."""
        import ctypes

        x = _structures()[1]()
        if not self._h or not kernel().QueryInformationJobObject(
            self._h, 9, ctypes.byref(x), ctypes.sizeof(x), None
        ):
            return None
        return x.PeakProcessMemoryUsed, x.PeakJobMemoryUsed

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
        if self.keeper is not None:
            self.keeper.end_held(self)
        return bool(self._h and kernel().TerminateJobObject(self._h, 1))

    def close(self):
        if self.keeper is not None:
            self.keeper.forget(self)
        if self._h:
            kernel().CloseHandle(self._h)
            self._h = None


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


def interrupt_time():
    """The seconds that every processor together has spent on interrupts and the kernel's deferred
    calls since the start of the machine, which no process is charged with; None if it cannot be
    had."""
    import ctypes
    import struct

    if os.name != "nt":
        return None
    # SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION, 48 bytes for each processor: the idle, kernel, user,
    # deferred calls' and interrupts' time, and a count.
    buf, got = ctypes.create_string_buffer(48 * 1024), ctypes.c_ulong()
    ask = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    if ask(8, buf, len(buf), ctypes.byref(got)) or not got.value:
        return None
    return sum(sum(x[3:5]) for x in struct.iter_unpack("<5q8x", buf.raw[: got.value])) / 1e7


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


def _poll(fd, ms):
    """Off Windows: whether `fd` has bytes to read or has come to its end, waiting `ms` for it, or
    with None as long as it takes. `select` takes no descriptor above 1023, and such a pipe was
    taken for ended (the review of 0.29.0, LX-14)."""
    import select

    look = select.poll()
    look.register(fd, select.POLLIN)
    return bool(look.poll(ms))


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
            # As on Windows, the wait takes nothing from the pipe: bytes written into a waiting
            # `os.read` left the pipe before it returned, and `idle` took them to be handed on.
            self._gen += 1
            self._waiting = True
            try:
                _poll(self._h, None)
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
        `poll` for the wait and the look."""
        with self._lock:
            gen = self._gen
            if self._h is None or not self._waiting:
                return False
            if os.name != "nt":
                try:
                    empty = not _poll(self._h, 0)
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


def user_name():
    """The name of the account this process runs as, or None if Windows does not say."""
    import ctypes
    from ctypes import wintypes

    get = ctypes.WinDLL("advapi32", use_last_error=True).GetUserNameW
    get.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(wintypes.DWORD)]
    room = wintypes.DWORD(257)  # UNLEN and the end
    name = ctypes.create_unicode_buffer(room.value)
    return name.value if get(name, ctypes.byref(room)) else None


def pipe_client(handle):
    """The process at the other end of a named pipe's server handle, or None if Windows does not
    say."""
    import ctypes
    from ctypes import wintypes

    pid = wintypes.DWORD(0)
    ok = kernel().GetNamedPipeClientProcessId(handle, ctypes.byref(pid))
    return pid.value if ok and pid.value else None


def pipe_there(name):
    """Does a named pipe of this name exist? Asked without opening it, which would use up an
    instance that a client is meant to get."""
    tail = name.replace("/", "\\").rsplit("\\", 1)[-1].lower()
    try:
        return any(n.lower() == tail for n in os.listdir("\\\\.\\pipe\\"))
    except OSError:
        return False
