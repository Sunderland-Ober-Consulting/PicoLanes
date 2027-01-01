"""The ports that processes ask for in Droverish while they run (spec/droverish.md section 4d).

`Asked` keeps who asked and waits for an answer, and which ports each copy has, for its one unit or
for as long as it runs. Where they come from is `Runner.way`'s: Warden gives them, and a run alone
picks them itself. Each answers through `answer`.
"""


class Asked:
    def __init__(self, run):
        self.run = run
        self.n = 0  # the last number given to a request
        self.waiting = {}  # its number: (the copy, its line, the key of its unit or None)
        self.lent = {}  # a copy: [(the key of a unit or None, its ports)]

    def ask(self, copy, line, key):
        """A copy asks for ports, for the unit `key` or, with None, for as long as it runs."""
        if copy.proc.spec.host == "wsl":
            self.refuse(copy, line, "a process inside WSL is given no port")
            return
        self.n += 1
        self.waiting[self.n] = (copy, line, key)
        self.run.way.ask_ports(self.n, line.n)

    @staticmethod
    def refuse(copy, line, why):
        """Answer a line that gets no ports. One with no `id` cannot be answered."""
        if line.id is not None:
            copy.write({"ports": None, "id": line.id, "why": why})

    def answer(self, number, ports, why=None):
        """The answer to a request: its ports, or None and why there are none."""
        copy, line, key = self.waiting.pop(number, (None, None, None))
        if copy is None or copy.over or (key is not None and key not in copy.flying):
            if ports:
                self.run.way.ports_back(ports)  # nobody is there to use them
            if copy is not None and not copy.over:
                self.refuse(copy, line, "the unit is over")
            return
        if not ports:
            self.refuse(copy, line, why or "there are none")
            return
        self.lent.setdefault(copy, []).append((key, ports))
        copy.write({"ports": ports, "id": line.id})

    def unanswered(self):
        """[(number, how many)] of the requests that wait, for a Warden that took over."""
        return [(number, line.n) for number, (_, line, _) in self.waiting.items()]

    def unit_over(self, copy, key):
        """A unit is done: the ports asked for it are free."""
        self._free(copy, lambda of: of == key)

    def copy_over(self, copy):
        """A copy has ended, and with it all it had."""
        self._free(copy, lambda of: True)

    def _free(self, copy, which):
        mine = self.lent.pop(copy, [])
        kept = [(key, ports) for key, ports in mine if not which(key)]
        if kept:
            self.lent[copy] = kept
        back = [port for key, ports in mine if which(key) for port in ports]
        if back:
            self.run.way.ports_back(back)

    def ports(self):
        """Every port that a copy has."""
        return [port for mine in self.lent.values() for _, ports in mine for port in ports]
