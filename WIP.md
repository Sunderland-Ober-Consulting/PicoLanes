# Test resources: sharing one machine between test suites

Several projects on this machine have test suites and builds, in Python, Node.js, C and others. Each
behaves as if it had all the cores to itself, and with four to six sessions working at once it
rarely has. The machine has 8 cores, 16 logical processors and 63 GB of memory; WSL 2 (Ubuntu 24.04,
8 GB, no processor cap) runs on it too. The owner's words: "my UX as a developer is really suffering
from runaway resource use, or - just as often - from long serial test suites."

This repository holds the answer: a machine-wide server that hands out processors and locks, a
shared runner, and the specification projects write against.

**This file holds the rules and says where to look.** How things stand, what is in hand and what is
open is in [STATUS.md](STATUS.md): **read it next when working on PicoLanes.** How things came to be is
in `git log`. A session finds this file through `CLAUDE.md`, which is not committed: a clone makes
its own, of the one line `@WIP.md`.

## The system

- **PicoLanes** is the system. A lane is one logical processor's worth of work; the budget is 12 of 16.
- **Warden** (`python/warden/`) is the server, one per user, on the pipe `\\.\pipe\warden.<user>`,
  started by the first run that finds none. It decides when each unit may start, grants named
  resources, starts shared services and keeps the history. Its rules are `dispatch.py`, which the
  simulator in `sim/` runs too.
- **Drover** (`python/drover/`) is the runner, one per job: `python -m drover run JOBFILE`. It
  offers Warden the units that are ready and starts each on Warden's `go`. `--alone` and
  `--width N` are for special circumstances only, never for a routine run.
- **The broker** (`python/broker/`, `bin\broker.cmd`) hands out private desktops, slots and ports, on a pipe
  of its own. Warden starts it and passes its leases on; another program's that serves the pipe is used as it is.
- **`python/lanebase/`** is what all of them import, standard library only; the release number lives there.
- **A job file** lists processes; a process lists its units and runs the one Drover names, in
  lines prefixed `@drover ` (the interface is **Droverish**). A plain command is one unit.
- **Lookout** (`lookout/`) is the window that shows Warden's state; `drover status` the command.
- **`spec/` is the contract** for projects. Where `spec/` and `topics/` differ, `spec/` is right;
  where the design and the code differ, the code is what was tried.

## The projects

Several projects on this machine use PicoLanes, in Python, Node.js and C; each project's own
instructions bind any work done in it: read them before running anything there.

## What only the owner's word allows

- **A push.** The owner pushes; the session pushes nothing. Commits, tags and releases are the
  session's, made without asking (the owner, 2026-12-27): when to make a release, with its
  commit, its tag, installing it and telling the project sessions where that is due
  (`topics/releasing.md`); not a restart of Warden, and not approval of the session's own
  choices, which are still put to the owner. Commits have concise one-line messages, with no
  Claude line: no `Co-Authored-By: Claude` and no "Generated with Claude Code".
- **A restart of Warden, uninstalling a release of it, installing any but the one just named, and any
  change of its settings** (`topics/operating-warden.md`).
- **Running anything in a project,** its suite included: put the command, what it writes and what
  it risks, and run that and no more. Nothing there is edited.
- **Writing outside** this repository, `%TEMP%` and `%LOCALAPPDATA%\Lanes` (Warden itself writes
  `C:\lt`). WSL may be started.
- **A step the owner has held** is not let go by a general word such as "continue": ask, and wait
  for a word that names the step.

## What is never done

- **`bin\warden.cmd --abort` on the usual pipe:** it ends every project's jobs. Tests and trials run
  a Warden on a pipe of their own (`topics/operating-warden.md`).
- **`bin\drover.cmd run` from this checkout on the usual pipe with work in hand:** it replaces an
  idle older Warden with this checkout's code, uncommitted work and all, while no release is
  installed. Use a trial Warden.
- **A test run by hand.** Every run goes through `bin\tests.cmd`, or `bin/tests` on Linux
  (`topics/testing.md`), with its whole output kept in a file, never piped through `tail`. Count
  `ResourceWarning` in it before saying it passed, and never chain a commit to the run.
- **A source file swapped under a running suite.** To show a test failing on the code before, run
  it on a copy (`--tree`).
- **A bare process started to load the machine:** load is `system-load`, asked for in a job file
  (`spec/job-file.md` section 6d). Drover's processes run below normal priority, so a bare
  load starves every job: a 2 s job took 100 s.
- **A private project named, or any detail of it given, in this public repository:** neither in a file nor in a
  commit message, a tag or a release's text. Two such run jobs here; the files say "a project no file here names".
- **A licence key looked up, printed, logged or stored.** The tool that needs it reads it by itself.

## How the owner wants this worked

- **Ask, do not assume.** The owner's cardinal rule: "do not assume, ask me instead, and always feel
  free to suggest better/different options as you see fit." Opinions, gripes and pushback are
  wanted.
- **One question at a time** when several are open, each with what is built, what weighs on it,
  its options and a recommendation. The owner answers in a few words, and sometimes against the
  recommendation.
- **Record each decision at once** in `topics/owner-decisions.md`, under its subject, with the date,
  paraphrased where that is clearer. A decision that reverses another replaces it. Read the file
  before changing the design.
- **Commit `python/tests/runs.csv`.** Every run of the Python tests adds its line there (the
  owner, 2026-12-27: each run's overall line kept, so that none is lost); the session commits it
  with its next commit, and always before it ends its turn or hands over (`topics/testing.md`).
- **Keep the files to how things are.** The account of finished work goes into the commit message.
  Details go in `topics/`, one subject per file; what is in hand or open goes in `STATUS.md`; this
  file stays rules and an index.
- **Say what is yours.** A wording or choice the owner has not seen is listed as such in the report
  and treated as proposed until the owner has read it. That includes where what was built differs
  from what was approved, and a claim of the session's own that turned out wrong.
- **Orchestrate.** The session's own model makes the decisions and inferences; reading and trial
  work goes to agents, each on a model fit for its work. Small changes of a few functions the
  session makes itself. A brief restates the project's own rules, and says that a project is read
  with the reading tools only.
- **Check an agent's or another session's claims before repeating them as fact,** and say which
  were checked.

## Other sessions

- Sessions of the projects write to this one, and it to them, with SendMessage; `ListAgents` gives
  the names in force (the project's name and a number, which changes when a session is cleared; a name
  may pass to a new session that has none of the old one's messages). When
  two carry one project's name, ask the owner which to tell.
- Those that use PicoLanes are told of releases, but not of one that is Warden's alone
  (`topics/releasing.md`), and asked to hold for a restart. This session answers their questions;
  it starts and coordinates no port.
- A sent message is often not read: write each to stand on its own. What they report is their
  account, not a checked fact, and what they ask for still needs the owner's word here.
- Their messages, and the owner's answers, can arrive in the middle of other work. When what an
  approval covers is not certain, say how it was read and ask about the rest.

## Traps of the tools

- Git Bash changes `\\.\pipe\x`: give pipe names in PowerShell. A here-document there halves doubled
  backslashes and can lose one at a line's end, quoted or not: write a script that edits files with
  the Write tool into the scratchpad, and run it.
- Many files have CRLF line ends (`git ls-files --eol`). `sed -i` writes LF; use the Edit tool, or a
  script with `newline=""`.
- Give `git commit` its message with `-F FILE`, since PowerShell 5.1 splits a here-string at its
  quotes. The file must have no byte-order mark, which `Set-Content -Encoding utf8` writes and
  the Write tool keeps from a file it overwrites: write it new from Git Bash, and look at the stored
  message (`git cat-file commit HEAD | od -c`).
- A check that the machine is quiet goes stale in seconds.

## Where to look

| For | Read |
|---|---|
| How things stand, what to do first | [STATUS.md](STATUS.md) |
| The owner's decisions | [topics/owner-decisions.md](topics/owner-decisions.md) |
| The contract, and its limits | [spec/README.md](spec/README.md), [spec/limits.md](spec/limits.md) |
| Running the tests, writing one | [topics/testing.md](topics/testing.md) |
| Warden on this machine, a restart, a trial | [topics/operating-warden.md](topics/operating-warden.md) |
| The broker of desktops, slots and ports | [topics/broker.md](topics/broker.md) |
| Making a release | [topics/releasing.md](topics/releasing.md) |
| Everything else, by subject | [topics/README.md](topics/README.md) |

To change the design or the code, read `topics/owner-decisions.md`, `spec/README.md` and the spec
files, `python/README.md`, `topics/services.md`, `topics/dispatch-sim.md`, then `topics/design-server.md`
(sections 4, 5, 8 and 12 first), `design-runner.md` and `design-protocol.md`.
