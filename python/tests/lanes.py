"""The Python tests as a process of Lanes: each test is a unit (tests.job.json).

    lanes.py names              every test that unittest finds, as a JSON list
    lanes.py serve              speak Droverish on standard input and output; the notes' folder
                                is in LANES_TEST_NOTES
    lanes.py one NOTES TEST     run one test, and leave a note of how it went
    lanes.py plain              every test in one process, as by hand (plain.job.json)

The Drover that runs this is an earlier release (bootstrap.txt; suite.py), and the tests are of
the one in this checkout. One Python process cannot have both, so this file speaks the lines of
spec/droverish.md itself and imports neither; each test has a Python process of its own, which
loads the checkout's and makes sure of it.

The folder is no parameter of the job: Warden keeps a unit's times by the job's parameters too, and
with another folder in them at each run every test was a new name to it.

A note, NOTES/<test>.json, is written by the test's own process. `suite.py` goes by the notes,
so that a Drover that loses a unit, or calls a failed one passed, makes no run pass.
"""

import fnmatch
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.dirname(HERE)
PREFIX = "@drover "
WALL = 180  # seconds a test gets
TIMES = "times.json"  # in bootstrap/: how long each test took the last time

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


def listed():
    """The units, the one that took longest the last time first."""
    took = last_times()
    units = []
    for name in sorted(names(), key=lambda n: -took.get(n, 1e9)):
        u = {"name": name, "wall": WALL}
        if name in took:
            u["expect"] = round(took[name], 1)
        for pattern, more in ATTRIBUTES:
            if fnmatch.fnmatchcase(name, pattern):
                u.update(more)
        units.append(u)
    return units


def serve(notes):
    units = listed()
    for i in range(0, len(units), 50):
        say({"units": units[i : i + 50]})
    say({"listed": True, "v": "0.17"})
    for line in sys.stdin:
        if not line.startswith(PREFIX):
            continue
        m = json.loads(line[len(PREFIX) :])
        if "run" in m:
            say(run(notes, m["run"], m.get("temp")))


def run(notes, name, temp):
    """Run one test in a process of its own, and say how it went."""
    env = clean()
    if temp:
        env["TEMP"] = env["TMP"] = os.path.normpath(temp)
    # To a file and not a pipe: a process that a test leaves behind would keep a pipe open.
    out = os.path.join(env.get("TEMP") or HERE, "output.txt")
    with open(out, "wb") as f:
        code = subprocess.run(
            [
                sys.executable,
                "-W",
                "always::ResourceWarning",
                os.path.abspath(__file__),
                "one",
                notes,
                name,
            ],
            cwd=PYTHON,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
        ).returncode
    with open(out, encoding="utf-8", errors="replace") as f:
        said = f.read()
    try:
        os.remove(out)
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
        # Some come as the process ends, when its own note is written already.
        note["result"], note["msg"] = "fail", "a ResourceWarning: see its output"
        with open(path, "w") as f:
            json.dump(note, f)
    if code != 0 and note["result"] in ("pass", "skip"):
        note["result"], note["msg"] = "error", "exit code %s" % code
        with open(path, "w") as f:
            json.dump(note, f)
    return {"done": name, "result": note["result"], **({"msg": note["msg"]} if note["msg"] else {})}


def plain():
    """The plain run: every test in one process, by unittest's own search, as by hand
    (plain.job.json). Its output is kept in a file and then said, as in `run`."""
    env = clean()
    out = os.path.join(env.get("TEMP") or HERE, "plain-output.txt")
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


def one(notes, name):
    import unittest

    sys.path[:0] = [PYTHON, HERE]
    import drover
    import warden

    for module in (drover, warden):
        if os.path.dirname(os.path.dirname(os.path.abspath(module.__file__))) != PYTHON:
            sys.exit("%s is not this checkout's: %s" % (module.__name__, module.__file__))
    suite = unittest.defaultTestLoader.loadTestsFromName(name)
    began = time.time()
    got = unittest.TextTestRunner(verbosity=2).run(suite)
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
            },
            f,
        )
    os.replace(path + ".new", path)
    sys.exit(0 if result in ("pass", "skip") else 1)


if __name__ == "__main__":
    if sys.argv[1] == "names":
        print(json.dumps(names()))
    elif sys.argv[1] == "serve":
        serve(os.environ["LANES_TEST_NOTES"])
    elif sys.argv[1] == "plain":
        sys.exit(plain())
    else:
        one(sys.argv[2], sys.argv[3])
