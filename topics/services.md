# Services: long-lived processes that Warden starts

**Status (2026-12-03): designed with the owner, question by question; nothing is built, and
`services` in the job file is still reserved and refused (open point 9 of `spec/job-file.md`).**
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
"services": {
  "llvm-cache": {
    "run": ["node", "scripts/lib/llvm-cache/server.mjs"],
    "scope": "machine",
    "version": "3",
    "ready": { "pipe": "\\\\.\\pipe\\llvm-cache" },
    "stop": ["node", "scripts/lib/llvm-cache/stop.mjs"],
    "hold": 60
  }
}
```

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

## Proposed by the session, and not yet seen by the owner as decisions

- The three forms of `ready`, with a limit of 30 s by default; 10 s for `stop` before the tree
  is ended.
- A refused job exits with code 2.
- A service's output goes to `%LOCALAPPDATA%\Lanes\services\<name>.log`.
- **A service that dies while jobs use it** is noted in Warden's log and told to those jobs; it
  is not started again for them, and the next job that asks starts it anew. This was not asked.
- The spec's text becomes version 0.2, since the job file gains a field.
- `mspdbsrv` as a service with `_MSPDBSRV_ENDPOINT_` on the build's process: fits on paper,
  untried; to be probed when ide-project or win32-project is ported.

## Known and accepted

Any process of the user's can ask Warden to run a command outside the app that outlives the
session. No privilege is gained, since Warden runs as the user; it is the deliberate escape the
platform reviewer named. The owner's decision of 2026-12-02 covers it.
