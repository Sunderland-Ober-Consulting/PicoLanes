# Design: the job server

**Draft 1, 2026-11-27. Not approved.** It rests on the owner's decisions in `CLAUDE.md` and on
[inventory-synthesis.md](inventory-synthesis.md). The wire format is in
[design-protocol.md](design-protocol.md). The machine's facts are in
[environment-probes.md](environment-probes.md) and what already exists elsewhere in
[prior-art.md](prior-art.md). Points still open for the owner are in section 12.

Jobs reach the server through the **shared runner** of [design-runner.md](design-runner.md) (owner,
2026-11-27), which executes every project's units. This document is the server's side: what it grants,
records and shows. Where it says "the job" or "the runner" does something, that is the shared runner. Names such as `jobrun` and `JOBSERVER` are working names.

## 1. What it is

One long-lived process per user on the machine. Every build and test run that takes part connects to it and
stays connected for as long as it runs. The server:

1. grants each job a number of **lanes** (one lane is one logical processor's worth of work) out of a
   machine-wide **budget**, and changes that number while the job runs;
2. grants **named resources**: exclusive ones such as the Afd device, and counted ones;
3. receives **progress** from every job and shows all jobs in one window;
4. keeps a **history** of jobs and units, and uses it to predict what a job needs.

It does not start jobs, stop them, or enforce anything. A session starts its build or test as it does today;
the run asks the server, and behaves. A process that does not take part is not constrained, which is why the
budget is smaller than the machine.

## 2. Terms

- **Job**: one run of one entry point of one project, for example ide-project's `dev.bat`, vitest-project's `npm test`, or
  one wsl-project batch. One job has one connection that stands for its life (its **lease**).
- **Member**: a process inside a job that opens its own connection to the server and says which job it
  belongs to (a vitest fork, a nested test run). Its lanes come out of its job's share.
- **Unit**: the smallest piece of work a runner starts on its own: a test file, a task, a chain step, a
  lockstep corpus, a ninja invocation. A unit has a stable name, a **weight** (how many lanes it occupies
  while running; 1 unless said otherwise) and the resources it needs.
- **Lane**: permission to run one lane's worth of units. A job runs units whose weights sum to no more than
  the lanes it holds.
- **Budget**: the total of lanes the server hands out. Default 12 of the 16 logical processors (owner,
  2026-11-27), changeable from the window.
- **The free unit**: every job may always run one unit without a lane, with or without the server. It keeps
  a small job from ever waiting to start, and it is what a run falls back to when the server is down.

## 3. Parts

| Part | What it is | Why it is separate |
|---|---|---|
| The server | One process: lane and resource grants, the list of live jobs, the history store | Nothing else holds state |
| The window | A small stay-on-top program that connects to the server like any client and subscribes to its state | The server stays free of user-interface code and keeps running with the window closed |
| The shared runner | One program every project uses to execute its units ([design-runner.md](design-runner.md)). It is the server's client: it holds the job's lease, follows grants, takes named resources, measures and reports | The job-side logic exists once, not once per project |
| Language packages | Small Python and Node.js packages for writing a plan and for tests that run inside a worker | A project describes its units in its own language |

**Where the server runs.** It is started at logon (owner, 2026-11-27), never by a client. The reasons, from
[environment-probes.md](environment-probes.md) (measured on 2026-11-27 unless marked):

- **A process started from a session cannot leave the app's job**, which holds every session's processes.
  Whether such a process survives the app closing is unknown. A server started at logon is outside it.
- **Transport: a Windows named pipe** with a fixed name per user. A pipe, TCP on 127.0.0.1 and an AF_UNIX
  socket all connect across the app's boundary in both directions; the pipe is the fastest (26 µs round
  trip), needs no port, and gives the server the client's process id, so the server can wait on that
  process. A killed client's connection breaks at once.
- **Files.** Only files that the app itself creates under `%LOCALAPPDATA%` or `%APPDATA%` are redirected.
  The server, outside the app, keeps its journal and history at the real path; no client reads them.
  Clients find the server by the pipe's name alone.
- **WSL.** A Linux process cannot connect to a Windows server: WSL is in NAT mode, and mirrored networking
  needs Windows 11. What works is a Linux process starting a small Windows program through interop and
  talking to it over standard input and output (about 100 ms to start, 130 µs per round trip, and it works
  inside a network namespace, which wsl-project uses). So a Linux client reaches the server through a
  **relay**: the Windows client program run in a pass-through mode. The whole chain is not yet tested end to
  end.
- **CPU time of work inside WSL** is invisible to a Windows job object (0.06 s seen of 4.0 s used). It has
  to be measured inside WSL, per process from `/proc`.

## 4. Lanes

### 4.1 Asking and granting

A job tells the server how many lanes it could use right now: its `want`. The rule from the job-slots spec
stands: `want` is derived from the work that remains, `min(cap, queued + running)` in weights, and is sent
again whenever that changes. The server answers with `grant`, an absolute number that can go up or down at
any time.

- **Grant goes up:** the job starts more units.
- **Grant goes down:** the job finishes the units that are running and starts no new one until it is back
  within its grant. It then tells the server how much it still holds. The server counts the larger of what
  it granted and what the job still holds, so lanes are not given to someone else before they are free.
- **Units are the only places where width changes.** Nothing is interrupted. This is why units must be
  small: a 5-minute unit makes the whole machine slow to rebalance.

### 4.2 Sharing: fair share, small first (owner, 2026-11-27)

Whenever a job arrives, leaves, changes its `want`, is paused, or the budget changes, the server cuts the
budget again:

1. **Small jobs first.** A job whose predicted remaining work is small gets all it wants. "Small" is a
   threshold on predicted lane-seconds from history, 30 for now (owner, 2026-11-27: "Good guess for now").
   A targeted test of a few seconds then
   never waits behind a long suite. A job with no history is not small.
2. **Fair share for the rest.** What is left is split evenly among the other jobs, no job getting more than
   it wants; what a job cannot use goes round again to those that can (max-min fairness).
3. **The free unit is on top** (owner, 2026-11-27). Each job's one free unit is not taken from the budget. With six jobs that is
   up to six lanes of work beyond the budget in the worst case, which is the reason the default budget is 12
   and not 16.

A paused job (from the window) is granted nothing and is told to hold: it finishes its running units and
starts none, the free unit included, until resumed.

### 4.3 Units wider than one lane

Some units cannot be cut down to one lane: a ninja build, a ide-project scenario chunk (two programs with up to
four threads each), an IDE lane of about 13 processes, a vitest file that starts an 8-wide pool.

- A unit carries a weight. The runner starts it only when it holds that many lanes (or it is the free unit).
- For a tool that takes its width as an argument, the runner asks for what the tool could use, takes what it
  is granted, and passes that number: `ninja -j <granted>`. The lanes are held until the tool exits.
- A process inside a unit that has its own pool (a nested run, a vitest fork's worker pool) connects as a
  **member** and draws from the same job's lanes, so nested pools cannot multiply.
- History corrects weights. The server learns each unit's real weight as CPU time over wall time, so a
  declared weight is only the first guess. A unit that mostly sleeps (wsl-project's Afd tests use 0.4 s of
  CPU in 44 s) ends up with a weight near zero.

### 4.4 Build tools

- **First step:** width at start. The build is one unit; `-j` comes from the grant at the moment it starts.
  The builds measured are short (ide-project about 8 s clean, win32-project about 13 s for three configurations,
  the docs build about 8 s), so a width fixed for one build is close enough.
  It is also the only way open today: ide-project and win32-project use Visual Studio 2022's ninja 1.12.1, which
  has no jobserver support (measured).
- **Later, if a long build appears:** ninja 1.13 and later can draw its width token by token from a named
  Windows semaphore given in `MAKEFLAGS` (the GNU make jobserver convention; see
  [prior-art.md](prior-art.md)). Measured here with ninja 1.13.2: each token adds one parallel edge, an
  explicit `-j` switches it off, and a killed ninja never returns its tokens. So the launcher would create
  one semaphore per build, feed it from the job's grant, and discard it when the build ends. No released
  ninja can have its width changed from outside while it runs by any other means.

## 5. Named resources

A resource has a name and a count. A lock is a resource of count one. A unit says which it needs; the runner
asks for them before it starts the unit and gives them back when the unit ends. They also end with the
lease.

| Resource (proposed name) | Count | Replaces |
|---|---|---|
| `afd` | 1 | wsl-project's per-checkout `flock`, which today does not exclude a second worktree and is held for the whole 325 s check |
| `sound` | 1 | nothing; win32-project's real-time runs and `shimtest` share the device unguarded |
| `tree:<checkout path>` | 1 | ide-project's checkout lock; the "one at a time" conventions elsewhere |
| `temp:win32-project-shimtest-<config>` and similar | 1 | nothing; fixed folders shared by every worktree |
| `port:4000`, `port:8080` | 1 | nothing |
| `ide` | to be set | a cap on IDE instances by memory (about 1 GB each) |

There is no "whole machine" resource. Performance measurement is handled in section 7a instead.

Rules:
- A request waits in arrival order per resource. A unit waiting for a resource holds no lane.
- A resource may be asked for shared or exclusive, as wsl-project's `MUTRUN_GATE` does today.
- A unit that needs several resources asks for them in one request and gets all or none, so two units cannot
  deadlock on each other.
- Private desktops stay with tbbroker for now. Folding them in is possible later (a desktop is a counted
  resource with a name per slot) and is not needed for the first version.

## 6. Progress

A job reports events as they happen: the job starts (with its unit count, when known), a unit starts, a unit
ends (name, result, wall time, CPU time when the runner has it), the job ends. Events are one-way and never
wait for an answer, so reporting cannot slow a runner. A runner with thousands of tiny units may send them
in batches or send only counts.

The server derives for each job: units done of total, lanes held and wanted, what it is waiting for (lanes,
a named resource, the server), time elapsed, and an expected end from history.

**For a unit that is a whole tool** (a wrapped entry point, a build), progress is elapsed time against the
predicted duration. The runner can also read a counter from the tool's output by a pattern given in the
plan, for example win32-project's `[12/308]` or ninja's `[k/N]`, with no change to the tool.

## 7. History and prediction

The server stores, per job: project, entry point, checkout, branch, commit, arguments, start, end, result,
wall time, CPU time, time spent waiting for lanes and for resources, lanes granted over time. Per unit: name,
wall time, CPU time, result. Where a runner cannot measure CPU, `jobrun`'s job object gives it for the whole
job.

Uses:
- **Small first** (4.2) and the expected end shown in the window.
- **Weights** (4.3).
- **Ordering.** A runner can ask the server for the recorded durations of its units and start the longest
  first. This replaces the hand-kept tables in ide-project and the docs repo and the per-checkout files in
  win32-project and vitest, and it works in a fresh worktree.
- **Trends across projects:** units that grow slower, units that fail more when the machine is busy, the
  handful of long units that set each run's length.

History is matched by project, entry point and unit name. Names change (renamed suites, split tasks), so a
unit with no history is simply unknown, and old names age out.

The store is the server's alone, at the real `%LOCALAPPDATA%` path (section 3). Its format is not chosen.

## 7a. Measurement as a service

The owner (2026-11-27), asked whether vitest-project's `perf ab` should be able to pause every other job: "Most likely
vitest-project's `perf ab` is doing the wrong thing, e.g. not measuring actual CPU use. If somehow the server could
execute the measurements for every client, then all project would be at the same footing."

What `perf ab` does today (read in `src/testing/perf/entries/bench.ts` and `load.ts`): for each run it
records wall time, the measuring thread's CPU time, the whole process's CPU time and the machine's busy time
over all cores. It computes the outside load as `(busy - own) / wall` and throws away any round where that
is above a limit. So it does measure CPU time. What costs it is the rejection: one recorded sweep kept 5
rounds of 48 on this shared machine. And CPU time alone does not make a measurement load-proof: a thread
whose core's second logical processor is busy, or whose cache and memory bus are contended, takes more CPU
time for the same work.

So the direction is: measuring is done the same way for everyone, by the launcher and the client libraries,
and recorded by the server, which is also the one party that knows what else was running.

1. **One way to measure.** The shared runner measures every unit the same way in every project: a job object
   round the unit's process tree on Windows, `/proc` inside WSL. ide-project already does this per task.
2. **Every measurement carries its conditions.** The server stamps each unit's record with the lanes in use
   on the machine while it ran. A slow reading can then be told apart from a loaded machine, in any project,
   with no per-project load probe.
3. **A measured unit can ask for quiet without stopping the machine.** A unit marked as a measurement gets
   a whole core to itself: both of its logical processors are taken out of the budget, and the unit is bound
   to one of them. Other jobs keep running on the remaining cores. This costs two lanes of twelve, where a
   machine-wide pause would cost all of them.
4. **Comparisons are the server's records.** A/B results, trends and "this unit got slower" then come from
   one store with one method, for vitest-project's benchmarks and for ide-project's timing warnings alike.

Limits to be honest about: the runner can bind a measured unit to a core, and since every job's units are
started by a runner, each runner can also keep its own units off a core the server has set aside. That
makes the quiet core practical, but it is not in the first prototype. Shared cache, memory bandwidth and processor frequency still vary with load, so a
quiet core narrows the spread and does not remove it; how much it narrows is a thing to measure.

## 8. When things go wrong

### 8.1 The server is down (owner, 2026-11-27)

A run that loses the server, or starts without one:
1. finishes the units that are running;
2. keeps its queues;
3. treats every lane and every named resource as taken away;
4. keeps one unit going at a time, the free unit, so it makes serial progress;
5. does not start a unit that needs a named resource, since nothing can grant it; such units wait while the
   others are worked through;
6. tries to reconnect, quietly and for as long as it takes, and says so on its output at intervals
   ("waiting for the job server since 14:02; running one unit at a time").

A unit that was holding a named resource when the server went down keeps running to its end.

### 8.2 The server comes back

Each client reconnects and reports its job, what it is running and which named resources its running units
still hold. The server must not grant before it knows this, or it would hand out an Afd lock that is still
in use. So it keeps a small journal of live jobs on disk, and after a restart it grants nothing until every
job in the journal has reported or a short settling time has passed (proposed: 5 s). During that time
everyone is on the free unit.

### 8.3 A client dies

The connection closes without a goodbye. The server ends the lease but must not free its lanes and
resources while the job's processes may still be running. The runner keeps every unit in a job object that
is killed when the runner goes, so the close means the tree is gone. As a second check the server takes the
client's process id from the pipe and waits for that process to exit, as tbbroker does today.

### 8.4 A job misbehaves

The server is advisory. A job that takes more than it was granted is not stopped; history will show its CPU
time against its grants, and the window can mark it.

### 8.5 Running with no server at all

A switch (an environment variable naming a width) makes a run behave as a standalone run at that width and
never look for the server. Not expected to be used (owner, 2026-11-27).

## 9. Adoption by degrees

A project moves to the shared runner by degrees, each degree being a different plan for the same runner:

| Degree | The project's plan | What it gets |
|---|---|---|
| 0. One wrapped unit | A plan with a single command: the existing entry point, unchanged | It appears in the window; history of wall and CPU time; its measured width is counted against the budget when others are cut |
| 1. One elastic unit, width at start | The same, with the argument or variable that takes a width | The run is as wide as its share at the moment it starts |
| 2. Real units | The project's units, with their needs and dependencies | Live rebalancing, real progress, per-unit history, ordering from history, uniform timeouts and measurement |

Degree 0 has a cost to state plainly: a wrapped job that takes 15 processors still takes them. The server
can only account for it and give others less.

Knobs that make degree 1 possible today: page `VITEST_MAX_WORKERS`; vitest-project `Z80JS_JOBS`; win32-project's tests
`--jobs`; ide-project's build `dev.bat -j N`; the docs IDE lanes `--jobs`; wsl-project's check-all `JOBS`. No knob
exists for ide-project's test pool, the docs build, or win32-project's build; each is a one-line change in the
project. The order and content of the move to degree 2 is in design-runner section 9.

## 10. The window

One small stay-on-top window. A line per job: project and entry point, checkout, a progress bar with units
done of total, lanes held of wanted, state (running, waiting for lanes, waiting for a named resource, paused,
lost contact), elapsed and expected time. A footer: budget, lanes in use, jobs waiting.

Controls (owner, 2026-11-27): pause or resume a job; change the total budget.

## 11. What it deliberately does not do

- It does not start, kill or suspend processes.
- It does not interrupt a unit. Rebalancing waits for unit boundaries.
- It does not limit memory or disk, though a counted resource can stand in for either.
- It does not constrain what does not take part: the IDEs the owner runs by hand, the LLVM cache server,
  the sessions themselves. The budget's headroom covers them.
- It is one machine, one user.

## 12. Open points for the owner

Settled on 2026-11-27: the server starts at logon; the "small" threshold is 30 lane-seconds for now; no
whole-machine pause, measurement goes through the server (section 7a).

Also settled that day: the free unit is on top of the budget; the names are in design-runner section 13
(the server is Warden, the runner Drover, the window Lookout).

Still open:
1. **How far measurement should go in the first version:** records with their conditions only (7a points 1
   and 2), or the quiet core as well (point 3).

## 13. What the first prototype should prove

See design-runner section 12: a throwaway server, window and runner, with wsl-project's batch as the first
plan.
