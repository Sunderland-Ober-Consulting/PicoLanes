# Design: Warden, the job server

**Approved by the owner.** It rests on the owner's decisions
in [owner-decisions.md](owner-decisions.md) and on [inventory-synthesis.md](inventory-synthesis.md).
Jobs reach Warden through the shared runner, Drover ([design-runner.md](design-runner.md)); the
messages are in [design-protocol.md](design-protocol.md); the machine's facts are in
[environment-probes.md](environment-probes.md) and what exists elsewhere in the survey of prior art (in git history). What a project writes against is specified in
[../spec/](../spec/README.md); `spec/` is right wherever this file differs.

## How to read this text

- **Each section begins with a line "As built"**, which says what of it exists and where the
  code went another way. The text under it is the design.
- **What is open** is in section 12.

Where this text and the code differ, the code is what was tried: `python/warden/dispatch.py`
(the rules), `python/warden/server.py` and `services.py`, and `python/drover/run.py`.

| Section | As built |
|---|---|
| 1. What it is | Lanes, named resources, services, temporary folders, a history, and Lookout, the window. Not: desktops, the account as section 6 has it |
| 3. Parts | Warden, Drover and Lookout. Warden is started at logon and by the first run that finds none |
| 4.1 Offer, go, end | Built, but for process starts and desktops. Ports are held for the job's run, given in `welcome` ([ports.md](ports.md)) |
| 4.2 The budget | Built, but for learned weights |
| 4.3 One order | Built as written |
| 4.4 Wide units, overdraft | Built |
| 4.5 A ninja build | Built, with three differences in the runner; a job's builds are counted together |
| 4.6 Unit size | Nothing groups by history. A job's units are ordered by it, longest chain first ([chain-order.md](chain-order.md)) |
| 4.7 Pause, drain, waiting | Drain is built (`warden --stop`), and the wait clock. Not: pause |
| 5. Named resources | Built: scopes, counts, turns, stops, a job's own needs, `stuck`, `unstuck` and the cycle check for what a job holds for its run; `system-load`, a resource of Warden's own that raises the lanes and keeps the free ones in busywork (`system-load.md`). Not: Warden's own list, `wanted`, what a Droverish process `holds` |
| 5a. Services | Built another way: Warden starts them. Tried on a stand-in, on the LLVM cache server and on tbbroker. A service may hold lanes, which count while a unit that uses it runs (`services.md`) |
| 5b. Desktops, temporary folders | The job's folder is Warden's. Ports: [ports.md](ports.md). Not: desktops |
| 6. Progress, the account | Not built as written; `drover status`, Lookout and the history show what Warden knows |
| 7. History, limits | A history of 30 days on disk ([history-store.md](history-store.md)): expected times, a job's expected end, the order of its units. Not: learned weights, grouping, limits from it. Limits are Drover's and built: wall time, and CPU time on Windows, on Linux and inside WSL for root |
| 8.1 Warden absent or lost | A run starts one; a broken pipe ends the job; a silent Warden is waited out by Drover; Warden's sends are off its loop, and a client that does not read is shown and then closed; every duration leaves out a sleep (`lanebase/awake.py`). Not: its priority, the list of who must be gone |
| 8.2 A Drover dies or hangs | Built on Windows, with Drover's watchdog and Warden's end of a Drover that pinged and sends nothing. Inside WSL a copy is ended by its cgroup, for root, while its Drover lives |
| 8.4 The session gives up | `drover status`. Not: `drover wait`, the expected duration |
| 8.5 No Warden on purpose | Built: `--alone`, by the rules of section 4 in Drover's own process ([alone-dispatch.md](alone-dispatch.md)); every run on Linux goes so |
| 10. Lookout | Built, by another design: `lookout.md`, `monitor-api.md` and `history-store.md` replace this section's one view |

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
   (the window is built, and shows what the grants tell; the account is not);
6. keeps a **history** of jobs, units and test cases, and uses it to predict and to order (built, but
   for test cases).

**What it starts and what it ends.** It starts nothing but services, the busywork of system
load (section 5), and, by way of a run that finds none, the next Warden. It never starts, ends
or suspends a job's units. It ends three things: a service, when the last job using it is over
and its hold-on time has passed, or when Warden itself ends; a Drover that has lost its
connection and does not exit, or that hangs (section 8.2); and, at `--abort`, itself. A process
that does not take part is not constrained, which is why the budget is smaller than the machine.

**A job needs Warden** (the owner: "We write Warden, we use Warden, if it stalls we debug it and
fix it"). There is no fallback to running without it. This is a developer's machine, not a data
centre. Two ways out exist, both for special circumstances only: a run may ask Warden for at
most N lanes (`--width N`, section 4.3), and a run may be told never to look for Warden
(`--alone`, section 8.5). No routine build or test uses either.

## 2. Terms

- **Job**: one run of one job file by one Drover. One job has one connection to Warden, held for its
  life: its **lease**. Nothing else is a job: a tool with a runner of its own, such as vitest, takes part
  only as a process under Drover.
- **Unit**: a piece of work that Drover starts on Warden's word. It has a stable name, a **weight** (how
  many lanes it occupies while running; 1 unless said otherwise) and the resources it needs. Its full
  name is `namespace/name`; the namespace is by default its process's name.
- **Case**: one test case, the smallest thing accounted for. A unit contains one case or many.
- **Lane**: one logical processor's worth of work. A lane is in use exactly while a grant of Warden's
  is open (section 4.1).
- **Budget**: the lanes that may be in use at once. Default three quarters of the logical
  processors, rounded down and at least 1: 12 of 16, the owner's figure (2026-12-26, "Three
  quarters"). It is `budget` in Warden's settings file and changes when the file is read
  again (section 3); the window is to change it too. While a job holds `system-load` the lanes to
  share are raised to the logical processors and two (`system-load.md`).

## 3. Parts, and where Warden runs

| Part | What it is |
|---|---|
| Warden | One process: the dispatcher, the brokers, the account and the history. Built as a prototype in Python (`python/warden/`): the dispatcher, named resources, services, temporary folders, a log and a settings file. Its final language is not chosen |
| Lookout | The stay-on-top window: a separate program that connects like a client and subscribes to Warden's state. Warden runs with it closed. Built, in C (`lookout/`, [lookout.md](lookout.md)); `python -m drover status --watch` is the same in a terminal, both monitors on the open watch (`spec/monitor.md`) |
| Drover | The shared runner, one per job: a Python package ([design-runner.md](design-runner.md)) |

**Starting, and staying up.**
- **A routine run that finds no Warden starts one** in the background and runs under it.
- **It is also started at logon**, by a file in the owner's Startup folder that runs
  `bin\warden.cmd --background` ([which-warden.md](which-warden.md)).
- **A run that finds an older Warden with nothing under it replaces it**
  ([which-warden.md](which-warden.md)).
- **It is started outside the Claude app**, through WMI, with no window (`python -m warden
  --background`, `bin\warden.cmd --background`). A process started from a session in the
  ordinary way cannot leave the app's job and dies with the app (measured); one started through
  WMI is outside it. A Warden started in a session's foreground says that it will end with the
  app.
- **Only one Warden.** A second one asks whether one is listening, says which, and exits with
  code 0.
- **Upgrades happen when it is quiet.** `warden --stop` sends `drain`: Warden takes no new job,
  lets the jobs it has finish, then exits, and the command waits for that. A run that meets a
  stopping Warden waits until it has gone and starts the next. `warden --abort` ends Warden and
  every job under it at once. `warden --replace` has another take over while jobs run
  ([replace-under-jobs.md](replace-under-jobs.md)). A change to Warden's code reaches a running Warden by one of these alone.

**Its settings, and where it keeps things.**
- `%LOCALAPPDATA%\Lanes\warden.json` has `budget`, `grace`, `temp`, `silence`, `history`, `ports`, `wall` and
  `brake` ([brake.md](brake.md)). Warden reads it at its start and on `warden --reload`. A file
  that cannot be used starts no Warden. The budget, the grace, the silence and the brake change
  at once; `temp` at the next start.
- `warden.log` is beside it: every line Warden says, a `CRASHED` with the traceback when Warden
  ends by an exception, a `FAULT` when one job's connection was ended. Services' output is in
  `services\` there. The history, `history.db`, is there too.
- The temporary root is `%TEMP%\lanes\<the pipe's name>` unless `temp` names another (section
  5b).
- A Warden on a pipe of its own (tests and trials: `--pipe`, `WARDEN_PIPE`) uses no settings
  file, and takes `--budget`, `--grace` and `--temp`.

**Reaching it** (measured):
- **A Windows named pipe**, `\\.\pipe\warden.<user>`. It connects across the app's boundary in both
  directions, is the fastest of the three transports tried (26 µs round trip), needs no port, and gives
  Warden the client's process id. A killed client's connection breaks at once.
- **Files.** What a process inside the app writes under `%LOCALAPPDATA%` lands in the app's own
  copy, and reading a file that exists outside works from inside. So a session can read Warden's
  settings and log and cannot change them, which suits the rule that the settings are the
  owner's. Warden is installed by release
  ([installed-warden.md](installed-warden.md)), and Drover runs from a project's submodule of this repository at a tag.
- **WSL.** Warden's budget covers the virtual machine too: WSL sees all 16 logical processors, so work
  there uses the same cores. A Linux process cannot connect to a Windows server here (NAT mode; mirrored
  networking needs Windows 11). Built: a Windows Drover starts each WSL process through `wsl.exe`
  and offers its units like any others. Not built: a Drover inside WSL that reaches Warden
  through a relay (design-runner sections 7 and 7a); a job started inside WSL runs alone.

## 4. Dispatch

Dispatch is one order, and every lane has a stated beginning and end.

**Sections 4.1 to 4.5 and the waiting rules of section 5 are also code**:
`python/warden/dispatch.py`, which decides and does nothing else. Warden runs it, and the
simulator (`sim/world.py`, which feeds it jobs made of numbers) runs the same file; its
scenarios run as tests ([dispatch-sim.md](dispatch-sim.md)). Where this text and that code
differ, the code is what was tried. Process starts, what a process holds, `wanted`, the wait
clock and everything in section 8 are not in it. It runs the projects' jobs daily.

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

**A start has a limit of its own.** A process that is granted its start and never lists would
hold its lane, its `holds` and its desktop with no clock running. Drover ends a start that has
not listed within 120 s, and says `gone`. (Built without the grant: a copy that prints no list
within 120 s is ended, and that is an error for its process.)

**Nothing is interrupted**, with one exception: a ninja build's tokens, which exist to be asked back
(4.5). A unit that is running stays where it is, so a job picks up lanes only as fast as units end, which
is why units must be small.

### 4.2 What the budget counts

**As built:** the count, the refusal of what cannot fit, a lowered budget and the `budget`
message to Drover are built. Learned weights are not: a weight is what
the offer declares. Lanes in use above the budget are in `status`, and have rows of their own in Lookout.

- **In use** is the weights of all open grants, plus lanes kept for a wide unit (4.4). (In the
  code: the open grants of every job.
  Lanes kept for a wide unit stand free in the count and are its job's in the order of 4.3.)
- **A weight** is what the offer declares, 1 if it declares nothing. History corrects it upwards only: a
  learned weight is the unit's CPU time over its wall time in runs made within the budget, rounded up,
  and is never below 1 and never below what was declared. A unit whose work is done elsewhere (a
  `wsl.exe` wrapper, a unit served by the LLVM cache server) would otherwise learn a weight near zero.
  A unit that uses many threads in bursts is still averaged down; only its declaration says otherwise.
- **A weight above the budget is refused at the offer**, with `no` and the reason; so is a least
  width above it. The refusal goes by the largest budget in force since the job's `welcome`: a
  unit on offer, or offered later, when the budget is lowered below its weight is not refused: it
  waits, and it starts when the budget allows it. A unit wider than its job's own width is refused.
  No lanes are kept (4.4) for a unit that could not start with every lane free.
- **A lowered budget takes effect as grants end**, and at once for a ninja build, whose tokens
  are asked back (4.5). The window shows "over budget" and for about how long. Every welcomed job
  is told the new budget (the `budget` message).
  The budget is lowered and raised by the settings file and `warden --reload`.
- **Not counted, and said here so that nobody is surprised:**
  - vitest's forks load before the gate. Until the plug-in gates the creation of a fork, a vitest
    process is offered as a tool with a width, not as units;
  - a link with code generation threads uses several processors on one token;
  - a service's own CPU, unless it says `lanes` (5a);
  - whatever does not take part.
- **A suite wider than the budget cannot be wrapped whole.** One that runs 15 threads and has no
  argument that takes a width is above the budget. It takes part as one process with slots
  (`spec/droverish.md`) or not at all.

### 4.3 Who gets a free lane: one order

**As built:** steps 1 to 5 as written, in `dispatch.py`. Warden runs the order when
messages have arrived and at least four times a second.

Three words are used below with one meaning each.

- A unit is **ready** when it is on offer, its job is not paused, and every resource it needs is there
  and no stop is in force against it (section 5). Whether a lane is free does not enter into it, and
  neither does whose turn it is: the turn only chooses among ready units at step 2.
- A unit is **startable** when it is ready and its weight fits the free lanes.
- **An even share** is what the jobs that can use more have to divide: the budget, less the lanes in
  use by jobs that have no ready unit, divided by the number of jobs that have one, rounded up. A job
  that waits on a full machine has a ready unit and counts. A job that runs one long unit and has
  nothing else counts for its one lane and no more. A running ninja build counts as having a
  ready unit: it can always be offered another lane. **As built** (since release 0.20.1; the
  review of 0.17.2, DI-11): but not while Drover says that it holds lanes it does not use
  (`sated`); its job then counts for what it uses, and one lane more while it asks again
  ([build-wants.md](build-wants.md)).

Dispatch runs whenever a grant ends, an offer arrives, a resource comes free, a setting changes,
or one of this section's times runs out. Before its first step after any pause of its own,
Warden reads everything that waits from every client. It takes the steps below in order and
starts again from the top after every `go`, until no step grants.

1. **A lane kept for a wide unit goes to that unit** (4.4). While lanes are kept, steps 2 to 4 grant
   only what 4.4 lets through, or, once enough is kept, what fits in the lanes beyond.
2. **A place that has come free goes to a unit that was held up for it.** This step is narrow:
   - it applies to a unit that was passed over at an earlier dispatch because the resource was taken,
     whether it asks for a place or shared;
   - it grants one unit for each place that has come free, to the job whose turn it is (section 5),
     if that unit is startable;
   - a unit that needs several resources does not go by its turn for one of them while another of them
     is another job's turn, as long as some other unit can go; where each would, the oldest goes.

   An exclusive resource is the scarcer thing: an `afd` that stands free while its next user waits for
   a lane lengthens the longest chain of a batch. The lane is usually the one the last holder has just
   given up. It counts for the job like any other, and step 4 then serves the jobs with fewer first.
**With the setting `order` at `"least"`, the default of releases 0.38.0 to 0.41.0 only, steps 3 and 4 are one:** the job with the least left to do is served next,
so that short jobs that keep coming shut a long one out ([long-jobs.md](long-jobs.md) sections 5 and 6). What follows is `"even"`.

3. **Small first, if there is a boost.** The setting `boost` is how many lane-seconds of a job are served first, and is 0 by default, so that there is no
   such step (the owner, 2027-01-01; 30 up to release 0.41.0). With one, a job that is within it and has fewer lanes in use than an even share
   is served next. Among several, the one with the fewest lanes in use, then the one that came first.
4. **Fair share.** The job with the fewest lanes in use that has a startable unit; among equals, the
   one that has waited longest: since its last `go`, or since it came if it had none. (Up to release 0.41.0 one that never had
   a `go` went before all others, by which jobs of one unit that kept coming shut a long one out; `long-jobs.md` section 6.)
5. **Within the job**, the first startable unit in the order Drover offered. A unit that is not
   startable is passed over and does not hold up the ones behind it.

A job with nothing startable is skipped, so a share that a job cannot use goes to the others without any
further rule. A unit that names a resource and was never held up for it goes through steps 3 and 4
like any other.

**Lanes are shared among jobs** (the owner: "Keep by job"). A session that runs its build, its
tests and a lint pass as three jobs has three shares and three allowances. The weakness is known;
the window is to show each job's checkout, so it can be seen when it happens.

**The allowance** (the owner: "small first"). Since release 0.42.0 it is the lane-seconds up to which a job counts as new for a lane of the overdraft
(4.4), and is charged as follows; `boost` is charged alike:
- Each job has 30 lane-seconds, once, and `boost` as the settings say.
- A `go` charges it with the unit's expected time times its weight when that is known, and the charge is
  corrected at `done`. A unit with no expected time is charged as it runs. So a job whose first units are
  long leaves the class with its first `go`, and a targeted test of a few seconds stays in it.
- Being within `boost` gives first service only up to an even share. A newcomer cannot take the machine.
- A ninja build's tokens are not charged to it.

**A job with a width of its own.** `python -m drover run JOBFILE --width N` is at most N lanes at
once, for special circumstances only. The job takes its lanes by the order above like any other, has
none set aside, and counts for N at most in the even share. A unit that its width holds back waits
for the job's other units and holds up nobody. The rules and the reasons are in
[width-cap.md](width-cap.md). (A block of exactly N before release 0.22.0.)

### 4.4 Wide units, tools with a width, and the overdraft

**As built:** all of it, in `dispatch.py`; what the window shows is in `lookout.md`. Two details differ
and are marked.

- **A unit with a weight above one starts when that many lanes are free.** There is one rule, and no
  test of what a job's share "will ever be".
- **Lanes are kept for it once it has waited.** When a wide unit has been the first ready unit of its
  job for 5 s, Warden keeps for it the lanes that come free on the machine, until it fits. The lanes
  kept count as its job's.
  - **One at a time.** Only one unit on the machine has lanes kept for it: the one that has waited
    longest. Two jobs cannot each keep half of what both need.
  - **For 30 s at most.** If the unit does not fit by then, the keeping lapses and the lanes go back to
    the ordinary order. Lanes are then kept for no unit on the machine for as long as they were kept:
    the pause is the machine's, not the unit's, or two wide units would take turns. So the
    machine is held for wide units at most half the time, and a wide unit
    that cannot fit beside long units is shown as such: "lifecycle (10 lanes) does not fit beside
    petest, k32state". Its job's wait limit (4.7) is what ends it, and the remedy is in the job file.
  - **Also for a wide unit that waits for a resource units hold,** if the turn for it is its job's:
    the resource is kept with the lanes (the owner, 2026-12-12: "A: keep for both"). Two rules
    bound what that costs the others (the owner, 2026-12-18: "Both rules"; the review of 0.21.2,
    DS-2):
    - No lanes are kept while the resource is expected to be held for more than the 30 s a keeping
      can last, by the holders' expected times. A holder with no expected time, or past it, is
      taken to end at any moment. Of a resource with several places, one that comes free is enough.
    - Once the unit's lanes are there and the resource is not, they stay kept, and the lanes
      beyond them are granted in the ordinary order. Before, nothing was granted to anybody.
  - **It lapses at once** when the unit can no longer use it: its job is paused, the unit is
    withdrawn, or a resource it needs is held by a job for its whole run or is another job's turn.
  - **Short units are let through, until enough is kept.** While lanes are kept, steps 2 to 4 still
    grant a unit of weight 1 whose expected time is known and is at most 2 s, on a kept lane: its list's
    `expect`, or the middle of its last ten passing runs where the list says none (the owner,
    2026-12-30: "Use the history"). A lane
    lent this way is still kept. Once the lanes kept, lent or not, are as many as the unit needs,
    nothing more is lent, and the unit starts when the lent ones are back, 2 s later at most. Without
    that bound every kept lane would be lent again at once and nothing ever kept.
  - **Builds give way.** While lanes are kept and some are missing, the level of every other job's
    ninja build is lowered by that many tokens, whatever its share (4.5).
  - The window shows it: "keeping 7 lanes for app:tests lifecycle (10), 12 s left".
- **A tool that takes its width once** is offered with a least and a most. The width it should have is
  an even share less the lanes its job already has in use, raised to the least and cut to the most:
  the share is the job's, not the tool's. It is treated as a wide unit of that weight:
  it starts when that many lanes are free, and lanes are kept for it by the rule above. If the keeping
  lapses, it starts with what is free, if that is at least its least. When it starts it also gets the
  free lanes that no other job has a ready unit for, up to its most (the code has no rule of its
  own for this: it comes, as far as it does, from the even share, which counts only jobs that can
  use more). The lanes are the tool's until it ends.
- **The overdraft** is half the processors above the default budget, rounded down, for the whole
  machine: 2 lanes on 16, out of the 4 processors of headroom; 1 on 8, none on 4 or fewer. It is the
  machine's whatever budget is set, and never takes the lanes in use past the processors (the owner,
  2026-12-26). It is spent
  in two cases only:
  1. a job within its allowance whose first unit, of weight 1, has waited 5 s for a lane: one lane.
     Not while lanes are kept for a wide unit. (In the code: a job with no lane in use, whose
     first ready unit has been on offer for 5 s);
  2. a wide unit for which lanes are kept, when the overdraft covers what is still missing. Its `go`
     is the spending. Not one with a backstop, which starts once all its lanes are free
     ([backstop.md](backstop.md)).

  While more lanes are in use than the budget, nothing is granted, so the overdraft is repaid from the
  next lanes that free. None is spent while a `sensitive` unit runs, nor while lanes are raised by
  system load.
- **A process that runs several units at once** (slots) needs nothing here: each of its units has its
  own grant.

### 4.5 A ninja build

**As built:** all of it, on Windows ([ninja-toy.md](ninja-toy.md) for the semaphore, [linux.md](linux.md) section 5 for a run on Linux;
needs ninja 1.13 or later).
Three things in the runner are not in this text's rules, and are listed after them. A process
that follows the lanes (`"follows": true`; [following-width.md](following-width.md)) is a build
in the sense of this section: each lane above its least is a token.

- **The build is one unit of weight 1**, the slot ninja always has.
- **Each further lane is a token.** While the build runs, Drover offers tokens, at most the budget less
  one. A token's `go` lets Drover put one token into the build's semaphore; the lane is the job's like
  any other, and is counted until Drover has the token back in its hands and says `done`.
- **The first tokens come with the build's own `go`.** Drover offers them with the build's unit,
  Warden grants what the order allows in the pass that grants the unit and names them in its
  `go`, and Drover puts them into the semaphore before it starts ninja, which looks there as it
  starts and then not until an edge ends (`ninja-build-flake.md`; design-protocol 2, `with`).
- **Between the builds of one job Drover evens the share** (`following-width.md` sections 13 to
  15 and 19): it asks the larger build for a token and keeps it from offering, and the token that comes
  back is granted to the smaller build's offer.
- **Warden tells each build two things**, in one message, and says them again only when they
  change. This is the only place it asks anything back. It states a condition rather than sending
  orders: orders sent on a condition that lasts pile up, cross each other and outlive their
  reason.
  - **A level**: the most tokens the build may have out. Drover takes back, without waiting, what
    lies in the semaphore above it, and waits on the semaphore for the rest; each comes when an edge
    ends. Warden grants no token above it. The level is:
    - an even share, less the lanes the job has in use that are not this build's tokens;
    - nothing while the job is paused, so that a paused build narrows to one lane;
    - lower by the excess while more lanes are in use than the budget;
    - lower by what is missing while lanes are kept for another job's wide unit (4.4).

    **For a job with two builds or more** (`following-width.md` section 20) these are counted for
    the job: what its builds may have out between them is its share less the lanes its units
    hold, lowered as above. While they have less, each build's level is that less the others'
    tokens. While they have more, the levels are cut from the largest build, one lane at a time,
    so that each build is cut once and what is left is as even as it can be. No token is granted
    that would bring the job above that count. For one build this is the level above.
  - **A level that has risen is said before the grants of a pass**, and the others after them. A
    token that the rise allows is then granted in that pass, and Drover has the level before the
    token.
  - **Whether lanes are wanted**: some job has a ready unit and no lane for it. While that is so,
    Drover gives back each token that ninja has passed over: one that lay in the semaphore while
    ninja started what it could at an edge's end, and was left there. A token that has only just
    been put in is not such a token; taking those back would keep a build beside any queue at one
    lane. When lanes begin to be wanted, Warden also drops the build's token offers that it has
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
- **A ninja that ignores the jobserver is ended** (the owner: "Yes, end it"): one older than
  1.13, or one a wrapper gives `-j`. It is ended when a status line shows two or more edges
  running and ninja has not printed `ninja: Jobserver mode detected`, with exit code 2; one edge
  at a time is let through, since a pass that regenerates the manifest prints status lines before
  the announcement. By then an old ninja has started as many edges as it likes, 18 on this
  machine (measured); they run until the first of them ends.
- **In a job with a width of its own** (4.3) its builds' levels are never more than the width
  leaves beside the job's units, and a unit that waits for the width has them asked for lanes.
- When the build ends, Drover says `done` for every token still out, withdraws its token offers, and
  says `void` for a `go` that comes after.
- **Not measured:** whether ninja puts a token back into the semaphore between two edges and takes it
  again. If it does, a token in use could be taken for one it had passed over.

**In the runner, and not in the rules above:**

- **"Passed over" is counted, not seen.** Drover cannot look into the semaphore; it reckons from
  two status lines, one line later than the simulator, which knows.
- **A build that prints nothing for half a second** is in long edges. If lanes are wanted then,
  Drover takes every token out of the semaphore, counts them, and puts back those granted since
  the last line. It is what frees the lanes of a build in a link.
- **Units first inside one job.** The rules share among jobs and say nothing of a build and
  units in one job. While its own units wait for lanes and nothing else, Drover offers its
  builds no token and asks them for theirs. **Not for a unit that cannot start before a build has ended**
  (the owner, 2027-01-01, "Mend it"; `Runner.no_room`): a running build keeps its unit's own lanes to its end, and a unit too wide for
  the rest is not put on offer until it fits (`Offers.held_back`). On offer it would have lanes kept for it (4.4) that nobody could use. The
  lanes of the overdraft count as room, by the machine's default, since Drover is not told Warden's. What it costs: the unit's wait for
  kept lanes, and its turn at a resource, count from when it is offered.

### 4.6 How small a unit should be

**As built:** Drover does not group cases, has no target, and gives a unit to the copy with
the fewest running and not to the one that ran its neighbour. `python -m drover try` notes a unit
shorter than two ticks. The order within a job is by chain length, as decided on 2026-12-13
(`chain-order.md`), not as the last point below says: a unit with no time counts as the job's
typical unit, not first.

The owner: "At the very least, a unit should not take less than say 1-2 Windows ticks. Anything
less would be IMHO counterproductive. It would require incessant switching of processes that run
on a any given core, since each tiny unit could live on a different process, and this would churn
caches etc. When a unit takes 2 ticks or longer, it is reasonable for it to stay on a CPU for its
duration."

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

**As built:** drain, as `warden --stop`, and the wait clock, in Drover: it starts at `hello`
(or, alone, at the job's start), runs while no unit of the job runs, and is set back by a unit
that starts; it stands still while Warden is silent and over a gap in Drover's own clock (8.1).
Past `limits.wait`, or 30 minutes, the job is ended with exit code 4, saying what it waited for
and who held it; about a minute into a wait Drover says the same once. It holds for a run alone
too. The 30 minutes of a job that names no limit leave out the time it waits for lanes alone, and
a wait between `timing` work and system load; a limit the job file names covers every wait. Warden tells a welcomed job what it waits for
(`waiting`): a resource while one is in the way of a unit on offer, and lanes otherwise. There is no pause: the rules have one and no message reaches it, so the clock never
stands still for a paused holder.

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
- **A job that waits has a clock of its own**, so that a job that can never be served is not
  left waiting for ever in silence.
  - The wait clock runs while the job has no grant open. It does not run while the job is paused,
    while Warden is silent (section 8.1), or while what the job waits for is held by a paused job:
    none of these is the job's waiting.
  - A `go` that was used sets it back to zero. One that was voided does not.
  - When it passes the job's wait limit, Drover says what it was waiting for and who held it, and
    exits with a code of its own. The limit is `limits.wait` in the job file, and 30 minutes
    otherwise: waiting behind another worktree's batch of 20 minutes is ordinary and must not end
    a job. A third batch behind two would still be ended.
  - A job that would sooner be refused than wait says so with `wait: false`.

### 4.8 The settings of this section

| Setting | Value | Where | As built |
|---|---|---|---|
| The budget | three quarters of the logical processors, 12 of 16 (the owner's) | 4.2 | `budget` in the settings file; `lanebase.budget` |
| The boost | 0 lane-seconds for each job (the owner's) | 4.3 | `boost` in the settings file |
| The allowance | 30 lane-seconds for each job (the owner's) | 4.3 | In `dispatch.py` |
| A wide unit waits before lanes are kept for it | 5 s | 4.4 | In `dispatch.py` |
| Lanes are kept for | 30 s at most | 4.4 | In `dispatch.py` |
| A unit let through while lanes are kept | expected time of 2 s at most | 4.4 | In `dispatch.py` |
| The overdraft | half the processors above the default budget, 2 on 16; after 5 s of waiting | 4.4 | `lanebase.overdraft`, capped in `dispatch.py` |
| A start must have listed within | 120 s | 4.1 | In Drover, for a copy's list |
| Idle copies of a paused job are closed after | 2 minutes | 4.7 | Not built |
| The wait limit | 30 minutes, a wait for lanes alone and one between `timing` work and system load left out | 4.7 | In Drover, `WAIT_LIMIT`; `limits.wait` in a job file, which covers every wait |
| A unit needing several resources waits before it stops them | 10 s | 5 | In `dispatch.py` |
| A stop is lifted while another resource it needs is held for more than | 60 s | 5 | In `dispatch.py` |
| A copy without a unit is closed, once wanted, after | 30 s | 5 | Not built |
| A Drover pings every | 5 s | 8.1 | In Drover, `PING_EVERY` |
| A Drover says Warden is silent after | 10 s; it ends its job after 5 minutes | 8.1 | In Drover, `SILENT_SAY` and `SILENT_END` |
| A gap in a clock that restarts what it was timing | 2 s | 8.1 | In Drover, `CLOCK_GAP`. Warden leaves out a gap of 5 s, below |
| A Drover that does not read is shown after | 60 s, and closed after 60 s more | 8.1 | In `server.py`, `NOT_READING` and `NOT_READING_CLOSE` |
| The grace before Warden ends a Drover | 30 s (the owner's) | 8.1, 8.2 | `grace` in the settings file |
| Warden ends a Drover that pinged and sends nothing after | 5 minutes (the owner's); it is shown after 60 s | 8.2 | `silence` in the settings file, `null` for never; `SILENCE_SHOWN` in `server.py` |
| A gap in Warden's clock that is left out of every silence | 5 s | 8.2 | In `server.py`, `CLOCK_GAP` |
| A gap in which a process did not run, left out of every duration (a sleep, hibernation) | 10 s, looked for four times a second | 8.1 | In `lanebase/awake.py`, `GAP` and `LOOK` |
| A step of ending a job may take | 15 s; removing the job's folder 60 s | 8.2 | In Drover, `END_STEP` and `END_REMOVE` |
| Warden looks at its clock | four times a second | 4.3 | In `server.py` |
| A service must be ready within | 30 s, unless its declaration says otherwise | 5a | In `services.py` |
| A service asked to leave (its standard input closed, its `stop` command run) has | 10 s before its tree is ended | 5a | In `services.py`, `STOP_WITHIN` |

The budget, the allowance, the grace and the silence are the owner's. The rest are the
designer's guesses. Those in `dispatch.py` run in daily use and none has been tuned; the
settings file reaches the budget, the grace, the silence, the temporary root and what is no setting of this section: the
history's days, the ports, the brake and the default wall limit.

## 5. Named resources

A resource has a name and a count. A lock is a resource of count one.

**As built:** a job holds a tree, or a name, for its whole run exclusively or shared, as its
header asks (`mode`); a job waiting to hold it exclusively, and a unit on offer that needs a
place in it, keep later shared jobs waiting. That is in `dispatch.py` too (`want`, `admit`), asked before the job's
`welcome`. Also built: the three reaches of a declaration, counts and shared holders,
the smaller of two counts, a unit's and a job's lifetime, turns by job, all or none, and both
kinds of stop, in `dispatch.py` and `server.py`; the cycle check for what a job holds for its
whole run ("A cycle is found", below); and `system-load`, a resource of Warden's own that no job
file declares, always held shared, which raises the lanes to share and keeps the free ones in
busywork (`system-load.md`; `load.py`, `spin.py`). Not built: Warden's own list of known
resources (a name is known only by a job file's declaration); a tree named by file identity (it
is named by its real path, case set aside, which does make `S:\x` and `C:\src\x` one tree);
what a Droverish process `holds` (ignored with a warning; a plain process's `holds` are its
unit's needs); `wanted` and `unwanted`; a refusal's "since". A run under Warden and a run alone
do not see each other's resources.

**Scope.** Three lifetimes:
- **A unit's**: asked for in the unit's offer, granted with its `go`, given back with its `done`.
- **A process's**: asked for when Drover offers the process's start, granted with that `go`, and held until
  the process is gone. An IDE session serving several units keeps its desktop and its count of `ide` this
  way.
- **The job's**: asked for when the job starts and held to its end. The job's own units pass through it
  freely: "exclusive against other jobs, shared within mine". Sets of resources with lifetimes independent
  of these are separate jobs.

**Mode.** Exclusive or shared; and for a job's resource, **wait** or **refuse**. A refused request gets an
answer at once naming the holder ("busy: app tests, since 14:02").

**Names are not free text.**
- A resource must be **declared**, with its count, in the job file's header. (Warden's list of known
  resources is not built, and the owner took it and `--known` out.) An unknown name is refused, so a misspelt `afd` is an error and not a new lock.
- **A declaration has a reach**: the job, the project, or the machine (the owner: "Allow machine
  scope", against the designer's advice that machine-wide names live only in Warden's list). Two
  job files that declare one machine-wide name may give it different counts; the smaller is then
  in force ("Counts that disagree" below). A misspelt machine-wide name in a header is therefore
  a new lock that excludes nobody.
- **Paths are not names.** `S:` is a `subst` of `C:\src`, so one checkout has several spellings. For a tree,
  Drover names the resource by the volume and file identity of the directory.
- **A declaration without a reach is the job's own.** A header that declares `afd` and leaves out its
  reach makes a lock that excludes nobody outside the job, as silently as a misspelt name.

**Waiting.** A unit that needs a resource in use is passed over until it is free; it holds no lane
meanwhile. The order among waiters is by job, not by unit, so that the width of a job's offer buys it
nothing:

- **Jobs take turns.** For each resource Warden remembers when each waiting job was last granted it, a
  place or shared. The turn belongs to the job that was granted it longest ago; one that was never
  granted it counts from its `hello`. So a new job does not wait for another job's whole chain, and
  new jobs, one after another, do not keep out one that had the resource once (the owner, 2026-12-19:
  "Mend all three"; DS-10 of the review of 0.21.2).
- **Between a waiting unit and a later job's hold for its run,** one unit of each job goes first,
  if it was held up for the resource before the job asked and nothing but that and lanes holds
  it up (the owner, 2026-12-18: "One unit per job"; the review of 0.21.2, DS-3;
  `_goes_first` in `dispatch.py`). Otherwise the unit waited for every such job's whole run, as
  admissions come before grants.
- **A resource is not kept free for a job that cannot start.** If the job whose turn it is has no
  startable unit for it (it has no lane, or it is paused), the resource goes to the next job in turn
  that has one. The job passed over keeps its turn.
- **A unit needing several resources gets all or none.**
- **A header's `needs` are taken all or none**, so two jobs that name two resources in different orders
  cannot each hold one. The jobs that wait for theirs are asked in the order they came, in each
  pass of Warden's loop and nowhere else, so a new job takes nothing that an older one waits for
  and could have now; what the older one cannot use yet, the new one may take.

**Stops.** Two rules stop grants of a resource so that a waiter is not overtaken for ever:

1. a request for a place stops new shared grants of that resource to requests that came after it
   (`spec/job-file.md` section 6);
2. a unit that needs several resources and has waited 10 s stops each of them: the resource is kept
   for that unit, and is not passed on to a job behind its own in the turn.

Unordered, each could hold shut what the other needed, for good. As tried in the simulator:

- **A stop holds back those behind, never those ahead.** A stop of the second kind acts against a
  later unit of its own job, and against a job that is behind its job in the resource's turn. A job
  that is ahead in the turn is not held: it waits for one holder, as the turn rule says, whatever
  stops the other job has.
- **Of one job's stops on a resource, only the oldest counts.**
- **The older stop wins.** A stop never acts against a unit that has an older stop of its own.
  Units are ordered by when they were offered, which is never equal for two, so there is no tie.
  Two jobs can each be ahead of the other in one resource's turn; without this rule their units
  stop each other for good, and the simulator shows it.
- **A stop of the second kind is not kept while it cannot help soon.** It is lifted while another
  resource the unit needs is held for a process's or a job's life, or by a unit expected to run for
  more than 60 s more. An `afd` is not shut against everyone while its waiter also waits for a `petest`
  of 451 s. A holder with no expected time is taken to end soon. (Built for what a job holds for
  its run; what a process holds for its life is not built.)
- **A stop lapses** when its unit's job is paused or the unit is withdrawn.

**Holding and waiting.** A process holds its `holds` while its units wait, and a job holds its `needs`
while everything in it waits.

- **A holder is told when it is in the way.** When a job waits for a resource that another job's process
  holds, Warden sends that job `wanted`, once for each waiter. Drover then closes a copy of that process
  only if no unit is left that the copy could run, or if the copy has been without a unit for 30 s. A
  copy that is merely between two units stays. A job gives up places this way only down to its part of
  the resource's count among the jobs that want it, rounded down, so that the holder of an only place
  gives it up. When the waiter is gone, Warden says `unwanted`; otherwise two jobs would trade
  IDE starts of 7 s back and forth.
- **A cycle is found from what Drovers say.** Warden cannot tell from offers whether a holder can
  still go on: it does not see units held back by `after`, or outside the window. So Drover
  says it: `stuck`, naming a process or the job, when everything left for it waits on a resource,
  and `unstuck` when that is over. Warden's graph is of the holders that have said `stuck`:
  - a process is in it for what it holds itself, a job for its header's `needs`;
  - a resource with several places closes a cycle only when every holder of a place is in it.

  Warden looks at the graph whenever a `stuck` arrives, so a deadlock that becomes real late is
  found then and not at the wait limit. The request that closes a cycle is answered `no`, naming the
  holders and resources. The unit is then **not run**, with that reason: it is not a failed test.
  The job fails as with any unit that was not run. A unit that waits for a resource does not take up
  its copy's room: the units behind it are offered.
  - **As built:** only a job's header `needs` are held across waits in what is built, so the
    graph is of jobs, and `stuck` names no process. Drover says `stuck` when for a second
    nothing of its job has run and nothing of it could start but by the grant of a unit it has
    on offer (no unit running, no build, no copy still to list), and `unstuck` when that is
    over. It does not say what the units wait for: Warden knows. Warden (`dispatch.py`,
    `cycle`) looks after every dispatch for a set of jobs that have said `stuck`, have nothing
    granted, and whose every unit on offer needs a resource that the other jobs of the set hold
    for their whole run: a place is shut when those jobs alone fill the count or one of them
    holds the resource shared, a shared request when one of them holds a place. Jobs that only
    wait behind such a set are left out. Of the set, the job whose `stuck` came last closed the
    cycle: every unit it has on offer is answered `{"t":"no","k":K,"why":"cycle","cycle":[...]}`,
    one line for each job of the cycle, "NAME holds X, waits for Y". Those units are not run,
    with that reason; the job goes on, ends with exit code 1, and what it held is free for the
    others. Not built: `wanted` (which has no use while only header needs are held), the 30 s it
    was to be given first, and the second sentence above: a unit that waits for a resource still
    takes up its copy's room. A Drover before release 0.8.0 never says `stuck`, and its job is
    never in a cycle.
- **The wait limit** of section 4.7 ends a job that waits too long whatever the reason.

**Counts that disagree** (the owner: "Wait, smaller count"). Two job files may declare one
project-wide or machine-wide name with different counts: two worktrees on different commits, while a
count is being tuned. The smaller of the declared counts is in force while both jobs are connected, welcomed or not, the window says so and
names both declarations, and the later job waits like any other. If more places are held than the
smaller count allows when the second job arrives, nothing is taken back: no new place is granted
until enough are free.

Resources seen so far:

| Resource | Count | Scope | Replaces |
|---|---|---|---|
| `afd` | 1 | unit | a project's per-checkout `flock`, which does not exclude a second worktree |
| a tree (by file identity) | 1 | job | a project's checkout lock; the "one at a time" conventions elsewhere |
| `sound` | 1 | unit; shared for muted runs, exclusive for audible ones and mixer checks | nothing today |
| `port:4000`, `port:8080` | 1 | unit | nothing today |
| `ide` | to be set | unit | a cap on IDE instances by memory (about 1 GB each) |
| `system-load` | Warden's own | any; always shared | nothing: Warden makes load (`system-load.md`) |

## 5a. Services a job holds

**As built:** all of this section, in `python/warden/services.py`. Tried on a stand-in, on the
LLVM cache server and on tbbroker. The full account is [services.md](services.md); what a job
file writes is `spec/job-file.md` section 6b; services defined once for every repository are in
`services/` ([shared-services.md](shared-services.md)).

The owner, on tbbroker and the LLVM cache server: "Let's have per-Job resources, managed by
Warden, that can live while any of the job's units are executing. These resources are released
always when the job end by the warden."

**Who starts one.** Warden. A service started by Drover could not be handed over: a process never
leaves the job object it was created in, so a service started in a session stays in the Claude
app's job and dies with it (measured).

1. **The job file's header declares the service**: its command, folder and environment; its
   reach (`job`, `project` or `machine`); a `version`; how to tell it is ready (a pipe that
   exists, a line on its output, or a number of seconds); a command that asks it to stop; a
   hold-on time; and the lanes it holds, if any.
2. **Drover names the job's services in its `hello`.** Warden starts those that are not
   running, outside the app and outside every Drover's job object, each in a job object of its
   own, waits until each is ready, and only then sends `welcome`. A job that waits for a service
   is told so.
3. **A job holds its services for its whole run**: each is started before the job's first
   process and kept until the job is over.
4. **When several jobs need the same service**, Warden keeps it until the last of them is over,
   and then for the **hold-on time** of its declaration, so that the next job finds it warm.
   Then it closes the service's standard input, which it has kept open since the start, runs the
   `stop` command if there is one, and ends the service's tree if it has not gone in 10 s.
5. **Two declarations are the same service** when name, reach and `version` agree; with no
   `version` on either side, everything is compared.
6. **A job that declares a name differently waits** until no job uses the running one, and then
   gets its own. The old one's hold-on time is cut short for it. A job is told, in `welcome`, of
   each shared service that was started from a declaration differing from its own.
7. **Services end with Warden**, however it ends.
8. **A service that does not start, or is not ready in time, refuses the job**, with the last
   lines of the service's output; the run exits with code 2. **One that dies while jobs use it**
   is told to those jobs and noted in the log; it is not started again for them, and the next
   job that asks starts it anew. Whether it should be started again for them is not decided.
9. **With `--alone`** Drover starts the job's services itself, inside its own job object, and
   they end with the run.
10. **A service is started suspended** and put in its job object before it runs, so what it
   starts in its first instant is in its tree.
11. **A service may hold lanes** (`"lanes": n`). A process that says `"uses": [names]` has the
   service's lanes counted, once, while a unit of it runs. With `"busy": "wait"` the first such
   unit starts when its own lanes and the service's are free; with `"busy": "start"` it starts
   when its own are, and the lanes in use may stand above the budget until running units end.

**Limits to know about.** A steady flow of jobs of one kind keeps a job that
declares the service differently waiting. There is no service for a WSL process. Where a
service's own program starts the install manager's `python`, its launcher and interpreter are
outside Warden's job, ended with the service, and what the interpreter starts is put back only
within moments: a child that must end with the service
at once is held in a job of the program's own (`llvm-cache.md` section 8h). Any process of the user's can have Warden run a command outside
the app this way; the owner accepted it ([services.md](services.md), "Known and accepted").

## 5b. Desktops and temporary directories

The owner: "I think Warden should broker desktops, lanes and temp directories. We have a huge
problem with temp directories staying behind, sometimes occupying 10s of gigabytes. As long as
Warden is alive, no temp dir will outlive its job." And: "Stand-alone tbbroker is still useful
for other people who work on [the docs site], if they don't wish to install Drover. However, Drover
should handle desktop leasing."

Warden is the broker: it hands these out, knows who has them, and takes them back. Drover asks on a unit's
behalf and sets the unit up; a unit never talks to a broker.

**As built:**

- **Warden owns one root**: `%TEMP%\lanes\<the pipe's name>`, or the `temp` of its settings
  (`C:\lt` on this machine, the owner's choice, for short paths). Nothing else may use it.
- **Drover names the job's folder and Warden agrees to it.** `{jobdir}` is filled in as the job
  file is read, which is before `hello`; so Drover asks Warden for its root, names a folder
  there, and `welcome` confirms it. Warden takes only a plain name beginning `J-` that does not
  exist yet.
- **Warden removes the job's folder** once the job is over and its process has gone, however it
  ended: it renames the folder aside and a thread of its own removes it, read-only files
  included. A killed Drover leaves nothing. A folder that cannot be renamed has something
  alive below it; Warden tries again four times a second, says so after 5 s, and `status` names
  it.
- **Drover makes and removes each unit's and each copy's directory**, below the job's folder,
  and warns of what a unit left. The design has Warden do it at `done`.
- **When Warden starts it empties its root**, entry by entry; what is still in use stays and is
  named. It does not wait for the Drovers of the Warden before (section 8.1). Only a root that is Warden's is emptied: one with the file
  `.lanes-warden-root` in it, or one that holds nothing but `J-...` and `.gone-...`, which is
  then marked. Of any other folder nothing is removed, and Warden says so.
- **A job that loses its Warden** removes its folder itself, as a run alone does (under
  `%TEMP%\drover`, which Warden never touches).
- **A WSL process's directory is on the Linux side**, under `/tmp/drover`, made and removed by
  the Windows Drover through `wsl.exe`.
- **Artefacts are copied out before removal, by Drover, since 0.27.0** (`artefacts.md`), not inside
  WSL. **Not built:** `scratch` directories removed with the job (with a warning), the size of a folder in the account, desktops, ports.

**Temporary directories.**
- Warden owns one root. Each job gets a directory under it, and each unit one under that; Drover points the
  unit's `TEMP` and `TMP` there.
- A unit's directory is removed when the unit is done, and the job's when the job is over, however it
  ended, once its processes are gone. Warden does the removing, so a killed Drover leaves nothing.
- Nothing is kept because a unit failed. Drover first moves what the job file names as artefacts (logs, dumps)
  to the log folder.
- **When Warden starts, the root is emptied**, once the Drovers of the Warden before are known to be
  gone (section 8.1). It is renamed aside first and removed in the background. A root that cannot be
  made or read then, as on a drive that is not there yet, is said in the log and tried again for
  each job that comes: the job is refused with the reason while it cannot be used, and the root is
  emptied before the first job's folder is made in it (`Folders.make`).
- A job file may name other scratch directories (a tool that ignores `TEMP`); Warden removes those with the job.
- Removing tens of gigabytes takes time. Warden does it in the background, off the job's lanes.
- Inside WSL the job's directory is on the Linux file system. The Linux Drover removes it; Warden's
  backstop through the `\\wsl.localhost` path is untested.
- This covers what runs under Drover. What other tools left behind needs a one-off sweep, written
  separately.

**Desktops.** *Changed by the owner on 2027-01-01: the broker, in Python and a process of its own, has the
desktops, and Warden passes them on in its messages ([broker.md](broker.md)). Where the points below differ, that
file is right.* Not built: `desktop` in a job file is accepted with a warning, and a process
that needs a private desktop still takes one from tbbroker.
- A process asks for a private desktop in the job file. Warden creates one, keeps it alive, and gives
  Drover its name and slot number with the `go` for the process's start (tbbroker's "slot": a number unique among live leases, which a
  docs site's Node.js tools name folders and ids by). Drover starts the process on it and sets `DROVER_DESKTOP` to its
  name, so that the process makes none of its own.
- It is taken back when the process it was given to is gone, and in any case when the job is over.
- tbbroker stays as it is for people who run a docs site's Node.js tools without Drover. Under Drover those tools
  are told they have a desktop and a slot, and do not ask tbbroker.
- Both can be live on this machine at once while projects move over; Warden's slot numbers are outside
  tbbroker's range.
- A port, where a unit asks for one, is brokered the same way.
- To verify before it is built: that a Warden started outside the app, through WMI, can create
  desktops that a session's processes can use.

## 6. Progress and the account

**As built:** nothing of the account. Warden knows of a job what its grants tell it: units
done, lanes in use, the units running by name, what the job waits for and who holds it, and the
time since its `hello`; `drover status` prints that. It is told a
job's units by name, and works out which wait, which are held back and the job's total
(`monitor-api.md` section 6), and it is told a unit's CPU time at its end and every 5 s while it runs. It is not told a
unit's progress, its result's meaning or its cases. A job's expected end it reckons by the history (section 7). Drover writes every
unit's result, times and cases to the run's `result.json`.

**Progress** between units needs no messages of its own: Warden started each unit and is told when each
is done. It derives for each job: units done of total, lanes in use, what its next units are waiting for (a
lane, or a named resource and who holds it), time elapsed, and an expected end.

**Progress inside a unit** is passed on by Drover: a unit that cannot be made small says how many
work items it has done, out of how many, and Drover sends Warden the latest. A ninja build's
counts come the same way, read by Drover from ninja's status lines. With neither, progress is
elapsed time against the unit's expected time. It is advice for the window only: never a result,
never a limit.

**The account.** The owner: "One of the things I wanted unified with Warden/Drover is
'accounting': what test cases ran, how long each took, etc. [...] I want Warden to [...] collect
detailed feedback from everything that runs on its lanes."

- **For every case:** its name, the unit and job it ran in, its result, its wall time and CPU time where
  they can be told apart (a C harness that times nothing reports neither), the message and place of a
  failure, and whether it was retried.
- **Scheduling and accounting are separate.** A unit is what Warden starts; a case is what gets recorded. A
  vitest file is one unit and reports each of its tests; forty tiny tests grouped into one unit are forty
  cases.
- **Where the cases come from** is in design-runner section 6.6. A unit whose cases cannot be told apart is
  one case, and the account says so.
- **Volume.** A vitest suite of thousands of short tests alone has thousands of cases a run and
  dozens of runs a day. Warden keeps every case of recent runs, and for older ones a summary per
  case name (count, pass rate, typical and worst time). How long "recent" is, is a setting.

## 7. History and prediction

**As built:** Warden keeps each unit's last ten passing wall times in
memory and shows a unit's expected time and a job's expected end (`monitor-api.md` section 9).
It also keeps what ran in a SQLite file, and begins with the times that file
has (`history-store.md` section 8). Drover gets its units' times in the `welcome` and offers the longest chain first
([chain-order.md](chain-order.md)), and a one-lane unit that is short by its times is let through on a lane kept for a wide one. Not built: learned
weights, grouping, limits from history, test cases. The limits of the last paragraph are Drover's and are
built.

Per job: project, plan, selection and parameters, checkout, branch, commit, start, end, result, wall time,
CPU time, time its units spent waiting for lanes and for resources. Per unit: name, wall time, CPU time,
result, time waited, and the lanes in use on the machine while it ran. Per case: section 6.

**Keys.** A unit's history is kept under project, job and the unit's full name (`namespace/name`). A job's expected duration is kept
under project, job, and the selection and parameters it was run with, so that "all tests" and "one test",
or a suite's fast and slow tiers, are different entries.

Uses: the expected end shown in the window and in Drover's first line; weights and tool widths (4.2, 4.4);
**ordering** (Drover gets its units' recorded times in one answer at the start of a job and offers the
longest chains first, which replaces hand-kept tables of the order and works in a fresh worktree);
**grouping** of small cases into units (4.6); and trends across projects.

A unit with no history uses the expected time its plan gives, or is unknown. Old names age out. The store
is a SQLite file, and Warden's alone ([history-store.md](history-store.md)).

**Limits.** A job has a total CPU time and a wall time, and a unit may have its own of each; a
unit with none may use what the job has left (design-runner section 5.6). Drover enforces them,
since it holds the processes. Warden records which limit ended a unit or a job, and its history
is what shows a unit using many times its usual CPU time.

Built in Drover: wall limits; CPU time measured for each process's tree and CPU limits
enforced, of a unit and of the job, on Windows, on Linux (`linux.md`) and inside WSL (`wsl-cpu.md`). A process with slots reports its units'
CPU time as they run, and a unit that ends over its limit is `error`. Not built:
Warden's default limits for a job that names none, the limit from history, and any record at
Warden of which limit ended what (design-runner 5.6).

## 7a. Measurement as a service

The owner: "If somehow the server could execute the measurements for every client, then all
project would be at the same footing."

The `perf ab` of the vitest suite does measure CPU time (read in its sources); what costs it is
that it throws away every round taken under outside load, and one recorded sweep kept 5 rounds of
48.

1. **One way to measure.** Drover measures every unit the same way in every project.
2. **Every measurement carries its conditions**: the lanes in use on the machine while it ran.
3. **A measured unit can ask for a quiet core**: both logical processors of one core come out of the budget
   and the unit is bound to one of them, while each Drover keeps its own units off that core.
4. **Comparisons come from one store.**

Points 1 and 2 are in the first version. Point 3 stays in the design as a later addition, to be
decided from the records that points 1 and 2 produce.

**As built:** point 1, on Windows, on Linux and inside WSL for root. Of point 2, the history has the lanes in use as a unit began and
the machine's load every 10 s, and a run's own record has neither. Points 3 and 4 are not.

## 8. When things go wrong

### 8.1 Warden is not there, or is lost

The owner: "A worker detecting a stalled Warden is fine, but mostly just to terminate itself or
wait until a new warden pops up. I don't want to mess with 'failover to single lane'."

**As built:** a run that finds no Warden starts one; a broken pipe ends the job with exit code
3; a fault that can be pinned on one job ends that job only. Drover's half of the silent Warden
is built: the ping every 5 s from its main loop, the line after 10 s, the end after 5 minutes
with exit code 3, the sends that never block, the wait clock that stands still, and the gap of
2 s in Drover's own clock. Built otherwise: any message of Warden's counts as its answer, not a
`pong` only; the four figures are constants in `drover/run.py` and not settings; what is queued
when the job ends is given 2 s to be written. Warden's sends are off its loop: each connection
has a queue and a thread that writes it; a client whose message has stood unwritten for 60 s is
shown as "not reading" in `status` and in the log, and after 60 s more its connection is closed
and its job is one that lost its connection. Built otherwise: "not reading" is a write that
stands still, which is when the pipe is full, not any 60 s without a read; a stopping Warden
gives what is queued 2 s to be written. Every duration in Warden and Drover leaves out a
sleep and a hibernation (`lanebase/awake.py`, below). Not built: Warden's raised priority, and
the list of who must be gone.

- **At the start of a run** a run that finds no Warden starts one in the background and runs
  under it, and exits with code 3 only if that fails. One that finds a Warden stopping waits
  until it has gone and starts the next. A pipe that opens is Warden being there: a Drover that
  has connected and has no `welcome` yet waits for it, under the wait limit (4.7).
- **The pipe breaks in the middle of a run:** Warden is gone. Drover ends its units and exits with
  code 3. Nothing is resumed. A killed Warden's pipe breaks within 75 ms (measured), so a crash needs
  no ping.
- **A fault inside Warden.** An exception raised while Warden handles a message from one
  connection is written to the log with its traceback, under `FAULT`; that connection is closed
  and Warden goes on. The job is then one that lost its connection. So it is with an exception in
  the threads that read and write one connection, and a client that cannot be taken is left while
  the listening goes on (`connections.py`). An exception anywhere else (the clock's tick, a
  connection's end, another thread) ends Warden, under `CRASHED`, and with it every job; but a step
  that only shows or records ends nothing, wherever it is (`Server._shown`).
- **A client that sends without a pause** holds nobody up: the loop makes its pass after 50 ms of
  messages though more are there, and reads no more than 8 messages of a connection ahead.
- **Warden is silent, and the pipe is whole** (the owner: "Yes, wait it out"). A short silence is
  not loss: a loaded machine, sleep, or the owner in a debugger would otherwise end every queued
  job.
  - Every Drover pings every 5 s, whether or not it has units running.
  - It measures silence only after it has read everything waiting in the pipe, so that its own delay is
    not taken for Warden's.
  - After 10 s without an answer it says so on the console and goes on: its running units run, and it
    can start nothing, since no `go` comes. Its wait clock stands still (4.7).
  - It ends the job when the pipe breaks, or when the silence has lasted 5 minutes (a debugging
    session may well be longer, and the owner may want it so).
  - **Drover never blocks on what it sends.** While Warden does not read, `done` and `cases` lines
    queue in Drover's memory and are sent by a thread of their own.
- **Warden must not stall on its clients.** Warden never blocks on a write to a client: each
  connection has a queue and a thread of its own that writes. Its file work (the log, a job's
  temporary folder, the renaming aside, the reading of settings) stays on the loop, as a known
  limit (the owner: "Yes, sends only"): a log written through a queue can lose its last lines
  before a crash. A Drover that has read nothing for 60 s while lines wait for it is shown in the
  window as "not reading"; after 60 s more its connection is closed, and its job ends as section
  8.2 says. A Drover stopped in a debugger is that case, and the owner will meet it. Warden is to
  raise its own priority above normal; Drover runs at normal.
- **Warden's clocks count only the time Warden was running.** When it finds a gap of more than 2 s in
  its own clock (a debugger, sleep and resume), every grace and every wait it was timing starts anew,
  and allowances are not charged for the gap. Otherwise it would wake to find every grace run out.
  **Drover's clocks go by the same rule**: a gap of more than 2 s in its own clock restarts its
  count of Warden's silence and of a start's 120 s, and is left out of the wait clock.
- **As built: every duration in Warden and Drover leaves out a sleep and a hibernation** (release
  0.18.2; the owner, 2026-12-13: "A, then B if needed"). On Windows `time.perf_counter` and
  `time.monotonic` are both `QueryPerformanceCounter`, which counts a sleep; on a machine with
  Modern Standby, as this one, so does the "unbiased" interrupt time (measured 2026-12-13: no
  difference over a day with ten hours of standby). `lanebase/awake.py` is the clock every
  duration goes by: a thread of its own, time critical (priority 15), looks at the clock four times a
  second, and a step of more than 10 s between two looks counts for nothing. That covers a
  unit's and a job's wall time and their limits, what Warden records as a unit's time, a job's
  and a grant's age, the wait clock, Warden's "not reading" and its silences. Timestamps stay
  on the machine's clock. Not covered: a process starved of the processor for more than 10 s,
  its looking thread too, is taken for one that slept; a Modern Standby that lets the processes
  run in bursts of less than 10 s apart is counted as time awake (then B: Windows' own record of
  standby and hibernation). A passing run during which Warden found a gap is kept in no
  expected time, in memory or in the file (the owner: "Drop them"; `awake.slept_since`; in
  release 0.18.3); its record is as any other's. Two loop checks are kept as they were: `CLOCK_GAP` in Drover (2 s)
  and in Warden (5 s), for a loop that stood still while its process ran.

**A restarted Warden starts clean, and first makes sure it can.** (Not built, but for the
emptying of the root, which goes entry by entry and leaves what is in use, section 5b. In
practice a Warden that ends takes its jobs with it: each Drover sees the pipe break and ends its
processes. What is not covered is a Drover that did not notice, and what a job left inside
WSL.) A job can be alive when Warden starts: the owner kills a stalled Warden and starts
another; a Drover stopped in a debugger has not noticed; a job inside WSL has left processes
behind.

- **A list of who must be gone.** Warden keeps one small file with the process id and start time of
  every connected Drover, whether its job uses WSL, and the names of the project-wide and machine-wide
  resources it declared or asked for. An entry is written before that job's `welcome`
  is sent, and removed at the job's end. It is not a journal of jobs: nothing is resumed from it.
- A fresh Warden reads it before it sends the first `welcome` and before it removes anything. For each
  process in it that still exists, it waits, shows it in the window, and after the grace of 30 s ends
  it. For a listed job that used WSL it keeps that job's exclusive resources for the time section
  8.2 gives.
- **Then the temporary root is renamed aside** and removed in the background, so that Warden is not deaf
  while tens of gigabytes go. Measured ([environment-probes.md](environment-probes.md) 7b): a
  directory cannot be renamed while a file below it is open, or while a process has its current
  directory below it. So the rename fails only when something is still alive, which is the case to
  be told about.
- **Desktop names carry a mark of the Warden that made them**, so that a fresh Warden never opens an old
  one by making one of the same name.
- **A standalone Drover keeps its own root** (`%TEMP%\drover`), which Warden never empties.

What it costs: a Warden crash ends every running job, a long batch near its end included. The owner accepts
that, and the remedy is to fix Warden.

### 8.2 A Drover dies, or hangs

The connection closes without a goodbye. Warden must not free the job's lanes and resources while its units
may still be running.

**As built:** the Windows half, Drover's watchdog, and Warden's end of a Drover that has pinged
and sends nothing (all below). Inside WSL each copy has a cgroup, for a user who is root, by which its Drover ends it and reads
its CPU time (`wsl-cpu.md`). Not built: what ends it where that Drover was killed.

- **On Windows**, Drover keeps its units in a job object that is ended when Drover goes. Built:
  Drover puts itself in one, so every process it starts is in it, with or without Warden. What
  follows: a process that a unit leaves running on purpose ends with Drover; an `mspdbsrv.exe`
  that a unit starts is the job's own, by an endpoint Drover sets ([mspdbsrv.md](mspdbsrv.md)).
  Warden opens Drover's process at `hello` and frees nothing until that process has exited.
  But what the job only waited for holds up nobody from the moment its connection goes:
  what it asked to hold for its run, more lanes for its builds
  (`dispatch.Warden.lost`).
- **A Drover that does not exit** would keep everything for ever: its lanes, its tree, `afd`,
  its desktops; and a drain would never finish. So the window shows a job with no connection,
  with its process id, and after a grace of 30 s Warden ends that process (the owner: "Yes,
  after a grace"); its job object then ends the units. This is the second thing Warden ever
  ends, after a service, and it is a process of ours and not a unit.
  - **Measured and built:** a process outside the app may end one inside it
    ([environment-probes.md](environment-probes.md) 7a). Warden ends the Drover with exit code 3,
    the code of a job that lost its Warden; `status` says in how many seconds. If ending it is
    not allowed, Warden says so and the job keeps what it has.
- **In Drover:** every wait has a limit; the path that ends a job closes no pipe and joins no thread
  that can block; and a watchdog thread ends the process outright if that path takes more than a few
  seconds.
  - **As built:** the path that ends a job still ends processes, closes files and joins
    threads, and a watchdog thread stands over it. Each step has 15 s: ending each process,
    reading the CPU time, closing the builds and locks, ending each service of a run alone (25 s,
    since its `stop` command has 10), taking leave of Warden, writing the result; so has a
    refusal before the job began. A step that takes longer has the watchdog say so on standard
    error and end the process, with the exit code the job was heading for (3 for a lost Warden,
    4 for the wait limit, otherwise 2) and no result written. The job's folders are removed after
    the result is written (30 s more inside WSL, 60 s for the folder on Windows); a removal that
    stands still ends the process with the job's own exit code, the folder left behind. The
    watchdog counts by its own looks, one look for a second at most, so a machine that slept is
    not taken for a hang. It does not watch the job's main loop: that is Warden's part.
- **A Drover that hangs with its connection whole.** Drover's pings come from its main loop
  (8.1), so a Drover that has pinged and then sends nothing is not running that loop. Warden
  shows it after 60 s, in the log and in `status` (`silent`, with `ends_in`), and after 5 minutes
  of silence ends its process with exit code 3, as it ends one whose connection is gone; the job
  object ends the units. The 5 minutes are `silence` in the settings file (30 or more, or `null`
  for never), read again on a reload. Whatever the job sends counts, not a ping only. A Drover
  that has never pinged is not judged: one from before release 0.7.1 sends no ping, and one that
  hangs before its first ping is not caught. A gap of more than 5 s between two of Warden's looks
  at its clock is left out of every job's silence, so a machine that slept ends nothing. A Drover
  stopped in a debugger for 5 minutes is ended. So is one whose own output is not read for 5
  minutes, since printing is done on its main loop.
- **Inside WSL** the job object does not reach (measured: it saw 0.06 s of 4.0 s of Linux CPU), and
  ending `wsl.exe` ends a process's session and nothing that has left it (measured). The Linux
  Drover cannot be relied on to end its units, since it is killed with its channel. Proposed,
  untried: each job's Linux side runs in a cgroup of its own, which the Windows Drover, or Warden, ends
  with `cgroup.kill` by a second short `wsl.exe` call; the same cgroup gives the job's Linux CPU time (built since for each copy, by
  the Windows Drover alone).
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
  why its run is slow is to kill it.
- Whether Drover does die with a timed-out command must be probed.

**As built:** `python -m drover status`, and `status --watch [SECONDS]`, which prints it in
place as Warden pushes what changes (`spec/monitor.md`). Not built: the expected duration in the first line, which names the job, says whether
Warden was found and where the logs go; `drover wait`; any watch by Drover of the process that
started it. Drover's processes end with it by its job object (8.2).

### 8.5 Running with no Warden on purpose

The standalone switch makes a Drover run at a stated width and never look for Warden; it then decides its
own units' starts, and resources are checked within that one run. It is for a machine that has no Warden,
and the deliberate way out when Warden is broken and something must be run. Not expected to be used here.

**As built:** `python -m drover run JOBFILE --alone`, or the variable `DROVER_STANDALONE`. The
width is `--width N`, else the variable's number, else three quarters of the logical
processors. The rules of section 4 decide its starts, in Drover's own process, with this job as the only one
([alone-dispatch.md](alone-dispatch.md)). A project-wide or machine-wide resource is then a named mutex of Windows, or a lock file on Linux, with a
count of one between runs, seen by other runs alone and not by Warden. Such a run is outside Warden's
account, which is why `--width N` under Warden exists (4.3). On Windows both are for special circumstances
only; on Linux, where there is no Warden, every run goes so by itself, a project's CI among them ([linux.md](linux.md)).

## 9. Adoption by degrees

| Degree | The job file | What the project gets |
|---|---|---|
| 0. One wrapped unit | The existing entry point, unchanged, as one plain process with a declared weight | It appears in the window and the account; it starts when its weight fits |
| 1. One tool with a width | The same, with the argument or variable that takes a width, and a least and most | A width that fits the machine at the moment it starts |
| 2. Real units | Processes that list the project's units, with their needs and dependencies | Rebalancing at every unit's end, real progress, per-case accounting, ordering from history |

At degree 0 a job that takes 15 processors still takes them once started, and the owner's aim, small units
handed to the first free lane, exists for a project only at degree 2. Degrees 0 and 1 are steps.

Knobs that make degree 1 possible vary by project: a variable such as `VITEST_MAX_WORKERS`, an
argument such as `--jobs` or `-j N`; some test pools and builds have none. Every plain process
finds the width it was granted in `DROVER_WIDTH`, so a knob needs no argument of its own.

Each project's move is made from a session the owner starts in that project.

The prototype is the routine way to
run. Still open: desktops, memory inside WSL.

## 10. Lookout, the window

**As built:** Lookout, in C (`lookout/`), by the design in `lookout.md`, which has three views
and no controls, and replaces the one view described below. It shows the waiting units by name, the lanes by
number and the past, as far back as the history goes.
`python -m drover status --watch` prints, in a terminal, the budget, the
lanes in use and the most so far, whether Warden is stopping, each job with its lanes, running
units and what it waits for, each service, and the folders being removed. Of the controls,
drain exists as `warden --stop` and the budget as the settings file with `--reload`; there is
no pause; a Drover whose connection is gone is ended by Warden after the grace, with no control.

One small stay-on-top window. A line per job: project and plan, checkout, a progress bar with units done of
total, lanes in use, what it is waiting for and who holds it, paused or not, elapsed and expected time. A
footer: budget, lanes in use, jobs waiting, space being reclaimed, and whether Warden is draining.

Controls: pause or resume a job; change the budget; drain; and, for a job whose connection is
gone, its Drover's process id and a control to end it (section 8.2).

Also shown: lanes kept for a wide unit and for whom; lanes over budget; the jobs that wait on
something a paused job holds; the same state as text, for sessions (`drover status`, section 8.4).

## 11. What it deliberately does not do

- It does not start a job's processes, and does not end or suspend a job's units. It starts,
  holds and stops the services of section 5a. It ends a Drover only when that Drover's connection
  is gone or it hangs (section 8.2).
- It does not interrupt a unit to rebalance. It asks back only the tokens of a ninja build (4.5).
- It does not start itself again after a crash: the next run, or the next logon, does.
- It does not limit memory or disk, though a counted resource can stand in for either.
- It does not constrain what does not take part: the IDEs the owner runs by hand, the sessions themselves.
- It does not survive its own end with jobs in hand; another can take them over while it runs
  ([replace-under-jobs.md](replace-under-jobs.md)).
- It is one machine, one user.

## 12. Open points

### 12a. Asked of the owner

None open. The owner's answers are in the text and in [owner-decisions.md](owner-decisions.md).
The findings that argue against a decision of the owner's, not acted on, are in
[cdr-summary.md](cdr-summary.md).

### 12b. Not designed, or untried

- **Section 4 has run in a simulator and in daily use** by the projects' jobs. What daily use has
  not shown: a build beside a wide unit over the pipe, lanes kept for a wide unit. The code has been reviewed four times since the simulator (`review-0.17.2.md` and those after it).
- **A burst is averaged away.** A unit of ten threads for a few seconds learns a weight of three;
  only its declaration says otherwise.
- **What a timing-sensitive unit gets** beyond a whole lane and no overdraft beside it. A native C
  IDE's Python test runner wants one shard kept out of the busiest stretch of a run; 12 lanes on
  8 cores means its sibling logical processor is busy.
- **A leftover is no longer seen**, since Warden removes every unit's temporary directory. Drover
  warns of a directory that is not empty at `done` and records it, also under Warden. Making it a
  failure, by the job's choice, is not built.
- **A hang that holds a machine-wide resource blocks other jobs** until its own job's wall limit.
  A unit that names none, in a job that names none, has the settings' `wall`, 2 hours.
- **Containment inside WSL** for a user who is not root, and for a job whose Drover was killed (8.2).
- **Memory and disk** are not budgeted. WSL has 8 GB for every job that uses it; a counted
  resource can stand in.
- **Services** (section 5a): not tried, more than one service with lanes in one job. Not decided:
  whether a service that dies is started again for the jobs that hold it; whether a service that
  says `"busy": "start"` may stand above the lanes that system load has raised.

Not chosen: Warden's final language (the prototype is Python), and how Drover is installed. The remaining open points of the design are in
design-runner section 11.

### 12c. Turned up by the comparison with the code

None open.

## 13. What changed

Nothing is kept here: the history of the text is in `git log`, and what the reviews found is in
[cdr-summary.md](cdr-summary.md).
