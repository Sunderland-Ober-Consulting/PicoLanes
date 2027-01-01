"""Tests of the releases of Warden that are installed (topics/installed-warden.md).

Every test has a folder of releases of its own and, where a release is taken out of git, a small
repository of its own. None looks into %LOCALAPPDATA%\\Lanes, and each Warden here has a pipe of
its own.
"""

import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest import mock

# Warden runs only on Windows (the owner, 2026-12-26): off it this module is one skip, before it
# imports what has no other platform.
if sys.platform != "win32":
    raise unittest.SkipTest("Warden runs only on Windows")

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.dirname(HERE)
sys.path.insert(0, PYTHON)

from drover import link  # noqa: E402
from drover.run import run  # noqa: E402
from lanebase import installed, pipe_name, user  # noqa: E402
from lanebase.files import remove_tree  # noqa: E402
from warden import install  # noqa: E402
from warden.server import ask_state  # noqa: E402

N = [0]
# This process, in the names of pipes: its number alone comes again, and a Warden that a failed test
# left running kept the name from a later one (the release check of 0.24.1).
ME = "%d-%s" % (os.getpid(), uuid.uuid4().hex[:8])


def packages(folder, release):
    """This checkout's packages in `folder`, saying that they are `release`."""
    for name in installed.PARTS:
        shutil.copytree(
            os.path.join(PYTHON, name),
            os.path.join(folder, name),
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    path = os.path.join(folder, "lanebase", "__init__.py")
    with io.open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    text = re.sub(r'(?m)^VERSION = "[^"]+"', 'VERSION = "%s"' % release, text)
    with io.open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp(prefix="installed-test-"))
        self.addCleanup(remove_tree, self.dir)
        self.where = os.path.join(self.dir, "releases")

    def have(self, *releases):
        """Put these where the installed ones are, by hand."""
        for r in releases:
            packages(os.path.join(self.where, r), r)

    def put(self, release):
        folder = os.path.join(self.dir, "out-" + release)
        packages(folder, release)
        return install.put(release, folder, self.where)

    def names(self):
        return [r for r, _ in installed.listed(self.where)]

    def stands_in(self, release):
        """A process whose current folder is that release's, as a Warden's is."""
        proc = subprocess.Popen(
            [sys.executable, "-c", "print('in', flush=True); input()"],
            cwd=os.path.join(self.where, release),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )

        def leave():
            proc.stdin.close()
            proc.wait(10)
            proc.stdout.close()

        self.addCleanup(leave)
        proc.stdout.readline()
        return leave


class Listed(Case):
    def test_by_number_and_only_what_is_whole(self):
        self.have("0.30.10", "0.30.9", "0.4.0")
        packages(os.path.join(self.where, ".part-0.31.0-7"), "0.31.0")  # half an install
        os.makedirs(os.path.join(self.where, "0.32.0", "warden"))  # no lanebase
        os.makedirs(os.path.join(self.where, "notes"))
        self.assertEqual(self.names(), ["0.4.0", "0.30.9", "0.30.10"])

    def test_none_where_there_is_no_folder(self):
        self.assertEqual(self.names(), [])

    def test_a_pipe_of_its_own_takes_none_unless_a_folder_is_named(self):
        self.have("0.30.1", "0.30.2")
        own = r"\\.\pipe\warden.trial"
        with mock.patch.dict(os.environ):
            os.environ.pop("WARDEN_INSTALLED", None)
            self.assertIsNone(installed.newest(own))
            os.environ["WARDEN_INSTALLED"] = self.where
            self.assertEqual(installed.newest(own), ("0.30.2", os.path.join(self.where, "0.30.2")))

    def test_the_usual_pipe_takes_the_newest(self):
        local = os.path.join(self.dir, "local")
        self.where = os.path.join(local, "Lanes", "warden")
        pipe = r"\\.\pipe\warden.%s" % user()
        with mock.patch.dict(os.environ, LOCALAPPDATA=local):
            os.environ.pop("WARDEN_INSTALLED", None)
            self.assertIsNone(installed.newest(pipe))
            self.have("0.30.1", "0.30.2")
            self.assertEqual(installed.newest(pipe)[0], "0.30.2")

    def test_the_usual_pipe_is_the_account_s_whatever_the_shell_says(self):
        # The review of 0.17.2, PL-10: a shell with a LOGNAME of its own started a second Warden.
        account = subprocess.run(["whoami"], capture_output=True, text=True, check=True).stdout
        account = account.strip().rsplit(chr(92), 1)[-1]
        for name in ("LOGNAME", "USER", "LNAME", "USERNAME"):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: "somebody-else"}):
                os.environ.pop("WARDEN_PIPE", None)
                os.environ.pop("LANES_TEST_USER", None)
                self.assertEqual(pipe_name().lower(), (r"\\.\pipe\warden." + account).lower())
                self.assertTrue(installed.usual(pipe_name()))


class Put(Case):
    def test_the_last_three_are_kept(self):
        for r in ("0.30.1", "0.30.2", "0.30.3"):
            self.put(r)
        said = self.put("0.30.10")
        self.assertEqual(self.names(), ["0.30.2", "0.30.3", "0.30.10"])
        self.assertTrue(any("0.30.1 is removed" in s for s in said), said)
        self.assertEqual(sorted(os.listdir(self.where)), ["0.30.10", "0.30.2", "0.30.3"])

    def test_one_in_use_stays_whole_until_a_later_install(self):
        for r in ("0.30.1", "0.30.2", "0.30.3"):
            self.put(r)
        leave = self.stands_in("0.30.1")
        said = self.put("0.30.4")
        self.assertTrue(any("0.30.1 is in use and stays" in s for s in said), said)
        self.assertEqual(self.names(), ["0.30.1", "0.30.2", "0.30.3", "0.30.4"])
        self.assertTrue(os.path.isfile(os.path.join(self.where, "0.30.1", "warden", "server.py")))
        leave()
        self.put("0.30.5")
        self.assertEqual(self.names(), ["0.30.3", "0.30.4", "0.30.5"])

    def test_the_one_that_warden_runs_from_stays_and_is_not_tried(self):
        for r in ("0.30.1", "0.30.2", "0.30.3"):
            self.put(r)
        folder = os.path.join(self.dir, "out-0.30.4")
        packages(folder, "0.30.4")
        # No process is in the folder here: it stays by Warden's word alone.
        said = install.put("0.30.4", folder, self.where, ("0.30.1", 7))
        self.assertTrue(any("0.30.1 stays" in s and "process 7" in s for s in said), said)
        self.assertEqual(self.names(), ["0.30.1", "0.30.2", "0.30.3", "0.30.4"])

    def test_one_that_is_there_is_left_as_it_is(self):
        self.put("0.30.1")
        mark = os.path.join(self.where, "0.30.1", "mark")
        open(mark, "w").close()
        said = self.put_again("0.30.1")
        self.assertIn("installed already", said[0])
        self.assertTrue(os.path.exists(mark))

    def put_again(self, release):
        return install.put(release, os.path.join(self.dir, "out-" + release), self.where)

    def test_one_older_than_the_three_that_are_there_is_refused(self):
        for r in ("0.30.2", "0.30.3", "0.30.4"):
            self.put(r)
        with self.assertRaisesRegex(install.Refused, "3 newer releases"):
            self.put("0.30.1")
        self.assertEqual(self.names(), ["0.30.2", "0.30.3", "0.30.4"])

    def test_a_write_that_fails_leaves_nothing_that_counts(self):
        self.put("0.30.1")
        with mock.patch("warden.install.os.rename", side_effect=OSError("no room")):
            with self.assertRaisesRegex(install.Refused, "no room"):
                self.put("0.30.2")
        self.assertEqual(os.listdir(self.where), ["0.30.1"])

    def test_what_was_cut_short_is_swept_up(self):
        self.have("0.30.1")
        for name in (".gone-0.29.0-1", ".part-0.29.1-1", ".part-0.29.2-1"):
            os.makedirs(os.path.join(self.where, name, "warden"))
        long_ago = time.time() - 2 * install.STALE
        os.utime(os.path.join(self.where, ".part-0.29.1-1"), (long_ago, long_ago))
        self.put("0.30.2")
        # The last may be another install's, at work now.
        self.assertEqual(sorted(os.listdir(self.where)), [".part-0.29.2-1", "0.30.1", "0.30.2"])


class TakeAway(Case):
    def test_one_goes_and_the_one_before_is_the_newest(self):
        self.have("0.30.1", "0.30.2")
        self.assertEqual(install.take_away("0.30.2", self.where), ["release 0.30.2 is removed"])
        self.assertEqual(os.listdir(self.where), ["0.30.1"])

    def test_one_in_use_is_refused_and_left_whole(self):
        self.have("0.30.1")
        self.stands_in("0.30.1")
        with self.assertRaisesRegex(install.Refused, "in use, though not by the Warden"):
            install.take_away("0.30.1", self.where)
        self.assertEqual(self.names(), ["0.30.1"])

    def test_the_one_that_warden_runs_from_is_refused_by_its_word(self):
        self.have("0.30.1", "0.30.2")
        with self.assertRaisesRegex(install.Refused, "Warden, process 7, runs from it"):
            install.take_away("0.30.2", self.where, ("0.30.2", 7))
        self.assertEqual(self.names(), ["0.30.1", "0.30.2"])
        self.assertEqual(
            install.take_away("0.30.1", self.where, ("0.30.2", 7)), ["release 0.30.1 is removed"]
        )

    def test_a_warden_is_known_by_its_folder_and_not_its_release(self):
        self.have("0.30.1")
        here = os.path.join(self.where, "0.30.1")
        self.assertEqual(
            install.running({"pid": 7, "release": "0.30.1", "folder": here.upper()}, self.where),
            ("0.30.1", 7),
        )
        for state in (
            {"pid": 7, "release": "0.30.1", "folder": PYTHON},  # a checkout's, of that release
            {"pid": 7, "release": "0.30.1"},  # one that does not say
            None,  # none listens
            False,  # something does, and does not answer
        ):
            self.assertIsNone(install.running(state, self.where), state)

    def test_one_that_is_not_there_is_refused(self):
        with self.assertRaisesRegex(install.Refused, "not installed"):
            install.take_away("0.30.1", self.where)


class Git(Case):
    """Taking a release out of its tag."""

    def git(self, *words):
        subprocess.run(
            ["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
            + ["-c", "core.autocrlf=false", "-c", "commit.gpgsign=false"]
            + list(words),
            check=True,
            capture_output=True,
        )

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.dir, "repo")
        os.makedirs(self.repo)
        self.git("init", "-q")

    def commit(self, release, tag):
        remove_tree(os.path.join(self.repo, "python"))
        packages(os.path.join(self.repo, "python"), release)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", tag)
        self.git("tag", tag)

    def test_the_tag_is_taken_and_not_the_files(self):
        self.commit("0.30.1", "spec-0.30.1")
        path = os.path.join(self.repo, "python", "warden", "server.py")
        with open(path, "w") as f:
            f.write("work in hand")
        out = os.path.join(self.dir, "out")
        install.take_out("0.30.1", out, self.repo)
        with open(os.path.join(out, "warden", "server.py"), encoding="utf-8") as f:
            self.assertNotEqual(f.read(), "work in hand")
        self.assertEqual(sorted(os.listdir(out)), ["lanebase", "warden"])

    def test_the_broker_goes_with_a_release_that_has_it(self):
        self.commit("0.30.1", "spec-0.30.1")
        remove_tree(os.path.join(self.repo, "python"))
        packages(os.path.join(self.repo, "python"), "0.30.2")
        os.makedirs(os.path.join(self.repo, "python", "broker"))
        with open(os.path.join(self.repo, "python", "broker", "__init__.py"), "w") as f:
            f.write("# the broker")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "broker")
        self.git("tag", "spec-0.30.2")
        for release in ("0.30.1", "0.30.2"):
            out = os.path.join(self.dir, "out-" + release)
            install.take_out(release, out, self.repo)
            install.put(release, out, self.where)
        self.assertEqual(self.names(), ["0.30.1", "0.30.2"])
        self.have("0.30.3")  # newer, and without
        with mock.patch.dict(os.environ, WARDEN_INSTALLED=self.where):
            got = installed.newest_broker(False)
            self.assertEqual(got, ("0.30.2", os.path.join(self.where, "0.30.2")))
            self.assertEqual(installed.newest(pipe_name())[0], "0.30.3")
        with mock.patch.dict(os.environ):
            os.environ.pop("WARDEN_INSTALLED", None)
            self.assertIsNone(installed.newest_broker(False))

    def test_a_tag_that_is_another_release_is_refused(self):
        self.commit("0.30.1", "spec-0.30.2")
        with self.assertRaisesRegex(install.Refused, "says it is release 0.30.1"):
            install.take_out("0.30.2", os.path.join(self.dir, "out"), self.repo)

    def test_no_tag_is_refused(self):
        self.commit("0.30.1", "spec-0.30.1")
        with self.assertRaisesRegex(install.Refused, "no tag spec-0.30.2"):
            install.take_out("0.30.2", os.path.join(self.dir, "out"), self.repo)

    def test_a_release_from_before_this_is_refused(self):
        packages(os.path.join(self.repo, "python"), "0.20.3")
        os.remove(os.path.join(self.repo, "python", "lanebase", "installed.py"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "old")
        self.git("tag", "spec-0.20.3")
        with self.assertRaisesRegex(install.Refused, "from before"):
            install.take_out("0.20.3", os.path.join(self.dir, "out"), self.repo)

    def test_the_commands_whole_through_a_process_outside(self):
        self.commit("0.30.1", "spec-0.30.1")
        said = []

        def do(what, release):
            return install.command(what, release, self.where, self.repo, said.append)

        self.assertEqual(do("put", "0.30.1"), 0, said)
        self.assertEqual(self.names(), ["0.30.1"])
        self.assertEqual(do("put", "0.30.2"), 1)
        self.assertIn("nothing was changed", said[-1])
        self.assertEqual(do("put", "latest"), 2)
        runs = {"pid": 7, "release": "0.30.1", "folder": os.path.join(self.where, "0.30.1")}
        self.assertEqual(
            install.command("away", "0.30.1", self.where, self.repo, said.append, runs), 1
        )
        self.assertIn("Warden, process 7, runs from it", said[-1])
        self.assertEqual(self.names(), ["0.30.1"])
        self.assertEqual(do("away", "0.30.1"), 0, said)
        self.assertEqual(self.names(), [])
        self.assertEqual(do("away", "0.30.1"), 1)
        self.assertIn("not installed", said[-1])


class Show(Case):
    def test_says_which_one_runs(self):
        self.have("0.30.1", "0.30.2")
        said = []
        runs = {"pid": 7, "release": "0.30.1", "folder": os.path.join(self.where, "0.30.1")}
        install.show(runs, self.where, said.append)
        self.assertEqual([s.strip() for s in said[1:]], ["0.30.1  runs now, process 7", "0.30.2"])

    def test_says_when_the_one_that_runs_is_none_of_them(self):
        self.have("0.30.1")
        said = []
        install.show({"pid": 7, "release": "0.20.3"}, self.where, said.append)
        self.assertIn("is none of these", said[-1])


class Starts(Case):
    """Which Warden a start takes. The pipe is the test's own, and WARDEN_INSTALLED names the
    test's folder of releases, as %LOCALAPPDATA% has the machine's."""

    def setUp(self):
        super().setUp()
        N[0] += 1
        tail = "installed-test-%s-%d" % (ME, N[0])
        self.pipe = "\\\\.\\pipe\\" + tail
        self.root = os.path.join(tempfile.gettempdir(), "lanes", tail)
        env = mock.patch.dict(os.environ, WARDEN_INSTALLED=self.where)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("DROVER_STANDALONE", None)
        self.addCleanup(self.end)

    def warden(self, *words, folder=PYTHON):
        return subprocess.run(
            [sys.executable, "-m", "warden", "--pipe", self.pipe] + list(words),
            env=dict(os.environ, PYTHONPATH=folder),
            cwd=self.dir,
            capture_output=True,
            text=True,
            timeout=90,
        )

    def end(self):
        if ask_state(self.pipe):
            self.warden("--abort")
            t_end = time.time() + 10
            while ask_state(self.pipe) is not None and time.time() < t_end:
                time.sleep(0.1)
            time.sleep(0.3)  # its folders are let go a moment after its pipe
        for path in (self.root, self.root + ".services"):
            remove_tree(path)
        if os.path.exists(self.root + ".log"):
            os.remove(self.root + ".log")

    def job(self, **more):
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "j",
                    "version": "0.1",
                    "processes": [
                        {"name": "a", "plain": True, "run": [sys.executable, "-c", "pass"]}
                    ],
                },
                f,
            )
        said = []
        logs = os.path.join(self.dir, "logs")
        code = run(path, logs=logs, say=said.append, warden=self.pipe, **more)
        with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
            return code, json.load(f), said

    def runs_from(self, folder):
        state = ask_state(self.pipe)
        self.assertTrue(state)
        self.assertEqual(os.path.normcase(state["folder"]), os.path.normcase(folder))
        return state

    def test_background_takes_the_newest(self):
        self.have("0.30.1", "0.30.2")
        got = self.warden("--background")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        state = self.runs_from(os.path.join(self.where, "0.30.2"))
        self.assertEqual(state["release"], "0.30.2")
        self.assertIn("it runs from %s" % state["folder"], got.stdout)
        with open(state["log"], encoding="utf-8") as f:
            self.assertIn("running from %s" % state["folder"], f.read())
        # The one that runs is not taken away: by its own word, and by Windows' without it.
        got = self.warden("--uninstall", "0.30.2")
        self.assertEqual(got.returncode, 1, got.stdout + got.stderr)
        self.assertIn("Warden, process %d, runs from it" % state["pid"], got.stdout)
        with self.assertRaisesRegex(install.Refused, "in use, though not by the Warden"):
            install.take_away("0.30.2", self.where)
        self.assertEqual(self.names(), ["0.30.1", "0.30.2"])

    def test_with_none_installed_it_is_the_checkouts(self):
        got = self.warden("--background")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        self.runs_from(PYTHON)

    def test_a_worktree_goes_while_the_warden_it_started_runs(self):
        self.have("0.30.1")
        tree = os.path.join(self.dir, "worktree")
        packages(tree, "0.30.1")
        got = self.warden("--background", folder=tree)
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        self.runs_from(os.path.join(self.where, "0.30.1"))
        os.rename(tree, tree + "-gone")  # Windows refuses it while a process is in there

    def test_in_a_terminal_too(self):
        self.have("0.30.1")
        log = os.path.join(self.dir, "said.txt")
        with open(log, "w") as f:
            proc = subprocess.Popen(
                [sys.executable, "-m", "warden", "--pipe", self.pipe, "--budget", "3"],
                env=dict(os.environ, PYTHONPATH=PYTHON),
                cwd=self.dir,
                stdout=f,
                stderr=f,
            )
        try:
            t_end = time.time() + 20
            while not ask_state(self.pipe) and time.time() < t_end:
                time.sleep(0.1)
            state = self.runs_from(os.path.join(self.where, "0.30.1"))
            self.assertEqual(state["budget"], 3)
            self.assertEqual(self.warden("--stop").returncode, 0)
            self.assertEqual(proc.wait(20), 0)  # it waits for the one it started
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    def test_a_run_newer_than_any_installed_goes_under_the_installed_one(self):
        self.have("0.1.0")
        code, rec, said = self.job()
        self.assertEqual(code, 0, said)
        self.runs_from(os.path.join(self.where, "0.1.0"))
        self.assertTrue(any("is release 0.1.0, older than this Drover" in s for s in said), said)
        self.assertTrue(any("0.1.0" in w for w in rec["warnings"]), rec["warnings"])
        # Nor does a second run replace it: nothing newer is installed.
        pid = ask_state(self.pipe)["pid"]
        code, rec, said = self.job(replace=True)
        self.assertEqual((code, ask_state(self.pipe)["pid"]), (0, pid), said)

    def test_an_idle_one_older_than_the_newest_installed_is_replaced(self):
        """By a run of any release: here the run is of an older one than both."""
        self.have("99.0.1")
        self.assertEqual(self.warden("--background").returncode, 0)
        self.have("99.0.2")
        code, rec, said = self.job(replace=True)
        self.assertEqual(code, 0, said)
        self.assertTrue(
            any("older than the newest installed (release 99.0.2)" in s for s in said), said
        )
        state = self.runs_from(os.path.join(self.where, "99.0.2"))
        self.assertEqual((state["release"], rec["warnings"]), ("99.0.2", []))

    def test_which_warden_may_be_replaced(self):
        idle = {"release": "0.30.1", "pid": 1, "draining": False, "jobs": [], "services": []}
        self.assertTrue(link.replaceable(idle, "0.30.2"))
        for change, than in (
            ({}, "0.30.1"),
            ({}, "0.30.0"),
            ({"jobs": [{"id": "J-1"}]}, "0.30.2"),
            ({"services": [{"name": "s"}]}, "0.30.2"),
            ({"draining": True}, "0.30.2"),
        ):
            self.assertFalse(link.replaceable(dict(idle, **change), than), (change, than))


class Replaced(Case):
    """`--replace` on a user's usual pipe (topics/replace-under-jobs.md). The user is one that the
    test makes up, by LANES_TEST_USER (`lanebase.user`), with a %LOCALAPPDATA% of its own: so
    the machine's Warden, its settings and its releases are not touched. The Warden that takes over
    is started through WMI and has the real user's environment: it goes by what it is given."""

    def setUp(self):
        super().setUp()
        N[0] += 1
        user = "replaced-test-%s-%d" % (ME, N[0])
        self.pipe = r"\\.\pipe\warden.%s" % user
        local = os.path.join(self.dir, "local")
        self.lanes = os.path.join(local, "Lanes")
        self.where = os.path.join(self.lanes, "warden")
        os.makedirs(self.where)
        # No brake: a test's Warden is not held back by the machine's load.
        self.settings = {
            "budget": 3,
            "grace": 20,
            "temp": os.path.join(self.dir, "root"),
            "brake": None,
        }
        with open(os.path.join(self.lanes, "warden.json"), "w", encoding="utf-8") as f:
            json.dump(self.settings, f)
        self.env = dict(os.environ, LANES_TEST_USER=user, LOCALAPPDATA=local)
        self.env["PYTHONPATH"] = PYTHON
        for name in ("WARDEN_PIPE", "WARDEN_INSTALLED", "DROVER_STANDALONE", "CLAUDECODE"):
            self.env.pop(name, None)
        # Every command names the pipe, and none is run unless that is this user's usual one.
        with mock.patch.dict(os.environ, self.env):
            os.environ.pop("WARDEN_PIPE", None)
            self.assertEqual(pipe_name(), self.pipe)
            self.assertTrue(installed.usual(self.pipe))

    def warden(self, *words):
        got = subprocess.run(
            [sys.executable, "-m", "warden", "--pipe", self.pipe, *words],
            env=self.env,
            cwd=self.dir,
            capture_output=True,
            text=True,
            timeout=90,
        )
        return got.returncode, got.stdout + got.stderr

    def start(self):
        """The user's Warden, in a window as it were: `--background` would lose the user."""
        said = open(os.path.join(self.dir, "said.txt"), "w")
        self.addCleanup(said.close)
        proc = subprocess.Popen(
            [sys.executable, "-m", "warden", "--pipe", self.pipe],
            env=self.env,
            cwd=self.dir,
            stdin=subprocess.DEVNULL,
            stdout=said,
            stderr=said,
        )

        def end():
            if ask_state(self.pipe):
                self.warden("--abort")
            try:
                proc.wait(20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

        self.addCleanup(end)
        t_end = time.time() + 30
        while not ask_state(self.pipe) and time.time() < t_end:
            time.sleep(0.1)
        state = ask_state(self.pipe)
        self.assertTrue(state)
        return state

    def stays(self, was, why):
        code, text = self.warden("--replace")
        self.assertEqual(code, 1, text)
        self.assertIn("nothing has changed: " + why, text)
        self.assertEqual(ask_state(self.pipe)["pid"], was["pid"])

    def test_with_none_installed_the_checkouts_does_not_take_over(self):
        was = self.start()
        self.assertEqual(was["folder"], PYTHON)
        self.stays(was, "no release is installed")

    def test_a_release_that_cannot_take_over_is_not_started(self):
        was = self.start()
        self.have("0.30.1")
        os.remove(os.path.join(self.where, "0.30.1", "warden", "swap.py"))
        self.stays(was, "release 0.30.1, the newest installed, is from before")

    def test_the_newest_installed_takes_over_under_a_job(self):
        self.have("0.30.1")
        was = self.start()
        self.assertEqual((was["release"], was["budget"]), ("0.30.1", 3))
        self.assertTrue(was["settings"].startswith(self.lanes), was["settings"])
        go, began = os.path.join(self.dir, "go"), os.path.join(self.dir, "began")
        unit = (
            "import os, sys, time\n"
            "open(sys.argv[1], 'w').close()\n"
            "end = time.time() + 60\n"
            "while not os.path.exists(sys.argv[2]) and time.time() < end: time.sleep(0.05)"
        )
        path = os.path.join(self.dir, "job.json")
        plain = {"plain": True, "run": [sys.executable, "-c", "pass"]}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "j",
                    "version": "0.2",
                    "processes": [
                        dict(plain, name="u", run=[sys.executable, "-c", unit, began, go]),
                        dict(plain, name="v", after=["u"]),
                    ],
                },
                f,
            )
        said = os.path.join(self.dir, "job.txt")
        with open(said, "w") as f:
            job = subprocess.Popen(
                [sys.executable, "-m", "drover", "run", path],
                env=self.env,
                cwd=self.dir,
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=f,
            )
        try:
            t_end = time.time() + 40
            while not os.path.exists(began) and time.time() < t_end:
                time.sleep(0.05)
            self.have("0.30.2")
            # What the file says now counts from the swap on, but for where the folders are.
            with open(os.path.join(self.lanes, "warden.json"), "w", encoding="utf-8") as f:
                json.dump(dict(self.settings, budget=2), f)
            first = ask_state(self.pipe)["jobs"][0]["id"]
            code, text = self.warden("--replace")
            self.assertEqual(code, 0, text)
            now = ask_state(self.pipe)
            self.assertEqual((now["release"], now["budget"]), ("0.30.2", 2))
            self.assertEqual(
                os.path.normcase(now["folder"]),
                os.path.normcase(os.path.join(self.where, "0.30.2")),
            )
            for what in ("settings", "log", "temp"):
                self.assertEqual(now[what], was[what])
            self.assertEqual(now["store"]["path"], was["store"]["path"])
            self.assertIsNone(now["store"]["why"])
            self.assertEqual((now["jobs"][0]["id"], now["jobs"][0]["running"]), (first, ["u"]))
        finally:
            open(go, "w").close()
            code = job.wait(60)
        with open(said, encoding="utf-8") as f:
            self.assertEqual(code, 0, f.read())
        code, text = self.warden("--stop")
        self.assertEqual(code, 0, text)
        # The history went on in the one file, and no fault is in the one log.
        db = sqlite3.connect(os.path.join(self.lanes, "history.db"))
        try:
            rows = db.execute("select warden, how from held order by n").fetchall()
            releases = [r[0] for r in db.execute("select release from warden order by n")]
        finally:
            db.close()
        self.assertEqual(releases, ["0.30.1", "0.30.2"])
        self.assertEqual([r[0] for r in rows], [1, 2, 2], rows)
        self.assertEqual(rows[0][1], "lost", rows)
        with open(was["log"], encoding="utf-8") as f:
            log = f.read()
        self.assertNotIn("FAULT", log)
        self.assertNotIn("CRASHED", log)


if __name__ == "__main__":
    unittest.main()
