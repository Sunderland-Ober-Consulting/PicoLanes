"""Probe LK: a port of the colours of lookout/picture.c (e09f020): colours_settle, colours_earlier,
choose and choose_ended, for a swap of Warden under seven jobs. It imports nothing of the project,
and opens and writes nothing."""
SERIES = 8


class Colours:
    def __init__(self):
        self.given, self.name, self.earlier, self.ended = {}, {}, {}, [0] * SERIES

    @staticmethod
    def choose(have, n):
        own = best = (n - 1) % SERIES
        for k in range(1, SERIES):
            if have[(own + k) % SERIES] < have[best]:
                best = (own + k) % SERIES
        return best

    def count(self, jobs):
        have = [0] * SERIES
        for n in jobs:
            if n in self.given:
                have[self.given[n]] += 1
        return have

    def settle(self, jobs):
        have = self.count(jobs)
        for n in jobs:
            if n not in self.given:
                self.given[n] = self.choose(have, n)
                have[self.given[n]] += 1
            self.name[n] = jobs[n]

    def of_earlier(self, jobs, warden, n, name):
        if n in self.given and self.name.get(n) == name:
            return self.given[n]
        if (warden, n) not in self.earlier:
            have = [h + e * (len(jobs) + 1) for h, e in zip(self.count(jobs), self.ended)]
            at = self.choose(have, n)
            self.ended[at] += 1
            self.earlier[warden, n] = at
        return self.earlier[warden, n]


run = {801: "a", 809: "b", 812: "c", 817: "d", 820: "e", 822: "f", 825: "g"}
c, jobs = Colours(), {}
for n in run:  # they came one after another
    jobs[n] = run[n]
    c.settle(jobs)
before = dict(c.given)
c, jobs = Colours(), {}  # session_lost: colours_clear
asked = {n: c.of_earlier(jobs, 7, n, run[n]) for n in run}  # the past, before any has come back
for n in (825, 817, 809, 801, 822, 812, 820):  # they come back in another order
    jobs[n] = run[n]
    c.settle(jobs)
print("job   before the swap   once the past is read   once it has come back")
for n in run:
    print("J-%d %10d %20d %22d" % (n, before[n], asked[n], c.of_earlier(jobs, 7, n, run[n])))
