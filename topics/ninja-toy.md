# A ninja build under the runner: how it behaves

This is what the runner does for a ninja build, what a toy build showed of ninja's behaviour,
and what is open. It answers the Windows half of the spec's open point 8 (`spec/job-file.md`
section 6a).

## What the runner does

In `python/drover/run.py` and `builds.py`, for a plain process marked `"tool": "ninja"`:

- **A semaphore for each build.** The class `WinSemaphore`, for a `Jobserver`, makes a named semaphore with no tokens and
  names it in `MAKEFLAGS` (`--jobserver-auth=<name>`, nothing else in the value). The name is new
  for every build, since a killed ninja does not return its tokens.
- **One lane for the build itself**, the slot ninja always has. Every further lane is a token.
- **Units first.** After each pass over the waiting units, if none of them waits for a lane, every
  free lane goes into the semaphore as a token. If a unit waits for a lane and for nothing else (a
  place in a copy and its resources are there), the runner takes tokens back.
- **An idle token never denies a unit a lane.** The runner counts every token that is out of its
  hands, but before it denies a unit it tries to take tokens out of the semaphore with a zero
  timeout. Those ninja has not taken come back at once. This is the reviewer's fix (P2, A6).
- **A token ninja holds** comes back when its edge ends, and only to someone already waiting. So a
  thread waits on the semaphore for as many tokens as the waiting units lack, and posts each to
  the runner's queue.
- **Progress.** `NINJA_STATUS` is `@drover-ninja %f/%t %r | `. Those lines become the unit's
  progress, go to `lanes.log`, and are kept out of the build's log. `result.json` gains, for the
  build's unit, `build`: the edges done, the total, and the most ninja reported running.
- **A ninja that ignores the jobserver is ended** as an error of the job (exit 2) when a status
  line shows two or more edges running and it has not printed `ninja: Jobserver mode detected`
  (a pass that regenerates the manifest prints status lines before the announcement). Ninja
  1.13.2 prints that line just before its first status line, so the check cannot come sooner.
- `CMAKE_BUILD_PARALLEL_LEVEL` is removed from the build's environment (`cmake --build` would make
  it a `-j`).
- A build that passes having printed neither a status line, nor the jobserver line, nor
  `ninja: no work to do` gets a warning: it cannot be told whether it kept to its lanes.
- A ninja build whose host is `wsl`, or a runner that is itself inside WSL, is refused.

The runner writes `lanes.log` beside `result.json` for every job: a line for each unit's
start and end and each movement of tokens, with the time and the lanes counted in use after it. A
build's tokens count there while they are out, taken by ninja or not.

## What a toy build showed

A `build.ninja` of 45 edges that sleep (44 of 0.4 to 0.8 s and one of 9 s), run by Visual Studio
18's ninja 1.13.2 at width 6, beside a process of 16 units of 0.6 s, four at once, that starts
2.5 s in. Every edge and unit wrote its own start and end.

| What holds | Basis |
|---|---|
| Never more than six edges and units at once | the edges' and units' own notes |
| A token offered when a unit starts is still in the semaphore and is taken back at once | lanes.log |
| The next units start as edges end, each taking the lane its edge frees | lanes.log |
| With the units gone, tokens offered are first used when edges end | lanes.log, status lines |
| The long edge keeps its lane throughout | the notes |
| Ninja 1.12.1 (Visual Studio 2022's) on the same build runs 18 edges at once and is ended at its first status line, exit 2 | run of `old.job.json` |
| Ninja 1.13.2 behind a batch file that passes `-j4` prints no jobserver line, no warning, and is ended the same way | run of `j.job.json` |
| `--jobserver-auth=<name>` alone in `MAKEFLAGS` is enough for 1.13.2 | first probe |
| `%r` in a status line counts the edge that has just finished | first probe |

## The tests

`python/tests/test_drover.py`, class `Ninja`: three tests, about 15 s together.

- Two use `tests/fixtures/fakeninja.py`, which behaves as ninja 1.13 was measured to (and, as
  `old`, as 1.12), so they need no ninja on the machine.
- One writes a toy build and runs a real ninja. It runs if Visual Studio 18's ninja is at its
  usual path, or if `DROVER_TEST_NINJA` names one of 1.13 or later.

They check, from the notes the edges and units write: never more at once than the width; all of
it to the build while it is alone; three lanes to the units when they come, which leaves the build
one; the full width back to the build afterwards.

A trap met on the way: two processes that append to one file lose lines on Windows. Each note is
therefore an empty file of its own, named for what it says.

## What is not settled

- **Decided: refuse, not weigh.** The runner ends a build that ignores the jobserver, and does
  not count it at ninja's default width with a warning. The owner, 2026-11-29: "Yes, end it"
  (`owner-decisions.md`).
- **By the first status line an old ninja has already started its 18 edges.** They run until the
  first of them finishes. Nothing in the environment can stop that sooner.
- **ide-project and win32-project build with 1.12.1**, and win32-project's `tools/build.py` drops the
  environment Drover sets. Under this runner their builds
  would be ended. Until they move to 1.13, a job file gives such a build a `width` and no `tool`.
- **Width changes only at edge ends, both ways.** A long link holds its lane; lanes freed by units
  wait for the next edge to end before the build uses them (0.1 to 0.6 s in the toy, as long as
  the shortest running edge in a real build).
- **The units' side of "units first" has no limit.** A long queue of units keeps the build at one
  lane until it is empty.
- **A token is not a lane for an LTCG link** (four threads by default).
- **WSL** has no ninja of 1.13, and its make is 4.3, older than ninja's Linux jobserver needs:
  untried.
- **A real build** (compilers, a generator step, a link) has not been run under it.
