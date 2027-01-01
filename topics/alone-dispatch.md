# One set of rules for runs alone too

**Built: steps 1 to 4 of section 4 in release 0.35.0, step 5 on 2027-01-01, after release 0.36.0.** The review of 0.17.2 proposed it (AR-8); the owner, 2026-12-31: "Plan it",
then "The whole one". What is written below section 0 is the design as it was put.

## 0. As built

- **`drover/offers.py`** (`Offers`) is what a job asks for and does with a grant, moved out of `Session` unchanged. **`drover/inside.py`** has
  `Rules`, which stands where the pipe does and drives `warden.dispatch`, and `Inside`, the way of a run alone: `Offers`, and what
  `Alone` does before and after.
- **A unit wider than the width still runs by itself:** it asks for the whole width. One of priority `timing` that wants more than
  the limit runs beside no other such unit, as before. A warning says so in both cases (the owner, 2026-12-31, "Run it, and say
  so"; since release 0.36.0), for the first such unit of each process, since hundreds may be as wide.
- **A service's lanes count while a unit that uses it runs** (section 5, 3; the owner, 2026-12-31: "Yes, as Warden does"). Where it says
  `"busy": "start"`, the run stands above its width meanwhile. A width that leaves no lane beside a service that is waited for is refused, as before.
- **A resource another run holds** is looked for at each pass that wants it, at most a second apart, and taken before the rules are asked,
  so that no grant has to be given back. While another run has it, something stands in its places.
- **How it was compared.** 400 random jobs on the set clock, by both ways: every unit with the same result and as many tries, and the
  same exit code. The time of a job, new to old: 1.00 at the median, 1.02 to 1.03 on average, 0.77 to 1.52 at the ends. The rest is
  the price of keeping lanes: they stand idle until the wide unit has enough. 40 such jobs are in the tests
  (`test_drover_clock.AloneByWardensRules`), which hold the width and the counts at every pass too, and compare each job's results with those it has
  where there are lanes for all its units at once.
- **The older way is removed** (step 5): `Alone.dispatch` and `bear`, the branches of `Builds` for no Warden, and the variable `DROVER_ALONE_RULES`, which
  releases 0.35.0 and 0.36.0 have and which says nothing now. It was to go once a project had run real jobs alone without harm, a real build of compilers on Linux among them (the owner,
  2026-12-31, "After real use"). PELoader's whole Linux job in a clone, run by this repository's session, was that use (`linux.md` section 5; the owner, 2027-01-01, "It counts").

## 1. What there is

A run under Warden is decided by `warden/dispatch.py`. A run alone (`--alone`, and every run on Linux) was decided by
`Alone.dispatch` in `drover/alone.py`: some 120 lines that go over the units that could start, in the job's order, and start each
that fits. What the two share already: the order of a job's units, the index of ready units, the policy for builds
(`Builds`), the clocks and the limits. `Runner` reaches either by one interface, `Runner.way`.

## 2. Where they differ, for one job

| | Alone | Warden's rules |
|---|---|---|
| A wide unit behind narrow ones | Starts when enough lanes happen to be free at once | Lanes are kept for it after 5 s, for 30 s at most |
| A unit, or a backstop with its unit, wider than the width | Runs by itself | Is refused |
| A service's lanes | Off the width for the whole run | Counted only while a unit that uses it runs |
| A ninja build's first tokens | Put before its process is made, at the pass's end (`bear`) | Granted with its `go` |
| `timing` units | At most a quarter of the processors, in the run | The same, over all jobs, and lanes are kept for a wide one |
| Lanes above the budget, the brake, system load | None | Yes |

**The first is the one that shows.** Tried on 2026-12-31, one job of a wide unit behind narrow ones of 0.5 to 2.5 s, by
Drover's set-clock harness and by the simulator with no lanes above the budget (the script is not kept):

| The wide unit (5 s) wants | Alone, it starts at | By Warden's rules | The job ends, alone and by Warden's |
|---|---|---|---|
| 3 of 4 lanes (three runs) | 22 to 25 s | 7 s | 27 to 30 s, and 27 to 30 s |
| 4 of 4 | 23 s | 8 s | 28 s, 29 s |
| 2 of 4 | 21 s | 6 s | 26 s, 26 s |
| 6 of 8 | 24 s | 7 s | 29 s, 28 s |

So alone a wide unit waits until nearly every narrow one is done. The job as a whole takes as long either way, **unless much
follows the wide unit:** then all of that begins so much later.

## 3. What would not change

Two runs alone still share no lanes and see each other only through the locks of `project` and `machine` scope, with one place
each: that comes of there being no server. `spec/` says so, and would go on saying it.

## 4. How it would be built, if whole

- **Drover imports `warden.dispatch`.** It is in every checkout beside Drover, imports `lanebase` alone and starts nothing, and works on Linux.
  No Warden runs: the rules run in Drover's own loop. 4,000 units went through them in 0.2 s of CPU time.
- **`Alone` keeps** the locks, the header's `needs`, the ports and the services. Its `dispatch` becomes: offer the ready units, call
  `dispatch(now)`, and start what is granted. What to offer is `Session.offer`'s window, moved to a module of its own that both use.
- **A resource another run may hold** is taken as its unit is granted. If the lock is not to be had, the grant is given back and a
  stand-in holds the place in the dispatcher until the next look, so that other units go on meanwhile.
- **Settings of a run alone:** the budget is its width, with no lanes above it and no brake.
- **Steps, each its own commit:** (1) the window of offers moved out of `Session`, behaviour unchanged; (2) the new way beside the
  old, chosen by a variable for tests; (3) random jobs on the set clock run by both, every difference explained by the table in
  section 2; (4) the new one made the usual, the old kept for one release; (5) the old removed.

**What it risks:** every run on Linux and in CI goes through it, with no Warden to fall back on; and the build of ninja's first tokens, which took
several mends (`ninja-build-flake.md`), changes its order alone.

## 5. The choices

1. **Whole, small, or not at all.** *Small* is to keep lanes for a wide unit in `Alone.dispatch`, by Warden's two figures: once the
   first unit in the order has waited 5 s for lanes alone, no narrower one is started past it, for 30 s at most. It mends the one difference
   that shows, in the code that is there, by perhaps 20 lines, a guess, and tests on the set clock.
2. If whole, **a unit wider than the width:** it should go on running by itself, against Warden's rule. A job file written for a
   large machine would otherwise stop working on a small one.
3. If whole, **a service's lanes** counted only while they are used, as under Warden. A run would then be wider for most of its time.

**The session's recommendation was the small one; the owner chose the whole.** It gives what a user would notice. The rest of the gain is one set of rules in
place of two, which is worth having only if several runs on Linux are to share one budget (`STATUS.md`, "Open"): that needs
the shared rules anyway, and would be the time to build it whole.
