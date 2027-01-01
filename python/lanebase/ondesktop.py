"""A process started on a desktop that is not its parent's. `subprocess` has no word for it: what a
`STARTUPINFO` of Python's says of a desktop is not read, and a child starts on its parent's, also if
the thread that starts it is on another (tried on 2027-01-01)."""

import ctypes
import subprocess
from ctypes import wintypes

UNICODE_ENVIRONMENT = 0x00000400
EXTENDED_STARTUPINFO = 0x00080000
USE_STD_HANDLES = 0x00000100
HANDLE_LIST = 0x00020002  # PROC_THREAD_ATTRIBUTE_HANDLE_LIST


class _Startup(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("reserved", wintypes.LPWSTR),
        ("desktop", wintypes.LPWSTR),
        ("title", wintypes.LPWSTR),
        ("place", wintypes.DWORD * 7),
        ("flags", wintypes.DWORD),
        ("show", wintypes.WORD),
        ("more", wintypes.WORD),
        ("bytes", ctypes.c_void_p),
        ("handles", ctypes.c_void_p * 3),
        ("attributes", ctypes.c_void_p),  # of STARTUPINFOEX
    ]


class _Started(ctypes.Structure):
    _fields_ = [
        ("process", wintypes.HANDLE),
        ("thread", wintypes.HANDLE),
        ("pid", wintypes.DWORD),
        ("tid", wintypes.DWORD),
    ]


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.InitializeProcThreadAttributeList.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    k.UpdateProcThreadAttribute.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    k.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    k.CreateProcessW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


def _create(line, handles, flags, env, cwd, desktop):
    """CreateProcess, with `handles` as its standard ones and no other handle let in."""
    k = _kernel()
    size = ctypes.c_size_t()
    k.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    attributes = ctypes.create_string_buffer(size.value)
    if not k.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        once = list(dict.fromkeys(handles))
        let_in = (ctypes.c_void_p * len(once))(*once)
        if not k.UpdateProcThreadAttribute(
            attributes, 0, HANDLE_LIST, let_in, ctypes.sizeof(let_in), None, None
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        startup = _Startup(
            cb=ctypes.sizeof(_Startup),
            desktop="WinSta0\\" + desktop,
            flags=USE_STD_HANDLES,
            handles=(ctypes.c_void_p * 3)(*handles),
            attributes=ctypes.addressof(attributes),
        )
        block = None
        if env is not None:
            text = "".join("%s=%s\0" % kv for kv in env.items()) + "\0"
            block = ctypes.create_unicode_buffer(text, len(text))
        started = _Started()
        if not k.CreateProcessW(
            None,
            ctypes.create_unicode_buffer(line),
            None,
            None,
            True,
            flags | UNICODE_ENVIRONMENT | EXTENDED_STARTUPINFO,
            block,
            cwd,
            ctypes.byref(startup),
            ctypes.byref(started),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        k.CloseHandle(started.thread)
        return started.process, started.pid
    finally:
        k.DeleteProcThreadAttributeList(attributes)


class Popen(subprocess.Popen):
    """`subprocess.Popen` on `desktop`, with all three standard handles given. It stands in for the
    one step of `Popen`'s that makes the process, which has had this form since Python 3.7."""

    def __init__(self, *args, desktop, **members):
        self._desktop = desktop
        super().__init__(*args, **members)

    def _execute_child(
        self,
        args,
        executable,
        preexec_fn,
        close_fds,
        pass_fds,
        cwd,
        env,
        startupinfo,
        creationflags,
        shell,
        *pipes,
    ):
        p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite = pipes[:6]
        line = args if isinstance(args, str) else subprocess.list2cmdline(args)
        handles = [int(h) for h in (p2cread, c2pwrite, errwrite)]
        try:
            process, self.pid = _create(line, handles, creationflags, env, cwd, self._desktop)
        finally:
            # The child has its own of these. What is this process's is kept.
            self._close_pipe_fds(p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite)
        self._child_created = True
        self._handle = subprocess.Handle(process)
