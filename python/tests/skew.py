"""This tree against every release from a floor, both ways (the review of 0.17.2, TE8; the
owner, 2026-12-14, "Every tag from a floor"). Pins move by project, so an older Drover under a
newer Warden, and the reverse, are the machine's daily state.

For each tag `spec-X.Y.Z` from the one that skew.txt names: `OldWardens` runs that release's
Warden under this tree's Drover, `OldDrovers` this tree's Warden under that release's Drover.
Each pair has a Warden of its own on a pipe of its own, run in the foreground and stopped by
`--stop`; it runs one small job (a plain unit that holds a resource, three units over Droverish,
a plain unit after them), as it is and with `--width 1`, which means one thing from 0.22 on and
another before (topics/width-cap.md), and which must pass under Warden and not alone; the Drover's
`status --json` must name that Warden's release; and the Warden must say no FAULT and no
CRASHED. A release's `drover`, `warden` and `lanebase` are taken from git into
bootstrap/skew/<tag>/, as the bootstrap's are.

Run by `bin\\tests.cmd --skew` (skew.job.json), and by the release check.
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TREE = os.path.dirname(HERE)  # this tree's python/
# The repository whose tags are the releases: bin\\tests.cmd's, which may run a copy of a tree
# that is none (`--tree`).
ROOT = os.environ.get("LANES_REPO") or os.path.dirname(TREE)
PLACE = os.path.join(ROOT, "bootstrap", "skew")
PYTHON = getattr(sys, "_base_executable", None) or sys.executable
UNITS = os.path.join(HERE, "fixtures", "skewunits.py")

sys.path.insert(0, TREE)
from lanebase import VERSION  # noqa: E402


def git(*args):
    return subprocess.run(
        ["git"] + list(args), cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True
    ).stdout


def number(tag):
    return tuple(int(x) for x in tag[len("spec-") :].split("."))


def releases():
    """Every tag from the floor in skew.txt, oldest first."""
    with open(os.path.join(HERE, "skew.txt")) as f:
        floor = number(f.read().strip())
    tags = [t for t in git("tag", "-l", "spec-*").split() if re.fullmatch(r"spec-\d+\.\d+\.\d+", t)]
    return sorted((t for t in tags if number(t) >= floor), key=number)


def export(tag):
    """The folder of that release's python/, with what both programs import, as git has it.
    It is named by the tag's commit, so a moved tag is taken anew, and made whole under another
    name first, so two processes that want it at once each find it whole or make their own."""
    commit = git("rev-parse", "refs/tags/%s^{commit}" % tag).strip()
    folder = os.path.join(PLACE, "%s-%s" % (tag, commit[:12]))
    if os.path.isdir(folder):
        return os.path.join(folder, "python")
    there = git("ls-tree", "--name-only", commit, "python/").split()
    parts = [p for p in ("python/drover", "python/warden", "python/lanebase") if p in there]
    data = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "archive", commit] + parts,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    making = "%s.%d" % (folder, os.getpid())
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for member in tar.getmembers():
            if member.isfile():
                path = os.path.join(making, *member.name.split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as f:
                    f.write(tar.extractfile(member).read())
    try:
        os.rename(making, folder)
    except OSError:  # the other process made it first
        shutil.rmtree(making, ignore_errors=True)
    return os.path.join(folder, "python")


def faults(path):
    """The lines of a log that say FAULT or CRASHED."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        return [line for line in f if "FAULT" in line or "CRASHED" in line]


def env_for(python, pipe):
    env = dict(os.environ, PYTHONPATH=python, WARDEN_PIPE=pipe)
    env.pop("DROVER_STANDALONE", None)
    return env


class Pair(unittest.TestCase):
    def pair(self, warden, warden_release, drover):
        """Run the job with the Warden of `warden` (a python/ folder) under the Drover of
        `drover`, and look at what each said."""
        work = tempfile.mkdtemp(prefix="skew-")
        self.addCleanup(shutil.rmtree, work, True)
        pipe = r"\\.\pipe\warden.skew-%d-%s" % (os.getpid(), os.urandom(3).hex())
        log = os.path.join(work, "warden.txt")
        with open(log, "w") as out:
            server = subprocess.Popen(
                [
                    PYTHON,
                    "-m",
                    "warden",
                    "--pipe",
                    pipe,
                    "--budget",
                    "2",
                    "--temp",
                    os.path.join(work, "wt"),
                ],
                env=env_for(warden, pipe),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        try:
            self.run_pair(work, pipe, warden_release, drover)
        finally:
            subprocess.run(
                [PYTHON, "-m", "warden", "--pipe", pipe, "--stop"],
                env=env_for(warden, pipe),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
            )
            try:
                server.wait(30)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(10)
                self.fail("the Warden did not stop within 30 s of --stop")
        said = faults(log) + faults(os.path.join(work, "wt") + ".log")
        self.assertEqual(said, [], "the Warden said a FAULT or a CRASHED")

    def run_pair(self, work, pipe, warden_release, drover):
        env = env_for(drover, pipe)
        deadline, state = time.time() + 30, None
        while time.time() < deadline:
            got = subprocess.run(
                [PYTHON, "-m", "drover", "status", "--json"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                text=True,
                timeout=30,
            )
            if got.returncode == 0:
                state = json.loads("".join(got.stdout.splitlines()))
                break
            time.sleep(0.2)
        self.assertIsNotNone(state, "no Warden answered on %s within 30 s" % pipe)
        self.assertEqual(state["warden"]["release"], warden_release, state["warden"])
        job = {
            "project": "skew",
            "job": "pair",
            "version": "0.2",
            "resources": [{"name": "dev", "scope": "machine"}],
            "processes": [
                {
                    "name": "first",
                    "plain": True,
                    "defaults": {"needs": ["dev"]},
                    "run": [PYTHON, "-c", "import time; time.sleep(0.2)"],
                },
                {"name": "units", "run": [PYTHON, UNITS]},
                {"name": "last", "plain": True, "after": ["units"], "run": [PYTHON, "-c", "pass"]},
            ],
        }
        path = os.path.join(work, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        self.run_job(env, path, os.path.join(work, "logs"))
        self.run_job(env, path, os.path.join(work, "logs-width"), "--width", "1")

    def run_job(self, env, path, logs, *more):
        got = subprocess.run(
            [PYTHON, "-m", "drover", "run", path, "--logs", logs] + list(more),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=180,
        )
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertIn("Warden found", got.stdout)
        with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
            rec = json.load(f)
        self.assertEqual(
            sorted((u["name"], u["result"]) for u in rec["units"]),
            [
                ("first", "pass"),
                ("last", "pass"),
                ("units/a", "pass"),
                ("units/b", "pass"),
                ("units/c", "pass"),
            ],
            got.stdout,
        )


class OldWardens(Pair):
    """That release's Warden under this tree's Drover."""


class OldDrovers(Pair):
    """This tree's Warden under that release's Drover."""


def _add(tag):
    name = "test_" + tag.replace("-", "_").replace(".", "_")

    def old_warden(self):
        self.pair(export(tag), tag[len("spec-") :], TREE)

    def old_drover(self):
        self.pair(TREE, VERSION, export(tag))

    setattr(OldWardens, name, old_warden)
    setattr(OldDrovers, name, old_drover)


for _tag in releases():
    _add(_tag)
