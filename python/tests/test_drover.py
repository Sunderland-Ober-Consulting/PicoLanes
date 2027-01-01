"""Tests of the drover package. Run from the python/ folder:  python -m unittest discover tests"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

# Where Drover measures a copy's CPU time: by its job object on Windows, from /proc on Linux.
METERED = os.name == "nt" or sys.platform.startswith("linux")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from drover import jobfile, supported  # noqa: E402
from drover.__main__ import main  # noqa: E402
from drover.drive import drive  # noqa: E402
from drover.process import PREFIX, Skip, serve  # noqa: E402

GOOD = [sys.executable, os.path.join(HERE, "fixtures", "good.py"), "--drover"]
SLOTS = [sys.executable, os.path.join(HERE, "fixtures", "slots.py")]


def bad(mode):
    return [sys.executable, os.path.join(HERE, "fixtures", "bad.py"), mode]


def talk(units, run, names, **kw):
    """serve() against in-memory pipes; returns the protocol objects it printed."""
    text = "".join(PREFIX + json.dumps({"run": n, "try": 1}) + "\n" for n in names)
    out = io.BytesIO()
    serve(units, run, stdin=io.BytesIO(text.encode()), stdout=out, **kw)
    return [
        json.loads(line[len(PREFIX) :]) for line in out.getvalue().decode().splitlines() if line
    ]


class WrittenFor(unittest.TestCase):
    def test_a_newer_attribute_says_its_version_and_nothing_else_does(self):
        from drover.process import written_for

        self.assertEqual(written_for([{"name": "a", "wall": 5, "after": ["b"]}]), "0.4")
        timing, idle = {"name": "a", "priority": "timing"}, {"name": "b", "backstop": 2}
        self.assertEqual(written_for([{"name": "c"}, timing]), "0.17")
        self.assertEqual(written_for([timing, idle]), "0.23")
        self.assertEqual(written_for([{"name": "a", "backstop": None}]), "0.4")

    def test_its_table_is_the_text_s(self):
        from drover.process import SINCE

        with open(os.path.join(HERE, "..", "..", "spec", "droverish.md"), encoding="utf-8") as f:
            part = f.read().split("## 3. What a unit says about itself")[1].split("\n## ")[0]
        rows = re.findall(r"(?m)^\| `(\w+)` \|.*?Since version (0\.\d+)\.", part)
        self.assertEqual(dict(rows), SINCE)


class Clean(unittest.TestCase):
    def test_a_tree_with_read_only_files_is_removed(self):
        import stat
        import tempfile

        from drover.clean import remove_tree

        root = tempfile.mkdtemp(prefix="drover-test-")
        os.makedirs(os.path.join(root, "a", "b"))
        for name in ("a/one", "a/b/two"):
            path = os.path.join(root, name)
            with open(path, "w") as f:
                f.write("x")
            os.chmod(path, stat.S_IREAD)
        remove_tree(root)
        self.assertFalse(os.path.exists(root))
        remove_tree(root)  # one that is not there is no error


class Process(unittest.TestCase):
    def test_list_then_results(self):
        def run(name, unit):
            if name == "b":
                raise Skip("later")
            if name == "c":
                return False
            if name == "d":
                raise ValueError("bad")

        got = talk(["a", {"name": "b", "wall": 5}, "c", "d"], run, ["a", "b", "c", "d"])
        self.assertEqual(
            got[0],
            {"units": [{"name": "a"}, {"name": "b", "wall": 5}, {"name": "c"}, {"name": "d"}]},
        )
        # The lowest version that has what it sends (owner, 2026-12-29): an older Drover that can
        # run it does.
        self.assertEqual(got[1], {"listed": True, "v": "0.4"})
        self.assertEqual([g["result"] for g in got[2:]], ["pass", "skip", "fail", "error"])
        self.assertEqual(got[3]["msg"], "later")
        self.assertIn("ValueError: bad", got[5]["msg"])
        self.assertTrue(got[5]["at"].startswith("test_drover.py:"))

    def test_a_name_not_listed_is_an_error(self):
        got = talk(["a"], lambda n, u: None, ["zzz", "a"])
        self.assertEqual(got[2]["result"], "error")
        self.assertEqual(got[3], {"done": "a", "result": "pass"})

    def test_a_name_listed_twice_is_refused(self):
        with self.assertRaises(ValueError):
            talk(["a", "a"], lambda n, u: None, [])
        with self.assertRaises(ValueError):
            talk(["a\tb"], lambda n, u: None, [])
        talk(["test_cli.exe --shard 2", "gen: Domain/reference"], lambda n, u: None, [])

    def test_a_message_that_is_not_text_is_reported_as_its_text(self):
        # With slots, a TypeError in making the line was swallowed by the pool and no `done`
        # came; without, the process died (the review of 0.17.2, SP-5).
        import pathlib

        msgs = {"exc": ValueError("boom"), "path": pathlib.PurePosixPath("/a/b"), "num": 3}

        def run(name, unit):
            return "fail", msgs[name]

        for slots in (1, 2):
            got = talk(list(msgs), run, list(msgs), slots=slots)
            done = {g["done"]: g for g in got[2:]}
            self.assertEqual(
                {n: (d["result"], d["msg"]) for n, d in done.items()},
                {"exc": ("fail", "boom"), "path": ("fail", "/a/b"), "num": ("fail", "3")},
                slots,
            )

    PORTS = (
        "import json, os, socket, sys\n"
        "from drover.process import NoPorts, serve\n"
        "def run(name, unit):\n"
        "    got = unit.ports(3) + unit.ports(1, keep=True)\n"
        "    held = []\n"
        "    for port in got:\n"
        "        held.append(socket.socket()); held[-1].bind(('127.0.0.1', port))\n"
        "    for s in held: s.close()\n"
        "    try: unit.ports(33)\n"
        "    except NoPorts as e: unit.case(str(e))\n"
        "    return 'pass', json.dumps(got)\n"
        "sys.exit(serve(['a', 'b', 'c'], run, slots=int(sys.argv[1])))\n"
    )

    def test_a_unit_asks_for_ports_and_is_answered(self):
        # With one unit at a time the loop of serve() is in the unit that waits for the answer.
        for slots in (1, 3):
            with self.subTest(slots=slots):
                rep = drive(
                    [sys.executable, "-c", self.PORTS, str(slots)], cwd=os.path.dirname(HERE)
                )
                self.assertEqual([r["result"] for r in rep.results], ["pass"] * 3, rep.results)
                got = [json.loads(r["msg"]) for r in rep.results]
                self.assertEqual([len(set(ports)) for ports in got], [4] * 3, got)
                kept = [ports[3] for ports in got]
                self.assertEqual(len(set(kept)), 3, got)  # each for as long as the process runs
                # `try` refuses the line that asks for too many, and the unit is told.
                self.assertEqual(len(rep.errors), 3, rep.errors)
                self.assertIn("a whole number from 1 to 32, not 33", rep.errors[0])
                self.assertIn("not 33", rep.results[0]["cases"][0]["name"])

    def test_a_unit_that_cannot_be_given_ports_is_told_why(self):
        from unittest import mock

        from drover.process import NoPorts, Unit

        for said, why in (
            ("0.40", "this Drover writes 0.40"),
            ("", "does not say its own"),
            ("0.41", "Drover is ending the process"),  # its standard input ends
        ):
            for slots in (1, 2):
                with self.subTest(said=said, slots=slots):
                    with mock.patch.dict(os.environ, DROVER_SPEC=said):
                        got = talk(["a"], lambda n, u: u.ports(2) and None, ["a"], slots=slots)
                    self.assertEqual(got[-1]["result"], "error")
                    self.assertIn("NoPorts: ", got[-1]["msg"])
                    self.assertIn(why, got[-1]["msg"])
        with self.assertRaises(NoPorts):
            Unit("a", 1, None).ports(1)

    def test_a_unit_is_told_when_standard_input_closes_while_it_runs(self):
        # Drover closes it with a unit running only when it ends the process (`leave`,
        # job-file.md section 6h): `unit.leaving` is set, and serve() returns once the unit is
        # done. A unit that ended before the close was not told.
        for slots in (1, 2):
            r, w = os.pipe()
            told = {}

            def run(name, unit):
                if name == "b":
                    os.close(w)  # as Drover does when it ends the process  # noqa: B023
                told[name] = unit.leaving.wait(10)  # noqa: B023
                return None

            os.write(w, b'@drover {"run": "a", "try": 1}\n')
            out = io.BytesIO()
            with os.fdopen(r, "rb") as stdin:
                # `a` is done before `b` is named: it waits for nothing, as `leaving` stays unset.
                def first(name, unit):
                    if name == "a":
                        os.write(w, b'@drover {"run": "b", "try": 1}\n')  # noqa: B023
                        told[name] = unit.leaving.is_set()  # noqa: B023
                        return None
                    return run(name, unit)

                self.assertEqual(serve(["a", "b"], first, stdin=stdin, stdout=out, slots=slots), 0)
            self.assertEqual(told, {"a": False, "b": True}, slots)
            done = [
                json.loads(x[len(b"@drover ") :])
                for x in out.getvalue().split(b"\n")
                if x.startswith(b"@drover ")
            ]
            self.assertEqual([d.get("done") for d in done if "done" in d], ["a", "b"], slots)

    def test_other_lines_are_ignored(self):
        out = io.BytesIO()
        serve(["a"], lambda n, u: None, stdin=io.BytesIO(b"hello\n@drover nope\n"), stdout=out)
        self.assertEqual(len(out.getvalue().splitlines()), 2)

    def test_slots_keep_each_unit_s_output(self):
        def run(name, unit):
            print("hello from", name)

        before = sys.stdout
        got = talk(["a", "b", "c"], run, ["a", "b", "c", "zzz"], slots=3)
        self.assertIs(sys.stdout, before)
        self.assertEqual(got[0]["slots"], 3)
        done = {g["done"]: g for g in got[2:]}
        self.assertEqual(done["zzz"]["result"], "error")
        for n in "abc":
            # With slots, the CPU time of the unit's thread is in `done` by itself.
            self.assertIsInstance(done[n].pop("cpu"), float)
            self.assertEqual(done[n], {"done": n, "result": "pass", "out": "hello from %s\n" % n})
        with self.assertRaises(ValueError):
            talk(["a"], run, [], slots=0)

    def test_slots_report_each_running_unit_s_cpu_time(self):
        from drover import process

        def run(name, unit):
            t0 = time.thread_time()
            if name == "burn":
                while time.thread_time() - t0 < 0.7:
                    pass
            elif name == "own":
                unit.cpu = 5  # a unit whose work is in children keeps the figure itself
                time.sleep(0.7)
            else:
                time.sleep(0.7)

        before, process.REPORT = process.REPORT, 0.2
        try:
            got = talk(["burn", "idle", "own"], run, ["burn", "idle", "own"], slots=3)
        finally:
            process.REPORT = before
        said, ended = {}, set()
        for g in got[2:]:
            if "done" in g:
                ended.add(g["done"])
            if "progress" in g:
                self.assertEqual(sorted(g), ["cpu", "progress"])
                self.assertNotIn(g["progress"], ended)  # no report follows a unit's `done`
                said.setdefault(g["progress"], []).append(g["cpu"])
        done = {g["done"]: g for g in got[2:] if "done" in g}
        self.assertGreaterEqual(len(said["burn"]), 2, got)
        self.assertEqual(said["burn"], sorted(said["burn"]))
        self.assertGreater(done["burn"]["cpu"], 0.6)
        self.assertLess(done["idle"]["cpu"], 0.2)
        self.assertEqual((set(said["own"]), done["own"]["cpu"]), ({5.0}, 5.0))

    @unittest.skipUnless(os.name == "nt", "children's CPU time is counted on Windows only")
    def test_slots_count_a_unit_s_children(self):
        import subprocess

        from drover import process

        burn = [
            sys.executable,
            "-c",
            "import time\nt = time.process_time()\nwhile time.process_time() - t < 0.7: pass\n",
        ]
        # The child of `deep` does nothing itself and starts the one that works.
        deep = [sys.executable, "-c", "import subprocess, sys; subprocess.run(sys.argv[1:])"]

        def run(name, unit):
            if name == "popen":
                unit.popen(burn).wait()
            elif name == "deep":
                unit.popen(deep + burn).wait()
            elif name == "module":
                subprocess.run(burn, check=True)
            else:
                time.sleep(0.7)

        def cpu(children):
            before, process.REPORT = process.REPORT, 0.2
            try:
                names = ["popen", "deep", "module", "idle"]
                got = talk(names, run, names, slots=4, children=children)
            finally:
                process.REPORT = before
            self.assertIs(subprocess.Popen, process._Popen)
            said = [g["cpu"] for g in got if g.get("progress") == "popen"]
            self.assertGreater(max(said), 0.2, got)  # reported as the child runs
            return {g["done"]: g["cpu"] for g in got if "done" in g}

        got = cpu(False)
        self.assertGreater(got["popen"], 0.65)
        self.assertGreater(got["deep"], 0.65)
        self.assertLess(got["module"], 0.3)  # not asked for, not counted
        self.assertLess(got["idle"], 0.3)
        got = cpu(True)
        self.assertGreater(got["module"], 0.65)
        self.assertGreater(got["popen"], 0.65)
        self.assertLess(got["idle"], 0.3)

    def test_a_large_list_comes_in_several_lines(self):
        got = talk(["u%d" % i for i in range(450)], lambda n, u: None, [])
        self.assertEqual([len(g["units"]) for g in got[:-1]], [200, 200, 50])


class Drive(unittest.TestCase):
    def test_a_good_process(self):
        rep = drive(GOOD)
        self.assertEqual(rep.errors, [])
        got = {r["name"]: r["result"] for r in rep.results}
        self.assertEqual(
            got,
            {
                "pass": "pass",
                "fail": "fail",
                "skip": "skip",
                "error": "error",
                "midline": "pass",
                "child-stdin": "pass",
                "cases": "fail",
                "leftover": "pass",
                "attempt": "pass",
            },
        )
        self.assertEqual(rep.exit_code, 0)
        self.assertEqual(rep.not_run, [("declared-skip", "declared skip: needs a device")])
        self.assertEqual(len([r for r in rep.results if r["name"] == "cases"][0]["cases"]), 2)
        self.assertTrue(any("left 1 item" in w for w in rep.warnings), rep.warnings)
        # A hundred calls in a tight loop send the first and the last.
        self.assertEqual(
            [r for r in rep.results if r["name"] == "attempt"][0]["progress"],
            {"done": 100, "of": 100, "lines": 2},
        )
        self.assertFalse(rep.passed)

    def test_output_is_given_to_its_unit(self):
        lines = []
        drive(
            GOOD, only=lambda n: n in ("pass", "midline"), on_line=lambda u, t: lines.append((u, t))
        )
        self.assertIn(("pass", "working on pass"), lines)
        self.assertIn(("midline", "no newline here"), lines)

    def test_list_only(self):
        rep = drive(GOOD, list_only=True)
        self.assertEqual(len(rep.units), 10)
        self.assertEqual(rep.results, [])

    def test_only_and_limit(self):
        rep = drive(GOOD, only=lambda n: n in ("pass", "attempt"))
        self.assertTrue(rep.passed)
        self.assertEqual(len(rep.results), 2)
        rep = drive(GOOD, limit=1)
        self.assertEqual(len(rep.results), 1)

    def test_reverse_order_exposes_a_dependence(self):
        self.assertTrue(drive(bad("order")).passed)
        rep = drive(bad("order"), order="reverse")
        self.assertTrue(rep.ok)
        self.assertEqual(
            [(r["name"], r["result"]) for r in rep.results], [("b", "fail"), ("a", "pass")]
        )

    def expect_error(self, mode, text, **kw):
        rep = drive(bad(mode), **kw)
        self.assertTrue(any(text in e for e in rep.errors), rep.errors)
        return rep

    def test_broken_processes(self):
        self.assertEqual(self.expect_error("exit-early", "before `listed`").exit_code, 3)
        self.expect_error("not-json", "not JSON")
        self.expect_error("twice", "listed twice")
        self.expect_error("wrong-name", "`done` for 'zzz'")
        self.expect_error("bad-result", "`result` is 'ok'")
        self.expect_error("bad-case", "a case needs")
        self.expect_error("midline", "middle of a line")
        rep = self.expect_error("dies", "exited (code 7) during unit a")
        self.assertEqual(rep.not_run, [("b", "the process exited")])

    def test_an_exit_after_a_clean_close_is_an_error_as_in_a_run(self):
        # The review of 0.29.0, DV-4 (the owner, 2026-12-27, "All three, as run"): an exit code
        # other than 0 after a clean close was a warning, where a run makes it an error.
        rep = self.expect_error("exits-after-close", "exited with code 3 after a clean close")
        self.assertEqual(([r["result"] for r in rep.results], rep.exit_code), (["pass"], 3))
        self.assertFalse(rep.ok)

    def test_a_timing_unit_runs_alone_as_in_a_run(self):
        # DV-4 too: a `timing` unit ran beside another, where a run gives it its copy alone.
        rep = drive(bad("timing"))
        self.assertEqual(rep.errors, [])
        self.assertEqual(
            {r["name"]: r["result"] for r in rep.results}, dict.fromkeys("tbc", "pass")
        )

    def test_a_process_may_exit_by_itself_after_a_done(self):
        rep = drive(bad("leaves"))
        self.assertEqual((rep.errors, rep.exit_code), ([], 0))
        self.assertEqual([r["name"] for r in rep.results], ["a"])
        self.assertEqual(rep.not_run, [(n, "the process exited by itself") for n in "bc"])
        self.assertTrue(any("exited by itself" in w for w in rep.warnings), rep.warnings)

    def test_a_hang_and_a_process_that_stays(self):
        rep = self.expect_error("hang", "no `done` within", unit_wall=1.0)
        self.assertEqual(rep.not_run, [("b", "an earlier unit hung")])
        self.expect_error("stays", "did not exit", exit_wall=1.0)

    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_the_nodejs_module_conforms(self):
        fixture = os.path.join(HERE, "..", "..", "node", "test", "fixtures", "good.mjs")
        rep = drive(["node", fixture, "--drover"])
        self.assertEqual(rep.errors, [])
        got = {r["name"]: r["result"] for r in rep.results}
        self.assertEqual(
            got,
            {
                "pass": "pass",
                "fail": "fail",
                "skip": "skip",
                "error": "error",
                "midline": "pass",
                "async": "pass",
                "child-stdin": "pass",
                "cases": "fail",
                "leftover": "pass",
                "unicode-ż": "pass",
            },
        )
        self.assertEqual(
            [r for r in rep.results if r["name"] == "async"][0]["progress"],
            {"done": 50, "of": 50, "lines": 2},
        )
        self.assertEqual(rep.exit_code, 0)

    def test_several_units_at_once(self):
        lines = []
        rep = drive(SLOTS, on_line=lambda u, t: lines.append((u, t)))
        self.assertEqual((rep.errors, rep.warnings), ([], []))
        self.assertEqual((rep.slots, rep.width), (4, 4))
        got = {r["name"]: r for r in rep.results}
        self.assertEqual(sorted(n for n, r in got.items() if r["result"] != "pass"), ["bad"])
        self.assertEqual(got["summary"]["msg"], "most at once: 4")
        self.assertEqual(rep.results[-1]["name"], "summary")
        # Each unit's output came with its result: standard output, standard error and log().
        self.assertEqual(got["c"]["out"], "start of c\nend of c\nlogged by c\n")
        self.assertIn(("c", "end of c"), lines)
        self.assertEqual(got["c"]["cpu"], 0.125)
        # Each has its own time of 0.3 s. That they ran at once is the program's own count,
        # above, and not how long they took: that limit failed on a full machine (2026-12-19).
        self.assertGreater(sum(r["wall"] for r in rep.results), 2.9)

    def test_slots_held_to_one(self):
        rep = drive(SLOTS + ["--only-some"], slots=1, only=lambda n: n in ("a", "b", "summary"))
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.width, 1)
        self.assertEqual(rep.results[-1]["msg"], "most at once: 1")

    def test_a_last_unit_in_any_order(self):
        for order in ("reverse", "shuffle"):
            rep = drive(SLOTS, order=order)
            self.assertEqual(rep.errors, [])
            self.assertEqual(
                (rep.results[-1]["name"], rep.results[-1]["result"]), ("summary", "pass")
            )

    def test_output_nobody_owns(self):
        rep = drive(SLOTS + ["--stray"])
        self.assertEqual(rep.errors, [])
        self.assertTrue(any("belongs to none" in w for w in rep.warnings), rep.warnings)

    def test_tagged_lines(self):
        code = (
            "import sys, json\n"
            "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
            "say({'units': [{'name': 'a'}, {'name': 'b'}], 'slots': 2})\n"
            "say({'listed': True, 'v': '0.1'})\n"
            "sys.stdin.readline(); sys.stdin.readline()\n"
            "say({'log': 'b', 'text': 'from b'}); say({'log': 'a', 'text': 'from a'})\n"
            "say({'log': 'zzz', 'text': 'from nobody'})\n"
            "say({'done': 'b', 'result': 'pass'}); say({'done': 'a', 'result': 'pass'})\n"
            "sys.stdin.read()\n"
        )
        lines = []
        rep = drive([sys.executable, "-c", code], on_line=lambda u, t: lines.append((u, t)))
        self.assertEqual(lines, [("b", "from b"), ("a", "from a")])
        self.assertEqual(len(rep.errors), 1, rep.errors)
        self.assertIn("`log` line for 'zzz'", rep.errors[0])
        self.assertEqual(rep.warnings, [])

    def test_a_unit_that_follows_one_that_did_not_pass_is_not_run(self):
        # As in a run (the owner, 2026-12-27, "Try as run"): up to 0.29.2 `try` ran it once the
        # other had finished, however that ended. A pair that says "ended" needs only the end;
        # "all" waits for the rest however they ended; a declared skip has passed.
        units = [
            {"name": "a"},
            {"name": "b", "after": ["a"]},
            {"name": "c", "after": [{"name": "a", "ended": True}]},
            {"name": "d", "after": ["b"]},
            {"name": "e", "after": "all"},
            {"name": "f", "skip": "not here"},
            {"name": "g", "after": ["f"]},
        ]
        code = (
            "import sys, json\n"
            "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
            "say({'units': %r})\n"
            "say({'listed': True, 'v': '0.1'})\n"
            "for line in sys.stdin:\n"
            "    n = json.loads(line[8:])['run']\n"
            "    say({'done': n, 'result': 'fail' if n == 'a' else 'pass', 'msg': 'a fails'})\n"
            % (units,)
        )
        rep = drive([sys.executable, "-c", code])
        self.assertEqual(rep.errors, [])
        self.assertEqual(
            [(r["name"], r["result"]) for r in rep.results],
            [("a", "fail"), ("c", "pass"), ("g", "pass"), ("e", "pass")],
        )
        self.assertEqual(
            rep.not_run,
            [
                ("f", "declared skip: not here"),
                ("b", "it follows a, which did not pass"),
                ("d", "it follows b, which did not pass"),
            ],
        )
        # A unit --only leaves out counts as passed, as one not selected in a run.
        rep = drive([sys.executable, "-c", code], only=lambda n: n != "a")
        self.assertEqual(
            [r["name"] for r in rep.results if r["result"] == "pass"], ["b", "c", "d", "g", "e"]
        )
        self.assertEqual(rep.not_run, [("f", "declared skip: not here")])

    def test_versions(self):
        def process(listed):
            code = (
                "import sys, json\n"
                "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
                "say({'units': [{'name': 'a'}]}); say(%r)\n"
                "for line in sys.stdin: say({'done': 'a', 'result': 'pass'})\n" % (listed,)
            )
            return [sys.executable, "-c", code]

        self.assertEqual(drive(process({"listed": True, "v": "0.1"})).errors, [])
        self.assertEqual(drive(process({"listed": True, "v": "0.1.7"})).errors, [])
        rep = drive(process({"listed": True}))
        self.assertIn("does not say which version", rep.errors[0])
        rep = drive(process({"listed": True, "v": "0.45"}))
        self.assertIn("update Drover", rep.errors[0])
        # A process is told which version its Drover writes.
        code = (
            "import os; from drover.process import serve; "
            "serve([os.environ['DROVER_SPEC']], lambda n, u: None)"
        )
        rep = drive([sys.executable, "-c", code], cwd=os.path.dirname(HERE))
        self.assertEqual([u["name"] for u in rep.units], ["0.44"])
        # Both versions are spoken: a program written for 0.1 runs unchanged.
        self.assertEqual(drive(process({"listed": True, "v": "0.3"})).errors, [])

    def test_a_command_that_does_not_exist(self):
        rep = drive(["no-such-program-here"])
        self.assertTrue(rep.errors[0].startswith("cannot start"))


class Reader(unittest.TestCase):
    """`droverish.read`, the one reader of a process's lines for `try` and `run`, and the one
    rule for `after` (the review of 0.29.0, SW-1)."""

    def test_each_kind_of_line_is_a_record(self):
        from drover import droverish as d

        self.assertEqual(
            d.read({"units": [{"name": "a"}], "slots": 2}), d.Listing([{"name": "a"}], 2)
        )
        self.assertEqual(
            d.read({"units": {"a": {}}, "slots": 0}),
            d.Listing(
                [], None, ("`units` must be a list", "`slots` must be a whole number, 1 or more: 0")
            ),
        )
        self.assertEqual(d.read({"listed": True, "v": "0.29"}), d.Listed("0.29"))
        self.assertEqual(d.read({"listed": 1}), d.Listed(None, ("`listed` is not true",)))
        self.assertEqual(d.read({"log": "a", "text": "x"}), d.Log("a", "x"))
        self.assertEqual(d.read({"ports": 6, "id": 1, "unit": "a"}), d.Ports(6, 1, "a"))
        self.assertEqual(d.read({"ports": 32, "id": "x"}), d.Ports(32, "x"))
        for wrong in (
            {"ports": 0, "id": 1},
            {"ports": 33, "id": 1},
            {"ports": True, "id": 1},
            {"ports": "6", "id": 1},
            {"ports": 6},
            {"ports": 6, "id": ""},
            {"ports": 6, "id": [1]},
            {"ports": 6, "id": 1, "unit": 3},
        ):
            self.assertEqual(len(d.read(wrong).problems), 1, wrong)
        self.assertIsNone(d.read({"ports": 6, "id": [1]}).id)
        self.assertEqual(
            d.read({"log": "a"}), d.Log("a", None, ("a `log` line for a has no `text`",))
        )
        self.assertEqual(d.read({"progress": "a", "n": 1}), d.Progress("a", 1, None, None))
        self.assertEqual(d.read({"progress": "a", "cpu": 2.5}), d.Progress("a", None, None, 2.5))
        for wrong in (
            {"progress": "a"},
            {"progress": "a", "n": True},
            {"progress": "a", "n": 1, "of": -1},
            {"progress": "a", "of": 3, "cpu": 1},
            {"progress": "a", "n": 1, "cpu": "1"},
        ):
            with self.subTest(wrong=wrong):
                rec = d.read(wrong)
                self.assertIsInstance(rec, d.Progress)
                self.assertEqual(len(rec.problems), 1)
                self.assertTrue(rec.problems[0].startswith("unit a: `"), rec.problems)
        self.assertEqual(
            d.read({"done": "a", "result": "fail", "msg": "m", "at": "x:1", "cpu": 0.5}),
            d.Done("a", "fail", "m", "x:1", [], "", 0.5),
        )
        rec = d.read({"done": "a", "result": "ok", "cases": {}, "out": 3, "cpu": "1"})
        self.assertEqual((rec.result, rec.cases, rec.out, rec.cpu), ("error", [], "", None))
        self.assertEqual(
            rec.problems,
            (
                "`result` is 'ok'; it must be one of pass, fail, skip, error",
                "`cases` must be a list",
                "`out` must be a string",
                "`cpu` must be a number of seconds",
            ),
        )
        self.assertEqual(d.read({"ready": ["a"]}), d.Ready())
        self.assertEqual(
            d.read({"what": 1}),
            d.Unknown({"what": 1}, ('unknown protocol line (ignored): {"what": 1}',)),
        )

    def test_the_after_rule(self):
        from drover.droverish import judge_after, not_listed

        units = {
            "passed": ("s/passed", True, True),
            "failed": ("s/failed", True, False),
            "running": ("s/running", False, False),
        }
        look = units.get
        self.assertEqual(judge_after([], look), "go")
        self.assertEqual(judge_after(["passed"], look), "go")
        self.assertEqual(judge_after(["passed", "running"], look), "wait")
        self.assertEqual(judge_after(["failed"], look), "it follows s/failed, which did not pass")
        self.assertEqual(judge_after([{"name": "failed", "ended": True}], look), "go")
        self.assertEqual(judge_after([{"name": "running", "ended": True}], look), "wait")
        # "ended" in one entry of a name is said of it everywhere it is named, as run had it.
        self.assertEqual(judge_after(["failed", {"name": "failed", "ended": True}], look), "go")
        self.assertEqual(
            judge_after(["nobody"], look),
            "it follows `nobody`, which no process of its namespace listed",
        )
        self.assertEqual(judge_after(["nobody"], look, listing=True), "wait")
        self.assertEqual(
            not_listed([("a", ["b", {"name": "c"}]), ("b", "all"), ("c", ["a"])], {"a", "b"}),
            [("a", "c")],
        )


class JobFile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="drover-test-")
        os.mkdir(os.path.join(self.dir, "sub"))

    def tearDown(self):
        import shutil

        shutil.rmtree(self.dir, ignore_errors=True)

    def check(self, job, **kw):
        path = os.path.join(self.dir, "x.job.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(job if isinstance(job, str) else json.dumps(job))
        return jobfile.check(path, **kw)

    def job(self, *processes, **header):
        base = {"project": "p", "job": "j", "version": "0.1", "processes": list(processes)}
        base.update(header)
        return base

    def errors(self, job, **kw):
        return [str(p) for p in self.check(job, **kw)[1] if p.level == "error"]

    def assertOne(self, errors, text):
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(text, errors[0])

    PY = {"name": "a", "run": [sys.executable, "-V"], "plain": True}

    def test_the_broker_s_service_of_before_is_refused_with_what_to_do(self):
        path = "{root}/../modules/PicoLanes/services/tbbroker/hold.py"
        service = {"name": "tbbroker", "cwd": "/", "run": ["python", path], "version": "x"}
        errors = self.errors(self.job(self.PY, version="0.43", services=[service]))
        self.assertOne(errors, "the shared service `tbbroker` is gone since release 0.44.0")
        # One of that name which is a project's own is none of ours.
        mine = dict(service, cwd="", run=[sys.executable, "tools/broker.py"], ready={"line": "up"})
        self.assertEqual(self.errors(self.job(self.PY, version="0.43", services=[mine])), [])

    def test_a_process_inside_wsl_is_refused_where_drover_is_not_on_windows(self):
        # It was refused there for its folder, which has no drive letter (the owner, 2026-12-29).
        from unittest import mock

        wsl = {"name": "lin", "host": "wsl", "plain": True, "run": ["true"]}
        with mock.patch.object(supported, "place", lambda host=None: supported.LINUX):
            self.assertEqual(
                self.errors(self.job(self.PY, wsl)),
                ["error: process lin.host: a process inside WSL is started from Windows only"],
            )
            self.assertEqual(self.errors(self.job(self.PY)), [])

    def test_artefacts_are_acted_on_but_inside_wsl(self):
        # topics/artefacts.md (the owner, 2026-12-25): kept from 0.27.0, but not inside WSL.
        p = dict(self.PY, artefacts=["*.dmp"])
        job, problems = self.check(self.job(p))
        self.assertEqual([str(x) for x in problems], [])
        self.assertEqual(job.processes[0].unbuilt, [])
        p = dict(p, host="wsl")
        warned = [str(x) for x in self.check(self.job(p))[1] if x.level == "warning"]
        self.assertEqual(len(warned), 1, warned)
        self.assertIn("inside WSL nothing is kept", warned[0])

    def test_leave_on_a_process(self):
        # The seconds a process is given to leave when Drover ends it (job-file.md section 6h;
        # the owner, 2026-12-13: `leave`, 1 to 60, for a process that speaks Droverish).
        p = {"name": "a", "run": [sys.executable, "-V"], "leave": 10}
        self.assertEqual(self.errors(self.job(p, version="0.19")), [])
        self.assertOne(self.errors(self.job(p, version="0.18")), "came with version 0.19")
        for bad in (0, 61, 2.5, True, "10"):
            self.assertOne(
                self.errors(self.job(dict(p, leave=bad), version="0.19")),
                "must be a whole number of seconds, 1 to 60",
            )
        self.assertOne(
            self.errors(self.job(dict(self.PY, leave=5), version="0.19")),
            "applies to a process that speaks Droverish",
        )

    def test_a_port_for_a_process(self):
        # Each copy of a process that says `"port": true` has a port of its own, in
        # DROVER_PORT and as {port} in its `run` and `env` (job-file.md section 6g; the owner,
        # 2026-12-13).
        p = dict(
            self.PY,
            port=True,
            run=[sys.executable, "-c", "pass", "{port}"],
            env={"VICE_PORT": "{port}"},
        )
        self.assertEqual(self.errors(self.job(p, version="0.18")), [])
        self.assertOne(self.errors(self.job(p, version="0.17")), "came with version 0.18")
        bare = dict(self.PY, run=[sys.executable, "-c", "pass", "{port}"])
        self.assertOne(self.errors(self.job(bare, version="0.18")), "{port} names nothing")
        # Not in the header's `env`, which is read before any copy has its port.
        self.assertTrue(
            any(
                "{port} names nothing" in e
                for e in self.errors(self.job(p, version="0.18", env={"ALL": "{port}"}))
            )
        )
        wsl = dict(p, host="wsl", run=["true", "{port}"], env={})
        self.assertTrue(
            any("not to a WSL process" in e for e in self.errors(self.job(wsl, version="0.18")))
        )
        self.assertTrue(self.errors(self.job(self.PY, version="0.18", params={"port": "1"})))

    def test_a_good_file(self):
        job, problems = self.check(
            self.job(
                self.PY,
                {
                    "name": "t",
                    "run": [sys.executable, "t.py", "--cc", "{cc}", "{jobdir}/o", "{{x}}"],
                    "cwd": "sub",
                    "after": ["a", {"name": "u/x", "ended": True}],
                    "defaults": {"needs": ["afd", {"name": "lock", "mode": "shared"}]},
                },
                {"name": "u", "run": [sys.executable], "namespace": "u", "holds": ["dev"]},
                {
                    "name": "last",
                    "run": [sys.executable],
                    "plain": True,
                    "after": "all",
                    "width": [2, 8],
                    "env": {"JOBS": "{n}", "OUT": None},
                },
                params={"cc": "gcc"},
                limits={"cpu": 10, "wall": 20},
                needs=[{"tree": "."}],
                resources=[
                    {"name": "afd", "scope": "machine"},
                    {"name": "lock", "count": 2},
                    {"name": "dev"},
                ],
            )
        )
        self.assertEqual(problems, [])
        t = job.processes[1]
        self.assertEqual(t.command()[3:], ["gcc", os.path.join(self.dir, "<jobdir>") + "/o", "{x}"])
        self.assertEqual(t.cwd, os.path.join(self.dir, "sub"))
        self.assertEqual(t.namespace, "t")
        self.assertEqual(job.processes[3].environment(), {"JOBS": "2", "OUT": None})
        self.assertEqual(job.processes[3].environment(5), {"JOBS": "5", "OUT": None})

    def test_a_parameter_given_by_the_caller(self):
        j = self.job({"name": "a", "run": [sys.executable, "{cc}"]}, params={"cc": None})
        self.assertOne(self.errors(j), "no default and no value")
        job, problems = self.check(j, params={"cc": "clang"})
        self.assertEqual(problems, [])
        self.assertEqual(job.processes[0].command()[1], "clang")
        self.assertOne(self.errors(j, params={"cc": "x", "zz": "1"}), "no such parameter")

    def test_python_is_the_python_drover_runs_under(self):
        # `{python}` is Drover's own `sys.executable`, in a process's command and `env`, the
        # header's `env` and a service's command, so that one job file runs where no `python` is
        # on the PATH, as on a stock Ubuntu (job-file.md section 2a; the review of 0.29.0, DE-7;
        # the owner, 2026-12-28, "Add it, release 0.30").
        a = {"name": "a", "run": ["{python}", "-V"], "plain": True}
        j = self.job(
            dict(a, env={"PY": "{python}"}),
            version="0.30",
            env={"HPY": "{python}"},
            services=[{"name": "s", "run": ["{python}", "-c", "pass"]}],
        )
        job, problems = self.check(j)
        self.assertEqual([str(p) for p in problems if p.level == "error"], [])
        self.assertEqual(job.processes[0].command(), [sys.executable, "-V"])
        self.assertEqual(job.processes[0].environment(), {"PY": sys.executable})
        self.assertEqual(job.env, {"HPY": sys.executable})
        self.assertEqual(job.services[0].run, [sys.executable, "-c", "pass"])
        # It came with version 0.30. In a file that says less it is a mistake, unless the file
        # has a parameter of that name, which stays its own; from 0.30 that name is reserved.
        older = self.job(dict(a, run=[sys.executable, "{python}"]), version="0.29")
        self.assertOne(self.errors(older), "`{python}` came with version 0.30")
        job, problems = self.check(dict(older, params={"python": "py3"}))
        self.assertEqual([str(p) for p in problems if p.level == "error"], [])
        self.assertEqual(job.processes[0].command(), [sys.executable, "py3"])
        self.assertOne(self.errors(self.job(a, version="0.30", params={"python": "x"})), "reserved")
        # A parameter's value may not hold it: only `{root}` and `{jobdir}` (section 2a).
        b = {"name": "b", "run": [sys.executable, "{py}"]}
        p = self.job(b, version="0.30", params={"py": "{python}"})
        self.assertOne(self.errors(p), "{python} names nothing")
        # A process inside WSL cannot start Drover's Python: in its command, or the header's `env`.
        if os.name == "nt" and self.dir[1:2] == ":":
            wsl = {"name": "a", "host": "wsl", "plain": True, "run": ["true"]}
            run = self.job(dict(wsl, run=["{python}", "-V"]), version="0.30")
            self.assertOne([e for e in self.errors(run) if "python" in e], "inside WSL cannot")
            env = self.job(wsl, version="0.30", env={"PY": "{python}"})
            self.assertOne(
                [e for e in self.errors(env) if "python" in e], "the header's `env` says {python}"
            )

    def test_placeholders_in_a_parameters_value(self):
        # `{root}` and `{jobdir}` are replaced inside a parameter's value, a default and one the
        # caller gives alike; any other placeholder there is a mistake, and `{{` `}}` are literal
        # braces; the history key keeps the value as written (job-file.md section 2a; the owner,
        # 2026-12-21).
        j = self.job(
            {"name": "a", "run": [sys.executable, "{exes}", "{t}"]},
            params={"exes": "{jobdir}\\build", "t": "x"},
            version="0.25",
        )
        # It came with version 0.25: a file that says less is refused, where a Drover before it
        # passed the value on as written. A value with neither is no reason to say 0.25.
        older = dict(j, version="0.24")
        self.assertOne(self.errors(older), "came with version 0.25")
        self.assertOne(self.errors(older, params={"exes": "x", "t": "{root}"}), "--param t")
        self.assertEqual(self.errors(older, params={"exes": "x", "t": "{{root}}"}), [])
        jobdir = os.path.join(self.dir, "jd")
        job, problems = self.check(j, jobdir=jobdir)
        self.assertEqual(problems, [])
        self.assertEqual(job.processes[0].command()[1], jobdir + "\\build")
        self.assertEqual(job.params, {"exes": "{jobdir}\\build", "t": "x"})
        job, problems = self.check(j, params={"exes": "{root}\\other", "t": "a{{3}}b"})
        self.assertEqual(problems, [])
        self.assertEqual(job.processes[0].command()[1:], [self.dir + "\\other", "a{3}b"])
        self.assertEqual(job.params, {"exes": "{root}\\other", "t": "a{{3}}b"})
        # A WSL process is given the paths as Linux has them.
        if os.name == "nt" and self.dir[1:2] == ":":
            wsl = dict(j, processes=[{"name": "a", "host": "wsl", "run": ["true", "{exes}"]}])
            job, _ = self.check(wsl, params={"exes": "{root}/b"})
            self.assertEqual(job.processes[0].command()[-1], jobfile.to_wsl(self.dir) + "/b")
        # Another parameter, a name that is nothing, a stray brace: each a mistake, once.
        self.assertOne(self.errors(j, params={"exes": "{t}"}), "{t} names nothing")
        self.assertOne(self.errors(j, params={"t": "{3}"}), "{3} names nothing")
        self.assertOne(self.errors(j, params={"t": "a}b"}), "stray `}`")
        bad = self.job(
            {"name": "a", "run": [sys.executable, "{exes}"]},
            params={"exes": "{jobdr}\\b"},
            version="0.25",
        )
        errors = self.errors(bad)
        self.assertOne(errors, "{jobdr} names nothing")
        self.assertIn("header.params.exes", errors[0])
        self.assertIn("--param t", self.errors(j, params={"t": "{x}"})[0])

    def test_a_key_given_twice_is_refused_and_a_wrapper_that_is_not_there_is_said(self):
        # The review of 0.17.2, SP-6. An `after` could vanish so, and the run still pass (the
        # owner, 2026-12-31, "Make it an error"); an earlier process may make the wrapper.
        twice = json.dumps(self.job(self.PY))[:-1] + ', "job": "again"}'
        _, problems = self.check(twice)
        self.assertEqual([p.level for p in problems], ["error"])
        self.assertIn("gives `job` twice", problems[0].text)
        _, problems = self.check(self.job(dict(self.PY, wrapper=["no-such-program-here"])))
        self.assertEqual([p.level for p in problems], ["warning"])
        self.assertIn("command not found: no-such-program-here", problems[0].text)

    def test_mistakes(self):
        E, J, PY = self.errors, self.job, self.PY
        self.assertOne(E("{nope"), "is not JSON")
        self.assertOne(E(J(PY, version=2)), "as a string")
        self.assertOne(E(J()), "is empty")
        self.assertOne(E(J(PY, colour="red")), "unknown field `colour`")
        self.assertOne(E(J(dict(PY, list=["x"]))), "were dropped")
        self.assertOne(E(J(PY, PY)), "used twice")
        # The review of 0.17.2, SP-9: with no word of where it goes. What is said is right.
        for name, value in (("wall", 10), ("cpu", 5), ("retry", 1), ("expect", 3), ("w", 2)):
            said = E(J(dict(PY, **{name: value})))
            self.assertOne(said, 'goes into `defaults`: "defaults": {"%s": %d}' % (name, value))
            self.assertEqual(E(J(dict(PY, defaults={name: value}))), [])
        self.assertOne(E(J(dict(PY, needs=["r"]))), '"defaults": {"needs": ["r"]}')
        ninja = {"name": "n", "plain": True, "tool": "ninja", "run": 5}
        self.assertOne(E(J(ninja)), "a command as a non-empty list")  # it was a traceback
        self.assertOne(E(J(dict(PY, name="a/b"))), "may not contain")
        self.assertOne(E(J(dict(PY, run=["no-such-program-here"]))), "command not found")
        self.assertOne(E(J(dict(PY, cwd="nowhere"))), "no such folder")
        self.assertOne(E(J(dict(PY, run=[sys.executable, "{zz}"]))), "{zz} names nothing")
        self.assertOne(E(J(dict(PY, run=[sys.executable, "${HOME}"]))), "{HOME} names nothing")
        self.assertOne(E(J(dict(PY, after=["zz"]))), "names no process")
        self.assertOne(E(J(dict(PY, host="mac"))), "`windows` or `wsl`")
        self.assertOne(E(J(dict(PY, namespace="n"))), "does not apply")
        self.assertEqual(E(J(dict(PY, width=[2, 8]))), [])  # DROVER_WIDTH carries it
        self.assertOne(E(J(dict(PY, defaults={"needs": ["afd"]}))), "`afd` is not declared")
        self.assertOne(E(J(PY, resources=[{"name": "r", "scope": "galaxy"}])), "must be one of")
        self.assertOne(E(J(PY, limits={"cpu": 0})), "above 0")
        self.assertOne(E(J(PY, limits={"wall": None})), "came with version 0.33")
        self.assertOne(E(dict(J(PY), version=1)), "as a string")
        self.assertOne(E(dict(J(PY), version="0.45")), "update Drover")
        job = J(PY)
        del job["version"]
        self.assertOne(E(job), "does not say which version")
        self.assertOne(E(J(PY, params={"root": "x"})), "reserved")
        self.assertOne(
            E(J({"name": "t", "run": [sys.executable, "{n}"], "width": [2, 8]})),
            "plain process only",
        )
        # A build is often behind a wrapper, so the command need not be ninja itself.
        ninja = {
            "name": "b",
            "run": [sys.executable, "-C", "build"],
            "plain": True,
            "tool": "ninja",
        }
        self.assertEqual(E(J(ninja)), [])
        self.assertOne(E(J(dict(ninja, tool="make"))), "the only tool")
        self.assertOne(
            E(J(dict(ninja, run=[sys.executable, "-j8"]))), "takes its width from Drover"
        )
        self.assertOne(
            E(J(dict(ninja, width=[2, 8], run=[sys.executable, "{n}"]))), "`width` does not apply"
        )
        self.assertOne(
            E(J({"name": "t", "run": [sys.executable], "tool": "ninja"})), "plain process only"
        )

        def S(sets, version="0.3"):
            return E(J(PY, {"name": "u", "run": [sys.executable]}, version=version, sets=sets))

        self.assertEqual(S({"q": {"only": ["a", "u/x*"], "exclude": ["u/slow"]}}), [])
        self.assertOne(S({"q": {"only": ["a"]}}, "0.2"), "came with version 0.3")
        self.assertOne(S({"q": {"only": ["zz*"]}}), "matches no process and no namespace")
        self.assertOne(S({"q": {}}), "selects nothing")
        self.assertOne(S({"q": {"only": "a", "exclude": ["u/x"]}}), "a list of patterns")
        self.assertOne(S({"q": {"only": ["a"], "also": 1}}), "unknown field `also`")
        self.assertOne(S({"a b": {"only": ["a"]}}), "a set's name")
        self.assertOne(S(["q"]), "an object of names and sets")

        # A checkout held shared, since version 0.6; and what a job holds shared, nothing in it
        # can ask for exclusively.
        def T(need, version="0.6"):
            return E(J(PY, version=version, needs=[need]))

        self.assertEqual(T({"tree": ".", "mode": "shared"}), [])
        self.assertEqual(T({"tree": ".", "mode": "exclusive"}, "0.5"), [])
        self.assertOne(T({"tree": ".", "mode": "shared"}, "0.5"), "came with version 0.6")
        self.assertOne(T({"tree": ".", "mode": "open"}), "`exclusive` or `shared`")
        lock = {"tree": ".", "lock": "build/checkout.lock"}
        self.assertEqual(T(lock, "0.34"), [])
        self.assertOne(T(lock, "0.33"), "came with version 0.34")
        self.assertOne(T(dict(lock, mode="shared"), "0.34"), "would refuse each other")
        for bad, why in (
            ("", "a path from the tree's root"),
            (3, "a path from the tree's root"),
            ("build\\x.lock", "with `/` between"),
            ("C:/x.lock", "with `/` between"),
            ("/x.lock", "inside the tree"),
            ("../x.lock", "inside the tree"),
            ("build/", "inside the tree"),
        ):
            self.assertOne(T(dict(lock, lock=bad), "0.34"), why)

        def G(need, scope="project"):
            return E(
                J(
                    dict(PY, defaults={"needs": [need]}),
                    needs=[{"name": "gen", "mode": "shared"}],
                    resources=[{"name": "gen", "scope": scope}],
                )
            )

        self.assertOne(G("gen"), "held shared by the job")
        self.assertEqual(G({"name": "gen", "mode": "shared"}), [])
        self.assertEqual(G("gen", "job"), [])

        def W(wait, version="0.7"):
            return E(J(PY, version=version, limits={"wait": wait}))

        self.assertEqual(W(600), [])
        self.assertOne(W(600, "0.6"), "came with version 0.7")
        self.assertOne(W(0), "above 0")
        self.assertEqual(W(None), [])  # no wait limit

        # System load came with version 0.11; a file that says an earlier one and asks for it
        # was taken as good (the review of 0.17.2, FA-9), wherever it asked.
        def L(version, where):
            return E(
                J(dict(PY, **where.get("proc", {})), version=version, **where.get("header", {}))
            )

        for where in (
            {"header": {"needs": ["system-load"]}},
            {"proc": {"holds": ["system-load"]}},
            {"proc": {"defaults": {"needs": [{"name": "system-load"}]}}},
        ):
            self.assertEqual(L("0.11", where), [], where)
            self.assertOne(L("0.10", where), "came with version 0.11")
        self.assertOne(E(J(PY, version="0.7", limits={"cpu": None})), "above 0")
        for key in ("judge", "cases"):
            for plain in (True, False):
                job = J({"name": "t", "run": [sys.executable], "plain": plain, key: ["x"]})
                self.assertOne(E(job), "reserved name with no meaning yet")

    def test_a_cycle(self):
        errors = self.errors(
            self.job(dict(self.PY, after=["b"]), dict(self.PY, name="b", after=["a"]))
        )
        self.assertOne(errors, "a cycle: a -> b -> a")

    def test_a_shared_namespace_counts_in_after(self):
        py = [sys.executable]
        errors = self.errors(
            self.job(
                {"name": "x", "run": py, "namespace": "s", "after": ["z"]},
                {"name": "y", "run": py, "namespace": "s"},
                dict(self.PY, name="z", after=["s/unit"]),
            )
        )
        self.assertOne(errors, "a cycle")

    @unittest.skipUnless(sys.platform == "win32", "Windows paths")
    def test_wsl_paths(self):
        self.assertEqual(jobfile.to_wsl("C:\\Users\\x\\y"), "/mnt/c/Users/x/y")
        self.assertIsNone(jobfile.to_wsl("\\\\server\\share\\x"))
        job, problems = self.check(
            self.job(
                {
                    "name": "w",
                    "host": "wsl",
                    "run": ["make", "-C", "{root}"],
                    "plain": True,
                    "cwd": "sub",
                },
                wsl={"distro": "Ubuntu-24.04", "user": "root"},
            )
        )
        self.assertEqual(problems, [])
        p = job.processes[0]
        self.assertTrue(p.command()[2].startswith("/mnt/"), p.command())
        self.assertTrue(p.cwd_host.endswith("/sub"), p.cwd_host)
        # The header's `env` is each host's own: a Linux path for a WSL process.
        job, problems = self.check(
            self.job(
                {"name": "w", "host": "wsl", "run": ["make"], "plain": True},
                dict(self.PY, name="n"),
                env={"R": "{root}/x", "GONE": None},
            )
        )
        self.assertEqual(problems, [])
        w, n = job.processes
        self.assertTrue(w.job_env["R"].startswith("/mnt/"), w.job_env)
        self.assertEqual(n.job_env, {"R": self.dir + "/x", "GONE": None})


class CommandLine(unittest.TestCase):
    def run_main(self, *argv):
        old, sys.stdout = sys.stdout, io.StringIO()
        try:
            code = main(list(argv))
            return code, sys.stdout.getvalue()
        finally:
            sys.stdout = old

    def test_try(self):
        code, out = self.run_main("try", "--only", "pass", "--only", "att*", "--", *GOOD)
        self.assertEqual(code, 0, out)
        self.assertIn("2 of 10 units run: 2 pass", out)
        self.assertIn("Droverish: conforms", out)
        code, out = self.run_main("try", "--", *GOOD)
        self.assertEqual(code, 1, out)
        self.assertIn("arithmetic is off", out)
        code, out = self.run_main("try", "--", *bad("twice"))
        self.assertEqual(code, 2, out)

    def test_check_and_try_from_a_job_file(self):
        d = tempfile.mkdtemp(prefix="drover-test-")
        try:
            path = os.path.join(d, "x.job.json")
            with open(path, "w") as f:
                json.dump(
                    {
                        "project": "p",
                        "job": "j",
                        "version": "0.1",
                        "env": {"A": "{root}"},
                        "processes": [{"name": "t", "run": GOOD}],
                    },
                    f,
                )
            code, out = self.run_main("check", path, "--show")
            self.assertEqual(code, 0, out)
            self.assertIn("good, 1 process", out)
            code, out = self.run_main("try", "--job", path, "--process", "t", "--only", "pass")
            self.assertEqual(code, 0, out)
        finally:
            import shutil

            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class WslTrace:
    """What a test inside the real WSL meets while it runs, written as it goes to a file that is
    kept also when the test is ended at its wall limit, which loses its output: from 20 s on,
    every 10 s, how long a WSL process takes to start and answer, WSL's load and its processes'
    states, and what Drover has said since. In the third release check of 0.30.0 six such tests
    stalled under a WSL load of about 80, and nothing they had met was left (the owner,
    2026-12-28, "Trace WSL first"). `LANES_TEST_TRACE` names the file; by hand it is stderr."""

    FIRST, EVERY, PROBE = 20.0, 10.0, 10.0
    LOOK = "cat /proc/loadavg; ps -eo stat= | cut -c1 | sort | uniq -c | tr -s ' \\n' ' '"

    def __init__(self, said):
        self.said, self.began = said, time.monotonic()
        self.path = os.environ.get("LANES_TEST_TRACE")
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.watch, name="wsl-trace", daemon=True)
        self.thread.start()

    def write(self, text):
        line = "%6.1f s  %s\n" % (time.monotonic() - self.began, text)
        if self.path:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line)
        else:
            sys.stderr.write("wsl-trace: " + line)

    def probe(self):
        began = time.monotonic()
        try:
            done = subprocess.run(
                ["wsl.exe", "-d", "Ubuntu-24.04", "--exec", "sh", "-c", self.LOOK],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=self.PROBE,
            )
        except subprocess.TimeoutExpired:
            return "a WSL process gave no answer within %g s" % self.PROBE
        took = time.monotonic() - began
        return "a WSL process answered in %.1f s: %s" % (took, " ".join(done.stdout.split()))

    def watch(self):
        seen = 0
        if self.done.wait(self.FIRST):
            return
        while True:
            new, seen = self.said[seen:], len(self.said)
            self.write(self.probe())
            for line in new:
                self.write("said: " + line)
            if self.done.wait(self.EVERY):
                return

    def stop(self):
        self.done.set()
        self.thread.join(self.PROBE + 5)
        if time.monotonic() - self.began > self.FIRST:
            self.write("the test is over")


class Run(unittest.TestCase):
    """The runner without Warden: python -m drover run."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="drover-run-test-")
        self.said = []

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_job(self, processes, width=6, **kw):
        from drover.run import run

        header = kw.pop("header", {})
        job = dict({"project": "t", "job": "j", "version": "0.1", "processes": processes}, **header)
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        logs = os.path.join(self.dir, "logs")
        kw.setdefault("warden", False)
        code = run(path, width=width, logs=logs, say=self.said.append, **kw)
        record = None
        if os.path.exists(os.path.join(logs, "result.json")):
            with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
                record = json.load(f)
        return code, record

    def fx(self, mode):
        return [sys.executable, os.path.join(HERE, "fixtures", "runfx.py"), mode]

    def py(self, code):
        return [sys.executable, "-c", code]

    def results(self, record):
        return {u["name"]: u["result"] for u in record["units"]}

    def test_result_json_has_the_members_that_running_md_names_and_no_others(self):
        # spec/running.md section 4 is the contract of result.json (the owner, 2026-12-14,
        # "A: spec/running.md"): each member written has its row there, and each row a member.
        sys.path.insert(0, HERE)
        from mdread import Document

        doc = Document("spec/running.md")

        def members(heading):
            return set(doc.names(heading))

        code, rec = self.run_job(
            [
                {"name": "good", "plain": True, "run": self.py("pass")},
                {"name": "bad", "plain": True, "run": self.py("raise SystemExit(1)")},
                {"name": "later", "plain": True, "run": self.py("pass"), "after": ["bad"]},
            ]
        )
        self.assertEqual(code, 1, self.said)
        self.assertEqual(set(rec), members("The job"))
        self.assertEqual(set(rec["counts"]), {"pass", "fail", "error", "skip"})
        for u in rec["units"]:
            self.assertEqual(set(u), members("A unit"), u["name"])
        self.assertEqual(self.results(rec), {"good": "pass", "bad": "fail", "later": None})

    def test_a_pass_alone_stops_looking_at_units_once_no_copy_has_a_place(self):
        # As under Warden (test_warden.Lanes): counted, not timed (the review of 0.17.2, RU12).
        from unittest import mock

        from drover.run import Runner

        count = mock.patch.object(Runner, "fits", autospec=True, side_effect=Runner.fits)
        with count as seen:
            code, rec = self.run_job([{"name": "p", "copies": 8, "run": self.fx("many")}], width=2)
        self.assertEqual((code, rec["counts"]["pass"]), (0, 300), self.said)
        self.assertLess(seen.call_count, 3000)

    def starts(self, *words, copies=3, secs=1.0):
        """A job of bad.py's `starts`; its code, its record, and how many copies were started."""
        out = os.path.join(self.dir, "starts")
        os.makedirs(out)
        run = bad("starts") + [out, str(secs)] + list(words)
        code, rec = self.run_job([{"name": "p", "copies": copies, "run": run}], width=4)
        return code, rec, len(os.listdir(out))

    def test_after_a_copy_that_failed_at_its_start_no_further_one_is_started(self):
        code, rec, started = self.starts("good", "early")
        self.assertEqual((code, started), (2, 2), self.said)
        self.assertEqual(self.results(rec), {"p/a": "pass", "p/b": "pass", "p/c": "pass"})
        self.assertEqual(
            rec["errors"], ["a further copy of process p exited (code 3) before `listed`"]
        )

    def test_a_further_copy_that_prints_no_list_costs_no_unit(self):
        from unittest import mock

        import drover.run

        with mock.patch.object(drover.run, "LIST_WALL", 4.0):
            code, rec, started = self.starts("good", "mute", secs=7.0)
        self.assertEqual((code, started), (2, 2), self.said)
        self.assertEqual(self.results(rec), {"p/a": "pass", "p/b": "pass", "p/c": "pass"})
        self.assertEqual(rec["errors"], ["a further copy of process p printed no list within 4 s"])

    def test_a_copy_started_since_none_was_left_that_fails_ends_its_process(self):
        code, rec, started = self.starts("once", "early", copies=1)
        self.assertEqual((code, started), (2, 2), self.said)
        self.assertEqual(self.results(rec), {"p/a": "pass", "p/b": None, "p/c": None})
        self.assertEqual(rec["errors"], ["process p exited (code 3) before `listed`"])
        self.assertEqual([p["process"] for p in rec["not_started"]], ["p"])

    def test_a_copy_that_exits_before_listed_costs_no_unit_of_one_that_listed(self):
        # droverish.md section 5 (the review of 0.21.2, DR-3; the owner, 2026-12-19: "Let them
        # finish"): the job fails, and the copy that had listed runs every unit.
        times = os.path.join(self.dir, "times")
        os.mkdir(times)
        code, rec = self.run_job(
            [
                {"name": "p", "copies": 2, "run": self.fx("second")},
                {"name": "other", "plain": True, "run": self.py("import time; time.sleep(3)")},
            ],
            width=4,
            header={"env": {"DROVER_TEST_TIMES": times}},
        )
        self.assertEqual(code, 2, self.said)
        want = dict({"p/s%d" % i: "pass" for i in range(6)}, other="pass")
        self.assertEqual(self.results(rec), want, self.said)
        self.assertEqual(rec["not_started"], [])
        self.assertEqual(len(rec["errors"]), 1, rec["errors"])

    @unittest.skipUnless(sys.platform == "win32", "job objects are of Windows")
    def test_the_cpu_meter_makes_its_structures_once(self):
        # They were made anew at every reading, twice for each unit: a sixth of what Drover
        # spent on a unit of 10 ms. Read twice, the meter makes no new class.
        from lanebase import win

        meter = win.JobObject.new()
        self.addCleanup(meter.close)
        first = win._structures()
        self.assertIsNotNone(meter.seconds())
        self.assertIsNotNone(meter.seconds())
        self.assertIs(win._structures(), first)

    def test_a_unit_is_looked_at_when_what_it_follows_changes_and_not_in_every_pass(self):
        # Every pass worked out again whether each unit that waited could start (RU12). Now a
        # unit is looked at when it is listed and when what it follows ends: about twice.
        from unittest import mock

        from drover.run import Runner

        count = mock.patch.object(
            Runner, "unit_after", autospec=True, side_effect=Runner.unit_after
        )
        with count as seen:
            code, rec = self.run_job([{"name": "p", "copies": 8, "run": self.fx("chain")}], width=4)
        # All passed: each ran after the one it follows, which had passed.
        self.assertEqual((code, rec["counts"]["pass"]), (0, 201), self.said)
        self.assertLess(seen.call_count, 1000)

    def test_a_unit_after_all_is_looked_at_once_the_rest_are_over_and_not_at_each_end(self):
        # The review of 0.21.2, DR-5: each look made the namespace's list, at every unit's end.
        from unittest import mock

        from drover.run import Runner

        looked, after = [], Runner.unit_after

        def count(runner, u):
            looked.append(u.name)
            return after(runner, u)

        with mock.patch.object(Runner, "unit_after", count):
            code, rec = self.run_job([{"name": "p", "copies": 8, "run": self.fx("chain")}], width=4)
        self.assertEqual((code, rec["counts"]["pass"]), (0, 201), self.said)
        self.assertLess(looked.count("last"), 5)

    def test_a_process_that_follows_another_goes_through_its_units_once(self):
        # The review of 0.21.2, DR-5: they were gone through twice in every pass. Counted by the
        # looks at whether a unit is final, about one for each unit at the job's end besides.
        from unittest import mock

        from drover.run import Unit

        looks, final = [], Unit.final.fget

        def count(u):
            looks.append(u.name)
            return final(u)

        with mock.patch.object(Unit, "final", property(count)):
            code, rec = self.run_job(
                [
                    {"name": "p", "copies": 8, "run": self.fx("many")},
                    {"name": "q", "plain": True, "after": ["p"], "run": self.py("pass")},
                ],
                width=4,
            )
        self.assertEqual((code, rec["counts"]["pass"]), (0, 301), self.said)
        self.assertLess(len(looks), 3000)

    def test_a_plain_units_time_counts_from_before_its_process_is_made(self):
        # The process runs from inside the start, and a loaded machine can be slow to return
        # from it: that time is the unit's too (found by a run in which a unit that sleeps
        # 0.3 s was recorded at 0.23 s). Here the return is held back 1.5 s.
        from unittest import mock

        from drover.start import Launcher

        spawn = Launcher._spawn

        def slow(*args, **kw):
            made = spawn(*args, **kw)
            time.sleep(1.5)
            return made

        with mock.patch.object(Launcher, "_spawn", autospec=True, side_effect=slow):
            code, rec = self.run_job(
                [{"name": "nap", "plain": True, "run": self.py("import time; time.sleep(0.5)")}]
            )
        self.assertEqual(code, 0, self.said)
        self.assertGreaterEqual(rec["units"][0]["wall"], 1.5, rec["units"][0])

    def test_each_copy_has_a_port_of_its_own(self):
        # Run alone, Drover picks the ports from the default range (owner, 2026-12-13): a copy
        # has its own in DROVER_PORT, {port} in its `run` and its `env`, and no two copies
        # running at once share one.
        from lanebase import ports

        out = os.path.join(self.dir, "ports")
        os.makedirs(out)
        work = (
            "import os, sys, time\n"
            "sys.path.insert(0, sys.argv[3])\n"
            "from drover.process import serve\n"
            "def work(n, u):\n"
            "    with open(os.path.join(sys.argv[1], n), 'w') as f:\n"
            "        f.write(' '.join([os.environ['DROVER_PORT'], sys.argv[2],\n"
            "                          os.environ['VICE_PORT']]))\n"
            "    time.sleep(0.6)\n"
            "serve(['u%d' % i for i in range(6)], work)\n"
        )
        same = "import os, sys; sys.exit(os.environ['DROVER_PORT'] != sys.argv[1])"
        code, rec = self.run_job(
            [
                {
                    "name": "vice",
                    "copies": 3,
                    "port": True,
                    "run": self.py(work) + [out, "{port}", os.path.dirname(HERE)],
                    "env": {"VICE_PORT": "{port}"},
                },
                {"name": "one", "plain": True, "port": True, "run": self.py(same) + ["{port}"]},
            ],
            header={"version": "0.18"},
        )
        self.assertEqual(code, 0, self.said)
        seen = []
        for name in os.listdir(out):
            with open(os.path.join(out, name)) as f:
                env, arg, mine = f.read().split()
            self.assertEqual(env, arg)
            self.assertEqual(env, mine)
            seen.append(int(env))
        self.assertEqual(len(seen), 6)
        self.assertTrue(all(ports.DEFAULT[0] <= x <= ports.DEFAULT[1] for x in seen), seen)
        self.assertGreaterEqual(len(set(seen)), 2, seen)  # more than one copy ran
        self.assertLessEqual(len(set(seen)), 3, seen)

    def test_a_wrapper_has_its_placeholders_replaced(self):
        # The checker expanded a wrapper's placeholders to look for mistakes and passed on the
        # raw list, which was started as it stood (the review of 0.17.2, FA-2).
        with open(os.path.join(self.dir, "wrap.py"), "w", encoding="utf-8") as f:
            f.write(
                "import subprocess, sys\n"
                "assert sys.argv[1:3] == ['{x}', '3'], sys.argv\n"
                "sys.exit(subprocess.call(sys.argv[3:]))\n"
            )
        code, rec = self.run_job(
            [
                {
                    "name": "t",
                    "plain": True,
                    "width": [3, 3],
                    "wrapper": [sys.executable, "{root}/wrap.py", "{{x}}", "{n}"],
                    "run": self.py("import os; assert os.environ['DROVER_WIDTH'] == '3'"),
                }
            ]
        )
        self.assertEqual((code, self.results(rec)), (0, {"t": "pass"}), self.said)

    def test_a_stop_line_ends_a_run_alone_that_waits_to_begin(self):
        # It was read only once the job began (found with DS-4 of the review of 0.21.2).
        import threading

        from drover.run import Lock

        held, free = threading.Event(), threading.Event()

        def hold():
            lock = Lock("tree:" + os.path.normcase(os.path.realpath(self.dir)))
            lock.take()
            held.set()
            free.wait(6)
            lock.give()

        t = threading.Thread(target=hold)
        t.start()
        held.wait(10)
        r, w = os.pipe()
        os.write(w, b"stop\n")
        try:
            code, rec = self.run_job(
                [{"name": "a", "run": self.py("print('a')"), "plain": True}],
                header={"needs": [{"tree": self.dir}]},
                stop_input=r,
            )
        finally:
            free.set()
            t.join(10)
            os.close(w)  # first: its end lets Drover's reader go
            os.close(r)
        self.assertEqual((code, rec), (5, None), self.said)
        self.assertIn("stopped on request before the job began", self.said[-1])

    def test_drover_s_standard_input_ends_in_drover(self):
        # What Drover starts and forgets to give an input gets an empty one, and not the pipe
        # that is read for `stop` (the owner, 2026-12-30).
        code = (
            "import os, subprocess, sys\n"
            "import drover.__main__ as m\n"
            "def run_job(*a, stop_input=None, **k):\n"
            "    child = 'import sys; print(len(sys.stdin.read()))'\n"
            "    got = subprocess.run([sys.executable, '-c', child], stdout=subprocess.PIPE)\n"
            "    print(int(got.stdout), os.get_inheritable(stop_input), os.read(stop_input, 9))\n"
            "    return 0\n"
            "m.run_job = run_job\n"
            "sys.exit(m.main(['run', 'x.job.json']))\n"
        )
        got = subprocess.run(
            [sys.executable, "-c", code],
            input=b"stop\n",
            stdout=subprocess.PIPE,
            cwd=os.path.dirname(HERE),
            timeout=30,
        )
        self.assertEqual((got.returncode, got.stdout.split()), (0, [b"0", b"False", b"b'stop\\n'"]))

    def test_stop_lines_that_a_job_did_not_take_are_kept_for_the_next(self):
        # A run looks for a Warden anew when the one it found goes before it takes the job.
        import queue

        from drover.arrive import Stops

        r, w = os.pipe()
        try:
            stops, first, second = Stops(r), queue.Queue(), queue.Queue()
            stops.to(first)
            os.write(w, b"stop\n")
            item = first.get(timeout=10)
            first.put(("warden", None, None))
            first.put(item)
            stops.keep(first)
            stops.to(second)
            self.assertEqual(second.get(timeout=10), item)
            self.assertTrue(first.empty() and second.empty())
            os.write(w, b"stop\n")
            self.assertEqual(second.get(timeout=10), item)
        finally:
            os.close(w)
            os.close(r)

    def test_a_run_alone_that_only_waits_is_ended_at_its_wait_limit(self):
        import threading

        from drover.run import Lock

        held, free = threading.Event(), threading.Event()

        def hold():  # another job's hold of the tree: a mutex, owned by a thread
            lock = Lock("tree:" + os.path.normcase(os.path.realpath(self.dir)))
            lock.take()
            held.set()
            free.wait(30)
            lock.give()

        t = threading.Thread(target=hold)
        t.start()
        held.wait(10)
        try:
            code, rec = self.run_job(
                [{"name": "a", "run": self.py("print('a')"), "plain": True}],
                header={"version": "0.7", "limits": {"wait": 1.0}, "needs": [{"tree": self.dir}]},
            )
        finally:
            free.set()
            t.join(10)
        self.assertEqual((code, rec), (4, None), self.said)
        self.assertTrue(
            any(
                "past its wait limit of 1 s" in s and "held by another job" in s for s in self.said
            ),
            self.said,
        )
        # `"wait": null` is no limit: the same wait is sat out, here until the tree is free.
        held.clear(), free.clear()
        t = threading.Thread(target=hold)
        t.start()
        held.wait(10)
        threading.Timer(2.5, free.set).start()
        code, rec = self.run_job(
            [{"name": "a", "run": self.py("print('a')"), "plain": True}],
            header={"version": "0.7", "limits": {"wait": None}, "needs": [{"tree": self.dir}]},
        )
        t.join(10)
        self.assertEqual(code, 0, self.said)
        # With the tree free the same job runs: the clock ends nothing that does not wait.
        code, rec = self.run_job(
            [{"name": "a", "run": self.py("import time; time.sleep(2)"), "plain": True}],
            header={"version": "0.7", "limits": {"wait": 1.0}, "needs": [{"tree": self.dir}]},
        )
        self.assertEqual(code, 0, self.said)

    def test_order_and_a_failed_step(self):
        code, rec = self.run_job(
            [
                {"name": "a", "run": self.py("print('a')"), "plain": True},
                {
                    "name": "bad",
                    "run": self.py("import sys; sys.exit(3)"),
                    "plain": True,
                    "after": ["a"],
                },
                {"name": "c", "run": self.py("print('c')"), "plain": True, "after": ["bad"]},
                {
                    "name": "d",
                    "run": self.py("print('d')"),
                    "plain": True,
                    "after": [{"name": "bad", "ended": True}],
                },
                {"name": "last", "run": self.py("print('last')"), "plain": True, "after": "all"},
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(
            self.results(rec), {"a": "pass", "bad": "fail", "c": None, "d": "pass", "last": "pass"}
        )
        self.assertIn("did not pass", [u for u in rec["units"] if u["name"] == "c"][0]["why"])

    def test_all_pass_is_zero(self):
        code, rec = self.run_job([{"name": "a", "run": self.py("print('a')"), "plain": True}])
        self.assertEqual((code, rec["counts"]["pass"]), (0, 1))
        self.assertFalse(os.path.exists(os.path.join(tempfile.gettempdir(), "drover", "J-none")))

    @unittest.skipUnless(os.name == "nt", "the dialogs are Windows'")
    def test_a_run_shows_no_error_dialogs(self):
        # Drover started with the dialogs on, as from Explorer. No program is refused or crashes
        # here: a failure of this test puts no box on anybody's desktop.
        out = os.path.join(self.dir, "mode")
        code = (
            "import ctypes, sys;"
            "open(sys.argv[1], 'w').write(str(ctypes.windll.kernel32.GetErrorMode()))"
        )
        path = os.path.join(self.dir, "dialogs.json")
        job = {
            "project": "t",
            "job": "dialogs",
            "version": "0.1",
            "processes": [{"name": "a", "plain": True, "run": self.py(code) + [out]}],
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        logs = os.path.join(self.dir, "logs-dialogs")
        got = subprocess.run(
            [sys.executable, "-m", "drover", "run", "--alone", "--logs", logs, path],
            env=dict(os.environ, PYTHONPATH=os.path.dirname(HERE)),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=0x04000000,  # CREATE_DEFAULT_ERROR_MODE: the dialogs on
            timeout=60,
        )
        self.assertEqual(got.returncode, 0, got.stdout)
        with open(out, encoding="utf-8") as f:
            self.assertEqual(int(f.read()) & 3, 3)

    @unittest.skipUnless(os.name == "nt", "mspdbsrv.exe is MSVC's, on Windows")
    def test_every_run_has_an_mspdbsrv_endpoint_of_its_own(self):
        name = "_MSPDBSRV_ENDPOINT_"
        out = os.path.join(self.dir, "seen")

        def seen(env=None, header=None):
            """What a plain process of one run finds in the variable; "" if it has none."""
            code = "import os, sys; open(sys.argv[1], 'w').write(os.environ.get(%r, ''))" % name
            proc = {"name": "a", "run": self.py(code) + [out], "plain": True}
            if env is not None:
                proc["env"] = env
            code, rec = self.run_job([proc], header=header or {})
            self.assertEqual(code, 0, self.said)
            with open(out, encoding="utf-8") as f:
                return f.read()

        # The session's own value is not the job's: Drover sets the variable over it.
        old = os.environ.get(name)
        os.environ[name] = "the-session's"
        try:
            first, second = seen(), seen()
            for v in (first, second):
                # The job's folder by its name. A backslash in the value fails every compile.
                self.assertRegex(v, r"^J-\d{8}-\d{6}-\d+-[0-9a-f]{4}$")
            self.assertNotEqual(first, second)
            # What the job file says stands: in the header, in the process, and a null, which
            # leaves the process with no variable and so with the endpoint all builds share.
            self.assertEqual(seen(header={"env": {name: "the-header's"}}), "the-header's")
            self.assertEqual(seen(env={name: "the-process's"}), "the-process's")
            self.assertEqual(
                seen(env={name: "the-process's"}, header={"env": {name: "h"}}), "the-process's"
            )
            self.assertEqual(seen(env={name: None}), "")
            self.assertEqual(seen(header={"env": {name: None}}), "")
            # Windows' names have no case: a job file that writes it small has named it too.
            self.assertEqual(seen(env={name.lower(): "small"}), "small")
        finally:
            if old is None:
                del os.environ[name]
            else:
                os.environ[name] = old

    def test_a_resource_is_held_by_one_unit_at_a_time(self):
        code, rec = self.run_job(
            [{"name": "p", "run": self.fx("locks")}], header={"resources": [{"name": "one"}]}
        )
        self.assertEqual(code, 0, self.said)
        self.assertEqual(rec["counts"]["pass"], 5)
        # Four units of 0.2 s that may not overlap take at least 0.8 s.
        self.assertGreater(rec["wall"], 0.8)

    def test_a_limit_ends_one_unit_and_the_others_are_run_again(self):
        code, rec = self.run_job([{"name": "p", "run": self.fx("limit")}])
        self.assertEqual(code, 1)
        got = {u["name"]: u for u in rec["units"]}
        self.assertEqual(got["p/hang"]["result"], "error")
        self.assertIn("wall limit of 1 s", got["p/hang"]["msg"])
        self.assertEqual(got["p/beside"]["result"], "pass")
        self.assertEqual(
            (got["p/second-try"]["result"], got["p/second-try"]["flaky"]), ("pass", True)
        )

    STOPPABLE = (
        "import os, sys, time\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from drover.process import serve\n"
        "def work(n, u):\n"
        "    open(os.path.join(sys.argv[2], n), 'w').close()\n"
        "    time.sleep(float(n.split('-')[1]))\n"
        "serve(['a-3', 'b-0.1', 'c-0.1'], work, slots=1)\n"
    )

    def stop_job(self, *lines_after):
        """Run a job of three units, one lane, with lines written to Drover's input once its
        first unit runs, each after the seconds given; its exit code and record. With no lines
        the input ends at once."""
        r, w = os.pipe()
        marks = os.path.join(self.dir, "marks")
        os.makedirs(marks)

        def write():
            end = time.time() + 30
            while not os.path.exists(os.path.join(marks, "a-3")) and time.time() < end:
                time.sleep(0.05)
            for line, after in lines_after:
                time.sleep(after)
                os.write(w, line)

        if not lines_after:
            os.close(w)
            w = None
        writer = threading.Thread(target=write, daemon=True)
        if w is not None:
            writer.start()
        try:
            code, rec = self.run_job(
                [{"name": "p", "run": self.py(self.STOPPABLE) + [os.path.dirname(HERE), marks]}],
                width=1,
                stop_input=r,
            )
        finally:
            if w is not None:
                writer.join(10)
                os.close(w)
            os.close(r)
        return code, rec

    def test_a_stop_on_drover_s_input_lets_what_runs_finish_and_starts_nothing_more(self):
        # The owner, 2026-12-13: a `stop` line on Drover's standard input; exit code 5. Lines
        # that are not `stop` are no stop.
        code, rec = self.stop_job((b"hello\n", 0.1), (b"Stop \n", 0.1))
        self.assertEqual(code, 5, self.said)
        got = {u["name"]: u for u in rec["units"]}
        self.assertEqual(got["p/a-3"]["result"], "pass")
        for name in ("p/b-0.1", "p/c-0.1"):
            self.assertEqual((got[name]["result"], got[name]["why"]), (None, "the job was stopped"))
        self.assertEqual(rec["stopped"], "stopped on request")
        self.assertIn("STOPPED: the job was stopped on request", self.said)

    def test_a_second_stop_ends_the_job_at_once(self):
        start = time.time()
        code, rec = self.stop_job((b"stop\n", 0.1), (b"stop\n", 0.1))
        self.assertEqual(code, 5, self.said)
        self.assertEqual(rec["stopped"], "stopped on request, at once")
        self.assertEqual(rec["counts"]["pass"], 0)  # `a` was ended, not let finish
        self.assertLess(time.time() - start, 15)

    ECHOED = (
        "import os, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from drover.process import serve\n"
        "def work(n, u):\n"
        "    print('said by', n)\n"
        "    mark = os.path.join(sys.argv[2], n)\n"
        "    if n == 'twice' and not os.path.exists(mark):\n"
        "        open(mark, 'w').close()\n"
        "        return 'fail'\n"
        # Braces in `run` are placeholders: doubled, they are braces.
        "serve(['once', {{'name': 'twice', 'retry': 1}}], work)\n"
    )

    def echo_job(self, echo):
        marks = os.path.join(self.dir, "marks")
        os.makedirs(marks, exist_ok=True)
        return self.run_job(
            [
                {"name": "p", "run": self.py(self.ECHOED) + [os.path.dirname(HERE), marks]},
                {"name": "q", "plain": True, "run": self.py("print('a plain line')")},
            ],
            width=1,
            echo=echo,
        )

    def test_echo_says_each_line_of_output_tagged_with_its_unit(self):
        # The owner, 2026-12-13: `--echo`, every line as it comes (job-file.md section 11).
        code, rec = self.echo_job("text")
        self.assertEqual(code, 0, self.said)
        for line in ("[p/once] said by once", "[p/twice] said by twice", "[q] a plain line"):
            self.assertIn(line, self.said)
        self.assertEqual(self.said.count("[p/twice] said by twice"), 2)  # each try's

    def test_echo_json_says_everything_as_json(self):
        # The owner: pure JSON, `say`, `out`, `start`, `done`, and last `end`.
        code, rec = self.echo_job("json")
        self.assertEqual(code, 0)
        got = [json.loads(line) for line in self.said]  # every line is JSON
        self.assertEqual(
            got[-1],
            {"t": "end", "code": 0, "result": os.path.join(self.dir, "logs", "result.json")},
        )
        self.assertTrue(any(g["t"] == "say" and g["text"] == "PASS" for g in got))
        twice = [g for g in got if g.get("unit") == "p/twice"]
        self.assertEqual(
            [(g["t"], g.get("try"), g.get("result"), g.get("again")) for g in twice],
            [
                ("start", 1, None, None),
                ("out", None, None, None),
                ("done", 1, "fail", True),
                ("start", 2, None, None),
                ("out", None, None, None),
                ("done", 2, "pass", False),
            ],
        )
        self.assertEqual(twice[1]["text"], "said by twice")
        self.assertIn({"t": "out", "unit": "q", "text": "a plain line"}, got)
        self.assertTrue(all(isinstance(g["wall"], float) for g in got if g["t"] == "done"))

    def test_echo_json_on_the_command_line_prints_nothing_but_json(self):
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "j",
                    "version": "0.1",
                    "processes": [
                        {"name": "q", "plain": True, "run": self.py("print('a plain line')")}
                    ],
                },
                f,
            )
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE))
        out = subprocess.run(
            [
                sys.executable,
                "-m",
                "drover",
                "run",
                path,
                "--alone",
                "--echo",
                "json",
                "--logs",
                os.path.join(self.dir, "logs"),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            env=env,
            timeout=120,
        ).stdout.decode()
        got = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(got[-1]["t"], "end")
        self.assertEqual(got[-1]["code"], 0)
        self.assertIn({"t": "out", "unit": "q", "text": "a plain line"}, got)

    def test_a_program_that_reads_drover_through_a_pipe_has_each_line_as_it_comes(self):
        # A caller's case (2026-12-13): it waits for the first `start` and then writes
        # `stop`. Up to release 0.19.0 Drover's output to a pipe was buffered in blocks, the
        # `start` came with everything else at the job's end, and the stop came too late.
        path = os.path.join(self.dir, "job.json")
        sleep = [sys.executable, "-c", "import time; time.sleep(3)"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "j",
                    "version": "0.1",
                    "processes": [
                        {"name": "first", "plain": True, "run": sleep},
                        {"name": "second", "plain": True, "run": sleep, "after": ["first"]},
                    ],
                },
                f,
            )
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE))
        env.pop("PYTHONUNBUFFERED", None)
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "drover",
                "run",
                path,
                "--alone",
                "--echo",
                "json",
                "--logs",
                os.path.join(self.dir, "logs"),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        got = []
        try:
            for raw in proc.stdout:
                got.append(json.loads(raw))
                if got[-1]["t"] == "start":
                    try:
                        proc.stdin.write(b"stop\n")
                        proc.stdin.flush()
                    except OSError:  # Drover had gone: the line came too late
                        pass
                    break
            got += [json.loads(raw) for raw in proc.stdout]
            proc.wait(60)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdin.close()
            proc.stdout.close()
        self.assertEqual(proc.returncode, 5, got)
        self.assertEqual([g["unit"] for g in got if g["t"] == "start"], ["first"], got)

    def test_python_m_drover_run_reads_its_own_input_for_stop(self):
        marks = os.path.join(self.dir, "marks")
        os.makedirs(marks)
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "j",
                    "version": "0.1",
                    "processes": [
                        {
                            "name": "p",
                            "run": self.py(self.STOPPABLE) + [os.path.dirname(HERE), marks],
                        }
                    ],
                },
                f,
            )
        env = dict(os.environ, PYTHONPATH=os.path.dirname(HERE))
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "drover",
                "run",
                path,
                "--alone",
                "--width",
                "1",
                "--logs",
                os.path.join(self.dir, "logs"),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
        )
        try:
            end = time.time() + 30
            while not os.path.exists(os.path.join(marks, "a-3")) and time.time() < end:
                time.sleep(0.05)
            proc.stdin.write(b"stop\n")
            proc.stdin.flush()
            out, _ = proc.communicate(timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
        self.assertEqual(proc.returncode, 5, out)
        self.assertIn(b"STOPPED", out)

    def test_an_input_that_ends_is_no_stop(self):
        code, rec = self.stop_job()
        self.assertEqual(code, 0, self.said)
        self.assertEqual(rec["counts"]["pass"], 3)

    def leave_job(self, mode, leave=5, **header):
        """A job of one process of fixtures/leave.py that says `leave`; the folder it writes."""
        out = os.path.join(self.dir, "out")
        os.makedirs(out, exist_ok=True)
        fx = [sys.executable, os.path.join(HERE, "fixtures", "leave.py"), mode, out]
        code, rec = self.run_job(
            [{"name": "p", "run": fx, "leave": leave}],
            width=2,
            header=dict({"version": "0.19"}, **header),
        )
        return code, rec, out

    def noted(self, out, name):
        """What fixtures/leave.py wrote in a file: (text, time) for each line."""
        path = os.path.join(out, name)
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [(x.split()[0], float(x.split()[1])) for x in f.read().splitlines()]

    def test_leave_a_unit_at_its_limit_is_told_and_the_program_cleans_up(self):
        # A process that says `leave` has its standard input closed at its unit's limit, and
        # time to end the unit and run what follows serve() (job-file.md section 6h). Before,
        # its tree was ended at once, and nothing after serve() ran.
        code, rec, out = self.leave_job("heed")
        self.assertEqual(code, 1, self.said)
        u = rec["units"][0]
        self.assertEqual((u["name"], u["result"]), ("p/hang", "error"))
        self.assertIn("wall limit of 1 s", u["msg"])
        self.assertEqual([t for t, _ in self.noted(out, "hang")], ["told"])
        self.assertEqual([t for t, _ in self.noted(out, "cleaned")], ["cleaned"])
        self.assertEqual((rec["errors"], rec["warnings"]), ([], []))
        # Its temporary folder goes once the copy has left (the review of 0.21.2, DR-2).
        self.assertEqual([t for t, _ in self.noted(out, "temp")], ["there"])

    def test_leave_at_the_job_s_end(self):
        # The job's wall limit ends the job: its processes that say `leave` are given it.
        code, rec, out = self.leave_job("job", limits={"wall": 1})
        self.assertEqual(code, 2, self.said)
        self.assertIn("wall limit", rec["stopped"])
        self.assertEqual([t for t, _ in self.noted(out, "cleaned")], ["cleaned"])
        self.assertEqual(rec["warnings"], [])

    def test_leave_what_a_process_prints_as_it_leaves_at_the_job_s_end_is_kept(self):
        # The owner, 2026-12-13: a job ended at once leaves a word of its process's clean-up, in
        # the process's log and in the echo. Before, the job's loop was over and those lines
        # were lost.
        out = os.path.join(self.dir, "out")
        os.makedirs(out)
        fx = [sys.executable, os.path.join(HERE, "fixtures", "leave.py"), "job", out]
        code, rec = self.run_job(
            [{"name": "p", "run": fx, "leave": 5}],
            width=2,
            echo="text",
            header={"version": "0.19", "limits": {"wall": 1}},
        )
        self.assertEqual(code, 2, self.said)
        self.assertEqual([t for t, _ in self.noted(out, "cleaned")], ["cleaned"])
        logs = os.path.join(self.dir, "logs")
        text = ""
        for f in os.listdir(logs):
            if f.startswith("p") and f.endswith(".log"):
                with open(os.path.join(logs, f), encoding="utf-8") as log:
                    text += log.read()
        self.assertIn("cleaning up\n", text)
        self.assertIn("a note on standard error\n", text)
        self.assertIn("[p] cleaning up", self.said)
        self.assertEqual(rec["warnings"], [])

    def test_leave_a_process_that_does_not_is_ended_at_the_end_of_its_time(self):
        start = time.time()
        code, rec, out = self.leave_job("deaf", leave=1)
        self.assertEqual(code, 1, self.said)
        self.assertLess(time.time() - start, 20)
        self.assertEqual(self.noted(out, "cleaned"), [])
        self.assertEqual(len(rec["warnings"]), 1, rec["warnings"])
        self.assertIn("did not leave within 1 s", rec["warnings"][0])

    def test_leave_what_the_units_held_is_held_until_the_copy_has_left(self):
        # Two lanes: `hang` reaches its limit while `beside` runs in the same copy. The copy
        # takes a second more to leave; `beside` is run again only once it has (the owner,
        # 2026-12-13: "Held until it has left").
        code, rec, out = self.leave_job("slots")
        self.assertEqual(code, 1, self.said)
        self.assertEqual(self.results(rec), {"p/hang": "error", "p/beside": "pass"})
        starts = [t for _, t in self.noted(out, "beside")]
        left = [t for _, t in self.noted(out, "cleaned")]
        self.assertEqual(len(starts), 2, starts)
        self.assertGreaterEqual(len(left), 1)
        self.assertGreaterEqual(starts[1], left[0])

    def test_leave_what_a_copy_holds_is_held_when_another_ends_its_process(self):
        # The review of 0.21.2, DR-2: the units of the other copies were put back before those
        # copies were asked to leave, so that what they held, and their folders, went at once.
        out = os.path.join(self.dir, "out")
        os.makedirs(out)
        fx = [sys.executable, os.path.join(HERE, "fixtures", "leave.py"), "second", out]
        gate = (
            "import os, sys, time\n"
            "while not os.path.exists(os.path.join(sys.argv[1], 'running')): time.sleep(0.02)\n"
            "time.sleep(0.2)\n"
            "open(os.path.join(sys.argv[1], 'taker waits'), 'w').close()\n"
        )
        take = (
            "import os, sys, time\n"
            "open(os.path.join(sys.argv[1], 'taker'), 'a').write('start %.3f\\n' % time.time())\n"
        )
        take = take.replace("{", "{{").replace("}", "}}")
        code, rec = self.run_job(
            [
                {"name": "p", "run": fx, "leave": 10, "copies": 2},
                {"name": "gate", "plain": True, "run": self.py(gate) + [out]},
                {
                    "name": "taker",
                    "plain": True,
                    "after": ["gate"],
                    "holds": ["db"],
                    "run": self.py(take) + [out],
                },
            ],
            width=4,
            header={"version": "0.19", "resources": [{"name": "db"}]},
        )
        self.assertEqual(code, 2, self.said)
        self.assertIsNotNone(rec, self.said)
        self.assertEqual(self.results(rec)["taker"], "pass")
        ((_, left),) = self.noted(out, "cleaned")
        ((_, taken),) = self.noted(out, "taker")
        self.assertGreaterEqual(taken, left)
        self.assertEqual([t for t, _ in self.noted(out, "temp")], ["there"])
        self.assertEqual(len(rec["errors"]), 1, rec["errors"])
        self.assertIn("99.0", rec["errors"][0])

    def test_a_process_that_prints_no_list_is_one_error(self):
        # It was three: that it printed none, and twice that it exited, once with no code.
        from unittest import mock

        import drover.run

        with mock.patch.object(drover.run, "LIST_WALL", 1.0):
            code, rec = self.run_job([{"name": "p", "run": self.py("import time; time.sleep(60)")}])
        self.assertEqual(code, 2, self.said)
        self.assertEqual(rec["errors"], ["process p printed no list within 1 s"])

    def test_a_done_read_after_its_process_was_ended_for_a_limit_is_no_fault(self):
        # `nearly` says `done` while Drover ends the process for `hang`'s limit: the line is
        # read after the end, when `nearly` is no longer in flight there and waits to be run
        # again. The end is held for a second here so that the line is surely written first.
        # Before all of the end: once its job object is ended, the process writes nothing more.
        from drover.start import Copy

        ending = os.path.join(self.dir, "ending")
        end, held = Copy.end, []

        def slow(copy):
            if not held:
                held.append(copy.popen.pid)
                open(ending, "w").close()
                time.sleep(1.0)
            end(copy)

        Copy.end = slow
        try:
            code, rec = self.run_job(
                [{"name": "p", "run": self.fx("late")}],
                header={"env": {"DROVER_TEST_ENDING": ending}},
            )
        finally:
            Copy.end = end
        self.assertEqual(len(held), 1)
        self.assertEqual([s for s in self.said if s.startswith("error:")], [])
        self.assertEqual(code, 1)
        got = {u["name"]: u for u in rec["units"]}
        self.assertEqual(got["p/hang"]["result"], "error")
        self.assertEqual(got["p/nearly"]["result"], "pass")

    def test_what_a_unit_wrote_to_standard_error_before_its_done_is_its_own(self):
        # Standard error and standard output are read by two threads: a `done` handled before
        # the end of the reason the unit wrote to standard error lost it from the record, and
        # gave it to the next unit (the review of 0.17.2, RU9; the owner: "A: exact wait").
        code, rec = self.run_job([{"name": "p", "run": self.fx("stderr")}])
        self.assertEqual((code, rec["errors"]), (1, []))
        names = ["err%d" % i for i in range(40)]
        got = {u["name"]: u for u in rec["units"]}
        lost = [n for n in names if "end-of-%s\n" % n not in got["p/" + n]["out"]]
        strayed = [
            n
            for n in names
            if any("end-of-%s\n" % m in got["p/" + n]["out"] for m in names if m != n)
        ]
        self.assertEqual((lost, strayed), ([], []))

    def test_a_plain_process_is_judged_once_both_its_outputs_have_ended(self):
        # Something it started writes to standard error after the process exited: that is
        # part of its output, as long as it comes within HELD_OPEN (the review of 0.17.2, RU9).
        # The process exits only once the one it started is up, so that a slow start-up of
        # that interpreter is not counted in HELD_OPEN.
        late = (
            "import os, subprocess, sys, time\n"
            "up = sys.argv[1]\n"
            "subprocess.Popen([sys.executable, '-c', 'import os, sys, time; "
            'open(sys.argv[1], "w").close(); time.sleep(0.2); '
            'os.write(2, b"the late reason\\\\n")\', up], stdout=subprocess.DEVNULL, '
            "stdin=subprocess.DEVNULL)\n"
            "end = time.time() + 30\n"
            "while not os.path.exists(up) and time.time() < end:\n"
            "    time.sleep(0.01)\n"
            "sys.exit(1)\n"
        )
        up = os.path.join(self.dir, "up")
        code, rec = self.run_job([{"name": "t", "plain": True, "run": self.py(late) + [up]}])
        self.assertEqual(code, 1)
        (u,) = rec["units"]
        self.assertEqual(u["result"], "fail")
        self.assertIn("the late reason", u["out"])

    def test_width_one_runs_one_at_a_time(self):
        t0 = time.perf_counter()
        sleep = self.py("import time; time.sleep(0.4)")
        code, rec = self.run_job([{"name": n, "run": sleep, "plain": True} for n in "abc"], width=1)
        self.assertEqual(code, 0)
        self.assertGreater(time.perf_counter() - t0, 1.2)

    def test_a_plain_process_is_tried_again(self):
        mark = os.path.join(self.dir, "mark")
        once = self.py(
            "import os, sys; seen = os.path.exists(sys.argv[1]); "
            "open(sys.argv[1], 'w').close(); sys.exit(0 if seen else 3)"
        ) + [mark]
        code, rec = self.run_job(
            [
                {"name": "second", "run": once, "plain": True, "defaults": {"retry": 1}},
                {
                    "name": "never",
                    "run": self.py("import sys; sys.exit(3)"),
                    "plain": True,
                    "defaults": {"retry": 1},
                },
            ]
        )
        got = {u["name"]: (u["result"], u["tries"], u["flaky"]) for u in rec["units"]}
        self.assertEqual(
            (code, got), (1, {"second": ("pass", 2, True), "never": ("fail", 2, False)})
        )

    def batch(self, name, body):
        with open(os.path.join(self.dir, name), "w", encoding="ascii") as f:
            f.write("@echo off\n" + body + "\n")

    @unittest.skipUnless(os.name == "nt", "batch files are a Windows matter")
    def test_a_batch_file_is_started_by_its_bare_name(self):
        # As `npx` is `npx.cmd`: found through PATHEXT by the checker and by the run alike, and
        # its arguments reach the program it starts as they were written.
        out = os.path.join(self.dir, "args.json")
        dump = os.path.join(self.dir, "dump.py")
        with open(dump, "w", encoding="utf-8") as f:
            f.write("import json, sys\njson.dump(sys.argv[2:], open(sys.argv[1], 'w'))\n")
        self.batch("echoargs.cmd", '"%s" "%s" "%s" %%*' % (sys.executable, dump, out))
        self.batch("three.bat", "exit /b 3")
        args = [
            "plain",
            "a b",
            "x&y",
            "p|q",
            "<r>",
            "^caret",
            "(paren)",
            "k=v",
            "a,b;c",
            "",
            "C:\\dir with space\\",
            "end\\",
            "--flag",
        ]
        code, rec = self.run_job(
            [
                {"name": "echo", "run": ["echoargs"] + args, "plain": True},
                {"name": "three", "run": ["three"], "plain": True},
            ]
        )
        self.assertEqual(self.results(rec), {"echo": "pass", "three": "fail"}, rec)
        self.assertEqual(code, 1)
        with open(out, encoding="utf-8") as f:
            self.assertEqual(json.load(f), args)

    @unittest.skipUnless(os.name == "nt", "batch files are a Windows matter")
    def test_a_batch_file_is_refused_what_cannot_be_quoted(self):
        from drover import launch

        self.batch("b.cmd", "rem")
        for bad in ("50%", 'say "hi"', "two\nlines"):
            code, rec = self.run_job([{"name": "b", "run": ["b", bad], "plain": True}])
            self.assertEqual((code, rec), (2, None), bad)
            self.assertIn("a batch file cannot be given the argument", "\n".join(self.said))
            with self.assertRaises(OSError):
                launch.args(["b", bad], self.dir)
        # Any other program takes them as before.
        self.assertEqual(launch.args([sys.executable, "50%"], self.dir), [sys.executable, "50%"])
        code, rec = self.run_job(
            [
                {
                    "name": "p",
                    "plain": True,
                    "run": self.py("import sys; sys.exit(sys.argv[1] != '50%')") + ["50%"],
                }
            ]
        )
        self.assertEqual(code, 0, self.said)

    BURN = (
        "import sys, time\n"
        "t = time.process_time()\n"
        "while time.process_time() - t < float(sys.argv[1]): pass\n"
    )

    @unittest.skipUnless(METERED, "CPU time is measured on Windows and Linux only")
    def test_cpu_time_is_measured_for_the_whole_tree(self):
        # The second process does its work in a child; the child's time is the unit's too.
        child = (
            "import subprocess, sys\nsubprocess.run([sys.executable, '-c', sys.argv[1], '0.6'])\n"
        )
        code, rec = self.run_job(
            [
                {"name": "self", "run": self.py(self.BURN) + ["0.6"], "plain": True},
                {"name": "child", "run": self.py(child) + [self.BURN], "plain": True},
                {"name": "idle", "run": self.py("import time; time.sleep(0.6)"), "plain": True},
            ]
        )
        self.assertEqual(code, 0, self.said)
        cpu = {u["name"]: u["cpu"] for u in rec["units"]}
        self.assertGreater(cpu["self"], 0.55)
        self.assertGreater(cpu["child"], 0.55)
        self.assertLess(cpu["idle"], 0.4)
        # Each of the four figures is rounded to three places, so the three units' sum can pass
        # the job's by 0.001 with nothing lost, and 1.359 + 0.001 is less than 1.36 in floats.
        self.assertGreaterEqual(rec["cpu"] + 0.002, sum(cpu.values()))

    def test_the_most_memory_a_plain_process_had_committed_is_in_its_record(self):
        # The parent holds 200 MB while its child takes 100: the largest process is the parent,
        # and both count for the tree, though both have ended when it is read.
        body = (
            "import subprocess, sys\n"
            "held = bytearray(200 << 20)\n"
            "subprocess.run([sys.executable, '-c', 'bytearray(100 << 20)'], check=True)\n"
        )
        code, rec = self.run_job(
            [
                {"name": "a", "run": self.py(body), "plain": True},
            ]
        )
        a = rec["units"][0]
        if os.name != "nt":
            return self.assertEqual((a["peak_process"], a["peak_tree"]), (None, None))
        self.assertEqual(code, 0, self.said)
        self.assertGreater(a["peak_process"], 200 << 20)
        self.assertLess(a["peak_process"], 290 << 20)
        self.assertGreater(a["peak_tree"], 300 << 20)

    @unittest.skipUnless(os.name == "nt", "CPU time is measured on Windows only")
    def test_a_batch_file_s_python_is_counted_where_the_alias_comes_first(self):
        # cmd.exe finds a batch file's `python` on the PATH; the install manager's alias let
        # what it started leave the job object, uncounted (the review of 0.17.2, RU5: 0.6 s
        # measured as about 0.03). Drover puts the interpreter's folder in front of the alias.
        from drover import launch

        alias = shutil.which("python")
        if not alias or not launch._alias(alias):
            self.skipTest("the first `python` on this PATH is no alias of the install manager")
        burn = os.path.join(self.dir, "burn.py")
        child = os.path.join(self.dir, "child.py")
        bat = os.path.join(self.dir, "spawn.cmd")
        with open(burn, "w") as f:
            f.write(self.BURN)
        with open(child, "w") as f:
            f.write(
                "import subprocess, sys\nsubprocess.run([sys.executable, sys.argv[1], '0.6'])\n"
            )
        with open(bat, "w") as f:
            f.write('@python "%~dp0child.py" "%~dp0burn.py"\n')
        code, rec = self.run_job([{"name": "b", "plain": True, "run": [bat]}])
        self.assertEqual(code, 0, self.said)
        self.assertGreater(rec["units"][0]["cpu"], 0.55)
        # Only where the alias comes first: a PATH without it is left as it is.
        plain = {"PATH": os.path.dirname(sys.executable)}
        self.assertIs(launch.python_first(plain), plain)

    def alias(self):
        """The install manager's `python` alias by its full path; the test is skipped without."""
        from drover import launch

        path = os.path.join(
            os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "python.exe"
        )
        if os.name != "nt" or not launch._alias(path):
            self.skipTest("there is no alias of the install manager's `python` here")
        return path

    def test_the_alias_by_its_full_path_is_started_as_its_interpreter(self):
        # Its launcher keeps the interpreter out of every job it is in itself, and what that
        # starts (a trial of 2026-12-20): it was not counted, and outlived the unit. The owner,
        # 2026-12-20: "Both: resolve and recapture".
        alias = self.alias()
        child = (
            "import subprocess, sys\nsubprocess.run([sys.executable, '-c', sys.argv[1], '0.6'])\n"
        )
        code, rec = self.run_job(
            [{"name": "a", "plain": True, "run": [alias, "-c", child, self.BURN]}]
        )
        self.assertEqual(code, 0, self.said)
        self.assertGreater(rec["units"][0]["cpu"], 0.55)

    def test_what_the_alias_starts_inside_a_unit_is_put_back_in_its_job(self):
        # The unit's own code starts the alias, which Drover does not see: what the interpreter
        # starts is put back in the copy's job, and counted from then on. The interpreter
        # itself cannot be (Windows refuses: it is in the launcher's job), and ends with it.
        alias = self.alias()
        inner = (
            "import subprocess, sys, time\n"
            "time.sleep(0.6)\n"
            "subprocess.run([sys.executable, '-c', sys.argv[1], '1.0'])\n"
        )
        outer = "import subprocess, sys\nsubprocess.run(sys.argv[1:], check=True)\n"
        code, rec = self.run_job(
            [{"name": "a", "plain": True, "run": self.py(outer) + [alias, "-c", inner, self.BURN]}]
        )
        self.assertEqual(code, 0, self.said)
        self.assertGreater(rec["units"][0]["cpu"], 0.5)

    def test_a_launcher_a_unit_started_is_ended_with_its_copy(self):
        # The launcher that a process in the job starts is outside it, and Windows will not put
        # it back (a trial of 2026-12-20): it is ended when the copy is, and its interpreter
        # with it. Before, both lived on after the unit was ended at its wall limit.
        from lanebase import win

        alias = self.alias()
        mark = os.path.join(self.dir, "launcher")
        outer = (
            "import subprocess, sys, time\n"
            "p = subprocess.Popen([sys.argv[1], '-c', 'import time; time.sleep(60)'])\n"
            "open(sys.argv[2], 'w').write(str(p.pid))\n"
            "time.sleep(60)\n"
        )
        code, rec = self.run_job(
            [
                {
                    "name": "a",
                    "plain": True,
                    "defaults": {"wall": 2},
                    "run": self.py(outer) + [alias, mark],
                }
            ]
        )
        self.assertEqual(code, 1, self.said)
        self.assertIn("wall limit", rec["units"][0]["msg"])
        with open(mark) as f:
            pid = int(f.read())
        h = win.open_process(pid)
        try:
            end = time.monotonic() + 5
            while h and not win.exited(h) and time.monotonic() < end:
                time.sleep(0.05)
            # Only the launcher, which began before it wrote its mark: a number that is free may
            # be given to another process.
            began = win.process_began(pid)
            alive = (
                bool(h)
                and not win.exited(h)
                and began is not None
                and began <= os.path.getmtime(mark)
            )
            if alive:
                win.end_process(h, 1)
        finally:
            if h:
                win.close_handle(h)
        self.assertFalse(alive, "the launcher outlived its unit")

    @unittest.skipUnless(METERED, "CPU time is measured on Windows and Linux only")
    def test_a_cpu_limit_ends_a_plain_process_that_runs_away(self):
        t0 = time.perf_counter()
        code, rec = self.run_job(
            [
                {
                    "name": "runaway",
                    "run": self.py(self.BURN) + ["60"],
                    "plain": True,
                    "defaults": {"cpu": 0.5, "retry": 1},
                },
                # Waiting uses no CPU time: a limit far below its wall time leaves it alone.
                {
                    "name": "idle",
                    "run": self.py("import time; time.sleep(1.5)"),
                    "plain": True,
                    "defaults": {"cpu": 0.5},
                },
            ]
        )
        self.assertLess(time.perf_counter() - t0, 20)
        got = {u["name"]: u for u in rec["units"]}
        self.assertEqual(
            (code, got["runaway"]["result"], got["idle"]["result"]), (1, "error", "pass"), self.said
        )
        self.assertIn("CPU limit of 0.5 s", got["runaway"]["msg"])
        self.assertEqual(got["runaway"]["tries"], 1)  # a limit is final: no second try
        self.assertGreater(got["runaway"]["cpu"], 0.5)

    WIDE = (
        "import subprocess, sys\n"
        "ps = [subprocess.Popen([sys.executable, '-c', sys.argv[1], '60'])"
        " for i in range(8)]\n"
        "sys.exit(max(p.wait() for p in ps))\n"
    )

    def looks(self, used):
        """Have each wait of Drover's loop noted beside the longest it may be: until the soonest
        that a limit of 2 s could be reached, every processor burning, by `used(runner)`, the CPU
        time before the wait was chosen. How far past the limit a tree comes is not looked at: it
        is how late the loop wakes, times eight processes, and on a full machine that was 3.97 s
        where 3.5 s were allowed (the release check of 0.24.1)."""
        from unittest import mock

        import lanebase
        from drover.run import Runner

        waits, deadline = [], Runner._next_deadline

        def noted(runner):
            before = used(runner)
            wait = deadline(runner)
            if before is not None:
                waits.append((wait, max(0.05, (2 - before) / lanebase.PROCESSORS) + 0.001))
            return wait

        patch = mock.patch.object(Runner, "_next_deadline", noted)
        patch.start()
        self.addCleanup(patch.stop)
        return waits

    def soon_enough(self, waits):
        self.assertTrue(waits)
        self.assertEqual([w for w in waits if w[0] > w[1]], [])

    @unittest.skipUnless(METERED, "CPU time is measured on Windows and Linux only")
    def test_a_unit_of_one_lane_on_eight_processors_is_ended_near_its_cpu_limit(self):
        # Drover looked when the limit could be reached at one processor, and by then such a
        # unit had used several times its limit.
        def used(runner):
            return next((runner.cpu.used(u) for u in runner.flight.values()), None)

        waits = self.looks(used)
        code, rec = self.run_job(
            [
                {
                    "name": "wide",
                    "run": self.py(self.WIDE) + [self.BURN],
                    "plain": True,
                    "defaults": {"cpu": 2},
                }
            ]
        )
        u = rec["units"][0]
        self.assertEqual((code, u["result"]), (1, "error"), self.said)
        self.assertIn("CPU limit of 2 s and was ended", u["msg"])
        self.soon_enough(waits)

    @unittest.skipUnless(METERED, "CPU time is measured on Windows and Linux only")
    def test_the_job_s_cpu_limit_is_reached_near_it_by_a_wide_unit(self):
        waits = self.looks(lambda runner: runner.cpu.total())
        code, rec = self.run_job(
            [{"name": "wide", "run": self.py(self.WIDE) + [self.BURN], "plain": True}],
            header={"limits": {"cpu": 2}},
        )
        self.assertEqual((code, rec["stopped"]), (2, "the job reached its CPU limit of 2 s"))
        self.soon_enough(waits)

    @unittest.skipUnless(METERED, "CPU time is measured on Windows and Linux only")
    def test_a_unit_that_ends_over_its_cpu_limit_is_an_error(self):
        # Four children at once pass the limit well inside one reading and then end by
        # themselves. Caught or not, the result is the same.
        many = (
            "import subprocess, sys\n"
            "ps = [subprocess.Popen([sys.executable, '-c', sys.argv[1], '0.3'])"
            " for i in range(4)]\n"
            "sys.exit(max(p.wait() for p in ps))\n"
        )
        code, rec = self.run_job(
            [
                {
                    "name": "wide",
                    "run": self.py(many) + [self.BURN],
                    "plain": True,
                    "defaults": {"cpu": 0.8},
                }
            ]
        )
        u = rec["units"][0]
        self.assertEqual((code, u["result"]), (1, "error"), self.said)
        self.assertIn("CPU limit of 0.8 s", u["msg"])

    @unittest.skipUnless(METERED, "CPU time is measured on Windows and Linux only")
    def test_a_cpu_limit_in_a_process_that_speaks_droverish(self):
        for mode in ("cpu", "cpu-slots"):
            # One unit at a time, Drover measures the unit; several at once, the process
            # reports it. Either way the runaway is ended and the other unit is not failed.
            code, rec = self.run_job([{"name": "p", "run": self.fx(mode)}])
            got = {u["name"]: u for u in rec["units"]}
            self.assertEqual(
                (code, got["p/runaway"]["result"], got["p/idle"]["result"]),
                (1, "error", "pass"),
                (mode, self.said),
            )
            self.assertIn("CPU limit of 0.5 s", got["p/runaway"]["msg"])
            self.assertLess(got["p/idle"]["cpu"], 0.4)
            self.assertFalse(rec["warnings"], rec["warnings"])

    @unittest.skipUnless(METERED, "CPU time is measured on Windows and Linux only")
    def test_the_job_s_cpu_limit_ends_the_job(self):
        code, rec = self.run_job(
            [{"name": n, "run": self.py(self.BURN) + ["60"], "plain": True} for n in "ab"],
            header={"limits": {"cpu": 1}},
        )
        self.assertEqual((code, rec["stopped"]), (2, "the job reached its CPU limit of 1 s"))
        self.assertGreater(rec["cpu"], 1)
        # Enforced, and not said otherwise: on Linux it warned of Windows only (the review of
        # 0.29.0, DV-6, SW-5, LX-10).
        self.assertFalse([w for w in rec["warnings"] if "not enforced" in w], rec["warnings"])

    @unittest.skipUnless(sys.platform == "win32", "job objects are Windows'")
    def test_a_process_that_no_job_object_takes_is_said_to_be_outside_the_cpu_limit(self):
        from unittest import mock

        from drover import cpu

        with mock.patch.object(cpu.Meter, "add", return_value=False):
            code, rec = self.run_job(
                [{"name": "a", "run": self.py("print('a')"), "plain": True}],
                header={"limits": {"cpu": 60}},
            )
        self.assertEqual((code, rec["cpu"]), (0, None), self.said)
        self.assertEqual(
            rec["warnings"],
            ["`limits.cpu` does not count process a: CPU time could not be measured"],
        )

    def test_only(self):
        code, rec = self.run_job(
            [
                {"name": "a", "run": self.py("print('a')"), "plain": True},
                {"name": "b", "run": self.py("print('b')"), "plain": True, "after": ["a"]},
                {"name": "c", "run": self.py("print('c')"), "plain": True},
            ],
            only=["b"],
        )
        self.assertEqual(code, 0, self.said)
        self.assertEqual(self.results(rec), {"a": "pass", "b": "pass", "c": None})

    @unittest.skipUnless(os.name == "nt", "the search is Windows' CreateProcess's")
    def test_a_program_named_with_a_folder_is_the_one_in_the_process_s_folder(self):
        # The job's sub\t.exe fails; another sub\t.exe stands where Drover was started, and
        # passes. That one ran, and the job passed.
        system = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        elsewhere = os.path.join(self.dir, "elsewhere")
        for folder, exe in ((self.dir, "where.exe"), (elsewhere, "whoami.exe")):
            os.makedirs(os.path.join(folder, "sub"))
            shutil.copy(os.path.join(system, exe), os.path.join(folder, "sub", "t.exe"))
        here = os.getcwd()
        os.chdir(elsewhere)
        self.addCleanup(os.chdir, here)
        code, rec = self.run_job([{"name": "u", "plain": True, "run": ["sub\\t.exe"]}])
        self.assertEqual((code, rec["units"][0]["result"]), (1, "fail"), self.said)

    def test_a_unit_s_attributes_are_read_as_the_text_says_or_it_is_not_run(self):
        # Each was taken as something else, or ended Drover with a traceback (the review of
        # 0.17.2, SP-3): a limit as text was no limit, a string of needs three resources.
        lists = (
            "import json, sys\n"
            "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
            "say(dict(units=json.load(open(sys.argv[1]))))\n"
            "say(dict(listed=True, v='0.1'))\n"
            "for line in sys.stdin:\n"
            "    m = json.loads(line[8:])\n"
            "    if 'run' in m: say(dict(done=m['run'], result='fail'))\n"
        )

        def listing(units):
            # In a file: a brace in `run` is a placeholder.
            path = os.path.join(self.dir, "units.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps(units).replace("Infinity", "1e999"))
            return path

        for entry, words in (
            ({"wall": "1"}, "`wall` is a number of seconds"),
            ({"needs": "afd"}, "`needs` is a list"),
            ({"after": "x"}, "`after` is"),
            ({"retry": "2"}, "`retry` is a whole number"),
            ({"w": 1.5}, "`w` is a whole number"),
            ({"expect": float("inf")}, "`expect` is a number"),
            ({"needs": ["nobody-declared-it"]}, "is not declared in the job file"),
            ({"needs": [{"tree": "."}]}, "a tree is held for the whole job"),
        ):
            units = [dict({"name": "u"}, **entry), {"name": "ok"}]
            code, rec = self.run_job([{"name": "t", "run": self.py(lists) + [listing(units)]}])
            self.assertEqual(code, 2, (entry, self.said))
            self.assertTrue(any(words in e for e in rec["errors"]), (entry, rec["errors"]))
            got = {u["name"]: u for u in rec["units"]}
            self.assertEqual((got["t/u"]["result"], got["t/ok"]["result"]), (None, "fail"), entry)
            self.assertIn("its attributes are wrong", got["t/u"]["why"])
        # A unit listed twice is a mistake too.
        code, rec = self.run_job(
            [{"name": "t", "run": self.py(lists) + [listing([{"name": "u"}, {"name": "u"}])]}]
        )
        self.assertEqual((code, rec["errors"]), (2, ["process t listed `u` twice"]), self.said)

    def test_the_checker_reads_defaults_and_locks_as_the_runner_does(self):
        from drover import jobfile

        base = {"project": "t", "job": "j", "version": "0.1"}
        for process, words in (
            ({"defaults": {"wall": "1"}}, "`wall` is a number of seconds"),
            ({"defaults": {"retry": -1}}, "`retry` is a whole number"),
            ({"holds": [{"tree": "."}]}, "a process or a unit cannot hold one"),
            ({"defaults": {"needs": [{"tree": "."}]}}, "a process or a unit cannot hold one"),
            ({"holds": [{"name": "r", "wait": False}]}, "`wait` is for what the job holds"),
        ):
            job = dict(
                base,
                resources=[{"name": "r"}],
                processes=[
                    dict(
                        {"name": "p", "plain": True, "run": [sys.executable, "-c", "pass"]},
                        **process,
                    )
                ],
            )
            path = os.path.join(self.dir, "job.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(job, f)
            _, problems = jobfile.check(path)
            self.assertTrue(any(words in str(p) for p in problems), (process, problems))

    def test_there_is_no_known_to_stand_for_a_declaration(self):
        # It stood for a list in Warden that was never built, and the lock was dropped.
        from drover.__main__ import main

        with self.assertRaises(SystemExit):
            main(["check", os.path.join(self.dir, "job.json"), "--known", "dev"])

    def test_a_fault_inside_drover_is_broken_and_not_a_failed_test(self):
        import drover.run

        keep = drover.run.Runner._limits
        drover.run.Runner._limits = lambda runner: 1 / 0
        self.addCleanup(setattr, drover.run.Runner, "_limits", keep)
        code, rec = self.run_job([{"name": "u", "plain": True, "run": self.py("pass")}])
        self.assertEqual(code, 2, self.said)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "logs", "drover-fault.txt")))
        self.assertIn("BROKEN: Drover itself failed", self.said[-1])

    @unittest.skipUnless(os.name == "nt", "Windows matches a variable's name without case")
    def test_a_variable_named_in_another_case_is_set_and_removed(self):
        # A process has Drover's environment with the job's `env` over it (spec/job-file.md
        # section 7). `null` for `Lanesprobe` left `LANESPROBE` there, and `Path` was a second
        # variable beside `PATH` (the review of 0.17.2, PL-7).
        out = os.path.join(self.dir, "env.json")
        os.environ["LANESPROBE"], os.environ["LANESKEPT"] = "drover's", "inherited"
        self.addCleanup(os.environ.pop, "LANESPROBE", None)
        self.addCleanup(os.environ.pop, "LANESKEPT", None)
        show = (
            "import json, os, sys\n"
            "names = ('LANESPROBE', 'LANESKEPT', 'LANESSET')\n"
            "keys = [k for k in os.environ if k.upper() in names]\n"
            "json.dump(dict((k, os.environ[k]) for k in keys), open(sys.argv[1], 'w'))\n"
        )
        code, rec = self.run_job(
            [
                {
                    "name": "u",
                    "plain": True,
                    "run": self.py(show) + [out],
                    "env": {"Lanesprobe": None, "lanesset": "two"},
                }
            ],
            header={"env": {"LanesSet": "one"}},
        )
        self.assertEqual(code, 0, self.said)
        with open(out, encoding="utf-8") as f:
            got = {k.upper(): v for k, v in json.load(f).items()}
        self.assertEqual(got, {"LANESKEPT": "inherited", "LANESSET": "two"})

    @unittest.skipUnless(os.name == "nt", "the search is Windows' CreateProcess's")
    def test_a_bare_name_is_found_through_the_job_s_path(self):
        # A `python` in a folder that the job's PATH names first is the one that runs: before,
        # it was always Drover's own interpreter, which CreateProcess looks for first.
        from drover import launch

        folder = os.path.join(self.dir, "own")
        os.makedirs(folder)
        # A program, not a batch file, which was found through the PATH already: Windows' own
        # `where`, which fails when it is given `-c pass`.
        shutil.copy(
            os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "where.exe"),
            os.path.join(folder, "python.exe"),
        )
        code, rec = self.run_job(
            [
                {
                    "name": "u",
                    "plain": True,
                    "run": ["python", "-c", "pass"],
                    "env": {"PATH": folder + os.pathsep + os.environ["PATH"]},
                }
            ]
        )
        self.assertEqual((code, rec["units"][0]["result"]), (1, "fail"), self.said)
        # The install manager's alias is started as the interpreter it stands for, so that
        # what that starts stays in the job object.
        alias = shutil.which("python")
        if alias and launch._alias(alias):
            real = launch.interpreter(alias)
            self.assertNotEqual(real.lower(), alias.lower())
            self.assertFalse(launch._alias(real))
            self.assertTrue(os.path.isfile(real))
        self.assertEqual(launch.interpreter(sys.executable), sys.executable)

    def test_a_wall_limit_is_kept_while_the_unit_prints(self):
        # A unit that prints for longer than its limit, and one that prints much and then
        # sleeps past it: the loop read all that was said before it looked at the limits.
        flood = (
            "import sys, time\nend = time.time() + 30\nwhile time.time() < end: print('x' * 60)\n"
        )
        burst = "import time\nfor i in range(50000): print('x' * 60)\ntime.sleep(30)\n"
        for code_text in (flood, burst):
            t0 = time.time()
            code, rec = self.run_job(
                [{"name": "u", "plain": True, "defaults": {"wall": 2}, "run": self.py(code_text)}]
            )
            took = time.time() - t0
            u = rec["units"][0]
            self.assertEqual((code, u["result"]), (1, "error"), self.said[-4:])
            self.assertIn("wall limit of 2 s", u["msg"])
            self.assertLess(took, 20, took)  # 30 s if the limit were not kept
            self.assertLessEqual(len(u["out"]), 4000)

    def ends(self, mode, *more):
        return [sys.executable, os.path.join(HERE, "fixtures", "ends.py"), mode] + list(more)

    @unittest.skipUnless(os.name == "nt", "the job object is Windows'")
    def test_a_process_that_leaves_a_child_with_its_output_ends_with_its_exit(self):
        # Its end was known only from its pipe: the unit held its lane as long as the child
        # lived (the review of 0.17.2, RU6). The child is ended, and that is said.
        from test_warden import alive

        pidfile = os.path.join(self.dir, "child")
        t0 = time.time()
        code, rec = self.run_job(
            [
                {
                    "name": "u",
                    "plain": True,
                    "defaults": {"wall": 20},
                    "run": self.ends("leave", pidfile),
                }
            ]
        )
        took = time.time() - t0
        self.assertEqual((code, rec["units"][0]["result"]), (0, "pass"), self.said)
        self.assertLess(took, 10, took)
        self.assertTrue(
            any("kept its standard output" in w for w in rec["warnings"]), rec["warnings"]
        )
        with open(pidfile) as f:
            pid = int(f.read())
        # A job object ends its processes after the call has returned: a full run saw the child
        # still there as the job came back (2026-12-18, bootstrap\kept\20261218-194256-28148).
        deadline = time.time() + 10
        while alive(pid) and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(alive(pid))

    def test_a_process_that_closes_its_output_and_works_on_passes(self):
        # It was ended 5 s after its output closed, and failed with "exit code None" (RU6).
        code, rec = self.run_job(
            [{"name": "u", "plain": True, "defaults": {"wall": 30}, "run": self.ends("quiet", "7")}]
        )
        self.assertEqual(
            (code, rec["units"][0]["result"]), (0, "pass"), (self.said, rec["units"][0].get("msg"))
        )
        self.assertGreater(rec["units"][0]["wall"], 6.5)

    def test_a_sleep_of_the_machine_is_no_part_of_a_unit_s_time_or_its_limit(self):
        # The machine sleeps ten minutes while the unit runs: it was ended at its wall limit as
        # it woke, and its time counted the sleep (owner, 2026-12-13: sleep and hibernation are
        # left out of every duration). The limit is 20 s, far below the ten minutes: under heavy
        # load an interpreter's start took 3.5 s, and one of 5 s was reached (2026-12-18).
        from test_awake import Slept

        with Slept(600, after=0.7):
            code, rec = self.run_job(
                [
                    {
                        "name": "u",
                        "plain": True,
                        "defaults": {"wall": 20},
                        "run": self.py("import time; time.sleep(2)"),
                    }
                ]
            )
        u = rec["units"][0]
        self.assertEqual((code, u["result"]), (0, "pass"), (self.said, u.get("msg")))
        self.assertLess(u["wall"], 20)
        self.assertLess(rec["wall"], 60)

    def test_a_unit_that_follows_one_listed_in_a_later_line_waits_for_it(self):
        # It was not run, as following a unit no process listed (RU7).
        code, rec = self.run_job([{"name": "p", "run": self.ends("later")}])
        self.assertEqual(
            code, 0, (self.said, rec and [(u["name"], u.get("why")) for u in rec["units"]])
        )
        self.assertEqual(self.results(rec), {"p/a": "pass", "p/b": "pass"})

    def test_a_droverish_process_that_exits_with_a_code_after_its_units_is_broken(self):
        # Every unit passed and the process exited with code 3: that was a PASS, without a word
        # (the review of 0.17.2, RU8; the owner, 2026-12-12: an error).
        code, rec = self.run_job([{"name": "p", "run": self.ends("three")}])
        self.assertEqual(code, 2, self.said)
        self.assertEqual(self.results(rec), {"p/a": "pass"})
        self.assertTrue(
            any("exited with code 3 with no unit in flight" in e for e in rec["errors"]),
            rec["errors"],
        )

    @unittest.skipUnless(os.name == "nt", "the job object is Windows'")
    def test_a_unit_ended_for_its_limit_takes_a_grandchild_whose_parent_left(self):
        # `taskkill /T` cannot reach it: the copy's job object can (the review, FA-3).
        from test_warden import alive

        pidfile = os.path.join(self.dir, "orphan")
        code, rec = self.run_job([{"name": "p", "run": self.ends("orphan", pidfile)}])
        self.assertEqual(code, 1, self.said)
        u = rec["units"][0]
        self.assertEqual(u["result"], "error")
        self.assertIn("wall limit of 1 s", u["msg"])
        with open(pidfile) as f:
            pid = int(f.read())
        end = time.time() + 5
        while alive(pid) and time.time() < end:
            time.sleep(0.1)
        self.assertFalse(alive(pid))

    def test_a_selection_that_fits_nothing_is_no_pass(self):
        lists = (
            "import json, sys\n"
            "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
            "say(dict(units=[dict(name='x'), dict(name='t[1]'), dict(name='t1')]))\n"
            "say(dict(listed=True, v='0.1'))\n"
            "for line in sys.stdin:\n"
            "    m = json.loads(line[8:])\n"
            "    if 'run' in m: say(dict(done=m['run'], result='pass'))\n"
        )
        processes = [
            {"name": "a", "run": self.py("print('a')"), "plain": True},
            {"name": "t", "run": self.py(lists)},
        ]
        for only in (["t/zz"], ["zz"], ["t/zz", "t/zz/*"]):
            code, rec = self.run_job(processes, only=only)
            self.assertEqual(code, 2, (only, self.said))
            self.assertIn(
                "`%s` of the selection fits no unit of this job" % only[-1], rec["errors"]
            )
        # One of several that fits nothing is said, as the vitest suite's `--suite` gives two
        # of which one fits.
        code, rec = self.run_job(processes, only=["t/x", "t/x/*"])
        self.assertEqual((code, rec["errors"]), (0, []), self.said)
        self.assertIn("`t/x/*` of the selection fits no unit of this job", rec["warnings"])
        # A set whose unit was renamed is the same.
        code, rec = self.run_job(
            processes,
            subset="old",
            header={"version": "0.3", "sets": {"old": {"only": ["t/renamed"]}}},
        )
        self.assertEqual(code, 2, self.said)
        # `*` goes across the `/`, and a bracket is itself.
        for only, ran in ((["*x"], ["t/x"]), (["t/t[1]"], ["t/t[1]"]), (["t/t?"], ["t/t1"])):
            code, rec = self.run_job(processes, only=only)
            self.assertEqual(
                (code, [n for n, r in self.results(rec).items() if r]), (0, ran), (only, self.said)
            )
        # What was to be left out and is not there is said, and no more.
        code, rec = self.run_job(processes, exclude=["gone*"])
        self.assertEqual((code, rec["errors"]), (0, []), self.said)
        self.assertIn(
            "`gone*`, which was to be left out, fits no unit of this job", rec["warnings"]
        )
        # A job in which nothing runs at all has not passed.
        none = lists.replace("dict(name='x'), dict(name='t[1]'), dict(name='t1')", "")
        code, rec = self.run_job([{"name": "t", "run": self.py(none)}])
        self.assertEqual((code, rec["errors"]), (2, ["no unit was run"]), self.said)

    def test_a_process_that_follows_a_unit_nobody_lists_is_not_started(self):
        lists = (
            "import json, sys\n"
            "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
            "say(dict(units=[dict(name='new')]))\n"
            "say(dict(listed=True, v='0.1'))\n"
            "for line in sys.stdin:\n"
            "    m = json.loads(line[8:])\n"
            "    if 'run' in m: say(dict(done=m['run'], result='pass'))\n"
        )
        mark = os.path.join(self.dir, "ran.txt")
        for after, ran in (
            (["t/old"], False),
            ([{"name": "t/old", "ended": True}], False),
            (["t/new"], True),
        ):
            code, rec = self.run_job(
                [
                    {"name": "t", "run": self.py(lists)},
                    {
                        "name": "late",
                        "plain": True,
                        "after": after,
                        "run": self.py("open(r'%s', 'w').close()" % mark),
                    },
                ]
            )
            self.assertEqual(
                (code, os.path.exists(mark)), (0 if ran else 1, ran), (after, self.said)
            )
            if not ran:
                why = [u["why"] for u in rec["units"] if u["name"] == "late"][0]
                self.assertEqual(why, "it follows `t/old`, which no process listed")
            else:
                os.remove(mark)

    def test_a_named_set(self):
        processes = [
            {"name": "a", "run": self.py("print('a')"), "plain": True},
            {"name": "b", "run": self.py("print('b')"), "plain": True, "after": ["a"]},
            {"name": "c", "run": self.py("print('c')"), "plain": True},
            {"name": "d", "run": self.py("print('d')"), "plain": True},
        ]
        header = {
            "version": "0.3",
            "sets": {"quick": {"only": ["b", "c"]}, "rest": {"exclude": ["b"]}},
        }
        # A set is what --only would say: `a` comes with `b`, which is after it.
        code, rec = self.run_job(processes, header=header, subset="quick")
        self.assertEqual(code, 0, self.said)
        self.assertEqual(self.results(rec), {"a": "pass", "b": "pass", "c": "pass", "d": None})
        # --exclude adds to the set's own.
        code, rec = self.run_job(processes, header=header, subset="rest", exclude=["d"])
        self.assertEqual(code, 0, self.said)
        self.assertEqual(self.results(rec), {"a": "pass", "b": None, "c": "pass", "d": None})
        # --exclude wins over being brought: `a` is not run, and counts as passed for `b`,
        # which follows it. The same with --exclude alone.
        code, rec = self.run_job(processes, header=header, subset="quick", exclude=["a"])
        self.assertEqual(code, 0, self.said)
        self.assertEqual(self.results(rec), {"a": None, "b": "pass", "c": "pass", "d": None})
        code, rec = self.run_job(processes, header=header, exclude=["a"])
        self.assertEqual(code, 0, self.said)
        self.assertEqual(self.results(rec), {"a": None, "b": "pass", "c": "pass", "d": "pass"})
        del self.said[:]
        code, rec = self.run_job(processes, header=header, subset="nope")
        self.assertEqual(code, 2)
        self.assertIn("no set `nope`; its sets: quick, rest", self.said[-1])

    def test_exclude_wins_over_being_brought_inside_a_listed_process(self):
        # job-file.md section 9: --exclude wins over being brought. `t` is brought by `late`,
        # which follows it; its unit `a` is excluded and is not run, its unit `b` is.
        lists = (
            "import json, sys\n"
            "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
            "say(dict(units=[dict(name='a'), dict(name='b')]))\n"
            "say(dict(listed=True, v='0.1'))\n"
            "for line in sys.stdin:\n"
            "    m = json.loads(line[8:])\n"
            "    if 'run' in m: say(dict(done=m['run'], result='pass'))\n"
        )
        processes = [
            {"name": "t", "run": self.py(lists)},
            {"name": "late", "plain": True, "after": ["t"], "run": self.py("print('late')")},
        ]
        code, rec = self.run_job(processes, only=["late"], exclude=["t/a"])
        self.assertEqual(code, 0, self.said)
        self.assertEqual(self.results(rec), {"t/a": None, "t/b": "pass", "late": "pass"})

    # A process whose unit `a` fails on its second try, and `b` always passes; each says its try.
    REPEATS = (
        "import json, sys\n"
        "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
        "say(dict(units=[dict(name='a'), dict(name='b')]))\n"
        "say(dict(listed=True, v='0.1'))\n"
        "for line in sys.stdin:\n"
        "    m = json.loads(line[8:])\n"
        "    if 'run' in m:\n"
        "        print('%s on try %d' % (m['run'], m['try']), flush=True)\n"
        "        bad = m['run'] == 'a' and m['try'] == 2\n"
        "        say(dict(done=m['run'], result='fail' if bad else 'pass'))\n"
    )

    def test_repeat_runs_each_selected_unit_n_times_and_what_is_brought_once(self):
        # spec/running.md section 1, `--repeat N` (the owner, 2026-12-23).
        processes = [
            {"name": "build", "plain": True, "run": self.py("print('built')")},
            {"name": "t", "after": ["build"], "run": self.py(self.REPEATS)},
        ]
        code, rec = self.run_job(processes, only=["t/*"], repeat=3)
        self.assertEqual(code, 1, self.said)
        units = {u["name"]: u for u in rec["units"]}
        self.assertEqual(self.results(rec), {"build": "pass", "t/a": "fail", "t/b": "pass"})
        self.assertEqual((units["build"]["tries"], units["build"]["repeat"]), (1, None))
        a, b = units["t/a"], units["t/b"]
        self.assertEqual(a["repeat"], {"of": 3, "pass": 2, "fail": 1, "error": 0, "skip": 0})
        self.assertEqual(b["repeat"], {"of": 3, "pass": 3, "fail": 0, "error": 0, "skip": 0})
        self.assertEqual((a["tries"], a["flaky"], b["tries"], b["flaky"]), (3, True, 3, False))
        # The worst try's output, and the first failing one's.
        self.assertIn("a on try 2", a["out"])
        self.assertIn("a on try 2", a["first_out"])
        self.assertEqual((b["out"], b["first_out"]), ("", ""))
        self.assertIn("repeat: t/a failed 1 of 3", self.said)
        logs = os.path.join(self.dir, "logs")
        text = ""
        for f in os.listdir(logs):
            if f.startswith("t."):
                with open(os.path.join(logs, f), encoding="utf-8") as log:
                    text += log.read()
        for n in (1, 2, 3):
            self.assertIn("@ run a (try %d of 3)" % n, text)

    def test_repeat_with_no_failure_says_so_and_passes(self):
        processes = [{"name": "t", "run": self.py(self.REPEATS)}]
        code, rec = self.run_job(processes, only=["t/b"], repeat=2)
        self.assertEqual(code, 0, self.said)
        self.assertEqual(self.results(rec), {"t/a": None, "t/b": "pass"})
        self.assertIn("repeat: 2 tries each, no failures", self.said)
        # Without --repeat, or with 1, nothing of it is in the record.
        code, rec = self.run_job(processes, only=["t/b"], repeat=1)
        self.assertEqual(code, 0, self.said)
        self.assertEqual([u["repeat"] for u in rec["units"]], [None, None])

    def test_repeat_gives_a_plain_process_a_log_for_each_try_and_ignores_retry(self):
        count = os.path.join(self.dir, "count.txt")
        # It fails on its first start only, and says which start it is.
        body = (
            "import os, sys\n"
            "p = r'%s'\n"
            "n = int(open(p).read()) + 1 if os.path.exists(p) else 1\n"
            "open(p, 'w').write(str(n))\n"
            "print('start %%d' %% n)\n"
            "sys.exit(1 if n == 1 else 0)\n" % count
        )
        processes = [
            {"name": "p", "plain": True, "defaults": {"retry": 2}, "run": self.py(body)},
        ]
        code, rec = self.run_job(processes, repeat=3)
        self.assertEqual(code, 1, self.said)
        u = rec["units"][0]
        self.assertEqual((u["result"], u["tries"], u["flaky"]), ("fail", 3, True))
        self.assertEqual(u["repeat"], {"of": 3, "pass": 2, "fail": 1, "error": 0, "skip": 0})
        self.assertIn("start 1", u["first_out"])
        self.assertIn("p: its `retry` is ignored under --repeat", rec["warnings"])
        logs = os.path.join(self.dir, "logs")
        for n in (1, 2, 3):
            with open(os.path.join(logs, "p.%d.log" % n), encoding="utf-8") as f:
                self.assertIn("start %d" % n, f.read())

    # A process that lists the units in its first argument, JSON, and passes each it is given;
    # it says each start of `record`.
    LISTS = (
        "import json, sys\n"
        "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
        "say(dict(units=json.loads(sys.argv[1])))\n"
        "say(dict(listed=True, v='0.1'))\n"
        "for line in sys.stdin:\n"
        "    m = json.loads(line[8:])\n"
        "    if 'run' in m:\n"
        "        if m['run'] == 'record': print('record on try %d' % m['try'], flush=True)\n"
        "        say(dict(done=m['run'], result='pass'))\n"
    )

    def lists(self, name, units, **more):
        # A brace in `run` is a placeholder: the list's are doubled.
        units = json.dumps(units).replace("{", "{{").replace("}", "}}")
        return dict({"name": name, "run": self.py(self.LISTS) + [units]}, **more)

    def test_what_try_refuses_of_a_process_run_reports_too(self):
        # The review of 0.29.0, SW-1: `run` dropped without a word a `units` that is no list, a
        # wrong `slots`, and a `done` whose `cases`, `out` or `cpu` is wrong, all of which `try`
        # refuses; beside a unit that passed, the job said PASS.
        ok = {"name": "ok", "plain": True, "run": self.py("pass")}
        code, rec = self.run_job([ok, self.lists("t", {"a": {}, "b": {}})])
        self.assertEqual(code, 2, self.said)
        self.assertIn("process t: `units` must be a list", rec["errors"])
        # A brace in `run` is a placeholder: `cases={{}}` is `cases={}`.
        wrong = (
            "import json, sys\n"
            "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
            "say(dict(units=[dict(name='a')], slots=0))\n"
            "say(dict(listed=True, v='0.1'))\n"
            "for line in sys.stdin:\n"
            "    m = json.loads(line[8:])\n"
            "    if 'run' in m:\n"
            "        say(dict(done=m['run'], result='pass', cases={{}}, out=3, cpu='1'))\n"
        )
        code, rec = self.run_job([ok, {"name": "d", "run": self.py(wrong)}])
        self.assertEqual(code, 2, self.said)
        for text in (
            "process d: `slots` must be a whole number, 1 or more: 0",
            "d/a: `cases` must be a list",
            "d/a: `out` must be a string",
            "d/a: `cpu` must be a number of seconds",
        ):
            self.assertIn(text, rec["errors"])

    def test_repeat_runs_a_plain_all_process_once(self):
        # spec/running.md section 1: an "all" unit runs once, after everything; a plain process
        # that says "all" is the same. In 0.26.0 it ran N times. A Droverish unit that says it is
        # test_drover_clock.Droverish.test_repeat_runs_an_all_unit_once.
        processes = [
            self.lists("t", [{"name": "a"}, {"name": "b"}]),
            {"name": "sum", "plain": True, "after": "all", "run": self.py("print('sum')")},
        ]
        code, rec = self.run_job(processes, repeat=3)
        self.assertEqual(code, 0, self.said)
        last = {u["name"]: u for u in rec["units"]}["sum"]
        self.assertEqual((last["result"], last["tries"], last["repeat"]), ("pass", 1, None))

    # A process that lists the units in its first argument, JSON, and writes files in each
    # unit's `temp` by its name (topics/artefacts.md): `a` fails, `b` passes, `hang` runs past its
    # wall limit, `big` fails with two files of 8 bytes, and `record` passes only if the files of
    # `a` and `hang` are kept where DROVER_LOGS says.
    ARTS = (
        "import json, os, sys, time\n"
        "def say(o): print('@drover ' + json.dumps(o), flush=True)\n"
        "def put(temp, rel, text='x'):\n"
        "    path = os.path.join(temp, *rel.split('/'))\n"
        "    os.makedirs(os.path.dirname(path), exist_ok=True)\n"
        "    open(path, 'w').write(text)\n"
        "say(dict(units=json.loads(sys.argv[1])))\n"
        "say(dict(listed=True, v='0.1'))\n"
        "for line in sys.stdin:\n"
        "    m = json.loads(line[8:])\n"
        "    if 'run' not in m: continue\n"
        "    n, t = m['run'], m['temp']\n"
        "    if n == 'a':\n"
        "        put(t, 'x.dmp', os.environ['DROVER_LOGS'] + ' %d' % m['try'])\n"
        "        put(t, 'y.txt')\n"
        "        put(t, 'sub/z.dmp')\n"
        "        say(dict(done=n, result='fail', msg='bad'))\n"
        "    elif n == 'b':\n"
        "        put(t, 'x.dmp')\n"
        "        say(dict(done=n, result='pass'))\n"
        "    elif n == 'hang':\n"
        "        put(t, 'h.dmp')\n"
        "        time.sleep(30)\n"
        "    elif n == 'big':\n"
        "        put(t, '1.dmp', '12345678')\n"
        "        put(t, '2.dmp', '12345678')\n"
        "        say(dict(done=n, result='fail', msg='bad'))\n"
        "    elif n == 'record':\n"
        "        kept = os.path.join(os.environ['DROVER_LOGS'], 'artefacts')\n"
        "        need = [os.path.join(kept, 't_a', 'try-1', 'x.dmp'),\n"
        "                os.path.join(kept, 't_hang', 'try-1', 'h.dmp')]\n"
        "        gone = [p for p in need if not os.path.exists(p)]\n"
        "        say(dict(done=n, result='fail' if gone else 'pass', msg='not kept: %s' % gone))\n"
    )

    def arts(self, units, **more):
        units = json.dumps(units).replace("{", "{{").replace("}", "}}")
        return dict({"name": "t", "run": self.py(self.ARTS) + [units]}, **more)

    def kept(self, *rel):
        return os.path.join(self.dir, "logs", "artefacts", *rel)

    def test_artefacts_keep_a_failed_trys_matching_files_before_an_all_unit_runs(self):
        # topics/artefacts.md (the owner, 2026-12-25): the files `artefacts` names are copied from
        # a failed try's `temp` to the log folder as the try ends, a cut-short unit's too, so that
        # an "all" unit finds them where DROVER_LOGS says; a passing unit's are not.
        units = [
            {"name": "a"},
            {"name": "b"},
            {"name": "hang", "wall": 1},
            {"name": "record", "after": "all"},
        ]
        code, rec = self.run_job([self.arts(units, artefacts=["*.dmp"])])
        self.assertEqual(code, 1, self.said)
        got = {u["name"]: u for u in rec["units"]}
        self.assertEqual(
            {k: u["result"] for k, u in got.items()},
            {"t/a": "fail", "t/b": "pass", "t/hang": "error", "t/record": "pass"},
            got["t/record"]["msg"],
        )
        logs = os.path.abspath(os.path.join(self.dir, "logs"))
        with open(self.kept("t_a", "try-1", "x.dmp")) as f:
            self.assertEqual(f.read(), logs + " 1")  # DROVER_LOGS
        self.assertTrue(os.path.exists(self.kept("t_a", "try-1", "sub", "z.dmp")))
        self.assertFalse(os.path.exists(self.kept("t_a", "try-1", "y.txt")))
        self.assertFalse(os.path.exists(self.kept("t_b")))
        self.assertEqual(
            got["t/a"]["artefacts"], ["artefacts/t_a/try-1/sub/z.dmp", "artefacts/t_a/try-1/x.dmp"]
        )
        self.assertEqual(got["t/hang"]["artefacts"], ["artefacts/t_hang/try-1/h.dmp"])
        self.assertEqual((got["t/b"]["artefacts"], got["t/record"]["artefacts"]), ([], []))
        self.assertFalse([w for w in rec["warnings"] if "not acted on" in w], rec["warnings"])

    def test_artefacts_keep_each_failed_try_apart_and_empty_the_folder_first(self):
        old = self.kept("old.txt")
        os.makedirs(os.path.dirname(old))
        open(old, "w").close()
        code, rec = self.run_job([self.arts([{"name": "a"}], artefacts=["x.dmp"])], repeat=2)
        self.assertEqual(code, 1, self.said)
        self.assertFalse(os.path.exists(old))
        for k in (1, 2):
            with open(self.kept("t_a", "try-%d" % k, "x.dmp")) as f:
                self.assertTrue(f.read().endswith(" %d" % k))
        self.assertEqual(
            rec["units"][0]["artefacts"],
            ["artefacts/t_a/try-1/x.dmp", "artefacts/t_a/try-2/x.dmp"],
        )

    def test_artefacts_of_a_plain_process_and_the_bound(self):
        from unittest import mock

        body = (
            "import os, sys\n"
            "t = os.environ['TEMP']\n"
            "open(os.path.join(t, 'core.dmp'), 'w').write(os.environ['DROVER_LOGS'])\n"
            "sys.exit(1)\n"
        )
        p = {"name": "p", "plain": True, "artefacts": ["*"], "run": self.py(body)}
        code, rec = self.run_job([p])
        self.assertEqual(code, 1, self.said)
        self.assertEqual(rec["units"][0]["artefacts"], ["artefacts/p/try-1/core.dmp"])
        self.assertTrue(os.path.exists(self.kept("p", "try-1", "core.dmp")))
        # At most so many bytes a try, by path order; what is past it is said, not dropped
        # silently.
        with mock.patch("drover.artefacts.CAP", 10):
            code, rec = self.run_job([self.arts([{"name": "big"}], artefacts=["*.dmp"])])
        self.assertEqual(code, 1, self.said)
        self.assertEqual(rec["units"][0]["artefacts"], ["artefacts/t_big/try-1/1.dmp"])
        said = [w for w in rec["warnings"] if "artefacts" in w]
        self.assertEqual(len(said), 1, rec["warnings"])
        self.assertIn("t/big, try 1: 1 file(s), 8 byte(s), past the 10 bytes", said[0])

    def test_a_namespace_whose_only_units_say_all_runs_them(self):
        # In 0.27.0 a process that lists one unit, `"after": "all"`, ran it, and then Drover
        # failed (a KeyError) as it ended, and the run was BROKEN.
        units = [{"name": "summary", "after": "all"}, {"name": "record", "after": "all"}]
        for listed in (units[:1], units):
            with self.subTest(units=len(listed)):
                code, rec = self.run_job([self.lists("t", listed)])
                self.assertEqual(code, 0, self.said)
                self.assertEqual(rec["errors"], [])
                self.assertEqual(set(self.results(rec).values()), {"pass"})

    def test_list_takes_an_after_that_names_a_unit_of_another_process_of_the_namespace(self):
        # spec/droverish.md section 3: `after` names units of its own namespace. In 0.26.0
        # --list refused it and a run took it.
        from drover.listing import list_job

        ended = [{"name": "a", "ended": True}, {"name": "b", "ended": True}]
        one = [{"name": "a"}, {"name": "record", "after": ended}]
        job = {
            "project": "t",
            "job": "j",
            "version": "0.1",
            "processes": [
                self.lists("one", one, namespace="t"),
                self.lists("two", [{"name": "b"}], namespace="t"),
            ],
        }
        path = os.path.join(self.dir, "job.json")

        def listed(**kw):
            with open(path, "w", encoding="utf-8") as f:
                json.dump(job, f)
            out = []
            return list_job(path, say=out.append, **kw), out

        self.assertEqual(listed(), (0, ["t/a", "t/record", "t/b"]))
        # A name that no process of the namespace lists is still a mistake.
        job["processes"][1] = self.lists("two", [{"name": "c"}], namespace="t")
        code, out = listed()
        self.assertEqual(code, 2, out)
        self.assertIn("error: process one: unit record: its `after` names `b`", out[0])
        self.assertIn("t/c", out)

    def test_list_says_the_units_a_run_would_run_and_runs_nothing(self):
        from drover.listing import list_job

        mark = os.path.join(self.dir, "built.txt")
        job = {
            "project": "t",
            "job": "j",
            "version": "0.1",
            "processes": [
                {"name": "build", "plain": True, "run": self.py("open(r'%s', 'w').close()" % mark)},
                {"name": "t", "after": ["build"], "run": self.py(self.REPEATS)},
            ],
        }
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        out = []
        self.assertEqual(list_job(path, say=out.append), 0, out)
        self.assertEqual(out, ["build", "t/a", "t/b"])
        del out[:]
        self.assertEqual(list_job(path, only=["t/a"], say=out.append), 0, out)
        self.assertEqual(out, ["build  (brought)", "t/a"])
        del out[:]
        self.assertEqual(list_job(path, exclude=["build", "t/b"], say=out.append), 0, out)
        self.assertEqual(out, ["t/a"])
        self.assertFalse(os.path.exists(mark))
        # A process that does not list makes the exit code 2.
        job["processes"][1]["run"] = self.py("import sys; sys.exit('no notes given')")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        del out[:]
        self.assertEqual(list_job(path, say=out.append), 2, out)
        # The errors come before the names, each with what its process said last, and, for a
        # process that follows another, that --list did not run that one (the review of 0.29.0,
        # DE-8; the owner, 2026-12-27, "Say it, and hint").
        self.assertIn("before `listed`", out[0])
        self.assertEqual(
            out[1:],
            [
                "      | no notes given",
                "note: process t follows build, which --list does not run: a list made from"
                " what that makes cannot be had here",
                "build",
            ],
        )

    def test_list_judges_the_selection_as_a_run_does(self):
        # The review of 0.29.0, DV-4 (the owner, 2026-12-27, "All three, as run"): a selection
        # that fitted nothing listed nothing and passed, where the run is BROKEN.
        from drover.listing import list_job

        job = {
            "project": "t",
            "job": "j",
            "version": "0.1",
            "processes": [{"name": "t", "run": self.py(self.REPEATS)}],
        }
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        out = []
        self.assertEqual(list_job(path, only=["t/tpyo*"], say=out.append), 2, out)
        self.assertEqual(out, ["error: `t/tpyo*` of the selection fits no unit of this job"])
        # One pattern of several that fits nothing, or one of --exclude, is a warning.
        del out[:]
        self.assertEqual(list_job(path, only=["t/a", "t/zz"], exclude=["t/q"], say=out.append), 0)
        self.assertEqual(
            out,
            [
                "warning: `t/zz` of the selection fits no unit of this job",
                "warning: `t/q`, which was to be left out, fits no unit of this job",
                "t/a",
            ],
        )

    def test_list_brings_a_followed_process_whole_though_the_patterns_pick_some_of_it(self):
        # The review of 0.29.0, DV-3 (the owner, 2026-12-27, "Code to spec"): --list left out
        # the units of a followed process that the patterns did not pick, as the run did.
        from drover.listing import list_job

        job = {
            "project": "t",
            "job": "j",
            "version": "0.1",
            "processes": [
                self.lists("unit", [{"name": "fast"}, {"name": "slow"}], namespace="u"),
                self.lists("integration", [{"name": "i"}], after=["unit"]),
            ],
        }
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        out = []
        self.assertEqual(list_job(path, only=["u/fast*", "integration/*"], say=out.append), 0)
        self.assertEqual(out, ["u/fast", "u/slow  (brought)", "integration/i"])

    def flushes(self, secs, code=0):
        """A job of bad.py's `flushes`; its code, its record, and what the copies wrote."""
        out = os.path.join(self.dir, "out")
        os.makedirs(out)
        args = [str(secs), str(code), out]
        code, rec = self.run_job([{"name": "p", "run": bad("flushes") + args}])
        return code, rec, sorted(os.listdir(out))

    def test_a_copy_that_is_slow_to_exit_by_itself_is_let_and_costs_no_unit(self):
        # The review of 0.21.2, DR-7: a unit named to it as it left was `error` after 2 s, though
        # it never ran, and the copy was ended in the middle of its work.
        code, rec, wrote = self.flushes(3)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), self.said)
        self.assertEqual(self.results(rec), {"p/a": "pass", "p/b": "pass", "p/c": "pass"})
        self.assertEqual([u["tries"] for u in rec["units"]], [1, 1, 1])
        self.assertEqual(wrote, ["%s %s" % (n, w) for n in "abc" for w in ("began", "flushed")])

    def test_a_copy_that_leaves_by_itself_and_never_exits_is_ended(self):
        from unittest import mock

        import drover.run

        with mock.patch.object(drover.run, "EXIT_WALL", 1.0):
            code, rec, wrote = self.flushes(60)
        self.assertEqual((code, rec["errors"]), (0, []), self.said)
        self.assertEqual(self.results(rec), {"p/a": "pass", "p/b": "pass", "p/c": "pass"})
        self.assertEqual(wrote, ["a began", "b began", "c began"])
        self.assertEqual(len(rec["warnings"]), 3, rec["warnings"])
        self.assertIn("did not exit within 1 s", rec["warnings"][0])

    def test_a_copy_that_leaves_by_itself_with_a_bad_code_is_the_process_s_error(self):
        # droverish.md section 4: no unit was in flight, whatever Drover tried to name to it.
        code, rec, _ = self.flushes(0.5, code=7)
        self.assertEqual(code, 2, self.said)
        self.assertEqual(self.results(rec), {"p/a": "pass", "p/b": "pass", "p/c": "pass"})
        self.assertEqual(len(rec["errors"]), 1, rec["errors"])
        self.assertIn("exited with code 7 with no unit in flight", rec["errors"][0])

    @staticmethod
    def but_beyond(rec):
        """The run's warnings without those of units far beyond their lanes: the processes of these
        tests say that they used seconds of CPU time in no time."""
        return [w for w in rec["warnings"] if "used far more processors than its lanes" not in w]

    def as_wsl(self, procs, make, reader="", **kw):
        """Run a job whose `wsl` processes are this machine's own, with no WSL: `make(temp)`
        stands for the `wsl.exe` that makes a unit's folder, and says whether it did. The CPU
        time of a copy's group is what the copy writes to the file TEST_CPU, in microseconds
        (fixtures/cpustat.py, with the mode `reader`)."""
        from unittest import mock

        from drover.start import WSL_MAKE, Launcher

        calls = self.wsl_calls = []
        stat = tempfile.mkdtemp(dir=self.dir)

        def command(launcher, spec, env, n=None, port=None, group=None, weight=None, lease=None):
            calls.append(("start", group, weight))
            if group:
                env = dict(env, TEST_CPU=os.path.join(stat, group.rsplit(".", 1)[1]))
            return spec.command(n, port, lease), spec.cwd, env

        def wsl_run(launcher, args, wait):
            calls.append(tuple(args))
            return make(args[3]) if args[2] == WSL_MAKE else True

        def reader_command(launcher):
            return [sys.executable, os.path.join(HERE, "fixtures", "cpustat.py"), stat, reader]

        with mock.patch.multiple(
            Launcher, command=command, wsl_run=wsl_run, reader_command=reader_command
        ):
            return self.run_job(procs, **kw)

    # Writes the CPU seconds a copy is to have used by now, whole: the reader may look. Each
    # thread by a file of its own: two units of a copy with slots say so at once, and Windows
    # refused one of them the file that the other was putting in place.
    USES = (
        "import os,sys,threading,time\n"
        "def uses(s):\n"
        "    p = os.environ['TEST_CPU']\n"
        "    new = '%s.%d' % (p, threading.get_ident())\n"
        "    with open(new, 'w') as f: f.write(str(int(s * 1e6)))\n"
        "    for _ in range(100):\n"
        "        try: return os.replace(new, p)\n"
        "        except OSError: time.sleep(0.01)\n"
    )

    def wsl_lists(self, body, slots=1):
        """The command of a process of two units, `a` and `b`, that does `body` for each."""
        says = self.USES + (
            "sys.path.insert(0, %r)\n"
            "from drover.process import serve\n"
            "def run(name, unit):\n    %s\n"
            "uses(1)\nserve(['a', 'b'], run, slots=%d)" % (os.path.dirname(HERE), body, slots)
        )
        return [sys.executable, "-c", says.replace("{", "{{").replace("}", "}}")]

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_cpu_time_inside_wsl_is_that_of_the_copys_cgroup(self):
        # topics/wsl-cpu.md. A listed unit has what its copy used from its `run` to its `done`,
        # whatever the process says; the job has its start-up too.
        plain = {
            "name": "plain",
            "host": "wsl",
            "plain": True,
            "run": [sys.executable, "-c", self.USES + "uses(4.5)"],
        }
        body = "uses(3 if name == 'a' else 10); unit.cpu = 99"
        code, rec = self.as_wsl(
            [
                plain,
                {"name": "p", "host": "wsl", "copies": 1, "run": self.wsl_lists(body)},
            ],
            lambda temp: True,
        )
        self.assertEqual((code, rec["errors"], self.but_beyond(rec)), (0, [], []), self.said)
        got = {u["name"]: u["cpu"] for u in rec["units"]}
        self.assertEqual(got["plain"], 4.5)
        # In either order: 1 s before the first, and the figure of a group never goes down.
        self.assertIn((got["p/a"], got["p/b"]), ((2.0, 7.0), (0.0, 9.0)))
        self.assertEqual(rec["cpu"], 14.5)
        self.assertEqual(len(rec["warnings"]), 1, rec["warnings"])
        self.assertIn("the most p/b: used far more processors", rec["warnings"][0])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_a_unit_inside_wsl_is_ended_at_its_cpu_limit(self):
        plain = {
            "name": "plain",
            "host": "wsl",
            "plain": True,
            "run": [sys.executable, "-c", self.USES + "uses(50); time.sleep(60)"],
            "defaults": {"cpu": 5},
        }
        body = "time.sleep(0.5); uses(50 if name == 'a' else 2); time.sleep(60 * (name == 'a'))"
        listed = {
            "name": "p",
            "host": "wsl",
            "run": self.wsl_lists(body),
            "defaults": {"cpu": 5},
        }
        began = time.monotonic()
        code, rec = self.as_wsl([plain, listed], lambda temp: True)
        self.assertLess(time.monotonic() - began, 40)
        self.assertEqual((code, rec["errors"], self.but_beyond(rec)), (1, [], []), self.said)
        self.assertEqual(
            self.results(rec), {"plain": "error", "p/a": "error", "p/b": "pass"}, self.said
        )
        msgs = {u["name"]: u["msg"] for u in rec["units"]}
        for unit in ("plain", "p/a"):
            self.assertIn("reached its CPU limit of 5 s and was ended", msgs[unit])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_a_unit_inside_wsl_that_ends_over_its_cpu_limit_is_an_error(self):
        run = [sys.executable, "-c", self.USES + "uses(50)"]
        one = {"name": "p", "host": "wsl", "plain": True, "run": run, "defaults": {"cpu": 5}}
        code, rec = self.as_wsl([one], lambda temp: True)
        self.assertEqual((code, self.results(rec)), (1, {"p": "error"}), self.said)
        self.assertIn("CPU limit of 5 s", rec["units"][0]["msg"])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_the_jobs_cpu_limit_counts_what_runs_inside_wsl(self):
        run = [sys.executable, "-c", self.USES + "uses(50); time.sleep(60)"]
        began = time.monotonic()
        code, rec = self.as_wsl(
            [{"name": "p", "host": "wsl", "plain": True, "run": run}],
            lambda temp: True,
            header={"limits": {"cpu": 20}},
        )
        self.assertLess(time.monotonic() - began, 40)
        self.assertEqual((code, rec["warnings"]), (2, []), self.said)
        self.assertIn("the job reached its CPU limit of 20 s", json.dumps(rec))

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_cpu_time_inside_wsl_that_cannot_be_read_costs_no_unit(self):
        # No cgroup; a shell that ends; and one that never answers, which is waited for once
        # at each end for `FIRST_WAIT` seconds.
        from unittest import mock

        from drover import wslcpu
        from drover.start import NO_GROUP

        says = "import sys; sys.stderr.write(sys.argv[1]); sys.stderr.flush()"
        none = NO_GROUP + "its user is not root\n"
        for reader, text in (("", none), ("goes", "-"), ("silent", "-")):
            with self.subTest(reader=reader), mock.patch.object(wslcpu, "FIRST_WAIT", 1.0):
                one = {
                    "name": "p",
                    "host": "wsl",
                    "plain": True,
                    "run": [sys.executable, "-c", says, text],
                    "defaults": {"cpu": 5},
                }
                two = {"name": "q", "host": "wsl", "run": self.wsl_lists("pass")}
                code, rec = self.as_wsl(
                    [one, two], lambda temp: True, reader, header={"limits": {"cpu": 60}}
                )
                self.assertEqual((code, rec["errors"]), (0, []), self.said)
                self.assertIsNone({u["name"]: u["cpu"] for u in rec["units"]}["p"])
                if text == none:
                    self.assertEqual(len(rec["warnings"]), 2, rec["warnings"])
                    self.assertIn(
                        "where it has no cgroup: its user is not root", rec["warnings"][0]
                    )
                    self.assertIn("`limits.cpu` does not count process p", rec["warnings"][1])
                elif reader == "goes":
                    self.assertIn("does not count process q", json.dumps(rec["warnings"]))

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_the_units_of_a_wsl_copy_with_slots_are_limited_by_what_they_report(self):
        # The job's figure is the group's; a unit's is what the process says of it.
        body = "uses(50); unit.cpu = 1 if name == 'b' else 30; time.sleep(60 * (name == 'a'))"
        one = {"name": "p", "host": "wsl", "run": self.wsl_lists(body, slots=2)}
        one["defaults"] = {"cpu": 5}
        began = time.monotonic()
        code, rec = self.as_wsl([one], lambda temp: True)
        self.assertLess(time.monotonic() - began, 40)
        self.assertEqual((code, rec["errors"], self.but_beyond(rec)), (1, [], []), self.said)
        self.assertEqual(self.results(rec), {"p/a": "error", "p/b": "pass"}, self.said)
        self.assertEqual({u["name"]: u["cpu"] for u in rec["units"]}, {"p/a": 30, "p/b": 1})
        self.assertGreaterEqual(rec["cpu"], 50.0)

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_with_no_cgroup_the_units_of_a_copy_with_slots_have_no_cpu_limit_kept(self):
        # What they report leaves out their children, and says nothing to go by.
        from drover.start import NO_GROUP

        says = "sys.stderr.write(%r); sys.stderr.flush()\n" % (NO_GROUP + "its user is not root\n")
        run = self.wsl_lists("unit.cpu = 30; time.sleep(1.5)", slots=2)
        run[-1] = "import sys,time; " + says + "time.sleep(0.5)\n" + run[-1]
        one = {"name": "p", "host": "wsl", "run": run, "defaults": {"cpu": 5}}
        code, rec = self.as_wsl([one], lambda temp: True)
        self.assertEqual((code, rec["errors"]), (0, []), self.said)
        said = self.but_beyond(rec)
        self.assertEqual(len(said), 1, rec["warnings"])
        self.assertIn("where it has no cgroup: its user is not root", said[0])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_the_loop_goes_on_while_a_folder_is_made_inside_wsl(self):
        # The review of 0.21.2, DR-6: the loop stood still for each start of wsl.exe. `win` ends
        # once the folder is being made, and the folder is made once `win` is taken to be over.
        asked = os.path.join(self.dir, "asked")
        seen = []

        def over():
            said = [json.loads(s) for s in list(self.said)]
            return any(m["t"] == "done" and m["unit"] == "win" for m in said)

        def make(temp):
            open(asked, "w").close()
            end = time.monotonic() + 20
            while not over() and time.monotonic() < end:
                time.sleep(0.02)
            seen.append(over())
            return True

        wait = "import os,sys,time\nwhile not os.path.exists(sys.argv[1]): time.sleep(0.02)"
        code, rec = self.as_wsl(
            [
                {"name": "win", "plain": True, "run": [sys.executable, "-c", wait, asked]},
                {"name": "lin", "host": "wsl", "run": bad("obeys")},
            ],
            make,
            echo="json",
        )
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), self.said)
        self.assertEqual(seen, [True, True])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_a_copys_cgroup_has_the_weight_of_what_runs_in_it(self):
        # topics/wsl-timing.md: 100 for each lane that works, and 10000 for a `timing` unit.
        from drover.start import WSL_END, WSL_MAKE

        listed = [
            {"name": "one"},
            {"name": "three", "w": 3, "backstop": 1, "after": ["one"]},
            {"name": "quick", "priority": "timing", "after": ["three"]},
            {"name": "last", "after": ["quick"]},
        ]
        says = (
            "import sys; sys.path.insert(0, %r); from drover.process import serve; "
            "serve(%r, lambda n, u: None)" % (os.path.dirname(HERE), listed)
        )
        # A brace in `run` is a placeholder.
        says = says.replace("{", "{{").replace("}", "}}")
        nothing = [sys.executable, "-c", "pass"]
        code, rec = self.as_wsl(
            [
                {"name": "p", "host": "wsl", "run": [sys.executable, "-c", says]},
                {"name": "t", "host": "wsl", "plain": True, "priority": "timing", "run": nothing},
                {"name": "b", "host": "wsl", "plain": True, "width": [2, 2], "run": nothing},
            ],
            lambda temp: True,
            width=8,
            header={"version": "0.17"},
        )
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), self.said)
        starts = [c for c in self.wsl_calls if c[0] == "start"]
        self.assertEqual(sorted(c[2] for c in starts), [100, 200, 10000])
        groups = [c[1] for c in starts]
        self.assertEqual(len(set(groups)), 3, groups)
        for group in groups:
            self.assertRegex(group, r"^/sys/fs/cgroup/drover\.[^/]+\.\d+$")
        made = [c for c in self.wsl_calls if c[2] == WSL_MAKE]
        self.assertEqual([c[5] for c in made], ["100", "300", "10000", "100"])
        self.assertEqual({c[4] for c in made}, {next(c[1] for c in starts if c[2] == 100)})
        # None was ended by Drover: what they left goes with the job.
        self.assertFalse([c for c in self.wsl_calls if c[2] == WSL_END])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_what_a_copy_that_drover_ends_left_is_ended_with_it(self):
        from drover.start import WSL_END

        sleeps = [sys.executable, "-c", "import time; time.sleep(60)"]
        slow = {"name": "s", "host": "wsl", "plain": True, "run": sleeps, "defaults": {"wall": 1}}
        code, rec = self.as_wsl([slow], lambda temp: True)
        self.assertEqual((code, self.results(rec)), (1, {"s": "error"}), self.said)
        (start,) = [c for c in self.wsl_calls if c[0] == "start"]
        (end,) = [c for c in self.wsl_calls if c[2] == WSL_END]
        self.assertEqual(end[-1], start[1])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_with_no_cgroup_inside_wsl_a_timing_unit_is_said_to_have_no_priority(self):
        from drover.start import NO_GROUP

        run = [sys.executable, "-c", "import sys; sys.stderr.write(sys.argv[1])"]
        run.append(NO_GROUP + "its user is not root\n")
        for priority, want in (("timing", 1), ("batch", 0)):
            one = {"name": "p", "host": "wsl", "plain": True, "run": run, "priority": priority}
            code, rec = self.as_wsl([one], lambda temp: True, header={"version": "0.17"})
            self.assertEqual((code, rec["errors"]), (0, []), self.said)
            self.assertEqual(len(rec["warnings"]), want, rec["warnings"])
        one["priority"] = "timing"
        _, rec = self.as_wsl([one], lambda temp: True, header={"version": "0.17"})
        self.assertIn("no cgroup: its user is not root", rec["warnings"][0])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_the_time_a_folder_takes_inside_wsl_is_not_the_unit_s(self):
        def make(temp):
            time.sleep(4)
            return False

        code, rec = self.as_wsl(
            [{"name": "p", "host": "wsl", "run": bad("obeys"), "defaults": {"wall": 3}}], make
        )
        self.assertEqual((code, rec["errors"]), (0, []), self.said)
        self.assertEqual(self.results(rec), {"p/a": "pass", "p/b": "pass"})
        self.assertLess(max(u["wall"] for u in rec["units"]), 3)
        # One that could not be made is said, and its unit is named all the same.
        self.assertEqual(len(rec["warnings"]), 2, rec["warnings"])
        self.assertIn("could not be made inside WSL", rec["warnings"][0])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_a_copy_that_exits_before_its_unit_is_named_costs_the_unit_nothing_once(self):
        # The unit never ran there (droverish.md section 5); twice is no accident.
        from lanebase.win import close_handle, exited, open_process

        out = os.path.join(self.dir, "out")
        os.makedirs(out)
        for times, want in ((1, "pass"), (2, "error")):
            with self.subTest(times=times):
                for n in os.listdir(out):
                    os.remove(os.path.join(out, n))

                def make(temp, times=times):
                    # The copy exits once it is told of this, and Drover has a moment to see it. A
                    # copy that went by itself could be gone before: the unit was then never to
                    # be named to it (2026-12-20).
                    n = len(os.listdir(out))
                    if n <= times:
                        with open(os.path.join(out, str(n))) as f:
                            handle = open_process(int(f.read()))
                        open("%s.making-%d-%d" % (out, times, n), "w").close()
                        end = time.time() + 30
                        while handle and not exited(handle) and time.time() < end:
                            time.sleep(0.02)
                        close_handle(handle)
                        time.sleep(0.5)
                    return True

                args = [str(times), out]
                code, rec = self.as_wsl(
                    [{"name": "p", "host": "wsl", "run": bad("quits") + args}], make
                )
                self.assertEqual(rec["errors"], [], self.said)
                self.assertEqual(self.results(rec), {"p/a": want}, self.said)
                self.assertEqual(code, 0 if want == "pass" else 1)

    def shared(self, *procs, make=lambda temp: True, **more):
        """A job of bad.py's `shares`, its processes in one namespace: each is its name, what it
        does, the file it waits for and its units; `lin` is inside a WSL that stands in. Its
        code, its record, and by unit the process that ran it and the folder it was given."""
        out = tempfile.mkdtemp(dir=self.dir)
        jobs = [
            dict({"name": p[0], "namespace": "t", "run": bad("shares") + [out, *p]}, **more)
            for p in procs
        ]
        for j in jobs:
            if j["name"] == "lin":
                j["host"] = "wsl"
        code, rec = self.as_wsl(jobs, make, width=2)
        ran = {}
        for n in os.listdir(out):
            if n.startswith("ran "):
                with open(os.path.join(out, n), encoding="utf-8") as f:
                    ran[n[4:]] = json.load(f)
        return code, rec, ran

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_a_unit_s_folder_is_where_the_process_that_runs_it_is(self):
        # The review of 0.21.2, DR-4: it was made for the process that had listed the unit first,
        # so one of the two units here had a folder that its process could not open.
        for first, then in (("win", "lin"), ("lin", "win")):
            with self.subTest(first=first):
                made = []
                code, rec, ran = self.shared(
                    (first, "meets", "-", "a", "b"),
                    (then, "meets", first, "a", "b"),
                    make=lambda temp, made=made: made.append(temp) or True,
                    defaults={"cpu": 60},
                )
                self.assertEqual((code, rec["errors"]), (0, []), self.said)
                temps = dict(ran.values())
                self.assertEqual(sorted(temps), ["lin", "win"])
                self.assertTrue(temps["lin"].startswith("/tmp/drover/"), temps)
                self.assertFalse(temps["win"].startswith("/tmp/drover/"), temps)
                self.assertEqual(made, [temps["lin"]])
                if sys.platform == "win32":
                    # The `cpu` limit is said not to be kept for the one inside WSL alone, whose
                    # group says nothing here.
                    self.assertEqual(len(rec["warnings"]), 1, rec["warnings"])
                    self.assertIn("process lin: `cpu` limits", rec["warnings"][0])
                    self.assertIn("could not be measured inside WSL", rec["warnings"][0])

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_a_unit_that_another_process_listed_too_is_run_by_it(self):
        # The review of 0.21.2, DR-4: `win` lists a, b and c and exits before `listed`. The units
        # it had listed first were not run, though `lin` had listed a and b, or did so later.
        # Before: one unit runs in `lin` and the other waits as `win` exits.
        for when, win, does, lin in (
            ("before", "lin", "holds", "win"),
            ("after", "-", "serves", "gone"),
        ):
            with self.subTest(listed=when):
                code, rec, ran = self.shared(
                    ("win", win, "-", "a", "b", "c"), ("lin", does, lin, "a", "b")
                )
                self.assertEqual(code, 2, self.said)
                self.assertEqual(rec["errors"], ["process win exited (code 3) before `listed`"])
                self.assertEqual(
                    self.results(rec), {"t/a": "pass", "t/b": "pass", "t/c": None}, self.said
                )
                self.assertEqual({p for p, _ in ran.values()}, {"lin"})
                why = {u["name"]: u["why"] for u in rec["units"]}
                self.assertEqual(why["t/c"], "its process exited before `listed`")

    @unittest.skipUnless(sys.platform == "win32", "a process inside WSL is started from Windows")
    def test_units_are_not_run_once_every_process_that_listed_them_is_over_early(self):
        code, rec, ran = self.shared(("win", "-", "-", "a", "b"), ("lin", "-", "gone", "b", "c"))
        self.assertEqual((code, ran), (2, {}), self.said)
        self.assertEqual(self.results(rec), {"t/a": None, "t/b": None, "t/c": None})
        self.assertEqual(len(rec["errors"]), 2, rec["errors"])

    @unittest.skipUnless(sys.platform == "win32", "job objects are of Windows")
    def test_no_taskkill_where_the_job_object_has_ended_the_tree(self):
        # The review of 0.21.2, DR-6: a process is seen to run for a millisecond after its job
        # object was ended, and `taskkill` was started for it every time, on the loop.
        from unittest import mock

        import drover.start

        with mock.patch.object(drover.start, "_kill", side_effect=drover.start._kill) as kill:
            code, rec = self.run_job([{"name": "p", "run": bad("hang"), "defaults": {"wall": 1}}])
        self.assertEqual(self.results(rec), {"p/a": "error", "p/b": "error"}, self.said)
        self.assertEqual(kill.call_count, 0)

    def test_a_process_that_exits_before_its_list(self):
        code, rec = self.run_job([{"name": "p", "run": self.fx("early")}])
        self.assertEqual(code, 2)
        self.assertTrue(any("before `listed`" in e for e in rec["errors"]), rec["errors"])

    def test_progress_under_echo_json_is_an_object(self):
        # `--progress` with `--echo json`: a `progress` object, and nothing but JSON (spec/
        # running.md section 1). The unit runs until the first has come, so that one comes
        # however slow the machine is.
        from drover.run import run

        gate = os.path.join(self.dir, "gate")
        wait = (
            "import os, time\n"
            "end = time.monotonic() + 60\n"
            "while not os.path.exists(%r) and time.monotonic() < end: time.sleep(0.05)" % gate
        )
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "j",
                    "version": "0.31",
                    "processes": [{"name": "u", "plain": True, "run": self.py(wait)}],
                },
                f,
            )
        objects = []

        def said(line):
            objects.append(json.loads(line))
            if objects[-1]["t"] == "progress":
                open(gate, "w").close()

        code = run(
            path,
            width=2,
            logs=os.path.join(self.dir, "logs"),
            say=said,
            warden=False,
            echo="json",
            progress=0.2,
        )
        self.assertEqual(code, 0, objects)
        first = next(o for o in objects if o["t"] == "progress")
        self.assertEqual(
            sorted(first), ["counts", "done", "elapsed", "lanes", "listed", "longest", "t", "width"]
        )
        self.assertEqual((first["done"], first["listed"], first["lanes"]), (0, 1, 1), first)
        self.assertEqual(first["counts"], {"pass": 0, "fail": 0, "skip": 0, "error": 0})
        self.assertEqual(first["longest"]["unit"], "u", first)
        self.assertGreaterEqual(first["longest"]["for"], 0.0)

    def test_progress_wants_seconds_above_0_and_a_bad_variable_is_said(self):
        import contextlib

        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            main(["run", "--alone", "--progress", "0", "x.json"])
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "j",
                    "version": "0.1",
                    "processes": [{"name": "u", "plain": True, "run": self.py("pass")}],
                },
                f,
            )
        out = io.StringIO()
        keep = os.environ.get("DROVER_PROGRESS")
        os.environ["DROVER_PROGRESS"] = "soon"
        try:
            with contextlib.redirect_stdout(out):
                code = main(["run", "--alone", "--logs", os.path.join(self.dir, "logs"), path])
        finally:
            if keep is None:
                del os.environ["DROVER_PROGRESS"]
            else:
                os.environ["DROVER_PROGRESS"] = keep
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("DROVER_PROGRESS='soon' is no number of seconds above 0", out.getvalue())
        self.assertNotIn("progress:", out.getvalue())

    def test_a_mistake_in_the_file_starts_nothing(self):
        code, rec = self.run_job([{"name": "a", "run": ["no-such-program-here"], "plain": True}])
        self.assertEqual((code, rec), (2, None))

    @unittest.skipUnless(
        os.environ.get("DROVER_TEST_WSL") == "1", "starts WSL: set DROVER_TEST_WSL=1 to run it"
    )
    def test_processes_inside_wsl(self):
        from drover.run import run

        self.addCleanup(WslTrace(self.said).stop)
        logs = os.path.join(self.dir, "logs")
        code = run(
            os.path.join(HERE, "jobs", "wsl.json"),
            width=6,
            logs=logs,
            say=self.said.append,
            warden=False,
        )
        with open(os.path.join(logs, "result.json"), encoding="utf-8") as f:
            rec = json.load(f)
        self.assertEqual((code, rec["errors"]), (1, []), self.said)
        got = self.results(rec)
        self.assertEqual(got["lin-plain"], "pass")
        self.assertEqual(got["lin-good/child-stdin"], "pass")
        self.assertEqual(got["lin-slots/summary"], "pass")
        self.assertEqual(
            sorted(k for k, v in got.items() if v in ("fail", "error")),
            ["lin-good/cases", "lin-good/error", "lin-good/fail", "lin-slots/bad"],
        )
        with open(os.path.join(logs, "lin-plain.log"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("hello from the header", text)
        # Its temporary directory is on the Linux side, where names have case, files have modes
        # and a FIFO can be made; and it is gone when the job is over.
        self.assertIn("tmp is /tmp/drover/J-", text)
        self.assertIn("kinds 3 600 fifo", text)
        temp = text.split("tmp is ")[1].split()[0]
        self.assertEqual(
            temp.rsplit("/", 1)[0], text.split("tmp is ")[1].split()[1].rsplit("/", 1)[0]
        )
        import subprocess

        gone = subprocess.run(
            ["wsl.exe", "-d", "Ubuntu-24.04", "--exec", "test", "-e", temp.rsplit("/", 1)[0]],
            stdin=subprocess.DEVNULL,
        )
        self.assertEqual(gone.returncode, 1)


class TreeLock(unittest.TestCase):
    """The lock file a tree request names (`lockfile.py`; the owner, 2026-12-30, "Approve, build
    it"), against a tool of a project's own: `TOOL` locks the byte that spec/job-file.md says, as
    such a tool does. Under Warden: `test_warden.Resources` and `Swaps`; on Linux: `test_posix`."""

    TOOL = (
        "import json, msvcrt, os, sys\n"
        "fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)\n"
        "os.lseek(fd, 1073741824, os.SEEK_SET)\n"
        "try: msvcrt.locking(fd, msvcrt.LK_NBLCK, 1); got = 'free'\n"
        "except OSError: got = 'held'\n"
        "says = open(sys.argv[1]).read()\n"
        "json.dump([got, says], open(sys.argv[2], 'w'))\n"
    )
    run_job, py, results = Run.run_job, Run.py, Run.results

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="drover-test-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.said = []
        self.tree = os.path.join(self.dir, "tree")
        os.mkdir(self.tree)
        self.path = os.path.join(self.tree, "build", "checkout.lock")
        self.out = os.path.join(self.dir, "out")

    def header(self, **more):
        need = {"tree": self.tree, "lock": "build/checkout.lock"}
        return dict({"version": "0.34", "needs": [need]}, **more)

    def tool(self, name="tool", **more):
        return dict({"name": name, "plain": True, "run": self.look()}, **more)

    def look(self):
        return self.py(self.TOOL) + [self.path, self.out]

    def seen(self):
        with open(self.out, encoding="utf-8") as f:
            return json.load(f)

    def free(self):
        subprocess.run(self.look(), check=True, timeout=60)
        return self.seen()[0] == "free"

    def held(self, says='{"pid": 4852, "who": "mutate.py", "since": "13:41:07"}'):
        """The lock, held by this test as a tool holds it; closed by the test or at its end."""
        import msvcrt

        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        f = open(self.path, "w+b")
        self.addCleanup(f.close)
        f.write(says.encode())
        f.flush()
        f.seek(1 << 30)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        return f

    @unittest.skipUnless(sys.platform == "win32", "the lock is Windows'")
    def test_a_job_shuts_a_tool_out_while_it_runs_and_says_who_it_is(self):
        code, _ = self.run_job([self.tool()], header=self.header())
        self.assertEqual(code, 0, self.said)
        got, says = self.seen()
        self.assertEqual(got, "held")
        rec = json.loads(says)
        self.assertEqual((rec["pid"], rec["who"]), (os.getpid(), "t:j"))
        self.assertRegex(rec["since"], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
        self.assertTrue(self.free())

    @unittest.skipUnless(sys.platform == "win32", "the lock is Windows'")
    def test_a_tool_that_has_it_has_the_job_refused_whatever_wait_says(self):
        for says, who in (
            (
                '{"pid": 4852, "who": "mutate.py", "since": "13:41:07"}',
                ": pid 4852, mutate.py, since 13:41:07",
            ),
            ("no record", ""),
        ):
            f = self.held(says)
            for wait in (True, False):
                header = self.header()
                header["needs"][0]["wait"] = wait
                self.said.clear()
                code, rec = self.run_job([self.tool()], header=header)
                self.assertEqual((code, rec), (2, None), self.said)
                self.assertTrue(
                    self.said[-1].endswith("checkout.lock is held by another program" + who),
                    self.said,
                )
            self.assertFalse(os.path.exists(self.out))  # nothing of the job was started
            f.close()
        self.assertEqual(self.run_job([self.tool()], header=self.header())[0], 0, self.said)

    @unittest.skipUnless(sys.platform == "win32", "the lock is Windows'")
    def test_a_tool_s_short_hold_is_waited_out(self):
        import threading

        from drover import lockfile

        f = self.held()
        with mock.patch.object(lockfile, "TRY_FOR", 30.0):  # a full machine may be late
            t = threading.Timer(0.3, f.close)
            t.start()
            code, _ = self.run_job([self.tool()], header=self.header())
            t.join()
        self.assertEqual(code, 0, self.said)

    @unittest.skipUnless(sys.platform == "win32", "the lock is Windows'")
    def test_it_is_free_after_every_way_out(self):
        fails = {"name": "a", "plain": True, "run": self.py("raise SystemExit(3)")}
        sleeps = {"name": "a", "plain": True, "run": self.py("import time; time.sleep(60)")}
        bad = {"name": "a", "plain": True, "run": ["no-such-program-here"]}
        for proc, limits, want in ((fails, {}, 1), (sleeps, {"wall": 1.0}, 2), (bad, {}, None)):
            code, _ = self.run_job([proc], header=self.header(limits=limits))
            self.assertNotEqual(code, 0)
            if want is not None:
                self.assertEqual(code, want, self.said)
            self.assertTrue(self.free(), (proc["run"], self.said))
        r, w = os.pipe()
        os.write(w, b"stop\nstop\n")
        try:
            code, _ = self.run_job([sleeps], header=self.header(), stop_input=r)
        finally:
            os.close(w)
            os.close(r)
        self.assertEqual(code, 5, self.said)
        self.assertTrue(self.free())

    @unittest.skipUnless(sys.platform == "win32", "the lock is Windows'")
    def test_it_is_free_once_drover_was_killed_and_nothing_inherits_it(self):
        began = os.path.join(self.dir, "began")
        code = "import sys, time; open(sys.argv[1], 'w').close(); time.sleep(60)"
        job = dict(
            self.header(),
            project="t",
            job="k",
            processes=[{"name": "a", "plain": True, "run": self.py(code) + [began]}],
        )
        path = os.path.join(self.dir, "k.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        proc = subprocess.Popen(
            [sys.executable, "-m", "drover", "run", "--alone", "--logs", self.dir + "/k", path],
            env=dict(os.environ, PYTHONPATH=os.path.dirname(HERE)),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            end = time.time() + 40
            while not os.path.exists(began) and time.time() < end:
                time.sleep(0.05)
            self.assertFalse(self.free())
        finally:
            proc.kill()
            proc.wait(30)
        end = time.time() + 20
        while not self.free() and time.time() < end:
            time.sleep(0.05)
        self.assertTrue(self.free())

    @unittest.skipUnless(sys.platform == "win32", "the lock is Windows'")
    def test_alone_it_covers_the_job_s_services(self):
        # Taken before they start, and given back once they have ended.
        code = self.TOOL + "print('up', flush=True)\nsys.stdin.read()\n"
        last = os.path.join(self.dir, "last")
        code += "sys.argv[2] = %r\n" % last + self.TOOL
        service = {
            "name": "s",
            "run": [sys.executable, "-c", code, self.path, self.out],
            "ready": {"line": "up"},
        }
        unit = {"name": "a", "plain": True, "run": self.py("pass")}
        code, _ = self.run_job([unit], header=self.header(services=[service]))
        self.assertEqual(code, 0, self.said)
        self.assertEqual(self.seen()[0], "held")
        with open(last, encoding="utf-8") as f:
            self.assertEqual(json.load(f)[0], "held")
        self.assertTrue(self.free())


class Strays(unittest.TestCase):
    """What is put back in a job that the install manager's launcher let leave
    (lanebase/launchers.py)."""

    @staticmethod
    def table(parents, began):
        """What `win.process_table` gives."""
        return {pid: (began[pid], 0.0, parent, "x.exe") for pid, parent in parents.items()}

    def test_the_launcher_s_tree_is_followed_and_only_what_is_outside_is_taken(self):
        from lanebase.launchers import strays

        # 10, a launcher in the job, started 11 (out), which started 12 (out) and 13 (in);
        # 13 started 14 (out). 20 is in the job and no launcher: its child 21 is not followed.
        # 15 has 11's number as its parent but began before 11: another process's child.
        parents = {10: 1, 11: 10, 12: 11, 13: 11, 14: 13, 15: 11, 20: 1, 21: 20, 0: 0}
        began = {10: 10, 11: 20, 12: 30, 13: 30, 14: 40, 15: 5, 20: 10, 21: 20, 0: 0}
        got = strays(self.table(parents, began), {10, 13, 20}, [10])
        self.assertEqual(sorted(got), [11, 12, 14])
        # A launcher that a process in the job started is outside it, as is what it starts: 30,
        # started by 20, and 31. 40's parent is not in the job; 50 has 20's number as its parent
        # but began before it.
        parents.update({30: 20, 31: 30, 40: 1, 41: 40, 50: 20})
        began.update({30: 50, 31: 60, 40: 50, 41: 60, 50: 5})
        got = strays(self.table(parents, began), {10, 13, 20}, [10, 30, 40, 50])
        self.assertEqual(sorted(got), [11, 12, 14, 30, 31])

    def test_a_program_is_read_once_and_again_where_its_number_has_passed_on(self):
        from lanebase.launchers import LAUNCHERS, Look

        one = "C:\\Program Files" + LAUNCHERS[0].upper() + "Manager_1\\python.exe"
        paths, read, table = {5: "C:\\x.exe", 6: one, 7: None}, [], {}

        def image(pid):
            read.append(pid)
            return paths[pid]

        look = Look(lambda: table, image)
        table = self.table({5: 1, 6: 5, 7: 1}, {5: 1, 6: 2, 7: 3})
        self.assertEqual(look(), (table, [6]))
        self.assertEqual(look()[1], [6])
        self.assertEqual(sorted(read), [5, 6, 7])
        # A table that could not be had forgets nothing.
        table = {}
        self.assertEqual(look(), ({}, []))
        # 5 ended between two looks, and a launcher has its number.
        table = self.table({5: 1, 6: 5}, {5: 9, 6: 2})
        paths[5] = one
        self.assertEqual(sorted(look()[1]), [5, 6])
        self.assertEqual(sorted(read), [5, 5, 6, 7])

    class Job:
        """A job object with these processes, that Windows lets nothing be put in."""

        def __init__(self, *pids):
            self.inside, self.held = set(pids), {}

        def pids(self):
            return list(self.inside)

        def take(self, pid):
            return False

    def keeper(self, *jobs):
        """A keeper whose steps the test makes, of a machine whose table is `self.now`: 10 is in
        the job, and 90 is another's launcher. Its looks are counted in `self.looks`."""
        from lanebase import launchers, win

        self.looks, self.now = 0, {10: 1, 90: 1}

        def table():
            self.looks += 1
            return self.table(self.now, {pid: pid for pid in self.now})

        for name in ("open_process", "exited"):  # no pid here is a real one's
            patch = mock.patch.object(win, name, lambda _: None)
            patch.start()
            self.addCleanup(patch.stop)
        k = launchers.Keeper(
            launchers.Look(table, lambda pid: launchers.LAUNCHERS[0] if pid >= 30 else "x.exe")
        )
        k._start = lambda: None
        for job in jobs:
            k.watch(job)
        return k

    def test_one_that_relies_on_another_looks_only_for_a_launcher_of_its_own(self):
        k = self.keeper(self.Job(10))
        k.step()
        k.step()
        self.assertEqual(self.looks, 2)  # alone it looks each time
        k.rely("s")
        k.step()
        self.assertEqual((self.looks, k.rests()), (3, True))  # once more, so that no gap is left
        k.hear(90, 1)
        k.step()
        self.assertEqual(self.looks, 3)  # it is another's
        self.now[30] = 10
        k.hear(30, 10)
        k.step()
        k.step()
        self.assertEqual((self.looks, k.rests()), (5, False))  # as long as it runs
        del self.now[30]
        k.step()
        k.step()
        self.assertEqual((self.looks, k.rests()), (6, True))
        k.rely_no_more("s")
        k.step()
        self.assertEqual((self.looks, k.rests()), (7, False))

    def test_a_table_that_cannot_be_had_does_not_end_the_looking(self):
        k = self.keeper(self.Job(10))
        k.rely("s")
        there, self.now = self.now, {}
        k.step()
        self.assertFalse(k.rests())
        self.now = there
        k.step()
        self.assertTrue(k.rests())

    def test_who_listens_is_told_once_of_each_launcher_with_no_job_to_watch(self):
        k, told = self.keeper(), []
        k.step()
        self.assertEqual(self.looks, 0)
        k.listen("w", lambda *seen: told.append(seen), None)
        k.rely("s")  # a Drover in the same process does not stop it
        k.step()
        self.now[30] = 10
        k.step()
        k.step()
        self.assertEqual(told, [(90, 1), (30, 10)])
        k.unlisten("w")
        k.step()
        self.assertEqual(self.looks, 3)

    @unittest.skipUnless(os.name == "nt", "job objects are Windows'")
    def test_a_job_that_is_not_kept_is_not_watched(self):
        from lanebase.launchers import KEEPER
        from lanebase.win import JobObject

        plain, kept = JobObject.new(), JobObject.new(keep=True)
        try:
            self.assertNotIn(plain, KEEPER._jobs)
            self.assertIn(kept, KEEPER._jobs)
        finally:
            plain.close()
            kept.close()
        self.assertNotIn(kept, KEEPER._jobs)


@unittest.skipUnless(
    os.environ.get("DROVER_TEST_WSL") == "1", "starts WSL: set DROVER_TEST_WSL=1 to run it"
)
class Groups(unittest.TestCase):
    """The cgroup of a copy inside the real WSL (topics/wsl-timing.md)."""

    tearDown, run_job, results = Run.tearDown, Run.run_job, Run.results

    def setUp(self):
        Run.setUp(self)
        self.addCleanup(WslTrace(self.said).stop)

    def job(self, user, *procs):
        return self.run_job(
            [dict(p, host="wsl") for p in procs],
            width=6,
            header={"version": "0.17", "wsl": {"distro": "Ubuntu-24.04", "user": user}},
        )

    def inside(self, script, *args):
        """What a script says inside WSL, as root."""
        head = ["wsl.exe", "-d", "Ubuntu-24.04", "-u", "root", "--exec", "sh", "-c", script, "sh"]
        done = subprocess.run(
            head + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True
        )
        return done.stdout.split()

    # Says its group and the weight of it.
    SAYS = "g=/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup); echo group $g $(cat $g/cpu.weight)"

    def log(self, name):
        with open(os.path.join(self.dir, "logs", name + ".log"), encoding="utf-8") as f:
            return f.read()

    def test_the_weight_and_what_is_left_running(self):
        # `left` leaves a process behind that has left its session, and `sees` finds it running,
        # as on Windows; with the job it goes. `stuck` is ended by Drover, and what it left goes
        # then: `after` finds it gone. Each sleeps for a time of its own, to be known by.
        n = 1000 + os.getpid() % 30000
        left, stuck = "%d.25" % n, "%d.75" % n
        runs = "sleep %s"
        find = "pgrep -fx 'sleep %s' >/dev/null && echo is-there || echo is-gone"
        quiet = " >/dev/null 2>&1 </dev/null &"

        def sh(name, script, **more):
            return dict({"name": name, "plain": True, "run": ["sh", "-c", script]}, **more)

        def ended(name):
            return [{"name": name, "ended": True}]

        self.addCleanup(self.inside, "pkill -fx 'sleep %s'; pkill -fx 'sleep %s'" % (left, stuck))
        code, rec = self.job(
            "root",
            sh("left", self.SAYS + "; setsid " + runs % left + quiet + " sleep 0.3"),
            sh("sees", find % left, after=["left"]),
            sh("quick", self.SAYS, priority="timing"),
            sh("wide", self.SAYS, width=[3, 3]),
            sh("stuck", "setsid " + runs % stuck + quiet + " sleep 60", defaults={"wall": 2}),
            sh("after", "sleep 2; " + find % stuck, after=ended("stuck")),
        )
        self.assertEqual((code, rec["errors"]), (1, []), self.said)
        # The one warning WSL has left is of CPU limits, and none is set.
        self.assertEqual(rec["warnings"], [])
        got = self.results(rec)
        self.assertEqual({k for k, v in got.items() if v != "pass"}, {"stuck"}, got)
        said = {k: self.log(k).split("group ")[1].split()[:2] for k in ("left", "quick", "wide")}
        self.assertEqual([said[k][1] for k in said], ["100", "10000", "300"], said)
        self.assertEqual(len({g for g, _ in said.values()}), 3, said)
        self.assertIn("is-there", self.log("sees"))
        self.assertIn("is-gone", self.log("after"))
        # Nothing of the job is left: no process and no group.
        self.assertEqual(self.inside(find % left), ["is-gone"])
        job = said["left"][0].rsplit(".", 1)[0]
        self.assertEqual(self.inside('ls -d "$1"* 2>/dev/null', job), [])

    def test_a_listed_timing_unit_has_the_weight_while_it_runs(self):
        fixture = jobfile.to_wsl(os.path.join(HERE, "fixtures", "weight.py"))
        code, rec = self.job("root", {"name": "p", "run": ["python3", "-B", fixture]})
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), self.said)
        said = dict(re.findall(r"(\w+) weighs (\d+)", self.log("p.1")))
        self.assertEqual(said, {"a": "100", "quick": "10000", "b": "200"})

    def test_the_cpu_time_is_measured_and_limited(self):
        # A grandchild in a session of its own burns it. Each burns less than a second, but the
        # one that is ended.
        burn = "import time\nwhile time.process_time() < %s: pass"
        child = "import subprocess,sys\nsubprocess.run(['setsid','-w',sys.executable,'-c',%r])"

        def py(name, secs, **more):
            run = ["python3", "-c", child % (burn % secs)]
            return dict({"name": name, "plain": True, "run": run}, **more)

        began = time.monotonic()
        code, rec = self.job(
            "root",
            py("some", 0.8),
            py("runs-away", 120, defaults={"cpu": 2}),
            {
                "name": "p",
                "run": [
                    "python3",
                    "-B",
                    jobfile.to_wsl(os.path.join(HERE, "fixtures", "burns.py")),
                ],
            },
        )
        self.assertLess(time.monotonic() - began, 60)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (1, [], []), self.said)
        self.assertEqual(
            self.results(rec),
            {"some": "pass", "runs-away": "error", "p/none": "pass", "p/some": "pass"},
            self.said,
        )
        cpu = {u["name"]: u["cpu"] for u in rec["units"]}
        for unit, low, high in (("some", 0.8, 1.6), ("p/none", 0, 0.3), ("p/some", 0.6, 1.2)):
            self.assertTrue(low <= cpu[unit] <= high, (unit, cpu))
        self.assertTrue(2 < cpu["runs-away"] < 6, cpu)
        self.assertGreaterEqual(rec["cpu"], cpu["some"] + cpu["runs-away"] + cpu["p/some"])

    def test_the_cpu_time_of_units_at_once_is_each_its_own(self):
        # fixtures/slotburns.py: each unit's children burn a time of their own beside the others'.
        fixture = jobfile.to_wsl(os.path.join(HERE, "fixtures", "slotburns.py"))
        left = "%d.125" % (1000 + os.getpid() % 30000)  # a time of its own, to be known by
        self.addCleanup(self.inside, "pkill -fx 'sleep %s'" % left)
        began = time.monotonic()
        code, rec = self.job("root", {"name": "p", "run": ["python3", "-B", fixture, left]})
        self.assertLess(time.monotonic() - began, 60)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (1, [], []), self.said)
        got = self.results(rec)
        self.assertEqual({k for k, v in got.items() if v != "pass"}, {"p/away"}, self.said)
        cpu = {u["name"]: u["cpu"] for u in rec["units"]}
        for unit, low, high in (
            ("none", 0, 0.2),
            ("missing", 0, 0.2),
            ("runs", 0.4, 0.8),
            ("popen", 0.8, 1.4),
            ("away", 2, 8),
        ):
            self.assertTrue(low <= cpu["p/" + unit] <= high, (unit, cpu))
        self.assertGreaterEqual(rec["cpu"], sum(cpu.values()) - 0.2)
        # The group that `leaves` left something in is gone with the job's.
        self.assertEqual(self.inside("pgrep -fx 'sleep %s'" % left), [])
        group = self.log("p.1").split("home is ")[1].split()[0]
        self.assertEqual(self.inside('ls -d "$1"* 2>/dev/null', group.rsplit(".", 1)[0]), [])

    def test_a_user_who_is_not_root_is_run_and_warned(self):
        one = {"name": "p", "plain": True, "priority": "timing", "run": ["id", "-u"]}
        # After a job of root's, which may be the one that makes /tmp/drover.
        self.assertEqual(self.job("root", one)[0], 0, self.said)
        code, rec = self.job("nobody", one)
        self.assertEqual((code, rec["errors"]), (0, []), self.said)
        self.assertEqual(len(rec["warnings"]), 1, rec["warnings"])
        self.assertIn("its user is not root", rec["warnings"][0])


# Visual Studio 18's, or off Windows one that pip put beside this Python: Ubuntu's own is older.
NINJA = os.environ.get("DROVER_TEST_NINJA") or (
    os.path.join(
        os.environ.get("ProgramFiles", "C:/Program Files"),
        "Microsoft Visual Studio",
        "18",
        "Community",
        "Common7",
        "IDE",
        "CommonExtensions",
        "Microsoft",
        "CMake",
        "Ninja",
        "ninja.exe",
    )
    if sys.platform == "win32"
    else os.path.join(os.path.dirname(sys.executable), "ninja")
)


@unittest.skipUnless(supported.NINJA.on(), "ninja's builds are followed on Windows and Linux")
class Ninja(unittest.TestCase):
    """A ninja build under the runner: its width follows the lanes that the units leave it."""

    setUp, tearDown, run_job, fx, py, results = (
        Run.setUp,
        Run.tearDown,
        Run.run_job,
        Run.fx,
        Run.py,
        Run.results,
    )

    def test_a_token_on_its_way_back_is_not_asked_for_again(self):
        # Three edges ended together. The thread that waits for two tokens has them, and the
        # runner has not read of it; the third lies there for a moment, until ninja starts its
        # next edge. It was taken as well, and the build was left one lane short.
        import queue

        from drover.builds import Builds
        from drover.run import Jobserver

        posted, sent = queue.Queue(), []
        js = Jobserver(posted.put)
        self.addCleanup(js.close)
        js.key, js.level, js.sparing = "build", 1, True
        js.tokens = [[k, -1] for k in (1, 2, 3)]
        js.put(3)
        js.reclaim(2)
        for _ in range(2):
            self.assertEqual(posted.get(timeout=10)[:2], ("token", js))
        port = type(
            "Port",
            (),
            {
                "token_done": staticmethod(sent.append),
                "trace": staticmethod(lambda text: None),
                "withdraw_tokens": staticmethod(lambda js: None),
            },
        )
        Builds(port).settle(js, time.perf_counter())
        self.assertEqual((sent, js.take(2)), ([], 0))
        js.reclaim(2)
        with self.assertRaises(queue.Empty):
            posted.get(timeout=0.3)
        # Once they are read of, the third is there for who asks for it.
        for _ in range(2):
            js.arrived()
        self.assertEqual((js.out, js.came, js.take(1), js.out), (1, 0, 1, 0))

    def test_a_wait_that_is_called_off_again_and_again_loses_no_token(self):
        # On Linux the thread is called off by a signal, which may come before it is in its read.
        import queue

        from drover.run import Jobserver

        posted = queue.Queue()
        js = Jobserver(posted.put)
        self.addCleanup(js.close)
        for i in range(200):
            js.put(1)
            js.reclaim(1)
            if i % 3 == 0:
                time.sleep(0.001)
            js.reclaim(0)
            for _ in range(js.came):
                posted.get(timeout=10)
                js.arrived()
            js.take(1)
            self.assertEqual((js.out, js.came), (0, 0), i)

    def test_the_wait_for_tokens_is_lowered_and_raised(self):
        import queue

        from drover.run import Jobserver

        posted = queue.Queue()
        js = Jobserver(posted.put)
        self.addCleanup(js.close)
        for n in (2, 0, 3, 1, 0, 1):
            js.reclaim(n)
            self.assertTrue(js.asked(n))
        # A thread that waits for as many is left to it: one that stands still for a moment may
        # miss the token that ninja gives back in it.
        still, js._still = js._still, lambda: self.fail("the thread was disturbed")
        self.assertEqual((js.take(1), js.asked(1)), (0, True))
        js._still = still
        js.put(2)
        posted.get(timeout=10)
        with self.assertRaises(queue.Empty):
            posted.get(timeout=0.3)
        js.arrived()
        self.assertEqual((js.out, js.came, js.take(2)), (1, 0, 1))

    def build_beside_units(self, build, width=4):
        """A build, and a process of nine units (three at once, 0.4 s each) that starts 1.2 s
        after the build has run three edges at once. Returns the result, and who ran when by
        the notes the edges and units wrote.

        Nothing here is after a fixed time: `delay` holds its lane until the edges' notes show
        three at once (any three: a real build's long edge is one of them, so the prefix it
        watches for is empty), and each unit holds its lane until the units' notes show three
        at once (fixtures/unit.py, fixtures/runfx.py), 30 s at most. So the figures do not depend on
        how fast the lanes come under load (topics/ninja-build-flake.md)."""
        times = os.path.join(self.dir, "times")
        os.mkdir(times)
        aside = os.path.join(self.dir, "delay")
        os.mkdir(aside)
        code, rec = self.run_job(
            [
                dict(build, name="build", plain=True, tool="ninja"),
                {
                    "name": "delay",
                    "plain": True,
                    "run": [
                        sys.executable,
                        os.path.join(HERE, "fixtures", "unit.py"),
                        aside,
                        "delay",
                        "1.2",
                        times,
                        "",
                        "3",
                    ],
                },
                {"name": "units", "run": self.fx("timed"), "after": ["delay"]},
            ],
            width=width,
            header={"env": {"DROVER_TEST_TIMES": times}},
        )
        events = []
        for note in os.listdir(times):
            what, name, t = note.split()
            events.append((float(t), 1 if what[0] == "+" else -1, what[1:]))
        return code, rec, sorted(events)

    def fake(self, kind, edges, secs):
        return {
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "fakeninja.py"),
                kind,
                str(edges),
                str(secs),
            ]
        }

    def test_a_builds_first_tokens_are_there_before_it_starts(self):
        # Ninja looks at the semaphore as it starts and then not until an edge ends. A run
        # alone puts a build's first tokens before it makes the build's process, so a put
        # that is slow, as under load, delays the build and does not narrow it: its four
        # edges of 1.5 s all start before one has ended (topics/ninja-build-flake.md).
        import drover.run

        put, first = drover.run.Jobserver.put, []

        def late(js, n):
            if n and not first:
                first.append(n)
                time.sleep(1.0)
            return put(js, n)

        drover.run.Jobserver.put = late
        self.addCleanup(setattr, drover.run.Jobserver, "put", put)
        times = os.path.join(self.dir, "times")
        os.mkdir(times)
        code, rec = self.run_job(
            [dict(self.fake("new", 4, 1.5), name="build", plain=True, tool="ninja")],
            width=4,
            header={"env": {"DROVER_TEST_TIMES": times}},
        )
        with open(os.path.join(self.dir, "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (self.said, lanes))
        notes = [note.split() for note in os.listdir(times)]
        starts = [float(t) for what, name, t in notes if what == "+edge"]
        ends = [float(t) for what, name, t in notes if what == "-edge"]
        self.assertEqual(len(starts), 4)
        self.assertLess(max(starts), min(ends), lanes)
        build = [u for u in rec["units"] if u["name"] == "build"][0]["build"]
        self.assertEqual(build["widest"], 4)

    def lanes_moved(self, rec, events, width):
        with open(os.path.join(self.dir, "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        now = {"edge": 0, "unit": 0}
        first_unit = min(t for t, d, k in events if k == "unit")
        last_unit = max(t for t, d, k in events if k == "unit")
        most = before = beside = narrow = after = 0
        for t, d, kind in events:
            now[kind] += d
            most = max(most, now["edge"] + now["unit"])
            if t < first_unit:
                before = max(before, now["edge"])
            elif t > last_unit:
                after = max(after, now["edge"])
            else:
                beside = max(beside, now["unit"])
                if now["unit"] == 3:
                    narrow = max(narrow, now["edge"])
        # Never more at once than the width; all of it to the build while it was alone (but for
        # the lane of `delay`, while that ran); three lanes to the units when they came, which
        # left the build one; and the lanes back to the build when the units were done.
        self.assertLessEqual(most, width, lanes)
        self.assertGreaterEqual(before, width - 1, lanes)
        self.assertEqual((beside, narrow, after), (3, width - 3, width), lanes)
        self.assertIn("back from the build", lanes)
        with open(os.path.join(self.dir, "logs", "build.log")) as f:
            self.assertNotIn("@drover-ninja", f.read())

    def test_lanes_go_to_the_units_and_come_back(self):
        code, rec, events = self.build_beside_units(self.fake("new", 60, 0.3))
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), self.said)
        self.assertEqual(rec["counts"]["pass"], 11)
        build = [u for u in rec["units"] if u["name"] == "build"][0]["build"]
        self.assertEqual(build, {"edges": 60, "of": 60, "widest": 4})
        self.lanes_moved(rec, events, 4)

    def test_a_ninja_that_first_regenerates_its_manifest_is_not_ended(self):
        # C27: the pass that brings the manifest up to date prints status lines before ninja
        # says it found the jobserver.
        code, rec, events = self.build_beside_units(self.fake("regen", 60, 0.3))
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), self.said)
        self.lanes_moved(rec, events, 4)

    def test_a_ninja_that_ignores_the_jobserver_one_edge_at_a_time_is_let_run(self):
        code, rec = self.run_job(
            [dict(self.fake("slow", 4, 0.1), name="build", plain=True, tool="ninja")],
            header={"env": {"DROVER_TEST_TIMES": self.dir}},
        )
        self.assertEqual((code, rec["errors"]), (0, []), self.said)
        self.assertTrue(
            any("ran one edge at a time" in w for w in rec["warnings"]), rec["warnings"]
        )
        build = [u for u in rec["units"] if u["name"] == "build"][0]["build"]
        self.assertEqual(build["widest"], 1)

    def test_a_ninja_that_ignores_the_jobserver_is_ended(self):
        code, rec, events = self.build_beside_units(self.fake("old", 12, 0.5))
        self.assertEqual(code, 2)
        self.assertTrue(any("does not take its width" in e for e in rec["errors"]), rec["errors"])
        got = self.results(rec)
        self.assertEqual((got["build"], got["units/timed0"]), ("error", "pass"))
        # It was ended at its first finished edge, 0.5 s in; the bound leaves time for a slow
        # start-up of the program on a full machine.
        self.assertLess([u for u in rec["units"] if u["name"] == "build"][0]["wall"], 3.0)

    @unittest.skipUnless(os.path.exists(NINJA), "needs ninja 1.13 or later: set DROVER_TEST_NINJA")
    def test_a_real_ninja(self):
        def slash(path):
            return path.replace(chr(92), "/")

        lines = [
            "rule work",
            '  command = "%s" "%s" $out $secs'
            % (slash(sys.executable), slash(os.path.join(HERE, "fixtures", "edge.py"))),
            "",
            "build long.out: work",
            "  secs = 3.5",
        ]
        for i in range(40):
            lines += ["build e%02d.out: work" % i, "  secs = %g" % (0.25 + 0.05 * (i % 4))]
        with open(os.path.join(self.dir, "build.ninja"), "w") as f:
            f.write("".join(line + chr(10) for line in lines))
        code, rec, events = self.build_beside_units({"run": [NINJA]})
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), self.said)
        self.lanes_moved(rec, events, 4)

    @unittest.skipUnless(os.path.exists(NINJA), "needs ninja 1.13 or later: set DROVER_TEST_NINJA")
    def test_a_real_ninja_that_first_regenerates_its_manifest(self):
        # C27. The manifest is older than what it is made from, so ninja first runs the rule
        # that makes it, and only then says that it found the jobserver.
        def slash(path):
            return path.replace(chr(92), "/")

        lines = [
            "rule regen",
            '  command = "%s" -c "import os, time; time.sleep(0.3); '
            "os.utime('build.ninja')\"" % slash(sys.executable),
            "  generator = 1",
            "  description = Re-running the generator",
            "build build.ninja: regen made-from",
            "",
            "rule work",
            '  command = "%s" "%s" $out $secs'
            % (slash(sys.executable), slash(os.path.join(HERE, "fixtures", "edge.py"))),
            "",
            "build long.out: work",
            "  secs = 3.5",
        ]
        for i in range(40):
            lines += ["build e%02d.out: work" % i, "  secs = %g" % (0.25 + 0.05 * (i % 4))]
        with open(os.path.join(self.dir, "build.ninja"), "w") as f:
            f.write("".join(line + chr(10) for line in lines))
        time.sleep(0.2)
        open(os.path.join(self.dir, "made-from"), "w").close()
        code, rec, events = self.build_beside_units({"run": [NINJA]})
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), self.said)
        self.lanes_moved(rec, events, 4)
        with open(os.path.join(self.dir, "logs", "build.log")) as f:
            self.assertIn("Jobserver mode detected", f.read())


# A Drover whose ending stands still: what ends a process never returns.
STUCK_END = (
    "import sys, time\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import drover.run, drover.start\n"
    "drover.run.END_STEP = 1.0\n"
    "drover.start.Copy.end = lambda copy: time.sleep(600)\n"
    "sys.exit(drover.run.run(sys.argv[2], logs=sys.argv[3], warden=False))\n"
)
# A unit that says which process it is, and stays.
STAYS = "import os, sys, time\nopen(sys.argv[1], 'w').write(str(os.getpid()))\ntime.sleep(600)\n"


class Backstop(unittest.TestCase):
    """Lanes a plain process claims and leaves idle, in a run with no Warden."""

    setUp, tearDown, run_job, py, results = (
        Run.setUp,
        Run.tearDown,
        Run.run_job,
        Run.py,
        Run.results,
    )

    def test_the_checker_knows_the_field(self):
        from drover.jobfile import check

        def problems(version="0.16", **more):
            path = os.path.join(self.dir, "c.json")
            process = dict({"name": "p", "plain": True, "run": self.py("pass")}, **more)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(
                    {"project": "t", "job": "j", "version": version, "processes": [process]}, f
                )
            return " ".join(x.text for x in check(path)[1])

        self.assertEqual(problems(backstop=4), "")
        self.assertEqual(problems(backstop=0), "")
        self.assertEqual(problems(backstop=4, width=[1, 4]), "")
        self.assertIn("came with version 0.16", problems("0.15", backstop=4))
        for bad in (-1, 1.5, True, "4"):
            self.assertIn("must be a whole number of lanes", problems(backstop=bad), bad)
        self.assertIn("applies to a plain process only", problems(backstop=4, plain=False))
        self.assertIn("does not apply to a ninja build", problems(backstop=4, tool="ninja"))
        self.assertIn("a process that `follows`", problems(backstop=4, width=[1, 4], follows=True))
        # For the units a process lists, in its `defaults` (2026-12-20).
        listed = dict(plain=False, defaults={"backstop": 2})
        self.assertIn("came with version 0.23", problems("0.22", **listed))
        self.assertEqual(problems("0.23", **listed), "")
        self.assertIn("says `backstop` itself", problems("0.23", defaults={"backstop": 2}))
        for bad in (-1, 1.5, True, "4"):
            said = problems("0.23", plain=False, defaults={"backstop": bad})
            self.assertIn("`backstop` is a whole number, 0 or more", said, bad)

    def test_a_listed_unit_says_its_own_over_its_processs(self):
        from drover.droverish import UnitSpec

        defaults = {"backstop": 2}
        for entry, want in (({}, 2), ({"backstop": 0}, 0), ({"backstop": 3, "w": 2}, 3)):
            spec, wrong, unknown = UnitSpec.read(dict(entry, name="u"), defaults)
            self.assertEqual((spec.backstop, wrong, unknown), (want, [], []))
        for bad in (-1, 1.5, True, "4", None):
            wrong = UnitSpec.read({"name": "u", "backstop": bad})[1]
            self.assertEqual(len(wrong), 1, bad)
            self.assertIn("`backstop` is a whole number, 0 or more", wrong[0])

    def test_alone_the_lanes_come_off_the_runs_width_and_the_process_is_not_told(self):
        # Four lanes: `p` claims two beside its own, so one unit at a time runs beside it.
        # `p` holds until two of the units have run, 30 s at most: under load they start
        # late, and a fixed second and a half saw only one of them. Each writes a file of its own:
        # two that append to one at the same moment write over each other on Windows.
        note = (
            "import os, sys, time\n"
            "t = time.time()\n"
            "time.sleep(float(sys.argv[2]))\n"
            "def ran():\n"
            "    return sum(1 for n in os.listdir(sys.argv[1]) if n[0] == 'u')\n"
            "end = time.time() + 30\n"
            "while ran() < int(sys.argv[4]) and time.time() < end:\n"
            "    time.sleep(0.02)\n"
            "with open(os.path.join(sys.argv[1], sys.argv[3]), 'w') as f:\n"
            "    f.write('%r %r %s' % (t, time.time(), os.environ['DROVER_WIDTH']))\n"
        )
        log = os.path.join(self.dir, "log")
        os.mkdir(log)

        def unit(name, secs, need=0, **more):
            return dict(
                {
                    "name": name,
                    "plain": True,
                    "run": [sys.executable, "-c", note, log, str(secs), name, str(need)],
                },
                **more,
            )

        code, rec = self.run_job(
            [unit("p", 0, need=2, backstop=2)]
            + [unit("u%d" % i, 0.3) for i in range(4)]
            # `wide` comes after the units too: under load they start late, and one still
            # running beside it left it one lane.
            + [unit("wide", 0.1, backstop=1, width=[1, 2], after=["p", "u0", "u1", "u2", "u3"])],
            width=4,
            header={"version": "0.16"},
        )
        self.assertEqual(code, 0, self.said)
        ran = {}
        for name in os.listdir(log):
            with open(os.path.join(log, name), encoding="utf-8") as f:
                a, b, w = f.read().split()
            ran[name] = (float(a), float(b), w)
        self.assertEqual((ran["p"][2], ran["wide"][2]), ("1", "2"), ran)
        inside = sorted(v[:2] for n, v in ran.items() if n[0] == "u" and v[0] < ran["p"][1])
        self.assertGreaterEqual(len(inside), 2, ran)
        for one, two in zip(inside, inside[1:], strict=False):
            self.assertGreaterEqual(two[0], one[1], ran)


@unittest.skipUnless(sys.platform == "win32", "priority classes are Windows'")
class Priority(unittest.TestCase):
    """`batch` and `timing` (owner, 2026-12-11), in a run with no Warden."""

    setUp, tearDown, run_job, py, results = (
        Run.setUp,
        Run.tearDown,
        Run.run_job,
        Run.py,
        Run.results,
    )
    BELOW, NORMAL, ABOVE = 0x4000, 0x20, 0x8000
    # The interpreter itself: the install manager's `python` starts it in a job that what it
    # starts leaves again, and the priority with it.
    RUN = [
        getattr(sys, "_base_executable", sys.executable),
        os.path.join(HERE, "fixtures", "priority.py"),
    ]

    def notes(self):
        folder = os.path.join(self.dir, "notes")
        os.makedirs(folder, exist_ok=True)
        return folder

    def plain(self, name, secs=0.1, after=None, **more):
        """A plain unit that notes itself; with `after`, it ends only once that one has begun."""
        args = [self.notes(), "unit", name, str(secs)] + ([after] if after else [])
        return dict({"name": name, "plain": True, "run": self.RUN + args}, **more)

    def lister(self, units, slots=1, secs=0.1, **more):
        """A process that speaks Droverish, and runs up to `slots` of its units at once."""
        path = os.path.join(self.dir, "units.json")
        with open(path, "w") as f:
            json.dump(units, f)
        return dict(
            {"name": "p", "run": self.RUN + [self.notes(), "list", path, str(slots), str(secs)]},
            **more,
        )

    def ran(self):
        out = {}
        for name in os.listdir(self.notes()):
            with open(os.path.join(self.notes(), name)) as f:
                out[name] = tuple(json.load(f))
        return out

    def classes(self):
        return {n: v[:2] for n, v in self.ran().items()}

    def test_the_checker_knows_the_field(self):
        from drover.jobfile import check

        def problems(version="0.17", header=None, **more):
            path = os.path.join(self.dir, "c.json")
            process = dict({"name": "p", "plain": True, "run": self.py("pass")}, **more)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(
                    dict(
                        {"project": "t", "job": "j", "version": version, "processes": [process]},
                        **(header or {}),
                    ),
                    f,
                )
            job, found = check(path)[:2]
            return job.processes[0].priority if not found else " ".join(x.text for x in found)

        self.assertEqual(problems(), "batch")
        self.assertEqual(problems(priority="timing"), "timing")
        self.assertEqual(problems(header={"priority": "timing"}), "timing")
        self.assertEqual(problems(header={"priority": "timing"}, priority="batch"), "batch")
        self.assertEqual(problems(priority="batch", defaults={"priority": "timing"}), "timing")
        self.assertIn("must be `batch` or `timing`", problems(priority="high"))
        self.assertIn("came with version 0.17", problems("0.16", priority="timing"))
        self.assertIn("came with version 0.17", problems("0.16", header={"priority": "timing"}))
        self.assertIn("cannot have priority `timing`", problems(priority="timing", tool="ninja"))
        self.assertIn(
            "cannot have priority `timing`",
            problems(header={"priority": "timing"}, width=[1, 2], follows=True),
        )
        for more in (
            {"header": {"needs": ["system-load"]}},
            {"holds": ["system-load"]},
            {"defaults": {"needs": [{"name": "system-load"}]}},
        ):
            self.assertIn("does not run under system load", problems(priority="timing", **more))

    def test_a_plain_process_and_what_it_starts_have_the_priority(self):
        code, rec = self.run_job(
            [
                self.plain("a"),
                self.plain("b", priority="batch"),
                self.plain("c", priority="batch", sensitive=True),
            ],
            width=1,
            header={"version": "0.17", "priority": "timing"},
        )
        self.assertEqual(code, 0, self.said)
        self.assertEqual(
            self.classes(),
            {
                "a": (self.ABOVE, self.ABOVE),
                "b": (self.BELOW, self.BELOW),
                "c": (self.NORMAL, self.NORMAL),
            },
        )

    def test_a_process_is_raised_for_its_timing_units_alone(self):
        units = [
            {"name": "u0"},
            {"name": "t1", "priority": "timing"},
            {"name": "u2"},
            {"name": "t3", "priority": "timing"},
            {"name": "u4"},
        ]
        code, rec = self.run_job([self.lister(units)], width=1, header={"version": "0.17"})
        self.assertEqual(code, 0, self.said)
        self.assertEqual(
            self.classes(),
            {
                n: (self.ABOVE,) * 2 if n[0] == "t" else (self.BELOW,) * 2
                for n in ("u0", "t1", "u2", "t3", "u4")
            },
        )

    def test_a_timing_unit_has_its_process_to_itself(self):
        units = (
            [{"name": "u%d" % i} for i in range(4)]
            + [{"name": "t", "priority": "timing"}]
            + [{"name": "v%d" % i} for i in range(4)]
        )
        code, rec = self.run_job(
            [self.lister(units, slots=3, secs=0.3)], width=3, header={"version": "0.17"}
        )
        self.assertEqual(code, 0, self.said)
        ran = self.ran()
        self.assertEqual(ran["t"][:2], (self.ABOVE, self.ABOVE))
        _, _, began, ended = ran.pop("t")
        for n, (a, b, t, e) in ran.items():
            self.assertEqual((a, b), (self.BELOW, self.BELOW), n)
            self.assertTrue(e <= began or t >= ended, (n, ran))

    def test_alone_a_listed_units_backstop_comes_off_the_runs_width(self):
        # Four lanes and four slots: beside `b`, which claims two more, one unit at a time.
        units = [{"name": "b", "backstop": 2}] + [{"name": "u%d" % i} for i in range(4)]
        code, _ = self.run_job([self.lister(units, slots=4, secs=0.5)], width=4)
        self.assertEqual(code, 0, self.said)
        ran = self.ran()
        _, _, began, ended = ran.pop("b")
        beside = sorted(v[2:] for v in ran.values() if v[2] < ended and v[3] > began)
        for one, two in zip(beside, beside[1:], strict=False):
            self.assertGreaterEqual(two[0], one[1], ran)

    def test_alone_their_lanes_are_limited_within_the_run(self):
        import drover.alone

        self.addCleanup(setattr, drover.alone, "TIMING", drover.alone.TIMING)
        drover.alone.TIMING = 2
        code, rec = self.run_job(
            # The timing units end only once `u` has begun: so `u` is seen beside them however
            # slowly its process starts, where a start 1.1 s late failed this test under load (the
            # first release check of 0.30.0). Were `u` held back behind them, they would wait for
            # it in vain for 60 s, and end before it began.
            [self.plain("t%d" % i, 0.4, "u", priority="timing", backstop=1) for i in range(5)]
            + [self.plain("u", 0.1)],
            width=12,
            header={"version": "0.17"},
        )
        self.assertEqual(code, 0, self.said)
        ran = self.ran()
        marks = sorted(
            [(v[2], 1) for n, v in ran.items() if n != "u"]
            + [(v[3], -1) for n, v in ran.items() if n != "u"]
        )
        now = most = 0
        for _, d in marks:
            now += d
            most = max(most, now)
        self.assertEqual(most, 2, ran)
        self.assertLess(ran["u"][2], min(v[3] for n, v in ran.items() if n != "u"), ran)


class Follows(unittest.TestCase):
    """A plain process whose width follows the lanes, in a run with no Warden."""

    setUp, tearDown, run_job, py, results = (
        Run.setUp,
        Run.tearDown,
        Run.run_job,
        Run.py,
        Run.results,
    )
    V9 = {"version": "0.9"}

    def follower(self, mode, seconds=1.0, lag=0.0, width=(1, 4), name="tool", **more):
        self.log = os.path.join(self.dir, "widths.txt")
        return dict(
            {
                "name": name,
                "plain": True,
                "width": list(width),
                "follows": True,
                "env": {"FOLLOW_LOG": self.log},
                "run": [
                    sys.executable,
                    os.path.join(HERE, "fixtures", "follow.py"),
                    mode,
                    str(seconds),
                    str(lag),
                ],
            },
            **more,
        )

    def until(self, process, *widths, **of):
        """`process`, a stand-in of fixtures/follow.py, with its seconds counted from when it has
        been told `widths`, in that order; with `of`, {name: widths}, from when those have."""
        logs = {n: os.path.join(self.dir, "widths-%s.txt" % n) for n in of}
        want = [(logs[n], w) for n, w in of.items()]
        if widths:
            want.append((process["env"]["FOLLOW_LOG"], widths))
        process["env"]["FOLLOW_SEEN"] = "|".join(
            "%s=%s" % (log, ",".join(map(str, w))) for log, w in want
        )
        return process

    def widths(self):
        with open(self.log, encoding="utf-8") as f:
            return [int(line.split()[1]) for line in f if line.strip()]

    def test_the_checker_knows_the_field(self):
        from drover.jobfile import check

        def problems(process, version="0.9"):
            path = os.path.join(self.dir, "c.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(
                    {"project": "t", "job": "j", "version": version, "processes": [process]}, f
                )
            return [x.text for x in check(path)[1]]

        good = {
            "name": "p",
            "plain": True,
            "width": [1, 4],
            "follows": True,
            "run": self.py("pass"),
        }
        self.assertEqual(problems(good), [])
        self.assertIn("came with version 0.9", " ".join(problems(good, "0.8")))
        self.assertIn(
            "is for a process with a `width`",
            " ".join(problems({k: v for k, v in good.items() if k != "width"})),
        )
        self.assertIn(
            "applies to a plain process only",
            " ".join(problems({k: v for k, v in good.items() if k != "plain"})),
        )
        self.assertIn(
            "`follows` does not apply",
            " ".join(problems(dict({k: v for k, v in good.items() if k != "width"}, tool="ninja"))),
        )

    def test_it_starts_at_its_least_width_and_is_told_a_wider_one(self):
        code, rec = self.run_job([self.follower("greedy", 1.0)], width=6, header=self.V9)
        self.assertEqual((code, self.results(rec)), (0, {"tool": "pass"}), (rec, self.said))
        widths = self.widths()
        self.assertEqual((widths[0], max(widths)), (1, 4), widths)
        self.assertEqual(
            rec["units"][0]["follows"], {"least": 1, "most": 4, "widest": 4, "spoke": True}
        )
        self.assertEqual(rec["warnings"], [])
        with open(os.path.join(self.dir, "logs", "tool.log"), encoding="utf-8") as f:
            log = f.read()
        self.assertNotIn("@drover", log)  # its lines are kept out of the log
        self.assertIn("working", log)

    def test_it_is_never_told_more_than_the_runner_has(self):
        code, rec = self.run_job(
            [self.follower("greedy", 1.0, width=(2, 8))], width=3, header=self.V9
        )
        self.assertEqual(code, 0, (rec, self.said))
        self.assertEqual((self.widths()[0], max(self.widths())), (2, 3))

    def test_a_unit_that_waits_gets_its_lanes_back_at_the_process_s_word(self):
        # Three lanes. `tool` follows and takes what there is; `late` needs two lanes at once
        # and may start only when `first` is over: the tool is told a narrower width, keeps its
        # lanes for a while as long work does, and `late` starts when it has said it let go.
        late = os.path.join(self.dir, "late.txt")
        code, rec = self.run_job(
            [
                self.until(self.follower("greedy", 0.1, lag=0.5, width=(1, 3)), 2, 1, 3),
                {"name": "first", "plain": True, "run": self.py("import time; time.sleep(1)")},
                {
                    "name": "late",
                    "plain": True,
                    "width": [2, 2],
                    "after": ["first"],
                    "run": self.py(
                        "import time; open(r'%s', 'w').write(str(time.time())); "
                        "time.sleep(0.3)" % late
                    ),
                },
            ],
            width=3,
            header=self.V9,
        )
        self.assertEqual(
            (code, self.results(rec)),
            (0, {"tool": "pass", "first": "pass", "late": "pass"}),
            (rec, self.said),
        )
        widths = self.widths()
        self.assertEqual(widths[:3], [1, 2, 1], widths)  # first; beside `first`; for `late`
        self.assertEqual(widths[-1], 3, widths)  # and all of them when `late` is over
        with open(os.path.join(self.dir, "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertLess(lanes.index("(s) back from"), lanes.index("+ late"), lanes)
        for line in lanes.splitlines():  # never more lanes than there are
            used = line.split()[1].split("/")[0]
            self.assertLessEqual(int(used), 3, lanes)

    def test_lanes_it_could_not_be_told_of_come_back(self):
        # The review of 0.17.2, RU14. Four lanes: the two beside `tool` and `first` are given to
        # `tool`, which has closed its standard input. `rest` needs three, and `tool` runs until
        # `rest` has begun: it was given them only as `tool` ended, a minute later.
        note = "open(r'%s', 'a').write('width 3\\n')" % os.path.join(self.dir, "widths-rest.txt")
        code, rec = self.run_job(
            [
                self.until(self.follower("deaf", 0.1), rest=(3,)),
                {"name": "first", "plain": True, "run": self.py("import time; time.sleep(1)")},
                {
                    "name": "rest",
                    "plain": True,
                    "width": [3, 3],
                    "after": ["first"],
                    "run": self.py(note),
                },
            ],
            width=4,
            header=self.V9,
        )
        with open(os.path.join(self.dir, "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        self.assertEqual((code, rec["errors"]), (0, []), (rec, lanes))
        self.assertIn("token(s) back from the build", lanes)
        self.assertLess(lanes.index("+ rest"), lanes.index("- tool"), lanes)

    def test_a_process_that_says_nothing_keeps_its_least_width(self):
        code, rec = self.run_job([self.follower("silent", 0.5)], width=6, header=self.V9)
        self.assertEqual((code, self.results(rec)), (0, {"tool": "pass"}), (rec, self.said))
        self.assertEqual(self.widths(), [1])
        self.assertTrue(any("said no `held`" in w for w in rec["warnings"]), rec["warnings"])
        self.assertFalse(rec["units"][0]["follows"]["spoke"])

    def test_a_process_that_follows_and_holds_one_lane_is_no_breach(self):
        code, rec = self.run_job([self.follower("idle", 0.5)], width=6, header=self.V9)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (rec, self.said))

    def test_a_process_that_holds_more_than_its_width_is_ended(self):
        for mode, text in (
            ("breach", "it said it holds 2 lanes with a width of 1"),
            ("stale", "names a width of 8, which Drover never told it"),
            ("garbled", "does not give `held` and `width` as whole numbers"),
        ):
            with self.subTest(mode=mode):
                t0 = time.time()
                code, rec = self.run_job([self.follower(mode, 30.0)], width=6, header=self.V9)
                self.assertLess(time.time() - t0, 15)
                self.assertEqual(
                    (code, self.results(rec)), (2, {"tool": "error"}), (rec, self.said)
                )
                self.assertTrue(
                    any("does not keep to the width" in e and text in e for e in rec["errors"]),
                    rec["errors"],
                )
                self.assertEqual(rec["units"][0]["tries"], 1)

    # An even share between a job's builds (topics/following-width.md section 13). Before it
    # the first to speak had every lane, and the other its least width until the first ended.

    def named(self, name, mode, seconds, lag=0.0, delay=0.0, width=(1, 8), after=None, told=None):
        # `after` names the one that speaks first: this one waits until that one has been
        # told a width, and then its delay. By the delay alone the order went by which
        # process started first, and on a full machine that was once the wrong one.
        env = {"FOLLOW_LOG": os.path.join(self.dir, "widths-%s.txt" % name)}
        if after:
            env["FOLLOW_AFTER"] = os.path.join(self.dir, "widths-%s.txt" % after)
        if told:  # and until it has been told so many
            env["FOLLOW_AFTER_WIDTH"] = str(told)
        return {
            "name": name,
            "plain": True,
            "width": list(width),
            "follows": True,
            "env": env,
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "follow.py"),
                mode,
                str(seconds),
                str(lag),
                str(delay),
            ],
        }

    def told(self, name):
        with open(os.path.join(self.dir, "widths-%s.txt" % name), encoding="utf-8") as f:
            return [int(line.split()[1]) for line in f if line.strip()]

    def never_over(self, width):
        with open(os.path.join(self.dir, "logs", "lanes.log"), encoding="utf-8") as f:
            lanes = f.read()
        for line in lanes.splitlines():
            self.assertLessEqual(int(line.split()[1].split("/")[0]), width, lanes)
        return lanes

    def test_two_that_follow_come_to_an_even_share(self):
        # `a` speaks first and is told every lane; `b` speaks 0.3 s later.
        # Both go on for a second after they came to four each.
        even = {"a": (7, 4), "b": (1, 2, 3, 4)}
        b = self.named("b", "greedy", 1.0, lag=0.2, delay=0.3, after="a", told=7)
        code, rec = self.run_job(
            [
                self.until(self.named("a", "greedy", 1.0, lag=0.2), **even),
                self.until(b, **even),
            ],
            width=8,
            header=self.V9,
        )
        lanes = self.never_over(8)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (self.said, lanes))
        a, b = self.told("a"), self.told("b")
        self.assertIn(7, a, lanes)
        self.assertEqual(min(a[a.index(7) :]), 4, (a, lanes))  # it came down to four, no lower
        self.assertEqual(b[:4], [1, 2, 3, 4], (b, lanes))  # and `b` up to four, one by one

    def test_two_whose_held_dips_come_to_an_even_share(self):
        # Found by a trial with a real tool (topics/following-width.md section 16). A pool
        # says one lane fewer each time a worker ends and one more when the next has started.
        # Each such dip began the smaller one's half second anew, more often than every half
        # second, and took back what had been asked of the larger: the two stayed as they
        # began, or the larger was told its old width again.
        # `a` goes on for two seconds, some ten dips, after they came to four each, and `b`
        # outlasts it, since `a` would be told more once `b` is gone.
        even = {"a": (7, 4), "b": (1, 2, 3, 4)}
        b = self.named("b", "pool", 3.0, lag=0.3, delay=0.3, after="a", told=7)
        code, rec = self.run_job(
            [
                self.until(self.named("a", "pool", 2.0, lag=0.3), **even),
                self.until(b, **even),
            ],
            width=8,
            header=self.V9,
        )
        lanes = self.never_over(8)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (self.said, lanes))
        a, b = self.told("a"), self.told("b")
        self.assertIn(7, a, lanes)
        down = a[a.index(7) :]
        self.assertEqual(min(down), 4, (a, lanes))  # it came down to four, no lower
        self.assertEqual(down, sorted(down, reverse=True), (a, lanes))  # and was never raised
        self.assertEqual(b[:4], [1, 2, 3, 4], (b, lanes))

    def test_one_that_uses_one_lane_gives_the_rest_to_one_that_would_use_them(self):
        # `a` is told seven and holds one; `b`, which speaks later and ends first, has them
        # but for the one lane that is left to `a` above what it holds.
        then = {"a": (7, 2), "b": (6,)}
        b = self.named("b", "greedy", 0.5, lag=0.2, delay=0.3, after="a", told=7)
        code, rec = self.run_job(
            [
                self.until(self.named("a", "idle", 1.5), **then),
                self.until(b, **then),
            ],
            width=8,
            header=self.V9,
        )
        lanes = self.never_over(8)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (self.said, lanes))
        a, b = self.told("a"), self.told("b")
        self.assertEqual(a[a.index(7) :][1:2], [2], (a, lanes))  # told seven, and then two
        self.assertEqual(max(b), 6, (b, lanes))

    @unittest.skipUnless(supported.NINJA.on(), "ninja's builds are followed on Windows and Linux")
    def test_one_that_follows_beside_a_build_comes_to_an_even_share(self):
        # Six lanes. The build has its five tokens from its start and the tool one lane; the
        # tool, which ends first, comes to three as the build's edges end.
        times = os.path.join(self.dir, "times")
        os.mkdir(times)
        build = {
            "name": "build",
            "plain": True,
            "tool": "ninja",
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "fakeninja.py"),
                "new",
                "80",
                "0.3",
            ],
        }
        code, rec = self.run_job(
            [build, self.named("tool", "greedy", 3.5, lag=0.2)],
            width=6,
            header=dict(self.V9, env={"DROVER_TEST_TIMES": times}),
        )
        lanes = self.never_over(6)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (self.said, lanes))
        self.assertEqual(max(self.told("tool")), 3, lanes)
        built = [u for u in rec["units"] if u["name"] == "build"][0]["build"]
        self.assertEqual((built["edges"], built["widest"]), (80, 6), lanes)

    @unittest.skipUnless(supported.NINJA.on(), "ninja's builds are followed on Windows and Linux")
    def test_a_build_in_one_long_edge_gives_the_tokens_it_passed_over(self):
        # Found by a trial (topics/following-width.md section 15). Eight lanes. The build has
        # seven tokens from its start and one edge, of four seconds: it takes none of them and
        # prints no status line until its end, so nothing showed that they lay unused. The
        # tool was given one at a time while the build had two lanes more, and stopped at four.
        # Now the semaphore is looked into: the build keeps one, and the tool has six lanes.
        times = os.path.join(self.dir, "times")
        os.mkdir(times)
        build = {
            "name": "build",
            "plain": True,
            "tool": "ninja",
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "fakeninja.py"),
                "late",
                "1",
                "4",
            ],
        }  # as the real ninja: it says nothing until its line
        code, rec = self.run_job(
            [build, self.named("tool", "greedy", 3.0, lag=0.2)],
            width=8,
            header=dict(self.V9, env={"DROVER_TEST_TIMES": times}),
        )
        lanes = self.never_over(8)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (self.said, lanes))
        self.assertEqual(max(self.told("tool")), 6, lanes)

    @unittest.skipUnless(supported.NINJA.on(), "ninja's builds are followed on Windows and Linux")
    def test_a_build_whose_short_edges_are_over_is_not_taken_to_want_more(self):
        # Found by a trial with the real ninja (topics/following-width.md section 19). Eight
        # lanes. Seven edges of the build end at 0.3 s and one runs for four seconds. Its last
        # status line counts the edge that ended as running, so by its lines the build used
        # every token it had left, and the tool was asked for a lane for it again and again.
        # The semaphore says otherwise: the tool comes to six lanes and stays there.
        times = os.path.join(self.dir, "times")
        os.mkdir(times)
        build = {
            "name": "build",
            "plain": True,
            "tool": "ninja",
            "run": [
                sys.executable,
                os.path.join(HERE, "fixtures", "fakeninja.py"),
                "late",
                "8",
                "0.3",
                "4",
            ],
        }
        code, rec = self.run_job(
            [build, self.named("tool", "greedy", 3.0, lag=0.2)],
            width=8,
            header=dict(self.V9, env={"DROVER_TEST_TIMES": times}),
        )
        lanes = self.never_over(8)
        self.assertEqual((code, rec["errors"], rec["warnings"]), (0, [], []), (self.said, lanes))
        tool = self.told("tool")
        self.assertIn(6, tool, lanes)
        self.assertEqual(tool[tool.index(6) :], [6], (tool, lanes))


class Chains(unittest.TestCase):
    """The order within a job by chain length (topics/chain-order.md; the owner, 2026-12-13):
    `drover/chains.py` alone, and a run alone."""

    def chained(self, stamp, expects=True):
        def unit(name, secs, after, expect):
            return stamp(
                name, secs, after=after, **({"defaults": {"expect": expect}} if expects else {})
            )

        return (
            [stamp("prep", 0.1), unit("build", 0.3, ["prep"], 0.3)]
            + [unit("s%d" % i, 0.2, ["prep"], 0.2) for i in range(1, 5)]
            + [unit("long", 0.6, ["build"], 2.0)]
        )

    def first_after_build(self, spans):
        ended = spans["build"][1]
        return min((began, name) for name, (began, _) in spans.items() if began >= ended)[1]

    def test_a_chain_is_its_own_time_and_the_longest_that_waits_for_it(self):
        from drover.chains import lengths

        got = lengths({"b": 5, "x": 2, "y": 1, "z": 3}, {"b": ["x"], "x": ["y", "z"]})
        self.assertEqual(got, {"b": 10.0, "x": 5.0, "y": 1.0, "z": 3.0})

    def test_a_unit_with_no_time_is_reckoned_as_the_job_s_typical_unit(self):
        from drover.chains import lengths

        # The middle of 5, 1 and 3 is 3 (the owner: "As a typical unit").
        got = lengths({"b": 5, "x": None, "y": 1, "z": 3}, {"b": ["x"], "x": ["y", "z"]})
        self.assertEqual(got["x"], 6.0)
        self.assertEqual(got["b"], 11.0)
        # With no time known in the job, every chain is 0: the order listed.
        self.assertEqual(lengths({"a": None, "b": None}, {"a": ["b"]}), {"a": 0.0, "b": 0.0})

    def test_a_joint_takes_no_time_and_is_no_unit_of_unknown_time(self):
        from drover.chains import lengths

        times = {"a": 4, "b": 2, "x": 3, "y": None}
        pairs = lengths(times, {"a": ["x", "y"], "b": ["x", "y"]})
        got = lengths(times, {"a": ["j"], "b": ["j"], "j": ["x", "y"]}, ["j"])
        self.assertEqual({n: got[n] for n in times}, pairs)

    def test_a_process_after_a_large_one_costs_a_link_for_each_unit_and_not_each_pair(self):
        # Left by DR-5 of the review of 0.21.2: 2,000 units after 2,000 held the loop for 1.3 s.
        from unittest import mock

        from drover import chains
        from drover.run import run

        d = tempfile.mkdtemp(prefix="drover-chains-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        fx = [sys.executable, os.path.join(HERE, "fixtures", "runfx.py"), "many"]
        path = os.path.join(d, "job.json")
        job = {"project": "t", "job": "links", "version": "0.2"}
        job["processes"] = [
            {"name": "p", "copies": 4, "run": fx},
            {"name": "q", "copies": 4, "run": fx, "after": ["p"]},
        ]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        links, said, lengths = [], [], chains.lengths

        def count(times, after, *more):
            links.append(sum(len(v) for v in after.values()))
            return lengths(times, after, *more)

        with mock.patch.object(chains, "lengths", count):
            code = run(path, width=4, warden=False, logs=os.path.join(d, "logs"), say=said.append)
        self.assertEqual(code, 0, said)
        self.assertGreaterEqual(max(links), 600)  # both were listed, and linked
        self.assertLess(max(links), 1500)

    def test_a_cycle_is_cut_where_it_closes(self):
        from drover.chains import lengths

        got = lengths({"a": 1, "b": 2}, {"a": ["b"], "b": ["a"]})
        self.assertEqual(set(got), {"a", "b"})

    def test_a_run_alone_starts_the_longest_chain_first(self):
        from drover.run import run

        d = tempfile.mkdtemp(prefix="drover-chains-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        marks = os.path.join(d, "marks")
        os.mkdir(marks)
        code = (
            "import os, sys, time\n"
            "d, name, secs = sys.argv[1], sys.argv[2], float(sys.argv[3])\n"
            "open(os.path.join(d, '%.4f + %s' % (time.time(), name)), 'w').close()\n"
            "time.sleep(secs)\n"
            "open(os.path.join(d, '%.4f - %s' % (time.time(), name)), 'w').close()\n"
        )

        def stamp(name, secs, **more):
            return dict(
                {
                    "name": name,
                    "plain": True,
                    "run": [sys.executable, "-c", code, marks, name, str(secs)],
                },
                **more,
            )

        path = os.path.join(d, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "project": "t",
                    "job": "chains",
                    "version": "0.2",
                    "processes": self.chained(stamp),
                },
                f,
            )
        said = []
        self.assertEqual(
            run(path, width=1, warden=False, logs=os.path.join(d, "logs"), say=said.append), 0, said
        )
        spans = {}
        for name in os.listdir(marks):
            when, sign, unit = name.split(" ", 2)
            spans.setdefault(unit, [None, None])[sign == "-"] = float(when)
        self.assertEqual(
            self.first_after_build(spans), "long", sorted((v[0], k) for k, v in spans.items())
        )


class Sated(unittest.TestCase):
    """Drover's word to Warden that a build holds lanes it does not use, and that it uses more
    again (topics/build-wants.md; the review of 0.17.2, DI-11). A ninja build's word is tried
    in the simulator, which runs Drover's own `Builds`."""

    class Port:
        warden = True
        width = 12

        def __init__(self):
            self.said = []

        def say_sated(self, js, uses):
            self.said.append((js.key, uses))

    def test_a_process_that_follows_is_sated_only_past_a_dip_and_wants_again_when_it_uses_more(
        self,
    ):
        from drover.builds import DIP, Builds, Follower

        port = self.Port()
        b = Builds(port)
        f = Follower(1, 4)
        f.key, f.spoke, f.out, f.told, f.held = "tool", True, 3, 4, 2
        b.say_sated(f, 10.0)
        self.assertEqual(port.said, [])  # a pool between two workers
        b.say_sated(f, 10.0 + DIP / 2)
        self.assertEqual(port.said, [])
        b.say_sated(f, 10.0 + DIP + 0.01)
        self.assertEqual(port.said, [("tool", 1)])  # two of three tokens lie unused
        # Narrowed to what it uses, it holds all: no word, as it may use only that.
        f.out, f.told, f.held = 1, 2, 2
        b.say_sated(f, 11.0)
        self.assertEqual(port.said, [("tool", 1)])
        # Given one lane more, it uses it: it wants again.
        f.out, f.told, f.held = 2, 3, 3
        b.say_sated(f, 12.0)
        self.assertEqual(port.said, [("tool", 1), ("tool", None)])

    def test_the_word_goes_only_to_a_warden_that_takes_it(self):
        from drover.session import Session

        class Link:
            def __init__(self):
                self.sent = []

            def send(self, m):
                self.sent.append(m)

        class Build:
            key = "build"

        s = Session(None, None, None)
        s.link = Link()
        s.say_sated(Build(), 2)
        self.assertEqual(s.link.sent, [])  # an older Warden's `welcome`
        s.sated_ok = True
        s.say_sated(Build(), 2)
        s.say_sated(Build(), None)
        self.assertEqual(
            s.link.sent,
            [
                {"t": "sated", "token": "build", "uses": 2},
                {"t": "sated", "token": "build", "uses": None},
            ],
        )


class Moves(unittest.TestCase):
    """What a job says to the Warden that takes over from its own (topics/replace-under-jobs.md),
    with a build that has tokens. The swap with real Wardens is in `test_warden.Swaps`."""

    class Link:
        def __init__(self):
            self.sent, self.lost, self.closed = [], False, False
            self.left = False

        def send(self, m):
            if not self.lost:
                self.sent.append(m)

        def listen(self, post):
            pass

        def close(self):
            self.closed = True

    def setUp(self):
        import queue
        from types import SimpleNamespace
        from unittest import mock

        from drover.asked import Asked
        from drover.builds import Follower
        from drover.desktops import Desktops
        from drover.offers import Grant
        from drover.session import Session
        from drover.waits import Silence, Stuck

        patch = mock.patch.object(Session, "_seek", staticmethod(lambda q, pipe: None))
        patch.start()
        self.addCleanup(patch.stop)
        self.now = 10.0
        self.js = js = Follower(1, 4)
        js.key, js.chain, js.sparing, js.sated, js.offered = "b", 5.0, True, 1, {3, 4}
        js.tokens = [[2, 0]]
        run = SimpleNamespace(
            q=queue.Queue(),
            builds=[js],
            procs=[],
            ports_held=lambda: [7701, 7702],
            asked=Asked(None),
            stops=0,
            time=SimpleNamespace(now=lambda: self.now),
            say=lambda line: None,
            job=SimpleNamespace(project="t", job="j"),
            width=3,
        )
        run.desktops = Desktops(run)
        s = self.s = Session(run, Silence(5, 10, 300, 2), Stuck(1))
        s.link, s.hello, s.sated_ok, s.job_id = self.Link(), {"t": "hello"}, True, "J-7"
        s.t_hello, s.t_welcome, s.n_done, s.next_k = 1.0, 2.0, 9, 4
        s.offers = {3: js, 4: js}
        unit = {"k": 1, "unit": "b", "w": 1, "chain": 5.0}
        s.held = {1: Grant(unit, 1, 4.0, (2, 3, 4)), 2: Grant(s.token_item("b", 5.0, 2), 1, 6.0)}

    def test_it_says_what_it_holds_and_offers_again_what_stood(self):
        s, js, first = self.s, self.js, self.s.link
        s.dones = [{"t": "done", "k": 99}]
        s.leave()
        self.assertEqual((first.sent, first.closed), ([{"t": "done", "k": 99}], True))
        self.assertEqual((s.offers, js.offered, js.sparing), ({}, set(), False))
        s.offer_tokens(js, 1)  # there is nobody to offer it to
        self.assertEqual(js.offered, set())
        self.now, second = 12.0, self.Link()
        self.assertTrue(s.arrived(second))
        hello, offer, sated = second.sent
        self.assertEqual(
            hello,
            {
                "t": "hello",
                "age": 11.0,
                "resume": {
                    "id": "J-7",
                    "since": 10.0,
                    "ports": [7701, 7702],
                    "done": 10,  # with the one said to the first
                    "cpu": None,
                    "grants": [
                        {"k": 1, "unit": "b", "w": 1, "chain": 5.0, "got": 1, "ran": 8.0},
                        {"k": 2, "token": "b", "chain": 5.0, "got": 1, "ran": 6.0, "with": 1},
                    ],
                },
            },
        )
        self.assertEqual([u["token"] for u in offer["units"]], ["b", "b"])
        self.assertEqual({u["k"] for u in offer["units"]}, js.offered)
        self.assertEqual(sated, {"t": "sated", "token": "b", "uses": 1})

    def test_ports_asked_for_meanwhile_are_asked_of_the_other_once_it_has_the_job(self):
        from types import SimpleNamespace

        from drover.asked import Asked
        from drover.droverish import Ports

        s, run, wrote = self.s, self.s.run, []
        run.way, run.asked, run.fixed, run.width = s, Asked(run), None, 3

        class Copy:  # a key of `Asked.lent`, which a SimpleNamespace cannot be
            over, flying, write = False, {"p/a": None}, staticmethod(wrote.append)
            proc = SimpleNamespace(spec=SimpleNamespace(host="windows"))

        copy = Copy()
        s.more_ports = True
        run.asked.ask(copy, Ports(2, "x"), None)  # asked of the first, which does not answer
        self.assertEqual(s.link.sent, [{"t": "ports", "a": 1, "n": 2}])
        s.leave()
        run.asked.ask(copy, Ports(3, "y", "a"), "p/a")  # while there is none
        second = self.Link()
        s.arrived(second)
        run.asked.ask(copy, Ports(4, "z"), None)  # before it has welcomed the job
        self.assertEqual([m for m in second.sent if m["t"] == "ports"], [])
        s.back({"t": "welcome", "id": "J-7", "more_ports": True})
        asked = [(m["a"], m["n"]) for m in second.sent if m["t"] == "ports"]
        self.assertEqual(asked, [(1, 2), (2, 3), (3, 4)])
        s.on_message({"t": "ports", "a": 2, "ports": [1, 2, 3]})
        self.assertEqual(wrote, [{"ports": [1, 2, 3], "id": "y"}])
        # Nobody waits for an answer to a request that was answered: what it gives goes back.
        s.on_message({"t": "ports", "a": 2, "ports": [4, 5, 6]})
        self.assertEqual(second.sent[-1], {"t": "ports_back", "ports": [4, 5, 6]})

    def test_a_desktop_asked_for_or_given_back_meanwhile_is_said_to_the_other(self):
        from types import SimpleNamespace

        s, run = self.s, self.s.run
        run.way, run.fixed, s.leases = s, None, True
        a, b = (
            SimpleNamespace(name=n, spec=SimpleNamespace(desktop=True), copies=[]) for n in "ab"
        )
        run.procs = [a, b]
        self.assertFalse(run.desktops.ready(a))  # asked of the first, which does not answer
        lease = {"t": "lease", "k": 1, "tag": "t:j/a", "wait": True}
        self.assertEqual(s.link.sent, [lease])
        s.leave()
        self.assertFalse(run.desktops.ready(b))  # while there is none
        run.desktops.give({"lease": 9})
        second = self.Link()
        s.arrived(second)
        said = [m for m in second.sent if m["t"] in ("lease", "release")]
        self.assertEqual(said, [])  # before it has welcomed the job
        s.back({"t": "welcome", "id": "J-7", "leases": True})
        said = [m for m in second.sent if m["t"] in ("lease", "release")]
        other = {"t": "lease", "k": 2, "tag": "t:j/b", "wait": True}
        self.assertEqual(said, [{"t": "release", "lease": 9}, lease, other])
        s.on_message({"t": "leased", "k": 1, "lease": 4, "slot": 1, "desktop": "d1", "ports": []})
        self.assertTrue(run.desktops.ready(a))
        self.assertFalse(run.desktops.ready(b))

    def test_what_ends_meanwhile_is_not_among_what_it_holds(self):
        self.s.leave()
        self.s.token_done(2)
        link = self.Link()
        self.s.arrived(link)
        self.assertEqual([g["k"] for g in link.sent[0]["resume"]["grants"]], [1])

    def test_a_unit_that_ends_before_the_welcome_is_said_done_once_welcomed(self):
        # The review of 0.29.0, DV-7: its `done` was said on the link that was left, and the
        # Warden that took over never heard of it. It waits for the welcome, its grant among
        # those the resume says and not in its count, also when the job's next link met the
        # Warden that leaves once more.
        s = self.s
        s.leave()
        done = {"t": "done", "k": 1, "result": "pass", "wall": 3.0, "cpu": 1.5}
        s.dones = [done]
        s.dispatch()  # nothing is said while it moves
        second = self.Link()
        s.arrived(second)
        resume = second.sent[0]["resume"]
        self.assertEqual([g["k"] for g in resume["grants"]], [1, 2])
        self.assertEqual((resume["done"], resume["cpu"]), (9, None))
        s.say_done()  # not welcomed yet
        self.assertFalse(s.gone(second))  # the leaving one's: it looks again
        third = self.Link()
        s.arrived(third)
        resume = third.sent[0]["resume"]
        self.assertEqual([g["k"] for g in resume["grants"]], [1, 2])
        self.assertEqual(resume["done"], 9)
        s.back({"t": "welcome", "id": "J-7", "lanes": 4})
        self.assertEqual(third.sent[-1], done)
        self.assertNotIn(done, second.sent)
        self.assertEqual((s.held, s.dones, s.n_done, s.cpu), ({}, [], 10, 1.5))

    def test_it_looks_for_launchers_itself_unless_its_warden_does(self):
        from lanebase.launchers import Keeper

        s, k = self.s, Keeper()
        k._start = lambda: None
        with mock.patch("drover.session.KEEPER", k):
            welcome = {"t": "welcome", "id": "J-7", "lanes": 4, "launchers": True}
            s._who_looks(welcome)
            self.assertEqual(k._relying, {s})
            s.on_message({"t": "launcher", "pid": 5, "parent": 4})
            self.assertEqual(list(k._heard), [(5, 4)])
            s.leave()
            self.assertEqual(k._relying, set())
            s.arrived(self.Link())
            self.assertEqual(k._relying, set())  # not before it is welcomed
            s.back(welcome)
            self.assertEqual(k._relying, {s})
            s.leave()
            s.arrived(self.Link())
            s.back({"t": "welcome", "id": "J-7", "lanes": 4})  # from an older one
            self.assertEqual(k._relying, set())
            s._who_looks(welcome)
            self.assertTrue(s.gone(s.link))  # lost
            self.assertEqual(k._relying, set())

    def test_one_that_waits_to_begin_says_hello_anew_with_its_age(self):
        s = self.s
        s.t_welcome, s.held, s.offers = None, {}, {}
        s.leave()
        link = self.Link()
        s.arrived(link)
        self.assertEqual(link.sent, [{"t": "hello", "age": 9.0}])

    def test_a_connection_that_ends_before_the_welcome_is_looked_for_again(self):
        s, first = self.s, self.s.link
        s.leave()
        second = self.Link()
        s.arrived(second)
        self.assertFalse(s.gone(first))  # the one that was left
        self.assertIsNone(s.moving)
        self.assertFalse(s.gone(second))
        self.assertIsNotNone(s.moving)  # it looks again
        third = self.Link()
        s.arrived(third)
        s.back({"t": "welcome", "id": "J-7", "lanes": 4})
        self.assertTrue(s.gone(third))  # from here on it is a loss like any other


class SteppedClock:
    """In place of the `time` module for one thread that sleeps and reads `monotonic`: each
    sleep holds until the test steps it, and then the clock moves on by what was slept. The
    rest of `time` is the real one."""

    def __init__(self):
        self.now = 0.0
        self._cv = threading.Condition()
        self._sleeper = None  # the thread that sleeps now
        self._go = False
        self._sleeps = 0  # the sleeps begun so far

    def __getattr__(self, name):
        return getattr(time, name)

    def monotonic(self):
        with self._cv:
            return self.now

    def sleep(self, secs):
        with self._cv:
            self._sleeper, self._go = threading.current_thread(), False
            self._sleeps += 1
            self._cv.notify_all()
            self._cv.wait_for(lambda: self._go)
            self.now += secs

    def step(self, within=30.0):
        """Let the sleep under way end; True once its thread sleeps again, False once it has
        ended instead. 30 s at most for each."""
        with self._cv:
            if not self._cv.wait_for(lambda: self._sleeper is not None, within):
                raise AssertionError("nothing slept within %g s" % within)
            thread, sleeps = self._sleeper, self._sleeps
            self._sleeper, self._go = None, True
            self._cv.notify_all()
        end = time.monotonic() + within
        while time.monotonic() < end:
            with self._cv:
                if self._sleeps > sleeps:
                    return True
            if not thread.is_alive():
                return False
            time.sleep(0.005)
        raise AssertionError("the thread neither slept again nor ended within %g s" % within)


class Watch(unittest.TestCase):
    """Drover's watchdog: a step of ending the job that stands still (design-server 8.2)."""

    def setUp(self):
        import drover.run

        self.dir = tempfile.mkdtemp(prefix="drover-watch-test-")
        self.kept = {n: getattr(drover.run, n) for n in ("END_STEP", "END_REMOVE", "remove_tree")}
        self.dog = {n: getattr(drover.run.Watchdog, n) for n in ("LOOK", "MOST")}

    def tearDown(self):
        import drover.run

        for name, value in self.kept.items():
            setattr(drover.run, name, value)
        for name, value in self.dog.items():
            setattr(drover.run.Watchdog, name, value)
        drover.run.Watchdog.die = staticmethod(os._exit)
        drover.run.Watchdog.tell = staticmethod(lambda data: os.write(2, data))
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, processes, **header):
        path = os.path.join(self.dir, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                dict(
                    {"project": "t", "job": "j", "version": "0.1", "processes": processes}, **header
                ),
                f,
            )
        return path

    @unittest.skipUnless(sys.platform == "win32", "the job object is Windows'")
    def test_a_drover_whose_ending_stands_still_is_ended_by_its_watchdog_with_its_units(self):
        from lanebase.win import exited as _exited
        from warden.server import _open_process

        pidfile = os.path.join(self.dir, "pid")
        path = self.write(
            [{"name": "u", "plain": True, "run": [sys.executable, "-c", STAYS, pidfile]}],
            limits={"wall": 3.0},  # time for the unit to write its pidfile on a full machine
        )
        t0 = time.perf_counter()
        done = subprocess.run(
            [
                sys.executable,
                "-c",
                STUCK_END,
                os.path.dirname(HERE),
                path,
                os.path.join(self.dir, "logs"),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertLess(time.perf_counter() - t0, 20)
        self.assertIn("ending process u took more than 1 s", done.stderr)
        self.assertIn("no result was written", done.stderr)
        # Its unit went with it, by the job object.
        with open(pidfile) as f:
            unit = _open_process(int(f.read()))
        if unit:
            deadline = time.time() + 10
            while not _exited(unit) and time.time() < deadline:
                time.sleep(0.1)
            self.assertTrue(_exited(unit), "its unit outlived it")

    def test_a_folder_that_is_not_removed_in_time_costs_the_job_nothing(self):
        import drover.run

        died, told = [], []
        drover.run.Watchdog.die = staticmethod(died.append)
        drover.run.Watchdog.tell = staticmethod(told.append)
        drover.run.END_REMOVE = 0.5
        drover.run.remove_tree = lambda path: time.sleep(2.0)
        said = []
        code = drover.run.run(
            self.write([{"name": "u", "plain": True, "run": [sys.executable, "-c", "pass"]}]),
            logs=os.path.join(self.dir, "logs"),
            say=said.append,
            warden=False,
        )
        self.assertEqual(code, 0, said)
        self.assertEqual(died, [0])  # the job's own exit code, the result written
        self.assertIn(b"the result is in", told[0])
        self.assertTrue(os.path.exists(os.path.join(self.dir, "logs", "result.json")))

    def test_a_gap_in_the_clock_is_not_taken_for_a_step_that_stands_still(self):
        import drover.run

        died = []
        drover.run.Watchdog.die = staticmethod(died.append)
        drover.run.Watchdog.tell = staticmethod(lambda data: None)
        # Each look comes 0.3 s after the last and counts for 0.1 s at most, as after a gap:
        # a step given 0.35 s is over at the fourth look, not the second. The looks are
        # stepped by the test on a clock of its own: two threads racing in wall time failed
        # this on a full machine (2026-12-27, the third look's sleep come back late).
        drover.run.Watchdog.LOOK, drover.run.Watchdog.MOST = 0.3, 0.1
        clock = SteppedClock()
        self.addCleanup(setattr, drover.run, "time", time)
        drover.run.time = clock
        dog = drover.run.Watchdog()
        dog.code = 7
        dog.watch("a step", 0.35)
        for _ in range(3):
            self.assertTrue(clock.step(), "the watchdog's thread never looked again")
        self.assertEqual(died, [])
        self.assertFalse(clock.step())  # the fourth look barks, and its thread ends
        self.assertEqual(died, [7])
        # A step that ends in time ends the watching.
        dog.watch("another", 0.35)
        dog.rest()
        self.assertFalse(clock.step())  # the next look finds nothing watched, and ends
        self.assertEqual(died, [7])
