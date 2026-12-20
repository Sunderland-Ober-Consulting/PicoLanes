"""Start a trial Lookout on a private desktop, take its picture and end it.

    python lookout\\trial.py PICTURE.png [--exe LOOKOUT.EXE] [--view 0|1|2] [--maximised]
                            [--pipe NAME] [words for Lookout]

A trial never shows a window on the owner's desktop (the owner, 2026-12-20): the desktop is a
lease from tbbroker (topics/tbbroker.md), which has to be running, as it is once any job that
declares it has run. The settings are a folder's of the trial's own. Another script can import
this for `Trial`, whose thread is on that desktop too, so that it finds the window there."""

import argparse
import ctypes as C
import ctypes.wintypes as W
import json
import os
import struct
import sys
import tempfile
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SECTIONS = ("strip", "chart", "lanes")
user = C.WinDLL("user32", use_last_error=True)
gdi = C.WinDLL("gdi32", use_last_error=True)
kernel = C.WinDLL("kernel32", use_last_error=True)
user.OpenDesktopW.restype = W.HANDLE
user.OpenDesktopW.argtypes = [W.LPCWSTR, W.DWORD, W.BOOL, W.DWORD]
user.SetThreadDesktop.argtypes = [W.HANDLE]
user.GetDC.restype = W.HDC
user.GetDC.argtypes = [W.HWND]
user.ReleaseDC.argtypes = [W.HWND, W.HDC]
user.PrintWindow.argtypes = [W.HWND, W.HDC, W.UINT]
user.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user.GetWindowRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
gdi.CreateCompatibleDC.restype = W.HDC
gdi.CreateCompatibleDC.argtypes = [W.HDC]
gdi.CreateDIBSection.restype = W.HBITMAP
gdi.CreateDIBSection.argtypes = [W.HDC, C.c_void_p, W.UINT, C.c_void_p, W.HANDLE, W.DWORD]
gdi.SelectObject.argtypes = [W.HDC, W.HANDLE]
gdi.DeleteObject.argtypes = [W.HANDLE]
gdi.DeleteDC.argtypes = [W.HDC]
kernel.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
kernel.TerminateProcess.argtypes = [W.HANDLE, W.UINT]
kernel.CloseHandle.argtypes = [W.HANDLE]


class StartupInfo(C.Structure):
    _fields_ = [
        ("cb", W.DWORD),
        ("reserved", W.LPWSTR),
        ("desktop", W.LPWSTR),
        ("title", W.LPWSTR),
        ("numbers", W.DWORD * 7),
        ("flags", W.DWORD),
        ("show", W.WORD),
        ("more", W.WORD),
        ("reserved2", C.c_void_p),
        ("handles", W.HANDLE * 3),
    ]


class ProcessInfo(C.Structure):
    _fields_ = [("process", W.HANDLE), ("thread", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]


class Lease:
    """A desktop of tbbroker's, for as long as the connection is open."""

    def __init__(self):
        name = r"\\.\pipe\tbbroker-" + os.environ["USERNAME"]
        for left in range(50, -1, -1):  # it is busy for a moment as another client connects
            try:
                self.pipe = open(name, "r+b", buffering=0)
                break
            except OSError as e:
                if not left or isinstance(e, FileNotFoundError):
                    raise SystemExit("trial: no tbbroker on %s (%s)" % (name, e)) from e
                time.sleep(0.1)
        self.ask(op="hello", client="lookout trial")
        self.desktop = self.ask(op="lease", tag="lookout trial", wait=True)["desktop"]

    def ask(self, **request):
        self.pipe.write(json.dumps(dict(request, id=1)).encode() + b"\n")
        line = b""
        while not line.endswith(b"\n"):
            got = self.pipe.read(1)
            if not got:
                raise SystemExit("trial: tbbroker has gone")
            line += got
        answer = json.loads(line)
        if not answer["ok"]:
            raise SystemExit("trial: tbbroker says %s" % answer)
        return answer

    def close(self):
        self.pipe.close()


class Trial:
    """A Lookout on a private desktop, which this thread joins. `ini` is its settings' text. It is
    started as `bin\\lookout.cmd` does, with no word on how to show the window, or with `show`, as
    Explorer does with SW_SHOWNORMAL, 1."""

    def __init__(self, exe, ini, words=(), show=None):
        self.lease = Lease()
        desktop = user.OpenDesktopW(self.lease.desktop, 0, False, 0x10000000)  # GENERIC_ALL
        if not desktop or not user.SetThreadDesktop(desktop):
            raise C.WinError(C.get_last_error())
        self.folder = tempfile.TemporaryDirectory(prefix="lookout-trial-")
        os.mkdir(os.path.join(self.folder.name, "Lanes"))
        self.settings = os.path.join(self.folder.name, "Lanes", "lookout.ini")
        with open(self.settings, "w") as f:
            f.write(ini)
        line = " ".join('"%s"' % w for w in (os.path.abspath(exe), *words))
        env = dict(os.environ, LOCALAPPDATA=self.folder.name)
        block = "".join("%s=%s\0" % e for e in sorted(env.items())) + "\0"
        info = StartupInfo(cb=C.sizeof(StartupInfo), desktop="WinSta0\\" + self.lease.desktop)
        if show is not None:
            info.flags, info.show = 1, show  # STARTF_USESHOWWINDOW
        self.process = ProcessInfo()
        if not kernel.CreateProcessW(
            None,
            C.create_unicode_buffer(line),
            None,
            None,
            False,
            0x400,  # CREATE_UNICODE_ENVIRONMENT
            C.create_unicode_buffer(block, len(block)),
            None,
            C.byref(info),
            C.byref(self.process),
        ):
            raise C.WinError(C.get_last_error())
        self.window = self._find()

    def _find(self):
        found = []

        @C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        def each(window, _):
            pid = W.DWORD()
            user.GetWindowThreadProcessId(W.HWND(window), C.byref(pid))
            kind = C.create_unicode_buffer(32)
            user.GetClassNameW(W.HWND(window), kind, 32)  # it has others: tips, an input method's
            ours = pid.value == self.process.pid and kind.value == "Lookout"
            if ours and user.IsWindowVisible(W.HWND(window)):
                found.append(window)
            return True

        for _ in range(100):
            user.EnumWindows(each, 0)  # of this thread's desktop
            if found:
                return found[0]
            time.sleep(0.1)
        self.close()
        raise SystemExit("trial: Lookout showed no window in 10 s")

    def rect(self):
        r = W.RECT()
        user.GetWindowRect(self.window, C.byref(r))
        return r.left, r.top, r.right, r.bottom

    def picture(self, path):
        left, top, right, bottom = self.rect()
        wide, high = right - left, bottom - top
        head = struct.pack("<IiiHHIIiiII", 40, wide, -high, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = C.c_void_p()
        screen = user.GetDC(None)
        dc = gdi.CreateCompatibleDC(screen)
        bitmap = gdi.CreateDIBSection(dc, head, 0, C.byref(bits), None, 0)
        was = gdi.SelectObject(dc, bitmap)
        user.PrintWindow(self.window, dc, 2)  # PW_RENDERFULLCONTENT
        gdi.GdiFlush()
        raw = C.string_at(bits, wide * high * 4)
        gdi.SelectObject(dc, was)
        gdi.DeleteObject(bitmap)
        gdi.DeleteDC(dc)
        user.ReleaseDC(None, screen)
        rgb = bytearray(wide * high * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = raw[2::4], raw[1::4], raw[0::4]
        rows = b"".join(b"\0" + rgb[y * wide * 3 : (y + 1) * wide * 3] for y in range(high))

        def chunk(kind, data):
            whole = kind + data
            return struct.pack(">I", len(data)) + whole + struct.pack(">I", zlib.crc32(whole))

        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
            f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0)))
            f.write(chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))

    def close(self):
        """Close the window as its button does, and end the process if it stays."""
        if getattr(self, "window", None):
            user.PostMessageW(self.window, 0x10, 0, 0)  # WM_CLOSE
        if kernel.WaitForSingleObject(self.process.process, 5000):
            kernel.TerminateProcess(self.process.process, 1)
            kernel.WaitForSingleObject(self.process.process, 5000)
        kernel.CloseHandle(self.process.thread)
        kernel.CloseHandle(self.process.process)
        self.folder.cleanup()
        self.lease.close()


def main():
    p = argparse.ArgumentParser(description="A picture of a trial Lookout, from a private desktop")
    p.add_argument("picture")
    p.add_argument("--exe", default=os.path.join(HERE, "build", "lookout.exe"))
    p.add_argument("--view", type=int, choices=(0, 1, 2), default=0)
    p.add_argument("--maximised", action="store_true")
    p.add_argument("--pipe", help="a trial Warden's; the machine's own otherwise, only watched")
    a, words = p.parse_known_args()
    user.SetProcessDpiAwarenessContext(C.c_void_p(-4))  # per monitor, as Lookout is
    ini = "[window]\nview=%d\n[%s]\nwhole_screen=%d\n" % (a.view, SECTIONS[a.view], a.maximised)
    trial = Trial(a.exe, ini, (["--pipe", a.pipe] if a.pipe else []) + words)
    try:
        time.sleep(2)  # Warden's answers
        trial.picture(a.picture)
        print("%s: the window is at %s, on %s" % (a.picture, trial.rect(), trial.lease.desktop))
    finally:
        trial.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
