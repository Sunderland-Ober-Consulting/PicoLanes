"""Tests of the shared services in services/ (spec/shared-services.md). From the python/ folder:

    python -m unittest tests.test_shared_services

The broker's test starts a real tbbroker on a pipe and with desktop names of its own, so it
touches no broker that is running on this machine, and stops it. The cache server's tests
run a stand-in for the server on a pipe and a lock of their own.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
SERVICES = os.path.join(os.path.dirname(os.path.dirname(HERE)), "services")

from drover import jobfile  # noqa: E402

TEXT = (".json", ".py", ".md", ".mjs", ".txt")


def names():
    return sorted(
        n for n in os.listdir(SERVICES) if os.path.exists(os.path.join(SERVICES, n, "service.json"))
    )


def definition(name):
    with open(os.path.join(SERVICES, name, "service.json"), encoding="utf-8") as f:
        return json.load(f)


def digest(name):
    """One hash over every file of a service's folder. A text file counts with LF line ends,
    whatever the checkout gave it."""
    h = hashlib.sha256()
    folder = os.path.join(SERVICES, name)
    for base, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for f in sorted(files):
            path = os.path.join(base, f)
            with open(path, "rb") as fh:
                data = fh.read()
            if f.lower().endswith(TEXT):
                data = data.replace(b"\r\n", b"\n")
            h.update(os.path.relpath(path, folder).replace("\\", "/").encode("utf-8") + b"\0")
            h.update(hashlib.sha256(data).digest())
    return h.hexdigest()


class Definitions(unittest.TestCase):
    def test_there_are_shared_services(self):
        self.assertEqual(names(), ["llvm-cache", "tbbroker"])

    def test_a_definition_that_changes_changes_its_version(self):
        # services/hashes.json says, for each service and each `version` it has had, the
        # hash of its folder. Two projects that pin different releases must never have two
        # things under one `version`: the first declaration would stand, silently.
        with open(os.path.join(SERVICES, "hashes.json"), encoding="utf-8") as f:
            known = json.load(f)
        for name in names():
            version = definition(name)["version"]
            self.assertEqual(
                known.get(name, {}).get(version),
                digest(name),
                "services/%s changed under the version %r: give it a new `version` in its "
                "service.json and add that version's hash, %s, to services/hashes.json"
                % (name, version, digest(name)),
            )

    @unittest.skipUnless(sys.platform == "win32", "Warden's services start only on Windows")
    def test_each_is_a_whole_declaration_the_checker_takes(self):
        for name in names():
            decl = definition(name)
            self.assertEqual(decl["name"], name)
            self.assertEqual(decl["scope"], "machine")
            self.assertTrue(decl.get("version"))
            here = os.path.join(SERVICES, name)
            filled = json.loads(json.dumps(decl).replace("{here}", here.replace("\\", "\\\\")))
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "job.json")
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "project": "t",
                            "job": "shared",
                            "version": "0.10",
                            "services": [filled],
                            "processes": [
                                {"name": "a", "plain": True, "run": [sys.executable, "-c", "pass"]}
                            ],
                        },
                        f,
                    )
                job, problems = jobfile.check(path)
            self.assertEqual([str(p) for p in problems], [])
            self.assertEqual([s.name for s in job.services], [name])
            # Every file the command names is in the service's own folder.
            for arg in filled["run"][1:]:
                if os.path.isabs(arg):
                    self.assertTrue(os.path.exists(arg), arg)
                    self.assertTrue(os.path.abspath(arg).startswith(here), arg)


@unittest.skipUnless(sys.platform == "win32", "the holders run on Windows")
class BusyPipe(unittest.TestCase):
    """Both holders wait for a pipe whose every instance is busy (the review of 0.17.2, PL-2):
    they gave up at once, since the C runtime's `open` says EINVAL for it."""

    def module(self, service):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "hold_" + service.replace("-", "_"), os.path.join(SERVICES, service, "hold.py")
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def busy(self, answer=None):
        """A pipe of one instance, taken by another client for half a second; then it serves
        one more client, and gives it `answer` for what it reads. Returns its name."""
        import _winapi
        import ctypes

        name = "\\\\.\\pipe\\lanes-busy-%d-%d" % (os.getpid(), int(time.time() * 1000) % 100000)
        server = _winapi.CreateNamedPipe(
            name, _winapi.PIPE_ACCESS_DUPLEX, _winapi.PIPE_WAIT, 1, 4096, 4096, 0, _winapi.NULL
        )
        first = _winapi.CreateFile(
            name,
            _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,
            0,
            _winapi.NULL,
            _winapi.OPEN_EXISTING,
            0,
            _winapi.NULL,
        )
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.DisconnectNamedPipe.argtypes = [ctypes.c_void_p]

        def serve():
            time.sleep(0.5)
            _winapi.CloseHandle(first)
            k.DisconnectNamedPipe(server)
            try:
                _winapi.ConnectNamedPipe(server, False)
            except OSError:
                pass  # it connected first
            if answer:
                got = b""
                while len(got) < answer[0]:
                    got += _winapi.ReadFile(server, answer[0] - len(got))[0]
                _winapi.WriteFile(server, answer[1])
            self.served.set()

        import threading

        self.served = threading.Event()
        threading.Thread(target=serve, daemon=True).start()
        self.addCleanup(_winapi.CloseHandle, server)
        return name

    def test_the_cache_holder_waits_for_a_busy_pipe(self):
        hold = self.module("llvm-cache")
        pipe = self.busy((36, (4242).to_bytes(4, "little")))
        t = time.monotonic()
        conn, pid = hold.register(pipe, 5.0)
        conn.close()
        self.assertEqual(pid, 4242)
        self.assertGreater(time.monotonic() - t, 0.3)
        self.assertTrue(self.served.wait(5))

    def test_the_broker_holder_waits_for_a_busy_pipe(self):
        hold = self.module("tbbroker")
        pipe = self.busy()
        conn = hold.connect(pipe, hold.BUSY_WITHIN if hasattr(hold, "BUSY_WITHIN") else 5.0)
        conn.close()
        self.assertTrue(self.served.wait(5))

    def test_a_pipe_that_is_not_there_is_said_at_once(self):
        for service, call in (("llvm-cache", "register"), ("tbbroker", "connect")):
            hold = self.module(service)
            t = time.monotonic()
            with self.assertRaises(FileNotFoundError):
                getattr(hold, call)("\\\\.\\pipe\\lanes-none-%d" % os.getpid(), 5.0)
            self.assertLess(time.monotonic() - t, 1.0, service)


@unittest.skipUnless(sys.platform == "win32", "the holders run on Windows")
class Impersonation(unittest.TestCase):
    """Whoever listens on a broker's pipe may learn who a holder is and may not act as it: any
    account can take a pipe's name first (the review of 0.21.2, WP-1, as test_warden's
    Impersonation for Drover)."""

    module = BusyPipe.module

    def level(self, service):
        """What a listener gets by impersonating the holder of `service` once it has opened
        the pipe and written to it: 1, it may learn who the holder is; 2, it may act as it."""
        import _winapi
        import ctypes
        import threading
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        a = ctypes.WinDLL("advapi32", use_last_error=True)
        k.GetCurrentThread.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        a.ImpersonateNamedPipeClient.argtypes = [wintypes.HANDLE]
        a.OpenThreadToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.BOOL,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        a.GetTokenInformation.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        hold = self.module(service)
        name = "\\\\.\\pipe\\lanes-identify-%s-%d-%d" % (
            service,
            os.getpid(),
            int(time.time() * 1000) % 100000,
        )
        server = _winapi.CreateNamedPipe(
            name, _winapi.PIPE_ACCESS_DUPLEX, _winapi.PIPE_WAIT, 1, 4096, 4096, 0, _winapi.NULL
        )
        self.addCleanup(_winapi.CloseHandle, server)
        let_go = threading.Event()

        def talk():
            conn = hold.open_pipe(name, 5.0)
            try:
                conn.write(b"x")
                let_go.wait(10)
            finally:
                conn.close()

        client = threading.Thread(target=talk, daemon=True)
        client.start()
        try:
            try:
                _winapi.ConnectNamedPipe(server, False)
            except OSError:
                pass  # it connected first
            self.assertEqual(_winapi.ReadFile(server, 1)[0], b"x")
            token, level, size = wintypes.HANDLE(), wintypes.DWORD(), wintypes.DWORD()
            self.assertTrue(a.ImpersonateNamedPipeClient(server), ctypes.get_last_error())
            try:
                # TOKEN_QUERY, opened as this process and not as the client.
                opened = a.OpenThreadToken(k.GetCurrentThread(), 8, True, ctypes.byref(token))
                error = ctypes.get_last_error()
            finally:
                self.assertTrue(a.RevertToSelf())
            self.assertTrue(opened, error)
            try:
                self.assertTrue(
                    a.GetTokenInformation(  # TokenImpersonationLevel
                        token, 9, ctypes.byref(level), ctypes.sizeof(level), ctypes.byref(size)
                    )
                )
            finally:
                k.CloseHandle(token)
            return level.value
        finally:
            let_go.set()
            client.join(10)

    def test_the_broker_holder_lets_a_listener_learn_who_it_is_and_no_more(self):
        self.assertEqual(self.level("tbbroker"), 1)

    def test_so_does_the_cache_holder(self):
        self.assertEqual(self.level("llvm-cache"), 1)


@unittest.skipUnless(sys.platform == "win32", "tbbroker runs on Windows")
class Broker(unittest.TestCase):
    """The holder on the real tbbroker, on a pipe of the test's own."""

    def setUp(self):
        tail = "lanes-test-%d-%d" % (os.getpid(), int(time.time() * 1000) % 100000)
        self.pipe = "\\\\.\\pipe\\" + tail
        self.options = ["--prefix", tail + "-", "--max", "2", "--ports", "none", "--log", "none"]
        self.hold = os.path.join(SERVICES, "tbbroker", "hold.py")
        self.started = []

    def tearDown(self):
        for p in self.started:
            if p.poll() is None:
                p.kill()
            for s in (p.stdin, p.stdout, p.stderr):
                if s and not s.closed:
                    s.close()
            p.wait(10)
        self.broker("stop")

    def broker(self, verb):
        sys.path.insert(0, os.path.dirname(self.hold))
        try:
            import hold
        finally:
            sys.path.pop(0)
        return subprocess.run(
            [hold.runnable(), verb, "--pipe", self.pipe],
            capture_output=True,
            text=True,
            timeout=30,
            stdin=subprocess.DEVNULL,
        )

    def holder(self, *more):
        p = subprocess.Popen(
            [sys.executable, self.hold, "--pipe", self.pipe] + self.options + list(more),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.started.append(p)
        return p

    def test_it_starts_a_broker_holds_on_and_leaves_when_asked(self):
        self.assertEqual(self.broker("status").returncode, 4)  # none runs on this pipe
        a = self.holder()
        line = a.stdout.readline()
        self.assertIn('"broker":"ready"', line)  # the definition's `ready`
        first = json.loads(line)
        self.assertEqual((first["pipe"], first["started"]), (self.pipe, True))
        self.assertEqual(self.broker("status").returncode, 0)
        # A second holder finds that broker and starts none.
        b = self.holder()
        second = json.loads(b.stdout.readline())
        self.assertEqual((second["brokerPid"], second["started"]), (first["brokerPid"], False))
        # Asked to leave, a holder goes, and the broker stays for the other.
        b.stdin.close()
        self.assertEqual(b.wait(10), 0)
        self.assertIsNone(a.poll())
        self.assertEqual(self.broker("status").returncode, 0)
        # It never stops a broker, also not the one it started.
        a.stdin.close()
        self.assertEqual(a.wait(10), 0)
        self.assertEqual(self.broker("status").returncode, 0)

    def test_it_leaves_with_code_1_when_the_broker_goes_away(self):
        a = self.holder()
        self.assertIn('"broker":"ready"', a.stdout.readline())
        self.assertEqual(self.broker("stop").returncode, 0)
        self.assertEqual(a.wait(10), 1)
        self.assertIn("went away", a.stderr.read())

    def test_the_broker_runs_from_a_copy_outside_the_checkout(self):
        sys.path.insert(0, os.path.dirname(self.hold))
        try:
            import hold
        finally:
            sys.path.pop(0)
        copy = hold.runnable()
        self.assertFalse(os.path.abspath(copy).startswith(os.path.dirname(SERVICES)))
        with open(copy, "rb") as f, open(hold.EXE, "rb") as g:
            self.assertEqual(f.read(), g.read())


def alive(pid):
    """Is the process `pid` still running?"""
    import ctypes

    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = ctypes.c_void_p
    k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    try:
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
    finally:
        k.CloseHandle(h)


WRAPPER = """import os, sys
sys.path.insert(0, %(folder)r)
import hold
hold.command = lambda install, threads: [sys.executable, %(server)r, hold.pipe_name(install),
                                         %(log)r, os.environ.get("TEST_DELAY", "0")]
if os.environ.get("TEST_DESKTOP"):
    hold.desktop = lambda: os.environ["TEST_DESKTOP"]
hold.main(sys.argv[1:])
"""


@unittest.skipUnless(sys.platform == "win32", "the cache server runs on Windows")
class LlvmCache(unittest.TestCase):
    """The holder on a stand-in for the server (fixtures/cacheserver.py), in installs of
    the test's own whose DLL names a pipe of the test's own: no real server, pipe or lock
    is touched."""

    def setUp(self):
        self.digits = "9%d%d" % (os.getpid(), int(time.time() * 1000) % 100000)
        self.pipe = "\\\\.\\pipe\\twinBASIC.LLVMCache.Registration.v" + self.digits
        self.tmp = tempfile.TemporaryDirectory()
        self.desktop = os.path.join(self.tmp.name, "Desktop")
        self.install = self.make(1052)
        self.log = os.path.join(self.tmp.name, "server.log")
        self.wrapper = os.path.join(self.tmp.name, "wrapped.py")
        with open(self.wrapper, "w", encoding="utf-8") as f:
            f.write(
                WRAPPER
                % {
                    "folder": os.path.join(SERVICES, "llvm-cache"),
                    "log": self.log,
                    "server": os.path.join(HERE, "fixtures", "cacheserver.py"),
                }
            )
        self.started = []

    def tearDown(self):
        for p in self.started:
            if p.poll() is None:
                p.kill()
            for s in (p.stdin, p.stdout, p.stderr):
                if s and not s.closed:
                    s.close()
            p.wait(10)
        for pid in self.said("start"):
            try:
                os.kill(pid, 15)
            except OSError:
                pass
        time.sleep(0.2)
        self.tmp.cleanup()

    def make(self, build, exe=True, pipe=True):
        """An install: its folder, the server's program (an empty file) and a compiler DLL."""
        install = os.path.join(self.desktop, "twinBASIC_IDE_BETA_%d" % build)
        os.makedirs(os.path.join(install, "bin"))
        if exe:
            open(os.path.join(install, "bin", "twinBASIC_win64.exe"), "wb").close()
        name = "twinBASIC.LLVMCache.Registration.v" + (self.digits if pipe else "")
        with open(os.path.join(install, "bin", "twinBASIC_win64.dll"), "wb") as f:
            f.write(b"MZ\x00\x01" + name.encode("utf-16-le") + b"\x00\x00rest")
        return install

    def said(self, word):
        try:
            with open(self.log, encoding="utf-8") as f:
                return [int(line.split()[1]) for line in f if line.split()[:1] == [word]]
        except OSError:
            return []

    def holder(self, *args, **env):
        e = {k: v for k, v in os.environ.items() if k != "TB_IDE"}
        e.update(env)
        p = subprocess.Popen(
            [sys.executable, self.wrapper] + list(args),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=e,
        )
        self.started.append(p)
        return p

    def test_it_starts_a_server_holds_on_and_leaves_when_asked(self):
        a = self.holder("--install", self.install)
        line = a.stdout.readline()
        self.assertIn('"serverPid"', line)  # the definition's `ready`
        first = json.loads(line)
        self.assertEqual((first["pipe"], first["started"], first["threads"]), (self.pipe, True, 2))
        self.assertEqual(self.said("start"), [first["serverPid"]])
        # It registers itself. The server answers it first and notes it after.
        end = time.time() + 10
        while not self.said("client") and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(self.said("client"), [first["holderPid"]])
        # A second holder finds that server and starts none.
        b = self.holder("--install", self.install, "2")
        second = json.loads(b.stdout.readline())
        self.assertEqual(
            (second["serverPid"], second["started"], second["threads"]),
            (first["serverPid"], False, None),
        )
        self.assertEqual(len(self.said("start")), 1)
        # Asked to leave, a holder goes with code 0, and the other holds on.
        b.stdin.close()
        self.assertEqual(b.wait(10), 0)
        self.assertIsNone(a.poll())
        a.stdin.close()
        self.assertEqual(a.wait(10), 0)

    def test_two_that_start_at_once_start_one_server(self):
        # The server's pipe is there a second after its start, so both find none at first.
        a = self.holder("--install", self.install, TEST_DELAY="1")
        b = self.holder("--install", self.install, TEST_DELAY="1")
        one, two = json.loads(a.stdout.readline()), json.loads(b.stdout.readline())
        self.assertEqual(len(self.said("start")), 1)
        self.assertEqual(one["serverPid"], two["serverPid"])
        self.assertEqual(sorted([one["started"], two["started"]]), [False, True])

    def test_it_waits_for_the_starters_lock(self):
        import _winapi

        held = _winapi.CreateNamedPipe(
            "\\\\.\\pipe\\tbtools.llvm-cache.start-lock.v" + self.digits,
            _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_FIRST_PIPE_INSTANCE,
            _winapi.PIPE_WAIT,
            1,
            0,
            0,
            0,
            _winapi.NULL,
        )
        try:
            a = self.holder("--install", self.install)
            time.sleep(1.5)
            self.assertEqual(self.said("start"), [])  # another starter has the lock
            self.assertIsNone(a.poll())
        finally:
            _winapi.CloseHandle(held)
        self.assertTrue(json.loads(a.stdout.readline())["started"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js, for the other starters' lock")
    def test_its_lock_is_the_lock_of_the_starters_in_node(self):
        # llvm-cache.mjs (takeLock) listens on the lock's pipe and waits only when it is
        # told EADDRINUSE. A lock pipe of one instance had it told EBUSY, which it throws.
        import _winapi
        import importlib.util

        spec = importlib.util.spec_from_file_location(  # `hold` is the broker's, above
            "llvm_cache_hold", os.path.join(SERVICES, "llvm-cache", "hold.py")
        )
        hold = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hold)
        held = hold.lock(self.pipe, 1)
        try:
            node = (
                "const s=require('net').createServer();"
                "s.once('error',e=>{console.log(e.code);process.exit(0)});"
                "s.listen(process.argv[1],()=>{console.log('taken');process.exit(0)})"
            )
            out = subprocess.run(
                ["node", "-e", node, "\\\\.\\pipe\\" + hold.LOCK + self.digits],
                capture_output=True,
                text=True,
                timeout=30,
                stdin=subprocess.DEVNULL,
            ).stdout.strip()
        finally:
            _winapi.CloseHandle(held)
        self.assertEqual(out, "EADDRINUSE")

    def test_a_server_it_started_ends_with_it_also_from_a_job_that_lets_children_go(self):
        # Run as `python`, the Python install manager's launcher puts the interpreter in a
        # job of its own that lets what the interpreter starts leave every job silently
        # (topics/llvm-cache.md section 8h): Warden's job for the service did not hold the
        # server. The holder is started here as that launcher starts it.
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32")
        k.CreateJobObjectW.restype = ctypes.c_void_p
        k.SetInformationJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtResumeProcess.argtypes = [ctypes.c_void_p]
        launcher = k.CreateJobObjectW(None, None)
        info = (ctypes.c_byte * 144)()  # the extended limits, zeroed
        wintypes.DWORD.from_buffer(info, 16).value = 0x3000  # KILL_ON_CLOSE, SILENT_BREAKAWAY
        self.assertTrue(k.SetInformationJobObject(launcher, 9, info, ctypes.sizeof(info)))
        try:
            e = {k_: v for k_, v in os.environ.items() if k_ != "TB_IDE"}
            a = subprocess.Popen(
                [sys.executable, self.wrapper, "--install", self.install],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=e,
                creationflags=0x00000004,
            )  # suspended
            self.started.append(a)
            self.assertTrue(k.AssignProcessToJobObject(launcher, int(a._handle)))
            ntdll.NtResumeProcess(int(a._handle))
            server = json.loads(a.stdout.readline())["serverPid"]
            a.stdin.close()
            self.assertEqual(a.wait(10), 0)
            until = time.monotonic() + 5
            while alive(server) and time.monotonic() < until:
                time.sleep(0.05)
            self.assertFalse(alive(server), "the server outlived the holder that started it")
            self.assertEqual(a.stderr.read(), "")
        finally:
            k.CloseHandle(launcher)

    def test_it_leaves_with_code_1_when_the_server_goes_away(self):
        a = self.holder("--install", self.install)
        os.kill(json.loads(a.stdout.readline())["serverPid"], 15)
        self.assertEqual(a.wait(10), 1)
        self.assertIn("went away", a.stderr.read())

    def test_it_finds_the_newest_install_that_has_a_cache_server(self):
        self.make(1005)
        self.make(1060, pipe=False)  # newer, and its DLL names no pipe
        self.make(1070, exe=False)  # newer, and no server's program
        a = self.holder(TEST_DESKTOP=self.desktop)
        self.assertEqual(json.loads(a.stdout.readline())["install"], self.install)

    def test_it_leaves_with_code_2_when_there_is_no_install(self):
        a = self.holder(TEST_DESKTOP=self.tmp.name)
        self.assertEqual(a.wait(10), 2)
        self.assertIn("no twinBASIC_IDE_BETA_<n>", a.stderr.read())


if __name__ == "__main__":
    unittest.main()
