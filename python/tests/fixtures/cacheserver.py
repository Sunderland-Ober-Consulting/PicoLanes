"""A stand-in for twinBASIC's LLVM cache server, for the tests of services/llvm-cache.

    python cacheserver.py PIPE LOG [DELAY]

Serves PIPE as the real one does, by what is known of it: no first-instance flag, many
instances, and for each client 36 bytes read and its own process id written, in 4. It keeps
every connection open. It writes `start <its pid>` to LOG when it begins, DELAY seconds
before the pipe is there, and `client <the pid registered>` for each registration.
"""

import _winapi
import os
import sys
import time


def say(log, text):
    with open(log, "a", encoding="utf-8") as f:
        f.write(text + "\n")


def main(pipe, log, delay="0"):
    say(log, "start %d" % os.getpid())
    time.sleep(float(delay))
    kept = []
    while True:
        handle = _winapi.CreateNamedPipe(
            pipe,
            _winapi.PIPE_ACCESS_DUPLEX,
            _winapi.PIPE_WAIT,  # a byte pipe: no type flag
            255,
            4096,
            4096,
            0,
            _winapi.NULL,
        )
        try:
            _winapi.ConnectNamedPipe(handle, overlapped=False)
        except OSError as e:
            if e.winerror != 535:  # ERROR_PIPE_CONNECTED: the client was quicker
                raise
        got = b""
        try:
            while len(got) < 36:
                data, _ = _winapi.ReadFile(handle, 36 - len(got))
                got += data
            _winapi.WriteFile(handle, os.getpid().to_bytes(4, "little"))
        except OSError:
            _winapi.CloseHandle(handle)
            continue
        say(log, "client %d" % int.from_bytes(got[32:36], "little"))
        kept.append(handle)


if __name__ == "__main__":
    main(*sys.argv[1:])
