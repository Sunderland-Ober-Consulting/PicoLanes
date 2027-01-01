"""Windows' desktops, through ctypes: made, opened and looked at, never switched to. Each one made
leaves something behind in `dwm.exe` for good, so only the broker makes any (spec/broker.md).

Nothing is loaded before it is first used, and nothing here is called on another system.
"""

ALL = 0x10000000  # GENERIC_ALL

_U = None


def _user():
    """user32 with these calls' prototypes, and the type of the callback."""
    global _U
    if _U is None:
        import ctypes
        from ctypes import wintypes

        u = ctypes.WinDLL("user32", use_last_error=True)
        each = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p)
        u.CreateDesktopW.restype = u.OpenDesktopW.restype = ctypes.c_void_p
        u.CreateDesktopW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        u.OpenDesktopW.argtypes = [
            ctypes.c_wchar_p,
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        u.CloseDesktop.argtypes = [ctypes.c_void_p]
        u.EnumDesktopWindows.argtypes = [ctypes.c_void_p, each, ctypes.c_void_p]
        _U = u, each
    return _U


def open_desktop(name):
    """A handle on the desktop `name` of this window station, or None if it cannot be had."""
    return _user()[0].OpenDesktopW(name, 0, False, ALL)


def make_desktop(name):
    """A handle on the desktop `name`, which is made if it is not there. Raises OSError. It is there
    for as long as a handle on it is open or a process runs on it."""
    import ctypes

    handle = _user()[0].CreateDesktopW(name, None, None, 0, ALL, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def close_desktop(handle):
    _user()[0].CloseDesktop(handle)


def count_windows(handle):
    """The top-level windows on the desktop, seen or not, of every process. Raises OSError if
    Windows does not say: it answers 0 for an empty desktop too, but then with no error."""
    import ctypes

    u, each = _user()
    found = 0

    def one(window, _):
        nonlocal found
        found += 1
        return True

    ctypes.set_last_error(0)
    if not u.EnumDesktopWindows(handle, each(one), None) and ctypes.get_last_error():
        raise ctypes.WinError(ctypes.get_last_error())
    return found
