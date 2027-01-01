"""The calls of Windows behind the broker's pool (broker/machine.py, lanebase/desktops.py), on the
real thing. Each desktop made leaves something behind in `dwm.exe` for good: two are made here."""

import os
import random
import socket
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from broker.machine import Machine  # noqa: E402
from broker.pool import Pool  # noqa: E402
from lanebase import desktops  # noqa: E402

STAYS = os.path.join(HERE, "fixtures", "stays.py")
WITHIN = 30.0  # seconds: what is waited for comes in far less, and a full machine is slow


@unittest.skipUnless(sys.platform == "win32", "the broker's desktops are Windows'")
class Real(unittest.TestCase):
    def setUp(self):
        self.machine = Machine()
        self.name = "lanes-machine-%d-%d-" % (os.getpid(), random.randrange(10**6))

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

    def test_a_desktop_is_made_found_and_looked_at(self):
        m = self.machine
        self.assertIsNone(m.open_desktop(self.name))
        made = m.make_desktop(self.name)
        try:
            found = m.open_desktop(self.name)
            self.assertIsNotNone(found)
            self.assertEqual(m.windows(made), 0)
            p, _ = self.stays(self.name)
            self.assertGreater(m.windows(made), 0)
            self.assertEqual(m.windows(made), m.windows(found))  # one desktop, two handles
            desktops.close_desktop(found)
            self.end(p)
            self.until("its windows have gone", lambda: m.windows(made) == 0)
        finally:
            desktops.close_desktop(made)
        # Nobody has it open any more, so it is gone, and what is gone does not pass for empty.
        self.assertIsNone(m.open_desktop(self.name))
        with self.assertRaises(OSError):
            desktops.count_windows(made)
        self.assertEqual(m.windows(made), 1)

    def test_a_desktop_that_cannot_be_made_raises(self):
        with self.assertRaises(OSError) as got:
            self.machine.make_desktop("no\\backslash")
        self.assertTrue(got.exception.winerror)

    def test_a_process_is_watched_by_its_handle(self):
        m = self.machine
        p, pid = self.stays()
        process = m.open(pid)
        self.assertFalse(m.exited(process))
        self.assertIsNone(m.open(pid + 2**32))  # the same low 32 bits
        self.end(p)
        self.until("it is seen to have ended", lambda: m.exited(process))
        m.close(process)
        for nobody in (0, -1, 4):  # 4 is Windows' own, which nobody may open
            self.assertIsNone(m.open(nobody), nobody)

    def test_a_port_with_a_listener_on_any_address_is_not_free(self):
        for host in ("127.0.0.1", "0.0.0.0"):
            with socket.socket() as s:
                s.bind((host, 0))
                s.listen()
                self.assertFalse(self.machine.port_free(s.getsockname()[1]), host)
        # Ports below what Windows lends to others: one of many is free.
        self.assertTrue(any(self.machine.port_free(n) for n in range(8000, 8100)))

    def test_a_pool_on_the_real_machine(self):
        pool = Pool(self.machine, self.name, 1, (8000, 9899))
        lease = pool.take("a", os.getpid(), port=True)
        self.addCleanup(desktops.close_desktop, pool.slots[1].desktop)
        self.assertEqual(lease["desktop"], self.name + "1")
        self.assertIn(lease["port"], range(8000, 9900))
        held, pid = self.stays()
        shown, _ = self.stays(lease["desktop"])
        pool.hold("a", lease["lease"], pid)
        pool.gone("a")
        pool.tick()
        self.assertEqual(pool.status()["slots"][0]["state"], "leased")
        self.end(held)

        def state():
            pool.tick()
            return pool.status()["slots"][0]["state"]

        self.until("the held process has ended", lambda: state() != "leased")
        self.assertEqual(state(), "dirty")
        # A broker that starts now finds the desktop, and that it is in use.
        after = Pool(self.machine, self.name, 1)
        self.addCleanup(desktops.close_desktop, after.slots[1].desktop)
        self.assertEqual(after.slots[1].state, "dirty")
        self.end(shown)
        self.until("the desktop is empty", lambda: state() == "free")
