"""The broker of private desktops, slots and ports (spec/broker.md).

    python -m broker [start] [options]   start the broker unless one runs, and wait until it answers
    python -m broker status [--pipe N]   print its state, one line of JSON
    python -m broker stop [--pipe N]     end it; its desktops and every lease go with it
    python -m broker --serve [options]   be the broker (what `start` runs)

    --pipe NAME      the pipe, with or without \\\\.\\pipe\\ before it (tbbroker-<user name>)
    --prefix TEXT    what the desktops' names begin with (tbpool-)
    --max N          the most slots, 1 to 256 (32)
    --ports A-B      the range for ports, or none (48000-48199)
    --log FILE       the log, or none (%LOCALAPPDATA%\\tbbroker\\tbbroker.log)

Exit codes: 0 done; 1 it could not be started, or did not answer; 2 a mistake in the command line;
3 `--serve` alone: another broker serves the pipe; 4 `status` and `stop`: no broker runs.
"""

import os
import sys
import traceback

from lanebase.ports import span_of

from .log import Log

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


def serve(got):
    from .answers import Answers
    from .machine import Machine
    from .pipe import Pipe, Taken
    from .pool import Pool

    log = Log(got["--log"])
    try:
        try:
            # The pipe first: a broker that is not to serve looks at no desktop.
            pipe = Pipe(got["--pipe"], log.say)
        except Taken:
            return 3
        pool = Pool(Machine(), got["--prefix"], got["--max"], got["--ports"], log=log.say)
        log.say("serving %(--pipe)s: slots %(--prefix)s1-%(--max)d, ports %(--ports)s" % got)
        pipe.serve(Answers(pool, got["--pipe"], got["--log"], log.say))
    except Exception:
        # One started in the background has nowhere else to say it.
        log.say("FAULT, and it ends: " + traceback.format_exc())
        raise
    log.say("stopped")
    return 0


def warn(text):
    print("broker: " + text, file=sys.stderr)


def ask(got):
    from . import client

    try:
        line = client.ask(got["--pipe"], got["verb"])
    except FileNotFoundError:
        warn("no broker runs at " + got["--pipe"])
        return 4
    except client.Mute as e:
        warn("the broker at %s did not answer: %s" % (got["--pipe"], e))
        return 1
    sys.stdout.buffer.write(line)  # as it came, in UTF-8 whatever the console's code page
    return 0


def main(args):
    if "--help" in args or "-h" in args:
        print(__doc__)
        return 0
    try:
        got = options(args)
    except Usage as e:
        warn("%s\n\n%s" % (e, __doc__))
        return 2
    if got["verb"] == "--serve":
        return serve(got)
    if got["verb"] != "start":
        return ask(got)
    from .start import start

    usual = got["--pipe"].lower() == usual_pipe().lower()
    say = lambda text: print("broker: " + text)  # noqa: E731
    return 0 if start(got["--pipe"], words_of(got), usual, say, warn) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
