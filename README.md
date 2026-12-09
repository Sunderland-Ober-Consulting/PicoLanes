# Lanes

**Start here.** This file is the one point of entry for a session that is to make a project's
builds and tests run under Lanes. It says what Lanes is for, what to read and in what order, and
what a project does to take part. Everything else is reached from here.

**Release 0.11.6**, tagged `spec-0.11.6`: version 0.11 of the specification. Release 0.11.6 changes neither Drover nor Warden and adds nothing to the text: the LLVM cache server's holder puts a server it starts in a job object of its own, so that the server ends with the holder also where the holder runs as the Python install manager's `python`, whose launcher lets what the interpreter starts leave every job; the definition's version is `lease-v6-t4-2`, which shares no server with `lease-v6-t4` (spec/shared-services.md). Release 0.11.5 changes Warden only and adds nothing to the text: Warden starts a service suspended and puts it in its job object before it runs, so that what the service starts in its first instant is in its tree and ends with it, where before such a child could escape; it reaches a machine when its Warden is of release 0.11.5. (It was made for a service run as `python`, whose server outlived the service; that had another cause, which the mend does not reach: the Python install manager's launcher lets what the interpreter starts leave every job. The cache server's holder deals with it itself since release 0.11.6.) With it comes the second shared service, the LLVM cache server (`services/llvm-cache/`, spec/shared-services.md): a holder that finds the newest twinBASIC install on the Desktop and uses the server that is there or starts one with four threads (`spec/README.md`, "What works"); in release 0.11.5 a server it starts outlives the service by 15 s where `python` is the install manager's launcher. Release 0.11.4 changes Warden only and adds nothing to the text: a job that holds `system-load` for its run raises the lanes when it first has something on offer, and no longer at its `hello`, so that the raised lanes are shared with its first unit by the usual order, where before the jobs already there, which had units on offer, took every raised lane and the job that asked for the load waited for one of their units to end; it reaches a machine when its Warden is of release 0.11.4 (`spec/README.md`, "What works"). Release 0.11.3 changes Drover only and adds nothing to the text: under Warden, Drover says that a unit is done only after it has offered the units that end made ready, so that Warden has them on offer when it shares the lane the unit gives back, where before the `done` came first and the lane went to another job that had units on offer, though it was above its share, and a job whose units follow one another waited at each step for a unit of the other job to end (`spec/README.md`, "What works"). Release 0.11.2 changes Drover only and adds nothing to the text: under Warden, while another job wants lanes, a lane that a process that follows was told and does not hold is asked back only when it has gone unheld for a quarter of a second, where before a pool of workers, which holds one lane fewer between one worker's end and the next one's start, was told a lane fewer at every worker's end, and one that keeps to its width lost that lane to the other job each time (`spec/README.md`, "What works"). Release 0.11.1 changes Warden only and adds nothing to the text: a job with two builds or more keeps its even share when another job arrives: what its builds may have out is counted once for the job, and builds that have more are cut from the largest, each lane once, where before each build was cut by all that the whole job was over, so that two builds at four lanes each fell to their two units beside a share of four; and a build's level that has risen is said before the grants of a pass, so that the lane one build gives back for another of its job is granted in that pass and not the next; it reaches a machine when its Warden is of release 0.11.1 or later (`spec/README.md`, "What works"). Version 0.11 adds system load, in Warden and in Drover: a job asks for the resource `system-load`, which is Warden's own and declared by no job file: while anything holds it the lanes to share are the machine's logical processors and two more, for every job by the usual order, and Warden keeps those that nothing uses in busywork of its own, which ends at once when a lane is granted; when it is let go the lanes are the settings' budget again and nothing is ended (`spec/job-file.md`, section 6d; `spec/README.md`, "What works"). It is for a fault that shows only on a busy machine, and it loads processors only. It needs a Warden of release 0.11.0: under an older one the job runs, no load is made, and Drover says so. With it comes one mend in Drover: a `done` that Drover reads after it ended the process for another unit's limit is no longer taken as a fault of the job, which had ended such a job with exit code 2. Release 0.10.2 changes neither Drover nor Warden and adds no field: the first shared service, tbbroker, is defined in this repository (`services/tbbroker/`, spec/shared-services.md): a job file copies its declaration, and the shared `version` makes every project's copy one service. Release 0.10.1 changes Drover only and adds nothing to the text: a run on the machine's usual pipe that finds a Warden of an older release than its own Drover with no job and no service under it has it stop and starts one of its own release. Release 0.10.0 adds three fields to the text, in Warden and in Drover: a service says how many lanes its own work takes (`lanes`) and whether the first unit that uses it waits for them or starts at once (`busy`), a process says which services its units use (`uses`), and Warden counts a service's lanes against the budget, once, while a unit that uses it runs. Before, the work of such a service, a compiler's cache server for one, was counted by no lane (`spec/job-file.md`, section 6b; `spec/README.md`, "What works"). It needs a Warden of this release: under an older one the lanes are not counted, and Drover says so. Release 0.9.7 changed Drover and added a sentence and no field to the text: a ninja build that has printed no status line for half a second, as one in long edges has not, counts as not using the tokens that lie untaken in its semaphore: when another build of its job goes without, they are given to that build, but for one, where before the other build stopped at an even share while those lanes stood idle; Warden did not change (`spec/job-file.md`, section 6c; `spec/README.md`, "What works"). Release 0.9.6 mended two faults of release 0.9.5 in Drover and added a sentence and no field to the text: a process that follows and for under a quarter of a second holds less than it was told, as a pool of workers does between one worker's end and the next one's start, still counts as using every lane it has, where before a real tool did not come to an even share beside another build; and a process that follows, under Warden, that was told a narrower width while units of its own job waited and then held all of it, is offered a lane again when no unit of the job waits, where before it kept that width to its end; Warden did not change (`spec/job-file.md`, section 6c; `spec/README.md`, "What works"). Release 0.9.5 changed Drover and added a paragraph and no field to the text: two builds of one job that run at the same time, each a ninja build or a process that follows, are kept to an even share of the job's lanes, where before the one that could take lanes first had every lane and the other its least width; Warden did not change (`spec/job-file.md`, section 6c; `spec/README.md`, "What works"). Release 0.9.4 changed Drover and Warden and added two paragraphs and no field to the text: a service's standard input stays open for as long as it is wanted and is closed to ask the service to leave, so that a program that holds something while its input stays open, such as the holder of a lease, is a service as it is; a service with no `stop` command is no longer ended at once but has the same 10 seconds; and a run alone makes a ninja build's process after its first tokens are put (`spec/job-file.md`, section 6b; `spec/README.md`, "What works"). Release 0.9.3 changed Drover and Warden and added nothing to the text: a ninja build's first tokens are granted with the build's own `go` and lie in the semaphore before ninja starts, so that under load a build no longer runs its first edges narrower than it was granted; a job with a ninja build needs a Warden of release 0.9.3 (`spec/README.md`, "What works"). Release 0.9.2 changes Drover and adds a paragraph and no field to the text: Drover gives every job an `mspdbsrv.exe` of its own: it sets `_MSPDBSRV_ENDPOINT_` for every Windows process to the last part of the job's folder, unless the job file's `env` names the variable, so that an MSVC compile with `/FS` starts its server inside the job and shares it with no other job (`spec/job-file.md`, section 7). Release 0.9.1 changes Drover and adds nothing to the text: under Warden a unit that waits for a resource no longer keeps a copy's free place from the units listed after it, so that those units run on the lanes that are free (`spec/README.md`, "What works"). Version 0.9 adds `follows`: a plain process with a `width` whose width follows the lanes while it runs, told in `width` lines and answering in `held` lines, for a tool that is not ninja; Drover changed and Warden did not (`spec/job-file.md`, section 6c). Version 0.8 added no field; it says what becomes of jobs that each hold for their whole run what another waits for: Warden finds such a cycle, and the job that closed it has its waiting units refused, each not run with a reason that names the cycle, so that the others go on (`spec/job-file.md`, section 6). Release 0.7.4 changed Drover and Warden and added nothing to the text: a Drover that hangs is ended, by a watchdog of its own when a step of ending its job takes more than 15 s, and by Warden when it has sent nothing for 5 minutes with its connection whole (`spec/README.md`, "What works"). Release 0.7.3 changed Drover and one sentence of the text: the 30 minutes of a job file that names no `limits.wait` leave out the time the job waits for lanes alone, so a job is no longer ended for queueing behind long units (`spec/job-file.md`, section 5). Release 0.7.2 changed Warden and adds nothing to the text: a job that does not read what Warden sends it no longer holds the other jobs up, and is shown in `status` and then ended (`spec/README.md`, "What works"). Release 0.7.1 changed Drover and adds nothing to the text: Drover pings Warden and waits out one that is silent with its pipe whole, ending its job after 5 minutes of silence with exit code 3 (`spec/README.md`, "What works"). Version 0.7 added `limits.wait`: a job that only waits, with nothing of its own running, is ended at a limit (30 minutes if it names none) with exit code 4, and says what it waited for (`spec/job-file.md`, section 5). Version 0.6 added `mode` to a tree request in the header's `needs`, so that jobs that only read a checkout hold it shared and run together while one that rewrites it holds it alone (`spec/job-file.md`, section 6). Version 0.5 added a command that says which Warden is running (`python -m drover status --json`). Release 0.5.1 changes Warden and adds nothing to the text: what cannot fit is refused or waits by clearer rules, and a job is told when the budget changes (`spec/README.md`, "What works"). Version 0.4 added a running unit's CPU time to the `progress` line, and with it CPU time measured and CPU limits enforced on Windows. Version 0.3 added named subsets (`sets`, `--set NAME`) and the variable `DROVER_WIDTH` to 0.2 (`spec/README.md`, "Versions"). Before it, release 0.2.0, version 0.2. What a project
that pinned 0.1.2 should know:

- **A job file and a program written for version 0.1 run unchanged.** Version 0.2 adds
  `services` to the job file and takes nothing away. A job file says `"version": "0.2"` once it
  uses `services`; until then `"0.1"` stays right.
- **There is no release 0.1.3.** A tag `spec-0.1.3` was made on 2026-12-03 and deleted the same
  day, replaced by this one: it held the same code under the wrong number.

- **A routine run is `python -m drover run JOBFILE`, with no `--width` and no `--alone`.** It
  runs under Warden, and starts one in the background if none is listening.
- **Two defects are fixed.** A ninja build that first regenerates its manifest, as CMake's does
  with `CONFIGURE_DEPENDS` or after `CMakeLists.txt` changed, is no longer ended (C27). A
  temporary directory with read-only files in it is removed (C26). A project that worked round
  either may drop that.
- **`services` has a form** (`spec/job-file.md` section 6b).
- **`--width N` under Warden** is a block of exactly N lanes, for the exceptions.

`spec/README.md`, "What works", has the whole of it.

## What it is for

Several projects on one development machine each have builds and test suites, and each behaves as
if it had every processor to itself. With four to six sessions working at once the machine is
overrun, tests fail on timing, and long serial suites keep their sessions waiting. Lanes is the
common answer:

- **A job file** describes one run of a project's build or tests as a list of processes, with
  their order, their limits and the resources they must not share.
- **Droverish** is a small line protocol by which a test program lists its units of work and runs
  the ones it is told to, so that a runner can spread them over the processors it has.
- **Drover** is the runner: a Python package, here in `python/`. It reads a job file, starts the
  processes, and names the units.
- **Warden** is to be the machine-wide server that shares the processors among all the jobs
  running at once. **It exists only as a first slice of a prototype**, which the owner may or
  may not have running. With none, a job runs under Drover alone, within a width given on the
  command line; when one is listening, Drover takes its lanes from it instead. A job file and a
  test program are the same either way.

So what a project gains for certain is a shorter run, from work done side by side with the right
locks, and a common form for its results. Sharing the machine between projects comes with Warden.

## What to read, in order

| | File | What it gives |
|---|---|---|
| 1 | [spec/README.md](spec/README.md) | The terms in one paragraph, **what works at 0.1** and what does not, the version rules, the open points |
| 2 | [spec/job-file.md](spec/job-file.md) | The job file, field by field |
| 3 | [spec/droverish.md](spec/droverish.md) | The protocol, and the rules a process keeps. Section 6 is the short way to add it to an existing program |
| 4 | [python/README.md](python/README.md) | The package: `serve` for a Python test program, and the commands `check`, `try` and `run` |
| 5 | [node/README.md](node/README.md) | The same `serve` for a Node.js program. Only if the project has one |

`spec/` is the contract. Where anything else in this repository differs from it, `spec/` is right.

**Not needed, and best left alone** by a session working in a project: `topics/` (the inventory,
the design drafts and their reviews; several files argue for things since dropped), `sim/` (a
simulator of Warden's rules), and `CLAUDE.md` (instructions for sessions working on Lanes itself).

## What a project does

1. **Takes this repository as a submodule** at the tag. The owner sets that up; a session does not
   add, move or update it on its own.
2. **Writes a job file** for one run it has today, a batch or a suite. A command that is fine as
   one piece of work is a plain process and needs no change. Commands that must not run together
   name a resource; commands that must follow one another say `after`.
3. **Gives a test program with its own table of tests a flag**, by convention `--drover`, under
   which it calls `serve` from `python/drover/process.py` or `node/drover.mjs`. Without the flag
   the program runs as it always did. A program is worth the flag when it is long and its tests
   can run in any order; otherwise leave it a plain process.
4. **Checks each piece before running the whole:**

   ```
   python -m drover check JOBFILE
   python -m drover try -- python mytests.py --drover
   python -m drover try --order shuffle -- python mytests.py --drover
   ```

   `check` starts nothing. `try` drives one program over the pipe and checks every line it
   prints; `--order shuffle` finds tests that lean on the order they were listed in.
5. **Runs the job:**

   ```
   python -m drover run JOBFILE
   ```

   It exits 0 if everything passed, 1 if a unit failed, 2 if the job file or a process was at
   fault, 3 if it ran under Warden and Warden was lost, and leaves `result.json`, `lanes.log`
   and a log for each process. `python -m drover status` prints what Warden knows of every job,
   when there is one.

`python -m drover` is run with the submodule's `python` folder on `PYTHONPATH`, or from that
folder. It needs Python 3.8 or later and nothing besides.

## Rules for a session doing this

- **The project's own instructions come first.** Its rules for running its tests, for what may be
  committed and for what needs the owner's word bind the work as before.
- **A routine run uses neither `--width` nor `--alone`** (owner, 2026-12-02). A project's
  normal build and test is `python -m drover run JOBFILE` under Warden, which shares the lanes.
  The two options are for special circumstances only, such as reproducing a failure at a fixed
  width, and then with the owner's word on the width. With no Warden, nothing holds two runs to
  one budget: two runs of `--width 12` on 16 logical processors are 24. A run that finds no Warden
  starts one by itself, with the owner's settings; beyond that, do not start or stop a Warden
  and do not change its settings: those are the owner's to do.
- **What a run starts ends with the run.** Every process a job starts, and what those start, is
  ended when Drover ends. A helper that must outlive the job, such as a cache server, cannot be
  started from inside it; say so if the project has one.
- **Do not lean on what 0.1 ignores.** The table in `spec/README.md` says which fields are
  accepted and not acted on. The runner warns of each; treat the warnings as findings.
- **Do not edit this repository from a project.** A fault in the specification, the package or
  this file is reported to the owner, who has it fixed in a session here. Say what was run, what
  was expected and what came out.
- **`services` is in release 0.2.0;** release 0.1.2 refuses a job file that has the field.
- **Do not write against what is reserved:** `judge`, `cases`, `runs`, `fresh`,
  `group`, `measure`, and the `ready` line. A project that needs one of them says so; that is how
  it gets specified.
- **Releases follow semantic versioning.** A new patch (0.1.1) changes nothing a job file or a
  program relies on. Below 1.0 a new minor version (0.2.0) may break the last. A job file names
  its version as `"0.2"` (or `"0.1"`, which still runs), a process names its own, and Drover refuses what it does not speak and
  says which side to update.
