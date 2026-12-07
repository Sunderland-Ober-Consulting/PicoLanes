# Design: Drover, the shared runner

**Draft 7, 2026-12-04: draft 6 brought up to the code and to the owner's decisions since.
Approved by the owner on 2026-12-04 ("The draft is approved").** Drover sits between the projects and Warden
([design-server.md](design-server.md)) and speaks [design-protocol.md](design-protocol.md) to it. What a
project writes against is not described here: the job file and the process interface, Droverish,
are specified in [../spec/](../spec/README.md), now at version 0.4, and `spec/` is right wherever
this file differs. Section 14 says what changed.

**How to read this draft.** Draft 6 was written when the runner ran only by itself and no Warden
existed. Since then the runner has gone under Warden, wsl-project has been ported to it, and
the spec has had eleven releases. Draft 7 adds no design. Where a decision or the code went
another way, the text now says that and names what draft 6 had; and sections begin with a line
"As built", under which the text is the design. What the package does and does not do, in full,
is [../python/README.md](../python/README.md); what a project may rely on is the table "What
works" in [../spec/README.md](../spec/README.md).

| Section | As built |
|---|---|
| 2, 2a. What it is | Built: a Python package that runs a job file under Warden, starting one if need be, or alone |
| 3. What Drover does | Built: starting on `go`, copies, wall and CPU limits (CPU on Windows), containment, temporary directories, retries; since release 0.9.2 an `mspdbsrv` endpoint of the job's own (`mspdbsrv.md`). Not: order by history, grouping, desktops, the account to Warden, `runs` |
| 3a. The console | In part: a first line, failures, a summary, `--verbose`. Not: the expected duration, a status line, `--unit-output`, `--report` |
| 4, 4a. The job file | Built and specified, with `sets`, `services` and `DROVER_WIDTH` since draft 6. Not: `--list` on a run, `--repeat`, `--rerun` |
| 5. Droverish | Built and specified: slots, a last unit, progress, CPU time reported by a process with slots |
| 5.4, 5.5 Copies, unit size | Copies up to `copies`, with no reckoning of a start-up's worth. No grouping |
| 5.6 Limits | Wall limits; CPU limits on Windows. Not: Warden's defaults, the limit from history, `on_timeout` |
| 6.2, 6.3 Python, Node.js | `serve` in both; Node.js one unit at a time. Not: the vitest gate |
| 6.4 Ninja | Built, on Windows, alone and under Warden |
| 6.5, 6.6 Test libraries, cases | Not built. Cases come only from a process that speaks Droverish |
| 7, 7a. WSL, Linux | Built otherwise: a `wsl.exe` for each process, no Linux Drover, no relay |
| 9. The projects | wsl-project is ported. vitest-project runs its tests as one plain process |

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
python -m drover run JOBFILE [--set NAME] [--only PATTERN] [--exclude PATTERN] [--param NAME=VALUE]
```

(`bin\drover.cmd` is the same from this checkout. The other commands are `check`, `try` and
`status`.)

- **A job file lists processes to start** (section 4). Each process says which units it can run, and runs
  one when Drover tells it to (section 5). That is the whole interface between Drover and a project.
- **Drover keeps the job's queue.** It offers Warden the units that are ready, those with no recorded time first and then the longest chains, and
  releases each one to a process when Warden says `go` (design-server section 4). (Built: it
  offers them in the order the job file and the processes list them; there is no history to
  order by.)
- **It is a child of the session that started it**, and every process is its child, so units run in the
  session's environment and end with it. Warden never holds a project's processes; it starts and
  holds the services a job declares (owner, 2026-12-02).
- **It needs Warden** (owner, 2026-11-28). With none to be found it starts one in the background
  and runs under it (owner, 2026-12-02; draft 6 had it say so and exit); one that is stopping it
  waits out, and then starts the next (owner, 2026-12-04). If Warden is lost during a run (its
  pipe breaks) it ends its processes and exits with code 3. A Warden that is only silent is waited
  out for up to 5 minutes, with the running units left to run (owner, 2026-11-29; built
  2026-12-04).
- **Two exceptions, for special circumstances only** (owner, 2026-12-02): `--alone`, or the
  variable `DROVER_STANDALONE`, never looks for Warden and decides the starts itself within a
  width; `--width N` under Warden asks for a block of exactly N lanes for the whole job
  (design-server 4.3). No routine build or test uses either.

A project keeps what only it knows: which units exist, what each needs, and what the results mean. It gives
up the executing.

## 2a. What it is made of

The owner (2026-11-28, reversing the Node.js module of earlier the same day): "How about we write it in
Python, and make Drover a Python package instead?"

- **Drover is a Python package**, standard library only, in this repository's `python/` folder:
  `drover.jobfile` (reads and checks a job file), `drover.drive` (drives one process over
  the pipe and checks every line), the checker `python -m drover check | try`, `drover.run` (the
  runner, under Warden or alone), `drover.link` (its end of Warden's pipe, the start of a Warden,
  and the text of `status`), `drover.launch` (a command that is a batch file), `drover.cpu` (CPU
  time by job objects) and `drover.services` (services when it runs alone).
- **The process side is a small module per language**: `drover.process` for Python (`python/`) and
  `drover.mjs` for Node.js (`node/`). A test program calls `serve` under a flag such as `--drover`.
- **vitest takes part only as a process under Drover** (owner, 2026-11-28). A `vitest` started by hand is
  not counted.
- **The Windows calls come through `ctypes`.** Drover must put each process in a job object, start a
  process suspended and hand it to Warden, and start a process on a named desktop. Draft 4 listed three
  ways for Node.js to get these; Python needs none of them. ide-project's runner already makes the same calls
  this way. Built: Drover puts itself in a job object that ends every process in it when Drover
  ends, and starts each copy suspended in a job object of its own, so that its CPU time is
  counted from its first instant. Dropped: the hand-over to Warden (design-server 5a). Not
  built: a start on a named desktop.
- **Every project needs a Python to run its tests**, the Node.js ones included. Several are on this
  machine (3.13, 3.14, free-threaded 3.14t), and Drover is tested on all three and needs 3.8 or
  later. How it is installed so that every session finds it is not decided; today a project
  takes this repository as a submodule at a tag.
- **Inside WSL** only the process side runs (`drover.process`, in a program given the flag);
  there is no Drover there (section 7).

Warden's language is a separate question and stays undecided.

## 3. What Drover does, in every project

| Concern | Behaviour | As built |
|---|---|---|
| Starting | Nothing starts without Warden's `go`: not a unit, and not a process either, since loading a process is work too. A unit's lanes, named resources and desktop come with that word and go back when it is done | Units, plain processes and a build's tokens start on `go`. A copy of a process starts unasked. No desktops |
| Order | Ready units with no recorded or expected time are offered first, in the order listed; then by the longest chain behind them, by Warden's history (design-server 4.6) | The order listed. No history |
| Copies | Drover starts more copies of a process when its remaining units are worth a copy's start-up, up to the number the job file allows (section 5.4) | Another copy whenever none has room, up to `copies`. Since release 0.9.1, under Warden, a copy's free places are counted once for the units that need a resource Warden grants and once for the others, so that up to twice a copy's room is on offer and a unit that waits for a resource keeps no place from the units behind it (`cdr-summary.md`, "Found by a port"); this departs from R10 of the review of draft 6, "never more units of a process on offer than its copies have room for" |
| Size | Small cases are grouped so that a unit runs for at least two clock ticks (section 5.5) | Not built. `try` notes a unit shorter than that |
| Limits | A CPU-time limit and a wall-time limit, kept apart, per unit and for the job as a whole (section 5.6) | Wall limits; CPU limits on Windows since release 0.4.0 |
| Containment | Each process's tree is in a job object that ends with Drover | Built since release 0.1.1: Drover puts itself in one. Inside WSL it reaches only the `wsl.exe`: a Linux process that left its session survives |
| Services | Started by Warden at the job's request and shared among jobs (design-server 5a; owner, 2026-12-02). With `--alone`, by Drover inside its own job object | Built; tried on a stand-in and on the LLVM cache server. Since release 0.10.2 the first shared service, tbbroker, is defined in `services/` (`shared-services.md`). Since release 0.10.1 a run replaces an idle older Warden (`which-warden.md`). Since release 0.10.0 a process names the services its units use (`uses`) |
| Measurement | Wall and CPU time per unit, the same way everywhere, with no help from the process: Drover reads the process's CPU time when it releases a unit and when the unit is reported done. The job object on Windows, `/proc` inside WSL. A process that runs several units at once reports each unit's CPU time itself | Built on Windows. Nothing is measured inside WSL (owner, 2026-12-04: Windows only, for now) |
| Temporary directory | Each process, and each unit that wants one, gets a private directory that Warden brokers and removes (design-server 5b; owner: "no temp dir will outlive its job"). Before a failed unit's directory goes, Drover moves the artefacts the job file names to the log folder | The job's folder is under Warden's root and Warden removes it; Drover makes and removes each unit's and copy's directory below it. Inside WSL the directory is on the Linux side. Artefacts are not moved |
| Desktops | A process that asks for a private desktop is started on one that Warden created (design-server 5b), and finds its name in `DROVER_DESKTOP` | Not built |
| Verdict | What the process reports for the unit. For a plain command, the exit code. A program that needs more speaks Droverish and judges itself; `judge` and `cases` are reserved names with no meaning yet | Built |
| Repeats and retries | A unit runs once unless it says otherwise. A retry runs it again only after a failure; a pass after a retry is marked flaky in the record. `runs`, to run a unit several times whatever happens, is a reserved name | `retry` is built. `runs` and `--repeat` are not |
| Accounting | Every test case that ran is reported to Warden (design-server section 6; section 6.6 here) | To the run's `result.json` only |
| Priority | Processes start at below-normal priority (owner, 2026-11-28) unless marked timing-sensitive | Built for a process. A `sensitive` unit gets no priority; under Warden it only keeps the overdraft from being lent |
| Warden is not there, or is lost | Design-server 8.1: at the start, start one. During a run, if the pipe breaks, end the processes and exit with code 3; if Warden is only silent, start nothing, let running units run, and end the job after 5 minutes of silence | Built |
| No Warden on purpose | `--alone`: Drover decides the starts itself, at the width of `--width`, else three quarters of the logical processors | Built |
| The session that started it | Drover ends its processes and its lease when its parent process is gone | Not built: Drover does not watch its parent. Its processes end with it |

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

**As built:** the first line names the job, says whether Warden was found or at what width the
run goes alone, and where the logs are; it gives no expected duration. A failure prints the
unit, its result and time, its message and the last lines of its output. What the job waits for
before it begins is printed; what a unit waits for is not, and there is no status line. The
summary has the counts, the flaky units, the units not run and why, and the verdict; CPU time is
in `result.json`. Of the options below only `--verbose` exists, as a line for each unit done
and each retry; `--logs DIR` names the log folder. `lanes.log` records every start and end.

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
- **Placeholders** `{root}`, `{jobdir}`, a parameter by its name, and `{n}` for a width are
  expanded in `run`, `cwd` and `env`, of a process and of a service.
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
  `--repeat N`, `--rerun`. (Built: `--only` and `--exclude`; a process left out by `--exclude`
  counts as passed for those that follow it. `--list` is on `try` only.)

Added to the spec since draft 6, each at the owner's word:

- **`sets`** (text version 0.3): a job file names its own subsets, run with `--set NAME`, so
  that "the fast tests" is in the file and not in a command line.
- **`DROVER_WIDTH`** (0.3): every plain process but a ninja build finds the width it was granted
  in this variable, 1 if it declared none.
- **`services`** (0.2): long-lived processes that Warden starts and shares among jobs
  (design-server 5a).
- **A command that is a batch file** (`npx`, `npm`) is started through `cmd.exe` (release
  0.3.4); the checker refuses what cannot be quoted there.
- **A ninja build** needs ninja 1.13 or later and is for Windows; the checker refuses `-j` in
  its command and a `width` beside `tool`.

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
  the moment it is done, whatever happens later in the run. (Built for the logs. `result.json` is
  written at the run's end, and artefacts are not kept.)
- **A failed run can be taken up where it stopped**: `drover --rerun` runs only the units that failed or
  were not run last time, and the units they depend on if their results are gone. It is asked for, never
  assumed: Drover cannot know by itself that nothing changed in between, so it says which earlier results
  it is relying on and from when. (Not built.)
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
- A unit says about itself only what differs from the defaults: limits, lanes (`w`), resources,
  what it follows, an expected time, retries, whether it is timing-sensitive. `runs` is reserved.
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
  apart. Since text version 0.4 it reports it while the unit runs too, as `cpu` in a `progress`
  line, and Drover holds the unit's CPU limit against that. `drover.process` sends it once a
  second, and counts a unit's children when they are started with `unit.popen` or, with
  `serve(..., children=True)`, through `subprocess` (release 0.4.1; Windows only).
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
- **If a process dies or is ended mid-unit**, that unit has failed (`error`; there is no result
  of its own for a timeout), and Drover starts a fresh copy for the rest. Among several units
  that were running, one that takes its process down twice is failed, not tried again.
- **A copy that exits before `listed`**, or has not listed within 120 s, is an error for the
  process and the job.
- **A unit never runs twice at the same moment in one job**, whatever `runs` or a repeat asks for.

### 5.4 Copies

The docs repo's runners form sets of units that do not overlap, each with its own runner (it calls them
"lanes"; here a lane is a processor's worth of work, so this document says **set**). The owner
(2026-11-28): "If those units are heavy - say a second each or more, then it makes sense to start a few
identical lane runner just to be able to run a lane's different units in parallel. For very small units
[...] the whole lane is a unit in itself."

- **A process with heavy units** gets more copies as Warden allows, up to `copies`. Drover starts another
  only when the units still waiting for that process are worth a copy's start-up, which it has measured
  from the first copy. (Built without the reckoning, and without Warden's leave: another copy
  starts whenever a unit is ready and no copy has room.)
- **A process with very small units** is one copy, and may list its whole set as one unit.
- **A copy lives as long as its work justifies its start-up** (owner, 2026-11-28). It may serve one unit and
  go, as a vitest fork does for one file, or stay for hundreds.
- A copy with nothing released to it sits idle and uses no lane.

### 5.5 How big a unit is

The owner (2026-11-28): "At the very least, a unit should not take less than say 1-2 Windows ticks. Anything
less would be IMHO counterproductive. It would require incessant switching of processes that run on a any
given core, since each tiny unit could live on a different process, and this would churn caches etc."

- **As built:** none of this section. Nothing groups, there is no target, and a unit goes to
  the copy with the fewest running.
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

**As built:** wall limits, of a unit and of the job; and since release 0.4.0 CPU time measured
for each process's tree and CPU limits enforced, of a unit and of the job, on Windows only
(owner, 2026-12-04). A unit that ends having used more than its CPU limit is `error`, as one
ended at it is. Not built: CPU time inside WSL, which is left out of the job's total, as are
services; Warden's defaults for a job that names no limits; the limit from history; `on_timeout`
(accepted with a warning); peak memory and the size of the temporary directory.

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

**A process running several units at once** has one CPU clock for all of them. Draft 6 put the
CPU limit on the process as a whole and left open how a runaway unit among several is told
apart. Settled in text version 0.4: the process reports each unit's CPU time while it runs, and
Drover holds each unit's limit against what is reported. A process that does not report (one
that says a version before 0.4) has no CPU limit on its units, and Drover warns of it.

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

What exists is `drover.process.serve(units, run, slots=1, children=False)`: a program with its
own table of tests calls it under a flag, and it lists the units, runs each one Drover names and
reports the result. A unit gets its temporary directory, `case` to report test cases, `log`,
`progress`, the results of the units it follows, which try this is, its CPU time so far, and
`popen` to start a child whose CPU time is the unit's.

A way to write tests against the package (decorators for tests, set-up with a scope, named resources)
was sketched in draft 4 and is not written. No project needs it for the prototype. No pytest support: no
project in scope uses it (owner, 2026-11-27).

### 6.3 Node.js and vitest

- **The process side for Node.js** is `node/drover.mjs`: `serve`, as in Python, one unit at a time so far;
  it speaks text version 0.3 and reports no CPU time.
- **As built, of what follows:** nothing. The plug-in and its gate are not written, and the
  `ready` line is a reserved name. vitest-project runs its tests today as one plain process, `vitest`,
  with a width (1121 s on 6 lanes, by its account), and has planned its port. A plain process's
  width is fixed for its run unless its job file says `follows`: **since release 0.9.0 (2026-12-04),
  version 0.9,** such a process is told its width in `width` lines and says
  what it holds in `held` lines (`run.py`, `Follower`; spec/job-file.md section 6c;
  `following-width.md`), and `node/drover.mjs` has `follow()` for it. It is not the gate.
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
  - **Built and tried on a toy build on 2026-11-29**, in the runner alone
    ([ninja-toy.md](ninja-toy.md)): a fresh semaphore for each build, since a killed ninja does not
    return its tokens; a token ninja has not taken is taken back at once; one it holds comes back when
    an edge ends, to a thread that waits for it; the width changes only when an edge ends, both ways.
  - **Under Warden since release 0.1.2**: the tokens are Warden's grants, kept to a `level`
    (design-server 4.5), tried across the pipe with ninja 1.13.2. Drover also takes
    `CMAKE_BUILD_PARALLEL_LEVEL` out of the build's environment. Windows only: inside WSL there
    is no jobserver (Ubuntu's ninja is 1.11.1), and one there is an option for the future.
  - **A ninja that ignores the jobserver is ended** (owner, 2026-11-29: "Yes, end it"): when a
    status line shows two or more edges running before ninja has printed `ninja: Jobserver mode
    detected`, with exit code 2. One edge at a time is let through (C27; draft 6 ended it at its
    first status line). **The ninja to use is Visual Studio 18's, 1.13.2**; wsl-project builds
    with it. ide-project and win32-project build with Visual Studio 2022's 1.12.1, which ignores the
    jobserver: until they move, their builds are plain processes with a `width` and no `tool`.

### 6.5 The two small test libraries, one architecture

The owner (2026-11-27): "Perhaps we want a minimal node.js *and* python runner, of a similar architecture."

**As built:** neither library, and no layer over `node --test`. No project has needed one.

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

Warden keeps its account per test case (design-server section 6). **As built:** only the first
row. Cases reach the run's `result.json` and not Warden, and a unit that reports none has none.

| What runs | How its cases are reported |
|---|---|
| A process that speaks the interface | In its `done` lines |
| vitest | Our plug-in's reporter |
| Node.js's built-in runner | Its event stream, through our layer |
| A program that prints a line per case (ide-project's C harness, wsl-project's `PASS name ... (s)`) | The program that starts it speaks Droverish and turns those lines into cases itself. `cases` and `judge` in the job file are reserved and not to be used (owner, 2026-11-29) |
| Anything else | One case, named after the unit, and marked as not broken down |

## 7. WSL

**As built, otherwise.** There is no Linux Drover. The Windows Drover starts each copy of a
process that has `"host": "wsl"` through a `wsl.exe` of its own and speaks Droverish to it
through that; wsl-project's job runs so every day.

- The process's environment goes in on the command line. `{n}` and `DROVER_WIDTH` reach it.
- Its temporary directory is on the Linux side, under `/tmp/drover`, with `TMPDIR`, `TEMP` and
  `TMP` set (C25, release 0.1.2); each unit's is made and removed by one more `wsl.exe`.
- Containment is the Windows job object, which ends the `wsl.exe` and with it the process's
  session; a process that left its session survives.
- Not built: `nice`, CPU time, secrets (`secret_env` is accepted and not acted on), a service
  for a WSL process, the cgroup, and any keeping of a WSL job's resources after its Drover has
  gone.

The design, as draft 6 had it:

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

**As built:** the first way, without a Linux Drover (section 7). The relay is not built: off
Windows Drover does not look for Warden, so a job started inside WSL, or on Linux, runs alone,
at three quarters of the logical processors unless `--width` says otherwise. A tool that manages
its own width, as the docs build does, takes it from `DROVER_WIDTH`.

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

Each project's move is made from a session the owner starts in that project. Draft 6 had that
session coordinate with the one working here; the owner took that back on 2026-11-30 ("I will
deal with porting sessions myself"): the session here answers the projects' sessions and tells
them of releases, and starts and coordinates none.

**Where they are (2026-12-04).** wsl-project is ported: its batch is one job file of 38 units,
with real ninja builds, run under Warden daily since 2026-12-02, twelve whole runs in 602 to
697 s each (from Warden's log) against about 58 minutes before and the owner's aim of 20. Its
port found C25, C26 and C27 and asked for the short temporary root, `DROVER_WIDTH` and `sets`.
vitest-project runs its tests as one plain process and has planned its port in phases. The others have
not begun. The paper plan below was nearly right for wsl-project: it said 10.5 to 11 minutes.

The order I would take them in, as draft 6 had it:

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

- **How Drover is installed** so that every session and project finds it. Today a project takes
  this repository as a submodule at a tag.
- **Whether ide-project and win32-project move to ninja 1.13**: with 1.12.1 a build is a plain process with a
  width fixed at start (section 6.4).
- **Warden's final language** (the prototype is Python; owner, 2026-11-30), and the format of
  its history store.
- **A width that follows the lanes during a run, for a process that is not ninja** (section
  6.3). Raised by the session on 2026-12-03; decided and built on 2026-12-04: release 0.9.0,
  version 0.9 (`following-width.md`).
- **The owner's rule for short units**, as relayed by the vitest-project session: units of a few seconds
  may run at unlimited width, each released by Warden; longer units need a limited width. Not
  yet settled here.

Settled since draft 6: the two platform facts were probed on 2026-12-01 (design-server 12b);
the spec is tagged, `spec-0.1.0` to `spec-0.4.1`, each at the owner's word; a runaway unit
among several in one process is told apart by the CPU time the process reports (section 5.6).

Not designed:

- What a timing-sensitive unit gets beyond a whole lane. ide-project wants one shard kept out of the busiest
  stretch of a run ([fit-ide-project-flag.md](fit-ide-project-flag.md)). Today `sensitive` gives no
  priority and quiets nothing; under Warden it only keeps the overdraft from being lent.
- What design-server sections 12b and 12c list.

Settled since draft 4: everything in section 14.

## 12. What the prototype should prove

**What it has shown (2026-12-04).** The prototype was built in cuts
([warden-slice.md](warden-slice.md)) and has not been thrown away: it is the routine way to run.
Of the questions below:

- **Answered, by tests or by use:** two jobs share the budget and rebalance within a unit's
  length; the batch comes in at 10 to 12 minutes; a killed Warden ends every job with code 3; a
  killed Drover's lanes and resources come back, and so do those of a `go` that crossed a
  `withdraw`, a copy that died and a start that failed; a process with slots widens and narrows,
  and a unit ended at a limit costs its neighbours one more run; a ninja build widens and narrows
  under Warden, by `level`; a wide unit gets its lanes (in the simulator and in tests, not on a
  real job); a CPU limit ends a runaway unit; the job object and the suspended start work
  through `ctypes`.
- **Moot:** the WSL channel (there is none); a service handed over (Warden starts it).
- **Not answered:** what a `go` per unit costs on units of tens of milliseconds; whether CPU
  time agrees with the tests' own logs; `nice` inside WSL; whether Drover dies with a timed-out
  session command; how long lanes stand idle while kept; a start on a named desktop.

The questions, as draft 6 had them. A throwaway Warden, Lookout and Drover, with wsl-project's
batch as the first job and a second job running beside it:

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
| The window | **Lookout** | It watches, and can call a halt. Not built |
| The process interface | **Droverish** | The owner's choice (2026-11-28) |
| The Python package and the Node.js module | `drover` | One name in both languages |
| Warden's pipe | `\\.\pipe\warden.<user>` | Per user; `WARDEN_PIPE` names another, for tests and trials |
| The prefix of a protocol line | `@drover ` | Everything else a process prints is its log |
| The standalone switch | `--alone`, or `DROVER_STANDALONE` | Never look for Warden. The variable, set to anything, means the same; set to a number it is also the width. As spelled, approved 2026-12-04 |
| A fixed width | `--width N` | Alone: the width. Under Warden: a block of exactly N lanes |
| A plain process's width | `DROVER_WIDTH` | Set for every plain process but a ninja build |
| Where Warden keeps things | `%LOCALAPPDATA%\Lanes` | Settings, log, services' output; later the history |
| The scripts | `bin\drover.cmd`, `bin\warden.cmd` | Drover and Warden from this checkout |

## 14. What changed

**Draft 7** (2026-12-04): the text brought up to the code and to the owner's decisions of
2026-11-30 to 2026-12-04. No new design.

| Change | Why |
|---|---|
| A run that finds no Warden starts one; `--alone` and `--width N` are exceptions (2, 3, 13) | Owner, 2026-12-02 and 2026-12-04 |
| Services are Warden's to start (2, 3) | Owner, 2026-12-02 |
| "As built" beside each concern and at the head of sections; the console as it is (3, 3a) | The comparison with the code |
| `sets`, `DROVER_WIDTH`, `services`, a batch-file command (4) | Text versions 0.2 and 0.3, release 0.3.4 |
| CPU limits on Windows; a process with slots reports its units' CPU time, which settles the runaway unit (5.2, 5.6) | Text version 0.4, releases 0.4.0 and 0.4.1 |
| A ninja build under Warden; ended at two edges, not at its first line (6.4) | Release 0.1.2; C27 |
| WSL as built: a `wsl.exe` for each process, no Linux Drover, no relay (7, 7a) | The comparison with the code |
| The porting sessions are the owner's; where the projects are (9) | Owner, 2026-11-30 |
| What the prototype has shown (12); what is settled and what is newly open (11) | [warden-slice.md](warden-slice.md) |

Of draft 6's own rows below, these were never built: `up` and `gone`, the ping and the silent
Warden, `limits.wait`, `drover wait`, `stuck` and `unstuck`, clocks that leave out a gap, and a
sending that never blocks.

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
