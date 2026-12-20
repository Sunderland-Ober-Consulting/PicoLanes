"""hold.py: the tbbroker service of Lanes (spec/shared-services.md; spec/job-file.md section 6b).

    python hold.py [--pipe NAME] [the broker's own options]

tbbroker hands out the private desktops, slots and ports that tools which start a twinBASIC
IDE or a program run on. Many tools start it when none answers, each with `tbbroker start`.
One started from inside a job would end with that job while others hold its leases, so under
Lanes it is a service, started by Warden outside every job.

This program makes sure the user's broker answers, and holds on for as long as its standard
input stays open:

- it connects to the broker's pipe, `\\\\.\\pipe\\tbbroker-<user>` unless --pipe names another;
- if nothing answers there it starts one, with `tbbroker.exe start` and the options it was
  given, from a copy of the executable beside this file. The copy lies in
  `%LOCALAPPDATA%\\Lanes\\tbbroker`, named with its hash, so that the running broker never
  locks a file inside a checkout;
- it prints one line, `{"broker":"ready","pipe":...,"brokerPid":...,"started":...}`, which
  is the service's `ready` line;
- it leaves when its standard input ends, and when the broker goes away.

A broker it found is its starter's. It never stops a broker.

Exit codes: 0 left at the end of standard input; 1 the broker could not be reached or
started, or went away; 2 it was called wrongly, or not on Windows.

A temporary program (the owner, 2026-12-07): until tbbroker.exe can hold by itself.
Standard library only.
"""

import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, "tbbroker.exe")
PIPE_BUSY = 231             # ERROR_PIPE_BUSY: the pipe has no instance free just now
BUSY_WITHIN = 5.0           # seconds a busy pipe is waited for
# SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION: whoever listens on the pipe may learn who
# connects and may not act as them; any account can take a pipe's name first (the review of
# 0.21.2, WP-1, as `lanebase.connect`).
IDENTIFY_ONLY = 0x00100000 | 0x00010000


def fail(code, text):
    sys.stderr.write("tbbroker hold: %s\n" % text)
    sys.stderr.flush()
    os._exit(code)


def runnable():
    """The copy of the executable that is run: outside the checkout, named with its hash."""
    with open(EXE, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()[:16]
    folder = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(),
                          "Lanes", "tbbroker")
    target = os.path.join(folder, "tbbroker-%s.exe" % digest)
    if not os.path.exists(target):
        os.makedirs(folder, exist_ok=True)
        part = "%s.%d.part" % (target, os.getpid())
        shutil.copyfile(EXE, part)
        try:
            os.replace(part, target)
        except OSError:
            # Another holder put it there in the same moment.
            if not os.path.exists(target):
                raise
            os.remove(part)
    return target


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


def connect(pipe, within, missing=0.0):
    """The pipe, open for reading and writing. Raises FileNotFoundError when no broker
    serves it for `missing` seconds, and OSError when it stays busy for `within` seconds."""
    until = time.monotonic() + missing
    while True:
        try:
            return open_pipe(pipe, within)
        except FileNotFoundError:
            if time.monotonic() > until:
                raise
        time.sleep(0.05 + random.random() * 0.1)


def request(conn, obj):
    """Send one request and return its reply, an object; None if the broker went away."""
    conn.write((json.dumps(obj) + "\n").encode("utf-8"))
    got = b""
    while b"\n" not in got:
        more = conn.read(4096)
        if not more:
            return None
        got += more
    return json.loads(got.split(b"\n", 1)[0].decode("utf-8"))


def main(argv):
    if os.name != "nt":
        fail(2, "tbbroker runs on Windows")
    options = list(argv)
    pipe = "\\\\.\\pipe\\tbbroker-" + os.environ.get("USERNAME", "")
    if "--pipe" in options:
        at = options.index("--pipe")
        if at + 1 >= len(options):
            fail(2, "--pipe needs a name")
        pipe = options[at + 1]
        del options[at:at + 2]
        if not pipe.lower().startswith("\\\\.\\pipe\\"):
            pipe = "\\\\.\\pipe\\" + pipe
    started = False
    try:
        try:
            conn = connect(pipe, BUSY_WITHIN)
        except FileNotFoundError:
            if not os.path.exists(EXE):
                fail(1, "no broker answers on %s and there is none to start at %s" % (pipe, EXE))
            done = subprocess.run([runnable(), "start", "--pipe", pipe] + options,
                                  capture_output=True, text=True, timeout=30,
                                  stdin=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if done.returncode != 0:
                fail(1, "`tbbroker start` failed with exit code %d: %s"
                     % (done.returncode, (done.stderr or done.stdout).strip()))
            started = True
            conn = connect(pipe, BUSY_WITHIN, missing=5.0)
        hello = request(conn, {"id": 1, "op": "hello", "client": "lanes tbbroker service"})
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        fail(1, "the broker could not be reached on %s: %s" % (pipe, e))
    if not hello or not hello.get("ok"):
        fail(1, "the broker on %s did not answer `hello`: %r" % (pipe, hello))
    if hello.get("protocol") != 1:
        fail(1, "the broker speaks protocol %r; this holder speaks 1" % hello.get("protocol"))
    sys.stdout.write(json.dumps({"broker": "ready", "pipe": pipe, "brokerPid": hello.get("pid"),
                                 "started": started}, separators=(",", ":")) + "\n")
    sys.stdout.flush()

    def asked_to_leave():
        try:
            while sys.stdin.buffer.read(4096):
                pass
        except (OSError, ValueError):
            pass
        os._exit(0)
    threading.Thread(target=asked_to_leave, daemon=True).start()
    # The broker says nothing by itself: a read that ends means it has gone.
    try:
        while conn.read(4096):
            pass
    except OSError:
        pass
    fail(1, "the broker on %s went away" % pipe)


if __name__ == "__main__":
    main(sys.argv[1:])
