# The dispatch algorithm (DI)

## Verdict
The lane arithmetic is sound. Random sequences found no lane or resource lost, no limit passed, no false cycle.
The waiting rules are not: three combinations of rules leave work waiting for ever with lanes free, one of them
new in 0.17 and reproduced with a real Warden and two real Drovers. Because Drover is told the wait is for
"lanes" or "system-load", its default 30-minute limit does not end them. They share one cause: "what does this
unit wait for" is answered by six predicates in two files, and each new rule was joined to some of them.

## How it was tested
- `prop.py`: random legal cases (2-6 lanes, up to 5 jobs; units, width tools, builds, resources shared and
  exclusive, header holds, services, timing, load, blocks, budget changes, void, withdraw, loss), a driver that
  copies server.py's admission and Drover's token behaviour. After each pass: capacity, counts, exclusive/shared,
  holders are live, block limits, timing limit, charges, orphan tokens, settling, nothing startable held back for
  75 s; then a drain in which every job must end, with nothing left held. Failures are minimised by deletion.
- It found DI-1, DI-2, DI-5 and the second part of DI-8. The rest came from reading, each with a probe.
- `trial-fixes.diff` (some 15 lines) mends DI-1, DI-2, DI-5, DI-12 in a copy (`fixed/`). On the copy 2600 cases over builds,
  services, shared, timing, load, header holds and job loss, and 700 with budget changes, have no failure, and the 48 scenarios pass.
  With blocks, failures remain (DI-8b); a run with blocks and header holds together did not finish in its time, and gave no result.
- `e2e.py`: DI-1 on a trial Warden. `probes*.py`: the others. No finding rests on the property driver alone.

## Findings
### DI-1 HIGH, CONFIRMED (dispatcher, and end to end). System load and timing work bar each other for ever
dispatch.py:461 and 470-477. A unit needing `system-load` and one more resource, passed over for 10 s, makes a
"several" stop on `system-load` (429-432). That stop bars a timing unit (which needs a place there) whose job is
behind in the turn, that is, any job that has run timing work. `_timing_first` in turn bars the load unit while the
timing unit is on offer; it ignores "the older stop wins". End to end: eight timing processes of 13 s, and one
process holding `desk` and `system-load`. After the first four: 0 of 12 lanes in use, both "waits for system-load".
`system-load` is in `SPARED`, so the default wait limit never ends either. cycle() sees nothing.
Fix: a stop never bars a timing offer on the load resource (one condition in `_barred`).

### DI-2 HIGH, CONFIRMED. A width tool with a service that waits for its lanes may never start on an empty machine
dispatch.py:515-532, 599-607. `weight` gives min(most, share) without `_beside`. With width (1,12), or (1,11), and a
service of 4 lanes `wait` on a budget of 12, 12+4 does not fit, and is over budget+overdraft, so no lanes are kept and the
tool never lapses to its least. The server accepts it (it checks least + service). Never started in 2 simulated hours with 12
lanes free. Reported as a wait for lanes: no default limit. Fix: cut the width to budget less `_beside`.

### DI-3 HIGH, CONFIRMED. A width tool whose keeping lapsed switches off lane keeping for the whole machine
dispatch.py:638-645. The longest waiter is chosen first and only then rejected if it is a lapsed tool; no one else is
considered. `lapsed` is never cleared. Seven long units and two jobs of short ones, a tool of (8,10): another job's unit of 5 lanes,
offered later, starts 8 s after its offer without the tool, and not in 2400 s with it. When the long units end at 100 s the
tool still never starts (2500 s); a plain unit of 8 in its place starts at 127 s.
Fix: leave lapsed tools out of `waited`, and clear `lapsed` when the bar ends.

### DI-4 MEDIUM, CONFIRMED. Wide units starve behind narrow ones for timing lanes and for a contended resource
dispatch.py:363-368, 489, 594-607. A unit barred by the timing limit or a taken resource is not `ready`, so it never becomes
`first_wide` and nothing is kept. A timing unit of 3 lanes beside another job's stream of timing units of 1 did not start in
3000 s with 8 lanes free throughout (1 lane: 22 s). A unit of 3 lanes needing `afd`, beside a job with a stream of `afd` units on
a full machine: not in 3000 s (1 lane: 22 s). priority.md section 1 chose "no lanes are kept for it" without this cost.
Fix: keep timing lanes for the oldest waiter as ordinary lanes are kept; and let a held-up wide unit whose job has
the turn keep its resource while lanes are gathered, with the same 30 s bound.

### DI-5 MEDIUM, CONFIRMED. The cycle check does not see a wait made by a stop
dispatch.py:204-241. C holds X shared for its run and needs Y; A holds Y for its run and needs X shared; B (or A itself) has an older
request for a place in X. A is barred by the stop, not by a life hold, so `dead(A)` is None. Nothing runs; it ends at a wait limit.
The same with load and a timing unit, where the limit is spared for the load and timing jobs. Fix: when a stop bars an offer, count what
the stop's own unit waits for.

### DI-6 MEDIUM, CONFIRMED. A unit's shared request waits for another job's whole exclusive chain
dispatch.py:681-688. Step 2 serves only places, at once, and shared requests have no turn. 100 units of 2 s holding `snd` exclusively: a shared
request offered at 1 s starts at 200 s; one for a place at 2 s. This breaks design-server 5 ("waits for one holder at most").
Fix: give shared requests a turn in step 2.

### DI-7 MEDIUM, CONFIRMED by trace and in the driver. Admission for a whole run is invisible to the dispatcher
server.py:1183-1203, 1242-1272. A job waiting to hold X exclusively in its header stops later shared *jobs* but not *units*. Beside a
job with 400 overlapping shared units it was welcomed at 119 s, when all had ended. All-or-none over two names has no stop either
(24 s against 7 s in a short case; unbounded in principle). Fix: put the waiting hold in the dispatcher as a request with a stop.

### DI-8 MEDIUM, CONFIRMED (dispatcher). Jobs of fixed width
a) dispatch.py:370-373, 615-626; server.py:640-660. `--reload` to a budget below a waiting block: the block can never be granted and no other job
gets a lane, for ever (4000 s in the probe; the block's own wait for lanes has no default limit). Fix: refuse or void a waiting block above the new budget.
b) A block held by a job that waits for a resource, whose holder waits for lanes, is a deadlock `cycle()` cannot see, since lanes held for life are not in its graph.
The related stop: `held_up` is never cleared (592-593, 429), so a unit that now waits only for lanes goes on stopping its resources.

### DI-9 MEDIUM, CONFIRMED in the dispatcher; the sleep itself PLAUSIBLE. An unbounded bar on keeping
dispatch.py:633-634. The bar lasts as long as "the keeping", measured by the clock and not cut to `keep_for`. A block that waits ten minutes during a keeping
gave a bar of 493 s more; a machine that sleeps eight hours gives eight hours in which no wide unit has lanes kept. Fix: min(..., keep_for).

### DI-10 MEDIUM, CONFIRMED. Whether a too-wide unit is refused depends on another job's system load
server.py:1328, 692. `job.most` rises to 18 while anybody holds load. A unit of 15 is then accepted, and once load goes waits for ever on an idle machine
(a wait for lanes); otherwise it is refused at once. Against the choices that stand (owner: a lowered budget "waits"; system-load.md choice 5), which
fit a person's reload and not a transient raise. Fix: check against the settings' budgets in force since `hello`, unless the job itself holds load.

### DI-11 MEDIUM, CONFIRMED in the dispatcher (the Drover side read, not run). Lanes idle beside two jobs with builds
dispatch.py:507-513, 766-768. A build with a token out counts as wanting though it offers nothing. A build that holds 2 lanes and can use no more: the other
job's build is capped at 6 and 4 lanes are free without end. `lacking` ignores token offers, so the first build is not asked for an unused token. design 4.3
accepts the first half as a rule ("it can always be offered another lane"). Fix: count a job as wanting if it has a begun token *offer*, and let a capped build's offers make `spare`.

### DI-12 LOW, CONFIRMED. A lost job's lent lanes are still counted
dispatch.py:156-161. `bye` does not discard from `keep["lent"]`. Lanes then stand idle until the keeping lapses (29 s in the probe).

### DI-13 LOW, CONFIRMED (dispatcher; Drover's numbers are unique). A repeated `k` loses a grant
dispatch.py:163-179, 552. It overwrites the grant, and the resource stays held after `bye`. Fix: refuse it.

### DI-14 LOW, PLAUSIBLE. `Services.want` is not all or none
services.py:160-177. Two unwelcomed jobs that each want two services in other declarations can each hold the one the other waits for, until a wait limit.

## Factoring
- **One question, six answers.** `_there`, `_barred`, `_timing_first`, `timing_bars`, `_against` (dispatch.py) and `_free_for` (server.py) each decide
  what a request waits for. DI-1, 5, 6, 7 and 8b are disagreements between them. Cut: a `Locks` class that owns places, shared holders, turns,
  stops and life holds, with `blockers(request)` returning typed reasons (holder, stop, timing limit, lanes). `ready`, `_waits`, `cycle` and
  admission all read that. Today server.py:1242-1247 and 1435-1437 and sim/world.py write into `places` and `shared` directly.
- **`_step` mixes three things:** noting facts (`held_up`, `first_wide`), a small state machine (`keep`, `lent`, `bar_until`, `lapsed`) and the order.
  DI-3, 9 and 12 are in the state machine, whose state is changed in six methods. Cut: a `Keeping` class with `choose`, `lend`, `ended(offer)`, `expire`;
  then the order is a list of rules, each `(view) -> grant or None`. This costs some 200 lines moved and no change of policy.
- **An explicit check.** `Warden.check()` with the invariants above, called by the simulator and the property test after each pass.
- `pause` is reachable by no message, yet is read in nine places. Remove it until it is built.

## The simulator
Good for shares and times. It checks one invariant (lanes never above budget and overdraft). Its header holds are put in with no admission, so DI-7 cannot show; nothing
in it crosses; it repeats dispatch until it settles, where the server makes one pass, so a token whose level rose after the grants waits for the next tick (0.25 s at most).
Every defect here is a combination of two features, and the scenarios are one per feature. `prop.py` (about 250 lines, standard library) would close that.

## Cost: no concern
1200 offers in 4 jobs: 0.6 ms a pass for plain units, 13-20 ms for two resources each; 96 offers: below 3 ms.

## Keep
- A pure dispatcher with no clock, run by both server and simulator. It is why all this could be tested in an afternoon.
- One grant per step, everything recomputed: no stale counters, and lanes are derived and never stored.
- `void` as an exact undo; tokens that end with their unit; levels as a state and not orders; the reasons beside the rules.

## Not looked at
Drover's even share and followers; real ninja; the numbering of lanes; history. Blocks with header holds together got no result from the property test.
Not decided here: whether the figures (5, 30, 2, 10, 60 s) are right.
