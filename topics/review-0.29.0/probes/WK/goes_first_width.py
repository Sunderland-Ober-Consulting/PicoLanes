"""WK-3: a unit that its own job's width holds back keeps a later job's hold for its run out of
a resource that stands free (`_goes_first` has no `over_width`, where `_stops` has).

J (width 1) runs a long unit j1 and offers j2, which needs R. K holds R by a unit k1 from before
j2's offer, so j2 is passed over for R. B then asks to hold R for its run. k1 ends: R is free.
j2 cannot start (J's width), and B is kept waiting all the same, for as long as j1 runs.
Pure: imports warden.dispatch alone."""

import sys

sys.path.insert(0, r"<checkout>\python")

from warden.dispatch import Settings, Warden  # noqa: E402

d = Warden(Settings(budget=8))
d.declare("R", 1)
d.hello("J", 0.0, width=1)
d.hello("K", 0.0)
d.offer("K", 0.0, "k1", w=1, needs=[("R", "place")])
d.offer("J", 0.0, "j1", w=1)
print("t=0", d.dispatch(0.0))  # k1 and j1 go
d.offer("J", 0.5, "j2", w=1, needs=[("R", "place")])
print("t=0.5", d.dispatch(0.5), "j2 held up:", d.jobs["J"].offers[0].held_up)
d.want("B", 1.0, [("R", "place")])
print("t=1 B admitted:", d.admit("B", 1.0))
d.done("K", "k1", 2.0)
print("t=2", d.dispatch(2.0))
for t in (2.0, 30.0, 600.0):
    print(
        "t=%g R holders: %d; B admitted: %s; in the way: %s; j2 over its job's width: %s"
        % (
            t,
            len(d.res["R"].places),
            d.admit("B", t) if "B" in d.admits else "already",
            d.admit_in_the_way("B", t) if "B" in d.admits else None,
            d.over_width(d.jobs["J"].offers[0]),
        )
    )
    d.dispatch(t)
# With the rule of `_stops` added, the same state lets B in at once:
d2 = d
d2._goes_first = lambda a, name, stops, f=Warden._goes_first.__get__(d2): any(
    True for _ in [0]
) and f(a, name, stops) and not all(
    d2.over_width(o) for j in d2.jobs.values() if j is not a.job for o in j.offers
)
print("with over_width left out: B admitted:", d2.admit("B", 601.0) is not None)
