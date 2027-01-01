"""What a job has left to do, as far as Warden knows it, for the order in which jobs are served
(the owner, 2027-01-01; topics/long-jobs.md section 5; `dispatch.Warden.rank`).

A unit's lane-seconds are known if its name has passed before, its CPU time was measured at least
once, its last times are not far apart (`times.Times.sure`), and it takes the lanes it says and no
others. Any other unit is one whose time is not known, and so is one of a process that has yet to
list. A job with such a unit is not guessed at: it is served by what it has used."""


class Plan:
    def __init__(self):
        self.units = {}  # a unit that is not over -> its lane-seconds, or None: not known
        self.known = 0.0  # the sum of those that are known
        self.unknown = 0  # how many are not
        self.whole = False  # every process has listed, or never will

    def add(self, unit, secs):
        """A unit is to run, for `secs` lane-seconds, or for a time that is not known (None)."""
        self.over(unit)
        self.units[unit] = secs
        if secs is None:
            self.unknown += 1
        else:
            self.known += secs

    def over(self, unit):
        """It has ended, or will not run."""
        if unit not in self.units:
            return
        secs = self.units.pop(unit)
        if secs is None:
            self.unknown -= 1
        else:
            self.known = self.known - secs if self.unknown < len(self.units) else 0.0

    def doubt(self, unit):
        """Its lanes come and go, so that its time alone says little."""
        if self.units.get(unit) is not None:
            self.add(unit, None)

    @property
    def sure(self):
        """Whether all that is left is known."""
        return self.whole and not self.unknown
