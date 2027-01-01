# Tests that rely on fixed times (B2)

The sweep the owner asked for on 2026-12-18 ("B2 later as its own piece of work", started the
same day). It lists the tests outside the seven already mended (`ninja-build-flake.md`) that
assume a process starts, or a thread runs, within a fixed time. **This is an agent's list,
read from the code; nothing was run.** Thin and moderate are its judgement. The session checked
the lines of the entries marked (checked); the rest are as the agent gave them. Nothing here is
mended until the owner says which.

- **thin:** about a second or less of slack, which one slow interpreter start-up eats.
- **moderate:** one to three seconds of slack.
- **The mends, in the idiom of B1:** `self.unit` for a start dated by the process's creation,
  `wait=(folder, prefix, n)` for units that must overlap, a held file or a polled condition with
  a cap of 30 s for "still running when X happens", and larger constants where a test patches
  one.

## Mended: units that must run at once (2026-12-18)

Of the eighteen thin tests in `test_warden.py` whose units must overlap, each was run on a copy
whose units start up to 1.5 s late at random (a sleep put first into `STAMP`, `SEES` and
`fixtures/unit.py`), as a full machine makes them; nine failed there on the code before, in
eleven runs, and are mended by `self.unit`, dated by the process's making, and `wait`:

- `Resources`: a tree and a named resource held shared together (only the named one failed;
  the tree's, its twin, is mended alike);
- `Fixed`: a job of fixed width keeps to it, the other gets the rest;
- `Timing`: the lanes limited over jobs, `x` units not behind the timing units;
- `ServiceLanes`: a service's lanes count while a unit uses it; in a job of fixed width; under a
  Warden that does not count them;
- `SystemLoad`: the lanes raised for every job; a job that arrives has a raised lane;
- `Chain`: a unit that follows another has the lane the first gives back (`other`'s units hold
  until `next` has begun: dated by the making alone, it failed once in a full run under heavy
  load, `next` and `o2` made 10 ms apart after a stall of 10 s).

The mended eighteen then passed thirteen forced runs and six plain ones. Under the forcing a
unit's wait makes some of these pass by how they are built, within the wait's 30 s: a fault
shows as a wait of 30 s and then the old failure. One forced run of the `SystemLoad` arrival
test took 25 s and passed; six more took 10 to 14 s, `first` beginning with `o2` each time; the
25 s is not explained.

## Mended: a state read after a fixed time (2026-12-18)

Of the eight thin tests that read a state after a fixed sleep or by sampling, none failed with
units started late, in six runs: what they race is Drover's word, not a unit's start. On a copy
whose Drover waits a random 0 to 0.4 s before it writes each message (in `Link._write`), as a
slow thread on a full machine makes it, two failed on the code before, each in three runs of
six, and are mended:

- `Fixed.test_status_says_the_fixed_width`: the status is looked at until it says the width,
  30 s at most, and the unit holds (`HOLD`) until the look is done;
- `Reload`: a block above a lowered budget is void: the reload waits until the block's unit is
  on offer, and `a0` holds until `c0` has begun.

The same forcing failed two more of the overlap tests, mended as those were: `ServiceLanes`
alone, the services' lanes off the width; `SystemLoad`, two jobs hold it together. The rest
of the eight (`Backstop` go event, `Units` no names, `Rows` a lane kept, `Door`, `Expected`,
`Daily`) did not fail under either forcing and are left.

All twenty-six passed five runs with the slow Drover, three with units started late and two
plain, several of them beside a job that held nine lanes.

## Mended: a patched or fixed constant a process must beat (2026-12-18)

Five thin tests lean on a constant of about a second that one process must beat: a test's own
thread, a fixture or a child interpreter. On a copy where each sleeps a random 0 to 1.5 s at
that one point, as a starved process on a full machine would, four failed on the code before
and are mended:

- `Services`, a service that does not leave (3 of 6): `STOP_WITHIN` is 3 s, not 1;
- `NotReading`, a Drover that does not read (3 of 6): `NOT_READING` is 3 s, not 1;
- `Run`, a plain process judged once both outputs end (3 of 6): the process exits only once
  the one it started is up, so that a slow start-up is not counted in `HELD_OPEN`;
- `Watch`, a watchdog ends a Drover (1 of 6): the unit's wall is 3 s, not 1, time to write
  its pidfile.

`Run`, a done read after a limit, did not fail and cannot by this: a `nearly` that is late is
only run again, and passes, so the test then does not test what it says. Left, and noted.

All five passed eight runs so starved and two plain, with no `ResourceWarning`; the
mends cost about 6 s of the suite's time, spread over lanes.

## Mended: a bound on the wall time (2026-12-18)

Three thin tests bound a wall time that a slow start-up, or a test put off between two calls,
can pass. On a copy where `slots.py` and the fake ninja start up to 1.5 s late, and the test
is put off as long between its two calls, all three failed on the code before and are mended:

- `Drive`, several units at once (2 of 6): the 2.4 s is counted from the first line a unit
  wrote, not from before the program started; one at a time would still take 3 s;
- `Ninja`, a ninja that ignores the jobserver is ended (2 of 6): its build's wall is bound by
  3 s, not 1.5. The bound tells little: `old` starts every edge at once, so a build let run
  would end at about the same time; the error and the results are what show it was ended;
- `test_awake`, it goes with the performance counter (6 of 6, by where the delay was put):
  `now()` is checked to lie between two readings of the counter, not within 0.05 s of one.

All three passed eight runs so forced and two plain, with no `ResourceWarning`.

## Mended: units that must outlive another (2026-12-18)

Six thin tests need one unit or process to last while others start: a holder of fixed life
beside units that start late. On a copy where the units, the `drover stop` command and
test_drover's inline units start up to 1.5 s late, three failed on the code before:

- `Following`, beside another job it narrows (6 of 6; it failed in the full run too): the
  follower lives 10 s, not 6, as its sibling does; and `b`'s units hold until two run at
  once, since a run of the mend alone failed once on `most_at_once() == 2`;
- test_drover `Backstop`, alone the lanes come off the run's width (5 of 6): `wide` comes
  after the units as well as `p`, and `p` holds until two units have run, 30 s at most,
  since a run of the first mend alone failed once on two units inside `p`;
- test_warden `Backstop`, its lanes are kept from other jobs (1 of 6): `perf` holds until two
  of the other job's units have run, 30 s at most.

`drover stop` lets what runs finish, narrowed for units of its own job, and a unit that waits
gets its lanes back did not fail and are left. All six passed eight runs so forced and two
plain, with no `ResourceWarning`.

## Mended: four that a stall of the machine failed (2026-12-18)

A full run under heavy load from outside PicoLanes (2026-12-18, 01:57) failed four tests in the same
minute, each taking about 25 s: one stall of the machine of about 10 s, by `Chain` in the same
run, where a unit of about a second took 8.7 s. On a copy where each Warden's loop stands still
once for 8 s, at a random moment in its first 3 s, and the printing test is put off up to 12 s
inside its timed part, all four failed on the code before, three as in the full run:

- `ServiceLanes`, three jobs on one service (6 of 6, the `TypeError`): `WardenCase.state()`
  gave `None` when Warden did not answer within the watcher's 5 s; it now waits 30 s. The
  `SystemLoad` watcher, which samples through it, died the same way (6 of 6);
- `SystemLoad`, a process that holds it (6 of 6): `while_loaded` waits until load is seen let
  go, 20 s at most, not a fixed 0.6 s;
- `Resources`, the default wait limit (3 of 6 as in the full run): the test's default of 1 s
  ended the holder `a`, waiting for its go; `a` now has no wait limit;
- `Run`, a wall limit while the unit prints (2 of 6): bound by 20 s, not 12; 30 s if the limit
  were not kept.

So mended, all four passed five runs of eight with the stall and two plain, with no
`ResourceWarning`. In the other three `Resources` failed when the stall fell on `b`'s start:
`b` was ended by its own limit of 1 s while it waited for Warden's welcome, which is what the
limit is for. It is left: a test of a 1 s limit cannot outlast an 8 s stall at that point.

Those three runs showed a fault of Drover's own: when Warden does not answer its first question
within 5 s, Drover takes the empty answer for a Warden before release 0.5.0, says so, and puts
that in the job's warnings, with the warning about shared resources too if the job holds one
(`drover/run.py`, `older_warden`). Mended since with Drover's other allowances for a Warden
before 0.20 (owner, 2026-12-18: "Remove the nine").

## Mended when they failed (2026-12-18)

Two that failed once in a full run and passed five times alone, mended at once as B1 has it:

- `Ports`, two jobs never share a port: the ports are given back at the job's end, which
  Warden may take a moment after the job's Drover has returned; the test waits for that, 10 s
  at most, before it looks;
- `Silence`, Drover pings and an answering Warden is not silent: silence is said after 2 s,
  not 0.6, and the unit runs 4 s, not 1.5, so that a Warden judged silent would still be seen.

## Mended: nine that a full machine failed (2026-12-28)

The tests that failed under a full machine from 2026-12-20 to 12-27 (`STATUS.md`), read from
their kept runs by agents and mended at the owner's word ("Yes, all nine"), test-only. Each
mend was shown on copies (`--tree`) with a forcing put in: on the code before, the test failed
each time as it had in the full run; with the mend it passed three to five runs so forced, and
a whole run after, with no `ResourceWarning`. The forcings:

- **units 5 s longer, a service 2 s late, every edge 5 s longer** (a sleep in `STAMP`, in
  `SERVICE` before it writes its pid, in `edge.py` and `fakeninja.py`):
  - `Expected`, a second run has the times of the first: each time is the first run's wall from
    its record, not under 5 s (8.9 s in `bootstrap/kept/20261227-152847-40440`);
  - `ServiceLanes`, a unit of a service that says `wait` still starts, beside the real ninja
    and the fake: before half the build's edges have begun, not within 5 s;
  - `Services`, a service not ready in time is ended: the pid is the process Warden made,
    taken from `_popen`, not the one the service writes;
- **every Drover's hello 2.5 s late** (4 s for `Timing`; a sleep in `session.py`):
  - `Replaces`, one with a job under it stays: `a0` holds until `b0`'s process is made, both
    `self.unit`, not a fixed 2 s;
  - `Timing`, it and system load shut each other out: `load` and `time` hold (`HOLD` with an
    end note) until the test has seen the next job waiting;
- **no token that ninja has not taken is taken back, and the jobserver's thread tells of a token
  1 s late** (sleeps in `builds.py`, `take` and `_wait`; at 0.5 s the old test passed):
  - `Builds`, a build keeps its lanes while timing units wait: `delay` holds until `t0` has
    begun; and, since so forced the build of 30 edges ended before `t0` did, its edges from the
    twentieth on hold until `delay` has ended (`FAKE_NINJA_HOLD`), which a run not forced never
    reaches;
- **`s1` 0.6 s longer in a test's first run, and the old `Watch` test's first sleep 0.5 s
  late:**
  - `ChainOrder`, Warden's history orders the next run: the unit due after the build is the
    one the first run's recorded times put first, the longest chain and then the oldest offer;
    `long` where nothing was starved;
  - `Watch`, a gap in the clock is not a step that stands still: the watchdog's looks are
    stepped by the test (`SteppedClock` in `test_drover.py`), on a clock of its own.

`Following`, one that uses one lane gives the rest, was not mended then: its cause was not settled (it is since: below)
(`a` was never told seven, after 81 s, `bootstrap/kept/20261227-144923-8484`), and it now
asserts that first, so that a failure keeps its lanes trace.

What the mends cost in what is tested: `ChainOrder` on a starved first run checks an order a
Warden that ignored the history could give too; `ServiceLanes` no longer catches a token that
is slow to come back but not absent.

## Mended: two that the release checks of 0.30.0 met (2026-12-28)

At the owner's word ("Yes, both"), after "The tests need to be robust in presence of load".
Each fails on a copy of the code before under its forcing, and passes three forced runs after.

| Test | Failed | Forcing | Mend |
|---|---|---|---|
| `test_drover.Priority.test_alone_their_lanes_are_limited_within_the_run` | `u` began 1.1 s after the first timing unit ended | `u`'s fixture 1.5 s late to begin | each timing unit ends only once `u` has begun (`priority.py` AFTER, 60 s at most); were `u` held back behind them, they would end before it |
| `test_warden.ServiceLanes`, both `start` tests | the unit's process made 1.31 s after the build's first edge, against 1.0 s (0.5 s for the fake ninja) | Drover's making of `llvm` 1.5 s late | How many of the build's tokens had come back as Drover started the unit, by `lanes.log`: one at most with `start`, three with `wait` (`tokens_back_before_it`). Its first mend, that the unit starts before the build's first edge ends, failed on 2026-12-29: ninja had taken every token before one was asked back |

The ServiceLanes mend is not the one first proposed (the lanes in use above the budget at the
unit's go): those are Warden's count, which `lanes.log` does not hold, and the order of
Drover's own lines says the same of `start` against `wait`.

## Mended: one that a whole run met (2026-12-30)

It fails on a copy of the code before under its forcing, and passes after (one forced run each).

| Test | Failed | Forcing | Mend |
|---|---|---|---|
| `test_warden.Silence.test_a_warden_slow_to_say_its_state_is_waited_for` | Warden's silence was said twice, not once: a second time while the unit ran, over a second on a full machine, with pings 5 s apart | the unit runs 4 s, not 0.1 | only what is said before the job begins is counted |

## Mended: `Following`, whose cause was not settled (2027-01-01)

It had failed in whole runs since 2026-12-27, and the lanes trace it keeps since then showed why as the release check of 0.43.0 met it.
It fails on a copy of the code before under its forcing, as it did there, and passes three forced runs after.

| Test | Failed | Forcing | Mend |
|---|---|---|---|
| `test_warden.Following.test_one_that_uses_one_lane_gives_the_rest_to_one_that_would_use_them` | `a` was never told seven lanes | Warden's fourth `go` and those after it 50 ms late | `a` takes what it is given until it has been told seven, and only then holds one lane (`follow.py`, FOLLOW_RESTS). As `idle` it could say that it used one of two before the other grants came, and Drover then rightly asks for no more |

## test_warden.py

| Line | Test (short) | Margin | The assumption |
|---|---|---|---|
| 238 | `test_two_jobs_share_one_budget` (checked) | thin | 0.4 s `STAMP`s; `first_b < last_a` |
| 347 | sleep of the machine, a job's age | moderate | job granted within `sleep(1.8)` |
| 376 | two jobs never share a port | moderate | a's units still hold when b's start |
| 462 | a stop takes back the offers | moderate | the stop lands inside a's 2 s |
| 552 | `drover stop` lets what runs finish (checked) | thin | a whole `python -m drover stop` inside a's 2 s |
| 780 | a tree held by one job, the next waits | thin | b asks inside a's 0.5 s |
| 798, 809 | held shared together (checked) | thin | 1.0 s `STAMP`s; `most_at_once() == 2` |
| 821 | a writer waits for the readers | moderate | w waits inside r's 2 s |
| 853 | a waiting job stops new shared units | moderate, unsure | w before 18 of 24 readers |
| 910 to 1060 | the wait limit, nine tests | moderate | b in its wait before a0's 3-4 s end; one mend for all (a0 held, as 1085 does) |
| 1158 | status shows a running job | moderate | a poll sees `lanes == 3` inside 1 s units |
| 1485 | a job of fixed width keeps to it | thin | 0.5 s units; `most_at_once() == 4` |
| 1529 | status says the fixed width (checked) | thin | status read at a fixed 0.6 s |
| 1567, 1592 | Backstop | thin | two 0.3 s units inside perf's 2 s; a monitor sees 0.8 s grants |
| 1650 | lanes limited over jobs (Timing) | thin | 1.2 s units; `most_at_once == 2` |
| 1689, 1743, 1788 | Timing | moderate | a wait seen inside 1.5-4 s holders |
| 1874 | a job told of a changed budget | moderate | reload before `long`'s 1.5 s end |
| 1913 | a block above a lowered budget is void | thin | `sleep(0.3)` "its unit is on offer" |
| 2504, 2794 | two jobs share one service | thin | b asks inside a's 0.6 s |
| 2583 | declared differently, waits | moderate | b asks inside a's 1.2 s |
| 2747 | a service that does not leave (checked) | thin | `STOP_WITHIN = 1.0`; `alive(pid)` after a poll |
| 2729, 2765 | a service leaves on closed input | moderate | wall `< 5`, `< 8` |
| 2838 | a service that ends by itself | moderate | noticed inside the stopper's 1.5 s |
| 2913, 3032, 3101, 3310, 3348 | ServiceLanes, not of the seven | thin | `STAMP`s of 0.3-1.5 s; `most_at_once` |
| 3281, 3229 (second half) | ServiceLanes | moderate | a tool or 2.5 s units outlive llvm |
| 3619 | units that wait are known by name | moderate | a poll before 1 s units end |
| 3709, 3773, 3825 | Units, Rows, BlockRows | thin | a state seen inside 0.4-1.2 s units |
| 4098 | a number offered again is refused | thin | `sleep(0.5)` then `used == 0` |
| 4552 | the monitor keeps the state by batches | moderate | 3 grants sampled inside 0.4 s units |
| 5359, 5393, 5770, 5995 | Past, Replaces | moderate | wall `< wall + 1.0`; 1-2 s holders |
| 5702 | a second run has the times of the first | thin | three running and one held, sampled |
| 6162 | Warden says when a job begins and ends | thin | `sleep(0.5)` then log lines |
| 6371 | a build keeps its lanes (timing units) | moderate | t0's 2.5 s starts at once; mend `wait=(edges, "e", 2)` |
| 6489, 6497, 6545, 6580 | Following | moderate | the tool told inside its 1.5 s; pool of 10 s |
| 6551 | beside another job it narrows (checked) | thin | follower of 6.0 s, `sleep(1.3)`; its sibling at 6580 failed at 6 s and was made 10 s, this one was not |
| 6609 | narrowed for units of its own job | thin | three start-ups inside 6 s |
| 6684 to 6809 | Following, six tests | mended 2026-12-20 | follow.py lives of 3-8 s; the tool now ends by what it was told |
| 6991 | a send does not wait for a deaf Warden | moderate | wall `< 1.0`, `< 6.0` |
| 7041 | a Drover that does not read (checked) | thin | `sleep(0.5)` against `NOT_READING = 1.0` |
| 7162, 7194, 7216 | Silent, Cycle | moderate | pings inside 2 s; both hold inside 1-1.5 s |
| 7323, 7398, 7539, 7597 | SystemLoad, Chain | thin | 1-1.5 s units; `most_at_once`, an order |
| 7465 | a block that waits for a job that waits | moderate | h registers inside 1.5 s |

## test_drover.py

| Line | Test (short) | Margin | The assumption |
|---|---|---|---|
| 365 | several units at once (checked) | thin | wall `< 2.4` for 1.2 s of work |
| 868 | each copy has a port of its own | moderate | `len(set(seen)) >= 2` |
| 1125, 1137, 1243, 1303 | Stop | moderate | the stop lands inside 3 s |
| 1393, 1401 | a job's wall and `leave` | moderate | the program says "cleaned" inside 5 s |
| 1449 | a done read after a limit | thin | `nearly` writes inside 1.0 s |
| 1496 | a plain process's outputs (checked) | thin | a grandchild interpreter writes inside `HELD_OPEN = 1.0` |
| 1705, 1724 | CPU limit | moderate | NEAR 3.5 CPU-s against 2; failed at 3.0 on 2026-12-04 |
| 2491 | a ninja that ignores the jobserver | thin | wall `< 1.5` |
| 2602, 2899 | alone, lanes; a unit that waits | thin | start-ups inside a 1.5-4 s holder |
| 2784, 2878, 2892, 3046, 3063 | alone, following | moderate | 0.4-6 s holders |
| 3345 | a watchdog ends a Drover | thin | a pidfile written inside a 1.0 s wall |
| 3401 | a gap in the clock | moderate | the look thread runs for 1.8 s |

## Others

| File:line | Margin | The assumption |
|---|---|---|
| `test_awake.py:51` (checked) | thin | two adjacent calls within 0.05 s |
| `test_awake.py:55` (checked) | moderate | `sleep(1.0)` returns within 0.5 s of it |
| `test_shared_services.py:193` | moderate | an in-process call `< 1.0` s |
| `node/test/drover.test.mjs:134` | thin, unsure | three units started inside 10 ms |
| `node/test/drover.test.mjs:154`, `:217` | moderate | 2.6 s unit; a 350 ms gap |

## Judged sound by the agent

The clock tests (`test_warden_clock`, `test_drover_clock`, `virtual.py`, `drover_virtual.py`),
`test_waits`, `test_suite`, `test_docs`, `test_release`, `test_style`, `test_installed` (polls of
10-20 s), `sim/`, `lookout/tests`, and in the two large files every test that polls with a cap,
bounds only from above by cause and effect, or is one of the seven. Some of these can pass
without exercising what they test (`test_warden.py` 1948, 2620), which is not a timing fault.
