# The Lanes specification

This folder is the contract a project meets to run its builds and tests under Drover. It is the only
part of this repository a project needs to read. The reasoning behind it, the inventories and the
superseded drafts are in `../topics/`; where the two differ, this folder is right.

**Status: version 0.11, release 0.11.6, tagged `spec-0.11.6` (release 0.11.6 adds nothing to the text and changes neither Drover nor Warden: the LLVM cache server's holder puts a server it starts in a job object of its own, so that the server ends with the holder also where the holder runs as the Python install manager's `python`, whose launcher lets what the interpreter starts leave every job; the definition's version is `lease-v6-t4-2` (spec/shared-services.md); release 0.11.5 adds nothing to the text and changes Warden only: Warden starts a service suspended and puts it in its job object before it runs, so that what the service starts in its first instant is in its tree and ends with it, where before such a child could escape (not the escape of what a `python` launcher's interpreter starts, which has another cause: shared-services.md, the LLVM cache server); and the second shared service, the LLVM cache server, is defined in this repository (`services/llvm-cache/`, spec/shared-services.md); release 0.11.4 adds nothing to the text and changes Warden only: a job that holds `system-load` for its run raises the lanes when it first has something on offer, and no longer at its `hello`, so that the raised lanes are shared with its first unit by the usual order, where before the jobs already there, which had units on offer, took every raised lane and the job that asked for the load waited for one of their units to end; release 0.11.3 adds nothing to the text and changes Drover only: under Warden, Drover says that a unit is done only after it has offered the units that end made ready, so that Warden has them on offer when it shares the lane the unit gives back, where before the `done` came first and the lane went to another job that had units on offer, though it was above its share, and a job whose units follow one another waited at each step for a unit of the other job to end; release 0.11.2 adds nothing to the text and changes Drover only: under Warden, while another job wants lanes, a lane that a process that follows was told and does not hold is asked back only when it has gone unheld for a quarter of a second, where before a pool of workers, which holds one lane fewer between one worker's end and the next one's start, was told a lane fewer at every worker's end, and one that keeps to its width lost that lane to the other job each time; release 0.11.1 adds nothing to the text and changes Warden only: a job with two builds or more keeps its even share when another job arrives: what its builds may have out is counted once for the job, and builds that have more are cut from the largest, each lane once, where before each build was cut by all that the whole job was over, so that two builds at four lanes each fell to their two units beside a share of four; and a build's level that has risen is said before the grants of a pass, so that the lane one build gives back for another of its job is granted in that pass and not the next; release 0.11.0 adds a resource of Warden's own to the text, `system-load`: a job asks for the resource `system-load`, which is Warden's own and declared by no job file: while anything holds it the lanes to share are the machine's logical processors and two more, for every job by the usual order, and Warden keeps those that nothing uses in busywork of its own, which ends at once when a lane is granted; when it is let go the lanes are the settings' budget again and nothing is ended; and it mends one fault in Drover: a `done` that Drover reads after it ended the process for another unit's limit is no longer taken as a fault of the job, which had ended such a job with exit code 2; release 0.10.2 adds no field and changes neither program: the first shared service, tbbroker, is defined in this repository (`services/tbbroker/`, spec/shared-services.md): a job file copies its declaration, and the shared `version` makes every project's copy one service; release 0.10.1 changes Drover only: a run on the machine's usual pipe that finds a Warden of an older release than its own Drover with no job and no service under it has it stop and starts one of its own release; release 0.10.0 adds three fields to the text: a service says how many lanes its own work takes (`lanes`) and whether the first unit that uses it waits for them or starts at once (`busy`), a process says which services its units use (`uses`), and Warden counts a service's lanes against the budget, once, while a unit that uses it runs; release 0.9.7 adds a sentence and no field to the text: a ninja build that has printed no status line for half a second, as one in long edges has not, counts as not using the tokens that lie untaken in its semaphore: when another build of its job goes without, they are given to that build, but for one; release 0.9.6 adds a sentence and no field to the text: a process that follows and for under a quarter of a second holds less than it was told, as a pool of workers does between one worker's end and the next one's start, still counts as using every lane it has; release 0.9.5 adds a paragraph and no field to the text: two builds of one job that run at the same time, each a ninja build or a process that follows, are kept to an even share of the job's lanes; release 0.9.4 adds two paragraphs and no field to the text: a service's standard input stays open and is closed to ask the service to leave, and a server that something else may start too is declared through a program that looks first; release 0.9.3 adds nothing to the text: a ninja build's first tokens are granted with the build's own `go`, and a job with a ninja build needs a Warden of release 0.9.3; release 0.9.2 adds a paragraph and no field to the text: Drover gives every job an `mspdbsrv.exe` of its own by setting `_MSPDBSRV_ENDPOINT_`; release 0.9.1 adds nothing to the text: under Warden a unit that waits for a resource no longer keeps a copy's free place from the units listed after it; 0.9 adds `follows`: a plain process whose width follows the lanes while it runs, by the lines `width` and `held`; 0.8 added no field: it says what becomes of jobs that each hold what another waits for, which Warden now finds, refusing the waiting units of the job that closed the cycle; release 0.7.4 added nothing to the text: a Drover that hangs is ended, by its own watchdog and by Warden; release 0.7.3 changes the default wait limit, which leaves out a wait for lanes alone; releases 0.7.1 and 0.7.2 add nothing to the text: Drover waits out a silent Warden, and Warden is not held up by a job that does not read; 0.7 adds `limits.wait`: a job that waits with nothing of its own running is ended at a limit, 30 minutes if it names none, with exit code 4; 0.6 added `mode` to a tree request in the header's `needs`: a checkout that several jobs hold shared; 0.5 added a command that says which Warden is running; 0.4 added `cpu` to the `progress` line, with CPU time measured and CPU limits enforced, on Windows). Its wording was approved by the owner on 2026-11-30,
section 6a of the job file provisionally. Written since, and approved on 2026-12-04: section 6b of
the job file (services), and the sentence in 6a on how a build that ignores the jobserver is told.** A session new to this starts at
[../README.md](../README.md).

## What is specified

| File | Subject |
|---|---|
| [job-file.md](job-file.md) | The job file: the processes of a job, their order, their resources and limits |
| [droverish.md](droverish.md) | Droverish: the lines a process exchanges with Drover on its standard input and output |

The `drover` package in [../python/](../python/README.md) implements both files as far as they go:
a checker for job files, a driver that tests one process over the pipe, and the module a Python
test program uses to speak Droverish. [../node/](../node/README.md) has that last module for Node.js.

Since version 0.5 this file also specifies one command: how to ask which Warden is running
("Which Warden is running", below).

Not specified here, because no project writes against it: the protocol between Drover and Warden
(`../topics/design-protocol.md`), and how Warden shares lanes (`../topics/design-server.md`).

## In one paragraph

A **job** is one run of a project's build or tests. A **job file** lists the job's **processes**.
Drover starts them. A process is either **plain**, one command that is one unit of work, or it
**speaks Droverish**: it prints the list of its **units**, Drover names the unit to run
next, and the process reports each one done. Drover starts nothing until Warden, the machine-wide
server, says a unit may go. An existing test program takes part by accepting a flag that makes it
speak the interface; without the flag it runs as it always did.

## What works at 0.10

This text describes Drover working with Warden. **At 0.10 Warden is a prototype. Since
release 0.2.0 a routine run is under it:** `python -m drover run JOBFILE` starts a Warden in the
background if none is listening, and `--alone` is the exception that runs with none (the owner,
2026-12-02). Run alone, the runner decides the starts itself and keeps what runs at once within
its width; wherever the two files say "Warden allows" or "the lanes on offer", read "the
runner's width". A job file and a process written to this text run either way as they are.

**What 0.10 gives only under Warden: sharing between jobs.** Alone, two runs side by side each keep
to their own width and know nothing of each other, but for the named resources below. Since
release 0.1.1 a run that finds a Warden takes its lanes and its named resources from it
(`../topics/warden-slice.md`); the table says where that differs.

| Part | At 0.11 (release 0.11.6) |
|---|---|
| Header: `project`, `job`, `version`, `params`, `env`, `wsl`, `logs`, `needs` (a tree, `wait`) | Works |
| A job that only waits: `limits.wait` | Since release 0.7.0 (job-file.md section 5). A job that has waited longer than its wait limit with nothing of its own running is ended, with exit code 4 and a line saying what it waited for; the limit is `limits.wait`, `null` there for no limit, and 30 minutes for a job file that names none, **so a job file written for an earlier version has it too**. About a minute into a wait Drover says what the job waits for. Under Warden it also says who holds it, if Warden is of release 0.7.0; alone it says "another job". Before 0.7.0 a job waited without limit. **Since release 0.7.3** the 30 minutes of a job file that names no limit leave out the time the job waits for lanes alone, so such a job is not ended for queueing behind long units; a `limits.wait` the file names covers that wait too |
| A resource held shared for the job's whole run: `mode` in the header's `needs` | Since release 0.6.0, under a Warden of that release: `{"tree": ".", "mode": "shared"}` (version 0.6) and `{"name": ..., "mode": "shared"}`. Jobs that hold it shared run together; a job that asks for it exclusively waits for them, and while it waits a later shared job waits behind it. Before 0.6.0 `mode` on a tree was refused, and on a name it passed the check and was dropped: the job held the resource exclusively. **Under an older Warden, and run alone, a shared request is still held exclusively;** Drover says so in one line |
| `sets` and `--set NAME` | Since release 0.3.0: job-file.md section 9. A set is what `--only` and `--exclude` would say; `--exclude` adds to it; `--only` with `--set`, and a set the file does not have, are refused. A file that uses `sets` says `"version": "0.3"` |
| Process: `name`, `run`, `cwd`, `env`, `host`, `plain`, `namespace`, `after`, `copies`, `width`, `defaults`, `wrapper` | Works. A `width` is chosen once, when the process starts. Since release 0.3.0 every plain process but a ninja build finds its width in `DROVER_WIDTH` (1 with no `width`), so a `width` needs no `{n}`; and `{n}` in a WSL process's `env` is the chosen width, where before it was the least |
| A batch file as a process's command (`npx`, `npm`, any `.cmd` or `.bat`) | Since release 0.3.4 it is started, through `cmd.exe`, by its bare name or its path, as a process, a `wrapper`, or a service of a run with `--alone`; an argument with a `%`, a `"` or a line break is refused by the checker. Before, the checker passed it and the run could not start it, unless `run` began with `cmd /c`. **A service under Warden is started as before:** a batch file there starts, with Windows' own quoting, and the checker refuses the same arguments |
| Placeholders, WSL paths, selection by `--only` and `--exclude`, the checks of job-file.md section 8 | Work. Since release 0.3.0 `--exclude` leaves out a plain process, also one brought by `--only`; since 0.3.1 a process it leaves out counts as passed for those that follow it (in 0.3.0 they were not run) |
| Droverish: every line; `slots`, `exclusive`, `after`, `retry`, `skip`, `w`, `needs`, `out` and `log`, `progress` | Works, on Windows and inside WSL |
| Wall limits, of a unit and of the job | Work |
| A private temporary directory for each unit and process | Works. Inside WSL it is on the Linux side, under `/tmp/drover`, since release 0.1.2. **Releases 0.1.0 and 0.1.1 had a defect there:** the directory was under `/mnt/c` and only `TMPDIR` pointed at it; tests that need case in names, file modes or FIFOs failed, and what wrote many temporary files ran several times slower. Under Warden a job's folder lies under a root that Warden owns and empties |
| Resources of scope `job` | Work: places, shared holders, and a waiting place stops new shared grants |
| Resources of scope `project` and `machine` | **In part.** Alone, each is a named mutex of Windows: it shuts out other runs on this machine, with a count of 1 whatever is declared, and a `shared` request shuts them out too. Under Warden they work, counts and shared holders included. A run alone and a run under Warden do not see each other's |
| `holds` | On a plain process. **Ignored, with a warning,** on a process that speaks Droverish |
| `sensitive` | On a process: normal priority. On a unit: **no change of priority.** Under Warden, while a sensitive unit or a unit of a sensitive process runs, Warden lends no lanes over the budget. It does not quiet the machine |
| `tool: "ninja"` | On Windows, with ninja 1.13 or later. Refused for a WSL process. Under Warden since release 0.1.2 (`../topics/warden-slice.md`); release 0.1.1 refused it there |
| Containment | On Windows, since release 0.1.1: every process a run started, and what those started, ends when Drover ends, however it ends. **Inside WSL in part:** a Linux process that left its session lives on |
| CPU time | **On Windows, since release 0.4.0.** Drover measures the CPU time of each process's whole tree, children included: a plain process's is its unit's, and so is what the tree of a process that runs one unit at a time uses between `run` and `done`. `result.json` has it as `cpu` for each unit, in seconds over all its tries, and as `cpu` for the job. It is counted in ticks of 15.6 ms for each thread. Before 0.4.0 nothing was measured and `cpu` was what a process reported |
| CPU limits (`limits.cpu`, a unit's `cpu`) | **On Windows, since release 0.4.0.** A unit over its limit is ended as `error`, and one that ends over it is `error` too; the job's limit covers every Windows process of the job and ends the job. In a process with `slots` the limit is applied to what the process reports as the unit runs (version 0.4 of Droverish; `drover.process` sends it by itself, `node/drover.mjs` has no slots). What `drover.process` sends is the CPU time of the unit's thread and, since release 0.4.1, of the children it starts with `unit.popen` or, with `serve(..., children=True)`, through `subprocess`; other children and other threads are not in it; for such a process that says an earlier version it is **not enforced, with a warning**. **Inside WSL nothing is measured or enforced,** with a warning, and the job's limit does not count WSL processes. Services are not counted. Until release 0.4.2 a unit, or a job, whose processes ran on several processors at once was ended late, at up to that many times its limit. Before 0.4.0 every CPU limit was ignored, with a warning. No default limits from Warden, and no limit from history |
| `on_timeout`, `desktop`, `port`, `artefacts`, `scratch`, `secret_env` | **Accepted and not acted on,** with a warning. A process that asks for a `desktop` gets none |
| `expect`, and anything that needs history | **No history is kept;** each run leaves `result.json`, `lanes.log` and a log per process. Alone, a unit's `expect` is ignored. Under Warden it is taken as the unit's expected time: the allowance is charged by it, and only a unit expected to be short is let through on a kept lane |
| `--list`, `--repeat`, `--rerun` | **Not there** |
| `services` | Since release 0.2.0: job-file.md section 6b, under Warden and with `--alone`. Tried on a stand-in service, and since 2026-12-05 on twinBASIC's LLVM cache server under a Warden of a trial's own. Since 0.3.2 an idle service's `hold` is cut short for a job that declares it differently, and `welcome` tells a job of a shared service started from a declaration that differs from its own (Warden logs it; Drover keeps it and does not show it). **Since release 0.10.0 (version 0.10): a service that holds lanes.** A service says how many lanes its own work takes (`lanes`) and whether the first unit that uses it waits for them or starts at once (`busy`), a process says which services its units use (`uses`), and Warden counts a service's lanes against the budget, once, while a unit that uses it runs. With `"busy": "wait"` the unit starts when its own lanes and the service's are free; with `"start"` it starts when its own are, and the lanes in use stand above the budget until running units end. Tried on a stand-in and on twinBASIC's LLVM cache server, whose own threads do nine tenths of an LLVM build's work: beside a build on four server threads the other units had three of eight lanes. It needs a Warden of release 0.10.0: under an older one the lanes are not counted, and Drover says so. With `--alone` the lanes come off the run's width. Nothing checks `lanes` against what the service uses (`../topics/services.md`, "A service that holds lanes"; `../topics/llvm-cache.md`, section 8f). **Mended in release 0.11.5, in Warden:** a service is started suspended and put in its job object before it runs, so what it starts in its first instant is in its tree and ends with it. Before, it was put there a moment after its start, and a child of that moment could escape. It reaches a machine when its Warden is of release 0.11.5; a run alone was not concerned. **It does not reach what the Python install manager's `python` starts:** that launcher puts the interpreter in a job of its own that lets what the interpreter starts leave every job, Warden's too, under every release. Found after the release (`../topics/llvm-cache.md`, section 8h); a service whose program starts something that must end with it puts that in a job of its own, as the LLVM cache server's holder does since release 0.11.6 (`lease-v6-t4-2`). Releases before 0.2.0 refuse the field |
| A Warden that is silent, its pipe whole | Since release 0.7.1 Drover asks Warden for a sign of life every 5 s. After 10 s without a word from it Drover says so in one line and goes on: the units that run go on, and nothing new starts. When Warden answers again Drover says that too. After 5 minutes of silence the job is ended with exit code 3, as when Warden is lost. The wait limit does not count the time Warden was silent. It needs nothing of Warden's release. Before 0.7.1 only a broken pipe was acted on: a job under a silent Warden waited until its wait limit |
| A job that does not read what Warden sends it | Since release 0.7.2, under a Warden of that release, it holds nobody up: the other jobs are served as before. After 60 s `status` shows it as not reading; after 60 s more Warden closes its connection, and the job is ended with exit code 3 as one that lost its Warden. A Drover stopped in a debugger is that case. Before 0.7.2 Warden stood still for every job until that one read |
| A Drover that hangs | Since release 0.7.4. **While it ends its job:** each step of the ending (ending a process, closing its builds, taking leave of Warden, writing the result) has 15 s; a step that takes longer has Drover's own watchdog print one line on standard error and end the process, with exit code 3 if Warden was lost, 4 at the wait limit, otherwise 2, and no result written. The job's folder is removed after the result is written; a removal that takes more than 60 s ends the process with the job's own exit code and leaves the folder. **While it runs,** under a Warden of release 0.7.4: a Drover that has sent Warden nothing for 60 s, its connection whole, is shown in `status`, and after 5 minutes (`silence` in Warden's settings; `null` for never) Warden ends its process with exit code 3. Either way what the job started ends with it. This covers a Drover of release 0.7.1 or later, which pings; **a Drover stopped in a debugger for 5 minutes is ended, and so is one whose own output nobody reads for 5 minutes.** Before 0.7.4 a Drover that hung with its connection whole kept its lanes and resources until someone ended it |
| Jobs that each hold what another waits for | Since release 0.8.0 (job-file.md section 6), under a Warden and a Drover of that release. Jobs that hold resources for their whole run, each with nothing running and every unit it has ready waiting for what another of them holds, are found about a second after the last has come to a stand. That job's waiting units are refused: each is not run, with a reason that names the jobs, what each holds and what each waits for; the job ends with exit code 1, and the others go on. Only what the header's `needs` hold counts. Before 0.8.0, with an older Warden or Drover, and in a run alone, such jobs wait until their wait limits |
| A run with no Warden listening | Since release 0.2.0 it starts one in the background and runs under it; if that fails nothing is run and the exit code is 3. Since 0.3.2 a run that finds a Warden that is stopping waits until it has gone and then starts a new one. Before 0.2.0 it ran alone at a default width |
| System load | Since release 0.11.0: a job asks for the resource `system-load`, which is Warden's own and declared by no job file: while anything holds it the lanes to share are the machine's logical processors and two more, for every job by the usual order, and Warden keeps those that nothing uses in busywork of its own, which ends at once when a lane is granted; when it is let go the lanes are the settings' budget again and nothing is ended (job-file.md section 6d). `status` says who holds it and how many lanes are in busywork. Tried on this machine's Warden: 18 lanes, 17 of them in busywork beside one unit, and 12 with nothing spinning before and after. It loads processors only: the fault it was built after, which needs a process to be 0.6 s late, did not show in 30 runs under it. Not tried: beside another project's job. In a run with no Warden, and under a Warden before this release, no load is made, and Drover says so |
| Shared services | Since release 0.10.2: a service that several repositories use is defined in this repository, in `services/<name>/`, with every program it needs, and a job file copies its declaration from shared-services.md. tbbroker is the first; tried on the real broker on a pipe of the tests' own and under a Warden of a trial's own. Since release 0.11.5 the second is the LLVM cache server (`llvm-cache` at `lease-v6-t4`): a holder that finds the newest twinBASIC install on the Desktop, uses the server that is there or starts one with four threads, and holds four lanes; tried on a stand-in server and on BETA 997's real one under a Warden of a trial's own, not with a build. **Since release 0.11.6 (`lease-v6-t4-2`)** the holder puts a server it starts in a job object of its own, so that it ends with the holder however the holder was started; at `lease-v6-t4` a server it started lingered 15 s after a holder run as the Python install manager's `python`. A job at one version waits for the jobs at the other; tried through that `python` under a Warden of a trial's own on the stand-in server, not on the real one. Not built: a job file that names a shared service and leaves the rest to Drover |
| Which Warden is running | Since release 0.5.0: `python -m drover status --json`, below. A Warden of an earlier release does not say which it is, and the command then gives `null` for both of its values. A run under a Warden older than its Drover says so in one line and in the record's `warnings`, and goes on. Since release 0.10.1: a run on the machine's usual pipe that finds an older Warden with no job and no service under it has it stop and starts one of its own release ("Which Warden is running", below) |
| A unit that can never fit | Under Warden a unit whose weight, or least width, is above the budget is refused and not run. Since release 0.5.1 that goes by the largest budget in force since the job began: a unit above a budget that was lowered while its job ran waits for the budget and is not refused. Since 0.5.1 a unit wider than the lanes of a job run with `--width N` is refused too; before, it was neither refused nor ever started |
| A budget changed while jobs run (`warden --reload`) | Since release 0.5.1 every job under Warden is told, and Drover says so in one line; a ninja build then gets tokens up to the new budget, where before it kept to the one its job began with. A job run with `--width N` keeps its lanes. Nothing was ever started over the new budget |
| Resources a job holds for its whole run, and a unit that needs several | Since release 0.5.1 a unit that waits for several resources, one of them held by another job for its whole run, no longer keeps the others shut against the jobs behind it meanwhile |
| Stopping Warden | Since release 0.3.2 `warden --stop` lets the jobs under it finish and takes no new job, and the command waits until Warden has gone; `warden --abort` ends it at once, and every job under it with exit code 3. Before, `--stop` did what `--abort` does |
| A width that follows the lanes (`follows`, job-file.md section 6c) | Since release 0.9.0 (version 0.9): a plain process with a `width` and `"follows": true` starts at its least width, is told a wider or narrower one in `width` lines and says what it holds in `held` lines; a process that holds more than it was told is ended, exit code 2. Under Warden each lane above the least is a grant, shared as a ninja build's tokens are; Warden itself did not change. On Windows; inside WSL it is not tried. `follow()` in `node/drover.mjs` is the process side for Node.js. **Mended in release 0.9.6:** a process that follows, under Warden, that was told a narrower width while units of its own job waited and then held all of it, is offered a lane again when no unit of the job waits. Before 0.9.6 no offer was made for it again, because it speaks only when what it holds changes: it kept that width to its end, also with the lanes free (found by vitest-project; `../topics/following-width.md`, section 18). **Mended in release 0.11.2:** under Warden, while another job wants lanes, a lane that the process was told and does not hold is asked back only when it has gone unheld for a quarter of a second. Before, a pool of workers, which holds one lane fewer between one worker's end and the next one's start and says so, was told a lane fewer at every worker's end: one that had started its next worker by then was told the same lane again at once, and one that keeps to its width lost the lane to the other job and stood below its share until it was offered a lane again. A lane that does lie unused comes back a quarter of a second later than before (found by a trial with a real tool; section 21 there) |
| Units that wait for a resource, listed ahead of units that need none | Since release 0.9.1, under Warden: a unit of a Droverish process that waits for a resource Warden grants no longer keeps a copy's free place from the units listed after it, which run on that copy and on further copies up to `copies`. For each free place of a copy one unit that needs such a resource and one that does not may be on offer; if Warden releases both, the second is not started, its grant goes back, and it is offered again when a copy has room. It needs nothing of Warden's release. Before 0.9.1 the first unit that waited for a resource kept the one idle copy, no further copy was started, and the units after it waited with lanes free until the units ahead of them were done. A run with `--alone` never had this |
| An `mspdbsrv.exe` of the job's own (`_MSPDBSRV_ENDPOINT_`, job-file.md section 7) | Since release 0.9.2, on Windows, under Warden and alone: Drover sets the variable for every process of a job to the last part of the job's folder, the same for all processes of one run and different for every run, so that MSVC's `cl /FS` starts its server inside the job and loses it only when the job ends. A job file that names the variable in `env` keeps its own value, and a `null` there leaves the process with none. A process inside WSL gets none, and a service gets none. A wrapper that restores a saved environment loses it, with no error. Before 0.9.2 a job's build shared the server of whichever job started it, and failed or not when that job ended (`../topics/mspdbsrv.md`). It needs nothing of Warden's release |
| A ninja build's first tokens, under Warden | Since release 0.9.3: Drover offers them with the build's own unit, Warden grants what its order allows together with the build's lane, and Drover puts them into the semaphore before it starts ninja. Before, Drover started ninja and then asked for them, and under load ninja looked at the semaphore first and ran its first edges narrower than it was granted, until one ended. **It needs a Warden of release 0.9.3:** under an older one Drover refuses a job that has a ninja build, with exit code 2, and runs any other job. A Drover of an older release runs under a Warden of 0.9.3 as before. A run alone is unchanged |
| A service's standard input, and how a service is asked to leave (job-file.md section 6b) | Since release 0.9.4, under Warden and alone: a service's standard input is a pipe that stays open for as long as the service is wanted, with nothing ever written to it. To ask a service to leave, its standard input is closed and its `stop` command, if it has one, is run as well; it then has 10 seconds before its whole tree is ended. So a program that holds something while its standard input stays open, and lets go when it ends, is a service as it is (tried on the holder of a lease on twinBASIC's LLVM cache server, with no server there and with one there first). **What changes for a job file written before:** a service with no `stop` command is no longer ended at once, and one that does not read its standard input lingers its 10 seconds; a service that read its standard input and expected its end at once now waits. When Warden itself ends, every service's tree is ended at once, as before. **It needs a Warden of release 0.9.4:** under an older one a service still has an empty standard input, and Drover says only that its Warden is older |
| A ninja build's first tokens, in a run alone | Since release 0.9.4: with `--alone`, Drover makes a ninja build's process only after its first tokens are in the semaphore, as it does under Warden since 0.9.3. Before, alone, ninja could look first and run its first edge narrower than its width |
| An even share between a job's builds (job-file.md section 6c) | Since release 0.9.5, under Warden and alone: two builds of one job that run at the same time, each a ninja build or a process that follows, are kept to an even share, counted in whole lanes. A build that uses every lane it has and goes without for half a second is given what the others do not use, but for one lane each keeps above what it uses; then the largest is asked for one lane at a time while it has two or more above it, and a difference of one is left. A lane moves only when its holder lets it go, a process that follows at its own word and ninja at an edge's end, so a ninja build in one long edge gives nothing and keeps lanes it does not use. **What changes for a job file written before:** a build that ran beside another and had every lane now ends later, and the other sooner; a job with one build, and the job's own units, are as before. Before 0.9.5 the build that could take lanes first had every one, and the other kept its least width until the first had ended (`../topics/following-width.md`, sections 12 to 15). **Mended in release 0.9.6:** a process that follows and for under a quarter of a second holds less than it was told, as a pool of workers does between one worker's end and the next one's start, still counts as using every lane it has. In release 0.9.5 each such dip began the half second anew and took back what had been asked of the larger build, so a real tool came to its share late or not at all (sections 16 and 17 there). **Since release 0.9.7:** a ninja build that has printed no status line for half a second, as one in long edges has not, counts as not using the tokens that lie untaken in its semaphore: when another build of its job goes without, they are given to that build, but for one, and such a build counts as going without only if no token lies there. Before, a ninja build in one long edge kept the tokens it had passed over, and the other build stopped at an even share while those lanes stood idle. A build that first brings its own manifest up to date, as one that CMake made does when CMake has to run again, is quiet in the same way: it gives its lanes but two to a build that goes without meanwhile, and had its even share again 2.2 to 2.7 s after CMake was done (one run each; section 19 there). **Mended in Warden in release 0.11.1:** under Warden, a job with two builds keeps its even share when another job arrives. What its builds may have out is counted once for the job, and builds that have more are cut from the largest, each lane once. Before, each build was cut by all that the whole job was over: two builds at four lanes each beside a share of four fell to their two units, and came back to the share over the next seconds. And a lane that one build gives back for another of its job is granted in the pass in which it comes back, where before it was granted a pass later (0.05 to 0.27 s in the runs of section 15 there). Shown in the simulator; not tried on real programs (section 20 there). **But for that mend it needs nothing of Warden's release** |
| A unit that follows another, beside another job | Since release 0.11.3, under Warden: Drover says that a unit is done only after it has offered the units that end made ready (a unit `after` it, or the next of a process's units), in the same pass. Warden then has them on offer when it shares the lane the unit gives back, and the job has that lane when the usual order makes it the job's. Before, the `done` came first: Warden, with the lane free and nothing of the job on offer, gave it to another job that had units on offer, though it was above its share, and the next unit started only when a unit of that job ended. A job whose units follow one another waited so at each step, beside a job of long units for up to the length of one. Warden's code did not change. **Mended in release 0.11.4, in Warden,** the like at a job's start: a job says `hello` and offers its units a moment later, and one that holds `system-load` for its run raised the lanes at its `hello`, so the jobs already there, which had units on offer, took every raised lane and the job that asked for the load waited for one of their units to end. Now its hold raises the lanes when the job first has something on offer, and they are shared with its first unit by the usual order. Such a job is welcomed at the usual lanes and told the raised count a moment later; one that never has a unit on offer raises nothing. It reaches a machine when its Warden is of release 0.11.4. Lanes that are free when a job arrives were wanted by no job, and it has them when it offers (both found by a test's timeline; `../topics/cdr-summary.md`, "Found by repeated runs (2026-12-08)") |
| `--width N` under Warden | Since release 0.2.0: a block of exactly N lanes, the job's own for its whole run. Before, it was not used there |
| A fault inside Warden | Since release 0.2.0 one that can be pinned on a job's message ends that job only; any other ends Warden, and every job under it with exit code 3. Warden keeps a log |
| `judge`, `cases`; `runs`, `fresh`, `group`, `measure`; the `ready` line | Reserved, as the two files say |

A job file should not lean on a part marked ignored or not acted on. The runner's own
account, with what was measured, is in [../python/README.md](../python/README.md).

## Which Warden is running

Since version 0.5 (the owner, 2026-12-04: "add the possibility to query Warden's spec version";
and, of the forms it could take, "A command").

One Warden serves every job on the machine, and it is started by whichever run first finds none,
from the `warden` package beside that run's `drover`. So the Warden that is up may be of another
release than the Drover a project has pinned: an older one, if another project's run started it.
A session, a script or a person asks which it is with one command:

```
python -m drover status --json
```

It prints **one JSON object on one line** on its standard output, and nothing else there.

```json
{"warden": {"release": "0.11.6", "spec": "0.11"},
 "drover": {"release": "0.11.6", "spec": "0.11"},
 "state": { ... }}
```

| Member | What it is |
|---|---|
| `warden` | The Warden that is listening: `release`, its release as three numbers, and `spec`, the version of this text it was written for, as `major.minor`. Both are strings. **`null` when no Warden is listening.** A Warden of a release before 0.5.0 does not say: `release` and `spec` are then both `null` |
| `drover` | The Drover that was asked, in the same two members. Never `null` |
| `state` | What Warden said of itself and its jobs, or `null`. **Not specified:** it is the protocol's, and changes with it |

- **The exit code** is 0 when a Warden answered and 3 when none is listening.
- **The command starts nothing.** It does not start a Warden when there is none, and it takes
  no lane.
- **A receiver ignores members it does not know,** here as in a line of Droverish.
- **Without `--json`** the command prints the same for a person, among what Warden is doing:
  `Warden is release 0.11.6, of version 0.11 of the specification`, or that it does not say.
  That text is not specified.
- **A run does not refuse an older Warden.** `python -m drover run` under a Warden of an older
  release than itself, or of one that does not say, prints one line saying so, puts it among
  the `warnings` of `result.json`, and runs. What such a Warden lacks is in the table above,
  release by release. To have the newer one: `warden --stop`, which lets the jobs under it
  finish, and then any run of the newer Drover starts its own.
- **A run replaces an older Warden that is idle** (the owner, 2026-12-07: "Both", "They
  stand, build", "Release 0.10.1"; since release 0.10.1). A run that finds a Warden of an older
  release than its own Drover, with no job under it, no service still running and no stop
  asked of it, asks it to stop, says so in one line, waits until it has gone and starts a
  Warden of its own release, under which it then runs with no warning. It does so only on
  the machine's usual pipe: a Warden on a pipe that was named (`WARDEN_PIPE`) is left as
  it is. A Warden of the same or a newer release is never replaced, nor is one from before
  a Warden could be asked to stop. A job that reaches the older Warden in the moment
  before the request is let finish, and the run waits for it. `status` replaces nothing.
- **Releases are compared as numbers,** part by part: `0.10.0` is newer than `0.9.2`.

## Versions

The language of the process interface is called **Droverish** (the owner, 2026-11-28).

**This release is 0.11.6, tagged `spec-0.11.6`. The version of the text is 0.11** (below,
"Version 0.11"). Release 0.11.6 changed neither Drover's code nor Warden's and added nothing to the job file or to Droverish: the LLVM cache server's holder (`services/llvm-cache/hold.py`) starts a server suspended, puts it in a job object of its own that ends it when the holder ends, and only then lets it run, so that the server ends with the service also where the holder runs as the Python install manager's `python`, whose launcher puts the interpreter in a job that lets what it starts leave every job, Warden's too (shared-services.md; `../topics/llvm-cache.md`, section 8h; the owner, 2026-12-09: "Holder jobs the server", "Release 0.11.6"). The definition's version is `lease-v6-t4-2`; a job file that copies it shares no server with one at `lease-v6-t4`, and a job at either waits for the jobs at the other. A project needs this release only for the files it brings; a run of it that finds an idle Warden of release 0.11.5 replaces it all the same. Release 0.11.5 changed Warden only and added nothing to the job file or to Droverish: Warden starts a service suspended and puts it in its job object before it runs, so that what the service starts in its first instant is in its tree and ends with it, where before such a child could escape. It was made for a service run as `python`, whose server outlived the service, and does not reach that case, which was found after the release to have another cause: the Python install manager's launcher lets what the interpreter starts leave every job, and was mended in release 0.11.6 (the table above; `../topics/llvm-cache.md`, section 8h; the owner, 2026-12-09: "Mend Warden to start a service suspended.", "Release 0.11.5"). Drover's code did not change; a run alone was not concerned, since Drover is in its job before it starts a service. The mend reaches a machine when its Warden is of release 0.11.5. With it comes the second shared service, the LLVM cache server, defined in this repository (`services/llvm-cache/`, shared-services.md; the owner, 2026-12-09: "Python holder here", "Commit, no release"); a project needs this release for it only for the files it brings. Release 0.11.4 changed Warden only and added nothing to the job file or to Droverish: a job that holds `system-load` for its run raises the lanes when it first has something on offer, and no longer at its `hello`, so that the raised lanes are shared with its first unit by the usual order, where before the jobs already there, which had units on offer, took every raised lane and the job that asked for the load waited for one of their units to end (the table above; job-file.md section 6d; `../topics/system-load.md`, section 8; the owner, 2026-12-09: "Look into the job that arrives with nothing on offer", "Commit and tag 0.11.4"). Drover's code did not change: a Drover of release 0.11.4 under an older Warden lacks nothing but this mend, which a machine has when its Warden is of release 0.11.4. Release 0.11.3 changed Drover only and added nothing to the job file or to Droverish: under Warden, Drover says that a unit is done only after it has offered the units that end made ready, so that Warden has them on offer when it shares the lane the unit gives back, where before the `done` came first and the lane went to another job that had units on offer, though it was above its share, and a job whose units follow one another waited at each step for a unit of the other job to end (the table above; `../topics/cdr-summary.md`, "Found by repeated runs (2026-12-08)"; the owner, 2026-12-08: "Yes, look into it", "Commit and tag 0.11.3"). Warden's code did not change, and a Warden of release 0.11.1 lacks nothing; a run of release 0.11.3 that finds one idle replaces it all the same. Release 0.11.2 changed Drover only and added nothing to the job file or to Droverish: under Warden, while another job wants lanes, a lane that a process that follows was told and does not hold is asked back only when it has gone unheld for a quarter of a second, where before a pool of workers, which holds one lane fewer between one worker's end and the next one's start, was told a lane fewer at every worker's end, and one that keeps to its width lost that lane to the other job each time (the table above; `../topics/following-width.md`, section 21; the owner, 2026-12-08: "Mend the churn in Drover", "Release 0.11.2"). Warden's code did not change, and a Warden of release 0.11.1 lacks nothing; a run of this release that finds one idle replaces it all the same. Release 0.11.1 changed Warden only and added nothing to the job file or to Droverish: a job with two builds or more keeps its even share when another job arrives: what its builds may have out is counted once for the job, and builds that have more are cut from the largest, each lane once, where before each build was cut by all that the whole job was over, so that two builds at four lanes each fell to their two units beside a share of four; and a build's level that has risen is said before the grants of a pass, so that the lane one build gives back for another of its job is granted in that pass and not the next (the table above; `../topics/following-width.md`, section 20; the owner, 2026-12-08: "Even share in Warden (Recommended)", "Commit and tag 0.11.1"). Drover's code did not change: a Drover of this release under a Warden of release 0.11.0 lacks nothing but the mend, which a machine has when its Warden is of release 0.11.1 or later. Release 0.11.0 is the first of version 0.11 of the text: a job asks for the resource `system-load`, which is Warden's own and declared by no job file: while anything holds it the lanes to share are the machine's logical processors and two more, for every job by the usual order, and Warden keeps those that nothing uses in busywork of its own, which ends at once when a lane is granted; when it is let go the lanes are the settings' budget again and nothing is ended (job-file.md section 6d; the owner, 2026-12-08: "system load. It could be a system-wide resource that any job can claim", "please switch to end at once", "The choices stand, build", "Release 0.11.0"). Warden's code and Drover's both changed, so it needs a Warden of release 0.11.0; under an older one the job runs and no load is made. With it comes one mend in Drover: a `done` that Drover reads after it ended the process for another unit's limit is no longer taken as a fault of the job, which had ended such a job with exit code 2 (the owner, 2026-12-08: "Yes, mend it"). Release 0.10.2 changed neither Drover nor Warden and added no field: the first shared service, tbbroker, is defined in this repository (`services/tbbroker/`, spec/shared-services.md): a job file copies its declaration, and the shared `version` makes every project's copy one service (shared-services.md; the owner, 2026-12-07: "server configurations we clearly use across the repositories will come from this repo", "Everything stands", "Stand; commit and release 0.10.2"). A project needs this release only for the files it brings. Release 0.10.1 changed Drover only and added nothing to the job file or to Droverish: a run on the machine's usual pipe that finds a Warden of an older release than its own Drover with no job and no service under it has it stop and starts one of its own release ("Which Warden is running", above; the owner, 2026-12-07: "Both", "They stand, build", "Release 0.10.1"). Warden's code did not change, and a Warden of release 0.10.0 lacks nothing; a run of this release that finds one idle replaces it all the same. Release 0.10.0 is the first of version 0.10 of the text: a service says how many lanes its own work takes (`lanes`) and whether the first unit that uses it waits for them or starts at once (`busy`), a process says which services its units use (`uses`), and Warden counts a service's lanes against the budget, once, while a unit that uses it runs (job-file.md section 6b). Warden's code and Drover's both changed, so it needs a Warden of this release; under an older one the job runs and the lanes are not counted. Release 0.9.7 changed Drover and added a sentence to the job file and no field: a ninja build that has printed no status line for half a second, as one in long edges has not, counts as not using the tokens that lie untaken in its semaphore: when another build of its job goes without, they are given to that build, but for one (job-file.md section 6c; the owner, 2026-12-06 and 2026-12-07: "Ninja's idle lanes", "I approve the 8 choices", "Commit with a release please"). Warden's code did not change, and a Warden of release 0.9.5 lacks nothing. Release 0.9.6 mended two faults of release 0.9.5 in Drover and added a sentence to the job file and no field: a process that follows and for under a quarter of a second holds less than it was told, as a pool of workers does between one worker's end and the next one's start, still counts as using every lane it has (job-file.md section 6c); and a process that follows, under Warden, that was told a narrower width while units of its own job waited and then held all of it, is offered a lane again when no unit of the job waits (the table above; the owner, 2026-12-06: "Mend in Drover", "One sentence in 6c", "Mend it first, then 0.9.6", "Release 0.9.6"). Warden's code did not change, and a Warden of release 0.9.5 lacks nothing. Release 0.9.5 changed Drover and added a paragraph to the job file and no field: two builds of one job that run at the same time, each a ninja build or a process that follows, are kept to an even share of the job's lanes, counted in whole lanes, where before the one that could take lanes first had every lane (job-file.md section 6c and the table above; the owner, 2026-12-06: "Drover only", "Whole lanes", "As an equal", "Release 0.9.5"). Warden's code did not change; a Drover of release 0.9.5 under the Warden of release 0.9.4 says that its Warden is older, and lacks nothing by it. Release 0.9.4 changed Drover and Warden and added two paragraphs to the job file and no field: a service's standard input stays open for as long as the service is wanted and is closed to ask it to leave, its `stop` command being run as well, and either way it has 10 seconds before its tree is ended; and a server that something else may start too is declared through a program that looks before it starts one (job-file.md section 6b and the table above; the owner, 2026-12-06: "Warden keeps stdin open", "Every service", "Commit and tag 0.9.4"). With it come two fixes made after release 0.9.3: a run alone makes a ninja build's process after its first tokens are put, and only Warden's serving thread ends the services. A service gets its standard input only under a Warden of release 0.9.4; a job under an older Warden runs, and says that its Warden is older. Release 0.9.3 changed Drover and Warden and added nothing to the job file or to
Droverish: a ninja build's first tokens are granted with the build's own `go` and lie in the semaphore before ninja starts, so that under load a build no longer runs its first edges narrower than it was granted (the table above; the owner, 2026-12-04: "Commit and tag"). A job
with a ninja build needs a Warden of release 0.9.3, and is refused under an older one; any
other job runs under an older Warden, and says that its Warden is older. Release 0.9.2 changed Drover only and adds a paragraph to the job file and no field: Drover gives every job an `mspdbsrv.exe` of its own: it sets `_MSPDBSRV_ENDPOINT_` for every Windows process to the last part of the job's folder, unless the job file's `env` names the variable, so that an MSVC compile with `/FS` starts its server inside the job and shares it with no other job (job-file.md section 7 and the table above; the owner, 2026-12-04: "When ready, commit and tag please"). A Warden of release 0.9.0 or 0.9.1 serves it, and a run under one says that its Warden is older. Release 0.9.1 changed Drover only and adds nothing to the job file or to
Droverish: under Warden a unit that waits for a resource no longer keeps a copy's free place from the units listed after it (the table above;
found by vitest-project; the owner, 2026-12-04: "Commit and tag 0.9.1"). A Warden of release 0.9.0
serves it, and a run under one says that its Warden is older. Release 0.9.0 changed Drover and `node/drover.mjs` and not Warden, so a Warden of release
0.8.0 serves it, and a run under one says that its Warden is older. Release 0.7.4 changed Drover and Warden and adds nothing to the job file or to
Droverish: a Drover that hangs is ended, by a watchdog of its own while it ends its job and
by Warden when it has sent nothing for 5 minutes (the table above; the owner, 2026-12-04:
"Yes, both"). Warden's half needs a Warden of that release. Release 0.7.3 changed Drover only, and one sentence of job-file.md section 5:
the 30 minutes of a job file that names no `limits.wait` leave out the time the job waits
for lanes alone; a limit the file names covers every wait (the owner, 2026-12-04: "Let's go
for option 1"). It adds no field. Release 0.7.2 changed Warden only and adds nothing to the job file or to
Droverish: a job that does not read what Warden sends it holds nobody up, and is shown and
then ended (the table above; the owner, 2026-12-04: "Yes, sends only"). Release 0.7.1 changed Drover only and adds nothing to the job file or to
Droverish: Drover waits out a Warden that is silent with its pipe whole (the table above; the
owner, 2026-11-29: "Yes, wait it out"). Release 0.6.0 was version 0.6 (below). Release
0.5.1 changes Warden, and Drover with it, and adds nothing to the job file or to Droverish
(the owner, 2026-12-04): a unit wider than the lanes of a job run with `--width N` is
refused; a unit above a budget that was lowered while its job ran waits for the budget; a
job is told when the budget changes; and a unit that waits for several resources, one of
them held by another job for its whole run, no longer shuts the others meanwhile. Release
0.5.0 adds the command that says which Warden is running (below, "Version 0.5"). Release 0.4.2
ends a unit, and a job, near its CPU limit when its processes run on several processors at
once; before, Drover looked only when the limit could be reached on the unit's own lanes, and
such a unit had by then used several times its limit (found by vitest-project; the owner, 2026-12-04).
Drover only. Release 0.4.1
adds to the Python module only: with `slots`, the CPU time of a unit's children is counted as
the unit's, for those started with `unit.popen` or, with `serve(..., children=True)`, through
`subprocess` (the owner, 2026-12-04). Release 0.4.0
measures CPU time and enforces CPU limits, on Windows (below, "Version 0.4"). Release 0.3.4
fixes one defect and adds nothing to the job file: a command that is a batch file, such as
`npx` or `npm`, passed the check and could not be started; it is now started through `cmd.exe`
(job-file.md section 2, `run`; found by vitest-project; the owner, 2026-12-04). Release 0.3.3
changes wording only: the table "What works" was reviewed against the code and corrected, and
the two files mark what is not yet done for a `sensitive` unit and for CPU time. Release 0.3.2
changes Warden and adds nothing to the job file: `warden --stop` lets the jobs under it finish
and takes no new one, `--abort` ends it at once, and a run that meets a stopping Warden waits
and starts the next; an idle service's `hold` is cut short for a job that declares the service
differently; `welcome` tells a job of a shared service started from a differing declaration.
Release 0.3.1
changes one thing in 0.3.0: a process left out by `--exclude` counts as passed for the processes
that follow it, where in 0.3.0 they were not run (job-file.md section 9; the owner, 2026-12-03). Release 0.1.1
added the first slice of Warden and containment by a job object. Release 0.1.2 fixes the
temporary directory inside WSL, and adds to Warden a ninja build's tokens, the ending of a Drover
that hangs, and the jobs' temporary folders. Release 0.2.0 fixes two defects (C26: a temporary
directory with read-only files; C27: a ninja build that first regenerates its manifest), makes
Warden the routine way to run, with a settings file and a log, and adds a job of fixed width
and services (the table above).

**Version 0.2 of the text adds one thing to version 0.1:** `services` in the job file
(job-file.md section 6b). One sentence of its section 6a is changed too, for C27. Droverish, the
process's side, is the same in both. By the rules below a new field is a new `minor`.

**Version 0.3 of the text, release 0.3.0** (2026-12-03; the owner: "Commit and tag 0.3.0").
It adds two things to 0.2, both in job-file.md: `sets` in the header with
`--set NAME` (section 9), and the variable `DROVER_WIDTH` for every plain process (section 2a);
a `width` no longer needs `{n}`. A job file that uses `sets` says `"version": "0.3"`. The release
also fixes two defects that a 0.1 job file could meet: `--exclude` alone did not leave out a
plain process, nor one brought by `--only`; and a WSL process with a `width` got `{n}` in its
`env` as the least width.

**Version 0.4 of the text, release 0.4.0** (2026-12-04; the owner: "Let's work on CPU limits
next. They will become `spec-0.4.0`"). It adds one thing to 0.3, in droverish.md: a `progress`
line may carry `cpu`, the CPU seconds a running unit has used so far, and a process with `slots`
that says 0.4 sends it (section 4a; the owner: "Let's go with process reports"). The job file
gains no field, so no job file has to say `"0.4"`. With it the release builds what sections 5
and 7 of job-file.md and section 5 of droverish.md had marked "not yet": Drover measures CPU
time and enforces `limits.cpu` and a unit's `cpu`, on Windows only (the owner: "Windows only").
Two sentences of the text changed with it: a unit that ends over its `cpu` limit is `error`
(the owner: "Yes, error"), and the limit in a process with `slots` is applied to what the
process reports, where the text said "on the process as a whole".

**Version 0.11 of the text, release 0.11.0** (2026-12-08; the owner: "The choices
stand, build", "Release 0.11.0"). It adds one name with a meaning to the named
resources, `system-load` (job-file.md section 6d), and no field. A job file that asks
for it says `"version": "0.11"`. Warden and Drover both changed: under a Warden of an
earlier release the name is a resource like another and no load is made, and Drover
says so.

**Version 0.10 of the text, release 0.10.0** (2026-12-07; the owner: "A service
holds lanes", "While a unit uses it", "Let the service definition specify which of the
two behaviors", "They stand, build", "Release 0.10.0"). It adds two fields to a service, `lanes` and `busy`,
and one to a process, `uses` (job-file.md sections 2 and 6b). A job file that uses one of
them says `"version": "0.10"`. Warden and Drover both changed: under a Warden of an
earlier release the lanes are not counted, and Drover says so.

**Version 0.9 of the text, release 0.9.0** (2026-12-04; the owner: "Following width",
"Lines", "Ended as a fault", "It stands, build it", "Commit and tag 0.9.0"). It adds one field to the job
file, `follows` on a plain process with a `width`, and two lines, `width` to such a process
and `held` from it (job-file.md section 6c). A job file that uses the field says
`"version": "0.9"`. Drover changed and Warden did not. `node/drover.mjs` gains `follow()`.

**Version 0.8 of the text, release 0.8.0** (2026-12-04; the owner: "Build it", "Yes, as
0.8", "Yes, paragraph and row"). It adds no field to 0.7, in the job file or in Droverish, so
no job file and no process has to say `"0.8"`. It adds a paragraph to job-file.md section 6,
on jobs that each hold for their whole run what another's units wait for: Warden finds them,
and the job that closed the cycle has its waiting units refused, each not run with a reason
that names the cycle. Before, such jobs waited until their wait limits. Warden and Drover
both changed: it needs both of release 0.8.0.

**Version 0.7 of the text, release 0.7.0** (2026-12-04; the owner: "Yes, as designed",
"Yes, add it", "Yes, cover it", "Yes, alone too"). It adds one thing to 0.6, in the job
file: `limits.wait` (job-file.md section 5), the seconds a job may wait with nothing of
its own running before it is ended, or `null` for no limit (the owner, on vitest-project's finding:
"With null"). A job file that names it says `"version": "0.7"`.
**The limit holds for every job, whatever version its file says:** one that names none has
30 minutes. A run ended this way exits with code 4, a code of its own. Droverish gains
nothing. Warden changed: one of release 0.7.0 tells a job what its units wait for and who
holds it; under an older one Drover knows that only before the job has begun.

**Version 0.6 of the text, release 0.6.0** (2026-12-04; asked by vitest-project, whose jobs mostly
read their checkout while three rewrite it; the owner: "Mode on tree need"). It adds one
thing to 0.5, in the job file: `mode` on a tree request in the header's `needs`
(job-file.md section 6), so that several jobs hold one checkout shared and a job that
rewrites it holds it alone. A job file that puts `mode` on a tree request says
`"version": "0.6"`. With it a defect is fixed: `{"name": ..., "mode": "shared"}` in the
header's `needs`, which the text allowed since 0.1, was held exclusively. One rule is new
with it: what a job holds shared for its whole run, nothing in the job may ask for
exclusively. Droverish gains nothing. Warden changed: a Warden before release 0.6.0 holds
such a request exclusively.

**Version 0.5 of the text, release 0.5.0** (2026-12-04; the owner: "Let's update the spec to
add the possibility to query Warden's spec version"). It adds one thing to 0.4, in this file:
the command `python -m drover status --json` and the two members it gives for Warden and for
Drover ("Which Warden is running", above). Warden says its release and its version of the text;
before, it said neither, and after a restart of the machine a project's run had started a
Warden whose release nobody could tell. The job file and Droverish gain nothing, so no job file
and no process has to say `"0.5"`. One sentence under the rules below changed with it: a
version now covers that one command, and still no other part of the command line.

- **This Drover speaks 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8 and 0.9.** A job file that says `"version": "0.1"` and a process that
  says `"v": "0.1"` run unchanged.
- **A job file that uses `services` says `"version": "0.2"`;** with `"0.1"` the field is refused. **One that uses `sets` says `"0.3"`; one that puts `mode` on a tree request says `"0.6"`; one that names `limits.wait` says `"0.7"`; one that uses `follows` says `"0.9"`.**
- **`drover.process` writes 0.9:** a program that uses it from this release names 0.9 in its
  `listed` line, so it needs a Drover of this release, which is what a project gets by pinning
  the tag. **`node/drover.mjs` still writes 0.3:** its `serve` runs one unit at a time and 0.4 to 0.9
  add nothing for that. Its `follow()` is of 0.9 and sends no version.

**There is no release 0.1.3.** A tag `spec-0.1.3` was made on 2026-12-03 with the same code as
this release and the text numbered 0.1, against the rule that a new field is a new `minor`. The
owner had it replaced the same day (2026-12-03: "I obviously messed up, we need spec-0.2") and
deleted ("Yes, delete it"). It was at commit `15e813f`.

- **Releases follow semantic versioning** (the owner, 2026-11-30): three numbers,
  `major.minor.patch`. One release covers both files and the modules in `python/` and `node/`.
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
| 9 | Settled 2026-12-03: `services` has a form (job-file.md section 6b), in release 0.2.0, as version 0.2 of the text. Its wording was approved on 2026-12-04 | no |
| 10 | Settled 2026-11-29: the rules under "Versions" above. Semantic versioning since 2026-11-30: tags are named `spec-0.1.0` | |
| 8 | A ninja build under Drover (`tool`, job-file.md section 6a): tried on a toy build on Windows on 2026-11-29 and built into the runner. Its wording is approved provisionally (the owner, 2026-11-30). Open: which ninja each project builds with, and WSL | no |

The findings these come from are in `../topics/jobfile-wsl-project.md`, the paper trial of
wsl-project's batch.
