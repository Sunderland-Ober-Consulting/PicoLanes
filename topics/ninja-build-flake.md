# The ninja build test that failed once under load (2026-12-04)

The tests of class `Builds` in `python/tests/test_warden.py` (and `Ninja` in
`test_drover.py`) check how a ninja build shares lanes with units. Under heavy load they used
to fail by their own assumptions about timing; this file says what each assertion depends on,
how the tests were made sound, and what is still open.

## In short

- **Under heavy load the class failed by the tests' assumptions about timing, not by a fault
  of Drover or Warden.** In each failure `lanes.log` showed Warden and Drover doing what the
  test claims, and the budget was never passed. The tests wrongly assumed three things:
  1. a process's start-up is short beside its sleep of 0.25 to 0.4 s;
  2. the build reaches four edges at once within a fixed 1.3 s;
  3. the build's tokens come back to the units before the first unit has ended.
- **The tests were made sound without changing the text of what they assert** (below), and
  then passed under the same load. The status test never failed.
- **The one failure first seen** is taken to be one of these; its message was not kept.
- **One thing found was Drover's:** a ninja build's first tokens are now in the semaphore
  before ninja starts. See "A finding about Drover".

## What each assertion depends on

Budget 4. The fake build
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

The class failed under a project's job on every lane and twelve CPU spinners, and passed
without the spinners; the old tests also failed when a unit's start-up was delayed, a token
was put late, or the fake build's edges were slow and staggered. The tests as changed passed
all of these. The runs' output was not kept; git history has the figures.

### The forcing

The forcing script was a scratch file and is not kept: a random start-up delay in each unit
and edge, a late first token, slow staggered edges.

### What process creation time is worth

The creation time `GetProcessTimes` gives is on the same clock as `time.time()`, a fraction of
a millisecond after the parent's call to start it and tens of milliseconds before the child's
own first `time.time()`. So it keeps the order of cause and effect that `most <= 4` relies on:
a process is made only after its lane was granted.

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
- **`test_drover.Ninja`** (`build_beside_units`) is made sound the same way: `delay` waits
  for three edges at once before its 1.2 s, and each timed unit for three units at once.

## A finding about Drover (answered 2026-12-04, in release 0.9.3)

Ninja looks at the semaphore as it starts and then only when an edge ends. A build whose
tokens reach the semaphore after ninja starts runs narrower than its grant until its first
edge ends: in a real build, the length of its first compile.

- **Under Warden** (since release 0.9.3) the tokens are offered with the build's unit, Warden
  names those it grants in the unit's `go`, and Drover puts them into the semaphore before it
  makes ninja's process.
- **Alone** (since release 0.9.4) Drover makes a build's process at the end of the pass that
  started it, after its tokens are put (`run.py`, `_bear`).
- `test_a_builds_first_tokens_are_there_before_it_starts`, in `test_warden` and in
  `test_drover`, delays Drover's first put by 1 s; on the code before, the build ran one edge
  alone and then three.

## A fault in Drover: a token too many (2026-12-11, release 0.17.2)

`beside == 2` was 3 about once in 100 runs, on the code before as well.

- **What happened.** When lanes are wanted, a thread of Drover's waits for the tokens that are to come
  back (`run.py`, `Jobserver`). Until the main loop had read that the thread got one, it counted
  the token as still out, and took another that lay there for a moment, as one does when several
  edges end together. The build was left a lane below what Warden let it have, until it was offered
  another: 0.4 s in the test. Warden was told of every token, so no lane was used twice.
- **A real ninja had it too.** With a pause of 10 ms put into Drover's loop, as a full machine
  gives it, 21 of 42 builds of equal edges lost a lane so; with the fix none of 42, and the test
  passed 300 times of 300.
- **The fix.** The jobserver counts the tokens its thread got and the loop has not read of
  (`came`), and the thread stands still while the loop takes tokens. **Not when it waits for as
  many already** (since release 0.17.3; 0.17.2 stopped it at each pass): it then gets what lies
  there by itself, and a token given back while it stood still could go to ninja's next edge. It
  showed as a failure of `test_lanes_go_to_the_units_and_come_back`, 3 of 180 runs on 0.17.2, none
  on 0.17.1 and none of 240 since; the lanes came back there all the same. In a run alone the same
  code is used, and was not tried for it.
- `test_a_token_on_its_way_back_is_not_asked_for_again` in `test_drover` shows the fault each time.

## What stays unexplained or unchecked

- **The status test** reads the state at a fixed 1.0 s. It never failed, under any load or
  forcing tried. Its margin is the in-process Drover's start, about 1 s.
- **`after == 4`** needs edges left when the units end. It never failed, and the build has
  more than half its edges left then. It is not independent of timing.
- **The other classes** still note a unit's start once the interpreter is up. A test there
  that needs units to overlap has the same weakness; none was looked at.
- **What is tested is less than the text of the assertions says.** The second job starts only
  once the build has run four edges at once, and `delay` waits for three, so `before == 4` and
  `before >= 3` are met by how the tests are built, within their limits of 60 s and 30 s.
  These tests no longer catch a build that starts narrow. Only
  `test_a_builds_first_tokens_are_there_before_it_starts` does, on the fake build; no test
  forces a late token on a real ninja.
