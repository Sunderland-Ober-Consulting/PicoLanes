"""A process that stays until its standard input ends. It prints its process id once it is ready.

    stays.py [DESKTOP]      with a window on that desktop

The process id is its own word: what starts it may have started a launcher of Python's."""

import ctypes
import os
import sys
from ctypes import wintypes


def window(desktop):
    """A window on `desktop`, which this thread joins first: it has none yet."""
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.OpenDesktopW.restype = wintypes.HANDLE
    u.OpenDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    u.SetThreadDesktop.argtypes = [wintypes.HANDLE]
    u.CreateWindowExW.restype = wintypes.HWND
    u.CreateWindowExW.argtypes = (
        [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        + [ctypes.c_int] * 4
        + [wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    )
    handle = u.OpenDesktopW(desktop, 0, False, 0x10000000)  # GENERIC_ALL
    if not handle or not u.SetThreadDesktop(handle):
        raise ctypes.WinError(ctypes.get_last_error())
    if not u.CreateWindowExW(0, "STATIC", "stays", 0, 0, 0, 9, 9, None, None, None, None):
        raise ctypes.WinError(ctypes.get_last_error())


if len(sys.argv) > 1:
    window(sys.argv[1])
print(os.getpid(), flush=True)
sys.stdin.read()
