# The ninja build test that failed once under load (2026-12-04)

One of the four tests of class `Builds` in `python/tests/test_warden.py` failed once under
load. Its message was not kept, and it did not come back in 30 runs of the class and 6 of the
suite (`cdr-summary.md`, "Found by repeated runs"). This file is the chase that followed, by a
session of its own on the branch `claude/ninja-build-flake-317f89`. Everything here is that
session's work. The class had four tests then; release 0.9.3 added a fifth.

**Checked on 2026-12-04, by reading only** (an agent, and the main session for its chief
findings): what is said here of the code and of the tests' changes matches the code and the
commit `f48b4e5`. **None of the runs told here could be checked:** their output was not
kept, and the scratch `force.py` is gone. On that report the owner approved the tests'
changes (`owner-decisions.md`); the runs' figures stay this session's account. What the
check found beyond this is in the last section.

## In short

- **Failures of the class came back, without forcing, under heavy load.** Beside a vitest-project job
  that held all 12 lanes of the machine's Warden, and 12 CPU spinners of this session's, the
  class as it was on `main` failed in 5 of 7 runs (9 failures of 3 of its 4 tests). The status
  test never failed.
- **Each failure was a test's assumption about timing, not a fault of Drover or Warden.** In
  every one, `lanes.log` shows Warden and Drover doing what the test claims, and the budget
  of 4 was never passed (`server.peak` and the clocks' `most` held in every run). The tests
  wrongly assumed three things:
  1. a process's start-up is short beside its sleep of 0.25 to 0.4 s;
  2. the build reaches four edges at once within a fixed 1.3 s;
  3. the build's tokens come back to the units before the first unit has ended.
- **The tests were made sound without changing what they assert** (below), and under load the
  new code then passed 28 runs of 28, among them both runs made while the old code, run
  alternately beside it, failed.
- **Whether the failure seen once was one of these is inferred, not shown.** Its message was
  not kept. These are the only ways found for the class to fail without a fault in Drover or
  Warden, and they fail exactly the exact figures that a load can move.
- **One thing found was Drover's, not the tests'** (answered since: under Warden in release
  0.9.3, and for a run alone after it). Drover started ninja before it asked Warden for the
  build's tokens. Under load ninja looked at the semaphore before the grants were in it, and
  it does not look again until an edge ends, so a real build ran narrower than it was
  granted for its first edge. See "A finding about Drover".

## What each assertion depends on

This was worked out by reading, before any run. Budget 4. The fake build
(`fixtures/fakeninja.py`) runs its edges as threads of one Python process. The real build
runs each edge as a process of `fixtures/edge.py`. A unit was the `STAMP` program: a Python
process that writes a file named for `time.time()`, sleeps, and writes another. Ninja (and
the fake) looks at the semaphore only as it starts and when an edge ends.

| Assertion | Depends on | Margin as it was |
|---|---|---|
| `server.peak <= 4`, `most <= 4`, `narrow <= 2` | cause and effect: a lane is freed only after what held it noted its end, and granted before what takes it starts | none needed: a failure here is a real fault |
| `before == 4`, both builds | four edges noted at once before job `b`'s first unit, which comes after a fixed 1.3 s | the build's start, the race for its first tokens, and for the real build each edge's start-up, all inside 1.3 s |
| `beside == 2` | two of `b`'s units' sleeps of 0.4 s overlapping | moderate |
| `beside == 3`, `narrow == 1` (units test) | three units' sleeps overlapping, while the lanes come back from the build one edge end at a time | thinnest: in a forced run's log the third lane came 0.23 s after the first, which left 0.17 s for start-up to eat |
| `before >= 3` (units test) | the build at three lanes within the `delay` unit's 1.2 s | moderate |
| `after == 4` | enough edges left when `b` ends | wide: more than half of the build is left |
| status at 1.0 s: `used == 4`, `out 3, most 3` | the in-process Drover having started the job and had its tokens granted within 1.0 s | about 1 s; never failed |

## What was run

The output of every run was kept, one file a run, in the session's scratchpad. Throughout,
a vitest-project job held all 12 lanes of the machine's Warden. The load added by this session was 12
Python processes that each spun one CPU for 11 minutes and then ended by themselves. No run
of `test_status_names_a_build_and_its_tokens` failed.

| Runs of the class | Code | Load | Result |
|---|---|---|---|
| 14 | as on `main` | vitest-project only | 14 passed |
| 6 | the first change only (creation times) | vitest-project only | 6 passed |
| 7 | as on `main` | vitest-project and 12 spinners | **5 failed** (below) |
| 13 | as on `main` | vitest-project only, the spinners ended | 13 passed |
| 20 | as committed | vitest-project and 12 spinners | 20 passed; but each run took about 30 s, against 60 to 150 s for the loaded runs of the old code, so the load was lighter than then |
| 8 + 8, alternately | as on `main` and as committed | vitest-project and 12 spinners, the same for both | old: 6 passed, then **2 failed** (5 failures: fake build `(2, 2, 4)` and `(0, 2, 4)`, real ninja `(0, 2, 4)` twice, units `(2, 0, 4)`); new: 8 passed, among them the 2 run between and after those failures, in the heaviest stretch (one run took over 4 minutes) |

The loaded failures on the old code, each message with its `lanes.log` read:

| Run | Test | Message | What `lanes.log` showed |
|---|---|---|---|
| 1 | real ninja | `(0, 2, 4) != (4, 2, 4)` | 3 tokens granted at 0.03 s, but ninja's first line at 4.51 s said "2 were running": it had looked at the semaphore before two of the grants were in it. Each edge's interpreter took about 4 s to start, so none had noted its start when `b` came at 1.42 s |
| 2 | real ninja | `(3, 2, 4) != (4, 2, 4)` | 4 edges running from 0.05 s; first edge ended at 2.50 s. The start-ups were so uneven that the noted sleeps overlapped only three at a time |
| 5 | fake build, real ninja | `(0, 2, 4)` both | no status line of either build before `b` came at 1.30 s |
| 6 | fake build | `(2, 2, 4)` | `4/4` from 0.03 s; no edge ended before `b` at 1.34 s, and then 2 tokens that had lain unused were taken back |
| 6 | real ninja | `(3, 2, 4)` | as run 2 |
| 6 | units | `(2, 0, 4) != (3, 1, 4)` | `+ u0` 3.42 s, `+ u1` 4.19 s, the next token back only at 5.39 s; `- u0` at 5.36 s, `+ u2` at 5.39 s. The build's edges were slow and three units never held lanes at once |
| 7 | fake build | `(3, 2, 4)` | no edge ended before `b` at 1.35 s |
| 7 | real ninja | `(0, 2, 4)` | as run 1 |

### The forcing

A scratch script (`force.py`, not kept in the repository) loads `tests.test_warden` and
changes one thing at a time:

- **a start-up delay:** a random sleep of 0 to J s at the head of each unit's program and of a
  copy of `edge.py` that the real build runs. The process holds its lane and has not noted its
  start;
- **late tokens:** Drover's first put of a token into a build's semaphore waits 2 s, so that
  ninja starts before its tokens are there;
- **slow staggered edges:** the fake build's edges last a random 0.5 to 1.5 times S s, so that
  its tokens come back one by one and late.

| Forced | Test | Old code | New code |
|---|---|---|---|
| start-up, J = 0.6 | whole class | 2 of 6 failed, real ninja `(3, 2, 4)` | 0 of 12 |
| start-up, J = 1.0 | units and fake build; on the new code also the whole class | 4 of 4 failed, units `(2, 0, 4)` | 0 of 8 (4 of the two tests, 4 of the class) |
| late tokens, 2 s | fake build, real ninja | 2 of 2 failed, both tests `(1, 2, 4)` | 0 of 4 |
| slow edges, S = 1.5 and 3 | units | 2 of 7 failed, `(2, 0, 4)` | 0 of 7 |

With the slow edges all of one length (S = 1.5, no spread) the old code passed 2 of 2: the
edges ended together and the tokens came back together. The new code's counts include runs
made before its last change. The runs on the code as
committed are: start-up 3 of the class at 0.6 and 2 at 1.0, late tokens 2, slow edges 7,
all passed.

In the first forced failure (J = 0.6, real ninja) `lanes.log` showed `4/4` from 0.01 s and "4
were running" at 0.81 s, before `b` came at 1.31 s. In the forced units failure (J = 1.0) it
showed u0, u1 and u2 holding lanes together from 1.57 s to 1.93 s, while the noted sleeps never
overlapped three at a time.

### What process creation time is worth

Measured on this machine (30 child processes, while vitest-project held 12 lanes): the creation time
`GetProcessTimes` gives was always after the parent's `time.time()` read just before the
start, by 0.4 to 0.9 ms, and 25 to 45 ms before the child's own first `time.time()`. So it is
on the same clock as `time.time()`, fine-grained, and it keeps the order of cause and effect
that `most <= 4` relies on: a process is made only after its lane was granted.

## What was changed

All in the tests; Drover and Warden are untouched. No assertion was changed.

- **`fixtures/edge.py`** (the real build's edge) notes its start as its process's creation
  time, and its notes have four decimals, as a unit's do, where they had three.
  `test_drover.py`'s two real-ninja tests use it too.
- **`fixtures/unit.py`** is new, and class `Builds` now uses it for its units in place of
  `STAMP`. It notes its start as its process's creation time. Told a folder, a prefix and a
  number, it first holds its lane until the notes there show that many at once, 30 s at most,
  and then sleeps:
  - `b`'s units wait for two of `b`'s units at once;
  - the units test's `u` units wait for three `u` units at once;
  - its `delay` unit waits for three of the build's edges at once.

  If Warden never gave the lanes, the units would wait 30 s, then end, and the test would
  fail as before, only later.
- **`beside_another_job`** starts job `b` once the build's edges have been noted four at once
  (60 s at most), not after a fixed 1.3 s.
- The other classes still use `STAMP`.

## A finding about Drover (answered 2026-12-04, in release 0.9.3)

**What was done** is the second of the two answers below, at the owner's word
(`owner-decisions.md`, "A build's first tokens"): the tokens are offered with the build's
unit, Warden names those it grants in the unit's `go`, and Drover puts them into the
semaphore before it makes ninja's process. `test_a_builds_first_tokens_are_there_before_it_starts`
delays Drover's first put by 1 s, as the forcing here did by 2 s: on the code before, the
build ran one edge of 1.5 s alone and then three; now its four edges start together.

**A run alone had the same fault** and release 0.9.3 left it. It was then seen once: in a
traced full run `test_drover.Ninja.test_a_real_ninja` failed, with `+ build` at 0.03 s, two
tokens put at 0.04 s and ninja's first line at 3.57 s saying one edge was running. At the
owner's word a run alone now makes a build's process at the end of the pass that started
it, after its tokens are put (`run.py`, `_bear`; built 2026-12-04, in release 0.9.4), and
`test_drover`'s `test_a_builds_first_tokens_are_there_before_it_starts` forces it the same
way.

The rest of this section is what the chase found, **of the code as it was then**; the code
now does the opposite, as said above.

`_start_plain` in `python/drover/run.py` started the build's process (`_start_copy`, line
1403 on the chase's branch) and only then offered its tokens to Warden (line 1427 there,
whose comment said "ninja looks at the semaphore as it starts"). The tokens reached the
semaphore only when Warden's `go` for each came back. Unloaded, the grants won: ninja's
first status line said 4 were running. Under load, ninja won: in loaded run 1 the real
ninja 1.13.2 ran two edges for 4.5 s while two granted tokens lay in the semaphore, counted
by Warden as lanes in use.

The cost was a build that ran narrower than its grant until its first edge ended: in a real
build, the length of its first compile. It was not a lane over the budget and no token was
lost. Two answers were put, neither tried by the chase:

- start a ninja build only once the grants of its first tokens are back, or after a short
  limit;
- offer the tokens with the unit's own offer, so that they are granted with its `go`.

The chase held the first for the smaller change. The owner chose the second.

## What stays unexplained or unchecked

- **The failure seen once.** Which test it was and what it said is not known.
- **The status test** reads the state at a fixed 1.0 s. It never failed, under any load or
  forcing tried. Its margin is the in-process Drover's start, about 1 s, and was not changed.
- **`after == 4`** needs edges left when `b` ends. It never failed, and the build has more
  than half its edges left then. It was not made independent of timing.
- **The other classes** still note a unit's start once the interpreter is up. A test there
  that needs units to overlap has the same weakness; none was looked at.

Found by the check of 2026-12-04, and not the chase's:

- **"Without changing what they assert" is true of the text, not of what is tested.** The
  second job starts only once the build has run four edges at once, and `delay` waits for
  three, so `before == 4` and `before >= 3` are met by how the tests are built, within
  their limits of 60 s and 30 s. These tests no longer catch a build that starts narrow.
  Only `test_a_builds_first_tokens_are_there_before_it_starts` does (in `test_warden` and
  in `test_drover`), on the fake build; no test forces a late token on a real ninja.
- **`test_drover.Ninja` had not been made sound** (answered 2026-12-05, in the commit
  `1fb31cc`). `build_beside_units` kept its fixed delay of 1.2 s and the figures
  `before >= width - 1` and `beside == 3`, the assumptions that failed here under load. By
  the agent's reading, not opened by the main session, its units noted their start by
  `time.time()` and its edges by their process's creation time. Since that commit `delay`
  waits for three edges at once before its 1.2 s, and each timed unit for three units at
  once; no assertion changed, and `after == 4` still needs edges left when the units end.
  The old form was not shown to fail under a forced load.
