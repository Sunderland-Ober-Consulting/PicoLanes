"""The options of the broker's command, which `start` passes on to the broker it starts."""

import os

from lanebase.ports import span_of

PIPES = "\\\\.\\pipe\\"
VERBS = ("start", "status", "stop", "--serve")


class Usage(Exception):
    pass


def usual_pipe():
    return PIPES + "tbbroker-" + os.environ.get("USERNAME", "")


def options(args):
    """The options by name, and `verb`. Raises Usage."""
    home = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or "."
    got = {
        "--pipe": usual_pipe(),
        "--prefix": "tbpool-",
        "--max": "32",
        "--ports": "48000-48199",
        "--log": os.path.join(home, "tbbroker", "tbbroker.log"),
    }
    verb = None
    args = list(args)
    while args:
        name = args.pop(0)
        if name in VERBS:
            if verb:
                raise Usage("one command at a time: %s and %s" % (verb, name))
            verb = name
            continue
        if name not in got:
            raise Usage("unknown argument: " + name)
        if not args:
            raise Usage(name + " takes a value")
        got[name] = args.pop(0)
    if not got["--pipe"].startswith(PIPES):
        got["--pipe"] = PIPES + got["--pipe"]
    if not got["--prefix"] or "\\" in got["--prefix"]:
        raise Usage("--prefix must be a name without a backslash")
    most = got["--max"]
    if not (most.isascii() and most.isdigit() and 1 <= int(most) <= 256):
        raise Usage("--max takes a whole number from 1 to 256")
    got["--max"] = int(most)
    ports = got["--ports"]
    got["--ports"] = None if ports == "none" else span_of(ports)
    if ports != "none" and got["--ports"] is None:
        raise Usage("--ports takes a range from 1024 to 65535, such as 48000-48199, or none")
    # Whole, since the broker that `start` starts has another current folder.
    got["--log"] = "" if got["--log"] == "none" else os.path.abspath(got["--log"])
    return dict(got, verb=verb or "start")


def words_of(got):
    """The options again, as `--serve` takes them."""
    ports = got["--ports"]
    return [
        "--pipe",
        got["--pipe"],
        "--prefix",
        got["--prefix"],
        "--max",
        str(got["--max"]),
        "--ports",
        "%d-%d" % ports if ports else "none",
        "--log",
        got["--log"] or "none",
    ]
