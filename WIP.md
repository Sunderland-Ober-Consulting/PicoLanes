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
`topics/design-protocol.md`; what a project writes against is in `spec/`. **It is not approved.**
In one page:

- **Lanes** is the system. A lane is one logical processor's worth of work; the budget is 12 of 16.
- **Warden** is the server: one per user, on Windows, started at logon, reached over the named pipe
  `\\.\pipe\warden.<user>`. It decides when each unit may start, grants named resources with that
  decision, brokers desktops and temporary directories, keeps the account of every test case, and
  keeps history. It starts nothing. Its budget covers WSL too.
- **Drover** is the shared runner: a Python package, one per job, started by the session. It keeps the job's queue, offers Warden the units that are ready, and
  starts each on Warden's `go`. It needs Warden: with none it exits, and if Warden is lost it ends
  its processes and exits.
- **A job file** lists processes. Each process lists its units on standard output and runs the one
  Drover names on its standard input, in lines prefixed `@drover `. This interface is named Droverish. A plain
  command is one unit; a program with its own table of tests gets a flag that makes it speak
  Droverish. A process may run several units at once (slots), each still started on Warden's `go`.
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

## Where things stand (2026-11-28)

1. **Phase 1, the inventory: done.** Read-only, from code and the projects' own logs. Nothing was
   measured with suites running together.
2. **Phase 2, the design: draft 5 (2026-11-29), waiting for the owner's approval.** The three
   design files were brought into line with `spec/` and the decisions on 2026-11-29; their open
   points are in design-runner section 11 and design-server section 12. The bullets below are the
   history of how it got there. What a next session should know:
   - The drafts changed shape five times in three days. The three design files agree with each
     other and with `spec/`. The files that tested earlier drafts do not: `topics/design-review.md` and the two
     `topics/fit-*.md` files argue against draft 1, and `topics/plan-wsl-project.md` is written
     for a plan of units, not a job file. Their findings and the wsl-project unit list and times
     still stand; their wording of the design does not.
   - Converting `plan-wsl-project.md` to a job file is the first piece of work the prototype needs.
     The bespoke `linux/batch/run.py` once planned for wsl-project is superseded by that job file
     and was never written.
   - Not yet chosen: Warden's language; how Drover gets the Windows calls Node.js lacks (job
     objects, a suspended start, a named desktop; three ways are in design-runner section 2a); the
     format of Warden's history store.
   - Not yet verified, and listed for the prototype in design-runner section 12: the cost of a
     `go` per unit, the WSL channel held for a whole batch, containment and `nice` inside WSL,
     whether Drover dies with a timed-out session command, whether Warden can hold a process
     started inside the app and create desktops a session can use, and the vitest gate against a
     real Drover.
   - **Since draft 4 (2026-11-28, later the same day):** the paper trial of wsl-project's job file
     is in `topics/jobfile-wsl-project.md`, with 26 findings. Two owner's decisions followed and
     are in `spec/` and, since draft 5, in the three design files: unit names are scoped to a namespace, by default
     the process's own; and `list`/`each` are dropped, so an existing program gets a flag that
     makes it speak the process interface, named Droverish. Both are in `spec/`, the contract a project reads
     (job file and process interface), which the owner wants tagged per version and taken by
     projects as a submodule. `spec/README.md` lists the open points; one is left (a ninja build under Drover, untried) and
     none blocks a first tag.
     Where `spec/` and `topics/` differ, `spec/` is right.
   - **Code exists, in `python/`:** the `drover` package (Python, standard library only), written
     at the owner's word before the drafts were approved. It holds `drover.process` (what a test
     program's `--drover` flag calls), `drover.jobfile` and `drover.drive`, and the checker
     `python -m drover check | try`. Its tests: `cd python`, then `python -m unittest discover
     tests`. **Drover is a Python package, not a Node.js module** (owner, 2026-11-28). vitest takes part only as a process under Drover. `node/` holds
     the process side of Droverish for Node.js programs (`npm test` there).
   - **2026-11-29, ide-project:** `topics/fit-ide-project-flag.md` studies ide-project under the flag. It needs
     neither `judge` nor `cases`; the owner keeps both names as placeholders, reserved and not to
     be used, and the checker refuses them. ide-project is to run as one
     process with many units in flight, each named on Warden's `go`, so its width follows the
     lanes on offer. That is `slots` (droverish.md section 4a): a unit's output comes in its
     `done` line (`out`) or as `log` lines. The Python `serve(..., slots=N)` and the checker do
     this, `log` lines on the checker's side only; the Node.js module does not. Work after the
     last unit is a last unit, listed with `"after": "all"`, which gets the others' results in its
     `run` line (section 4b). Seven small points for ide-project are decided and in `spec/`: a case's
     `wall` optional, `DROVER_DESKTOP`, the standard-input rule's wording, no unit twice at once,
     unit name characters, an inner timeout as `fail`, an exit before `listed`. Left for Warden's
     design: ide-project's wish that one timing-sensitive shard not run in the busiest stretch.
   - **2026-11-29, progress and ninja:** a unit says how far it is with a `progress` line
     (droverish.md section 4c; `unit.progress` in both modules). Drover itself handles a ninja
     build, marked `"tool": "ninja"` in the job file (job-file.md section 6a): `NINJA_STATUS` for
     progress, and Drover as ninja's jobserver (`MAKEFLAGS`, ninja 1.13 or later) so that a build
     widens and narrows as it runs. Only the checker's side of the field exists; the rest is
     untried and is the prototype's to prove. The ninja facts come from its manual, read by an
     agent, not from a trial.
   - **2026-11-29, the critical design review of draft 5:** eight reviewers, merged in
     `topics/cdr-summary.md`. Verdict: draft 5 is not ready to approve and `spec/` is not ready to
     tag. The core of Droverish and the job file hold up; Warden's protocol has holes in its count
     of lanes; the sharing rules contradict where they meet; the ninja field does not work for the
     projects as written (they build with 1.12.1); the docs repo's IDE lanes and vitest-project's vitest
     gate do not fit yet. Two defects in `python/drover` were confirmed and are not fixed. No
     A second survey, of designs, is in `topics/design-survey.md`.
   - **2026-11-29, after the review.** The owner's order of work: the spec blockers that touch
     wsl-project and the confirmed defects, then a runner without Warden, then draft 6; the full
     design is not postponed. Done: the defects are fixed; the spec has the points listed in
     cdr-summary under "What has been acted on" (the wording is the session's and the owner has
     not read it); and **a runner exists**: `python -m drover run JOBFILE --width N`
     (`python/drover/run.py`), which runs a whole job file with no Warden. It is what
     wsl-project's port waits on. What it does not do yet is in `python/README.md`. Its WSL path
     was run on 2026-11-29 and works; a Linux process that left its session (`setsid`) survives
     the end of its `wsl.exe` (measured), so containment inside WSL is still to do. **The owner
     allows starting WSL** (2026-11-29); a project's suite still needs the owner's word. Not done: draft 6, and everything about Warden and its protocol.
     ninja: the owner wants the most recent version; the minimum is 1.13.0, and 1.13.2 is on this
     machine in Visual Studio 18.
3. **Then a throwaway prototype** of Warden, Lookout and Drover, once the owner approves the
   drafts, with wsl-project's batch as its first job. The owner's aim for that batch is 20 minutes
   (it takes about 58 today). **Running any project's suite needs the owner's word.**
4. **Then adoption, project by project.** Each project's move is made from a session the owner
   starts in that project, which coordinates with the session here. Nothing here starts a port.

**What was changed outside this repository, at the owner's word:** a note under the batch rule in
wsl-project's `CROSS-RESUME.md` (its commit `81586bbd`) and in the docs repo's `WIP.md` (its commit
`f74ca533`, branch `staging`). Neither is pushed. Nothing else in any project was touched.

**Left behind in `%TEMP%`:** the probe agent's scripts and two stale socket files
(`%TEMP%\envprobe\` and an old session's scratchpad). Harmless; remove at will.

**Commits here** are made at the owner's word. Run `git status` to see what is uncommitted; on
2026-11-28 the last commit, `c0cc048`, held draft 1, and everything since was in the working tree.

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
- **Check an agent's claims before repeating them as fact**, and say which were checked. Three
  agents broke a rule on the way (markers written outside `%TEMP%`, WSL started, a forbidden
  command in win32-project); briefs for agents should restate each project's own rules.
- **Nothing is run in a project** without the owner's word, and nothing there is edited.

## Rules for this repository

- Nothing outside this repository and `%TEMP%` is written by work done here; the projects above are
  only read, unless the owner says otherwise.
- Details go in `topics/`, one subject per file; this file stays an introduction and an index.
- Favour concise one-line commit messages; commit at the owner's word.

## Topics

See [topics/README.md](topics/README.md) for the index. The ones to read first, in order:
`owner-decisions.md`, `design-server.md`, `design-runner.md`, `design-protocol.md`, then
`inventory-synthesis.md` for the facts behind them.
