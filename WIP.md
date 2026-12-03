# Test resources: sharing one machine between test suites

## The problem

Several projects on this machine have test suites and builds, written in Python, Node.js and others.
Each behaves as if it had all the cores to itself. That is true only while it is the only one
running, and with four to six sessions working at once it rarely is. The machine has 8 cores and 16
logical processors and 63 GB of memory; WSL 2 (Ubuntu 24.04, 8 GB, no processor cap) runs on it too.

The owner's words (2026-11-27): "I am dealing with the same 'lotsa load from test suites' problem
on several projects. [...] One aspect of the problem is that each of those test suites acts like it
had all the cores for its disposal. That's of course only true if only one test suite happens to
run at given time. So, the next thing we will do is to carefully inventory several of the projects
I'm working on, and devise a common strategy." And: "my UX as a developer is really suffering from
runaway resource use, or - just as often - from long serial test suites."

This repository holds that work: the inventory, the strategy, and the reusable piece that comes out
of it, a machine-wide server that hands out processors and locks and shows every job's progress.

## The projects in scope

| Project | Notes |
|---|---|
| `<project>` | the docs site: `build.bat`, `check.bat`, `test.bat`, `examples.bat`, `package-tests.bat`, the add-in and IDE lanes; tools in Node.js |
| `<project>\.claude\wsl-project` | a separate repository: the PE loader for Linux (`linux/`), its batch checks (`linux/batch/`), tests in Python with ctypes, run on Windows and in WSL |
| `<project>` | a native Windows IDE and compiler in C: MSVC and ninja, tests under a Python runner |
| `<project>` | a misnomer: the project is about DSL; TypeScript and vitest; it holds the job-slots spec |
| `<project>` | a Win32 application in C: CMake, ninja and MSVC, tests in Python |
| `<project>` | a small vitest project in maintenance |

`O:` is a `subst` of `D:\OCP`. Several projects have worktrees and sibling checkouts, which were not
inventoried. Each project's own instructions (its `CLAUDE.md`, `WIP.md`, `RESUME.md`) bind any work
done in it, the rules for running its tests included. Read them before running anything there.

## What is known

The inventory of 2026-11-27 is in `topics/`; [topics/inventory-synthesis.md](topics/inventory-synthesis.md)
compares the projects and says which figures were checked. In short:

- **Width.** ide-project, both ninja builds, the docs build, page and wsl-project's `check-all.sh` take
  every processor by default. vitest-project and win32-project's tests take half, so two such runs fill the
  machine. Most of wsl-project's batch, vitest-project's lockstep `--fixpoint` and several docs lanes are
  serial for a long time.
- **Units.** Most runners already pull small units from a queue, with a width fixed at start. A
  handful of long units set each run's length.
- **Load breaks tests.** Every project but page records timeouts or timing checks failed on a busy
  machine.
- **Progress and history.** Nothing reports progress in a common, machine-readable form. Only
  ide-project measures CPU time per unit.
- **tbbroker** (sources in the docs repo's `scripts/broker/`, described in its `WIP.Broker.md`,
  built by the docs repo's `tbbuild.mjs`, which drives the twinBASIC IDE) hands out leases over a
  named pipe: a *slot*, the private desktop that goes with it, and a port if asked. A lease ends
  when its connection closes and every process it holds has ended. Slots count isolated runs, not
  cores, and it has no named locks. Clients: Node.js (`scripts/lib/tb-broker.mjs`), Python in
  wsl-project and in ide-project, and tblaunch. See [topics/tbbroker.md](topics/tbbroker.md).
- **A design for a serverless budget exists** (vitest-project `docs/job-slots-spec.md`, 2026-09-16) and no
  project implements it. vitest-project's own per-run broker is in daily use.
- **wsl-project's batch** (`linux/batch/all.sh`) takes about 58 min; `check-all.sh` is about 19 min
  of it. The owner: "For me, 10 minutes would be long." Its Afd lock is a file inside the checkout
  and is held far longer than the Afd units run.
- **Exclusive resources met so far:** the Afd device, private desktops, the LLVM cache server (its
  library is vendored at `scripts/lib/llvm-cache/` in the docs repo and `linux/vendor/llvm-cache/`
  in wsl-project), build trees, fixed folders in `%TEMP%` and in the trees, ports, registry keys,
  the sound device, the clipboard, and an idle machine for performance runs.
- **Traps.** Inside the Claude desktop app `%LOCALAPPDATA%` is redirected to a package folder, and a
  process started there may die with the app.

## The design in brief

Draft 6 of the design (2026-11-29) is in `topics/design-server.md`, `topics/design-runner.md` and
`topics/design-protocol.md`; what a project writes against is in `spec/`. **It is not approved.** A
critical design review found draft 5 not ready to approve (`topics/cdr-summary.md`); draft 6 answers
its findings on lanes and sharing, and the owner has not read it. It raises six questions, listed
under "Where things stand"; the lines below marked (Q) depend on them. Where
`spec/` and `topics/` differ, `spec/` is right. In one page:

- **Lanes** is the system. A lane is one logical processor's worth of work; the budget is 12 of 16.
- **Warden** is the server: one per user, on Windows, started at logon, reached over the named pipe
  `\\.\pipe\warden.<user>`. It decides when each unit may start, grants named resources with that
  decision, brokers desktops and temporary directories, keeps the account of every test case, and
  keeps history. It starts nothing but services (owner, 2026-12-02: "Yes, reverse it for services
  only"; until then it started nothing at all). Its budget covers WSL too.
- **Drover** is the shared runner: a Python package, one per job, started by the session. It keeps
  the job's queue, offers Warden the units that are ready, and starts each on Warden's `go`. By
  the design it needs Warden: with none it exits, and if Warden is lost (its pipe breaks) it ends its processes and
  exits. A Warden that is only silent is waited out for up to 5 minutes. What exists today is its standalone form, which decides the starts itself within a
  width.
- **A job file** lists processes. Each process lists its units on standard output and runs the one
  Drover names on its standard input, in lines prefixed `@drover `. This interface is named
  Droverish. A plain command is one unit; a program with its own table of tests gets a flag that
  makes it speak Droverish. A process may run several units at once (slots), each still started on Warden's `go`.
  A job file also replaces a chained command line.
- **Lookout** is the stay-on-top window: every job's progress, pause and resume, the budget, drain.
- **Routine runs use neither `--width` nor `--alone`** (owner, 2026-12-02): running without
  Warden is an exception. Under Warden `--width N` is a block of exactly N
  lanes for the whole job, counted by Warden, granted whole when N are free; while one waits no
  other job is given a lane (built 2026-12-02, `topics/warden-slice.md`).
- **A routine run that finds no Warden starts one** in the background and runs under it (owner,
  2026-12-02: "Option 2, with the settings file"); Warden's settings then come from a file that
  every start reads. Built 2026-12-02. The file is `%LOCALAPPDATA%\Lanes\warden.json` (budget, grace, temp), read
  at Warden's start and on `bin\warden.cmd --reload`; the log is `warden.log` beside it. A
  session can read both and cannot change them: what a process inside the app writes under
  `%LOCALAPPDATA%` is the app's own copy.
- **Sharing:** one order for every free lane (design-server 4.3): a place in a named
  resource that has come free goes to a unit that was held up for it; then small first, by an allowance of 30 lane-seconds, charged by expected time and
  good only up to an even share (owner, 2026-11-29: "Yes, tighten it"); then the fewest
  lanes in use. Shares and allowances are by job (owner, 2026-11-29: "Keep by job"). A lane is in use exactly
  while a grant of Warden's is open, and every grant ends by `done`, `void` or the job's end.
- **Wide units:** one starts when its lanes are free; lanes are kept for one waiting wide unit at a
  time on the whole machine, for 30 s at most. An overdraft of 2 lanes has two stated uses.
- **Limits:** CPU time and wall time, kept apart, per unit and per job; a unit with no limits uses
  what the job has left, and one that uses many times its usual CPU time is ended.
- **Units** are small but not tiny: at least two Windows clock ticks. The account is per test case
  whatever the grouping.
- **Resources** are held for a unit, a process or the job. Shared services (the LLVM cache server,
  tbbroker) are started by Warden at a job's request and kept until the last job using them is
  over, plus a hold-on period (owner, 2026-12-02; the design files still describe the earlier
  hand-over from Drover, which cannot work: a process never leaves the job it was created in).
- **vitest** stays, as a process under Drover only, behind a gate that holds each file until
  Drover releases it; vitest-project stays on it. Node.js tests otherwise sit on the built-in `node --test`,
  a file per unit. No pytest.
- **A ninja build** is a plain process marked `"tool": "ninja"`: Drover reads its progress and is
  its jobserver, so its width follows the lanes on offer, changing only when an edge ends. Its
  tokens are the one thing Warden asks back, by telling the build a level. This needs ninja 1.13; the projects build with
  1.12.1, and a ninja that ignores the jobserver is ended (owner, 2026-11-29).

The owner's decisions behind all of this, with the ones that were reversed, are in
[topics/owner-decisions.md](topics/owner-decisions.md). Read its first section before changing the
design.

## Where things stand (2026-12-01)

### What to do first

**The first slice of Warden is built, tried, committed and released as `spec-0.1.1`** (owner, 2026-11-30: "We can
then work on Warden here", "Yes, plan Warden", "Yes, Python"). `python -m warden` shares a budget of
lanes and named resources among every `python -m drover run` that finds it; `python -m drover
status` says what is going on. The account, with what is not in it and what was made without the
owner seeing it, is [topics/warden-slice.md](topics/warden-slice.md). **A second cut, a ninja build's tokens over the pipe, was built and tried on
2026-12-01 at the owner's word ("I agree. Proceed as suggested") and is in that file; it was released in `spec-0.1.2`. **A third cut the same day ends a Drover that hangs with its connection gone, after
a grace of 30 s** (owner: "Yes, build it"); **a fourth gives each job its temporary folder under a root that Warden owns and
empties** (owner: "Let's go for the next cut"). They are committed only if `git log` says so.** wsl-project's port began on 2026-12-01
against `spec-0.1.1`; the owner brings back what it finds. Its first finding, a WSL process's
temporary directory on the Windows side (C25 in `topics/cdr-summary.md`), is fixed in the
runner and released in `spec-0.1.2` (owner, 2026-12-01: "Yes, tag it"), with the three cuts
of that day; the proposed points of all of them stay proposed. **On 2026-12-02 the owner went through the proposed points: the small ones are
approved, and five larger ones were decided; four are built (a fault pinned on one job, a job
of fixed width, the settings file in `%LOCALAPPDATA%\Lanes`, a routine run that starts Warden)
and the fifth, services started by Warden, was designed with the owner and built on 2026-12-03
(`topics/services.md`; tried on a stand-in service only) (the last entries of
`topics/owner-decisions.md`, and the note at the top of `topics/warden-slice.md`). Ask the owner what comes
next.** What the session would take, in order: the owner's word on the proposed points there (the
job object's cost above all, and the three of the second cut); then the next cut: process starts as grants, or the list of who must be gone for a restarted
Warden (design-server 8.1). The owner has to start Warden from outside the app to use it: `bin\warden.cmd` in a terminal
of the owner's own, and `bin\drover.cmd status --watch` beside it (2026-12-01, after release
0.1.2; `python/README.md`, "Warden day to day"). wsl-project's job ran under Warden
through 2026-12-02: seventeen jobs, no crash, 602 to 697 s for a whole run (`topics/warden-slice.md`,
"The first real use"; owner: "Warden worked just fine it looks like"). **Since 2026-12-02 a Warden runs in the
background on the default pipe. Its budget was 2 from that evening to 2026-12-03, while wsl-project ran
a reproducer on a fixed 10 processors outside Warden, and is 12 again (owner: "And the budget is
back to 12"), set in the settings file from outside the app and taken with `bin\warden.cmd --reload`** (owner: "let's start Warden in the background,
without a monitor, so that it stays up for other session's use"), started with `bin\warden.cmd
--background`; it is not started again at logon, so check with `bin\drover.cmd status`. While it
is up, every `python -m drover run` on the machine goes under it and `--width` is unused. Its log,
with the traceback of any crash (look for `CRASHED` and `FAULT`), is `%LOCALAPPDATA%\Lanes\warden.log`
(until the evening of 2026-12-02, `%TEMP%\lanes\warden.<user>.log`);
`bin\warden.cmd --stop` ends it and every job under it. A Warden running old code must be
stopped and started to take a change in `python/warden/`. The account is in
`topics/warden-slice.md`, "The log, and a Warden in the background".

**On 2026-11-30** the owner approved the spec's wording (the ninja section provisionally), and the
spec was tagged `spec-0.1.0`, and with Warden's slice `spec-0.1.1`. The owner pushes; the session pushes nothing. Before the tag: a table of
what works at 0.1 in `spec/README.md`; two defects fixed (C23: a copy that exits with code 0 has
left by itself; C24: the header's `env` is filled in for each process's host); and `README.md` at
the root, the one point of entry for a session porting a project.

**The ports are the owner's.** The owner starts and runs the porting sessions, wsl-project first,
on the runner without Warden at a width the owner sets. This session coordinates none of it and
starts no session. Faults found there come back through the owner.

**Written after the owner's approval, and so proposed:** the C23 rule and its wording in
`spec/droverish.md` sections 4 and 5; the table "What works at 0.2"; the sentence on the header's
`env` in `spec/job-file.md`; the whole of the root `README.md`.

**Releases follow semantic versioning** (owner, 2026-11-30: "semantic versioning please"): tags
are `spec-major.minor.patch`; a job file and a process name `major.minor`; a fix that changes
nothing they rely on is a new patch. The rules are in `spec/README.md`, and their wording is the
session's.

What stood open at the end of 2026-11-29, still open, each needing the owner's word:

1. **The owner reads draft 6 for approval.** It is in `topics/design-server.md`,
   `topics/design-protocol.md` and `topics/design-runner.md`. The owner has read none of it. The
   shortest way in: design-server section 4 (dispatch), then the table of scenarios in
   [topics/dispatch-sim.md](topics/dispatch-sim.md), then design-server section 13, which maps
   every review finding to what was done. The prototype waits on this approval.
2. **The two platform facts were probed on 2026-12-01** (owner: "Yes, probe";
   `topics/environment-probes.md` section 7). A process outside the app may end one inside it,
   and what Drover's job object holds goes with it, so the owner's answer to Q3 stands on
   measured ground; the outsider was started through WMI, and a logon task itself was not tried.
   A directory with an open file below it, or a process's current directory, cannot be renamed.
   Still open here: nothing. What they unblock: ending a hung Drover after the grace, and
   temporary directories from Warden.
3. **The text written after the second review has had no review.** Eight of its fifteen fixes run
   in the simulator; seven are text only (design-server section 13 says which). The session's view:
   more review on paper pays less than widening the simulator, which has no processes, no failures
   and no messages that cross.
4. **The findings draft 6 does not answer fall to the prototype**, since the owner chose the full
   prototype: services (the hand-over as designed cannot work, measured; on 2026-12-02 the owner
   reversed "Warden starts nothing" for services only, so Warden starts them; their form in the
   job file and in the protocol is not designed), temporary directories, desktops, memory inside
   WSL, the history store.

### What this session did, in order

All on 2026-11-29, each step at the owner's word. The owner's words are in
`topics/owner-decisions.md`.

| Step | The owner's word | Where the account is |
|---|---|---|
| Ninja support in the runner, tried on a toy build | "The first task on the agenda after resumption is ninja support tested on a toy build" | [topics/ninja-toy.md](topics/ninja-toy.md) |
| A build that ignores the jobserver is ended | "Yes, end it" | the same |
| Draft 6 of the design | "Start draft 6" | `topics/design-*.md` |
| Its six questions, one at a time | the table below | design-server section 12a |
| One adversarial review of it | "Yes, review it" | `topics/cdr6-review.md`: 3 blockers, 7 major, 5 minor (R1 to R15) |
| A revision for every finding | "Yes, revise it" | design-server section 13 |
| A second review, by a fresh reviewer | "Yes, one more pass" | `topics/cdr6-review-2.md`: no blocker, 8 major, 7 minor (T1 to T15) |
| The fixes, and the dispatch rules as a simulator | "Fix, then simulate" | [topics/dispatch-sim.md](topics/dispatch-sim.md), `sim/` |

**The six questions.** Two answers went against the session's recommendation: Q1 and Q6.

| | Question | Answer |
|---|---|---|
| Q1 | Whom are lanes shared among? | "Keep by job". Draft 6 had proposed checkouts first |
| Q2 | The form of the allowance | "Yes, tighten it": charged by expected time at `go`; first service only up to an even share |
| Q3 | May Warden end a Drover whose connection is gone and that does not exit? | "Yes, after a grace" (30 s) |
| Q4 | Two job files declare one name with different counts | "Wait, smaller count". It reverses the refusal; `spec/job-file.md` section 6 is changed to match |
| Q5 | A silent Warden with the pipe whole | "Yes, wait it out": running units run on; the job ends after 5 minutes of silence, not 4 seconds |
| Q6 | The first version | "Full prototype". Not taken: lanes and named locks only, every project wrapped whole first |

### Ninja in the runner

- `python -m drover run` takes a plain process marked `"tool": "ninja"` (Windows only). The build
  is one unit holding one lane; the runner is its jobserver, with a fresh named semaphore for each
  build. Units come first: a free lane that no unit wants becomes a token, and tokens are taken
  back when units wait. A token ninja has not taken comes back at once; one it holds comes back
  when its edge ends, to a thread that waits for it.
- A build that runs two or more edges at once without having printed `ninja: Jobserver mode
  detected` is ended, with exit code 2. (Until 2026-12-03 it was ended at its first status line,
  which also ended a CMake build that first regenerates its manifest: C27, found by
  wsl-project's port, fixed after release 0.1.2 (released in `spec-0.2.0`).) Ninja 1.12.1, and 1.13.2 given `-j` by a wrapper, were both ended so.
- On the toy (45 sleeping edges under Visual Studio 18's ninja 1.13.2, beside 16 units, width 6):
  never more than six at once; the build went from five edges to two as the units came, and to six
  when they were done. Width changes only when an edge ends, both ways.
- Every job now writes `lanes.log` beside `result.json`.
- **A defect found on the way and fixed:** a plain process with `retry` that failed was never run
  again and the job was reported as passed, with exit code 0.

**Made without the owner seeing it, and approved provisionally with the ninja section on
2026-11-30:** removing `CMAKE_BUILD_PARALLEL_LEVEL` from a
build's environment; `MAKEFLAGS` set over whatever the job file's `env` says; the `build` entry in
`result.json`; `lanes.log` and its form; the status marker `@drover-ninja`; the new wording under
OPEN 8 in `spec/job-file.md`; "units first" with no limit in the runner without Warden, so that a
long queue of units keeps a build at one lane.

**The ninja to use** is Visual Studio 18's, version 1.13.2, at the path below. No ninja is on
`PATH`. The owner: "we should use the most recent version"; the minimum is 1.13.0.

```
C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe
```

**What it does not settle:** ide-project and win32-project build with Visual Studio 2022's ninja 1.12.1,
and win32-project's `tools/build.py` runs every step in a cached environment that drops what Drover
sets (`topics/cdr-fit-win32-project.md`, V1 and V2): those are changes in the projects, and until
they are made such a build is a plain process with a `width`. WSL has no ninja, and its make is
4.3, older than the 4.4 that ninja's Linux jobserver needs. No real build has been run under the
runner.

### Draft 6, its reviews, and the simulator

- **Draft 6 answers themes 1 and 2** of `topics/cdr-summary.md`: Warden's account of lanes, and the
  sharing rules. design-server sections 4, 5 ("Waiting") and 8 and the whole of design-protocol
  are rewritten; design-runner is patched.
- **Both reviews found their faults where two rules met**, and the second found faults in the fixes
  for the first. That is why the rules were then written as code.
- **The simulator** is three files in `sim/`, standard library only. `dispatch.py` is Warden's
  decisions and nothing else, written so that a prototype Warden could be built round it;
  `world.py` feeds it jobs made of numbers and a ninja that behaves as measured;
  `test_scenarios.py` runs 25 scenarios, twenty from the reviews and five of a job of fixed width. `cd sim`, then
  `python -m unittest test_scenarios`, about 4 s. All pass, and breaking each rule on purpose makes
  the matching scenario fail.
- **It showed three faults neither review had**, all in the token rules. Design-server 4.5 was
  rewritten for them: Warden tells a build one thing, a level and whether lanes are wanted, in one
  message (`level`), said when it changes; Drover's token offers follow the build's use.
- **Where the design text and the dispatch code differ, the code is what was tried.** The code
  is `python/warden/dispatch.py` since 2026-11-30; `sim/dispatch.py` imports it.
- **Not in the simulator:** process starts and what a process holds, `wanted`, the cycle check and
  `stuck`, the wait clock, a silent or restarted Warden, messages that cross, real times, a real
  ninja.
- **Every figure in design-server section 4 is the designer's guess** (its section 4.8), but for
  the budget and the allowance, which are the owner's.
- **A wide unit beside long units still does not start.** The design says so and a scenario
  asserts it; lanes are kept for it at most half the time, and its job ends on the wait limit.
  ide-project's suite cannot be wrapped whole: 15 threads, no width argument, a budget of 12.
- **Kept apart by the reviewers as touching the owner's decisions, and not acted on:** 5 minutes of
  silence is likely shorter than a debugging session (it is a setting); "Wait, smaller count" was
  extended by the designer to a job still waiting for its `welcome`.

### What exists

- **`README.md`** at the root: where a session porting a project starts.
- **The spec, version 0.2, release 0.2.0, tagged `spec-0.2.0` on 2026-12-03 (0.1.0, 0.1.1 and 0.1.2 before it). A tag `spec-0.1.3` of the same day held the same code under the text version 0.1; it was replaced (owner: "I obviously messed up, we need spec-0.2") and deleted here (owner: "Yes, delete it"). It could not be checked whether it had been pushed; if it was, deleting it on GitHub is the owner's. Version 0.2 adds `services`; this Drover speaks 0.1 and 0.2. It carries all that was built on 2026-12-02 and 2026-12-03: C26, C27, the log, the settings file, a run that starts Warden, a job of fixed width, a fault pinned on a job, services** (`spec/`): the job file and Droverish, and a table of
  what works with no Warden. Projects take the
  repository as a submodule at a tag; the owner sets that up. Open points: 8 (ninja: tried on Windows, approved provisionally) and 9 (`services` has
  no form; reserved and refused; the docs repo needs it, wsl-project does not). Neither blocks a
  first tag.
- **The `drover` package** (`python/`, standard library only; tested on Python 3.13, 3.14 and
  free-threaded 3.14t):
  - `python -m drover run JOBFILE --width N`: **the runner without Warden**. It runs a whole job
    file: plain and Droverish processes, copies, slots, namespaces, `after` at both levels, named
    resources, `retry`, wall limits, `--only` and `--exclude`, on Windows and inside WSL, and a
    ninja build on Windows. It is
    what wsl-project's port waits on. What it does not do is listed in `python/README.md`.
  - `python -m drover check JOBFILE` reports every mistake in a job file; `python -m drover try`
    drives one process and checks every line it prints.
  - `drover.process.serve(units, run, slots=1)` is what a test program's `--drover` flag calls.
- **`node/drover.mjs`**: the process side for Node.js, one unit at a time.
- **The `warden` package** (`python/warden/`): the first slice of the prototype; `python -m warden`.
- **The dispatch simulator** (`sim/`): 25 scenarios; above, and `topics/dispatch-sim.md`.
- **Tests:** `cd python`, then `python -m unittest discover tests` (100 tests, 52 of them Warden's; one starts WSL and
  runs only with `DROVER_TEST_WSL=1`, one needs a ninja of 1.13 or later); `cd node`, then `npm test` (4).
- **The design:** draft 6 in `topics/design-*.md`; the review of draft 5 in `topics/cdr-*.md` (start with
  `cdr-summary.md`) and the two of draft 6 in `topics/cdr6-review.md` and `cdr6-review-2.md`; two surveys (`prior-art.md` of mechanisms, `design-survey.md` of designs),
  the inventory in `topics/project-*.md`.

### What a next session should know

- **The owner approved the spec's wording on 2026-11-30** ("I approve all wording"), on the
  session's summary and not after a reading the owner reported. `topics/cdr-summary.md`, "What has
  been acted on", lists which finding each change answers.
- **Measured on 2026-11-29:** the runner's WSL path works (plain and Droverish processes, slots,
  per-unit temporary directories). A Linux process that left its session (`setsid`) survives the
  end of its `wsl.exe`, so containment inside WSL is still to do; the platform reviewer suggests a
  cgroup per job (P9), untried. Each WSL process gets its own `wsl.exe`. WSL's default user is
  root.
- **Built on 2026-11-30, as a first slice:** Warden (lanes and named resources), a part of the
  protocol, and a job object that ends a run's processes with Drover (`topics/warden-slice.md`).
- **Built on 2026-12-01, as a second cut:** a ninja build's tokens over the pipe (`level`, token
  offers), and units first inside one job.
- **Not built:** Lookout, the rest of the protocol (process starts, services, the silent
  Warden), CPU limits, desktops, ports, `--rerun`, the vitest plug-in, the `node --test` layer.
- **Reserved names, not to be used:** `judge` and `cases` in the job file (`services` has a
  form since 2026-12-03, after release 0.1.2 (released in `spec-0.2.0`)); `runs`,
  `fresh`, `group` and `measure` on a unit; the `ready` line. The checker refuses or ignores them.
- **Findings of the review that argue against a decision of the owner's** are listed apart in
  `cdr-summary.md`. None has been acted on, and none should be without the owner's word.
- **The projects, by the review:** wsl-project, win32-project's tests, the docs repo's gates and page
  fit the spec; ide-project fits as one process with slots (`topics/fit-ide-project-flag.md`). The docs
  repo's IDE lanes (D1, D2, D4), vitest-project's vitest gate (Z1 to Z3) and win32-project's build (V1) do
  not fit yet.
- **Agents this session:** two reviewers, both on the session's model, each read-only and writing
  one file. Both kept to their briefs. The briefs named the files, forbade every project, and did
  not say where the session thought the design weak.
- **A trap for the session itself:** a Python script passed to the shell in a here-document loses
  its backslashes. Scripts that edit files were written with the Write tool and then run.
- **Not chosen:** Warden's language and its history store; which Python Drover runs under and how
  it is installed so that every session finds it; which ninja each project builds with.
- **Out of date in their wording, good for their facts:** `topics/design-review.md` and the two
  `topics/fit-*.md` files other than `fit-ide-project-flag.md` (they argue against draft 1), and
  `topics/plan-wsl-project.md` (a plan of units, not a job file).
- **The phases:** the inventory is done (read-only; nothing was ever measured with suites running
  together). The design is at draft 6, reviewed twice and not approved. A throwaway prototype of
  Warden, Lookout and Drover follows the owner's approval, trying the whole design at once (owner,
  2026-11-29: "Full prototype"), with wsl-project's batch as its first job; the owner's aim for that
  batch is 20 minutes (about 58 today). Then adoption, project by project: the owner starts and runs each project's
  session and this session coordinates none of it (owner, 2026-11-30). wsl-project's port starts
  now, on the runner without Warden, ahead of the prototype.
  Nothing here starts a port.

**What was changed outside this repository, at the owner's word:** a note under the batch rule in
wsl-project's `CROSS-RESUME.md` (its commit `81586bbd`) and in the docs repo's `WIP.md` (its commit
`f74ca533`, branch `staging`). Neither is pushed. Nothing else in any project was touched.

**Left behind in `%TEMP%`:** the first probe agent's scripts and two stale socket files
(`%TEMP%\envprobe\` and an old session's scratchpad), `%TEMP%\drover\`, where the runner
keeps a job's folder while it runs and its logs when no other place is named, and
`%TEMP%\drover-ninja-toy\`, the toy build with its job files and logs, and the scripts this
session used to edit the design files. Harmless; remove at
will.

**Commits here** are made at the owner's word; the owner pushes; the tags are `spec-0.1.0`, `spec-0.1.1`, `spec-0.1.2`, and `spec-0.2.0`. Run `git log
--oneline -5` and `git status` first: this file may be a commit or two behind the code.

## How the owner wants this worked

- **Ask, do not assume.** The owner's cardinal rule: "do not assume, ask me instead, and always feel
  free to suggest better/different options as you see fit." Opinions, gripes and pushback are
  wanted.
- **Orchestrate.** The session's own model makes the decisions and inferences; reading and trial
  work goes to agents. "Always select an appropriate model for each agent's work": the inventories,
  probes and paper trials ran on Opus, the web survey on Sonnet, and only the adversarial review on
  the session's own model.
- **One question at a time** when several are open, each with its options, what weighs on it, and a
  recommendation.
- **Record decisions in the owner's words**, with the date, in `topics/owner-decisions.md`, and say
  so plainly when one reverses another.
- **Check an agent's claims before repeating them as fact**, and say which were checked. Five
  agents broke a rule on the way (markers written outside `%TEMP%`, WSL started when it was not
  yet allowed, a forbidden command in win32-project, and two read-only listings run through the
  shell in a project); briefs for agents should restate each project's own rules, and say that a
  project is read with the reading tools only.
- **Nothing is run in a project** without the owner's word, and nothing there is edited.
  **Running any project's suite needs the owner's word.**
- **WSL may be started** by work done here (owner, 2026-11-29).
- **Say what is yours.** When a wording or a choice was made without the owner seeing it, list it
  as such in the report, and treat it as proposed until the owner has read it.

## Rules for this repository

- Nothing outside this repository, `%TEMP%` and `%LOCALAPPDATA%\Lanes` is written by work done
  here; the projects above are only read, unless the owner says otherwise. The third was added
  on 2026-12-03 (owner: "You have my permission to access `%USERPROFILE%\AppData\Local\Lanes`
  as needed"). The Claude app is a Windows Store app, so a write there from a session lands in
  the app's own copy: start a process outside the app (through WMI, as `python -m warden
  --background` does) to write the real folder. Reading it from a session works.
- Details go in `topics/`, one subject per file; this file stays an introduction and an index.
- Favour concise one-line commit messages; commit at the owner's word.

## Topics

See [topics/README.md](topics/README.md) for the index. To resume, read in this order:
`topics/owner-decisions.md` (its first section lists what was reversed; its last entries are this
session's), `spec/README.md` and the two spec files, `python/README.md`, `topics/dispatch-sim.md`,
then the three design files (design-server sections 4, 5, 8, 12 and 13 first), the two reviews of
draft 6 if a rule's reason is wanted, `topics/cdr-summary.md` for draft 5's, and
`topics/inventory-synthesis.md` for the facts behind them.
