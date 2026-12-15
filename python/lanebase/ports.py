"""TCP ports on 127.0.0.1 for the processes that ask for one (spec/job-file.md section 6g).

Warden gives a job its ports with `welcome`, from a range of its own (the setting `ports`), and
never one port to two jobs at once; a run alone, or one under a Warden that gives none, picks
from the default range itself. Either way a port is given only if it can be bound now. The default
range lies below the range Windows lends to outgoing connections, which on this machine begins
at 10081 (owner, 2026-12-13: "A range of Warden's").
"""

import socket

DEFAULT = (7700, 7999)


def free(port):
    """True if `port` can be bound now, on 127.0.0.1 and on every address, by this process alone:
    nothing listens on it and Windows keeps it for nobody."""
    for host in ("127.0.0.1", "0.0.0.0"):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind((host, port))
        except OSError:
            return False
        finally:
            s.close()
    return True


def pick(n, span=DEFAULT, taken=(), start=None):
    """`n` ports of `span` (first, last) that are not `taken` and are free now, or None if there
    are not that many. The search begins at `start`, and goes round, so that a port given back
    is not given again at once."""
    first, last = span
    size = last - first + 1
    at = first if start is None or not first <= start <= last else start
    got, taken = [], set(taken)
    for i in range(size):
        if len(got) == n:
            break
        port = first + (at - first + i) % size
        if port not in taken and free(port):
            got.append(port)
    return got if len(got) == n else None


def span_of(text):
    """`LOW-HIGH` as (LOW, HIGH), or None if it is not a range of ports."""
    if isinstance(text, (list, tuple)) and len(text) == 2:
        low, high = text
    elif isinstance(text, str) and text.count("-") == 1:
        low, high = text.split("-")
        if not (low.strip().isdigit() and high.strip().isdigit()):
            return None
        low, high = int(low), int(high)
    else:
        return None
    if (
        isinstance(low, bool)
        or isinstance(high, bool)
        or not (isinstance(low, int) and isinstance(high, int) and 1024 <= low <= high <= 65535)
    ):
        return None
    return low, high
