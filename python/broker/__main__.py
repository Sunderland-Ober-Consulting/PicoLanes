"""python -m broker --serve [options]: be the broker, until it is asked to stop.

    --pipe NAME      the pipe, with or without \\\\.\\pipe\\ before it
    --prefix TEXT    what the desktops' names begin with (tbpool-)
    --max N          the most slots, 1 to 256 (32)
    --ports A-B      the range for ports, or none (48000-48199)
    --log FILE       the log, or none (%LOCALAPPDATA%\\tbbroker\\tbbroker.log)

Exit codes: 0 it was stopped, 1 it failed, 2 a mistake in the command line, 3 another broker serves
the pipe. `start`, `status` and `stop` are not built yet (topics/broker.md, slice 5).
"""

import os
import sys

from lanebase.ports import span_of

from .log import Log

PIPES = "\\\\.\\pipe\\"


class Usage(Exception):
    pass


def options(args):
    """The options by name. Raises Usage."""
    home = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or "."
    got = {
        "--pipe": PIPES + "tbbroker-" + os.environ.get("USERNAME", ""),
        "--prefix": "tbpool-",
        "--max": "32",
        "--ports": "48000-48199",
        "--log": os.path.join(home, "tbbroker", "tbbroker.log"),
    }
    args = list(args)
    while args:
        name = args.pop(0)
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
    if got["--log"] == "none":
        got["--log"] = ""
    return got


def serve(got):
    from .answers import Answers
    from .machine import Machine
    from .pipe import Pipe, Taken
    from .pool import Pool

    log = Log(got["--log"])
    try:
        # The pipe first: a broker that is not to serve looks at no desktop.
        pipe = Pipe(got["--pipe"], log.say)
    except Taken:
        return 3
    pool = Pool(Machine(), got["--prefix"], got["--max"], got["--ports"], log=log.say)
    log.say("serving %(--pipe)s: slots %(--prefix)s1-%(--max)d, ports %(--ports)s" % got)
    pipe.serve(Answers(pool, got["--pipe"], got["--log"], log.say))
    log.say("stopped")
    return 0


def main(args):
    try:
        if args[:1] != ["--serve"]:
            raise Usage("only --serve is built")
        got = options(args[1:])
    except Usage as e:
        print("broker: %s\n\n%s" % (e, __doc__), file=sys.stderr)
        return 2
    return serve(got)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
