# Design: Drover, the shared runner

**Draft 4, 2026-11-28. Not approved.** Drover sits between the projects and Warden
([design-server.md](design-server.md)) and speaks [design-protocol.md](design-protocol.md) to it. Draft 4
rebuilds the project-facing side round one interface the owner proposed on 2026-11-28: everything Drover
runs is a process that lists its units and runs them on request. Section 14 says what changed.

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
- **Drover keeps the job's queue.** It offers Warden the units that are ready, longest chains first, and
  releases each one to a process when Warden says `go` (design-server section 4).
- **It is a child of the session that started it**, and every process is its child, so units run in the
  session's environment and end with it. Warden never holds a project's processes.
- **It needs Warden** (owner, 2026-11-28). With none to be found it says so and exits; if Warden is lost
  during a run it ends its processes and exits. The one exception is the standalone switch, set on purpose.

A project keeps what only it knows: which units exist, what each needs, and what the results mean. It gives
up the executing.

## 2a. What it is made of, for now

The owner (2026-11-28): "I imagine that Drover could be, for now, a node.js module with a simple process
'wrapper' that gets it going. This module could be used by the vitest plugin."

- **Drover is a Node.js module**; the `drover` command is a thin wrapper that starts Node.js with it.
- **The vitest plug-in loads the same module** inside vitest's main process (section 6.3). One
  implementation of the rules, used two ways.
- **It runs wherever Node.js does**, so the build for Linux and WSL (section 7a) is the same code.
- **vitest-project already has the core in TypeScript** (`src/testing/jobs/`): the nearest thing to a starting point,
  with the gaps the review listed.
- **ide-project, win32-project and wsl-project would come to need Node.js to run their tests**, where today they
  need only Python. It is on this machine already.

The one real cost: **Windows calls that Node.js does not have.** Drover must put each process in a job
object (to contain it, to end its whole tree, to read its CPU time), start a process suspended and hand it
to Warden, and start a process on a named desktop. Three ways to get them, to be chosen when the prototype
is built:

| Way | Cost |
|---|---|
| A small native helper that Drover starts each process through | One more process per start. ide-project's notes record that every process start on this machine leaks kernel memory in a display driver |
| A library that lets JavaScript call Windows functions directly | A third-party native dependency that must match the Node.js version |
| A small native add-on of our own | A C compiler in the build, and a binary to ship |

Warden's language is a separate question and stays undecided.

## 3. What Drover does, in every project

| Concern | Behaviour |
|---|---|
| Starting | Nothing starts without Warden's `go`: not a unit, and not a process either, since loading a process is work too. A unit's lanes, named resources and desktop come with that word and go back when it is done |
| Order | Ready units are offered in the order of the longest chain behind them, by Warden's history |
| Copies | Drover starts more copies of a process when its remaining units are worth a copy's start-up, up to the number the job file allows (section 5.4) |
| Size | Small cases are grouped so that a unit runs for at least two clock ticks (section 5.5) |
| Limits | A CPU-time limit and a wall-time limit, kept apart, per unit and for the job as a whole (section 5.6) |
| Containment | Each process's tree is in a job object that ends with the process and with Drover. Services are started outside it and handed to Warden (design-server 5a) |
| Measurement | Wall and CPU time per unit, the same way everywhere, with no help from the process: Drover reads the process's CPU time when it releases a unit and when the unit is reported done. The job object on Windows, `/proc` inside WSL |
| Temporary directory | Each process, and each unit that wants one, gets a private directory that Warden brokers and removes (design-server 5b; owner: "no temp dir will outlive its job"). Before a failed unit's directory goes, Drover moves the artefacts the job file names to the log folder |
| Desktops | A process that asks for a private desktop is started on one that Warden created (design-server 5b) |
| Verdict | What the process reports for the unit. For a plain command, the exit code, or a judge (section 4) |
| Repeats and retries | A unit runs once unless it says otherwise. `runs: 3` runs it three times whatever happens, for hunting flakes; a retry runs it again only after a failure. Mixed results are reported as `flaky`, to Warden too |
| Accounting | Every test case that ran is reported to Warden (design-server section 6; section 6.6 here) |
| Priority | Processes start at below-normal priority (owner, 2026-11-28) unless marked timing-sensitive |
| Warden is not there, or is lost | Design-server 8.1: at the start, say so, wait the set time, exit with the code for "no Warden". During a run, end the processes and exit with that code |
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

**Superseded in part (2026-11-28).** The job file and the process interface are now specified in
[../spec/job-file.md](../spec/job-file.md) and [../spec/droverish.md](../spec/droverish.md), which are right
where this section and section 5 differ: namespaces for unit names, no `list`/`each`, placeholders, the
header's `wsl`, and resource scopes. What follows is draft 4's text, kept for its reasoning.

The owner (2026-11-28): "Suppose we let Drover run processes for us. So, a test just tells Drover: here are
the processes to start for my job, run them, and coordinate."

A job file is short and static. A header, and a list of processes:

```json
{ "project": "wsl-project", "job": "batch", "version": 1,
  "limits": { "cpu": 6000, "wall": 1800 },
  "needs": [ { "tree": "." } ],
  "processes": [
    { "name": "gen",       "run": ["python", "gen.py"], "plain": true },
    { "name": "win-build", "run": ["cmd", "/c", "build.cmd"], "plain": true, "width": [2, 8],
      "after": ["gen"] },
    { "name": "petest",    "run": ["python", "petest.py", "--drover"], "after": ["win-build"], "copies": 4 },
    { "name": "k32-gcc",   "host": "wsl", "run": ["python3", "k32stest.py", "--drover", "--cc", "gcc"],
      "after": ["lin-build-gcc"], "copies": 3 } ] }
```

**The header:**

| Field | Meaning |
|---|---|
| `project`, `job`, `version` | Identity, and the job file format's version |
| `limits` | The job's total CPU time and wall time (section 5.6) |
| `params` | Named parameters a caller may set (`tier=slow`); part of the job's history key |
| `env` | Environment for every process |
| `needs` | Resources held by the whole job: its checkout tree, waiting or refusing |
| `resources` | Declarations of the job's own resources and their counts |
| `services` | Processes the job relies on that must not die with one of its own, such as the LLVM cache server: command, how to tell it is ready, how to ask it to stop. Drover starts each suspended and hands it to Warden (design-server 5a) |
| `logs` | Where logs and the result record go |

**Each process:**

| Field | Meaning |
|---|---|
| `name` | Names the process; for a plain one it is also the name of its single unit |
| `run`, `cwd`, `env`, `host` | The command, where, with what, and on `windows` or `wsl` |
| `after` | Units that must have ended before this process is started. Each entry says whether the unit must have **passed** (the default) or merely **ended**; `after: all` starts it last whatever happened (ide-project's temporary-folder check, wsl-project's leftover counts) |
| `copies` | The most copies Drover may run at once. Default 1 |
| `plain` | The process does not speak the protocol: it is one unit, judged by its exit code |
| `width` | For a plain tool that takes a width once: the least and the most, and the argument or variable that carries it (`-j{n}`) |
| `holds` | Resources the process holds from its start to its exit, such as a count of `ide` |
| `desktop`, `port` | The process runs on a private desktop of its own; it is given a free port |
| `defaults` | Attributes for the process's units, where they do not say otherwise |
| `judge`, `cases` | For a plain process: how to decide the result when the exit code is not enough, and how to read its test cases from its output (section 6.6) |
| `on_timeout` | A command to run before a timed-out process's tree is ended (ide-project writes minidumps there) |
| `sensitive` | Timing-sensitive: normal priority, and a whole lane however little CPU it uses |
| `secret_env`, `wrapper` | Environment values that are never logged; a command to run the process under |
| `artefacts`, `scratch` | Files to keep from a failed unit's temporary directory; other directories the process writes to, which go with the job |

Where the list of processes itself must be worked out (which test programs a build produced), the job file
may be the output of a command of the project's.

**Before anything starts, Drover checks the whole job file**: that it parses, that every command exists,
that every `after` names something real and there is no cycle, and that every resource is declared. A
mistake in the last process is reported in the first second, not after the first nine have run.
`drover --check` does only this.

**Selection is Drover's**, so it is the same in every project: `--only` and `--exclude` by unit name or
pattern; `--list`; `--repeat N`. A selected unit brings the units it follows. The result record says "k of n
selected".

**Three lifetimes.** A resource is held for a unit, for a process (`holds`, `desktop`: an IDE session that
serves several units keeps its desktop for as long as it lives), or for the job. The owner first set two,
the unit's and the job's, and added the process's on 2026-11-28: "yes, that keeps it simple".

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

### 5.1 The lines

Protocol lines are JSON with a fixed prefix, `@drover `. **Every other line a process or its children print
is ordinary output**: Drover takes it as the log of the unit then running. So a stray print cannot upset the
exchange, and a batch file can take part with `echo`.

From the process, on standard output:

```
@drover {"units":[{"name":"lasterror"},{"name":"afd_self","needs":["afd"],"sensitive":true,"wall":120}]}
@drover {"listed":true}
@drover {"done":"lasterror","result":"pass","cases":[{"name":"per thread","result":"pass","wall":0.02}]}
@drover {"done":"afd_self","result":"fail","msg":"poll took 3.2 s","at":"afdtest.py:812"}
```

To the process, on standard input:

```
@drover {"run":"lasterror","try":1,"temp":"C:/.../J-0042/u17"}
```

- `units` may come in several lines; `listed` ends the list.
- `done` carries the unit's result (`pass`, `fail`, `skip`, `error`), a message and place for a failure,
  and its test cases.
- Drover closes the process's standard input when it has nothing more for it; the process then exits. A
  process may also exit by itself after a `done`, and Drover starts another copy if units remain.

### 5.2 What a unit says about itself

Only the name is required. Everything else has a default:

| Attribute | Default | Meaning |
|---|---|---|
| `name` | | Unique within the job, stable from run to run |
| `runs` | 1 | How many times it is to run |
| `cpu`, `wall` | The job's (section 5.6) | Its CPU-time and wall-time limits, in seconds |
| `w` | 1 | Lanes it occupies |
| `needs` | none | Named resources, each exclusive or shared |
| `expect` | From history | Expected seconds, used until history exists |
| `after` | none | Units it must follow, as for a process |
| `retry` | none | When to run again after a failure, how often, whether alone |
| `sensitive` | no | Timing-sensitive |
| `fresh` | no | It needs a copy of the process to itself, started for it and closed after |
| `group` | none | Units of one group are kept on one copy where possible, for shared set-up |
| `measure` | no | A performance measurement (design-server 7a) |
| `skip` | no | A declared skip with its reason |

"All defaults" therefore means: runs once, one lane, no named resources, limited only by what the job has
left.

### 5.3 The rules

- **A process runs one unit at a time** unless its list says it has more places (`"slots": 10`: ide-project's
  self-tests run on ten threads of one process). A unit marked `exclusive` gets the process to itself.
- **Lists may overlap** between copies of a process, and between different processes that the job file
  puts in one namespace. Within a namespace a name means one unit, and Drover gives it to any process that
  listed it. By default each process has its own namespace (owner, 2026-11-28).
- **A process may say which of its units can run right now** (`{"ready":[...]}`), for a tool that hands out
  its own work in its own order (vitest, section 6.3). Without it, everything listed is ready.
- **Starting a process is gated like a unit.** Drover asks Warden before it starts a process or a further
  copy, so the work of loading is counted.
- **If a process dies or is ended mid-unit**, that unit has failed (`error`, or a timeout), and Drover
  starts a fresh copy for the rest. A unit that takes its process down twice is failed, not tried again.
- **A plain process** is one unit named after it.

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
- A unit's own limit: its process is ended (after `on_timeout`), the unit's result is `timeout-cpu` or
  `timeout-wall`, and the other units carry on, on a fresh copy if need be.
- The job's limit: every process is ended and the job fails, with the units that were running named in the
  summary. That naming is the diagnosis when a unit with default limits hung.

**A limit from history, for units that name none.** Relying on the job's totals alone, a unit that goes
wrong in the first minute is caught only when the job's limit runs out. So Warden's history sets a tighter
default without anyone writing numbers: a unit that has used many times its usual CPU time is ended, as
`timeout-cpu` (owner, 2026-11-28: "It can be ended. A failed unit can always be forced to have longer
timeout if its nature has changed so much that it takes many times as long").
- The multiple is a setting, ten to begin with, with a floor of a few seconds so that a unit of
  milliseconds is not ended over noise, and it applies only once a unit has a few recorded runs.
- It is by CPU time only. A busy machine does not raise CPU time by anything near that much, so a starved
  unit is safe; a hang with no CPU use is still left to the wall limit.
- A limit a unit states for itself always wins. That is the way to tell Drover a unit's nature has changed.
- The summary says when a unit was ended on history's evidence, and what its usual time was.

**Where a CPU limit cannot be per unit:** a process running several units at once has one CPU clock for all
of them. There the unit's CPU limit applies to the process over the unit's time, and the summary says so.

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

The `drover` package for Python is the protocol's other end, as a library:

```python
from drover.test import test, setup, needs, exclusive, main

@setup(scope="module")
def loader():
    with load_k32state() as lib:
        yield lib

@test
def lasterror_is_per_thread(loader):
    assert loader.get_last_error() == 0

@test(wall=120, sensitive=True)
@needs("afd")
def afd_poll_is_bounded(loader): ...

@test
@exclusive                  # patches process-wide state
def print_is_patched(): ...

if __name__ == "__main__":
    main()                  # lists the tests, then runs each one Drover releases
```

A program that already has its own table of tests needs less: it prints its list in the protocol's form and
runs the name it is given. No pytest support: no project in scope uses it (owner, 2026-11-27).

### 6.3 Node.js and vitest

- **The same library for Node.js** (section 6.5).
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
  hold memory; each fork's start-up happens before the gate and so is not held back; the grain is the file,
  so a long file cannot spread over lanes that come free unless it runs a pool of its own; and a file that
  is running stays where it is.
- **Two ways round.** Drover may start vitest as one process of a job, beside a build and other processes.
  Or a person starts `vitest` themselves (watch mode, an editor), and the plug-in loads the Drover module so
  that vitest's main process is the job (owner, 2026-11-28: "vitest would be just another runner besides
  Drover that can talk to Warden").
- The gate needs a line in the project's vitest configuration, and isolation must stay on. Checked by
  reading vitest 4.1.7 and 5.0.0 and vitest-project's own gate; not yet run.
- vitest-project's present client asks its broker for a number of slots. It can be served that way, one unit per
  slot, or changed to ask per file. For page, whose whole suite is 1.5 s, vitest is a plain tool with a
  width of 2 to 4.

### 6.4 Everything else

- **A compiled test program, a batch file, a script** that does one thing: a plain process.
- **A test program with its own table of tests** (wsl-project's `petest.py` and `linuxtest.py`, ide-project's
  task table): a flag that makes it speak the process interface; without the flag it runs as before
  (owner, 2026-11-28). Draft 4 said `list` and `each` in the job file would do this "with no change to the
  program"; the paper trial of the job file showed they would not, and they are dropped.
- **A build that takes its width once** (ninja 1.12.1): a plain process with a `width`.
- **ninja 1.13 and later**: Drover owns a jobserver semaphore for that one build and offers one unit per
  token.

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
| A plain program that prints a line per case (ide-project's C harness, wsl-project's `PASS name ... (s)`) | A pattern in the job file (`cases`), or the program's own TAP or JUnit output |
| A program judged by the project (`judge`) | The judge returns the cases with the verdict |
| Anything else | One case, named after the unit, and marked as not broken down |

## 7. WSL

For a process with `host: wsl`, the Windows Drover starts one Linux Drover inside WSL per job, over a
`wsl.exe` channel it holds open, and passes it the processes to run. The process interface is the same on
both sides.

- **Containment is the Linux Drover's job.** A Windows job object does not reach Linux processes. It starts
  every process in its own process group, with a signal on its own death, and ends all of them when its
  channel closes. Until this is shown to hold, a resource used inside WSL (`afd`) is also guarded by a lock
  file on a fixed path outside any checkout.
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
| ide-project | The largest runner and a formal process round it | See [fit-ide-project-win32-project.md](fit-ide-project-win32-project.md): about 59 of its written requirements are touched |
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
  know what a test is for. `judge`, `on_timeout` and `--report` are where a project's own logic plugs in.
- **Two contracts, both versioned from the first day:** the job file, and the lines of the process
  interface.
- **A process that prints its list wrongly, or never answers,** looks like a hang. The limits of section
  5.6 are the backstop, and Drover names the silent process in its waiting line.
- **Two ways to run a project's tests.** The docs repo keeps its serial script for Linux continuous
  integration and gains a job file for Windows; they can drift apart.
- **A second system.** Dispatch by `go` per unit is unproven. The prototype should be the smallest Drover
  that can run wsl-project's batch, and should be thrown away.

## 11. Open points for the owner

None.

Settled on 2026-11-28: the Node.js test library sits on the built-in `node --test`, at the grain of a file
(section 6.5). The rule on batches is restated by the owner as "write a job file" (section 4a). The aim for wsl-project's batch as a first step is 20 minutes ("Make it 20 minutes.
I really am not sure"); the paper plan's estimate is about 11 at 12 lanes and about 21.5 at 4, so the aim
holds on a quiet machine and is not shown to hold beside another job. A unit may be ended on history's evidence (section 5.6).

## 12. What the prototype should prove

A throwaway Warden, Lookout and Drover, with wsl-project's batch as the first job and a second job running
beside it:

- do two jobs share the budget as design-server 4.2 says, and how fast do they rebalance; how much does a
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
- does a CPU-time limit catch a runaway unit and leave a merely starved one alone.

Running wsl-project's batch needs the owner's word.

## 13. Names

The owner (2026-11-27): "Names: up to you. Go crazy, it's fine."

| Thing | Name | Why |
|---|---|---|
| The whole system | **Lanes** | It is what gets shared |
| The server | **Warden** | It keeps the lanes and the named resources, and enforces nothing by force |
| The shared runner | **Drover** | It drives a herd of units down whatever lanes it is given |
| The window | **Lookout** | It watches, and can call a halt |
| The Python and Node.js libraries | `drover` | One name in both languages |
| Warden's pipe | `\\.\pipe\warden.<user>` | Fixed, per user |
| The prefix of a protocol line | `@drover ` | Everything else a process prints is its log |
| The standalone switch | `DROVER_STANDALONE=<width>` | Never look for Warden; run at this width |

## 14. What changed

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
Drover as a Node.js module; Linux and WSL; desktops and temporary directories from Warden; the account per
test case.

**Draft 2** (the review and the paper trials), still standing: "passed" or "ended" in `after`, and
`after: all`; `judge` and `on_timeout`; resources held by the whole job, and refusal; a least and most width
for tools; containment, a second guard and `nice` inside WSL; the first console line, `--report` and ending
with the parent; order by the longest chain.
