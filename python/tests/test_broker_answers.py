"""What the Python broker reads and answers, with no pipe (broker/request.py, answers.py, log.py and
its options). What goes over a real one is in test_broker.py."""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from broker.answers import Answers  # noqa: E402
from broker.log import Log  # noqa: E402
from broker.options import Usage, options, words_of  # noqa: E402
from broker.pool import Pool  # noqa: E402
from broker.request import Request  # noqa: E402
from lanebase import ports  # noqa: E402
from tests.test_broker_pool import Machine  # noqa: E402


class Reading(unittest.TestCase):
    def test_what_is_read(self):
        r = Request(
            ' { "op" : "x" , "id":{"a": [1, "}"]} ,"n":3,"f":2.0,"half":0.5,"big":1e999,'
            '"yes":true,"one":1,"no":null,"s":"a\\u00e9\\n\tb", "op":"last"}\r'
        )
        self.assertIsNone(r.problem)
        self.assertEqual(r.id, '{"a": [1, "}"]}')
        self.assertEqual((r.text("op"), r.text("s")), ("last", "a\u00e9\n\tb"))
        self.assertEqual([r.number(x) for x in ("n", "f")], [3, 2])
        for name in ("half", "big", "yes", "no", "s", "none"):
            self.assertIsNone(r.number(name), name)
        self.assertEqual([r.flag(x) for x in ("yes", "one", "no")], [True, False, False])
        self.assertEqual(r.text("n"), "")
        self.assertIsNone(Request("{}").problem)

    def test_what_cannot_be_read_says_so_and_keeps_an_id_read_before(self):
        for text in (
            "",
            "[1]",
            "{",
            '{"op"',
            '{"op":',
            '{"op":"x"',
            '{"op":"x",}',
            "{op:1}",
            '{"op":"x"} 1',
            '{"op":NaN}',
            '{"op":"\\q"}',
            '{"n":%s}' % ("9" * 5000),  # more digits than Python reads
            '{"n":%s}' % ("[" * 60000),
        ):
            r = Request(text)
            self.assertTrue(r.problem, text[:20])
            self.assertEqual(r.id, "")
        self.assertEqual(Request('{"id": 7 ,"op":}').id, "7")


class Conn:
    def __init__(self, number):
        self.number, self.pid, self.name, self.keeper = number, 100 + number, "", ""
        self.got = []

    def send(self, data):
        assert data.endswith(b"\n") and data.count(b"\n") == 1, data
        self.got.append(json.loads(data))


class Answering(unittest.TestCase):
    def setUp(self):
        self.machine = Machine()
        self.answers = Answers(Pool(self.machine, "d", 1), "the pipe")
        self.a, self.b = Conn(1), Conn(2)
        for c in (self.a, self.b):
            self.answers.connected(c)

    def ask(self, conn, text):
        self.answers.line(conn, text.encode())

    def test_a_lease_that_waits_is_answered_by_a_look_with_its_own_id(self):
        self.ask(self.a, '{"op":"lease","id":1}')
        self.ask(self.b, '{"op":"lease","id":"w","wait":true}')
        self.ask(self.b, '{"op":"hello","id":2,"client":"b"}')
        self.assertEqual([r["id"] for r in self.b.got], [2])
        self.answers.closed(self.a)
        self.answers.tick()
        self.assertEqual(self.b.got[1]["id"], "w")
        self.assertEqual((self.b.got[1]["ok"], self.b.got[1]["slot"]), (True, 1))

    def test_hold_and_release_want_whole_numbers(self):
        self.ask(self.a, '{"op":"lease"}')
        for text in (
            '{"op":"hold","lease":1}',
            '{"op":"hold","lease":1,"pid":"5"}',
            '{"op":"hold","lease":1,"pid":true}',
            '{"op":"release"}',
            '{"op":"release","lease":0.5}',
        ):
            self.ask(self.a, text)
            self.assertEqual(self.a.got[-1]["error"], "bad-request", text)
        self.ask(self.a, '{"op":"release","lease":1.0}')
        self.assertEqual(self.a.got[-1], {"ok": True})

    def test_text_that_is_no_text_of_windows_goes_back_all_the_same(self):
        self.answers.line(self.a, b'{"op":"hello","client":"\xff\\ud800"}')
        self.ask(self.a, '{"op":"status"}')
        self.assertEqual(self.a.got[-1]["connections"][0]["client"], "\ufffd?")

    def test_a_keeper_takes_ports_and_leases_for_others(self):
        self.answers.pool.ports = (50, 59)
        self.machine.running.add(7)
        for text in (
            '{"op":"lease","for":7}',
            '{"op":"lease","ports":33}',
            '{"op":"lease","ports":"2"}',
        ):
            self.ask(self.a, text)
            self.assertEqual(self.a.got[-1]["error"], "bad-request", text)
        for c in (self.a, self.b):
            self.ask(c, '{"op":"hello","keeper":"k"}')
            self.assertEqual(c.got[-1]["can"], ["keeper", "ports", "idle"])
        self.ask(self.a, '{"op":"lease","for":7,"ports":2}')
        self.assertEqual((self.a.got[-1]["port"], self.a.got[-1]["ports"]), (0, [50, 51]))
        self.ask(self.b, '{"op":"release","lease":1,"for":8}')
        self.assertEqual(self.b.got[-1]["error"], "not-yours")
        self.ask(self.b, '{"op":"release","lease":1,"for":7}')
        self.assertEqual(self.b.got[-1], {"ok": True})

    def test_a_stop_if_idle_is_refused_while_anybody_is_there(self):
        def asked():
            self.ask(self.a, '{"op":"stop","idle":true}')
            return self.a.got[-1].get("error")

        self.assertEqual(asked(), "busy")  # `b` is connected
        self.answers.closed(self.b)
        self.ask(self.a, '{"op":"lease"}')
        self.assertEqual(asked(), "busy")
        self.ask(self.a, '{"op":"release","lease":1}')
        self.assertFalse(self.answers.stopping)
        self.assertIsNone(asked())
        self.assertTrue(self.answers.stopping)

    def test_once_it_is_stopping_nothing_more_is_answered(self):
        self.ask(self.a, '{"op":"stop"}')
        self.ask(self.b, '{"op":"lease"}')
        self.assertEqual((self.a.got, self.b.got), ([{"ok": True}], []))


class TheRest(unittest.TestCase):
    def test_the_options(self):
        got = options(["--pipe", "x", "--ports", "none", "--log", "none", "--max", "256"])
        self.assertEqual(got["--pipe"], "\\\\.\\pipe\\x")
        self.assertEqual((got["--ports"], got["--log"], got["--max"]), (None, "", 256))
        self.assertEqual(options(["--pipe", "\\\\.\\pipe\\y"])["--pipe"], "\\\\.\\pipe\\y")
        self.assertEqual(options([])["--ports"], (7100, 7599))
        low, high = ports.DEFAULT  # Warden's: no port is in both ranges
        self.assertFalse(low <= 7599 and 7100 <= high)
        self.assertEqual([options(x)["verb"] for x in ([], ["stop"])], ["start", "stop"])
        for args in ([], ["--ports", "none", "--log", "none"], ["--max", "7", "--log", "here.log"]):
            got = options(args)  # what `start` passes on means the same again
            self.assertEqual(options(words_of(got)), got)
        self.assertTrue(os.path.isabs(options(["--log", "here.log"])["--log"]))
        for wrong in (
            ["--max", "0"],
            ["--max", "257"],
            ["--max", "x"],
            ["--ports", "100-200"],
            ["--ports", "3000-2000"],
            ["--prefix", ""],
            ["--prefix", "a\\b"],
            ["--frob"],
            ["--pipe"],
            ["start", "stop"],
        ):
            with self.assertRaises(Usage, msg=wrong):
                options(wrong)

    def test_a_log_past_its_limit_becomes_the_one_before(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "new", "broker.log")
            log = Log(path, limit=100)
            for n in range(6):
                log.say("line %d %s" % (n, "x" * 40))
            with open(path, encoding="utf-8") as f, open(path + ".1", encoding="utf-8") as g:
                now, before = f.read(), g.read()
            self.assertIn("line 5", now)
            self.assertNotIn("line 5", before)
            self.assertLess(len(now), 200)
        Log("").say("nowhere")
