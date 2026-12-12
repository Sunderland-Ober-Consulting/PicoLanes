"""Run the Python tests as a job of Lanes, under the Drover of an earlier release.

    bin\\tests.cmd [--only PATTERN]... [--exclude PATTERN]... [--alone] [--width N]

What runs the tests is not what they test (owner, 2026-12-11): bootstrap.txt names a release, whose
python/ is taken out of git into bootstrap/<release>/ and held to git's copy before each run.
The tests are this checkout's (lanes.py).

Whether the run passed is not that Drover's to say alone. Each test leaves a note of its own,
and the run passes when Drover says so and every test that unittest finds has a note that it
passed. A run with a selection is said to be a part.

Everything a run says is kept in bootstrap/runs/<time>/; the last KEPT runs are. The plain way,
`python -m unittest discover tests`, needs no Drover. Two clean runs of this in a row are the check
before a release, and the plain way too when this job or its bootstrap release has changed.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PLACE = os.path.join(ROOT, "bootstrap")
KEPT = 30
# The interpreter itself. The install manager's `python` starts it in a job object that lets
# what it starts go, and so out of Drover's: neither containment nor priority would reach it.
PYTHON = getattr(sys, "_base_executable", None) or sys.executable


def drover():
    """The folder of the release that runs the tests, as git has it."""
    with open(os.path.join(HERE, "bootstrap.txt")) as f:
        tag = f.read().strip()
    # `lanebase`, which both import, came after release 0.17.4: an earlier release has none.
    there = subprocess.run(["git", "ls-tree", "--name-only", "refs/tags/" + tag, "python/"],
                           cwd=ROOT, stdout=subprocess.PIPE, text=True).stdout.split()
    parts = [p for p in ("python/drover", "python/warden", "python/lanebase") if p in there]
    got = subprocess.run(["git", "-c", "core.autocrlf=false", "archive", "refs/tags/" + tag]
                         + parts, cwd=ROOT, stdout=subprocess.PIPE)
    if got.returncode:
        sys.exit("tests: git has no release %s (bootstrap.txt)" % tag)
    folder = os.path.join(PLACE, tag)
    with tarfile.open(fileobj=io.BytesIO(got.stdout)) as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            path, data = os.path.join(folder, *member.name.split("/")), tar.extractfile(member).read()
            try:
                with open(path, "rb") as f:
                    if f.read() == data:
                        continue
            except OSError:
                pass
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".new", "wb") as f:
                f.write(data)
            os.replace(path + ".new", path)
    return tag, os.path.join(folder, "python")


def prune(runs):
    for old in sorted(os.listdir(runs))[:-KEPT]:
        shutil.rmtree(os.path.join(runs, old), ignore_errors=True)


def main(words):
    tag, python = drover()
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    found = json.loads(subprocess.run([PYTHON, os.path.join(HERE, "lanes.py"), "names"], env=env,
                                      stdout=subprocess.PIPE, check=True).stdout)
    runs = os.path.join(PLACE, "runs")
    place = os.path.join(runs, time.strftime("%Y%m%d-%H%M%S-") + str(os.getpid()))
    notes = os.path.join(place, "notes")
    os.makedirs(notes)
    prune(runs)
    print("tests: %d tests, run by Drover of %s; all is kept in %s" % (len(found), tag, place),
          flush=True)
    t0 = time.time()
    code = subprocess.run([PYTHON, "-m", "drover", "run", os.path.join(HERE, "tests.job.json"),
                           "--param", "python=" + PYTHON,
                           "--logs", os.path.join(place, "logs")] + words,
                          env=dict(env, PYTHONPATH=python, LANES_TEST_NOTES=notes)).returncode
    return verdict(code, found, notes, words, time.time() - t0)


def verdict(code, found, notes, words, wall):
    got = {}
    for name in os.listdir(notes):
        if name.endswith(".json"):
            with open(os.path.join(notes, name)) as f:
                note = json.load(f)
            got[note["test"]] = note
    part = any(w.split("=")[0] in ("--only", "--exclude", "--set") for w in words)
    bad = sorted(n for n, v in got.items() if v["result"] not in ("pass", "skip"))
    lost = [] if part else sorted(set(found) - set(got))
    strange = sorted(set(got) - set(found))
    for n in bad:
        print("tests: %s  %s: %s" % (got[n]["result"], n, got[n]["msg"]))
    for n in lost:
        print("tests: %s was not run, or left no note" % n)
    for n in strange:
        print("tests: %s left a note, and unittest does not find it" % n)
    # For the order of the next run. A test that did not pass took as long as its fault.
    path = os.path.join(PLACE, "times.json")
    try:
        with open(path) as f:
            took = json.load(f)
    except (OSError, ValueError):
        took = {}
    took.update({n: v["wall"] for n, v in got.items() if v["result"] == "pass"})
    with open(path + ".new", "w") as f:
        json.dump({n: v for n, v in took.items() if n in set(found)}, f, indent=0, sort_keys=True)
    os.replace(path + ".new", path)
    good = not (code or bad or lost or strange) and bool(got)
    if not code and not good:
        print("tests: DROVER SAID THAT ALL PASSED, and the tests' own notes do not")
    skips = sum(v["result"] == "skip" for v in got.values())
    print("tests: %d of %d tests have run, %d skipped, %d did not pass, in %.0f s%s"
          % (len(got), len(found), skips, len(bad), wall, ": A PART OF THEM" if part else ""))
    print("PASS" if good and not part else "PASS, for the part that was run" if good else "FAIL")
    return 0 if good else code or 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
