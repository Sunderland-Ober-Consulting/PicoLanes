# Design: the shared runner

**Draft 1, 2026-11-27. Not approved.** It sits between the projects and the server of
[design-server.md](design-server.md) and speaks [design-protocol.md](design-protocol.md) to it. "The runner"
is a working name.

## 1. Why

The owner (2026-11-27): "I am now wondering if we should have not only a shared server, but also a shared
runner that each job would use. The runner could have bindings for python, node.js, etc. [...] I worry that a
lot of the job-side scripting work would be repeated, each copy half-baked in its own way." And: "I'm not
opposed to deep integration, e.g. having the runner host python and expose a pythonic interface that's easy
for a project to use. Ditto for node.js." And: "we are not married to anything. If we'll need to write our
own minimal node.js test runner that sits on top of the shared runner: so be it."

The inventory agrees. Five executors exist, each with its own answer to the same questions: ide-project's
`run-tests.py`, win32-project's `runscript.py`, the docs repo's lane runner, vitest-project's pools and wsl-project's
`check-all.sh`. A sixth, wsl-project's `run.py`, was about to be written. Between them: five ways to choose a
width, three ways to order by history, two ways to measure CPU time, and timeouts that each learned about
load separately.

## 2. What it is

One program, the same for every project. A session starts it in place of the project's own executor:

```
runner <plan> [selection]
```

It reads a **plan** (the project's list of units), connects to the server as one job, and executes the
units: as many at once as its lanes allow, longest first, each with what it needs. It is a child of the
session that started it, and every unit is its child, so units run in the session's environment and are
killed with it. The server stays small and never holds a project's processes.

A project keeps what only it knows: which units exist, what each needs, and what the results mean. It gives
up the executing.

## 3. What the runner does for every unit, in every project

| Concern | Behaviour |
|---|---|
| Width | Follows the server's `grant` as it changes; a lower grant takes effect when units end |
| Named resources | Taken before the unit starts and never while a lane is counted as busy; given back when it ends |
| Order | Units that are ready start longest first by the server's history; a project may add its own order |
| Dependencies | A unit names the units it must follow; a failed unit's dependants are reported as not run |
| Measurement | Wall and CPU time per unit, the same way everywhere: a job object round each unit's process tree on Windows, `/proc` inside WSL. Reported to the server with every unit's end |
| Timeouts | A unit's clock starts when the unit starts, never while it waits for a lane or a resource. On expiry the whole process tree of the unit is ended |
| Output | Each unit's whole output always goes to its own log file. The console is quiet by default (owner, 2026-11-27: "Verbose console output is good for debugging but shouldn't be the default"); see section 3a |
| Retries | Only when the plan says so, and always recorded: a unit that failed and then passed is reported as flaky, to the server too |
| Progress | Every unit start and end goes to the server; the total is known from the plan |
| Priority | Unit processes start at below-normal priority unless the unit opts out (owner, 2026-11-28) |
| The server is down | The owner's rule (design-server 8.1): finish what runs, keep the queue, then one unit at a time, skipping units that need a named resource, until the server is back |
| No server at all | The standalone switch: a fixed width, no resources checked beyond this run |

## 3a. What the console shows

The readers are mostly sessions, which pay for every line, and the owner, who has the window for progress.

**By default:**
- one line when the run starts: the plan, the number of units, where the logs go;
- each failure as it happens: the unit's name, its result, the last lines of its log, and the log's path;
- a line when the run starts or stops waiting ("waiting for `afd` since 14:02", "the server is down; one
  unit at a time");
- a status line at most once every 30 seconds, and only if something changed: units done of total, lanes
  held, expected time left;
- a summary: counts, the failed and flaky units by name, wall time, and the exit code's meaning.

A run of 300 passing units that takes two minutes prints about six lines.

**With `--verbose`:** a line per unit as it starts and ends, with its times and its lanes, and grants as they
change. **With `--unit-output`:** the units' own output as well, each line prefixed with its unit's name.
Both can be turned on for one unit by name.

**Always:** the log files, and one result record for the run in a fixed format, whatever the console showed.
A failing run never needs to be run again verbosely just to see what failed.

## 4. The plan

A plan is data: a list of units. Each unit has:

| Field | Meaning |
|---|---|
| `name` | Stable from run to run; the key for history |
| what to run | One of the three kinds in section 5 |
| `after` | Names of units that must have passed first |
| `needs` | Named resources, each exclusive or shared |
| `weight` | Lanes it occupies if not one; history corrects it |
| `timeout` | Seconds of running time |
| `host` | `windows` or `wsl` |
| `measure` | Marks a performance measurement (design-server 7a) |
| `priority`, `retries`, `env`, `cwd` | As needed |

A project supplies the plan in whichever way suits it:
- **a file**, for a fixed list (a batch of steps);
- **a plan script** in its own language, which the runner executes and which prints the plan. This is where
  the project's knowledge lives: discovery of test files, tables of executables, skip rules, shards;
- **units that add units**: a unit may hand the runner more units when it ends. A build can then be followed
  by the tests it produced, and a "collect" step by the cases it found.

The selection on the command line (`--only`, by name or pattern) is the runner's, so it works the same in
every project.

## 5. Three kinds of unit

### 5.1 A command

A process with arguments. Most of what the inventory found is this: test executables, Python scripts, IDE
lanes, batch steps, comparison scripts. Where an existing test program takes `--list` and `--only`, as
wsl-project's `petest.py` and `linuxtest.py`, ide-project's task table and win32-project's suites do, the plan
script turns its list into one unit per item with no change to the test program.

### 5.2 A call into a worker

For tests that live inside one interpreter, where a process per test is too slow (ide-project's units have a
median of 0.3 s, mostly process start; vitest-project's files 0.05 s).

- The runner keeps a pool of **workers**: long-lived processes of the project's interpreter, at most one per
  lane.
- It hands a worker the name of the next unit on standard input; the worker runs it and answers with the
  result on standard output. One line each way.
- A worker is started when a lane is free and work is waiting, reused while there is work, and ended when
  lanes are taken away or the queue is empty.
- A unit may ask for a fresh worker (it changes process-wide state) or for a worker to itself.
- A worker that dies fails the unit it was running and nothing else.

The worker program is ours, one per language, and small. A project never writes one.

### 5.3 An elastic tool

A tool that runs its own pool and cannot be driven unit by unit: ninja, vitest, a nested runner. The runner
treats it as one unit whose width changes:

- **Width from outside while it runs**, where the tool can take it. The runner gives the tool an address in
  its environment and speaks `want` and `grant` to it, the same two messages it speaks to the server; the
  tool's lanes come out of the job's. vitest-project's test tree already works this way against its own broker. For
  ninja 1.13 and later the runner holds a jobserver semaphore for that build and feeds it from the grant.
- **Width at start**, where it cannot: the runner passes the granted number as an argument or a variable
  (`-j`, `--jobs`, `VITEST_MAX_WORKERS`) and counts those lanes as busy until the tool exits. This is all
  ninja 1.12.1 allows, which is what ide-project and win32-project build with today.

Progress from an elastic tool comes from a reporter plug-in where we have one (section 6), or from a pattern
over its output (`[k/N]`).

## 6. Language integration

### 6.1 "Hosting" the interpreter

The runner should own the interpreters and hide the processes; it should not load an interpreter into its
own process. From a project's side the two look the same: tests and the plan are written in Python or
JavaScript against a small package, and nothing in the project starts a process or counts a core. The
reasons to keep the interpreters in worker processes:

- **A crashing test must not take the run down.** wsl-project's tests load native code through ctypes.
- **Each project has its own interpreter.** ide-project runs free-threaded Python 3.14t; wsl-project runs one
  Python on Windows and another inside WSL; the Node.js projects have their own `node_modules`.
- **Lanes are processors.** Running units side by side needs separate processes or free-threaded threads
  whichever way the interpreter is loaded.
- **Measurement and timeouts are per process tree.** A unit in its own worker can be measured and ended
  cleanly.
- **Embedding Node.js is a large undertaking** for no gain over a worker.

If the runner itself ends up written in Python or JavaScript, that language's worker can be the runner's own
runtime; nothing here depends on it.

### 6.2 Python

A small package gives a project:

- **a plan API**, for the plan script:
  ```python
  from runner import plan

  p = plan("ide-project", entry="tests")
  build = p.tool("build", ["ninja"], width_arg="-j{n}", needs=["tree"])
  for exe in C_TEST_EXES:
      p.command(exe.name, [exe.path], after=build, timeout=30)
  p.command("afd", ["python", "afdtest.py"], needs=["afd"], host="wsl")
  p.calls("lifecycle", module="tools.lifecycle_test", after=build)   # one unit per test function
  ```
- **a minimal test runner** for tests that run inside the Python worker (section 6.5).

No pytest adapter: no project in scope uses pytest (checked by search on 2026-11-27), and the owner dropped
it the same day ("Let's not worry about pytest since we don't use it").

### 6.3 Node.js

- **a plan API**, the same shape as Python's.
- **a minimal test runner** for tests that run inside the Node.js worker (section 6.5).
- **vitest as an elastic tool**, for the projects that stay on vitest. vitest keeps executing its own files, because its workers depend on its
  main process to transform modules; an outside runner cannot start them one by one. What we add:
  - a **gate** loaded through vitest's `setupFiles`: before a test file runs, its fork asks the runner for a
    lane and waits holding nothing. vitest-project does exactly this today against its own broker
    (`vitest.config.ts:58-67`), so the technique is proven in one of our projects. vitest's own
    `maxWorkers` becomes only an upper bound;
  - a **reporter** that sends each file's start and end to the runner, for progress and history.
  For vitest-project this replaces its private broker with the runner's address in `Z80JS_JOBSERVER`. For page, whose
  whole suite is 1.5 s, width at start is enough.

### 6.4 Everything else

C and other compiled test programs are command units. So are batch files and shell scripts. A test program
that bundles many cases, like ide-project's `test_cli.exe`, is split by a `--list` and `--only` convention when it
supports one, and is one unit otherwise.

### 6.5 Two minimal test runners, one architecture

The owner (2026-11-27): "Perhaps we want a minimal node.js *and* python runner, of a similar architecture."

Each is a small library in its language, plus the worker of section 5.2. Together they are what a project
writes tests against when its tests live inside an interpreter. They share one architecture, so that what a
person or a session learns in one project holds in the next:

1. **Collecting is separate from running.** Loading a test module registers its tests and runs none. A
   worker collects and hands the runner the list, as units that add units (section 4). Nothing has to be
   discovered by a plan script.
2. **A test declares what the runner must know, where it can be read without running it:** a stable name,
   and when needed a timeout, named resources, a weight, "needs a fresh process", "is a measurement".
3. **The runner chooses the size of a unit.** One long test is a unit. Many tiny tests of one module are
   sent to a worker as one unit, so that hand-out costs nothing next to the tests. History decides which is
   which; a module with no history starts as one unit.
4. **Shared set-up is declared with its scope** (the test, the module, the worker) and built once per worker
   for that scope. The runner prefers to send a module's tests to a worker that already has its set-up, and
   falls back to any free worker.
5. **One result record in both languages:** name, pass, fail or skip, wall and CPU time, the message and
   location of a failure. The runner and the server never see a language.
6. **Nothing clever.** Plain assertions, no rewriting of source, no automatic mocking, no configuration
   file. What a test needs is in the test.

What each looks like:

```python
from drover.test import test, setup, needs, fresh

@setup(scope="module")
def loader():
    with load_k32state() as lib:
        yield lib

@test
def lasterror_is_per_thread(loader):
    assert loader.get_last_error() == 0

@test(timeout=90)
@needs("afd")
def afd_poll_is_bounded(loader): ...

@test
@fresh                      # patches process-wide state
def print_is_patched(): ...
```

```js
import { test, setup } from "drover/test";
import assert from "node:assert/strict";

const site = setup("module", async () => buildFixtureSite());

test("links resolve", async () => {
  assert.equal((await site()).brokenLinks.length, 0);
});

test("regex safety", { timeout: 60, weight: 4 }, async () => { /* ... */ });
```

Where they would be used first, from the inventory:
- **Python:** ide-project's `lifecycle_test.py` (263 self-tests in one 49 s task) and the 100 self-tests of its
  runner; wsl-project's k32state groups and selftests, `petest.py` and `linuxtest.py`; win32-project's check
  suites. Marking the tests that touch process-wide state as `fresh` is the work that splits ide-project's
  longest task.
- **Node.js:** the docs repo's 34 `test.bat` steps and its check scripts; page.

What they are not: a replacement for vitest in vitest-project. Its 349 test files are written against vitest's API
and stay on it, through the gate of section 6.3. A layer that lets vitest-style files run on the minimal
Node.js runner is possible and is not planned.

Neither minimal runner is in the prototype, which needs only command units. They come with the first
project whose tests live inside an interpreter.

## 7. WSL

The runner is a Windows program. For units with `host: wsl` it starts one helper inside WSL per job, over a
`wsl.exe` channel that it holds open, and sends it units to run. The helper starts them, measures their CPU
time from `/proc`, and reports back.

- This replaces wsl-project's seven `wsl.exe` launches per batch with one, and pays the virtual machine's
  start (2.4 to 5.4 s when stopped) once.
- The helper has no connection of its own to the server; the Windows runner speaks for the job.
- A Linux process that itself needs the server (a nested elastic tool) uses the relay of design-server
  section 3.
- Untested: holding the channel open for the length of a batch (probed for 2 s only).

## 8. What stays with each project

- The plan: what the units are, their needs, their order where history is not enough, what to skip.
- The meaning of results beyond pass and fail: ide-project's verdict rules and the logs it commits, wsl-project's
  comparison of whole-run totals, win32-project's "offer a full run" note. The runner writes one result record
  per run in a fixed format; the project turns that into whatever its process requires.
- The hard splits. The runner makes small units cheap to run; it does not make a large unit small. ide-project's
  `lifecycle.py self-test` (263 self-tests sharing process state) and wsl-project's oleaut check (one
  process, judged on the totals of a whole run) need work in those projects.

## 9. Moving the projects over

In the order I would take them:

| Project | Why this place in the order | What changes |
|---|---|---|
| wsl-project | No `run.py` exists yet, and its batch is the long serial case | The batch becomes a plan of command units on both hosts; `afd` is a named resource on only the units that need it; the fixed work folders become resources or get a folder per unit |
| win32-project | Its runner already has the shape: chains of processes, longest first | Chains become units with `after`; `--jobs` and the times file go; `sound` and the fixed temp folders become resources |
| docs repo | Several small executors with different rules | The lane runner, `examples`, `shoot_docs` and `package-tests` become plans; `test.bat` becomes a plan of 34 units, most of them one lane; the build is an elastic tool once its width stops being a constant |
| ide-project | The largest runner and a formal process around it | The task table becomes the plan script; the pool, the job objects and the timing lines move to the runner; verdict rules and logs stay |
| vitest-project | Already has a budget of its own | vitest as an elastic tool on the runner's address; lockstep by corpus as command units; `perf ab` as measured units |
| page | Tiny and in maintenance | One elastic unit with its width at start |

## 10. Risks

- **Everyone's tests depend on one program.** A bug in it stops every project. It needs tests of its own as
  strict as any project's, and it must be installed once and found by name; three vendored copies of
  tbbroker show what the alternative costs.
- **It can grow without end.** Each project will want its special case in the runner. The line: the runner
  executes and measures; it does not know what a test is for.
- **The plan format becomes a contract** between the runner and six projects, so it needs a version from the
  first day.
- **Moving ide-project is expensive**, and its process is strict about what a test run is. It goes late for that
  reason.
- **A second system.** The grant model is unproven. The prototype should be the smallest runner that can
  run wsl-project's batch, and should be thrown away.

## 11. Open points for the owner

None in this document. The one open point of the design is in design-server section 12: how far
measurement goes in the first version.

Settled on 2026-11-27: no pytest adapter; minimal Python and Node.js test runners of one architecture (6.5);
a quiet console by default (3a); names left to the designer (section 13). Settled on 2026-11-28: unit
processes run at below-normal priority by default, with an opt-out per unit. The risk accepted with it:
timing-sensitive tests can be starved when the owner's own work is heavy, which is what the opt-out is for.

## 12. What the prototype should prove

Replacing design-server section 13: a throwaway server, window and runner, with wsl-project's batch as the
first plan (command units on Windows and in WSL, `afd` as a resource), and a second job running beside it:

- do two jobs share the budget as fair share, small first says, and how fast do they rebalance;
- does the batch's wall time fall towards the owner's "10 minutes would be long", and what stands in the way
  when it does not;
- do per-unit CPU figures from the job object and from `/proc` agree with what the tests' own logs say;
- does the server-down rule hold when the server is killed mid-run;
- does the WSL helper's channel stay up for a whole batch.

Running wsl-project's batch needs the owner's word, and changes nothing in that project: the plan lives in
this repository.

## 13. Names

The owner (2026-11-27): "Names: up to you. Go crazy, it's fine." Chosen, and cheap to change until the
prototype exists:

| Thing | Name | Why |
|---|---|---|
| The whole system | **Lanes** | It is what gets shared |
| The server | **Warden** | It keeps the lanes and the named resources, and enforces nothing by force |
| The shared runner | **Drover** | It drives a herd of units down whatever lanes it is given |
| The window | **Lookout** | It only watches, and can call a halt |
| The Python and Node.js packages | `drover` (`drover.plan`, `drover.test`) | One name in both languages |
| The server's pipe | `\\.\pipe\warden.<user>` | Fixed, per user |
| The address an elastic tool is given | `DROVER_LANES` in its environment | Speaks `want` and `grant` |
| The standalone switch | `DROVER_STANDALONE=<width>` | Never look for Warden; run at this width |

The design documents keep saying "the server" and "the runner" where the plain word reads better.
