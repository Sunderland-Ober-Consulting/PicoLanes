# Design: Warden, the job server

**Draft 6, revised after two reviews and run in a simulator, 2026-11-29. Not approved.** It rests on the owner's decisions in `CLAUDE.md` and on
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

## 1. What it is

One long-lived process per user on the machine. Every build and test run that takes part is executed by a
Drover, which connects to Warden and stays connected for as long as the run lasts. Warden:

1. says **when each unit may start**, so that the units running at any moment fit a machine-wide **budget**
   of lanes (one lane is one logical processor's worth of work);
2. grants **named resources** with that same decision: exclusive ones such as the Afd device, shared ones,
   counted ones;
3. brokers **desktops and temporary directories**, and takes them back when the job is over;
4. receives a full **account** of what ran, from every job, and shows all jobs in one window;
5. keeps a **history** of jobs, units and test cases, and uses it to predict and to order.

**Changed on 2026-12-02, and not yet worked into this text: Warden starts services itself, at a
job's request (owner: "Yes, reverse it for services only"). Section 5a's hand-over from Drover is
superseded.** It starts nothing, and it enforces nothing by force. The one thing it ever ends is a service that a job
handed to it for safekeeping (section 5a), and, since 2026-11-29, a Drover that has lost its
connection and does not exit (section 8.2; owner: "Yes, after a grace"). A process that does not take part is not constrained, which is
why the budget is smaller than the machine.

**A job needs Warden** (owner, 2026-11-28: "We write Warden, we use Warden, if it stalls we debug it and fix
it"). There is no fallback to running without it and no private width a job may use on its own. This is a
developer's machine, not a data centre.

## 2. Terms

- **Job**: one run of one job file by one Drover. One job has one connection to Warden, held for its
  life: its **lease**. Nothing else is a job: a tool with a runner of its own, such as vitest, takes part
  only as a process under Drover (owner, 2026-11-28).
- **Unit**: a piece of work that Drover starts on Warden's word. It has a stable name, a **weight** (how
  many lanes it occupies while running; 1 unless said otherwise) and the resources it needs. Its full
  name is `namespace/name`; the namespace is by default its process's name (owner, 2026-11-28).
- **Case**: one test case, the smallest thing accounted for. A unit contains one case or many.
- **Lane**: one logical processor's worth of work. A lane is in use exactly while a grant of Warden's
  is open (section 4.1).
- **Budget**: the lanes that may be in use at once. Default 12 of the 16 logical processors (owner,
  2026-11-27), changeable from the window.

## 3. Parts, and where Warden runs

| Part | What it is |
|---|---|
| Warden | One process: the dispatcher, the brokers, the account and the history |
| Lookout | The stay-on-top window: a separate program that connects like a client and subscribes to Warden's state. Warden runs with it closed |
| Drover | The shared runner, one per job: a Python package ([design-runner.md](design-runner.md)) |

**Starting, and staying up.**
- Warden is started at logon (owner, 2026-11-27) and never by a client: a process started from a session
  cannot leave the Claude desktop app's job (measured).
- The logon start is a scheduled task, installed once by the owner from outside the app, set to start
  Warden again if it fails. Nothing waits for that restart (section 8); it only shortens the time before
  the next run can start.
- **Only one Warden.** It opens its pipe as the first instance; a second one finds the pipe taken and exits.
- **Upgrades happen when it is quiet.** Warden takes a `drain` order: accept no new job, let the running
  ones finish, then exit.

**Reaching it** (measured on 2026-11-27):
- **A Windows named pipe**, `\\.\pipe\warden.<user>`. It connects across the app's boundary in both
  directions, is the fastest of the three transports tried (26 µs round trip), needs no port, and gives
  Warden the client's process id. A killed client's connection breaks at once.
- **Files.** Only files the app itself creates under `%LOCALAPPDATA%` are redirected. Warden, outside the
  app, keeps its history at the real path, and no client reads it. Warden and Drover must be installed from
  outside the app for the same reason.
- **WSL.** Warden's budget covers the virtual machine too: WSL sees all 16 logical processors, so work
  there uses the same cores. A Linux process cannot connect to a Windows server here (NAT mode; mirrored
  networking needs Windows 11), so a Drover inside WSL reaches Warden either through the Windows Drover
  that started it or through a small Windows relay started by interop (design-runner sections 7 and 7a).

## 4. Dispatch

Draft 5 gave five rules that each decided a `go` and never said which won, and an account of lanes that
did not close (`cdr-allocation.md`, `cdr-failures.md` F1). This section is rewritten as one order, and
every lane has a stated beginning and end. Where the rewrite changed something the owner had decided
or seen, it was put as a question (section 12a); the answers are marked in the text with their date.
The section was then reviewed twice ([cdr6-review.md](cdr6-review.md), R1 to R15;
[cdr6-review-2.md](cdr6-review-2.md), T1 to T15) and revised each time; section 13 says what each
finding changed.

**Sections 4.1 to 4.5 and the waiting rules of section 5 are also code**: `sim/dispatch.py`, which
decides and does nothing else, and `sim/world.py`, which feeds it jobs made of numbers. Twenty
scenarios from the reviews run as tests ([dispatch-sim.md](dispatch-sim.md)). Where this text and
that code differ, the code is what was tried. Process starts, what a process holds, `wanted`, the
cycle check, the wait clock and everything in section 8 are not in it.

**Every figure in this section is a setting, and every one is the designer's guess** until the
prototype has run: 5 s, 10 s, 30 s, 60 s, 2 minutes, 30 minutes, 2 lanes. Section 4.8 lists them.

### 4.1 Offer, go, and the end of a grant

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
within 120 s, which is what the runner without Warden does today, and says `gone`.

**Nothing is interrupted**, with one exception: a ninja build's tokens, which exist to be asked back
(4.5). A unit that is running stays where it is, so a job picks up lanes only as fast as units end, which
is why units must be small.

### 4.2 What the budget counts

- **In use** is the weights of all open grants, plus lanes kept for a wide unit (4.4).
- **A weight** is what the offer declares, 1 if it declares nothing. History corrects it upwards only: a
  learned weight is the unit's CPU time over its wall time in runs made within the budget, rounded up,
  and is never below 1 and never below what was declared. A unit whose work is done elsewhere (a
  `wsl.exe` wrapper, a unit served by the LLVM cache server) would otherwise learn a weight near zero.
  A unit that uses many threads in bursts is still averaged down; only its declaration says otherwise.
- **A weight above the budget is refused at the offer**, with `no` and the reason; so is a least width
  above it. A unit already on offer when the budget is lowered below its weight is not refused: it
  waits, the window and Drover's console say why, and it starts when the budget allows it.
- **A lowered budget takes effect as grants end**, and at once for a ninja build, whose tokens are asked
  back (4.5). The window shows "over budget" and for about how long. Drover is told the new budget.
- **Not counted, and said here so that nobody is surprised:**
  - vitest's forks load before the gate. Until the plug-in gates the creation of a fork, a vitest
    process is offered as a tool with a width, not as units (`cdr-fit-vitest-project-page.md`, Z7);
  - a link with code generation threads uses several processors on one token;
  - whatever does not take part.
- **ide-project's suite cannot be wrapped whole.** It runs 15 threads and has no argument that takes a
  width, and 15 is above the budget. It takes part as one process with slots
  ([fit-ide-project-flag.md](fit-ide-project-flag.md)) or not at all.

### 4.3 Who gets a free lane: one order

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

### 4.4 Wide units, tools with a width, and the overdraft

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
  free lanes that no other job has a ready unit for, up to its most. The lanes are the tool's until it
  ends. A first version gave it only what was free at the instant of its `go`, which on a machine of
  small units is one lane for its whole run (R6).
- **The overdraft** is 2 lanes for the whole machine, out of the 4 processors of headroom. It is spent
  in two cases only:
  1. a job within its allowance whose first unit, of weight 1, has waited 5 s for a lane: one lane.
     Not while lanes are kept for a wide unit;
  2. a wide unit for which lanes are kept, when the overdraft covers what is still missing. Its `go`
     is the spending.

  While more lanes are in use than the budget, nothing is granted, so the overdraft is repaid from the
  next lanes that free. None is spent while a `sensitive` unit runs.
- **A process that runs several units at once** (slots) needs nothing here: each of its units has its
  own grant.

### 4.5 A ninja build

Built into the runner without Warden and tried on a toy build on 2026-11-29 ([ninja-toy.md](ninja-toy.md)).
What follows carries that over to Warden. **Everything said here about messages is untried**: the trial
ran inside one process, with no pipe between the one who wants a lane and the one who holds the tokens.

- **The build is one unit of weight 1**, the slot ninja always has.
- **Each further lane is a token.** While the build runs, Drover offers tokens, at most the budget less
  one. A token's `go` lets Drover put one token into the build's semaphore; the lane is the job's like
  any other, and is counted until Drover has the token back in its hands and says `done`.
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
  1.13, or one a wrapper gives `-j`. It is ended at its first status line, and by then it has started
  as many edges as it likes, 18 on this machine (measured); they run until the first of them ends.
- When the build ends, Drover says `done` for every token still out, withdraws its token offers, and
  says `void` for a `go` that comes after.
- **Not measured:** whether ninja puts a token back into the semaphore between two edges and takes it
  again. If it does, a token in use could be taken for one it had passed over.

### 4.6 How small a unit should be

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

- **A paused job gets no `go`.** Its running units run on, and it keeps everything it holds, but for a
  ninja build's tokens, which are asked back (4.5). The window shows the lanes it still uses and the
  jobs that wait for something it holds. After 2 minutes of pause Warden tells its Drover to close idle
  copies, which gives back what those processes hold.
- **Drain** refuses every `hello` not yet answered with `welcome`, lets the welcomed jobs finish, ends
  the hold-on periods of services, and then exits. The window shows what it is waiting for: a paused job
  holds a drain up, and says so.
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

| Setting | Value | Where |
|---|---|---|
| The budget | 12 lanes (owner, 2026-11-27) | 4.2 |
| The allowance | 30 lane-seconds for each job (owner, 2026-11-28) | 4.3 |
| A wide unit waits before lanes are kept for it | 5 s | 4.4 |
| Lanes are kept for | 30 s at most | 4.4 |
| A unit let through while lanes are kept | expected time of 2 s at most | 4.4 |
| The overdraft | 2 lanes; after 5 s of waiting | 4.4 |
| A start must have listed within | 120 s | 4.1 |
| Idle copies of a paused job are closed after | 2 minutes | 4.7 |
| The wait limit | 30 minutes | 4.7 |
| A unit needing several resources waits before it stops them | 10 s | 5 |
| A stop is lifted while another resource it needs is held for more than | 60 s | 5 |
| A copy without a unit is closed, once wanted, after | 30 s | 5 |
| A Drover says Warden is silent after | 10 s; it ends its job after 5 minutes | 8.1 |
| A gap in a clock that restarts what it was timing | 2 s | 8.1 |
| A Drover that does not read is shown after | 60 s, and closed after 60 s more | 8.1 |
| The grace before Warden ends a Drover | 30 s | 8.1, 8.2 |

The first two are the owner's. The rest are the designer's guesses and have never been tried.

## 5. Named resources

A resource has a name and a count. A lock is a resource of count one.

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
  of 451 s. A holder with no expected time is taken to end soon.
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

The owner (2026-11-28), on tbbroker and the LLVM cache server: "Let's have per-Job resources, managed by
Warden, that can live while any of the job's units are executing. These resources are released always when
the job end by the warden." And, on who starts them: "It doesn't have to and I'd rather it wouldn't. Drover
starts a suspended process based on a command in the job, passes it to Warden, which holds onto the process
until the job is over, then terminates it 'cleanly'."

1. **The job file's header names the service**: its command, how to tell it is ready, how to ask it to stop.
2. **Drover asks Warden for it** when the job starts. Warden answers "start it" or "it is already held; use
   it".
3. **To start it, Drover creates the process suspended**, outside the job objects of its units, and passes
   it to Warden. Warden takes hold of it (a handle, and a job object of its own round the service's tree)
   and only then is it let run.
4. **Warden holds it until the job is over**, then ends it cleanly: it asks the service to stop in the
   service's own way, waits a short time, and ends its tree if it has not gone.
5. **When several jobs need the same service**, Warden keeps it until the last of them is over, and then
   for a **hold-on period** set in the service's declaration (owner, 2026-11-28), so that the next job finds
   it warm. The LLVM cache server and tbbroker both allow only one instance.

**A limit to know about.** A service started by a Drover lives in that Drover's session: in the Claude
desktop app's job and in the job its command runs in. If that session's command is killed, or the app
closes, the service may go with it, under any other job that shares it. Whether it does is on the
prototype's list. The LLVM cache server is restarted by the next caller that finds it gone.

## 5b. Desktops and temporary directories

The owner (2026-11-28): "I think Warden should broker desktops, lanes and temp directories. We have a huge
problem with temp directories staying behind, sometimes occupying 10s of gigabytes. As long as Warden is
alive, no temp dir will outlive its job." And: "Stand-alone tbbroker is still useful for other people who
work on the docs repo, if they don't wish to install Drover. However, Drover should handle desktop leasing."

Warden is the broker: it hands these out, knows who has them, and takes them back. Drover asks on a unit's
behalf and sets the unit up; a unit never talks to a broker.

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

**Desktops.**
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
- To verify in the prototype: that a Warden started by a logon task can create desktops that a session's
  processes can use.

## 6. Progress and the account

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

## 8. When things go wrong

### 8.1 Warden is not there, or is lost

The owner (2026-11-28): "A worker detecting a stalled Warden is fine, but mostly just to terminate itself or
wait until a new warden pops up. I don't want to mess with 'failover to single lane'."

- **At the start of a run:** Drover says at once that Warden cannot be reached, waits a short, settable
  time for it to appear, and then exits with an exit code of its own. A pipe that opens is Warden
  being there: a Drover that has connected and has no `welcome` yet waits for it, since a fresh Warden
  may be seeing the last one's jobs out.
- **The pipe breaks in the middle of a run:** Warden is gone. Drover ends its units and exits with that
  same code. Nothing is resumed. A killed Warden's pipe breaks within 75 ms (measured), so a crash needs
  no ping.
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
- **Warden must not stall on its clients or its disk.** The pipe is served by a thread that does no file
  work. Warden never blocks on a write to a client. A Drover that has read nothing for 60 s while lines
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

**A restarted Warden starts clean, and first makes sure it can** (F3). Draft 5 assumed no job could be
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

- **On Windows**, Drover is to keep its units in a job object that is ended when Drover goes. That is
  not built: today's runner ends its processes when a run ends, and not if it is itself killed. The
  calls are measured to work from Python (P6). Warden frees nothing until Drover's process has exited.
- **A Drover that does not exit** (F5) used to keep everything for ever: its lanes, its tree, `afd`, its
  desktops; and a drain never finished. Now the window shows a job with no connection, with its process
  id. After a grace of 30 s Warden ends that process (owner, 2026-11-29: "Yes, after a grace"); its job
  object then ends the units. This is the second thing Warden ever ends, after a service, and it is a
  process of ours and not a unit.
  - **Not measured: that Warden can.** The probe opened a client's process with the rights to wait for
    it and to query it. Whether a Warden started by a logon task may end a process inside the app is
    the first thing to probe. If it may not, what is left is the window's control and the owner's hand.
- **In Drover:** every wait has a limit; the path that ends a job closes no pipe and joins no thread
  that can block; and a watchdog thread ends the process outright if that path takes more than a few
  seconds.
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

### 8.5 Running with no Warden on purpose

The standalone switch makes a Drover run at a stated width and never look for Warden; it then decides its
own units' starts, and resources are checked within that one run. It is for a machine that has no Warden,
and the deliberate way out when Warden is broken and something must be run. Not expected to be used here
(owner, 2026-11-27). It exists: `python -m drover run` (`python/README.md`).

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
exists for ide-project's test pool, the docs build, or win32-project's build.

Each project's move is made from a session the owner starts in that project (owner, 2026-11-28).

**The order of building** (owner, 2026-11-29: "Full prototype"). The prototype stays as planned: a
throwaway Warden, Lookout and Drover that try the whole design at once, with wsl-project's batch as the
first job (design-runner section 12). The reviewer's staging was put to the owner and not taken: a first
Warden of lanes and named locks only, with every project wrapped whole before any gets units (S1, S2).
What follows from the choice: the parts draft 6 does not answer are in the prototype's scope, and it is
the prototype that has to settle them: services and their hand-over (P1, F10), temporary directories
(F12), desktops, memory inside WSL (F11) and the history store.

## 10. Lookout, the window

One small stay-on-top window. A line per job: project and plan, checkout, a progress bar with units done of
total, lanes in use, what it is waiting for and who holds it, paused or not, elapsed and expected time. A
footer: budget, lanes in use, jobs waiting, space being reclaimed, and whether Warden is draining.

Controls (owner, 2026-11-27): pause or resume a job; change the budget. Added here: drain; and, for a
job whose connection is gone, its Drover's process id and a control to end it (section 8.2).

Added in draft 6: lanes kept for a wide unit and for whom; lanes over budget; the jobs that wait on
something a paused job holds; the same state as text, for sessions (`drover status`, section 8.4).

## 11. What it deliberately does not do

- It does not start processes, and does not end or suspend a job's units. It holds, and at the job's end
  stops, the services of section 5a. It ends a Drover only when that Drover's connection is gone
  (section 8.2).
- It does not interrupt a unit to rebalance. It asks back only the tokens of a ninja build (4.5).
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

- **Section 4 has run only in a simulator.** No Warden exists. `sim/` runs the dispatch rules on jobs
  made of numbers, with twenty scenarios as tests; nothing in it starts a process or sends a message
  over a pipe, and its ninja is a model of what was measured. The text written after the second
  review has had no review of its own.
- **Two things were to be probed before anything was built on them** (R14), and were on
  2026-12-01 ([environment-probes.md](environment-probes.md) section 7): a process outside the
  app may end one inside it, and what Drover's job object holds goes with it (8.2); a directory
  with an open file below it cannot be renamed (8.1). A logon task itself was not tried.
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
- **Services** (section 5a): a service handed to Warden cannot leave the session's job as designed (P1,
  measured), and the way out the reviewer proposes argues against a decision of the owner's. `services`
  has no form in the spec (open point 9).

Not chosen: Warden's language, and the format of its history store. The remaining open points of the
design are in design-runner section 11.

## 13. What changed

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
