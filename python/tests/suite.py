"""Run the tests as jobs of PicoLanes, under the Drover of an earlier release.

    bin\\tests.cmd [--only PATTERN]... [--exclude PATTERN]... [--alone] [--width N]
    bin\\tests.cmd --sim | --node | --plain | --skew
    bin\\tests.cmd --tree DIR [--only PATTERN]...
    bin\\tests.cmd --record | --changed

`--changed`, the tests that ran what has changed since the map's commit (impact.py). Not for
daily use yet (the owner, 2026-12-27): a whole run in which tests fail runs each again alone,
and where one fails again, `--changed`, to see whether it finds it (`again`). Every whole run that
passes on a tree with no change outside its commit keeps the map of the functions and lines each
test runs, as `--record` does for any whole run that passes. Each run of the Python tests here
adds its line to runs.csv, which the session commits (`log`).

Every run of a test goes through a job file (owner, 2026-12-13). With no kind named, the Python
tests, each a unit (tests.job.json). `--sim`, the simulator's tests (sim/sim.job.json); `--node`,
Node's (node/node.job.json); `--plain`, the plain run: every Python test in one process, by
unittest's own search, as by hand, beside four idle lanes (python/tests/plain.job.json);
`--skew`, this tree against every release from a floor, both ways (python/tests/skew.py). `--tree
DIR` runs the tests of another tree, such as a copy of the old code with a new test in it
(`git archive HEAD python | tar -x -C DIR`); it is run by this checkout's bootstrap release, and
its times are not kept.

What runs the tests is not what they test (owner, 2026-12-11): bootstrap.txt names a release by its
tag and its commit, a line for each platform (`windows`, `linux`; the owner, 2026-12-26), whose
python/ is taken out of git into bootstrap/<release>/ and held to git's copy before each run. A tag
that has moved from that commit is refused. The tests are this checkout's (lanes.py).

On Linux all that a run keeps is in bootstrap/linux/ in place of bootstrap/ (the owner,
2026-12-26), and `--skew`, whose older releases need Windows, is refused; bin/tests starts it there.

Whether the run passed is not that Drover's to say alone. Each test leaves a note of its own,
and the run passes when Drover says so and every test that unittest finds has a note that it
passed. A run with a selection is said to be a part.

Everything a run says is kept in bootstrap/runs/<time>/; the last KEPT runs are. One line of each
run stays in bootstrap/history.jsonl: what ran, on which commit, and the name of each test that did
not pass, so that a test which fails now and then is found by its name. The check before a
release (release.py, bin\\release-check.cmd) runs this twice, and the plain run when it is due.
A run of a job that is one process or a few (`--sim`, `--node`, `--plain`,
`--skew`) is judged by Drover's word and by its processes' own output, kept in its logs: each says
that its tests passed, and none names a ResourceWarning.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
# The platform whose line of bootstrap.txt is taken; Drover runs off Windows on Linux alone.
PLATFORM = "windows" if sys.platform == "win32" else "linux"
PLATFORMS = ("windows", "linux")
PLACE = os.path.join(ROOT, "bootstrap", *([] if PLATFORM == "windows" else [PLATFORM]))
KEPT = 30
# The interpreter itself. The install manager's `python` starts it in a job object that lets
# what it starts go, and so out of Drover's: neither containment nor priority would reach it.
# Elsewhere there is no such thing, and the base of a venv would not have the venv's packages.
PYTHON = (
    getattr(sys, "_base_executable", None) if sys.platform == "win32" else None
) or sys.executable


def git(*words):
    """What git says, or None if it fails."""
    got = subprocess.run(
        ["git"] + list(words),
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    return None if got.returncode else got.stdout.strip()


def put(path, data):
    """Write `data` to `path`, whole or not at all. Other runs may do the same at the same moment:
    each has a new file of its own, and Windows refuses to replace one that another has open."""
    made, new = tempfile.mkstemp(suffix=".new", dir=os.path.dirname(path))
    with os.fdopen(made, "wb") as f:
        f.write(data)
    end = time.monotonic() + 10
    while True:
        try:
            return os.replace(new, path)
        except PermissionError:
            if time.monotonic() > end:
                os.remove(new)
                raise
            time.sleep(0.02)


def bootstrap(text, platform=None):
    """(tag, commit) of the release that `text`, bootstrap.txt, names for `platform`: a line for
    each platform, of the platform, the release's tag and its commit."""
    platform = platform or PLATFORM
    named = {}
    for line in text.splitlines():
        words = line.split()
        if not words:
            continue
        if len(words) != 3 or words[0] not in PLATFORMS or words[0] in named:
            sys.exit(
                "tests: bootstrap.txt is to say, a line for each of %s, the platform, a "
                "release's tag and its commit" % ", ".join(PLATFORMS)
            )
        named[words[0]] = tuple(words[1:])
    if platform not in named:
        sys.exit("tests: bootstrap.txt names no release for %s. Nothing is run" % platform)
    return named[platform]


def drover():
    """(tag, folder) of the release that runs the tests on this platform, as git has it."""
    with open(os.path.join(HERE, "bootstrap.txt")) as f:
        tag, commit = bootstrap(f.read())
    is_at = git("rev-parse", "--verify", "refs/tags/%s^{commit}" % tag)
    if is_at is None:
        sys.exit("tests: git has no release %s (bootstrap.txt)" % tag)
    if is_at != commit:
        sys.exit(
            "tests: %s is at %s, and bootstrap.txt says %s: the tag has moved, or the file is "
            "wrong. Nothing is run" % (tag, is_at, commit)
        )
    # `lanebase`, which both import, came after release 0.17.4: an earlier release has none.
    there = git("ls-tree", "--name-only", commit, "python/").split()
    parts = [p for p in ("python/drover", "python/warden", "python/lanebase") if p in there]
    got = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "archive", commit] + parts,
        cwd=ROOT,
        stdout=subprocess.PIPE,
    )
    if got.returncode:
        sys.exit("tests: git gives no files of %s" % tag)
    folder = os.path.join(PLACE, tag)
    ours = set()
    with tarfile.open(fileobj=io.BytesIO(got.stdout)) as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            path, data = (
                os.path.join(folder, *member.name.split("/")),
                tar.extractfile(member).read(),
            )
            ours.add(os.path.normcase(path))
            try:
                with open(path, "rb") as f:
                    if f.read() == data:
                        continue
            except OSError:
                pass
            os.makedirs(os.path.dirname(path), exist_ok=True)
            put(path, data)
    for path in strays(folder, ours):
        print("tests: %s is not of %s, and is removed" % (path, tag))
        os.remove(path)
    return tag, os.path.join(folder, "python")


def strays(folder, ours):
    """The files under `folder` that are not among `ours`. Not what Python keeps for itself, nor
    a file that another run is just writing (`.new`)."""
    found = []
    for here, inner, names in os.walk(folder):
        inner[:] = [d for d in inner if d != "__pycache__"]
        for name in names:
            path = os.path.join(here, name)
            if not name.endswith(".new") and os.path.normcase(path) not in ours:
                found.append(path)
    return found


def remember(record, kind, tag, words, tree, place, code, wall):
    """Add the run's line to bootstrap/history.jsonl. `record` is what the verdict said of it."""
    line = {
        "run": os.path.basename(place),
        "kind": kind,
        "passed": code == 0,
        "code": code,
        "wall": round(wall, 1),
        "under": tag,
    }
    if tree == ROOT:
        line["commit"] = git("rev-parse", "HEAD")
        line["changed"] = bool(git("status", "--porcelain"))
    else:
        line["tree"] = tree
    if words:
        line["words"] = words
    line.update(record)
    with open(os.path.join(PLACE, "history.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def prune(runs):
    for old in sorted(os.listdir(runs))[:-KEPT]:
        shutil.rmtree(os.path.join(runs, old), ignore_errors=True)


# The jobs that are one process or a few: the job file, under the tree, and what its processes'
# output says when their tests passed.
JOBS = {
    "--sim": (("sim", "sim.job.json"), "OK"),
    "--node": (("node", "node.job.json"), "\u2139 fail 0"),
    "--plain": (("python", "tests", "plain.job.json"), "OK"),
    "--skew": (("python", "tests", "skew.job.json"), "OK"),
}


def take(words, word, value=False):
    """Take `word`, and its value if it has one, out of `words`."""
    if word not in words:
        return None
    i = words.index(word)
    got = words[i + 1] if value and i + 1 < len(words) else True
    del words[i : i + (2 if value else 1)]
    return got


def main(words):
    words = list(words)
    tree = take(words, "--tree", value=True)
    tree = os.path.abspath(tree) if isinstance(tree, str) else ROOT
    recording, changed = take(words, "--record"), take(words, "--changed")
    if (recording or changed) and (tree != ROOT or any(k in words for k in JOBS)):
        sys.exit(
            "tests: --record and --changed are for this checkout's Python tests. Nothing is run"
        )
    if recording and changed:
        sys.exit("tests: --record or --changed, not both. Nothing is run")
    kinds = [k for k in JOBS if take(words, k)]
    if len(kinds) > 1:
        sys.exit("tests: one of %s at a time" % ", ".join(JOBS))
    if kinds == ["--skew"] and PLATFORM != "windows":
        sys.exit("tests: --skew runs only on Windows, where its older releases run. Nothing is run")
    if kinds == ["--node"] and shutil.which("node") is None:
        sys.exit("tests: --node needs node, and there is none on the PATH. Nothing is run")
    tag, python = drover()
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    runs = os.path.join(PLACE, "runs")
    place = os.path.join(runs, time.strftime("%Y%m%d-%H%M%S-") + str(os.getpid()))
    if kinds:
        return job(kinds[0], tag, python, env, words, tree, place)
    code, line = python_run(tag, python, env, words, tree, place, recording, changed)
    if tree != ROOT:
        return code
    if line["kind"] == "whole" and line["failed_tests"]:
        again(tag, python, env, runs, line)
        print("PASS" if code == 0 else "FAIL")  # the whole run's word, last
    log(line)
    return code


def python_run(tag, python, env, words, tree, place, recording=False, changed=False, only=None):
    """A run of the Python tests, or of those named in `only`: (its exit code, its line for
    runs.csv)."""
    tests = os.path.join(tree, "python", "tests")
    found = json.loads(
        subprocess.run(
            [PYTHON, os.path.join(tests, "lanes.py"), "names"],
            env=env,
            stdout=subprocess.PIPE,
            check=True,
        ).stdout
    )
    notes = os.path.join(place, "notes")
    os.makedirs(notes)
    prune(os.path.dirname(place))
    more, clean = {}, is_clean()
    # A whole run that passes on a tree with no change outside its commit keeps the map of that
    # commit, which `--changed` compares with (impact.py).
    part = only is not None or selects(words)
    recording = recording or (clean and not changed and not part and tree == ROOT)
    if recording:
        more["LANES_TEST_MAP"] = "1"
    chosen = pick(found) if changed else only
    if chosen is not None:
        # In a file: the names of a whole suite are too long for a command line on Windows.
        more["LANES_TEST_ONLY"] = os.path.join(place, "chosen.json")
        with open(more["LANES_TEST_ONLY"], "w", encoding="utf-8") as f:
            json.dump(chosen, f)
    print(
        "tests: %d tests%s, run by Drover of %s; all is kept in %s"
        % (
            len(found) if chosen is None else len(chosen),
            "" if tree == ROOT else " of " + tree,
            tag,
            place,
        ),
        flush=True,
    )
    t0 = time.time()
    code = subprocess.run(
        [
            PYTHON,
            "-m",
            "drover",
            "run",
            os.path.join(tests, "tests.job.json"),
            "--param",
            "python=" + PYTHON,
            "--logs",
            os.path.join(place, "logs"),
        ]
        + words,
        env=dict(env, PYTHONPATH=python, LANES_TEST_NOTES=notes, **more),
    ).returncode
    wall, record = time.time() - t0, {}
    unrun = not_run(os.path.join(place, "logs"), found if chosen is None else chosen)
    code = verdict(
        code,
        found,
        notes,
        words,
        wall,
        keep=tree == ROOT,
        record=record,
        chosen=chosen,
        unrun=unrun,
    )
    flags = (["--record"] if recording else []) + (["--changed"] if changed else [])
    flags += [w for name in only or () for w in ("--only", "tests/" + name)]
    remember(record, "tests", tag, words + flags, tree, place, code, wall)
    if recording and code == 0:
        keep_map(found, notes, words, clean)
    elif recording:
        print("tests: no map kept: the run did not pass")
    if recording:  # the run's word stays its last line, which the release check reads
        print("PASS" if code == 0 else "FAIL")
    failed = sorted(record.get("failed", {})) + record.get("lost", [])
    return code, {
        "when": time.strftime("%Y-%m-%d %H:%M:%S"),
        "platform": PLATFORM,
        "commit": (git("rev-parse", "HEAD") or "")[:12],
        "dirty": "no" if is_clean() else "yes",
        "kind": "changed" if changed else "part" if part else "whole",
        "words": " ".join(words),
        "tests": len(found) if chosen is None else len(chosen),
        "ran": record.get("ran", 0),
        "passed": record.get("ran", 0) - record.get("skipped", 0) - len(record.get("failed", {})),
        "failed": len(failed),
        "skipped": record.get("skipped", 0),
        "wall": round(wall),
        "verdict": "PASS" if code == 0 else "FAIL",
        "failed_tests": " ".join(failed),
        "chosen": chosen,
        "found": found,
        "unrun": sorted(unrun),
    }


def selects(words):
    """Whether Drover's options in `words` select a part of the tests."""
    return any(w.split("=")[0] in ("--only", "--exclude", "--set") for w in words)


def not_run(logs, names):
    """Which tests the job did not get to, as one that was stopped, and why: {test: why}. All of
    `names` where Drover left no result.json. A test it ran and that left no note is not one."""
    try:
        with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
            units = json.load(f)["units"]
    except (OSError, ValueError, KeyError):
        return dict.fromkeys(names, "Drover left no result.json")
    return {
        u["name"].split("/", 1)[-1]: u.get("why") or "Drover does not say why"
        for u in units
        if u["result"] is None and u.get("why") != "not selected"
    }


CSV = os.path.join(HERE, "runs.csv")
COLUMNS = (
    "when",
    "platform",
    "commit",
    "dirty",
    "kind",
    "words",
    "tests",
    "ran",
    "passed",
    "failed",
    "skipped",
    "wall",
    "verdict",
    "failed_tests",
    "again_failed",
    "changed_map",
    "changed_tests",
    "changed_chose",
    "changed_reproduced",
)


def is_clean():
    """Whether the tree has no change outside its commit, runs.csv aside, whose lines the
    session commits after the runs that wrote them."""
    said = git("status", "--porcelain")
    if said is None:
        return False
    mine = os.path.relpath(CSV, ROOT).replace(os.sep, "/")
    # Not by column: `git` strips what it returns, and so the first line's leading space.
    return all(line.split(None, 1)[-1] == mine for line in said.splitlines() if line.strip())


def log(line, path=CSV):
    """Add the run's line to runs.csv (the owner, 2026-12-27: each run's overall line kept in a
    file that is committed, so that none is lost)."""
    import csv

    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow({k: line.get(k, "") for k in COLUMNS})


def again(tag, python, env, runs, line, run=None):
    """After a whole run in which tests failed (not those a stopped run did not get to): each is
    run again alone; those that fail again, taken for no fluke of the load, are looked for by
    `--changed`, against the map of the last whole run that passed (the owner, 2026-12-27). What
    that shows goes into `line`."""
    run = run or python_run
    failed = line["failed_tests"].split()

    def place():
        return os.path.join(runs, time.strftime("%Y%m%d-%H%M%S-") + str(os.getpid()))

    print("tests: %d test(s) did not pass: each is run again alone" % len(failed), flush=True)
    _, second = run(tag, python, env, [], ROOT, place(), only=failed)
    still = sorted(set(failed) & set(second["failed_tests"].split()))
    line["again_failed"] = " ".join(still)
    missed = set(failed) & set(second["unrun"])
    if missed:
        print("tests: %d of them were not run again" % len(missed), flush=True)
    if not still:
        if missed:
            line["again_failed"] = "not-run"
        else:
            print("tests: each passed when run again", flush=True)
        return
    import impact

    the_map = impact.load(PLACE)
    line["changed_map"] = the_map["commit"][:12] if the_map else "none"
    tests = impact.select(the_map, line["found"])[0] if the_map else None
    if tests is None:
        # It would run the whole suite, which has just found them, twice: not run a third time.
        line["changed_tests"] = "whole"
        line["changed_chose"] = line["changed_reproduced"] = " ".join(still)
        print("tests: %d failed again; --changed would run the whole suite" % len(still))
        return
    print(
        "tests: %d failed again; the tests --changed chooses are run, to see whether they find it"
        % len(still),
        flush=True,
    )
    _, third = run(tag, python, env, [], ROOT, place(), changed=True)
    chosen = third["chosen"] or []
    line["changed_tests"] = len(chosen)
    chose = sorted(set(still) & set(chosen))
    found = sorted(set(chose) & set(third["failed_tests"].split()))
    line["changed_chose"] = " ".join(chose)
    line["changed_reproduced"] = " ".join(found)
    print(
        "tests: --changed chose %d of the %d that failed again, and %d failed there"
        % (len(chose), len(still), len(found)),
        flush=True,
    )


def pick(found):
    """The tests to run for what has changed since the map's commit (impact.py); None, and the
    whole suite, where the map cannot say."""
    import impact

    the_map = impact.load(PLACE)
    if the_map is None:
        print("tests: --changed: there is no map; a whole run with --record makes one")
        return None
    tests, whys = impact.select(the_map, found)
    for w in whys:
        print("tests: --changed since %s: %s" % (the_map["commit"][:12], w))
    if tests is None:
        print("tests: --changed: the whole suite")
        return None
    return tests


def keep_map(found, notes, words, clean):
    """After a whole run with `--record`, the map of that commit (impact.py), if the tree had no
    change in it, as the run began and as it ended, and every test left the functions it ran."""
    import impact

    if selects(words):
        print("tests: --record: no map kept, for a part of the tests")
        return
    if not clean or not is_clean():
        print("tests: --record: no map kept: the tree has changes that no commit holds")
        return
    got = []
    for name in os.listdir(notes):
        if name.endswith(".json"):
            with open(os.path.join(notes, name)) as f:
                got.append(json.load(f))
    missing = set(found) - {n["test"] for n in got if "ran" in n}
    if missing:
        print("tests: --record: no map kept: %d test(s) left no record" % len(missing))
        return
    the_map = impact.build(got, git("rev-parse", "HEAD"))
    put(os.path.join(PLACE, impact.MAP), json.dumps(the_map).encode())
    print(
        "tests: --record: the map of %s is kept: %d tests, %d functions"
        % (the_map["commit"][:12], len(the_map["tests"]), len(the_map["functions"]))
    )


def job(kind, tag, python, env, words, tree, place):
    """Run the job of `kind` (JOBS) and judge it."""
    parts, _ = JOBS[kind]
    path = os.path.join(tree, *parts)
    logs = os.path.join(place, "logs")
    os.makedirs(place)
    prune(os.path.dirname(place))
    print("tests: %s, run by Drover of %s; all is kept in %s" % (path, tag, place), flush=True)
    t0 = time.time()
    more = [] if kind == "--node" else ["--param", "python=" + PYTHON]
    code = subprocess.run(
        [PYTHON, "-m", "drover", "run", path, "--logs", logs] + more + words,
        env=dict(env, PYTHONPATH=python, LANES_REPO=ROOT),
    ).returncode
    wall, record = time.time() - t0, {}
    code = judged(kind, code, logs, wall, record)
    remember(record, kind.lstrip("-"), tag, words, tree, place, code, wall)
    return code


def judged(kind, code, logs, wall, record=None):
    """Whether the job of `kind` passed: by Drover's word, and by each process's own output.
    `record`, if given, is filled with what the history keeps."""
    _, passed = JOBS[kind]
    try:
        with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
            units = json.load(f)["units"]
    except (OSError, ValueError, KeyError):
        units = []
    wrong = []
    for u in units:
        try:
            with open(
                os.path.join(logs, u["name"] + ".log"), encoding="utf-8", errors="replace"
            ) as f:
                said = f.read()
        except OSError:
            said = None
        if said is None:
            wrong.append("%s left no log" % u["name"])
        elif u["result"] != "pass":
            wrong.append("%s: %s" % (u["name"], u["result"]))
        elif not any(line.strip().startswith(passed) for line in said.splitlines()):
            wrong.append("%s does not say `%s`" % (u["name"], passed))
        elif "ResourceWarning" in said:
            wrong.append("%s names a ResourceWarning" % u["name"])
    if not units:
        wrong.append("Drover left no result.json, or one with no unit")
    for w in wrong:
        print("tests: %s" % w)
    if record is not None:
        record.update(ran=len(units), **({"wrong": wrong} if wrong else {}))
    good = not code and not wrong
    if not code and not good:
        print("tests: DROVER SAID THAT ALL PASSED, and the processes' own output does not")
    print("tests: %d process(es) run in %.0f s" % (len(units), wall))
    print("PASS" if good else "FAIL")
    return 0 if good else code or 1


def verdict(code, found, notes, words, wall, keep=True, record=None, chosen=None, unrun=None):
    """Whether the Python tests passed: by Drover's word, and by each test's note. `record`, if
    given, is filled with what the history keeps; `chosen`, the tests that were to run, where they
    are a part; `unrun`, those the job did not get to (`not_run`)."""
    got = {}
    for name in os.listdir(notes):
        if name.endswith(".json"):
            with open(os.path.join(notes, name)) as f:
                note = json.load(f)
            got[note["test"]] = note
    part = chosen is not None or selects(words)
    bad = sorted(n for n, v in got.items() if v["result"] not in ("pass", "skip"))
    # Which tests Drover's own options select is not known here.
    missing = set() if selects(words) else set(found if chosen is None else chosen) - set(got)
    never = missing & set(unrun or ())
    lost = sorted(missing - never)
    strange = sorted(set(got) - set(found))
    for n in bad:
        print("tests: %s  %s: %s" % (got[n]["result"], n, got[n]["msg"]))
    for n in lost:
        print("tests: %s was not run, or left no note" % n)
    for why in sorted({unrun[n] for n in never}):
        count = sum(unrun[n] == why for n in never)
        print("tests: %d test(s) were not run: %s" % (count, why))
    for n in strange:
        print("tests: %s left a note, and unittest does not find it" % n)
    # For the order of the next run. A test that did not pass took as long as its fault. Another
    # tree's times are not this checkout's.
    path = os.path.join(PLACE, "times.json")
    try:
        with open(path) as f:
            took = json.load(f)
    except (OSError, ValueError):
        took = {}
    took.update({n: v["wall"] for n, v in got.items() if v["result"] == "pass"})
    if keep:
        there = set(found)
        kept = {n: v for n, v in took.items() if n in there}
        put(path, json.dumps(kept, indent=0, sort_keys=True).encode())
    good = not (code or bad or missing or strange) and bool(got)
    if not code and not good:
        print("tests: DROVER SAID THAT ALL PASSED, and the tests' own notes do not")
    skips = sum(v["result"] == "skip" for v in got.values())
    if record is not None:
        record.update(of=len(found), ran=len(got), skipped=skips)
        if bad:
            # The first line of what it said, cut: a whole message can be a whole file.
            record["failed"] = {
                n: (str(got[n]["msg"] or "").splitlines() or [""])[0][:200] for n in bad
            }
        if lost:
            record["lost"] = lost
        if never:
            record["unrun"] = len(never)
        if strange:
            record["strange"] = strange
    print(
        "tests: %d of %d tests have run, %d skipped, %d did not pass, in %.0f s%s"
        % (len(got), len(found), skips, len(bad), wall, ": A PART OF THEM" if part else "")
    )
    print("PASS" if good and not part else "PASS, for the part that was run" if good else "FAIL")
    return 0 if good else code or 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
