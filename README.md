# PicoLanes

One development machine, several projects, each with builds and test suites that behave as if they
had every processor to themselves. Run four or five of them at once and the machine is overrun,
tests fail on timing, and long serial suites keep you waiting. PicoLanes shares the machine between
them: each run asks for processors and locks, gets them when they are free, and spreads its own
work over what it was given.

**Release 0.39.0**, tagged `spec-0.39.0`: version 0.39 of the specification. What each version
and release brought, and which Drover or Warden it needs, is in `spec/CHANGES.md`. A job file and
a program written for an earlier version run unchanged, but for the rows marked "Older files"
there: each version added fields and took nothing away. Below 1.0 a new minor version may break the last one; a patch never does.

## The parts

- **A lane** is one logical processor's worth of work. The machine's budget is three quarters of
  the logical processors Warden may use unless its settings say otherwise: 12 of 16.
- **A job file** (JSON) describes one run of a project's build or tests as a list of processes:
  their order, their limits, and the resources they must not share.
- **Droverish** is a small line protocol by which a test program lists its units of work and runs
  the ones it is told to, so that a runner can spread them over the lanes it has. A plain command
  needs none of it: it is one unit.
- **Drover** is the runner, a Python package in `python/`: it reads a job file, starts the
  processes and names the units. `python -m drover run JOBFILE`.
- **Warden** is the server, one per user on the machine, that shares the lanes and the named
  resources among every job running at once, and starts the shared services (`services/`). The
  first run that finds none starts it.
- **Lookout** (`lookout/`) is a window that shows what Warden is doing: who has the lanes, what ran
  on them, and what waits.

## Platforms and what it needs

| | Windows | Linux |
|---|---|---|
| Drover | Yes, under Warden | Yes, alone: there is no Warden, and each run keeps to its own width |
| Warden | Yes | No |
| Lookout | Yes; built with Visual Studio 18 (`lookout/build.cmd`) | No |
| The process side of Droverish | Python (`python/drover/process.py`), Node.js 18 or later (`node/drover.mjs`) | The same |

Drover and Warden need Python 3.12 or later and nothing besides: each release is tested on Linux under 3.12 and on Windows under 3.13 and 3.14. What works where, and what is
accepted and not yet acted on, is the table "What works" in [spec/README.md](spec/README.md).

## Getting it

A project takes this repository as a git submodule, or a plain clone, at a release tag:

```
git submodule add https://github.com/Sunderland-Ober-Consulting/PicoLanes.git modules/PicoLanes
git -C modules/PicoLanes checkout spec-0.39.0
```

Drover runs with the checkout's `python` folder on `PYTHONPATH`; `bin\drover.cmd` on Windows and
`bin/drover` on Linux set that up.

## A first run

A job file with two steps in order and one beside them:

```json
{ "project": "demo", "job": "first", "version": "0.30",
  "processes": [
    { "name": "build", "plain": true, "run": ["{python}", "-c", "print('built')"] },
    { "name": "test",  "plain": true, "run": ["{python}", "-c", "print('tested')"], "after": ["build"] },
    { "name": "lint",  "plain": true, "run": ["{python}", "-c", "print('linted')"] } ] }
```

```
modules\PicoLanes\bin\drover.cmd check first.job.json  Windows: starts nothing
modules\PicoLanes\bin\drover.cmd run first.job.json
modules/PicoLanes/bin/drover run first.job.json        Linux
```

`run` exits 0 if everything passed, 1 if a unit failed, 2 if the job file or a process was at
fault, 3 if it ran under Warden and Warden was lost, 4 if the job was ended at its wait limit, 5 if
it was stopped on request. It leaves `result.json`, `lanes.log` and a log for each process.
`python -m drover status` prints what Warden knows of every job.

**On Windows the first run leaves a Warden running,** which serves the runs after it and keeps its
log, settings and history in `%LOCALAPPDATA%\Lanes`. `bin\warden.cmd --stop` ends it once its jobs have. It
runs from the checkout that started it, whose folder cannot be moved or removed meanwhile;
`bin\warden.cmd --install X.Y.Z`, given in a checkout that has the tag `spec-X.Y.Z`, puts that release in a
folder of its own, which every later start takes. **In CI give `--alone`,** or set
`DROVER_STANDALONE` to the width the run is to have (1 is one unit at a time): a run then looks for no Warden and
starts none, so that nothing outlives the job.

`{python}` is the Python that Drover runs under, so the same file runs on Windows and on Linux,
also where no `python` is on the `PATH`, as on a stock Ubuntu.

## Taking PicoLanes on in a project

Read, in order:

| | File | What it gives |
|---|---|---|
| 1 | [spec/README.md](spec/README.md) | The terms in one paragraph, **what works** and what does not, the version rules, the open points |
| 2 | [spec/job-file.md](spec/job-file.md) | The job file, field by field |
| 3 | [spec/droverish.md](spec/droverish.md) | The protocol, and the rules a process keeps. Section 6 is the short way to add it to an existing program |
| 4 | [python/README.md](python/README.md) | The package: `serve` for a Python test program, and the commands `check`, `try` and `run` |
| 5 | [node/README.md](node/README.md) | The same `serve` for a Node.js program. Only if the project has one |
| 6 | [spec/shared-services.md](spec/shared-services.md) | The services defined here for several repositories. Only if the project uses one |

`spec/` is the contract. Where anything else in this repository differs from it, `spec/` is right.
`topics/` holds the design, its reviews and the notes of its making, and `sim/` a simulator of
Warden's rules: neither is needed to take PicoLanes on.

Then:

1. **Write a job file** for one run the project has today, a batch or a suite. A command that is
   fine as one piece of work is a plain process and needs no change. **Name the job and its units after the work they do,**
   and never run unlike things under one name: Warden expects a unit to take what its name took before
   (`spec/job-file.md` section 1a). Commands that must not run
   together name a resource; commands that must follow one another say `after`.
2. **Give a test program with its own table of tests a flag**, by convention `--drover`, under
   which it calls `serve` from `python/drover/process.py` or `node/drover.mjs`. Without the flag
   the program runs as it always did. A program is worth the flag when it is long and its tests
   can run in any order; otherwise leave it a plain process.
3. **Check each piece before running the whole:**

   ```
   python -m drover check JOBFILE
   python -m drover try -- python mytests.py --drover
   python -m drover try --order shuffle -- python mytests.py --drover
   ```

   `check` starts nothing. `try` drives one program over the pipe and checks every line it
   prints; `--order shuffle` finds tests that lean on the order they were listed in.
4. **Run the job** with `python -m drover run JOBFILE`: under Warden on Windows, alone on Linux.
   `--width N` and `--alone` are for special circumstances, such as reproducing a failure at a
   fixed width, not for a routine run: with no Warden nothing holds two runs to one budget.

## For automated sessions

A session, such as a coding agent, that works in a project using PicoLanes keeps the rules in
[AGENTS.md](AGENTS.md).

## Working on PicoLanes itself

The rules and the index for that are [WIP.md](WIP.md), written for the owner's own sessions; how
things stand is [STATUS.md](STATUS.md). The tests run as a job of PicoLanes, under an earlier
release: `bin\tests.cmd` on Windows, `bin/tests` on Linux ([topics/testing.md](topics/testing.md)).
What they need, and what they leave:

- **A clone with its tags:** the release that runs them is named by its tag in
  `python/tests/bootstrap.txt` and taken out of git.
- **`ruff` and `markdown-it-py`:** `python -m pip install -r python/tests/requirements.txt`.
  Drover and Warden themselves need nothing beside the standard library.
- **For some tests, a ninja of 1.13 or later** (`DROVER_TEST_NINJA` names it) **and WSL** (run only
  with `DROVER_TEST_WSL=1`); without them those tests are skipped.
- **On Windows, a Warden on your usual pipe that stays running.** `bin\tests.cmd` runs under the
  Warden of the user who runs it, as any job does: with none listening it starts one from that
  earlier release, and one that is idle and older is replaced by it. It is still running when the
  tests have ended; `bin\warden.cmd --stop` ends it once its jobs have. On Linux the tests run
  alone, with no Warden.

## Licence

MIT ([LICENSE](LICENSE)). `services/tbbroker/tbbroker.exe` is another repository's, under its own
MIT notice ([THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)).
