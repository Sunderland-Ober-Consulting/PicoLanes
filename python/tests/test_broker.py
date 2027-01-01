"""Tests of the broker's protocol (spec/broker.md), on whichever broker a class names.

`Protocol` has the tests of the pipe and `Command` those of the command line, and neither is a
test case itself: a broker to be held to them is a class of them and `unittest.TestCase`. Each test
starts a broker on a pipe and with desktop names of its own, so that the one that serves this
machine is never touched, and stops it.

The tests are those of the twinBASIC documentation repository's `test/broker.test.mjs`, and a few
more. A desktop leaves something behind in `dwm.exe` for good, so a test takes as few as it can.
"""

import importlib.util
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.dirname(HERE))
STAYS = os.path.join(HERE, "fixtures", "stays.py")
PIPES = "\\\\.\\pipe\\"
WITHIN = 30.0  # seconds: what is waited for comes in far less, and a full machine is slow


def holder():
    """services/tbbroker/hold.py, which opens a broker's pipe and has the executable to run."""
    path = os.path.join(ROOT, "services", "tbbroker", "hold.py")
    spec = importlib.util.spec_from_file_location("hold_tbbroker_contract", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Refused(Exception):
    """A reply that is not `ok`; `code` is its error."""

    def __init__(self, reply):
        super().__init__("%(error)s: %(message)s" % reply)
        self.code = reply["error"]


class Client:
    """One connection to a broker. `lease` and the others return the reply, or raise Refused."""

    def __init__(self, pipe, name=None, missing=5.0):
        self.conn = holder().connect(pipe, WITHIN, missing=missing)
        self.got = b""
        self.hello = self.ask("hello", client=name) if name else None

    def send(self, data):
        self.conn.write(data)

    def line(self):
        """The next line the broker sends, as its bytes; None if it has closed the connection."""
        while b"\n" not in self.got:
            try:
                more = self.conn.read(4096)
            except OSError:
                more = b""
            if not more:
                return None
            self.got += more
        line, self.got = self.got.split(b"\n", 1)
        return line

    def waiting(self):
        """True if there is a reply to read."""
        import _winapi
        import msvcrt

        return bool(
            self.got or _winapi.PeekNamedPipe(msvcrt.get_osfhandle(self.conn.fileno()), 0)[0]
        )

    def post(self, op, **members):
        self.send(json.dumps(dict(members, op=op)).encode() + b"\n")

    def reply(self):
        reply = json.loads(self.line())
        if not reply["ok"]:
            raise Refused(reply)
        return reply

    def ask(self, op, **members):
        self.post(op, **members)
        return self.reply()

    def lease(self, **members):
        return self.ask("lease", **members)

    def hold(self, lease, pid):
        return self.ask("hold", lease=lease, pid=pid)

    def release(self, lease):
        return self.ask("release", lease=lease)

    def status(self):
        return self.ask("status")

    def slot(self, n):
        """Slot `n` of the status, or an empty object if its desktop is not made."""
        return next((s for s in self.status()["slots"] if s["slot"] == n), {})

    def close(self):
        self.conn.close()


class Protocol:
    """`serve` starts a broker and `stop` ends it, if it is there."""

    def setUp(self):
        self.tail = "lanes-broker-%d-%d" % (os.getpid(), random.randrange(10**6))
        self.pipe = PIPES + self.tail
        self.prefix = self.tail + "-"
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.options = ["--prefix", self.prefix, "--log", os.path.join(folder.name, "broker.log")]
        self.addCleanup(self.stop)

    def start(self, *more):
        """Start a broker and return a client of it."""
        self.serve("--pipe", self.pipe, *self.options, *more)
        return self.client("test_broker")

    def serves(self):
        """Whether a broker serves the pipe."""
        try:
            Client(self.pipe, missing=0.0).close()
        except FileNotFoundError:
            return False
        return True

    def client(self, name=None):
        client = Client(self.pipe, name)
        self.addCleanup(client.close)
        return client

    def stays(self, *args):
        """A process that stays until `end`, and its process id."""
        p = subprocess.Popen(
            [sys.executable, STAYS, *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.end, p)
        return p, int(p.stdout.readline())

    def end(self, p):
        for pipe in (p.stdin, p.stdout):
            pipe.close()
        p.wait(WITHIN)

    def until(self, what, check):
        end = time.monotonic() + WITHIN
        while not check():
            self.assertLess(time.monotonic(), end, "not within %d s: %s" % (WITHIN, what))
            time.sleep(0.05)

    def until_free(self, client, slot):
        self.until("slot %d is free" % slot, lambda: client.slot(slot)["state"] == "free")

    def refused(self, code, call, *args, **members):
        with self.assertRaises(Refused) as got:
            call(*args, **members)
        self.assertEqual(got.exception.code, code)

    def test_hello_and_status_say_who_is_who(self):
        b = self.start("--max", "3", "--ports", "none")
        said = b.status()
        self.assertEqual(b.hello["protocol"], 1)
        self.assertEqual(b.hello["client"], os.getpid())
        self.assertEqual(said["broker"]["pid"], b.hello["pid"])
        self.assertEqual((said["broker"]["max"], said["broker"]["ports"]), (3, ""))
        self.assertIn(
            ("test_broker", os.getpid()), [(c["client"], c["pid"]) for c in said["connections"]]
        )
        self.assertEqual((said["slots"], said["leases"], said["waiting"]), ([], [], 0))

    # ------------------------------------------------------------ leases

    def test_a_lease_is_the_lowest_free_slot_and_its_desktop_is_handed_on(self):
        b = self.start()
        first, second = b.lease(tag="first"), b.lease(tag="second")
        self.assertEqual(
            (first["slot"], first["desktop"], first["port"]), (1, self.prefix + "1", 0)
        )
        self.assertEqual(second["slot"], 2)
        self.assertEqual(
            [
                (x["lease"], x["slot"], x["tag"], x["connected"], x["client"])
                for x in b.status()["leases"]
            ],
            [
                (first["lease"], 1, "first", True, os.getpid()),
                (second["lease"], 2, "second", True, os.getpid()),
            ],
        )
        b.release(first["lease"])
        self.assertEqual(b.slot(1)["state"], "free")
        again = b.lease()
        self.assertEqual(again["desktop"], self.prefix + "1")
        self.assertNotEqual(again["lease"], first["lease"])
        self.assertEqual(len(b.status()["slots"]), 2)  # no desktop was made for it

    def test_a_lease_ends_when_its_connection_closes(self):
        b = self.start()
        other = self.client()
        slot = other.lease(tag="closing")["slot"]
        self.assertEqual(b.slot(slot)["state"], "leased")
        other.close()
        self.until_free(b, slot)

    def test_a_held_process_keeps_the_lease_after_its_connection_has_gone(self):
        b = self.start()
        other = self.client()
        p, pid = self.stays()
        lease = other.lease(tag="held")
        other.hold(lease["lease"], pid)
        other.close()
        self.until("the connection has gone", lambda: not b.status()["leases"][0]["connected"])
        time.sleep(0.6)  # two of the broker's looks at what has ended
        [held] = b.status()["leases"]
        self.assertEqual((held["lease"], held["holds"]), (lease["lease"], [pid]))
        self.end(p)
        self.until_free(b, lease["slot"])

    def test_release_ends_the_lease_only_once_its_held_processes_have_ended(self):
        b = self.start()
        p, pid = self.stays()
        lease = b.lease()
        b.hold(lease["lease"], pid)
        b.release(lease["lease"])
        self.refused("not-yours", b.release, lease["lease"])
        time.sleep(0.6)
        self.assertEqual(b.slot(lease["slot"])["state"], "leased")
        self.end(p)
        self.until_free(b, lease["slot"])

    def test_hold_and_release_refuse_what_is_not_the_connection_s_or_not_there(self):
        b = self.start()
        other = self.client()
        lease = b.lease()["lease"]
        self.refused("not-yours", other.hold, lease, os.getpid())
        self.refused("not-yours", other.release, lease)
        self.refused("no-lease", b.hold, 999999, os.getpid())
        self.refused("no-lease", b.release, 999999)
        self.refused("no-process", b.hold, lease, 4)  # Windows' own, which nobody may open
        p, pid = self.stays()
        self.end(p)  # `p` still has its handle, so no other process gets the number
        self.refused("no-process", b.hold, lease, pid)

    def test_with_every_slot_taken_a_lease_is_refused_or_waits_its_turn(self):
        b = self.start("--max", "1", "--ports", "none")
        taken = b.lease()
        self.refused("full", b.lease)
        self.refused("full", b.lease, port=True)  # the slot is looked for first
        first, second, gone = self.client(), self.client(), self.client()
        for n, c in enumerate((gone, first, second), 1):
            c.post("lease", wait=True, port=c is second)
            self.until("%d wait" % n, lambda n=n: b.status()["waiting"] == n)
        gone.close()
        self.until("the one that closed is dropped", lambda: b.status()["waiting"] == 2)
        time.sleep(0.6)
        self.assertFalse(first.waiting() or second.waiting())
        b.release(taken["lease"])
        got = first.reply()
        self.assertEqual(got["slot"], taken["slot"])
        time.sleep(0.6)
        self.assertFalse(second.waiting())
        first.release(got["lease"])
        self.refused("no-port", second.reply)  # its port is looked for once it has a slot
        self.assertEqual(b.status()["waiting"], 0)
        self.assertEqual(b.lease()["slot"], taken["slot"])

    def test_a_port_is_one_that_no_lease_has_and_nothing_listens_on(self):
        listener, port = self.two_ports()
        b = self.start("--max", "2", "--ports", "%d-%d" % (port, port + 1))
        with listener:
            a = b.lease(port=True)
            self.assertEqual(a["port"], port + 1)
            self.refused("no-port", b.lease, port=True)
            self.assertEqual(len(b.status()["leases"]), 1)  # no slot went with the refusal
            b.release(a["lease"])
        self.assertEqual(b.lease(port=True)["port"], port)

    def two_ports(self):
        """A socket that listens on a port, and that port, with the next one free. They are below
        what Windows lends to others, and above Warden's (lanebase/ports.py)."""
        for port in random.sample(range(8000, 9900, 2), 200):
            with socket.socket() as after:
                listener = socket.socket()
                try:
                    for s, n in ((listener, port), (after, port + 1)):
                        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                        s.bind(("127.0.0.1", n))
                    listener.listen()
                    return listener, port
                except OSError:
                    listener.close()
        self.fail("no two free ports side by side")

    # ------------------------------------------------------------ the lines

    def test_a_request_it_cannot_read_is_answered(self):
        self.start()
        c = self.client()
        c.send(b'not json\n\n{"op":"frob","id":"a-b"}\n{"id":7,"op":"hold"}\n{"id":8}\r\n')
        said = [json.loads(c.line()) for _ in range(4)]
        self.assertEqual([r["ok"] for r in said], [False] * 4)
        self.assertEqual(
            [(r.get("id"), r["error"]) for r in said],
            [
                (None, "bad-request"),
                ("a-b", "unknown-op"),
                (7, "bad-request"),
                (8, "bad-request"),
            ],
        )

    def test_the_id_comes_back_as_it_was_written(self):
        self.start()
        c = self.client()
        for text in ('{"x": [1,  2]}', "1.50", '"\\u00e9"', "null"):
            c.send(('{"id":%s,"op":"hello"}\r\n' % text).encode())
            line = c.line().decode()
            self.assertTrue(json.loads(line)["ok"])
            self.assertRegex(line, r'"id": ?' + re.escape(text) + ",")

    def test_a_line_that_is_too_long_closes_the_connection(self):
        b = self.start()
        c = self.client()
        c.send(b"x" * 65537)
        self.assertEqual(json.loads(c.line())["error"], "too-long")
        self.assertIsNone(c.line())
        self.assertTrue(b.status()["ok"])

    # ------------------------------------------------------------ desktops

    def test_a_desktop_with_a_window_left_on_it_is_not_handed_out(self):
        b = self.start("--max", "2")
        lease = b.lease()
        p, _ = self.stays(lease["desktop"])
        self.assertGreater(b.slot(lease["slot"])["windows"], 0)
        b.release(lease["lease"])
        self.assertEqual(b.slot(lease["slot"])["state"], "dirty")
        self.assertNotEqual(b.lease()["slot"], lease["slot"])
        self.refused("full", b.lease)  # the dirty one is no free one
        self.end(p)
        self.until_free(b, lease["slot"])

    def test_a_new_broker_waits_for_a_desktop_still_in_use(self):
        first = self.start("--max", "1")
        lease = first.lease()
        p, _ = self.stays(lease["desktop"])
        first.ask("stop")
        self.assertIsNone(first.line())
        self.until("the first broker has ended", lambda: not self.serves())
        second = self.start("--max", "1")
        self.assertNotEqual(second.hello["pid"], first.hello["pid"])
        self.assertEqual(second.slot(lease["slot"])["state"], "dirty")
        self.refused("full", second.lease)
        self.end(p)
        self.until_free(second, lease["slot"])


class Command:
    """The command line, and the broker of `Protocol` started and stopped by it."""

    def command(self):
        """What runs the broker, as a list; its arguments come after."""
        raise NotImplementedError

    def serve(self, *options):
        done = self.run_it("start", *options)
        self.assertEqual(done.returncode, 0, done.stderr)

    def stop(self):
        self.run_it("stop", "--pipe", self.pipe)

    def run_it(self, *args):
        return subprocess.run(
            self.command() + list(args),
            capture_output=True,
            text=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
            cwd=os.path.dirname(HERE),  # where the Python one's package is
        )

    def test_start_starts_one_broker_and_a_second_start_finds_it(self):
        first = self.run_it("start", "--pipe", self.pipe, *self.options)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertRegex(first.stdout, r"running at .*, pid \d+")
        second = self.run_it("start", "--pipe", self.pipe, *self.options)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("running at " + self.pipe, second.stdout)
        self.assertNotRegex(second.stdout, r"pid \d")
        serve = self.run_it("--serve", "--pipe", self.pipe, *self.options)
        self.assertEqual(serve.returncode, 3)
        status = self.run_it("status", "--pipe", self.pipe)
        self.assertEqual(status.returncode, 0)
        said = json.loads(status.stdout)
        self.assertTrue(said["ok"])
        self.assertEqual(
            (said["broker"]["pipe"], said["broker"]["prefix"]), (self.pipe, self.prefix)
        )
        self.assertEqual(self.run_it("stop", "--pipe", self.pipe).returncode, 0)
        self.until(
            "the broker has ended",
            lambda: self.run_it("status", "--pipe", self.pipe).returncode == 4,
        )

    def test_status_and_stop_without_a_broker_exit_4(self):
        for verb in ("status", "stop"):
            self.assertEqual(self.run_it(verb, "--pipe", self.pipe).returncode, 4, verb)

    def test_a_mistake_in_the_command_line_exits_2(self):
        # None of these gets as far as a pipe; each names the test's all the same.
        for args in (["--max", "0"], ["--ports", "100-200"], ["--frob"], ["status", "stop"]):
            done = self.run_it("--pipe", self.pipe, *args)
            self.assertEqual(done.returncode, 2, args)


@unittest.skipUnless(sys.platform == "win32", "tbbroker runs on Windows")
class Tbbroker(Command, Protocol, unittest.TestCase):
    """The twinBASIC broker that services/tbbroker has."""

    def command(self):
        return [holder().runnable()]


@unittest.skipUnless(sys.platform == "win32", "the broker serves a pipe of Windows")
class Python(Command, Protocol, unittest.TestCase):
    """The broker of this repository. The tests of the protocol run `--serve` as a process of their
    own, and only the tests of the command `start`, which starts it outside every job."""

    def command(self):
        return [sys.executable, "-W", "always::ResourceWarning", "-m", "broker"]

    def setUp(self):
        super().setUp()
        self.brokers = []

    def popen(self, *options):
        p = subprocess.Popen(
            self.command() + ["--serve", *options],
            cwd=os.path.dirname(HERE),
            stdin=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.brokers.append(p)
        return p

    def serve(self, *options):
        p = self.popen(*options)
        self.until("the broker serves", lambda: self.serves() or p.poll() is not None)
        self.assertIsNone(p.poll())

    def stop(self):
        """End each broker by its protocol, and see that it ended well and noted no fault."""
        if self.serves():
            client = Client(self.pipe)
            client.ask("stop")
            client.close()
        for p in self.brokers:
            try:
                _, said = p.communicate(timeout=WITHIN)
            except subprocess.TimeoutExpired:
                p.kill()
                _, said = p.communicate()
            self.assertEqual((p.returncode, said), (0, ""))
        if os.path.exists(self.options[-1]):
            with open(self.options[-1], encoding="utf-8") as f:
                self.assertNotIn("FAULT", f.read())

    def test_start_takes_the_newest_installed_one_and_outlives_the_job_it_is_run_in(self):
        from lanebase import win

        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        release = os.path.join(folder.name, "0.99.0")
        for name in ("warden", "lanebase", "broker"):
            shutil.copytree(
                os.path.join(os.path.dirname(HERE), name),
                os.path.join(release, name),
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        job = win.JobObject.new(kill_on_close=True)
        self.addCleanup(job.close)
        p = subprocess.Popen(
            self.command() + ["start", "--pipe", self.pipe, *self.options],
            cwd=os.path.dirname(HERE),
            env=dict(os.environ, WARDEN_INSTALLED=folder.name),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=win.SUSPENDED,
        )
        job.add(p)
        win.resume(p)
        out, err = p.communicate(timeout=60)
        self.assertEqual((p.returncode, err), (0, ""))
        process = win.open_process(int(re.search(r"pid (\d+)", out)[1]))
        self.addCleanup(win.close_handle, process)
        job.end()
        time.sleep(0.5)
        self.assertFalse(win.exited(process))
        with self.assertRaises(OSError):  # its current folder is that release's
            os.rename(release, release + "-aside")
        self.stop()
        self.until("it has ended", lambda: win.exited(process))
        os.rename(release, release + "-aside")

    def test_where_wmi_starts_nothing_it_is_started_all_the_same_with_a_warning(self):
        from broker import start

        said, warned = [], []
        with mock.patch.object(start.outside, "python", return_value=(None, "no WMI")):
            options = ["--pipe", self.pipe, *self.options]
            self.assertTrue(start.start(self.pipe, options, False, said.append, warned.append))
        self.assertRegex(said[0], r"running at .*, pid \d+")
        self.assertEqual(warned, ["the broker may end with what started it: no WMI"])

    def test_a_broker_that_ends_at_once_is_said_to(self):
        from broker import start

        p, pid = self.stays()
        self.end(p)
        warned = []
        with mock.patch.object(start, "launch", return_value=(pid, None)):
            self.assertFalse(start.start(self.pipe, [], False, self.fail, warned.append))
        self.assertEqual(warned, ["the broker ended at once; see its log"])

    def test_a_second_one_on_the_pipe_exits_3(self):
        self.start()
        second = self.popen("--pipe", self.pipe, *self.options)
        self.brokers.remove(second)
        _, said = second.communicate(timeout=WITHIN)
        self.assertEqual((second.returncode, said), (3, ""))

    def test_a_client_that_takes_no_reply_is_cut_off_and_holds_up_nobody(self):
        b = self.start()
        c = self.client("x" * 60000)
        for _ in range(5):  # each reply has the name in it: more than the pipe has room for
            c.post("status")
        answered, end = 0, time.monotonic() + WITHIN
        while len(b.status()["connections"]) == 2:
            answered += 1
            self.assertLess(time.monotonic(), end, "it was not cut off")
            time.sleep(0.05)
        self.assertGreater(answered, 5)  # one that waited for the other would answer once

    def test_many_clients_at_once_and_lines_in_pieces(self):
        b = self.start("--ports", "none")
        clients = [self.client() for _ in range(80)]  # more than one wait of Windows' takes
        line = '{"op":"hello","id":%d,"client":"é"}\n'
        pieces = [(line % n).encode() for n in range(len(clients))]
        cut = pieces[0].index(b"\xc3") + 1  # inside a character
        for c, piece in zip(clients, pieces, strict=True):
            c.send(piece[:cut])
        for c, piece in zip(clients, pieces, strict=True):
            c.send(piece[cut:] + b'{"op":"frob"}\n{"op":')
        for n, c in enumerate(clients):
            self.assertEqual(json.loads(c.line())["id"], n)
            self.assertEqual(json.loads(c.line())["error"], "unknown-op")
        said = b.status()["connections"]
        self.assertEqual([c["client"] for c in said].count("é"), len(clients))
