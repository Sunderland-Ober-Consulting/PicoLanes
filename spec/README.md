# The PicoLanes specification

This folder is the contract a project meets to run its builds and tests under Drover. It is the only
part of this repository a project needs to read. The reasoning behind it, the inventories and the
superseded drafts are in `../topics/`; where the two differ, this folder is right.

**Status: version 0.43 of the text, release 0.43.0, tagged `spec-0.43.0`. Its wording is approved
by the owner up to version 0.17, section 6a of the job file provisionally
(`../topics/owner-decisions.md`).** A
session new to this starts at [../README.md](../README.md).

## What is specified

| File | Subject |
|---|---|
| [job-file.md](job-file.md) | The job file: the processes of a job, their order, their resources and limits |
| [droverish.md](droverish.md) | Droverish: the lines a process exchanges with Drover on its standard input and output |
| [running.md](running.md) | Running a job: the commands, their exit codes, where a run leaves its logs, and `result.json` |
| [limits.md](limits.md) | What is not built, the reserved names, and the known limits of what is built |
| [shared-services.md](shared-services.md) | The services defined in this repository for every project that uses them |
| [broker.md](broker.md) | The protocol of the broker of desktops, slots and ports, for a program that speaks it |
| [monitor.md](monitor.md) | The monitor's messages: what a program that shows Warden's state asks, and what Warden sends it |
| [CHANGES.md](CHANGES.md) | What each version and release brought, and which Warden or Drover it needs |

The `drover` package in [../python/](../python/README.md) implements the job file and Droverish as far as they go:
a checker for job files, a driver that tests one process over the pipe, and the module a Python
test program uses to speak Droverish. [../node/](../node/README.md) has that last module for Node.js.

This file also specifies one command: how to ask which Warden is running
("Which Warden is running", below).

A project that only runs its builds and tests needs the first two files, and **names each job and unit after the work it does,
unlike work never under one name** (job-file.md section 1a). `monitor.md` is for
whoever writes a program that shows what Warden is doing.

Not specified here, because no project writes against it: the protocol between Drover and Warden
(`../topics/design-protocol.md`), and how Warden shares lanes (`../topics/design-server.md`).

## In one paragraph

A **job** is one run of a project's build or tests. A **job file** lists the job's **processes**.
Drover starts them. A process is either **plain**, one command that is one unit of work, or it
**speaks Droverish**: it prints the list of its **units**, Drover names the unit to run
next, and the process reports each one done. Drover starts nothing until Warden, the machine-wide
server, says a unit may go. An existing test program takes part by accepting a flag that makes it
speak the interface; without the flag it runs as it always did.

## What works

This text describes Drover working with Warden. **A routine run is under Warden:** `python -m
drover run JOBFILE` starts a Warden in the background if none is listening, and `--alone` is the
exception that runs with none. **On Linux there is no Warden, and a run goes alone by itself**
(the row "Linux" below). Run alone, the runner decides the starts itself, by the rules Warden
has (since release 0.35.0), and keeps what runs at once within its width; wherever the files say "Warden allows" or "the lanes on
offer", read "the runner's width". A job file and a process written to this text run either way
as they are.

**What only Warden gives: sharing between jobs.** Alone, two runs side by side each keep to their
own width and know nothing of each other, but for the named resources below.

**All that the files describe works, but for what this table and [limits.md](limits.md) say.** A
field that is not built is marked so in its row. Which release brought what is in
[CHANGES.md](CHANGES.md).

| Part | At 0.43 (release 0.43.0) |
|---|---|
| A run under Warden | On Windows. On Linux a run goes alone by itself (the row "Linux") |
| CPU time and CPU limits (job-file.md section 5) | On Windows, on Linux, and inside WSL for a user who is root; for another nothing is measured or enforced, with a warning. On Linux since release 0.29.0 (the row "Linux") |
| Containment (section 7) | On Windows, all of it but the Python install manager's `python` when a process's own program starts it: its launcher and interpreter are ended with the process when it is ended, not when it ends by itself, and what the interpreter starts is outside until it is put back, within moments (section 6b). Inside WSL the same for a user who is root; for another, a Linux process that left its session lives on |
| Named resources of scope `project` and `machine` (section 6) | Under Warden, as written. Alone, each is a lock with one place, and a `shared` request takes it too |
| A resource held shared for the job's run: `mode` in the header's `needs` | Under Warden. Alone it is held exclusively, and Drover says so |
| `holds` | On a plain process. **Ignored, with a warning,** on a process that speaks Droverish |
| `sensitive` | On a process: normal priority. On a unit: **no change of priority.** Under Warden neither lets lanes be lent over the budget to others while it runs; it may itself start on a lent one, unless it has a `backstop` |
| `priority` (section 6f) | On Windows, on Linux, and inside WSL for a user who is root; for another not, with a warning. On Linux by `nice`, since release 0.29.0 |
| Ports that a process asks for while it runs (droverish.md section 4d) | On Windows and on Linux, since release 0.41.0. Inside WSL the answer is that there are none |
| `tool: "ninja"` (section 6a) | On Windows and on Linux. It needs ninja 1.13 or later. On Linux since release 0.34.3; before, such a job file was refused there. Refused for a WSL process |
| `lock` on a tree request (section 6) | On Windows. Refused on Linux |
| `ready` by `pipe` on a service (section 6b) | On Windows. Refused on Linux, where there is no such pipe |
| `follows` (section 6c) | On Windows; inside WSL not tried |
| `expect` | The unit's expected time: for the order within the job while Warden has no runs of it, for the allowance, and for who is let through on a kept lane, which is only a unit expected to be short. For the last, a unit whose list says none goes by the middle of its last ten passing runs |
| Jobs that each hold what another waits for (section 6) | Found under Warden. Alone they wait until their wait limits |
| `system-load` (section 6d) | Under Warden. Alone no load is made, and Drover says so |
| Shared services ([shared-services.md](shared-services.md)) | Two: `tbbroker` and `llvm-cache` |
| A `desktop` of a process's own (section 6i) | On Windows. In a job file that says a version before 0.43 it is not acted on, with a warning. Refused on Linux |
| `on_timeout`, `scratch`, `secret_env` | **Accepted and not acted on,** with a warning |
| `host: "wsl"` (job-file.md section 2b) | On Windows. On Linux a job file that has such a process is refused, whatever is selected |
| `artefacts` (job-file.md section 2) | On Windows and on Linux. Inside WSL nothing is kept, with a warning |
| A unit's peak memory in `result.json` (running.md section 4) | On Windows, for a plain process, since release 0.40.0. `null` on Linux and inside WSL |
| `--repeat N` (running.md section 1) | On Windows, on Linux and inside WSL |
| `--list` on a run (running.md section 1) | On Windows and on Linux. It starts no process inside WSL, and says so |
| Linux | **Since release 0.28.0** ([../topics/linux.md](../topics/linux.md)). A run goes alone by itself. Resources of scope `project` and `machine`, and a tree, are lock files of the user's (`/tmp/drover-<uid>`, checked at the run's start); every process has a session of its own and is ended with its session, and what left its session is collected once it has exited and ended when the run ends; SIGTERM and SIGHUP end a run as Ctrl+C does, and since release 0.36.0 a second Ctrl+C cuts the ending short, what the run started killed first and `result.json` perhaps missing; logs go under `<temp>/drover-<uid>`. **Since release 0.29.0:** a copy's CPU time from `/proc`, read every half second, and `cpu` limits, a unit's and the job's, enforced on it; below normal is `nice` 10, normal 0, and a Droverish process's copies run at 0 until none of its units left is `timing`; `bin/drover`, Drover from a checkout; a unit's standard error before its `done` is its own, which in 0.28.0 could go to the next unit. Not there: `tool: "ninja"`, `host: "wsl"`, a service's `ready.pipe` |
| `--rerun` | **Not there** |
| `judge`, `cases`; `runs`, `fresh`, `group`, `measure`; the `ready` line | Reserved |

A job file should not lean on a part marked ignored or not acted on. The runner's own
account is in [../python/README.md](../python/README.md).

## Which Warden is running

One Warden serves every job on the machine, and it is started by whichever run first finds none.
**What is started is the newest release installed** under `%LOCALAPPDATA%\Lanes\warden`, also when
the run's own release is newer; with none installed it is the `warden` package beside that run's
`drover`. So the Warden that is up may be of another release than the Drover a project has pinned.
A release is installed by `bin\warden.cmd --install X.Y.Z` in a checkout of this repository, and
never by a run.
A session, a script or a person asks which it is with one command:

```
python -m drover status --json
```

It prints **one JSON object on one line** on its standard output, and nothing else there.

```json
{"warden": {"release": "0.43.0", "spec": "0.43"},
 "drover": {"release": "0.43.0", "spec": "0.43"},
 "state": { ... }}
```

| Member | What it is |
|---|---|
| `warden` | The Warden that is listening: `release`, its release as three numbers, and `spec`, the version of this text it was written for, as `major.minor`. Both are strings. **`null` when no Warden is listening.** Both are `null` for a Warden too old to say, and for one that is listening and gave no answer within 10 s, with `state` `null` (since release 0.21.15; before it, `warden` was `null` after 5 s) |
| `drover` | The Drover that was asked, in the same two members. Never `null` |
| `state` | What Warden said of itself and its jobs, or `null`: the state of [monitor.md](monitor.md) section 4 |

- **The exit code** is 0 when a Warden answered, and 3 when none is listening or the one that is
  gave no answer within 10 s.
- **The command starts nothing.** It does not start a Warden when there is none, and it takes
  no lane.
- **A receiver ignores members it does not know,** here as in a line of Droverish.
- **Without `--json`** the command prints the same for a person, among what Warden is doing:
  `Warden is release 0.43.0, of version 0.43 of the specification`.
  That text is not specified.
- **A run does not refuse an older Warden.** `python -m drover run` under a Warden of an older
  release than itself prints one line saying so, puts it among
  the `warnings` of `result.json`, and runs. What such a Warden lacks is in
  [CHANGES.md](CHANGES.md), release by release. To have the newer one: `warden --stop`, which lets the jobs under it
  finish, and then the next run starts the newest installed or, with none installed, its own.
- **A run replaces an older Warden that is idle.** A run that finds a
  Warden of an older release than the newest installed, with no job under it, no service still
  running and no stop asked of it, asks it to stop, says so in one line, waits until it has
  gone and starts the newest installed, under which it then runs. With none installed, its own
  Drover's release takes that part. It does so only on the machine's usual pipe: a Warden on a pipe that was named (`WARDEN_PIPE`)
  is left as it is. A Warden of the same or a newer release is never replaced, nor is one from
  before a Warden could be asked to stop. A job that reaches the older Warden in the moment
  before the request is let finish, and the run waits for it. `status` replaces nothing.
- **A Warden can be replaced while jobs run** (since release 0.22.1), by `warden --replace`, which no run
  does by itself. The newest installed release takes over with every job and service kept. What runs goes
  on; nothing new starts for a moment, and the run says so. It is refused, and nothing changes, while a
  job is there whose Drover is of a release before 0.22.1.
- **Releases are compared as numbers,** part by part: `0.10.0` is newer than `0.9.2`.

## Versions

The language of the process interface is called **Droverish**.

**This release is 0.43.0, tagged `spec-0.43.0`. The version of the text is 0.43.** A release
that adds nothing to the text changes Drover, Warden, Lookout or the files under `services/`. What
each version and release brought is in [CHANGES.md](CHANGES.md), and which version a job file has to
say for a field is in job-file.md section 1.

- **This Drover speaks 0.1 to 0.43.** A job file that says `"version": "0.1"` and a process
  that says `"v": "0.1"` run unchanged, but for the rows of [CHANGES.md](CHANGES.md) marked "Older
  files". A field newer than the version a job file says is refused.
- **`drover.process` writes the lowest version that has what it sends** in its `listed` line: 0.4,
  0.17 where a unit it lists has a `priority`, and 0.23 where one has a `backstop`. So a program that
  uses it runs under an older Drover that can run it. (Up to release 0.32.0 it wrote its own
  release's version.) **`node/drover.mjs` writes 0.4:** no version since adds anything it has to say. Its `follow()` is of
  0.9 and sends no version.
- **Releases follow semantic versioning:** three numbers, `major.minor.patch`. One release
  covers the spec files and the modules in `python/` and `node/`.
- **`major.minor` is the version of the text**, of what a job file and a process may rely on. It
  is what a job file and a process name, as a string: `"0.2"`.
- **`patch` counts fixes** to the package, the modules and the wording that change nothing a job
  file or a process may rely on. A project moves to a newer patch without touching its job files
  or its programs.
- **A release is a tag on this repository.** A project pins one by taking this repository as a
  submodule at that tag, and gets with it the modules that speak it. The tag is named `spec-` and
  the three numbers: `spec-0.2.0`.
- **A job file says which version it was written for**, in the header's `version`. It is required.
- **A process says which version it speaks**, as `v` in its `listed` line. It is required. Our
  modules send it; a hand-written process writes it out.
- **Both name `major.minor`.** A third number may be written (`"0.1.0"`); Drover does not look at
  it.
- **Drover says which version it writes**, in the environment variable `DROVER_SPEC` of every
  process it starts. A process may use it to speak an older version to an older Drover; none has
  to look.
- **Drover speaks a stated set of versions.** It refuses a job file, and does not run the units of
  a process, written for a version outside that set, and says which side is to be updated:
  itself, when the other is newer; the other, when Drover no longer speaks its version. It never
  guesses at a version it does not know.
- **Below 1.0 any new version may break the one before.** A Drover may speak several, and treats
  each job file and each process by the rules of the version that one named. Every version
  so far is still spoken. A release may stop speaking an old one, and [CHANGES.md](CHANGES.md) says
  so at least one release before it does.
- **From 1.0, a minor version only adds, and only a new major version breaks.** A Drover of
  version 1.3 speaks 1.0 to 1.3. What a newer minor version added, an older Drover refuses: it
  does not run a job it only half understands.
- **The two files treat the unknown differently, on purpose.** A job-file field the named version
  does not have is a mistake, since a job file is checked whole against one version and an unknown
  field is most likely a misspelling. An unknown field in a protocol line is ignored, so that a
  process may say more than a receiver asks.
- **Versions stay below 1.0 until a prototype has run a real batch.**
- **What a version does not cover:** the messages between Drover and Warden, which no project
  sees, and the command line of `python -m drover`, but for the one command of "Which Warden
  is running" and what [running.md](running.md) says it covers.

## Open points

A point is listed here when the text cannot be relied on yet. Each is marked **OPEN** where it
appears in the two files. Points 1 to 7, 9 and 10 are settled, and their text is in the two
files and above.

| # | Point |
|---|---|
| 8 | A ninja build under Drover (`tool`, job-file.md section 6a): built into the runner; its wording is approved provisionally. Open: which ninja each project builds with, and WSL |
