# The design as a whole: PicoLanes at b859092 (after release 0.21.2)

Lens: the design as a whole. Ids `DS-`. Read: `WIP.md`, `STATUS.md`, `topics/review-0.17.2.md`,
`cdr-summary.md`, `spec/README.md`, `limits.md`, `running.md`, `job-file.md` sections 5 and 6,
`design-server.md` sections 4, 5, 5a, 8 to 12, `which-warden.md`, `installed-warden.md`,
`owner-decisions.md` ("Warden day to day"), and the code they point at: all of
`warden/dispatch.py`, `drover/link.py`, `lanebase/installed.py`, `lanebase/__init__.py`, and the
parts of `warden/server.py` (`_on`, `_hello`, `_admit`, `_tick`), `drover/run.py` (`_run`,
`_refuse`), `drover/session.py` (`greet`) and `sim/test_random.py` that the findings name.
Not read in full: `design-runner.md`, `design-protocol.md`, `build-wants.md`, `services.md`,
`lookout.md`, `monitor.md`, Lookout's C. Two findings were probed with pure scripts on
`warden.dispatch` (`review\ds\keep_probe.py`, `admit_probe.py`, run with `python -I`); nothing else
was run.

## 1. Verdict

The architecture still holds: one dispatcher with no clock and no I/O, one loop per process, a
contract in `spec/` that a test holds to the code. The mends of 0.17.2 are real. What I would
worry about now is not a crash but three quieter things.

1. **The waiting rules have grown by one special case per finding** (three kinds of stop, two
   keepings, admissions, timing-first, the block's step 0, `sated`/`lent`), and the two new
   liveness faults below are again two of them meeting (DS-2: keeping × a resource; DS-3:
   admission × turns). Both pass the random test, because its only liveness claim is that a
   schedule with no more arrivals drains within ten minutes.
2. **Operations are built around a Warden that cannot be restarted under jobs.** The drain, the
   replace-when-idle rule, "hold for a restart", the install as a word of its own and three
   sources of Warden code all follow from that one property. The start-up path that carries it
   (`drover/run.py`, `_run`) runs before the runner exists, so none of Drover's guards (wait
   limit, stop, watchdog) apply there, and it has a race that fails a routine run (DS-1).
3. **The goal is not measured.** The history keeps no time of offer, so neither "runaway use"
   nor "long serial waits" can be read from it; STATUS reports 6 to 23 s from a job's arrival to
   its first start, and half the projects are outside PicoLanes.

Nothing found is `critical`. DS-1 to DS-3 are confirmed, the first by tracing, the other two by
probe.

## 2. Findings

### DS-1. A run that asked before a drain and says `hello` after it is refused with exit code 2 — major

- **Where:** `python/drover/run.py:2249-2257` (the look, then `break`), `:2310-2339` (the job
  file is checked, the runner made), `python/drover/session.py:292-295`,
  `python/drover/run.py:1862-1865`; `python/warden/server.py:936-947`.
- **Scenario.** Warden W is idle and older than the newest installed (every first run after an
  install). Run B, from a pin at or before 0.20.3 (it compares W with its own release, not with
  what is installed), or any run while the owner types `warden --stop`, connects, asks
  `watch once`, sees `draining: false`, finds nothing to replace and leaves the loop. It then
  reads and checks its job file, makes the runner and selects processes: tens to hundreds of
  milliseconds. In that window run A (new pin) sees W idle and sends `drain`. B is not a job
  yet (`self.jobs` has it only from `hello`), so W says `jobs: 0`. B's `hello` is answered
  `no`, "this Warden is stopping and takes no new job ... Run again when it has gone";
  `greet` returns "Warden refused the job: ...", and `_refuse` gives code 2 (`self.lost`,
  `stops`, `waited` all false). Nothing ran, and the code says "a mistake in the file or in
  the command line, a process at fault".
- **Spec against code.** `spec/running.md` section 5: "A run that finds a Warden that is stopping
  waits until it has gone, and starts a new one." `spec/README.md`: "A job that reaches the
  older Warden in the moment before the request is let finish". `which-warden.md` rule 6 covers
  a `hello` before the stop, not a connection before it.
- **Confidence:** confirmed, traced through the code; not run. The only test of the refusal
  (`tests/test_warden.py:5928`) asserts the `no`.
- **Mend.** Warden marks the refusal (`"why": "draining"` beside the text, or a member
  `draining: true`); `greet` on it closes the link and goes back to the wait-and-start loop of
  `_run` (move that loop into a function both can call). Or, smaller: W counts a connection that
  has asked `watch once` and not yet said `hello` as "under it" for `replaceable`. **Test that
  fails before:** on `drover_virtual`'s scripted Warden, answer `watch once` with an idle state,
  then `hello` with the draining `no`, then go away; expect the run to start anew and pass, not
  exit 2.

### DS-2. Lanes are kept, and the machine held, for a wide unit whose resource a long unit holds — major

- **Where:** `python/warden/dispatch.py:725-748` (`_held_for`), `:1003-1017`, `:1041-1049`
  (`return False  # its lanes are there; the resources it keeps not yet`).
- **Scenario (probed).** Budget 12. Job B runs one unit that holds `afd` (count 1) for 600 s.
  Job C has a steady queue of 20 s units of weight 1. At t = 10 s job A offers a unit of weight 6
  that needs `afd`. A's unit is `_held_for` (it waits only for a resource a unit holds, and the
  turn is its job's) and wide, so after 5 s lanes are kept for it. The lanes drain to it; once
  6 are free and `afd` is not, `_step` returns False: **nothing is granted to any job**, not
  even a short unit on a lent lane. After 30 s the keeping lapses, the bar lasts 30 s, C refills
  the lanes, the unit is wide again, and 5 s later the keeping starts over. The probe: keep at
  15, 75, 135, ... s, bar between; in 400 s C was granted 143 units against 220 without A, and
  1,540 lane-seconds stood free with C ready (35 %). It lasts as long as B's unit does. The
  holder's `expect` (600 s) changes nothing: `_held_for` leaves out a hold for a job's whole
  run, and not a unit that will not end soon, though `_cannot_help_soon` has exactly that rule
  for stops of the second kind.
- **Why it matters.** This is the owner's second complaint (idle lanes, a longer queue) made by
  the scheduler. The others are told they wait for `lanes`, which the default wait limit leaves
  out, so nothing says it. A project has the ingredients (`afd`, machine-wide, held for about
  a minute a time; STATUS 2026-12-18).
- **Pushback, marked:** this narrows the owner's "A: keep for both" (2026-12-12, DI-4). The
  decision was about a wide unit never starting; it did not weigh keeping against a holder that
  outlasts the keeping.
- **Confidence:** confirmed by probe on `warden.dispatch` (pure, `python -I`).
- **Mend.** (a) In `_held_for`, return False while a holder of a missing resource is expected to
  run longer than `keep_for` more (the test of `_cannot_help_soon`, with `keep_for` for
  `stop_soon`); (b) when `free >= need` and the unit is not ready, do not stop the pass: let
  short units through as `lend_only` does, or end the keeping without a bar, since the keeping
  has done all it can. **Test that fails before:** the probe as a scenario in
  `sim/test_scenarios.py`, asserting C's grants in 400 s are within, say, 10 % of the run
  without A when the holder's `expect` is 600 s.

### DS-3. A later job's exclusive hold for its run overtakes an older unit's request, every time — major

- **Where:** `python/warden/dispatch.py:274-308` (`_admit_out`, `admit`), `:676-712` (`_stops`:
  a request for a place stops only `if mode == "place" and r.shared`);
  `python/warden/server.py:1547-1563` (admission before dispatch in every tick).
- **Scenario (probed).** `afd`, machine-wide, count 1. Job A1 holds it by its header's `needs`.
  Job B offers a unit that needs `afd` at t = 1 s and waits. Jobs A2 ... A5 arrive 100 s apart,
  each with `afd` in its header, each before the one before it ends. At each end the tick
  admits the next A (admission comes first, and nothing bars it: B's unit makes no stop, since
  `afd` has no shared holder and the unit has one need; the turn is never consulted for an
  admission). The probe: A2 admitted at 101, A3 at 201, A4 at 301, A5 at 401; B's unit still
  on offer, `held_up` since 1.0, `_stops` empty. B waits a whole job's run for each newcomer.
- **Spec against code.** `spec/job-file.md` section 6: "the rules above hold between jobs as
  between units", and the design's "A new job therefore waits for one holder at most"
  (`design-server.md` section 5). `_admit_out` has the mirror case for a *shared* admission
  (`placed`: it waits for any unit on offer for a place, "however new the unit is"), which
  shows the asymmetry: a shared admission yields to every unit, an exclusive one to none.
  The spec's own advice ("ask in the header for everything its units will need") steers jobs
  toward the overtaking side.
- **Bound:** B's default wait limit ends it after 30 minutes if nothing else of B runs; if B has
  other units running the clock is set back and the unit can wait without bound.
- **Confidence:** confirmed by probe; the driver admits then dispatches as `_tick` does.
- **Mend.** An admission for a place waits while a unit of another job was held up for that
  resource before the admission's `t_offer` and could otherwise start (the turn rule, applied
  to admissions); or give such a unit a stop of kind `place` against later admissions.
  **Test that fails before:** the probe as a scenario: B's unit is granted before A3.
- **The reverse, suspected only:** a shared admission (`mode: shared` on a named resource in
  the header) waits while *any* job has a unit on offer for a place in it, so a job with a long
  chain of such units keeps it out for the chain. Settle with the same scenario turned round.

### DS-4. The wait for a stopping Warden is outside every guard Drover has — minor

- **Where:** `python/drover/run.py:2276-2288`.
- **Scenario.** W is draining (the owner's `--stop`, or a replacement into which one job
  slipped). A job under W has a unit with no wall limit that hangs (`spec/limits.md` lists the
  hang itself). Every run started on the machine from then on prints one line and loops
  `sleep(0.5)`, `connect`, for ever: the runner does not exist yet, so there is no wait clock,
  no "about a minute into a wait" line, no reading of `stop` on standard input, and
  `drover stop` cannot name it, since Warden does not know it. Only a kill ends it. The
  machine's lanes are free meanwhile.
- **Spec against code.** `spec/job-file.md` section 5: the wait limit covers a job that waits
  "before it begins, for what its header needs or for Warden"; `spec/limits.md` says the wait
  for `welcome` counts toward the 30 minutes. This wait counts toward nothing.
- **Confidence:** confirmed by reading.
- **Mend:** start the wait clock (and the `stop` reader) before this loop, or run the loop inside
  the runner's `begin`; exit 4 at the limit naming Warden's process and its jobs. **Test:** a
  scripted draining Warden that never goes, `limits.wait` of 1 s: expect exit 4.

### DS-5. A Warden slow to answer `watch once` for 5 s is run under blind — minor

- **Where:** `python/drover/run.py:2249` (`link.ask(...) or {}`; `Link.ask` has `timeout=5.0`),
  `:2307-2309`, `:2354`.
- **Scenario.** The machine is full (the case PicoLanes exists for) and Warden's loop is late by
  more than 5 s. `state` is `{}`: the run is not `draining`, not `replaceable`, and goes on
  under W. Then `state.get("temp")` is None, so the job's folder is `%TEMP%\drover\J-...` and
  not under Warden's root (`C:\lt`, chosen for short paths), `hello` sends `temp: null`, and
  Drover owns the folder; no warning of an older Warden is given; an idle older Warden is not
  replaced. The late answer then arrives on the job's own connection, where `greet` passes it
  over. Release 0.21.1 took out the false warning this case gave and left the rest.
- **Confidence:** confirmed by reading; whether any project's test minds the longer path was
  not checked.
- **Mend:** tell "no answer" from "an answer without the member" (`ask` returning None), and ask
  again, as Lookout does since LO-2, before going on. **Test:** scripted Warden that answers
  `watch once` after 6 s of the set clock: expect the job's folder under the said root.

### DS-6. The operational weight comes from one property: Warden cannot be replaced under jobs — design (pushback, marked)

- **The decisions:** "A job needs Warden"; a lost Warden ends the units (S3 in `cdr-summary.md`
  argued the other way); "A restart of the machine's Warden is the owner's word each time";
  "Installing a release is a word of its own"; `STATUS.md` lists "a Warden that can be
  restarted under running jobs" under "The other cuts, none chosen".
- **What follows from it today.** 72 tags in 22 days. For each: tell every project session,
  ask them to hold, install (a word), restart when safe (a word), or wait for a run to find
  Warden idle. To make that bearable there are now: `drain`, a run that waits for a stopping
  Warden, `replaceable` and its seven rules, three places Warden's code can come from
  (installed, the first run's checkout, the logon file), `WARDEN_INSTALLED`, WMI to write
  outside the app, "the last three", and the comparison by release that cannot tell a
  checkout's Warden from an installed one. DS-1, DS-4 and DS-5 all live in that machinery.
- **What a simpler design would be.** Drover already holds everything that matters (the queue,
  the results, the processes in its job object). Let a Drover that loses the pipe keep its
  running units, reconnect, and say in `hello` what it holds (open grants with weights and
  needs, its holds for the run); the new Warden takes those as given, as it takes lanes above
  a lowered budget. Then a restart is `--abort` and a start, safe at any moment; replace-when-
  idle, the drain's wait, "hold for a restart" and most of the restart's ceremony go.
- **What it would lose or cost.** Services are Warden's children in Warden's job objects and
  die with it, so a job that uses one could not be carried over without moving services to a
  holder of their own (the cache and broker holders are most of the way there). Grants in
  flight during the gap need Drover's word to be trusted. The history loses the gap. It is
  perhaps a week, against a cost paid at every release. If it is not taken, the cheap half is:
  Warden-only releases need no word to the projects at all (their pins do not change what
  Warden runs since 0.20.4), and installing could ride on the release's word.

### DS-7. `--width N` under Warden is the costliest feature for its use — design (pushback, marked)

- **The decision:** a job of fixed width holds a block (2026-12-02), "for special circumstances
  only; no project needs it" (`design-server.md` 4.3).
- **What it costs in the rules:** step 0 and `_block_waits` (every other job's starts stop, with
  no limit of time); `void_blocks`; `has_block` exemptions in `_barred`, `_timing_first`,
  `_in_block`, `_beside`, `share`, `_tokens`; a wait limit that counts differently once the
  block is granted; the one known deadlock left (DI-8b); and the one mix the random test
  leaves out. A feature nobody uses holds the only open liveness fault.
- **Simpler:** treat the block as one grant of weight N to the job, through the ordinary wide-unit
  rule (kept after 5 s, for 30 s, others' short units let through), with the job's own units
  dispatched inside it by Drover as `--alone` does. Lost: the guarantee that a block gets in
  ahead of everything, and Warden's view of the units inside. Or cut it and keep
  `--alone --width N`, which is outside the account.

### DS-8. `timing` and system load: two machine-wide modes with one user between them — design (pushback, marked)

- **The decisions:** system load (2026-12-08), `timing` priority and "the timing one always has
  priority" (2026-12-11). AR-6 proposed one `quiet`; the owner kept the three.
- **Use, by STATUS:** `timing` has one user (a project's mutation tests, at most two lanes of
  four used); for system load "the one fault it was tried on did not show under it".
- **What they cost everyone else:** the budget is a property that moves (`budget`, `loaded`,
  `_raises`, `spoke`, `Job.most`); the overdraft is off while load is held; `_there` and
  `in_the_way` each carry a special case; `_timing_first` lets one `timing` offer bar every
  request for the load machine-wide, with no bound, and the default wait limit leaves that wait
  out on both sides, so nothing ends it; the cycle check has a branch for it; a second keeping
  (`tkeep`, `tbar_until`) mirrors the first. DI-1 and AR-1 were here.
- **Suggestion:** freeze both as AR-7's even share was frozen, and take system load out unless
  a second fault is found under it. If `timing` stays, fold `tkeep` into the one keeping (a
  kept unit keeps lanes, `timing` lanes and resources alike).

### DS-9. Neither of the owner's two complaints can be read from what is recorded — design

- **Where:** `python/warden/store.py`, `past.py` (no time of offer, no job's time to its first
  `go`); STATUS, "To look at": "the time of offer is not in the history", twice.
- **Scenario.** "Real runs started 6 to 23 s after their job came, Drover's start-up included"
  (STATUS). For a targeted test of a few seconds that is the whole cost of PicoLanes, and nobody
  can say how it divides between Drover's start, `welcome`, a copy's list and the wait for a
  lane; DS-2's idle lanes would not show either. The owner declined a usability measure ("let
  me be the usability probe"); this is not that, it is the scheduler's own latency.
- **Mend:** store `t_offer` with each unit's record and `hello`→`welcome`→first `go` with each
  job (the dispatcher has both); one line in `perf-records.py`: median and worst wait by cause
  (`lanes`, a resource, a keeping, a block), and lane-seconds free while a unit was ready.

### DS-10. The simulator proves that a schedule drains, not that it is served — design

- **Where:** `sim/test_random.py:1-18`, `:280-290`.
- **What is claimed and what is checked.** The check is safety at every pass and, at the end,
  that with no more arrivals every unit is granted within ten minutes. DS-2 (35 % of the
  machine idle for ten minutes) and DS-3 (a unit overtaken by every newcomer) pass it. `sated`
  does not occur in the random test at all (0 mentions; 7 in the scenarios); a block with a
  job's hold is left out by its own note; pause is in the rules and reaches no test from a
  message; the simulator's Drover offers in the instant of `done` (`cdr-summary.md`), and two
  faults lay in that gap.
- **Mend:** two more properties, both cheap in the driver: (1) work conservation: after a pass,
  no ready unit that fits the free lanes stays ungranted unless a keeping or a block names it,
  and a keeping whose lanes are all there does not outlast a few seconds; (2) bounded
  overtaking: a request is not passed by more than k later requests for the same resource.
  Add `sated`/`lent` moves and a one-pass delay between `done` and the offers it frees.

### DS-11. Three version axes and capability flags that never retire — design, minor

- `PROTOCOL` has been `proto-1` since the first slice (`lanebase/__init__.py:26`; `git log -S`
  shows no change), and `_hello` refuses any other, so it can never be bumped without a flag
  day for every pin. Evolution is by members a receiver passes over and by flags in `welcome`
  (`first_tokens`, `service_lanes`, `units`, `sated`, all constant `True`). That works, and the
  skew test holds it from 0.17.3. The asymmetry to write down: since 0.20.4 the newest installed
  Warden serves every pin, so Warden must read every Drover from the floor for ever, while
  Drover (0.21.1) dropped every Warden before 0.20. A run under an older Warden only warns;
  whether each newer field degrades safely there (rather than being silently ignored) was not
  checked field by field. Suggest: Warden says in `welcome` the spec version it implements, and
  Drover refuses, not warns, when the job file names a newer one.

## 3. Looked at and found sound

- `_stops`/`_barred`: "the older stop wins", stops only against those behind in the turn, and
  the DI-8b guard (`not all(_there ...)`) are as the design says.
- `cycle`: the two fixpoints (jobs that are dead among the set, then those another waits for) and
  the choice of the last `stuck` are right for holds for a run; units need no cycle check, being
  all or none.
- `void` puts back `last_go`, the turns and the charge; `bye` and `_with` drop lent lanes.
- A job is in the dispatcher only from `welcome` (`server.py:1133`), so a block that waits for
  its header's holds stops nobody; admission is in order of `hello`.
- `replaceable` against the spec's wording (no job, no service, not draining, older than the
  newest installed, only the usual pipe): agrees, but for DS-1's window.
- `installed.listed` counts only whole folders with both packages; half an install is not taken.
- `spec/limits.md` on a waiting block and `spec/job-file.md` section 6 on a stop lifted for a
  hold for a run (`_cannot_help_soon`) agree with the code.
- The services' hold times (15 s, 60 s) are short enough not to keep an idle Warden from
  being replaced for long.
