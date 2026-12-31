"""The checker.

    python -m drover check JOBFILE [--param NAME=VALUE]... [--show]
    python -m drover try [options] -- COMMAND...
    python -m drover try [options] --job JOBFILE --process NAME
    python -m drover run JOBFILE [--width N] [--alone] [--param NAME=VALUE]...
                         [--only PAT]... [--exclude PAT]... [--set NAME]
                         [--repeat N] [--list]
    python -m drover status [--watch [SECONDS]] [--past [MINUTES]] [--json]
    python -m drover stop JOB [--now]

`run` runs a whole job file under Warden, starting one in the background if none is listening.
With `--alone`, an exception, it runs with no Warden and keeps the units running at once within
a width. `status` prints what Warden knows of every job. `stop` has Warden pass a stop to a job's
Drover: 0 it was passed, 1 Warden passes none, 3 no Warden is listening.
`check` reads a job file and reports every mistake in it. Nothing is started.
`try` starts one process, reads its list of units, runs them and checks every line. Units run one
at a time, or as many at once as the process says it has slots for.

Exit codes: 0 all good; 1 a unit failed; 2 the job file or the process broke the specification;
3 Warden was lost while the job ran, or is not there for `status` or gives it no answer; 4 the
job was ended at its wait limit.
"""

import argparse
import json
import os
import sys

from lanebase import win

from . import jobfile, launch
from .drive import TICKS, drive
from .match import matches
from .process import take_stdin
from .run import ENDING
from .run import run as run_job

AGAIN = 0.5  # seconds after a Ctrl+C before a further one counts: a wrapper may pass on one twice

ANSWER = 10.0  # seconds `status` waits for Warden's answer


def _params(pairs):
    out = {}
    for p in pairs or []:
        if "=" not in p:
            raise SystemExit("--param takes NAME=VALUE, not %r" % p)
        k, v = p.split("=", 1)
        out[k] = v
    return out


def _repeat(text):
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("a whole number, 1 or more: %r" % text)
    return int(text)


def _seconds(text):
    try:
        n = float(text)
    except ValueError:
        n = 0.0
    if not n > 0 or n == float("inf"):
        raise argparse.ArgumentTypeError("a number of seconds above 0: %r" % text)
    return n


def _progress(a):
    """`--progress`, else DROVER_PROGRESS, else None (spec/running.md section 1). A variable that
    is no number of seconds is said, and the run goes on without the lines."""
    if a.progress is not None:
        return a.progress
    env = os.environ.get("DROVER_PROGRESS", "")
    if not env:
        return None
    try:
        return _seconds(env)
    except argparse.ArgumentTypeError:
        text = "drover: DROVER_PROGRESS=%r is no number of seconds above 0: no progress lines" % env
        print(json.dumps({"t": "say", "text": text}) if a.echo == "json" else text, flush=True)
        return None


def _report_problems(problems):
    for p in problems:
        print(p)
    errors = sum(1 for p in problems if p.level == "error")
    return errors


def cmd_check(a):
    job, problems = jobfile.check(a.jobfile, _params(a.param))
    errors = _report_problems(problems)
    if job and a.show:
        for p in job.processes:
            kind = "plain" if p.plain else "units in %s/" % p.namespace
            print("%s  [%s, %s]" % (p.name, p.host, kind))
            print("    cwd  %s" % p.cwd_host)
            print("    run  %s" % " ".join(p.run))
    if errors:
        print("%s: %d error(s)" % (a.jobfile, errors))
        return 2
    n = len(job.processes)
    print("%s: good, %d process%s" % (a.jobfile, n, "" if n == 1 else "es"))
    return 0


def cmd_try(a):
    cwd = env = priority = None
    if a.job:
        if not a.process:
            raise SystemExit("--job needs --process NAME")
        job, problems = jobfile.check(a.job, _params(a.param))
        if _report_problems(problems):
            return 2
        found = [p for p in job.processes if p.name == a.process]
        if not found:
            raise SystemExit("%s has no process named %s" % (a.job, a.process))
        p = found[0]
        if p.plain:
            raise SystemExit("%s is a plain process: it has no units to list" % a.process)
        if p.host == "wsl":
            raise SystemExit(
                "%s runs in WSL, which this checker does not start. Run its command "
                "yourself through wsl.exe:  python -m drover try -- wsl.exe ..." % a.process
            )
        # As a run starts it: its wrapper, and the environment merged as Windows matches a name.
        cmd, cwd, priority = p.command(), p.cwd, p.priority
        env = dict(os.environ)
        for src in (p.job_env, p.environment()):
            env = launch.with_env(env, src)
    else:
        cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
        if not cmd:
            raise SystemExit("give a command after --, or --job and --process")

    only = None
    if a.only:

        def only(name):
            return any(matches(name, pat) for pat in a.only)

    def on_line(unit, text):
        if a.output:
            print("    %s| %s" % (unit or "", text))

    def on_done(r):
        if a.verbose or r["result"] in ("fail", "error"):
            where = "  at %s" % r["at"] if r["at"] else ""
            print("%-5s %s  (%.3f s)%s" % (r["result"], r["name"], r["wall"], where))
            if r["msg"] and r["result"] != "pass":
                for text in str(r["msg"]).splitlines():
                    if text.strip():
                        print("      %s" % text)

    rep = drive(
        cmd,
        cwd=cwd,
        env=env,
        order=a.order,
        seed=a.seed,
        only=only,
        limit=a.limit,
        list_only=a.list,
        list_wall=a.list_wall,
        unit_wall=a.unit_wall,
        on_line=on_line,
        on_done=on_done,
        slots=a.slots,
        priority=priority,
    )

    if a.list:
        for u in rep.units:
            attrs = ", ".join("%s=%s" % (k, v) for k, v in u.items() if k != "name")
            print("%s%s" % (u["name"], "  (%s)" % attrs if attrs else ""))
    for w in rep.warnings:
        print("warning: %s" % w)
    for e in rep.errors:
        print("error: %s" % e)

    if not a.list:
        ran = len(rep.results)
        cases = sum(len(r["cases"]) for r in rep.results)
        tiny = sum(1 for r in rep.results if r["wall"] < TICKS)
        longest = max(rep.results, key=lambda r: r["wall"], default=None)
        print(
            "%d of %d units run: %d pass, %d fail, %d error, %d skip; %d cases; %.1f s"
            % (
                ran,
                len(rep.units),
                rep.count("pass"),
                rep.count("fail"),
                rep.count("error"),
                rep.count("skip"),
                cases,
                sum(r["wall"] for r in rep.results),
            )
        )
        if rep.slots > 1:
            print(
                "slots: the process has %d; up to %d units were run at once"
                % (rep.slots, rep.width)
            )
        if rep.seed is not None:
            print("order: shuffle, --seed %d" % rep.seed)
        elif rep.order != "listed":
            print("order: %s" % rep.order)
        if longest and longest["wall"] > 30:
            print(
                "note: %s took %.0f s; a unit over about 30 s is worth splitting"
                % (longest["name"], longest["wall"])
            )
        if tiny:
            print(
                "note: %d unit(s) ran for under two clock ticks (%.0f ms); consider listing "
                "small cases together" % (tiny, TICKS * 1000)
            )
        reasons = {}
        for _, why in rep.not_run:
            reasons[why] = reasons.get(why, 0) + 1
        for why, n in sorted(reasons.items()):
            print("not run: %d (%s)" % (n, why))
    print("Droverish: %s" % ("conforms" if rep.ok else "%d error(s)" % len(rep.errors)))
    if not rep.ok:
        return 2
    return 0 if rep.passed else 1


def cmd_run(a):
    if a.set and a.only:
        text = (
            "drover: --set and --only do not go together: a set says what --only would. "
            "--exclude may be added to a set"
        )
        if a.echo == "json":  # nothing but JSON on standard output (section 11)
            print(json.dumps({"t": "say", "text": text}))
            print(json.dumps({"t": "end", "code": 2, "result": None}))
        else:
            print(text)
        return 2
    if a.list:
        from .listing import list_job

        return list_job(a.jobfile, _params(a.param), a.only, a.exclude, a.set)
    # Drover's own standard input is read for `stop` lines (the owner, 2026-12-13): whoever
    # started the run may stop it, gracefully and then at once. It ends here: nothing that Drover
    # starts gets it (the owner, 2026-12-30).
    try:
        stop_input = take_stdin()
    except OSError:  # no standard input at all
        stop_input = None
    posix = _as_program()
    try:
        return run_job(
            a.jobfile,
            _params(a.param),
            a.width,
            a.only,
            a.exclude,
            a.logs,
            a.verbose,
            warden=False if a.alone else None,
            subset=a.set,
            stop_input=stop_input,
            echo=a.echo,
            repeat=a.repeat,
            progress=_progress(a),
        )
    except KeyboardInterrupt:
        # Outside the job's loop, which takes one itself: while the run waited to begin, as a
        # rule. It ended with a traceback (the review of 0.29.0, LX-8).
        cut = ENDING.is_set()
        ENDING.set()
        if a.echo != "json":  # whose last object is said already
            print("drover: interrupted%s" % (" again: its ending is cut short" if cut else ""))
        return 2
    finally:
        ENDING.set()
        _CtrlC.last = True
        if posix is not None:
            # What the processes left behind, and what came back to Drover from them: ended
            # with the run, as a job object of Windows ends it (topics/linux.md).
            posix.end_all_groups()
            left = posix.end_children()
            if left:
                print(
                    "drover: %d process(es) the run left could not be ended: %s"
                    % (len(left), ", ".join(map(str, left))),
                    file=sys.stderr,
                )


class _CtrlC:
    """What `_interrupted` knows of the Ctrl+C that came before."""

    first = None  # when the first came, by `time.monotonic`
    last = False  # what is left of the run is being killed, which nothing cuts short


def _interrupted(signum, frame):
    """Off Windows, a signal that ends the run. One that comes once the job is being ended is
    passed over: it broke the ending off, with processes left and no `result.json` (the review of
    0.29.0, LX-8). But a second Ctrl+C cuts the ending short, as on Windows, and what the run
    started is killed first, by a thread, since what was interrupted may hold a lock (the owner,
    2026-12-31); `result.json` may be missing then."""
    import signal
    import stat
    import threading
    import time

    if signum == signal.SIGINT:
        now = time.monotonic()
        if _CtrlC.first is None:
            _CtrlC.first = now
        elif now - _CtrlC.first < AGAIN or _CtrlC.last:
            return
        elif ENDING.is_set():
            from lanebase import posix

            threading.Thread(target=posix.end_all_groups, daemon=True).start()
            raise KeyboardInterrupt
    if signum == signal.SIGHUP:
        # The terminal has gone: what is still said would fail, and end the ending. (`isatty`
        # says no of one that has gone.)
        for fd in (1, 2):
            if stat.S_ISCHR(os.fstat(fd).st_mode):
                null = os.open(os.devnull, os.O_WRONLY)
                os.dup2(null, fd)
                os.close(null)
    if not ENDING.is_set():
        raise KeyboardInterrupt


def _as_program():
    """Off Windows, for a run that is this program: Drover is the subreaper of what its processes
    leave, and SIGTERM and SIGHUP end the run as Ctrl+C does (the owner, 2026-12-26). Returns
    `lanebase.posix`, or None on Windows."""
    if os.name == "nt":
        return None
    import signal

    from lanebase import posix

    posix.subreaper()
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        # One that whoever started the run has ignored stays so, as `nohup` does with SIGHUP.
        if signal.getsignal(getattr(signal, name)) is not signal.SIG_IGN:
            signal.signal(getattr(signal, name), _interrupted)
    return posix


def _no_answer(pid=None):
    """What `status` says of a Warden that listens and does not answer: a full machine can make
    it late by seconds."""
    return "drover: Warden%s is listening and has not answered within %g s; it may be busy" % (
        " (process %s)" % pid if pid is not None else "",
        ANSWER,
    )


def watch(every=None, rounds=None, out=sys.stdout, pipe=None):
    """Print what Warden knows, in place, as it changes. Until Ctrl+C, or for `rounds`
    prints. This is a monitor (spec/monitor.md): it asks once with a watch that stays open,
    and Warden sends what changes, in batches no closer than `every` seconds. The text is
    printed again at each change, and each second for its clocks."""
    import time

    from .link import status_text
    from .monitor import EVERY, Monitor

    os.system("")  # lets a console of Windows take the cursor sequences
    mon = Monitor(pipe, every=every or EVERY)
    n, printed = 0, 0.0
    try:
        while rounds is None or n < rounds:
            changed = mon.step(min(1.0, every or 1.0))
            if not changed and mon.state is not None and time.monotonic() - printed < 1.0:
                continue
            n, printed = n + 1, time.monotonic()
            state = mon.picture()
            if state:
                lines = status_text(state)
            elif mon.refused:
                lines = ["drover: Warden opens no watch: %s" % mon.refused]
            elif mon.link is not None:
                lines = ["drover: Warden is listening and has not answered yet"]
            else:
                lines = ["drover: no Warden is listening"]
            lines.insert(0, time.strftime("%H:%M:%S") + "   (Ctrl+C to stop)")
            # Home, each line cleared to its end, then the rest of the screen cleared.
            out.write("\x1b[H" + "".join(line + "\x1b[K\n" for line in lines) + "\x1b[J")
            out.flush()
    except KeyboardInterrupt:
        pass
    mon.close()
    return 0


def past(minutes, as_json=False, out=sys.stdout, pipe=None):
    """Print what ran in the last `minutes` minutes, as Warden has it on record: a line for
    each unit, each further lane of a build, each block and each service's lanes; or, as
    JSON, Warden's answer with all its records in one object."""
    import json
    import time

    from .monitor import history, past_text

    start = time.time() - 60.0 * minutes
    answer = history(pipe, "units", start, timeout=ANSWER, earlier=True, mute={})
    if as_json:
        out.write(json.dumps(answer or None) + "\n")
    elif answer is None:
        out.write("drover: no Warden is listening\n")
    elif not answer:
        out.write(_no_answer() + "\n")
    elif answer.get("t") == "no":
        out.write("drover: Warden does not answer that: %s\n" % answer.get("why"))
    else:
        out.write("\n".join(past_text(answer)) + "\n")
    return 0 if answer and answer.get("t") == "history" else 3


def cmd_status(a):
    from .link import Link, status_text, versions

    if a.watch is not None:
        return watch(max(0.1, a.watch) if a.watch else None)
    if a.past is not None:
        return past(a.past, a.json)
    state = pid = None  # no Warden is listening; a state of {} is one that has not answered
    link = Link.connect()
    if link:
        pid = link.process()
        link.send({"t": "watch", "once": True})
        got = link.answer(ANSWER)
        if got is None:
            state = {}
        elif got:  # else it went before it answered
            state = got
        link.close()
    if a.json:
        # One JSON object on one line. `warden` and `drover` are specified (spec/README.md,
        # "Which Warden is running"); `state` is what Warden said, and is not.
        import json

        print(json.dumps(dict(versions(state), state=state or None)))
        return 0 if state else 3
    if not state:
        print("drover: no Warden is listening" if state is None else _no_answer(pid))
        return 3
    for line in status_text(state):
        print(line)
    return 0


def cmd_stop(a):
    """`drover stop JOB [--now]` (job-file.md section 10; the owner, 2026-12-13): Warden passes
    the stop to that job's Drover, which stops as for a `stop` line on its standard input. The
    job is named by its number (`J-215` or `215`) or by a name that one job under Warden has."""
    from lanebase import ask, pipe_name

    pipe = pipe_name()
    got = ask(pipe, {"t": "stop", "job": a.job, "now": bool(a.now)}, mute={})
    if got is None:
        print("drover: no Warden is listening on %s" % pipe)
        return 3
    if got.get("t") == "passed":
        print(
            "drover: %s (%s) is asked to stop%s"
            % (
                got.get("job"),
                got.get("name"),
                ", at once"
                if got.get("now")
                else ": nothing more starts, and what runs is let finish; `drover stop %s` again, "
                "or `--now`, ends it at once" % got.get("job"),
            )
        )
        return 0
    print("drover: Warden passes no stop: %s" % (got.get("why") or "it gave no answer"))
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="python -m drover",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="verb")
    sub.required = True

    c = sub.add_parser("check", help="check a job file; start nothing")
    c.add_argument("jobfile")
    c.add_argument("--param", action="append", metavar="NAME=VALUE")
    c.add_argument("--show", action="store_true", help="print each process's expanded command")
    c.set_defaults(fn=cmd_check)

    r = sub.add_parser("run", help="run a whole job file, under Warden or alone")
    r.add_argument("jobfile")
    r.add_argument(
        "--width",
        type=int,
        metavar="N",
        help="at most N lanes at once, for special circumstances only (default: under Warden, "
        "what it gives; alone, DROVER_STANDALONE, or three quarters of the logical processors)",
    )
    r.add_argument(
        "--alone",
        action="store_true",
        help="do not look for Warden (so does the variable DROVER_STANDALONE)",
    )
    r.add_argument("--param", action="append", metavar="NAME=VALUE")
    r.add_argument(
        "--only",
        action="append",
        metavar="PATTERN",
        help="run only units whose full name matches (* and ? are wildcards)",
    )
    r.add_argument("--exclude", action="append", metavar="PATTERN")
    r.add_argument(
        "--set", metavar="NAME", help="run the subset of that name from the job file's `sets`"
    )
    r.add_argument(
        "--repeat",
        type=_repeat,
        metavar="N",
        help="run each selected unit N times, never two of its tries at once; what is only "
        "brought runs once (spec/running.md section 1)",
    )
    r.add_argument(
        "--list",
        action="store_true",
        help="print the full name of each unit the run would run, and run nothing: each "
        "Droverish process is started until it has listed, with no Warden",
    )
    r.add_argument("--logs", metavar="DIR", help="where the logs and result.json go")
    r.add_argument("--verbose", action="store_true", help="a line per unit")
    r.add_argument(
        "--progress",
        metavar="SECONDS",
        type=_seconds,
        help="every SECONDS, a line of how far the run is and the unit that has run longest "
        "(so does the variable DROVER_PROGRESS)",
    )
    r.add_argument(
        "--echo",
        nargs="?",
        const="text",
        choices=("text", "json"),
        help="print the processes' output as it comes, each line tagged with its "
        "unit; `--echo json`: everything as JSON objects, one per line "
        "(spec/job-file.md section 11)",
    )
    r.set_defaults(fn=cmd_run)

    s = sub.add_parser("status", help="print what Warden knows of every job")
    s.add_argument(
        "--watch",
        nargs="?",
        type=float,
        const=0.0,
        metavar="SECONDS",
        help="print it in place as it changes: Warden sends what changes, no "
        "closer than so many seconds (default a quarter); under a Warden "
        "that sends none, ask again every so many (default 1)",
    )
    s.add_argument(
        "--past",
        nargs="?",
        type=float,
        const=10.0,
        metavar="MINUTES",
        help="print what ran in the last so many minutes (default 10), from "
        "Warden's record, which it keeps in memory for two hours",
    )
    s.add_argument(
        "--json",
        action="store_true",
        help="print one JSON object: which release Warden and this Drover are, "
        "and Warden's state; with --past, Warden's answer",
    )
    s.set_defaults(fn=cmd_status)

    st = sub.add_parser(
        "stop",
        help="stop a job under Warden: nothing more starts, and what "
        "runs is let finish; a second stop ends it at once",
    )
    st.add_argument(
        "job", help="the job's number (J-215 or 215), or its name if one job under Warden has it"
    )
    st.add_argument("--now", action="store_true", help="end the job at once")
    st.set_defaults(fn=cmd_stop)

    t = sub.add_parser("try", help="run one process over the pipe and check what it says")
    t.add_argument("--job", metavar="JOBFILE", help="take the command from a job file")
    t.add_argument("--process", metavar="NAME")
    t.add_argument("--param", action="append", metavar="NAME=VALUE")
    t.add_argument("--list", action="store_true", help="print the list of units and stop")
    t.add_argument(
        "--only",
        action="append",
        metavar="PATTERN",
        help="run only units matching this pattern (* and ? are wildcards)",
    )
    t.add_argument("--limit", type=int, metavar="N", help="run at most N units")
    t.add_argument(
        "--order",
        choices=("listed", "reverse", "shuffle"),
        default="listed",
        help="the order units are named in; Drover's own order is not the list's",
    )
    t.add_argument("--seed", type=int, help="the seed for --order shuffle")
    t.add_argument(
        "--list-wall",
        type=float,
        default=60.0,
        metavar="S",
        help="seconds to wait for the list (default 60)",
    )
    t.add_argument(
        "--unit-wall",
        type=float,
        default=600.0,
        metavar="S",
        help="seconds to wait for one unit (default 600)",
    )
    t.add_argument(
        "--slots",
        type=int,
        metavar="N",
        help="run at most N units at once (default: as many as the process has slots)",
    )
    t.add_argument("--verbose", action="store_true", help="a line per unit")
    t.add_argument("--output", action="store_true", help="the process's own output too")
    t.add_argument("command", nargs=argparse.REMAINDER)
    t.set_defaults(fn=cmd_try)

    a = ap.parse_args(argv)
    # A unit's name or message may hold what the console's encoding cannot: never die printing it.
    # Each line goes out as it is printed: a program that reads Drover through a pipe has it as
    # it comes (`--echo`, job-file.md section 11), and may act on it, with a `stop` (section 10).
    # Python buffers standard output in blocks when it is a pipe (release 0.19.1).
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace", line_buffering=True)
    # A unit in a dialog box would hold its lanes until somebody closes it (the owner, 2026-12-30:
    # "Turn them off").
    win.no_error_dialogs()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
