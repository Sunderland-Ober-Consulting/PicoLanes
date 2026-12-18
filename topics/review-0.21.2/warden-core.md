# Warden's core: dispatch rules and the server loop (WC)

Reviewed at `ae3e500`: `python/warden/dispatch.py`, `server.py` (to line 1932; the settings and
`main` below it were not read), `messages.py`, `connections.py`, `answers.py`, `clock.py`,
`spin.py`, `load.py`; `monitors.py`, `rows.py`, `past.py`, `lanebase/awake.py`, `lanebase/ports.py`
and parts of `drover/builds.py` as far as they bear on these. Probes (pure, `warden.dispatch` only,
`python -I`) are in `review\wc\`: `p1_keep.py`, `p2_sensitive.py`, `p3_sated.py`, `p4_misc.py`,
`p5_lostblock.py`, `fuzz2.py`, `fuzz3.py`. Nothing of the server was run: its findings are traced
in the code.

## 1. Verdict

The core is sound where it was reviewed and fuzzed before. The lane arithmetic holds: 3,400
random schedules of my own (the nine mixes of `sim/test_random.py` and ten more with budget
changes, `sated` words and lost jobs, which that test does not have) gave no grant above the
budget and the overdraft, no double grant, nothing left held, and no stall once arrivals stop.
The message checks at the door are thorough, and the threads touch queues only.

What I found is at the edges that the random test does not reach:

1. **One leak that lasts until Warden is restarted** (WC-1): a job refused for its ports after its
   header's holds were given keeps those holds for ever. With `system-load` among them the lanes
   stay raised and the busywork spins for ever.
2. **The DI-4 mend costs a third of the machine in a plain case** (WC-2): lanes "kept" for a wide
   unit that waits for a resource stop *every* grant, for 25 s of every 65 s, for as long as the
   resource's holder runs. Reproduced: 479 units started in 600 s where 732 start without it.
3. **`sensitive` does not keep its own start off the overdraft** (WC-3), which matters for exactly
   the units it was made for (a perf unit with a backstop).
4. State by build name that outlives the build (WC-4), and a lost job whose waiting requests stay
   in force (WC-5), are smaller.

The simulator and the random test cover the dispatcher well in the drain (nothing arrives, all
must end). They do not measure throughput under a steady stream, which is where WC-2 lives, and
nothing drives the server's refusals after admission (WC-1).

## 2. Findings

### WC-1 A job refused for its ports keeps its header's holds for ever — major
**Where:** `python/warden/server.py:1094-1126` (`_admit`), `1394-1412` (`_forget`), `1421-1423`
(`_end`, the only place a `Hold` is taken out).

**Scenario.** A job's `hello` has `needs` (a resource, a tree or `system-load`) and `ports`.
`_admit` calls `d.admit`, which puts a `Hold` into each resource; `job.holds = holds` (1110). Then
`portage.pick` returns None (more ports asked than are free in the range: `ports` above 300 with
the default range, or a small `ports` setting with two such jobs at once). The job is answered
`no` and `_forget(job)` is called (1116-1126). `_forget` frees ports, the admission and the
declarations, and **not `job.holds`**; `_end`, which does, is never called, since the job is out
of `self.jobs`. The holds stay in `d.res[q].places`/`shared` with no owner:

- a machine, project or tree resource is taken until Warden is restarted. Every later job that
  needs it waits; `_holder` names the refused job; the cycle check never counts it (its id is in
  no `among`); each waiter ends at its 30-minute wait limit. `_sweep` keeps the resource because
  it is held;
- `system-load`: `_raises` (dispatch.py:500-507) says a hold of a job the dispatcher does not know
  raises the lanes, so the budget is 18 and the spinners burn every free lane until a restart,
  `_load_holders` shows nobody, and no `timing` unit starts again (`load_taken`).

**Confidence:** confirmed by tracing; not run (it needs the server). `TE9`'s tearDown would catch
it ("no place or share of a resource left") if any test refused a job for its ports after a hold.

**Mend:** free `job.holds` in `_forget` (move the three lines from `_end`), and pick the ports
before `d.admit` so that a job is not made to wait for a resource it is then refused beside.
**Test:** on the set clock, a job with `needs: [x]` and `ports` above the range is answered `no`;
a second job with `needs: [x]` must then be welcomed. Fails before.

### WC-2 Lanes kept for a wide unit that waits for a resource stop every grant — major
*In part against a decision:* "A: keep for both" (2026-12-12, DI-4): "a wide unit held up by
resources whose turn is its job's has lanes kept and its resources kept with them". The decision
stands; what I argue against is how much is kept, and for whom.

**Where:** `python/warden/dispatch.py:1042-1044` (`if not self.ready(o, stops): return False`),
`725-748` (`_held_for`), `1003-1017`.

**Scenario** (`p1_keep.py`, budget 12). Job A runs one unit that holds `X` for 600 s. Job B has a
stream of 10-s units of one lane. Job C offers one unit of 6 lanes (or of 2: the same figures)
that needs `X`. The machine is full, so C's unit is "wide", and after 5 s lanes are kept for it.
B's units end and none starts (only units expected to take 2 s are lent). Once `free >= need` the
kept unit is still not ready, since `X` is held, and `_step` returns False: **nothing is granted to
anybody**, however many lanes are free beyond the ones kept. At 30 s the keeping lapses, the bar
lasts 30 s, and 5 s later it begins again:

```
t=  6 used=12 keep   t= 10 used= 1 keep   t= 36 used=12   t= 71 keep   t= 76 used= 1 ...
```

Over the 600 s that A's unit runs: 7.8 lanes in use on average of 12, the machine at one lane in
use for 38% of the time, and B starts 479 units where it starts 732 without C. Saying A's unit is
expected to take 600 s changes nothing. Every other resource the kept unit needs is barred to all
other jobs for the same stretches (the `keep` stops, 708-711).

Before DI-4 a keeping lapsed at once when a resource was taken (design-server 4.4 still says so).
The lanes-only keeping never reached this line: with its lanes there the unit started.

**Confidence:** confirmed by probe.

**Mend,** in two parts that stand alone: (a) with `free >= need` and the unit not ready, go on to
steps 2 to 4 with `free - need` lanes instead of returning; (b) keep nothing for a unit whose
resource will not come soon, by the test `_cannot_help_soon` already makes for stops (a holder
expected to run more than `stop_soon`), and, for a holder with no expected time, not again after
one keeping lapsed while the same holder has it. **Test:** the scenario above as a `sim` scenario
that counts B's starts; none of the present ones measures what a keeping costs the others.

### WC-3 A `sensitive` unit is itself started on the overdraft — minor (major for the perf units)
**Where:** `python/warden/dispatch.py:634-637` (`_overdraft_left` looks at what *runs*),
`1041-1046` (step 1), `1116-1131` (`_overdraw`).

`spec/README.md:69`: "Under Warden neither lets lanes be lent over the budget while it runs."
The rule is kept for others' starts and not for the unit's own:

- (a) `spec/job-file.md:670`'s own example, a perf unit with `"sensitive": true, "backstop": 4`,
  is a unit of 5 lanes. On a full machine lanes are kept for it, and step 1 starts it when
  `max(1, w - overdraft)` = 3 lanes are free. Probe: granted with **14 lanes in use of 12**, nine
  of them other jobs' working lanes, where the backstop was to leave it beside seven. Half of the
  backstop is spent by the grant that claims it. This may be part of why vitest-project's figures show
  "nothing to judge" (STATUS.md).
- (b) A new job's first unit, `sensitive`, one lane: after 5 s `_overdraw` gives it a lane over
  the budget (probe: 3 in use of 2).

**Confidence:** confirmed by probe (`p2_sensitive.py`).

**Mend:** in step 1 take `overdraft` as 0 for a kept unit that is `sensitive` (or has a backstop);
in `_overdraw` pass over a `sensitive` first unit. **Test:** two scenarios asserting
`used <= budget` at the `go` of a sensitive unit.

### WC-4 A build's `sated` word, level and lent lane outlive the build — minor
**Where:** `python/warden/dispatch.py:142-149` (`level`, `told`, `sated`, `lent`, by build name,
never cleared), `240-251`, `859-873`, `1224-1232`; Drover's side `python/drover/builds.py:1091-1105`
and `run.py:1256` (a new `Jobserver`, with `sated = None`, for each start; its key is the unit's
key, the same at a retry).

**Scenario.** A ninja build winds down, Drover says `sated` with `uses` 0 to 2, and the build
ends: fail. Its unit has `retry`. The second try is a new `Jobserver` under the same name. Warden
still has `sated[b]`; `_wants` says the job wants nothing; the build's level is
`min(out, uses + lent) + 1`. Drover says `sated: null` only for a build *it* called sated, so the
new one never clears it. Probe (`p3_sated.py`, the machine otherwise empty, a token always on
offer): the retry holds **3, 4, 5 lanes of 12** for `uses` 0, 1, 2 after 100 s, where a first run
holds 12. It mends itself only if the retry goes through a sated stretch of its own and out again.
The stale `told` also means a level or `spare` equal to the old one is not said to the new build.

**Confidence:** confirmed in the dispatcher by probe; Drover's side read, not run. To settle: a
real retried ninja build under a trial Warden.

**Mend:** a token offered `with` its unit marks a build's start: in `Warden.offer`, drop
`sated`, `lent`, `level` and `told` for that build then. (Or Drover says `sated: null` in
`Builds.over`.) **Test:** the probe as a `sim` scenario.

### WC-5 A job that lost its connection still waits in the dispatcher, for its grace — minor
**Where:** `python/warden/server.py:1378-1392` (`_lost` empties `dj.offers` and nothing else),
`1069` (`_admit` returns for it); `python/warden/dispatch.py:592-600`, `989-994`.

**Scenario.** A Drover's connection goes and its process stays (it hangs; `GRACE` is 30 s, and a
process that cannot be ended "keeps what it has").
- Its job was of fixed width and waited for its block: `_block_waits` still names it, so **no
  other job is granted a lane**, and when the lanes are there step 0 gives the block to it
  (probe `p5_lostblock.py`: `('block', 'B', 3)` with C's unit left on offer). Nobody can use it;
  it is held until the process is seen to have exited.
- It was not yet welcomed and waited for its header's holds: its `Admission` stays in `d.admits`
  and stops others as a live request does (a place request bars new shared grants), though
  `_admit` will never give it anything.
- It has a build's tokens out: it counts as wanting in `share`, and no `level` reaches it.

**Confidence:** the block confirmed by probe at the dispatcher, with the server's part traced; the
rest traced.

**Mend:** in `_lost`: `self.d.unwant(job.id)`; for a block not yet granted, take the job out of
the wait (`dj.block = None`, or a flag `_block_waits` and step 0 read). **Test:** set clock, a
fake process that does not exit: a block job loses its connection while waiting; another job's
unit must start within a tick.

### WC-6 A new job's request for its run can pass an older one's — minor
**Where:** `python/warden/server.py:1040` (`_hello` calls `_admit` at once), `1547-1551` (the tick
admits oldest first); `python/warden/dispatch.py:293-308` (`admit`: "Called for the jobs in the
order they came", which only the tick keeps).

**Scenario.** J2 waits to hold `X` for its run. `X` comes free by a message (`bye`, or a unit's
`done`) and J3's `hello`, which also wants `X`, is taken from the queue before the next tick (the
loop drains every message first; messages that came during a slow tick are drained together).
`_hello` admits J3 on the spot. A single place request makes no stop, so nothing bars J3. J2 then
waits for J3's whole run. Probe `p4_misc.py` (a): J3 admitted, J2 "waits for ['X']".

**Confidence:** confirmed at the dispatcher by probe; the window in the server traced, not forced.

**Mend:** in `_admit_out`, a request is in the way of a younger `Admission` on the same name when
either is for a place; or `_hello` leaves the first try to the tick. **Test:** the probe.

### WC-7 The busywork is ended and started anew on the loop each time the load toggles — minor
**Where:** `python/warden/server.py:630-651` (`_spin`: `spinners.close()` when not loaded),
`python/warden/load.py:62-87`, `94-114` (`Popen` per lane, `kill` and `wait(timeout=5)` per
process, all on the loop).

**Scenario.** A job whose *units* ask for `system-load` (job-file 6d allows it), one after another.
Drover sends `done` and the next `offer` as two messages and Warden makes a pass between them
(STATUS.md says so), so `loaded()` is false for one pass: up to 17 spinners are killed and waited
for, and the next pass starts 17 Python processes, on the thread that grants every job's lanes,
on a machine that is fully loaded by design (system-load.md 5: `taskkill` "takes a quarter of a
second to start on a busy machine"). Every job's `go` waits meanwhile, once for each such unit.

**Confidence:** the calls confirmed by reading; the cost suspected. To settle: a trial Warden with
`--load 18` and a job of ten such units, reading the gaps between `done` and `go` in the log.

**Mend:** on letting go, `set(0)` (all rest) and close only after some seconds without the load.

### WC-8 The loop's guard and its drain have two gaps — design
**Where:** `python/warden/server.py:505-518`, `713-715`, `1394-1412`.

- **The drain has no bound.** `_serve` handles messages until the queue is empty and only then
  ticks. A client that sends faster than Warden handles (a monitor's `ping` or `watch once` in a
  tight loop is enough; no `hello` is needed) keeps `_tick` from ever running: no dispatch, no
  grace, no silence, for every job. Not Drover's or Lookout's behaviour; any process of the user
  can do it by mistake. Mend: tick after N messages or 50 ms, whichever first.
- **Display work outside `_shown`** that ends Warden if it ever faults: `answers.found` (a `Found`
  from the thread is no `dict`, so line 511 re-raises), and on the disconnect and tick paths
  `_forget`'s `monitors.went`, `past.went`, `store.went` and `_end`'s `past.gone`,
  `folders.later`. I found no fault in them; the rule SE4 made ("what only shows or records ends
  no job") does not cover them. Mend: wrap those calls in `_shown`.

**Confidence:** traced; neither was forced.

## 3. Looked at and found sound

- **Budget and overdraft:** every grant path (`_fits`, step 1, `_overdraw`, the block, tokens, a
  lapsed tool, `_beside` for a waiting service) keeps `used <= budget + overdraft`, but where the
  design says otherwise (a `start` service, a service inside a block). Random runs agree.
- **Resources:** no place beside a shared hold, no count passed, in units and admissions; `bye`,
  `void`, `done`, `_with` and a withdrawn kept unit all release; `keep["lent"]` is cleaned on
  every path. An admission that names one resource twice double-holds it for its own job only.
- **`timing` and system load:** the limit holds with tools and backstops (`weight`, `timing_bars`,
  `_timing_keeping`); no recursion between `_barred` and `_timing_first`; the cycle check counts
  both. Starvation of one by the other is the owner's decision and is not raised.
- **Budget changes, `sated` words and lost jobs at random** (not in `sim/test_random.py`): 1,500
  schedules, no invariant broken, every drain ends. Worth adding to that test as mixes.
- **The cycle check:** I tried to make it refuse a job that was not deadlocked (a second offer
  that waits for lanes, a resource of two places, a unit's own job's hold) and could not.
- **`messages.py`:** every value the server later uses in arithmetic or as a key is checked; a
  `t` that cannot be hashed faults its own connection only. Not checked and harmless: `needs` and
  `after` in a `units` list (echoed), `hello`'s `v`.
- **Threads:** the reader posts in order; an outbox exists before its reader starts; `send` after
  `drop` is silent; `Outbox.clear` cannot lose the ending `None`; `Answers._find` gets copies of
  open records and closed ones are never changed. The close-under-a-write race of SE's "not
  looked at" was not forced here either.
- **A pinned fault leaves no leak:** a fault in `_hello`, `_admit` (both callers), `_offer` or
  `_end_grant` ends in `_lost` and then `_end`, which frees what was half done (the one exception
  is WC-1, which is no fault but a refusal).
- **Time:** every duration in these files is on the awake clock; `bar_until` is bounded (DI-9);
  `_silence` leaves out the loop's own gaps; `slept_since` is asked with the right base.
- **Decisions not argued:** a waiting block freezes every start with no limit, two blocks that do
  not fit run oldest first (4 lanes may idle for the first one's run), DI-8b's bound.
