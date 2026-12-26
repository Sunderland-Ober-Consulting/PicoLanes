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

    def drover(self, path, **kw):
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

    def test_what_a_unit_left_is_ended_with_the_run(self):
        p = self.drover(self.job(self.LEAVES))
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("PASS", out)
        left = self.read_pids()
        self.assertEqual(len(left), 2, out)
        self.assertTrue(wait_for(lambda: not any(alive(x) for x in left)), out)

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


if __name__ == "__main__":
    unittest.main()
