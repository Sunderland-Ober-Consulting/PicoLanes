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
## The owner's decisions (2026-11-27)

- **Builds count as much as tests.**
- **Runners work in small units.** "A runner should have work chopped up in reasonably small units,
  and distribute it among the lanes in real time - basically first available lane takes the next
  work chunk."
- **There is a central server.** The 2026-09-16 decision against one "is likely wrong". The server
  sees the progress of every job submitted (a job is, for example, one project's test suite run)
  and shows all jobs in one small stay-on-top window; it hands a build system such as ninja a number
  of logical processors chosen from what else is running; it keeps a history of jobs, to predict
  what a job needs next time.
- **When the server is down, a run waits.** It finishes the units that are running, keeps its
  queues, assumes every server-issued resource has been taken away, and waits for the server to
  come back. Meanwhile it "can keep one unit going, just to make some progress without a server.
  It becomes serial work then, and that's fine."
- **A switch for running with no server** (standalone, at a given width) may exist: "we expect not
  to use it. Can't hurt I guess."
- **The server** starts at logon. It hands out 12 lanes by default and shares them as fair share,
  small jobs first. Its window can pause or resume a job and change the total.
- **There is a shared runner** that every project uses to execute its units, so that the job-side
  work is not "repeated, each copy half-baked in its own way". Deep integration is welcome: "having
  the runner host python and expose a pythonic interface that's easy for a project to use. Ditto for
  node.js." "We are not married to anything. If we'll need to write our own minimal node.js test
  runner that sits on top of the shared runner: so be it."
- **Minimal test runners for Python and Node.js**, of one architecture, sit on the shared runner
  for tests that live inside an interpreter. No pytest support: "we don't use it". vitest-project stays on
  vitest.
- **The console is quiet by default**: "Verbose console output is good for debugging but shouldn't
  be the default."
- **Each job's one free unit is on top of the 12 lanes.**
- **Unit processes run at below-normal priority by default** (2026-11-28), with an opt-out per unit.
- **Names** (the designer's, at the owner's invitation): the system is Lanes, the server Warden, the
  shared runner Drover, the window Lookout.
- **Measurement goes through the server and runner**, the same way for every project; no job gets
  to pause the whole machine.
- **The primary concern:** "to make each process's jobs make good use of the machine while not
  destroying my UX."
- **Phase 2 produces design documents first**, then a throwaway prototype once they are approved.
- **The server's language is not decided.** The approach must stay flexible and reusable for future
  projects.

## The plan

1. **Inventory each project.** Done on 2026-11-27, read-only, from code and the projects' own logs.
   Nothing was measured with suites running together; a suite is run only at the owner's word.
2. **Design the server, the shared runner and the protocol.** In draft, not approved:
   `topics/design-server.md`, `topics/design-runner.md`, `topics/design-protocol.md`, resting on
   `topics/environment-probes.md` and `topics/prior-art.md`. Then a throwaway prototype, with
   wsl-project's batch as its first plan.
3. **Adopt it project by project**, each in its own repository and session. wsl-project's first step
   is already chosen: `linux/batch/run.py`, a Python top-level with the steps as modules, running
   the Windows side, the Linux gcc and clang steps and `check-all.sh`'s components side by side. It
   does not exist yet.

## Rules for this repository

- Nothing outside this repository and `%TEMP%` is written by work done here; the projects above are
  only read, unless the owner says otherwise.
- Details go in `topics/`, one subject per file; this file stays an introduction and an index.
- Favour concise one-line commit messages; commit at the owner's word.

## Topics

See [topics/README.md](topics/README.md) for the index: one inventory file per project,
`tbbroker.md`, `llvm-cache.md`, and `inventory-synthesis.md`.
