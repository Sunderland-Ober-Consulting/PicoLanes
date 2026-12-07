"""Tests of the shared services in services/ (spec/shared-services.md). From the python/ folder:

    python -m unittest tests.test_shared_services

The broker's test starts a real tbbroker on a pipe and with desktop names of its own, so it
touches no broker that is running on this machine, and stops it.
"""

import hashlib
import json
import os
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
    return sorted(n for n in os.listdir(SERVICES)
                  if os.path.exists(os.path.join(SERVICES, n, "service.json")))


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
        self.assertIn("tbbroker", names())

    def test_a_definition_that_changes_changes_its_version(self):
        # services/hashes.json says, for each service and each `version` it has had, the
        # hash of its folder. Two projects that pin different releases must never have two
        # things under one `version`: the first declaration would stand, silently.
        with open(os.path.join(SERVICES, "hashes.json"), encoding="utf-8") as f:
            known = json.load(f)
        for name in names():
            version = definition(name)["version"]
            self.assertEqual(
                known.get(name, {}).get(version), digest(name),
                "services/%s changed under the version %r: give it a new `version` in its "
                "service.json and add that version's hash, %s, to services/hashes.json"
                % (name, version, digest(name)))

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
                    json.dump({"project": "t", "job": "shared", "version": "0.10",
                               "services": [filled],
                               "processes": [{"name": "a", "plain": True,
                                              "run": [sys.executable, "-c", "pass"]}]}, f)
                job, problems = jobfile.check(path)
            self.assertEqual([str(p) for p in problems], [])
            self.assertEqual([s["name"] for s in job["services"]], [name])
            # Every file the command names is in the service's own folder.
            for arg in filled["run"][1:]:
                if os.path.isabs(arg):
                    self.assertTrue(os.path.exists(arg), arg)
                    self.assertTrue(os.path.abspath(arg).startswith(here), arg)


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
        return subprocess.run([hold.runnable(), verb, "--pipe", self.pipe], capture_output=True,
                              text=True, timeout=30, stdin=subprocess.DEVNULL)

    def holder(self, *more):
        p = subprocess.Popen([sys.executable, self.hold, "--pipe", self.pipe] + self.options
                             + list(more), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        self.started.append(p)
        return p

    def test_it_starts_a_broker_holds_on_and_leaves_when_asked(self):
        self.assertEqual(self.broker("status").returncode, 4)      # none runs on this pipe
        a = self.holder()
        line = a.stdout.readline()
        self.assertIn('"broker":"ready"', line)                    # the definition's `ready`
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


if __name__ == "__main__":
    unittest.main()
