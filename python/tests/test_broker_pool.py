"""The broker's pool (broker/pool.py) on a machine and a clock the test sets: no desktop is made, no
process opened and no port bound. What a whole broker does is in test_broker.py."""

import os
import random
import sys
import unittest
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from broker.pool import Pool, Refused  # noqa: E402

TICK = 0.25  # seconds from one look to the next


class Machine:
    """Desktops, processes and ports as the test has them. A desktop's handle is its name."""

    def __init__(self):
        self.desktops = Counter()  # each there is, with the windows on it
        self.made = []  # those the pool had made, in order
        self.fails = False  # no desktop can be made
        self.running = set()  # pids
        self.handles = {}  # the open ones: a handle -> [pid, whether that process has ended]
        self.last = 0
        self.taken = set()  # ports that something else has

    def open_desktop(self, name):
        return name if name in self.desktops else None

    def make_desktop(self, name):
        if self.fails:
            raise OSError("no more of them")
        self.desktops[name] += 0
        self.made.append(name)
        return name

    def windows(self, desktop):
        return self.desktops[desktop]

    def open(self, pid):
        if pid not in self.running:
            return None
        self.last += 1
        self.handles[self.last] = [pid, False]
        return self.last

    def exited(self, process):
        return self.handles[process][1]

    def close(self, process):
        del self.handles[process]  # KeyError: it was closed twice

    def port_free(self, port):
        return port not in self.taken

    def end(self, pid):
        """Process `pid` ends. Its number may be another's from now on."""
        self.running.discard(pid)
        for handle in self.handles.values():
            if handle[0] == pid:
                handle[1] = True


class PoolCase(unittest.TestCase):
    def setUp(self):
        self.machine = Machine()
        self.time = 0.0
        self.answers = []  # (when, the request, the slot or the code)

    def pool(self, most=3, ports=None):
        return Pool(self.machine, "d", most, ports, now=lambda: "at %.2f" % self.time)

    def pass_time(self, pool, seconds):
        for _ in range(round(seconds / TICK)):
            self.time += TICK
            for w, answer in pool.tick():
                said = answer.code if isinstance(answer, Refused) else answer["slot"]
                self.answers.append((self.time, w.request, said))

    def refused(self, code, call, *args, **more):
        with self.assertRaises(Refused) as got:
            call(*args, **more)
        self.assertEqual(got.exception.code, code)

    def states(self, pool):
        return {s["slot"]: s["state"] for s in pool.status()["slots"]}


class Leases(PoolCase):
    def test_a_free_desktop_goes_before_a_new_one_and_the_lowest_first(self):
        pool = self.pool()
        for _ in range(3):
            pool.take("a", 1)
        pool.release("a", 3)
        pool.release("a", 2)
        self.assertEqual(pool.take("a", 1)["slot"], 2)
        self.assertEqual(self.machine.made, ["d1", "d2", "d3"])
        other = Pool(Machine(), "d", 3)
        other.take("a", 1)
        other.release("a", 1)
        self.assertEqual(other.take("a", 1)["slot"], 1)
        self.assertEqual(other.machine.made, ["d1"])

    def test_a_lease_s_reply_and_its_place_in_the_status(self):
        pool = self.pool(ports=(50, 59))
        self.pass_time(pool, 1)
        self.assertEqual(
            pool.take("a", 77, port=True, tag="ide"),
            {"lease": 1, "slot": 1, "desktop": "d1", "port": 50},
        )
        self.machine.running.add(5)
        self.machine.desktops["d1"] = 2
        pool.hold("a", 1, 5)
        self.assertEqual(
            pool.status(),
            {
                "slots": [
                    {"slot": 1, "desktop": "d1", "state": "leased", "lease": 1, "windows": 2}
                ],
                "leases": [
                    {
                        "lease": 1,
                        "slot": 1,
                        "desktop": "d1",
                        "port": 50,
                        "ports": [],
                        "tag": "ide",
                        "client": 77,
                        "connected": True,
                        "holds": [5],
                        "taken": "at 1.00",
                        "keeper": "",
                    }
                ],
                "waiting": 0,
            },
        )
        pool.release("a", 1)
        self.assertFalse(pool.status()["leases"][0]["connected"])

    def test_a_lease_ends_when_its_owner_and_every_held_process_have_gone(self):
        # Whichever goes last: the owner by either way, or one process or the other.
        for last in ("release", "gone", 5, 6):
            with self.subTest(last=last):
                self.machine = Machine()
                self.machine.running = {5, 6}
                pool = self.pool()
                number = pool.take("a", 1)["lease"]
                pool.hold("a", number, 5)
                pool.hold("a", number, 6)
                owner = last if isinstance(last, str) else "release"
                for what in [x for x in (owner, 5, 6) if x != last] + [last]:
                    self.assertEqual(self.states(pool), {1: "leased"})
                    if what == "release":
                        pool.release("a", number)
                    elif what == "gone":
                        pool.gone("a")
                    else:
                        self.machine.end(what)
                    self.pass_time(pool, TICK)
                self.assertEqual(self.states(pool), {1: "free"})
                self.assertEqual(self.machine.handles, {})

    def test_another_process_with_the_number_of_one_that_ended_keeps_nothing(self):
        self.machine.running.add(5)
        pool = self.pool()
        pool.take("a", 1)
        pool.hold("a", 1, 5)
        pool.gone("a")
        self.machine.end(5)
        self.machine.running.add(5)
        self.pass_time(pool, TICK)
        self.assertEqual(self.states(pool), {1: "free"})

    def test_what_hold_and_release_refuse(self):
        self.machine.running.add(5)
        pool = self.pool()
        pool.take("a", 1)
        for call in (lambda who, n: pool.hold(who, n, 5), pool.release):
            self.refused("no-lease", call, "a", 9)
            self.refused("not-yours", call, "b", 1)
        self.refused("no-process", pool.hold, "a", 1, 6)
        self.machine.exited = lambda process: True  # it ends just as it is opened
        self.refused("no-process", pool.hold, "a", 1, 5)
        self.assertEqual(self.machine.handles, {})
        del self.machine.exited
        pool.hold("a", 1, 5)
        pool.release("a", 1)
        for call in (lambda who, n: pool.hold(who, n, 5), pool.release):
            self.refused("not-yours", call, "a", 1)
            self.refused("not-yours", call, None, 1)  # nobody's is not None's

    def test_a_desktop_that_cannot_be_made_is_said_and_takes_no_slot(self):
        pool = self.pool(most=2)
        pool.take("a", 1)
        self.machine.fails = True
        self.refused("desktop", pool.take, "a", 1)
        self.refused("desktop", pool.take, "a", 1, wait=True)  # waiting would not mend it
        self.assertEqual(pool.status()["waiting"], 0)
        self.machine.fails = False
        self.assertEqual(pool.take("a", 1)["slot"], 2)


class Ports(PoolCase):
    def test_the_lowest_that_no_lease_has_and_nothing_else_has(self):
        self.machine.taken = {50}
        pool = self.pool(most=4, ports=(50, 52))
        self.assertEqual([pool.take("a", 1, port=True)["port"] for _ in range(2)], [51, 52])
        self.refused("no-port", pool.take, "a", 1, port=True)
        self.assertEqual(self.states(pool)[3], "free")  # the slot did not go with it
        self.assertEqual(pool.take("a", 1)["port"], 0)
        pool.release("a", 1)
        self.assertEqual(pool.take("a", 1, port=True)["port"], 51)

    def test_without_a_range_there_is_none(self):
        self.refused("no-port", self.pool().take, "a", 1, port=True)

    def test_a_pool_that_is_full_says_so_before_it_looks_for_a_port(self):
        pool = self.pool(most=1)
        pool.take("a", 1)
        self.refused("full", pool.take, "a", 1, port=True)

    def test_several_at_once_are_all_or_none_and_beside_that_of_port(self):
        self.machine.taken = {51}
        pool = self.pool(ports=(50, 55))
        first = pool.take("a", 1, port=True, ports=2)
        self.assertEqual((first["port"], first["ports"]), (50, [52, 53]))
        self.refused("no-port", pool.take, "a", 1, ports=3)
        self.assertEqual(pool.take("a", 1, ports=2)["ports"], [54, 55])
        self.assertEqual(pool.status()["leases"][0]["ports"], [52, 53])
        pool.release("a", 1)
        self.assertEqual(pool.take("a", 1, ports=3)["ports"], [50, 52, 53])


class Keeper(PoolCase):
    """Leases that one takes for processes, as Warden does."""

    def take(self, pool, owner, pid, **more):
        self.machine.running.add(pid)
        return pool.take(owner, 1, keeper="k", keep_for=pid, request=pid, **more)

    def test_the_process_keeps_it_and_not_the_connection(self):
        pool = self.pool()
        self.take(pool, "a", 5)
        pool.gone("a")
        self.pass_time(pool, 1)
        lease = pool.status()["leases"][0]
        self.assertEqual((lease["client"], lease["connected"], lease["keeper"]), (5, True, "k"))
        self.machine.end(5)
        self.pass_time(pool, TICK)
        self.assertEqual(self.states(pool), {1: "free"})
        self.assertEqual(self.machine.handles, {})

    def test_release_ends_it_while_the_process_runs_by_any_of_the_keeper_s(self):
        pool = self.pool()
        self.take(pool, "a", 5)
        self.refused("not-yours", pool.release, "b", 1)
        self.refused("not-yours", pool.release, "b", 1, "another")
        self.refused("not-yours", pool.release, "b", 1, "k", 6)  # another process's word
        pool.release("b", 1, "k", 5)
        self.assertEqual(self.states(pool), {1: "free"})
        self.assertEqual(self.machine.handles, {})

    def test_a_held_process_outlives_the_one_it_was_taken_for(self):
        pool = self.pool()
        self.take(pool, "a", 5)
        self.machine.running.add(9)
        pool.hold("b", 1, 9, "k", 5)
        self.machine.end(5)
        self.pass_time(pool, 1)
        self.assertEqual(self.states(pool), {1: "leased"})
        self.machine.end(9)
        self.pass_time(pool, TICK)
        self.assertEqual(self.states(pool), {1: "free"})

    def test_one_that_waits_goes_with_its_process_or_its_connection(self):
        pool = self.pool(most=1)
        pool.take("x", 1)
        for owner, pid in (("a", 5), ("b", 6), ("a", 7)):
            self.assertIsNone(self.take(pool, owner, pid, wait=True))
        self.machine.end(5)
        pool.gone("b")
        pool.release("x", 1)
        self.pass_time(pool, TICK)
        self.assertEqual(self.answers, [(TICK, 5, "no-process"), (TICK, 7, 1)])
        pool.release("a", 2, "k")
        self.refused("no-process", pool.take, "a", 1, keep_for=99)
        self.take(pool, "a", 7)
        self.refused("full", self.take, pool, "a", 8)
        pool.release("a", 3, "k")
        self.assertEqual(self.machine.handles, {})


class Queue(PoolCase):
    def wait(self, pool, who, **more):
        self.assertIsNone(pool.take(who, 1, wait=True, request=who, **more))

    def test_first_come_first_served_one_for_each_slot(self):
        pool = self.pool(most=2)
        pool.take("a", 1)
        pool.take("a", 1)
        for who in ("b", "c", "d"):
            self.wait(pool, who)
        self.pass_time(pool, 1)
        self.assertEqual(self.answers, [])
        pool.release("a", 2)
        self.pass_time(pool, 1)
        pool.gone("a")
        self.pass_time(pool, 1)
        self.assertEqual(self.answers, [(1.25, "b", 2), (2.25, "c", 1)])
        self.assertEqual(pool.status()["waiting"], 1)
        # What was answered is the waiter's own, as if it had not waited.
        pool.release("b", 3)
        self.pass_time(pool, 1)
        self.assertEqual(self.answers[2:], [(3.25, "d", 2)])

    def test_one_that_may_wait_does_not_pass_those_that_do_and_one_that_may_not_does(self):
        pool = self.pool(most=1)
        pool.take("a", 1)
        self.wait(pool, "b")
        pool.release("a", 1)  # free, and the queue is looked at only at the next tick
        self.wait(pool, "c")
        self.assertEqual(pool.take("d", 1)["slot"], 1)
        self.pass_time(pool, 1)
        self.assertEqual(self.answers, [])
        pool.gone("d")
        self.pass_time(pool, TICK)
        self.assertEqual([who for _, who, _ in self.answers], ["b"])

    def test_one_whose_owner_has_gone_is_dropped(self):
        pool = self.pool(most=1)
        pool.take("a", 1)
        for who in ("b", "c", "b"):
            self.wait(pool, who)
        pool.gone("b")
        self.assertEqual(pool.status()["waiting"], 1)
        pool.release("a", 1)
        self.pass_time(pool, 1)
        self.assertEqual(self.answers, [(0.25, "c", 1)])

    def test_one_refused_when_its_turn_comes_holds_up_nobody(self):
        pool = self.pool(most=1)
        pool.take("a", 1)
        self.wait(pool, "b", port=True)
        self.wait(pool, "c")
        pool.release("a", 1)
        self.pass_time(pool, TICK)
        self.assertEqual(self.answers, [(0.25, "b", "no-port"), (0.25, "c", 1)])


class Dirty(PoolCase):
    def test_a_desktop_with_windows_is_handed_out_once_they_have_gone(self):
        pool = self.pool(most=1)
        pool.take("a", 1)
        self.machine.desktops["d1"] = 2
        pool.release("a", 1)
        self.assertEqual(self.states(pool), {1: "dirty"})
        self.assertEqual(pool.status()["slots"][0]["lease"], 0)
        self.refused("full", pool.take, "a", 1)
        self.assertIsNone(pool.take("b", 1, wait=True, request="b"))
        self.machine.desktops["d1"] = 1
        self.pass_time(pool, 1)
        self.assertEqual(self.answers, [])
        self.machine.desktops["d1"] = 0
        self.pass_time(pool, 1)
        self.assertEqual(self.answers, [(1.25, "b", 1)])

    def test_a_window_on_a_leased_desktop_changes_nothing(self):
        pool = self.pool()
        pool.take("a", 1)
        self.machine.desktops["d1"] = 1
        self.pass_time(pool, 1)
        self.assertEqual(self.states(pool), {1: "leased"})

    def test_a_new_pool_holds_the_desktops_it_finds(self):
        self.machine.desktops.update({"d2": 1, "d3": 0, "d4": 1})  # d4 is none of its own
        pool = self.pool()
        self.assertEqual(self.states(pool), {2: "dirty", 3: "free"})
        self.assertEqual([pool.take("a", 1)["slot"] for _ in range(2)], [3, 1])
        self.refused("full", pool.take, "a", 1)
        self.machine.desktops["d2"] = 0
        self.pass_time(pool, TICK)
        self.assertEqual(pool.take("a", 1)["slot"], 2)
        self.assertEqual(self.machine.made, ["d1"])


class AnyOrder(PoolCase):
    """Random requests and events, each followed by what has to hold whatever came before."""

    def test_what_always_holds(self):
        for seed in range(200):
            with self.subTest(seed=seed):
                self.machine = Machine()
                self.time, self.answers = 0.0, []
                self.steps(random.Random(seed))

    def steps(self, r):
        pool = self.pool(most=r.randint(1, 4), ports=r.choice([None, (50, 52)]))
        m, asked, pid = self.machine, 0, 100
        mine = {}  # a lease -> its owner, or None: what the test knows of who keeps what
        holds = {}  # a lease -> the running processes that hold it
        waits = []  # (request, owner), in the order asked

        def got(owner, reply):
            self.assertEqual(m.desktops[reply["desktop"]], 0, "handed out with windows on it")
            mine[reply["lease"]], holds[reply["lease"]] = owner, set()

        for _ in range(120):
            what = r.choice("take take wait wait hold release gone end window empty tick".split())
            owner = r.choice("abc")
            kept = [n for n in mine if mine[n] == owner]
            if what in ("take", "wait"):
                asked += 1
                try:
                    reply = pool.take(owner, 1, r.random() < 0.3, "", what == "wait", asked)
                except Refused as e:
                    self.assertIn(e.code, ("no-port",) + (("full",) if what == "take" else ()))
                else:
                    if reply is None:
                        waits.append((asked, owner))
                    else:
                        got(owner, reply)
            elif what == "hold" and kept:
                pid += 1
                m.running.add(pid)
                n = r.choice(kept)
                pool.hold(owner, n, pid)
                holds[n].add(pid)
            elif what == "release" and kept:
                n = r.choice(kept)
                pool.release(owner, n)
                mine[n] = None
            elif what == "gone":
                pool.gone(owner)
                mine.update((n, None) for n in kept)
                waits = [w for w in waits if w[1] != owner]
            elif what == "end" and m.running:
                ended = r.choice(sorted(m.running))
                m.end(ended)
                for pids in holds.values():
                    pids.discard(ended)
            elif what == "window" and pool.leases:
                m.desktops[pool.name(r.choice(list(pool.leases.values())).slot)] += 1
            elif what == "empty" and m.desktops:
                m.desktops[r.choice(sorted(m.desktops))] = 0
            elif what == "tick":
                for w, answer in pool.tick():
                    self.assertEqual((w.request, w.owner), waits.pop(0), "out of turn")
                    if not isinstance(answer, Refused):
                        got(w.owner, answer)
                self.check_ticked(pool, mine, holds, waits)
            self.check(pool, mine, holds)

    def check(self, pool, mine, holds):
        status = pool.status()
        slots = [x["slot"] for x in status["leases"]]
        ports = [x["port"] for x in status["leases"] if x["port"]]
        self.assertEqual(len(slots), len(set(slots)), "a slot leased twice")
        self.assertEqual(len(ports), len(set(ports)), "a port leased twice")
        self.assertEqual(
            {s["slot"]: s["lease"] for s in status["slots"] if s["state"] == "leased"},
            {x["slot"]: x["lease"] for x in status["leases"]},
        )
        self.assertEqual(len(self.machine.made), len(set(self.machine.made)), "made twice")
        there = {x["lease"] for x in status["leases"]}
        for n in mine:
            if mine[n] is not None or holds[n]:
                self.assertIn(n, there, "a lease ended that is kept")

    def check_ticked(self, pool, mine, holds, waits):
        """What holds once the pool has looked."""
        status = pool.status()
        self.assertEqual(
            {x["lease"]: (x["connected"], set(x["holds"])) for x in status["leases"]},
            {n: (mine[n] is not None, holds[n]) for n in mine if mine[n] is not None or holds[n]},
        )
        self.assertEqual(len(self.machine.handles), sum(len(h) for h in holds.values()))
        for s in status["slots"]:
            if s["state"] != "leased":
                self.assertEqual(s["state"], "dirty" if s["windows"] else "free")
        self.assertEqual(status["waiting"], len(waits))
        if waits:  # so there is no slot for the first of them
            self.assertEqual(len(status["slots"]), pool.most)
            self.assertNotIn("free", [s["state"] for s in status["slots"]])
