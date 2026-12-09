# Services: long-lived processes that Warden starts

**Status (2026-12-03): designed with the owner, question by question, and built the same day
(owner: "Commit the notes, then build please"), after release 0.1.2 (released in `spec-0.2.0`). Tried on a stand-in service
only; no real service has run under it.** What a job file writes is `spec/job-file.md` section
6b.
This file replaces section 5a of `design-server.md`, whose hand-over from Drover cannot work: a
process never leaves the job object it was created in (`cdr-platform.md`, P1, measured).

## What a service is

A process a job relies on that must outlive any one of the job's own processes and may be shared
between jobs: the LLVM cache server, tbbroker, later an `mspdbsrv` for MSVC builds. Warden starts
it, outside the Claude app and outside every Drover's job object, and ends it.

## The owner's decisions

Each is in `owner-decisions.md` in the owner's words.

| Question | Decision | Date |
|---|---|---|
| Who starts a service | Warden. This reverses "Warden starts nothing", for services only | 2026-12-02 |
| Who holds a service | The job, for its whole run: every service in the header is started before the job's first process and kept until the job is over | 2026-12-03 |
| How long after the last job | A hold-on time set in the service's declaration | 2026-11-28 |
| What happens to services when Warden ends | They end with it, however it ends | 2026-12-03 |
| Two jobs declare one name differently | The later job waits until the running one is gone, then gets its own | 2026-12-03 |
| What "differently" means | Name, scope and a `version` string agree: the same service. With no `version` on either side, everything is compared | 2026-12-03 |

## In the job file

```json
"services": [
  { "name": "llvm-cache",
    "run": ["node", "scripts/lib/llvm-cache/server.mjs"],
    "scope": "machine",
    "version": "3",
    "ready": { "pipe": "\\\\.\\pipe\\llvm-cache" },
    "stop": ["node", "scripts/lib/llvm-cache/stop.mjs"],
    "hold": 60 }
]
```

The owner was shown an object keyed by name; it is built as a list of objects with a `name`,
as `resources` is, and as the checker already read the reserved field.

| Field | Meaning |
|---|---|
| `run`, `cwd`, `env` | As for a process. Drover resolves the program and the folder to full paths before it asks, since Warden's `PATH` is the logon one and not the session's |
| `scope` | `job`, `project` or `machine`, as for a named resource: who shares one instance |
| `version` | What the job file says the service is. Two declarations with one name, scope and `version` are the same service, wherever their files lie |
| `ready` | How Warden knows it is up: a pipe that exists, a line on its output, or a number of seconds; with a limit |
| `stop` | A command that asks it to leave, run when its standard input is closed. With or without one, when it has not gone in time, Warden ends its whole tree |
| `hold` | Seconds Warden keeps it after the last job using it is over |

## How it runs

- Drover names the job's services in its `hello`. Warden starts the ones that are not running,
  waits until each is ready, and then sends `welcome`. A job that waits for a service is told
  so, as it is for a held resource.
- A service that does not start, or is not ready in time, refuses the job, with the last lines
  of the service's output.
- Each service is in a job object of Warden's that closes with Warden's process.
- `status` lists each service: its process, the jobs using it, and when it will be ended.
- With `--alone` Drover starts the service itself, inside its own job, and it ends with the run.

## What is built

- **`python/warden/services.py`**: the start, the three ways to be ready, the hold-on time, the
  stop command and the end of the tree, and one job object for each service, which closes with
  Warden's process. `python/warden/server.py` asks for a job's services before its `welcome`.
- **The protocol:** `services` in `hello`; `waiting` with a `why` while a service starts or
  another declaration of it has to go; `no` when it does not start; `service` with `gone` when
  one ends by itself; `services` in the state, and a line for each in `status`.
- **`python/drover/jobfile.py`** reads and checks the field; `python/drover/services.py` is the
  `--alone` form.
- **A service's output** is in `%LOCALAPPDATA%\Lanes\services\<name>.log`, or beside the
  temporary root for a Warden with no settings file.

**Tried:** eleven tests (`Services`; the package has 97) with a stand-in that says a line or
opens a pipe: started before the job and stopped after it; shared by two jobs; kept for its
hold-on time and used by the next job; ended with its Warden; a different `version` waits and
then gets its own; with no `version` the folder counts; a start that fails, and one that is not
ready in time, refuse the job; one that ends by itself is told; `--alone`; the checker.

And once on the real Warden, outside the app (2026-12-03): a job from a session named a stand-in
with a hold-on time of 6 s; Warden started it in 0.3 s, a second job used the same process, and
Warden stopped it 6 s after that job, with its output in `%LOCALAPPDATA%\Lanes\services`.

**Not tried, not built:** a real service (the LLVM cache server, tbbroker, `mspdbsrv`); a
service for a WSL process.

**Built on 2026-12-09, in release 0.11.5:** a service is started suspended, put in its job
object and only then let run (`services.py`, `_start`, `_resume`), so a child it starts in
its first instant is in the tree. Before, it was put in the job a moment after its start.
**It was made for the wrong cause:** a service run as `python` here still has what its
interpreter starts outside the job, because the Python install manager's launcher puts the
interpreter in a job of its own with `SILENT_BREAKAWAY_OK`, and what the interpreter starts
then leaves every job (`topics/llvm-cache.md` section 8h). Warden cannot keep such a
child; the service's own program has to, as the cache server's holder does since
release 0.11.6, `lease-v6-t4-2` (a job object of its own round the server). Not checked: whether Drover's
units run as `python` lose their children's children the same way.

## Proposed by the session, and not yet seen by the owner as decisions

- **A list of objects, not an object keyed by name** (above).
- **A job that declares a service differently waited also through the other's hold-on time.**
  **Changed on 2026-12-04** (owner: "End the old one early"): once no job uses the old service
  and a job waits for another declaration of its name, the old one is stopped at once. Built
  after release 0.3.1. Still so: a steady flow of jobs of the old kind keeps the waiting job
  waiting, since each new one finds its service running and joins it.
- **The header's `env` applies to a service.**

- The three forms of `ready`, with a limit of 30 s by default; 10 s for `stop` before the tree
  is ended.
- A refused job exits with code 2.
- A service's output goes to `%LOCALAPPDATA%\Lanes\services\<name>.log`.
- **A service that dies while jobs use it** is noted in Warden's log and told to those jobs; it
  is not started again for them, and the next job that asks starts it anew. This was not asked.
- The spec's text becomes version 0.2, since the job file gains a field.
- `mspdbsrv` as a service with `_MSPDBSRV_ENDPOINT_` on the build's process: fits on paper,
  untried; to be probed when ide-project or win32-project is ported.

**Approved on 2026-12-04** (`owner-decisions.md`): the list of objects, the header's `env`, the
forms and limits of `ready` and `stop`, exit code 2 for a refused job, where a service's
output goes, and that a service that dies is told and not started again. Changed that day:
an idle service's hold-on time is cut short for a job that declares it differently; and
`welcome` tells a job, in `services`, of each shared service that was started from a
declaration differing from its own (`name`, `differs`, and the `env` it started with), which
Drover keeps and does not use yet. Both after release 0.3.1.

## A service's standard input (2026-12-06)

**In release 0.9.4; its nine choices approved by the owner on 2026-12-06** ("I approve all
nine choices."). The owner's two decisions of 2026-12-06 (`owner-decisions.md`): Warden
keeps a service's standard input open and closes it to ask the service to leave ("Warden keeps
stdin open"), and that holds for every service, with no new field ("Every service").

- **Why.** The first real service is twinBASIC's LLVM cache server (`llvm-cache.md`, sections
  8a to 8d). A second server on its pipe serves beside the first and takes every other client,
  and others may have started one already. The owner chose that the service be the lease
  library's holder, which looks under the starters' lock before it starts a server
  ("Lease holder"). That program (wsl-project's `linux/accept/llvm_lease.mjs`) holds its lease
  for as long as its standard input stays open. A service had none, so it would have left at
  once.
- **What is built.** `python/warden/services.py`: the service's command is started with a pipe
  for its standard input, of which Warden keeps the writing end and writes nothing; `_stop`
  closes it (`_let_go`) and then runs the `stop` command if there is one; `tick` ends the tree
  when the service has gone or after `STOP_WITHIN`, 10 s, as it did for a stop command. A stop
  command still has no input. When Warden goes (`close`), the trees are ended at once.
  `python/drover/services.py` does the same for a run alone.
- **What changed for a service with no `stop` command:** it used to be ended at once; it now
  has the 10 s. One that does not read its input lingers that long after its hold-on time, and
  a job that waits for another declaration of it waits that much longer.
- **Tried:** three tests in `Services`, each shown to fail on the code before: a service that
  leaves when its input is closed is not ended and is not gone while its job runs; one that
  does not leave is ended when its time is out; and the same leaving in a run alone. The first
  form of the run-alone test passed on the code before (the stand-in read the end of an empty
  input, left, and nobody looked) and was corrected.
- **Tried on the real thing** (2026-12-06, `llvm-cache.md` section 8e): wsl-project's
  `llvm_lease.mjs`, as it is, as the service under a trial Warden, with no server there and
  with one there first. In both the holder left within a second of its input being closed.
- **Not tried:** a service whose child keeps the reading end of the pipe.

## Known and accepted

Any process of the user's can ask Warden to run a command outside the app that outlives the
session. No privilege is gained, since Warden runs as the user; it is the deliberate escape the
platform reviewer named. The owner's decision of 2026-12-02 covers it.

## A service that holds lanes (drafted and built on 2026-12-07; released in 0.10.0)

The owner chose the direction ("A service holds lanes", `owner-decisions.md`) after the
cache server was measured (`llvm-cache.md` section 8f): it does nine tenths of an LLVM
build's CPU work on its own threads, which no lane counts. The draft below was put to the owner, who answered its
first two points and let the rest stand; what was built is at the end.

### What it is to do

A service says how many lanes its own work takes, and Warden counts them against the
budget, once, however many jobs share the service:

```json
{ "name": "llvm-cache",
  "run": ["node", "<wsl-project>\\linux\\accept\\llvm_lease.mjs", "<install folder>", "4"],
  "scope": "machine", "version": "lease-v6-t4",
  "ready": { "line": "\"serverPid\"" }, "hold": 15,
  "lanes": 4, "busy": "start" }
```

`lanes` is a whole number, 0 if left out, which is today's behaviour. The job file writes
the server's thread count and `lanes` to match; nothing ties the two but the file.

### Where it is counted (`dispatch.py`)

- `used` is the jobs' lanes plus the lanes of every service that counts just then, so
  `free` falls by them and no unit is granted into them.
- `share` takes them off the top, as it does a block: the jobs share what is left, evenly.
  They are charged to no job's share and to no job's allowance.
- Nothing else changes: the order, the widths, the tokens, the overdraft.

### The points that are open, each with what the session would do

1. **When a service's lanes count.** (a) While a job holds the service, which is the job's
   whole run: simple, and wrong for a job that compiles with LLVM in a few of many units,
   since four of twelve lanes then stand idle for the rest. (b) While a unit that names the
   service runs: a unit says `"uses": ["llvm-cache"]`, and the lanes count from the first
   such unit's `go` to the last one's end. Honest, and a second new field. (c) By what the
   server does, measured: Warden reads the service's CPU time and counts it when it works.
   No field on a unit, and the first place where Warden measures anything. **The session
   would build (b).** **The owner, 2026-12-07: "While a unit uses it", which is (b).**
2. **A service whose lanes are not free when they begin to count.** (a) They count at once
   and the lanes in use stand above the budget until running units end; no new unit starts
   meanwhile. (b) The unit, or the job, waits until the lanes are free. With (b) a service
   of 4 lanes on a busy machine waits behind every long unit. **The session would build
   (a) under choice 1(a), and (b) under 1(b),** where the wait is a unit's and is the same
   wait a unit of width 4 has today. **The owner, 2026-12-07: the service's declaration
   says which, and the cache server's says start at once.** So a service has a second
   field, proposed as `"busy"`: `"start"`, the first unit that uses the service starts
   when its own lane is free, the service's lanes count from then, and no other new unit
   starts while the lanes in use stand above the budget; or `"wait"`, that unit starts
   only when its own lane and the service's are free. Proposed for a declaration that
   says neither: `"wait"`, which never exceeds the budget. Later units that use a
   service whose lanes already count need only their own lane, either way.
3. **The unit's own lane.** An LLVM build's unit holds one lane while the server does the
   work; its compiler used 4 to 6 s of CPU in builds of 15 to 54 s. Left as it is: one
   lane too many for part of the time. A unit of width 0 is not proposed.
4. **Two jobs that say different `lanes` for one service.** `lanes` is part of the
   declaration: with a `version` on both sides the first declaration's count stands, as its
   command does, and `welcome` says that it differs; with none, the declarations differ and
   the later job waits. So a job file that changes the thread count changes `version` too.
5. **A server that was there first** (an IDE's, another harness's) has its starter's
   threads, and the holder only registers with it. The lanes counted are then what the job
   file says, not what the server uses. Known and left: Warden looks for no server.
6. **A run alone.** The service's lanes come off the run's width; a width that leaves no
   lane for a unit is refused before anything starts.
7. **An older Warden.** It ignores the field, and the count is as today. Drover would warn,
   as it does for a service's standard input, and not refuse.
8. **A count above the budget** is refused when the job is checked against Warden's
   `welcome`, exit code 2.
9. **`status`** shows each service's lanes and whether they count just then.

### What it costs

- A new field on a service, and under 1(b) one on a unit: version 0.10 of the text, in
  Drover's checker and in the protocol (`services` in `hello`, and a unit's `uses` in its
  offer).
- Warden's code changes, so the release ends in a restart of the machine's Warden, at the
  owner's word.
- The simulator gets scenarios, each shown to fail on the dispatcher before: a service's
  lanes keep a unit from starting; two jobs share one count; the share is taken of what is
  left.

### What it does not do

- It does not make the thread count the same for every starter: tblaunch and wsl-project's
  holder start the server with 1 thread, the docs harness's library with 4. Under Warden
  the service's declaration decides; outside it, the first starter still does.
- It does not count a service's CPU that is not in its declaration (`mspdbsrv`, tbbroker).
- No project uses a service yet, so nothing changes for a project until one declares it.

### As built (2026-12-07; released in 0.10.0)

The owner: "They stand, build" (`owner-decisions.md`). What a job file writes is
`spec/job-file.md` section 6b, "A service that holds lanes", as version 0.10 of the text.

- **`python/warden/dispatch.py`:** `service(key, lanes, busy)`; an offer's `uses`;
  `counting()`, the services that a granted unit uses; `used` and `share` take their lanes
  off the top; `_beside(o)`, the lanes a unit needs free beside its own, which are those of
  each service it uses that says `wait` and does not count yet.
- **`python/warden/server.py`, `services.py`:** a declaration's `lanes` and `busy`; a unit's
  `uses` in its offer; `service_lanes` in `welcome`; `lanes`, `busy` and `counting` for
  each service in the state.
- **`python/drover/`:** the checker reads the three fields; a unit's offer names its
  process's `uses`; a run alone takes the lanes off its width; `status` says of a service
  with lanes whether they count now.
- **`sim/world.py`:** a unit's `uses` and a world's `services`.

**Shown:** five scenarios in `sim/test_scenarios.py` and seven tests (`ServiceLanes` in
`test_warden.py`). All twelve fail on a copy of the code before: the scenarios by what the
dispatcher does (the other job has eleven lanes where seven are right, and so on), the
tests because the checker before refuses the fields.

**What the building decided beyond the owner's ten; the owner on 2026-12-07: "They stand":**

1. **`uses` stands on a process,** and holds for every unit of it. A process that speaks
   Droverish cannot say it of one unit and not of another.
2. **A service's lanes are never taken from the overdraft.** A unit that waits for them and
   has lanes kept for it may start on the overdraft for its own lanes only. The first
   version let it, and a scenario showed a unit of a service that says `wait` start half a
   second early, above the budget.
3. **Lanes are kept for a unit that waits for a service's lanes,** after 5 s, as for a wide
   unit, so that a flow of short units does not keep it waiting for ever.
4. **While the lanes in use stand above the budget** (a service that says `start`), no
   unit is given an overdraft lane, and a ninja build is told a lower level, so it gives
   tokens back. Both follow from what was there for a budget lowered under running jobs.
5. **In a job of fixed width** a service's lanes count as soon as its unit starts,
   whatever `busy` says.
6. **`busy` beside no `lanes` is an error** of the checker; `"lanes": 0` is allowed and is
   the same as none.
7. **A unit whose own lanes and those of a service that says `wait` are more than the
   budget is refused** (`no`), as a unit above the budget is.
8. **The lanes count from Warden's `go` for the unit to its `done`,** which is a little
   before the process starts and a little after it ends.
9. **Under an older Warden** Drover sends no `uses` and says one line; it is not a warning
   in the result record.
10. **The packages say version 0.10 of the text now** (`SPEC`), and release 0.9.7 still
    (`VERSION`): in this tree `status` says "release 0.9.7, of version 0.10". A release
    would be 0.10.0.

**Not tried** (a real server was, below): Drover's line under an older Warden; two jobs that say different
`lanes` for one `version`; a job of fixed width; a service's lanes beside a ninja build or
a process that follows.

### Tried on the real cache server (2026-12-07, on the commit `5792ce1`)

The owner: "Commit w/o release, then try on a real build if you can." A trial Warden of
budget 8 from this checkout. The service is the lease holder with four threads, `"lanes":
4, "busy": "start"`, a hold of 2 s; the unit is `tblaunch build --llvm` of wsl-project's
generated `big-100x100` (10,000 procedures), as in `llvm-cache.md` section 8f, with `"uses":
["llvm-cache"]`. Fillers are units that sleep. The files are in
`%TEMP%\lanes-llvm-trial\lanes\<run>`.

| Run | What was seen |
|---|---|
| "alone": one job, the build and 16 fillers of 3 s | The build passed in 25.8 s. `status` said 8 of 8 lanes in use and "its 4 lane(s) count now" from the first second to the build's end. **Three fillers ran at once throughout** (8 less the build's lane and the service's four), where seven would have without the field. The server's most in a second was 4.2 processors, 5.0 with the compiler |
| "busy": a job of 8 fillers that end 2 s apart from 4 s on fills the lanes; the build's job arrives 1.5 s later | The service was up and "its 4 lane(s) do not count now" while the build's unit waited for a lane. **At 4 s, when the first filler ended, the build started, and `status` said 12 of 8 lanes in use.** That came down by one as each filler ended, to 8 at 11 s. The build passed in 22.4 s |

- **Before each run** no twinBASIC or tblaunch process and no cache pipe was there. A first
  attempt found four such processes of another session and waited until they were gone.
  The machine's Warden had three projects' jobs on all twelve lanes, and the load was 80 %
  and 68 %: the builds took 22 and 26 s where 19 s were measured on a quieter machine.
- **After:** the server and its pipe were gone 3 s after each job; the trial Warden was
  stopped; no process and no pipe left.
- **A fault of the session's, found by this trial and mended after the commit:** the
  build's unit was named `llvm-cache` in the result record. The checker's loop over `uses`
  used the variable that holds the process's name, so a process with `uses` took the name
  of the last service it uses. The lanes and the run were right; a job file with `after`
  on such a process, or two such processes, would have gone wrong. The seven tests did not
  see it: they read the units' own notes, not the record. Two assertions now do, and fail
  on the commit `5792ce1`.
- **Two attempts before these ran nothing:** the trial's own script wrote the service as an
  object and not a list, and the checker refused the job files.

What was listed here as not tried is in the next part.

### The rest, tried (2026-12-07, after the commit `bba5aca`)

The owner: "Try everything you listead as still not tried." Each is now a test of
`ServiceLanes` in `test_warden.py`, with a stand-in service on a Warden of four lanes; the
first was also tried under a real Warden of release 0.9.7. No code changed: nothing was
found at fault.

| What | What was seen |
|---|---|
| Drover under a Warden that does not count the lanes | A copy of release 0.9.7 (`git archive spec-0.9.7`) on a trial pipe, this checkout's Drover, a service of two lanes and a unit that uses it beside three others. Drover said "this Warden is of a release before services held lanes: the lanes of svc are not counted", the four units ran at once on the four lanes, and the job passed. The line is not among the result record's warnings, as decided. The test takes `service_lanes` out of the test Warden's `welcome` and sees the same |
| Two jobs that say different `lanes` for one `version` | The first says one lane, the second three, while the first one's unit runs. One service; the second is told that its declaration differs in `lanes`, and Warden's log says so; the first one's count stands: three lanes in use (two units and one), not five |
| A job of fixed width | `--width 3` on four lanes, a service of two that says `wait`. The job has its block, its unit starts at once, and the service's two count beside the block: five lanes in use of four. This is the tenth list's point 5 as built, and it is the one case where a service that says `wait` puts the lanes in use above the budget |
| Beside a ninja build, `start` | The build (the fake ninja, 60 edges) has the four lanes; the unit that uses the service starts with it, and six lanes are in use for a moment. The build is asked for its tokens and runs one edge at a time while the unit does, and four again after |
| Beside a ninja build, `wait` | The unit needs three of the four lanes that the build holds. It started 1.2 s after the build's first edge: the job's own units come first, and the build gives its tokens. Four lanes in use at the most. The session had expected the five seconds after which lanes are kept for a wide unit, and was wrong |
| Beside a process that follows | The unit and the service's two leave the tool one lane while the unit runs; after it the tool is told four. Four lanes in use at the most |

What was listed here as still not tried is in the next part.

### The last three, tried (2026-12-07, after the commit `5f32a92`)

The owner: "Commit, no release. Then try what's still not tried." No code changed: nothing
was found at fault. Three tests more in `ServiceLanes`, and one more real build.

| What | What was seen |
|---|---|
| A service that says `wait` on the real cache server | The trial of "Tried on the real cache server", its run "busy", with `"busy": "wait"`: eight fillers that end 2 s apart fill the eight lanes, and the build's job arrives 1.5 s later. The service was up, and "its 4 lane(s) do not count now", for ten seconds while fillers ended. **The build started when five lanes were free,** after the fifth filler, and `status` then said 8 of 8 with the lanes counting. **The lanes in use were never above eight,** where `start` had twelve. The build passed in 11.6 s; the machine was quiet for once (load 6 %) |
| Three jobs on one service | A service of one lane on four lanes: the units of three jobs run at once, four lanes in use, one service. With three such units running, a fourth job's unit starts only when one of them has ended |
| Beside the real ninja (1.13.2, 90 edges) | As with the fake one. `start`: the unit starts with the build, six lanes in use for a moment, then the build runs one edge at a time while the unit does and four after. `wait`: the unit started 1.3 s after the build's first edge, four lanes in use at the most |

**Not tried, and nothing more is listed:** a project's own job file with the fields, since
no project declares a service yet; more than one service with lanes in one job.
