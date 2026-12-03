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
| `stop` | A command that asks it to leave. Without one, or when it has not gone in time, Warden ends its whole tree |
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
service for a WSL process; a job object assigned before the service's first instruction (a
child it starts in its first milliseconds could escape the tree).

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

## Known and accepted

Any process of the user's can ask Warden to run a command outside the app that outlives the
session. No privilege is gained, since Warden runs as the user; it is the deliberate escape the
platform reviewer named. The owner's decision of 2026-12-02 covers it.
