"""The brokerage in Warden's messages (spec/broker.md section 8; warden/brokerage.py): a Warden and
a broker of the test's own, on pipes of their own. What the broker itself does: test_broker.py."""

import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

# Warden runs only on Windows: off it this module is one skip, before it imports what has no other
# platform.
if sys.platform != "win32":
    raise unittest.SkipTest("Warden runs only on Windows")

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.dirname(HERE)
sys.path.insert(0, PYTHON)

import lanebase  # noqa: E402
from broker import client as broker_client  # noqa: E402
from lanebase import connect  # noqa: E402
from tests import test_warden  # noqa: E402
from warden import messages  # noqa: E402
from warden import server as serving  # noqa: E402
from warden.dispatch import Settings  # noqa: E402
from warden.server import Server  # noqa: E402

WITHIN = 30.0


class Brokerage(test_warden.WardenCase):
    def setUp(self):
        super().setUp()
        tail = "lanes-brokerage-%d-%d" % (os.getpid(), random.randrange(10**6))
        self.broker_pipe = "\\\\.\\pipe\\" + tail
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        log = os.path.join(folder.name, "broker.log")
        self.options = ["--prefix", tail + "-", "--max", "1", "--ports", "8000-9899", "--log", log]
        self.addCleanup(self.stop_broker)
        self.brokers = []
        self.uses(self.server)

    def uses(self, server):
        server.brokerage.pipe, server.brokerage.options = self.broker_pipe, self.options

    def serve(self, command=None):
        """Start a broker as the test's own process, which `start` of Warden's then finds."""
        command = command or [sys.executable, "-m", "broker", "--serve"]
        p = subprocess.Popen(
            [*command, "--pipe", self.broker_pipe, *self.options],
            cwd=PYTHON,
            stdin=subprocess.DEVNULL,
        )
        self.brokers.append(p)
        self.until("the broker serves", lambda: broker_client.serves(self.broker_pipe))

    def stop_broker(self):
        try:
            broker_client.ask(self.broker_pipe, "stop")
        except FileNotFoundError:
            pass
        for p in self.brokers:
            p.wait(WITHIN)
        self.until("the broker has gone", lambda: not broker_client.serves(self.broker_pipe))

    def until(self, what, check):
        end = time.monotonic() + WITHIN
        while not (got := check()):
            self.assertLess(time.monotonic(), end, "not within %d s: %s" % (WITHIN, what))
            time.sleep(0.05)
        return got

    def connect(self):
        conn = connect(self.pipe)
        self.addCleanup(conn.close)
        return conn

    def read(self, conn):
        self.assertTrue(conn.poll(WITHIN), "no answer")
        return json.loads(conn.recv_bytes())

    def ask(self, conn, t, **msg):
        conn.send_bytes(json.dumps(dict(msg, t=t)).encode())
        return self.read(conn)

    def asks(self):
        """Another process that asks, by a function that sends and returns the answer."""
        p = subprocess.Popen(
            [sys.executable, os.path.join(HERE, "fixtures", "asks.py"), self.pipe],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )

        def say(line):
            p.stdin.write((line if isinstance(line, str) else json.dumps(line)) + "\n")
            p.stdin.flush()
            said = p.stdout.readline()
            return said.strip() if isinstance(line, str) else json.loads(said)

        def end():
            p.stdin.close()
            p.stdout.close()
            p.wait(WITHIN)

        self.addCleanup(end)
        return p, say, end

    def leases(self):
        return json.loads(broker_client.ask(self.broker_pipe, "status"))["leases"]

    def test_warden_starts_the_broker_when_a_lease_is_asked_for_and_leaves_it_there(self):
        a = self.connect()
        self.assertEqual(self.ask(a, "leases", k=1), {"t": "leases", "k": 1, "broker": None})
        self.assertEqual(self.ask(a, "release", lease=1)["code"], "no-lease")
        self.assertFalse(broker_client.serves(self.broker_pipe))  # neither started one
        got = self.ask(a, "lease", k=7, ports=6, tag="ide")
        self.assertEqual((got["t"], got["k"], got["slot"]), ("leased", 7, 1))
        self.assertEqual(got["desktop"], self.options[1] + "1")
        self.assertEqual(len(set(got["ports"])), 6)
        [lease] = self.ask(a, "leases")["leases"]
        self.assertEqual((lease["tag"], lease["client"]), ("ide", os.getpid()))
        self.assertEqual(self.ask(a, "lease", k=8)["code"], "full")
        self.assertEqual(
            self.ask(a, "release", lease=got["lease"]), {"t": "released", "lease": got["lease"]}
        )
        self.assertEqual(self.ask(a, "release", lease=got["lease"])["code"], "no-lease")
        self.server.stop()
        self.thread.join(5)
        self.assertEqual(self.leases(), [])  # it answers, with Warden gone

    def test_the_broker_is_there_from_the_start_of_the_machine_s_warden(self):
        self.server.brokerage.begin()
        self.until("the broker serves", lambda: broker_client.serves(self.broker_pipe))
        self.until("Warden says so", lambda: any("the broker is 1.0 Pico" in x for x in self.log))
        self.assertEqual(self.leases(), [])
        pid = json.loads(broker_client.ask(self.broker_pipe, "hello"))["pid"]
        self.server.brokerage.begin()  # as another Warden does that takes over: it stays
        self.until("it is found", lambda: sum("the broker is" in x for x in self.log) == 2)
        self.assertEqual(json.loads(broker_client.ask(self.broker_pipe, "hello"))["pid"], pid)

    def of_release(self, release):
        older = os.path.join(HERE, "fixtures", "olderbroker.py")
        self.serve([sys.executable, older, release])
        return self.hello()["pid"]

    def hello(self):
        return json.loads(broker_client.ask(self.broker_pipe, "hello"))

    def said(self, text):
        self.until("Warden says: " + text, lambda: any(text in x for x in self.log))

    def test_an_older_broker_of_ours_that_is_idle_gives_way_as_warden_begins(self):
        pid = self.of_release("0.43.0")
        self.server.brokerage.begin()
        self.said("the broker was of release 0.43.0 and idle, and has stopped")
        self.said("the broker is 1.0 PicoLanes " + lanebase.VERSION)
        self.assertNotEqual(self.hello()["pid"], pid)

    def test_one_that_is_in_use_or_newer_or_not_ours_stays(self):
        pid = self.of_release("0.43.0")
        a = self.connect()
        lease = self.ask(a, "lease", k=1)["lease"]  # as a job does before Warden is replaced
        self.server.brokerage.link.close()
        self.until("the link is over", lambda: self.server.brokerage.link.lost)
        self.server.brokerage.begin()
        self.said("the broker is of release 0.43.0, and stays, since it is in use")
        self.assertEqual(self.hello()["pid"], pid)
        self.assertEqual([x["lease"] for x in self.leases()], [lease])
        for serve in (lambda: self.of_release("99.0.0"), self.plain):
            self.server.brokerage.link.close()
            self.stop_broker()
            self.brokers.clear()
            self.log.clear()
            serve()
            pid = self.hello()["pid"]
            self.server.brokerage.begin()
            self.said("the broker is 1.0")
            self.assertEqual(self.hello()["pid"], pid)

    def test_only_the_machine_s_warden_has_it_so(self):
        usual = r"\\.\pipe\warden.%s" % lanebase.user()
        # Of a user that a test makes up it is the usual pipe too (test_installed.Replaced).
        made_up = r"\\.\pipe\warden.nobody-here"
        cases = ((self.pipe, "", 0), (usual, "", 1), (made_up, "nobody-here", 0))
        for pipe, user, want in cases:
            server = unittest.mock.Mock(pipe=pipe, jobs={})
            with (
                self.subTest(pipe=pipe, user=user),
                unittest.mock.patch.dict(os.environ, LANES_TEST_USER=user),
                unittest.mock.patch.object(serving.goodbye, "Listener"),
            ):
                self.assertEqual(serving.serve_logged(server, unittest.mock.Mock()), 0)
                self.assertEqual(server.brokerage.begin.call_count, want)

    def test_a_lease_is_its_process_s_through_the_end_of_its_connection_and_of_warden(self):
        self.serve()
        p, say, end = self.asks()
        got = say({"t": "lease", "k": 1})
        self.assertEqual((got["t"], got["ports"]), ("leased", []))
        self.assertEqual(say("close"), "closed")
        # Another process has no word on it.
        a = self.connect()
        self.assertEqual(self.ask(a, "release", lease=got["lease"])["code"], "not-yours")
        self.assertEqual(
            self.ask(a, "hold", lease=got["lease"], pid=os.getpid())["code"], "not-yours"
        )
        self.server.stop()
        self.thread.join(5)
        time.sleep(0.6)  # two looks of the broker's
        self.assertEqual([x["lease"] for x in self.leases()], [got["lease"]])
        end()
        self.until("the lease has ended with its process", lambda: not self.leases())

    def test_another_warden_lets_go_of_what_the_first_one_took(self):
        self.serve()
        a = self.connect()
        lease = self.ask(a, "lease", k=1)["lease"]
        self.server.stop()
        self.thread.join(5)
        pipe = test_warden.new_pipe(self)
        second = Server(pipe, Settings(budget=1), say=self.log.append, root=self.dir + "-2")
        self.uses(second)
        second.start()
        thread = test_warden.threading.Thread(target=second.serve, daemon=True)
        thread.start()
        try:
            self.pipe = pipe
            b = self.connect()
            self.assertEqual(self.ask(b, "release", lease=lease)["t"], "released")
            self.assertEqual(self.leases(), [])
        finally:
            second.stop()
            thread.join(5)

    def test_a_held_process_keeps_it_after_the_release(self):
        self.serve()
        p, say, end = self.asks()
        a = self.connect()
        lease = self.ask(a, "lease", k=1)["lease"]
        self.assertEqual(
            self.ask(a, "hold", k=2, lease=lease, pid=p.pid), {"t": "held", "lease": lease, "k": 2}
        )
        self.assertEqual(self.ask(a, "release", lease=lease)["t"], "released")
        time.sleep(0.6)
        self.assertEqual(len(self.leases()), 1)
        end()
        self.until("the lease has ended", lambda: not self.leases())

    def test_a_wait_holds_up_nobody_and_one_whose_asker_has_gone_takes_nothing(self):
        self.serve()
        a, gone, b = self.connect(), self.connect(), self.connect()
        lease = self.ask(a, "lease", k=1)["lease"]
        for n, conn in enumerate((gone, b), 1):
            conn.send_bytes(json.dumps({"t": "lease", "k": 5, "wait": True}).encode())
            self.until("%d wait" % n, lambda n=n: self.ask(a, "leases")["waiting"] == n)
        self.assertEqual(self.ask(b, "ping", key=1)["t"], "pong")  # on the one that waits, too
        gone.close()
        self.until("Warden knows", lambda: len(self.server.conns._out) == 2)
        self.ask(a, "release", lease=lease)
        got = self.read(b)  # only once the slot has gone through the hands of the one before
        self.assertEqual((got["t"], got["k"], got["slot"]), ("leased", 5, 1))
        self.assertEqual([x["lease"] for x in self.leases()], [got["lease"]])

    def test_a_broker_that_is_lost_is_said_and_the_next_lease_has_another(self):
        self.serve()
        a, b = self.connect(), self.connect()
        lease = self.ask(a, "lease", k=1)["lease"]
        b.send_bytes(b'{"t": "lease", "k": 2, "wait": true}')
        self.until("it waits", lambda: self.ask(a, "leases")["waiting"] == 1)
        self.stop_broker()
        self.assertEqual(self.read(a), {"t": "unleased", "lease": lease})
        lost = self.read(b)
        self.assertEqual((lost["t"], lost["k"], lost["code"]), ("no", 2, "broker"))
        self.serve()
        self.assertEqual(self.ask(a, "lease", k=3)["t"], "leased")

    def plain(self):
        """A broker of another program's, that takes no lease for others."""
        self.serve([sys.executable, os.path.join(HERE, "fixtures", "plainbroker.py")])

    def test_another_program_s_broker_is_used_as_ours_is(self):
        self.plain()
        p, say, end = self.asks()
        got = say({"t": "lease", "k": 1, "ports": 1, "tag": "t"})
        self.assertEqual((got["t"], got["slot"], len(got["ports"])), ("leased", 1, 1))
        a = self.connect()
        self.assertEqual(self.ask(a, "leases")["broker"]["version"], "1.0 plain")
        self.assertEqual(self.ask(a, "release", lease=got["lease"])["code"], "not-yours")
        self.assertEqual(self.ask(a, "release", lease=99)["code"], "no-lease")
        self.assertEqual(self.ask(a, "lease", k=2)["code"], "full")
        self.assertEqual(self.ask(a, "lease", k=3, ports=2)["code"], "no-port")
        # Its connection closes and it runs on: it keeps the lease, and ends it as it ends.
        say("close")
        time.sleep(0.6)
        self.assertEqual(len(self.leases()), 1)
        end()
        self.until("the lease has ended with its process", lambda: not self.leases())
        lease = self.ask(a, "lease", k=4)["lease"]
        self.assertEqual(self.ask(a, "release", lease=lease)["t"], "released")
        self.assertEqual(self.leases(), [])
        self.assertEqual(self.server.brokerage.kept, {})

    def test_a_lease_of_another_program_s_broker_outlives_a_warden_that_stops(self):
        self.plain()
        p, say, end = self.asks()
        lease = say({"t": "lease", "k": 1})["lease"]
        self.server.stop()
        self.thread.join(10)
        time.sleep(0.6)
        self.assertEqual([x["lease"] for x in self.leases()], [lease])
        end()
        self.until("the lease has ended with its process", lambda: not self.leases())

    # What a process finds: the desktop it runs on, as Windows has it, and what it was told.
    SAYS = (
        "import ctypes, json, os, sys\n"
        "u, k = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')\n"
        "u.GetThreadDesktop.restype = ctypes.c_void_p\n"
        "P = ctypes.c_void_p\n"
        "u.GetUserObjectInformationW.argtypes = [P, ctypes.c_int, P, P, P]\n"
        "name = ctypes.create_unicode_buffer(200)\n"
        "desktop = u.GetThreadDesktop(k.GetCurrentThreadId())\n"
        "u.GetUserObjectInformationW(desktop, 2, name, 400, None)\n"
        "says = [name.value] + [os.environ.get('DROVER_' + n) for n in ('DESKTOP', 'SLOT')]\n"
        "print(json.dumps(says + sys.argv[1:]), file=sys.stderr)\n"
    )
    LISTS = (
        "from drover.process import serve\nsys.exit(serve(['u', 'v'], lambda name, unit: 'pass'))\n"
    )

    def run_on_desktops(self, warden):
        """Run a plain process and a Droverish one that ask for a desktop; what each said."""
        from drover.run import run

        command = [sys.executable, "-c"]
        job = {"project": "t", "job": "d", "version": "0.43", "env": {"PYTHONPATH": PYTHON}}
        job["processes"] = [
            {"name": "one", "plain": True, "desktop": True}
            | {"run": [*command, self.SAYS, "{desktop}", "{slot}"]},
            {"name": "many", "desktop": True, "run": [*command, self.SAYS + self.LISTS]},
        ]
        path, logs = os.path.join(self.dir, "d.job.json"), os.path.join(self.dir, "logs")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        said = []
        code = run(path, width=2, logs=logs, say=said.append, warden=warden)
        self.assertEqual(code, 0, said)
        out = []
        for name in ("one.log", "many.1.log"):
            with open(os.path.join(logs, name), encoding="utf-8") as f:
                text = f.read()
            self.assertIn("[", text, text)
            out.append(json.loads(text[text.index("[") :].splitlines()[0]))
        return out

    def test_a_process_that_asks_runs_on_a_desktop_of_its_own(self):
        name = self.options[1] + "1"
        # Under Warden, and alone by the broker itself; with ours and with another program's.
        for warden, serve in ((self.pipe, self.serve), (False, None), (self.pipe, self.plain)):
            if serve:
                self.stop_broker()
                self.brokers.clear()
                serve()
            with (
                self.subTest(warden=warden, serve=serve),
                unittest.mock.patch.dict(os.environ, LANES_TEST_BROKER=self.broker_pipe),
            ):
                one, many = self.run_on_desktops(warden)
                self.assertEqual(one, [name, name, "1", name, "1"])
                self.assertEqual(many, [name, name, "1"])
                self.until("both leases are over", lambda: not self.leases())

    def test_what_is_wrong_in_a_message_is_refused(self):
        for msg in (
            {"t": "lease"},
            {"t": "lease", "k": 1, "ports": 33},
            {"t": "lease", "k": 1, "wait": 1},
            {"t": "hold", "lease": 1},
            {"t": "release", "lease": "1"},
        ):
            self.assertIsNotNone(messages.problem(msg), msg)
        self.assertIsNone(messages.problem({"t": "release", "lease": 1}))
