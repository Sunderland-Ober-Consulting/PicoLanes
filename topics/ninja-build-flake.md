# The ninja build tests and their timing

The tests of class `Builds` in `python/tests/test_warden.py` (and `Ninja` in
`test_drover.py`) check how a ninja build shares lanes with units. This file says what each
assertion depends on, how the tests are kept sound under load, and what is still open.

## In short

- **Under heavy load the class failed by the tests' assumptions about timing, not by a fault
  of Drover or Warden.** The tests must not assume that:
  1. a process's start-up is short beside its sleep of 0.25 to 0.4 s;
  2. the build reaches four edges at once within a fixed 1.3 s;
  3. the build's tokens come back to the units before the first unit has ended.
- **The tests are made sound without changing the text of what they assert** (below), and pass
  on a full machine. The status test never failed.
- **One thing found was Drover's:** a ninja build's first tokens are in the semaphore before
  ninja starts. See "The first tokens".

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

## How the tests are made sound

All in the tests; no assertion's text is changed.

- **Process creation time is the clock for a start.** The creation time `GetProcessTimes`
  gives is on the same clock as `time.time()`, a fraction of a millisecond after the parent's
  call to start it and tens of milliseconds before the child's own first `time.time()`. So it
  keeps the order of cause and effect that `most <= 4` relies on: a process is made only after
  its lane was granted.
- **`fixtures/edge.py`** (the real build's edge) notes its start as its process's creation
  time, with four decimals as a unit's notes have. `test_drover.py`'s two real-ninja tests use
  it too.
- **`fixtures/unit.py`**, which class `Builds` uses for its units in place of `STAMP`, notes
  its start as its process's creation time. Told a folder, a prefix and a number, it first
  holds its lane until the notes there show that many at once, 30 s at most, and then sleeps:
  - `b`'s units wait for two of `b`'s units at once;
  - the units test's `u` units wait for three `u` units at once;
  - its `delay` unit waits for three of the build's edges at once.

  If Warden never gave the lanes, the units would wait 30 s, then end, and the test would fail
  as it would have, only later.
- **`beside_another_job`** starts job `b` once the build's edges have been noted four at once
  (60 s at most), not after a fixed 1.3 s. The fake build's edges from the thirtieth on last
  until job `b` is done, 3 s at most each (`FAKE_NINJA_HOLD`): under load `b`'s units started so
  slowly that a build of short edges ended first, and `b` had all four lanes and the build none
  after it (lanes 4, 4, 0 where 4, 2, 4 were due, 2026-12-14).
- **`ServiceLanes`, the tests that failed by timing** (the owner, 2026-12-17: make them stand
  heavy load), use `WardenCase.unit`, which is `fixtures/unit.py`, in place of `STAMP`:
  - in `busy`, b's unit that is to be running still when the unit that uses the service
    starts holds its lane until that unit's process is made, 30 s at most;
  - the three jobs' units wait for the three at once, and job a's unit, where two jobs say
    different lanes, until b's unit has begun;
  - beside a build, the unit's start is its process's making, the edges' clock; it runs 4 s
    and not 3, and the build is looked at from 2.5 s after it and not 1.5 s, since the unit's
    own start-up no longer gives the build that time to give its tokens back.
- The other classes still use `STAMP`.
- **`test_drover.Ninja`** (`build_beside_units`) is sound the same way: `delay` waits for three
  edges at once before its 1.2 s, and each timed unit for three units at once.
- The tests pass on every lane and twelve CPU spinners, with a unit's start-up delayed, a token
  put late, or the fake build's edges slow and staggered.

## The first tokens

Ninja looks at the semaphore as it starts and then only when an edge ends. A build whose
tokens reach the semaphore after ninja starts runs narrower than its grant until its first
edge ends: in a real build, the length of its first compile.

- **Under Warden** (release 0.9.3 and later) the tokens are offered with the build's unit,
  Warden names those it grants in the unit's `go`, and Drover puts them into the semaphore
  before it makes ninja's process.
- **Alone** (release 0.9.4 to 0.34.3; since then its tokens come with its `go`, as under Warden, `inside.py`) Drover makes a build's process at the end of the pass
  that started it, after its tokens are put (`alone.py`, `Alone.bear`).
- `test_a_builds_first_tokens_are_there_before_it_starts`, in `test_warden` and in
  `test_drover`, delays Drover's first put by 1 s; without the rule the build runs one edge
  alone and then three.

## A token too many

When lanes are wanted, a thread of Drover's waits for the tokens that are to come back
(`builds.py`: `Jobserver`, and the thread in `WinSemaphore`). Until the main loop has read
that the thread got one, it must not count the token as still out: it would take another that lay there for a moment, as one does
when several edges end together, and the build would be a lane below what Warden let it have
until it was offered another.

- **The rule.** The jobserver counts the tokens its thread got and the loop has not read of
  (`came`), and the thread stands still while the loop takes tokens. **Not when it waits for as
  many already** (release 0.17.3 and later): it then gets what lies there by itself, and a
  token given back while it stood still could go to ninja's next edge. In a run alone the same
  code is used, and was not tried for it.
- With a pause of 10 ms put into Drover's loop, as a full machine gives it, a real ninja with
  builds of equal edges loses no lane.
- `test_a_token_on_its_way_back_is_not_asked_for_again` in `test_drover` shows the fault each
  time.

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
