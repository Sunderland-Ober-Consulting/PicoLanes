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

The language of the process interface is called **Droverish** (the owner, 2026-11-28).

**The version of this text is 0.1. It is not released: no tag exists yet.**

- **A version is two numbers**, `major.minor`, written as a string: `"0.1"`. One version covers
  both files.
- **A version is a tag on this repository.** A project pins one by taking this repository as a
  submodule at that tag, and gets with it the modules in `python/` and `node/` that speak it. The
  tag is named `spec-` and the version: `spec-0.1` (the owner, 2026-11-29).
- **A job file says which version it was written for**, in the header's `version`. It is required.
- **A process says which version it speaks**, as `v` in its `listed` line. It is required. Our
  modules send it; a hand-written process writes it out.
- **Drover says which version it writes**, in the environment variable `DROVER_SPEC` of every
  process it starts. A process may use it to speak an older version to an older Drover; none has
  to look.
- **Drover speaks a stated set of versions.** It refuses a job file, and does not run the units of
  a process, written for a version outside that set, and says which side is to be updated:
  itself, when the other is newer; the other, when Drover no longer speaks its version. It never
  guesses at a version it does not know.
- **Below 1.0 any new version may break the one before.** A Drover may speak several, and treats
  each job file and each process by the rules of the version that one named. The projects on this
  machine are few and move together, so a Drover is expected to drop an old version soon.
- **From 1.0, a minor version only adds.** A Drover of version 1.3 speaks 1.0 to 1.3. What a newer
  minor version added, an older Drover refuses: it does not run a job it only half understands.
- **The two files treat the unknown differently, on purpose.** A job-file field the named version
  does not have is a mistake, since a job file is checked whole against one version and an unknown
  field is most likely a misspelling. An unknown field in a protocol line is ignored, so that a
  process may say more than a receiver asks.
- **Versions stay below 1.0 until a prototype has run a real batch.**
- **What a version does not cover:** the messages between Drover and Warden, which no project
  sees, and the command line of `python -m drover`.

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
| 10 | Settled 2026-11-29: the rules under "Versions" above. Tags are named `spec-0.1` | |
| 8 | A ninja build under Drover (`tool`, job-file.md section 6a): tried on a toy build on Windows on 2026-11-29 and built into the runner. Open: what an older ninja is given, the wording the trial proposes, and WSL | no |

The findings these come from are in `../topics/jobfile-wsl-project.md`, the paper trial of
wsl-project's batch.
