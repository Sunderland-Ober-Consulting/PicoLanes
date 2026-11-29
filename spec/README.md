# The Lanes specification

This folder is the contract a project meets to run its builds and tests under Drover. It is the only
part of this repository a project needs to read. The reasoning behind it, the inventories and the
superseded drafts are in `../topics/`; where the two differ, this folder is right.

**Status: unreleased draft, not approved by the owner. No version is tagged yet.**

## What is specified

| File | Subject |
|---|---|
| [job-file.md](job-file.md) | The job file: the processes of a job, their order, their resources and limits |
| [droverish.md](droverish.md) | Droverish: the lines a process exchanges with Drover on its standard input and output |

The `drover` package in [../python/](../python/README.md) implements both files as far as they go:
a checker for job files, a driver that tests one process over the pipe, and the module a Python
test program uses to speak Droverish. [../node/](../node/README.md) has that last module for Node.js.

Not specified here, because no project writes against it: the protocol between Drover and Warden
(`../topics/design-protocol.md`), and how Warden shares lanes (`../topics/design-server.md`).

## In one paragraph

A **job** is one run of a project's build or tests. A **job file** lists the job's **processes**.
Drover starts them. A process is either **plain**, one command that is one unit of work, or it
**speaks Droverish**: it prints the list of its **units**, Drover names the unit to run
next, and the process reports each one done. Drover starts nothing until Warden, the machine-wide
server, says a unit may go. An existing test program takes part by accepting a flag that makes it
speak the interface; without the flag it runs as it always did.

## Versions

- A version of this specification is a tag on this repository. A project pins one by taking this
  repository as a submodule at that tag.
- One version number covers both files.
- Versions stay below 1.0 until a prototype has run a real batch.
- The language of the process interface is called **Droverish** (the owner, 2026-11-28).
- The tag scheme is not yet settled with the owner.
- The `version` field in a job file is the format's version and is 1 throughout the 0.x drafts.

## Open points

A point is listed here when the text cannot be relied on yet. Each is marked **OPEN** where it
appears in the two files.

| # | Point | Blocks a first tag |
|---|---|---|
| 1 | Settled 2026-11-28: placeholders, job-file.md section 2a | |
| 2 | Settled 2026-11-28: the header's `wsl` and the path rules, job-file.md section 2b | |
| 3 | Settled 2026-11-28: three scopes, any of them declared in a job file, job-file.md section 6 | |
| 4 | Settled 2026-11-29: `judge` and `cases` are reserved names, not to be used; they may be specified later (job-file.md section 2) | |
| 5 | Settled 2026-11-29: a `progress` line (droverish.md section 4c) | |
| 6 | Settled 2026-11-29: a process that runs several units at once sends each unit's output in `done` (`out`) or as `log` lines (droverish.md section 4a) | |
| 7 | Settled 2026-11-28: it answers `done` with `error` (droverish.md section 2) | |
| 9 | `services`: no form is written (job-file.md section 1). Reserved until it is; the docs repo needs it, wsl-project does not | no |
| 10 | Versions: neither a job file nor a process says which tag it was written for, and nothing says what Drover does with a newer one | yes |
| 8 | A ninja build under Drover (`tool`, job-file.md section 6a): the jobserver and the status lines are untried | no |

The findings these come from are in `../topics/jobfile-wsl-project.md`, the paper trial of
wsl-project's batch.
