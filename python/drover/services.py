"""A job's services when the job runs alone (`--alone`): started by Drover itself, inside its own
job object, and ended with the run. Under Warden, Warden starts them (topics/services.md)."""

import os
import re
import subprocess
import time

from lanebase.awake import now as awake
from lanebase.win import pipe_there

from . import launch

READY_WITHIN = 30.0
STOP_WITHIN = 10.0


def _end(popen):
    """End a process of a service's: off Windows its whole session, as `drive._kill` does."""
    if getattr(popen, "drover_session", False):
        from lanebase.posix import end_group

        end_group(popen)
    else:
        popen.kill()


class Local:
    def __init__(self, decl, logdir):
        self.decl, self.name = decl, decl.name
        self.log = os.path.join(
            logdir, "service-%s.log" % re.sub(r"[^A-Za-z0-9._-]", "_", self.name)
        )
        self.out = self.proc = None

    def _popen(self, cmd, held=False):
        """Start the service's own command (`held`: its standard input is a pipe that stays
        open until the service is asked to leave), or its stop command, which has no input."""
        env = launch.with_env(os.environ, self.decl.env)
        from .drive import in_session, own_session  # drive imports nothing of this module

        flags = 0x08000000 if os.name == "nt" else 0
        popen = subprocess.Popen(
            launch.args(cmd, self.decl.cwd, env),
            cwd=self.decl.cwd,
            env=env,
            stdin=subprocess.PIPE if held else subprocess.DEVNULL,
            stdout=self.out,
            stderr=subprocess.STDOUT,
            creationflags=flags,
            **own_session(),
        )
        in_session(popen)
        return popen

    def _let_go(self):
        """Close the service's standard input: the word to leave, for one that reads it."""
        if self.proc is not None and self.proc.stdin is not None:
            try:
                self.proc.stdin.close()
            except OSError:
                pass

    def _output(self):
        try:
            with open(self.log, "rb") as f:
                return f.read().decode("utf-8", "replace")
        except OSError:
            return ""

    def start(self):
        """Start it and wait until it is ready. Returns None, or why it is not."""
        os.makedirs(os.path.dirname(self.log), exist_ok=True)
        self.out = open(self.log, "wb")
        try:
            self.proc = self._popen(self.decl.run, True)
        except OSError as e:
            return "service %s could not be started: %s" % (self.name, e.strerror or e)
        ready = self.decl.ready
        within = ready.get("within") or READY_WITHIN
        t0 = awake()
        while True:
            now = awake() - t0
            code = self.proc.poll()
            why = None
            if code is not None:
                why = "it exited with code %d before it was ready" % code
            elif "pipe" in ready:
                if pipe_there(ready["pipe"]):
                    return None
            elif "line" in ready:
                if ready["line"] in self._output():
                    return None
            elif now >= ready.get("seconds", 0):
                return None
            if why is None and now > within:
                why = "it was not ready within %g s" % within
            if why:
                tail = self._output()[-800:].strip()
                self.end(kill=None)
                return "service %s did not start: %s%s" % (
                    self.name,
                    why,
                    ". Its last output:\n" + tail if tail else ", and it printed nothing",
                )
            time.sleep(0.05)

    def end(self, kill):
        """Ask it to stop and end what is left. `kill` ends a process's tree; with none (a
        service that did not start) nothing is asked. To ask, its standard input is closed and
        its stop command is run if it has one; it then has STOP_WITHIN seconds, as under
        Warden."""
        self._let_go()
        if self.proc is not None and self.proc.poll() is None:
            if kill is not None:
                stopper = None
                if self.decl.stop:
                    try:
                        stopper = self._popen(self.decl.stop)
                    except OSError:
                        pass
                try:
                    self.proc.wait(STOP_WITHIN)
                except subprocess.TimeoutExpired:
                    pass
                if stopper is not None:
                    if stopper.poll() is None:
                        _end(stopper)
                    try:
                        stopper.wait(5)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
            if self.proc.poll() is None:
                if kill is not None:
                    kill(self.proc)
                else:
                    _end(self.proc)
            try:
                self.proc.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if self.out:
            self.out.close()
            self.out = None
