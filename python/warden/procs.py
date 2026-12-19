"""A job's process, as Warden sees it: opened by its pid at `hello`, looked at to learn
whether it has exited, ended at its grace or its silence, and closed. A test that drives
Warden on a set clock gives fakes in its place (`python/tests/virtual.py`; the review of
0.17.2, TE4), so that no real process is opened or ended."""

from lanebase.win import close_handle, end_process, exited, open_process, process_began


class Processes:
    """The real ones."""

    def open(self, pid):
        """A handle on process `pid`, or None if it cannot be had."""
        return open_process(pid)

    def began(self, pid):
        """When process `pid` was made, by the machine's clock, or None."""
        return process_began(pid)

    def exited(self, handle):
        return exited(handle)

    def end(self, handle, code):
        """End the process with exit code `code`. True if allowed."""
        return end_process(handle, code)

    def close(self, handle):
        close_handle(handle)
