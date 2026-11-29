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

Draft 5 of the design (2026-11-29) is in `topics/design-server.md`, `topics/design-runner.md` and
`topics/design-protocol.md`; what a project writes against is in `spec/`. **It is not approved**,
and a critical design review found it not ready to approve (`topics/cdr-summary.md`). Where
`spec/` and `topics/` differ, `spec/` is right. In one page:

- **Lanes** is the system. A lane is one logical processor's worth of work; the budget is 12 of 16.
- **Warden** is the server: one per user, on Windows, started at logon, reached over the named pipe
  `\\.\pipe\warden.<user>`. It decides when each unit may start, grants named resources with that
  decision, brokers desktops and temporary directories, keeps the account of every test case, and
  keeps history. It starts nothing. Its budget covers WSL too.
- **Drover** is the shared runner: a Python package, one per job, started by the session. It keeps
  the job's queue, offers Warden the units that are ready, and starts each on Warden's `go`. By
  the design it needs Warden: with none it exits, and if Warden is lost it ends its processes and
  exits. What exists today is its standalone form, which decides the starts itself within a
  width.
- **A job file** lists processes. Each process lists its units on standard output and runs the one
  Drover names on its standard input, in lines prefixed `@drover `. This interface is named
  Droverish. A plain command is one unit; a program with its own table of tests gets a flag that
  makes it speak Droverish. A process may run several units at once (slots), each still started on Warden's `go`.
  A job file also replaces a chained command line.
- **Lookout** is the stay-on-top window: every job's progress, pause and resume, the budget, drain.
- **Sharing:** every job is served first for its first 30 lane-seconds, then lanes go to the job
  with the fewest in use.
- **Limits:** CPU time and wall time, kept apart, per unit and per job; a unit with no limits uses
  what the job has left, and one that uses many times its usual CPU time is ended.
- **Units** are small but not tiny: at least two Windows clock ticks. The account is per test case
  whatever the grouping.
- **Resources** are held for a unit, a process or the job. Shared services (the LLVM cache server,
  tbbroker) are started suspended by Drover and kept by Warden until the last job using them is
  over, plus a hold-on period.
- **vitest** stays, as a process under Drover only, behind a gate that holds each file until
  Drover releases it; vitest-project stays on it. Node.js tests otherwise sit on the built-in `node --test`,
  a file per unit. No pytest.
- **A ninja build** is a plain process marked `"tool": "ninja"`: Drover reads its progress and is
  its jobserver, so its width follows the lanes on offer. This needs ninja 1.13; the projects build
  with 1.12.1.

The owner's decisions behind all of this, with the ones that were reversed, are in
[topics/owner-decisions.md](topics/owner-decisions.md). Read its first section before changing the
design.

## Where things stand (2026-11-29)

### Done on 2026-11-29: ninja support in the runner, tested on a toy build

The owner's word was "The first task on the agenda after resumption is ninja support tested on a
toy build." It is built and tried; [topics/ninja-toy.md](topics/ninja-toy.md) has the account, the
picture of lanes moving, and the list of what is not settled. **It is committed (`887ff7c`); the owner
has not read its account or the wording it proposes.** In short:

- `python -m drover run` takes a plain process marked `"tool": "ninja"` (Windows only). The build
  is one unit holding one lane; the runner is its jobserver, with a fresh named semaphore for each
  build. Units come first: a free lane that no unit wants becomes a token, and tokens are taken
  back when units wait. A token ninja has not taken comes back at once; one it holds comes back
  when its edge ends, to a thread that waits for it.
- A build that has not printed `ninja: Jobserver mode detected` by its first status line is
  ended, with exit code 2. Ninja 1.12.1, and 1.13.2 given `-j` by a wrapper, were both ended so.
- On the toy (45 sleeping edges under Visual Studio 18's ninja 1.13.2, beside 16 units, width 6):
  never more than six at once; the build went from five edges to two as the units came, and to six
  when they were done. Width changes only when an edge ends, both ways.
- Every job now writes `lanes.log` beside `result.json`.
- **A defect found on the way and fixed:** a plain process with `retry` that failed was never run
  again and the job was reported as passed, with exit code 0.

**Decided by the owner** (2026-11-29): a build that ignores the jobserver is ended ("Yes, end
it"), not counted at ninja's default width as the reviewer proposed.

**Made without the owner seeing it, and so proposed:** removing
`CMAKE_BUILD_PARALLEL_LEVEL` from a build's environment; `MAKEFLAGS` set over whatever the job
file's `env` says; the `build` entry in `result.json`; `lanes.log` and its form; the status
marker `@drover-ninja`; the new wording under OPEN 8 in `spec/job-file.md`; "units first" with no
limit, so that a long queue of units keeps a build at one lane.

**The ninja to use** is Visual Studio 18's, version 1.13.2, at the path below. No ninja is on
`PATH`. The owner: "we should use the most recent version"; the minimum is 1.13.0.

```
C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe
```

**What it does not settle:** ide-project and win32-project build with Visual Studio 2022's ninja 1.12.1,
and win32-project's `tools/build.py` runs every step in a cached environment that drops what Drover
sets (`topics/cdr-fit-win32-project.md`, V1 and V2): those are changes in the projects, and until
they are made such a build is a plain process with a `width`. WSL has no ninja, and its make is
4.3, older than the 4.4 that ninja's Linux jobserver needs, so the WSL half of open point 8 has
nothing to test. A long link holds its lane. No real build has been run under the runner.

### Next, in the order the owner set

"Yes, that order" (2026-11-29): the spec blockers that touch wsl-project and the confirmed defects
(done), the runner without Warden (done), ninja on a toy build (done), then **draft 6** of the full
design, which is not postponed. Draft 6 has to answer `topics/cdr-summary.md`, themes 1 and 2 first: Warden's count of
lanes does not close (an unused `go` has no answer; a process start's lane has no end), and the
sharing rules contradict where they meet (two rules for a wide unit; lanes and named resources
ordered by different rules; the 30 lane-second allowance has no cap). The toy trial adds a fact
for it: a token offered to a build is used only when an edge ends, and can be taken back unused.
Kept from the reviewer's
staging proposal, as the designer's intention and not yet a decision: Warden's first version does
lanes and named locks only, and every project is wrapped whole, with its width, before a second
project gets units.

### What exists

- **The spec, version 0.1, unreleased** (`spec/`): the job file and Droverish. Tags are to be named
  `spec-0.1`; none is made, and making one is the owner's word. Projects are to take the
  repository as a submodule at a tag. Open points: 8 (ninja: tried on Windows, its wording proposed) and 9 (`services` has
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
- **Tests:** `cd python`, then `python -m unittest discover tests` (42 tests; one starts WSL and
  runs only with `DROVER_TEST_WSL=1`, one needs a ninja of 1.13 or later); `cd node`, then `npm test` (4).
- **The design:** draft 5 in `topics/design-*.md`, the review in `topics/cdr-*.md` (start with
  `cdr-summary.md`), two surveys (`prior-art.md` of mechanisms, `design-survey.md` of designs),
  the inventory in `topics/project-*.md`.

### What a next session should know

- **The owner has not read the spec's wording from after the review**, nor the version rules in
  `spec/README.md`. The owner asked where to read them and was pointed at
  `git diff 28d4cef 3ecb178 -- spec/` and at the sections; `topics/cdr-summary.md`, "What has been
  acted on", lists which finding each change answers. Treat that wording as proposed.
- **Measured on 2026-11-29:** the runner's WSL path works (plain and Droverish processes, slots,
  per-unit temporary directories). A Linux process that left its session (`setsid`) survives the
  end of its `wsl.exe`, so containment inside WSL is still to do; the platform reviewer suggests a
  cgroup per job (P9), untried. Each WSL process gets its own `wsl.exe`. WSL's default user is
  root.
- **Not built:** Warden, Lookout, the protocol between Drover and Warden, job objects (processes
  are ended when a run ends, but not if Drover itself is killed), CPU limits, desktops, ports,
  `--rerun`, the vitest plug-in, the `node --test` layer.
- **Reserved names, not to be used:** `judge`, `cases` and `services` in the job file; `runs`,
  `fresh`, `group` and `measure` on a unit; the `ready` line. The checker refuses or ignores them.
- **Findings of the review that argue against a decision of the owner's** are listed apart in
  `cdr-summary.md`. None has been acted on, and none should be without the owner's word.
- **The projects, by the review:** wsl-project, win32-project's tests, the docs repo's gates and page
  fit the spec; ide-project fits as one process with slots (`topics/fit-ide-project-flag.md`). The docs
  repo's IDE lanes (D1, D2, D4), vitest-project's vitest gate (Z1 to Z3) and win32-project's build (V1) do
  not fit yet.
- **Not chosen:** Warden's language and its history store; which Python Drover runs under and how
  it is installed so that every session finds it; which ninja each project builds with.
- **Out of date in their wording, good for their facts:** `topics/design-review.md` and the two
  `topics/fit-*.md` files other than `fit-ide-project-flag.md` (they argue against draft 1), and
  `topics/plan-wsl-project.md` (a plan of units, not a job file).
- **The phases:** the inventory is done (read-only; nothing was ever measured with suites running
  together). The design is at draft 5. A throwaway prototype of Warden, Lookout and Drover was to
  follow the owner's approval, with wsl-project's batch as its first job; the owner's aim for that
  batch is 20 minutes (about 58 today). Then adoption, project by project: each project's move is
  made from a session the owner starts in that project, which coordinates with the session here.
  Nothing here starts a port.

**What was changed outside this repository, at the owner's word:** a note under the batch rule in
wsl-project's `CROSS-RESUME.md` (its commit `81586bbd`) and in the docs repo's `WIP.md` (its commit
`f74ca533`, branch `staging`). Neither is pushed. Nothing else in any project was touched.

**Left behind in `%TEMP%`:** the first probe agent's scripts and two stale socket files
(`%TEMP%\envprobe\` and an old session's scratchpad), `%TEMP%\drover\`, where the runner
keeps a job's folder while it runs and its logs when no other place is named, and
`%TEMP%\drover-ninja-toy\`, the toy build with its job files and logs. Harmless; remove at
will.

**Commits here** are made at the owner's word; nothing is pushed and no tag exists. Run `git log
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

- Nothing outside this repository and `%TEMP%` is written by work done here; the projects above are
  only read, unless the owner says otherwise.
- Details go in `topics/`, one subject per file; this file stays an introduction and an index.
- Favour concise one-line commit messages; commit at the owner's word.

## Topics

See [topics/README.md](topics/README.md) for the index. To resume, read in this order:
`topics/owner-decisions.md` (its first section lists what was reversed), `spec/README.md` and the
two spec files, `python/README.md`, `topics/cdr-summary.md`, then the three design files, and
`topics/inventory-synthesis.md` for the facts behind them.
