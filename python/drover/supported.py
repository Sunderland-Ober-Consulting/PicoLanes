"""What this runner does on each platform, of what a user is told (the review of 0.29.0, SW-5; the
owner, 2026-12-29: "Small table").

Drover's refusals and warnings for a platform that lacks something go by it, and `test_docs`
holds the rows of spec/README.md's table "What works" to it. A platform test that no user is told
of (how a process is started, lowered or ended) stays where it is made."""

import sys
from dataclasses import dataclass

ROOT = "root"  # inside WSL for a user who is root alone, which is found out as a copy starts
WINDOWS, LINUX, WSL, OTHER = "windows", "linux", "wsl", "other"


@dataclass(frozen=True)
class Part:
    """One thing the runner does. `windows`, `linux` and `other` are the system Drover runs on,
    `wsl` a process inside WSL started from Windows (None: it is no matter of a process)."""

    row: str  # how its row in "What works" begins
    windows: bool
    linux: bool
    wsl: object  # True, False, ROOT or None
    other: bool
    lacking: str  # what is said where it is not done

    def on(self, host=None):
        """Whether it is done here, for a process of `host` (a job file's) if one is given. True
        too where it takes a user who is root."""
        return bool(getattr(self, place(host)))

    def places(self):
        """Where it is done, in the words that its row's second cell begins with."""
        said = [w for w, there in (("On Windows", self.windows), ("on Linux", self.linux)) if there]
        if self.wsl == ROOT:
            return ", ".join(said) + ", and inside WSL for a user who is root"
        if self.wsl:
            said.append("inside WSL")
        return " and ".join([", ".join(said[:-1]), said[-1]] if len(said) > 1 else said)


def place(host=None):
    """Which of the four a process of `host` runs in, or Drover itself with none given."""
    if host == "wsl":
        return WSL
    if sys.platform == "win32":
        return WINDOWS
    return LINUX if sys.platform.startswith("linux") else OTHER


CPU = Part(
    row="CPU time and CPU limits",
    windows=True,
    linux=True,
    wsl=ROOT,
    other=False,
    lacking="CPU time is measured on Windows and Linux only",
)
PRIORITY = Part(
    row="`priority`",
    windows=True,
    linux=True,
    wsl=ROOT,
    other=True,
    lacking="priority `timing` is not acted on inside WSL, where it has no cgroup",
)
NINJA = Part(
    row='`tool: "ninja"`',
    windows=True,
    linux=True,
    wsl=False,
    other=False,
    lacking="a ninja build is run by this runner on Windows and Linux only, not inside WSL",
)
LOCK = Part(
    row="`lock` on a tree request",
    windows=True,
    linux=False,
    wsl=None,
    other=False,
    lacking="a tree's `lock` is held on Windows only",
)
READY_PIPE = Part(
    row="`ready` by `pipe` on a service",
    windows=True,
    linux=False,
    wsl=None,
    other=False,
    lacking="a service that is ready by a named `pipe` is started on Windows only",
)
DESKTOP = Part(
    row="A `desktop` of a process's own",
    windows=True,
    linux=False,
    wsl=False,
    other=False,
    lacking="a private desktop is a thing of Windows'",
)
ARTEFACTS = Part(
    row="`artefacts`",
    windows=True,
    linux=True,
    wsl=False,
    other=True,
    lacking="inside WSL nothing is kept: Drover reads no file there yet",
)
LIST = Part(
    row="`--list` on a run",
    windows=True,
    linux=True,
    wsl=False,
    other=True,
    lacking="runs inside WSL, where --list starts nothing",
)
WARDEN = Part(
    row="A run under Warden",
    windows=True,
    linux=False,
    wsl=None,
    other=False,
    lacking="Warden runs on Windows",
)
INSIDE_WSL = Part(
    row='`host: "wsl"`',
    windows=True,
    linux=False,
    wsl=None,
    other=False,
    lacking="a process inside WSL is started from Windows only",
)
PARTS = (CPU, PRIORITY, NINJA, LOCK, READY_PIPE, DESKTOP, ARTEFACTS, LIST, WARDEN, INSIDE_WSL)
