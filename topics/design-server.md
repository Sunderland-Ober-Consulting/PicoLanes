# Design: Warden, the job server

**Draft 5, 2026-11-29. Not approved.** It rests on the owner's decisions in `CLAUDE.md` and on
[inventory-synthesis.md](inventory-synthesis.md). Jobs reach Warden through the shared runner, Drover
([design-runner.md](design-runner.md)); the messages are in [design-protocol.md](design-protocol.md); the
machine's facts are in [environment-probes.md](environment-probes.md) and what exists elsewhere in
[prior-art.md](prior-art.md).

Draft 2 answered an adversarial review ([design-review.md](design-review.md)) and three paper trials
([plan-wsl-project.md](plan-wsl-project.md), [fit-ide-project-win32-project.md](fit-ide-project-win32-project.md),
[fit-docs-vitest-project-page.md](fit-docs-vitest-project-page.md)). Draft 3 follows two decisions of the owner's on
2026-11-28 that make the whole thing smaller: Warden decides each unit's start, and a job needs Warden.
Draft 5 follows the decisions made since about what a project writes against, which is now specified in
[../spec/](../spec/README.md); `spec/` is right wherever this file differs. Section 13 lists what changed.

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

It starts nothing, and it enforces nothing by force. The one thing it ever ends is a service that a job
handed to it for safekeeping (section 5a). A process that does not take part is not constrained, which is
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
- **Lane**: one logical processor's worth of work. A lane is in use exactly while a unit that Warden
  started is running.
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

### 4.1 Offer, go, done

- **Drover keeps the job's queue.** It knows the job file, the units its processes listed, the
  dependencies, the retries and the results (design-runner sections 4 and 5).
- **Starting a process is offered like a unit.** Loading a process, or a further copy of one, is work, so
  it too waits for `go`.
- **It offers Warden the units that are ready to run**, in the order it would like them started, each with
  its weight, the resources it needs and its expected time. It keeps a window of them on offer (a couple of
  dozen), topping it up as units finish.
- **Warden answers `go` for one unit at a time**: start this one now. With that word come the unit's
  resources, its desktop if it asked for one, and for a tool that takes a width, the width.
- **Drover starts the unit, and reports `done`** with its result, its times and its cases. The lanes and the
  unit's resources are free from that moment.

Nothing has to be counted, reported back or reconciled: a lane is in use exactly while a named unit that
Warden started is running. Draft 2 had Warden hand out a number of lanes and Drover report what it held;
the review found most of its faults in that bookkeeping.

**Nothing is interrupted.** A unit that is running stays where it is. Lanes that come free go to units that
are waiting. So a job picks up new lanes only as fast as units end, which is why units must be small, and
why a long unit's part of a run cannot speed up at all.

### 4.2 Whose unit goes next: fair share, small first

When a lane is free and several jobs have units on offer:

1. **Small first, by an allowance** (owner, 2026-11-28). A job that has used less than 30 lane-seconds so
   far is served before the others. A targeted test of a few seconds never waits behind a long suite; a
   long suite uses up its allowance in its first seconds and joins the rest.
2. **Fair share for the rest.** The lane goes to the job with the fewest lanes in use.
3. **Within the job**, the first unit in the order Drover offered that can start now: its resources are
   free and its weight fits. A unit waiting for a resource does not hold up the ones behind it.

**A new job when every lane is busy.** With the rules above it gets the next lane that comes free, which is
soon if units are small. If long units hold every lane, Warden may start a new job's first unit over
budget, out of the four processors of headroom. This is a setting of Warden's, not something a runner
does.

A paused job (from the window) simply gets no `go` until it is resumed.

### 4.3 Wide units and tools

- **A unit with a weight above one** starts when that many lanes are free for its job. Warden holds lanes
  back for a wide unit at the head of a job's offer, so that a stream of narrow units cannot starve it.
- **A unit wider than its job's share will ever be** (a weight of 4 beside five other jobs) starts when the
  job is running nothing else, and is counted at its true weight. Warden gives others less until it ends.
- **A tool that takes its width once** (ninja 1.12.1, a `--jobs` argument) is offered with a least and a
  most width. Warden's `go` gives it a width between the two: the job's even share of the budget at that
  moment, raised to the least; and for a tool expected to be short, up to the most. Those lanes are the
  tool's until it ends.
- **A process that runs several units at once** (slots; design-runner 5.2) needs nothing new here: each
  of its units is offered and started on its own `go`, so its width follows the lanes on offer.
- **A ninja build follows a changing width through a jobserver** (owner, 2026-11-29; design-runner 6.4).
  The build is one unit of weight 1, the slot ninja always has. Beyond it, Drover offers **tokens**: each
  is a lane of weight 1 that belongs to the build, granted by `go` like a unit, on which Drover puts one
  token into the semaphore. This draft's proposal for giving lanes back, untried: a token is granted for
  a short time, a few seconds; when it runs out Drover takes one token out of the semaphore, which it
  gets as soon as an edge of the build finishes, reports it done, and offers it again. Fair share then
  applies to a build at the grain of those few seconds, with no order from Warden to give anything up.
  Tokens are not units in the account. The projects' ninja, 1.12.1, cannot do this (design-runner 6.4).
- **History corrects weights.** Warden learns each unit's real weight as CPU time over wall time, from runs
  made while the machine was within its budget. A unit that declares itself timing sensitive is never
  counted as less than one lane, however little CPU it uses.

### 4.4 How small a unit should be

The owner (2026-11-28): "At the very least, a unit should not take less than say 1-2 Windows ticks. Anything
less would be IMHO counterproductive. It would require incessant switching of processes that run on a any
given core, since each tiny unit could live on a different process, and this would churn caches etc. When a
unit takes 2 ticks or longer, it is reasonable for it to stay on a CPU for its duration."

- **Floor:** a unit is expected to run for at least two Windows clock ticks (about 31 ms). Drover groups
  smaller cases into one unit; the account is still kept per case.
- **Target:** higher than the floor. A unit of a few hundred milliseconds rebalances quickly enough for a
  person and keeps a worker's caches warm; the target is a setting, to be tuned on real runs.
- **Ceiling:** none is enforced, but every unit over about 30 s is worth splitting, since nothing can be
  rebalanced while it runs.
- Drover gives a worker's next unit to that same worker when it can, so related units stay on one process.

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
  files that declare one machine-wide name must give it the same count; Warden refuses the later job
  otherwise. A misspelt machine-wide name in a header is therefore a new lock that excludes nobody.
- **Paths are not names.** `O:` is a `subst` of `D:\OCP`, so one checkout has several spellings. For a tree,
  Drover names the resource by the volume and file identity of the directory.

**Waiting.** A unit that needs a resource in use is passed over until it is free; it holds no lane
meanwhile. Among units waiting for the same resource, the one offered first goes first, across jobs. A unit
needing several resources gets all or none, and is not overtaken for ever by units needing one of them.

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
- **When Warden starts, the root is emptied.** No job can be alive then (section 8), so everything under it
  is left over.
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

Uses: the expected end shown in the window and in Drover's first line; weights and tool widths (4.3);
**ordering** (Drover gets its units' recorded times in one answer at the start of a job and offers the
longest chains first, which replaces the hand-kept tables in ide-project and the docs repo and works in a fresh
worktree); **grouping** of small cases into units (4.4); and trends across projects.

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
  time for it to appear, and then exits with an exit code of its own.
- **In the middle of a run:** Drover ends its units and exits with that same code. Nothing is resumed.
- **A stalled Warden is a lost one.** Drover pings while it waits for a `go`, and treats a few seconds of
  silence as loss.
- **A restarted Warden starts clean**: no jobs, an empty temporary root, no desktops, no services held. It
  keeps nothing from before but its history.

Why ending the units is right, beyond being simple: Warden owns the desktops the units run on and the
temporary directories they write to, so units cannot usefully outlive it; and a unit left running with
`afd` in its hands would meet the next unit a fresh Warden starts.

What it costs: a Warden crash ends every running job, a long batch near its end included. The owner accepts
that, and the remedy is to fix Warden.

### 8.2 A Drover dies

The connection closes without a goodbye. Warden must not free the job's lanes and resources while its units
may still be running.

- **On Windows**, Drover keeps its units in a job object that is ended when Drover goes. Warden also waits
  for Drover's process to exit before it frees anything.
- **Inside WSL** that job object does not reach (measured: it saw 0.06 s of 4.0 s of Linux CPU). The Linux
  Drover therefore contains its own units: each in its own process group, all of them ended when its
  channel closes (design-runner section 7). Until that is shown to hold, a resource used inside WSL is also
  guarded there by a lock file on a fixed path outside any checkout.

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
- Whether Drover does die with a timed-out command must be probed before the prototype is trusted.

### 8.5 Running with no Warden on purpose

The standalone switch makes a Drover run at a stated width and never look for Warden; it then decides its
own units' starts, and resources are checked within that one run. It is for a machine that has no Warden,
and the deliberate way out when Warden is broken and something must be run. Not expected to be used here
(owner, 2026-11-27).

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

## 10. Lookout, the window

One small stay-on-top window. A line per job: project and plan, checkout, a progress bar with units done of
total, lanes in use, what it is waiting for and who holds it, paused or not, elapsed and expected time. A
footer: budget, lanes in use, jobs waiting, space being reclaimed, and whether Warden is draining.

Controls (owner, 2026-11-27): pause or resume a job; change the budget. Added here: drain.

## 11. What it deliberately does not do

- It does not start processes, and does not end or suspend a job's units. It holds, and at the job's end
  stops, the services of section 5a.
- It does not interrupt or move a running unit.
- It does not limit memory or disk, though a counted resource can stand in for either.
- It does not constrain what does not take part: the IDEs the owner runs by hand, the sessions themselves.
- It does not survive its own restart with jobs in hand.
- It is one machine, one user.

## 12. Open points

Findings of the wsl-project trial ([jobfile-wsl-project.md](jobfile-wsl-project.md), numbers 10, 11, 17 and
19) that fall to Warden and have no decision yet. Each has the trial's suggestion:

- **A shared resource can starve an exclusive request.** Suggested: a waiting exclusive request stops new
  shared grants of that resource.
- **A leftover is no longer seen**, since Warden removes every unit's temporary directory. Suggested:
  report a directory that is not empty at `done`, in the account and the summary, and let a job make it a
  failure. The checker already warns of it.
- **The second guard inside WSL has no owner.** Suggested: the Linux Drover takes it around every WSL unit
  that holds a machine-wide exclusive resource.
- **A hang that holds a machine-wide resource blocks other jobs** until its own job's wall limit.
  Suggested: a default wall limit for units that hold one, from history or a setting.

Not designed:

- **What a timing-sensitive unit gets** beyond a whole lane. ide-project wants one shard kept out of the
  busiest stretch of a run.
- **Giving a ninja build's lanes back** (section 4.3) is a proposal of this draft and is untried.

Not chosen: Warden's language, and the format of its history store. The remaining open points of the
design are in design-runner section 11.

## 13. What changed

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
