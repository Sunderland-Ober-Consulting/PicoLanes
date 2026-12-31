# One set of rules for runs alone too: a design

**Not built, and not approved.** The review of 0.17.2 proposed it (AR-8); the owner, 2026-12-31: "Plan it". Everything
below is the session's proposal. Section 5 has the choices that are the owner's.

## 1. What there is

A run under Warden is decided by `warden/dispatch.py`. A run alone (`--alone`, and every run on Linux) is decided by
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

**The session's recommendation: the small one.** It gives what a user would notice. The rest of the gain is one set of rules in
place of two, which is worth having only if several runs on Linux are to share one budget (`STATUS.md`, "Open"): that needs
the shared rules anyway, and would be the time to build it whole.
