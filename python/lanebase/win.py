"""Windows, through ctypes: job objects, a process started suspended, process handles, named pipes.

Nothing here is called on another system but `pipe_there`, which then says no, and
`JobObject.new`, which then gives None. Nothing is loaded before it is first used, so that a
test program that imports `drover.process` inside WSL loads no Windows library.
"""

import os
import sys

SUSPENDED = 0x00000004          # CREATE_SUSPENDED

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
        k.QueryInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                                wintypes.DWORD, ctypes.c_void_p]
        k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                              wintypes.DWORD]
        k.TerminateJobObject.argtypes = [ctypes.c_void_p, wintypes.UINT]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.OpenProcess.restype = ctypes.c_void_p
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.TerminateProcess.argtypes = [ctypes.c_void_p, wintypes.UINT]
        k.WaitForSingleObject.restype = wintypes.DWORD
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        k.OpenThread.restype = ctypes.c_void_p
        k.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.GetThreadTimes.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p] * 4
        _K = k
    return _K


def _structures():
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):          # JOBOBJECT_BASIC_LIMIT_INFORMATION
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):       # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("BasicLimitInformation", Basic),
                    ("IoInfo", ctypes.c_ulonglong * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class Account(ctypes.Structure):        # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
        _fields_ = [("TotalUserTime", ctypes.c_longlong),
                    ("TotalKernelTime", ctypes.c_longlong),
                    ("ThisPeriodTotalUserTime", ctypes.c_longlong),
                    ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
                    ("TotalPageFaultCount", wintypes.DWORD),
                    ("TotalProcesses", wintypes.DWORD),
                    ("ActiveProcesses", wintypes.DWORD),
                    ("TotalTerminatedProcesses", wintypes.DWORD)]

    return Basic, Extended, Account


class JobObject:
    """A job object of Windows. One made with `kill_on_close` ends every process in it when its
    last handle closes; one made without has no limits but a priority while `priority` holds
    it, and closing it ends nothing."""

    def __init__(self, handle):
        self._h = handle

    @classmethod
    def new(cls, kill_on_close=False):
        """A new job object, or None where there is none to be had."""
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
            info.BasicLimitInformation.LimitFlags = 0x2000          # KILL_ON_JOB_CLOSE
            if not k.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
                k.CloseHandle(handle)
                return None
        return cls(handle)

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

    def seconds(self):
        """CPU seconds used so far by every process that is or was in the job; None if unknown."""
        import ctypes
        a = _structures()[2]()
        if not self._h or not kernel().QueryInformationJobObject(
                self._h, 1, ctypes.byref(a), ctypes.sizeof(a), None):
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
        for flags in (0x20,) if hold else (0x20, 0):       # JOB_OBJECT_LIMIT_PRIORITY_CLASS
            limits = _structures()[0](LimitFlags=flags, PriorityClass=cls if flags else 0)
            good = bool(kernel().SetInformationJobObject(
                self._h, 2, ctypes.byref(limits), ctypes.sizeof(limits))) and good
        return good

    def end(self):
        """End every process in the job, at once. False if that could not be done."""
        return bool(self._h and kernel().TerminateJobObject(self._h, 1))

    def close(self):
        if self._h:
            kernel().CloseHandle(self._h)
            self._h = None


def resume(popen):
    """Let a process that was started suspended run."""
    import ctypes
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = [ctypes.c_void_p]
    ntdll.NtResumeProcess(int(popen._handle))


def open_process(pid):
    """A handle that tells when the process has exited, and by which it can be ended; or None.
    It stays this process's even if the number is given out again."""
    if os.name != "nt" or not isinstance(pid, int):
        return None
    k = kernel()
    # SYNCHRONIZE | PROCESS_TERMINATE, or SYNCHRONIZE alone where ending it is not allowed.
    return k.OpenProcess(0x00100001, False, pid) or k.OpenProcess(0x00100000, False, pid) or None


def end_process(handle, code):
    """End the process with the exit code `code`. True if allowed."""
    return bool(kernel().TerminateProcess(handle, code))


def exited(handle):
    return kernel().WaitForSingleObject(handle, 0) == 0


def close_handle(handle):
    kernel().CloseHandle(handle)


def pipe_there(name):
    """Does a named pipe of this name exist? Asked without opening it, which would use up an
    instance that a client is meant to get."""
    tail = name.replace("/", "\\").rsplit("\\", 1)[-1].lower()
    try:
        return any(n.lower() == tail for n in os.listdir("\\\\.\\pipe\\"))
    except OSError:
        return False
