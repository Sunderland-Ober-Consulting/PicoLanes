# The Lanes specification

This folder is the contract a project meets to run its builds and tests under Drover. It is the only
part of this repository a project needs to read. The reasoning behind it, the inventories and the
superseded drafts are in `../topics/`; where the two differ, this folder is right.

**Status: version 0.20 of the text, release 0.20.3, tagged `spec-0.20.3`. Its wording is approved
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
| [monitor.md](monitor.md) | The monitor's messages: what a program that shows Warden's state asks, and what Warden sends it. Since version 0.12 |

The `drover` package in [../python/](../python/README.md) implements both files as far as they go:
a checker for job files, a driver that tests one process over the pipe, and the module a Python
test program uses to speak Droverish. [../node/](../node/README.md) has that last module for Node.js.

This file also specifies one command (since version 0.5): how to ask which Warden is running
("Which Warden is running", below).

A project that only runs its builds and tests needs the first two files. `monitor.md` is for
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
exception that runs with none. Run alone, the runner decides the starts itself and keeps what
runs at once within its width; wherever the two files say "Warden allows" or "the lanes on
offer", read "the runner's width". A job file and a process written to this text run either way
as they are.

**What only Warden gives: sharing between jobs.** Alone, two runs side by side each keep to their
own width and know nothing of each other, but for the named resources below. The table says
where a run alone differs, and which release of Drover or Warden a part needs.

| Part | At 0.20 (release 0.20.3) |
|---|---|
| Header: `project`, `job`, `version`, `params`, `env`, `wsl`, `logs`, `needs` (a tree, `wait`) | Works |
| A job that only waits: `limits.wait` | Since release 0.7.0 (job-file.md section 5). A job that has waited longer than its wait limit with nothing of its own running is ended, with exit code 4 and a line saying what it waited for; the limit is `limits.wait`, `null` there for no limit, and 30 minutes for a job file that names none, **so a job file written for an earlier version has it too**. The 30 minutes of a job file that names no limit leave out the time the job waits for lanes alone (since release 0.7.3), and a wait between `timing` work and system load (since release 0.17.1); a `limits.wait` the file names covers those waits too. About a minute into a wait Drover says what the job waits for. Under a Warden of release 0.7.0 or later it also says who holds it; alone it says "another job" |
| A resource held shared for the job's whole run: `mode` in the header's `needs` | Since release 0.6.0, under a Warden of that release: `{"tree": ".", "mode": "shared"}` (version 0.6) and `{"name": ..., "mode": "shared"}`. Jobs that hold it shared run together; a job that asks for it exclusively waits for them, and while it waits a later shared job waits behind it, and so does a unit of another job that asks for it later (since release 0.17.5). **Under an older Warden, and run alone, a shared request is held exclusively;** Drover says so in one line |
| `sets` and `--set NAME` | Since release 0.3.0: job-file.md section 9. A set is what `--only` and `--exclude` would say; `--exclude` adds to it; `--only` with `--set`, and a set the file does not have, are refused. A file that uses `sets` says `"version": "0.3"` |
| Process: `name`, `run`, `cwd`, `env`, `host`, `plain`, `namespace`, `after`, `copies`, `width`, `defaults`, `wrapper` | Works. A `width` is chosen once, when the process starts. Every plain process but a ninja build finds its width in `DROVER_WIDTH` (1 with no `width`; since release 0.3.0), so a `width` needs no `{n}`; `{n}` in a WSL process's `env` is the chosen width |
| The order of what is ready: longest chain first | Since release 0.18.1 (job-file.md section 4). By Warden's history of each unit, else its `expect`. Before, the order listed, plain processes first |
| A batch file as a process's command (`npx`, `npm`, any `.cmd` or `.bat`) | Since release 0.3.4 it is started, through `cmd.exe`, by its bare name or its path, as a process, a `wrapper`, or a service of a run with `--alone`; an argument with a `%`, a `"` or a line break is refused by the checker. **A service under Warden** is started the same way since release 0.18.1; before, with Windows' own quoting: a batch file there starts, and the checker refuses the same arguments, but an argument with `&` and no space is not quoted |
| Placeholders, WSL paths, selection by `--only` and `--exclude`, the checks of job-file.md section 8 | Work. `--exclude` leaves out a plain process, also one brought by `--only`, and a process it leaves out counts as passed for those that follow it (since release 0.3.1) |
| Droverish: every line; `slots`, `exclusive`, `after`, `retry`, `skip`, `w`, `needs`, `out` and `log`, `progress` | Works, on Windows and inside WSL |
| Wall limits, of a unit and of the job | Work. **Since release 0.18.2 a sleep or a hibernation of the machine is no part of any time:** a unit's and a job's wall time and their limits, the wait limit, and the time a process has to list its units leave out every gap of more than 10 s in which Drover did not run, and a Warden of that release leaves it out of a job's and a grant's age, of a unit's recorded time and of its silences. Before, a unit that ran across a sleep was ended at its wall limit as the machine woke. A gap of less than 10 s counts, and so does a standby in which the processes still run every few seconds |
| A private temporary directory for each unit and process | Works. Inside WSL it is on the Linux side, under `/tmp/drover` (since release 0.1.2). Under Warden a job's folder lies under a root that Warden owns and empties. Since release 0.17.4 Warden empties only a root that is its own: one with the file `.lanes-warden-root`, or one that holds nothing but its jobs' folders, which it then marks; of any other folder named in its settings nothing is removed |
| Resources of scope `job` | Work: places, shared holders, and a waiting place stops new shared grants |
| Resources of scope `project` and `machine` | **In part.** Alone, each is a named mutex of Windows: it shuts out other runs on this machine, with a count of 1 whatever is declared, and a `shared` request shuts them out too. Under Warden they work, counts and shared holders included. A run alone and a run under Warden do not see each other's |
| `holds` | On a plain process. **Ignored, with a warning,** on a process that speaks Droverish |
| `sensitive` | On a process: normal priority. On a unit: **no change of priority.** Under Warden, while a sensitive unit or a unit of a sensitive process runs, Warden lends no lanes over the budget. It does not quiet the machine |
| `backstop` | Since release 0.16.0: lanes a plain process claims beside its own and leaves idle (job-file.md section 6e). It needs a Drover that has it and nothing of Warden's release; a Warden and a Lookout that have it show those lanes as idle |
| `priority` | Since release 0.17.0: `batch` or `timing` for a job, a process or a unit (job-file.md section 6f). On Windows. The limit on all jobs' `timing` lanes needs a Warden that has it; without one Drover says so, and gives the priority. Under a Warden before release 0.17.2, a `timing` unit that waits for another resource as well keeps out a job that asks for `system-load` in its header. Since release 0.17.3, under a Drover and a Warden of that release, a job's own builds give lanes back for its `timing` units that wait for lanes alone |
| `tool: "ninja"` | On Windows, with ninja 1.13 or later. Refused for a WSL process. Under Warden since release 0.1.2. Before release 0.17.2 a build whose edges ended together was at times left a lane short for a moment while another job wanted lanes |
| Containment | On Windows, since release 0.1.1: every process a run started, and what those started, ends when Drover ends, however it ends. **Inside WSL in part:** a Linux process that left its session lives on. What the Python install manager's `python` starts leaves every job (below, `services`) |
| CPU time | **On Windows, since release 0.4.0.** Drover measures the CPU time of each process's whole tree, children included: a plain process's is its unit's, and so is what the tree of a process that runs one unit at a time uses between `run` and `done`. `result.json` has it as `cpu` for each unit, in seconds over all its tries, and as `cpu` for the job. It is counted in ticks of 15.6 ms for each thread |
| CPU limits (`limits.cpu`, a unit's `cpu`) | **On Windows, since release 0.4.0.** A unit over its limit is ended as `error`, and one that ends over it is `error` too; the job's limit covers every Windows process of the job and ends the job. In a process with `slots` the limit is applied to what the process reports as the unit runs (version 0.4 of Droverish; `drover.process` sends it by itself; `node/drover.mjs`, since release 0.18.4, sends what the unit gives in `unit.cpu`, and nothing for a unit that gives none). What `drover.process` sends is the CPU time of the unit's thread and, since release 0.4.1, of the children it starts with `unit.popen` or, with `serve(..., children=True)`, through `subprocess`; other children and other threads are not in it; for such a process that says an earlier version it is **not enforced, with a warning**. **Inside WSL nothing is measured or enforced,** with a warning, and the job's limit does not count WSL processes. Services are not counted. No default limits from Warden, and no limit from history |
| `port` | Since release 0.18.0: a TCP port on 127.0.0.1 for each copy of a process (job-file.md section 6g), held for the job's run. Under a Warden that has it, no two jobs have one port; run alone, or under an older Warden, Drover picks from Warden's default range itself, with a warning under the older Warden |
| `leave` | Since release 0.19.0 (version 0.19): a process that speaks Droverish and says `leave` has its standard input closed when Drover ends it, for any reason, and its tree is ended only after that many seconds (1 to 60), or when it has exited. What its units held stays held until then. Our Python and Node.js modules tell the running units (`unit.leaving`, `unit.signal`) and wait for them. Since release 0.20.0 what a process prints while it leaves at the job's end is kept in its log and echoed, as at any other time |
| A stop on request | Since release 0.19.0 (version 0.19): a line `stop` on Drover's standard input stops the job gracefully (nothing more is started, what runs finishes), a second ends it at once; exit code 5. Alone and under Warden. **Since release 0.20.0 (version 0.20), under a Warden and a Drover both of it:** `python -m drover stop JOB [--now]`, from any terminal, has Warden pass the stop to that job's Drover (job-file.md section 10); the job is named by its number or by a name one job has. `status` shows a job that stops. With either side older, the command says that Warden passes no stop |
| `--echo` | Since release 0.19.0 (version 0.19): `run --echo` says every line of the processes' ordinary output as it comes, tagged `[unit]`; `--echo json` says all of the run as JSON objects, one per line, and nothing else on standard output (job-file.md section 11). **Since release 0.19.1 each line goes out as it is said, also to a pipe;** in 0.19.0 Python buffered Drover's output to a pipe in blocks, so a program that read it had the lines late, and a `stop` it wrote on seeing one could come after the job's end |
| `on_timeout`, `desktop`, `artefacts`, `scratch`, `secret_env` | **Accepted and not acted on,** with a warning. A process that asks for a `desktop` gets none |
| What a job has to run, in `status` | Since release 0.11.8, under a Warden and a Drover both of it: Drover names each process's units to Warden when the process has listed, and those that will not run; `python -m drover status` prints for each job how many units are listed, how many wait on offer or held back, which processes have not listed, and the first names that wait; the job's `total` is known once every process has listed, and its count of units done counts a unit once however often it was tried. A unit's CPU time reaches Warden with its end. It is for looking only and changes nothing in how lanes are shared. With either side older, `status` is as before. **Since release 0.11.9** Warden numbers the lanes, for drawing only: `status` says which lanes each running unit has, and those of a build's further lanes, of a job of fixed width and of a service whose lanes count. No process is bound to a processor by it. This needs the Warden alone to be of that release |
| `expect`, and anything that needs history | **No history is kept on disk, and none is used** but to show expected times (below); each run leaves `result.json`, `lanes.log` and a log per process. Alone, a unit's `expect` is ignored. Under Warden it is taken as the unit's expected time: the allowance is charged by it, and only a unit expected to be short is let through on a kept lane |
| `--list`, `--repeat`, `--rerun` | **Not there** |
| `services` | Since release 0.2.0: job-file.md section 6b, under Warden and with `--alone`; tried on stand-ins and on real servers (`../topics/services.md`). An idle service's `hold` is cut short for a job that declares it differently, and `welcome` tells a job of a shared service started from a declaration that differs from its own (since release 0.3.2; Warden logs it; Drover keeps it and does not show it). **A service that holds lanes** (since release 0.10.0, version 0.10): a service says how many lanes its own work takes (`lanes`) and whether the first unit that uses it waits for them or starts at once (`busy`), a process says which services its units use (`uses`), and Warden counts a service's lanes against the budget, once, while a unit that uses it runs. With `"busy": "wait"` the unit starts when its own lanes and the service's are free; with `"start"` it starts when its own are, and the lanes in use stand above the budget until running units end. It needs a Warden of release 0.10.0: under an older one the lanes are not counted, and Drover says so. With `--alone` the lanes come off the run's width. Nothing checks `lanes` against what the service uses (`../topics/services.md`, "A service that holds lanes"). Under a Warden of release 0.11.5 or later a service is started suspended and put in its job object before it runs, so what it starts in its first instant is in its tree and ends with it. **What the Python install manager's `python` starts leaves every job, Warden's too, under every release:** that launcher puts the interpreter in a job of its own that lets what the interpreter starts leave every job. A service whose program starts something that must end with it puts that in a job of its own, as the LLVM cache server's holder does (shared-services.md; `../topics/llvm-cache.md`, section 8h). **Since release 0.20.1** a job's services are all or none: while one of them runs as another job declared it, the job uses none of the others, and two jobs that each want both of two services no longer wait for each other until their wait limit. Releases before 0.2.0 refuse the field |
| A Warden that is silent, its pipe whole | Since release 0.7.1 Drover asks Warden for a sign of life every 5 s. After 10 s without a word from it Drover says so in one line and goes on: the units that run go on, and nothing new starts. When Warden answers again Drover says that too. After 5 minutes of silence the job is ended with exit code 3, as when Warden is lost. The wait limit does not count the time Warden was silent. It needs nothing of Warden's release |
| A job that does not read what Warden sends it | Since release 0.7.2, under a Warden of that release, it holds nobody up: the other jobs are served as before. After 60 s `status` shows it as not reading; after 60 s more Warden closes its connection, and the job is ended with exit code 3 as one that lost its Warden. A Drover stopped in a debugger is that case |
| A Drover that hangs | Since release 0.7.4. **While it ends its job:** each step of the ending (ending a process, closing its builds, taking leave of Warden, writing the result) has 15 s; a step that takes longer has Drover's own watchdog print one line on standard error and end the process, with exit code 3 if Warden was lost, 4 at the wait limit, otherwise 2, and no result written. The job's folder is removed after the result is written; a removal that takes more than 60 s ends the process with the job's own exit code and leaves the folder. **While it runs,** under a Warden of release 0.7.4: a Drover that has sent Warden nothing for 60 s, its connection whole, is shown in `status`, and after 5 minutes (`silence` in Warden's settings; `null` for never) Warden ends its process with exit code 3. Either way what the job started ends with it. This covers a Drover of release 0.7.1 or later, which pings; **a Drover stopped in a debugger for 5 minutes is ended, and so is one whose own output nobody reads for 5 minutes** |
| Jobs that each hold what another waits for | Since release 0.8.0 (job-file.md section 6), under a Warden and a Drover of that release. Jobs that hold resources for their whole run, each with nothing running and every unit it has ready waiting for what another of them holds, are found about a second after the last has come to a stand. That job's waiting units are refused: each is not run, with a reason that names the jobs, what each holds and what each waits for; the job ends with exit code 1, and the others go on. Only what the header's `needs` hold counts. With an older Warden or Drover, and in a run alone, such jobs wait until their wait limits |
| A run with no Warden listening | Since release 0.2.0 it starts one in the background and runs under it; if that fails nothing is run and the exit code is 3. A run that finds a Warden that is stopping waits until it has gone and then starts a new one (since release 0.3.2) |
| System load | Since release 0.11.0: a job asks for the resource `system-load`, which is Warden's own and declared by no job file: while anything holds it the lanes to share are the machine's logical processors and two more, for every job by the usual order, and Warden keeps those that nothing uses in busywork of its own, which ends at once when a lane is granted; when it is let go the lanes are the settings' budget again and nothing is ended (job-file.md section 6d). `status` says who holds it and how many lanes are in busywork. A job that holds it for its run raises the lanes when it first has something on offer, so that they are shared with its first unit by the usual order (under a Warden of release 0.11.4 or later; an older one raises them at the job's `hello`, and the jobs already there take them). It loads processors only. Not tried: beside another project's job. In a run with no Warden, and under a Warden before release 0.11.0, no load is made, and Drover says so |
| Shared services | Since release 0.10.2: a service that several repositories use is defined in this repository, in `services/<name>/`, with every program it needs, and a job file copies its declaration from shared-services.md. There are two. tbbroker (since release 0.10.2; at `broker-hold-2` since release 0.17.4). Since release 0.17.4 both holders wait for a server whose pipe is busy, as they meant to; the versions before gave up at once. The LLVM cache server (since release 0.11.5; at `lease-v6-t4-2` since release 0.11.6, at `lease-v6-t4-3` since release 0.17.4): a holder that finds the newest twinBASIC install on the Desktop, uses the server that is there or starts one with four threads, holds four lanes, and puts a server it starts in a job object of its own, so that it ends with the holder however the holder was started. A job at `lease-v6-t4` and one at `lease-v6-t4-2` share no server, and each waits for the other's jobs to end. The cache server's holder is tried on a stand-in and on a real server, not with a build; `lease-v6-t4-2` on the stand-in only. Not built: a job file that names a shared service and leaves the rest to Drover |
| Which Warden is running | Since release 0.5.0: `python -m drover status --json`, below. A Warden of an earlier release does not say which it is, and the command then gives `null` for both of its values. A run under a Warden older than its Drover says so in one line and in the record's `warnings`, and goes on. Since release 0.10.1: a run on the machine's usual pipe that finds an older Warden with no job and no service under it has it stop and starts one of its own release ("Which Warden is running", below) |
| A unit that can never fit | Under Warden a unit whose weight, or least width, is above the budget is refused and not run. That goes by the largest budget in force since the job began: a unit above a budget that was lowered while its job ran waits for the budget and is not refused (since release 0.5.1). The lanes that system load raises count only for a job that asks for the load itself, in its header or in the unit; beside another job's load such a unit is refused (since release 0.17.5). A unit wider than the lanes of a job run with `--width N` is refused too |
| A budget changed while jobs run (`warden --reload`) | Since release 0.5.1 every job under Warden is told, and Drover says so in one line; a ninja build then gets tokens up to the new budget. A job run with `--width N` keeps its lanes. Nothing is started over the new budget |
| Resources a job holds for its whole run, and a unit that needs several | Since release 0.5.1 a unit that waits for several resources, one of them held by another job for its whole run, does not keep the others shut against the jobs behind it meanwhile |
| Stopping Warden | Since release 0.3.2 `warden --stop` lets the jobs under it finish and takes no new job, and the command waits until Warden has gone; `warden --abort` ends it at once, and every job under it with exit code 3 |
| A width that follows the lanes (`follows`, job-file.md section 6c) | Since release 0.9.0 (version 0.9): a plain process with a `width` and `"follows": true` starts at its least width, is told a wider or narrower one in `width` lines and says what it holds in `held` lines; a process that holds more than it was told is ended, exit code 2. Under Warden each lane above the least is a grant, shared as a ninja build's tokens are; it needs nothing of Warden's release. On Windows; inside WSL it is not tried. `follow()` in `node/drover.mjs` is the process side for Node.js. Under Warden, a process that follows that was told a narrower width while units of its own job waited, and then held all of it, is offered a lane again when no unit of the job waits (since release 0.9.6). Under Warden, while another job wants lanes, a lane that the process was told and does not hold is asked back only when it has gone unheld for a quarter of a second (since release 0.11.2), so a pool of workers, which holds one lane fewer between one worker's end and the next one's start, keeps its width (`../topics/following-width.md`, sections 18 and 21) |
| Units that wait for a resource, listed ahead of units that need none | Since release 0.9.1, under Warden: a unit of a Droverish process that waits for a resource Warden grants does not keep a copy's free place from the units listed after it, which run on that copy and on further copies up to `copies`. For each free place of a copy one unit that needs such a resource and one that does not may be on offer; if Warden releases both, the second is not started, its grant goes back, and it is offered again when a copy has room. It needs nothing of Warden's release. A run with `--alone` is not concerned |
| An `mspdbsrv.exe` of the job's own (`_MSPDBSRV_ENDPOINT_`, job-file.md section 7) | Since release 0.9.2, on Windows, under Warden and alone: Drover sets the variable for every process of a job to the last part of the job's folder, the same for all processes of one run and different for every run, so that MSVC's `cl /FS` starts its server inside the job and loses it only when the job ends. A job file that names the variable in `env` keeps its own value, and a `null` there leaves the process with none. A process inside WSL gets none, and a service gets none. A wrapper that restores a saved environment loses it, with no error (`../topics/mspdbsrv.md`). It needs nothing of Warden's release |
| A ninja build's first tokens, under Warden | Since release 0.9.3: Drover offers them with the build's own unit, Warden grants what its order allows together with the build's lane, and Drover puts them into the semaphore before it starts ninja, so that ninja does not run its first edges narrower than it was granted. **It needs a Warden of release 0.9.3:** under an older one Drover refuses a job that has a ninja build, with exit code 2, and runs any other job. A Drover of an older release runs under a Warden of 0.9.3 as before |
| A service's standard input, and how a service is asked to leave (job-file.md section 6b) | Since release 0.9.4, under Warden and alone: a service's standard input is a pipe that stays open for as long as the service is wanted, with nothing ever written to it. To ask a service to leave, its standard input is closed and its `stop` command, if it has one, is run as well; it then has 10 seconds before its whole tree is ended. So a program that holds something while its standard input stays open, and lets go when it ends, is a service as it is. A service with no `stop` command has the same 10 seconds, and one that does not read its standard input lingers for them. When Warden itself ends, every service's tree is ended at once. **It needs a Warden of release 0.9.4:** under an older one a service has an empty standard input, one with no `stop` command is ended at once, and Drover says only that its Warden is older |
| A ninja build's first tokens, in a run alone | Since release 0.9.4: with `--alone`, Drover makes a ninja build's process only after its first tokens are in the semaphore, as it does under Warden |
| An even share between a job's builds (job-file.md section 6c) | Since release 0.9.5, under Warden and alone: two builds of one job that run at the same time, each a ninja build or a process that follows, are kept to an even share, counted in whole lanes. A build that uses every lane it has and goes without for half a second is given what the others do not use, but for one lane each keeps above what it uses; then the largest is asked for one lane at a time while it has two or more above it, and a difference of one is left. A lane moves only when its holder lets it go, a process that follows at its own word and ninja at an edge's end. A job with one build, and the job's own units, are not concerned. A process that follows and for under a quarter of a second holds less than it was told, as a pool of workers does between one worker's end and the next one's start, still counts as using every lane it has (since release 0.9.6). A ninja build that has printed no status line for half a second, as one in long edges has not, counts as not using the tokens that lie untaken in its semaphore: when another build of its job goes without, they are given to that build, but for one, and such a build counts as going without only if no token lies there (since release 0.9.7). A build that first brings its own manifest up to date, as one that CMake made does when CMake has to run again, is quiet in the same way, and gives its lanes but two to a build that goes without meanwhile. **Under a Warden of release 0.11.1 or later** a job with two builds keeps its even share when another job arrives: what its builds may have out is counted once for the job, builds that have more are cut from the largest, each lane once, and a lane that one build gives back for another of its job is granted in the pass in which it comes back. But for that, it needs nothing of Warden's release (`../topics/following-width.md`, sections 12 to 20). **Between jobs, since release 0.20.1, under a Drover and a Warden both of it:** a build that holds lanes it does not use (a ninja build in long edges, a process that follows below the width it was told) is counted for what it uses, and not for an even share that kept another job's build from lanes that lay idle (`../topics/build-wants.md`) |
| A unit that follows another, beside another job | Since release 0.11.3, under Warden: Drover says that a unit is done only after it has offered the units that end made ready (a unit `after` it, or the next of a process's units), in the same pass. Warden then has them on offer when it shares the lane the unit gives back, and the job has that lane when the usual order makes it the job's. It needs nothing of Warden's release. Lanes that are free when a job arrives were wanted by no job, and it has them when it offers |
| `--width N` under Warden | Since release 0.2.0: a block of exactly N lanes, the job's own for its whole run. A job whose block still waits when the budget is lowered below N has its units refused, and ends with exit code 1 (since release 0.17.5) |
| A fault inside Warden | Since release 0.2.0 one that can be pinned on a job's message ends that job only; any other ends Warden, and every job under it with exit code 3. Warden keeps a log. **Since release 0.17.4:** a message that cannot be read, or says what Warden cannot use (a number that is not finite, a weight that is not a whole number), ends its own connection alone, and its job is one that lost its Warden; a `hello` so made is answered `no`. A fault in what Warden only shows or records (the numbers of the lanes, the record of what ran, the monitors' batches, the answers about the past) ends no job: Warden says it in its log and drops the monitors, which start afresh. A full disk under Warden's log ends nothing |
| A monitor: a watch that stays open | Since release 0.12.0 (monitor.md), under a Warden of that release: a program asks once and is sent what changes, in batches. `python -m drover status --watch` is one. An older Warden answers such a request once, and `status --watch` then asks again each second, as it did before. **Since release 0.13.1** `status --watch` asks for the newest version of the monitor's messages it knows (0.17 now), and of a Warden that refuses that and speaks an older one it asks for that, so the watch stays open under a Warden of release 0.12.0 |
| The past, on request | Since release 0.13.0 (monitor.md section 8), under a Warden of that release: Warden keeps a record of everything that held lanes, in memory, for two hours after its end, and a program asks for a stretch of it with `history`: each record, or the lanes in use by job, in steps. `python -m drover status --past` prints the records. An older Warden refuses the request, and `status --past` says so |
| Expected times | Since release 0.14.0 (monitor.md section 4d), under a Warden of that release: Warden keeps each unit's last ten passing wall times in memory, from what ran since it started, by project, job, the run's parameters and the unit's name. The state has the expected time of each unit that waits or runs, and when the job is expected to end; `python -m drover status` prints them. They are shown and decide nothing: a unit's own `expect` is still what dispatch goes by. **Since release 0.14.1** a unit past its expected time is reckoned by the longest of its runs, a running build's time left counts on every lane it holds, and `status` says a job's end in whole seconds. **Since release 0.18.3** a passing run that the machine slept through is not one of a unit's times, in memory or on disk; it stays in the history as any other run |
| The history on disk | A `lanes` answer is added up from any number of records since release 0.17.3; a unit name's summary goes a year after its last run since then. Since release 0.15.0 (monitor.md section 8d), under a Warden of that release that has a settings file: what ran is kept for 30 days (`history` in the settings), also across Wardens, and a `history` request that says `earlier` is answered from it. `status --past MINUTES` goes back into it, and the expected times begin with what it has |
| Lookout, the window | Since release 0.14.2 (`../lookout/`, started with `bin\lookout.cmd`): it shows the lanes, what ran on them, and what waits; since release 0.15.0 it goes back through the history on disk. It is a monitor as monitor.md says, and no job needs it. It is built on the machine it runs on, which needs Visual Studio 18. Under a Warden from before 0.13.0 it has no past to show |
| `judge`, `cases`; `runs`, `fresh`, `group`, `measure`; the `ready` line | Reserved, as the two files say |

A job file should not lean on a part marked ignored or not acted on. The runner's own
account is in [../python/README.md](../python/README.md).

## Which Warden is running

Since version 0.5.

One Warden serves every job on the machine, and it is started by whichever run first finds none,
from the `warden` package beside that run's `drover`. So the Warden that is up may be of another
release than the Drover a project has pinned: an older one, if another project's run started it.
A session, a script or a person asks which it is with one command:

```
python -m drover status --json
```

It prints **one JSON object on one line** on its standard output, and nothing else there.

```json
{"warden": {"release": "0.20.3", "spec": "0.20"},
 "drover": {"release": "0.20.3", "spec": "0.20"},
 "state": { ... }}
```

| Member | What it is |
|---|---|
| `warden` | The Warden that is listening: `release`, its release as three numbers, and `spec`, the version of this text it was written for, as `major.minor`. Both are strings. **`null` when no Warden is listening.** A Warden of a release before 0.5.0 does not say: `release` and `spec` are then both `null` |
| `drover` | The Drover that was asked, in the same two members. Never `null` |
| `state` | What Warden said of itself and its jobs, or `null`. **Since version 0.12** it is the state of [monitor.md](monitor.md) section 4, as a Warden of release 0.12.0 or later says it; what an older Warden says is not specified |

- **The exit code** is 0 when a Warden answered and 3 when none is listening.
- **The command starts nothing.** It does not start a Warden when there is none, and it takes
  no lane.
- **A receiver ignores members it does not know,** here as in a line of Droverish.
- **Without `--json`** the command prints the same for a person, among what Warden is doing:
  `Warden is release 0.20.3, of version 0.20 of the specification`, or that it does not say.
  That text is not specified.
- **A run does not refuse an older Warden.** `python -m drover run` under a Warden of an older
  release than itself, or of one that does not say, prints one line saying so, puts it among
  the `warnings` of `result.json`, and runs. What such a Warden lacks is in the table above,
  release by release. To have the newer one: `warden --stop`, which lets the jobs under it
  finish, and then any run of the newer Drover starts its own.
- **A run replaces an older Warden that is idle** (since release 0.10.1). A run that finds a
  Warden of an older release than its own Drover, with no job under it, no service still
  running and no stop asked of it, asks it to stop, says so in one line, waits until it has
  gone and starts a Warden of its own release, under which it then runs with no warning. It
  does so only on the machine's usual pipe: a Warden on a pipe that was named (`WARDEN_PIPE`)
  is left as it is. A Warden of the same or a newer release is never replaced, nor is one from
  before a Warden could be asked to stop. A job that reaches the older Warden in the moment
  before the request is let finish, and the run waits for it. `status` replaces nothing.
- **Releases are compared as numbers,** part by part: `0.10.0` is newer than `0.9.2`.

## Versions

The language of the process interface is called **Droverish**.

**This release is 0.20.3, tagged `spec-0.20.3`. The version of the text is 0.20.** A release
that adds nothing to the text changes Drover, Warden, Lookout or the files under `services/`; which
release each behaviour needs is in the table "What works" above. What each version of the text
added:

**Version 0.2** adds `services` to the job file (job-file.md section 6b). One sentence of its
section 6a changed too: how a build that ignores the jobserver is told. Droverish is the same
as in 0.1. By the rules below a new field is a new `minor`.

**Version 0.3, release 0.3.0,** adds two things, both in job-file.md: `sets` in the header with
`--set NAME` (section 9), and the variable `DROVER_WIDTH` for every plain process (section 2a);
a `width` no longer needs `{n}`. A job file that uses `sets` says `"version": "0.3"`.

**Version 0.4, release 0.4.0,** adds one thing, in droverish.md: a `progress` line may carry
`cpu`, the CPU seconds a running unit has used so far, and a process with `slots` that says 0.4
sends it (section 4a). The job file gains no field, so no job file has to say `"0.4"`. With it
Drover measures CPU time and enforces `limits.cpu` and a unit's `cpu`, on Windows only. A unit
that ends over its `cpu` limit is `error`, and the limit in a process with `slots` is applied to
what the process reports.

**Version 0.5, release 0.5.0,** adds one thing, in this file: the command `python -m drover
status --json` and the two members it gives for Warden and for Drover ("Which Warden is
running", above). The job file and Droverish gain nothing, so no job file and no process has to
say `"0.5"`. A version covers that one command, and still no other part of the command line.

**Version 0.6, release 0.6.0,** adds one thing, in the job file: `mode` on a tree request in the
header's `needs` (job-file.md section 6), so that several jobs hold one checkout shared and a
job that rewrites it holds it alone. A job file that puts `mode` on a tree request says
`"version": "0.6"`. With it `{"name": ..., "mode": "shared"}` in the header's `needs`, which the
text allowed since 0.1, is held shared. One rule is new with it: what a job holds shared for its
whole run, nothing in the job may ask for exclusively. Droverish gains nothing. A Warden before
release 0.6.0 holds such a request exclusively.

**Version 0.7, release 0.7.0,** adds one thing, in the job file: `limits.wait` (job-file.md
section 5), the seconds a job may wait with nothing of its own running before it is ended, or
`null` for no limit. A job file that names it says `"version": "0.7"`. **The limit holds for
every job, whatever version its file says:** one that names none has 30 minutes. A run ended
this way exits with code 4, a code of its own. Droverish gains nothing. A Warden of release
0.7.0 or later tells a job what its units wait for and who holds it; under an older one Drover
knows that only before the job has begun.

**Version 0.8, release 0.8.0,** adds no field, in the job file or in Droverish, so no job file
and no process has to say `"0.8"`. It adds a paragraph to job-file.md section 6, on jobs that
each hold for their whole run what another's units wait for: Warden finds them, and the job
that closed the cycle has its waiting units refused, each not run with a reason that names the
cycle. It needs a Warden and a Drover of release 0.8.0.

**Version 0.9, release 0.9.0,** adds one field to the job file, `follows` on a plain process
with a `width`, and two lines, `width` to such a process and `held` from it (job-file.md
section 6c). A job file that uses the field says `"version": "0.9"`. Drover changed and Warden
did not. `node/drover.mjs` gains `follow()`.

**Version 0.10, release 0.10.0,** adds two fields to a service, `lanes` and `busy`, and one to
a process, `uses` (job-file.md sections 2 and 6b). A job file that uses one of them says
`"version": "0.10"`. Under a Warden of an earlier release the lanes are not counted, and Drover
says so.

**Version 0.11, release 0.11.0,** adds one name with a meaning to the named resources,
`system-load` (job-file.md section 6d), and no field. A job file that asks for it says
`"version": "0.11"`. Under a Warden of an earlier release the name is a resource like another
and no load is made, and Drover says so.

**Version 0.12, release 0.12.0,** adds one file, monitor.md: the messages by which a program
that shows Warden's state asks for it and is told what changes. With it the state that
`python -m drover status --json` gives is specified. The job file and Droverish gain nothing,
so no job file has to say `"0.12"`.

**Version 0.13, release 0.13.0,** adds one message to monitor.md, `history` (its section 8):
a program asks Warden what held lanes in a stretch of the last two hours, and is answered
from a record Warden keeps in memory. The job file and Droverish gain nothing, so no job
file has to say `"0.13"`.

**Version 0.14, release 0.14.0,** adds two members to the state of monitor.md (its section
4d): `times`, the expected time of each unit that waits or runs, and a job's `expected`,
when it is expected to end. Warden works them out from what ran since it started, and they
decide nothing. The job file and Droverish gain nothing, so no job file has to say `"0.14"`.

**Version 0.15, release 0.15.0,** adds what Warden keeps on disk to monitor.md (its section
8d): `earlier` in a `history` request, `warden` in the records of an earlier Warden, the end
`lost`, and the state's `store`. The job file and Droverish gain nothing, so no job file has to
say `"0.15"`.

**Version 0.16, release 0.16.0,** adds one field to the job file, `backstop` on a plain
process (job-file.md section 6e), and one member, `backstop`, to a grant, to the `go` event and to
a record in monitor.md. A job file that uses the field says `"version": "0.16"`. Drover does it;
Warden passes the number on to who shows it, and grants as before.

**Version 0.17, release 0.17.0,** adds one field to the job file, `priority`, in the header and
on a process (job-file.md section 6f), the same attribute to a unit in Droverish, and to monitor.md
the state's `timing` and a grant's `priority`. A job file that uses the field says `"version":
"0.17"`.

**Version 0.18, release 0.18.0,** adds one field to the job file, `port` on a process
(job-file.md section 6g): each copy has a TCP port of its own on 127.0.0.1, in `DROVER_PORT` and
as `{port}`. A job file that uses the field says `"version": "0.18"`. Droverish and monitor.md
gain nothing.

**Version 0.19, release 0.19.0,** adds one field to the job file, `leave` on a process that
speaks Droverish (job-file.md section 6h): when Drover ends the process, it closes its standard
input first and ends its tree only after that many seconds. A job file that uses the field says
`"version": "0.19"`. Droverish gains one rule, not a line: standard input closes while units run
only when Drover ends the process (section 4). It also adds a way to stop a job: a line
`stop` on Drover's standard input, and exit code 5 for a job stopped so (job-file.md section
10); and `--echo`, the processes' output as it comes, with `--echo json` all of a run as
JSON objects (section 11). monitor.md gains nothing.

**Version 0.20, release 0.20.0,** adds no field to the job file and nothing to Droverish. It adds
`python -m drover stop JOB [--now]`, a stop of a job from any terminal, through Warden
(job-file.md section 10), and one member of a job in monitor.md, `stopping` (section 4a); a
Warden of it takes `"0.20"` as a monitor's version. It needs a Warden and a Drover both of
that release. Drover also keeps what a process prints while it leaves at the job's end
(job-file.md section 6h), which needs nothing of Warden's release. **Release 0.20.1**
adds nothing to the text but a sentence of monitor.md section 6: a clock that ended and
began again between two looks is sent again. **Release 0.20.2** adds nothing to the text:
Drover waits for its removals of a WSL unit's folder, which it had left running unseen, and
the release is checked and tagged by `bin\release-check.cmd` and `bin\release-tag.cmd`.
**Release 0.20.3** adds no field and changes nothing Drover or Warden does: a new file,
[running.md](running.md), says what was said nowhere or in pieces (the commands, every exit
code, where a run leaves its logs, `result.json` member by member), and job-file.md marks
"not built" where a field or an option is described.

- **This Drover speaks 0.1 to 0.20.** A job file that says `"version": "0.1"` and a process
  that says `"v": "0.1"` run unchanged.
- **A job file that uses `services` says `"version": "0.2"`;** with `"0.1"` the field is
  refused. **One that uses `sets` says `"0.3"`; one that puts `mode` on a tree request says
  `"0.6"`; one that names `limits.wait` says `"0.7"`; one that uses `follows` says `"0.9"`;
  one that uses a service's `lanes` or `busy` or a process's `uses` says `"0.10"`; one that
  asks for `system-load` says `"0.11"`; one that uses `backstop` says `"0.16"`; one that uses
  `priority` says `"0.17"`; one that uses `port` says `"0.18"`; one that uses `leave` says
  `"0.19"`.**
- **`drover.process` writes 0.20:** a program that uses it names 0.20 in its `listed` line, so
  it needs a Drover that speaks 0.20, which is what a project gets by pinning the tag.
  **`node/drover.mjs` writes 0.4** (0.3 before release 0.18.4): its `serve` may run several
  units at once and then sends their CPU time, and 0.5 to 0.20 add nothing it has to say. Its
  `follow()` is of 0.9 and sends no version.
- **There is no release 0.1.3.** A tag of that name was made and deleted the same day; it held
  the code of release 0.2.0 under the wrong number.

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
  each job file and each process by the rules of the version that one named. The projects on this
  machine are few and move together, so a Drover is expected to drop an old version soon.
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
  is running" (since 0.5).

## Open points

A point is listed here when the text cannot be relied on yet. Each is marked **OPEN** where it
appears in the two files. Points 1 to 7, 9 and 10 are settled, and their text is in the two
files and above.

| # | Point |
|---|---|
| 8 | A ninja build under Drover (`tool`, job-file.md section 6a): built into the runner; its wording is approved provisionally. Open: which ninja each project builds with, and WSL |
