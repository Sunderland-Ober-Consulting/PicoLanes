"""The jobs' temporary folders (topics/design-server.md section 8): the root Warden makes them in,
emptied when it starts; a job's folder, removed once its job is over and its process gone; and a
thread that removes what was renamed aside, which nobody waits for.

This module decides nothing about jobs: the server says when a folder may go.
"""

import os
import queue
import threading

from lanebase.files import remove_tree

from .procs import Processes

ROOT_MARK = ".lanes-warden-root"  # the file that marks the root of temporary folders as Warden's
SAY_AFTER = 5.0  # seconds a job's folder that cannot be removed waits before it is said


class Folders:
    def __init__(self, root, say, procs=None):
        self.root = root
        self.say = say  # called with a line for the log
        self.procs = procs or Processes()  # the jobs' processes, as the server's (`procs.py`)
        self.leaving = []  # folders of jobs that are over: [path, handle, since, said]
        self.left = []  # folders that could not be removed whole
        self._rm = queue.Queue()
        self._n = 0
        self._emptied = False  # the root was there, and was emptied if it is Warden's
        self.keep = set()  # the names of those that are in use, of jobs that another Warden had

    def start(self):
        """Start the thread that removes, and empty the root of what an earlier Warden left. A
        root that cannot be used now, as on a drive that is not there yet, is no reason for
        Warden not to start: `make` tries it again (the review of 0.21.2, WP-3)."""
        threading.Thread(target=self._remover, daemon=True).start()
        try:
            self._empty_root()
        except OSError as e:
            self.say(
                "warden: %s, the folder for the jobs' temporary folders, cannot be used: %s. "
                "Warden goes on, and tries it again for each job that comes; a job is refused "
                "while it cannot be used" % (self.root, e)
            )

    def make(self, path):
        """Make a job's folder. Returns None, or why it cannot be made. No job's folder is made
        before the root was emptied, so that emptying it late removes nothing of a job's."""
        try:
            if not self._emptied:
                self._empty_root()
                self.say("warden: %s can be used now" % self.root)
            os.makedirs(path, exist_ok=True)
        except OSError as e:
            return "its temporary folder %s cannot be made: %s" % (path, e)
        return None

    def later(self, path, handle, now):
        """A job is over: its folder goes once the process `handle` stands for has exited (or
        at once with no handle). The handle is this module's from now on, and closed here."""
        self.leaving.append([path, handle, now, False])

    def look(self, now):
        """Remove the folders whose process has gone; say once of one that is still in use."""
        for entry in list(self.leaving):
            path, handle, since, said = entry
            if handle is not None and not self.procs.exited(handle):
                continue
            if self.aside(path):
                if handle is not None:
                    self.procs.close(handle)
                self.leaving.remove(entry)
            elif not said and now - since > SAY_AFTER:
                entry[3] = True
                self.say(
                    "warden: %s cannot be removed yet: its job is over, and something below "
                    "it is still in use" % path
                )

    def _remover(self):
        """Removes what was renamed aside. Tens of gigabytes take time, and nobody waits for it."""
        while True:
            path = self._rm.get()
            if os.path.isdir(path) and not os.path.islink(path):
                remove_tree(path)
            else:
                try:
                    os.remove(path)  # a file, or a link: never what it points to
                except OSError:
                    pass
            if os.path.exists(path):
                self.left.append(path)
                self.say("warden: %s could not be removed whole" % path)

    def aside(self, path):
        """Rename a folder out of the way and have it removed. False if the rename is refused,
        which is when a file below it is open or a process has its current directory there."""
        if not os.path.exists(path):
            return True
        self._n += 1
        gone = os.path.join(
            os.path.dirname(path), ".gone-%d-%d-%s" % (os.getpid(), self._n, os.path.basename(path))
        )
        try:
            os.rename(path, gone)
        except OSError:
            return False
        self._rm.put(gone)
        return True

    def _empty_root(self):
        """Warden starts clean: what is in the root was left by a Warden before. This prototype
        keeps no list of who must be gone first, so what is still in use is left and named.

        Only a root that is Warden's is emptied (the review of 0.17.2, SE7): one with Warden's
        mark in it, or one that holds nothing but what a Warden puts there, which is then
        marked. Of any other folder that `temp` names, nothing is removed."""
        os.makedirs(self.root, exist_ok=True)
        names = [n for n in os.listdir(self.root) if n != ROOT_MARK]
        self._emptied = True  # nothing below raises
        mark = os.path.join(self.root, ROOT_MARK)
        if not os.path.exists(mark):
            other = [n for n in names if not (n.startswith(".gone-") or n.startswith("J-"))]
            if other:
                self.say(
                    "warden: %s, the folder for the jobs' temporary folders, holds what is "
                    "not Warden's (%s) and has no mark that it is Warden's: nothing in it "
                    "is removed. Name a new or empty folder in the settings' `temp`"
                    % (
                        self.root,
                        ", ".join(sorted(other)[:5]) + (", ..." if len(other) > 5 else ""),
                    )
                )
                return
            try:
                with open(mark, "w", encoding="utf-8") as f:
                    f.write(
                        "This folder holds the temporary folders of the jobs under PicoLanes' "
                        "Warden. A Warden that starts removes everything in it.\n"
                    )
            except OSError as e:
                self.say(
                    "warden: %s could not be marked as Warden's (%s); it is emptied this "
                    "time" % (self.root, e)
                )
        for name in names:
            if name in self.keep:
                continue  # a file in it may be open or not: its job runs (`swap.py`)
            path = os.path.join(self.root, name)
            if name.startswith(".gone-"):
                self._rm.put(path)
            elif not self.aside(path):
                self.say(
                    "warden: %s was left by an earlier Warden and is still in use; it stays" % path
                )
