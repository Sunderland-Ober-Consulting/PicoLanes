"""The broker's log: a line for each thing it does."""

import os

from .pool import local_time

LIMIT = 1 << 20  # bytes: then it becomes `.1`, in the place of the one before


class Log:
    def __init__(self, path, limit=LIMIT):
        self.path, self.limit = path, limit  # "": none
        if path:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            except OSError:
                pass

    def say(self, text):
        """Write a line. A log that cannot be written stops nobody."""
        if not self.path:
            return
        line = "%s [%d] %s\n" % (local_time(), os.getpid(), text)
        try:
            if os.path.exists(self.path) and os.path.getsize(self.path) > self.limit:
                os.replace(self.path, self.path + ".1")
        except OSError:
            pass  # someone has it open: it grows until they let go
        try:
            with open(self.path, "a", encoding="utf-8", errors="replace") as f:
                f.write(line)
        except OSError:
            pass
