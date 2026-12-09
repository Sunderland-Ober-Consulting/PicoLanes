# Design: Warden, the job server

**Draft 7, 2026-12-04: draft 6 brought up to the code and to the owner's decisions since.
Approved by the owner on 2026-12-04 ("The draft is approved").** "How to read this draft", below, says what that means. It rests on the owner's decisions in `CLAUDE.md` and on
[inventory-synthesis.md](inventory-synthesis.md). Jobs reach Warden through the shared runner, Drover
([design-runner.md](design-runner.md)); the messages are in [design-protocol.md](design-protocol.md); the
machine's facts are in [environment-probes.md](environment-probes.md) and what exists elsewhere in
[prior-art.md](prior-art.md).

Draft 2 answered an adversarial review ([design-review.md](design-review.md)) and three paper trials
([plan-wsl-project.md](plan-wsl-project.md), [fit-ide-project-win32-project.md](fit-ide-project-win32-project.md),
[fit-docs-vitest-project-page.md](fit-docs-vitest-project-page.md)). Draft 3 follows two decisions of the owner's on
2026-11-28 that make the whole thing smaller: Warden decides each unit's start, and a job needs Warden.
Draft 5 follows the decisions made since about what a project writes against, which is now specified in
[../spec/](../spec/README.md); `spec/` is right wherever this file differs. Draft 6 answers the critical
design review of draft 5 ([cdr-summary.md](cdr-summary.md)) where it bears on Warden: sections 4, 5
("Waiting") and 8 are rewritten, and section 12a lists six questions for the owner that the rewrite
raises, all of them answered on 2026-11-29. The draft was then reviewed
([cdr6-review.md](cdr6-review.md): 3 blockers, 7 major and 5 minor findings) and revised for every
finding the same day. A second review ([cdr6-review-2.md](cdr6-review-2.md): no blocker, 8 major
and 7 minor findings) found faults in the revision. The dispatch rules were then written as code and
both reviews' scenarios run through it ([dispatch-sim.md](dispatch-sim.md)); sections 4 and 5 say
what that code does. Section 13 lists what changed.

## How to read this draft

Draft 6 was written when no Warden existed. Since 2026-11-30 a prototype has been built in cuts
([warden-slice.md](warden-slice.md), [services.md](services.md)) and is in daily use, and the
owner has decided several things that draft 6 has otherwise (the entries of 2026-11-30 to
2026-12-04 in [owner-decisions.md](owner-decisions.md)). Draft 7 adds no design. It does three
things:

- **Where a decision or the code went another way, the text now says that**, and names what
  draft 6 had.
- **Each section begins with a line "As built"**, which says what of it exists. The text under
  it is the design; where nothing is built it is draft 6's, unchanged.
- **What the comparison with the code turned up** and nobody has decided is listed in section
  12c.

Where this text and the code differ, the code is what was tried: `python/warden/dispatch.py`
(the rules), `python/warden/server.py` and `services.py`, and `python/drover/run.py`.

| Section | As built |
|---|---|
| 1. What it is | Lanes, named resources, services, temporary folders. Not: desktops, the account, the history |
| 3. Parts | Warden and Drover. Not: Lookout. Warden is started by the first run that needs it, not at logon |
| 4.1 Offer, go, end | Built, but for process starts, desktops and ports |
| 4.2 The budget | Built, but for learned weights |
| 4.3 One order | Built as written, with a step before it for a job of fixed width |
| 4.4 Wide units, overdraft | Built |
| 4.5 A ninja build | Built, with three differences in the runner |
| 4.6 Unit size | Not built: nothing groups or orders by history |
| 4.7 Pause, drain, waiting | Drain is built (`warden --stop`), and the wait clock since release 0.7.0. Not: pause |
| 5. Named resources | Built: scopes, counts, turns, stops, a job's own needs. Since release 0.8.0: `stuck`, `unstuck` and the cycle check, for what a job holds for its run. Since release 0.11.0: `system-load`, a resource of Warden's own that raises the lanes and keeps the free ones in busywork (`system-load.md`). Not: Warden's own list, `wanted`, what a Droverish process `holds` |
| 5a. Services | Built another way: Warden starts them. Tried on a stand-in and on the LLVM cache server. Since release 0.10.0 a service may hold lanes, which count while a unit that uses it runs (`services.md`) |
| 5b. Desktops, temporary folders | The job's folder is Warden's. Not: desktops, ports |
| 6. Progress, the account | Not built; `drover status` shows what Warden knows |
| 7. History, limits | No history. Limits are Drover's and built: wall time, and CPU time on Windows |
| 8.1 Warden absent or lost | A run starts one; a broken pipe ends the job; a silent Warden is waited out by Drover; Warden's sends are off its loop, and a client that does not read is shown and then closed. Not: Warden's clocks that leave out a gap, its priority, the list of who must be gone |
| 8.2 A Drover dies or hangs | Built on Windows, with Drover's watchdog and Warden's end of a Drover that pinged and sends nothing (both since release 0.7.4). Not: inside WSL |
| 8.4 The session gives up | `drover status`. Not: `drover wait`, the expected duration |
| 8.5 No Warden on purpose | Built: `--alone` |
| 10. Lookout | Not built |

## 1. What it is

One long-lived process per user on the machine. Every build and test run that takes part is executed by a
Drover, which connects to Warden and stays connected for as long as the run lasts. Warden:

1. says **when each unit may start**, so that the units running at any moment fit a machine-wide **budget**
   of lanes (one lane is one logical processor's worth of work);
2. grants **named resources** with that same decision: exclusive ones such as the Afd device, shared ones,
   counted ones;
3. starts the **services** a job declares, shares them among jobs, and ends them (section 5a);
4. brokers **temporary directories**, and takes them back when the job is over; **desktops**
   too, which are not built;
5. receives a full **account** of what ran, from every job, and shows all jobs in one window
   (not built);
6. keeps a **history** of jobs, units and test cases, and uses it to predict and to order (not
   built).

**What it starts and what it ends.** It starts nothing but services (owner, 2026-12-02: "Yes,
reverse it for services only"; until then it started nothing at all) and, by way of a run that
finds none, the next Warden. It never starts, ends or suspends a job's units. It ends three
things: a service, when the last job using it is over and its hold-on time has passed, or when
Warden itself ends; a Drover that has lost its connection and does not exit (section 8.2; owner,
2026-11-29: "Yes, after a grace"); and, at `--abort`, itself. A process that does not take part
is not constrained, which is why the budget is smaller than the machine.

**A job needs Warden** (owner, 2026-11-28: "We write Warden, we use Warden, if it stalls we debug it and fix
it"). There is no fallback to running without it. This is a developer's machine, not a data
centre. Two things have been added to that since, both for special circumstances only (owner,
2026-12-02): a run may ask Warden for a block of exactly N lanes (`--width N`, section 4.3), and
a run may be told never to look for Warden (`--alone`, section 8.5). No routine build or test
uses either.

## 2. Terms

- **Job**: one run of one job file by one Drover. One job has one connection to Warden, held for its
  life: its **lease**. Nothing else is a job: a tool with a runner of its own, such as vitest, takes part
  only as a process under Drover (owner, 2026-11-28).
- **Unit**: a piece of work that Drover starts on Warden's word. It has a stable name, a **weight** (how
  many lanes it occupies while running; 1 unless said otherwise) and the resources it needs. Its full
  name is `namespace/name`; the namespace is by default its process's name (owner, 2026-11-28).
- **Case**: one test case, the smallest thing accounted for. A unit contains one case or many.
- **Lane**: one logical processor's worth of work. A lane is in use exactly while a grant of Warden's
  is open (section 4.1). The one exception is a job of fixed width, whose whole block counts as
  in use from the moment it is granted to the job's end.
- **Budget**: the lanes that may be in use at once. Default 12 of the 16 logical processors (owner,
  2026-11-27). It is `budget` in Warden's settings file and changes when the file is read again
  (section 3); the window is to change it too.

## 3. Parts, and where Warden runs

| Part | What it is |
|---|---|
| Warden | One process: the dispatcher, the brokers, the account and the history. Built as a prototype in Python (`python/warden/`; owner, 2026-11-30: "Yes, Python"): the dispatcher, named resources, services, temporary folders, a log and a settings file. Its final language is not chosen |
| Lookout | The stay-on-top window: a separate program that connects like a client and subscribes to Warden's state. Warden runs with it closed. Not built; `python -m drover status --watch` stands in |
| Drover | The shared runner, one per job: a Python package ([design-runner.md](design-runner.md)) |

**Starting, and staying up.** Draft 6 had Warden started at logon by a scheduled task (owner,
2026-11-27) and never by a client. That is reversed.
- **A routine run that finds no Warden starts one** in the background and runs under it (owner,
  2026-12-02: "Option 2, with the settings file"). Warden is not started at logon: the first run
  after the machine starts brings it up.
- **It is started outside the Claude app**, through WMI, with no window (`python -m warden
  --background`, `bin\warden.cmd --background`). A process started from a session in the
  ordinary way cannot leave the app's job and dies with the app (measured); one started through
  WMI is outside it. A Warden started in a session's foreground says that it will end with the
  app.
- **Only one Warden.** A second one asks whether one is listening, says which, and exits with
  code 0.
- **Upgrades happen when it is quiet.** `warden --stop` sends `drain`: Warden takes no new job,
  lets the jobs it has finish, then exits, and the command waits for that (owner, 2026-12-04). A
  run that meets a stopping Warden waits until it has gone and starts the next. `warden --abort`
  ends Warden and every job under it at once. A change to Warden's code reaches a running Warden
  only by a stop and a start.

**Its settings, and where it keeps things** (owner, 2026-12-02: "Option 3, temp folders stay
under `%TEMP%\lanes`").
- `%LOCALAPPDATA%\Lanes\warden.json` has `budget`, `grace` and `temp`. Warden reads it at its
  start and on `warden --reload` (owner: "Read the file at start and upon an explicit request to
  reload"). A file that cannot be used starts no Warden. The budget and the grace change at
  once; `temp` at the next start.
- `warden.log` is beside it: every line Warden says, a `CRASHED` with the traceback when Warden
  ends by an exception, a `FAULT` when one job's connection was ended. Services' output is in
  `services\` there. The history is to go there too.
- The temporary root is `%TEMP%\lanes\<the pipe's name>` unless `temp` names another (section
  5b).
- A Warden on a pipe of its own (tests and trials: `--pipe`, `WARDEN_PIPE`) uses no settings
  file, and takes `--budget`, `--grace` and `--temp`.

**Reaching it** (measured on 2026-11-27):
- **A Windows named pipe**, `\\.\pipe\warden.<user>`. It connects across the app's boundary in both
  directions, is the fastest of the three transports tried (26 µs round trip), needs no port, and gives
  Warden the client's process id. A killed client's connection breaks at once.
- **Files.** What a process inside the app writes under `%LOCALAPPDATA%` lands in the app's own
  copy, and reading a file that exists outside works from inside (measured, 2026-12-02). So a
  session can read Warden's settings and log and cannot change them, which suits the rule that
  the settings are the owner's. How Warden and Drover are installed is not chosen: today both
  run from this repository's checkout, or from a project's submodule of it at a tag.
- **WSL.** Warden's budget covers the virtual machine too: WSL sees all 16 logical processors, so work
  there uses the same cores. A Linux process cannot connect to a Windows server here (NAT mode; mirrored
  networking needs Windows 11). Built: a Windows Drover starts each WSL process through `wsl.exe`
  and offers its units like any others. Not built: a Drover inside WSL that reaches Warden
  through a relay (design-runner sections 7 and 7a); a job started inside WSL runs alone.

## 4. Dispatch

Draft 5 gave five rules that each decided a `go` and never said which won, and an account of lanes that
did not close (`cdr-allocation.md`, `cdr-failures.md` F1). This section is rewritten as one order, and
every lane has a stated beginning and end. Where the rewrite changed something the owner had decided
or seen, it was put as a question (section 12a); the answers are marked in the text with their date.
The section was then reviewed twice ([cdr6-review.md](cdr6-review.md), R1 to R15;
[cdr6-review-2.md](cdr6-review-2.md), T1 to T15) and revised each time; section 13 says what each
finding changed.

**Sections 4.1 to 4.5 and the waiting rules of section 5 are also code**:
`python/warden/dispatch.py`, which decides and does nothing else. Warden runs it, and the
simulator (`sim/world.py`, which feeds it jobs made of numbers) runs the same file: twenty-five
scenarios, twenty from the reviews and five for a job of fixed width, run as tests
([dispatch-sim.md](dispatch-sim.md)). Where this text and that code differ, the code is what was
tried. Process starts, what a process holds, `wanted`, the cycle check, the wait clock and
everything in section 8 are not in it. Since 2026-12-02 it has run wsl-project's jobs daily.

**Every figure in this section is the designer's guess** but the budget and the allowance: 5 s,
10 s, 30 s, 60 s, 2 minutes, 30 minutes, 2 lanes. Section 4.8 lists them. They were meant as
settings; only the budget and the grace are. None has been tuned.

### 4.1 Offer, go, and the end of a grant

**As built:** units, plain processes, tools with a width and a ninja build's tokens are offered
and granted as written here. The start of a process or a copy is not: a copy of a Droverish
process starts unasked, idles until a unit is named to it, and its loading is not counted. So
there is no `up` and no `gone`, and no desktop or port in a grant. A job that ends in good order
says `bye`.

- **Drover keeps the job's queue.** It knows the job file, the units its processes listed, the
  dependencies, the retries and the results (design-runner sections 4 and 5).
- **It offers Warden what could start this instant**, in the order it would like: a unit whose
  dependencies have ended and whose process has a copy with room for it; the start of a process or of a
  further copy; a token for a ninja build. It never has more units of one process on offer than that
  process's copies have room for.
- **Every offer has a number**, which the `go` and the end of the grant repeat. A unit that is offered a
  second time (a retry, a second run, an offer withdrawn and made again) is a new offer, so neither
  side can mistake which one a `go` answers.
- **Warden answers `go`: a grant.** A grant is lanes (the weight), and with them the named resources, the
  desktop and the port that were asked for. The lanes are counted from the moment `go` is sent.
- **Every grant ends in exactly one of three ways**, and Warden counts its lanes until then:
  1. **`done`**: the unit ran. Its lanes and resources are free, and it enters the account.
  2. **`void`**: nothing ran, or what ran does not count. Its lanes and resources are free, and nothing
     enters the history. It carries a reason.
  3. **The job's end**: the connection is closed and Drover's process is gone (section 8.2).
- **Drover starts a granted unit at once, or voids it at once.** The cases for `void`, all ordinary: a
  `withdraw` crossed the `go`; the copy the unit was to run in has just died; the process could not be
  started; the build a token was for has ended; a unit was cut short because its process was ended for
  a neighbour's limit, and will be offered again.
- **A `void` undoes the `go`.** What the `go` charged to the job's allowance is given back, the job's
  turn for a resource is as it was, and so is its place in the order of step 4. The one exception is a
  unit that was cut short: it ran, and is charged for the time it ran.

| Grant | Its lanes are counted | What else it carries, and until when |
|---|---|---|
| A unit | from `go` to `done` or `void` | the unit's resources, for the same time |
| A plain process | the same: it is one unit | the same, and what it `holds` |
| The start of a process or copy | from `go` to `up` (it has listed), `void`, or `gone` if it exits first | what the process `holds`, its desktop and port, until `gone` |
| A tool that takes a width once | from `go`, with the width given, to `done` or `void` | |
| A token of a ninja build | from `go` until Drover has the token back and says `done`, or `void` | |

A lane is in use exactly while a grant is open. A copy that has listed and has no unit holds no lane, and
keeps what its process holds.

**A start has a limit of its own.** A process that is granted its start and never lists would hold its
lane, its `holds` and its desktop with no clock running (F13). Drover ends a start that has not listed
within 120 s, and says `gone`. (Built without the grant: a copy that prints no list within 120 s
is ended, and that is an error for its process.)

**Nothing is interrupted**, with one exception: a ninja build's tokens, which exist to be asked back
(4.5). A unit that is running stays where it is, so a job picks up lanes only as fast as units end, which
is why units must be small.

### 4.2 What the budget counts

**As built:** the count, the refusal of what cannot fit, and a lowered budget are built. Learned
weights are not (there is no history): a weight is what the offer declares. Since release
0.5.1 Drover is told of a changed budget. Nothing shows "over budget" but the figures in
`status`.

- **In use** is the weights of all open grants, plus lanes kept for a wide unit (4.4). (In the
  code: the open grants of every sharing job and the whole block of every job of fixed width.
  Lanes kept for a wide unit stand free in the count and are its job's in the order of 4.3.)
- **A weight** is what the offer declares, 1 if it declares nothing. History corrects it upwards only: a
  learned weight is the unit's CPU time over its wall time in runs made within the budget, rounded up,
  and is never below 1 and never below what was declared. A unit whose work is done elsewhere (a
  `wsl.exe` wrapper, a unit served by the LLVM cache server) would otherwise learn a weight near zero.
  A unit that uses many threads in bursts is still averaged down; only its declaration says otherwise.
- **A weight above the budget is refused at the offer**, with `no` and the reason; so is a least width
  above it. A unit already on offer when the budget is lowered below its weight is not refused: it
  waits, the window and Drover's console say why, and it starts when the budget allows it. A
  `--width N` above the budget is refused at `hello`, and the run exits with code 2.
  (Since release 0.5.1, owner, 2026-12-04: the refusal goes by the largest budget in force
  since the job's `welcome`, so a unit offered after the budget was lowered under its job
  waits as well, "Yes, it waits"; a unit wider than its job's block is refused, "Yes,
  refuse it"; and no lanes are kept (4.4) for a unit that could not start with every lane
  free, which is the session's addition.)
- **A lowered budget takes effect as grants end**, and at once for a ninja build, whose tokens are asked
  back (4.5). The window shows "over budget" and for about how long. Drover is told the new budget
  (built in release 0.5.1, owner, 2026-12-04, "Yes, tell them": the `budget` message, sent
  on a reload that changes it; a job of fixed width is not told and keeps its block).
  The budget is lowered and raised by the settings file and `warden --reload`.
- **Not counted, and said here so that nobody is surprised:**
  - vitest's forks load before the gate. Until the plug-in gates the creation of a fork, a vitest
    process is offered as a tool with a width, not as units (`cdr-fit-vitest-project-page.md`, Z7);
  - a link with code generation threads uses several processors on one token;
  - whatever does not take part.
- **ide-project's suite cannot be wrapped whole.** It runs 15 threads and has no argument that takes a
  width, and 15 is above the budget. It takes part as one process with slots
  ([fit-ide-project-flag.md](fit-ide-project-flag.md)) or not at all.

### 4.3 Who gets a free lane: one order

**As built:** steps 1 to 5 as written, in `dispatch.py`. Before them comes a step for a job of
fixed width, which draft 6 did not have ("A job of fixed width", at the end of this section).
Warden runs the order when messages have arrived and at least four times a second.

Three words are used below with one meaning each.

- A unit is **ready** when it is on offer, its job is not paused, and every resource it needs is there
  and no stop is in force against it (section 5). Whether a lane is free does not enter into it, and
  neither does whose turn it is: the turn only chooses among ready units at step 2.
- A unit is **startable** when it is ready and its weight fits the free lanes.
- **An even share** is what the jobs that can use more have to divide: the budget, less the lanes in
  use by jobs that have no ready unit, divided by the number of jobs that have one, rounded up. A job
  that waits on a full machine has a ready unit and counts. A job that runs one long unit and has
  nothing else counts for its one lane and no more (T5). A running ninja build counts as having a
  ready unit: it can always be offered another lane.

Dispatch runs whenever a grant ends, an offer arrives, a resource comes free, a setting changes, or one
of this section's times runs out (T11). Before
its first step after any pause of its own, Warden reads everything that waits from every client. It
takes the steps below in order and starts again from the top after every `go`, until no step grants.

1. **A lane kept for a wide unit goes to that unit** (4.4). While lanes are kept, steps 2 to 4 grant
   only what 4.4 lets through.
2. **A place that has come free goes to a unit that was held up for it.** This step is narrow:
   - it applies to a request for a place, never to a shared request;
   - it applies to a unit that was passed over at an earlier dispatch because that place was taken;
   - it grants one unit for each place that has come free, to the job whose turn it is (section 5),
     if that unit is startable.

   An exclusive resource is the scarcer thing: an `afd` that stands free while its next user waits for
   a lane lengthens the longest chain of a batch. The lane is usually the one the last holder has just
   given up. It counts for the job like any other, and step 4 then serves the jobs with fewer first.
3. **Small first.** A job that is within its allowance and has fewer lanes in use than an even share
   is served next. Among several, the one with the fewest lanes in use, then the one that came first.
4. **Fair share.** The job with the fewest lanes in use that has a startable unit; among equals, the
   one whose last `go` is oldest.
5. **Within the job**, the first startable unit in the order Drover offered. A unit that is not
   startable is passed over and does not hold up the ones behind it.

A job with nothing startable is skipped, so a share that a job cannot use goes to the others without any
further rule. A unit that names a resource and was never held up for it, or asks for it shared, goes
through steps 3 and 4 like any other.

**Lanes are shared among jobs** (owner, 2026-11-29: "Keep by job"). Draft 6 first proposed to share
among checkouts, since a session that runs its build, its tests and a lint pass as three jobs has three
shares and three allowances (A7). The owner kept the rule as decided. The weakness stands and is known;
the window shows each job's checkout, so it can be seen when it happens.

**The allowance** (owner, 2026-11-28: "small first"; tightened 2026-11-29, "Yes, tighten it", after the
review showed a newcomer with long units taking all 12 lanes for a minute, A3):
- Each job has 30 lane-seconds, once.
- A `go` charges it with the unit's expected time times its weight when that is known, and the charge is
  corrected at `done`. A unit with no expected time is charged as it runs. So a job whose first units are
  long leaves the class with its first `go`, and a targeted test of a few seconds stays in it.
- Being within it gives first service only up to an even share. A newcomer cannot take the machine.
- A ninja build's tokens are not charged to it.

**A job of fixed width** (owner, 2026-12-02: "Option 2 is fine"; built that day, and approved
as built on 2026-12-03 and 2026-12-04). A run outside Warden is outside its account: on
2026-12-02 a reproducer ran alone on 10 processors and the budget had to be lowered by hand.
`python -m drover run JOBFILE --width N` keeps such a run inside the account. It is for special
circumstances only; no project needs it.

- **Step 0, before the others.** The job asks for a block of N lanes in its `hello`. Warden
  grants the block whole when N lanes are free, and tells the job (`block`).
- **While a block waits, no other job is granted a lane**, with no limit of time. What runs
  ends, and the block gets in; a block of 10 beside ten-minute units waits ten minutes, and the
  other jobs' queues stand still meanwhile. The kinder rule for a wide unit (4.4) was not taken:
  such a run is asked for by hand and should not be the one to starve.
- **The N lanes are in use from the grant to the job's end**, whether its units use them or
  not. They are not lent.
- **Inside its block** the job's units start on Warden's `go` as always, in the job's own
  order, so named resources, wide units and a build's tokens work as in any job. The job has no
  allowance and no share, and takes no part in the even share of the others, who divide what
  the blocks leave.
- **It takes a free place in a named resource without waiting its turn** among the jobs held up
  for it. Stops are respected.
- **Two blocks that do not fit together** run one after the other, the older first.
- **A width above the budget is refused**, not cut to the budget.

### 4.4 Wide units, tools with a width, and the overdraft

**As built:** all of it, in `dispatch.py`, but what the window was to show. Two details differ
and are marked. Where the text leaves a unit to its job's wait limit, there is none (4.7): it
waits.

- **A unit with a weight above one starts when that many lanes are free.** There is one rule, and no
  test of what a job's share "will ever be".
- **Lanes are kept for it once it has waited.** When a wide unit has been the first ready unit of its
  job for 5 s, Warden keeps for it the lanes that come free on the machine, until it fits. The lanes
  kept count as its job's.
  - **One at a time.** Only one unit on the machine has lanes kept for it: the one that has waited
    longest. Two jobs cannot each keep half of what both need.
  - **For 30 s at most.** If the unit does not fit by then, the keeping lapses and the lanes go back to
    the ordinary order. Lanes are then kept for no unit on the machine for as long as they were kept:
    the pause is the machine's, not the unit's, or two wide units would take turns (T2). So the
    machine is held for wide units at most half the time, and a wide unit
    that cannot fit beside long units is shown as such: "lifecycle (10 lanes) does not fit beside
    petest, k32state". Its job's wait limit (4.7) is what ends it, and the remedy is in the job file.
  - **It lapses at once** when the unit stops being ready: its job is paused, the unit is withdrawn, a
    resource it needs is taken.
  - **Short units are let through, until enough is kept.** While lanes are kept, steps 2 to 4 still
    grant a unit of weight 1 whose expected time is known and is at most 2 s, on a kept lane. A lane
    lent this way is still kept. Once the lanes kept, lent or not, are as many as the unit needs,
    nothing more is lent, and the unit starts when the lent ones are back, 2 s later at most. Without
    that bound every kept lane was lent again at once and nothing was ever kept (T1).
  - **Builds give way.** While lanes are kept and some are missing, the level of every other job's
    ninja build is lowered by that many tokens, whatever its share (4.5).
  - The window shows it: "keeping 7 lanes for ide-project:tests lifecycle (10), 12 s left".
- **A tool that takes its width once** is offered with a least and a most. The width it should have is
  an even share less the lanes its job already has in use, raised to the least and cut to the most:
  the share is the job's, not the tool's (T6). It is treated as a wide unit of that weight:
  it starts when that many lanes are free, and lanes are kept for it by the rule above. If the keeping
  lapses, it starts with what is free, if that is at least its least. When it starts it also gets the
  free lanes that no other job has a ready unit for, up to its most (the code has no rule of its
  own for this: it comes, as far as it does, from the even share, which counts only jobs that can
  use more). The lanes are the tool's until it
  ends. A first version gave it only what was free at the instant of its `go`, which on a machine of
  small units is one lane for its whole run (R6).
- **The overdraft** is 2 lanes for the whole machine, out of the 4 processors of headroom. It is spent
  in two cases only:
  1. a job within its allowance whose first unit, of weight 1, has waited 5 s for a lane: one lane.
     Not while lanes are kept for a wide unit. (In the code: a job with no lane in use, whose
     first ready unit has been on offer for 5 s);
  2. a wide unit for which lanes are kept, when the overdraft covers what is still missing. Its `go`
     is the spending.

  While more lanes are in use than the budget, nothing is granted, so the overdraft is repaid from the
  next lanes that free. None is spent while a `sensitive` unit runs.
- **A process that runs several units at once** (slots) needs nothing here: each of its units has its
  own grant.

### 4.5 A ninja build

**As built:** all of it, on Windows. Built into the runner alone and tried on a toy build on
2026-11-29 ([ninja-toy.md](ninja-toy.md)); carried over to Warden on 2026-12-01 and tried across
the pipe with a stand-in and with ninja 1.13.2 ([warden-slice.md](warden-slice.md), the second
cut). wsl-project's builds run this way, by that project's account. Three things in the runner
are not in this text's rules, and are listed after them.

- **The build is one unit of weight 1**, the slot ninja always has.
- **Each further lane is a token.** While the build runs, Drover offers tokens, at most the budget less
  one. A token's `go` lets Drover put one token into the build's semaphore; the lane is the job's like
  any other, and is counted until Drover has the token back in its hands and says `done`.
- **The first tokens come with the build's own `go`** (since release 0.9.3). Drover
  offers them with the build's unit, Warden grants what the order allows in the pass that
  grants the unit and names them in its `go`, and Drover puts them into the semaphore before
  it starts ninja. Before, Drover started ninja and then offered them, and under load ninja
  looked before the grants were in (`ninja-build-flake.md`; design-protocol 2, `with`).
- **Between the builds of one job the share is Drover's to even** (since release 0.9.5;
  `following-width.md` sections 13 to 15). Warden grants each token by its one order and
  knows nothing of it: Drover asks the larger build for a token and keeps it from
  offering, and the token that comes back is granted to the smaller build's offer.
- **Warden tells each build two things**, in one message, and says them again only when they change.
  This is the only place it asks anything back. An earlier form of this section sent orders
  (`spare`, and `yield` with a count); orders sent on a condition that lasts pile up, cross each
  other and outlive their reason (T4), and in the simulator one of them was sent 857 times in 20 s.
  - **A level**: the most tokens the build may have out. Drover takes back, without waiting, what
    lies in the semaphore above it, and waits on the semaphore for the rest; each comes when an edge
    ends. Warden grants no token above it. The level is:
    - an even share, less the lanes the job has in use that are not this build's tokens;
    - nothing while the job is paused, so that a paused build narrows to one lane;
    - lower by the excess while more lanes are in use than the budget;
    - lower by what is missing while lanes are kept for another job's wide unit (4.4).

    **For a job with two builds or more** (since release 0.11.1;
    `following-width.md` section 20) these are counted for the job: what its builds may
    have out between them is its share less the lanes its units hold, lowered as above.
    While they have less, each build's level is that less the others' tokens. While they
    have more, the levels are cut from the largest build, one lane at a time, so that
    each build is cut once and what is left is as even as it can be. No token is granted
    that would bring the job above that count. For one build this is the level above.
  - **A level that has risen is said before the grants of a pass**, and the others after
    them (since release 0.11.1). A token that the rise allows is then
    granted in that pass, and Drover has the level before the token.
  - **Whether lanes are wanted**: some job has a ready unit and no lane for it. While that is so,
    Drover gives back each token that ninja has passed over: one that lay in the semaphore while
    ninja started what it could at an edge's end, and was left there. A token that has only just
    been put in is not such a token; taking those back kept a build beside any queue at one lane
    (T3). When lanes begin to be wanted, Warden also drops the build's token offers that it has
    not granted.
- **Drover's offers follow the build's use**, read from the status line, which is all it sees of
  ninja:
  - at the build's start it offers the budget less one, since ninja looks at the semaphore then;
  - at a status line, if every token that is out is in use, it has as many again on offer, and one;
  - at a status line, if a token lies unused, it withdraws the offers that stand. A token granted
    as a link begins would otherwise lie unseen until the link ends.

  So a build that can use more doubles at each edge's end up to its level, and a build in a link
  holds one lane. In the simulator a build at 12 lanes was at 6 beside a new job within one edge's
  length, and one coming out of a 20 s link beside a queue was back at its share in about 3 s.
  The status line counts the edge that has just finished as running (measured).
- **The width changes only when an edge ends, both ways** (measured). A long link keeps its lane.
- **A ninja that ignores the jobserver is ended** (owner, 2026-11-29: "Yes, end it"): one older than
  1.13, or one a wrapper gives `-j`. Draft 6 ended it at its first status line. Since release
  0.2.0 it is ended when a status line shows two or more edges running and ninja has not printed
  `ninja: Jobserver mode detected`, with exit code 2; one edge at a time is let through, since a
  pass that regenerates the manifest prints status lines before the announcement (C27, found by
  wsl-project's port). By then an old ninja has started
  as many edges as it likes, 18 on this machine (measured); they run until the first of them ends.
- **Inside a block** (4.3) a build's level is what the block has left beside the job's units,
  and nothing until the block is granted. A block that waits lowers every other build's level by
  what it lacks.
- When the build ends, Drover says `done` for every token still out, withdraws its token offers, and
  says `void` for a `go` that comes after.
- **Not measured:** whether ninja puts a token back into the semaphore between two edges and takes it
  again. If it does, a token in use could be taken for one it had passed over.

**In the runner, and not in the rules above** (approved with the cut, 2026-12-02):

- **"Passed over" is counted, not seen.** Drover cannot look into the semaphore; it reckons from
  two status lines, one line later than the simulator, which knows.
- **A build that prints nothing for half a second** is in long edges. If lanes are wanted then,
  Drover takes every token out of the semaphore, counts them, and puts back those granted since
  the last line. It is what frees the lanes of a build in a link.
- **Units first inside one job.** The rules share among jobs and say nothing of a build and
  units in one job. While its own units wait for lanes and nothing else, Drover offers its
  builds no token and asks them for theirs.

### 4.6 How small a unit should be

**As built:** nothing. Drover does not group cases, has no target, gives a unit to the copy
with the fewest running and not to the one that ran its neighbour, and offers plain processes
first and then units in the order listed. `python -m drover try` notes a unit shorter than two
ticks. The rest waits for history.

The owner (2026-11-28): "At the very least, a unit should not take less than say 1-2 Windows ticks. Anything
less would be IMHO counterproductive. It would require incessant switching of processes that run on a any
given core, since each tiny unit could live on a different process, and this would churn caches etc. When a
unit takes 2 ticks or longer, it is reasonable for it to stay on a CPU for its duration."

- **Floor:** a unit is expected to run for at least two Windows clock ticks (about 31 ms). Drover groups
  smaller cases into one unit; the account is still kept per case.
- **Target:** higher than the floor: a few hundred milliseconds is the designer's guess, to be tuned on
  real runs. It is a setting.
- **Ceiling:** none is enforced, but every unit over about 30 s is worth splitting, since nothing can be
  rebalanced while it runs.
- Drover gives a worker's next unit to that same worker when it can, so related units stay on one process.
- **Order within a job.** Drover offers units with no recorded or expected time first, in the order they
  were listed, then the longest chains first.

### 4.7 Pause, drain and waiting

**As built:** drain, as `warden --stop`, and since release 0.7.0 the wait clock, in Drover: it
starts at `hello` (or, alone, at the job's start), runs while no unit of the job runs, and is
set back by a unit that starts; past `limits.wait`, or 30 minutes, the job is ended with exit
code 4, saying what it waited for and who held it; about a minute into a wait Drover says the
same once. It holds for a run alone too (owner, 2026-12-04: "Yes, alone too"). The 30 minutes
of a job that names no limit leave out the time it waits for lanes alone (owner, 2026-12-04:
"Let's go for option 1"; since release 0.7.3); a limit the job file names covers it. Warden tells a
welcomed job what it waits for (`waiting`). Not built: the clock standing still while Warden
is silent or while the holder is paused, neither of which exists. There is no pause: the
rules have one and no message reaches it. Before 0.7.0 a job that waited, for a lane, a
resource, a block or its `welcome`, waited without limit. One run
of wsl-project's took 19,813 s on 2026-12-02 for a reason not known, and nothing would have
ended it.

- **A paused job gets no `go`.** Its running units run on, and it keeps everything it holds, but for a
  ninja build's tokens, which are asked back (4.5). The window shows the lanes it still uses and the
  jobs that wait for something it holds. After 2 minutes of pause Warden tells its Drover to close idle
  copies, which gives back what those processes hold.
- **Drain** refuses every `hello` not yet answered with `welcome`, lets the welcomed jobs finish, ends
  the hold-on periods of services, and then exits. The window shows what it is waiting for: a paused job
  holds a drain up, and says so. (Built otherwise: a job that was waiting for its `welcome` when
  the drain began is let in and seen out; only a new `hello` is refused, and Drover asks first
  and waits for the next Warden. Services end when Warden exits. `status` says that Warden is
  stopping. A drain cannot be taken back.)
- **A job that waits has a clock of its own.** Draft 5 had no clock running on a job with nothing
  running, so a job that could never be served waited for ever in silence (A4).
  - The wait clock runs while the job has no grant open. It does not run while the job is paused,
    while Warden is silent (section 8.1), or while what the job waits for is held by a paused job
    (T9): none of these is the job's waiting.
  - A `go` that was used sets it back to zero. One that was voided does not.
  - When it passes the job's wait limit, Drover says what it was waiting for and who held it, and exits
    with a code of its own. The limit is `limits.wait` in the job file, a proposed addition to the
    spec, and 30 minutes otherwise: waiting behind another worktree's batch of 20 minutes is ordinary
    and must not end a job. A third batch behind two would still be ended; it is a setting.
  - A job that would sooner be refused than wait says so with `wait: false`, as before.

### 4.8 The settings of this section

| Setting | Value | Where | As built |
|---|---|---|---|
| The budget | 12 lanes (owner, 2026-11-27) | 4.2 | `budget` in the settings file |
| The allowance | 30 lane-seconds for each job (owner, 2026-11-28) | 4.3 | In `dispatch.py` |
| A wide unit waits before lanes are kept for it | 5 s | 4.4 | In `dispatch.py` |
| Lanes are kept for | 30 s at most | 4.4 | In `dispatch.py` |
| A unit let through while lanes are kept | expected time of 2 s at most | 4.4 | In `dispatch.py` |
| The overdraft | 2 lanes; after 5 s of waiting | 4.4 | In `dispatch.py` |
| A start must have listed within | 120 s | 4.1 | In Drover, for a copy's list |
| Idle copies of a paused job are closed after | 2 minutes | 4.7 | Not built |
| The wait limit | 30 minutes, a wait for lanes alone left out | 4.7 | In Drover, `WAIT_LIMIT`; `limits.wait` in a job file, which covers every wait |
| A unit needing several resources waits before it stops them | 10 s | 5 | In `dispatch.py` |
| A stop is lifted while another resource it needs is held for more than | 60 s | 5 | In `dispatch.py` |
| A copy without a unit is closed, once wanted, after | 30 s | 5 | Not built |
| A Drover pings every | 5 s | 8.1 | In Drover, `PING_EVERY` |
| A Drover says Warden is silent after | 10 s; it ends its job after 5 minutes | 8.1 | In Drover, `SILENT_SAY` and `SILENT_END` |
| A gap in a clock that restarts what it was timing | 2 s | 8.1 | In Drover, `CLOCK_GAP`. Not built in Warden |
| A Drover that does not read is shown after | 60 s, and closed after 60 s more | 8.1 | In `server.py`, `NOT_READING` and `NOT_READING_CLOSE` |
| The grace before Warden ends a Drover | 30 s (owner, 2026-11-29) | 8.1, 8.2 | `grace` in the settings file |
| Warden ends a Drover that pinged and sends nothing after | 5 minutes (owner, 2026-12-04); it is shown after 60 s | 8.2 | `silence` in the settings file, `null` for never; `SILENCE_SHOWN` in `server.py` |
| A gap in Warden's clock that is left out of every silence | 5 s | 8.2 | In `server.py`, `CLOCK_GAP` |
| A step of ending a job may take | 15 s; removing the job's folder 60 s | 8.2 | In Drover, `END_STEP` and `END_REMOVE` |
| Warden looks at its clock | four times a second | 4.3 | In `server.py` |
| A service must be ready within | 30 s, unless its declaration says otherwise | 5a | In `services.py` |
| A service asked to leave (its standard input closed, its `stop` command run) has | 10 s before its tree is ended | 5a | In `services.py` |

The budget, the allowance and the grace are the owner's. The rest are the designer's guesses.
Those in `dispatch.py` have run in daily use since 2026-12-02 and none has been tuned; the
settings file reaches only the budget, the grace and the temporary root.

## 5. Named resources

A resource has a name and a count. A lock is a resource of count one.

**As built:** since release 0.6.0 a job holds a tree, or a name, for its whole run exclusively or
shared, as its header asks (owner, 2026-12-04: "Mode on tree need"); a job waiting to hold it
exclusively, and a unit on offer that needs a place in it, keep later shared jobs waiting. That
is in `server.py`, at the job's `welcome`, and not in `dispatch.py`. Before 0.6.0 every such
hold was a place. Also built: the three reaches of a declaration, counts and shared holders, the smaller of
two counts, a unit's and a job's lifetime, turns by job, all or none, and both kinds of stop,
in `dispatch.py` and `server.py`. Not built: Warden's own list of known resources (a name is
known only by a job file's declaration); a tree named by file identity (it is named by its real
path, case set aside, which does make `<project>` and `<project>` one tree: checked on
2026-12-04); what a Droverish process `holds` (ignored with a warning; a plain
process's `holds` are its unit's needs); `wanted` and `unwanted`; a refusal's "since". The
cycle check is built for what a job holds for its whole run ("A cycle is found", below; since
release 0.8.0). A run under Warden and a run alone do not see each other's resources.

**Scope.** Three lifetimes (owner, 2026-11-28; first two, then the process's added: "that keeps it
simple"):
- **A unit's**: asked for in the unit's offer, granted with its `go`, given back with its `done`.
- **A process's**: asked for when Drover offers the process's start, granted with that `go`, and held until
  the process is gone. An IDE session serving several units keeps its desktop and its count of `ide` this
  way.
- **The job's**: asked for when the job starts and held to its end. The job's own units pass through it
  freely: "exclusive against other jobs, shared within mine". Sets of resources with lifetimes independent
  of these are separate jobs.

**Mode.** Exclusive or shared; and for a job's resource, **wait** or **refuse**. A refused request gets an
answer at once naming the holder ("busy: ide-project tests, since 14:02"), as ide-project's checkout guard does today.

**Names are not free text.**
- A resource must be **declared**, with its count, in Warden's list of known resources or in the job file's
  header. An unknown name is refused, so a misspelt `afd` is an error and not a new lock.
- **A declaration has a reach**: the job, the project, or the machine (owner, 2026-11-28: "Allow machine
  scope", against the designer's advice that machine-wide names live only in Warden's list). Two job
  files that declare one machine-wide name may give it different counts; the smaller is then in force
  ("Counts that disagree" below). A misspelt machine-wide name in a header is therefore a new lock that excludes nobody.
- **Paths are not names.** `O:` is a `subst` of `D:\OCP`, so one checkout has several spellings. For a tree,
  Drover names the resource by the volume and file identity of the directory.
- **A declaration without a reach is the job's own.** A header that declares `afd` and leaves out its
  reach makes a lock that excludes nobody outside the job, as silently as a misspelt name. The checker
  is to warn of a job-scope name that Warden's list knows at a wider reach (`--known`).

**Waiting.** A unit that needs a resource in use is passed over until it is free; it holds no lane
meanwhile. The order among waiters is by job, not by unit, so that the width of a job's offer buys it
nothing (A2):

- **Jobs take turns.** For each resource Warden remembers when each waiting job was last granted it. The
  turn belongs to the job that was never granted it, or was granted it longest ago. A new job therefore
  waits for one holder at most, not for another job's whole chain.
- **A resource is not kept free for a job that cannot start.** If the job whose turn it is has no
  startable unit for it (it has no lane, or it is paused), the resource goes to the next job in turn
  that has one. The job passed over keeps its turn.
- **A unit needing several resources gets all or none.**
- **A header's `needs` are taken all or none**, so two jobs that name two resources in different orders
  cannot each hold one.

**Stops.** Two rules stop grants of a resource so that a waiter is not overtaken for ever:

1. a request for a place stops new shared grants of that resource to requests that came after it
   (`spec/job-file.md` section 6);
2. a unit that needs several resources and has waited 10 s stops each of them: the resource is kept
   for that unit, and is not passed on to a job behind its own in the turn.

Draft 6 first gave these with no order between them, and each could hold shut what the other needed,
for good (R2); the first revision ordered them by age and left ties, and let one job's chain of
stops override another job's turn (T7). As tried in the simulator:

- **A stop holds back those behind, never those ahead.** A stop of the second kind acts against a
  later unit of its own job, and against a job that is behind its job in the resource's turn. A job
  that is ahead in the turn is not held: it waits for one holder, as the turn rule says, whatever
  stops the other job has.
- **Of one job's stops on a resource, only the oldest counts.**
- **The older stop wins.** A stop never acts against a unit that has an older stop of its own.
  Units are ordered by when they were offered, which is never equal for two, so there is no tie.
  Two jobs can each be ahead of the other in one resource's turn; without this rule their units
  stopped each other for good, and the simulator shows it.
- **A stop of the second kind is not kept while it cannot help soon.** It is lifted while another
  resource the unit needs is held for a process's or a job's life, or by a unit expected to run for
  more than 60 s more. An `afd` is not shut against everyone while its waiter also waits for a `petest`
  of 451 s. A holder with no expected time is taken to end soon. (Since release 0.5.1 the
  code has it for what a job holds for its run: owner, 2026-12-04, "Yes, lift it". What a
  process holds for its life is not built.)
- **A stop lapses** when its unit's job is paused or the unit is withdrawn.

**Holding and waiting.** A process holds its `holds` while its units wait, and a job holds its `needs`
while everything in it waits. Draft 5 left that unwatched (A4).

- **A holder is told when it is in the way.** When a job waits for a resource that another job's process
  holds, Warden sends that job `wanted`, once for each waiter. Drover then closes a copy of that process
  only if no unit is left that the copy could run, or if the copy has been without a unit for 30 s. A
  copy that is merely between two units stays. A job gives up places this way only down to its part of
  the resource's count among the jobs that want it, rounded down, so that the holder of an only place
  gives it up (T12). When the waiter is gone, Warden says `unwanted`; otherwise two jobs would trade IDE starts of 7 s
  back and forth (R9).
- **A cycle is found from what Drovers say.** Warden cannot tell from offers whether a holder can
  still go on: it does not see units held back by `after`, or outside the window (T8). So Drover
  says it: `stuck`, naming a process or the job, when everything left for it waits on a resource,
  and `unstuck` when that is over. Warden's graph is of the holders that have said `stuck`:
  - a process is in it for what it holds itself, a job for its header's `needs`;
  - a resource with several places closes a cycle only when every holder of a place is in it.

  Warden looks at the graph whenever a `stuck` arrives, so a deadlock that becomes real late is
  found then and not at the wait limit. The request that closes a cycle is answered `no`, naming the
  holders and resources. The unit is then **not run**, with that reason: it is not a failed test.
  The job fails as with any unit that was not run. A unit that waits for a resource does not take up
  its copy's room: the units behind it are offered.
  - **As built** (owner, 2026-12-04: "Build it"; since release 0.8.0). Only a job's header
    `needs` are held across waits in what is built, so the graph is of jobs, and `stuck` names
    no process. Drover says `stuck` when for a second nothing of its job has run and nothing
    of it could start but by the grant of a unit it has on offer (no unit running, no build,
    no copy still to list), and `unstuck` when that is over. It does not say what the units
    wait for: Warden knows. Warden (`dispatch.py`, `cycle`) looks after every dispatch for a
    set of jobs that have said `stuck`, have nothing granted, and whose every unit on offer
    needs a resource that the other jobs of the set hold for their whole run: a place is shut
    when those jobs alone fill the count or one of them holds the resource shared, a shared
    request when one of them holds a place. Jobs that only wait behind such a set are left
    out. Of the set, the job whose `stuck` came last closed the cycle: every unit it has on
    offer is answered `{"t":"no","k":K,"why":"cycle","cycle":[...]}`, one line for each job
    of the cycle, "NAME holds X, waits for Y". Those units are not run, with that reason;
    the job goes on, ends with exit code 1, and what it held is free for the others. Not
    built: `wanted` (which has no use while only header needs are held), the 30 s it was
    to be given first, and the second sentence above: a unit that waits for a resource
    still takes up its copy's room. A Drover before this never says `stuck`, and its job is
    never in a cycle; a Warden before this ignores the two messages.
- **The wait limit** of section 4.7 ends a job that waits too long whatever the reason.

**Counts that disagree** (owner, 2026-11-29: "Wait, smaller count"). Two job files may declare one
project-wide or machine-wide name with different counts: two worktrees on different commits, while a
count is being tuned. Draft 5 refused the later job. Now a name in Warden's own list has Warden's
count; otherwise the smaller of the declared counts is in force while both jobs are connected, welcomed or not, the window says
so and names both declarations, and the later job waits like any other. If more places are held than
the smaller count allows when the second job arrives, nothing is taken back: no new place is granted
until enough are free.

Resources seen so far:

| Resource | Count | Scope | Replaces |
|---|---|---|---|
| `afd` | 1 | unit | wsl-project's per-checkout `flock`, which does not exclude a second worktree and is held for a 325 s check though the Afd units take about a minute |
| a tree (by file identity) | 1 | job | ide-project's checkout lock; the "one at a time" conventions elsewhere |
| `sound` | 1 | unit; shared for muted runs, exclusive for audible ones and mixer checks | nothing today |
| `port:4000`, `port:8080` | 1 | unit | nothing today |
| `ide` | to be set | unit | a cap on IDE instances by memory (about 1 GB each) |

## 5a. Services a job holds

**As built:** all of this section, in `python/warden/services.py`, released in `spec-0.2.0` and
changed in 0.3.2. Tried on a stand-in only; no real service has run under it. The full account,
with the owner's decisions one by one, is [services.md](services.md); what a job file writes is
`spec/job-file.md` section 6b.

The owner (2026-11-28), on tbbroker and the LLVM cache server: "Let's have per-Job resources, managed by
Warden, that can live while any of the job's units are executing. These resources are released always when
the job end by the warden."

**Who starts one.** Draft 6 had Drover start a service suspended and hand it to Warden, at the
owner's word of 2026-11-28 ("Drover starts a suspended process [...] passes it to Warden"). That
cannot work: a process never leaves the job object it was created in, so a service started in a
session stays in the Claude app's job and dies with it (`cdr-platform.md`, P1, measured). The
owner reversed it on 2026-12-02: "Yes, reverse it for services only." Warden starts services.

1. **The job file's header declares the service**: its command, folder and environment; its
   reach (`job`, `project` or `machine`); a `version`; how to tell it is ready (a pipe that
   exists, a line on its output, or a number of seconds); a command that asks it to stop; and a
   hold-on time.
2. **Drover names the job's services in its `hello`.** Warden starts those that are not
   running, outside the app and outside every Drover's job object, each in a job object of its
   own, waits until each is ready, and only then sends `welcome`. A job that waits for a service
   is told so.
3. **A job holds its services for its whole run** (owner, 2026-12-03): each is started before
   the job's first process and kept until the job is over.
4. **When several jobs need the same service**, Warden keeps it until the last of them is over,
   and then for the **hold-on time** of its declaration (owner, 2026-11-28), so that the next
   job finds it warm. Then it closes the service's standard input, which it has kept open
   since the start (owner, 2026-12-06; since release 0.9.4), runs the `stop` command if there is one, and ends the
   service's tree if it has not gone in 10 s. Up to release 0.9.3 a service had no standard
   input, and one with no `stop` command was ended at once.
5. **Two declarations are the same service** when name, reach and `version` agree; with no
   `version` on either side, everything is compared (owner, 2026-12-03).
6. **A job that declares a name differently waits** until no job uses the running one, and then
   gets its own (owner, 2026-12-03). The old one's hold-on time is cut short for it (owner,
   2026-12-04: "End the old one early"). A job is told, in `welcome`, of each shared service
   that was started from a declaration differing from its own.
7. **Services end with Warden**, however it ends (owner, 2026-12-03).
8. **A service that does not start, or is not ready in time, refuses the job**, with the last
   lines of the service's output; the run exits with code 2. **One that dies while jobs use it**
   is told to those jobs and noted in the log; it is not started again for them, and the next
   job that asks starts it anew. To be looked at again after a real service.
9. **With `--alone`** Drover starts the job's services itself, inside its own job object, and
   they end with the run.
10. **A service is started suspended** and put in its job object before it runs, so what it
   starts in its first instant is in its tree (since release 0.11.5).

**Limits to know about.** A steady flow of jobs of one kind keeps a job that
declares the service differently waiting. There is no service for a WSL process. Any process of
the user's can have Warden run a command outside the app this way; the owner's decision of
2026-12-02 covers it.

## 5b. Desktops and temporary directories

The owner (2026-11-28): "I think Warden should broker desktops, lanes and temp directories. We have a huge
problem with temp directories staying behind, sometimes occupying 10s of gigabytes. As long as Warden is
alive, no temp dir will outlive its job." And: "Stand-alone tbbroker is still useful for other people who
work on the docs repo, if they don't wish to install Drover. However, Drover should handle desktop leasing."

Warden is the broker: it hands these out, knows who has them, and takes them back. Drover asks on a unit's
behalf and sets the unit up; a unit never talks to a broker.

**As built** (the fourth cut, 2026-12-01; approved 2026-12-02):

- **Warden owns one root**: `%TEMP%\lanes\<the pipe's name>`, or the `temp` of its settings
  (`C:\lt` on this machine, the owner's choice of 2026-12-03, for short paths). Nothing else
  may use it.
- **Drover names the job's folder and Warden agrees to it.** `{jobdir}` is filled in as the job
  file is read, which is before `hello`; so Drover asks Warden for its root, names a folder
  there, and `welcome` confirms it. Warden takes only a plain name beginning `J-` that does not
  exist yet.
- **Warden removes the job's folder** once the job is over and its process has gone, however it
  ended: it renames the folder aside and a thread of its own removes it, read-only files
  included (C26). A killed Drover leaves nothing. A folder that cannot be renamed has something
  alive below it; Warden tries again four times a second, says so after 5 s, and `status` names
  it.
- **Drover makes and removes each unit's and each copy's directory**, below the job's folder,
  and warns of what a unit left. The design has Warden do it at `done`.
- **When Warden starts it empties its root**, entry by entry; what is still in use stays and is
  named. It does not wait for the Drovers of the Warden before (section 8.1).
- **A job that loses its Warden** removes its folder itself, as a run alone does (under
  `%TEMP%\drover`, which Warden never touches).
- **A WSL process's directory is on the Linux side**, under `/tmp/drover` (C25), made and
  removed by the Windows Drover through `wsl.exe`.
- **Not built:** artefacts moved out before removal, `scratch` directories removed with the job
  (both get a warning), the size of a folder in the account, desktops, ports.

**Temporary directories.**
- Warden owns one root. Each job gets a directory under it, and each unit one under that; Drover points the
  unit's `TEMP` and `TMP` there.
- A unit's directory is removed when the unit is done, and the job's when the job is over, however it
  ended, once its processes are gone. Warden does the removing, so a killed Drover leaves nothing.
- Nothing is kept because a unit failed. Drover first moves what the job file names as artefacts (logs, dumps)
  to the log folder.
- **When Warden starts, the root is emptied**, once the Drovers of the Warden before are known to be
  gone (section 8.1). It is renamed aside first and removed in the background.
- A job file may name other scratch directories (a tool that ignores `TEMP`); Warden removes those with the job.
- Removing tens of gigabytes takes time. Warden does it in the background, off the job's lanes.
- Inside WSL the job's directory is on the Linux file system. The Linux Drover removes it; Warden's
  backstop through the `\\wsl.localhost` path is untested.
- This covers what runs under Drover. What other tools left behind needs a one-off sweep, written
  separately.

**Desktops.** Not built: `desktop` in a job file is accepted with a warning, and a process
that needs a private desktop still takes one from tbbroker.
- A process asks for a private desktop in the job file. Warden creates one, keeps it alive, and gives
  Drover its name and slot number with the `go` for the process's start (tbbroker's "slot": a number unique among live leases, which the
  docs tools name folders and ids by). Drover starts the process on it and sets `DROVER_DESKTOP` to its
  name, so that the process makes none of its own (owner, 2026-11-29).
- It is taken back when the process it was given to is gone, and in any case when the job is over.
- tbbroker stays as it is for people who run the docs repo's tools without Drover. Under Drover those tools
  are told they have a desktop and a slot, and do not ask tbbroker.
- Both can be live on this machine at once while projects move over; Warden's slot numbers are outside
  tbbroker's range.
- A port, where a unit asks for one, is brokered the same way.
- To verify before it is built: that a Warden started outside the app, through WMI, can create
  desktops that a session's processes can use.

## 6. Progress and the account

**As built:** nothing of the account. Warden knows of a job what its grants tell it: units
done, lanes in use, the units running by name, what the job waits for and who holds it, and the
time since its `hello`; `drover status` prints that. It is not told a job's total, a unit's
progress, its result's meaning or its cases, and it reckons no expected end. Drover writes every
unit's result, times and cases to the run's `result.json`.

**Progress** between units needs no messages of its own: Warden started each unit and is told when each
is done. It derives for each job: units done of total, lanes in use, what its next units are waiting for (a
lane, or a named resource and who holds it), time elapsed, and an expected end.

**Progress inside a unit** is passed on by Drover (owner, 2026-11-29): a unit that cannot be made small
says how many work items it has done, out of how many, and Drover sends Warden the latest. A ninja build's
counts come the same way, read by Drover from ninja's status lines. With neither, progress is elapsed time
against the unit's expected time. It is advice for the window only: never a result, never a limit.

**The account.** The owner (2026-11-28): "One of the things I wanted unified with Warden/Drover is
'accounting': what test cases ran, how long each took, etc. [...] I want Warden to [...] collect detailed
feedback from everything that runs on its lanes."

- **For every case:** its name, the unit and job it ran in, its result, its wall time and CPU time where
  they can be told apart (a C harness that times nothing reports neither), the message and place of a
  failure, and whether it was retried.
- **Scheduling and accounting are separate.** A unit is what Warden starts; a case is what gets recorded. A
  vitest file is one unit and reports each of its tests; forty tiny tests grouped into one unit are forty
  cases.
- **Where the cases come from** is in design-runner section 6.6. A unit whose cases cannot be told apart is
  one case, and the account says so.
- **Volume.** vitest-project alone has thousands of cases a run and dozens of runs a day. Warden keeps every case of
  recent runs, and for older ones a summary per case name (count, pass rate, typical and worst time). How
  long "recent" is, is a setting.

## 7. History and prediction

**As built:** no history, and so nothing that needs one: no prediction, no order by recorded
time, no learned weight, no grouping, no limit from history. Its store's format is not chosen;
it is to live in `%LOCALAPPDATA%\Lanes`. The limits of the last paragraph are Drover's and are
built.

Per job: project, plan, selection and parameters, checkout, branch, commit, start, end, result, wall time,
CPU time, time its units spent waiting for lanes and for resources. Per unit: name, wall time, CPU time,
result, time waited, and the lanes in use on the machine while it ran. Per case: section 6.

**Keys.** A unit's history is kept under project, job and the unit's full name (`namespace/name`). A job's expected duration is kept
under project, job, and the selection and parameters it was run with, so that "all tests" and "one test",
or vitest-project's fast and slow tiers, are different entries.

Uses: the expected end shown in the window and in Drover's first line; weights and tool widths (4.2, 4.4);
**ordering** (Drover gets its units' recorded times in one answer at the start of a job and offers the
longest chains first, which replaces the hand-kept tables in ide-project and the docs repo and works in a fresh
worktree); **grouping** of small cases into units (4.6); and trends across projects.

A unit with no history uses the expected time its plan gives, or is unknown. Old names age out. The store's
format is not chosen; it is Warden's alone.

**Limits.** A job has a total CPU time and a wall time, and a unit may have its own of each; a unit with
none may use what the job has left (design-runner section 5.6; owner, 2026-11-28). Drover enforces them,
since it holds the processes. Warden records which limit ended a unit or a job, and its history is what
shows a unit using many times its usual CPU time.

Built in Drover: wall limits; and since release 0.4.0 CPU time measured for each process's tree
and CPU limits enforced, of a unit and of the job, on Windows only (owner, 2026-12-04). A
process with slots reports its units' CPU time as they run, and a unit that ends over its limit
is `error`. Not built: CPU time inside WSL, Warden's default limits for a job that names none,
the limit from history, and any record at Warden of which limit ended what (design-runner 5.6).

## 7a. Measurement as a service

The owner (2026-11-27): "If somehow the server could execute the measurements for every client, then all
project would be at the same footing."

vitest-project's `perf ab` does measure CPU time (read in its sources); what costs it is that it throws away every
round taken under outside load, and one recorded sweep kept 5 rounds of 48.

1. **One way to measure.** Drover measures every unit the same way in every project.
2. **Every measurement carries its conditions**: the lanes in use on the machine while it ran.
3. **A measured unit can ask for a quiet core**: both logical processors of one core come out of the budget
   and the unit is bound to one of them, while each Drover keeps its own units off that core.
4. **Comparisons come from one store.**

Points 1 and 2 are in the first version. Point 3 stays in the design as a later addition (owner,
2026-11-28), to be decided from the records that points 1 and 2 produce.

**As built:** point 1 on Windows, since release 0.4.0. Point 2 is not: a run's record does not
say how busy the machine was. Point 4 needs the history.

## 8. When things go wrong

### 8.1 Warden is not there, or is lost

The owner (2026-11-28): "A worker detecting a stalled Warden is fine, but mostly just to terminate itself or
wait until a new warden pops up. I don't want to mess with 'failover to single lane'."

**As built:** a run that finds no Warden starts one; a broken pipe ends the job with exit code
3; a fault that can be pinned on one job ends that job only. Drover's half of the silent
Warden is built since release 0.7.1: the ping every 5 s from its main loop, the
line after 10 s, the end after 5 minutes with exit code 3, the sends that never block, the
wait clock that stands still, and the gap of 2 s in Drover's own clock. Built otherwise: any
message of Warden's counts as its answer, not a `pong` only; the four figures are constants in
`drover/run.py` and not settings; what is queued when the job ends is given 2 s to be written.
Warden's sends are off its loop since release 0.7.2: each connection has
a queue and a thread that writes it; a client whose message has stood unwritten for 60 s is
shown as "not reading" in `status` and in the log, and after 60 s more its connection is
closed and its job is one that lost its connection. Built otherwise: "not reading" is a write
that stands still, which is when the pipe is full, not any 60 s without a read; the file work
stays on the loop (owner, 2026-12-04: "Yes, sends only"); a stopping Warden gives what is
queued 2 s to be written. Not built: Warden's raised priority, Warden's clocks that leave out
a gap, and the list of who must be gone.

- **At the start of a run** (reversed; draft 6 had Drover say that Warden cannot be reached,
  wait a short time and exit): a run that finds no Warden starts one in the background and runs
  under it (owner, 2026-12-02), and exits with code 3 only if that fails. One that finds a
  Warden stopping waits until it has gone and starts the next (owner, 2026-12-04). A pipe that
  opens is Warden being there: a Drover that has connected and has no `welcome` yet waits for
  it, without limit.
- **The pipe breaks in the middle of a run:** Warden is gone. Drover ends its units and exits with
  code 3. Nothing is resumed. A killed Warden's pipe breaks within 75 ms (measured), so a crash needs
  no ping.
- **A fault inside Warden** (owner, 2026-12-02: "Option 2 please"). An exception raised while
  Warden handles a message from one connection is written to the log with its traceback, under
  `FAULT`; that connection is closed and Warden goes on. The job is then one that lost its
  connection. An exception anywhere else (the clock's tick, a connection's end, a thread) ends
  Warden, under `CRASHED`, and with it every job (approved 2026-12-04).
- **Warden is silent, and the pipe is whole** (owner, 2026-11-29: "Yes, wait it out"). Draft 5 treated
  4 s of silence as loss, which would end every queued job on a loaded machine, after sleep, or when the
  owner breaks into Warden with a debugger (F4). Now, in the second half of the owner's sentence:
  - Every Drover pings every 5 s, whether or not it has units running.
  - It measures silence only after it has read everything waiting in the pipe, so that its own delay is
    not taken for Warden's.
  - After 10 s without an answer it says so on the console and goes on: its running units run, and it
    can start nothing, since no `go` comes. Its wait clock stands still (4.7).
  - It ends the job when the pipe breaks, or when the silence has lasted 5 minutes (a setting; a
    debugging session may well be longer, and the owner may want it so).
  - **Drover never blocks on what it sends.** While Warden does not read, `done` and `cases` lines
    queue in Drover's memory and are sent by a thread of their own.
- **Warden must not stall on its clients.** Warden never blocks on a write to a client: each
  connection has a queue and a thread of its own that writes. Its file work (the log, a job's
  temporary folder, the renaming aside, the reading of settings) stays on the loop, as a known
  limit: a log written through a queue can lose its last lines before a crash (owner,
  2026-12-04: "Yes, sends only"; drafts 6 and 7 had "served by a thread that does no file
  work"). A Drover that has read nothing for 60 s while lines
  wait for it is shown in the window as "not reading"; after 60 s more its connection is closed, and its
  job ends as section 8.2 says. A Drover stopped in a debugger is that case, and the owner will meet it.
  Warden raises its own priority above normal, since a scheduled task starts below normal by default
  (P7); Drover runs at normal.
- **Warden's clocks count only the time Warden was running.** When it finds a gap of more than 2 s in
  its own clock (a debugger, sleep and resume), every grace and every wait it was timing starts anew,
  and allowances are not charged for the gap. Otherwise it would wake to find every grace run out.
  **Drover's clocks go by the same rule** (T10): a gap of more than 2 s in its own clock restarts its
  count of Warden's silence and of a start's 120 s, and is left out of the wait clock. Which of
  Windows' clocks count sleep is not measured.

**A restarted Warden starts clean, and first makes sure it can** (F3). (Not built, but for the
emptying of the root, which goes entry by entry and leaves what is in use, section 5b. In
practice a Warden that ends takes its jobs with it: each Drover sees the pipe break and ends its
processes. What is not covered is a Drover that did not notice, and what a job left inside
WSL.) Draft 5 assumed no job could be
alive when Warden starts. One can: the owner kills a stalled Warden and starts another; a Drover stopped
in a debugger has not noticed; a job inside WSL has left processes behind.

- **A list of who must be gone.** Warden keeps one small file with the process id and start time of
  every connected Drover, whether its job uses WSL, and the names of the project-wide and machine-wide
  resources it declared or asked for (T13). An entry is written before that job's `welcome`
  is sent, and removed at the job's end. It is not a journal of jobs: nothing is resumed from it.
- A fresh Warden reads it before it sends the first `welcome` and before it removes anything. For each
  process in it that still exists, it waits, shows it in the window, and after the grace of 30 s ends it
  (owner, 2026-11-29). For a listed job that used WSL it keeps that job's exclusive resources for the
  time section 8.2 gives.
- **Then the temporary root is renamed aside** and removed in the background, so that Warden is not deaf
  while tens of gigabytes go. Measured on 2026-12-01 ([environment-probes.md](environment-probes.md)
  7b): a directory cannot be renamed while a file below it is open, or while a process has its
  current directory below it. So the rename fails only when something is still alive, which is the
  case to be told about.
- **Desktop names carry a mark of the Warden that made them**, so that a fresh Warden never opens an old
  one by making one of the same name.
- **A standalone Drover keeps its own root** (`%TEMP%\drover`, as the runner without Warden does today),
  which Warden never empties.

What it costs: a Warden crash ends every running job, a long batch near its end included. The owner accepts
that, and the remedy is to fix Warden.

### 8.2 A Drover dies, or hangs

The connection closes without a goodbye. Warden must not free the job's lanes and resources while its units
may still be running.

**As built:** the Windows half, since releases 0.1.1 and 0.1.2. Since release 0.7.4: the watchdog in Drover, and Warden's end of a Drover that has pinged and
sends nothing (both below). Not built: everything about WSL.

- **On Windows**, Drover keeps its units in a job object that is ended when Drover goes. Built:
  Drover puts itself in one, so every process it starts is in it, with or without Warden. What
  follows: a process that a unit leaves running on purpose ends with Drover, which is what the
  platform reviewer warned of for `mspdbsrv.exe` (P5; untried). Warden opens Drover's process at
  `hello` and frees nothing until that process has exited.
- **A Drover that does not exit** (F5) used to keep everything for ever: its lanes, its tree, `afd`, its
  desktops; and a drain never finished. Now the window shows a job with no connection, with its process
  id. After a grace of 30 s Warden ends that process (owner, 2026-11-29: "Yes, after a grace"); its job
  object then ends the units. This is the second thing Warden ever ends, after a service, and it is a
  process of ours and not a unit.
  - **Measured on 2026-12-01 and built** (owner: "Yes, build it"): a process outside the app
    may end one inside it ([environment-probes.md](environment-probes.md) 7a). Warden ends the
    Drover with exit code 3, the code of a job that lost its Warden; `status` says in how many
    seconds. If ending it is not allowed, Warden says so and the job keeps what it has.
- **In Drover:** every wait has a limit; the path that ends a job closes no pipe and joins no thread
  that can block; and a watchdog thread ends the process outright if that path takes more than a few
  seconds.
  - **As built** (owner, 2026-12-04: "Yes, both"; since release 0.7.4): the path that ends a
    job still ends processes, closes files and joins threads, and a watchdog thread stands
    over it. Each step has 15 s: ending each process, reading the CPU time, closing the
    builds and locks, ending each service of a run alone (25 s, since its `stop` command has
    10), taking leave of Warden, writing the result; so has a refusal before the job began.
    A step that takes longer has the watchdog say so on standard error and end the process,
    with the exit code the job was heading for (3 for a lost Warden, 4 for the wait limit,
    otherwise 2) and no result written. The job's folders are removed after the result is
    written (30 s more inside WSL, 60 s for the folder on Windows); a removal that stands
    still ends the process with the job's own exit code, the folder left behind. The
    watchdog counts by its own looks, one look for a second at most, so a machine that slept
    is not taken for a hang. It does not watch the job's main loop: that is Warden's part.
- **A Drover that hangs with its connection whole** (owner, 2026-12-04: "Yes, both"; since
  release 0.7.4). Drover's pings come from its main loop (8.1), so a Drover that
  has pinged and then sends nothing is not running that loop. Warden shows it after 60 s, in
  the log and in `status` (`silent`, with `ends_in`), and after 5 minutes of silence ends its
  process with exit code 3, as it ends one whose connection is gone; the job object ends the
  units. The 5 minutes are `silence` in the settings file (30 or more, or `null` for never),
  read again on a reload. Whatever the job sends counts, not a ping only. A Drover that has
  never pinged is not judged: one before release 0.7.1 sends no ping, and one that hangs
  before its first ping is not caught. A gap of more than 5 s between two of Warden's looks
  at its clock is left out of every job's silence, so a machine that slept ends nothing. A
  Drover stopped in a debugger for 5 minutes is ended, as the owner was told. So is one
  whose own output is not read for 5 minutes, since printing is done on its main loop.
- **Inside WSL** the job object does not reach (measured: it saw 0.06 s of 4.0 s of Linux CPU), and
  ending `wsl.exe` ends a process's session and nothing that has left it (measured, 2026-11-29). The
  Linux Drover cannot be relied on to end its units, since it is killed with its channel (F2). Proposed,
  untried: each job's Linux side runs in a cgroup of its own, which the Windows Drover, or Warden, ends
  with `cgroup.kill` by a second short `wsl.exe` call; the same cgroup gives the job's Linux CPU time.
  Until that is shown to hold, Warden keeps the exclusive resources of a job that used WSL for a settable
  time after its Drover has gone. A job says in its `hello` that it uses WSL. A job started inside WSL
  reaches Warden through a relay, and the process Warden then waits for is the relay; that case is
  still open (design-runner 7a).

### 8.3 A job misbehaves, and who may give orders

Warden is advisory. A Drover that started a unit without `go` would not be stopped; the account would show
CPU time with no lanes behind it.

Any process of the same user can open the pipe, so a session could send `budget` or `pause`, or set the
standalone switch for its own runs. Nothing in the first version prevents this; the window shows who
changed what.

As built, the orders are fewer and the opening is wider. A session can send `drain` (stop
Warden) and `reload` (read the settings again; it cannot change the file), can end Warden's
process, and can have Warden start a command outside the app by declaring a service. The log
notes a stop and a reload's changes, not who asked. Accepted by the owner for services
([services.md](services.md)); the rest follows from one user and one machine.

### 8.4 The session that started the run gives up

A Claude session's command has a time limit (two minutes by default, ten at most) that knows nothing of
lanes. A run made slow by a busy machine can be killed by its own session and started again into the same
conditions.

- Drover's first line, within a second, gives the expected duration under present conditions and how to run
  it in the background.
- Drover ends its units and its lease when the process that started it is gone.
- **A session can ask.** `python -m drover status` prints what the window shows, as text: every job, its
  lanes, what it waits for and who holds it. `python -m drover wait` returns when a named job is over.
  Both are clients of `watch` (design-protocol section 4). Without them a session's only way to learn
  why its run is slow is to kill it (S6).
- Whether Drover does die with a timed-out command must be probed before the prototype is trusted.

**As built:** `python -m drover status`, and `status --watch [SECONDS]`, which prints it in
place. Not built: the expected duration in the first line, which names the job, says whether
Warden was found and where the logs go; `drover wait`; any watch by Drover of the process that
started it. Drover's processes end with it by its job object (8.2).

### 8.5 Running with no Warden on purpose

The standalone switch makes a Drover run at a stated width and never look for Warden; it then decides its
own units' starts, and resources are checked within that one run. It is for a machine that has no Warden,
and the deliberate way out when Warden is broken and something must be run. Not expected to be used here
(owner, 2026-11-27).

**As built:** `python -m drover run JOBFILE --alone`, or the variable `DROVER_STANDALONE`. The
width is `--width N`, else the variable's number, else three quarters of the logical
processors. A project-wide or machine-wide resource is then a named mutex of Windows with a
count of one, seen by other runs alone and not by Warden. Such a run is outside Warden's
account, which is why `--width N` under Warden exists (4.3). Both are for special circumstances
only (owner, 2026-12-02).

Continuous integration on Linux uses neither Warden nor Drover (design-runner section 7a).

## 9. Adoption by degrees

| Degree | The job file | What the project gets |
|---|---|---|
| 0. One wrapped unit | The existing entry point, unchanged, as one plain process with a declared weight | It appears in the window and the account; it starts when its weight fits |
| 1. One tool with a width | The same, with the argument or variable that takes a width, and a least and most | A width that fits the machine at the moment it starts |
| 2. Real units | Processes that list the project's units, with their needs and dependencies | Rebalancing at every unit's end, real progress, per-case accounting, ordering from history |

At degree 0 a job that takes 15 processors still takes them once started, and the owner's aim, small units
handed to the first free lane, exists for a project only at degree 2. Degrees 0 and 1 are steps.

Knobs that make degree 1 possible today: page `VITEST_MAX_WORKERS`; vitest-project `Z80JS_JOBS`; win32-project's tests
`--jobs`; ide-project's build `dev.bat -j N`; the docs IDE lanes `--jobs`; wsl-project's check-all `JOBS`. None
exists for ide-project's test pool, the docs build, or win32-project's build. Since release 0.3.0
every plain process finds the width it was granted in `DROVER_WIDTH`, so a knob needs no
argument of its own.

Each project's move is made from a session the owner starts in that project (owner, 2026-11-28).

**The order of building** (owner, 2026-11-29: "Full prototype"). The prototype stays as planned: a
throwaway Warden, Lookout and Drover that try the whole design at once, with wsl-project's batch as the
first job (design-runner section 12). The reviewer's staging was put to the owner and not taken: a first
Warden of lanes and named locks only, with every project wrapped whole before any gets units (S1, S2).
What follows from the choice: the parts draft 6 does not answer are in the prototype's scope, and it is
the prototype that has to settle them: services and their hand-over (P1, F10), temporary directories
(F12), desktops, memory inside WSL (F11) and the history store.

**What happened** (owner, 2026-11-30: "Yes, plan Warden"). The prototype was built in cuts, each
at the owner's word, and the first cut was lanes and named resources: the reviewer's first
step, taken as a cut of the full prototype and not as a different plan. Then a build's tokens,
the ending of a hung Drover, temporary folders, the log and the background start, a fault pinned
on one job, a block of lanes, the settings file, services ([warden-slice.md](warden-slice.md)).
wsl-project was the first job: ported, and run under Warden daily since 2026-12-02, twelve whole
runs of 38 units in 602 to 697 s each against about 58 minutes for the old batch. vitest-project runs its
tests as one plain process. Settled by it: services (without a hand-over) and temporary
directories. Still open: desktops, memory inside WSL, the history store, Lookout.

## 10. Lookout, the window

**As built:** nothing. `python -m drover status --watch` prints, in a terminal, the budget, the
lanes in use and the most so far, whether Warden is stopping, each job with its lanes, running
units and what it waits for, each service, and the folders being removed. Of the controls,
drain exists as `warden --stop` and the budget as the settings file with `--reload`; there is
no pause; a Drover whose connection is gone is ended by Warden after the grace, with no control.

One small stay-on-top window. A line per job: project and plan, checkout, a progress bar with units done of
total, lanes in use, what it is waiting for and who holds it, paused or not, elapsed and expected time. A
footer: budget, lanes in use, jobs waiting, space being reclaimed, and whether Warden is draining.

Controls (owner, 2026-11-27): pause or resume a job; change the budget. Added here: drain; and, for a
job whose connection is gone, its Drover's process id and a control to end it (section 8.2).

Added in draft 6: lanes kept for a wide unit and for whom; lanes over budget; the jobs that wait on
something a paused job holds; the same state as text, for sessions (`drover status`, section 8.4).

## 11. What it deliberately does not do

- It does not start a job's processes, and does not end or suspend a job's units. It starts,
  holds and stops the services of section 5a (owner, 2026-12-02). It ends a Drover only when
  that Drover's connection is gone (section 8.2).
- It does not interrupt a unit to rebalance. It asks back only the tokens of a ninja build (4.5).
  A block of lanes, once granted, is not asked back.
- It does not start at logon, and does not start itself again after a crash: the next run does.
- It does not limit memory or disk, though a counted resource can stand in for either.
- It does not constrain what does not take part: the IDEs the owner runs by hand, the sessions themselves.
- It does not survive its own restart with jobs in hand.
- It is one machine, one user.

## 12. Open points

### 12a. Asked of the owner

Each point below changed something the owner had decided or been shown. All six were put on
2026-11-29, one at a time, and are answered; the text of this draft follows the answers. Two went
against the draft's recommendation: Q1 and Q6.

| | Question | Draft 6 proposes | It changes |
|---|---|---|---|
| Q1 | Whom are lanes shared among? | **Answered 2026-11-29: "Keep by job."** Draft 6 had proposed checkouts first (A7) | Nothing: the decision stands |
| Q2 | The form of the allowance | **Answered 2026-11-29: "Yes, tighten it."** 30 lane-seconds for each job, as decided; charged by expected time at `go`; first service only up to an even share (4.3). Otherwise a newcomer with long units takes all 12 lanes for a minute (A3) | "Every job is served first for its first 30 lane-seconds" |
| Q3 | May Warden end a Drover? | **Answered 2026-11-29: "Yes, after a grace."** After a grace: one whose connection has closed and that does not exit, and one left over from a Warden before (8.1, 8.2). Its units end with it, by its job object | "It starts nothing, and it enforces nothing by force" |
| Q4 | Counts that disagree | **Answered 2026-11-29: "Wait, smaller count."** The smaller count is in force and the later job waits (section 5) | The later job is refused (`spec/job-file.md` section 6) |
| Q5 | A silent Warden | **Answered 2026-11-29: "Yes, wait it out."** Running units run on; the job ends when the pipe breaks or after 5 minutes of silence (8.1) | "A stalled Warden is a lost one", after 4 s |
| Q6 | The first version | **Answered 2026-11-29: "Full prototype."** Not taken: lanes and named locks only, every project wrapped whole with a width before a second project gets units (section 9). The reviewer's staging; the designer's intention | The prototype's scope: wsl-project's batch as its first job |

Not asked, and not acted on: the seven findings that argue against a decision of the owner's
(`cdr-summary.md`).

### 12b. Not designed, or untried

- **Section 4 has run in a simulator and, since 2026-12-02, in daily use** by wsl-project's
  jobs and vitest-project's: no crash and no fault in the log, a peak of 14 lanes on a budget of 12 (the
  overdraft). What daily use has not shown: two builds at once, a build beside a wide unit over
  the pipe, lanes kept for a wide unit, a block on a real job. The text written after the second
  review has had no review of its own, and neither has the code written since.
- **Two things were to be probed before anything was built on them** (R14), and were on
  2026-12-01 ([environment-probes.md](environment-probes.md) section 7): a process outside the
  app may end one inside it, and what Drover's job object holds goes with it (8.2); a directory
  with an open file below it cannot be renamed (8.1). A logon task was not tried and is no
  longer wanted.
- **A burst is averaged away.** A unit of ten threads for a few seconds learns a weight of three
  (A5); only its declaration says otherwise.
- **What a timing-sensitive unit gets** beyond a whole lane and no overdraft beside it. ide-project wants one
  shard kept out of the busiest stretch of a run; 12 lanes on 8 cores means its sibling logical
  processor is busy.
- **A leftover is no longer seen**, since Warden removes every unit's temporary directory. Suggested:
  report a directory that is not empty at `done`, in the account and the summary, and let a job make it
  a failure. The runner without Warden already warns of it.
- **A hang that holds a machine-wide resource blocks other jobs** until its own job's wall limit.
  Suggested: a default wall limit for units that hold one, from history or a setting.
- **Containment inside WSL** by a cgroup for each job (8.2).
- **Memory and disk** are not budgeted. WSL has 8 GB for every job that uses it (F11); a counted
  resource can stand in.
- **Services** (section 5a): settled on 2026-12-02 and 2026-12-03, and built. Untried: a real
  service; `mspdbsrv` as one, which should be probed before ide-project or win32-project is ported.
- **A leftover** (above) is warned of and recorded by Drover, also under Warden. Making it a
  failure is not built.

Not chosen: Warden's final language (the prototype is Python), the format of its history store,
and how Warden and Drover are installed. The remaining open points of the design are in
design-runner section 11.

### 12c. Turned up by the comparison with the code (2026-12-04)

Draft 7 was made by reading this text against the code. These points came of it. None is
decided, and none has been tried; each was read in the code.

- **A job waits without limit**, whatever it waits for (4.7). The wait limit of draft 6 was
  never built, and three things now lean on it in this text: a wide unit that cannot fit, a
  cycle of holders, a block that waits. **Decided 2026-12-04: "Yes, as designed"**: the
  wait limit of 4.7 is to be built (`owner-decisions.md`). Not built.
- **No cycle check.** Two jobs whose processes or headers hold what the other needs both wait,
  for ever (section 5). **Decided 2026-12-04: "Build it"**: the cycle check of section 5 is
  to be built, after the wait limit. Built in release 0.8.0, for what a job holds for its run.
- **A unit wider than its job's block** and within the budget is neither refused nor ever
  granted (4.3): the refusal at the offer goes by the budget. **Decided 2026-12-04: "Yes,
  refuse it"**: such a unit is refused at the offer, as one above the budget is. Built in
  release 0.5.1.
- **A stop and a job's own resource.** A stop of the second kind is lifted only for a holder
  with an expected time; what a job holds for its run has none and is taken to end soon, where
  the text says the stop is lifted (section 5, "Stops"). **Decided 2026-12-04: "Yes, lift
  it"**: the code is to follow the text. Built in release 0.5.1, with a scenario in the
  simulator.
- **Drover is not told of a changed budget** (4.2). After a `reload` it offers by the old one.
  Nothing is granted over the new budget; a raised one is not used fully for tokens.
  **Decided 2026-12-04: "Yes, tell them"**: Warden is to tell every welcomed job. Built in
  release 0.5.1.
- **Drover's sending can block, and its wait for `welcome` has no limit** (8.1, 8.2). A Warden
  that stops reading, or never answers, holds a Drover for good; only a broken pipe frees it.
  **Decided 2026-12-04: "Yes, cover it"**: the wait limit covers the wait for `welcome`;
  the rest is the silent-Warden design of 8.1, decided on 2026-11-29. Not built.
- **Warden does its file work on the thread that dispatches**, and sends from it (8.1): a slow
  disk, or a client that does not read, could hold every job's `go`. **Decided 2026-12-04:
  "Yes, sends only"**: the sends are to leave the thread, with the rule for a client that
  does not read; the file work stays, against the text of 8.1. Not built.
- **Nothing ends a Drover that hangs with its connection whole** (8.2). **Decided
  2026-12-04: "Yes, both"**: the watchdog in Drover, and Warden ends a Drover that has not
  pinged for 5 minutes. The second is new design. Built in release 0.7.4.

All eight were decided on 2026-12-04, one at a time; the owner's words and the options are in
`owner-decisions.md`. The sections they touch (4.3, 4.7, 5, 8.1, 8.2) still read as before:
the text is to follow when each is built, or as a draft 8.

## 13. What changed

**Draft 7** (2026-12-04): the text brought up to the code and to the owner's decisions of
2026-11-30 to 2026-12-04. No new design.

| What | Where | Why |
|---|---|---|
| Warden starts services; the hand-over from Drover is gone | 1, 5a, 11 | Owner, 2026-12-02 and 2026-12-03; [services.md](services.md) |
| A run that finds no Warden starts one; no start at logon | 3, 8.1 | Owner, 2026-12-02 |
| The settings file, the log, where Warden keeps things, `--reload` | 3 | Owner, 2026-12-02 |
| `--stop` winds down, `--abort` ends at once, a run waits out a stopping Warden | 3, 4.7 | Owner, 2026-12-04 |
| A job of fixed width: a block of lanes | 2, 4.3 | Owner, 2026-12-02; approved as built 2026-12-03 and 2026-12-04 |
| A fault pinned on one job ends that job only | 8.1 | Owner, 2026-12-02 |
| A ninja that ignores the jobserver is ended at two edges, not at its first line; what the runner adds to the token rules | 4.5 | C27; the second cut |
| Temporary folders as built: Drover names the job's folder, Warden removes it | 5b | The fourth cut |
| The job object, and Warden's right to end a Drover, are built and measured | 8.2 | Releases 0.1.1 and 0.1.2 |
| CPU limits on Windows | 7, 7a | Release 0.4.0 |
| "As built" at the head of each section; the table of settings says where each figure is | all, 4.8 | The comparison with the code |
| What the prototype became, in place of what it was to be | 9, 12b | [warden-slice.md](warden-slice.md) |
| Eight points nobody has decided | 12c | The comparison with the code |

**Draft 6, after its second review and the simulator** (2026-11-29; [cdr6-review-2.md](cdr6-review-2.md),
[dispatch-sim.md](dispatch-sim.md)). The owner's word was "Fix, then simulate".

| Finding | What changed | Tried in the simulator |
|---|---|---|
| T1: a kept lane was lent again at once | A lent lane is still kept; nothing more is lent once enough is kept (4.4) | Yes |
| T2: two wide units held the machine in turn | The pause after a keeping is the machine's (4.4) | Yes |
| T3: a build beside a queue stayed at one lane | Only a token ninja has passed over is given back (4.5) | Yes |
| T4: `yield` was a count with no memory | A level, and whether lanes are wanted, in one message, said when they change (4.5) | Yes |
| T5: a job that can use one lane counted as a whole job | An even share is what the jobs that can use more divide; the bar after step 2 is gone (4.3) | Yes |
| T6: a tool took its job's share twice | Its width is the share less what its job has in use (4.4) | Yes |
| T7: stops with ties, and a chain of them against another job's turn | A stop holds back those behind and never those ahead; one job's oldest only; offers are never of equal age (5) | Yes |
| T8: the cycle check needed facts Warden is not told | Drover says `stuck` and `unstuck`; the graph is looked at when one arrives; `unwanted` (5) | No |
| T9: waiting on a paused holder | The wait clock stands then (4.7) | No |
| T10: Drover's clocks ran through sleep | The gap rule in Drover too (8.1) | No |
| T11: no clock among the causes of dispatch | Added (4.3) | Yes |
| T12: the share of a count had no rounding | Rounded down (5) | No |
| T13: the restart list held no resource names | It holds them (8.1) | No |
| T14: four protocol gaps | design-protocol | No |
| T15: leftovers between the files | design-runner, the spec, 4.8 | No |

What the simulator showed that neither review had: a running build was not counted among the jobs
that can use more, so its level fell to nothing when another job arrived; the order for unused tokens
was sent at every pass; and tokens granted as a link began lay unseen for its length. Each is fixed
in 4.3 and 4.5 above, and each has a scenario.

**Draft 6, revised** (2026-11-29, after its own review, [cdr6-review.md](cdr6-review.md)). The owner's
six answers are in section 12a. The review's findings and what each changed:

| Finding | What changed | Where |
|---|---|---|
| R1 (blocker): any unit that names a resource passed ahead of sharing | Step 2 is for a place that has come free and a unit that was held up for it, one unit for each place; never for a shared request | 4.3 |
| R2 (blocker): two rules that stop grants blocked each other for good | Stops are ordered, the older wins; one that cannot help soon is lifted; one lapses on pause | 5 |
| R3 (blocker): lanes kept for a wide unit stopped the machine without a bound | Kept for 30 s at most, then not again for as long; short units are let through; builds are asked to yield; it lapses when the unit is no longer ready | 4.4 |
| R4: a job waiting on a full machine was not counted | "Ready", "startable" and "has demand" are defined apart; an even share counts every job with demand; the number in `yield` is defined | 4.3, 4.5 |
| R5: a loop after `spare`; tokens kept on pause and under a lowered budget | First: `spare` cancels the build's token offers, tokens one at a time, `yield` on pause and on a lowered budget. Replaced after the second review by a level (T3, T4). `void` for a token stands | 4.5 |
| R6: a tool got its least width on a busy machine | It waits for its even share like a wide unit | 4.4 |
| R7: the wait clock ended paused and queued jobs and missed a hung start | It stands still in a pause and in Warden's silence; a voided `go` does not reset it; 30 minutes; a start has its own limit | 4.7, 4.1 |
| R8: false cycles, reported as failed tests | The graph is of holders that cannot go on; only after `wanted` has had 30 s; the unit is "not run" | 5 |
| R9: `wanted` closed copies between two units | Only a copy with nothing left to run, or idle for 30 s; down to an even share of the count | 5 |
| R10: what a `void` undoes; grants known by name only | A `void` undoes the charge, the turn and the order; offers are numbered; no more units on offer than a process has room for; `gone` ends an open start | 4.1 |
| R11: things the protocol did not carry | `wsl` in `hello`; a `budget` notice; a lowered budget makes a unit wait, not fail; when `waiting` is sent | design-protocol |
| R12: a silent Warden's loose ends | Drover's sending never blocks; Warden's clocks count only its running time; "not reading" is shown before a connection is closed | 8.1 |
| R13: the list of who must be gone | Written before `welcome`; the grace named; an open pipe is Warden being there; WSL kept in the list | 8.1 |
| R14: assertions not marked | Marked: Warden's right to end a Drover (unmeasured), the job object (not built), the rename (unmeasured), the token messages (untried), every setting (a guess) | 4, 8 |
| R15: leftovers in the patched texts | design-runner 2, 2a, 3, 7 and 11 brought into line; the checker is to warn of a job-scope name that Warden knows more widely; whose count is in force | design-runner, 5, spec |

One rule of draft 6 is gone because the review showed it was not needed: "a job within its allowance goes
to the front of a resource's queue once". A job that was never granted a resource has the turn already,
and the rule let a run of twenty small jobs go to the front twenty times.

Not changed, and said by the reviewer to be the owner's: sharing by job; five minutes of silence.

**Draft 6** (2026-11-29, after the critical design review, [cdr-summary.md](cdr-summary.md), and the
ninja trial). It answers the review's themes 1 and 2 and carries the trial into the design.

| Finding | What draft 6 does | Where |
|---|---|---|
| F1, A10: an unused `go` has no answer | Every grant ends by `done`, `void` or the job's end | 4.1 |
| F1, A5: a process start's lane has no end | It ends at `up`, when the process has listed | 4.1 |
| A5: declared weights | Learned weights only rise; what cannot fit is refused; what is not counted is listed | 4.2 |
| A1: two rules for a wide unit | One rule; lanes kept for one unit at a time on the machine | 4.4 |
| A2: lanes and resources by different orders | One order; a free resource that is waited for goes first; resources by job, in turns | 4.3, 5 |
| A3: the allowance has no cap | Charged by expected time; first service only up to an even share (owner, 2026-11-29) | 4.3 |
| A4: held across waits, no cycle check | Header needs all or none; a cycle check; `wanted`; a wait limit | 5, 4.7 |
| A5: the overdraft has no cap | 2 lanes for the machine, two stated uses, repaid first | 4.4 |
| A6, P2: tokens granted again to a build that cannot use them | `spare` and `yield`; no new offer until the build is saturated; measured on a toy | 4.5 |
| A7: share and allowance are per job | Kept by job, at the owner's word; the weakness is stated | 4.3 |
| A8: the even share by head count | By demand: a job with nothing startable is skipped; a tool gets the lanes nobody else can use | 4.3, 4.4 |
| A9: the offer window clogs | Units Warden reports as waiting do not count against it | design-protocol 5 |
| A11: counts that must agree | The smaller count, and waiting (owner, 2026-11-29) | 5 |
| A12: pause, drain, a changed budget | Stated | 4.2, 4.7 |
| A13: unknown times in the order | Unknown first, in list order | 4.6 |
| F3: a restarted Warden assumes nothing is alive | A list of who must be gone; the root renamed aside; marked desktop names | 8.1 |
| F4: the 4-second ping | Every Drover pings; silence stops starts, not units (owner, 2026-11-29) | 8.1 |
| F5: a Drover that hangs | Warden ends it after a grace (owner, 2026-11-29); a watchdog in Drover | 8.2 |
| F2: containment inside WSL | A cgroup for each job, proposed and untried | 8.2 |
| P3: an old ninja | Ended (owner, 2026-11-29) | 4.5 |
| S6: a session cannot ask | `drover status` and `drover wait` | 8.4 |

Not answered by draft 6: the spec's remaining gaps (theme 3: a cancel for one unit, what Drover selected,
several desktops for a process), services and the platform findings on them (P1, F10), temporary
directories (F12), memory (F11), and the projects that do not fit yet (theme 7).

**Draft 5** (owner's decisions of 2026-11-28 and 29): a job is a run of a job file and nothing else, so
vitest is never a job of its own; unit names carry a namespace; a resource's declaration has a reach of
job, project or machine; progress inside a unit; a desktop's name reaches its process; a ninja build's
width through a jobserver (4.3, a proposal); the trial's findings for Warden listed as open (12).

**Draft 4** (owner's decisions of 2026-11-28): a process's start is offered and gated like a unit; a
process may hold resources and a desktop for its life, a third lifetime beside the unit's and the job's;
CPU-time and wall-time limits, kept apart, with the job's totals as every unit's default.

**From draft 2 to draft 3** (owner's decisions of 2026-11-28):

| Change | Why |
|---|---|
| Warden says `go` for each unit; Drover offers what is ready and keeps the queue | The owner's push model. A lane is in use exactly while a named unit runs, so the counts that draft 2 passed back and forth are gone, and a unit's lane and resources come in one decision |
| A job needs Warden: no free lane, no serial fallback, nothing resumed after a restart | "I don't want to mess with 'failover to single lane'. This is for my dev machine, not for a data center." It reverses the decisions of 2026-11-27 (carry on one unit at a time) and 2026-11-28 (a free lane within the 12) |
| A restarted Warden starts clean; `drain` for upgrades | It follows from the line above, and from Warden owning desktops and temporary directories |
| A floor on unit size | The owner, on cache churn from very small units |
| Desktops and temporary directories brokered by Warden; services handed to Warden; the account per test case | Owner, 2026-11-28 |

**From draft 1 to draft 2** (the review and the paper trials), still standing: resources with job scope,
refusal, declared names and trees by file identity; a least and most width for tools that take it once;
containment inside WSL and a second guard for resources used there; a scheduled task and a single instance;
the calling session's time limit; no "whole machine" resource.
