# Services: long-lived processes that Warden starts

What a job file writes is `spec/job-file.md` section 6b. A process never leaves the job object it
was created in, so Warden starts a service itself; a hand-over from Drover cannot work.

## What a service is

A process a job relies on that must outlive any one of the job's own processes and may be shared
between jobs: the LLVM cache server, tbbroker, perhaps an `mspdbsrv` for MSVC builds. Warden
starts it, outside the Claude app and outside every Drover's job object, and ends it.

## The owner's decisions

Each is in `owner-decisions.md` in the owner's words.

| Question | Decision |
|---|---|
| Who starts a service | Warden. This reverses "Warden starts nothing", for services only |
| Who holds a service | The job, for its whole run: every service in the header is started before the job's first process and kept until the job is over |
| How long after the last job | A hold-on time set in the service's declaration |
| What happens to services when Warden ends | They end with it, however it ends |
| Two jobs declare one name differently | The later job waits until the running one is gone, then gets its own. An idle service is stopped at once for a job that waits for another declaration of its name. A job's services are all or none: while one of them must wait so, the job uses none of the others and none is started for it (DI-14) |
| What "differently" means | Name, scope and a `version` string agree: the same service. With no `version` on either side, everything is compared |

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

A list of objects with a `name`, as `resources` is.

| Field | Meaning |
|---|---|
| `run`, `cwd`, `env` | As for a process. Drover resolves the program and the folder to full paths before it asks, since Warden's `PATH` is the logon one and not the session's. The header's `env` applies to a service |
| `scope` | `job`, `project` or `machine`, as for a named resource: who shares one instance |
| `version` | What the job file says the service is. Two declarations with one name, scope and `version` are the same service, wherever their files lie |
| `ready` | How Warden knows it is up: a pipe that exists, a line on its output, or a number of seconds; with a limit, 30 s by default |
| `stop` | A command that asks it to leave, run when its standard input is closed. With or without one, when it has not gone in 10 s, Warden ends its whole tree |
| `hold` | Seconds Warden keeps it after the last job using it is over |
| `lanes`, `busy` | The lanes its own work takes (last section) |

## How it runs

- Drover names the job's services in its `hello`. Warden starts the ones that are not running,
  waits until each is ready, and then sends `welcome`. A job that waits for a service is told
  so, as it is for a held resource.
- A service that does not start, or is not ready in time, refuses the job, with the last lines
  of the service's output; the job exits with code 2.
- Each service is in a job object of Warden's that closes with Warden's process. Warden starts
  it suspended, puts it in that job and only then lets it run, so a child it starts in its
  first instant is in the tree.
- `status` lists each service: its process, the jobs using it, and when it will be ended.
- With `--alone` Drover starts the service itself, inside its own job, and it ends with the run.
- `welcome` tells a job, in `services`, of each shared service that was started from a
  declaration differing from its own (`name`, `differs`, and the `env` it started with).
  Drover keeps it and does not use it.
- **A service that dies while jobs use it** is noted in Warden's log and told to those jobs; it
  is not started again for them, and the next job that asks starts it anew.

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
  temporary root for a Warden with no settings file. Two instances of one name that run at
  once (two jobs' own) have a file each: the second the first free of `<name>.2.log`, ...
  (release 0.17.4 and later; before, they shared one).
- **A service's stop command** runs in the service's job object (release 0.17.4 and later):
  it ends with the service's tree, and Warden's loop waits for neither.

- **A service may go from one Warden to another while it runs** (`give`, `take`, `let_go` in
  `python/warden/services.py`; since release 0.22.1), when one is replaced while jobs run:
  [replace-under-jobs.md](replace-under-jobs.md) section 5.

**Tested** by the `Services` tests with a stand-in, and run with real services (the LLVM cache
server, tbbroker) under trial Wardens and in tblaunch's jobs.

**Not built:** a service for a WSL process.

**A service run as `python` on this machine,** by name or by full path, is started as the
interpreter the install manager's alias stands for, and what it starts is in the job. Where the
service's own program starts the alias, its launcher and interpreter are outside every job;
what the interpreter starts is put back in the service's job within moments, and the launcher,
with its interpreter, is ended when Warden ends the service (`lanebase/win.py`, `keep`;
`llvm-cache.md` section 8h). A child that must end
with the service at once is held in a job of the program's own, as the cache server's holder
does.

## Known limits

- **Known limit:** a steady flow of jobs of the old declaration keeps a job that waits for
  another declaration waiting, since each new one finds its service running and joins it.
- `mspdbsrv` as a service fits; the job's own endpoint was chosen instead (`mspdbsrv.md`).

## A service's standard input

A service needs a Warden of release 0.9.4 to get its standard input; under an older one it has
an empty one. Warden keeps a service's standard input open and closes it to ask the
service to leave, for every service, with no new field (`owner-decisions.md`).

- **Why.** The LLVM cache service is the lease holder, which holds for as long as its
  standard input stays open (`llvm-cache.md`).
- **What is built.** `python/warden/services.py`: the service's command is started with a pipe
  for its standard input, of which Warden keeps the writing end and writes nothing; `_stop`
  closes it (`_let_go`) and then runs the `stop` command if there is one; `tick` ends the tree
  when the service has gone or after `STOP_WITHIN`, 10 s. A stop command has no input. When
  Warden goes (`close`), the trees are ended at once. `python/drover/services.py` does the
  same for a run alone.
- **A service with no `stop` command that does not read its input** lingers 10 s after its
  hold-on time, and a job that waits for another declaration of it waits that much longer.
- **Tested** by three tests in `Services`; the real lease holder leaves on it (`llvm-cache.md`
  section 8e).
- **Not tried:** a service whose child keeps the reading end of the pipe.

## Known and accepted

Any process of the user's can ask Warden to run a command outside the app that outlives the
session. No privilege is gained, since Warden runs as the user; it is the deliberate escape the
platform reviewer named. The owner's decision of 2026-12-02 covers it.

## A service that holds lanes

The cache server does nine tenths of an LLVM build's CPU work on its own threads, which no
lane counts (`llvm-cache.md` section 8f). So a service may say how many lanes its own work
takes. What a job file writes is `spec/job-file.md` section 6b, "A service that holds lanes",
version 0.10 of the text; a Warden older than 0.10.0 does not count the lanes. The decisions are in `owner-decisions.md`.

### What it does

A service says how many lanes its own work takes, and Warden counts them against the
budget, once, however many jobs share the service:

```json
{ "name": "llvm-cache",
  "run": ["python", "{here}\\hold.py", "4"],
  "scope": "machine", "version": "lease-v6-t4-4",
  "ready": { "line": "\"serverPid\"" }, "hold": 15,
  "lanes": 4, "busy": "start" }
```

`lanes` is a whole number, 0 if left out. The job file writes the server's thread count and
`lanes` to match; nothing ties the two but the file.

### Where it is counted (`dispatch.py`)

- `used` is the jobs' lanes plus the lanes of every service that counts just then, so
  `free` falls by them and no unit is granted into them.
- `share` takes them off the top, as it does a block: the jobs share what is left, evenly.
  They are charged to no job's share and to no job's allowance.
- Nothing else changes: the order, the widths, the tokens, the overdraft.

### The points decided

1. **When a service's lanes count:** while a unit that uses it runs. A process says
   `"uses": ["llvm-cache"]`, and the lanes count from the first such unit's `go` to the
   last one's `done`.
2. **When they are not free:** the declaration says. `"busy": "wait"` (the default): the
   first unit that uses the service starts only when its own lanes and the service's are
   free. `"busy": "start"`: it starts when its own are, the service's lanes count from
   then, and no other new unit starts while the lanes in use stand above the budget. Later
   units need only their own lanes, either way.
3. **The unit's own lane** stays: one lane too many for part of the time.
4. **Two jobs that say different `lanes` for one `version`:** the first declaration's count
   stands, and `welcome` says that it differs. With no `version`, the declarations differ
   and the later job waits. A job file that changes the thread count changes `version` too.
5. **A server that was there first** has its starter's threads; the lanes counted are what
   the job file says. Warden looks for no server.
6. **A run alone** takes the service's lanes off its width; a width that leaves no lane for
   a unit is refused before anything starts.
7. **No Warden before 0.20 is provided for** (owner, 2026-12-18).
8. **A count above the budget** is refused against Warden's `welcome`, exit code 2.
9. **`status`** shows each service's lanes and whether they count just then.

### What it does not do

- It does not make the thread count the same for every starter: tblaunch and wsl-project's
  holder start the server with 1 thread, the docs harness's library with 4. Under Warden
  the service's declaration decides; outside it, the first starter still does.
- It does not count a service's CPU that is not in its declaration (`mspdbsrv`, tbbroker).

### As built

- **`python/warden/dispatch.py`:** `service(key, lanes, busy)`; an offer's `uses`;
  `counting()`, the services that a granted unit uses; `used` and `share` take their lanes
  off the top; `_beside(o)`, the lanes a unit needs free beside its own, which are those of
  each service it uses that says `wait` and does not count yet.
- **`python/warden/server.py`, `services.py`:** a declaration's `lanes` and `busy`; a unit's
  `uses` in its offer; `lanes`, `busy` and `counting` for
  each service in the state.
- **`python/drover/`:** the checker reads the three fields; a unit's offer names its
  process's `uses`; a run alone takes the lanes off its width; `status` says of a service
  with lanes whether they count now.
- **`sim/world.py`:** a unit's `uses` and a world's `services`.

Tested by scenarios in `sim/test_scenarios.py` and by `ServiceLanes` in `test_warden.py`.

**Rules** (approved by the owner):

1. **`uses` stands on a process,** and holds for every unit of it.
2. **A service's lanes are never taken from the overdraft.** A unit that waits for them and
   has lanes kept for it may start on the overdraft for its own lanes only.
3. **Lanes are kept for a unit that waits for a service's lanes,** after 5 s, as for a wide
   unit, so that a flow of short units does not keep it waiting for ever.
4. **While the lanes in use stand above the budget** (a service that says `start`), no
   unit is given an overdraft lane, and a ninja build is told a lower level, so it gives
   tokens back.
5. **In a job with a width of its own** (`--width N`) a service's lanes are not among the N, and
   `busy` means what it means in any job ([width-cap.md](width-cap.md)).
6. **`busy` beside no `lanes` is an error** of the checker; `"lanes": 0` is allowed and is
   the same as none.
7. **A unit whose own lanes and those of a service that says `wait` are more than the
   budget is refused** (`no`), as a unit above the budget is.
8. **The lanes count from Warden's `go` for the unit to its `done`,** which is a little
   before the process starts and a little after it ends.
9. **Drover always sends `uses`:** no Warden before 0.20 is provided for (owner, 2026-12-18).

### What was tried

On the real cache server (lease holder with four threads, `"lanes": 4`) a `tblaunch build
--llvm` of 10,000 procedures beside units that sleep: with `start` the build starts on its own
free lane and the lanes in use stand at 12 of 8 until fillers end; with `wait` it starts when
five lanes are free and the lanes in use never go above 8. On a stand-in, `ServiceLanes` covers
a Warden that does not count the lanes, two jobs that say different `lanes` for one `version`,
a job with a width of its own, a ninja build (fake and real, 1.13.2) and a process that follows beside
it with `start` and with `wait`, and three jobs on one service, whose lanes count once.

### What is left

- **Not tried:** more than one service with lanes in one job.
- **Not decided:** whether a service that says `start` should be let above the lanes that
  system load has raised (seen: 20 in use of 18).
