# A ninja build under the runner: the toy trial (2026-11-29)

The owner's word: "The first task on the agenda after resumption is ninja support tested on a toy
build." This is what was built, what the trial showed, and what it leaves open. It answers the
Windows half of the spec's open point 8 (`spec/job-file.md` section 6a). No project was touched.

## What the runner does

In `python/drover/run.py`, for a plain process marked `"tool": "ninja"`:

- **A semaphore for each build.** The class `Jobserver` makes a named semaphore with no tokens and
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
- **Changed on 2026-12-03 (C27 in `cdr-summary.md`):** the build is ended when a status line
  shows two or more edges running with no announcement of the jobserver, not at its first
  status line; a pass that regenerates the manifest prints status lines before the announcement.
  The rest of this file is as it was written.
- **A ninja that ignores the jobserver is ended** at its first status line, as an error of the job
  (exit 2), if it has not printed `ninja: Jobserver mode detected` before it. Ninja 1.13.2 prints
  that line just before its first status line, so the check cannot come sooner.
- `CMAKE_BUILD_PARALLEL_LEVEL` is removed from the build's environment (`cmake --build` would make
  it a `-j`).
- A build that passes having printed neither a status line, nor the jobserver line, nor
  `ninja: no work to do` gets a warning: it cannot be told whether it kept to its lanes.
- A ninja build whose host is `wsl`, or a runner that is itself inside WSL, is refused.

The runner now also writes `lanes.log` beside `result.json` for every job: a line for each unit's
start and end and each movement of tokens, with the time and the lanes counted in use after it. A
build's tokens count there while they are out, taken by ninja or not.

## The trial

The toy is in `%TEMP%\drover-ninja-toy\`: a `build.ninja` of 45 edges that sleep (44 of 0.4 to
0.8 s and one of 9 s), run by Visual Studio 18's ninja 1.13.2, beside a process of 16 units of
0.6 s, four at once, that starts 2.5 s in. Width 6. Every edge and unit wrote its own start and end;
the picture below is drawn from those notes, not from the runner's account. `E` is an edge running,
`u` a unit.

```
  time  edges units
  0.00      5     0  EEEEE            the build, and a 2.5 s step on the sixth lane
  2.25      5     0  EEEEE
  2.50      5     2  EEEEEuu          the units arrive
  2.75      4     3  EEEEuuu
  3.00      3     4  EEEuuuu
  3.25      2     4  EEuuuu           the build is down to the long edge and one more
  5.00      2     4  EEuuuu
  5.25      2     1  EEu              the units are done
  5.50      6     0  EEEEEE           the build has all six lanes
  7.75      6     0  EEEEEE
  8.00      5     0  EEEEE            it runs out of edges; the long one ends at 9.1
most at one moment: 6 edges, 4 units, 6 of both
```

From `lanes.log` of the same run:

```
    2.60   5/6  - delay  pass
    2.61   6/6    1 token(s) offered to the build
    2.70   5/6    1 token(s) the build was not using, taken back
    2.70   6/6  + units/u00
    2.84   5/6    1 token back from the build
    2.84   6/6  + units/u01
    2.94   5/6    1 token back from the build
    2.94   6/6  + units/u02
    3.15   5/6    1 token back from the build
    3.15   6/6  + units/u03
```

| What was seen | Basis |
|---|---|
| Never more than six edges and units at once | the edges' and units' own notes |
| The first unit started 0.09 s after its process was started: the token offered at 2.61 was still in the semaphore and was taken back | lanes.log |
| The next three units started 0.14, 0.24 and 0.45 s later, each as an edge ended | lanes.log |
| With the units gone, the tokens offered between 5.12 and 5.58 s were first used at 5.70 and 6.15 s, when edges ended | lanes.log, status lines |
| The long edge kept its lane throughout | the notes |
| Ninja 1.12.1 (Visual Studio 2022's) on the same build: 18 edges at once; ended 0.5 s in, at its first status line, exit 2 | run of `old.job.json` |
| Ninja 1.13.2 behind a batch file that passes `-j4`: no jobserver line, no warning from ninja; ended the same way | run of `j.job.json` |
| `--jobserver-auth=<name>` alone in `MAKEFLAGS` is enough for 1.13.2 | first probe of the toy |
| `%r` in a status line counts the edge that has just finished | first probe of the toy |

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

- **Settled since: refuse, not weigh.** The runner ends a build that ignores the jobserver. The
  platform reviewer proposed instead to count it at ninja's default width and warn (P3). The owner,
  2026-11-29: "Yes, end it" (`owner-decisions.md`).
- **By the first status line an old ninja has already started its 18 edges.** They run until the
  first of them finishes. Nothing in the environment can stop that sooner.
- **ide-project and win32-project build with 1.12.1**, and win32-project's `tools/build.py` drops the
  environment Drover sets (`cdr-fit-win32-project.md`, V1 and V2). Under this runner their builds
  would be ended. Until they move to 1.13, a job file gives such a build a `width` and no `tool`.
- **Width changes only at edge ends, both ways.** A long link holds its lane; lanes freed by units
  wait for the next edge to end before the build uses them (0.1 to 0.6 s in the toy, as long as
  the shortest running edge in a real build).
- **The units' side of "units first" has no limit.** A long queue of units keeps the build at one
  lane until it is empty. That is the standalone runner's rule; Warden's sharing rule is draft 6's
  business.
- **A token is not a lane for an LTCG link** (four threads by default; `cdr-platform.md`).
- **WSL** has no ninja, and its make is 4.3, older than ninja's Linux jobserver needs: untried.
- **Two builds in one job** share the free lanes evenly by code that no test runs.
- **A real build** (compilers, a generator step, a link) has not been run under it.
