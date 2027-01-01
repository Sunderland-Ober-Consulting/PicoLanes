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

import sys
import traceback

from .log import Log
from .options import Usage, options, usual_pipe, words_of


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
        ports = "ports %d-%d" % got["--ports"] if got["--ports"] else "no ports"
        log.say("serving %(--pipe)s: slots %(--prefix)s1-%(--max)d, " % got + ports)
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
