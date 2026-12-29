"""Why a Warden ended, on record in its log (owner, 2026-12-29: "1+2").

Windows ends every program at a logoff and a shutdown. It says so first, but only to a program
that has a window, and Warden has none: `Listener` gives it one that is never shown, on a thread
of its own, and what Windows says is logged. And `before` reads the log of a Warden that starts,
for whether the one before it said how it ended: one that a power cut, a fault below Python or
the Task Manager ended could not.
"""

import os
import re
import threading
import time

QUERY, END = 0x11, 0x16  # WM_QUERYENDSESSION, WM_ENDSESSION
LOGOFF = 0x80000000  # ENDSESSION_LOGOFF, in the message's lParam
TAIL = 1 << 20  # bytes of a log's end that are looked through

BEGAN = re.compile(
    r"warden: release \S+, running from .*?, process (\d+) (?:listening|has taken over)"
)
# How a Warden says that it ends. The second row is of releases before `ENDS`.
ENDS = "warden: process %d ends: %s"
SAID = (
    r"warden: process %d ends: ",
    r"warden: (?:CRASHED in|asked to stop)|by --abort, with",
)


def words(flags):
    """What Windows is doing, by the lParam of WM_ENDSESSION."""
    return "Windows logs the user off" if flags & LOGOFF else "Windows shuts down or starts again"


class Listener:
    """`said(words)` is called, on a thread of its own, as Windows is about to end this process.
    Windows waits for it to return, for a few seconds. Where no window can be had, nothing is."""

    def __init__(self, said):
        self.said, self.window = said, None
        self.ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="goodbye", daemon=True)
        self._thread.start()

    def _run(self):
        try:
            self._listen()
        except Exception:  # it only records: no reason for Warden to end
            pass
        finally:
            self.ready.set()

    def _listen(self):
        import ctypes
        from ctypes import wintypes as w

        user = ctypes.WinDLL("user32", use_last_error=True)
        module = ctypes.WinDLL("kernel32").GetModuleHandleW
        module.restype, module.argtypes = w.HMODULE, [w.LPCWSTR]
        proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        class Class(ctypes.Structure):  # WNDCLASSW
            _fields_ = [
                ("style", w.UINT),
                ("call", proc),
                ("class_extra", ctypes.c_int),
                ("window_extra", ctypes.c_int),
                ("instance", w.HINSTANCE),
                ("icon", w.HANDLE),
                ("cursor", w.HANDLE),
                ("ground", w.HANDLE),
                ("menu", w.LPCWSTR),
                ("name", w.LPCWSTR),
            ]

        user.DefWindowProcW.restype = ctypes.c_ssize_t
        user.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        user.CreateWindowExW.restype = w.HWND
        user.CreateWindowExW.argtypes = (
            [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD]
            + [ctypes.c_int] * 4
            + [w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
        )
        user.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        user.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]

        def call(window, message, wparam, lparam):
            if message == QUERY:
                return 1  # it may end
            if message == END:
                if wparam:  # else another program refused it, and nothing ends
                    try:
                        self.said(words(lparam))
                    except Exception:
                        pass
                return 0
            return user.DefWindowProcW(window, message, wparam, lparam)

        keep = proc(call)
        name = "Warden goodbye %d" % threading.get_ident()
        what = Class(call=keep, instance=module(None), name=name)
        if not user.RegisterClassW(ctypes.byref(what)):
            return
        # A window of the desktop's, not one for messages alone, which is told of no logoff.
        window = user.CreateWindowExW(
            0, name, "Warden", 0, 0, 0, 0, 0, None, None, what.instance, None
        )
        if not window:
            return
        self.window = window
        self.ready.set()
        msg = w.MSG()
        while user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user.DispatchMessageW(ctypes.byref(msg))


def started():
    """When Windows last started, by the machine's clock, or None."""
    if os.name != "nt":
        return None
    import ctypes

    ticks = ctypes.WinDLL("kernel32").GetTickCount64
    ticks.restype = ctypes.c_ulonglong
    return time.time() - ticks() / 1000.0


def before(path, boot=started):
    """What there is to say of the Warden before, by the log at `path`: None if it said how it
    ended, or if there was none. To be asked before the new one writes to it."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - TAIL))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    pid = last = None
    ended = False
    for line in lines:
        got = BEGAN.search(line)
        if got:
            pid, last, ended = int(got[1]), line[:19], False
        elif pid is not None and "warden: start, " not in line:  # those are the next one's
            ended = ended or bool(re.search(SAID[0] % pid, line) or re.search(SAID[1], line))
            last = line[:19] if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", line) else last
    if pid is None or ended:
        return None
    again, at = "", boot()
    try:
        if at is not None and at > time.mktime(time.strptime(last, "%Y-%m-%d %H:%M:%S")):
            again = "; Windows has started again since"
    except ValueError:
        pass
    return (
        "warden: the Warden before this one, process %d, ended without a word; the last line it "
        "wrote is of %s%s" % (pid, last, again)
    )
