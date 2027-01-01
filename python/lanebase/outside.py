"""Starting a program outside whatever job this process is in, through WMI. What is started from a
Claude session so outlives the app, and what it writes under %LOCALAPPDATA% is there for everyone:
inside the app a new file there goes to the app's own copy (topics/environment-probes.md). Warden
and the broker are started so."""

import os
import subprocess
import sys

from lanebase.win import NORMAL

START = (
    "$s = New-CimInstance -CimClass (Get-CimClass Win32_ProcessStartup) -ClientOnly "
    "-Property @{ShowWindow = [uint16]0; PriorityClass = [uint32]$env:WARDEN_BG_PRIORITY}; "
    "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
    "@{CommandLine = $env:WARDEN_BG_LINE; CurrentDirectory = $env:WARDEN_BG_DIR; "
    "ProcessStartupInformation = $s}; '' + $r.ReturnValue + ' ' + $r.ProcessId"
)


def python(words, folder, priority=NORMAL):
    """Start this Python on `words`, with no window, in `folder`, in the priority class
    `priority` from its first instant. It has the user's environment and not this process's.
    Returns (its process id, None), or (None, why not)."""
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(exe):
        exe = sys.executable
    env = dict(
        os.environ,
        WARDEN_BG_LINE=subprocess.list2cmdline([exe] + words),
        WARDEN_BG_DIR=folder,
        WARDEN_BG_PRIORITY=str(priority),
    )
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", START],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,  # Warden, which asks too, has no console
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, "could not ask WMI to start it (%s)" % e
    got = done.stdout.split()
    if len(got) != 2 or got[0] != "0":
        return None, "WMI did not start it: %s" % (done.stdout + done.stderr).strip()
    return int(got[1]), None
