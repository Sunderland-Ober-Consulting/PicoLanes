"""CPU time on Windows: of a copy's whole process tree, and of one thread.

A copy of a process is started suspended, put in a job object of its own (nested in the one that
contains the run), and resumed; so everything it starts is in that job from its first instant, and
the job's account is the tree's CPU time, user and kernel, of processes that have ended too. The
job has no limits of its own: closing it ends nothing.

Windows charges a thread a whole clock tick, 15.6 ms, when the clock finds it running, so a figure
below about half a second says little.

Inside WSL and on other systems nothing is measured here: `Meter.new()` gives None.
"""

import sys

SUSPENDED = 0x00000004          # CREATE_SUSPENDED

_K = None


def _kernel():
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
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.TerminateJobObject.argtypes = [ctypes.c_void_p, wintypes.UINT]
        k.OpenThread.restype = ctypes.c_void_p
        k.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.GetThreadTimes.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p] * 4
        _K = k
    return _K


class Meter:
    """The job object round one copy of a process."""

    def __init__(self, handle):
        self._h = handle

    @classmethod
    def new(cls):
        if sys.platform != "win32":
            return None
        try:
            handle = _kernel().CreateJobObjectW(None, None)
        except OSError:
            handle = None
        return cls(handle) if handle else None

    def add(self, popen):
        """Put a process, just started and still suspended, in the job. False if it cannot be."""
        return bool(_kernel().AssignProcessToJobObject(self._h, int(popen._handle)))

    def seconds(self):
        """CPU seconds used so far by every process that is or was in the job; None if unknown."""
        import ctypes
        from ctypes import wintypes

        class Account(ctypes.Structure):       # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
            _fields_ = [("TotalUserTime", ctypes.c_longlong),
                        ("TotalKernelTime", ctypes.c_longlong),
                        ("ThisPeriodTotalUserTime", ctypes.c_longlong),
                        ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
                        ("TotalPageFaultCount", wintypes.DWORD),
                        ("TotalProcesses", wintypes.DWORD),
                        ("ActiveProcesses", wintypes.DWORD),
                        ("TotalTerminatedProcesses", wintypes.DWORD)]

        a = Account()
        if not self._h or not _kernel().QueryInformationJobObject(
                self._h, 1, ctypes.byref(a), ctypes.sizeof(a), None):
            return None
        return (a.TotalUserTime + a.TotalKernelTime) / 1e7

    def end(self):
        """End every process in the job, at once. False if that could not be done."""
        return bool(self._h and _kernel().TerminateJobObject(self._h, 1))

    def close(self):
        if self._h:
            _kernel().CloseHandle(self._h)
            self._h = None


def resume(popen):
    """Let a process that was started suspended run."""
    import ctypes
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = [ctypes.c_void_p]
    ntdll.NtResumeProcess(int(popen._handle))


def thread_clock():
    """A function that gives the CPU seconds the calling thread has used so far, and that any
    thread may call while this one lives; or None where that cannot be had."""
    import threading
    import time
    try:
        if sys.platform == "win32":
            import ctypes
            k = _kernel()
            handle = k.OpenThread(0x0800, False, threading.get_native_id())   # query limited
            if not handle:
                return None

            def read():
                t = (ctypes.c_ulonglong * 4)()
                if not k.GetThreadTimes(handle, ctypes.byref(t, 0), ctypes.byref(t, 8),
                                        ctypes.byref(t, 16), ctypes.byref(t, 24)):
                    return None
                return (t[2] + t[3]) / 1e7
            return read
        clock = time.pthread_getcpuclockid(threading.get_ident())
        return lambda: time.clock_gettime(clock)
    except (AttributeError, OSError):
        return None
