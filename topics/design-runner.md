# Design: Drover, the shared runner

**Draft 6, revised after two reviews and the simulator, 2026-11-29. Not approved.** Drover sits between the projects and Warden
([design-server.md](design-server.md)) and speaks [design-protocol.md](design-protocol.md) to it. What a
project writes against is no longer described here: the job file and the process interface, Droverish,
are specified in [../spec/](../spec/README.md), and `spec/` is right wherever this file differs. Draft 5
brought this file into line with the decisions made since draft 4. Draft 6 changes little here: the
runner without Warden and its ninja build now exist, and the rules Drover follows towards Warden changed
with design-server sections 4 and 8. Section 14 says what changed.

## 1. Why

The owner (2026-11-27): "I am now wondering if we should have not only a shared server, but also a shared
runner that each job would use. The runner could have bindings for python, node.js, etc. [...] I worry that a
lot of the job-side scripting work would be repeated, each copy half-baked in its own way." And: "we are not
married to anything. If we'll need to write our own minimal node.js test runner that sits on top of the
shared runner: so be it."

The inventory agrees. Five executors exist, each with its own answer to the same questions: ide-project's
`run-tests.py`, win32-project's `runscript.py`, the docs repo's lane runner, vitest-project's pools and wsl-project's
`check-all.sh`. A sixth, wsl-project's `run.py`, was about to be written.

## 2. What it is

One program, the same for every project. A session starts it in place of the project's own executor:

```
drover <job file> [selection] [parameters]
```

- **A job file lists processes to start** (section 4). Each process says which units it can run, and runs
  one when Drover tells it to (section 5). That is the whole interface between Drover and a project.
- **Drover keeps the job's queue.** It offers Warden the units that are ready, those with no recorded time first and then the longest chains, and
  releases each one to a process when Warden says `go` (design-server section 4).
- **It is a child of the session that started it**, and every process is its child, so units run in the
  session's environment and end with it. Warden never holds a project's processes.
- **It needs Warden** (owner, 2026-11-28). With none to be found it says so and exits; if Warden is lost
  during a run (its pipe breaks) it ends its processes and exits. A Warden that is only silent is waited
  out for up to 5 minutes, with the running units left to run (owner, 2026-11-29). The one exception is
  the standalone switch, set on purpose.

A project keeps what only it knows: which units exist, what each needs, and what the results mean. It gives
up the executing.

## 2a. What it is made of

The owner (2026-11-28, reversing the Node.js module of earlier the same day): "How about we write it in
Python, and make Drover a Python package instead?"

- **Drover is a Python package**, standard library only, in this repository's `python/` folder. What
  exists of it: `drover.jobfile` (reads and checks a job file), `drover.drive` (drives one process over
  the pipe and checks every line) and the checker `python -m drover check | try`, and `drover.run`, the runner
  without Warden (`python -m drover run`), which decides the starts itself within a width. The part that
  speaks to Warden is not written.
- **The process side is a small module per language**: `drover.process` for Python (`python/`) and
  `drover.mjs` for Node.js (`node/`). A test program calls `serve` under a flag such as `--drover`.
- **vitest takes part only as a process under Drover** (owner, 2026-11-28). A `vitest` started by hand is
  not counted.
- **The Windows calls come through `ctypes`.** Drover must put each process in a job object, start a
  process suspended and hand it to Warden, and start a process on a named desktop. Draft 4 listed three
  ways for Node.js to get these; Python needs none of them. ide-project's runner already makes the same calls
  this way. This is the designer's reading and is not yet tried in Drover.
- **Every project needs a Python to run its tests**, the Node.js ones included. Several are on this
  machine (3.13, 3.14, free-threaded 3.14t); which one Drover runs under, and how it is installed so that
  every session finds it, is not decided.
- **It runs inside WSL as the same code** (section 7).

Warden's language is a separate question and stays undecided.

## 3. What Drover does, in every project

| Concern | Behaviour |
|---|---|
| Starting | Nothing starts without Warden's `go`: not a unit, and not a process either, since loading a process is work too. A unit's lanes, named resources and desktop come with that word and go back when it is done |
| Order | Ready units with no recorded or expected time are offered first, in the order listed; then by the longest chain behind them, by Warden's history (design-server 4.6) |
| Copies | Drover starts more copies of a process when its remaining units are worth a copy's start-up, up to the number the job file allows (section 5.4) |
| Size | Small cases are grouped so that a unit runs for at least two clock ticks (section 5.5) |
| Limits | A CPU-time limit and a wall-time limit, kept apart, per unit and for the job as a whole (section 5.6) |
| Containment | Each process's tree is to be in a job object that ends with the process and with Drover (not built: today's runner ends its processes when a run ends). Services are started outside it and handed to Warden (design-server 5a) |
| Measurement | Wall and CPU time per unit, the same way everywhere, with no help from the process: Drover reads the process's CPU time when it releases a unit and when the unit is reported done. The job object on Windows, `/proc` inside WSL. A process that runs several units at once reports each unit's CPU time itself |
| Temporary directory | Each process, and each unit that wants one, gets a private directory that Warden brokers and removes (design-server 5b; owner: "no temp dir will outlive its job"). Before a failed unit's directory goes, Drover moves the artefacts the job file names to the log folder |
| Desktops | A process that asks for a private desktop is started on one that Warden created (design-server 5b), and finds its name in `DROVER_DESKTOP` |
| Verdict | What the process reports for the unit. For a plain command, the exit code. A program that needs more speaks Droverish and judges itself; `judge` and `cases` are reserved names with no meaning yet |
| Repeats and retries | A unit runs once unless it says otherwise. `runs: 3` runs it three times whatever happens, for hunting flakes; a retry runs it again only after a failure. Mixed results are reported as `flaky`, to Warden too |
| Accounting | Every test case that ran is reported to Warden (design-server section 6; section 6.6 here) |
| Priority | Processes start at below-normal priority (owner, 2026-11-28) unless marked timing-sensitive |
| Warden is not there, or is lost | Design-server 8.1: at the start, say so, wait the set time, exit with the code for "no Warden". During a run, if the pipe breaks, end the processes and exit with that code; if Warden is only silent, start nothing, let running units run, and end the job after 5 minutes of silence |
| No Warden on purpose | The standalone switch: Drover decides the starts itself at a stated width |
| The session that started it | Drover ends its processes and its lease when its parent process is gone |

## 3a. What the console shows

The readers are mostly sessions, which pay for every line and whose commands have a time limit, and the
owner, who has the window for progress.

**By default** (owner, 2026-11-27: "Verbose console output is good for debugging but shouldn't be the
default"):
- **within the first second**, one line: the job, where the logs go, and the expected duration under
  present conditions. A session can then choose to run it in the background before its own time limit
  decides for it;
- each failure as it happens: the unit's name, its result, the last lines of its log, and the log's path;
- a line when the run starts or stops waiting, naming what it waits for and who holds it;
- a status line at most once every 30 seconds, and only if something changed;
- a summary: counts, the failed and flaky units by name, units not run and why, wall and CPU time, and what
  the exit code means.

A run of 300 passing units that takes two minutes prints about six lines.

**Options:** `--verbose` (a line per unit as it is offered, started and done, with what it waited for);
`--unit-output` (the processes' own output, each line prefixed with its unit's name); either for one unit by
name; `--report <cmd>` (hand each event to the project's own reporter and print what it prints, for a
project whose process reads the console, as ide-project's lifecycle tool does).

**Always:** the log files, in a folder the job file may choose, and one result record for the run in a fixed
format. A failed run never has to be repeated verbosely to see what failed.

## 4. The job file

**Specified in [../spec/job-file.md](../spec/job-file.md).** This section only says what it is.

The owner (2026-11-28): "Suppose we let Drover run processes for us. So, a test just tells Drover: here are
the processes to start for my job, run them, and coordinate."

- **A job file is short, static JSON**: a header and a list of processes.
- **A process is plain or speaks Droverish.** A plain process is any command: one unit, judged by its exit
  code. One that speaks Droverish lists its units and runs the ones Drover names (section 5).
- **Unit names are scoped to a namespace**, by default the process's own (owner, 2026-11-28). Processes
  share units only when the job file puts them in one namespace. A unit's full name is
  `namespace/name`.
- **Placeholders** `{root}`, `{jobdir}` and `{param}` are expanded in `run`, `cwd` and `env`.
- **WSL** is named once, in the header's `wsl`; a process says `"host": "wsl"`.
- **Order** is `after`: a unit that must have passed, or merely ended, or `"all"`.
- **Resources** are declared with a count and a scope: the job, the project or the machine (owner,
  2026-11-28: "Allow machine scope"). They are held for a unit, a process or the job.
- **A ninja build** is a plain process marked `"tool": "ninja"` (section 6.4).
- **`list` and `each` are gone** (owner, 2026-11-28). Draft 4 had Drover adapt a program with its own
  `--list` and `--only`; the paper trial showed that would not work, and such a program gets a flag
  instead.
- **Before anything starts, Drover checks the whole file.** `python -m drover check` does only this, and
  exists.
- **Selection is Drover's**, so it is the same in every project: `--only`, `--exclude`, `--list`,
  `--repeat N`, `--rerun`.

## 4a. A job file in place of a chained command

The docs repo and wsl-project have a rule (parent `WIP.md:435-441`, owner, 2026-11-23): "A batch of work
runs from a committed, tested script, never an ad-hoc chain." The owner on what it was for, and what
becomes of it (2026-11-28): "The `wsl-project`'s rule was very specifically to prevent wasting time when
Claude submits a long command line of chained processes. A typo in the middle of the line can destroy the
previous work's results, for example. So that rule gets changed to: if you need to run things one after
another, just write a jobfile, not play with fancy command line pipe chains." And: "there was one such
chained command that had to be executed several times, each one proceeding further along until some
scripting bug reared its ugly head. This wasted hours in the end."

So a job file is the answer to "run these one after another", for a session as much as for a project, and
Drover has to earn that:

- **The whole file is checked before anything starts** (section 4).
- **A failure does not throw away what came before.** Every unit's result, log and artefacts are on disk
  the moment it is done, whatever happens later in the run.
- **A failed run can be taken up where it stopped**: `drover --rerun` runs only the units that failed or
  were not run last time, and the units they depend on if their results are gone. It is asked for, never
  assumed: Drover cannot know by itself that nothing changed in between, so it says which earlier results
  it is relying on and from when.
- **A job file needs no ceremony for a one-off.** A session that wants three commands in a row writes three
  plain processes with `after`, in a file under its scratch folder, and runs it.

The rule's text lives in the docs repo's `WIP.md`; changing it there is that project's to do.

## 5. The process interface

The owner (2026-11-28): "When a process starts, it puts its list of units on stdout. Drover can start
additional copies of the process as needed. When Drover wants a process to release a unit, it writes the
unit's (unique within a job) name on the process's stdin. The process replies on stdout when the unit is
done. The processes that Drover starts for a given job may have overlapping unit lists. That doesn't bother
Drover - it assigns units as it sees fit, and every unit is meant to run a fixed number of times, by default
one, but for 'flakes' it may be more than one."

### 5.1 In brief

**Specified in [../spec/droverish.md](../spec/droverish.md)**, where the interface is named Droverish.

- Lines with the prefix `@drover ` and a JSON object, on the process's standard output and input. Every
  other line is ordinary output.
- The process prints `units` and then `listed`. Drover sends `run` for a unit; the process answers `done`
  with its result, and with its test cases if it has any. Drover closes standard input when it has
  nothing more, and the process exits.
- A unit says about itself only what differs from the defaults: runs, limits, lanes, resources, what it
  follows, whether it is timing-sensitive.
- **An existing program gets a flag** (owner, 2026-11-28): "I would make the existing wsl-project process
  accept a flag that makes it speak Drover's language via the pipe. [...] it still can be used exactly as
  it is today by not providing that flag."

### 5.2 Several units at once

The owner (2026-11-29), on ide-project: "I don't want for ide-project to just take a few lanes available on start and
keep using them. It needs to fully participate in the dynamic allocation of compute." And, of the two
shapes offered: "Yes, one process."

- A process may say it has **slots**: a ceiling on the units it can run at once. Drover still names a unit
  only on Warden's `go`, so the number running in the process follows the lanes on offer, from none up to
  the ceiling. An idle process uses no lane.
- **Output** from such a process is sent in the unit's `done` line, or as tagged `log` lines while it runs
  (owner, 2026-11-29: both are in the spec; the `done` line is implemented first).
- **CPU time** per unit is reported by the process, since Drover cannot tell the units of one process
  apart.
- **A unit that reaches a limit costs the process**, and with it every unit then running. Those are run
  again on a fresh copy and are not counted as failed. The owner (2026-11-29): "Units are meant to be
  fairly small [...] Losing so little work is no big deal I think."
- Copies (section 5.4) are the other way to run a process's units side by side. Slots cost a thread per
  step up; a copy costs a start-up.

### 5.3 A last unit, and progress

- **Work after a process's other units is a unit** listed with `"after": "all"` (owner, 2026-11-29: "A last
  unit"). It runs whatever the others' results were, and Drover sends it their results in its `run` line,
  so that a copy started afresh still has them. There is no step after standard input closes.
- **A unit that cannot be made small says how far it is** with a `progress` line: work items done, out of
  a total (owner, 2026-11-29). It is advice for the person watching, never a result or a limit, and no
  excuse for long units.
- **If a process dies or is ended mid-unit**, that unit has failed (`error`, or a timeout), and Drover
  starts a fresh copy for the rest. A unit that takes its process down twice is failed, not tried again.
- **A copy that exits before `listed`** is an error for the process and the job.
- **A unit never runs twice at the same moment in one job**, whatever `runs` or a repeat asks for.

### 5.4 Copies

The docs repo's runners form sets of units that do not overlap, each with its own runner (it calls them
"lanes"; here a lane is a processor's worth of work, so this document says **set**). The owner
(2026-11-28): "If those units are heavy - say a second each or more, then it makes sense to start a few
identical lane runner just to be able to run a lane's different units in parallel. For very small units
[...] the whole lane is a unit in itself."

- **A process with heavy units** gets more copies as Warden allows, up to `copies`. Drover starts another
  only when the units still waiting for that process are worth a copy's start-up, which it has measured
  from the first copy.
- **A process with very small units** is one copy, and may list its whole set as one unit.
- **A copy lives as long as its work justifies its start-up** (owner, 2026-11-28). It may serve one unit and
  go, as a vitest fork does for one file, or stay for hundreds.
- A copy with nothing released to it sits idle and uses no lane.

### 5.5 How big a unit is

The owner (2026-11-28): "At the very least, a unit should not take less than say 1-2 Windows ticks. Anything
less would be IMHO counterproductive. It would require incessant switching of processes that run on a any
given core, since each tiny unit could live on a different process, and this would churn caches etc."

- **The floor is two Windows clock ticks** (about 31 ms). A process should list smaller cases together as
  one unit; our own test libraries (section 6.5) do the grouping from Warden's history.
- **The default target is higher**, a few hundred milliseconds, and is a setting.
- **The account does not change with the grouping**: every case is reported.
- **Staying put.** Drover gives a copy's next unit to that same copy when it can, so related work keeps its
  caches.
- Every unit over about 30 s is worth splitting, since nothing can be rebalanced while it runs.

### 5.6 Limits: CPU time and wall time

The owner (2026-11-28): "For timeouts, there should be cpu-time and wall-time ones, separate from each other
I think. And when a unit has 'all defaults' it runs once, and the timeouts etc. come from the job's total
resource limits."

Two limits, because they catch different failures:

| Limit | What it catches | How it behaves on a busy machine |
|---|---|---|
| CPU time | Work that runs away: a loop that does not end, a test doing far more than it should | Unaffected. A starved unit uses no CPU while it waits, so it cannot trip this |
| Wall time | A hang: a unit blocked on something that never comes, using no CPU at all | Stretches with load, so it must be generous |

This bears directly on what the inventory found: every project but page has wall-clock watchdogs of 10 to
30 s that a busy machine has tripped. With the two kept apart, the tight limit can be the CPU one, and the
wall limit can be loose enough to mean only "this is stuck".

**The job's limits.** The job file gives the job a total CPU time and a wall time.
- The job's CPU total covers everything its processes use, start-up and children included.
- The job's wall clock runs only while at least one of its units is running; time spent waiting for Warden
  is not counted, as for a unit.
- A job with no limits in its file gets Warden's defaults, which are settings.

**A unit's limits.** A unit that names none may use whatever the job has left of each. So one number per job
is enough to begin with, and a unit that needs a tighter bound says so.

**When a limit is reached.**
- A unit's own limit: its process is ended (after `on_timeout`), the unit's result is `error` with a message
  naming the limit, as the spec says, and the other units carry on, on a fresh copy if need be.
- The job's limit: every process is ended and the job fails, with the units that were running named in the
  summary. That naming is the diagnosis when a unit with default limits hung.

**A limit from history, for units that name none.** Relying on the job's totals alone, a unit that goes
wrong in the first minute is caught only when the job's limit runs out. So Warden's history sets a tighter
default without anyone writing numbers: a unit that has used many times its usual CPU time is ended, as
an `error` naming the CPU limit (owner, 2026-11-28: "It can be ended. A failed unit can always be forced to have longer
timeout if its nature has changed so much that it takes many times as long").
- The multiple is a setting, ten to begin with, with a floor of a few seconds so that a unit of
  milliseconds is not ended over noise, and it applies only once a unit has a few recorded runs.
- It is by CPU time only. A busy machine does not raise CPU time by anything near that much, so a starved
  unit is safe; a hang with no CPU use is still left to the wall limit.
- A limit a unit states for itself always wins. That is the way to tell Drover a unit's nature has changed.
- The summary says when a unit was ended on history's evidence, and what its usual time was.

**Where a CPU limit cannot be per unit:** a process running several units at once has one CPU clock for all
of them. There Drover enforces wall limits per unit and the CPU limit on the process as a whole; each
unit's CPU time is what the process reports. How a runaway unit among several is told apart is not
designed.

**A process's own time limit** (ide-project's 300 s, which takes minidumps first) is an ordinary `fail`. It
lists the unit's `wall` a little above its own so that its own acts first.

**Other totals worth recording, and perhaps limiting later:** the job's peak memory, which the job object
gives for nothing, and the size of its temporary directory when Warden removes it.

## 6. What projects write against

### 6.1 Processes, not embedded interpreters

The owner (2026-11-27) was open to "having the runner host python and expose a pythonic interface". With the
process interface that is what a project gets, by a simpler route: a Python or Node.js process that uses our
small library is a full participant, and Drover never loads an interpreter into itself. A crashing test
takes down one copy of one process; each project keeps its own interpreter (ide-project's free-threaded Python
3.14t, wsl-project's two Pythons, each Node.js project's modules).

### 6.2 Python

What exists is `drover.process.serve(units, run, slots=1)`: a program with its own table of tests calls
it under a flag, and it lists the units, runs each one Drover names and reports the result. A unit gets
its temporary directory, `case` to report test cases, `log`, `progress`, and the results of the units it
follows.

A way to write tests against the package (decorators for tests, set-up with a scope, named resources)
was sketched in draft 4 and is not written. No project needs it for the prototype. No pytest support: no
project in scope uses it (owner, 2026-11-27).

### 6.3 Node.js and vitest

- **The process side for Node.js** is `node/drover.mjs`: `serve`, as in Python, one unit at a time so far.
- **vitest stays vitest.** vitest-project's 349 test files and 11,336 assertions are written against its API, and
  the owner decided it stays (2026-11-28). vitest keeps executing its own files, because its workers depend
  on its main process to transform modules. Our plug-in makes vitest's main process speak the process
  interface:
  - it lists the test files as units;
  - each fork stops at a **gate** in `setupFiles` before running its file, and the plug-in tells Drover
    which files are at the gate (`ready`), since vitest hands files to forks in its own order;
  - when Drover releases a file, the plug-in lets that fork through;
  - a reporter gives each file's end and every test's result as its cases.
- **Widening while it runs.** vitest's own width, `maxWorkers`, is read once. The plug-in sets it to the
  budget, so vitest keeps that many forks alive and the gate decides how many are running a file. When more
  lanes come free, Warden says `go` for more files and parked forks start at once. The costs: parked forks
  hold memory; each fork's start-up happens before the gate and so is not held back, which is why
  design-server 4.2 has a vitest process offered as a tool with a width until the plug-in gates the
  creation of a fork; the grain is the file,
  so a long file cannot spread over lanes that come free unless it runs a pool of its own; and a file that
  is running stays where it is.
- **One way round only** (owner, 2026-11-28): Drover starts vitest as a process of a job. Draft 3 also had
  a person start `vitest` and the plug-in load Drover; that is dropped, and such a run is not counted.
- The gate needs a line in the project's vitest configuration, and isolation must stay on. Checked by
  reading vitest 4.1.7 and 5.0.0 and vitest-project's own gate; not yet run.
- vitest-project's present client asks its broker for a number of slots. It can be served that way, one unit per
  slot, or changed to ask per file. For page, whose whole suite is 1.5 s, vitest is a plain tool with a
  width of 2 to 4.

### 6.4 Everything else

- **A compiled test program, a batch file, a script** that does one thing: a plain process.
- **A test program with its own table of tests** (wsl-project's `petest.py` and `linuxtest.py`, ide-project's
  task table): a flag that makes it speak Droverish; without the flag it runs as before.
- **A ninja build** (owner, 2026-11-29: "Yes, in Drover"): a plain process marked `"tool": "ninja"`.
  Drover sets `NINJA_STATUS` so that ninja's status lines carry a marker and plain counts, and reads them
  as the unit's progress. Drover is also the build's jobserver: it owns a named semaphore, names it in
  `MAKEFLAGS`, and adds a token for each lane Warden grants the build (design-server 4.5). The command does
  not change, since both go through the environment, but it must not pass `-j`.
  - **Built and tried on a toy build on 2026-11-29**, in the runner without Warden
    ([ninja-toy.md](ninja-toy.md)): a fresh semaphore for each build, since a killed ninja does not
    return its tokens; a token ninja has not taken is taken back at once; one it holds comes back when
    an edge ends, to a thread that waits for it; the width changes only when an edge ends, both ways.
  - **A ninja that ignores the jobserver is ended** at its first status line (owner, 2026-11-29: "Yes,
    end it"). **The projects' ninja is 1.12.1** (Visual Studio 2022's), which does. Until ide-project and
    win32-project build with 1.13, their builds are plain processes with a `width` and no `tool`.
  - Not tried: a real build, and the token messages between Drover and Warden.

### 6.5 The two small test libraries, one architecture

The owner (2026-11-27): "Perhaps we want a minimal node.js *and* python runner, of a similar architecture."

Each is the process interface as a library, with a way to write tests. They share one architecture:

1. **Collecting is separate from running.** Loading a test module registers its tests and runs none; the
   list goes to Drover.
2. **A test declares what Drover must know, where it can be read without running it.**
3. **The library chooses the size of a unit** from Warden's history (section 5.5): one long test is a unit,
   many tiny tests of one module are listed together.
4. **Shared set-up is declared with its scope** (the test, the module, the process), built once per copy.
5. **One result record in both languages.**
6. **Nothing clever.** Plain assertions, no rewriting of source, no automatic mocking, no configuration
   file.

**For Node.js the library sits on the built-in runner** (`node --test`), at the grain of a file (owner,
2026-11-28: "let's stay on the built-in runner at file grain"). The docs repo already writes its tests
against it, so they run as they are.
- **A test file is a unit.** Drover starts `node --test` for one file as a process of its own; nothing has
  to wait at a gate, because Drover is the one starting it.
- **Each test in the file is a case**, taken from the runner's event stream by a reporter of ours.
- The built-in runner's own scheduling (`--test-concurrency`, `--test-shard`, its reruns) is left switched
  off; Drover does that work.
- What a test cannot say there (a named resource, a weight, a CPU limit) is said per file in the job file.
- A test API of our own, mirroring the Python one, is written only if a Node.js project comes to need units
  smaller than a file. None in scope does: vitest-project stays on vitest.

**vitest, by comparison,** is also taken at the grain of a file, but cannot be started one file at a time:
each start would bring up vitest's module transformer again, about a second or more for each of vitest-project's 349
files. So one vitest run serves all the files, and the gate inside it holds each file until Drover releases
it (section 6.3).

Where they would be used first: ide-project's `lifecycle_test.py` and its runner's own self-tests, wsl-project's
test scripts and win32-project's check suites in Python; the docs repo's `test.bat` steps and check scripts,
and page, in Node.js. Neither library is in the prototype, which needs only plain processes and
programs given the flag.

### 6.6 Where test cases come from

Warden keeps its account per test case (design-server section 6):

| What runs | How its cases are reported |
|---|---|
| A process that speaks the interface | In its `done` lines |
| vitest | Our plug-in's reporter |
| Node.js's built-in runner | Its event stream, through our layer |
| A program that prints a line per case (ide-project's C harness, wsl-project's `PASS name ... (s)`) | The program that starts it speaks Droverish and turns those lines into cases itself. `cases` and `judge` in the job file are reserved and not to be used (owner, 2026-11-29) |
| Anything else | One case, named after the unit, and marked as not broken down |

## 7. WSL

For a process with `host: wsl`, the Windows Drover starts one Linux Drover inside WSL per job, over a
`wsl.exe` channel it holds open, and passes it the processes to run. The process interface is the same on
both sides.

- **Containment cannot be left to the Linux Drover.** A Windows job object does not reach Linux
  processes. The Linux Drover starts every process in its own process group and ends them when its
  channel closes, but it is itself killed with that channel, before it can (F2, measured), and a
  process that has left its session outlives its `wsl.exe` (measured, 2026-11-29). Proposed and
  untried: a cgroup for each job, ended from Windows by a second `wsl.exe` call (design-server 8.2).
  Until that holds, Warden keeps the exclusive resources of a job that used WSL for a time after its
  Drover has gone. The lock file on a fixed path of earlier drafts is dropped: it had no owner.
- **Priority.** Windows processes run below normal; Linux ones would otherwise run at the virtual machine's
  normal priority and starve them. The Linux Drover starts them with `nice`. Whether that is enough needs
  one measurement.
- **Measurement.** CPU time from `/proc`, summed over the process group.
- **Secrets** come over the channel and are never logged. A process that must run under a Windows-side
  wrapper (wsl-project's licence hand-over) stays a Windows process that calls `wsl.exe` itself, and its
  Linux CPU time is then not measured.
- **One start of the virtual machine per job** (2.4 to 5.4 s when stopped), where wsl-project's batch pays
  for seven `wsl.exe` launches today.
- Untested: holding the channel open for the length of a batch (probed for 2 s only).

## 7a. Linux and other machines

The owner (2026-11-28): "The docs repo's CI runs on Linux, yes, but the build is via `tbdocs` which already
manages its own lanes. On linux it should assume Warden is not present and take all available logical CPUs
for its own use. Tests on CI run serially from a script, not using a runner, and that should stay. Book
rendering should also stay unchanged on Linux. On Windows, the tests should use Drover as a runner." And:
"As far as Drover is concerned, it wouldn't be used for CI, but would be used on WSL so that the Windows
'global' Warden instance can keep handle of logical CPUs used either by native processes or under a VM."

- **There is one Warden, on Windows, and it counts the whole machine**, the WSL virtual machine included.
- **Drover runs on Linux so that work inside WSL takes part.** It is not for continuous integration.
- **The docs repo on Linux is unchanged.** On Windows its tests run under Drover, and its build, which
  manages its own lanes, takes its width from Drover.

A Linux Drover reaches Warden in one of two ways:

1. **A job started on Windows with processes inside WSL**: section 7.
2. **A job started inside WSL**, from a Linux shell. A Linux process cannot connect to a Windows pipe here,
   so the Linux Drover starts a small Windows relay through interop and speaks to Warden through it
   (measured: about 100 ms to start, 130 µs per round trip; the whole chain is untested).

With no Warden to be found on a Linux machine that is not WSL, a Linux Drover runs standalone on all
logical processors. That case is a by-product, not a goal.

## 8. What stays with each project

- The job file, and the lists its processes print.
- The meaning of results beyond pass and fail. ide-project's single committed log keeps its exact format, because
  three of its tools parse it; its verdict rules, run rules and lifecycle reruns stay in ide-project.
- The hard splits. Drover makes small units cheap to run; it does not make a large unit small. wsl-project's
  `petest` (451 s) wipes and rebuilds its project folder on every start, and its oleaut check (268 s) is one
  process judged on a whole run's totals; both need work in that project.
- Watchdogs inside tests. A test that times its own waits by the wall clock will still be tripped by a busy
  machine; only the project can change that.

## 9. Moving the projects over

Each project's move is made from a session the owner starts in that project, which coordinates with the
session working here (owner, 2026-11-28). The order I would take them in:

| Project | Why this place | What changes |
|---|---|---|
| wsl-project | No `run.py` exists yet, and its batch is the long serial case | The batch as a job file of plain processes and programs given the flag, on both hosts ([jobfile-wsl-project.md](jobfile-wsl-project.md), the trial against draft 4) ([plan-wsl-project.md](plan-wsl-project.md), written for an earlier draft; its units and times stand); `afd` on only the units that need it |
| win32-project | Its runner already has the shape: chains of processes, longest first | Chains become processes with `after`; suite checks follow with "ended"; `sound` shared for muted runs; the build needs a `--jobs` option |
| docs repo | Several small executors; its "lanes" are sets in the sense of section 5.4 | Each set becomes a process with copies; IDE processes hold a desktop and a count of `ide`; the LLVM cache server becomes a service; the tools still fall back to tbbroker when run without Drover |
| ide-project | The largest runner and a formal process round it | A `--drover` flag on `tools/run-tests.py`: its task table as units, one process with slots, each task's captured output and CPU time in `done`, the pass record and the log as a last unit, no relaunch ([fit-ide-project-flag.md](fit-ide-project-flag.md)). [fit-ide-project-win32-project.md](fit-ide-project-win32-project.md) counted about 59 of its written requirements touched, against draft 1 |
| vitest-project | Already has a budget of its own | vitest with the plug-in; lockstep by corpus; `perf ab` as measured units |
| page | Tiny and in maintenance | vitest as a plain tool with a width |

**What the paper plan says about wsl-project's batch** (estimates from recorded unit times, not
measurements): about 10.5 to 11 minutes at 12 lanes against 58 today, and about 21.5 minutes at 4 lanes
(the earlier "18 to 22" counted the free unit, since dropped). The
longest chain is the two builds, then `petest` (451 s), then the two `linuxtest` runs. The owner's aim for
this first step is 20 minutes (2026-11-28), which the estimate meets at 12 lanes and just misses at 4. Getting under
the earlier "10 minutes would be long" needs `petest` split, which is a change in that project.

## 10. Risks

- **Everyone's tests depend on one program.** It needs tests of its own as strict as any project's, and it
  must be installed once, from outside the app, and found by name.
- **It can grow without end.** The line: Drover starts processes, releases units and measures; it does not
  know what a test is for. A project's own logic lives in its own processes, behind the flag; `on_timeout`
  and `--report` are the only hooks in Drover.
- **Two contracts, both versioned from the first day:** the job file, and the lines of the process
  interface.
- **A process that prints its list wrongly, or never answers,** looks like a hang. The limits of section
  5.6 are the backstop, and Drover names the silent process in its waiting line.
- **Two ways to run a project's tests.** The docs repo keeps its serial script for Linux continuous
  integration and gains a job file for Windows; they can drift apart.
- **A second system.** Dispatch by `go` per unit is unproven. The prototype should be the smallest Drover
  that can run wsl-project's batch, and should be thrown away.

## 11. Open points

For the owner to decide:

- **Which Python Drover runs under**, and how it is installed so that every session and project finds it.
- **Whether ide-project and win32-project move to ninja 1.13**: with 1.12.1 a build is a plain process with a
  width fixed at start (section 6.4).
- **Two platform facts to probe** (design-server 12b): whether Warden may end a process inside the app,
  and whether a directory with an open file below it can be renamed.
- **Warden's language**, and the format of its history store.
- **A tag for the spec.** The owner wants `spec/` tagged per version and taken by projects as a
  submodule. The scheme is chosen (owner, 2026-11-29: "Yes, spec-0.1"); no tag exists, and making one
  is the owner's word.

Not designed:

- How a runaway unit is told apart among several running in one process (section 5.6).
- What a timing-sensitive unit gets beyond a whole lane. ide-project wants one shard kept out of the busiest
  stretch of a run ([fit-ide-project-flag.md](fit-ide-project-flag.md)).
- What design-server section 12b lists.

Settled since draft 4: everything in section 14.

## 12. What the prototype should prove

A throwaway Warden, Lookout and Drover, with wsl-project's batch as the first job and a second job running
beside it:

- do two jobs share the budget as design-server 4.3 says, and how fast do they rebalance; how much does a
  `go` per unit cost on units of a few tens of milliseconds;
- does the batch come in under the owner's 20 minutes, how near the paper plan's 11 does it get, and what
  stands in the way;
- does CPU time read from the process at release and at `done` agree with what the tests' own logs say;
- when Warden is killed mid-run, do all jobs end their processes and exit with the right code, and does a
  fresh Warden start clean;
- does the WSL channel stay up for a whole batch, and do Linux processes die when Drover is killed;
- do Linux processes at `nice` leave Windows units' timing checks alone;
- does Drover die when the session's command is timed out, and what is left behind;
- can Warden take hold of a suspended process started inside the app, and does a service handed over this
  way outlive the session command that started it;
- does a CPU-time limit catch a runaway unit and leave a merely starved one alone;
- does a process with slots widen and narrow with the lanes on offer, and what does a unit ended at a
  limit cost the units beside it;
- does a real ninja build under a jobserver of Drover's widen and narrow as the toy did
  ([ninja-toy.md](ninja-toy.md)), and do `spare` and `yield` work across the pipe;
- does every lane Warden counts come back: after a `withdraw` that crosses a `go`, a copy that dies, a
  start that fails, a Drover that is killed;
- does a wide unit get its lanes, and how long do lanes stand idle while they are kept for it;
- can Drover, in Python through `ctypes`, do the three Windows things it needs: a job object round each
  process, a suspended start, a start on a named desktop.

Running wsl-project's batch needs the owner's word.

## 13. Names

The owner (2026-11-27): "Names: up to you. Go crazy, it's fine."

| Thing | Name | Why |
|---|---|---|
| The whole system | **Lanes** | It is what gets shared |
| The server | **Warden** | It keeps the lanes and the named resources, and enforces nothing by force |
| The shared runner | **Drover** | It drives a herd of units down whatever lanes it is given |
| The window | **Lookout** | It watches, and can call a halt |
| The process interface | **Droverish** | The owner's choice (2026-11-28) |
| The Python package and the Node.js module | `drover` | One name in both languages |
| Warden's pipe | `\\.\pipe\warden.<user>` | Fixed, per user |
| The prefix of a protocol line | `@drover ` | Everything else a process prints is its log |
| The standalone switch | `DROVER_STANDALONE=<width>` | Never look for Warden; run at this width |

## 14. What changed

**Draft 6** (2026-11-29, after the critical design review and the ninja trial):

| Change | Why |
|---|---|
| The runner without Warden exists (`python -m drover run`), ninja builds included | The owner's order of work; [ninja-toy.md](ninja-toy.md) |
| A ninja that ignores the jobserver is ended (6.4) | Owner, 2026-11-29 |
| The rules Drover follows towards Warden: void a `go` it cannot use, say `up` and `gone`, ping always, wait out a silent Warden, give tokens back when asked, never block on the way out | design-protocol section 5; the review's F1, F4, F5, A6 |
| A wait limit for a job (`limits.wait`), proposed for the spec | The review's A4 |
| `drover status` and `drover wait` | The review's S6 |
| After the second review and the simulator: Drover keeps a build's tokens to a `level` and offers them by the build's use; it says `stuck` and `unstuck`; its clocks leave out a gap; a unit waiting for a resource does not take its copy's room | [cdr6-review-2.md](cdr6-review-2.md), T3, T4, T8, T10; [dispatch-sim.md](dispatch-sim.md) |
| Revised after draft 6's own review: offers are numbered; never more units of a process on offer than its copies have room for; a start that has not listed within its limit is ended; Drover's sending never blocks; containment inside WSL is no longer the Linux Drover's job (7) | [cdr6-review.md](cdr6-review.md), R10, R7, R12, R15 |

**Draft 5** (owner's decisions of 2026-11-28 and 29, all in [owner-decisions.md](owner-decisions.md)):

| Change | Why |
|---|---|
| The job file and the process interface moved to `spec/`, which is the contract; sections 4 and 5 here are summaries | The owner wants the contract tagged per version and taken by projects as a submodule |
| Unit names are scoped to a namespace, by default the process's own | Owner, after the wsl-project trial |
| `list` and `each` are gone; an existing program gets a flag | Owner: "it still can be used exactly as it is today by not providing that flag" |
| Drover is a Python package; the Windows calls come through `ctypes`; vitest only as a process under Drover (2a, 6.3) | Owner: "make Drover a Python package instead" |
| Placeholders; the header's `wsl`; resource scopes of job, project and machine | Owner, settling the trial's findings |
| Several units at once in one process: slots, output in `done` or `log` lines, CPU time from the process (5.2) | Owner, for ide-project: "one process" |
| A last unit; a progress line; seven small points from the ide-project study (5.3) | Owner, 2026-11-29 |
| `judge` and `cases` are reserved names with no meaning | Owner: "not to be used now, possibly to be specified later" |
| A ninja build is Drover's own business: `NINJA_STATUS` and a jobserver (6.4) | Owner: "Yes, in Drover" |

**Draft 4** (owner's decisions of 2026-11-28):

| Change | Why |
|---|---|
| One interface: a job file lists processes; each process lists its units and runs the one it is told to (sections 4 and 5) | The owner's proposal. It replaces the plan script, the three kinds of unit and the separate worker protocol |
| Protocol lines carry a prefix; a list entry carries attributes; starting a process is gated; processes have an order; plain commands need not speak the protocol | What the proposal needed in order to work, agreed with the owner |
| CPU-time and wall-time limits, kept apart; a unit with no limits uses what the job has left (5.6) | Owner: "separate from each other"; "the timeouts etc. come from the job's total resource limits" |
| A process may hold resources from its start to its exit | Owner: "yes, that keeps it simple" |
| A job file replaces a chained command: the file is checked whole before anything starts, and a failed run can be taken up where it stopped (4a) | Owner, on the batch rule and the hours a buggy chained command cost |
| The Node.js test library sits on `node --test`, a file per unit (6.5) | Owner: "let's stay on the built-in runner at file grain" |
| `runs`, beside `retry` | Owner: "every unit is meant to run a fixed number of times, by default one" |
| The plan API in Python and Node.js is gone; the libraries are the process interface plus a way to write tests | It follows from the first line |

**Draft 3** (owner's decisions of 2026-11-28), still standing: Drover offers ready units and starts each on
Warden's `go`; Drover needs Warden; copies live as long as their work justifies; a floor on unit size;
Linux and WSL; desktops and temporary directories from Warden; the account per
test case.

**Draft 2** (the review and the paper trials), still standing: "passed" or "ended" in `after`, and
`after: all`; `on_timeout`; resources held by the whole job, and refusal; a least and most width
for tools; containment, a second guard and `nice` inside WSL; the first console line, `--report` and ending
with the parent; order by the longest chain.
