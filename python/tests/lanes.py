"""The Python tests as a process of PicoLanes: each test is a unit (tests.job.json).

    lanes.py names              every test that unittest finds, as a JSON list
    lanes.py serve              speak Droverish on standard input and output; the notes' folder
                                is in LANES_TEST_NOTES
    lanes.py work NOTES         run the tests named on standard input, one at a time, and leave a
                                note of how each went
    lanes.py plain              every test in one process, as by hand (plain.job.json)

The Drover that runs this is an earlier release (bootstrap.txt; suite.py), and the tests are of
the one in this checkout. One Python process cannot have both, so this file speaks the lines of
spec/droverish.md itself and imports neither; the tests run in Python processes under it (`work`),
which load the checkout's and make sure of it.

Starting one of those takes about half a second, as long as most tests themselves, so the short
tests share them (`SHARED`). A process goes on to another test only if the last one passed and left
nothing behind in it (`traces`). A longer test, or one whose time is not known, has a process of its
own. The next process is started while a test runs, so that it is ready when the test is over.

The folder is no parameter of the job: Warden keeps a unit's times by the job's parameters too, and
with another folder in them at each run every test was a new name to it.

A note, NOTES/<test>.json, is written by the test's own process. `suite.py` goes by the notes,
so that a Drover that loses a unit, or calls a failed one passed, makes no run pass.
"""

import fnmatch
import gc
import importlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.dirname(HERE)
PREFIX = "@drover "
WALL = 180  # seconds a test gets
TIMES = "times.json"  # in bootstrap/: how long each test took the last time
SHARED = 1.0  # seconds: a test that took less the last time may share its process with others

# What a test says of itself beside its name: patterns, and what they add (spec/droverish.md
# section 3). The last that fits wins.
ATTRIBUTES = []


def clean():
    """The environment a test has when it is run by hand: nothing of the Drover above it but
    the temporary directory."""
    return {
        k: v
        for k, v in os.environ.items()
        if k
        not in ("LANES_TEST_NOTES", "PYTHONPATH", "WARDEN_PIPE", "_MSPDBSRV_ENDPOINT_", "MAKEFLAGS")
        and not (k.startswith("DROVER_") and not k.startswith("DROVER_TEST_"))
    }


def names():
    """Every test, by unittest's own search. A file that cannot be imported is a test that
    fails, as unittest has it."""
    import unittest

    def walk(suite):
        for t in suite:
            if isinstance(t, unittest.TestSuite):
                yield from walk(t)
            else:
                yield t.id()

    sys.path.insert(0, PYTHON)
    return list(walk(unittest.TestLoader().discover(HERE)))


def say(o):
    sys.stdout.write("\n" + PREFIX + json.dumps(o) + "\n")
    sys.stdout.flush()


def last_times():
    try:
        with open(os.path.join(os.path.dirname(HERE), "..", "bootstrap", TIMES)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def chosen():
    """The tests that `--changed` chose (suite.py, impact.py), or None for every test."""
    path = os.environ.get("LANES_TEST_ONLY")
    if not path:
        return None
    with open(path, encoding="utf-8") as f:
        return set(json.load(f))


def listed():
    """The units, the one that took longest the last time first."""
    took, only = last_times(), chosen()
    units = []
    every = names()
    for name in sorted(
        every if only is None else [n for n in every if n in only], key=lambda n: -took.get(n, 1e9)
    ):
        u = {"name": name, "wall": WALL}
        if name in took:
            u["expect"] = round(took[name], 1)
        for pattern, more in ATTRIBUTES:
            if fnmatch.fnmatchcase(name, pattern):
                u.update(more)
        units.append(u)
    return units


def serve(notes):
    units, took = listed(), last_times()
    for i in range(0, len(units), 50):
        say({"units": units[i : i + 50]})
    say({"listed": True, "v": "0.17"})
    workers = Workers(notes)
    for line in sys.stdin:
        if not line.startswith(PREFIX):
            continue
        m = json.loads(line[len(PREFIX) :])
        if "run" in m:
            short = took.get(m["run"], SHARED) < SHARED
            say(run(notes, m["run"], m.get("temp"), workers, short))
    workers.close()


class Workers:
    """The processes that run the tests of this copy, one test at a time: one that may be used again
    (`used`), and one that has run nothing yet (`fresh`)."""

    def __init__(self, notes):
        self.notes, self.used, self.fresh = notes, None, None

    def start(self):
        return subprocess.Popen(
            [
                sys.executable,
                "-W",
                "always::ResourceWarning",
                os.path.abspath(__file__),
                "work",
                self.notes,
            ],
            cwd=PYTHON,
            env=clean(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )

    def run(self, order, short):
        """Have a test run, and return the exit code of its process: None if that goes on."""
        worker = self.used if short else None
        if worker is not None:
            self.used = None
        else:
            worker, self.fresh = self.fresh or self.start(), None
        try:
            worker.stdin.write(json.dumps(dict(order, last=not short)).encode() + b"\n")
            worker.stdin.flush()
        except OSError:
            pass  # it has gone: there is no answer, and its exit code says why
        if not short:
            self.fresh = self.start()
        if worker.stdout.readline().strip() == b"again":
            self.used = worker
            return None
        return self.end(worker)

    @staticmethod
    def end(worker):
        for pipe in (worker.stdin, worker.stdout):
            try:
                pipe.close()
            except OSError:
                pass
        return worker.wait()

    def drop(self):
        if self.used is not None:
            self.end(self.used)
            self.used = None

    def close(self):
        for worker in (self.used, self.fresh):
            if worker is not None:
                self.end(worker)
        self.used = self.fresh = None


def run(notes, name, temp, workers, short):
    """Run one test in one of `workers`, and say how it went."""
    # To a file and not a pipe: a process that a test leaves behind would keep a pipe open.
    temp = os.path.normpath(temp) if temp else None
    out = os.path.join(temp or os.environ.get("TEMP") or tempfile.gettempdir(), "output.txt")
    code = workers.run({"test": name, "temp": temp, "out": out}, short)
    try:
        with open(out, encoding="utf-8", errors="replace") as f:
            said = f.read()
        os.remove(out)
    except FileNotFoundError:
        said = ""  # its process ended before it began
    except OSError:
        pass
    for line in said.splitlines():
        print("| " + line)  # never a line of the protocol
    path = os.path.join(notes, name + ".json")
    try:
        with open(path) as f:
            note = json.load(f)
    except (OSError, ValueError):
        return {"done": name, "result": "error", "msg": "it left no note (exit code %s)" % code}
    if "ResourceWarning" in said and note["result"] in ("pass", "skip"):
        # Some come as the process ends, when its own note is written already. It did not pass,
        # and no other test runs in its process.
        workers.drop()
        note["result"], note["msg"] = "fail", "a ResourceWarning: see its output"
        with open(path, "w") as f:
            json.dump(note, f)
    if code and note["result"] in ("pass", "skip"):
        note["result"], note["msg"] = "error", "exit code %s" % code
        with open(path, "w") as f:
            json.dump(note, f)
    return {"done": name, "result": note["result"], **({"msg": note["msg"]} if note["msg"] else {})}


def work(notes):
    """Run the tests that standard input names, a line of JSON each, until one is the last, does not
    pass or leaves something behind. Standard output answers "again" after each other one."""
    orders, answers = os.fdopen(os.dup(0), "rb"), os.dup(1)
    # What a test starts has neither: standard input is empty for it, and its output goes to the
    # test's file. Until there is one, what is said here goes to standard error.
    nothing = os.open(os.devnull, os.O_RDWR)
    os.dup2(nothing, 0)
    os.dup2(2, 1)
    sys.path[:0] = [PYTHON, HERE]
    ours()
    import test_drover  # noqa: F401  The two files with most of the tests, while there is time.

    if sys.platform == "win32":  # elsewhere it is one skip, and has nothing to load
        import test_warden  # noqa: F401
    from lanebase import awake

    before = []
    for line in orders:
        order = json.loads(line)
        if order["temp"]:
            # Not TMPDIR, which Python prefers: the Drover above sets it, for the whole copy. With a
            # unit's own there, each run alone in a test leaves an empty folder to be warned of.
            os.environ["TEMP"] = os.environ["TMP"] = order["temp"]
        tempfile.tempdir = None  # it keeps the folder it found first
        # Where a test may write what it meets as it goes, kept with the notes also when it
        # is ended at its wall limit and its output is lost (test_drover.WslTrace).
        os.environ["LANES_TEST_TRACE"] = os.path.join(notes, order["test"] + ".trace.txt")
        out = os.open(
            order["out"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0)
        )
        os.dup2(out, 1)
        os.dup2(out, 2)
        os.close(out)
        if before:
            print("after %d other(s) in its process, the last %s" % (len(before), before[-1]))
        env, here, lost = dict(os.environ), os.getcwd(), awake.lost()
        good = one(notes, order["test"], before)
        gc.collect()  # what it left open is said now, in its own output
        left = traces(env, here, lost)
        if left:
            print("left in its process, which ends: %s" % ", ".join(left))
        sys.stdout.flush()
        sys.stderr.flush()
        if order["last"] or not good or left:
            # What it says as it ends still goes to the test's output.
            orders.close()
            sys.exit(0 if good else 1)
        before.append(order["test"])
        os.dup2(nothing, 1)
        os.dup2(nothing, 2)
        os.write(answers, b"again\n")
    orders.close()


def traces(env, here, lost):
    """What a test left behind in this process that the next one would meet."""
    from lanebase import awake

    def threads():
        # The clock's one thread is for the whole process, and stays. A Warden that ran here and
        # was stopped leaves two that wait for what does not come: for a folder to remove, and
        # for a client on a pipe whose name no other test has.
        stays = (threading.main_thread(), awake._thread)
        idle = ("(_remover)", "(_accept)")
        return [t for t in threading.enumerate() if t not in stays and not t.name.endswith(idle)]

    # Drover's watchdog looks each 0.25 s whether its run is over. One that still watches could
    # end this process under the next test.
    end = time.monotonic() + 0.4
    while threads() and time.monotonic() < end:
        time.sleep(0.01)
    left = ["the thread %s" % t.name for t in threads()]
    now = dict(os.environ)
    left += ["the variable %s" % k for k in sorted(set(env) | set(now)) if env.get(k) != now.get(k)]
    if os.getcwd() != here:
        left.append("the current folder")
    if awake.lost() != lost:
        left.append("a sleep, in the clock")
    return left


def plain():
    """The plain run: every test in one process, by unittest's own search, as by hand
    (plain.job.json). Its output is kept in a file and then said, as in `run`."""
    env = clean()
    out = os.path.join(env.get("TEMP") or tempfile.gettempdir(), "plain-output.txt")
    with open(out, "wb") as f:
        # `-v`, so that what skipped is named (release.py holds it to the skips a release allows).
        code = subprocess.run(
            [
                sys.executable,
                "-W",
                "always::ResourceWarning",
                "-m",
                "unittest",
                "discover",
                "-v",
                "tests",
            ],
            cwd=PYTHON,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
        ).returncode
    with open(out, encoding="utf-8", errors="replace") as f:
        sys.stdout.write(f.read())
    sys.stdout.flush()
    return code


def ours():
    """Make sure that what is tested is this checkout's."""
    import drover
    import warden

    for module in (drover, warden):
        if os.path.dirname(os.path.dirname(os.path.abspath(module.__file__))) != PYTHON:
            sys.exit("%s is not this checkout's: %s" % (module.__name__, module.__file__))


def one(notes, name, before):
    """Run one test and leave its note. True if it passed or skipped. `before` are those that ran
    in this process before it."""
    import unittest

    # A module that skips itself as it is imported (a Warden module off Windows) is one test that
    # unittest's search names after it, and that cannot be loaded by that name: it is run as one
    # that skips for the module's reason.
    skipped = "unittest.loader.ModuleSkipped."
    if name.startswith(skipped):
        try:
            importlib.import_module(name[len(skipped) :])
            suite = unittest.defaultTestLoader.loadTestsFromName(name)  # it did not skip: fails
        except unittest.SkipTest as e:
            why = e

            def skips():
                raise why

            suite = unittest.TestSuite([unittest.FunctionTestCase(skips)])
    else:
        suite = unittest.defaultTestLoader.loadTestsFromName(name)
    recorder = _recorder()
    if recorder is not None:
        recorder.begin()
    began = time.time()
    got = unittest.TextTestRunner(verbosity=2).run(suite)
    recorded = recorder.end() if recorder is not None else {}
    wrong = got.failures + got.errors
    result = (
        "fail"
        if wrong or got.unexpectedSuccesses or got.testsRun != 1
        else "skip"
        if got.skipped
        else "pass"
    )
    # Of a traceback, the line that says what was wrong: the last that is not indented and
    # names its exception.
    lines = [t for t in wrong[0][1].splitlines() if t[:1].strip() and ": " in t] if wrong else []
    msg = (
        (lines[-1] if lines else wrong[0][1].strip()[-200:])
        if wrong
        else got.skipped[0][1]
        if got.skipped
        else "it ran %d tests, not one" % got.testsRun
        if got.testsRun != 1
        else None
    )
    # Written whole or not at all.
    path = os.path.join(notes, name + ".json")
    with open(path + ".new", "w") as f:
        json.dump(
            {
                "test": name,
                "result": result,
                "msg": msg,
                "began": began,
                "wall": round(time.time() - began, 3),
                **({"after": before} if before else {}),
                **recorded,
            },
            f,
        )
    os.replace(path + ".new", path)
    return result in ("pass", "skip")


_RECORDER = []


def _recorder():
    """What notes the functions a test runs, in a run with `--record` (impact.py); else None."""
    if not os.environ.get("LANES_TEST_MAP"):
        return None
    if not _RECORDER:
        import impact

        _RECORDER.append(impact.Recorder())
    return _RECORDER[0]


if __name__ == "__main__":
    if sys.argv[1] == "names":
        print(json.dumps(names()))
    elif sys.argv[1] == "serve":
        serve(os.environ["LANES_TEST_NOTES"])
    elif sys.argv[1] == "plain":
        sys.exit(plain())
    elif sys.argv[1] == "work":
        work(sys.argv[2])
    else:
        sys.exit("lanes.py: names, serve, work or plain")
