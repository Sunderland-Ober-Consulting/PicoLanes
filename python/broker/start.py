"""Starting the broker as a process of its own, out of whatever started it."""

import json
import os
import subprocess
import sys
import time

from lanebase import installed, outside, win

from . import client

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder of the packages
WITHIN = 30.0  # seconds a started broker has to serve its pipe: it takes half a second
DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def launch(words, folder):
    """Start this Python on `words` in `folder`. Returns (its process id, None or a warning), or
    (None, why not)."""
    # Always through WMI, as Warden is: a job may end what is in it as it ends, and the Claude app's
    # lets nothing leave. Whether this process is in a job tells nothing: on a desktop every one
    # may be in some job that ends nobody (topics/environment-probes.md).
    pid, why = outside.python(words, folder)
    if pid is not None:
        return pid, None
    why = "the broker may end with what started it: " + why
    try:
        p = subprocess.Popen(
            [sys.executable] + words,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=DETACHED,
        )
    except OSError as e:
        return None, str(e)
    p.returncode = 0  # it is left to itself, and Popen is not to warn of that
    return p.pid, why


def start(pipe, options, usual, say, warn):
    """Have a broker serve `pipe`: the one that does, or a new one with these `options`. On the
    usual pipe it runs from the newest installed release with one. Returns whether one serves."""
    if client.serves(pipe):
        say("running at " + pipe)
        return True
    newest = installed.newest_broker(usual)
    words = ["-m", "broker", "--serve"] + options
    pid, why = launch(words, newest[1] if newest else HERE)
    if pid is None:
        warn("could not start the broker: %s" % why)
        return False
    if why:
        warn(why)
    process = win.open_process(pid)
    try:
        until = time.monotonic() + WITHIN
        while not client.serves(pipe):
            if process is None or win.exited(process):
                warn("the broker ended at once; see its log")
                return False
            if time.monotonic() > until:
                warn("the broker did not open %s within %d s" % (pipe, WITHIN))
                return False
            time.sleep(0.02)
    finally:
        if process is not None:
            win.close_handle(process)
    try:
        serving = json.loads(client.ask(pipe, "hello"))["pid"]
    except (OSError, client.Mute) as e:
        warn("the broker serves %s and does not answer: %s" % (pipe, e))
        return False
    # Of two started at once one serves, which may be the other.
    say("running at %s%s" % (pipe, ", pid %d" % pid if serving == pid else ""))
    return True
