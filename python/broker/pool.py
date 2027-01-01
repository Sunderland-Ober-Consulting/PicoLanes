"""The broker's pool: who has which slot, and what keeps it (spec/broker.md sections 1, 3 and 4).

It decides and calls nothing of Windows. What it has to know or do it asks of a `machine`, which a
test gives as a fake (`tests/test_broker_pool.py`):

    open_desktop(name)   a handle on the desktop, or None if there is none of that name
    make_desktop(name)   a handle on the desktop, made if it is not there; raises OSError
    windows(desktop)     how many top-level windows are on it
    open(pid)            a handle on the process, or None if it cannot be had
    exited(process)      whether it has ended
    close(process)       lets go of the handle
    port_free(port)      whether the port can be bound now

It has no time of its own either: who runs it calls `tick` about four times a second. A desktop's
handle is never closed. The desktop is to be there for as long as the broker, which makes each once.

An `owner` is whoever keeps a lease until it releases it or is `gone`: a connection, by whatever the
caller knows it by. The pool only compares it.
"""

import time
from collections import deque
from dataclasses import dataclass, field

FREE, LEASED, DIRTY = "free", "leased", "dirty"


class Refused(Exception):
    """A request that is not granted: `code` is one of spec/broker.md's."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass
class Slot:
    """A slot whose desktop is made."""

    desktop: object  # its handle
    state: str
    lease: int = 0


@dataclass
class Lease:
    number: int
    slot: int
    port: int  # 0: none
    tag: str
    owner: object  # None once it has let go
    client: int  # the process that took it
    taken: str
    holds: list = field(default_factory=list)  # (pid, handle)


@dataclass
class Waiter:
    """A lease asked for with `wait`. `request` is the caller's, to know the answer's place by."""

    owner: object
    client: int
    port: bool
    tag: str
    request: object


def local_time():
    return time.strftime("%Y-%m-%d %H:%M:%S")


class Pool:
    def __init__(self, machine, prefix, most, ports=None, now=local_time, log=lambda text: None):
        """Slots 1 to `most`, and `ports`, (first, last) or None. A desktop of these names that is
        there already is another broker's, now ended, and something may still run on it: it is held,
        and handed out once it is empty."""
        self.machine, self.prefix, self.most, self.ports = machine, prefix, most, ports
        self.now, self.log = now, log
        self.slots = {}  # by number, those whose desktop is made
        self.leases = {}  # by number, in the order they were taken
        self.queue = deque()
        self.last = 0  # the number of the last lease
        for n in range(1, most + 1):
            desktop = machine.open_desktop(self.name(n))
            if desktop is not None:
                self.slots[n] = Slot(desktop, DIRTY)
                log("found %s already there; held" % self.name(n))
        self._look_at_dirty()

    def name(self, n):
        """The desktop of slot `n`."""
        return "%s%d" % (self.prefix, n)

    # ------------------------------------------------------------ what a client asks

    def take(self, owner, client, port=False, tag="", wait=False, request=None):
        """A lease, as the members of its reply; None if it waits, and `tick` then gives the
        answer. Raises Refused."""
        # One that may wait goes behind those that wait. One that may not takes what is free.
        n = None if wait and self.queue else self._free_slot()
        if n is None:
            if not wait:
                raise Refused("full", "all %d slots are leased or not yet empty" % self.most)
            self.queue.append(Waiter(owner, client, port, tag, request))
            self.log("%s waits for a slot (%s)" % (owner, tag))
            return None
        got = self._free_port() if port else 0
        self.last += 1
        self.leases[self.last] = Lease(self.last, n, got, tag, owner, client, self.now())
        self.slots[n].state, self.slots[n].lease = LEASED, self.last
        self.log(
            "lease %d: %s%s to pid %d (%s)"
            % (self.last, self.name(n), " port %d" % got if got else "", client, tag)
        )
        return {"lease": self.last, "slot": n, "desktop": self.name(n), "port": got}

    def hold(self, owner, number, pid):
        """Keep the lease for as long as process `pid` runs too. Raises Refused."""
        lease = self._lease_of(owner, number)
        process = self.machine.open(pid)
        if process is None:
            raise Refused("no-process", "no process %d that can be opened" % pid)
        if self.machine.exited(process):
            self.machine.close(process)
            raise Refused("no-process", "process %d has ended" % pid)
        lease.holds.append((pid, process))
        self.log("lease %d: holds pid %d" % (number, pid))

    def release(self, owner, number):
        """The owner keeps the lease no longer. Raises Refused."""
        self._lease_of(owner, number).owner = None
        self.log("lease %d: released by its owner" % number)
        self._settle()

    def gone(self, owner):
        """The owner is no more: it keeps no lease and waits for none."""
        for lease in self.leases.values():
            if lease.owner == owner:
                lease.owner = None
        self.queue = deque(w for w in self.queue if w.owner != owner)
        self._settle()

    def status(self):
        """The members `slots`, `leases` and `waiting` of the reply to `status`."""
        return {
            "slots": [
                {
                    "slot": n,
                    "desktop": self.name(n),
                    "state": slot.state,
                    "lease": slot.lease,
                    "windows": self.machine.windows(slot.desktop),
                }
                for n, slot in sorted(self.slots.items())
            ],
            "leases": [
                {
                    "lease": x.number,
                    "slot": x.slot,
                    "desktop": self.name(x.slot),
                    "port": x.port,
                    "tag": x.tag,
                    "client": x.client,
                    "connected": x.owner is not None,
                    "holds": [pid for pid, _ in x.holds],
                    "taken": x.taken,
                }
                for x in self.leases.values()
            ],
            "waiting": len(self.queue),
        }

    # ------------------------------------------------------------ what time brings

    def tick(self):
        """Look at the held processes, the dirty desktops and the queue. Returns the answers to
        those that waited, in order, as (waiter, its reply's members or a Refused)."""
        self._settle()
        self._look_at_dirty()
        answers = []
        while self.queue:
            w = self.queue[0]
            try:
                answer = self.take(w.owner, w.client, w.port, w.tag)
            except Refused as e:
                if e.code == "full":  # nor is there one for those behind it
                    break
                answer = e
            self.queue.popleft()
            answers.append((w, answer))
        return answers

    def _settle(self):
        """End each lease that nothing keeps any more."""
        for lease in list(self.leases.values()):
            running = []
            for pid, process in lease.holds:
                if self.machine.exited(process):
                    self.machine.close(process)
                    self.log("lease %d: pid %d has ended" % (lease.number, pid))
                else:
                    running.append((pid, process))
            lease.holds = running
            if lease.owner is None and not running:
                del self.leases[lease.number]
                slot = self.slots[lease.slot]
                windows = self.machine.windows(slot.desktop)
                slot.state, slot.lease = DIRTY if windows else FREE, 0
                self.log(
                    "lease %d ended; %s %s"
                    % (
                        lease.number,
                        self.name(lease.slot),
                        "still has %d windows" % windows if windows else "is free",
                    )
                )

    def _look_at_dirty(self):
        for n, slot in self.slots.items():
            if slot.state == DIRTY and not self.machine.windows(slot.desktop):
                slot.state = FREE
                self.log("%s is empty again" % self.name(n))

    # ------------------------------------------------------------ finding

    def _lease_of(self, owner, number):
        lease = self.leases.get(number)
        if lease is None:
            raise Refused("no-lease", "no lease %d" % number)
        if lease.owner is None or lease.owner != owner:
            raise Refused(
                "not-yours",
                "lease %d was not taken on this connection, or was released" % number,
            )
        return lease

    def _free_slot(self):
        """The lowest free slot, or else the lowest that has no desktop yet, which is made; None
        if there is neither."""
        free = [n for n, slot in self.slots.items() if slot.state == FREE]
        if free:
            return min(free)
        for n in range(1, self.most + 1):
            if n not in self.slots:
                try:
                    desktop = self.machine.make_desktop(self.name(n))
                except OSError as e:
                    raise Refused("desktop", "%s could not be made: %s" % (self.name(n), e)) from e
                self.slots[n] = Slot(desktop, FREE)
                self.log("made %s" % self.name(n))
                return n
        return None

    def _free_port(self):
        if self.ports is None:
            raise Refused("no-port", "the broker was started with no port range")
        first, last = self.ports
        leased = {x.port for x in self.leases.values()}
        for port in range(first, last + 1):
            if port not in leased and self.machine.port_free(port):
                return port
        raise Refused("no-port", "no port in %d-%d is free" % (first, last))
