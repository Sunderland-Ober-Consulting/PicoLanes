# What each version and release brought

The one home of the version history. The other files of this folder say how things are now; a
note "since release" stands there only for what came after release 0.18.1, which a project may
not have yet. What a project gets by moving its pin is read here.

**The newest release is 0.29.1, of version 0.29 of the text.** The version rules are in
[README.md](README.md), "Versions".

## Versions of the text

A job file that uses a field says at least the version that added it. A version that adds no field
to the job file need not be named by one. "Needs" says what has to be of that release for the new
thing to work, and what happens if it is not.

| Version | Adds | Needs |
|---|---|---|
| 0.1 | The job file and Droverish | |
| 0.2 | `services` (job-file.md section 6b) | Drover |
| 0.3 | `sets` with `--set NAME` (section 9); `DROVER_WIDTH` for every plain process (section 2a) | Drover |
| 0.4 | In Droverish, `cpu` in a `progress` line (droverish.md section 4a). With it CPU time is measured and CPU limits are enforced, on Windows | Drover |
| 0.5 | The command `python -m drover status --json`, and its members for Warden and Drover (README.md) | An older Warden does not say its release: both members are `null` |
| 0.6 | `mode` on a tree request in the header's `needs` (section 6), and a shared hold for the job's run | Both. Under an older Warden the hold is exclusive, and Drover says so |
| 0.7 | `limits.wait` (section 5), the default of 30 minutes **for every job, whatever version its file says,** and exit code 4 | Drover. Only a Warden of it says who holds what is waited for |
| 0.8 | No field: jobs that each hold what another waits for are found (section 6) | Both. Else such jobs wait until their wait limits |
| 0.9 | `follows`, with the lines `width` and `held` (section 6c) | Drover |
| 0.10 | `lanes` and `busy` of a service, `uses` of a process (section 6b) | Both. Under an older Warden the lanes are not counted, and Drover says so |
| 0.11 | The resource `system-load` (section 6d) | Both. Under an older Warden no load is made, and Drover says so |
| 0.12 | [monitor.md](monitor.md): the watch that stays open, and the state | Warden. An older one answers once |
| 0.13 | `history`, the past on request (monitor.md section 8) | Warden. An older one refuses the request |
| 0.14 | `times` and a job's `expected` (monitor.md section 4d) | Warden |
| 0.15 | The history on disk: `earlier`, `warden`, `lost` and `store` (monitor.md section 8d) | Warden, with a settings file |
| 0.16 | `backstop` (section 6e); `backstop` in a grant, in `go` and in a record | Drover. An older Warden shows those lanes as in use |
| 0.17 | `priority` in the header, on a process and on a unit (section 6f); `timing` in the state, `priority` in a grant | Drover. Without a Warden of it all jobs' `timing` lanes have no limit, and Drover says so |
| 0.18 | `port` (section 6g) | Both. Under an older Warden Drover picks the ports itself, with a warning |
| 0.19 | `leave` (section 6h); a line `stop` on Drover's standard input and exit code 5 (section 10); `--echo` and `--echo json` (section 11). Droverish gains a rule: standard input closes while units run only when Drover ends the process | Drover |
| 0.20 | `python -m drover stop JOB [--now]` (section 10); `stopping`, in a job of the state (monitor.md section 4a) | Both. With either older, the command says that Warden passes no stop |
| 0.21 | `levels` and `jobs` in the first part of a `units` answer (monitor.md section 8a): the budget and the jobs' own rows over the stretch, so that a view of the past draws them as they were | Warden. An older one sends neither, and Lookout draws the budget of now |
| 0.22 | No field of the job file. **`--width N` under Warden is at most N lanes** (running.md section 1): it was a block of exactly N, which stopped every other job's starts while it waited and held its lanes idle. A width over the budget is taken, and the budget bounds it; a service's lanes are not among the N (job-file.md section 6b). `width`, in a job of the state (monitor.md section 4a), whose `block` is now always `null` | Warden. Under an older one `--width N` is a block as before, and Drover says so. An older Drover has its width as a bound too, and still says that the lanes are its own |
| 0.23 | `backstop` on a unit that a process lists, in its list entry or the process's `defaults` (job-file.md section 6e, droverish.md section 3). **Inside WSL, for a Linux user who is root:** priority `timing` is acted on (section 6f), and what a process leaves running is ended with the job, or with the process where Drover ends it, also if it left its session (section 7); it lived on. A WSL job of another user no longer fails at its start after one of root's has run. The history on disk leaves the time the machine slept out of its lane-seconds (Warden) | Drover. An older one refuses `backstop` in `defaults`, ignores it in a list without a word, and gives `timing` inside WSL no priority, with a warning |
| 0.24 | No field. **Inside WSL, for a Linux user who is root, CPU time is measured and the `cpu` limits of a unit and of the job are enforced,** as on Windows (job-file.md section 5): a limit that a job file named there was ignored, with a warning, and now ends a unit that passes it. The units of a process with `slots` have the CPU time of their children counted by the Python module, those started with `unit.popen`, and with `serve(..., children=True)` those of `subprocess` (droverish.md section 4a); without it a unit still says its own thread's alone. For another user nothing is measured, as before. A job is no longer lost, exit code 3, when the Warden that was to take over by `warden --replace` goes within moments of asking (Warden) | Drover, and its Python module in the process. An older one measures nothing there |
| 0.25 | `{root}` and `{jobdir}` inside a parameter's value, its default or the caller's (job-file.md section 2a): replaced as in a command, for each process's host. Any other placeholder in a value is a mistake the checks find, and `{{` `}}` are literal braces there; a value with braces was passed on as written | Drover. An older one refuses a file that says 0.25; one that says less and holds them is refused |
| 0.26 | No field of the job file. **`--repeat N`** (running.md section 1): each unit the selection picks runs N times, never two of its tries at once, what is only brought once; a unit's `result` is its worst try's, `repeat` counts its tries by result, `first_out` keeps the first failing try's output, a plain process writes a log for each try. **`--list` on a run:** the full names of the units the run would run, each Droverish process started until it has listed, with no Warden. **`--exclude` wins over being brought inside a Droverish process** (job-file.md section 9): a unit it names there was run | Drover |
| 0.27 | No new field: **`artefacts` is acted on** (job-file.md section 2): a failed try's files that its patterns name, from the unit's temporary directory, are copied to `artefacts/<unit>/try-<k>/` in the log folder as the try ends, at most 100 MB a try (running.md section 3), and a unit's `artefacts` in result.json says which; **`DROVER_LOGS`**, the log folder, in every process's environment (job-file.md section 7). Inside WSL nothing is kept | Drover. An older one warns of `artefacts` and keeps nothing |
| 0.28 | No field. **Drover runs on Linux** (README.md, "What works", the row "Linux"): a run goes alone by itself; resources of scope `project` and `machine`, and a tree, are lock files of the user's; every process has a session of its own and is ended with its group, and what left its session is ended when the run ends; SIGTERM and SIGHUP end a run as Ctrl+C does; logs go under `<temp>/drover-<uid>`. A run there failed on any such resource and left what its processes started. **Warden's defaults follow the machine** (Warden): with no `budget` in the settings file the budget is three quarters of the logical processors, and the overdraft half the processors above that; a settings file that is not there is not written | Drover on Linux; Warden for its defaults. On Windows, and with a `budget` in the settings file, nothing a job sees changes |
| 0.29 | No field. **On Linux, CPU time and priority** (README.md, "What works", the row "Linux"): a copy's CPU time is read from `/proc` every half second and its `cpu` limits, and the job's, are enforced, where 0.28.0 accepted them and did not act on them; below normal is `nice` 10, normal 0, and a Droverish process's copies run at 0 until none of its units left is `timing`. A unit's standard error before its `done` is its own there, which could go to the next unit; `bin/drover` starts Drover from a checkout. **The shared services at `broker-hold-4` and `lease-v6-t2-2`** (shared-services.md): the files' text changes, and what they do does not; a job at an older pin holds the older versions, and a job at this one waits for that one's jobs to end | Drover on Linux; services |

Version 0.x came with release 0.x.0.

## Releases between

These add nothing a job file or a process has to name.

| Release | What changed | In |
|---|---|---|
| 0.1.1 | Containment by a job object, on Windows; the first Warden | both |
| 0.1.2 | A unit's temporary directory inside WSL on the Linux side; a ninja build's tokens under Warden | both |
| 0.2.0 | A routine run starts a Warden if none listens; `--width N` under Warden; a fault that can be pinned on one job ends that job only | both |
| 0.3.1 | A process left out by `--exclude` counts as passed for those that follow it | Drover |
| 0.3.2 | `warden --stop` lets jobs finish, `--abort` ends at once; a run waits for a stopping Warden to go; a service's `hold` is cut short for a job that declares it differently | both |
| 0.3.3 | Wording only | text |
| 0.3.4 | A batch file is started through `cmd.exe`, and what cannot be quoted is refused | Drover |
| 0.4.1 | A unit's children counted in its CPU time, in a process with slots (Python) | module |
| 0.4.2 | A unit or a job on several processors is ended near its CPU limit | Drover |
| 0.5.1 | A unit above a lowered budget waits and is not refused; jobs are told of a changed budget; a unit that waits for several resources does not shut the others | Warden |
| 0.7.1 | Drover asks Warden for a sign of life and waits out a silent one, for 5 minutes | Drover |
| 0.7.2 | A job that does not read what Warden sends holds nobody up, and is ended | Warden |
| 0.7.3 | The default wait limit leaves out a wait for lanes alone | Drover |
| 0.7.4 | A Drover that hangs is ended, by its own watchdog and by Warden | both |
| 0.9.1 | A unit that waits for a resource does not keep a copy's place from those listed after it | Drover |
| 0.9.2 | An `mspdbsrv.exe` of the job's own | Drover |
| 0.9.3 | A ninja build's first tokens come with its own lane. Under an older Warden Drover refuses a job with a ninja build | both |
| 0.9.4 | A service's standard input stays open while it is wanted. Under an older Warden it is empty | both |
| 0.9.5 to 0.9.7 | An even share between a job's builds; a pool of workers, and a ninja build in long edges, reckoned rightly in it | Drover |
| 0.10.1 | A run replaces an idle older Warden | Drover |
| 0.10.2 | The first shared service, tbbroker, at `broker-hold-1` | services |
| 0.11.1, 0.11.2 | A job's builds keep their even share when another job arrives, and a pool its width at a worker's end | Warden; Drover |
| 0.11.3 | A unit is said to be done after what its end made ready is offered | Drover |
| 0.11.4 | A job's hold of `system-load` raises the lanes when the job first has something on offer | Warden |
| 0.11.5 | The shared service `llvm-cache`, at `lease-v6-t4`; a service is in its job object before it runs | services; Warden |
| 0.11.6 | `llvm-cache` at `lease-v6-t4-2`: its server ends with the holder | services |
| 0.11.8 | `status` says what each job has to run | both |
| 0.11.9 | Warden numbers the lanes, for showing only | Warden |
| 0.13.1 | `status --watch` asks an older Warden for the version it speaks | Drover |
| 0.14.1 | A job's expected end reckons an overrunning unit by its longest run, and a build on every lane it holds | Warden |
| 0.14.2 | Lookout, the window | Lookout |
| 0.17.1 | The default wait limit leaves out a wait between `timing` work and system load | Drover |
| 0.17.2 | A ninja build is not left a lane short as edges end together; a `timing` unit that waits for another resource does not keep load out | both |
| 0.17.3 | A job's builds give lanes back for its `timing` units; a `lanes` answer over any number of records; a name's summary kept a year | both |
| 0.17.4 | A bad message ends its own connection only, and a fault in what Warden only shows ends no job; Warden empties only a root that is its own; an undeclared name in a unit's `needs` is refused; names in `env` matched without regard to case; `broker-hold-2` and `lease-v6-t4-3`, which wait for a busy pipe. `--known` gone from the text | both; services |
| 0.17.5 | A shared hold waits behind an exclusive request of an earlier job; a block that no longer fits is refused; lanes kept for a wide `timing` unit; what counts toward the wait limit of a job that has its block; a unit that fits only on lanes another job's load raised is refused | both |
| 0.18.1 | The order within a job by the longest chain; a service's batch file quoted as a process's; Warden's memory filled from its store, and job numbers carried on | both |
| 0.18.2 | A sleep or hibernation is no part of any time | both |
| 0.18.3 | A passing run that the machine slept through is none of a unit's expected times | Warden |
| 0.18.4 | `node/drover.mjs` runs several units at once and writes version 0.4 | module |
| 0.19.1 | Drover's output goes out line by line, also to a pipe: in 0.19.0 an echoed line came late there | Drover |
| 0.20.0 | What a process prints while it leaves at the job's end is kept in its log and echoed | Drover |
| 0.20.1 | A build is counted for the lanes it uses; a job's services are all or none; a clock that ended and began again between two looks is sent again (monitor.md section 6) | both |
| 0.20.2 | Drover waits for its removals of a WSL unit's folder | Drover |
| 0.20.3 | [running.md](running.md); "not built" marked in job-file.md's rows | text |
| 0.20.4 | Warden runs from an installed release, if the machine has one: a start takes the newest installed, and an idle Warden older than that is replaced (README.md, "Which Warden is running"); `folder` in its state (monitor.md section 4); a monitor's batches leave out a sleep. A plain unit's time counts from before its process is made, so on a busy machine it reads a little longer than before. [limits.md](limits.md) | both |
| 0.20.5 | A build Warden holds as sated keeps the one lane more it asked for until Drover speaks again: one said sated with none in use, as a ninja slow to start under load could be, ran one edge at a time to its end; `warden --install` and `--uninstall` ask the running Warden which folder it runs from and leave that one alone; Lookout's lanes view or chart, opened after the watch began, shows the past up to the last batch | Warden; Lookout |
| 0.21.1 | Drover provides for no Warden before release 0.20: what it did differently under one is gone, and with it the false warning of a Warden before 0.5.0 that a Warden slow to answer for 5 s gave; a Warden that gives too few ports refuses the job; `status --watch` says why a Warden opens no watch, and `status --past` why it refuses | Drover |
| 0.21.2 | Drover's work for a unit no longer grows with the units listed: 4,000 units of 10 ms, 8 at once, went at 112 a second and go at about 390; a copy that exits before `listed` ends its process at once (droverish.md section 5), where a copy that had listed ran on while other processes kept the job going. Lookout has an icon, version information, and a titlebar of its own on the compact strip | Drover; Lookout |
| 0.21.3 | A build that ends gives its tokens back to Warden and its offers are withdrawn at once, as before release 0.18.4: since then the lanes of a ninja build or a process that `follows` stayed with the job until its end | Drover |
| 0.21.4 | While a wide unit waits for a resource, the lanes it does not need go on to other units, and none are kept for it while the resource is expected to be held for more than 30 s; one waiting unit of each job goes before a later job's exclusive hold for its run (job-file.md section 6); a job refused for its ports gives back what its header held | Warden |
| 0.21.5 | A run whose Warden is asked to stop as the run comes to it waits for it to go, or starts one, where it ended with exit code 2 or 3 (running.md section 5); whoever listens on Warden's pipe may learn who connects and not act as them | Drover |
| 0.21.6 | A port (job-file.md section 6g) that something listens on over IPv6 is no longer given: one a Node server had taken with no host named, for IPv4 and IPv6 at once, was taken for free | both |
| 0.21.7 | A fault in reading from or writing to one client ends that connection alone, where it ended Warden and every job; a client that could not be taken no longer stops Warden from listening; clients that ask without a pause, as for the state, no longer keep every job from its grants; a fault in what Warden only records or shows ends no job | Warden |
| 0.21.8 | A unit with a `backstop` starts once all its lanes are free (job-file.md section 6e), where it could start two lanes early with as much more beside it; it may wait a little longer for that | Warden |
| 0.21.9 | A ninja build or a process that `follows`, run again for its `retry` (droverish.md section 3), has its share of the lanes like any other: it was held to about as many as its first try used as that ended | Warden |
| 0.21.10 | A fault in writing one entry of the history on disk costs that entry alone, where it cost every job's of that second; `left_out` in the state's `store` (monitor.md section 4) counts them, and `status` says so. A Warden that cannot open its history as it starts goes on from the file's job numbers, times and last two hours once it can | both |
| 0.21.11 | What the units of a copy that leaves hold, and their temporary folders, stay until it has left (job-file.md section 6h), also when another copy's exit before `listed` ends the process; a process that prints no list is one error. A unit named to a copy that is leaving by itself is run again, and the copy has 10 s to exit (droverish.md section 5): it had 2 s, and the unit was `error`. A temporary folder of Warden's that cannot be made or read stops no Warden: a job is refused with the reason, exit code 2, while that is so | both |
| 0.21.12 | A copy that fails before `listed`, started beside copies that have listed, fails the job and costs them no unit (droverish.md section 5): from 0.21.2 it ended them all, and the units left were not run. Drover's loop does not stand still while a unit's temporary folder is made inside WSL, nor for `taskkill` as it ends a process. A process that follows a large one, and a unit with `"after": "all"`, no longer make Drover's work grow with the units listed: 4,000 units with a last one took 16 s of its CPU time, and take 2.4 s | Drover |
| 0.21.13 | Where processes share a `namespace`, a unit's temporary folder, and whether its CPU time is measured, go by the process that runs it (job-file.md section 3): they went by the one that had listed it first, so a process inside WSL could be given a Windows path. The units of a process that fails before `listed` are run by another running process that lists them too (droverish.md section 5). A job whose connection to Warden is gone, with its process still running, no longer holds up other jobs by what it only waited for: its block, a resource for its whole run, more lanes for a build | both |
| 0.21.14 | A new job no longer takes a resource for its whole run that an older job waits for and could have: such resources are given to the oldest job first (job-file.md section 6). Units that ask for `system-load` one after another (job-file.md section 6d) no longer hold up every job's starts while Warden ends its busywork and starts it anew between them | Warden |
| 0.21.15 | A run that waits for a Warden that is stopping keeps its wait limit, exit code 4, and goes on when another run has started the next Warden (running.md section 5): it waited without end. A `stop` line on Drover's standard input ends a job that waits to begin, exit code 5 (job-file.md section 10): it was read only once the job had begun. A run waits for a Warden that is slow to say its state, up to 5 minutes, exit code 3 (running.md section 5): it went on after 5 s, and the job's folder was then not under Warden's root. `status` says of a Warden that gave no answer within 10 s that it is listening, and `--json` gives its `release` and `spec` as `null` (README.md, "Which Warden is running"): they said that none is | Drover |
| 0.22.1 | **Warden can be replaced while jobs run,** by `warden --replace` (README.md, "Which Warden is running"), once the Warden that runs and the Drover of every job under it are of this release or later: so a pin at it or later no longer keeps a newer Warden waiting for a long job. Jobs take turns for a resource, whatever each has waiting (job-file.md section 6): new jobs, one job's shared units, or units that need a second resource could keep a unit from it without end. The history on disk has how long each unit was on offer and what it was first held up for, read by `python -m warden.waits`. Warden provides for no Drover before release 0.21.13: under it a Drover before 0.21.1 refuses a job with a ninja build | both |
| 0.24.1 | A job in which one process of many units follows another no longer holds Drover up while it works out the order of its units: the work grew with the units of the one times those of the other, 1.3 s for 2,000 after 2,000 | Drover |
| 0.24.2 | A run that finds no Warden and cannot start one says what the start did, each step with its time, after its reason (running.md section 5): it said only that the start timed out. `warden --background` says the steps as it takes them and adds them to the log of the Warden it starts | Drover |
| 0.24.3 | **The brake:** the machine's Warden grants nothing new while the whole machine has been busy, 14 of its 16 processors over 2 s, until fewer than 13 are, and is off while system load is held; what runs is never stopped. It is `brake` in the settings file, `null` for none, and only a Warden with a settings file has one. The state says it, and the lanes it holds back, in `brake`, and the machine's load in `machine` (monitor.md section 4); a `units` answer has `brakes` and `busy`, a `lanes` answer `held` and `busy` (section 8). `status` says when it is on. The shared services' holders let whoever listens on a broker's pipe learn who they are and not act as them, at the versions `broker-hold-3` and `lease-v6-t4-4`: a job at an older pin holds the older version, and a job at this one waits for that one's jobs to end (shared-services.md) | Warden, the services |
| 0.24.4 | **The Python install manager's `python` is kept in the job** (job-file.md section 6b): named by its full path, as by its name, it is started as the interpreter it stands for, in a process and in a service. Where a process's or a service's own program starts it, its launcher and interpreter are outside the job and Windows will not put them back: what the interpreter starts is put back within moments, counted and ended with the process from then on, and the launcher, with its interpreter, is ended when Drover ends the process or Warden the service. Before, all of it left every job, uncounted, and outlived the process | Drover for a process, Warden for a service |
| 0.25.1 | **`llvm-cache` at `lease-v6-t2-1`:** its holder starts a server with two threads, and the service holds two lanes, where it was four of each (shared-services.md). A job at an older pin holds the older version, and a job at this one waits for that one's jobs to end | services |
| 0.26.1 | **`--list` judges a name in `after` over the whole namespace** (droverish.md section 3), as a run does, once every process of it has listed; it refused one that named a unit of another process of the namespace. Its errors now come before the names. **An `"after": "all"` unit runs once under `--repeat`** (running.md section 1), as does a plain process that says so; it ran N times | Drover |
| 0.26.2 | **A run whose standard input is a pipe starts a Warden:** the start, after the run had asked an idle older Warden to stop, inherited that pipe, which Drover reads for `stop`, and stood still until it was given up after 120 s, with no Warden left on the machine | Drover |
| 0.26.3 | Wording only: **an `"after": "all"` unit follows every unit of its namespace** (droverish.md section 4b), of every process, as Drover does; the text said "of the process's list" | text |
| 0.27.1 | **A namespace whose only units say `"after": "all"` runs them:** as such a unit ended, Drover failed and the run ended BROKEN, from release 0.21.12 to 0.27.0, the unit having run | Drover |
| 0.29.1 | **Replacing Warden under jobs** (README.md, "Which Warden is running"): a job that waited to begin no longer holds a service for ever after a swap, and the jobs have the grace to come back and 30 s at least, where a grace of 0 ended them. **`--repeat` and `retry`** (running.md section 1): a copy that leaves by itself after a `done`, as droverish.md section 4 allows, costs no try, where the second such leave, a try later, made the unit `error`; a unit that ends before its N tries, refused by Warden, lost or stopped, has its worst failing try's result, else none, and `repeat: NAME ran T of N` is said, where it kept a passing try's result and the run could PASS | Warden, Drover |

Releases not named changed nothing a project sees. **There is no release 0.1.3:** a tag of that name
was made and deleted the same day.
