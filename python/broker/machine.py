"""The machine as the pool asks it (`pool.py` lists the calls): Windows' desktops and processes, and
the ports."""

from lanebase import desktops, ports, win


class Machine:
    """The real one."""

    def open_desktop(self, name):
        return desktops.open_desktop(name)

    def make_desktop(self, name):
        return desktops.make_desktop(name)

    def windows(self, desktop):
        """How many windows are on it. One that cannot be looked at counts as having one, so that it
        is not handed out."""
        try:
            return desktops.count_windows(desktop)
        except OSError:
            return 1

    def open(self, pid):
        # Windows would take the low 32 bits of a larger number, which are another process.
        return win.open_process(pid) if 0 < pid < 2**32 else None

    def exited(self, process):
        return win.exited(process)

    def close(self, process):
        win.close_handle(process)

    def port_free(self, port):
        """More than the broker's contract asks: free on every address too, and for IPv6. A bind on
        127.0.0.1 alone succeeds beside a listener on all of them."""
        return ports.free(port)
