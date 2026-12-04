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
- **Traps.** The Claude desktop app is a Windows Store app: what a process inside it writes under
  `%LOCALAPPDATA%` lands in the app's own copy, and a process started inside it dies with the app
  unless it was started through WMI.

## The design in brief

Draft 7 of the design (2026-12-04) is in `topics/design-server.md`, `topics/design-runner.md` and
`topics/design-protocol.md`; what a project writes against is in `spec/`. Draft 7 is draft 6
(2026-11-29) brought up to the code and to the decisions since, with no new design; each section
says what of it is built. **The owner approved it on 2026-12-04** ("The draft is approved"),
the first draft to be approved. The approval does not decide the eight open points of
design-server section 12c (decided later that day, one at a time), nor build what the text
marks not built. Where `spec/`
and `topics/` differ, `spec/` is right; where the design text and the code differ, the code is
what was tried. In one page, as decided, with what is not built marked:

- **Lanes** is the system. A lane is one logical processor's worth of work; the budget is 12 of 16.
- **Warden** is the server: one per user, on Windows, started by the first run that finds none
  (not at logon), reached over the named pipe
  `\\.\pipe\warden.<user>`. It decides when each unit may start, grants named resources with that
  decision, and owns the jobs' temporary directories. Not built: desktops, the account of every
  test case, history. It starts nothing but services (owner, 2026-12-02: "Yes, reverse it for services
  only"; until then it started nothing at all). Its budget covers WSL too.
- **Drover** is the shared runner: a Python package, one per job, started by the session. It keeps
  the job's queue, offers Warden the units that are ready, and starts each on Warden's `go`. It
  needs Warden: with none it starts one, one that is stopping it waits out and then starts the
  next, and if Warden is lost (its pipe breaks) it ends its processes and exits with code 3. With `--alone`, an exception, it decides the starts itself
  within a width. Decided and not built: a Warden that is only silent is waited out for up to 5
  minutes.
- **A job file** lists processes. Each process lists its units on standard output and runs the one
  Drover names on its standard input, in lines prefixed `@drover `. This interface is named
  Droverish. A plain command is one unit; a program with its own table of tests gets a flag that
  makes it speak Droverish. A process may run several units at once (slots), each still started on Warden's `go`.
  A job file also replaces a chained command line, and names its own subsets (`sets`, run with
  `--set NAME`). A plain process finds its width in `DROVER_WIDTH`.
- **Lookout** is the stay-on-top window: every job's progress, pause and resume, the budget,
  drain. Not built; `python -m drover status --watch` stands in for it, and the drain exists as
  `bin\warden.cmd --stop`.
- **Routine runs use neither `--width` nor `--alone`** (owner, 2026-12-02): running without
  Warden is an exception. Under Warden `--width N` is a block of exactly N
  lanes for the whole job, counted by Warden, granted whole when N are free; while one waits no
  other job is given a lane (built 2026-12-02, `topics/warden-slice.md`; approved as built on
  2026-12-03 and 2026-12-04). No project needs a fixed width: wsl-project and vitest-project both said so.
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
  what the job has left, and one that uses many times its usual CPU time is ended. Wall limits
  are built. CPU time is measured and CPU limits are enforced on Windows since release 0.4.0
  (`python/drover/cpu.py`); not inside WSL, and the limit from history is not built.
- **Units** are small but not tiny: at least two Windows clock ticks. The account is per test case
  whatever the grouping.
- **Resources** are held for a unit, a process or the job. Shared services (the LLVM cache server,
  tbbroker) are started by Warden at a job's request and kept until the last job using them is
  over, plus a hold-on period (owner, 2026-12-02 and 2026-12-03; `topics/services.md`). Built,
  and tried on a stand-in only.
- **vitest** stays, as a process under Drover only, behind a gate that holds each file until
  Drover releases it; vitest-project stays on it. Node.js tests otherwise sit on the built-in `node --test`,
  a file per unit. No pytest. Neither layer is built.
- **A ninja build** is a plain process marked `"tool": "ninja"`: Drover reads its progress and is
  its jobserver, so its width follows the lanes on offer, changing only when an edge ends. Its
  tokens are the one thing Warden asks back, by telling the build a level. This needs ninja 1.13;
  ide-project and win32-project build with 1.12.1, and a ninja that ignores the jobserver is ended
  (owner, 2026-11-29). wsl-project builds this way.

The owner's decisions behind all of this, with the ones that were reversed, are in
[topics/owner-decisions.md](topics/owner-decisions.md). Read its first section before changing the
design.

## Where things stand (2026-12-04)

**In short.** The spec is at version 0.7, released as `spec-0.7.0`. Warden is a working
prototype in Python and is the routine way to run: a Warden runs in the background on this
machine with a budget of 12 lanes, and `python -m drover run JOBFILE` goes under it, starting one
if none listens. wsl-project is ported and uses it; vitest-project runs its tests and its regen job
under it, with CPU limits, and has planned the rest of its port. Lookout, history and
desktops are not built. The design was brought up to the code on 2026-12-04 as draft 7, which
the owner approved that day.

**Later that day the owner decided all eight open points of draft 7,** one at a time, and
four more things that came up with them. Release 0.5.1 built the four small ones, and
release 0.6.0, in the next session of that day, the resource of one checkout (`mode` on a
tree need). The rest is decided and not built, in an order the owner set: 0.7.0 (the wait
limit), then what leans on it. **The Warden on this machine is release 0.6.0** since
2026-12-04, 04:55 (process 24452): at the owner's word both project sessions were asked
to stop and say so, both did, `status` showed no jobs, and it was stopped and started
from this checkout. The owner resumes those sessions by hand. **Release 0.7.0 changed
Warden again** (the `waiting` message to a welcomed job): until a restart, at the owner's
word, a job under it is told who holds what it waits for only before its `welcome`;
the rest of 0.7.0 is Drover's and is in force.

**The last session (2026-12-04), in order**, each step at the owner's word:

| What | Commit |
|---|---|
| Draft 7 of the design: draft 6 brought up to the code, by three Opus agents' comparison and the session's writing | `a8c4037` |
| Release 0.4.2: vitest-project's first use of CPU limits showed a unit of several threads ended late; fixed | `405d911`, `spec-0.4.2` |
| Draft 7 approved by the owner ("The draft is approved") | `b890c0f` |
| Release 0.5.0: a command says which Warden is running; the Warden here restarted with it | `ab95383`, `spec-0.5.0` |
| vitest-project's request for a resource of one checkout recorded; the owner: it "will be 0.6.0 when we get to that"; the session's choices in 0.4.2 and 0.5.0 approved | `253ebb9` |
| A new session, the same day: the eight open points of draft 7 decided, one question at a time | `8c39344` |
| Four details decided after them: a line early in a wait; 0.6.0 then 0.7.0; a unit above a lowered budget waits; "Patch 0.5.1" | in `5d1caa5` |
| Release 0.5.1: the four small decisions built; both project sessions told | `5d1caa5`, `spec-0.5.1` |
| The same session: release 0.7.0, the wait limit, built ("Yes, alone too"), vitest-project's finding on a long holder put back to it at the owner's word and settled ("With null"), committed and tagged ("Commit and tag 0.7.0"); both project sessions told | `spec-0.7.0` |
| A third session, the same day: the choices of 0.5.1 approved ("They stand"); the form of 0.6.0 chosen ("Mode on tree need"); release 0.6.0 built, committed and tagged ("Commit and tag 0.6.0"); both project sessions told | `spec-0.6.0` |

**Nothing is in progress and nothing is half built.** The tree was clean when this was
written. All 130 Python tests and the simulator's 27 passed at `spec-0.7.0`, but for one
older CPU-time test that fails now and then on a rounding (`test_drover.py`, near line
741, `rec["cpu"] + 0.001`); the owner was told and has not said to fix it. The session's
choices in release 0.7.0 are proposed until the owner has read them (item 4 below). The
Warden that is up is release 0.5.0, process 21324; it had no jobs when the session began,
and wsl-project's session was busy when it ended.
### What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, with what budget, and where its log and settings are.
2. **Ask the owner what comes next.** Nothing is in progress and nothing is half built.
   **The order the owner set on 2026-12-04, with what each step waits for:**
   (1) a restart of Warden: **done** on 2026-12-04, release 0.6.0 is in force. What it was: ask the owner, who knows
   which sessions are running, and check `status` for zero jobs first;
   (2) release 0.6.0, the resource of one checkout: **done**, as `mode` on a tree need,
   with the fix of the `shared` need in a header; vitest-project was told of the tag;
   (3) release 0.7.0, the wait limit, with the line early in a wait and the wait for
   `welcome`: **done**, with `"wait": null`; next the pings and the silent Warden, Warden's sends off its dispatch
   thread, the watchdog and Warden ending a silent Drover, and the cycle check, as
   patches or with it: their order among themselves is not set, ask;
   (4) the small stale texts, as a patch; (5) the rest of the list below, which is not
   in order. The owner may well choose otherwise:
   - **What CPU limits left** (release 0.4.0 built the rest): CPU time inside WSL, by a
     cgroup for each process, best done with containment there; Warden's default limits
     for a job that names none; the limit from history. vitest-project's phase 402 used 0.4.0 and
     sent its findings, which led to release 0.4.2.
   - **A width that follows the lanes during a run, for a process that is not ninja.** vitest-project's
     broker could take its count from Drover over a pipe, with the "want N" and "granted N"
     lines it already speaks, at modest work (its account, `topics/owner-decisions.md`,
     2026-12-03). It would end "stuck at one lane all run" for vitest. Raised by the session,
     not decided; it would be a new version of the text, after 0.6.
   - **Whichever run first finds no Warden starts one from its own checkout.** With release
     0.5.0 that can be seen (`status`), and a run under an older Warden says so. Not decided:
     whether anything more should follow, such as a run replacing an idle older Warden. After
     a restart of the machine the first run decides the release; a project pinned at an older
     tag then brings up an older Warden, as wsl-project's did on 2026-12-04.
   - **A resource of one checkout with shared and exclusive holders**, asked by vitest-project's
     phase 403 (2026-12-04; `topics/cdr-summary.md`, "Found by a port"). The owner: "The
     per-checkout tree resources will be 0.6.0 when we get to that": release 0.6.0, not to
     be built until the owner says. The session recommends `mode` on a tree need, and with
     it the fix of a defect vitest-project found, a `shared` need in the header that is held as a
     place; whether the owner's approval of that day covers this form is not certain, so
     ask before building. vitest-project waits for a tag and does other steps first.
   - **vitest-project's two wishes** (its phase 402): a CPU limit set by the caller for one run, and
     an option for Drover to echo a passing process's output. Recorded, not decided.
   - **Small stale texts**, found by the comparison for draft 7 and not acted on (listed under
     "Draft 7, draft 6's reviews, and the simulator"). A patch's worth; ask before doing it.
   - **The owner's rule for short units,** given to the vitest-project session and recorded here as
     relayed: units of a few seconds may run at unlimited width, each released by Warden;
     longer units need a limited width. Two things to settle with the owner: whether "CPU
     availability" means Warden's count of lanes, as built, or measured load; and that nothing
     but its even share keeps one job's long units from filling the lanes.
   - **A first real service.** Services were tried on a stand-in only. The LLVM cache server is
     the obvious first; running it means running something from the docs repo, which needs the
     owner's word. Whether a service that dies should be started again is to be looked at then.
   - **`mspdbsrv`** as a service with `_MSPDBSRV_ENDPOINT_`: fits on paper, untried. Probe it
     before ide-project or win32-project is ported, since Drover's job object ends a shared
     `mspdbsrv.exe` with the run.
   - **The other cuts of the prototype**, none chosen: a Warden that can be restarted under
     running jobs (design-server 8.1; today a job that loses its Warden ends, and a crash ends
     every job); process starts as grants; Lookout; the history store; desktops and ports.
   - **The eight open points of draft 7** (design-server section 12c), which the comparison
     with the code turned up. **All eight were decided on 2026-12-04, one at a time**
     (`topics/owner-decisions.md`, the entries of that day after draft 7's approval, in
     the owner's words with the options put; section 12c marks each):
     1. a job that only waits is ended at a limit, as designed (4.7): `limits.wait`, 30
        minutes otherwise, an exit code of its own. **Built, release 0.7.0,** with `"wait": null` for no limit. With
        it, decided after: about a minute into a wait Drover prints what the job waits
        for ("Yes, add it"); the clock covers the wait for `welcome` (point 6). Read in
        the code: Warden tells a Drover who holds what it waits for only before
        `welcome`, so "who held it" needs a change in Warden;
     2. the cycle check is to be built as designed, after the wait limit ("Build it",
        against the session's recommendation). Not built;
     3. a unit wider than its job's block is refused at the offer. **Built, 0.5.1;**
     4. a stop is lifted while another need is held for a job's whole run. **Built,
        0.5.1,** with a scenario in the simulator;
     5. Warden tells every welcomed job of a changed budget. **Built, 0.5.1;**
     6. the wait limit covers the wait for `welcome`; the silent-Warden design of 8.1
        (Drover pings every 5 s, ends its job after 5 minutes of silence, never blocks
        on what it sends) stands as decided on 2026-11-29. Not built. Warden already
        answers a `ping` with `pong`; Drover sends none;
     7. Warden's sends leave its dispatch thread, each connection with a queue and a
        thread, and a client that does not read is shown after 60 s and closed after 60 s
        more; the file work stays on the loop, against the text of 8.1, which is to be
        changed to say so. Not built;
     8. a hung Drover is ended by a watchdog of its own, and by Warden after 5 minutes
        without a ping ("Yes, both"; new design, and it widens what Warden may end).
        Not built; it leans on the pings being sent from Drover's main loop.

     **Decided with them:** release 0.6.0 stays the resource of one checkout and the
     wait limit is 0.7.0 ("Yes, 0.6 then 0.7"); a unit above a budget that was lowered
     under its job waits and is not refused ("Yes, it waits"; built, 0.5.1).

     **The design's text:** sections 4.2 and 5 and the protocol file say what 0.5.1
     built. Sections 4.7, 8.1 and 8.2 still read as before the decisions; bring them
     up as each piece is built, or write a draft 8 if the owner wants the text first.
     The comparison behind the points was made by three Opus agents; the session of
     draft 7 checked the message names, the state, the dispatch rules it cites and the
     real path of `O:`, and took the rest on their word; for each point the session
     that put it read the code it names, and ran nothing before 0.5.1.
   - **What the projects may send** (vitest-project, its `docs/lanes-arc.md`, phases 401 to 407): a
     resource of one checkout, slots in the Node module, how long a chain of `after`-ordered
     units can be and whether its next unit starts promptly, and a design for the vitest gate.
     wsl-project's four findings of 2026-12-03 are settled (`topics/cdr-summary.md`, "Found by
     a port"); a ninja jobserver inside WSL is an option for the future, not scheduled.
3. **The ports are the owner's.** The owner starts and runs each project's session. This session
   starts none and coordinates none. It answers the `<session>` and `<session>` sessions
   and tells them of releases; on 2026-12-03 it answered vitest-project's first question without the
   owner's asking, told the owner, and was then asked to put further questions to both. Both
   were told of every release up to `spec-0.5.1`, of draft 7, and of the decisions of
   2026-12-04 that touch them (0.6.0, 0.7.0 and `limits.wait`, the pings), and of `spec-0.6.0`.
   By their later messages of 2026-12-04 vitest-project's submodule and wsl-project's main checkout
   are at `spec-0.5.1`. Earlier that day both of wsl-project's checkouts, its
   main one and the r2e worktree, were at `spec-0.4.0`; so the Warden its run started
   that morning was of 0.4.0. Moving them is the owner's word in those sessions.
4. **Proposed until the owner has read them: the session's choices in release 0.7.0**
   (`topics/owner-decisions.md`, the last entries): the exit code 4 and the last line
   `WAITED`; the clock going by "no unit of the job running"; the words when nothing is on
   offer; no option on the command line; no scenario in the simulator; the clock not
   standing still for a silent Warden or a paused holder. Not decided, a candidate from
   vitest-project: a clock that stands still while the holder's units use CPU
   (`topics/cdr-summary.md`). **The session's choices in release 0.6.0 were approved on
   2026-12-04 ("They stand").** What they were: the session's choices in release 0.6.0
   (`topics/owner-decisions.md`, the last entry): a run alone holds a shared request
   exclusively; the checker's refusal of a place in what the job holds shared, for scopes
   `project` and `machine` only; the warning under an older Warden; a unit on offer that
   needs a place also stops new shared jobs; a reader waiting behind a waiting writer is
   told of no holder. "Commit and tag 0.6.0" was read as the word for the release and not
   as approval of these. **The choices of release 0.5.1 were approved on 2026-12-04
   ("They stand")**, with its three readings. Of 0.5.1, the one that mattered: no lanes are kept
   for a unit that could not start with every lane free, which was not asked. The others:
   the message `{"t":"budget","n":N}` and who gets it; the refusal's words; `Hold` moved
   into `dispatch.py`; that it is a patch. Three readings stand the same way: that "Build
   it" for the cycle check meant after the wait limit and not at once; that the
   silent-Warden design needed no new word; that "After 0.5.1 is done, inform other
   sessions" meant commit and tag, and no restart of Warden. Put them to the owner first.
   Before these, nothing was marked proposed. The session's choices in releases 0.4.2 and 0.5.0 were approved on 2026-12-04 ("Your propositions are approved"). Draft 7 of the design
   was approved on 2026-12-04. Before them, every wording and choice made without the owner seeing it,
   up to release 0.4.0, was put to the owner on 2026-12-03 and 2026-12-04 and answered (for
   0.3.4: "They stand"; for 0.4.0: "Stand, tag 0.4.0"). One limit was accepted with it: Warden starts a batch-file service
   with Windows' own quoting, so an argument with `&` and no space is not quoted there. The
   rule stands for what comes next: list what is yours, and treat it as proposed until read.

### The Warden that is running

Started on 2026-12-02 at the owner's word ("let's start Warden in the background, without a
monitor, so that it stays up for other session's use"), and restarted since at the owner's
word, last on 2026-12-04 at 00:48 for release 0.3.2's code. It is outside the Claude app, so it
stays up when the app closes; it is not started at logon, and the first routine run after a
restart of the machine starts it again. **That has now happened in real use:** the machine
was restarted on 2026-12-04 at 02:24, and at 02:40 a run of wsl-project's found no Warden,
started one (process 21212) and ran under it, from its own checkout, so of a release that
could not be told. That led to release 0.5.0. **Release 0.6.0 changed `python/warden/` too,
and needs the same stop and start as 0.5.1, below.** **On 2026-12-04, at the owner's word, that
Warden was stopped (it had no jobs) and one of release 0.5.0 was started from this checkout:
process 21324.** No `CRASHED` and no `FAULT` in the log. **Later that day, with both project
sessions stopped at the owner's word, it was stopped and one of release 0.6.0 started from
this checkout: process 24452.** How a restart is done, at the owner's word only: `bin\warden.cmd --stop`, then `bin\warden.cmd
--background` from this checkout, with `status` showing no jobs first.

| | |
|---|---|
| What is going on | `bin\drover.cmd status`, or `status --watch` |
| Settings | `%LOCALAPPDATA%\Lanes\warden.json`: `budget` (12), `grace` (30), `temp` (`C:\lt`, since 2026-12-03). Read at start and on `bin\warden.cmd --reload` |
| Log | `%LOCALAPPDATA%\Lanes\warden.log`. Look for `CRASHED` (Warden ended) and `FAULT` (one job's connection was ended). The log of 2026-12-02, with wsl-project's first seventeen jobs, is `%TEMP%\lanes\warden.<user>.log` |
| Services' output | `%LOCALAPPDATA%\Lanes\services\<name>.log` |
| Temporary folders | `C:\lt\`, emptied when Warden starts; nothing else may use it. The owner's choice of 2026-12-03, to shorten the paths (wsl-project's finding), and on `C:` because wsl-project's k32state goldens need `TEMP` there (`D:` was tried first, for some minutes); the default, with `temp` null, is `%TEMP%\lanes\warden.<user>\` |
| Start, stop | `bin\warden.cmd --background`, `bin\warden.cmd --stop`, `bin\warden.cmd --abort`. Since release 0.3.2 **`--stop` lets the jobs under it finish, takes no new job, and exits when the last has gone**; the command waits for that. **`--abort` ends Warden and every job under it at once**; check `status` first. `status` says which release the running Warden is (since 0.5.0; an older one does not say). The Warden started on 2026-12-04 is release 0.5.0; if `status` shows another, a project's run has started one since |

- **A change in `python/warden/` reaches the running Warden only by a stop and a start.** A
  change in `python/drover/` needs nothing.
- **A session can read `%LOCALAPPDATA%\Lanes` and cannot write it directly:** the Claude app is a
  Windows Store app, and what a process inside it writes there lands in the app's own copy. To
  change the settings, start a process outside the app through WMI and then reload. In
  PowerShell (not Git Bash, which eats backslashes in pipe names and paths):

  ```
  $cmd = 'cmd.exe /c "(echo {"budget": 12, "grace": 30, "temp": "C:\\lt"})> "%LOCALAPPDATA%\Lanes\warden.json""'
  Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $cmd}
  <checkout>\bin\warden.cmd --reload
  ```

  The settings are the owner's: change them only at the owner's word.
- **Tests and trials never touch it.** They run a Warden on a pipe of their own (`--pipe`, or
  `WARDEN_PIPE`), which uses no settings file.

### Releases

| Tag | What it added |
|---|---|
| `spec-0.1.0` | The spec's text 0.1, the runner without Warden |
| `spec-0.1.1` | The first slice of Warden (lanes, named resources); a job object that ends a run's processes with Drover |
| `spec-0.1.2` | C25 (a WSL process's temporary directory on the Linux side); a ninja build's tokens under Warden; a hung Drover is ended; temporary folders from Warden |
| `spec-0.2.0` | Text version 0.2: `services`. C26, C27. Warden as the routine way to run: the background start, the log, the settings file, `--reload`, a run that starts Warden. `--width N` as a block of lanes. A fault pinned on one job |
| `spec-0.3.0` | Text version 0.3: `sets` and `--set NAME`; `DROVER_WIDTH` for every plain process. Fixes: `--exclude` and a plain process; `{n}` in a WSL process's `env` |
| `spec-0.3.1` | A process left out by `--exclude` counts as passed for those that follow it |
| `spec-0.3.2` | `warden --stop` winds down, `--abort` ends at once, a run that meets a stopping Warden waits and starts the next; an idle service ended early for a differing declaration; `welcome` tells of a shared service that differs |
| `spec-0.3.3` | Wording only: the table "What works" reviewed and corrected; the spec marks what is not yet done for a `sensitive` unit and for CPU time |
| `spec-0.3.4` | A command that is a batch file (`npx`, `npm`) is started, through `cmd.exe` (`python/drover/launch.py`); before, it passed the check and could not be started. Found by vitest-project (Z11). Drover only: the running Warden was not restarted and needs no restart |
| `spec-0.4.0` | Text version 0.4: `cpu` in a `progress` line. CPU time measured for each process's tree and CPU limits enforced, of a unit and of the job, on Windows only; a process with slots reports its units' CPU time as they run; a unit that ends over its limit is `error`. Drover only: the running Warden needs no restart |
| `spec-0.4.1` | The Python module only: in a process with slots, the CPU time of a unit's children is the unit's, for those started with `unit.popen` or, with `serve(..., children=True)`, through `subprocess`. Windows only |
| `spec-0.4.2` | A unit, and a job, whose processes run on several processors at once is ended near its CPU limit; before, at up to that many times the limit. Found by vitest-project's first use of CPU limits. Drover only: the running Warden needs no restart |
| `spec-0.5.0` | Text version 0.5: a command that says which Warden is running, `python -m drover status --json`, with Warden's and Drover's release and version of the text. Warden says both in its state; `status` prints them; a run under an older Warden warns and runs. Warden changed: the one on this machine was restarted with it |
| `spec-0.7.0` | Text version 0.7: `limits.wait`. A job that has waited longer than its wait limit with nothing of its own running is ended, with exit code 4, saying what it waited for and who held it; 30 minutes for a job file that names none, and `"wait": null` is no limit (owner, on vitest-project's finding: "With null"). The clock starts with the job, covers the wait for `welcome` and a run alone, and a unit that starts sets it back. About a minute into a wait Drover says what the job waits for. Warden sends a welcomed job `waiting`. **The Warden on this machine was not restarted with it** |
| `spec-0.6.0` | Text version 0.6: `mode` on a tree request in the header's `needs`. A job holds its checkout, or a named resource, shared or exclusively for its whole run; jobs that hold it shared run together, and a job waiting to hold it exclusively keeps later shared jobs waiting. Fixes the header's named `shared` need, which was held exclusively. The checker refuses a unit that asks for a place in what its job holds shared. Alone, and under an older Warden, a shared request is held exclusively and Drover says so. **The Warden on this machine was not restarted with it** |
| `spec-0.5.1` | Warden, and Drover with it; nothing added to the text. A unit wider than its job's block is refused at the offer; a stop is lifted while another need is held for a job's whole run; every welcomed job is told of a changed budget (`budget`), and Drover's window and tokens go by it; a unit above a budget lowered under its job waits, by the largest budget since its `welcome`; no lanes are kept for a unit that could not start with every lane free. **The Warden on this machine was not restarted with it** |

- **Each version of the text added fields and took nothing away.** 0.2 added `services`; 0.3
  added `sets` and `DROVER_WIDTH`; 0.4 added `cpu` to the `progress` line of Droverish and
  nothing to the job file; 0.5 added the command that says which Warden is running and
  nothing to the job file or Droverish; 0.6 added `mode` on a tree request. 0.7 added `limits.wait`. Drover speaks 0.1 to 0.7; `drover.process` says 0.7 and
  `node/drover.mjs` 0.3; a job file that uses
  `services` says at least `"0.2"`, and one that uses `sets` says `"0.3"`. The rules are in
  `spec/README.md`, "Versions": a new field is a new `minor`, a fix or a change of wording a
  new `patch`.
- **Sixteen releases in five days is the pace so far.** The owner names each: "Commit and tag
  0.3.0", "Commit and give it a release", "Commit and tag 0.3.2", "bump the spec to 0.3.3",
  "Commit and tag 0.4.2". What a release commit touches: the release number in the root
  `README.md`, `python/README.md`, `python/drover/__init__.py` and `python/warden/__init__.py` (`VERSION`, and `SPEC` for a new version of the text) and three places
  in `spec/README.md`; the table "What works"; the table above; `topics/owner-decisions.md`.
  The tag is annotated, `spec-X.Y.Z`. Then both project sessions are told.
- **With each release, bring the table "What works" in `spec/README.md` up to it.** It fell
  behind from 0.2 to 0.3.2 and had two rows wrong; projects read it to know what to rely on.
- **There is no release 0.1.3.** A tag of that name was made on 2026-12-03 under the text version
  0.1, replaced by `spec-0.2.0` and deleted the same day (owner: "I obviously messed up, we need
  spec-0.2"; "Yes, delete it"). `spec-0.2.0` was moved once, from `09b9406` to `2e7ede0`, at the
  owner's word.
- **The owner pushes.** When this was written `main` was ahead of `origin/main` by five
  commits and this file's update: release 0.5.0 (`ab95383`), the notes after it
  (`253ebb9`), the file's update of that session (`9ec24e1`), the eight decisions
  (`8c39344`) and release 0.5.1 (`5d1caa5`). `spec-0.5.0` and `spec-0.5.1` are most
  likely not pushed, and `spec-0.4.2` may not be. Whether a
  tag is pushed cannot be seen from a session. A project that pins a tag needs it on origin
  only if its submodule's URL is the remote one; wsl-project and vitest-project use the local path.

### What the owner decided on 2026-12-02 and 2026-12-03

All are in `topics/owner-decisions.md` in the owner's words; its table of reversals has the
first of these.

| Decision | State |
|---|---|
| Warden starts services; this reverses "Warden starts nothing", for services only | Built |
| A job holds its services for its whole run; they end with Warden; a job that declares one differently waits; name, scope and `version` say what is the same | Built (`topics/services.md`) |
| `--width N` and `--alone` are for special circumstances only; no routine build or test uses them | In the root `README.md` and `python/README.md` |
| `--width N` under Warden registers a block of N lanes | Built |
| A routine run that finds no Warden starts one; settings in a file | Built |
| The settings file is read at start and on an explicit request | Built (`--reload`) |
| A fault inside Warden that can be pinned on one job ends that job only | Built |
| Settings, log and history in `%LOCALAPPDATA%\Lanes`; temporary folders stay in `%TEMP%\lanes`. Against the session's recommendation | Built, but for history. On this machine the temporary root is `C:\lt` by the setting |
| The session may write `%LOCALAPPDATA%\Lanes` | A rule of this repository, below |
| The small proposed points of the slice and the cuts up to 2026-12-01 are approved ("I approve them all") | Recorded |

### What the owner decided on 2026-12-03 and 2026-12-04, after release 0.2.0

All are in `topics/owner-decisions.md` in the owner's words, newest last.

| Decision | State |
|---|---|
| Warden's temporary root is `C:\lt` (first `D:\lt`, reversed the same day: wsl-project's goldens need `TEMP` on `C:`) | A setting on this machine |
| `DROVER_WIDTH` for every plain process; `sets` and `--set NAME` | Release 0.3.0 |
| A process left out by `--exclude` counts as passed for those that follow it | Release 0.3.1 |
| A ninja jobserver inside WSL: an option for the future, not scheduled | Recorded, with wsl-project's measurement |
| A waiting block freezes the other jobs' new starts with no limit of time; its unused lanes are not lent; the three smaller rules for a block | Approved as built |
| A fault that cannot be pinned on one job ends Warden; a settings file that cannot be used starts no Warden | Approved as built |
| A service that dies is told to its jobs and not started again | Approved as built; to be looked at again after a real service |
| An idle service is ended early for a job that declares it differently | Release 0.3.2; changes how the decision of 2026-12-03 was built |
| Drover is told when a shared service was started from a differing declaration, with the env it started with; Drover does not use it yet | Release 0.3.2 |
| `warden --stop` winds down, `--abort` drops everything; a run that meets a stopping Warden waits and lets the new one start | Release 0.3.2 |
| The day-to-day points, the session's choices for `DROVER_WIDTH` and `sets`, `--alone` and `DROVER_STANDALONE` as spelled, the C23 wording, the root `README.md`, section 6b of `spec/job-file.md` | Approved |
| The table "What works", after a review by an Opus agent; the spec marks what is not yet done for a `sensitive` unit and for CPU time | Release 0.3.3 |

### What exists

- **`README.md`** at the root: where a session porting a project starts.
- **The spec** (`spec/`): `job-file.md` and `droverish.md`, and in `README.md` the table "What
  works" (at 0.4) and the versioning rules. Open point 8 (ninja) is approved provisionally; open
  point 9 (`services`) is settled and its wording approved.
- **The `drover` package** (`python/drover/`, standard library only; Python 3.8 or later, tested
  on 3.13, 3.14 and free-threaded 3.14t): `run`, `check`, `try`, `status`. It runs a whole job
  file under Warden or, with `--alone`, by itself: plain and Droverish processes, copies, slots,
  namespaces, `after`, named resources, `retry`, wall limits, `--only`, `--exclude` and `--set`,
  `DROVER_WIDTH`, services, on Windows and inside WSL, and a ninja build on Windows. What it does not do is listed in
  `python/README.md`. `drover.process.serve` is what a test program's `--drover` flag calls.
- **The `warden` package** (`python/warden/`): `dispatch.py` (the rules, and nothing else),
  `server.py` (the pipe, the jobs, the log, the settings, temporary folders, the background
  start, `--stop`, `--abort` and `--reload`), `services.py`. `python -m warden`, or
  `bin\warden.cmd`.
- **`node/drover.mjs`**: the process side for Node.js, one unit at a time.
- **The dispatch simulator** (`sim/`): 27 scenarios over the same `dispatch.py`;
  `topics/dispatch-sim.md`.
- **Tests:** `cd python`, then `python -m unittest discover tests`: 130 tests, 69 of them
  Warden's, about 155 s. One CPU-time test failed once on a rounding and passed on every run after (`test_drover.py`, near line 694). One starts WSL and runs only with `DROVER_TEST_WSL=1`; three need a ninja
  of 1.13 or later and find Visual Studio 18's by themselves (`DROVER_TEST_NINJA` names another); two start a Warden outside the app
  through WMI and end it. `cd sim`, then `python -m unittest test_scenarios` (27, about 10 s).
  `cd node`, then `npm test` (4). The Python tests and the simulator's passed at `spec-0.7.0`, the Node tests at `spec-0.4.0`; no release since has changed `node/`.
- **The design:** draft 7 in `topics/design-*.md`, with `topics/services.md` as the full
  account behind its section 5a; the review of draft 5 in `topics/cdr-*.md` (start with `cdr-summary.md`, which also
  has what the ports found: C25, C26, C27) and the two reviews of draft 6 in
  `topics/cdr6-review.md` and `cdr6-review-2.md`; the surveys `prior-art.md` and
  `design-survey.md`; the inventory in `topics/project-*.md`.

### What real use has shown

- **wsl-project ran its job under Warden through 2026-12-02:** seventeen jobs, no crash, never
  more than 12 lanes; twelve whole runs of 38 units took 602 to 697 s each, against about 58 min
  for the old batch and the owner's aim of 20. The owner: "Warden worked just fine it looks
  like." One run took 19,813 s for a reason not known here; Warden has no limit on a job's wait.
- **Its builds now run as real ninja builds** (`"tool": "ninja"`, Visual Studio 18's ninja
  1.13.2, one CMake project): 346 edges in about 6 s at width 10, as that session reported.
- **Three defects came from it and are fixed:** C25, C26, C27.
- **Since then** (2026-12-03 and 2026-12-04; the projects' own accounts, not checked here):
  wsl-project's job ran from two checkouts; its builds inside WSL were measured for the
  jobserver question, 30 to 38 s clean and not bound by the width (`topics/cdr-summary.md`);
  its `hunt.py` no longer passes a fixed width. vitest-project ran its tests as one plain process,
  `vitest`, on 6 lanes for 1121 s, beside a wsl-project job. Warden's peak was 14 lanes on a
  budget of 12, the overdraft of 2. No crash and no fault in the log.
- **vitest-project's first use of CPU limits** (its phase 402, 2026-12-04) found a unit of several
  threads ended at up to three times its limit: Drover looked when the limit could be reached
  on the unit's lanes. Fixed that day at the owner's word (it now reckons with every logical
  processor, for a unit's limit and the job's), with two tests; release 0.4.2. The session's
  choices in it are proposed until the owner has read them (`topics/owner-decisions.md`, the
  last entry). vitest-project was told of the fix before the release and is pinned at `spec-0.4.0`. Its two
  wishes are recorded and not scheduled: a CPU limit set by the caller for one run, and an
  option to echo a passing process's output (`topics/cdr-summary.md`, "Found by a port").
- **Four requests came from wsl-project and are settled:** a shorter temporary path (Warden's
  root, `C:\lt`), `DROVER_WIDTH`, `sets`, and a ninja jobserver inside WSL (not scheduled).
  Two defects were found on the way and fixed in 0.3.0: `--exclude` did nothing to a plain
  process, and a WSL process got `{n}` in its `env` as the least width.
- **A run outside Warden is outside its account.** While wsl-project ran a reproducer alone at a
  fixed width of 10, the budget was lowered to 2 by hand. `--width N` under Warden was built so
  that such a run can stay inside the account.

### Ninja in the runner

- A plain process marked `"tool": "ninja"` (Windows only) is one unit holding one lane; Drover is
  its jobserver, with a fresh named semaphore for each build. Units come first: a free lane that
  no unit wants becomes a token, and tokens are taken back when units wait. The width changes
  only when an edge ends, both ways. Under Warden the tokens are Warden's grants (`level`).
- **A build that runs two or more edges at once without having printed `ninja: Jobserver mode
  detected` is ended,** with exit code 2: ninja 1.12.1, or a newer one given `-j`. One edge at a
  time is let through, since a pass that regenerates the manifest prints status lines before
  the announcement (C27).
- **The ninja to use** is Visual Studio 18's, version 1.13.2; no ninja is on `PATH`. The owner:
  "we should use the most recent version"; the minimum is 1.13.0.

  ```
  C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe
  ```
- **Not settled:** ide-project and win32-project build with Visual Studio 2022's ninja 1.12.1, and
  win32-project's `tools/build.py` drops what Drover sets (`topics/cdr-fit-win32-project.md`, V1
  and V2); until the projects change, such a build is a plain process with a `width`. Inside WSL
  there is no jobserver: Ubuntu's ninja is 1.11.1 and its make 4.3.
- The account of the first trial is `topics/ninja-toy.md`.

### Draft 7, draft 6's reviews, and the simulator

- **Draft 7 (2026-12-04) is draft 6 brought up to the code, and the owner approved it that
  day.** Draft 6's six questions
  were answered one at a time (design-server section 12a, and `owner-decisions.md`): shares by
  job; the allowance charged by expected time and good up to an even share; a Drover whose
  connection is gone is ended after a grace; the smaller count wins and the later job waits; a
  silent Warden is waited out for 5 minutes; a full prototype.
- **Two adversarial reviews** found their faults where two rules met, which is why the dispatch
  rules were written as code. **Where the design text and `dispatch.py` differ, the code is
  what was tried.**
- **Not in the simulator:** process starts, `wanted`, the cycle check and `stuck`, the wait
  clock, a silent or restarted Warden, messages that cross, real times, a real ninja.
- **Every figure in design-server section 4 is the designer's guess** but the budget and the
  allowance, which are the owner's.
- **A wide unit beside long units still does not start**; a scenario asserts it. ide-project's suite
  cannot be wrapped whole: 15 threads, no width argument, a budget of 12.
- **Brought up to the code in draft 7:** who starts services; a run with no Warden; a job of
  fixed width; where Warden keeps its things; the protocol as the code speaks it (whole
  messages and not lines, `proto-1`, and every message marked built or not); `sets` and
  `DROVER_WIDTH`; that `--stop` winds down; CPU limits. With each release that changes
  behaviour, the "As built" lines of the design want the same care as the table "What works".
- **Found on the way and not acted on:** the module docstrings of `drover/__main__.py`,
  `run.py` and `__init__.py`, and lines 7 and 15 of `python/README.md`, still speak of a runner
  "with no Warden"; `spec/README.md` line 8 still calls section 6b and the C27 sentence "not
  yet approved", which they were on 2026-12-04; a warning in `run.py` cites "What works at
  0.3". Found by an agent and confirmed by a search.
- **Findings that argue against a decision of the owner's** are listed apart in
  `cdr-summary.md`. None is to be acted on without the owner's word.

### What a next session should know

- **Not built:** Lookout; history and anything that needs it (`expect`); CPU time and CPU
  limits inside WSL, Warden's default limits and the limit from history; desktops
  and ports; process starts as grants; a Warden restarted under running jobs; the silent-Warden
  wait; `--rerun`; the vitest plug-in; the `node --test` layer; containment inside WSL (a Linux
  process that left its session survives its `wsl.exe`); a service for a WSL process; a width
  that follows the lanes for a process that is not ninja; a ninja jobserver inside WSL; any use
  by Drover of what `welcome` says about a shared service that differs.
- **Reserved names, not to be used:** `judge` and `cases` in the job file; `runs`, `fresh`,
  `group` and `measure` on a unit; the `ready` line. The checker refuses or ignores them.
- **Fixed in release 0.6.0, found by vitest-project on 2026-12-04:** `{"name": ..., "mode": "shared"}`
  in a job file's header `needs` was held as a place, in silence. It is held shared now,
  under a Warden of 0.6.0; a run alone and an older Warden still hold it exclusively, and
  Drover says so.
- **Known limits of what is built:** a block of lanes that waits stops every other job's new
  starts, with no limit of time; a job that declares a service differently waits while jobs use
  the other one, and later jobs of the other kind can keep it waiting (its idle hold-on time is
  cut short since release 0.3.2); a service is put in its job object just after it starts, so a child
  of its first milliseconds could escape; a run under Warden and a run alone do not see each
  other's named resources; `scratch` folders are not removed by Warden; a stop of Warden
  cannot be taken back, and a `hello` that arrives in the instant after one is refused; a
  `sensitive` unit gets no priority, and `sensitive` quiets nothing: it only keeps Warden from
  lending the overdraft; two job files in different folders that leave out a service's `cwd`
  differ in it, so checkouts sharing a service by `version` are told of a difference.
- **The projects, by the review of draft 5:** wsl-project (ported), win32-project's tests, the
  docs repo's gates and page fit the spec; ide-project fits as one process with slots
  (`topics/fit-ide-project-flag.md`). The docs repo's IDE lanes (D1, D2, D4), vitest-project's vitest gate (Z1
  to Z3) and win32-project's build (V1) do not fit yet. The docs repo needs `services`.
- **Not chosen:** Warden's final language and its history store; how Drover is installed so that
  every session finds it (today: the repository as a submodule at a tag); which ninja each
  project builds with.
- **How this session worked, against the rule to orchestrate:** it built and probed by itself and
  used no agents after the two reviewers of 2026-11-29, but one on 2026-12-04, at the owner's
  word: an Opus agent reviewed the table "What works" against the code. The owner was told
  once and did not object; the rule stands. For draft 7 it was kept: three Opus agents, one
  for each design file (briefed to read only, in this repository only, with the reading
  tools), compared the text with the code and reported every difference with
  file and line, while the session read the design; the session then wrote the text. That
  division worked and took about six minutes of agents' time. The fix of release 0.4.2 the
  session made itself: one function. Release 0.5.0 too, after one question to the owner
  about its form.
- **How the session of the eight decisions worked** (2026-12-04, the second of that day):
  one point to a message, each with what is built, what weighs on it, the options and a
  recommendation; the owner answered each in a few words, twice against the
  recommendation. Each answer was written into `topics/owner-decisions.md` at once, with
  the options put and how the session read it. It read the code behind each point itself
  and used no agents, and built 0.5.1 itself: four small changes, six tests. To test a
  change of the budget under a job inside a test, give the test's Server a settings file
  (`server.settings_path`) and send `{"t": "reload"}`. A new scenario was shown to fail on
  the old dispatcher before it was kept.
- **Messages from the project sessions arrive in the middle of other work,** and the owner's
  answers can arrive in the middle of a turn. On 2026-12-04 "Your propositions are approved"
  came while a request of vitest-project's was being answered; the session took it to cover what it
  had listed as proposed, and not a recommendation the owner might not yet have seen. When
  what an approval covers is not certain, say how it was read and ask about the rest.
- **How draft 7 is laid out,** for whoever changes the design next: each of the three files
  begins with how to read it and a table of what is built; in the server and runner files a
  section begins with "As built", and what follows is the design; the protocol file marks
  each message built, built otherwise or not built. New design goes in as a draft 8, with
  its entry in each file's "What changed"; a change that only follows the code keeps the
  draft's number and updates the "As built" lines.
- **Other sessions write to this one,** and it to them, with the SendMessage tool: `wsl-project
  20` and `<session>` by name (`ListAgents` gives the names in force; an address copied from an
  old message goes stale when that session restarts). A "restarted" session is the owner's
  `/clear`, done when a session has used enough context; each session keeps resumption notes,
  so it has not lost its grip, but it has lost the earlier messages: write each message so
  that it stands on its own. This session is cleared the same way, and this file is its
  resumption note. What they report is their account, not a
  checked fact, and a tag, a setting or a restart they ask for still needs the owner's word
  here. The Warden on this machine is theirs too: check `status` for zero jobs before a stop,
  and ask the owner, who knows which sessions are running.
- **Traps for a session:**
  - A Python script passed to the shell in a here-document loses its backslashes, and Git Bash
    turns `\\.\pipe\x` into something else. Scripts that edit files were written with the Write
    tool into the scratchpad and then run; pipe names were given in PowerShell.
  - A job run inside a test's own process has the test's process as its Drover, so Warden never
    sees it exit.
  - `bin\warden.cmd --abort` on the usual pipe ends the owner's jobs. `--stop` lets them
    finish, and a routine run started while Warden is stopping waits until it has gone, starts a new one and runs under that.
  - A foreground `python -m warden` started inside a session dies with the app and uses no
    settings file; use `--background`.
  - A Warden that ran inside a test's own process leaves its pipe's name taken in that
    process, so a new Warden cannot open it; a test that needs the old one gone runs it as a
    process of its own.
  - A session cannot remove a folder at a drive's root (`D:\lt`): a safety check refuses it
    even at the owner's word, and the owner removes it.
  - The same loss of backslashes strikes a Python script in a Bash here-document that has
    `\\n` or a line ending in a backslash; write such a script with the Write tool.
- **Out of date in their wording, good for their facts:** `topics/design-review.md`, the two
  `topics/fit-*.md` files other than `fit-ide-project-flag.md`, `topics/plan-wsl-project.md`, and the
  early sections of `topics/warden-slice.md` where they say what is "not built" as of their date.
- **Changed outside this repository, at the owner's word:** a note in wsl-project's
  `CROSS-RESUME.md` (its commit `81586bbd`) and in the docs repo's `WIP.md` (its commit
  `f74ca533`), both of 2026-11-30; and `%LOCALAPPDATA%\Lanes`, which Warden writes.
- **Left behind in `%TEMP%`, harmless:** `%TEMP%\drover\` (a run's folder and logs when it runs
  alone), `%TEMP%\lanes\` (Warden's temporary root and its first log), `%TEMP%\drover-ninja-toy\`,
  `%TEMP%\envprobe\`, and the sessions' scratchpads with their edit and trial scripts.

**Commits here** are made at the owner's word, with concise one-line messages; the owner pushes,
and the session pushes nothing. A tag is made, moved or deleted only at the owner's word.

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
  here (Warden itself writes its temporary root, `C:\lt`); the projects above are only read, unless the owner says otherwise. The third was added
  on 2026-12-03 (owner: "You have my permission to access `%USERPROFILE%\AppData\Local\Lanes`
  as needed"). The Claude app is a Windows Store app, so a write there from a session lands in
  the app's own copy: start a process outside the app (through WMI, as `python -m warden
  --background` does) to write the real folder. Reading it from a session works.
- Details go in `topics/`, one subject per file; this file stays an introduction and an index.
- Favour concise one-line commit messages; commit at the owner's word.

## Topics

See [topics/README.md](topics/README.md) for the index. To resume, read in this order:
`topics/owner-decisions.md` (its first section lists what was reversed; its last entries are the
newest), `spec/README.md` and the two spec files, `python/README.md`, `topics/warden-slice.md`
(long; each cut has its own section, newest last) and `topics/services.md`,
`topics/dispatch-sim.md`, then the three design files (design-server sections 4, 5, 8, 12 and 13 first), the two reviews of
draft 6 if a rule's reason is wanted, `topics/cdr-summary.md` for draft 5's, and
`topics/inventory-synthesis.md` for the facts behind them.
