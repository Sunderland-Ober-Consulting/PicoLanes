"""Drover off Windows (topics/linux.md; the owner, 2026-12-26): the user's locks and folders, a
session for each process and its end, Drover as a subreaper, SIGTERM as Ctrl+C. Linux only: on
Windows every test here is skipped, and what they stand for is a job object and a mutex."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

LINUX = sys.platform.startswith("linux")

if LINUX:
    from lanebase import posix


def alive(pid):
    """Whether `pid` runs, a zombie not counted."""
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            text = f.read()
    except OSError:
        return False
    return text[text.rfind(b")") + 2 :].split()[0] != b"Z"


def wait_for(test, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.05)
    return test()


@unittest.skipUnless(LINUX, "Linux only")
class Folders(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="drover-test-")
        self.addCleanup(subprocess.run, ["rm", "-rf", self.dir])

    def test_a_folder_of_the_user_s_is_made_hers_alone(self):
        path = posix.user_folder(self.dir)
        self.assertEqual(os.path.basename(path), "drover-%d" % os.getuid())
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o700)
        self.assertEqual(posix.user_folder(self.dir), path)  # there already: taken as it is

    def test_a_folder_of_the_user_s_that_others_may_write_into_is_made_hers_alone(self):
        path = os.path.join(self.dir, "drover-%d" % os.getuid())
        os.mkdir(path)
        os.chmod(path, 0o777)
        self.assertEqual(posix.user_folder(self.dir), path)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o700)

    def test_what_is_no_folder_is_refused_and_the_run_starts_nothing(self):
        os.symlink(self.dir, os.path.join(self.dir, "drover-%d" % os.getuid()))
        with self.assertRaises(OSError):
            posix.user_folder(self.dir)
        job = os.path.join(self.dir, "job.json")
        with open(job, "w") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "folder",
                    "version": "0.17",
                    "processes": [{"name": "u", "plain": True, "run": ["true"]}],
                },
                f,
            )
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE), TMPDIR=self.dir)
        env.pop("DROVER_STANDALONE", None)
        p = subprocess.run(
            [sys.executable, "-m", "drover", "run", job],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("no folder for the job", p.stdout)
        self.assertNotIn("Traceback", p.stdout + p.stderr)

    def test_a_run_s_folders_follow_tmpdir_and_its_locks_do_not(self):
        env = dict(os.environ, TMPDIR=self.dir)
        env.pop("XDG_RUNTIME_DIR", None)
        code = (
            "import sys; sys.path.insert(0, %r); from lanebase import posix; "
            "print(posix.temp_base()); print(posix.lock_folder())" % os.path.dirname(HERE)
        )
        out = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
        ).stdout.split()
        uid = os.getuid()
        self.assertEqual(out, [os.path.join(self.dir, "drover-%d" % uid), "/tmp/drover-%d" % uid])

    def test_the_locks_are_in_one_folder_whatever_xdg_runtime_dir_says(self):
        # The review of 0.29.0, DE-2 and LX-7 (owner, 2026-12-27, "/tmp/drover-<uid> only"): a
        # terminal's run had them under $XDG_RUNTIME_DIR, and cron's in /tmp.
        from unittest import mock

        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.dir}):
            self.assertEqual(posix.lock_folder(), "/tmp/drover-%d" % os.getuid())
        self.assertEqual(os.listdir(self.dir), [])

    def test_a_run_whose_lock_folder_cannot_be_had_starts_nothing(self):
        # LX-7: it was found at the first lock, in the middle of the run, with a traceback.
        from unittest import mock

        from drover.run import run

        job = os.path.join(self.dir, "job.json")
        with open(job, "w") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "locks",
                    "version": "0.17",
                    "processes": [{"name": "u", "plain": True, "run": ["true"]}],
                },
                f,
            )
        said = []
        refused = OSError("/tmp/drover-0 is not a folder of this user's")
        with mock.patch.object(posix, "lock_folder", side_effect=refused):
            code = run(job, logs=os.path.join(self.dir, "logs"), say=said.append, warden=False)
        self.assertEqual(code, 2, said)
        self.assertIn("no folder for the user's locks", "\n".join(said))


@unittest.skipUnless(LINUX, "Linux only")
class Locks(unittest.TestCase):
    def setUp(self):
        self.name = "drover-test-%d-%s" % (os.getpid(), os.urandom(4).hex())
        self.addCleanup(self.remove)

    def remove(self):
        try:
            os.remove(posix.FileLock(self.name).path)
        except OSError:
            pass

    def test_a_thread_takes_its_own_lock_again_and_another_is_refused(self):
        a, b = posix.FileLock(self.name), posix.FileLock(self.name)
        self.assertTrue(a.take())
        self.assertTrue(b.take())  # the same thread: as a mutex of Windows, it counts up
        got = []
        t = threading.Thread(target=lambda: got.append(posix.FileLock(self.name).take()))
        t.start()
        t.join(10)
        self.assertEqual(got, [False])
        a.give()
        t = threading.Thread(target=lambda: got.append(posix.FileLock(self.name).take()))
        t.start()
        t.join(10)
        self.assertEqual(got, [False, False])  # b holds it still
        b.give()
        other = []

        def take_and_give():
            lock = posix.FileLock(self.name)
            other.append(lock.take())
            lock.give()

        t = threading.Thread(target=take_and_give)
        t.start()
        t.join(10)
        self.assertEqual(other, [True])

    def test_another_process_is_refused_and_the_lock_is_free_when_its_holder_dies(self):
        lock = posix.FileLock(self.name)
        holder = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import fcntl, os, sys, time; fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT); "
                "fcntl.flock(fd, fcntl.LOCK_EX); print('held', flush=True); time.sleep(60)",
                lock.path,
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        self.assertFalse(lock.take())
        holder.kill()
        holder.wait(10)
        self.assertTrue(lock.take())
        lock.give()

    def test_drover_s_lock_is_a_file_lock_here(self):
        from drover.alone import Lock

        lock = Lock("res::" + self.name)
        self.assertIsInstance(lock, posix.FileLock)
        self.assertTrue(lock.take())
        lock.give()
        os.remove(lock.path)


@unittest.skipUnless(LINUX, "Linux only")
class Sessions(unittest.TestCase):
    """A process of Drover's in a session of its own, ended whole."""

    LEAVES = textwrap.dedent(
        """\
        import subprocess, sys, time
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        print(child.pid, flush=True)
        time.sleep(float(sys.argv[1]))
        """
    )

    def start(self, linger):
        from drover.drive import in_session, own_session

        p = subprocess.Popen(
            [sys.executable, "-c", self.LEAVES, str(linger)],
            stdout=subprocess.PIPE,
            text=True,
            **own_session(),
        )
        in_session(p)
        self.addCleanup(p.stdout.close)
        child = int(p.stdout.readline())
        self.addCleanup(self.kill, child)
        return p, child

    def kill(self, pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass

    def test_a_process_is_ended_with_what_it_started(self):
        from drover.drive import _kill

        p, child = self.start(60)
        self.assertEqual(os.getsid(p.pid), p.pid)  # a session of its own
        _kill(p)
        p.wait(10)
        self.assertTrue(wait_for(lambda: not alive(child)), "its child lives on")

    def test_what_a_process_left_is_ended_after_it_has_exited(self):
        from drover.drive import _kill

        p, child = self.start(0)
        p.wait(10)
        self.assertTrue(alive(child))
        _kill(p)  # as for a copy whose leftover keeps its pipes open
        self.assertTrue(wait_for(lambda: not alive(child)), "its child lives on")

    def test_a_group_of_its_own_inside_the_session_is_ended_with_it(self):
        # The review of 0.29.0, LX-2: `timeout` makes a group of its own, and only the leader's
        # group was ended.
        from drover.drive import _kill, in_session, own_session

        p = subprocess.Popen(["sh", "-c", "timeout 60 sleep 61 & wait"], **own_session())
        in_session(p)

        def sleeper():
            for pid in posix.scan(fresh=0).get(p.pid, {}):
                try:
                    with open("/proc/%d/cmdline" % pid, "rb") as f:
                        if f.read().startswith(b"sleep\0"):
                            return pid
                except OSError:
                    pass
            return None

        self.assertTrue(wait_for(lambda: sleeper() is not None), "no sleep started")
        pid = sleeper()
        self.addCleanup(self.kill, pid)
        self.assertNotEqual(os.getpgid(pid), p.pid)  # a group of its own
        _kill(p)
        p.wait(10)
        self.assertTrue(wait_for(lambda: not alive(pid)), "its group of its own lives on")


@unittest.skipUnless(LINUX, "Linux only")
class Program(unittest.TestCase):
    """`python -m drover run` as the program: what is left is ended with the run, and SIGTERM
    ends it as Ctrl+C does."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="drover-test-")
        self.addCleanup(subprocess.run, ["rm", "-rf", self.dir])
        self.pids = os.path.join(self.dir, "pids")
        self.addCleanup(self.kill_left)

    def kill_left(self):
        for pid in self.read_pids():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass

    def read_pids(self):
        try:
            with open(self.pids) as f:
                return [int(x) for x in f.read().split()]
        except OSError:
            return []

    def job(self, code, **process):
        path = os.path.join(self.dir, "job.json")
        script = os.path.join(self.dir, "unit.py")
        with open(script, "w") as f:
            f.write(code)
        proc = dict({"name": "u", "plain": True, "run": [sys.executable, script, self.pids]})
        proc.update(process)
        with open(path, "w") as f:
            json.dump({"project": "t", "job": "posix", "version": "0.17", "processes": [proc]}, f)
        return path

    def drover(self, path, version=None, needs=None, services=None, **kw):
        more = {"version": version, "needs": needs, "services": services}
        if any(more.values()):
            with open(path, encoding="utf-8") as f:
                job = json.load(f)
            job.update({k: v for k, v in more.items() if v})
            with open(path, "w", encoding="utf-8") as f:
                json.dump(job, f)
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE), TMPDIR=self.dir)
        env.pop("DROVER_STANDALONE", None)
        return subprocess.Popen(
            [sys.executable, "-m", "drover", "run", path, "--logs", os.path.join(self.dir, "logs")],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            **kw,
        )

    # A unit that leaves a child, and one that leaves a grandchild in a session of its own,
    # which comes back to Drover as its parent goes; both write their pids.
    LEAVES = textwrap.dedent(
        """\
        import os, subprocess, sys, time
        sleep = [sys.executable, "-c", "import time; time.sleep(60)"]
        child = subprocess.Popen(sleep)
        mid = subprocess.Popen(
            [sys.executable, "-c",
             "import subprocess, sys; p = subprocess.Popen(sys.argv[1:], start_new_session=True);"
             " print(p.pid)"] + sleep, stdout=subprocess.PIPE, text=True)
        far = int(mid.stdout.readline())
        mid.wait()
        with open(sys.argv[1], "w") as f:
            f.write("%d %d\\n" % (child.pid, far))
        time.sleep(float(os.environ.get("LINGER", "0")))
        """
    )

    # A unit that starts a daemon that leaves it, as `redis-server --daemonize yes` does, kills it
    # and waits until `kill -0` says it has gone.
    KILLS_ITS_DAEMON = textwrap.dedent(
        """\
        import os, subprocess, sys, time
        sleep = [sys.executable, "-c", "import time; time.sleep(60)"]
        mid = subprocess.Popen(
            [sys.executable, "-c",
             "import subprocess, sys; p = subprocess.Popen(sys.argv[1:], start_new_session=True);"
             " print(p.pid)"] + sleep, stdout=subprocess.PIPE, text=True)
        far = int(mid.stdout.readline())
        mid.wait()
        with open(sys.argv[1], "w") as f:
            f.write("%d\\n" % far)
        time.sleep(0.2)
        os.kill(far, 9)
        for _ in range(100):
            try:
                os.kill(far, 0)
            except ProcessLookupError:
                sys.exit(0)
            time.sleep(0.05)
        sys.exit(1)
        """
    )

    def test_what_came_back_to_drover_and_ended_is_collected_during_the_run(self):
        # The review of 0.29.0, LX-1: Drover, a subreaper, collected nothing before the run's
        # end, and a daemon a unit had killed stayed a zombie that `kill -0` took for running.
        p = self.drover(self.job(self.KILLS_ITS_DAEMON))
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("PASS", out)

    def test_what_a_unit_left_is_ended_with_the_run(self):
        p = self.drover(self.job(self.LEAVES))
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("PASS", out)
        left = self.read_pids()
        self.assertEqual(len(left), 2, out)
        self.assertTrue(wait_for(lambda: not any(alive(x) for x in left)), out)

    def test_a_tree_s_lock_file_is_refused_here(self):
        # It is held on Windows only (the owner, 2026-12-30; topics/tree-lock-file.md).
        path = self.job("open('ran', 'w').close()")
        with open(path, encoding="utf-8") as f:
            job = json.load(f)
        job.update(version="0.34", needs=[{"tree": ".", "lock": "x.lock"}])
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        p = self.drover(path)
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 2, out)
        self.assertIn("a tree's `lock` is held on Windows only", out)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(path), "x.lock")))

    def test_sigterm_ends_the_run_as_ctrl_c_does(self):
        p = self.drover(self.job(self.LEAVES, env={"LINGER": "60"}))
        self.assertTrue(wait_for(lambda: len(self.read_pids()) == 2, 30))
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 2, out)
        self.assertIn("interrupted", out)
        results = []
        for base, _dirs, files in os.walk(os.path.join(self.dir, "logs")):
            results += [os.path.join(base, f) for f in files if f == "result.json"]
        self.assertEqual(len(results), 1, out)
        left = self.read_pids()
        self.assertTrue(wait_for(lambda: not any(alive(x) for x in left)), out)

    def result(self):
        """The path of the run's result.json, or None."""
        path = os.path.join(self.dir, "logs", "result.json")
        return path if os.path.exists(path) else None

    # Speaks Droverish, writes its pid, and does not leave when its standard input is closed.
    STAYS = textwrap.dedent(
        """\
        import json, os, sys, time
        def say(o): print('@drover ' + json.dumps(o), flush=True)
        say(dict(units=[dict(name='a')]))
        say(dict(listed=True, v='0.1'))
        sys.stdin.readline()
        with open(sys.argv[1], 'w') as f:
            f.write(str(os.getpid()))
        time.sleep(60)
        """
    )

    def test_a_second_signal_does_not_cut_the_ending_short(self):
        # The review of 0.29.0, LX-8: it was raised inside the ending, and no result was written.
        p = self.drover(self.job(self.STAYS, plain=False, leave=2), version="0.19")
        self.assertTrue(wait_for(self.read_pids, 30))
        end = time.monotonic() + 30
        while p.poll() is None and not self.result() and time.monotonic() < end:
            p.send_signal(signal.SIGTERM)
            time.sleep(0.2)
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 2, out)
        self.assertTrue(self.result(), out)
        self.assertNotIn("Traceback", out)
        self.assertTrue(wait_for(lambda: not any(alive(x) for x in self.read_pids())), out)

    def test_a_second_ctrl_c_cuts_the_ending_short_and_leaves_nothing(self):
        # The owner, 2026-12-31. It was passed over, and the process had its 30 s to leave.
        # Tests started with `&` by a script have Ctrl+C ignored, and Drover would leave it so.
        heard = lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)  # noqa: E731
        path = self.job(self.STAYS, plain=False, leave=30)
        p = self.drover(path, version="0.19", preexec_fn=heard)
        self.assertTrue(wait_for(self.read_pids, 30))
        p.send_signal(signal.SIGINT)
        time.sleep(0.1)
        p.send_signal(signal.SIGINT)  # the same key press, passed on twice
        time.sleep(1.5)
        self.assertIsNone(p.poll())
        p.send_signal(signal.SIGTERM)  # passed over, as before
        time.sleep(0.5)
        self.assertIsNone(p.poll())
        began = time.monotonic()
        p.send_signal(signal.SIGINT)
        out, _ = p.communicate(timeout=60)
        self.assertLess(time.monotonic() - began, 15, out)
        self.assertEqual(p.returncode, 2, out)
        self.assertIn("its ending is cut short", out)
        self.assertNotIn("Traceback", out)
        self.assertTrue(wait_for(lambda: not any(alive(x) for x in self.read_pids())), out)

    def test_a_signal_before_the_job_begins_ends_the_run_with_2(self):
        # The review of 0.29.0, LX-8: a traceback, and exit code 130.
        first = self.drover(self.job(self.LEAVES, env={"LINGER": "60"}), needs=[{"tree": "."}])
        self.assertTrue(wait_for(lambda: len(self.read_pids()) == 2, 30))
        second = self.drover(os.path.join(self.dir, "job.json"))
        said = []
        for line in second.stdout:
            said.append(line)
            if "waiting: " in line:
                break
        second.send_signal(signal.SIGTERM)
        out, _ = second.communicate(timeout=60)
        out = "".join(said) + out
        first.send_signal(signal.SIGTERM)
        first.communicate(timeout=60)
        self.assertEqual(second.returncode, 2, out)
        self.assertIn("drover: interrupted", out)
        self.assertNotIn("Traceback", out)

    def test_a_closed_terminal_ends_the_run_with_its_result_written(self):
        # The review of 0.29.0, LX-8: what is said after the terminal has gone fails with EIO.
        import fcntl
        import pty
        import termios

        ours, theirs = pty.openpty()
        path = self.job(self.LEAVES, env={"LINGER": "60"})
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE), TMPDIR=self.dir)
        env.pop("DROVER_STANDALONE", None)
        p = subprocess.Popen(
            [sys.executable, "-m", "drover", "run", path, "--logs", os.path.join(self.dir, "logs")],
            env=env,
            stdin=theirs,
            stdout=theirs,
            stderr=theirs,
            start_new_session=True,
            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
        )
        os.close(theirs)
        self.assertTrue(wait_for(lambda: len(self.read_pids()) == 2, 30))
        os.close(ours)
        self.assertEqual(p.wait(60), 2)
        self.assertTrue(self.result())
        self.assertTrue(wait_for(lambda: not any(alive(x) for x in self.read_pids())))

    def test_a_run_under_nohup_outlives_the_hangup(self):
        path = self.job(self.LEAVES, env={"LINGER": "2"})
        p = self.drover(path, preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))
        self.assertTrue(wait_for(lambda: len(self.read_pids()) == 2, 30))
        p.send_signal(signal.SIGHUP)
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0, out)

    def test_the_watchdog_ends_what_the_run_started(self):
        # The review of 0.29.0, LX-8: with no job object, its `_exit` left them all running.
        code = (
            "import sys, time\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import drover.run, drover.start\n"
            "drover.run.END_STEP = 1.0\n"
            "drover.start.Copy.end = lambda copy: time.sleep(600)\n"
            "from lanebase import posix\n"
            "posix.ProcMeter.end = lambda meter: True\n"
            "sys.exit(drover.run.run(sys.argv[2], logs=sys.argv[3], warden=False))\n"
        )
        stays = (
            "import os, sys, time\nopen(sys.argv[1], 'w').write(str(os.getpid()))\ntime.sleep(60)\n"
        )
        path = self.job(stays)
        with open(path, encoding="utf-8") as f:
            job = json.load(f)
        with open(path, "w", encoding="utf-8") as f:  # the job's limit: its end is the watched one
            json.dump(dict(job, limits={"wall": 3}), f)
        said = os.path.join(self.dir, "said")  # a file: what lives on would hold a pipe open
        with open(said, "w") as f:
            done = subprocess.run(
                [sys.executable, "-c", code, os.path.dirname(HERE), path]
                + [os.path.join(self.dir, "l")],
                env=dict(os.environ, TMPDIR=self.dir),
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=f,
                timeout=40,
            )
        with open(said) as f:
            out = f.read()
        self.assertEqual(done.returncode, 2, out)
        self.assertIn("Drover's watchdog ends the process", out)
        (pid,) = self.read_pids()
        self.assertTrue(wait_for(lambda: not alive(pid)), "its unit outlived it")

    def test_what_cannot_be_ended_does_not_hold_the_run_s_end(self):
        # The review of 0.29.0, LX-9: another user's process, as `sudo` starts one, was waited for.
        code = (
            "import subprocess, sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from lanebase import posix\n"
            "child = subprocess.Popen(['sleep', '4'])\n"
            "def refused(pid, sig): raise PermissionError\n"
            "posix.os.kill = posix.os.killpg = refused\n"
            "posix.LEFT_WITHIN = 0.5\n"
            "print(posix.end_children() == [child.pid], child.poll() is None)\n"
            "child.wait()\n"
        )
        out = subprocess.run(
            [sys.executable, "-c", code, os.path.dirname(HERE)], capture_output=True, text=True
        )
        self.assertEqual(out.stdout.split(), ["True", "True"], out.stderr)

    def test_a_service_that_is_ready_by_a_pipe_is_refused_here(self):
        # The review of 0.29.0, LX-13: it was not ready within 30 s, whatever it did.
        path = self.job("open('ran', 'w').close()")
        ready = {"pipe": r"\\.\pipe\x"}
        service = {"name": "s", "scope": "job", "run": ["sleep", "60"], "ready": ready}
        p = self.drover(path, services=[service])
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 2, out)
        self.assertIn("service s: a service that is ready by a named `pipe`", out)


@unittest.skipUnless(LINUX, "Linux only")
class Seams(unittest.TestCase):
    """What Linux does otherwise than Windows (the review of 0.29.0, LX-13 and LX-14)."""

    def test_a_program_in_the_process_s_folder_alone_is_not_found_by_its_name(self):
        from lanebase import command

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a-tool-of-its-own")
            with open(path, "w") as f:
                f.write("#!/bin/sh\n")
            os.chmod(path, 0o755)
            self.assertIsNone(command.find("a-tool-of-its-own", folder))
            self.assertTrue(command.find("./a-tool-of-its-own", folder))

    def test_a_user_with_no_name_has_a_pipe_s_name_all_the_same(self):
        import getpass
        from unittest import mock

        import lanebase
        from lanebase import installed

        with mock.patch.object(getpass, "getuser", side_effect=KeyError("uid not found: 12345")):
            with mock.patch.dict(os.environ):
                os.environ.pop("WARDEN_PIPE", None)
                self.assertIn(str(os.getuid()), lanebase.pipe_name())
                self.assertTrue(installed.usual(lanebase.pipe_name()))

    def test_a_pipe_of_a_high_number_is_read(self):
        import fcntl
        import resource

        from lanebase.win import ReadPipe

        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        if hard != resource.RLIM_INFINITY and hard < 2048:
            self.skipTest("this user may not open 2048 files")
        self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, (soft, hard))
        resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, 2048), hard))
        low, write = os.pipe()
        high = fcntl.fcntl(low, fcntl.F_DUPFD_CLOEXEC, 1500)
        os.close(low)
        pipe = ReadPipe(high, write)
        self.addCleanup(pipe.close)
        os.write(write, b"here")
        self.assertEqual(pipe.read(10), b"here")
        pipe.close_child()
        self.assertEqual(pipe.read(10), b"")


# A busy loop of `s` CPU seconds, for a process's own code.
BURN = "import time\nt = time.process_time()\nwhile time.process_time() - t < %s: pass\n"


@unittest.skipUnless(LINUX, "Linux only")
class Fifo(unittest.TestCase):
    """A ninja build's jobserver (`drover.builds.FifoSemaphore`); used in test_drover's tests."""

    def test_the_fifo_is_the_user_s_and_goes_with_the_build(self):
        import stat
        from unittest import mock

        from drover.run import Jobserver

        # MAKEFLAGS is split at spaces, and the run's folder may have some.
        with mock.patch.dict(os.environ, {"TMPDIR": "/tmp/a b"}):
            js = Jobserver(lambda word: None)
        flags = js.environment()[1]["MAKEFLAGS"]
        self.assertEqual(len(flags.split()), 1, flags)
        path = flags.split("=fifo:")[1]
        mode = os.stat(path).st_mode
        self.assertTrue(stat.S_ISFIFO(mode))
        self.assertEqual(stat.S_IMODE(mode), 0o600)
        before = set(os.listdir("/proc/self/fd"))
        js.close()
        self.assertFalse(os.path.exists(path))
        self.assertEqual(len(before - set(os.listdir("/proc/self/fd"))), 2)


@unittest.skipUnless(LINUX, "Linux only")
class Meters(unittest.TestCase):
    """A copy's tree is its session, metered from /proc (`ProcMeter`; the owner, 2026-12-26)."""

    def start(self, code, *words):
        from drover.drive import in_session, own_session

        p = subprocess.Popen(
            [sys.executable, "-c", code] + list(words),
            stdout=subprocess.PIPE,
            text=True,
            **own_session(),
        )
        in_session(p)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait, 30)
        self.addCleanup(posix.end_group, p)
        meter = posix.ProcMeter.new()
        meter.add(p)
        self.addCleanup(meter.close)
        return p, meter

    def end(self, p, meter):
        meter.last()  # as the thread that waits does
        p.wait(30)

    def test_a_session_that_has_gone_is_forgotten(self):
        # The review of 0.29.0, LX-3: it was kept to the run's end, and its number killed then,
        # whoever had it by that time.
        p, meter = self.start("pass")
        p.wait(30)
        self.assertTrue(wait_for(lambda: p.pid not in posix._groups, 5), posix._groups)

    def test_every_thread_is_lowered_also_one_made_before(self):
        # The review of 0.29.0, LX-4 (owner, 2026-12-27, "Every thread"): a nice is a thread's,
        # and only the first thread was lowered.
        code = (
            "import threading, time\n"
            "threading.Thread(target=time.sleep, args=(60,), daemon=True).start()\n"
            "print('go', flush=True)\n"
            "time.sleep(60)\n"
        )
        p, meter = self.start(code)
        self.assertEqual(p.stdout.readline().strip(), "go")
        meter.lower(posix.LOW)

        def nices():
            out = []
            for tid in os.listdir("/proc/%d/task" % p.pid):
                with open("/proc/%d/task/%s/stat" % (p.pid, tid), "rb") as f:
                    text = f.read()
                out.append(int(text[text.rfind(b")") + 2 :].split()[16]))
            return out

        got = nices()
        self.assertGreaterEqual(len(got), 2)
        self.assertEqual(set(got), {posix.LOW})

    def test_a_child_and_a_grandchild_it_collected_are_counted_once_and_kept_once_ended(self):
        code = BURN % 0.6 + (
            "import subprocess, sys\nsubprocess.run([sys.executable, '-c', %r])\n" % (BURN % 0.6)
        )
        p, meter = self.start(code)
        self.end(p, meter)
        used = meter.seconds()
        self.assertGreater(used, 1.1)
        self.assertLess(used, 1.6)  # the grandchild once, not in its parent's account as well
        self.assertEqual(meter.seconds(), used)  # all of it ended, and kept

    def test_what_left_its_parent_is_kept_once_it_ends(self):
        # A grandchild whose parent went first is no one's of the session: its time is its own.
        code = (
            "import subprocess, sys, time\n"
            "p = subprocess.Popen([sys.executable, '-c', %r])\n"
            "print(p.pid, flush=True)\n" % (BURN % 0.8 + "time.sleep(1.5)\n")
        )
        p, meter = self.start(code)
        far = int(p.stdout.readline())
        self.end(p, meter)
        self.assertTrue(wait_for(lambda: not alive(far), 20))
        time.sleep(posix.EVERY * 2)
        self.assertGreater(meter.seconds(), 0.7)

    def test_a_lowered_session_is_lowered_whole_and_what_it_starts_after(self):
        code = (
            "import os, subprocess, sys, time\n"
            "sleep = [sys.executable, '-c', 'import time; time.sleep(60)']\n"
            "first = subprocess.Popen(sleep)\n"
            "print(first.pid, flush=True)\n"
            "sys.stdin = open(os.devnull)\n"
            "time.sleep(1)\n"
            "later = subprocess.Popen(sleep)\n"
            "print(later.pid, flush=True)\n"
            "time.sleep(60)\n"
        )
        p, meter = self.start(code)
        first = int(p.stdout.readline())
        meter.lower(posix.LOW)
        self.assertEqual([os.getpriority(os.PRIO_PROCESS, x) for x in (p.pid, first)], [10, 10])
        later = int(p.stdout.readline())
        self.assertEqual(os.getpriority(os.PRIO_PROCESS, later), 10)

    @unittest.skipUnless(LINUX and os.geteuid() == 0, "raising a process back needs root")
    def test_a_process_above_its_level_is_lowered_by_the_next_reading(self):
        p, meter = self.start("import time; time.sleep(60)")
        meter.lower(posix.LOW)
        os.setpriority(os.PRIO_PROCESS, p.pid, 0)
        self.assertTrue(
            wait_for(lambda: os.getpriority(os.PRIO_PROCESS, p.pid) == 10, posix.EVERY * 4)
        )

    def test_a_reading_that_fails_forgets_nothing(self):
        # The review of 0.33.0, WK-7: out of descriptors for a moment, every session was taken
        # for gone, so none was ended at Drover's exit, and its CPU time was counted twice.
        import errno
        from unittest import mock

        p, meter = self.start(BURN % 0.5 + "print('done', flush=True)\ntime.sleep(60)\n")
        self.assertEqual(p.stdout.readline().strip(), "done")
        used, real = meter.seconds(), open
        self.assertGreater(used, 0.4)

        def none_left(path, *a, **kw):
            if str(path).startswith("/proc/"):
                raise OSError(errno.EMFILE, "Too many open files")
            return real(path, *a, **kw)

        def not_ours(path, *a, **kw):
            if path == "/proc/1/stat":
                raise PermissionError(errno.EPERM, "hidepid")
            return real(path, *a, **kw)

        failures = (
            mock.patch.object(posix.os, "listdir", side_effect=OSError(errno.EMFILE, "none left")),
            mock.patch.object(posix, "open", none_left, create=True),
        )
        for failure in failures:
            with failure:
                self.assertIsNone(posix.scan(fresh=0))
                self.assertAlmostEqual(meter.seconds(), used, delta=0.1)
                time.sleep(posix.EVERY * 3)  # the reader's own passes fail too
                self.assertIn(p.pid, posix._groups)
            time.sleep(posix.EVERY * 2)
            self.assertAlmostEqual(meter.seconds(), used, delta=0.1)
        # One that may not be looked at fails nothing.
        with mock.patch.object(posix, "open", not_ours, create=True):
            self.assertIn(p.pid, posix.scan(fresh=0).get(p.pid, {}))

    def test_a_reading_stamped_ahead_of_the_clock_is_not_taken(self):
        # A test's made-up clock was read for one: every reading after it, in one process of
        # every test, was that one's, and found nothing (the plain run, 2026-12-26).
        from unittest import mock

        p, meter = self.start("import time; time.sleep(60)")
        with mock.patch.object(posix, "_scanned", (time.monotonic() + 1000, {}, [])):
            self.assertIn(p.pid, posix.scan().get(p.pid, {}))

    def test_a_level_is_not_taken_back(self):
        p, meter = self.start("import time; time.sleep(60)")
        meter.lower(posix.LOW)
        meter.lower(0)
        self.assertEqual(os.getpriority(os.PRIO_PROCESS, p.pid), 10)


@unittest.skipUnless(LINUX, "Linux only")
class Levels(unittest.TestCase):
    """A run's processes below normal, and its `cpu` limits, on Linux (the owner, 2026-12-26)."""

    setUp, kill_left, read_pids, drover = (
        Program.setUp,
        Program.kill_left,
        Program.read_pids,
        Program.drover,
    )

    # Writes its nice, once it has run a moment, to argv[1] + its name.
    NICE = (
        "import os, sys, time\n"
        "time.sleep(0.5)\n"
        "open(sys.argv[1] + sys.argv[2], 'w').write(str(os.nice(0)))\n"
    )

    DROVERISH = textwrap.dedent(
        """\
        import json, os, sys, time
        def say(o): print('@drover ' + json.dumps(o), flush=True)
        say(dict(units=[dict(name='a', priority='timing'), dict(name='b', after=['a'])]))
        say(dict(listed=True, v='0.1'))
        for line in sys.stdin:
            m = json.loads(line[8:])
            if 'run' in m:
                time.sleep(0.3)
                open(sys.argv[1] + m['run'], 'w').write(str(os.nice(0)))
                say(dict(done=m['run'], result='pass'))
        """
    )

    def run_job(self, processes):
        path = os.path.join(self.dir, "job.json")
        with open(path, "w") as f:
            json.dump(
                {"project": "t", "job": "levels", "version": "0.17", "processes": processes}, f
            )
        p = self.drover(path)
        out, _ = p.communicate(timeout=120)
        return p.returncode, out

    def said(self, name):
        with open(self.pids + name) as f:
            return int(f.read())

    def test_a_plain_process_runs_below_normal_and_a_timing_one_at_normal(self):
        run = [sys.executable, "-c", self.NICE, self.pids]
        code, out = self.run_job(
            [
                {"name": "low", "plain": True, "run": run + ["low"]},
                {"name": "timing", "plain": True, "priority": "timing", "run": run + ["timing"]},
            ]
        )
        self.assertEqual(code, 0, out)
        self.assertEqual((self.said("low"), self.said("timing")), (10, 0))

    def test_a_droverish_copy_is_lowered_once_its_timing_units_are_over(self):
        code, out = self.run_job(
            [{"name": "d", "run": [sys.executable, "-c", self.DROVERISH, self.pids]}]
        )
        self.assertEqual(code, 0, out)
        self.assertEqual((self.said("a"), self.said("b")), (0, 10))

    def test_a_unit_s_cpu_limit_holds_for_what_its_tree_uses(self):
        burn = BURN % 30
        tree = "import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', %r])\n" % burn
        code, out = self.run_job(
            [
                {
                    "name": "burns",
                    "plain": True,
                    "run": [sys.executable, "-c", tree + burn],
                    "defaults": {"cpu": 1, "wall": 60},
                }
            ]
        )
        self.assertNotEqual(code, 0, out)
        self.assertIn("CPU limit of 1 s", out)
        self.assertNotIn("not enforced", out)

    def test_a_limit_s_look_reads_no_proc_of_its_own(self):
        # The review of 0.29.0, LX-11 (the owner, 2026-12-31): up to 50 passes over /proc a second
        # for a unit that prints all the time.
        import drover.run

        chatty = (
            "import time\nend = time.monotonic() + 3\n"
            "while time.monotonic() < end:\n    print('x', flush=True)\n    time.sleep(0.002)\n"
        )
        path = os.path.join(self.dir, "job.json")
        unit = {"name": "u", "plain": True, "run": [sys.executable, "-c", chatty]}
        with open(path, "w") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "chatty",
                    "version": "0.17",
                    "limits": {"cpu": 600},
                    "processes": [dict(unit, defaults={"cpu": 500})],
                },
                f,
            )
        real, passes, said = posix.reading, set(), []

        def reading(fresh=0.02):
            got = real(fresh)
            passes.add(got[0])
            return got

        t0 = time.monotonic()
        with mock.patch.object(posix, "reading", reading):
            code = drover.run.run(
                path, warden=False, logs=os.path.join(self.dir, "logs"), say=said.append
            )
        took = time.monotonic() - t0
        self.assertEqual(code, 0, said)
        # Two a second, and a few as the unit starts and ends.
        self.assertLess(len(passes), 2 * took + 10)

    def test_drive_s_process_runs_below_normal(self):
        from drover.drive import drive

        said = []
        rep = drive(
            [
                sys.executable,
                "-c",
                self.DROVERISH.replace("priority='timing'", "").replace(
                    "open(sys.argv[1] + m['run'], 'w').write(str(os.nice(0)))",
                    "print('nice', os.nice(0), flush=True)",
                ),
            ],
            below=True,
            on_line=lambda unit, text: said.append(text),
        )
        self.assertEqual(rep.errors, [], said)
        self.assertIn("nice 10", said)


if __name__ == "__main__":
    unittest.main()
